"""Str and Stringable: Laravel's string helpers.

    Str.slug('Venom Framework')          # venom-framework
    Str.of('  hello world ').trim().title() # Hello World
    Str.limit(text, 20)
"""

from __future__ import annotations

import fnmatch
import json
import random as randomModule
import re
import secrets
import string
import time
import unicodedata
import uuid as uuidModule
from typing import Any, Callable, Iterable

from venom.support.inflection import camel as _camel
from venom.support.inflection import plural as _plural
from venom.support.inflection import singular as _singular
from venom.support.inflection import snake as _snake
from venom.support.inflection import studly as _studly

_ULID_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


class Str:
    _randomFactory: Callable[[int], str] | None = None
    _uuidFactory: Callable[[], str] | None = None

    # Searching --------------------------------------------------------------------------------------

    @staticmethod
    def after(subject: str, search: str) -> str:
        if search == "":
            return subject
        _head, found, tail = subject.partition(search)
        return tail if found else subject

    @staticmethod
    def afterLast(subject: str, search: str) -> str:
        if search == "":
            return subject
        _head, found, tail = subject.rpartition(search)
        return tail if found else subject

    @staticmethod
    def before(subject: str, search: str) -> str:
        if search == "":
            return subject
        head, found, _tail = subject.partition(search)
        return head if found else subject

    @staticmethod
    def beforeLast(subject: str, search: str) -> str:
        if search == "":
            return subject
        head, found, _tail = subject.rpartition(search)
        return head if found else subject

    @staticmethod
    def between(subject: str, start: str, end: str) -> str:
        if start == "" or end == "":
            return subject
        return Str.beforeLast(Str.after(subject, start), end)

    @staticmethod
    def betweenFirst(subject: str, start: str, end: str) -> str:
        if start == "" or end == "":
            return subject
        return Str.before(Str.after(subject, start), end)

    @staticmethod
    def contains(haystack: str, needles: str | Iterable[str], ignoreCase: bool = False) -> bool:
        if ignoreCase:
            haystack = haystack.lower()
        for needle in _listOf(needles):
            if needle != "" and (needle.lower() if ignoreCase else needle) in haystack:
                return True
        return False

    @staticmethod
    def containsAll(haystack: str, needles: Iterable[str], ignoreCase: bool = False) -> bool:
        return all(Str.contains(haystack, needle, ignoreCase) for needle in needles)

    @staticmethod
    def doesntContain(haystack: str, needles: str | Iterable[str], ignoreCase: bool = False) -> bool:
        return not Str.contains(haystack, needles, ignoreCase)

    @staticmethod
    def startsWith(haystack: str, needles: str | Iterable[str]) -> bool:
        return any(needle != "" and haystack.startswith(needle) for needle in _listOf(needles))

    @staticmethod
    def endsWith(haystack: str, needles: str | Iterable[str]) -> bool:
        return any(needle != "" and haystack.endswith(needle) for needle in _listOf(needles))

    @staticmethod
    def is_(pattern: str | Iterable[str], value: str, ignoreCase: bool = False) -> bool:
        """Wildcard match: Str.is_('foo*', 'foobar'). Named is_ because `is` is a keyword."""
        for candidate in _listOf(pattern):
            if candidate == value:
                return True
            if (fnmatch.fnmatchcase(value.lower(), candidate.lower()) if ignoreCase else fnmatch.fnmatchcase(value, candidate)):
                return True
        return False

    @staticmethod
    def isAscii(value: str) -> bool:
        return value.isascii()

    @staticmethod
    def isJson(value: Any) -> bool:
        if not isinstance(value, str):
            return False
        try:
            json.loads(value)
            return True
        except ValueError:
            return False

    @staticmethod
    def isUrl(value: str, protocols: Iterable[str] | None = None) -> bool:
        from urllib.parse import urlparse

        parsed = urlparse(value)
        if not parsed.scheme or not parsed.netloc:
            return False
        return parsed.scheme in protocols if protocols else True

    @staticmethod
    def isUuid(value: Any) -> bool:
        if not isinstance(value, str):
            return False
        try:
            return str(uuidModule.UUID(value)) == value.lower()
        except ValueError:
            return False

    @staticmethod
    def isUlid(value: Any) -> bool:
        return isinstance(value, str) and len(value) == 26 and all(character in _ULID_ALPHABET for character in value.upper()) and value[0] <= "7"

    @staticmethod
    def substrCount(haystack: str, needle: str) -> int:
        return haystack.count(needle)

    @staticmethod
    def position(haystack: str, needle: str, offset: int = 0) -> int | None:
        index = haystack.find(needle, offset)
        return None if index < 0 else index

    @staticmethod
    def length(value: str) -> int:
        return len(value)

    @staticmethod
    def wordCount(value: str) -> int:
        return len(re.findall(r"[A-Za-z0-9_'\-]+", value))

    # Case and shape -----------------------------------------------------------------------------------

    @staticmethod
    def camel(value: str) -> str:
        return _camel(Str.studly(value))

    @staticmethod
    def studly(value: str) -> str:
        words = re.split(r"[\s_\-]+", value.strip())
        return "".join(word[:1].upper() + word[1:] for word in words if word)

    @staticmethod
    def pascal(value: str) -> str:
        return Str.studly(value)

    @staticmethod
    def snake(value: str, delimiter: str = "_") -> str:
        if " " in value or "-" in value:
            value = re.sub(r"[\s\-]+", delimiter, value.strip())
        return _snake(value).replace("_", delimiter) if delimiter != "_" else _snake(value)

    @staticmethod
    def kebab(value: str) -> str:
        return Str.snake(value, "-")

    @staticmethod
    def headline(value: str) -> str:
        parts = re.split(r"[\s_\-]+", value.strip())
        words: list[str] = []
        for part in parts:
            words.extend(re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", part).split())
        return " ".join(word[:1].upper() + word[1:] for word in words if word)

    @staticmethod
    def title(value: str) -> str:
        return " ".join(word[:1].upper() + word[1:].lower() for word in value.split(" "))

    @staticmethod
    def apa(value: str) -> str:
        minor = {"a", "an", "and", "as", "at", "but", "by", "for", "if", "in", "nor", "of", "on", "or", "so", "the", "to", "up", "yet"}
        words = value.lower().split(" ")
        return " ".join(word if (0 < index < len(words) - 1 and word in minor) else word[:1].upper() + word[1:] for index, word in enumerate(words))

    @staticmethod
    def lower(value: str) -> str:
        return value.lower()

    @staticmethod
    def upper(value: str) -> str:
        return value.upper()

    @staticmethod
    def ucfirst(value: str) -> str:
        return value[:1].upper() + value[1:]

    @staticmethod
    def lcfirst(value: str) -> str:
        return value[:1].lower() + value[1:]

    @staticmethod
    def ucwords(value: str) -> str:
        return " ".join(word[:1].upper() + word[1:] for word in value.split(" "))

    @staticmethod
    def ucsplit(value: str) -> list[str]:
        return [part for part in re.split(r"(?=[A-Z])", value) if part]

    @staticmethod
    def plural(value: str, count: int | Iterable[Any] = 2) -> str:
        number = count if isinstance(count, int) else len(list(count))
        return value if abs(number) == 1 else _plural(value)

    @staticmethod
    def pluralStudly(value: str, count: int = 2) -> str:
        parts = Str.ucsplit(value)
        return "".join(parts[:-1]) + Str.plural(parts[-1], count) if parts else value

    @staticmethod
    def singular(value: str) -> str:
        return _singular(value)

    @staticmethod
    def ascii(value: str) -> str:
        return unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")

    @staticmethod
    def slug(title: str, separator: str = "-", dictionary: dict[str, str] | None = None) -> str:
        words = dictionary if dictionary is not None else {"@": "at"}
        text = Str.ascii(title)
        for key, replacement in words.items():
            text = text.replace(key, f"{separator}{replacement}{separator}")
        text = text.lower()
        text = re.sub(r"[^a-z0-9" + re.escape(separator) + r"\s]+", "", text)
        text = re.sub(r"[\s" + re.escape(separator) + r"]+", separator, text)
        return text.strip(separator)

    @staticmethod
    def squish(value: str) -> str:
        return re.sub(r"\s+", " ", value).strip()

    @staticmethod
    def trim(value: str, characters: str | None = None) -> str:
        return value.strip(characters)

    @staticmethod
    def ltrim(value: str, characters: str | None = None) -> str:
        return value.lstrip(characters)

    @staticmethod
    def rtrim(value: str, characters: str | None = None) -> str:
        return value.rstrip(characters)

    @staticmethod
    def reverse(value: str) -> str:
        return value[::-1]

    @staticmethod
    def swap(replacements: dict[str, str], subject: str) -> str:
        if not replacements:
            return subject
        pattern = re.compile("|".join(re.escape(key) for key in sorted(replacements, key=len, reverse=True)))
        return pattern.sub(lambda match: replacements[match.group(0)], subject)

    # Cutting and padding ------------------------------------------------------------------------------

    @staticmethod
    def limit(value: str, limit: int = 100, end: str = "...", preserveWords: bool = False) -> str:
        if len(value) <= limit:
            return value
        if not preserveWords:
            return value[:limit].rstrip() + end
        cut = value[: limit + 1]
        trimmed = cut.rsplit(" ", 1)[0] if " " in cut else cut[:limit]
        return trimmed.rstrip() + end

    @staticmethod
    def words(value: str, words: int = 100, end: str = "...") -> str:
        parts = value.split()
        if len(parts) <= words:
            return value
        match = re.match(r"^\s*(?:\S+\s*){1," + str(words) + "}", value)
        return (match.group(0).rstrip() if match else " ".join(parts[:words])) + end

    @staticmethod
    def substr(value: str, start: int, length: int | None = None) -> str:
        if length is None:
            return value[start:]
        if length < 0:
            return value[start:length]
        return value[start : start + length] if start >= 0 else value[start:][:length]

    @staticmethod
    def substrReplace(value: str, replace: str, offset: int = 0, length: int | None = None) -> str:
        if length is None:
            length = len(value)
        if offset < 0:
            offset = max(len(value) + offset, 0)
        end = offset + length if length >= 0 else len(value) + length
        return value[:offset] + replace + value[end:]

    @staticmethod
    def take(value: str, limit: int) -> str:
        return value[:limit] if limit >= 0 else value[limit:]

    @staticmethod
    def charAt(value: str, index: int) -> str | None:
        try:
            return value[index]
        except IndexError:
            return None

    @staticmethod
    def chopStart(value: str, needles: str | Iterable[str]) -> str:
        for needle in _listOf(needles):
            if needle and value.startswith(needle):
                return value[len(needle):]
        return value

    @staticmethod
    def chopEnd(value: str, needles: str | Iterable[str]) -> str:
        for needle in _listOf(needles):
            if needle and value.endswith(needle):
                return value[: -len(needle)]
        return value

    @staticmethod
    def start(value: str, prefix: str) -> str:
        return prefix + value.lstrip(prefix) if prefix else value

    @staticmethod
    def finish(value: str, cap: str) -> str:
        return value.rstrip(cap) + cap if cap else value

    @staticmethod
    def wrap(value: str, before: str, after: str | None = None) -> str:
        return before + value + (before if after is None else after)

    @staticmethod
    def unwrap(value: str, before: str, after: str | None = None) -> str:
        after = before if after is None else after
        if before and value.startswith(before):
            value = value[len(before):]
        if after and value.endswith(after):
            value = value[: -len(after)]
        return value

    @staticmethod
    def padBoth(value: str, length: int, pad: str = " ") -> str:
        return value.center(length, pad[:1]) if len(pad) == 1 else _padWith(value, length, pad, "both")

    @staticmethod
    def padLeft(value: str, length: int, pad: str = " ") -> str:
        return value.rjust(length, pad[:1]) if len(pad) == 1 else _padWith(value, length, pad, "left")

    @staticmethod
    def padRight(value: str, length: int, pad: str = " ") -> str:
        return value.ljust(length, pad[:1]) if len(pad) == 1 else _padWith(value, length, pad, "right")

    @staticmethod
    def mask(value: str, character: str, index: int, length: int | None = None) -> str:
        if character == "":
            return value
        start = index if index >= 0 else max(len(value) + index, 0)
        if start >= len(value):
            return value
        end = len(value) if length is None else (start + length if length >= 0 else len(value) + length)
        end = min(max(end, start), len(value))
        return value[:start] + character[0] * (end - start) + value[end:]

    @staticmethod
    def excerpt(text: str, phrase: str = "", options: dict[str, Any] | None = None) -> str | None:
        options = options or {}
        radius = int(options.get("radius", 100))
        omission = options.get("omission", "...")
        index = text.lower().find(phrase.lower()) if phrase else 0
        if index < 0:
            return None
        start = max(index - radius, 0)
        end = min(index + len(phrase) + radius, len(text))
        return (omission if start > 0 else "") + text[start:end].strip() + (omission if end < len(text) else "")

    # Replacing ----------------------------------------------------------------------------------------

    @staticmethod
    def replace(search: str | Iterable[str], replace: str | Iterable[str], subject: str, caseSensitive: bool = True) -> str:
        searches = _listOf(search)
        replacements = _listOf(replace) if not isinstance(replace, str) else [replace] * len(searches)
        for index, needle in enumerate(searches):
            replacement = replacements[index] if index < len(replacements) else ""
            if caseSensitive:
                subject = subject.replace(needle, replacement)
            else:
                subject = re.sub(re.escape(needle), lambda _match: replacement, subject, flags=re.IGNORECASE)
        return subject

    @staticmethod
    def replaceArray(search: str, replacements: Iterable[str], subject: str) -> str:
        for replacement in replacements:
            if search not in subject:
                break
            subject = subject.replace(search, str(replacement), 1)
        return subject

    @staticmethod
    def replaceFirst(search: str, replace: str, subject: str) -> str:
        return subject.replace(search, replace, 1) if search else subject

    @staticmethod
    def replaceLast(search: str, replace: str, subject: str) -> str:
        if not search:
            return subject
        head, found, tail = subject.rpartition(search)
        return head + replace + tail if found else subject

    @staticmethod
    def replaceStart(search: str, replace: str, subject: str) -> str:
        return replace + subject[len(search):] if search and subject.startswith(search) else subject

    @staticmethod
    def replaceEnd(search: str, replace: str, subject: str) -> str:
        return subject[: -len(search)] + replace if search and subject.endswith(search) else subject

    @staticmethod
    def replaceMatches(pattern: str, replace: str | Callable, subject: str, limit: int = 0) -> str:
        return re.sub(pattern, replace, subject, count=limit)

    @staticmethod
    def remove(search: str | Iterable[str], subject: str, caseSensitive: bool = True) -> str:
        return Str.replace(search, "", subject, caseSensitive)

    @staticmethod
    def match(pattern: str, subject: str) -> str:
        found = re.search(pattern, subject)
        if not found:
            return ""
        return found.group(1) if found.groups() else found.group(0)

    @staticmethod
    def matchAll(pattern: str, subject: str) -> list[str]:
        return [match.group(1) if match.groups() else match.group(0) for match in re.finditer(pattern, subject)]

    @staticmethod
    def isMatch(pattern: str | Iterable[str], subject: str) -> bool:
        return any(re.search(candidate, subject) for candidate in _listOf(pattern))

    @staticmethod
    def deduplicate(value: str, character: str = " ") -> str:
        return re.sub("(" + re.escape(character) + ")+", character, value)

    @staticmethod
    def wordWrap(value: str, characters: int = 75, breakWith: str = "\n", cutLongWords: bool = False) -> str:
        import textwrap

        return breakWith.join(textwrap.wrap(value, characters, break_long_words=cutLongWords, break_on_hyphens=False))

    @staticmethod
    def toBase64(value: str) -> str:
        import base64

        return base64.b64encode(value.encode()).decode()

    @staticmethod
    def fromBase64(value: str, strict: bool = False) -> str:
        import base64

        return base64.b64decode(value, validate=strict).decode()

    # Generating ---------------------------------------------------------------------------------------

    @staticmethod
    def random(length: int = 16) -> str:
        if Str._randomFactory is not None:
            return Str._randomFactory(length)
        alphabet = string.ascii_letters + string.digits
        return "".join(secrets.choice(alphabet) for _ in range(length))

    @staticmethod
    def password(length: int = 32, letters: bool = True, numbers: bool = True, symbols: bool = True, spaces: bool = False) -> str:
        pool = ""
        if letters:
            pool += string.ascii_letters
        if numbers:
            pool += string.digits
        if symbols:
            pool += "~!#$%^&*()-_.,<>?/\\{}[]|:;"
        if spaces:
            pool += " "
        return "".join(secrets.choice(pool or string.ascii_letters) for _ in range(length))

    @staticmethod
    def uuid() -> str:
        return Str._uuidFactory() if Str._uuidFactory is not None else str(uuidModule.uuid4())

    @staticmethod
    def uuid7() -> str:
        timestamp = int(time.time() * 1000)
        randomBits = secrets.randbits(74)
        value = (timestamp << 80) | (0x7 << 76) | ((randomBits >> 62) << 64) | (0b10 << 62) | (randomBits & ((1 << 62) - 1))
        return str(uuidModule.UUID(int=value))

    @staticmethod
    def orderedUuid() -> str:
        return Str.uuid7()

    @staticmethod
    def ulid() -> str:
        timestamp = int(time.time() * 1000)
        characters = []
        for _ in range(10):
            characters.append(_ULID_ALPHABET[timestamp & 31])
            timestamp >>= 5
        randomPart = [secrets.choice(_ULID_ALPHABET) for _ in range(16)]
        return "".join(reversed(characters)) + "".join(randomPart)

    @staticmethod
    def createRandomStringsUsing(factory: Callable[[int], str] | None) -> None:
        Str._randomFactory = factory

    @staticmethod
    def createRandomStringsUsingSequence(sequence: dict[int, str] | list[str], whenMissing: Callable[[int], str] | None = None) -> None:
        values = list(sequence.values()) if isinstance(sequence, dict) else list(sequence)
        calls = {"index": 0}

        def nextValue(length: int) -> str:
            index = calls["index"]
            calls["index"] += 1
            if index < len(values):
                return values[index]
            return whenMissing(length) if whenMissing else "".join(randomModule.choices(string.ascii_letters, k=length))

        Str._randomFactory = nextValue

    @staticmethod
    def createRandomStringsNormally() -> None:
        Str._randomFactory = None

    @staticmethod
    def createUuidsUsing(factory: Callable[[], str] | None) -> None:
        Str._uuidFactory = factory

    @staticmethod
    def createUuidsUsingSequence(sequence: Iterable[str], whenMissing: Callable[[], str] | None = None) -> None:
        values = list(sequence)
        calls = {"index": 0}

        def nextValue() -> str:
            index = calls["index"]
            calls["index"] += 1
            if index < len(values):
                return values[index]
            return whenMissing() if whenMissing else str(uuidModule.uuid4())

        Str._uuidFactory = nextValue

    @staticmethod
    def createUuidsNormally() -> None:
        Str._uuidFactory = None

    @staticmethod
    def freezeUuids(callback: Callable[[str], Any] | None = None) -> str:
        frozen = Str.uuid()
        Str.createUuidsUsing(lambda: frozen)
        if callback is not None:
            try:
                callback(frozen)
            finally:
                Str.createUuidsNormally()
        return frozen

    # Fluent -------------------------------------------------------------------------------------------

    @staticmethod
    def of(value: Any) -> "Stringable":
        return Stringable(value)

    @staticmethod
    def doesntStartWith(haystack: str, needles: str | Iterable[str]) -> bool:
        return not Str.startsWith(haystack, needles)

    @staticmethod
    def doesntEndWith(haystack: str, needles: str | Iterable[str]) -> bool:
        return not Str.endsWith(haystack, needles)

    @staticmethod
    def numbers(value: str) -> str:
        """Only the digits: Str.numbers('(555) 123-4567') is '5551234567'."""
        return "".join(character for character in value if character.isdigit())

    @staticmethod
    def repeat(value: str, times: int) -> str:
        return value * times

    @staticmethod
    def transliterate(value: str, unknown: str = "?", strict: bool = False) -> str:
        """The closest ASCII spelling: accents dropped, other characters kept or, strict, replaced."""
        result = []
        for character in value:
            plain = unicodedata.normalize("NFKD", character).encode("ascii", "ignore").decode("ascii")
            if plain:
                result.append(plain)
            elif not strict and not unicodedata.combining(character):
                result.append(character if character.isascii() else unknown)
            elif strict:
                result.append(unknown)
        return "".join(result)

    @staticmethod
    def markdown(value: str, options: dict[str, Any] | None = None) -> str:
        """GitHub-flavoured Markdown to HTML. Uses the `markdown` package: pip install markdown."""
        return _markdownToHtml(value, inline=False)

    @staticmethod
    def inlineMarkdown(value: str, options: dict[str, Any] | None = None) -> str:
        """Markdown to HTML without the wrapping <p>, for a line of text."""
        return _markdownToHtml(value, inline=True)

    @staticmethod
    def toHtmlString(value: str) -> Any:
        """Marks the string as safe HTML, so {{ }} in a Fang view prints it without escaping."""
        from fang import HtmlString

        return HtmlString(value)


def _listOf(value: str | Iterable[str]) -> list[str]:
    return [value] if isinstance(value, str) else list(value)


def _padWith(value: str, length: int, pad: str, side: str) -> str:
    missing = length - len(value)
    if missing <= 0:
        return value
    if side == "left":
        return (pad * (missing // len(pad) + 1))[:missing] + value
    if side == "right":
        return value + (pad * (missing // len(pad) + 1))[:missing]
    left = missing // 2
    right = missing - left
    return (pad * (left // len(pad) + 1))[:left] + value + (pad * (right // len(pad) + 1))[:right]


def _markdownToHtml(value: str, inline: bool) -> str:
    try:
        import markdown as markdownPackage
    except ImportError as error:
        raise ImportError("Str.markdown needs the markdown package: pip install markdown") from error
    html = markdownPackage.markdown(value, extensions=["fenced_code", "tables"])
    if inline and html.startswith("<p>") and html.endswith("</p>") and html.count("<p>") == 1:
        html = html[3:-4]
    return html


class Stringable:
    """Str.of('hello').upper().append('!') : every Str method, chained, returning a new Stringable."""

    def __init__(this, value: Any = "") -> None:
        this.value = "" if value is None else str(value)

    def __str__(this) -> str:
        return this.value

    def __repr__(this) -> str:
        return f"Stringable({this.value!r})"

    def __eq__(this, other: object) -> bool:
        return this.value == (other.value if isinstance(other, Stringable) else other)

    def __hash__(this) -> int:
        return hash(this.value)

    def __len__(this) -> int:
        return len(this.value)

    def __bool__(this) -> bool:
        return bool(this.value)

    def __add__(this, other: Any) -> "Stringable":
        return Stringable(this.value + str(other))

    def __getattr__(this, name: str) -> Any:
        method = getattr(Str, name, None)
        if method is None:
            raise AttributeError(f"Stringable has no method {name}")
        return _lift(method, name, this)

    def toString(this) -> str:
        return this.value

    def toInteger(this) -> int:
        try:
            return int(this.value)
        except ValueError:
            return 0

    def toFloat(this) -> float:
        try:
            return float(this.value)
        except ValueError:
            return 0.0

    def toBoolean(this) -> bool:
        return this.value.strip().lower() in {"1", "true", "on", "yes"}

    def append(this, *values: Any) -> "Stringable":
        return Stringable(this.value + "".join(str(value) for value in values))

    def prepend(this, *values: Any) -> "Stringable":
        return Stringable("".join(str(value) for value in values) + this.value)

    def basename(this, suffix: str = "") -> "Stringable":
        import posixpath

        name = posixpath.basename(this.value.rstrip("/"))
        return Stringable(name[: -len(suffix)] if suffix and name.endswith(suffix) else name)

    def dirname(this, levels: int = 1) -> "Stringable":
        import posixpath

        value = this.value
        for _ in range(levels):
            value = posixpath.dirname(value)
        return Stringable(value)

    def explode(this, delimiter: str, limit: int | None = None) -> list[str]:
        return this.value.split(delimiter) if limit is None else this.value.split(delimiter, limit - 1)

    def split(this, pattern: str | int, limit: int = 0) -> list[str]:
        if isinstance(pattern, int):
            return [this.value[index : index + pattern] for index in range(0, len(this.value), pattern)]
        return [part for part in re.split(pattern, this.value, maxsplit=limit) if part != ""]

    def exactly(this, value: Any) -> bool:
        return this.value == str(value)

    def isEmpty(this) -> bool:
        return this.value == ""

    def isNotEmpty(this) -> bool:
        return this.value != ""

    def newLine(this, count: int = 1) -> "Stringable":
        return Stringable(this.value + "\n" * count)

    def pipe(this, callback: Callable[[str], Any]) -> "Stringable":
        return Stringable(callback(this.value))

    def tap(this, callback: Callable[["Stringable"], Any]) -> "Stringable":
        callback(this)
        return this

    def when(this, condition: Any, callback: Callable[["Stringable"], Any], default: Callable[["Stringable"], Any] | None = None) -> "Stringable":
        if condition:
            return Stringable(callback(this) or this.value)
        if default is not None:
            return Stringable(default(this) or this.value)
        return this

    def unless(this, condition: Any, callback: Callable[["Stringable"], Any], default: Callable[["Stringable"], Any] | None = None) -> "Stringable":
        return this.when(not condition, callback, default)

    def whenEmpty(this, callback: Callable[["Stringable"], Any]) -> "Stringable":
        return this.when(this.isEmpty(), callback)

    def whenNotEmpty(this, callback: Callable[["Stringable"], Any]) -> "Stringable":
        return this.when(this.isNotEmpty(), callback)

    def classBasename(this) -> "Stringable":
        return Stringable(this.value.rsplit(".", 1)[-1])

    def toDate(this, phpFormat: str | None = None, tz: Any = None) -> Any:
        """The string as a Carbon: parsed, or read with a format like 'd/m/Y'."""
        from venom.support.carbon import Carbon

        if phpFormat is None:
            return Carbon.parse(this.value, tz)
        return Carbon.createFromFormat(phpFormat, this.value, tz)

    def whenExactly(this, value: str, callback: Callable[["Stringable"], Any]) -> "Stringable":
        return this.when(this.value == value, callback)

    def whenNotExactly(this, value: str, callback: Callable[["Stringable"], Any]) -> "Stringable":
        return this.when(this.value != value, callback)

    def whenIs(this, pattern: str | Iterable[str], callback: Callable[["Stringable"], Any]) -> "Stringable":
        return this.when(Str.is_(pattern, this.value), callback)

    def whenIsAscii(this, callback: Callable[["Stringable"], Any]) -> "Stringable":
        return this.when(Str.isAscii(this.value), callback)

    def whenContains(this, needles: str | Iterable[str], callback: Callable[["Stringable"], Any]) -> "Stringable":
        return this.when(Str.contains(this.value, needles), callback)

    def whenStartsWith(this, needles: str | Iterable[str], callback: Callable[["Stringable"], Any]) -> "Stringable":
        return this.when(Str.startsWith(this.value, needles), callback)

    def whenEndsWith(this, needles: str | Iterable[str], callback: Callable[["Stringable"], Any]) -> "Stringable":
        return this.when(Str.endsWith(this.value, needles), callback)

    def test(this, pattern: str) -> bool:
        return Str.isMatch(pattern, this.value)

    def scan(this, pattern: str) -> list[str]:
        return Str.matchAll(pattern, this.value)

    def dump(this) -> "Stringable":
        print(this.value)
        return this


_RETURNS_STRING = {"replace", "swap", "after", "afterLast", "before", "beforeLast", "between", "betweenFirst", "camel", "studly", "pascal", "snake", "kebab",
                   "headline", "title", "apa", "lower", "upper", "ucfirst", "lcfirst", "ucwords", "plural", "pluralStudly", "singular",
                   "ascii", "slug", "squish", "trim", "ltrim", "rtrim", "reverse", "limit", "words", "substr", "substrReplace", "take",
                   "chopStart", "chopEnd", "start", "finish", "wrap", "unwrap", "padBoth", "padLeft", "padRight", "mask", "replaceArray",
                   "replaceFirst", "replaceLast", "replaceStart", "replaceEnd", "replaceMatches", "remove", "match", "deduplicate",
                   "wordWrap", "toBase64", "fromBase64", "excerpt", "numbers", "repeat", "transliterate",
                   "markdown", "inlineMarkdown"}
_SUBJECT_LAST = {"swap", "replace", "replaceArray", "replaceFirst", "replaceLast", "replaceStart", "replaceEnd", "replaceMatches",
                 "remove", "match", "matchAll", "isMatch", "is_"}


def _lift(method: Callable, name: str, target: Stringable) -> Callable:
    def call(*args: Any, **kwargs: Any) -> Any:
        if name in _SUBJECT_LAST:
            if name == "replaceMatches":
                result = method(args[0], args[1], target.value, *args[2:], **kwargs)
            else:
                result = method(*args, target.value, **kwargs)
        else:
            result = method(target.value, *args, **kwargs)
        return Stringable(result) if name in _RETURNS_STRING and isinstance(result, str) else result

    return call


def str_(value: Any = None) -> Any:
    """str_() with no argument gives the Str class; with a value, a Stringable."""
    return Str if value is None else Stringable(value)


__all__ = ["Str", "Stringable", "str_"]
