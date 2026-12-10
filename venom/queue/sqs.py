"""Amazon SQS as a queue connection. boto3 is optional: pip install "venom-framework[sqs]".

config/queue.py:

    'sqs': {
        'driver': 'sqs',
        'key': env('AWS_ACCESS_KEY_ID'),
        'secret': env('AWS_SECRET_ACCESS_KEY'),
        'prefix': env('SQS_PREFIX', 'https://sqs.us-east-1.amazonaws.com/your-account-id'),
        'queue': env('SQS_QUEUE', 'default'),
        'suffix': env('SQS_SUFFIX'),
        'region': env('AWS_DEFAULT_REGION', 'us-east-1'),
    },

SQS counts receives itself, so attempts come from ApproximateReceiveCount. A delay is at most
15 minutes (900 seconds), as SQS allows.
"""

from __future__ import annotations

from typing import Any

from venom.queue import QueueConnection, QueuedJob

MAXIMUM_DELAY_SECONDS = 900


def _makeClient(config: dict[str, Any]) -> Any:
    try:
        import boto3
    except ImportError as error:
        raise ImportError(
            "The sqs queue driver needs boto3. Install it with: pip install \"venom-framework[sqs]\"") from error
    options: dict[str, Any] = {"region_name": config.get("region") or "us-east-1"}
    if config.get("key") and config.get("secret"):
        options["aws_access_key_id"] = config["key"]
        options["aws_secret_access_key"] = config["secret"]
        if config.get("token"):
            options["aws_session_token"] = config["token"]
    if config.get("endpoint"):
        options["endpoint_url"] = config["endpoint"]
    return boto3.client("sqs", **options)


class SqsJob(QueuedJob):
    """A received SQS message. Deleting it needs its receipt handle, not its id."""

    def __init__(this, connection: "SqsQueue", queue: str, message: dict[str, Any]) -> None:
        attempts = int((message.get("Attributes") or {}).get("ApproximateReceiveCount") or 1)
        super().__init__(connection, queue, message["Body"], message.get("MessageId"), attempts)
        this.receiptHandle = message.get("ReceiptHandle")


class SqsQueue(QueueConnection):
    def __init__(this, config: dict[str, Any], name: str = "", client: Any = None) -> None:
        super().__init__(config, name)
        this.prefix = str(config.get("prefix") or "").rstrip("/")
        this.suffix = str(config.get("suffix") or "")
        this._client = client or config.get("client")

    @property
    def client(this) -> Any:
        """boto3 is imported the first time the queue is used, so apps without SQS never need it."""
        if this._client is None:
            this._client = _makeClient(this.config)
        return this._client

    def getQueueUrl(this, queue: str | None) -> str:
        name = this.queueName(queue)
        if name.startswith("https://") or name.startswith("http://"):
            return name
        if this.suffix and not name.endswith(this.suffix):
            name += this.suffix
        return f"{this.prefix}/{name}" if this.prefix else name

    def pushRaw(this, payload: str, queue: str, options: dict[str, Any] | None = None) -> Any:
        response = this.client.send_message(QueueUrl=this.getQueueUrl(queue), MessageBody=payload)
        return response.get("MessageId")

    def laterRaw(this, delaySeconds: int, payload: str, queue: str, options: dict[str, Any] | None = None) -> Any:
        response = this.client.send_message(QueueUrl=this.getQueueUrl(queue), MessageBody=payload,
                                            DelaySeconds=min(int(delaySeconds), MAXIMUM_DELAY_SECONDS))
        return response.get("MessageId")

    def pop(this, queue: str | None = None) -> QueuedJob | None:
        response = this.client.receive_message(QueueUrl=this.getQueueUrl(queue), MaxNumberOfMessages=1,
                                               AttributeNames=["ApproximateReceiveCount"])
        messages = response.get("Messages") or []
        if not messages:
            return None
        return SqsJob(this, this.queueName(queue), messages[0])

    def size(this, queue: str | None = None) -> int:
        response = this.client.get_queue_attributes(QueueUrl=this.getQueueUrl(queue),
                                                    AttributeNames=["ApproximateNumberOfMessages"])
        return int((response.get("Attributes") or {}).get("ApproximateNumberOfMessages") or 0)

    def clear(this, queue: str | None = None) -> int:
        size = this.size(queue)
        this.client.purge_queue(QueueUrl=this.getQueueUrl(queue))
        return size

    def deleteReserved(this, queue: str, job: QueuedJob) -> None:
        this.client.delete_message(QueueUrl=this.getQueueUrl(queue), ReceiptHandle=getattr(job, "receiptHandle", None))

    def release(this, queue: str, job: QueuedJob, delaySeconds: int) -> None:
        """Make the message visible again after the delay: SQS hands it out once more and counts the receive."""
        this.client.change_message_visibility(QueueUrl=this.getQueueUrl(queue), ReceiptHandle=getattr(job, "receiptHandle", None),
                                              VisibilityTimeout=min(int(delaySeconds), 43200))


__all__ = ["SqsJob", "SqsQueue"]
