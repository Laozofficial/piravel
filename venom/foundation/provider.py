"""Service providers: the place an application wires itself up.

bootstrap/providers.py lists them. The application calls register() on every
provider first, then boot() on every provider, exactly as Laravel does.

A package's provider offers files to copy into the app with publishes(), which
`venom vendor:publish` copies:

    class CourierServiceProvider(ServiceProvider):
        def boot(this):
            this.publishes({'config/courier.py': config_path('courier.py')}, 'courier-config')
"""

from __future__ import annotations

import inspect
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from venom.foundation.application import Application


class ServiceProvider:
    # Every publishable path, by provider ("module.Class") and by tag, filled as providers boot
    publishables: dict[str, dict[str, str]] = {}
    publishGroups: dict[str, dict[str, str]] = {}

    def __init__(this, app: "Application") -> None:
        this.app = app

    def register(this) -> None:
        pass

    def boot(this) -> None:
        pass

    def publishes(this, paths: dict[Any, Any], groups: str | list[str] | None = None) -> None:
        """Offer files or folders to copy into the app: {source: destination}. A relative source is
        read next to the provider's own module; a relative destination lands in the app's base path."""
        resolved = {str(this._sourcePath(source)): str(this._destinationPath(destination)) for source, destination in paths.items()}
        ServiceProvider.publishables.setdefault(this.providerName(), {}).update(resolved)
        for group in ([groups] if isinstance(groups, str) else list(groups or [])):
            ServiceProvider.publishGroups.setdefault(group, {}).update(resolved)

    @classmethod
    def providerName(cls) -> str:
        return f"{cls.__module__}.{cls.__qualname__}"

    def _sourcePath(this, source: Any) -> Path:
        path = Path(source)
        if path.is_absolute():
            return path
        module = inspect.getmodule(type(this))
        folder = Path(module.__file__).resolve().parent if module is not None and getattr(module, "__file__", None) else Path.cwd()
        return folder / path

    def _destinationPath(this, destination: Any) -> Path:
        path = Path(destination)
        if path.is_absolute():
            return path
        base = getattr(this.app, "basePath", None)
        return Path(base) / path if base is not None else path

    @classmethod
    def pathsToPublish(cls, provider: str | None = None, group: str | None = None) -> dict[str, str]:
        """The {source: destination} pairs for a provider, a tag, both (their overlap) or neither (all)."""
        if provider is None and group is None:
            merged: dict[str, str] = {}
            for paths in cls.publishables.values():
                merged.update(paths)
            return merged
        byProvider = cls.publishables.get(provider, {}) if provider else None
        byGroup = cls.publishGroups.get(group, {}) if group else None
        if byProvider is not None and byGroup is not None:
            return {source: destination for source, destination in byProvider.items() if source in byGroup}
        return dict(byProvider if byProvider is not None else byGroup or {})

    @classmethod
    def publishableProviders(cls) -> list[str]:
        return sorted(cls.publishables)

    @classmethod
    def publishableGroups(cls) -> list[str]:
        return sorted(cls.publishGroups)

    @classmethod
    def forgetPublishables(cls) -> None:
        cls.publishables = {}
        cls.publishGroups = {}
