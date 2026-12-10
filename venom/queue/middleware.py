"""Ready-made job middleware, Laravel's Illuminate\\Queue\\Middleware:

    from venom.queue.middleware import RateLimited, Skip, ThrottlesExceptions, WithoutOverlapping

    class ProcessPodcast(Job):
        def middleware(this):
            return [WithoutOverlapping(this.podcast.id).releaseAfter(60).expireAfter(180),
                    RateLimited('podcasts'),
                    ThrottlesExceptions(10, 5),
                    Skip.when(this.podcast.deleted)]

Each one has a handle(job, next) method, the same shape as a middleware of your own.
"""

from __future__ import annotations

from typing import Any, Callable


def _jobClassName(job: Any) -> str:
    cls = type(job)
    return f"{cls.__module__}.{cls.__qualname__}"


def _release(job: Any, delay: int) -> None:
    if hasattr(job, "release"):
        job.release(delay)


class WithoutOverlapping:
    """Only one job with the same key runs at a time. The others are released and tried again later.
    The lock lives in the cache, so every worker must share the same cache store."""

    def __init__(this, key: Any = "", releaseAfter: int = 0, expireAfter: int = 0) -> None:
        this.key = str(key)
        this.releaseAfterSeconds = int(releaseAfter)
        this.expireAfterSeconds = int(expireAfter)
        this.shouldRelease = True
        this.isShared = False
        this.prefix = "laravel-queue-overlap:"

    def releaseAfter(this, seconds: int) -> "WithoutOverlapping":
        this.releaseAfterSeconds = int(seconds)
        return this

    def expireAfter(this, seconds: int) -> "WithoutOverlapping":
        """Let the lock lapse after this many seconds, in case a worker dies while it holds it."""
        this.expireAfterSeconds = int(seconds)
        return this

    def dontRelease(this) -> "WithoutOverlapping":
        """Drop an overlapping job instead of trying it again."""
        this.shouldRelease = False
        return this

    def shared(this) -> "WithoutOverlapping":
        """Share the key across job classes, so different jobs about the same thing never overlap."""
        this.isShared = True
        return this

    def withPrefix(this, prefix: str) -> "WithoutOverlapping":
        this.prefix = prefix
        return this

    def getLockKey(this, job: Any) -> str:
        return this.prefix + this.key if this.isShared else f"{this.prefix}{_jobClassName(job)}:{this.key}"

    def handle(this, job: Any, next: Callable[[Any], Any]) -> Any:
        from venom.cache import Cache

        lock = Cache.lock(this.getLockKey(job), this.expireAfterSeconds)
        if lock.get():
            try:
                return next(job)
            finally:
                lock.release()
        if this.shouldRelease:
            _release(job, this.releaseAfterSeconds)
        return None


class RateLimited:
    """Run the job only as often as the named RateLimiter allows; release it until the limit resets.

        RateLimiter.for_('backups', lambda job: Limit.perHour(1).by(job.user.id))
    """

    def __init__(this, limiterName: str) -> None:
        this.limiterName = limiterName
        this.shouldRelease = True

    def dontRelease(this) -> "RateLimited":
        this.shouldRelease = False
        return this

    def handle(this, job: Any, next: Callable[[Any], Any]) -> Any:
        from venom.cache.limiter import RateLimiter, Unlimited

        limiter = RateLimiter.limiter(this.limiterName)
        if limiter is None:
            return next(job)
        result = limiter(job)
        limits = [item for item in (result if isinstance(result, (list, tuple)) else [result]) if item is not None]
        limits = [limit for limit in limits if not isinstance(limit, Unlimited)]
        for limit in limits:
            key = f"{this.limiterName}{limit.key}"
            if RateLimiter.tooManyAttempts(key, limit.maxAttempts):
                if this.shouldRelease:
                    _release(job, RateLimiter.availableIn(key))
                return None
        for limit in limits:
            RateLimiter.hit(f"{this.limiterName}{limit.key}", limit.decaySeconds)
        return next(job)


class ThrottlesExceptions:
    """After maxAttempts exceptions within decaySeconds, stop running the job and release it until
    the window passes: kind to a third party service that is down. As in Laravel 12 the window is
    in seconds, ThrottlesExceptions(10, 5 * 60), and backoff() in minutes."""

    def __init__(this, maxAttempts: int = 10, decaySeconds: float = 600) -> None:
        this.maxAttempts = int(maxAttempts)
        this.decaySeconds = int(decaySeconds)
        this.retryAfterSeconds = 0
        this.key = ""
        this.whenCallback: Callable[[BaseException], bool] | None = None
        this.deleteWhenCallback: Callable[[BaseException], bool] | None = None

    def by(this, key: Any) -> "ThrottlesExceptions":
        this.key = str(key)
        return this

    def backoff(this, minutes: float) -> "ThrottlesExceptions":
        """Wait this long before trying again after an exception (0 by default)."""
        this.retryAfterSeconds = int(minutes * 60)
        return this

    def when(this, callback: Callable[[BaseException], bool]) -> "ThrottlesExceptions":
        """Only count the exceptions the callback says yes to; others are raised as usual."""
        this.whenCallback = callback
        return this

    def deleteWhen(this, callback: Any) -> "ThrottlesExceptions":
        """Delete the job instead of throttling for these exceptions: an exception class or a callback."""
        if isinstance(callback, type):
            exceptionClass = callback
            callback = lambda error: isinstance(error, exceptionClass)  # noqa: E731
        this.deleteWhenCallback = callback
        return this

    def getKey(this, job: Any) -> str:
        return "laravel_throttles_exceptions:" + (this.key or _jobClassName(job))

    def handle(this, job: Any, next: Callable[[Any], Any]) -> Any:
        from venom.cache.limiter import RateLimiter

        key = this.getKey(job)
        if RateLimiter.tooManyAttempts(key, this.maxAttempts):
            _release(job, RateLimiter.availableIn(key) + this.retryAfterSeconds)
            return None
        try:
            result = next(job)
        except Exception as error:
            if this.whenCallback is not None and not this.whenCallback(error):
                raise
            if this.deleteWhenCallback is not None and this.deleteWhenCallback(error):
                if hasattr(job, "delete"):
                    job.delete()
                return None
            RateLimiter.hit(key, this.decaySeconds)
            _release(job, this.retryAfterSeconds)
            return None
        RateLimiter.clear(key)
        return result


class Skip:
    """Skip.when(condition) or Skip.unless(condition): delete the job without running it.
    The condition may be a value or a function called when the job is about to run."""

    def __init__(this, condition: Any, skipWhenTrue: bool = True) -> None:
        this.condition = condition
        this.skipWhenTrue = skipWhenTrue

    @classmethod
    def when(cls, condition: Any) -> "Skip":
        return cls(condition, True)

    @classmethod
    def unless(cls, condition: Any) -> "Skip":
        return cls(condition, False)

    def handle(this, job: Any, next: Callable[[Any], Any]) -> Any:
        value = this.condition() if callable(this.condition) else this.condition
        if bool(value) == this.skipWhenTrue:
            if hasattr(job, "delete"):
                job.delete()
            return None
        return next(job)


class SkipIfBatchCancelled:
    """Do not run a batched job once its batch was cancelled."""

    def handle(this, job: Any, next: Callable[[Any], Any]) -> Any:
        batch = job.batch() if hasattr(job, "batch") and callable(job.batch) else None
        if batch is not None and batch.cancelled():
            return None
        return next(job)


__all__ = ["RateLimited", "Skip", "SkipIfBatchCancelled", "ThrottlesExceptions", "WithoutOverlapping"]
