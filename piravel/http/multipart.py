"""multipart/form-data, parsed by hand: fields and uploaded files from a browser form.

Field names follow PHP's rules, as Laravel apps expect: `name[]` collects a list, `user[name]`
nests, and a repeated plain name keeps its last value. Nothing is written to disk; an upload lives in
memory until the controller stores it (`request.file('avatar').store('avatars')`).
"""

from __future__ import annotations

import re
from typing import Any

from piravel_validation import UploadedFile


def parseMultipart(body: bytes, contentType: str) -> tuple[dict[str, Any], dict[str, Any]]:
    boundaryMatch = re.search(r'boundary="?([^";]+)"?', contentType or "")
    if not boundaryMatch or not body:
        return {}, {}
    boundary = boundaryMatch.group(1).encode("latin-1")
    fields: dict[str, Any] = {}
    files: dict[str, Any] = {}
    for part in body.split(b"--" + boundary)[1:]:
        if part.startswith(b"--"):
            break
        part = part.lstrip(b"\r\n")
        headerBlock, separator, content = part.partition(b"\r\n\r\n")
        if not separator:
            continue
        if content.endswith(b"\r\n"):
            content = content[:-2]
        headers = _parseHeaders(headerBlock)
        disposition = headers.get("content-disposition", "")
        name = _dispositionValue(disposition, "name")
        if name is None:
            continue
        filename = _dispositionValue(disposition, "filename")
        if filename is not None:
            if filename == "" and not content:
                continue
            upload = UploadedFile(filename, content, headers.get("content-type") or None)
            storeInput(files, name, upload)
        else:
            storeInput(fields, name, content.decode("utf-8", "replace"))
    return fields, files


def _parseHeaders(block: bytes) -> dict[str, str]:
    headers: dict[str, str] = {}
    for line in block.decode("utf-8", "replace").split("\r\n"):
        name, separator, value = line.partition(":")
        if separator:
            headers[name.strip().lower()] = value.strip()
    return headers


def _dispositionValue(disposition: str, key: str) -> str | None:
    match = re.search(rf'{key}\*?=(?:"((?:[^"\\]|\\.)*)"|([^;]+))', disposition)
    if not match:
        return None
    value = match.group(1) if match.group(1) is not None else match.group(2)
    if value.lower().startswith("utf-8''"):
        from urllib.parse import unquote

        value = unquote(value[7:])
    return value.replace('\\"', '"').strip()


def storeInput(target: dict[str, Any], name: str, value: Any) -> None:
    """PHP's form rules: `tags[]` collects into a list, `user[name]` nests, and a repeated plain
    name keeps its last value, so a hidden `published=0` before a checked `published=1` reads 1."""
    if name.endswith("[]") and "[" not in name[:-2]:
        target.setdefault(name[:-2], []).append(value)
        return
    nested = re.fullmatch(r"([^\[\]]+)((?:\[[^\[\]]*\])+)", name)
    if nested:
        keys = [nested.group(1)] + re.findall(r"\[([^\[\]]*)\]", nested.group(2))
        current = target
        for key in keys[:-1]:
            current = current.setdefault(key, {})
        last = keys[-1]
        if last == "":
            current.setdefault("_list", []).append(value)
        else:
            current[last] = value
        return
    target[name] = value


def parseFormPairs(pairs: list[tuple[str, str]]) -> dict[str, Any]:
    """A query string or urlencoded body, as decoded (name, value) pairs, into Laravel's input shape."""
    values: dict[str, Any] = {}
    for name, value in pairs:
        storeInput(values, name, value)
    return values
