"""Logging: Laravel's Log facade and channel drivers, in the core.

    from venom import Log

    Log.info('User signed in', {'id': user.id})
    Log.channel('slack').critical('Disk full')
    Log.stack(['single', 'stderr']).error('Both places')
    Log.withContext({'request_id': rid}).debug('...')

config/logging.py has Laravel's shape: a default channel and `channels` with drivers single,
daily, stack, stderr, stdout, errorlog, syslog, slack (an incoming webhook), null, python (the
standard logging module) and custom (`via` names a callable that builds the channel). Lines look like Laravel's:

    [2026-12-09 10:15:02] local.ERROR: Payment failed {"order":7}

`Log.fake()` records instead of writing and gives assertLogged / assertNotLogged.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import os
import sys
import threading
import traceback
from pathlib import Path
from typing import Any, Callable

LEVELS = ["debug", "info", "notice", "warning", "error", "critical", "alert", "emergency"]
_RANK = {name: position for position, name in enumerate(LEVELS)}
_PYTHON_LEVELS = {"debug": logging.DEBUG, "info": logging.INFO, "notice": logging.INFO, "warning": logging.WARNING,
                  "error": logging.ERROR, "critical": logging.CRITICAL, "alert": logging.CRITICAL, "emergency": logging.CRITICAL}


class LogRecord:
    def __init__(this, level: str, message: str, context: dict[str, Any], channel: str) -> None:
        this.level = level
        this.message = message
        this.context = context
        this.channel = channel
        this.time = dt.datetime.now()

    def formatted(this, environment: str) -> str:
        stamp = this.time.strftime("%Y-%m-%d %H:%M:%S")
        line = f"[{stamp}] {environment}.{this.level.upper()}: {this.message}"
        context = _serialisableContext(this.context)
        if context:
            line += " " + json.dumps(context, default=str, ensure_ascii=False)
        return line


def _serialisableContext(context: dict[str, Any]) -> dict[str, Any]:
    cleaned: dict[str, Any] = {}
    for key, value in context.items():
        if isinstance(value, BaseException):
            cleaned[key] = "".join(traceback.format_exception(type(value), value, value.__traceback__)).rstrip()
        elif hasattr(value, "toDict"):
            cleaned[key] = value.toDict()
        else:
            cleaned[key] = value
    return cleaned


# Channels -------------------------------------------------------------------------------------------

class Channel:
    """One place log lines go. Subclasses write a record; this class filters by level."""

    def __init__(this, name: str, config: dict[str, Any]) -> None:
        this.name = name
        this.config = config
        this.minimum = str(config.get("level") or "debug").lower()

    def handles(this, level: str) -> bool:
        return _RANK.get(level, 0) >= _RANK.get(this.minimum, 0)

    def log(this, record: LogRecord) -> None:
        if this.handles(record.level):
            this.write(record)

    def write(this, record: LogRecord) -> None:
        raise NotImplementedError


class FileChannel(Channel):
    """single: one file, forever."""

    def __init__(this, name: str, config: dict[str, Any], basePath: Path | None, environment: Callable[[], str]) -> None:
        super().__init__(name, config)
        this.basePath = basePath
        this.environment = environment
        this.permission = config.get("permission")
        this._lock = threading.Lock()

    def path(this) -> Path:
        candidate = Path(str(this.config.get("path") or "storage/logs/venom.log"))
        if not candidate.is_absolute() and this.basePath is not None:
            candidate = this.basePath / candidate
        return candidate

    def write(this, record: LogRecord) -> None:
        path = this.path()
        path.parent.mkdir(parents=True, exist_ok=True)
        with this._lock, path.open("a", encoding="utf-8") as handle:
            handle.write(record.formatted(this.environment()) + "\n")
        if this.permission:
            try:
                os.chmod(path, int(str(this.permission), 8))
            except OSError:
                pass


class DailyChannel(FileChannel):
    """daily: venom-2026-12-09.log, the oldest removed after `days` (default 14)."""

    def path(this) -> Path:
        base = super().path()
        return base.with_name(f"{base.stem}-{dt.date.today().isoformat()}{base.suffix}")

    def write(this, record: LogRecord) -> None:
        super().write(record)
        this._prune()

    def _prune(this) -> None:
        days = int(this.config.get("days") or 14)
        if days <= 0:
            return
        base = FileChannel.path(this)
        cutoff = dt.date.today() - dt.timedelta(days=days)
        for file in base.parent.glob(f"{base.stem}-*{base.suffix}"):
            stamp = file.name[len(base.stem) + 1:-len(base.suffix) if base.suffix else None]
            try:
                when = dt.date.fromisoformat(stamp)
            except ValueError:
                continue
            if when < cutoff:
                try:
                    file.unlink()
                except OSError:
                    pass


class StreamChannel(Channel):
    """stderr / stdout."""

    def __init__(this, name: str, config: dict[str, Any], stream: Any, environment: Callable[[], str]) -> None:
        super().__init__(name, config)
        this.stream = stream
        this.environment = environment

    def write(this, record: LogRecord) -> None:
        stream = this.stream() if callable(this.stream) else this.stream
        stream.write(record.formatted(this.environment()) + "\n")
        stream.flush()


class PythonLoggingChannel(Channel):
    """python / errorlog: hand the line to the standard logging module, for hosts that collect it."""

    def __init__(this, name: str, config: dict[str, Any], environment: Callable[[], str]) -> None:
        super().__init__(name, config)
        this.logger = logging.getLogger(str(config.get("logger") or "venom"))
        this.environment = environment

    def write(this, record: LogRecord) -> None:
        this.logger.log(_PYTHON_LEVELS.get(record.level, logging.INFO), record.formatted(this.environment()))


class SyslogChannel(Channel):
    def __init__(this, name: str, config: dict[str, Any], environment: Callable[[], str]) -> None:
        super().__init__(name, config)
        this.environment = environment
        this.ident = str(config.get("ident") or "venom")

    def write(this, record: LogRecord) -> None:
        try:
            import syslog  # not on Windows

            syslog.openlog(this.ident)
            syslog.syslog(record.formatted(this.environment()))
        except ImportError:
            logging.getLogger(this.ident).log(_PYTHON_LEVELS.get(record.level, logging.INFO), record.formatted(this.environment()))


class SlackChannel(Channel):
    """slack: posts each line to an incoming webhook, through the Http client. Defaults to the
    critical level, as Laravel's does, so only what someone must see reaches the channel:

        'slack': {'driver': 'slack', 'url': env('LOG_SLACK_WEBHOOK_URL'), 'username': 'Venom Log',
                  'emoji': ':boom:', 'level': 'critical'}
    """

    COLORS = {"debug": "#cccccc", "info": "good", "notice": "good", "warning": "warning", "error": "danger",
              "critical": "danger", "alert": "danger", "emergency": "danger"}

    def __init__(this, name: str, config: dict[str, Any], environment: Callable[[], str]) -> None:
        super().__init__(name, {**config, "level": config.get("level") or "critical"})
        this.environment = environment
        this.url = str(config.get("url") or "")
        this.username = str(config.get("username") or "Venom Log")
        this.emoji = str(config.get("emoji") or ":boom:")
        this.short = bool(config.get("short", False))
        this.withContext = bool(config.get("context", True))

    def payload(this, record: LogRecord) -> dict[str, Any]:
        attachment: dict[str, Any] = {"color": this.COLORS.get(record.level, "danger"), "fallback": record.message,
                                      "ts": int(record.time.timestamp())}
        if this.short:
            attachment["title"] = f"{this.environment()}.{record.level.upper()}: {record.message}"
        else:
            attachment["title"] = "Message"
            attachment["text"] = record.message
            attachment["fields"] = [{"title": "Level", "value": record.level.upper(), "short": True},
                                    {"title": "Environment", "value": this.environment(), "short": True}]
            context = _serialisableContext(record.context) if this.withContext else {}
            if context:
                attachment["fields"].append({"title": "Context", "value": json.dumps(context, default=str, ensure_ascii=False),
                                             "short": False})
        payload: dict[str, Any] = {"username": this.username, "attachments": [attachment]}
        payload["icon_emoji" if this.emoji.startswith(":") else "icon_url"] = this.emoji
        if this.config.get("channel"):
            payload["channel"] = this.config["channel"]
        return payload

    def write(this, record: LogRecord) -> None:
        if not this.url:
            raise ValueError(f"Log channel [{this.name}] uses the slack driver but has no 'url'.")
        from venom.http.client import Http

        Http.asJson().post(this.url, this.payload(record)).throw()


class NullChannel(Channel):
    def write(this, record: LogRecord) -> None:
        pass


class StackChannel(Channel):
    def __init__(this, name: str, config: dict[str, Any], channels: list[Channel]) -> None:
        super().__init__(name, config)
        this.channels = channels
        this.ignoreExceptions = bool(config.get("ignore_exceptions", False))

    def write(this, record: LogRecord) -> None:
        for channel in this.channels:
            try:
                channel.log(record)
            except Exception:
                if not this.ignoreExceptions:
                    raise


class CallableChannel(Channel):
    """custom: `via` is a callable taking the record (or a channel factory returning a Channel)."""

    def __init__(this, name: str, config: dict[str, Any], callback: Callable[[LogRecord], Any]) -> None:
        super().__init__(name, config)
        this.callback = callback

    def write(this, record: LogRecord) -> None:
        this.callback(record)


class MemoryChannel(Channel):
    """What Log.fake() and the `array` driver write to."""

    def __init__(this, name: str = "array", config: dict[str, Any] | None = None) -> None:
        super().__init__(name, config or {})
        this.records: list[LogRecord] = []

    def write(this, record: LogRecord) -> None:
        this.records.append(record)


# Logger -----------------------------------------------------------------------------------------------

class Logger:
    """A channel with the eight level methods, plus per-call context."""

    def __init__(this, channel: Channel, manager: "LogManager", context: dict[str, Any] | None = None) -> None:
        this.channel = channel
        this.manager = manager
        this.context = dict(context or {})

    def withContext(this, context: dict[str, Any]) -> "Logger":
        return Logger(this.channel, this.manager, {**this.context, **context})

    def withoutContext(this) -> "Logger":
        return Logger(this.channel, this.manager, {})

    def log(this, level: str, message: Any, context: dict[str, Any] | None = None) -> None:
        level = str(level).lower()
        if level not in _RANK:
            raise ValueError(f"Unknown log level [{level}]. Use one of: {', '.join(LEVELS)}.")
        merged = {**this.manager.sharedContext, **this.context, **(context or {})}
        if isinstance(message, BaseException):
            merged.setdefault("exception", message)
            message = f"{type(message).__name__}: {message}"
        record = LogRecord(level, str(message), merged, this.channel.name)
        this.channel.log(record)
        for listener in this.manager.listeners:
            listener(record)

    def debug(this, message: Any, context: dict[str, Any] | None = None) -> None:
        this.log("debug", message, context)

    def info(this, message: Any, context: dict[str, Any] | None = None) -> None:
        this.log("info", message, context)

    def notice(this, message: Any, context: dict[str, Any] | None = None) -> None:
        this.log("notice", message, context)

    def warning(this, message: Any, context: dict[str, Any] | None = None) -> None:
        this.log("warning", message, context)

    def error(this, message: Any, context: dict[str, Any] | None = None) -> None:
        this.log("error", message, context)

    def critical(this, message: Any, context: dict[str, Any] | None = None) -> None:
        this.log("critical", message, context)

    def alert(this, message: Any, context: dict[str, Any] | None = None) -> None:
        this.log("alert", message, context)

    def emergency(this, message: Any, context: dict[str, Any] | None = None) -> None:
        this.log("emergency", message, context)

    def getLogger(this) -> Channel:
        return this.channel


class LogManager:
    def __init__(this) -> None:
        this.config: dict[str, Any] = {}
        this.basePath: Path | None = None
        this.environment: Callable[[], str] = lambda: "production"
        this.sharedContext: dict[str, Any] = {}
        this.listeners: list[Callable[[LogRecord], Any]] = []
        this._channels: dict[str, Channel] = {}
        this._customCreators: dict[str, Callable[[dict[str, Any]], Channel]] = {}
        this._fake: MemoryChannel | None = None

    def configure(this, settings: dict[str, Any] | None, basePath: Path | None, environment: Callable[[], str]) -> None:
        this.config = dict(settings) if isinstance(settings, dict) and settings.get("channels") else defaultConfig()
        this.basePath = basePath
        this.environment = environment
        this._channels = {}
        this._fake = None
        this.sharedContext = {}

    def getDefaultDriver(this) -> str:
        return str(this.config.get("default") or "stack")

    def channel(this, name: str | None = None) -> Logger:
        if this._fake is not None:
            return Logger(this._fake, this)
        return Logger(this.resolve(name or this.getDefaultDriver()), this)

    def driver(this, name: str | None = None) -> Logger:
        return this.channel(name)

    def stack(this, channels: list[str], name: str = "on-demand") -> Logger:
        if this._fake is not None:
            return Logger(this._fake, this)
        return Logger(StackChannel(name, {}, [this.resolve(item) for item in channels]), this)

    def build(this, config: dict[str, Any]) -> Logger:
        return Logger(this.create("on-demand", config), this)

    def resolve(this, name: str) -> Channel:
        if name not in this._channels:
            channels = this.config.get("channels") or {}
            if name not in channels:
                if name == "emergency":
                    this._channels[name] = FileChannel("emergency", {"path": "storage/logs/venom.log"}, this.basePath, this.environment)
                    return this._channels[name]
                raise ValueError(f"Log channel [{name}] is not defined. Add it to config/logging.py under 'channels'.")
            this._channels[name] = this.create(name, dict(channels[name]))
        return this._channels[name]

    def create(this, name: str, config: dict[str, Any]) -> Channel:
        driver = str(config.get("driver") or "single").lower()
        if driver in this._customCreators:
            return this._customCreators[driver](config)
        if driver == "single":
            return FileChannel(name, config, this.basePath, this.environment)
        if driver == "daily":
            return DailyChannel(name, config, this.basePath, this.environment)
        if driver == "stack":
            return StackChannel(name, config, [this.resolve(item) for item in config.get("channels") or []])
        if driver == "stderr":
            return StreamChannel(name, config, lambda: sys.stderr, this.environment)
        if driver == "stdout":
            return StreamChannel(name, config, lambda: sys.stdout, this.environment)
        if driver in ("errorlog", "python", "monolog"):
            return PythonLoggingChannel(name, config, this.environment)
        if driver == "syslog":
            return SyslogChannel(name, config, this.environment)
        if driver == "slack":
            return SlackChannel(name, config, this.environment)
        if driver == "null":
            return NullChannel(name, config)
        if driver == "array":
            return MemoryChannel(name, config)
        if driver == "custom":
            via = config.get("via")
            if isinstance(via, str):
                via = _importCallable(via)
            if via is None:
                raise ValueError(f"Log channel [{name}] uses the custom driver but names no 'via' callable.")
            built = via(config)
            return built if isinstance(built, Channel) else CallableChannel(name, config, built if callable(built) else via)
        raise ValueError(f"Unsupported log driver [{driver}]. Register it with Log.extend('{driver}', factory).")

    def extend(this, driver: str, creator: Callable[[dict[str, Any]], Channel]) -> None:
        this._customCreators[driver.lower()] = creator
        this._channels = {}

    def forgetChannel(this, name: str | None = None) -> None:
        if name is None:
            this._channels = {}
        else:
            this._channels.pop(name, None)

    def fake(this) -> "LogFake":
        this._fake = MemoryChannel("fake")
        return LogFake(this._fake)

    def restore(this) -> None:
        this._fake = None


def _importCallable(dotted: str) -> Callable:
    import importlib

    module, _colon, attribute = dotted.replace(":", ".").rpartition(".")
    return getattr(importlib.import_module(module), attribute)


class LogFake:
    def __init__(this, channel: MemoryChannel) -> None:
        this.channel = channel

    def records(this) -> list[LogRecord]:
        return list(this.channel.records)

    def logged(this, level: str | None = None, callback: Callable[[LogRecord], bool] | None = None) -> list[LogRecord]:
        return [record for record in this.channel.records
                if (level is None or record.level == level.lower()) and (callback is None or callback(record))]

    def assertLogged(this, level: str, callback: Callable[[LogRecord], bool] | str | None = None) -> None:
        if isinstance(callback, str):
            text = callback
            callback = lambda record: text in record.message  # noqa: E731
        assert this.logged(level, callback), f"Nothing was logged at [{level}] that matches."

    def assertNotLogged(this, level: str, callback: Callable[[LogRecord], bool] | str | None = None) -> None:
        if isinstance(callback, str):
            text = callback
            callback = lambda record: text in record.message  # noqa: E731
        assert not this.logged(level, callback), f"Something was logged at [{level}] that should not have been."

    def assertNothingLogged(this) -> None:
        assert not this.channel.records, f"{len(this.channel.records)} record(s) were logged."


def defaultConfig() -> dict[str, Any]:
    from venom.support.env import env

    return {
        "default": env("LOG_CHANNEL", "stack"),
        "channels": {
            "stack": {"driver": "stack", "channels": ["single"], "ignore_exceptions": False},
            "single": {"driver": "single", "path": "storage/logs/venom.log", "level": env("LOG_LEVEL", "debug")},
            "daily": {"driver": "daily", "path": "storage/logs/venom.log", "level": env("LOG_LEVEL", "debug"), "days": 14},
            "stderr": {"driver": "stderr", "level": env("LOG_LEVEL", "debug")},
            "null": {"driver": "null"},
            "emergency": {"driver": "single", "path": "storage/logs/venom.log"},
        },
    }


class LogFacade:
    manager = LogManager()

    @classmethod
    def channel(cls, name: str | None = None) -> Logger:
        return cls.manager.channel(name)

    @classmethod
    def driver(cls, name: str | None = None) -> Logger:
        return cls.manager.channel(name)

    @classmethod
    def stack(cls, channels: list[str], name: str = "on-demand") -> Logger:
        return cls.manager.stack(channels, name)

    @classmethod
    def build(cls, config: dict[str, Any]) -> Logger:
        return cls.manager.build(config)

    @classmethod
    def withContext(cls, context: dict[str, Any]) -> Logger:
        return cls.manager.channel().withContext(context)

    @classmethod
    def shareContext(cls, context: dict[str, Any]) -> None:
        cls.manager.sharedContext.update(context)

    @classmethod
    def flushSharedContext(cls) -> None:
        cls.manager.sharedContext = {}

    @classmethod
    def listen(cls, callback: Callable[[LogRecord], Any]) -> None:
        cls.manager.listeners.append(callback)

    @classmethod
    def extend(cls, driver: str, creator: Callable[[dict[str, Any]], Channel]) -> None:
        cls.manager.extend(driver, creator)

    @classmethod
    def getDefaultDriver(cls) -> str:
        return cls.manager.getDefaultDriver()

    @classmethod
    def forgetChannel(cls, name: str | None = None) -> None:
        cls.manager.forgetChannel(name)

    @classmethod
    def log(cls, level: str, message: Any, context: dict[str, Any] | None = None) -> None:
        cls.manager.channel().log(level, message, context)

    @classmethod
    def debug(cls, message: Any, context: dict[str, Any] | None = None) -> None:
        cls.log("debug", message, context)

    @classmethod
    def info(cls, message: Any, context: dict[str, Any] | None = None) -> None:
        cls.log("info", message, context)

    @classmethod
    def notice(cls, message: Any, context: dict[str, Any] | None = None) -> None:
        cls.log("notice", message, context)

    @classmethod
    def warning(cls, message: Any, context: dict[str, Any] | None = None) -> None:
        cls.log("warning", message, context)

    @classmethod
    def error(cls, message: Any, context: dict[str, Any] | None = None) -> None:
        cls.log("error", message, context)

    @classmethod
    def critical(cls, message: Any, context: dict[str, Any] | None = None) -> None:
        cls.log("critical", message, context)

    @classmethod
    def alert(cls, message: Any, context: dict[str, Any] | None = None) -> None:
        cls.log("alert", message, context)

    @classmethod
    def emergency(cls, message: Any, context: dict[str, Any] | None = None) -> None:
        cls.log("emergency", message, context)

    @classmethod
    def fake(cls) -> LogFake:
        return cls.manager.fake()

    @classmethod
    def restore(cls) -> None:
        cls.manager.restore()


Log = LogFacade


def bootLogging(app: Any) -> LogManager:
    from venom.support.config import config

    Log.manager.configure(config("logging"), app.basePath, lambda: str(config("app.env") or "production"))
    return Log.manager


__all__ = ["Channel", "FileChannel", "DailyChannel", "LEVELS", "Log", "LogFacade", "LogFake", "LogManager", "LogRecord",
           "Logger", "MemoryChannel", "SlackChannel", "StackChannel", "bootLogging", "defaultConfig"]
