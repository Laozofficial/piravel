"""Storage: local disks, the public disk served by the app, uploads stored through disks, Storage.fake,
the S3 driver against a recorded HTTP exchange, mail attachments from a disk, storage:link."""

import io
import re
import urllib.parse

from starlette.testclient import TestClient

from piravel.foundation.application import Application
from piravel.mail.transports import HttpResponse


def run(console, *argv):
    app, stdout, stderr = console
    code = app.run(list(argv))
    return code, stdout.getvalue(), stderr.getvalue()


def write(project, relativePath, content):
    path = project / relativePath
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def client(project, **options):
    options.setdefault("raise_server_exceptions", True)
    return TestClient(Application(project).asgi(), **options)


def test_local_disks_cover_the_filesystem_contract(project):
    write(project, "routes/web.py", """
import json
from piravel import Route, Storage

def go(request):
    disk = Storage.disk()
    out = {}
    out['put'] = disk.put('notes/hello.txt', 'hello')
    out['get'] = disk.getString('notes/hello.txt')
    out['exists'] = [disk.exists('notes/hello.txt'), disk.missing('nope.txt'), disk.directoryExists('notes'), disk.fileExists('notes')]
    disk.put('notes/data.json', json.dumps({'a': 1}))
    out['json'] = disk.json('notes/data.json')
    disk.prepend('notes/hello.txt', 'first')
    disk.append('notes/hello.txt', 'last')
    out['lines'] = disk.getString('notes/hello.txt').split('\\n')
    out['size'] = disk.size('notes/data.json')
    out['copy'] = [disk.copy('notes/hello.txt', 'copies/hello.txt'), disk.exists('copies/hello.txt')]
    out['move'] = [disk.move('copies/hello.txt', 'moved/hello.txt'), disk.exists('copies/hello.txt'), disk.exists('moved/hello.txt')]
    out['files'] = disk.files('notes')
    out['all_files'] = disk.allFiles()
    out['dirs'] = disk.directories()
    disk.makeDirectory('empty/inner')
    out['all_dirs'] = disk.allDirectories()
    out['delete'] = [disk.delete('notes/data.json'), disk.delete(['moved/hello.txt', 'missing.txt'])]
    out['delete_dir'] = [disk.deleteDirectory('empty'), disk.directoryExists('empty')]
    out['mime'] = disk.mimeType('notes/hello.txt')
    out['checksum'] = disk.checksum('notes/hello.txt')
    out['path'] = disk.path('notes/hello.txt').replace('\\\\', '/')
    out['stream'] = disk.readStream('notes/hello.txt').read().decode()
    out['missing_get'] = disk.get('nothing/here.txt')
    out['default_name'] = disk.name
    out['facade'] = [Storage.put('direct.txt', b'bytes'), Storage.get('direct.txt').decode(), Storage.missing('x')]
    out['build'] = Storage.build({'driver': 'local', 'root': 'storage/elsewhere'}).put('a.txt', 'x')
    out['public_url'] = Storage.disk('public').url('avatars/1.png')
    return out

Route.get('/go', go)
Route.get('/download', lambda: Storage.download('notes/hello.txt', 'renamed.txt'))
Route.get('/inline', lambda: Storage.response('notes/hello.txt'))
""")
    http = client(project)
    out = http.get("/go").json()
    assert out["put"] is True and out["get"] == "hello"
    assert out["exists"] == [True, True, True, False]
    assert out["json"] == {"a": 1} and out["lines"] == ["first", "hello", "last"] and out["size"] == 8
    assert out["copy"] == [True, True] and out["move"] == [True, False, True]
    assert out["files"] == ["notes/data.json", "notes/hello.txt"]
    assert out["all_files"] == ["moved/hello.txt", "notes/data.json", "notes/hello.txt"]
    assert out["dirs"] == ["copies", "moved", "notes"] and out["all_dirs"] == ["copies", "empty", "empty/inner", "moved", "notes"]
    assert out["delete"] == [True, False] and out["delete_dir"] == [True, False]
    assert out["mime"] == "text/plain" and len(out["checksum"]) == 32
    assert out["path"].endswith("/storage/app/private/notes/hello.txt")
    assert out["stream"] == "first\nhello\nlast" and out["missing_get"] is None
    assert out["default_name"] == "local" and out["facade"] == [True, "bytes", True]
    assert out["build"] is True and (project / "storage/elsewhere/a.txt").exists()
    assert out["public_url"] == "http://localhost:8000/storage/avatars/1.png"
    download = http.get("/download")
    assert download.status_code == 200 and download.headers["content-disposition"] == 'attachment; filename="renamed.txt"'
    assert download.text == "first\nhello\nlast"
    assert http.get("/inline").headers["content-disposition"].startswith("inline")


def test_uploads_store_through_disks_and_the_public_disk_is_served(project):
    write(project, "routes/web.py", """
from piravel import Route, Storage

def upload(request):
    file = request.file('avatar')
    hashed = file.store('avatars', 'public')
    named = file.storeAs('avatars', 'me.png', 'public')
    private = file.store('uploads')
    via_disk = Storage.disk('public').putFileAs('direct', file, 'direct.png')
    return {'hashed': hashed, 'named': named, 'private': private, 'via_disk': via_disk,
            'url': Storage.disk('public').url(named), 'public_files': Storage.disk('public').allFiles()}

Route.post('/upload', upload).withoutMiddleware('csrf')
""")
    http = client(project)
    response = http.post("/upload", files={"avatar": ("photo.png", b"\x89PNG\r\n\x1a\nfake", "image/png")})
    assert response.status_code == 200, response.text
    data = response.json()
    assert re.fullmatch(r"avatars/[0-9a-f]{32}\.png", data["hashed"]) and data["named"] == "avatars/me.png"
    assert re.fullmatch(r"uploads/[0-9a-f]{32}\.png", data["private"]) and data["via_disk"] == "direct/direct.png"
    assert (project / "storage/app/public/avatars/me.png").exists() and (project / "storage/app/private" / data["private"]).exists()
    assert data["url"] == "http://localhost:8000/storage/avatars/me.png"
    assert sorted(data["public_files"]) == sorted([data["hashed"], "avatars/me.png", "direct/direct.png"])
    served = http.get("/storage/avatars/me.png")
    assert served.status_code == 200 and served.content.startswith(b"\x89PNG")


def test_storage_fake_and_assertions(project):
    write(project, "routes/web.py", """
from piravel import Route, Storage

def go(request):
    Storage.fake('photos')
    disk = Storage.disk('photos')
    disk.put('a/one.jpg', 'x')
    disk.put('a/two.jpg', 'y')
    disk.assertExists('a/one.jpg').assertExists(['a/one.jpg', 'a/two.jpg']).assertExists('a/two.jpg', 'y')
    disk.assertMissing('a/three.jpg').assertCount('a', 2).assertDirectoryExists('a')
    failures = []
    for check in (lambda: disk.assertMissing('a/one.jpg'), lambda: disk.assertExists('zzz'), lambda: disk.assertExists('a/one.jpg', 'wrong'), lambda: disk.assertCount('a', 1)):
        try:
            check()
            failures.append(False)
        except AssertionError:
            failures.append(True)
    root = disk.path('').replace('\\\\', '/')
    Storage.restore()
    return {'failures': failures, 'root': root, 'default_after': type(Storage.disk('photos')).__name__ if False else 'skipped'}

Route.get('/go', go)
""")
    write(project, "config/filesystems.py", """
config = {'default': 'local', 'disks': {'local': {'driver': 'local', 'root': 'storage/app/private'}, 'photos': {'driver': 's3', 'bucket': 'b'}}}
""")
    data = client(project).get("/go").json()
    assert data["failures"] == [True, True, True, True]
    assert data["root"].endswith("/storage/framework/testing/disks/photos")


def _fakeS3(exchange):
    objects = {}

    def send(request):
        parsed = urllib.parse.urlparse(request.url)
        exchange.append((request.method, parsed.netloc, parsed.path, parsed.query, dict(request.headers)))
        key = urllib.parse.unquote(parsed.path.lstrip("/"))
        if request.method == "PUT":
            if "x-amz-copy-source" in request.headers:
                # Path-style keys in this fake carry the bucket, and so does the copy source header
                source = urllib.parse.unquote(request.headers["x-amz-copy-source"].lstrip("/"))
                objects[key] = objects[source]
            elif "acl" in parsed.query:
                pass
            else:
                objects[key] = (request.body, request.headers.get("content-type"))
            return HttpResponse(200, b"")
        if request.method == "HEAD":
            if key in objects:
                return HttpResponse(200, b"", {"Content-Length": str(len(objects[key][0])), "Content-Type": objects[key][1] or ""})
            return HttpResponse(404, b"")
        if request.method == "GET" and "list-type=2" in parsed.query:
            query = dict(urllib.parse.parse_qsl(parsed.query))
            prefix = query.get("prefix", "")
            bucket = parsed.path.strip("/")
            inBucket = {name[len(bucket) + 1:]: value for name, value in objects.items() if name.startswith(bucket + "/")}
            keys = [name for name in sorted(inBucket) if name.startswith(prefix)]
            body = ['<?xml version="1.0"?><ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/"><IsTruncated>false</IsTruncated>']
            seenPrefixes = []
            for name in keys:
                rest = name[len(prefix):]
                if "delimiter" in query and "/" in rest:
                    folder = prefix + rest.split("/")[0] + "/"
                    if folder not in seenPrefixes:
                        seenPrefixes.append(folder)
                    continue
                body.append(f"<Contents><Key>{name}</Key><Size>{len(inBucket[name][0])}</Size></Contents>")
            for folder in seenPrefixes:
                body.append(f"<CommonPrefixes><Prefix>{folder}</Prefix></CommonPrefixes>")
            body.append("</ListBucketResult>")
            return HttpResponse(200, "".join(body).encode())
        if request.method == "GET":
            if key in objects:
                return HttpResponse(200, objects[key][0], {"Content-Type": objects[key][1] or ""})
            return HttpResponse(404, b"<Error><Code>NoSuchKey</Code></Error>")
        if request.method == "DELETE":
            objects.pop(key, None)
            return HttpResponse(204, b"")
        return HttpResponse(400, b"")

    return send, objects


def test_s3_disk_signs_requests_and_speaks_the_api(project, monkeypatch):
    import piravel.storage as storage

    exchange = []
    send, objects = _fakeS3(exchange)
    monkeypatch.setattr(storage, "sendHttp", send)
    write(project, "config/filesystems.py", """
config = {'default': 's3', 'disks': {'s3': {'driver': 's3', 'key': 'AKIAEXAMPLE', 'secret': 'secret', 'region': 'eu-west-1', 'bucket': 'my-bucket',
          'root': 'app', 'endpoint': 'http://minio.test:9000', 'use_path_style_endpoint': True}}}
""")
    write(project, "routes/web.py", """
from piravel import Route, Storage

def go(request):
    disk = Storage.disk('s3')
    out = {}
    out['put'] = disk.put('reports/q4.pdf', b'%PDF-1.4 fake', 'public')
    out['exists'] = [disk.exists('reports/q4.pdf'), disk.exists('reports/none.pdf')]
    out['get'] = disk.get('reports/q4.pdf').decode()
    out['size'] = disk.size('reports/q4.pdf')
    out['mime'] = disk.mimeType('reports/q4.pdf')
    disk.put('reports/2025/jan.csv', 'a,b')
    disk.put('notes.txt', 'n')
    out['files'] = disk.files('reports')
    out['all_files'] = disk.allFiles()
    out['dirs'] = disk.directories('reports')
    out['copy'] = [disk.copy('notes.txt', 'copies/notes.txt'), disk.exists('copies/notes.txt')]
    out['delete'] = [disk.delete('notes.txt'), disk.exists('notes.txt')]
    out['url'] = disk.url('reports/q4.pdf')
    out['temporary'] = disk.temporaryUrl('reports/q4.pdf', 600)
    return out

Route.get('/go', go)
""")
    out = client(project).get("/go").json()
    assert out["put"] is True and out["exists"] == [True, False] and out["get"] == "%PDF-1.4 fake"
    assert out["size"] == 13 and out["mime"] == "application/pdf"
    assert out["files"] == ["reports/q4.pdf"] and out["all_files"] == ["notes.txt", "reports/2025/jan.csv", "reports/q4.pdf"]
    assert out["dirs"] == ["reports/2025"]
    assert out["copy"] == [True, True] and out["delete"] == [True, False]
    assert out["url"] == "http://minio.test:9000/my-bucket/app/reports/q4.pdf"
    assert sorted(objects) == ["my-bucket/app/copies/notes.txt", "my-bucket/app/reports/2025/jan.csv", "my-bucket/app/reports/q4.pdf"]
    firstPut = next(entry for entry in exchange if entry[0] == "PUT")
    headers = firstPut[4]
    assert firstPut[1] == "minio.test:9000" and firstPut[2] == "/my-bucket/app/reports/q4.pdf"
    assert headers["x-amz-acl"] == "public-read" and headers["content-type"] == "application/pdf"
    assert headers["Authorization"].startswith("AWS4-HMAC-SHA256 Credential=AKIAEXAMPLE/") and "/eu-west-1/s3/aws4_request" in headers["Authorization"]
    assert "SignedHeaders=content-type;host;x-amz-acl;x-amz-content-sha256;x-amz-date" in headers["Authorization"]
    assert re.search(r"Signature=[0-9a-f]{64}$", headers["Authorization"])
    temporary = urllib.parse.urlparse(out["temporary"])
    query = dict(urllib.parse.parse_qsl(temporary.query))
    assert temporary.path == "/my-bucket/app/reports/q4.pdf" and query["X-Amz-Expires"] == "600"
    assert query["X-Amz-Algorithm"] == "AWS4-HMAC-SHA256" and query["X-Amz-SignedHeaders"] == "host" and len(query["X-Amz-Signature"]) == 64


def test_mail_attachments_come_from_disks_and_storage_link(project, console):
    write(project, "config/mail.py", "config = {'default': 'array', 'mailers': {'array': {'transport': 'array'}}, 'from': {'address': 'hello@example.com', 'name': 'Piravel'}}\n")
    write(project, "routes/web.py", """
from piravel import Attachment, Content, Envelope, Mail, Mailable, Route, Storage

class Report(Mailable):
    def envelope(this):
        return Envelope(subject='Report', to=['ada@example.com'])

    def content(this):
        return Content(htmlString='<p>See attached</p>')

    def attachments(this):
        return [Attachment.fromStorage('reports/q4.csv'), Attachment.fromStorageDisk('public', 'cover.txt').as_('front.txt')]

def go(request):
    Storage.put('reports/q4.csv', 'a,b\\n1,2')
    Storage.disk('public').put('cover.txt', 'cover')
    Mail.send(Report())
    message = Mail.mailer('array').transport().messages()[0]
    return [[attachment.name(), attachment.content().decode()] for attachment in message.getAttachments()]

Route.get('/go', go)
""")
    assert client(project).get("/go").json() == [["q4.csv", "a,b\n1,2"], ["front.txt", "cover"]]
    code, out, err = run(console, "storage:link")
    assert code == 0, err + out
    assert "link has been connected" in out
    link = project / "public" / "storage"
    assert link.exists() and (link / "cover.txt").read_text(encoding="utf-8") == "cover"
    code, out, err = run(console, "storage:link")
    assert "already exists" in out + err
    code, out, err = run(console, "storage:unlink")
    assert code == 0 and "has been deleted" in out
    assert not link.exists() and (project / "storage/app/public/cover.txt").exists()
