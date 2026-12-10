"""Slack and Vonage notification channels through Http.fake, on-demand routes, the fake's channel
assertions, and the slack log channel."""

import pytest


def write(project, relativePath, content):
    path = project / relativePath
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


NOTIFICATIONS = """
from venom import Notification
from venom.notifications.channels import SlackMessage, VonageMessage

class InvoicePaid(Notification):
    def __init__(this, amount):
        this.amount = amount

    def via(this, notifiable):
        return ['slack', 'vonage']

    def toSlack(this, notifiable):
        return (SlackMessage().text(f'Invoice paid: {this.amount}').username('Billing').emoji(':moneybag:')
                .headerBlock('Invoice #7').sectionBlock('*Ada* paid.').dividerBlock()
                .attachment(lambda attachment: attachment.title('Receipt', 'https://example.test/r/7').fields({'Amount': this.amount}))
                .success())

    def toVonage(this, notifiable):
        return VonageMessage().content(f'Paid {this.amount}').unicode()

class Customer:
    def __init__(this, id):
        this.id = id

    def getKey(this):
        return this.id

    def routeNotificationFor(this, channel, notification=None):
        return {'slack': 'https://hooks.slack.test/services/T/B/X', 'vonage': '2348000000000'}.get(channel)
"""


def setUp(project):
    write(project, "app/Notifications/__init__.py", "")
    write(project, "app/Notifications/InvoicePaid.py", NOTIFICATIONS)
    write(project, "config/services.py", "config = {'vonage': {'key': 'test-key', 'secret': 'test-secret', 'sms_from': 'Venom'}}\n")
    from venom.support.project import bootApplication

    bootApplication()


def test_slack_and_vonage_channels_post_through_the_http_client(project):
    setUp(project)
    from app.Notifications.InvoicePaid import Customer, InvoicePaid
    from venom import Http, Notification

    Http.fake({"hooks.slack.test/*": Http.response("ok", 200),
               "rest.nexmo.com/*": Http.response({"messages": [{"status": "0", "message-id": "m1"}]}, 200)})
    try:
        Notification.send(Customer(1), InvoicePaid("N5,000"))
        Http.assertSentCount(2)
        Http.assertSent(lambda request: request.url() == "https://hooks.slack.test/services/T/B/X"
                        and request["text"] == "Invoice paid: N5,000" and request["username"] == "Billing"
                        and request["icon_emoji"] == ":moneybag:" and request["blocks"][0]["type"] == "header"
                        and request["attachments"][0]["color"] == "good"
                        and request["attachments"][0]["fields"] == [{"title": "Amount", "value": "N5,000", "short": True}])
        Http.assertSent(lambda request: request.url() == "https://rest.nexmo.com/sms/json" and request["to"] == "2348000000000"
                        and request["from"] == "Venom" and request["type"] == "unicode" and request["text"] == "Paid N5,000"
                        and request["api_key"] == "test-key")

        Notification.route("slack", "https://hooks.slack.test/services/on/demand").route("vonage", "2348111111111") \
            .notify(InvoicePaid("N1"))
        Http.assertSent(lambda request: request.url().endswith("/on/demand"))
        Http.assertSent(lambda request: request.url().startswith("https://rest.nexmo.com") and request["to"] == "2348111111111")

        Http.restore()
        Http.fake({"rest.nexmo.com/*": Http.response({"messages": [{"status": "2", "error-text": "Missing to"}]}, 200)})
        with pytest.raises(RuntimeError, match="Missing to"):
            Notification.sendNow(Customer(2), InvoicePaid("N2"), ["vonage"])
    finally:
        Http.restore()


def test_notification_fake_asserts_on_slack_and_vonage(project):
    setUp(project)
    from app.Notifications.InvoicePaid import Customer, InvoicePaid
    from venom import Http, Notification

    Http.fake()
    fake = Notification.fake()
    try:
        Notification.send(Customer(1), InvoicePaid("N5"))
        Notification.route("slack", "https://hooks.slack.test/x").notify(InvoicePaid("N6"))
        Notification.assertSentVia(InvoicePaid, "slack")
        Notification.assertSentVia(InvoicePaid, "vonage", lambda notification: notification.amount == "N5")
        Notification.assertSentTo(Customer(1), InvoicePaid, lambda notification, channels: "slack" in channels)
        Notification.assertSentOnDemand(InvoicePaid, lambda notification, channels, notifiable:
                                        notifiable.routeNotificationFor("slack") == "https://hooks.slack.test/x")
        with pytest.raises(AssertionError):
            fake.assertSentVia(InvoicePaid, "mail")
        fake.assertNotSentVia(InvoicePaid, "mail")
        Http.assertNothingSent()
    finally:
        Notification.restore()
        Http.restore()


def test_slack_log_channel_posts_critical_lines_and_stacks_ignore_its_failures(project):
    write(project, "config/logging.py", """
config = {'default': 'stack', 'channels': {
    'stack': {'driver': 'stack', 'channels': ['single', 'slack'], 'ignore_exceptions': True},
    'single': {'driver': 'single', 'path': 'storage/logs/venom.log'},
    'slack': {'driver': 'slack', 'url': 'https://hooks.slack.test/log', 'username': 'Ops', 'emoji': ':fire:', 'level': 'error'},
}}
""")
    from venom import Http, Log
    from venom.support.project import bootApplication

    bootApplication()
    Http.fake({"hooks.slack.test/*": Http.response("ok", 200)})
    try:
        Log.shareContext({"request": "r-1"})
        Log.info("just info")
        Log.withContext({"order": 7}).error("Payment failed")
        Http.assertSentCount(1)
        Http.assertSent(lambda request: request["username"] == "Ops" and request["icon_emoji"] == ":fire:"
                        and request["attachments"][0]["text"] == "Payment failed"
                        and '"order": 7' in request["attachments"][0]["fields"][2]["value"]
                        and '"request": "r-1"' in request["attachments"][0]["fields"][2]["value"])
        built = Log.build({"driver": "slack", "url": "https://hooks.slack.test/built", "short": True})
        built.critical("Disk full")
        Http.assertSent(lambda request: request.url().endswith("/built") and request["attachments"][0]["title"].endswith("CRITICAL: Disk full"))

        Http.restore()
        Http.fake({"hooks.slack.test/*": Http.response("no", 500)})
        Log.error("Slack is down but the stack carries on")
        assert "Slack is down" in (project / "storage/logs/venom.log").read_text(encoding="utf-8")
        with pytest.raises(Exception):
            Log.channel("slack").critical("raised without the stack")
    finally:
        Http.restore()
        Log.flushSharedContext()
