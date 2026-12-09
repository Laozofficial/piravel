"""Encryption: Laravel's Crypt, in Python.

    from venom import Crypt, encrypt, decrypt

    token = Crypt.encryptString('secret')        # a string only this app can read back
    Crypt.decryptString(token)                   # 'secret'
    encrypt({'id': 7})                           # any JSON value
    decrypt(encrypt({'id': 7}))                  # {'id': 7}

Values are encrypted with AES-256-CBC (or AES-128-CBC, AES-256-GCM, AES-128-GCM, chosen by
config('app.cipher')) under APP_KEY, and signed with an HMAC so a changed payload is refused.
The payload is the one Laravel writes, so a string encrypted by encryptString in a Laravel app
with the same key decrypts here, and the other way round. Keys listed in APP_PREVIOUS_KEYS
(comma separated) still decrypt, so APP_KEY can be rotated without losing data.

The AES itself comes from the `cryptography` package; Python's standard library has no AES.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
from typing import Any

__all__ = ["Crypt", "DecryptException", "EncryptException", "Encrypter", "decrypt", "encrypt"]

CIPHERS: dict[str, dict[str, Any]] = {
    "aes-128-cbc": {"size": 16, "aead": False},
    "aes-256-cbc": {"size": 32, "aead": False},
    "aes-128-gcm": {"size": 16, "aead": True},
    "aes-256-gcm": {"size": 32, "aead": True},
}


class EncryptException(RuntimeError):
    """The value could not be encrypted, or the key or cipher is wrong."""


class DecryptException(RuntimeError):
    """The payload is not one this app encrypted, was changed, or the key is wrong."""


class Encrypter:
    """Encrypts and decrypts with one key, and decrypts with older keys too."""

    def __init__(this, key: bytes | str, cipher: str = "aes-256-cbc", previousKeys: list[bytes | str] | None = None) -> None:
        this.cipher = cipher.lower()
        if this.cipher not in CIPHERS:
            raise EncryptException(f"Unsupported cipher [{cipher}]. Use one of: {', '.join(c.upper() for c in CIPHERS)}.")
        this.key = parseKey(key)
        if not Encrypter.supported(this.key, this.cipher):
            size = CIPHERS[this.cipher]["size"]
            raise EncryptException(f"The key is {len(this.key)} bytes; {this.cipher.upper()} needs a {size}-byte key. "
                                   f"Run `venom key:generate` for a new APP_KEY.")
        this.previousKeys = [parseKey(previous) for previous in (previousKeys or [])]

    @staticmethod
    def supported(key: bytes, cipher: str) -> bool:
        cipher = cipher.lower()
        return cipher in CIPHERS and len(key) == CIPHERS[cipher]["size"]

    @staticmethod
    def generateKey(cipher: str = "aes-256-cbc") -> bytes:
        """New random key bytes for the cipher; write it as 'base64:' + base64 of these bytes."""
        return os.urandom(CIPHERS[cipher.lower()]["size"])

    def getKey(this) -> bytes:
        return this.key

    def getAllKeys(this) -> list[bytes]:
        return [this.key, *this.previousKeys]

    def getPreviousKeys(this) -> list[bytes]:
        return list(this.previousKeys)

    # Encrypting -----------------------------------------------------------------

    def encrypt(this, value: Any, serialize: bool = True) -> str:
        """Encrypt any JSON value (serialize=True) or a string as it is (serialize=False)."""
        if serialize:
            plaintext = json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        elif isinstance(value, bytes):
            plaintext = value
        elif isinstance(value, str):
            plaintext = value.encode("utf-8")
        else:
            raise EncryptException("encrypt(value, serialize=False) needs a string or bytes.")

        aead = CIPHERS[this.cipher]["aead"]
        iv = os.urandom(12 if aead else 16)
        if aead:
            ciphertext, tag = _gcmEncrypt(this.key, iv, plaintext)
        else:
            ciphertext, tag = _cbcEncrypt(this.key, iv, plaintext), b""

        ivText = base64.b64encode(iv).decode("ascii")
        valueText = base64.b64encode(ciphertext).decode("ascii")
        payload = {
            "iv": ivText,
            "value": valueText,
            "mac": "" if aead else _mac(this.key, ivText, valueText),
            "tag": base64.b64encode(tag).decode("ascii") if aead else "",
        }
        return base64.b64encode(json.dumps(payload, separators=(",", ":")).encode("utf-8")).decode("ascii")

    def encryptString(this, value: str) -> str:
        return this.encrypt(value, serialize=False)

    # Decrypting -----------------------------------------------------------------

    def decrypt(this, payload: str, unserialize: bool = True) -> Any:
        """The value back from encrypt(). Raises DecryptException for anything else."""
        data = this._payload(payload)
        aead = CIPHERS[this.cipher]["aead"]
        iv = _b64(data["iv"])
        ciphertext = _b64(data["value"])
        tag = _b64(data.get("tag") or "")

        plaintext = None
        for key in this.getAllKeys():
            if not aead and not hmac.compare_digest(_mac(key, data["iv"], data["value"]), str(data.get("mac", ""))):
                continue
            try:
                plaintext = _gcmDecrypt(key, iv, ciphertext, tag) if aead else _cbcDecrypt(key, iv, ciphertext)
                break
            except ValueError:
                continue
        if plaintext is None:
            raise DecryptException("The MAC is invalid." if not aead else "Could not decrypt the data.")

        if not unserialize:
            return plaintext.decode("utf-8")
        try:
            return json.loads(plaintext.decode("utf-8"))
        except ValueError as error:
            raise DecryptException("The payload was not encrypted with encrypt(); use decryptString().") from error

    def decryptString(this, payload: str) -> str:
        return this.decrypt(payload, unserialize=False)

    def _payload(this, payload: str) -> dict[str, Any]:
        try:
            data = json.loads(base64.b64decode(str(payload), validate=False))
        except (ValueError, TypeError) as error:
            raise DecryptException("The payload is invalid.") from error
        if not isinstance(data, dict) or not all(isinstance(data.get(field), str) for field in ("iv", "value")):
            raise DecryptException("The payload is invalid.")
        aead = CIPHERS[this.cipher]["aead"]
        if len(_b64(data["iv"])) != (12 if aead else 16):
            # Laravel's GCM uses a 12-byte IV and CBC a 16-byte one
            raise DecryptException("The payload is invalid.")
        if aead and not data.get("tag"):
            raise DecryptException("Could not decrypt the data.")
        return data


def parseKey(key: bytes | str) -> bytes:
    """APP_KEY as written in .env: 'base64:...' decodes, anything else is taken as it is."""
    if isinstance(key, bytes):
        return key
    if not key:
        raise EncryptException("No application encryption key has been specified. Run `venom key:generate`.")
    if key.startswith("base64:"):
        return base64.b64decode(key[7:])
    return key.encode("utf-8")


def _mac(key: bytes, iv: str, value: str) -> str:
    return hmac.new(key, (iv + value).encode("ascii"), hashlib.sha256).hexdigest()


def _b64(text: str) -> bytes:
    try:
        return base64.b64decode(text)
    except (ValueError, TypeError) as error:
        raise DecryptException("The payload is invalid.") from error


def _cbcEncrypt(key: bytes, iv: bytes, plaintext: bytes) -> bytes:
    from cryptography.hazmat.primitives import padding
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

    padder = padding.PKCS7(128).padder()
    padded = padder.update(plaintext) + padder.finalize()
    encryptor = Cipher(algorithms.AES(key), modes.CBC(iv)).encryptor()
    return encryptor.update(padded) + encryptor.finalize()


def _cbcDecrypt(key: bytes, iv: bytes, ciphertext: bytes) -> bytes:
    from cryptography.hazmat.primitives import padding
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

    decryptor = Cipher(algorithms.AES(key), modes.CBC(iv)).decryptor()
    padded = decryptor.update(ciphertext) + decryptor.finalize()
    unpadder = padding.PKCS7(128).unpadder()
    return unpadder.update(padded) + unpadder.finalize()


def _gcmEncrypt(key: bytes, iv: bytes, plaintext: bytes) -> tuple[bytes, bytes]:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    sealed = AESGCM(key).encrypt(iv, plaintext, None)
    return sealed[:-16], sealed[-16:]


def _gcmDecrypt(key: bytes, iv: bytes, ciphertext: bytes, tag: bytes) -> bytes:
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    try:
        return AESGCM(key).decrypt(iv, ciphertext + tag, None)
    except InvalidTag as error:
        raise ValueError("bad tag") from error


# The facade --------------------------------------------------------------------

class Crypt:
    """The Crypt facade, built from config('app.key'), config('app.cipher') and config('app.previous_keys')."""

    _encrypter: Encrypter | None = None
    _builtFrom: tuple | None = None

    @classmethod
    def encrypter(cls) -> Encrypter:
        from venom.support.config import config
        from venom.support.env import env

        key = config("app.key") or env("APP_KEY")
        cipher = config("app.cipher") or "AES-256-CBC"
        previous = config("app.previous_keys")
        if previous is None:
            previous = env("APP_PREVIOUS_KEYS", "") or ""
        if isinstance(previous, str):
            previous = [item.strip() for item in previous.split(",") if item.strip()]
        signature = (key, cipher, tuple(previous))
        if cls._encrypter is None or cls._builtFrom != signature:
            cls._encrypter = Encrypter(key or "", cipher, list(previous))
            cls._builtFrom = signature
        return cls._encrypter

    @classmethod
    def encrypt(cls, value: Any, serialize: bool = True) -> str:
        return cls.encrypter().encrypt(value, serialize)

    @classmethod
    def encryptString(cls, value: str) -> str:
        return cls.encrypter().encryptString(value)

    @classmethod
    def decrypt(cls, payload: str, unserialize: bool = True) -> Any:
        return cls.encrypter().decrypt(payload, unserialize)

    @classmethod
    def decryptString(cls, payload: str) -> str:
        return cls.encrypter().decryptString(payload)

    @classmethod
    def getKey(cls) -> bytes:
        return cls.encrypter().getKey()

    @staticmethod
    def generateKey(cipher: str = "aes-256-cbc") -> str:
        """A new APP_KEY value: 'base64:' and 32 random bytes for AES-256."""
        return "base64:" + base64.b64encode(Encrypter.generateKey(cipher)).decode("ascii")


def encrypt(value: Any, serialize: bool = True) -> str:
    """Laravel's encrypt() helper."""
    return Crypt.encrypt(value, serialize)


def decrypt(payload: str, unserialize: bool = True) -> Any:
    """Laravel's decrypt() helper."""
    return Crypt.decrypt(payload, unserialize)
