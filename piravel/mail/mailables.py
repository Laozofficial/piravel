"""What a Mailable is made of: addresses, the envelope, the content, attachments and headers.

    class OrderShipped(Mailable):
        def __init__(this, order):
            this.order = order

        def envelope(this):
            return Envelope(subject='Your order has shipped', tags=['shipment'])

        def content(this):
            return Content(markdown='mail.orders.shipped', with_={'url': url('/orders/' + str(this.order.id))})

        def attachments(this):
            return [Attachment.fromPath('/invoices/' + this.order.invoice).as_('invoice.pdf').withMime('application/pdf')]

The classic `build()` style works too: `this.subject('...').view('emails.orders.shipped').attach(path)`.
Every public attribute of the mailable (`this.order`) is a variable in its views, as in Laravel.
"""

from __future__ import annotations

import mimetypes
import re
from pathlib import Path
from typing import Any, Callable, Iterable

_ADDRESS_WITH_NAME = re.compile(r"^\s*(?P<name>.*?)\s*<\s*(?P<email>[^<>\s]+)\s*>\s*$")


class Address:
    """One recipient or sender: an email and an optional display name."""

    def __init__(this, email: str, name: str | None = None) -> None:
        this.email = str(email).strip()
        this.name = (str(name).strip() or None) if name is not None else None

    @classmethod
    def parse(cls, value: Any) -> "Address":
        """Anything a Laravel developer would pass: 'a@b.c', 'Ada <a@b.c>', {'email': ..., 'name': ...},
        a user model with `email` and `name`, or an Address."""
        if isinstance(value, Address):
            return value
        if isinstance(value, str):
            match = _ADDRESS_WITH_NAME.match(value)
            if match:
                return cls(match.group("email"), match.group("name").strip("\"'"))
            return cls(value)
        if isinstance(value, dict):
            email = value.get("email") or value.get("address")
            if not email:
                raise ValueError(f"An address needs an 'email' key: {value!r}")
            return cls(email, value.get("name"))
        if isinstance(value, (list, tuple)) and len(value) == 2 and all(isinstance(part, str) for part in value):
            return cls(value[0], value[1])
        email = getattr(value, "email", None)
        if email:
            return cls(email, getattr(value, "name", None))
        raise ValueError(f"Cannot turn {value!r} into an email address.")

    @classmethod
    def parseMany(cls, values: Any, name: str | None = None) -> list["Address"]:
        """A recipient list: one value, a list of values, or a string of comma separated emails."""
        if values is None:
            return []
        if name is not None and isinstance(values, str):
            return [cls(values, name)]
        if isinstance(values, str):
            return [cls.parse(piece) for piece in _splitAddresses(values)]
        if isinstance(values, dict) and ("email" in values or "address" in values):
            return [cls.parse(values)]
        if isinstance(values, dict):
            # Laravel's ['a@b.c' => 'Ada'] form
            return [cls(email, displayName) for email, displayName in values.items()]
        if isinstance(values, (list, tuple, set)) or hasattr(values, "__iter__") and not hasattr(values, "email"):
            addresses: list[Address] = []
            for value in values:
                addresses.extend(cls.parseMany(value))
            return addresses
        return [cls.parse(values)]

    def toString(this) -> str:
        if this.name:
            safeName = this.name.replace('"', "'")
            return f'"{safeName}" <{this.email}>' if re.search(r"[,.<>@;:]", safeName) else f"{safeName} <{this.email}>"
        return this.email

    def toDict(this) -> dict[str, Any]:
        return {"email": this.email, "name": this.name}

    def is_(this, other: Any) -> bool:
        return this == other

    def __eq__(this, other: Any) -> bool:
        try:
            parsed = Address.parse(other)
        except ValueError:
            return False
        if parsed.email.lower() != this.email.lower():
            return False
        if isinstance(other, str) and not _ADDRESS_WITH_NAME.match(other):
            return True
        return (parsed.name or None) in (None, this.name) or this.name is None

    def __hash__(this) -> int:
        return hash(this.email.lower())

    def __str__(this) -> str:
        return this.toString()

    def __repr__(this) -> str:
        return f"Address({this.email!r}, {this.name!r})"


def _splitAddresses(value: str) -> list[str]:
    """Split on commas that are not inside a quoted display name."""
    pieces, current, quoted = [], "", False
    for character in value:
        if character == '"':
            quoted = not quoted
        if character == "," and not quoted:
            pieces.append(current)
            current = ""
            continue
        current += character
    pieces.append(current)
    return [piece.strip() for piece in pieces if piece.strip()]


class Envelope:
    """Who the message is from and to, and what it is about."""

    def __init__(this, from_: Any = None, to: Any = None, cc: Any = None, bcc: Any = None, replyTo: Any = None,
                 subject: str | None = None, tags: Iterable[str] | None = None, metadata: dict[str, Any] | None = None,
                 using: Callable | Iterable[Callable] | None = None) -> None:
        this.from_ = Address.parse(from_) if from_ is not None else None
        this.to = Address.parseMany(to)
        this.cc = Address.parseMany(cc)
        this.bcc = Address.parseMany(bcc)
        this.replyTo = Address.parseMany(replyTo)
        this.subject = subject
        this.tags = list(tags or [])
        this.metadata = dict(metadata or {})
        this.using = list(using) if isinstance(using, (list, tuple)) else ([using] if using else [])

    def hasTo(this, address: Any, name: str | None = None) -> bool:
        return _hasAddress(this.to, address, name)

    def hasCc(this, address: Any, name: str | None = None) -> bool:
        return _hasAddress(this.cc, address, name)

    def hasBcc(this, address: Any, name: str | None = None) -> bool:
        return _hasAddress(this.bcc, address, name)

    def hasReplyTo(this, address: Any, name: str | None = None) -> bool:
        return _hasAddress(this.replyTo, address, name)

    def isFrom(this, address: Any, name: str | None = None) -> bool:
        return this.from_ is not None and _hasAddress([this.from_], address, name)

    def hasSubject(this, subject: str) -> bool:
        return this.subject == subject

    def hasTag(this, tag: str) -> bool:
        return tag in this.tags

    def hasMetadata(this, key: str, value: Any) -> bool:
        return key in this.metadata and this.metadata[key] == value


def _hasAddress(addresses: list[Address], address: Any, name: str | None = None) -> bool:
    wanted = Address.parse(address) if name is None else Address(address, name)
    for candidate in addresses:
        if candidate.email.lower() != wanted.email.lower():
            continue
        if wanted.name is None or candidate.name == wanted.name:
            return True
    return False


class Content:
    """Which view renders the message. One of view / html / markdown / htmlString, plus an optional text view."""

    def __init__(this, view: str | None = None, html: str | None = None, text: str | None = None,
                 markdown: str | None = None, htmlString: str | None = None, with_: dict[str, Any] | None = None) -> None:
        this.view = view
        this.html = html
        this.text = text
        this.markdown = markdown
        this.htmlString = htmlString
        this.with_ = dict(with_ or {})


class Headers:
    """Custom headers on the message: Message-ID, References and anything in `text`."""

    def __init__(this, messageId: str | None = None, references: Iterable[str] | None = None,
                 text: dict[str, str] | None = None) -> None:
        this.messageId = messageId
        this.references = list(references or [])
        this.text = dict(text or {})

    def referencesString(this) -> str:
        return " ".join(reference if reference.startswith("<") else f"<{reference}>" for reference in this.references)


class Attachment:
    """A file on the message: from a path, from bytes, or from a callable that gives bytes."""

    def __init__(this, resolver: Callable[[], bytes] | None = None, path: str | Path | None = None) -> None:
        this._resolver = resolver
        this.path = Path(path) if path is not None else None
        this.as_name: str | None = None
        this.mime: str | None = None

    @classmethod
    def fromPath(cls, path: str | Path) -> "Attachment":
        file = Path(path)
        return cls(lambda: file.read_bytes(), file)

    @classmethod
    def fromData(cls, data: bytes | str | Callable[[], bytes | str], name: str | None = None) -> "Attachment":
        def resolve() -> bytes:
            content = data() if callable(data) else data
            return content.encode("utf-8") if isinstance(content, str) else bytes(content)

        attachment = cls(resolve)
        attachment.as_name = name
        return attachment

    @classmethod
    def fromStorage(cls, path: str | Path) -> "Attachment":
        """A file on the default disk (config/filesystems.py)."""
        return cls.fromStorageDisk(None, path)

    @classmethod
    def fromStorageDisk(cls, disk: str | None, path: str | Path) -> "Attachment":
        from piravel.storage import Storage

        name = str(path).replace("\\", "/").rsplit("/", 1)[-1]

        def resolve() -> bytes:
            data = Storage.disk(disk).get(str(path))
            if data is None:
                raise FileNotFoundError(f"File [{path}] does not exist on disk [{disk or Storage.getDefaultDriver()}].")
            return data

        attachment = cls(resolve)
        attachment.as_name = name
        attachment.mime = Storage.disk(disk).mimeType(str(path))
        return attachment

    def as_(this, name: str) -> "Attachment":
        this.as_name = name
        return this

    def withMime(this, mime: str) -> "Attachment":
        this.mime = mime
        return this

    def name(this) -> str:
        if this.as_name:
            return this.as_name
        if this.path is not None:
            return this.path.name
        return "attachment"

    def mimeType(this) -> str:
        if this.mime:
            return this.mime
        guessed, _encoding = mimetypes.guess_type(this.name())
        return guessed or "application/octet-stream"

    def content(this) -> bytes:
        if this._resolver is None:
            raise ValueError("This attachment has no content.")
        return this._resolver()

    def isPath(this, path: str | Path) -> bool:
        return this.path is not None and Path(path) == this.path

    def __repr__(this) -> str:
        return f"Attachment({this.name()!r}, {this.mimeType()!r})"


def normalizeAttachments(items: Iterable[Any]) -> list[Attachment]:
    """Paths and Attachment objects, as a mailable's attachments() may return either."""
    attachments: list[Attachment] = []
    for item in items or []:
        if isinstance(item, Attachment):
            attachments.append(item)
        elif isinstance(item, (str, Path)):
            attachments.append(Attachment.fromPath(item))
        elif hasattr(item, "toMailAttachment"):
            attachments.append(item.toMailAttachment())
        else:
            raise TypeError(f"{item!r} is not an attachment. Use Attachment.fromPath() or Attachment.fromData().")
    return attachments
