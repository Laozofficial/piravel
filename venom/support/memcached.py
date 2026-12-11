"""A small memcached client over a socket: the text protocol and nothing else, so the cache can
use memcached without a dependency.

    client = MemcachedClient([{'host': '127.0.0.1', 'port': 11211, 'weight': 100}])
    client.set('key', b'value', flags=1, seconds=60)
    client.get('key')                 # (b'value', 1), or None
    client.add('key', b'value')       # False when the key is there already
    client.incr('visits', 1)          # None when the key is missing

With several servers a key always goes to the same one, chosen by a hash of the key.
"""

from __future__ import annotations

import hashlib
import socket
import threading
import time
import zlib
from typing import Any

MAX_KEY_LENGTH = 250
THIRTY_DAYS = 60 * 60 * 24 * 30


class MemcachedError(RuntimeError):
    pass


class _Server:
    def __init__(this, host: str, port: int, timeout: float) -> None:
        this.host = host
        this.port = int(port)
        this.timeout = timeout
        this._socket: socket.socket | None = None
        this._buffer = b""
        this.lock = threading.RLock()

    def connect(this) -> None:
        if this._socket is not None:
            return
        try:
            if this.host.startswith("/"):
                this._socket = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)      # type: ignore[attr-defined]
                this._socket.settimeout(this.timeout)
                this._socket.connect(this.host)
            else:
                this._socket = socket.create_connection((this.host, this.port), timeout=this.timeout)
        except OSError as error:
            this._socket = None
            raise MemcachedError(f"Could not connect to memcached at {this.host}:{this.port}: {error}") from error

    def close(this) -> None:
        if this._socket is not None:
            try:
                this._socket.close()
            finally:
                this._socket = None
                this._buffer = b""

    def send(this, data: bytes) -> None:
        this.connect()
        assert this._socket is not None
        this._socket.sendall(data)

    def readLine(this) -> bytes:
        while b"\r\n" not in this._buffer:
            chunk = this._socket.recv(65536)      # type: ignore[union-attr]
            if not chunk:
                raise OSError("connection closed")
            this._buffer += chunk
        line, _separator, this._buffer = this._buffer.partition(b"\r\n")
        return line

    def readExactly(this, length: int) -> bytes:
        while len(this._buffer) < length + 2:
            chunk = this._socket.recv(65536)      # type: ignore[union-attr]
            if not chunk:
                raise OSError("connection closed")
            this._buffer += chunk
        data, this._buffer = this._buffer[:length], this._buffer[length + 2:]
        return data


class MemcachedClient:
    def __init__(this, servers: list[dict[str, Any]] | None = None, timeout: float = 5.0) -> None:
        servers = servers or [{"host": "127.0.0.1", "port": 11211, "weight": 100}]
        this._servers: list[_Server] = []
        # A server with a larger weight holds a larger share of the keys
        this._ring: list[_Server] = []
        for settings in servers:
            server = _Server(str(settings.get("host") or "127.0.0.1"), int(settings.get("port") or 11211), timeout)
            this._servers.append(server)
            share = max(1, int(settings.get("weight") or 100) // 10)
            this._ring.extend([server] * share)

    @classmethod
    def fromConfig(cls, config: dict[str, Any] | None) -> "MemcachedClient":
        config = config or {}
        servers = config.get("servers")
        if not servers:
            servers = [{"host": config.get("host") or "127.0.0.1", "port": config.get("port") or 11211, "weight": 100}]
        return cls(list(servers), timeout=float(config.get("timeout") or 5))

    @staticmethod
    def safeKey(key: str) -> bytes:
        """Memcached keys are at most 250 bytes with no spaces or control characters: any other
        key is replaced by its hash."""
        encoded = key.encode("utf-8")
        if len(encoded) > MAX_KEY_LENGTH or any(byte <= 32 or byte == 127 for byte in encoded):
            return b"hashed:" + hashlib.sha256(encoded).hexdigest().encode("ascii")
        return encoded

    @staticmethod
    def expiry(seconds: int | None) -> int:
        """Memcached reads a number over thirty days as a date, so long lifetimes are sent as one."""
        if not seconds or seconds <= 0:
            return 0
        return int(seconds) if seconds <= THIRTY_DAYS else int(time.time()) + int(seconds)

    def _serverFor(this, key: bytes) -> _Server:
        if len(this._servers) == 1:
            return this._servers[0]
        return this._ring[zlib.crc32(key) % len(this._ring)]

    def _exchange(this, server: _Server, request: bytes, reader: Any) -> Any:
        with server.lock:
            try:
                server.send(request)
                return reader(server)
            except OSError as error:
                server.close()
                raise MemcachedError(f"Memcached connection lost: {error}") from error

    @staticmethod
    def _status(server: _Server) -> bytes:
        line = server.readLine()
        if line.startswith((b"ERROR", b"CLIENT_ERROR", b"SERVER_ERROR")):
            raise MemcachedError(line.decode("utf-8", "replace"))
        return line

    # Commands ---------------------------------------------------------------------------------------

    def get(this, key: str) -> tuple[bytes, int] | None:
        """The stored bytes and their flags, or None."""
        safe = this.safeKey(key)

        def read(server: _Server) -> tuple[bytes, int] | None:
            found = None
            while True:
                line = this._status(server)
                if line == b"END":
                    return found
                parts = line.split()
                if parts and parts[0] == b"VALUE":
                    found = (server.readExactly(int(parts[3])), int(parts[2]))

        return this._exchange(this._serverFor(safe), b"get " + safe + b"\r\n", read)

    def _store(this, verb: bytes, key: str, value: bytes, flags: int, seconds: int | None) -> bool:
        safe = this.safeKey(key)
        header = b" ".join([verb, safe, str(flags).encode(), str(this.expiry(seconds)).encode(), str(len(value)).encode()])
        return this._exchange(this._serverFor(safe), header + b"\r\n" + value + b"\r\n", this._status) == b"STORED"

    def set(this, key: str, value: bytes, flags: int = 0, seconds: int | None = None) -> bool:
        return this._store(b"set", key, value, flags, seconds)

    def add(this, key: str, value: bytes, flags: int = 0, seconds: int | None = None) -> bool:
        """Store only when the key is not there. This is one step on the server, so it is safe
        when many processes try at once."""
        return this._store(b"add", key, value, flags, seconds)

    def delete(this, key: str) -> bool:
        safe = this.safeKey(key)
        return this._exchange(this._serverFor(safe), b"delete " + safe + b"\r\n", this._status) == b"DELETED"

    def _count(this, verb: bytes, key: str, amount: int) -> int | None:
        safe = this.safeKey(key)
        line = this._exchange(this._serverFor(safe), verb + b" " + safe + b" " + str(int(amount)).encode() + b"\r\n",
                              this._status)
        return None if line == b"NOT_FOUND" else int(line)

    def incr(this, key: str, amount: int = 1) -> int | None:
        """The new number, or None when the key is missing. The stored value must be digits."""
        return this._count(b"incr", key, amount)

    def decr(this, key: str, amount: int = 1) -> int | None:
        """The new number, never below zero, or None when the key is missing."""
        return this._count(b"decr", key, amount)

    def touch(this, key: str, seconds: int | None) -> bool:
        safe = this.safeKey(key)
        request = b"touch " + safe + b" " + str(this.expiry(seconds)).encode() + b"\r\n"
        return this._exchange(this._serverFor(safe), request, this._status) == b"TOUCHED"

    def flushAll(this) -> None:
        for server in this._servers:
            this._exchange(server, b"flush_all\r\n", this._status)

    def version(this) -> str:
        line = this._exchange(this._servers[0], b"version\r\n", this._status)
        return line.decode("utf-8", "replace").removeprefix("VERSION ").strip()

    def close(this) -> None:
        for server in this._servers:
            server.close()
