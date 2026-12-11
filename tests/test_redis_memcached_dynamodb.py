"""The Redis facade, and the memcached and DynamoDB cache stores, against small in-process fakes."""

import socketserver
import threading
import time

import pytest

from tests.test_cache import _FakeRedisHandler
from venom.cache.stores import DynamoDbStore, MemcachedStore
from venom.support.memcached import MemcachedClient
from venom.support.redis import RedisClient, RedisConnection, RedisManager


def serve(handler):
    server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), handler)
    server.daemon_threads, server.block_on_close = True, False
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


# Redis --------------------------------------------------------------------------------------------

@pytest.fixture
def redisServer():
    server = serve(_FakeRedisHandler)
    server.data, server.auth = {}, []
    yield server
    server.shutdown()
    server.server_close()


def test_the_redis_facade_runs_any_command_and_answers_in_text(redisServer):
    redis = RedisConnection(RedisClient("127.0.0.1", redisServer.server_address[1]))
    assert redis.set("name", "Ada") == "OK"
    assert redis.get("name") == "Ada"
    assert redis.incrBy("visits", 5) == 5 and redis.incrby("visits", 2) == 7
    assert redis.command("get", ["name"]) == "Ada"
    assert sorted(redis.keys("*")) == ["name", "visits"]
    assert redis.del_("name") == 1 and redis.delete("visits") == 1 and redis.get("name") is None
    assert redis.client().get("name") is None and redis.getName() == "default"


def test_redis_pipeline_and_transaction_send_everything_at_once(redisServer):
    redis = RedisConnection(RedisClient("127.0.0.1", redisServer.server_address[1]))
    answers = redis.pipeline(lambda pipe: [pipe.set("a", 1), pipe.incrBy("a", 4), pipe.get("a")])
    assert answers == ["OK", 5, "5"]
    assert redis.pipeline(lambda pipe: None) == [] and redis.transaction(lambda multi: None) == []
    # The fake answers OK to MULTI and EXEC; a real server answers EXEC with the results
    redis.transaction(lambda multi: [multi.incrBy("total", 1), multi.incrBy("total", 1)])
    assert redis.get("total") == "2"


def test_the_redis_manager_reads_named_connections(project, redisServer):
    from tests.test_auth import write
    from venom.foundation.application import Application

    port = redisServer.server_address[1]
    write(project, "config/database.py", f"""
config = {{'default': 'sqlite', 'connections': {{'sqlite': {{'driver': 'sqlite', 'database': ':memory:'}}}},
          'redis': {{'default': {{'host': '127.0.0.1', 'port': {port}}},
                    'cache': {{'host': '127.0.0.1', 'port': {port}, 'database': 1}}}}}}
""")
    Application(project).boot()
    manager = RedisManager()
    assert manager.set("greeting", "hello") == "OK" and manager.get("greeting") == "hello"
    assert manager.connection("cache").getName() == "cache"
    assert manager.connection("cache") is manager.connection("cache")
    assert manager.connection("cache").get("greeting") == "hello"
    manager.purge("cache")
    manager.flushConnections()
    assert manager.connection().get("greeting") == "hello"


# Memcached ----------------------------------------------------------------------------------------

class FakeMemcachedHandler(socketserver.StreamRequestHandler):
    """Enough of the memcached text protocol for the client: get, set, add, delete, incr, decr,
    touch, flush_all, version."""

    def handle(this):
        items = this.server.items
        while True:
            line = this.rfile.readline()
            if not line:
                return
            parts = line.strip().split()
            if not parts:
                continue
            verb = parts[0]
            now = time.time()
            for key in [key for key, (_value, _flags, expiry) in items.items() if expiry and expiry <= now]:
                del items[key]
            if verb == b"get":
                found = items.get(parts[1])
                if found is not None:
                    this.wfile.write(b"VALUE " + parts[1] + f" {found[1]} {len(found[0])}\r\n".encode() + found[0] + b"\r\n")
                this.wfile.write(b"END\r\n")
            elif verb in (b"set", b"add"):
                key, flags, lifetime, length = parts[1], int(parts[2]), int(parts[3]), int(parts[4])
                value = this.rfile.read(length)
                this.rfile.readline()
                if verb == b"add" and key in items:
                    this.wfile.write(b"NOT_STORED\r\n")
                    continue
                expiry = 0 if lifetime == 0 else (lifetime if lifetime > 2592000 else now + lifetime)
                items[key] = (value, flags, expiry)
                this.wfile.write(b"STORED\r\n")
            elif verb == b"delete":
                this.wfile.write(b"DELETED\r\n" if items.pop(parts[1], None) is not None else b"NOT_FOUND\r\n")
            elif verb in (b"incr", b"decr"):
                found = items.get(parts[1])
                if found is None:
                    this.wfile.write(b"NOT_FOUND\r\n")
                    continue
                change = int(parts[2]) if verb == b"incr" else -int(parts[2])
                number = max(0, int(found[0]) + change)
                items[parts[1]] = (str(number).encode(), found[1], found[2])
                this.wfile.write(str(number).encode() + b"\r\n")
            elif verb == b"touch":
                this.wfile.write(b"TOUCHED\r\n" if parts[1] in items else b"NOT_FOUND\r\n")
            elif verb == b"flush_all":
                items.clear()
                this.wfile.write(b"OK\r\n")
            elif verb == b"version":
                this.wfile.write(b"VERSION 1.6.0-fake\r\n")
            else:
                this.wfile.write(b"ERROR\r\n")


@pytest.fixture
def memcachedServer():
    server = serve(FakeMemcachedHandler)
    server.items = {}
    yield server
    server.shutdown()
    server.server_close()


def exerciseStore(store):
    assert store.get("name") is None
    assert store.put("name", {"first": "Ada", "tags": [1, 2]}, 60) and store.get("name") == {"first": "Ada", "tags": [1, 2]}
    assert store.add("once", "first", 60) is True and store.add("once", "second", 60) is False
    assert store.get("once") == "first"
    assert store.increment("visits") == 1 and store.increment("visits", 5) == 6 and store.decrement("visits", 2) == 4
    store.put("count", 10, 60)
    assert store.increment("count", 3) == 13 and store.get("count") == 13
    assert store.forever("kept", 3.5) and store.get("kept") == 3.5
    assert store.many(["name", "missing"]) == {"name": {"first": "Ada", "tags": [1, 2]}, "missing": None}
    assert store.putMany({"a": 1, "b": "two"}, 60) and store.get("b") == "two"
    lock, other = store.lock("report", 10), store.lock("report", 10)
    assert lock.get() is True and other.get() is False and other.release() is False
    assert lock.release() is True and other.get() is True
    other.forceRelease()
    assert store.lock("report", 10).get() is True
    assert store.forget("name") and store.get("name") is None


def test_the_memcached_store_keeps_counts_locks_and_values(memcachedServer):
    client = MemcachedClient([{"host": "127.0.0.1", "port": memcachedServer.server_address[1]}])
    store = MemcachedStore({"prefix": "app:"}, client)
    exerciseStore(store)
    assert b"app:name" not in memcachedServer.items and b"app:kept" in memcachedServer.items
    assert memcachedServer.items[b"app:visits"][0] == b"4"          # a number is stored as digits
    assert store.decrement("fresh", 5) == 0                         # memcached never goes below zero
    assert store.put("short", "soon gone", 1)
    time.sleep(1.2)
    assert store.get("short") is None
    assert client.version() == "1.6.0-fake" and client.touch("app:kept", 60)
    assert store.flush() and store.get("kept") is None


def test_memcached_keys_that_are_too_long_or_have_spaces_are_hashed(memcachedServer):
    client = MemcachedClient([{"host": "127.0.0.1", "port": memcachedServer.server_address[1]}])
    store = MemcachedStore({}, client)
    awkward = "report for " + "x" * 300
    assert store.put(awkward, "kept", 60) and store.get(awkward) == "kept"
    assert all(key.startswith(b"hashed:") and len(key) <= 250 for key in memcachedServer.items)
    assert MemcachedClient.safeKey("plain") == b"plain"
    assert MemcachedClient.expiry(None) == 0 and MemcachedClient.expiry(60) == 60
    assert MemcachedClient.expiry(60 * 60 * 24 * 40) > time.time()   # over thirty days: sent as a date


def test_memcached_spreads_keys_over_servers_and_is_made_by_the_cache_manager(project, memcachedServer):
    port = memcachedServer.server_address[1]
    second = serve(FakeMemcachedHandler)
    second.items = {}
    try:
        both = MemcachedClient([{"host": "127.0.0.1", "port": port, "weight": 100},
                                {"host": "127.0.0.1", "port": second.server_address[1], "weight": 100}])
        for number in range(40):
            assert both.set(f"key-{number}", b"v") and both.get(f"key-{number}") == (b"v", 0)
        assert memcachedServer.items and second.items
        assert len(memcachedServer.items) + len(second.items) == 40
    finally:
        second.shutdown()
        second.server_close()

    from tests.test_auth import write
    from venom import Cache
    from venom.foundation.application import Application

    write(project, "config/cache.py", f"""
config = {{'default': 'memcached', 'prefix': 'shop_',
          'stores': {{'memcached': {{'driver': 'memcached', 'servers': [{{'host': '127.0.0.1', 'port': {port}}}]}}}}}}
""")
    Application(project).boot()
    Cache.put("greeting", "hello", 60)
    assert Cache.get("greeting") == "hello" and b"shop_greeting" in memcachedServer.items
    assert Cache.remember("made", 60, lambda: "fresh") == "fresh" and Cache.get("made") == "fresh"


# DynamoDB -----------------------------------------------------------------------------------------

class ConditionalCheckFailed(Exception):
    response = {"Error": {"Code": "ConditionalCheckFailedException"}}


class FakeDynamoDb:
    """The five calls the store makes, over a dict, with the two conditions it uses."""

    def __init__(this):
        this.tables = {}

    def _items(this, table):
        return this.tables.setdefault(table, {})

    def get_item(this, TableName, Key, ConsistentRead=False):
        item = this._items(TableName).get(Key["key"]["S"])
        return {"Item": dict(item)} if item else {}

    def batch_get_item(this, RequestItems):
        responses = {}
        for table, request in RequestItems.items():
            assert len(request["Keys"]) <= 100
            responses[table] = [dict(this._items(table)[key["key"]["S"]]) for key in request["Keys"]
                                if key["key"]["S"] in this._items(table)]
        return {"Responses": responses}

    def put_item(this, TableName, Item, ConditionExpression=None, ExpressionAttributeNames=None,
                 ExpressionAttributeValues=None):
        items = this._items(TableName)
        existing = items.get(Item["key"]["S"])
        if ConditionExpression is not None and existing is not None:
            assert ConditionExpression == "attribute_not_exists(#key) OR #expires_at < :now"
            if not int(existing["expires_at"]["N"]) < int(ExpressionAttributeValues[":now"]["N"]):
                raise ConditionalCheckFailed()
        items[Item["key"]["S"]] = dict(Item)
        return {}

    def update_item(this, TableName, Key, ConditionExpression, UpdateExpression, ExpressionAttributeNames,
                    ExpressionAttributeValues, ReturnValues):
        existing = this._items(TableName).get(Key["key"]["S"])
        now = int(ExpressionAttributeValues[":now"]["N"])
        if existing is None or not int(existing["expires_at"]["N"]) > now or "N" not in existing["value"]:
            raise ConditionalCheckFailed()
        total = float(existing["value"]["N"]) + float(ExpressionAttributeValues[":amount"]["N"])
        existing["value"] = {"N": str(int(total) if total.is_integer() else total)}
        return {"Attributes": {"value": existing["value"]}}

    def delete_item(this, TableName, Key):
        this._items(TableName).pop(Key["key"]["S"], None)
        return {}


def test_the_dynamodb_store_keeps_counts_locks_and_values():
    client = FakeDynamoDb()
    store = DynamoDbStore({"table": "cache", "prefix": "app:"}, client)
    exerciseStore(store)
    stored = client.tables["cache"]
    assert stored["app:visits"]["value"] == {"N": "4"} and "S" in stored["app:once"]["value"]
    assert 50 < store.remainingSeconds("once") <= 60 and store.remainingSeconds("missing") is None
    assert int(stored["app:kept"]["expires_at"]["N"]) > time.time() + 60 * 60 * 24 * 365 * 4     # forever: five years


def test_dynamodb_treats_expired_items_as_missing_and_reads_in_batches():
    client = FakeDynamoDb()
    store = DynamoDbStore({"table": "cache"}, client)
    store.put("old", "value", 60)
    store.put("old-count", 7, 60)
    for name in ("old", "old-count"):
        client.tables["cache"][name]["expires_at"] = {"N": str(int(time.time()) - 5)}
    assert store.get("old") is None and store.many(["old"]) == {"old": None}
    assert store.add("old", "new", 60) is True and store.get("old") == "new"
    assert store.increment("old-count", 2) == 2                      # an expired count starts again
    store.putMany({f"key-{number}": number for number in range(150)}, 60)
    found = store.many([f"key-{number}" for number in range(150)])
    assert found["key-0"] == 0 and found["key-149"] == 149 and len(found) == 150
    with pytest.raises(RuntimeError, match="cannot empty a whole table"):
        store.flush()


def test_dynamodb_uses_the_attribute_names_from_config_and_needs_boto3(monkeypatch):
    import builtins

    store = DynamoDbStore({"table": "cache", "attributes": {"key": "id", "value": "data", "expiration": "ttl"}}, FakeDynamoDb())
    assert (store.keyAttribute, store.valueAttribute, store.expirationAttribute) == ("id", "data", "ttl")
    realImport = builtins.__import__

    def withoutBoto3(name, *arguments, **keywords):
        if name == "boto3":
            raise ImportError("No module named boto3")
        return realImport(name, *arguments, **keywords)

    monkeypatch.setattr(builtins, "__import__", withoutBoto3)
    with pytest.raises(RuntimeError, match=r"venom-framework\[dynamodb\]"):
        DynamoDbStore({"table": "cache"})
