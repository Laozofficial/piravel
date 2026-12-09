"""Storage console commands: storage:link, storage:unlink."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

from piravel.console import Command
from piravel.support.project import basePath, bootApplication


def _links() -> dict[str, str]:
    from piravel.support.config import config

    links = config("filesystems.links")
    return dict(links) if isinstance(links, dict) else {"public/storage": "storage/app/public"}


def makeLink(link: Path, target: Path) -> str:
    """A symlink where the system allows one; on Windows a junction when it does not. Returns which."""
    target.mkdir(parents=True, exist_ok=True)
    link.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.symlink(str(target), str(link), target_is_directory=True)
        return "symlink"
    except OSError:
        if os.name != "nt":
            raise
    completed = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], capture_output=True, text=True)
    if completed.returncode != 0:
        raise OSError(completed.stderr.strip() or completed.stdout.strip() or "mklink failed")
    return "junction"


def removeLink(link: Path) -> bool:
    if link.is_symlink():
        link.unlink()
        return True
    if os.name == "nt" and link.is_dir() and _isJunction(link):
        # A junction is removed with rmdir, which never touches the files it points at
        os.rmdir(link)
        return True
    return False


def _isJunction(path: Path) -> bool:
    try:
        return os.path.realpath(path) != str(path.resolve(strict=False)) or bool(os.lstat(path).st_file_attributes & 0x400)  # type: ignore[attr-defined]
    except (OSError, AttributeError):
        return False


class StorageLinkCommand(Command):
    signature = "storage:link {--relative : Create the symbolic link using relative paths} {--force : Recreate existing links}"
    description = "Create the symbolic links configured for the application"

    def handle(this) -> int:
        bootApplication()
        root = basePath()
        for linkName, targetName in _links().items():
            link, target = root / linkName, Path(targetName) if Path(targetName).is_absolute() else root / targetName
            if link.exists() or link.is_symlink():
                if not this.hasOption("force"):
                    this.error(f"The [{linkName}] link already exists.")
                    continue
                removeLink(link)
            try:
                kind = makeLink(link, target)
            except OSError as error:
                this.error(f"Could not create the [{linkName}] link: {error}")
                return 1
            this.info(f"The [{linkName}] link has been connected to [{targetName}]" + (" as a junction." if kind == "junction" else "."))
        return 0


class StorageUnlinkCommand(Command):
    signature = "storage:unlink"
    description = "Delete existing symbolic links configured for the application"

    def handle(this) -> int:
        bootApplication()
        root = basePath()
        for linkName in _links():
            if removeLink(root / linkName):
                this.info(f"The [{linkName}] link has been deleted.")
        return 0
