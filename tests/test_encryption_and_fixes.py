"""Encryption (Laravel's payload format), the DB facade's written-out methods, and 0.0.5's fixes."""

import base64
import json

import pytest

from venom import Crypt, DecryptException, EncryptException, Encrypter, decrypt, encrypt
from venom.support.carbon import Carbon
from venom.support.str import str_


@pytest.fixture(autouse=True)
def appKey(monkeypatch):
    from venom.support import config as configModule

    original = configModule.config

    key = Crypt.generateKey()

    def patched(name=None, default=None):
        if name == "app.key":
            return key
        if name == "app.previous_keys":
            return []
        return original(name, default)

    monkeypatch.setattr(configModule, "config", patched)
    Crypt._encrypter = None
    yield key
    Crypt._encrypter = None


def test_encrypt_and_decrypt_any_json_value():
    payload = encrypt({"id": 7, "tags": ["a", "b"]})
    assert payload != json.dumps({"id": 7})
    assert decrypt(payload) == {"id": 7, "tags": ["a", "b"]}


def test_encrypt_string_round_trip_and_fresh_iv():
    first = Crypt.encryptString("secret")
    second = Crypt.encryptString("secret")
    assert first != second
    assert Crypt.decryptString(first) == "secret" == Crypt.decryptString(second)


def test_the_payload_is_laravels_shape():
    data = json.loads(base64.b64decode(Crypt.encryptString("x")))
    assert set(data) == {"iv", "value", "mac", "tag"}
    assert len(base64.b64decode(data["iv"])) == 16 and len(data["mac"]) == 64


def test_a_changed_payload_is_refused():
    data = json.loads(base64.b64decode(Crypt.encryptString("secret")))
    data["value"] = base64.b64encode(b"0" * 16).decode()
    tampered = base64.b64encode(json.dumps(data).encode()).decode()
    with pytest.raises(DecryptException):
        Crypt.decryptString(tampered)
    with pytest.raises(DecryptException):
        Crypt.decryptString("not a payload")


def test_another_key_cannot_read_it_but_a_previous_key_can():
    old = Encrypter(Crypt.generateKey())
    payload = old.encryptString("rotated")
    with pytest.raises(DecryptException):
        Encrypter(Crypt.generateKey()).decryptString(payload)
    rotated = Encrypter(Crypt.generateKey(), previousKeys=[old.getKey()])
    assert rotated.decryptString(payload) == "rotated"


@pytest.mark.parametrize("cipher", ["AES-128-CBC", "AES-256-CBC", "AES-128-GCM", "AES-256-GCM"])
def test_every_cipher(cipher):
    encrypter = Encrypter(Crypt.generateKey(cipher), cipher)
    assert encrypter.decrypt(encrypter.encrypt([1, "two"])) == [1, "two"]


def test_a_wrong_key_size_or_missing_key_says_what_to_do():
    with pytest.raises(EncryptException, match="key:generate"):
        Encrypter("base64:" + base64.b64encode(b"short").decode())
    with pytest.raises(EncryptException, match="key:generate"):
        Encrypter("")


def test_ctx_types_still_resolve_at_runtime():
    from venom import ctx
    from venom.ctx_markers import _Injectable

    for name in ("Auth", "Crypt", "Db", "Session", "Url"):
        assert issubclass(getattr(ctx, name), _Injectable)
    assert ctx.Crypt.resolve(None) is Crypt


def test_db_facade_methods_are_real():
    from venom.database.raw import DB

    for name in ("select", "selectOne", "scalar", "insert", "update", "delete", "statement", "table", "transaction"):
        assert callable(vars(DB)[name].__func__)


def test_carbon_plural_units_ending_in_ies():
    date = Carbon.parse("2026-12-10 10:00:00")
    assert date.add(1, "centuries").year == 2126
    assert date.sub(1, "Century").year == 1926
    assert date.startOf("centuries").toDateString() == "2001-01-01"


def test_new_string_methods_keep_the_chain():
    assert str_("a1b2").numbers().append("x").toString() == "12x"
    assert str_("ab").repeat(2).upper().toString() == "ABAB"
    assert str_("café").transliterate().upper().toString() == "CAFE"
