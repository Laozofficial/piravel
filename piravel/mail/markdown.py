"""Markdown mail: Blade components (`<x-mail::message>`, `<x-mail::button>`, `<x-mail::panel>`,
`<x-mail::table>`, `<x-mail::subcopy>`) around Markdown text, rendered twice: an HTML version
with the theme's CSS inlined, and a plain text version.

    <x-mail::message>
    # Order Shipped
    Your order has shipped!

    <x-mail::button :url="$url">View Order</x-mail::button>

    Thanks,<br>
    {{ config('app.name') }}
    </x-mail::message>

Publish the components into resources/views/vendor/mail/{html,text} to change them;
a theme is a CSS file next to them in html/themes/<name>.css (config mail.markdown.theme).
"""

from __future__ import annotations

import html as htmlModule
import re
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

from piravel_blade import Blade as BladeFactory
from piravel_blade.runtime import HtmlString

RESOURCES = Path(__file__).resolve().parent / "resources" / "views"


class Markdown:
    def __init__(this) -> None:
        this.themeName = "default"
        this.componentPaths: list[Path] = []
        this._html: BladeFactory | None = None
        this._text: BladeFactory | None = None

    def theme(this, name: str) -> "Markdown":
        this.themeName = name
        return this

    def loadComponentsFrom(this, paths: list[str | Path]) -> "Markdown":
        this.componentPaths = [Path(path) for path in paths]
        this._html = this._text = None
        return this

    def configure(this, settings: dict[str, Any] | None) -> "Markdown":
        settings = settings or {}
        this.themeName = str(settings.get("theme") or "default")
        this.componentPaths = [Path(path) for path in settings.get("paths") or []]
        this._html = this._text = None
        return this

    # Rendering --------------------------------------------------------------------------------------

    def render(this, view: str, data: dict[str, Any] | None = None, inlineCss: bool = True, theme: str | None = None) -> str:
        rendered = this.htmlBlade().render(view, {**(data or {}), "__mailFormat": "html"})
        css = this.themeCss(theme or this.themeName)
        return inlineStyles(rendered, css) if inlineCss and css else rendered

    def renderText(this, view: str, data: dict[str, Any] | None = None) -> str:
        rendered = this.textBlade().render(view, {**(data or {}), "__mailFormat": "text"})
        collapsed = re.sub(r"(\r?\n){3,}", "\n\n", rendered)
        return htmlModule.unescape(collapsed).strip() + "\n"

    def themeCss(this, theme: str) -> str:
        """A theme is `default`, the name of a CSS file in a published html/themes folder, or a path."""
        candidate = Path(theme)
        if candidate.suffix == ".css" and candidate.is_file():
            return candidate.read_text(encoding="utf-8")
        for folder in this._htmlPaths():
            file = folder / "themes" / f"{theme}.css"
            if file.is_file():
                return file.read_text(encoding="utf-8")
        fallback = RESOURCES / "html" / "themes" / "default.css"
        return fallback.read_text(encoding="utf-8") if fallback.is_file() else ""

    @staticmethod
    def parse(text: Any) -> HtmlString:
        return HtmlString(markdownToHtml(str(text)))

    # Blade factories --------------------------------------------------------------------------------

    def htmlBlade(this) -> BladeFactory:
        if this._html is None:
            this._html = this._factory(this._htmlPaths())
        return this._html

    def textBlade(this) -> BladeFactory:
        if this._text is None:
            this._text = this._factory(this._textPaths())
        return this._text

    def _htmlPaths(this) -> list[Path]:
        return [*(path / "html" for path in this.componentPaths), RESOURCES / "html"]

    def _textPaths(this) -> list[Path]:
        return [*(path / "text" for path in this.componentPaths), RESOURCES / "text"]

    def _factory(this, componentFolders: list[Path]) -> BladeFactory:
        """A Blade that finds the mail components first and the project's views after them, sharing
        the project's helpers and directives so templates behave as they do everywhere else."""
        from piravel.view import Blade as projectBlade

        factory = BladeFactory([*componentFolders, *projectBlade.paths])
        factory.shared = projectBlade.shared
        factory.customDirectives = projectBlade.customDirectives
        factory.environment = projectBlade.environment
        factory.errors = projectBlade.errors
        factory.csrfToken = projectBlade.csrfToken
        factory.authCheck = projectBlade.authCheck
        factory.share("markdown", Markdown.parse)
        factory.share("strip_tags", stripTags)
        factory.share("date", phpDate)
        factory.share("trim", lambda value, characters=None: str(value).strip(characters))
        return factory


def stripTags(value: Any) -> str:
    """PHP's strip_tags, for the text versions of the components."""
    return re.sub(r"<[^>]*>", "", str(value))


def phpDate(format: str, timestamp: Any = None) -> str:
    """The slice of PHP's date() a mail footer uses: Y m d H i s D M j n."""
    import datetime as dt

    moment = timestamp if isinstance(timestamp, dt.datetime) else dt.datetime.now()
    table = {"Y": "%Y", "m": "%m", "d": "%d", "H": "%H", "i": "%M", "s": "%S", "D": "%a", "M": "%b", "j": str(moment.day),
             "n": str(moment.month), "y": "%y", "l": "%A", "F": "%B"}
    return "".join(moment.strftime(table[character]) if character in table and table[character].startswith("%")
                   else table.get(character, character) for character in format)


# Markdown to HTML -------------------------------------------------------------------------------------

_FENCE = re.compile(r"^(```|~~~)\s*(\w+)?\s*$")
_HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
_RULE = re.compile(r"^(\*\s*){3,}$|^(-\s*){3,}$|^(_\s*){3,}$")
_BULLET = re.compile(r"^(\s*)[-*+]\s+(.*)$")
_NUMBERED = re.compile(r"^(\s*)\d+[.)]\s+(.*)$")
_QUOTE = re.compile(r"^>\s?(.*)$")
_TABLE_SEPARATOR = re.compile(r"^\|?\s*:?-{1,}:?\s*(\|\s*:?-{1,}:?\s*)*\|?\s*$")
_HTML_BLOCK = re.compile(r"^\s*<(/?)([A-Za-z][\w-]*)")
_BLOCK_TAGS = {"table", "div", "p", "ul", "ol", "li", "blockquote", "pre", "tr", "td", "th", "tbody", "thead", "tfoot",
               "h1", "h2", "h3", "h4", "h5", "h6", "hr", "img", "center", "section", "header", "footer", "span", "a",
               "br", "strong", "em", "b", "i", "small", "font"}


def markdownToHtml(source: str) -> str:
    """The Markdown a mail template needs: headings, paragraphs, emphasis, links, images, lists,
    quotes, code, rules, pipe tables, and raw HTML left as it is."""
    lines = source.replace("\r\n", "\n").split("\n")
    out: list[str] = []
    index = 0
    while index < len(lines):
        line = lines[index]
        stripped = line.strip()
        if not stripped:
            index += 1
            continue
        fence = _FENCE.match(stripped)
        if fence:
            marker = fence.group(1)
            code: list[str] = []
            index += 1
            while index < len(lines) and lines[index].strip() != marker:
                code.append(lines[index])
                index += 1
            index += 1
            language = f' class="language-{fence.group(2)}"' if fence.group(2) else ""
            out.append(f"<pre><code{language}>{htmlModule.escape(chr(10).join(code))}</code></pre>")
            continue
        heading = _HEADING.match(stripped)
        if heading:
            level = len(heading.group(1))
            out.append(f"<h{level}>{inlineMarkdown(heading.group(2))}</h{level}>")
            index += 1
            continue
        if _RULE.match(stripped):
            out.append("<hr>")
            index += 1
            continue
        if _HTML_BLOCK.match(line) and _HTML_BLOCK.match(line).group(2).lower() in _BLOCK_TAGS | {"x-mail"}:
            block = [line]
            index += 1
            while index < len(lines) and lines[index].strip():
                block.append(lines[index])
                index += 1
            out.append("\n".join(block))
            continue
        if _QUOTE.match(stripped):
            quoted: list[str] = []
            while index < len(lines) and _QUOTE.match(lines[index].strip()):
                quoted.append(_QUOTE.match(lines[index].strip()).group(1))
                index += 1
            out.append(f"<blockquote>\n{markdownToHtml(chr(10).join(quoted))}\n</blockquote>")
            continue
        if _BULLET.match(line) or _NUMBERED.match(line):
            html, index = _renderList(lines, index)
            out.append(html)
            continue
        if "|" in stripped and index + 1 < len(lines) and _TABLE_SEPARATOR.match(lines[index + 1].strip()):
            html, index = _renderTable(lines, index)
            out.append(html)
            continue
        paragraph: list[str] = []
        while index < len(lines) and lines[index].strip() and not _isBlockStart(lines[index]):
            paragraph.append(lines[index].rstrip())
            index += 1
            if paragraph[-1].endswith("  "):
                continue
        text = "\n".join(paragraph)
        text = re.sub(r"  \n", "<br>\n", text + ("" if not text.endswith("  ") else "\n")).rstrip("\n")
        out.append(f"<p>{inlineMarkdown(text)}</p>")
    return "\n".join(out)


def _isBlockStart(line: str) -> bool:
    stripped = line.strip()
    if _HEADING.match(stripped) or _RULE.match(stripped) or _FENCE.match(stripped) or _QUOTE.match(stripped):
        return True
    if _BULLET.match(line) or _NUMBERED.match(line):
        return True
    match = _HTML_BLOCK.match(line)
    return bool(match and match.group(2).lower() in _BLOCK_TAGS - {"a", "strong", "em", "b", "i", "small", "span", "br", "font", "img"})


def _renderList(lines: list[str], index: int) -> tuple[str, int]:
    ordered = bool(_NUMBERED.match(lines[index]))
    pattern = _NUMBERED if ordered else _BULLET
    baseIndent = len(pattern.match(lines[index]).group(1))
    items: list[list[str]] = []
    while index < len(lines):
        line = lines[index]
        match = pattern.match(line)
        if match and len(match.group(1)) == baseIndent:
            items.append([match.group(2)])
            index += 1
            continue
        if not line.strip():
            # A blank line ends the list unless the next line continues it
            if index + 1 < len(lines) and (pattern.match(lines[index + 1]) or lines[index + 1].startswith(" " * (baseIndent + 2))):
                index += 1
                continue
            break
        if items and (line.startswith(" " * (baseIndent + 2)) or _BULLET.match(line) or _NUMBERED.match(line)):
            items[-1].append(line[baseIndent + 2:] if line.startswith(" " * (baseIndent + 2)) else line)
            index += 1
            continue
        if items and not _isBlockStart(line):
            items[-1][0] += " " + line.strip()
            index += 1
            continue
        break
    tag = "ol" if ordered else "ul"
    rendered = []
    for item in items:
        first, rest = item[0], item[1:]
        inner = inlineMarkdown(first)
        if rest:
            nested = markdownToHtml("\n".join(rest))
            inner += "\n" + nested
        rendered.append(f"<li>{inner}</li>")
    return f"<{tag}>\n" + "\n".join(rendered) + f"\n</{tag}>", index


def _splitRow(line: str) -> list[str]:
    line = line.strip()
    if line.startswith("|"):
        line = line[1:]
    if line.endswith("|"):
        line = line[:-1]
    return [cell.strip() for cell in re.split(r"(?<!\\)\|", line)]


def _renderTable(lines: list[str], index: int) -> tuple[str, int]:
    headers = _splitRow(lines[index])
    alignments = []
    for cell in _splitRow(lines[index + 1]):
        left, right = cell.startswith(":"), cell.endswith(":")
        alignments.append("center" if left and right else "right" if right else "left" if left else None)
    index += 2
    rows: list[list[str]] = []
    while index < len(lines) and lines[index].strip() and "|" in lines[index]:
        rows.append(_splitRow(lines[index]))
        index += 1

    def cellTag(tag: str, content: str, position: int) -> str:
        align = alignments[position] if position < len(alignments) else None
        attribute = f' align="{align}"' if align else ""
        return f"<{tag}{attribute}>{inlineMarkdown(content)}</{tag}>"

    head = "".join(cellTag("th", cell, position) for position, cell in enumerate(headers))
    body = "\n".join("<tr>" + "".join(cellTag("td", cell, position) for position, cell in enumerate(row)) + "</tr>" for row in rows)
    return f"<table>\n<thead>\n<tr>{head}</tr>\n</thead>\n<tbody>\n{body}\n</tbody>\n</table>", index


_INLINE_CODE = re.compile(r"`([^`]+)`")
_IMAGE = re.compile(r"!\[([^\]]*)\]\(([^)\s]+)(?:\s+\"([^\"]*)\")?\)")
_LINK = re.compile(r"\[([^\]]+)\]\(([^)\s]+)(?:\s+\"([^\"]*)\")?\)")
_AUTOLINK = re.compile(r"<((?:https?|mailto):[^>\s]+)>")
_STRONG = re.compile(r"(\*\*|__)(?=\S)(.+?)(?<=\S)\1")
_EMPHASIS = re.compile(r"(?<![*\w])(\*|_)(?=\S)(.+?)(?<=\S)\1(?![*\w])")
_STRIKE = re.compile(r"~~(?=\S)(.+?)(?<=\S)~~")
_BARE_URL = re.compile(r"(?<![\"'=>\w/])(https?://[^\s<]+[^\s<.,;:!?)\]])")
_TAG = re.compile(r"</?[A-Za-z][\w-]*(?:\s+[^<>]*?)?/?>|<!--.*?-->", re.S)
_ENTITY = re.compile(r"&(#\d+|#x[0-9A-Fa-f]+|[A-Za-z][A-Za-z0-9]*);")


def inlineMarkdown(text: str) -> str:
    placeholders: list[str] = []

    def hold(markup: str) -> str:
        placeholders.append(markup)
        return f"\x00{len(placeholders) - 1}\x00"

    text = _INLINE_CODE.sub(lambda match: hold(f"<code>{htmlModule.escape(match.group(1))}</code>"), text)
    text = _TAG.sub(lambda match: hold(match.group(0)), text)
    text = _AUTOLINK.sub(lambda match: hold(f'<a href="{_safeUrl(match.group(1))}">{htmlModule.escape(match.group(1))}</a>'), text)
    text = _IMAGE.sub(lambda match: hold(
        f'<img src="{_safeUrl(match.group(2))}" alt="{htmlModule.escape(match.group(1))}"'
        + (f' title="{htmlModule.escape(match.group(3))}"' if match.group(3) else "") + ">"), text)
    text = _LINK.sub(lambda match: hold(
        f'<a href="{_safeUrl(match.group(2))}"' + (f' title="{htmlModule.escape(match.group(3))}"' if match.group(3) else "")
        + f">{inlineMarkdown(match.group(1))}</a>"), text)
    text = _BARE_URL.sub(lambda match: hold(f'<a href="{_safeUrl(match.group(1))}">{htmlModule.escape(match.group(1))}</a>'), text)
    text = _escapeText(text)
    text = _STRONG.sub(r"<strong>\2</strong>", text)
    text = _EMPHASIS.sub(r"<em>\2</em>", text)
    text = _STRIKE.sub(r"<del>\1</del>", text)
    text = text.replace("\\*", "*").replace("\\_", "_").replace("\\#", "#").replace("\\`", "`").replace("\\[", "[")

    def restore(match: re.Match) -> str:
        return placeholders[int(match.group(1))]

    return re.sub(r"\x00(\d+)\x00", restore, text)


def _escapeText(text: str) -> str:
    text = _ENTITY.sub(lambda match: f"\x01{match.group(1)}\x02", text)
    text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return text.replace("\x01", "&").replace("\x02", ";")


def _safeUrl(url: str) -> str:
    cleaned = url.strip()
    if re.match(r"^\s*(javascript|data|vbscript):", cleaned, re.I):
        return ""
    return htmlModule.escape(cleaned, quote=True)


# CSS inlining -----------------------------------------------------------------------------------------

_VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}


class _Rule:
    def __init__(this, selector: str, declarations: str, order: int) -> None:
        this.parts = [_compound(piece) for piece in re.split(r"\s*>\s*|\s+", selector.strip()) if piece]
        this.declarations = re.sub(r"\s+", " ", declarations).strip().rstrip(";")
        this.order = order
        this.specificity = (
            sum(1 for part in this.parts for item in part[2]),
            sum(len(part[1]) for part in this.parts),
            sum(1 for part in this.parts if part[0]),
        )


def _compound(piece: str) -> tuple[str | None, list[str], list[str]]:
    tag = re.match(r"^[A-Za-z][\w-]*|^\*", piece)
    tagName = tag.group(0).lower() if tag and tag.group(0) != "*" else None
    classes = re.findall(r"\.([\w-]+)", piece)
    ids = re.findall(r"#([\w-]+)", piece)
    return tagName, classes, ids


def parseCss(css: str) -> list[_Rule]:
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    # Nested blocks (media queries) stay in the <style> tag; only top level rules are inlined
    depth, buffer, rules, order = 0, "", [], 0
    index = 0
    while index < len(css):
        character = css[index]
        if character == "{":
            depth += 1
            if depth == 1:
                selectorText = buffer
                buffer = ""
            else:
                buffer += character
        elif character == "}":
            depth -= 1
            if depth == 0:
                if not selectorText.strip().startswith("@"):
                    for selector in selectorText.split(","):
                        if ":" in selector or "[" in selector or "+" in selector or "~" in selector:
                            continue
                        rules.append(_Rule(selector, buffer, order))
                        order += 1
                buffer = ""
            else:
                buffer += character
        else:
            buffer += character
        index += 1
    return rules


class _Inliner(HTMLParser):
    def __init__(this, rules: list[_Rule]) -> None:
        super().__init__(convert_charrefs=False)
        this.rules = rules
        this.out: list[str] = []
        this.stack: list[tuple[str, list[str], str | None]] = []

    def handle_starttag(this, tag: str, attributes: list[tuple[str, str | None]], selfClosing: bool = False) -> None:
        attributeMap = {name: value for name, value in attributes}
        classes = (attributeMap.get("class") or "").split()
        elementId = attributeMap.get("id")
        this.stack.append((tag.lower(), classes, elementId))
        matched = sorted((rule for rule in this.rules if _matches(rule, this.stack)), key=lambda rule: (rule.specificity, rule.order))
        if matched:
            inlined = "; ".join(rule.declarations for rule in matched if rule.declarations)
            existing = attributeMap.get("style")
            attributeMap["style"] = f"{inlined}; {existing}" if existing else inlined
        rendered = "".join(f' {name}="{htmlModule.escape(value, quote=True)}"' if value is not None else f" {name}"
                           for name, value in attributeMap.items())
        this.out.append(f"<{tag}{rendered}{' /' if selfClosing else ''}>")
        if selfClosing or tag.lower() in _VOID:
            this.stack.pop()

    def handle_startendtag(this, tag: str, attributes: list[tuple[str, str | None]]) -> None:
        this.handle_starttag(tag, attributes, selfClosing=True)

    def handle_endtag(this, tag: str) -> None:
        for position in range(len(this.stack) - 1, -1, -1):
            if this.stack[position][0] == tag.lower():
                del this.stack[position:]
                break
        this.out.append(f"</{tag}>")

    def handle_data(this, data: str) -> None:
        this.out.append(data)

    def handle_entityref(this, name: str) -> None:
        this.out.append(f"&{name};")

    def handle_charref(this, name: str) -> None:
        this.out.append(f"&#{name};")

    def handle_comment(this, data: str) -> None:
        this.out.append(f"<!--{data}-->")

    def handle_decl(this, decl: str) -> None:
        this.out.append(f"<!{decl}>")

    def handle_pi(this, data: str) -> None:
        this.out.append(f"<?{data}>")

    def unknown_decl(this, data: str) -> None:
        this.out.append(f"<![{data}]>")


def _matches(rule: _Rule, stack: list[tuple[str, list[str], str | None]]) -> bool:
    """Descendant matching: the last compound matches the element, earlier ones match ancestors in order."""
    parts = rule.parts
    if not parts or not _compoundMatches(parts[-1], stack[-1]):
        return False
    position = len(stack) - 2
    for part in reversed(parts[:-1]):
        while position >= 0 and not _compoundMatches(part, stack[position]):
            position -= 1
        if position < 0:
            return False
        position -= 1
    return True


def _compoundMatches(part: tuple[str | None, list[str], list[str]], element: tuple[str, list[str], str | None]) -> bool:
    tagName, classes, ids = part
    elementTag, elementClasses, elementId = element
    if tagName and tagName != elementTag:
        return False
    if any(name not in elementClasses for name in classes):
        return False
    return all(name == elementId for name in ids)


def inlineStyles(html: str, css: str) -> str:
    """Email clients drop <style> blocks, so every top level rule is copied onto the matching
    elements as a style attribute. The <style> block itself stays for the clients that read it."""
    inliner = _Inliner(parseCss(css))
    inliner.feed(html)
    inliner.close()
    return "".join(inliner.out)
