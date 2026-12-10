"""More disk drivers: ftp (the standard library's ftplib), sftp (paramiko, optional), scoped disks
and read-only disks. config/filesystems.py:

    'ftp': {'driver': 'ftp', 'host': env('FTP_HOST'), 'username': env('FTP_USERNAME'),
            'password': env('FTP_PASSWORD'), 'port': 21, 'root': '/uploads', 'ssl': False, 'passive': True},
    'sftp': {'driver': 'sftp', 'host': env('SFTP_HOST'), 'username': env('SFTP_USERNAME'),
             'password': env('SFTP_PASSWORD'), 'privateKey': env('SFTP_PRIVATE_KEY'), 'port': 22, 'root': '/var/www'},
    'avatars': {'driver': 'scoped', 'disk': 's3', 'prefix': 'path/to/avatars'},
    'archive': {'driver': 'local', 'root': storage_path('archive'), 'read-only': True},

sftp needs paramiko: pip install "venom-framework[sftp]".
"""

from __future__ import annotations

import datetime as dt
import ftplib
import io
import posixpath
import stat as statModule
from typing import Any, Callable

from venom.storage import Disk, FileNotFoundException, UnableToWriteFile, _normalize


class DelegatingDisk(Disk):
    """A disk that hands every call to another disk, after changing the path."""

    def __init__(this, inner: Disk, config: dict[str, Any] | None = None) -> None:
        super().__init__(config or inner.config)
        this.inner = inner

    def mapPath(this, path: str) -> str:
        return path

    def unmapPath(this, path: str) -> str:
        return path

    def exists(this, path: str) -> bool:
        return this.inner.exists(this.mapPath(path))

    def fileExists(this, path: str) -> bool:
        return this.inner.fileExists(this.mapPath(path))

    def directoryExists(this, path: str) -> bool:
        return this.inner.directoryExists(this.mapPath(path))

    def get(this, path: str) -> bytes | None:
        return this.inner.get(this.mapPath(path))

    def size(this, path: str) -> int:
        return this.inner.size(this.mapPath(path))

    def lastModified(this, path: str) -> int:
        return this.inner.lastModified(this.mapPath(path))

    def mimeType(this, path: str) -> str | None:
        return this.inner.mimeType(this.mapPath(path))

    def write(this, path: str, data: bytes, options: dict[str, Any]) -> bool:
        return this.inner.write(this.mapPath(path), data, options)

    def deleteOne(this, path: str) -> bool:
        return this.inner.deleteOne(this.mapPath(path))

    def copy(this, source: str, target: str) -> bool:
        return this.inner.copy(this.mapPath(source), this.mapPath(target))

    def move(this, source: str, target: str) -> bool:
        return this.inner.move(this.mapPath(source), this.mapPath(target))

    def getVisibility(this, path: str) -> str:
        return this.inner.getVisibility(this.mapPath(path))

    def setVisibility(this, path: str, visibility: str) -> bool:
        return this.inner.setVisibility(this.mapPath(path), visibility)

    def files(this, directory: str = "", recursive: bool = False) -> list[str]:
        return [this.unmapPath(item) for item in this.inner.files(this.mapPath(directory), recursive)]

    def directories(this, directory: str = "", recursive: bool = False) -> list[str]:
        return [this.unmapPath(item) for item in this.inner.directories(this.mapPath(directory), recursive)]

    def makeDirectory(this, path: str) -> bool:
        return this.inner.makeDirectory(this.mapPath(path))

    def deleteDirectory(this, directory: str) -> bool:
        return this.inner.deleteDirectory(this.mapPath(directory))

    def url(this, path: str) -> str:
        return this.inner.url(this.mapPath(path))

    def temporaryUrl(this, path: str, expiration: Any, options: dict[str, Any] | None = None) -> str:
        return this.inner.temporaryUrl(this.mapPath(path), expiration, options)

    def providesTemporaryUrls(this) -> bool:
        return this.inner.providesTemporaryUrls()

    def path(this, path: str = "") -> str:
        return this.inner.path(this.mapPath(path))


class ScopedDisk(DelegatingDisk):
    """Another disk with every path under a prefix: Storage.disk('avatars') writes to s3's avatars/ folder."""

    def __init__(this, inner: Disk, prefix: str, config: dict[str, Any] | None = None) -> None:
        super().__init__(inner, config)
        this.prefix = _normalize(prefix)

    def mapPath(this, path: str) -> str:
        cleaned = _normalize(path) if path else ""
        if not this.prefix:
            return cleaned
        return f"{this.prefix}/{cleaned}" if cleaned else this.prefix

    def unmapPath(this, path: str) -> str:
        if this.prefix and path.startswith(this.prefix + "/"):
            return path[len(this.prefix) + 1:]
        return path


class ReadOnlyDisk(DelegatingDisk):
    """Reads pass through; every write fails, so an archive or a shared mount is never changed by mistake."""

    def _refuse(this, path: str) -> bool:
        if this.throws:
            raise UnableToWriteFile(f"Disk [{this.name}] is read-only: cannot change [{path}].")
        return False

    def write(this, path: str, data: bytes, options: dict[str, Any]) -> bool:
        return this._refuse(path)

    def deleteOne(this, path: str) -> bool:
        return this._refuse(path)

    def copy(this, source: str, target: str) -> bool:
        return this._refuse(target)

    def move(this, source: str, target: str) -> bool:
        return this._refuse(source)

    def setVisibility(this, path: str, visibility: str) -> bool:
        return this._refuse(path)

    def makeDirectory(this, path: str) -> bool:
        return this._refuse(path)

    def deleteDirectory(this, directory: str) -> bool:
        return this._refuse(directory)


# FTP ----------------------------------------------------------------------------------------------------------


class FtpDisk(Disk):
    """A folder on an FTP server, through the standard library. One connection is opened on first use
    and kept; disconnect() closes it. A `connector` callable in the config replaces how it connects."""

    def __init__(this, config: dict[str, Any]) -> None:
        super().__init__(config)
        this.root = "/" + _normalize(config.get("root") or "")
        this._connection: Any = None

    def connection(this) -> Any:
        if this._connection is None:
            connector: Callable[[dict[str, Any]], Any] = this.config.get("connector") or _openFtp
            this._connection = connector(this.config)
        return this._connection

    def disconnect(this) -> None:
        if this._connection is not None:
            try:
                this._connection.quit()
            except Exception:  # noqa: BLE001  (the server may already be gone)
                pass
            this._connection = None

    def _full(this, path: str) -> str:
        cleaned = _normalize(path) if path else ""
        return posixpath.join(this.root, cleaned) if cleaned else this.root

    def _relative(this, full: str) -> str:
        return full[len(this.root):].lstrip("/") if this.root != "/" else full.lstrip("/")

    def fileExists(this, path: str) -> bool:
        try:
            this.connection().size(this._full(path))
            return True
        except ftplib.all_errors:
            return False

    def directoryExists(this, path: str) -> bool:
        connection = this.connection()
        try:
            connection.cwd(this._full(path))
            return True
        except ftplib.all_errors:
            return False
        finally:
            try:
                connection.cwd("/")
            except ftplib.all_errors:
                pass

    def exists(this, path: str) -> bool:
        return this.fileExists(path) or this.directoryExists(path)

    def get(this, path: str) -> bytes | None:
        buffer = io.BytesIO()
        try:
            this.connection().retrbinary(f"RETR {this._full(path)}", buffer.write)
        except ftplib.all_errors:
            if this.throws:
                raise FileNotFoundException(f"File [{path}] does not exist on disk [{this.name}].")
            return None
        return buffer.getvalue()

    def size(this, path: str) -> int:
        return int(this.connection().size(this._full(path)) or 0)

    def lastModified(this, path: str) -> int:
        reply = str(this.connection().voidcmd(f"MDTM {this._full(path)}"))
        stamp = reply.split()[-1][:14]
        return int(dt.datetime.strptime(stamp, "%Y%m%d%H%M%S").replace(tzinfo=dt.timezone.utc).timestamp())

    def _makeDirectories(this, directory: str) -> None:
        connection = this.connection()
        current = ""
        for part in [part for part in directory.split("/") if part]:
            current += "/" + part
            try:
                connection.mkd(current)
            except ftplib.all_errors:
                pass  # it already exists

    def write(this, path: str, data: bytes, options: dict[str, Any]) -> bool:
        full = this._full(path)
        try:
            this._makeDirectories(posixpath.dirname(full))
            this.connection().storbinary(f"STOR {full}", io.BytesIO(data))
        except ftplib.all_errors as error:
            if this.throws:
                raise UnableToWriteFile(f"Unable to write file at [{path}]: {error}") from error
            return False
        return True

    def deleteOne(this, path: str) -> bool:
        try:
            this.connection().delete(this._full(path))
            return True
        except ftplib.all_errors:
            return False

    def move(this, source: str, target: str) -> bool:
        try:
            this._makeDirectories(posixpath.dirname(this._full(target)))
            this.connection().rename(this._full(source), this._full(target))
            return True
        except ftplib.all_errors:
            return False

    def _list(this, directory: str) -> list[tuple[str, bool]]:
        full = this._full(directory)
        try:
            entries = list(this.connection().mlsd(full, facts=["type"]))
        except ftplib.all_errors:
            return []
        return [(posixpath.join(full, name), facts.get("type") == "dir") for name, facts in entries
                if facts.get("type") in ("file", "dir")]

    def _walk(this, directory: str, recursive: bool, wantDirectories: bool) -> list[str]:
        found: list[str] = []
        for full, isDirectory in this._list(directory):
            relative = this._relative(full)
            if isDirectory == wantDirectories:
                found.append(relative)
            if isDirectory and recursive:
                found.extend(this._walk(relative, True, wantDirectories))
        return sorted(found)

    def files(this, directory: str = "", recursive: bool = False) -> list[str]:
        return this._walk(directory, recursive, False)

    def directories(this, directory: str = "", recursive: bool = False) -> list[str]:
        return this._walk(directory, recursive, True)

    def makeDirectory(this, path: str) -> bool:
        this._makeDirectories(this._full(path))
        return True

    def deleteDirectory(this, directory: str) -> bool:
        if not this.directoryExists(directory):
            return False
        for file in this.files(directory, recursive=True):
            this.deleteOne(file)
        for folder in sorted(this.directories(directory, recursive=True), key=len, reverse=True):
            this.connection().rmd(this._full(folder))
        this.connection().rmd(this._full(directory))
        return True


def _openFtp(config: dict[str, Any]) -> Any:
    secure = bool(config.get("ssl", False))
    connection = ftplib.FTP_TLS() if secure else ftplib.FTP()
    connection.connect(str(config.get("host") or "localhost"), int(config.get("port") or 21), timeout=int(config.get("timeout") or 30))
    connection.login(str(config.get("username") or "anonymous"), str(config.get("password") or ""))
    if secure:
        connection.prot_p()
    connection.set_pasv(bool(config.get("passive", True)))
    connection.voidcmd("TYPE I")
    return connection


# SFTP ---------------------------------------------------------------------------------------------------------


class SftpDisk(Disk):
    """A folder on a server over SSH. paramiko is imported on first use, so apps without SFTP never need
    it. A `connector` callable in the config replaces how it connects (it returns an SFTP client)."""

    def __init__(this, config: dict[str, Any]) -> None:
        super().__init__(config)
        this.root = "/" + _normalize(config.get("root") or "")
        this._client: Any = None

    def client(this) -> Any:
        if this._client is None:
            connector: Callable[[dict[str, Any]], Any] = this.config.get("connector") or _openSftp
            this._client = connector(this.config)
        return this._client

    def disconnect(this) -> None:
        if this._client is not None:
            try:
                this._client.close()
            except Exception:  # noqa: BLE001
                pass
            this._client = None

    def _full(this, path: str) -> str:
        cleaned = _normalize(path) if path else ""
        return posixpath.join(this.root, cleaned) if cleaned else this.root

    def _relative(this, full: str) -> str:
        return full[len(this.root):].lstrip("/") if this.root != "/" else full.lstrip("/")

    def _stat(this, path: str) -> Any:
        try:
            return this.client().stat(this._full(path))
        except (IOError, OSError):
            return None

    def exists(this, path: str) -> bool:
        return this._stat(path) is not None

    def fileExists(this, path: str) -> bool:
        found = this._stat(path)
        return found is not None and not statModule.S_ISDIR(found.st_mode or 0)

    def directoryExists(this, path: str) -> bool:
        found = this._stat(path)
        return found is not None and statModule.S_ISDIR(found.st_mode or 0)

    def get(this, path: str) -> bytes | None:
        buffer = io.BytesIO()
        try:
            this.client().getfo(this._full(path), buffer)
        except (IOError, OSError):
            if this.throws:
                raise FileNotFoundException(f"File [{path}] does not exist on disk [{this.name}].")
            return None
        return buffer.getvalue()

    def size(this, path: str) -> int:
        return int(this.client().stat(this._full(path)).st_size or 0)

    def lastModified(this, path: str) -> int:
        return int(this.client().stat(this._full(path)).st_mtime or 0)

    def _makeDirectories(this, directory: str) -> None:
        client = this.client()
        current = ""
        for part in [part for part in directory.split("/") if part]:
            current += "/" + part
            try:
                client.stat(current)
            except (IOError, OSError):
                client.mkdir(current)

    def write(this, path: str, data: bytes, options: dict[str, Any]) -> bool:
        full = this._full(path)
        try:
            this._makeDirectories(posixpath.dirname(full))
            this.client().putfo(io.BytesIO(data), full)
            visibility = options.get("visibility")
            if visibility:
                this.setVisibility(path, visibility)
        except (IOError, OSError) as error:
            if this.throws:
                raise UnableToWriteFile(f"Unable to write file at [{path}]: {error}") from error
            return False
        return True

    def deleteOne(this, path: str) -> bool:
        try:
            this.client().remove(this._full(path))
            return True
        except (IOError, OSError):
            return False

    def move(this, source: str, target: str) -> bool:
        try:
            this._makeDirectories(posixpath.dirname(this._full(target)))
            this.client().rename(this._full(source), this._full(target))
            return True
        except (IOError, OSError):
            return False

    def setVisibility(this, path: str, visibility: str) -> bool:
        permissions = this.config.get("permissions") or {}
        mode = (permissions.get("file") or {}).get(visibility, 0o644 if visibility == "public" else 0o600)
        try:
            this.client().chmod(this._full(path), mode)
            return True
        except (IOError, OSError):
            return False

    def _walk(this, directory: str, recursive: bool, wantDirectories: bool) -> list[str]:
        full = this._full(directory)
        try:
            entries = this.client().listdir_attr(full)
        except (IOError, OSError):
            return []
        found: list[str] = []
        for entry in entries:
            relative = this._relative(posixpath.join(full, entry.filename))
            isDirectory = statModule.S_ISDIR(entry.st_mode or 0)
            if isDirectory == wantDirectories:
                found.append(relative)
            if isDirectory and recursive:
                found.extend(this._walk(relative, True, wantDirectories))
        return sorted(found)

    def files(this, directory: str = "", recursive: bool = False) -> list[str]:
        return this._walk(directory, recursive, False)

    def directories(this, directory: str = "", recursive: bool = False) -> list[str]:
        return this._walk(directory, recursive, True)

    def makeDirectory(this, path: str) -> bool:
        this._makeDirectories(this._full(path))
        return True

    def deleteDirectory(this, directory: str) -> bool:
        if not this.directoryExists(directory):
            return False
        for file in this.files(directory, recursive=True):
            this.deleteOne(file)
        for folder in sorted(this.directories(directory, recursive=True), key=len, reverse=True):
            this.client().rmdir(this._full(folder))
        this.client().rmdir(this._full(directory))
        return True


def _openSftp(config: dict[str, Any]) -> Any:
    try:
        import paramiko
    except ImportError as error:
        raise ImportError("The sftp disk needs paramiko. Install it with: pip install \"venom-framework[sftp]\"") from error
    transport = paramiko.Transport((str(config.get("host") or "localhost"), int(config.get("port") or 22)))
    key = None
    privateKey = config.get("privateKey")
    if privateKey:
        key = _loadPrivateKey(paramiko, str(privateKey), config.get("passphrase"))
    transport.connect(username=config.get("username"), password=config.get("password"), pkey=key)
    return paramiko.SFTPClient.from_transport(transport)


def _loadPrivateKey(paramiko: Any, source: str, passphrase: Any) -> Any:
    """An Ed25519, ECDSA or RSA key, given as the key text or a path to its file."""
    keyClasses = [getattr(paramiko, name) for name in ("Ed25519Key", "ECDSAKey", "RSAKey") if hasattr(paramiko, name)]
    lastError: Exception | None = None
    for keyClass in keyClasses:
        try:
            if "PRIVATE KEY" in source:
                return keyClass.from_private_key(io.StringIO(source), password=passphrase)
            return keyClass.from_private_key_file(source, password=passphrase)
        except paramiko.SSHException as error:
            lastError = error
    raise ValueError(f"The sftp disk could not read its privateKey as an Ed25519, ECDSA or RSA key: {lastError}")


__all__ = ["DelegatingDisk", "FtpDisk", "ReadOnlyDisk", "ScopedDisk", "SftpDisk"]
