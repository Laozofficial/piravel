"""Slack and Vonage (SMS) notification channels, sent through the framework's Http client so
Http.fake() covers them in tests.

    class InvoicePaid(Notification):
        def via(this, notifiable):
            return ['slack', 'vonage']

        def toSlack(this, notifiable):
            return SlackMessage().text('Invoice paid').headerBlock('Invoice #7').sectionBlock('Ada paid N5,000.')

        def toVonage(this, notifiable):
            return VonageMessage().content('Your invoice was paid.')

    class User(Model, Notifiable):
        def routeNotificationForSlack(this, notification):
            return 'https://hooks.slack.com/services/...'

        def routeNotificationForVonage(this, notification):
            return this.phone_number

Vonage reads config/services.py: 'vonage': {'key': ..., 'secret': ..., 'sms_from': '15556666666'}.
"""

from __future__ import annotations

from typing import Any, Callable


class SlackAttachment:
    """A legacy Slack attachment: a coloured block with a title, text and fields."""

    def __init__(this) -> None:
        this.data: dict[str, Any] = {}

    def title(this, title: str, url: str | None = None) -> "SlackAttachment":
        this.data["title"] = title
        if url:
            this.data["title_link"] = url
        return this

    def content(this, text: str) -> "SlackAttachment":
        this.data["text"] = text
        return this

    def color(this, color: str) -> "SlackAttachment":
        this.data["color"] = color
        return this

    def fields(this, fields: dict[str, Any]) -> "SlackAttachment":
        this.data["fields"] = [{"title": key, "value": str(value), "short": True} for key, value in fields.items()]
        return this

    def field(this, title: str, value: Any, short: bool = True) -> "SlackAttachment":
        this.data.setdefault("fields", []).append({"title": title, "value": str(value), "short": short})
        return this

    def footer(this, text: str) -> "SlackAttachment":
        this.data["footer"] = text
        return this

    def imageUrl(this, url: str) -> "SlackAttachment":
        this.data["image_url"] = url
        return this

    def toArray(this) -> dict[str, Any]:
        return dict(this.data)


class SlackMessage:
    """What toSlack() returns. Plain text, Block Kit blocks (as dicts or through the helpers), and
    legacy attachments; toArray() is the JSON the incoming webhook receives."""

    def __init__(this, text: str = "") -> None:
        this.textValue = text
        this.blocks: list[dict[str, Any]] = []
        this.attachments: list[SlackAttachment] = []
        this.level = "info"
        this.usernameValue: str | None = None
        this.iconValue: str | None = None
        this.channel: str | None = None
        this.unfurl: bool | None = None

    def text(this, text: str) -> "SlackMessage":
        this.textValue = text
        return this

    def content(this, text: str) -> "SlackMessage":
        """Laravel's legacy name for text()."""
        return this.text(text)

    def success(this) -> "SlackMessage":
        this.level = "success"
        return this

    def warning(this) -> "SlackMessage":
        this.level = "warning"
        return this

    def error(this) -> "SlackMessage":
        this.level = "error"
        return this

    def username(this, username: str) -> "SlackMessage":
        this.usernameValue = username
        return this

    def emoji(this, emoji: str) -> "SlackMessage":
        this.iconValue = emoji
        return this

    def from_(this, username: str, icon: str | None = None) -> "SlackMessage":
        this.usernameValue = username
        if icon:
            this.iconValue = icon
        return this

    def to(this, channel: str) -> "SlackMessage":
        this.channel = channel
        return this

    def unfurlLinks(this, unfurl: bool = True) -> "SlackMessage":
        this.unfurl = unfurl
        return this

    def block(this, block: dict[str, Any]) -> "SlackMessage":
        this.blocks.append(dict(block))
        return this

    def headerBlock(this, text: str) -> "SlackMessage":
        return this.block({"type": "header", "text": {"type": "plain_text", "text": text}})

    def sectionBlock(this, text: str, markdown: bool = True) -> "SlackMessage":
        return this.block({"type": "section", "text": {"type": "mrkdwn" if markdown else "plain_text", "text": text}})

    def contextBlock(this, text: str) -> "SlackMessage":
        return this.block({"type": "context", "elements": [{"type": "mrkdwn", "text": text}]})

    def dividerBlock(this) -> "SlackMessage":
        return this.block({"type": "divider"})

    def attachment(this, callback: Callable[[SlackAttachment], Any] | dict[str, Any]) -> "SlackMessage":
        attachment = SlackAttachment()
        if isinstance(callback, dict):
            attachment.data.update(callback)
        else:
            callback(attachment)
        this.attachments.append(attachment)
        return this

    def color(this) -> str | None:
        return {"success": "good", "warning": "warning", "error": "danger"}.get(this.level)

    def toArray(this) -> dict[str, Any]:
        payload: dict[str, Any] = {}
        if this.textValue:
            payload["text"] = this.textValue
        if this.blocks:
            payload["blocks"] = list(this.blocks)
        if this.attachments:
            color = this.color()
            payload["attachments"] = [{**({"color": color} if color else {}), **attachment.toArray()} for attachment in this.attachments]
        if this.usernameValue:
            payload["username"] = this.usernameValue
        if this.iconValue:
            key = "icon_emoji" if this.iconValue.startswith(":") else "icon_url"
            payload[key] = this.iconValue
        if this.channel:
            payload["channel"] = this.channel
        if this.unfurl is not None:
            payload["unfurl_links"] = this.unfurl
        return payload


class SlackWebhookChannel:
    """Posts toSlack() to the webhook the notifiable routes to (routeNotificationForSlack)."""

    def send(this, notifiable: Any, notification: Any) -> Any:
        from venom.http.client import Http

        url = notifiable.routeNotificationFor("slack", notification) if hasattr(notifiable, "routeNotificationFor") else None
        if not url:
            return None
        message = notification.toSlack(notifiable)
        if isinstance(message, str):
            message = SlackMessage(message)
        payload = message.toArray() if hasattr(message, "toArray") else dict(message)
        return Http.asJson().post(str(url), payload).throw()


class VonageMessage:
    """What toVonage() returns: the text, and optionally another sender or unicode encoding."""

    def __init__(this, content: str = "") -> None:
        this.contentValue = content
        this.fromValue: str | None = None
        this.type = "text"
        this.clientReferenceValue: str | None = None

    def content(this, content: str) -> "VonageMessage":
        this.contentValue = content
        return this

    def from_(this, sender: str) -> "VonageMessage":
        this.fromValue = sender
        return this

    def unicode(this) -> "VonageMessage":
        """Send as unicode, for text outside the GSM alphabet (emoji, Yoruba tone marks)."""
        this.type = "unicode"
        return this

    def clientReference(this, reference: str) -> "VonageMessage":
        this.clientReferenceValue = reference
        return this


class VonageSmsChannel:
    """Sends an SMS through Vonage's REST API (rest.nexmo.com/sms/json)."""

    endpoint = "https://rest.nexmo.com/sms/json"

    def send(this, notifiable: Any, notification: Any) -> Any:
        from venom.http.client import Http
        from venom.support.config import config

        to = notifiable.routeNotificationFor("vonage", notification) if hasattr(notifiable, "routeNotificationFor") else None
        if not to:
            return None
        message = notification.toVonage(notifiable)
        if isinstance(message, str):
            message = VonageMessage(message)
        settings = config("services.vonage") or {}
        payload = {
            "api_key": settings.get("key"),
            "api_secret": settings.get("secret"),
            "from": message.fromValue or settings.get("sms_from"),
            "to": str(to),
            "text": message.contentValue,
            "type": message.type,
        }
        if message.clientReferenceValue:
            payload["client-ref"] = message.clientReferenceValue
        response = Http.asJson().post(this.endpoint, payload).throw()
        status = ((response.json() or {}).get("messages") or [{}])[0]
        if str(status.get("status", "0")) != "0":
            raise RuntimeError(f"Vonage could not send the SMS: {status.get('error-text') or status.get('status')}")
        return response


__all__ = ["SlackAttachment", "SlackMessage", "SlackWebhookChannel", "VonageMessage", "VonageSmsChannel"]
