"""ftp, sftp, scoped and read-only disks, Storage.build, and the redis session driver, with fake
servers in place of the network."""

import ftplib
import stat as statModule
import types

import pytest


def write(project, relativePath, content):
    path = project / relativePath
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


class FakeFtp:
    """Enough of ftplib.FTP for the disk: files in a dict, folders in a set."""

    def __init__(this):
        this.files = {}
        this.folders = {"/"}
        this.current = "/"

    def size(this, path):
        if path not in this.files:
            raise ftplib.error_perm("550 not found")
        return len(this.files[path])

    def cwd(this, path):
        if path not in this.folders:
            raise ftplib.error_perm("550 no folder")
        this.current = path

    def mkd(this, path):
        if path in this.folders:
            raise ftplib.error_perm("550 exists")
        this.folders.add(path)

    def rmd(this, path):
        this.folders.discard(path)

    def storbinary(this, command, handle):
        this.files[command.split(" ", 1)[1]] = handle.read()

    def retrbinary(this, command, callback):
        path = command.split(" ", 1)[1]
        if path not in this.files:
            raise ftplib.error_perm("550 not found")
        callback(this.files[path])

    def delete(this, path):
        if path not in this.files:
            raise ftplib.error_perm("550 not found")
        del this.files[path]

    def rename(this, source, target):
        this.files[target] = this.files.pop(source)

    def voidcmd(this, command):
        return "213 20261210120000"

    def mlsd(this, path, facts=None):
        prefix = path.rstrip("/") + "/"
        for folder in sorted(this.folders):
            if folder.startswith(prefix) and "/" not in folder[len(prefix):]:
                yield folder[len(prefix):], {"type": "dir"}
        for file in sorted(this.files):
            if file.startswith(prefix) and "/" not in file[len(prefix):]:
                yield file[len(prefix):], {"type": "file"}

    def quit(this):
        pass


class FakeSftp:
    """Enough of paramiko's SFTPClient for the disk."""

    def __init__(this):
        this.files = {}
        this.folders = {"/"}
        this.modes = {}

    def stat(this, path):
        if path in this.folders:
            return types.SimpleNamespace(st_mode=statModule.S_IFDIR | 0o755, st_size=0, st_mtime=0)
        if path in this.files:
            return types.SimpleNamespace(st_mode=statModule.S_IFREG | 0o644, st_size=len(this.files[path]), st_mtime=1700000000)
        raise IOError("no such file")

    def mkdir(this, path):
        this.folders.add(path)

    def rmdir(this, path):
        this.folders.discard(path)

    def putfo(this, handle, path):
        this.files[path] = handle.read()

    def getfo(this, path, handle):
        if path not in this.files:
            raise IOError("no such file")
        handle.write(this.files[path])

    def remove(this, path):
        if path not in this.files:
            raise IOError("no such file")
        del this.files[path]

    def rename(this, source, target):
        this.files[target] = this.files.pop(source)

    def chmod(this, path, mode):
        this.modes[path] = mode

    def listdir_attr(this, path):
        prefix = path.rstrip("/") + "/"
        entries = []
        for name in sorted(this.folders | set(this.files)):
            if name.startswith(prefix) and name != prefix and "/" not in name[len(prefix):]:
                entry = this.stat(name)
                entries.append(types.SimpleNamespace(filename=name[len(prefix):], st_mode=entry.st_mode))
        return entries

    def close(this):
        pass


def exercise(disk):
    assert disk.put("docs/report.txt", "quarterly") is True
    assert disk.exists("docs/report.txt") and disk.fileExists("docs/report.txt") and disk.directoryExists("docs")
    assert disk.getString("docs/report.txt") == "quarterly" and disk.size("docs/report.txt") == 9
    assert disk.lastModified("docs/report.txt") > 0
    disk.put("docs/deep/notes.txt", "n")
    assert disk.files("docs") == ["docs/report.txt"]
    assert disk.allFiles("docs") == ["docs/deep/notes.txt", "docs/report.txt"]
    assert disk.directories("docs") == ["docs/deep"]
    assert disk.move("docs/report.txt", "archive/report.txt") and disk.missing("docs/report.txt")
    assert disk.get("missing.txt") is None
    assert disk.delete("archive/report.txt") and disk.missing("archive/report.txt")
    assert disk.deleteDirectory("docs") and not disk.directoryExists("docs")


def test_ftp_and_sftp_disks_against_fake_servers(project):
    from venom import Storage
    from venom.support.project import bootApplication

    ftpServer, sftpServer = FakeFtp(), FakeSftp()
    ftpServer.folders.add("/uploads")
    sftpServer.folders.add("/var/www")
    write(project, "config/filesystems.py", "config = {'default': 'local', 'disks': {'local': {'driver': 'local', 'root': 'storage/app'}}}\n")
    bootApplication()
    ftp = Storage.build({"driver": "ftp", "host": "ftp.test", "root": "/uploads", "connector": lambda config: ftpServer})
    exercise(ftp)
    assert ftpServer.files == {}
    sftp = Storage.build({"driver": "sftp", "host": "sftp.test", "root": "/var/www", "connector": lambda config: sftpServer})
    exercise(sftp)
    sftp.put("public.txt", "p", "public")
    assert sftpServer.modes["/var/www/public.txt"] == 0o644

    try:
        import paramiko  # noqa: F401
    except ImportError:
        with pytest.raises(ImportError, match=r"venom-framework\[sftp\]"):
            Storage.build({"driver": "sftp", "host": "sftp.test"}).exists("x")


def test_scoped_and_read_only_disks(project):
    from venom import Storage
    from venom.storage import UnableToWriteFile
    from venom.support.project import bootApplication

    write(project, "config/filesystems.py", """
config = {'default': 'local', 'disks': {
    'local': {'driver': 'local', 'root': 'storage/app'},
    'avatars': {'driver': 'scoped', 'disk': 'local', 'prefix': 'users/avatars'},
    'archive': {'driver': 'local', 'root': 'storage/app', 'read-only': True},
    'strict': {'driver': 'local', 'root': 'storage/app', 'read-only': True, 'throw': True},
}}
""")
    bootApplication()
    Storage.disk("avatars").put("1.png", b"png")
    assert (project / "storage/app/users/avatars/1.png").read_bytes() == b"png"
    assert Storage.disk("avatars").files() == ["1.png"] and Storage.disk("avatars").exists("1.png")
    assert Storage.disk("local").exists("users/avatars/1.png")

    archive = Storage.disk("archive")
    assert archive.get("users/avatars/1.png") == b"png"
    assert archive.put("new.txt", "x") is False and archive.delete("users/avatars/1.png") is False
    assert not (project / "storage/app/new.txt").exists() and Storage.disk("local").exists("users/avatars/1.png")
    with pytest.raises(UnableToWriteFile):
        Storage.disk("strict").put("new.txt", "x")

    onDemand = Storage.build(str(project / "storage" / "ondemand"))
    onDemand.put("a.txt", "a")
    assert (project / "storage/ondemand/a.txt").read_text() == "a"
    scoped = Storage.build({"driver": "scoped", "disk": "local", "prefix": "tenants/7"})
    scoped.put("logo.svg", "<svg/>")
    assert Storage.disk("local").exists("tenants/7/logo.svg")


class FakeRedis:
    def __init__(this):
        this.values = {}
        this.expiries = {}

    def get(this, key):
        return this.values.get(key)

    def set(this, key, value, ex=None, **options):
        this.values[key] = value.encode() if isinstance(value, str) else value
        this.expiries[key] = ex
        return True

    def delete(this, *keys):
        for key in keys:
            this.values.pop(key, None)
        return len(keys)


def test_redis_session_driver_keeps_sessions_under_expiring_keys(project, monkeypatch):
    import venom.support.redis as redisSupport
    from venom.session import RedisSessionStore, Session, SessionManager

    fake = FakeRedis()
    asked = []
    monkeypatch.setattr(redisSupport, "redisConnection", lambda name=None: asked.append(name) or fake)
    manager = SessionManager({"driver": "redis", "connection": "sessions", "lifetime": 30}, "Shop App", project, "key")
    store = manager.store()
    assert isinstance(store, RedisSessionStore) and asked == ["sessions"] and manager.store() is store
    session = Session(store).start()
    session.put("cart", [1, 2])
    session.save()
    key = f"shop_app_session:{session.getId()}"
    assert key in fake.values and fake.expiries[key] == 1800
    again = Session(store, session.getId()).start()
    assert again.get("cart") == [1, 2]
    store.destroy(session.getId())
    assert key not in fake.values


def test_sftp_private_keys_of_any_common_type_load():
    import pytest

    paramiko = pytest.importorskip("paramiko")
    pytest.importorskip("cryptography")
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec, ed25519

    from venom.storage.disks import _loadPrivateKey

    ed25519Pem = ed25519.Ed25519PrivateKey.generate().private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.OpenSSH, serialization.NoEncryption()).decode()
    ecdsaPem = ec.generate_private_key(ec.SECP256R1()).private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL, serialization.NoEncryption()).decode()
    assert isinstance(_loadPrivateKey(paramiko, ed25519Pem, None), paramiko.Ed25519Key)
    assert isinstance(_loadPrivateKey(paramiko, ecdsaPem, None), paramiko.ECDSAKey)
