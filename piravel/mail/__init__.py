"""Mail in a Piravel app: Laravel's mail, in the core of the framework.

    from piravel import Mail, Mailable, Envelope, Content, Attachment

    class OrderShipped(Mailable):
        def __init__(this, order):
            this.order = order

        def envelope(this):
            return Envelope(subject='Your order has shipped')

        def content(this):
            return Content(markdown='mail.orders.shipped')

    Mail.to(request.user()).send(OrderShipped(order))

config/mail.py has Laravel's shape: a default mailer, the `mailers` (smtp, ses, postmark, resend,
mailgun, sendmail, log, array, failover, roundrobin), a global `from`, and `markdown` theme and
paths. A project without the file logs every message. Your own transport: `Mail.extend(name, factory)`.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from piravel.mail.mailable import Mailable
from piravel.mail.mailables import Address, Attachment, Content, Envelope, Headers
from piravel.mail.mailer import Mail, MailFacade, MailFake, Mailer, MailManager, PendingMail
from piravel.mail.markdown import Markdown
from piravel.mail.message import Message, SentMessage
from piravel.mail.transports import (
    ArrayTransport,
    FailoverTransport,
    LogTransport,
    MailgunTransport,
    PostmarkTransport,
    ResendTransport,
    RoundRobinTransport,
    SendmailTransport,
    SesTransport,
    SmtpTransport,
    Transport,
    TransportException,
)


def bootMail(app: Any) -> MailManager:
    """Called by the application at boot: config/mail.py and config/services.py in, mailers ready."""
    from piravel.support.config import config

    settings = config("mail")
    if not isinstance(settings, dict):
        settings = defaultConfig()
    markdown = dict(settings.get("markdown") or {})
    # Component paths in config are relative to the project, as every Laravel path is
    markdown["paths"] = [str(path) if Path(path).is_absolute() else str(app.path(str(path))) for path in markdown.get("paths") or []]
    Mail.manager.configure({**settings, "markdown": markdown}, config("services"))
    return Mail.manager


def defaultConfig() -> dict[str, Any]:
    from piravel.support.env import env

    return {
        "default": env("MAIL_MAILER", "log"),
        "mailers": {
            "smtp": {
                "transport": "smtp",
                "host": env("MAIL_HOST", "127.0.0.1"),
                "port": env("MAIL_PORT", 2525),
                "encryption": env("MAIL_ENCRYPTION", "tls"),
                "username": env("MAIL_USERNAME"),
                "password": env("MAIL_PASSWORD"),
            },
            "log": {"transport": "log", "channel": env("MAIL_LOG_CHANNEL")},
            "array": {"transport": "array"},
        },
        "from": {"address": env("MAIL_FROM_ADDRESS", "hello@example.com"), "name": env("MAIL_FROM_NAME", env("APP_NAME", "Piravel"))},
        "markdown": {"theme": "default", "paths": []},
    }


__all__ = [
    "Address", "ArrayTransport", "Attachment", "Content", "Envelope", "FailoverTransport", "Headers", "LogTransport",
    "Mail", "MailFacade", "MailFake", "Mailable", "Mailer", "MailManager", "MailgunTransport", "Markdown", "Message",
    "PendingMail", "PostmarkTransport", "ResendTransport", "RoundRobinTransport", "SendmailTransport", "SentMessage",
    "SesTransport", "SmtpTransport", "Transport", "TransportException", "bootMail", "defaultConfig",
]
