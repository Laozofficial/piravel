"""Cache stores: array, file, database, redis, null. Each one keeps (value, expiry) by key and
hands out locks. Values are pickled, so anything Python can pickle goes in.

Expiry is a UNIX timestamp, None for forever. The store's methods take seconds, already
normalised by the repository.
"""

from __future__ import annotations

import hashlib
import os
import pickle
import secrets
import threading
import time
from pathlib import Path
from typing import Any, Callable


class Store:
    prefix = ""

    def get(this, key: str) -> Any:
        raise NotImplementedError

    def put(this, key: str, value: Any, seconds: int | None) -> bool:
        raise NotImplementedError

    def add(this, key: str, value: Any, seconds: int | None) -> bool:
        if this.get(key) is not None:
            return False
        return this.put(key, value, seconds)

    def increment(this, key: str, amount: int = 1) -> int:
        current = this.get(key)
        value = int(current or 0) + amount
        this.put(key, value, this.remainingSeconds(key))
        return value

    def decrement(this, key: str, amount: int = 1) -> int:
        return this.increment(key, -amount)

    def forever(this, key: str, value: Any) -> bool:
        return this.put(key, value, None)

    def forget(this, key: str) -> bool:
        raise NotImplementedError

    def flush(this) -> bool:
        raise NotImplementedError

    def many(this, keys: list[str]) -> dict[str, Any]:
        return {key: this.get(key) for key in keys}

    def putMany(this, values: dict[str, Any], seconds: int | None) -> bool:
        return all(this.put(key, value, seconds) for key, value in values.items())

    def remainingSeconds(this, key: str) -> int | None:
        """How long the key still lives, None when forever or unknown. Used to keep the TTL on increment."""
        return None

    def lock(this, name: str, seconds: int = 0, owner: str | None = None) -> "Lock":
        raise NotImplementedError(f"{type(this).__name__} does not support locks.")

    def restoreLock(this, name: str, owner: str) -> "Lock":
        return this.lock(name, 0, owner)


def _serialize(value: Any) -> bytes:
    return pickle.dumps(value, protocol=pickle.HIGHEST_PROTOCOL)


def _unserialize(data: bytes) -> Any:
    return pickle.loads(data)


def _expiryFrom(seconds: int | None) -> float | None:
    return None if seconds is None else time.time() + seconds


# Locks --------------------------------------------------------------------------------------------------

class LockTimeoutException(RuntimeError):
    pass


class Lock:
    """Laravel's atomic lock: get(), block(), release(), forceRelease(), owner()."""

    def __init__(this, name: str, seconds: int, owner: str | None = None) -> None:
        this.name = name
        this.seconds = seconds
        this.ownerToken = owner or secrets.token_hex(16)
        this.sleepMilliseconds = 250

    def acquire(this) -> bool:
        raise NotImplementedError

    def release(this) -> bool:
        raise NotImplementedError

    def forceRelease(this) -> None:
        raise NotImplementedError

    def currentOwner(this) -> str | None:
        raise NotImplementedError

    def owner(this) -> str:
        return this.ownerToken

    def isOwnedByCurrentProcess(this) -> bool:
        return this.currentOwner() == this.ownerToken

    def get(this, callback: Callable[[], Any] | None = None) -> Any:
        acquired = this.acquire()
        if acquired and callback is not None:
            try:
                return callback()
            finally:
                this.release()
        return acquired

    def block(this, seconds: float, callback: Callable[[], Any] | None = None) -> Any:
        deadline = time.monotonic() + seconds
        while not this.acquire():
            if time.monotonic() >= deadline:
                raise LockTimeoutException(f"Could not acquire lock [{this.name}] within {seconds} seconds.")
            time.sleep(this.sleepMilliseconds / 1000)
        if callback is None:
            return True
        try:
            return callback()
        finally:
            this.release()

    def betweenBlockedAttemptsSleepFor(this, milliseconds: int) -> "Lock":
        this.sleepMilliseconds = milliseconds
        return this

    def __enter__(this) -> "Lock":
        if not this.acquire():
            raise LockTimeoutException(f"Lock [{this.name}] is held by someone else.")
        return this

    def __exit__(this, *_info: object) -> None:
        this.release()


class _MemoryLock(Lock):
    def __init__(this, store: "ArrayStore", name: str, seconds: int, owner: str | None = None) -> None:
        super().__init__(name, seconds, owner)
        this.store = store

    def acquire(this) -> bool:
        with this.store.lockGuard:
            current = this.store.locks.get(this.name)
            now = time.time()
            if current is not None and (current[1] is None or current[1] > now) and current[0] != this.ownerToken:
                return False
            this.store.locks[this.name] = (this.ownerToken, None if this.seconds <= 0 else now + this.seconds)
            return True

    def release(this) -> bool:
        with this.store.lockGuard:
            if this.isOwnedByCurrentProcess():
                this.store.locks.pop(this.name, None)
                return True
            return False

    def forceRelease(this) -> None:
        with this.store.lockGuard:
            this.store.locks.pop(this.name, None)

    def currentOwner(this) -> str | None:
        current = this.store.locks.get(this.name)
        if current is None or (current[1] is not None and current[1] <= time.time()):
            return None
        return current[0]


# Array --------------------------------------------------------------------------------------------------

class ArrayStore(Store):
    def __init__(this, config: dict[str, Any] | None = None) -> None:
        this.items: dict[str, tuple[Any, float | None]] = {}
        this.locks: dict[str, tuple[str, float | None]] = {}
        this.lockGuard = threading.RLock()
        this.serializes = bool((config or {}).get("serialize", False))

    def get(this, key: str) -> Any:
        entry = this.items.get(key)
        if entry is None:
            return None
        value, expiry = entry
        if expiry is not None and expiry <= time.time():
            this.items.pop(key, None)
            return None
        return _unserialize(value) if this.serializes else value

    def put(this, key: str, value: Any, seconds: int | None) -> bool:
        this.items[key] = (_serialize(value) if this.serializes else value, _expiryFrom(seconds))
        return True

    def forget(this, key: str) -> bool:
        return this.items.pop(key, None) is not None

    def flush(this) -> bool:
        this.items.clear()
        return True

    def remainingSeconds(this, key: str) -> int | None:
        entry = this.items.get(key)
        if entry is None or entry[1] is None:
            return None
        return max(0, int(entry[1] - time.time()))

    def lock(this, name: str, seconds: int = 0, owner: str | None = None) -> Lock:
        return _MemoryLock(this, name, seconds, owner)


# File ---------------------------------------------------------------------------------------------------

class _FileLock(Lock):
    def __init__(this, store: "FileStore", name: str, seconds: int, owner: str | None = None) -> None:
        super().__init__(name, seconds, owner)
        this.store = store

    def _path(this) -> Path:
        return this.store.lockFolder / (hashlib.sha1(this.name.encode()).hexdigest() + ".lock")

    def _read(this) -> tuple[str, float | None] | None:
        path = this._path()
        try:
            owner, _comma, expiry = path.read_text(encoding="utf-8").partition(",")
        except OSError:
            return None
        return owner, (None if expiry in ("", "None") else float(expiry))

    def acquire(this) -> bool:
        this.store.lockFolder.mkdir(parents=True, exist_ok=True)
        path = this._path()
        now = time.time()
        expiry = None if this.seconds <= 0 else now + this.seconds
        payload = f"{this.ownerToken},{expiry}"
        for _attempt in range(2):
            try:
                handle = os.open(str(path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            except FileExistsError:
                current = this._read()
                if current is None:
                    continue
                if current[0] == this.ownerToken or (current[1] is not None and current[1] <= now):
                    path.write_text(payload, encoding="utf-8")
                    return True
                return False
            with os.fdopen(handle, "w", encoding="utf-8") as file:
                file.write(payload)
            return True
        return False

    def release(this) -> bool:
        if this.isOwnedByCurrentProcess():
            this.forceRelease()
            return True
        return False

    def forceRelease(this) -> None:
        try:
            this._path().unlink()
        except OSError:
            pass

    def currentOwner(this) -> str | None:
        current = this._read()
        if current is None or (current[1] is not None and current[1] <= time.time()):
            return None
        return current[0]


class FileStore(Store):
    def __init__(this, config: dict[str, Any], basePath: Path | None) -> None:
        folder = Path(str(config.get("path") or "storage/framework/cache/data"))
        if not folder.is_absolute() and basePath is not None:
            folder = basePath / folder
        this.folder = folder
        lockFolder = config.get("lock_path")
        this.lockFolder = (Path(lockFolder) if Path(str(lockFolder)).is_absolute() else (basePath or Path(".")) / str(lockFolder)) \
            if lockFolder else folder
        this.permission = config.get("permission")

    def _path(this, key: str) -> Path:
        digest = hashlib.sha1(key.encode("utf-8")).hexdigest()
        return this.folder / digest[:2] / digest[2:4] / digest

    def _readEntry(this, key: str) -> tuple[Any, float | None] | None:
        path = this._path(key)
        try:
            raw = path.read_bytes()
        except OSError:
            return None
        try:
            expiryText, payload = raw.split(b"\n", 1)
            expiry = None if expiryText == b"forever" else float(expiryText)
        except ValueError:
            return None
        if expiry is not None and expiry <= time.time():
            try:
                path.unlink()
            except OSError:
                pass
            return None
        return _unserialize(payload), expiry

    def get(this, key: str) -> Any:
        entry = this._readEntry(key)
        return None if entry is None else entry[0]

    def put(this, key: str, value: Any, seconds: int | None) -> bool:
        path = this._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        expiry = _expiryFrom(seconds)
        header = b"forever" if expiry is None else repr(expiry).encode()
        temporary = path.with_name(path.name + f".{secrets.token_hex(4)}.tmp")
        temporary.write_bytes(header + b"\n" + _serialize(value))
        os.replace(temporary, path)
        if this.permission:
            try:
                os.chmod(path, int(str(this.permission), 8))
            except OSError:
                pass
        return True

    def forget(this, key: str) -> bool:
        try:
            this._path(key).unlink()
            return True
        except OSError:
            return False

    def flush(this) -> bool:
        if not this.folder.is_dir():
            return True
        for file in this.folder.rglob("*"):
            if file.is_file():
                try:
                    file.unlink()
                except OSError:
                    pass
        return True

    def remainingSeconds(this, key: str) -> int | None:
        entry = this._readEntry(key)
        if entry is None or entry[1] is None:
            return None
        return max(0, int(entry[1] - time.time()))

    def lock(this, name: str, seconds: int = 0, owner: str | None = None) -> Lock:
        return _FileLock(this, name, seconds, owner)


# Database -----------------------------------------------------------------------------------------------

class _DatabaseLock(Lock):
    def __init__(this, store: "DatabaseStore", name: str, seconds: int, owner: str | None = None) -> None:
        super().__init__(name, seconds, owner)
        this.store = store

    def acquire(this) -> bool:
        table = this.store.connection().table(this.store.lockTable)
        now = int(time.time())
        expiry = now + (this.seconds if this.seconds > 0 else 86400)
        key = this.store.prefix + this.name
        row = table.where("key", key).first()
        if row is None:
            try:
                table.insert({"key": key, "owner": this.ownerToken, "expiration": expiry})
                return True
            except Exception:  # noqa: BLE001  (someone inserted first)
                return False
        updated = this.store.connection().table(this.store.lockTable).where("key", key) \
            .where(lambda query: query.where("owner", this.ownerToken).orWhere("expiration", "<=", now)) \
            .update({"owner": this.ownerToken, "expiration": expiry})
        return updated > 0

    def release(this) -> bool:
        if this.isOwnedByCurrentProcess():
            this.store.connection().table(this.store.lockTable).where("key", this.store.prefix + this.name) \
                .where("owner", this.ownerToken).delete()
            return True
        return False

    def forceRelease(this) -> None:
        this.store.connection().table(this.store.lockTable).where("key", this.store.prefix + this.name).delete()

    def currentOwner(this) -> str | None:
        row = this.store.connection().table(this.store.lockTable).where("key", this.store.prefix + this.name).first()
        if row is None or int(row["expiration"]) <= time.time():
            return None
        return row["owner"]


class DatabaseStore(Store):
    """The `cache` and `cache_locks` tables (piravel cache:table). Values are pickled then base64 text."""

    def __init__(this, config: dict[str, Any], connectionResolver: Callable[[str | None], Any]) -> None:
        this.connectionName = config.get("connection")
        this.table = str(config.get("table") or "cache")
        this.lockTable = str(config.get("lock_table") or "cache_locks")
        this.prefix = str(config.get("prefix") or "")
        this._resolve = connectionResolver

    def connection(this) -> Any:
        return this._resolve(this.connectionName)

    def _query(this) -> Any:
        return this.connection().table(this.table)

    def get(this, key: str) -> Any:
        row = this._query().where("key", this.prefix + key).first()
        if row is None:
            return None
        if row["expiration"] is not None and int(row["expiration"]) <= time.time():
            this.forget(key)
            return None
        return _decodeText(row["value"])

    def put(this, key: str, value: Any, seconds: int | None) -> bool:
        expiry = None if seconds is None else int(time.time()) + seconds
        encoded = _encodeText(value)
        fullKey = this.prefix + key
        updated = this._query().where("key", fullKey).update({"value": encoded, "expiration": expiry})
        if not updated:
            this._query().insert({"key": fullKey, "value": encoded, "expiration": expiry})
        return True

    def add(this, key: str, value: Any, seconds: int | None) -> bool:
        if this.get(key) is not None:
            return False
        return this.put(key, value, seconds)

    def forget(this, key: str) -> bool:
        return this._query().where("key", this.prefix + key).delete() > 0

    def flush(this) -> bool:
        this._query().delete()
        return True

    def remainingSeconds(this, key: str) -> int | None:
        row = this._query().where("key", this.prefix + key).first()
        if row is None or row["expiration"] is None:
            return None
        return max(0, int(row["expiration"]) - int(time.time()))

    def lock(this, name: str, seconds: int = 0, owner: str | None = None) -> Lock:
        return _DatabaseLock(this, name, seconds, owner)


def _encodeText(value: Any) -> str:
    import base64

    return base64.b64encode(_serialize(value)).decode("ascii")


def _decodeText(text: str) -> Any:
    import base64

    return _unserialize(base64.b64decode(text))


# Redis --------------------------------------------------------------------------------------------------

_RELEASE_SCRIPT = "if redis.call('get', KEYS[1]) == ARGV[1] then return redis.call('del', KEYS[1]) else return 0 end"


class _RedisLock(Lock):
    def __init__(this, store: "RedisStore", name: str, seconds: int, owner: str | None = None) -> None:
        super().__init__(name, seconds, owner)
        this.store = store

    def acquire(this) -> bool:
        key = this.store.prefix + this.name
        if this.seconds > 0:
            return this.store.client.set(key, this.ownerToken, ex=this.seconds, nx=True)
        return this.store.client.set(key, this.ownerToken, nx=True)

    def release(this) -> bool:
        return bool(this.store.client.eval(_RELEASE_SCRIPT, [this.store.prefix + this.name], [this.ownerToken]))

    def forceRelease(this) -> None:
        this.store.client.delete(this.store.prefix + this.name)

    def currentOwner(this) -> str | None:
        value = this.store.client.get(this.store.prefix + this.name)
        return value.decode("utf-8") if value is not None else None


class RedisStore(Store):
    def __init__(this, config: dict[str, Any], client: Any = None) -> None:
        from piravel.support.redis import redisConnection

        this.client = client or redisConnection(config.get("connection"))
        this.prefix = str(config.get("prefix") or "")
        this.lockConnection = config.get("lock_connection")

    def get(this, key: str) -> Any:
        value = this.client.get(this.prefix + key)
        return None if value is None else _unserialize(value)

    def put(this, key: str, value: Any, seconds: int | None) -> bool:
        return this.client.set(this.prefix + key, _serialize(value), ex=seconds)

    def add(this, key: str, value: Any, seconds: int | None) -> bool:
        return this.client.set(this.prefix + key, _serialize(value), ex=seconds, nx=True)

    def increment(this, key: str, amount: int = 1) -> int:
        current = this.get(key)
        if current is None:
            this.put(key, amount, None)
            return amount
        value = int(current) + amount
        ttl = this.client.ttl(this.prefix + key)
        this.put(key, value, ttl if ttl > 0 else None)
        return value

    def forget(this, key: str) -> bool:
        return this.client.delete(this.prefix + key) > 0

    def flush(this) -> bool:
        if this.prefix:
            keys = this.client.keys(this.prefix + "*")
            if keys:
                this.client.delete(*keys)
        else:
            this.client.flushdb()
        return True

    def remainingSeconds(this, key: str) -> int | None:
        ttl = this.client.ttl(this.prefix + key)
        return ttl if ttl > 0 else None

    def lock(this, name: str, seconds: int = 0, owner: str | None = None) -> Lock:
        return _RedisLock(this, name, seconds, owner)


# Null ---------------------------------------------------------------------------------------------------

class NullStore(ArrayStore):
    def put(this, key: str, value: Any, seconds: int | None) -> bool:
        return False

    def get(this, key: str) -> Any:
        return None

    def increment(this, key: str, amount: int = 1) -> int:
        return amount


__all__ = ["ArrayStore", "DatabaseStore", "FileStore", "Lock", "LockTimeoutException", "NullStore", "RedisStore", "Store"]
