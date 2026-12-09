"""Marker classes with Laravel's names. A class that inherits one tells the framework how to treat it:

    class SendShipmentNotification(ShouldQueue):   # a listener or a mailable that runs on the queue
    class OrderShipped(ShouldBroadcast):           # an event that is also broadcast
    class ProcessPodcast(ShouldBeUnique):          # a job that is never queued twice at once
"""


class ShouldQueue:
    """Run this on the queue instead of right now: listeners, mailables, notifications."""

    connection: str | None = None
    queue: str | None = None
    delay: int | None = None
    afterCommit: bool = False


class ShouldQueueAfterCommit(ShouldQueue):
    afterCommit = True


class ShouldBeUnique:
    uniqueFor: int = 3600

    def uniqueId(self) -> str:
        return ""


class ShouldBeUniqueUntilProcessing(ShouldBeUnique):
    pass


class ShouldBeEncrypted:
    pass


class ShouldBroadcast:
    def broadcastOn(self):
        return []


class ShouldBroadcastNow(ShouldBroadcast):
    pass


class ShouldDispatchAfterCommit:
    pass


class ShouldHandleEventsAfterCommit:
    pass


__all__ = ["ShouldBeEncrypted", "ShouldBeUnique", "ShouldBeUniqueUntilProcessing", "ShouldBroadcast", "ShouldBroadcastNow",
           "ShouldDispatchAfterCommit", "ShouldHandleEventsAfterCommit", "ShouldQueue", "ShouldQueueAfterCommit"]
