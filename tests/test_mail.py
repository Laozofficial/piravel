"""Mail through the kernel: mailables, markdown mail, every transport, Mail.fake and make:mail."""

import base64
import email
from email import policy
import json
import re
import socketserver
import threading

from starlette.testclient import TestClient

from piravel.foundation.application import Application
from piravel.mail import transports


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


def useMail(project, default="array", extra=""):
    write(project, "config/mail.py", f"""
from piravel import env
config = {{
    'default': '{default}',
    'mailers': {{
        'array': {{'transport': 'array'}},
        'log': {{'transport': 'log', 'path': 'storage/logs/mail.log'}},
        {extra}
    }},
    'from': {{'address': 'hello@testbed.test', 'name': 'Testbed'}},
    'markdown': {{'theme': 'default', 'paths': []}},
}}
""")


def arrayMessages():
    from piravel.mail import Mail

    return Mail.mailer("array").transport().messages()


def parsed(message):
    return email.message_from_bytes(message.toBytes(), policy=policy.default)


# Mailables ----------------------------------------------------------------------------------------------

def test_a_mailable_builds_a_full_mime_message(project):
    useMail(project)
    write(project, "resources/views/emails/shipped.blade.html",
          "<h1>Order {{ $order['id'] }}</h1><img src=\"{{ $message->embed($logo) }}\"><p>{{ $note }}</p>")
    write(project, "resources/views/emails/shipped_text.blade.html", "Order {{ $order['id'] }} shipped")
    write(project, "storage/app/private/invoice.txt", "INVOICE")
    write(project, "logo.png", "PNG")
    write(project, "app/Mail/__init__.py", "")
    write(project, "app/Mail/OrderShipped.py", """
from piravel import Attachment, Content, Envelope, Headers, Mailable


class OrderShipped(Mailable):
    def __init__(this, order, logo):
        this.order = order
        this.logo = logo

    def envelope(this):
        return Envelope(subject='Your order has shipped', cc='ops@testbed.test', replyTo=[{'email': 'help@testbed.test', 'name': 'Help'}],
                        tags=['shipment'], metadata={'order_id': this.order['id']}, using=[lambda message: message.priority(1)])

    def content(this):
        return Content(view='emails.shipped', text='emails.shipped_text', with_={'note': 'Thanks & enjoy'})

    def attachments(this):
        return [Attachment.fromStorage('invoice.txt').as_('invoice-7.txt').withMime('text/plain'),
                Attachment.fromData(b'%PDF', 'label.pdf').withMime('application/pdf')]

    def headers(this):
        return Headers(messageId='order-7@testbed.test', references=['thread-1@testbed.test'], text={'X-Custom-Header': 'yes'})
""")
    write(project, "routes/web.py", """
from piravel import Mail, Route
from piravel.support.project import basePath
from app.Mail.OrderShipped import OrderShipped

def ship(request):
    Mail.to('ada@example.com', 'Ada Lovelace').bcc('audit@testbed.test').send(OrderShipped({'id': 7}, basePath() / 'logo.png'))
    return 'sent'

Route.get('/ship', ship)
""")
    assert client(project).get("/ship").text == "sent"
    messages = arrayMessages()
    assert len(messages) == 1
    message = messages[0]
    mime = parsed(message)
    assert mime["From"] == "Testbed <hello@testbed.test>"
    assert mime["To"] == "Ada Lovelace <ada@example.com>"
    assert mime["Cc"] == "ops@testbed.test"
    assert "Bcc" not in mime and "audit@testbed.test" in [address.email for address in message.recipients()]
    assert mime["Reply-To"] == "Help <help@testbed.test>"
    assert mime["Subject"] == "Your order has shipped"
    assert mime["Message-ID"] == "<order-7@testbed.test>"
    assert mime["References"] == "<thread-1@testbed.test>"
    assert mime["X-Custom-Header"] == "yes"
    assert mime["X-Tag"] == "shipment"
    assert mime["X-Metadata-order_id"] == "7"
    assert mime["X-Priority"].startswith("1")
    html = mime.get_body(preferencelist=("html",)).get_content()
    text = mime.get_body(preferencelist=("plain",)).get_content()
    assert "<h1>Order 7</h1>" in html and 'src="cid:' in html and "Thanks &amp; enjoy" in html
    assert text.strip() == "Order 7 shipped"
    attachments = {part.get_filename(): part for part in mime.iter_attachments()}
    assert attachments["invoice-7.txt"].get_content() == "INVOICE"
    assert attachments["label.pdf"].get_content_type() == "application/pdf"
    related = [part for part in mime.walk() if part.get("Content-ID")]
    assert related and related[0].get_content_type() == "image/png"


def test_the_classic_build_style_and_closure_sends(project):
    useMail(project)
    write(project, "resources/views/emails/plain.blade.html", "<p>Hello {{ $name }}</p>")
    write(project, "routes/web.py", """
from piravel import Mail, Mailable, Route

class Welcome(Mailable):
    def __init__(this, name):
        this.name = name

    def build(this):
        return this.subject('Welcome aboard').view('emails.plain').replyTo('team@testbed.test').tag('welcome').attachData('a,b', 'rows.csv', mime='text/csv')

def go(request):
    Mail.to([{'email': 'one@example.com'}, 'Two <two@example.com>']).send(Welcome('Grace'))
    Mail.send('emails.plain', {'name': 'Linus'}, lambda message: message.to('three@example.com').subject('Closure').from_('custom@testbed.test', 'Custom'))
    Mail.raw('just text', lambda message: message.to('four@example.com').subject('Raw'))
    Mail.html('<b>bold</b>', lambda message: message.to('five@example.com').subject('Html'))
    return 'ok'

Route.get('/go', go)
""")
    assert client(project).get("/go").text == "ok"
    first, closure, raw, html = arrayMessages()
    assert parsed(first)["To"] == "one@example.com, Two <two@example.com>"
    assert parsed(first)["Subject"] == "Welcome aboard" and parsed(first)["Reply-To"] == "team@testbed.test"
    assert "<p>Hello Grace</p>" in first.getHtmlBody()
    assert first.getAttachments()[0].name() == "rows.csv" and first.getAttachments()[0].mimeType() == "text/csv"
    assert parsed(closure)["From"] == "Custom <custom@testbed.test>" and "<p>Hello Linus</p>" in closure.getHtmlBody()
    assert raw.getTextBody() == "just text" and raw.getHtmlBody() is None
    assert html.getHtmlBody() == "<b>bold</b>"


def test_markdown_mail_renders_html_with_inlined_styles_and_a_text_version(project):
    useMail(project)
    write(project, "resources/views/mail/orders/shipped.blade.html", """<x-mail::message>
# Order Shipped

Your order **{{ $order }}** has shipped!

<x-mail::button :url="$url" color="success">
View Order
</x-mail::button>

<x-mail::panel>
Delivery takes 2 to 3 days.
</x-mail::panel>

<x-mail::table>
| Item | Qty |
|:-----|----:|
| Lamp | 2 |
</x-mail::table>

Thanks,<br>
{{ config('app.name') }}

<x-slot:subcopy>
If the button does not work, copy this link: {{ $url }}
</x-slot:subcopy>
</x-mail::message>
""")
    write(project, "routes/web.py", """
from piravel import Content, Envelope, Mail, Mailable, Route

class Shipped(Mailable):
    def __init__(this, order):
        this.order = order

    def envelope(this):
        return Envelope(subject='Shipped')

    def content(this):
        return Content(markdown='mail.orders.shipped', with_={'url': 'https://shop.test/orders/9'})

Route.get('/go', lambda: Mail.to('ada@example.com').send(Shipped(9)) and 'ok')
Route.get('/preview', lambda: Shipped(9).render())
""")
    http = client(project)
    assert http.get("/go").text == "ok"
    message = arrayMessages()[0]
    html = message.getHtmlBody()
    text = message.getTextBody()
    assert "<h1" in html and "Order Shipped" in html
    assert "<strong>9</strong>" in html
    assert 'href="https://shop.test/orders/9"' in html and "button-success" in html
    assert 'class="button button-success"' in html and "background-color: #48bb78" in html
    assert "Delivery takes 2 to 3 days." in html and "panel-content" in html
    assert re.search(r'<td align="right" style="[^"]*font-size: 15px[^"]*">2</td>', html)
    assert "copy this link" in html
    assert "Testbed" in html
    assert 'style="' in html and "font-family" in html
    assert "View Order: https://shop.test/orders/9" in text
    assert "# Order Shipped" in text and "<x-mail" not in text and "<table" not in text
    assert "copy this link: https://shop.test/orders/9" in text
    preview = http.get("/preview").text
    assert "Order Shipped" in preview


def test_published_components_and_themes_override_the_defaults(project, console):
    useMail(project)
    code, out, err = run(console, "mail:publish")
    assert code == 0, err
    assert (project / "resources/views/vendor/mail/html/components/mail/button.blade.html").exists()
    write(project, "resources/views/vendor/mail/html/themes/brand.css", ".button { background-color: #ff0000; }")
    write(project, "resources/views/vendor/mail/text/components/mail/button.blade.html", "@props(['url'])\n>> {{ $slot }} ({{ $url }})")
    write(project, "config/mail.py", """
config = {
    'default': 'array',
    'mailers': {'array': {'transport': 'array'}},
    'from': {'address': 'hello@testbed.test', 'name': 'Testbed'},
    'markdown': {'theme': 'brand', 'paths': ['resources/views/vendor/mail']},
}
""")
    write(project, "resources/views/mail/hi.blade.html", "<x-mail::message>\nHi\n\n<x-mail::button :url=\"'https://x.test'\">Go</x-mail::button>\n</x-mail::message>\n")
    write(project, "routes/web.py", """
from piravel import Content, Mail, Mailable, Route

class Hi(Mailable):
    def content(this):
        return Content(markdown='mail.hi')

Route.get('/go', lambda: Mail.to('a@example.com').send(Hi()) and 'ok')
""")
    assert client(project).get("/go").text == "ok"
    message = arrayMessages()[0]
    assert "background-color: #ff0000" in message.getHtmlBody()
    assert ">> Go (https://x.test)" in message.getTextBody()


# Mailers and transports -----------------------------------------------------------------------------------

def test_log_mailer_always_to_and_sending_hooks(project):
    useMail(project, default="log")
    write(project, "routes/web.py", """
from piravel import Mail, Route

def go(request):
    Mail.alwaysTo('dev@testbed.test')
    seen = []
    Mail.sending(lambda message, mailable: seen.append(message.getSubject()))
    Mail.raw('hello', lambda message: message.to('real@example.com').cc('boss@example.com').subject('Logged'))
    return {'seen': seen}

Route.get('/go', go)
""")
    assert client(project).get("/go").json() == {"seen": ["Logged"]}
    log = (project / "storage/logs/mail.log").read_text(encoding="utf-8")
    assert "testing.DEBUG" in log and "Subject: Logged" in log
    assert "To: dev@testbed.test" in log and "X-To: real@example.com" in log and "boss@example.com" not in log.split("X-To")[0]


def test_your_own_transport_plugs_in_with_extend_and_failover_moves_on(project):
    useMail(project, default="pigeon", extra="""
        'pigeon': {'transport': 'pigeon', 'loft': 'roof'},
        'broken': {'transport': 'broken'},
        'safe': {'transport': 'failover', 'mailers': ['broken', 'array']},
        'turns': {'transport': 'roundrobin', 'mailers': ['array', 'pigeon']},
    """)
    write(project, "routes/web.py", """
from piravel import Mail, Route
from piravel.mail import SentMessage, Transport, TransportException

DELIVERED = []

class PigeonTransport(Transport):
    def __init__(this, config):
        this.loft = config['loft']

    def send(this, message):
        DELIVERED.append((this.loft, message.getSubject()))
        return SentMessage(message, 'pigeon-' + str(len(DELIVERED)))

class BrokenTransport(Transport):
    def send(this, message):
        raise TransportException('no wings')

Mail.extend('pigeon', lambda config: PigeonTransport(config))
Mail.extend('broken', lambda config: BrokenTransport())

def go(request):
    sent = Mail.raw('coo', lambda message: message.to('a@example.com').subject('By pigeon'))
    Mail.mailer('safe').raw('fallback', lambda message: message.to('a@example.com').subject('Failover'))
    Mail.mailer('turns').raw('one', lambda message: message.to('a@example.com').subject('Turn 1'))
    Mail.mailer('turns').raw('two', lambda message: message.to('a@example.com').subject('Turn 2'))
    return {'id': sent.getMessageId(), 'delivered': DELIVERED}

Route.get('/go', go)
""")
    data = client(project).get("/go").json()
    assert data["id"] == "pigeon-1"
    assert data["delivered"] == [["roof", "By pigeon"], ["roof", "Turn 2"]]
    subjects = [message.getSubject() for message in arrayMessages()]
    assert subjects == ["Failover", "Turn 1"]


class _SmtpHandler(socketserver.StreamRequestHandler):
    def handle(this):
        this.wfile.write(b"220 testbed ESMTP\r\n")
        while True:
            line = this.rfile.readline()
            if not line:
                return
            command = line.decode(errors="replace").strip()
            verb = command.split(" ")[0].upper()
            if verb == "EHLO":
                this.wfile.write(b"250-testbed\r\n250-AUTH PLAIN LOGIN\r\n250 OK\r\n")
            elif verb == "HELO":
                this.wfile.write(b"250 testbed\r\n")
            elif verb == "AUTH":
                this.server.auth.append(command)
                this.wfile.write(b"235 Authentication successful\r\n")
            elif verb in ("MAIL", "RCPT"):
                this.server.envelope.append(command)
                this.wfile.write(b"250 OK\r\n")
            elif verb == "DATA":
                this.wfile.write(b"354 End data with <CR><LF>.<CR><LF>\r\n")
                data = b""
                while not data.endswith(b"\r\n.\r\n"):
                    data += this.rfile.readline()
                this.server.messages.append(data[:-5])
                this.wfile.write(b"250 OK queued\r\n")
            elif verb == "QUIT":
                this.wfile.write(b"221 Bye\r\n")
                return
            else:
                this.wfile.write(b"250 OK\r\n")


def test_smtp_transport_delivers_to_a_real_smtp_server(project):
    server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), _SmtpHandler)
    server.messages, server.envelope, server.auth = [], [], []
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        port = server.server_address[1]
        useMail(project, default="smtp", extra=f"""
        'smtp': {{'transport': 'smtp', 'host': '127.0.0.1', 'port': {port}, 'encryption': None, 'username': 'user', 'password': 'secret'}},
        """)
        write(project, "routes/web.py", """
from piravel import Mail, Route
Route.get('/go', lambda: Mail.raw('over the wire', lambda message: message.to('ada@example.com').bcc('hidden@example.com').subject('SMTP')) and 'ok')
""")
        assert client(project).get("/go").text == "ok"
    finally:
        server.shutdown()
        server.server_close()
    assert server.auth and server.auth[0].startswith("AUTH")
    assert any(entry.upper().startswith("MAIL FROM:<HELLO@TESTBED.TEST>") for entry in server.envelope)
    assert any("hidden@example.com" in entry for entry in server.envelope)
    received = email.message_from_bytes(server.messages[0], policy=policy.default)
    assert received["Subject"] == "SMTP" and "Bcc" not in received and received.get_content().strip() == "over the wire"


def test_http_transports_send_what_each_provider_expects(project, monkeypatch):
    requests = []

    def fakeSend(request):
        requests.append(request)
        body = {"MessageID": "pm-1", "id": "<mg-1@mailgun>", "MessageId": "ses-1"}
        return transports.HttpResponse(200, json.dumps(body).encode())

    monkeypatch.setattr(transports, "sendHttp", fakeSend)
    useMail(project, extra="""
        'postmark': {'transport': 'postmark', 'token': 'pm-token', 'message_stream_id': 'outbound'},
        'resend': {'transport': 'resend', 'key': 're_key'},
        'mailgun': {'transport': 'mailgun', 'domain': 'mg.testbed.test', 'secret': 'mg-key', 'endpoint': 'api.eu.mailgun.net'},
        'ses': {'transport': 'ses', 'key': 'AKIA', 'secret': 'shh', 'region': 'eu-west-1'},
    """)
    write(project, "routes/web.py", """
from piravel import Mail, Route

def go(request):
    ids = {}
    for name in ('postmark', 'resend', 'mailgun', 'ses'):
        sent = Mail.mailer(name).html('<p>hi</p>', lambda message: message.to('ada@example.com', 'Ada').subject('Via ' + name)
                                       .tag('billing').metadata('invoice', '12').attachData(b'csv', 'r.csv', mime='text/csv'))
        ids[name] = sent.getMessageId()
    return ids

Route.get('/go', go)
""")
    ids = client(project).get("/go").json()
    assert ids["postmark"] == "pm-1" and ids["mailgun"] == "mg-1@mailgun" and ids["ses"] == "ses-1"
    postmark, resend, mailgun, ses = requests
    assert postmark.url == "https://api.postmarkapp.com/email" and postmark.headers["X-Postmark-Server-Token"] == "pm-token"
    payload = postmark.json()
    assert payload["To"] == "Ada <ada@example.com>" and payload["HtmlBody"] == "<p>hi</p>" and payload["Tag"] == "billing"
    assert payload["Metadata"] == {"invoice": "12"} and payload["MessageStream"] == "outbound"
    assert payload["Attachments"][0]["Name"] == "r.csv" and base64.b64decode(payload["Attachments"][0]["Content"]) == b"csv"
    assert resend.url == "https://api.resend.com/emails" and resend.headers["Authorization"] == "Bearer re_key"
    assert resend.json()["to"] == ["Ada <ada@example.com>"] and {"name": "tag", "value": "billing"} in resend.json()["tags"]
    assert mailgun.url == "https://api.eu.mailgun.net/v3/mg.testbed.test/messages.mime"
    assert mailgun.headers["Authorization"] == "Basic " + base64.b64encode(b"api:mg-key").decode()
    assert b'name="o:tag"\r\n\r\nbilling' in mailgun.body and b'name="v:invoice"' in mailgun.body and b"Subject: Via mailgun" in mailgun.body
    assert ses.url == "https://email.eu-west-1.amazonaws.com/v2/email/outbound-emails"
    assert ses.headers["Authorization"].startswith("AWS4-HMAC-SHA256 Credential=AKIA/") and "eu-west-1/ses/aws4_request" in ses.headers["Authorization"]
    sesPayload = ses.json()
    assert sesPayload["Destination"]["ToAddresses"] == ["ada@example.com"]
    assert b"Subject: Via ses" in base64.b64decode(sesPayload["Content"]["Raw"]["Data"])
    assert {"Name": "tag", "Value": "billing"} in sesPayload["EmailTags"]


# Testing helpers --------------------------------------------------------------------------------------------

def test_mail_fake_records_instead_of_sending(project):
    useMail(project)
    write(project, "resources/views/emails/plain.blade.html", "<p>Hello {{ $name }}</p>")
    write(project, "routes/web.py", """
from piravel import Content, Envelope, Mail, Mailable, Route

class Welcome(Mailable):
    def __init__(this, name):
        this.name = name

    def envelope(this):
        return Envelope(subject='Welcome ' + this.name)

    def content(this):
        return Content(view='emails.plain')

class Digest(Mailable):
    def content(this):
        return Content(html='<p>digest</p>')

def go(request):
    fake = Mail.fake()
    Mail.to('ada@example.com').send(Welcome('Ada'))
    Mail.to('bob@example.com').cc('ops@example.com').queue(Welcome('Bob'))
    Mail.assertSent(Welcome, lambda mail: mail.hasTo('ada@example.com') and mail.hasSubject('Welcome Ada'))
    Mail.assertSent(Welcome, 1)
    Mail.assertQueued(Welcome, lambda mail: mail.hasCc('ops@example.com'))
    Mail.assertNotSent(Digest)
    Mail.assertNothingQueued if False else None
    Mail.assertOutgoingCount(2)
    Mail.assertSentTo('ada@example.com', Welcome)
    failed = None
    try:
        Mail.assertNothingSent()
    except AssertionError as error:
        failed = str(error)
    mailable = fake.sent(Welcome)[0]
    mailable.assertSeeInHtml('Hello Ada').assertDontSeeInHtml('Bob').assertHasSubject('Welcome Ada').assertHasTo('ada@example.com')
    Mail.restore()
    Mail.to('c@example.com').send(Digest())
    return {'failed': failed, 'real': len(Mail.mailer('array').transport().messages())}

Route.get('/go', go)
""")
    data = client(project).get("/go").json()
    assert "Welcome" in data["failed"] and data["real"] == 1


def test_make_mail_scaffolds_a_markdown_mailable_that_sends(project, console):
    useMail(project)
    code, out, err = run(console, "make:mail", "InvoicePaid", "--markdown=mail.invoices.paid")
    assert code == 0, err
    assert (project / "app/Mail/InvoicePaid.py").exists()
    assert (project / "resources/views/mail/invoices/paid.blade.html").exists()
    source = (project / "app/Mail/InvoicePaid.py").read_text(encoding="utf-8")
    assert "Content(markdown='mail.invoices.paid')" in source and "subject='Invoice Paid'" in source
    code, out, err = run(console, "make:mail", "Plain")
    assert code == 0 and (project / "app/Mail/Plain.py").exists()
    write(project, "routes/web.py", """
from piravel import Mail, Route
from app.Mail import InvoicePaid
Route.get('/go', lambda: Mail.to('ada@example.com').send(InvoicePaid()) and 'ok')
""")
    assert client(project).get("/go").text == "ok"
    message = arrayMessages()[0]
    assert parsed(message)["Subject"] == "Invoice Paid"
    assert "Introduction" in message.getHtmlBody() and "Button Text" in message.getTextBody()
