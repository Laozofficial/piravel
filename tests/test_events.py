"""Events: dispatching, discovery, providers, model events, subscribers, Event.fake, generators."""

import re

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


def test_listeners_are_discovered_from_type_hints_and_provider_listen_dicts(project):
    write(project, "app/Events/__init__.py", "from .OrderShipped import OrderShipped\n")
    write(project, "app/Events/OrderShipped.py", """
from piravel import Dispatchable

class OrderShipped(Dispatchable):
    def __init__(this, order):
        this.order = order
""")
    write(project, "app/Listeners/__init__.py", "")
    write(project, "app/Listeners/SendShipmentNotification.py", """
from app.Events import OrderShipped

SEEN = []

class SendShipmentNotification:
    def handle(this, event: OrderShipped):
        SEEN.append(('discovered', event.order))
""")
    write(project, "app/Listeners/LogShipment.py", """
from app.Events import OrderShipped
from app.Listeners.SendShipmentNotification import SEEN

class LogShipment:
    def handle(this, event: OrderShipped):
        SEEN.append(('provider', event.order))
        return 'logged'
""")
    write(project, "app/Providers/__init__.py", "from .AppServiceProvider import AppServiceProvider\n")
    write(project, "app/Providers/AppServiceProvider.py", """
from piravel import Event, ServiceProvider
from app.Events import OrderShipped
from app.Listeners.LogShipment import LogShipment

class AppServiceProvider(ServiceProvider):
    listen = {OrderShipped: [LogShipment]}

    def boot(this):
        Event.listen('order.*', lambda name, payload: __import__('app.Listeners.SendShipmentNotification', fromlist=['SEEN']).SEEN.append((name, payload)))
""")
    write(project, "bootstrap/providers.py", "providers = ['app.Providers.AppServiceProvider']\n")
    write(project, "routes/web.py", """
from piravel import Event, Route, event
from app.Events import OrderShipped
from app.Listeners.SendShipmentNotification import SEEN

def go(request):
    responses = OrderShipped.dispatch(7)
    event('order.paid', {'id': 8})
    Event.dispatch('order.refunded', [9, 'card'])
    return {'seen': SEEN, 'responses': responses, 'has': Event.hasListeners(OrderShipped), 'none': Event.hasListeners('nothing.here')}

Route.get('/go', go)
""")
    data = client(project).get("/go").json()
    assert ["discovered", 7] in data["seen"] and ["provider", 7] in data["seen"]
    assert ["order.paid", {"id": 8}] in data["seen"]
    assert ["order.refunded", [9, "card"]] in data["seen"]
    assert sorted(data["responses"], key=str) == ["logged", None][::-1] or set(map(str, data["responses"])) == {"logged", "None"}
    assert data["has"] is True and data["none"] is False


def test_until_halts_subscribers_and_closures(project):
    write(project, "routes/web.py", """
from piravel import Event, Route

class UserLoggedIn:
    def __init__(this, name):
        this.name = name

class Audit:
    def subscribe(this, events):
        return {UserLoggedIn: ['onLogin'], 'user.*': ['onAnything']}

    def onLogin(this, event):
        return 'audited ' + event.name

    def onAnything(this, name, payload):
        return name

def hinted(event: UserLoggedIn):
    return 'hinted ' + event.name

Event.subscribe(Audit)
Event.listen(UserLoggedIn, lambda event: None)
Event.listen(hinted)

def go(request):
    return {
        'until': Event.until(UserLoggedIn('ada')),
        'all': Event.dispatch(UserLoggedIn('bob')),
        'wild': Event.dispatch('user.deleted', 3),
        'if': Event.dispatchIf(False, UserLoggedIn('x')),
    }

Route.get('/go', go)
""")
    data = client(project).get("/go").json()
    assert data["until"] == "audited ada"
    assert data["all"] == ["audited bob", None, "hinted bob"]
    assert data["wild"] == ["user.deleted"]
    assert data["if"] is None


def test_model_events_reach_the_dispatcher(project):
    write(project, "config/database.py", """
config = {'default': 'sqlite', 'connections': {'sqlite': {'driver': 'sqlite', 'database': ':memory:'}}}
""")
    write(project, "routes/web.py", """
from piravel import Event, Route
from snakeorm import DB, Model, Schema

class PostCreated:
    def __init__(this, post):
        this.post = post

class Post(Model):
    fillable = ['title']
    dispatchesEvents = {'created': PostCreated}

SEEN = []
Event.listen(PostCreated, lambda event: SEEN.append(('class', event.post.title)))
Event.listen('eloquent.created: *', lambda name, post: SEEN.append((name, post.title)))
Event.listen('eloquent.saving: *', lambda name, post: False if post.title == 'blocked' else None)

def go(request):
    with Schema.create('posts') as table:
        table.id()
        table.string('title')
        table.timestamps()
    Post.create({'title': 'hello'})
    blocked = Post.create({'title': 'blocked'})
    return {'seen': SEEN, 'count': Post.count()}

Route.get('/go', go)
""")
    data = client(project).get("/go").json()
    assert ["class", "hello"] in data["seen"]
    assert any(name.startswith("eloquent.created: ") and name.endswith(".Post") and title == "hello" for name, title in data["seen"])
    assert data["count"] == 1


def test_event_fake_records_and_asserts(project):
    write(project, "routes/web.py", """
from piravel import Event, Route

class OrderShipped:
    def __init__(this, order):
        this.order = order

class OrderFailed:
    pass

class Listener:
    def handle(this, event: OrderShipped):
        raise RuntimeError('must not run while faked')

Event.listen(OrderShipped, Listener)

def go(request):
    fake = Event.fake()
    Event.dispatch(OrderShipped(1))
    Event.dispatch(OrderShipped(2))
    Event.dispatch('order.note', 'hi')
    Event.assertDispatched(OrderShipped, lambda event: event.order == 2)
    Event.assertDispatched(OrderShipped, 2)
    Event.assertDispatched('order.note', lambda payload: payload == 'hi')
    Event.assertNotDispatched(OrderFailed)
    Event.assertListening(OrderShipped, Listener)
    failed = None
    try:
        Event.assertNothingDispatched()
    except AssertionError as error:
        failed = str(error)
    Event.restore()
    only = Event.fake([OrderFailed])
    try:
        Event.dispatch(OrderShipped(3))
        ran = False
    except RuntimeError:
        ran = True
    Event.dispatch(OrderFailed())
    Event.assertDispatched(OrderFailed)
    Event.restore()
    return {'failed': failed, 'ran': ran, 'count': len(fake.events)}

Route.get('/go', go)
""")
    data = client(project).get("/go").json()
    assert "3 unexpected events" in data["failed"] and data["ran"] is True and data["count"] == 3


def test_make_event_make_listener_and_event_list(project, console):
    code, out, err = run(console, "make:event", "PodcastProcessed")
    assert code == 0, err
    code, out, err = run(console, "make:listener", "SendPodcastNotification", "--event=PodcastProcessed")
    assert code == 0, err
    code, out, err = run(console, "make:listener", "QueuedOne", "--event=PodcastProcessed", "--queued")
    assert code == 0, err
    listener = (project / "app/Listeners/SendPodcastNotification.py").read_text(encoding="utf-8")
    assert "from app.Events import PodcastProcessed" in listener and "def handle(this, event: PodcastProcessed)" in listener
    assert "class QueuedOne(ShouldQueue)" in (project / "app/Listeners/QueuedOne.py").read_text(encoding="utf-8")
    code, out, err = run(console, "event:list")
    assert code == 0, err
    assert "PodcastProcessed" in out and "SendPodcastNotification" in out and "QueuedOne (queued)" in out
