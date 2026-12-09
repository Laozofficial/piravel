"""The message a transport sends: Laravel's Message over Python's email package.

A Mailable fills one of these; closures given to `Mail.send(view, data, callback)` receive one.

    message.to('ada@example.com', 'Ada').subject('Welcome').attach('/tmp/guide.pdf')
    message.embed('/images/logo.png')   # a cid: URL for an <img src>
"""

from __future__ import annotations

import mimetypes
import secrets
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from pathlib import Path
from typing import Any

from piravel.mail.mailables import Address, Attachment


class Message:
    def __init__(this) -> None:
        this._from: Address | None = None
        this._sender: Address | None = None
        this._returnPath: str | None = None
        this._to: list[Address] = []
        this._cc: list[Address] = []
        this._bcc: list[Address] = []
        this._replyTo: list[Address] = []
        this._subject: str = ""
        this._priority: int | None = None
        this._html: str | None = None
        this._text: str | None = None
        this._attachments: list[tuple[Attachment, bool, str | None]] = []  # (attachment, inline, cid)
        this._headers: dict[str, str] = {}
        this._tags: list[str] = []
        this._metadata: dict[str, str] = {}
        this._messageId: str | None = None
        this._date = None

    # Addresses ------------------------------------------------------------------------------------

    def from_(this, address: Any, name: str | None = None) -> "Message":
        this._from = Address(address, name) if name is not None else Address.parse(address)
        return this

    def sender(this, address: Any, name: str | None = None) -> "Message":
        this._sender = Address(address, name) if name is not None else Address.parse(address)
        return this

    def returnPath(this, address: str) -> "Message":
        this._returnPath = address
        return this

    def to(this, address: Any, name: str | None = None, override: bool = False) -> "Message":
        return this._addAddresses("_to", address, name, override)

    def cc(this, address: Any, name: str | None = None, override: bool = False) -> "Message":
        return this._addAddresses("_cc", address, name, override)

    def bcc(this, address: Any, name: str | None = None, override: bool = False) -> "Message":
        return this._addAddresses("_bcc", address, name, override)

    def replyTo(this, address: Any, name: str | None = None) -> "Message":
        return this._addAddresses("_replyTo", address, name, False)

    def _addAddresses(this, field: str, address: Any, name: str | None, override: bool) -> "Message":
        parsed = Address.parseMany(address, name)
        current: list[Address] = [] if override else getattr(this, field)
        for item in parsed:
            if all(existing.email.lower() != item.email.lower() for existing in current):
                current.append(item)
        setattr(this, field, current)
        return this

    def forgetTo(this) -> "Message":
        this._to = []
        return this

    def forgetCc(this) -> "Message":
        this._cc = []
        return this

    def forgetBcc(this) -> "Message":
        this._bcc = []
        return this

    # Content --------------------------------------------------------------------------------------

    def subject(this, subject: str) -> "Message":
        this._subject = subject
        return this

    def priority(this, level: int) -> "Message":
        """1 is highest, 5 lowest, as in Laravel."""
        this._priority = max(1, min(5, int(level)))
        return this

    def html(this, html: str) -> "Message":
        this._html = html
        return this

    def text(this, text: str) -> "Message":
        this._text = text
        return this

    def attach(this, file: str | Path | Attachment, options: dict[str, str] | None = None, **named: str) -> "Message":
        options = {**(options or {}), **named}
        attachment = file if isinstance(file, Attachment) else Attachment.fromPath(file)
        if options.get("as_") or options.get("as"):
            attachment.as_(options.get("as_") or options["as"])
        if options.get("mime"):
            attachment.withMime(options["mime"])
        this._attachments.append((attachment, False, None))
        return this

    def attachData(this, data: bytes | str, name: str, options: dict[str, str] | None = None, **named: str) -> "Message":
        options = {**(options or {}), **named}
        attachment = Attachment.fromData(data, name)
        if options.get("mime"):
            attachment.withMime(options["mime"])
        this._attachments.append((attachment, False, None))
        return this

    def embed(this, file: str | Path | Attachment) -> str:
        """Attach inline and return the `cid:` URL to use in an <img src>."""
        attachment = file if isinstance(file, Attachment) else Attachment.fromPath(file)
        cid = this._newContentId()
        this._attachments.append((attachment, True, cid))
        return f"cid:{cid}"

    def embedData(this, data: bytes | str, name: str, contentType: str | None = None) -> str:
        attachment = Attachment.fromData(data, name)
        if contentType:
            attachment.withMime(contentType)
        cid = this._newContentId()
        this._attachments.append((attachment, True, cid))
        return f"cid:{cid}"

    def _newContentId(this) -> str:
        return f"{secrets.token_hex(8)}@piravel"

    # Headers --------------------------------------------------------------------------------------

    def header(this, name: str, value: str) -> "Message":
        this._headers[name] = str(value)
        return this

    def getHeaders(this) -> dict[str, str]:
        return dict(this._headers)

    def tag(this, tag: str) -> "Message":
        """A tag for the provider's analytics; the MIME message carries it as an X-Tag header."""
        if tag not in this._tags:
            this._tags.append(str(tag))
        return this

    def metadata(this, key: str, value: Any) -> "Message":
        this._metadata[str(key)] = str(value)
        return this

    def getTags(this) -> list[str]:
        return list(this._tags)

    def getMetadata(this) -> dict[str, str]:
        return dict(this._metadata)

    def messageId(this, value: str) -> "Message":
        this._messageId = value if value.startswith("<") else f"<{value}>"
        return this

    def getId(this) -> str:
        if this._messageId is None:
            this._messageId = make_msgid(domain="piravel")
        return this._messageId

    # Reading back ---------------------------------------------------------------------------------

    def getFrom(this) -> Address | None:
        return this._from

    def getSender(this) -> Address | None:
        return this._sender

    def getTo(this) -> list[Address]:
        return list(this._to)

    def getCc(this) -> list[Address]:
        return list(this._cc)

    def getBcc(this) -> list[Address]:
        return list(this._bcc)

    def getReplyTo(this) -> list[Address]:
        return list(this._replyTo)

    def getSubject(this) -> str:
        return this._subject

    def getHtmlBody(this) -> str | None:
        return this._html

    def getTextBody(this) -> str | None:
        return this._text

    def getAttachments(this) -> list[Attachment]:
        return [attachment for attachment, inline, _cid in this._attachments if not inline]

    def getEmbedded(this) -> list[tuple[Attachment, str]]:
        return [(attachment, cid) for attachment, inline, cid in this._attachments if inline and cid]

    def recipients(this) -> list[Address]:
        """Everyone the transport delivers to: To, Cc and Bcc."""
        seen: dict[str, Address] = {}
        for address in this._to + this._cc + this._bcc:
            seen.setdefault(address.email.lower(), address)
        return list(seen.values())

    def envelopeSender(this) -> str | None:
        if this._returnPath:
            return this._returnPath
        if this._sender:
            return this._sender.email
        return this._from.email if this._from else None

    # MIME -----------------------------------------------------------------------------------------

    def toEmailMessage(this) -> EmailMessage:
        """The Python EmailMessage the transports serialise. Bcc is left out of the headers."""
        mime = EmailMessage()
        if this._from:
            mime["From"] = this._from.toString()
        if this._sender:
            mime["Sender"] = this._sender.toString()
        if this._to:
            mime["To"] = ", ".join(address.toString() for address in this._to)
        if this._cc:
            mime["Cc"] = ", ".join(address.toString() for address in this._cc)
        if this._replyTo:
            mime["Reply-To"] = ", ".join(address.toString() for address in this._replyTo)
        mime["Subject"] = this._subject
        mime["Date"] = formatdate(localtime=True)
        mime["Message-ID"] = this.getId()
        if this._priority is not None:
            mime["X-Priority"] = f"{this._priority} ({_PRIORITY_NAMES[this._priority]})"
        for name, value in this._headers.items():
            if name in mime:
                del mime[name]
            mime[name] = value
        for tag in this._tags:
            mime["X-Tag"] = tag
        for key, value in this._metadata.items():
            mime[f"X-Metadata-{key}"] = value

        if this._html is not None:
            if this._text is not None:
                mime.set_content(this._text)
                mime.add_alternative(this._html, subtype="html")
            else:
                mime.set_content(this._html, subtype="html")
            htmlPart = mime.get_body(preferencelist=("html",)) or mime
            embedded = this.getEmbedded()
            if embedded:
                if mime.get_content_type() != "multipart/related":
                    htmlPart.make_related()
                for attachment, cid in embedded:
                    mainType, subType = _splitMime(attachment.mimeType())
                    htmlPart.add_related(attachment.content(), maintype=mainType, subtype=subType, cid=f"<{cid}>",
                                         filename=attachment.name())
        else:
            mime.set_content(this._text or "")

        for attachment in this.getAttachments():
            mainType, subType = _splitMime(attachment.mimeType())
            mime.add_attachment(attachment.content(), maintype=mainType, subtype=subType, filename=attachment.name())
        return mime

    def toString(this) -> str:
        return this.toEmailMessage().as_string()

    def toBytes(this) -> bytes:
        return this.toEmailMessage().as_bytes()

    def __str__(this) -> str:
        return this.toString()


_PRIORITY_NAMES = {1: "Highest", 2: "High", 3: "Normal", 4: "Low", 5: "Lowest"}


def _splitMime(mime: str) -> tuple[str, str]:
    if "/" not in mime:
        guessed, _encoding = mimetypes.guess_type(f"file.{mime}")
        mime = guessed or "application/octet-stream"
    mainType, _slash, subType = mime.partition("/")
    return mainType, subType or "octet-stream"


class SentMessage:
    """What a mailer returns: the message that went out and the transport's own id for it."""

    def __init__(this, message: Message, messageId: str | None = None, debug: str = "") -> None:
        this.message = message
        this.messageId = messageId or message.getId()
        this.debug = debug

    def getMessageId(this) -> str:
        return this.messageId

    def getOriginalMessage(this) -> Message:
        return this.message

    def getDebug(this) -> str:
        return this.debug
