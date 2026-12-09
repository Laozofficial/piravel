"""Notifications: mail and database channels, on-demand routes, custom channels, queued notifications,
Notification.fake and its assertions, the generators."""

import json

from starlette.testclient import TestClient

from piravel.foundation.application import Application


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


def useProject(project):
    write(project, "config/database.py", """
config = {'default': 'sqlite', 'connections': {'sqlite': {'driver': 'sqlite', 'database': 'database/database.sqlite'}}}
""")
    write(project, "config/mail.py", "config = {'default': 'array', 'mailers': {'array': {'transport': 'array'}}, 'from': {'address': 'hello@example.com', 'name': 'Piravel'}}\n")
    write(project, "config/queue.py", "config = {'default': 'database', 'connections': {'database': {'driver': 'database', 'table': 'jobs'}}, 'failed': {'driver': 'array'}}\n")
    write(project, "database/__init__.py", "")
    write(project, "database/migrations/__init__.py", "")
    write(project, "app/__init__.py", "")
    write(project, "app/Models/__init__.py", "")
    write(project, "app/Models/User.py", """
from piravel import Notifiable
from snakeorm import Model

class User(Model, Notifiable):
    table = 'users'
    fillable = ['name', 'email']
""")
    write(project, "app/Notifications/__init__.py", "")
    write(project, "app/Notifications/InvoicePaid.py", """
from piravel import MailMessage, Notification, ShouldQueue

class InvoicePaid(Notification):
    def __init__(this, amount):
        this.amount = amount

    def via(this, notifiable):
        return ['mail', 'database']

    def toMail(this, notifiable):
        return (MailMessage().subject('Invoice paid').greeting('Hello Ada!')
                .line(f'Your invoice of {this.amount} has been paid.')
                .action('View invoice', 'http://app.test/invoices/7')
                .line('Thank you for using our application!'))

    def toArray(this, notifiable):
        return {'amount': this.amount}

class Welcome(Notification):
    def toMail(this, notifiable):
        return MailMessage().line('Welcome aboard.').error()

class Queued(Notification, ShouldQueue):
    queue = 'notifications'

    def via(this, notifiable):
        return ['database']

    def toArray(this, notifiable):
        return {'queued': True}

class Quiet(Notification):
    def via(this, notifiable):
        return ['mail']

    def shouldSend(this, notifiable, channel):
        return False

    def toMail(this, notifiable):
        return MailMessage().line('never')

class SmsChannel:
    sent = []

    def send(this, notifiable, notification):
        SmsChannel.sent.append([notifiable.routeNotificationFor('sms'), notification.toSms(notifiable)])

class Ping(Notification):
    def via(this, notifiable):
        return [SmsChannel]

    def toSms(this, notifiable):
        return 'ping'
""")
    write(project, "database/migrations/2024_01_01_000000_create_users_table.py", """
from snakeorm import Migration, Schema

class CreateUsersTable(Migration):
    def up(this):
        with Schema.create('users') as table:
            table.id()
            table.string('name')
            table.string('email')
            table.timestamps()

    def down(this):
        Schema.dropIfExists('users')
""")


def test_notifications_reach_mail_and_database_channels(project, console):
    useProject(project)
    assert run(console, "notifications:table")[0] == 0
    assert run(console, "queue:table")[0] == 0
    code, out, err = run(console, "migrate")
    assert code == 0, err
    write(project, "routes/web.py", """
import json
from piravel import Mail, Notification, Route
from snakeorm import DB
from app.Models.User import User
from app.Notifications.InvoicePaid import InvoicePaid, Ping, Queued, Quiet, SmsChannel, Welcome

def go(request):
    user = User.create({'name': 'Ada', 'email': 'ada@example.com'})
    user.notify(InvoicePaid(250))
    Notification.send([user], Welcome())
    Notification.route('mail', 'grace@example.com').notify(Welcome())
    user.notify(Quiet())
    user.notify(Queued())
    messages = Mail.mailer('array').transport().messages()
    rows = user.notifications().get()
    first = rows[0]
    unread_before = user.unreadNotifications().count()
    first.markAsRead()
    return {
        'mails': [[message.getSubject(), [address.email for address in message.getTo()]] for message in messages],
        'html_has': ['Hello Ada!' in messages[0].getHtmlBody(), 'View invoice' in messages[0].getHtmlBody(), 'http://app.test/invoices/7' in messages[0].getHtmlBody(),
                     'button-primary' in messages[0].getHtmlBody(), 'Whoops!' in messages[1].getHtmlBody()],
        'text_has': ['View invoice: http://app.test/invoices/7' in messages[0].getTextBody(), 'Regards,' in messages[0].getTextBody()],
        'rows': [[row.type.rsplit('.', 1)[-1], row.data, row.notifiable_id] for row in rows],
        'unread': [unread_before, user.unreadNotifications().count(), user.readNotifications().count()],
        'jobs': [[row['queue'], json.loads(row['payload'])['displayName'].rsplit('.', 1)[-1]] for row in DB.table('jobs').get()],
    }

Route.get('/go', go)
""")
    data = client(project).get("/go").json()
    assert data["mails"] == [["Invoice paid", ["ada@example.com"]], ["Welcome", ["ada@example.com"]], ["Welcome", ["grace@example.com"]]]
    assert data["html_has"] == [True, True, True, True, True]
    assert data["text_has"] == [True, True]
    assert data["rows"] == [["InvoicePaid", {"amount": 250}, 1]]
    assert data["unread"] == [1, 0, 1]
    assert data["jobs"] == [["notifications", "Queued"]]
    code, out, err = run(console, "queue:work", "--queue=notifications", "--stop-when-empty")
    assert code == 0, err
    write(project, "routes/web.py", """
from piravel import Route
from app.Models.User import User
Route.get('/rows', lambda: [[row.type.rsplit('.', 1)[-1], row.data] for row in User.find(1).notifications().get()])
""")
    rows = client(project).get("/rows").json()
    assert ["Queued", {"queued": True}] in rows and len(rows) == 2


def test_custom_channels_and_the_fake(project):
    useProject(project)
    write(project, "routes/web.py", """
from piravel import Notification, Route
from app.Models.User import User
from app.Notifications.InvoicePaid import InvoicePaid, Ping, SmsChannel, Welcome

class Person:
    def __init__(this, id, phone):
        this.id = id
        this.phone = phone

    def getKey(this):
        return this.id

    def routeNotificationFor(this, channel, notification=None):
        return this.phone if channel == 'sms' else None

def go(request):
    Notification.sendNow(Person(1, '+2348000000000'), Ping())
    real = list(SmsChannel.sent)
    Notification.fake()
    ada, grace = Person(1, '+1'), Person(2, '+2')
    Notification.send([ada, grace], InvoicePaid(10))
    ada.notify = lambda notification: Notification.send(ada, notification)
    Notification.send(ada, Welcome())
    Notification.route('mail', 'x@example.com').notify(Welcome())
    Notification.assertSentTo(ada, InvoicePaid)
    Notification.assertSentTo([ada, grace], InvoicePaid, lambda notification, channels: notification.amount == 10 and channels == ['mail'] or channels == ['database'])
    Notification.assertSentToTimes(ada, InvoicePaid, 2)
    Notification.assertNotSentTo(grace, Welcome)
    Notification.assertSentTimes(InvoicePaid, 2)
    Notification.assertSentOnDemand(Welcome)
    Notification.assertSentOnDemandTimes(Welcome, 1)
    Notification.assertCount(4)
    failures = []
    for check in (lambda: Notification.assertNothingSent(), lambda: Notification.assertNotSentTo(ada, InvoicePaid), lambda: Notification.assertSentTo(grace, Welcome)):
        try:
            check()
            failures.append(False)
        except AssertionError:
            failures.append(True)
    Notification.restore()
    return {'real': real, 'failures': failures, 'sent': len(Notification.fake().notifications)}

Route.get('/go', go)
""")
    data = client(project).get("/go").json()
    assert data["real"] == [["+2348000000000", "ping"]]
    assert data["failures"] == [True, True, True] and data["sent"] == 0


def test_make_notification(project, console):
    code, out, err = run(console, "make:notification", "InvoicePaid")
    assert code == 0, err
    source = (project / "app/Notifications/InvoicePaid.py").read_text(encoding="utf-8")
    assert "class InvoicePaid(Notification)" in source and "def toMail" in source
    code, out, err = run(console, "make:notification", "OrderShipped", "--markdown=mail.orders.shipped")
    assert code == 0, err
    source = (project / "app/Notifications/OrderShipped.py").read_text(encoding="utf-8")
    assert ".markdown('mail.orders.shipped')" in source and "Order Shipped" in source
    assert (project / "resources/views/mail/orders/shipped.blade.html").exists()
