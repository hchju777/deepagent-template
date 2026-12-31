"""도구로 읽을 때의 상한(1-2) — 소켓 없이, 대상에 **무엇이 나갔는가**를 적는 가짜로 본다. `limits`를 안 주면 전과 똑같이 나간다."""
import asyncio
import json
from datetime import datetime, timezone

import pytest

from src.config.schema_site import MongoConfig, RedisConfig, RestConfig
from src.config.schema_tools import ToolLimits
from src.infrastructure import kafka_inspector as ki
from src.infrastructure import redis_reader as rr
from src.infrastructure.mongo_reader import RealMongoReader
from src.infrastructure.redis_reader import RealRedisReader
from src.infrastructure.rest_prober import RealRestProber
from src.infrastructure.stubs import StubKafkaInspector, StubMongoReader, StubRedisReader, StubRestProber

from tests.infrastructure.test_kafka_inspector import _Consumer, _inspector

T0 = datetime(2026, 12, 31, 9, 0, tzinfo=timezone.utc)


def clock():
    return T0


# ── redis ───────────────────────────────────────────────────────────

class _Redis:
    """나간 명령을 차례로 적는다. 크기는 값에서 — 문자열은 바이트 수, 나머지는 `usage`."""

    def __init__(self, store=None, usage=0, pages=()):
        self.store, self.usage, self.pages, self.sent = store or {}, usage, list(pages), []

    async def type(self, key):
        self.sent.append("TYPE")
        value = self.store.get(key)
        return {str: "string", dict: "hash", list: "list", tuple: "stream", type(None): "none"}[type(value)]

    async def strlen(self, key):
        self.sent.append("STRLEN")
        return len(self.store[key].encode("utf-8"))

    async def memory_usage(self, key):
        self.sent.append("MEMORY USAGE")
        return self.usage

    async def get(self, key):
        self.sent.append("GET")
        return self.store[key]

    async def hgetall(self, key):
        self.sent.append("HGETALL")
        return self.store[key]

    async def scan(self, cursor, *, match, count):
        self.sent.append(("SCAN", cursor, match, count))
        page = self.pages[cursor]
        return (cursor + 1) % len(self.pages), page

    def scan_iter(self, *, match, count):
        async def keys():
            self.sent.append(("scan_iter", match, count))
            for page in self.pages:
                for key in page:
                    yield key
        return keys()


def _redis(client, limits=None):
    reader = RealRedisReader(RedisConfig(url="redis://example.invalid:6379", db=0), clock=clock, limits=limits)
    reader._client = client
    return reader


CAP = ToolLimits(redis_value_bytes=10)


async def test_redis_상한보다_1바이트_큰_값은_GET이_안_나가고_거절되고_딱_상한은_통과한다():
    over = _Redis({"k": "x" * 11})
    got = await _redis(over, CAP).get("k")
    assert over.sent == ["TYPE", "STRLEN"]
    assert got.status == "error" and got.error_code == "rejected_limit" and got.data is None and "11" in got.error and "10" in got.error
    exact = _Redis({"k": "x" * 10})
    got = await _redis(exact, CAP).get("k")
    assert exact.sent == ["TYPE", "STRLEN", "GET"] and got.data == {"type": "string", "value": "x" * 10}
    # 글자가 아니라 바이트다 — 한글 넷은 12바이트
    assert (await _redis(_Redis({"k": "가나다라"}), CAP).get("k")).error_code == "rejected_limit"
    # 한 자리만 달라고 해도 값은 통째로 받는다
    assert (await _redis(_Redis({"k": json.dumps({"a": "x" * 20})}), CAP).get("k", path="a")).error_code == "rejected_limit"


async def test_redis_문자열이_아닌_값은_MEMORY_USAGE로_재고_넘으면_안_읽는다():
    over = _Redis({"h": {"f": "v"}}, usage=11)
    assert (await _redis(over, CAP).get("h")).error_code == "rejected_limit" and over.sent == ["TYPE", "MEMORY USAGE"]
    exact = _Redis({"h": {"f": "v"}}, usage=10)
    assert (await _redis(exact, CAP).get("h")).data["value"] == {"f": "v"} and exact.sent == ["TYPE", "MEMORY USAGE", "HGETALL"]
    # 재고 읽는 사이에 사라진 키는 크기가 없다 — 던지지 않는다
    assert (await _redis(_Redis({"h": {"f": "v"}}, usage=None), CAP).get("h")).status == "ok"
    # 안 읽는 타입은 잴 것도 없다 — 거절이 아니라 전처럼 "지원하지 않는 타입"이다
    stream = _Redis({"s": ("x",)}, usage=99)
    assert "지원하지 않는 타입" in (await _redis(stream, CAP).get("s")).data["value"] and stream.sent == ["TYPE"]


async def test_redis_없는_키는_상한이_있어도_없음이다():
    client = _Redis({})
    got = await _redis(client, CAP).get("k")
    assert got.status == "ok" and got.data is None and client.sent == ["TYPE"]


async def test_redis_상한을_안_주면_크기를_안_묻고_scan도_전과_같다():
    client = _Redis({"k": "x" * 5_000_000}, pages=[["a"], ["b"]])
    reader = _redis(client)
    assert (await reader.get("k")).status == "ok" and client.sent == ["TYPE", "GET"]
    client.sent.clear()
    assert (await reader.scan("p:*")).data == ["a", "b"] and client.sent == [("scan_iter", "p:*", 100)]


async def test_redis_scan은_횟수_상한에서_멈추고_받은_것까지_주며_다_못_봤다고_말한다():
    client = _Redis(pages=[["b"], [], ["a"], ["c"]])
    got = await _redis(client, ToolLimits(redis_scan_rounds=3)).scan("p:*")
    assert client.sent == [("SCAN", 0, "p:*", 1000), ("SCAN", 1, "p:*", 1000), ("SCAN", 2, "p:*", 1000)]
    assert got.status == "ok" and got.data == ["a", "b"] and got.envelope.complete is False and "3번" in got.envelope.truncated_reason
    # 딱 그 횟수에 끝까지 돌았으면 전부다
    whole = await _redis(_Redis(pages=[["b"], [], ["a"]]), ToolLimits(redis_scan_rounds=3)).scan("p:*")
    assert whole.data == ["a", "b"] and whole.envelope.complete


async def test_redis_scan은_초_상한에서도_멈춘다(monkeypatch):
    client = _Redis(pages=[["a"], ["b"], ["c"], ["d"]])
    monkeypatch.setattr(rr, "_mono", lambda: float(len(client.sent)))                    # SCAN 한 번에 1초
    got = await _redis(client, ToolLimits(redis_scan_seconds=2)).scan("*")
    assert len(client.sent) == 2 and got.data == ["a", "b"] and got.envelope.complete is False and "2초" in got.envelope.truncated_reason


async def test_redis_scan은_상한이_있어도_200개에서_끊고_겹쳐_온_키는_한_번만_센다():
    """SCAN은 같은 키를 두 번 줄 수 있다. 200개 끊음은 전부터 있던 것이다."""
    names = [f"k{i:03d}" for i in range(250)]
    got = await _redis(_Redis(pages=[names, ["z"]]), ToolLimits()).scan("*")
    assert got.data == names[:200] and "200개" in got.envelope.truncated_reason
    twice = await _redis(_Redis(pages=[names[:200], names[:200]]), ToolLimits()).scan("*")
    assert not twice.envelope.complete                                                   # 200개를 채웠는데 커서가 남았다
    exact = await _redis(_Redis(pages=[names[:100], names[:200]]), ToolLimits()).scan("*")
    assert exact.data == names[:200] and exact.envelope.complete


# ── mongo ───────────────────────────────────────────────────────────

class _Mongo:
    """`find`·`count_documents`에 간 것을 적는다."""

    def __init__(self):
        self.sent = []

    def __getitem__(self, name):
        return self

    def find(self, *args):
        self.sent.append(("find", *args))
        return self

    def limit(self, n):
        self.sent.append(("limit", n))
        return self

    def max_time_ms(self, ms):
        self.sent.append(("max_time_ms", ms))
        return self

    async def __aiter__(self):
        for i in range(3):
            yield {"i": i}

    async def count_documents(self, *args, **kwargs):
        self.sent.append(("count", args, kwargs))
        return 3


def _mongo(database, limits=None):
    return RealMongoReader(MongoConfig(url="mongodb://h:27017", database="d"), clock=clock, database_factory=lambda: database, limits=limits)


async def test_mongo_상한을_주면_시간_제한을_보내고_안_주면_안_보낸다():
    limited, plain = _Mongo(), _Mongo()
    reader = _mongo(limited, ToolLimits(mongo_seconds=2.5))
    assert (await reader.find("c", {"a": 1}, limit=5)).status == "ok" and (await reader.count("c", {"a": 1})).data == 3
    assert ("max_time_ms", 2500) in limited.sent and ("count", ({"a": 1},), {"maxTimeMS": 2500}) in limited.sent
    await _mongo(plain).find("c", {"a": 1}, limit=5)
    await _mongo(plain).count("c", {"a": 1})
    assert plain.sent == [("find", {"a": 1}, None), ("limit", 6), ("count", ({"a": 1},), {})]


async def test_mongo_아주_짧은_초도_0밀리초가_되지_않는다():
    """Mongo에서 0은 무제한이다."""
    database = _Mongo()
    await _mongo(database, ToolLimits(mongo_seconds=0.0001)).count("c", {})
    assert database.sent == [("count", ({},), {"maxTimeMS": 1})]


async def test_mongo_줄_수_상한을_넘게_달라면_DB에_안_나가고_거절되고_안_적으면_작은_쪽이다():
    database = _Mongo()
    reader = _mongo(database, ToolLimits(mongo_rows=20))
    got = await reader.find("c", {}, limit=21)
    assert database.sent == [] and got.error_code == "rejected_limit" and "21" in got.error and "20" in got.error
    assert (await reader.find("c", {}, limit=20)).status == "ok" and ("limit", 21) in database.sent
    database.sent.clear()
    await reader.find("c", {})
    assert ("limit", 21) in database.sent                                                # 기본값 50이 아니라 상한 20 + 1
    database.sent.clear()
    await _mongo(database, ToolLimits()).find("c", {})
    assert ("limit", 51) in database.sent
    # 틀린 limit는 상한 거절이 아니라 틀린 요청이다
    assert (await reader.find("c", {}, limit=-1)).error_code == "bad_request"
    assert (await reader.find("c", {"$where": "1"})).error_code == (await reader.count("c", {"$where": "1"})).error_code == "bad_request"


# ── kafka ───────────────────────────────────────────────────────────

def _kafka(monkeypatch, ends, limits=None, value=b"x" * 10, key=None):
    inspector = _inspector(monkeypatch, ends, sorted(ends))
    inspector._limits = limits
    _Consumer.value_of = lambda partition, offset: value
    return inspector


async def test_kafka_tail은_받은_바이트가_상한을_넘으면_하나도_안_주고_거절한다(monkeypatch):
    got = await _kafka(monkeypatch, {0: 100}, ToolLimits(kafka_bytes=49)).tail("t", limit=5)
    assert got.status == "error" and got.error_code == "rejected_limit" and got.data is None and "49" in got.error
    assert _Consumer.made[0]["fetch_max_bytes"] == 49 and _Consumer.made[0]["group_id"] is None and _Consumer.made[0]["enable_auto_commit"] is False
    got = await _kafka(monkeypatch, {0: 100}, ToolLimits(kafka_bytes=50)).tail("t", limit=5)
    assert got.status == "ok" and len(got.data["messages"]) == 5


async def test_kafka_tail은_넘는_순간_그만_받는다(monkeypatch):
    await _kafka(monkeypatch, {0: 100}, ToolLimits(kafka_bytes=15)).tail("t", limit=50)
    assert _Consumer.calls == 1                                                          # 두 건씩 온다 — 첫 배치 20바이트에서


async def test_kafka_키도_받은_바이트다():
    record = type("R", (), {"key": b"abc", "value": b"defg"})()
    assert ki.record_bytes(record) == 7 and ki.record_bytes(type("R", (), {"key": None, "value": None})()) == 0


async def test_kafka_tail은_건수_상한을_넘게_달라면_안_나가고_거절한다(monkeypatch):
    inspector = _kafka(monkeypatch, {0: 100}, ToolLimits(kafka_messages=5))
    got = await inspector.tail("t", limit=6)
    assert got.error_code == "rejected_limit" and _Consumer.made == [] and "6" in got.error and "5" in got.error
    assert (await inspector.tail("t", limit=6.0)).error_code == "rejected_limit"         # JSON의 6.0도 여섯이다
    assert (await inspector.tail("t", limit=5)).status == "ok"
    assert (await inspector.tail("t", limit="많이")).status == "error"                    # 숫자가 아니어도 던지지 않는다


async def test_kafka_tail은_시간_상한을_넘으면_시간_초과이고_컨슈머를_닫는다(monkeypatch):
    inspector = _kafka(monkeypatch, {0: 100}, ToolLimits(kafka_seconds=0.05))
    stopped = []

    async def slow(self, tps):
        await asyncio.sleep(5)

    async def stop(self):
        stopped.append(1)
    monkeypatch.setattr(_Consumer, "end_offsets", slow)
    monkeypatch.setattr(_Consumer, "stop", stop)
    got = await inspector.tail("t", limit=5)
    assert got.status == "error" and got.error_code == "site_timeout" and "0.05초" in got.error and stopped == [1]


async def test_kafka_상한을_안_주면_전과_같다(monkeypatch):
    got = await _kafka(monkeypatch, {0: 100}, value=b"x" * 1_000_000).tail("t", limit=60)
    assert got.status == "ok" and len(got.data["messages"]) == 60 and "fetch_max_bytes" not in _Consumer.made[0]


async def test_kafka_시간_초과로_끊겨도_관리_클라이언트를_닫는다(monkeypatch):
    """파티션을 묻는 관리 클라이언트는 붙는 중에 끊길 수 있다 — 시작을 `try` 밖에 두면 열린 채 남는다."""
    import sys
    import types
    closed = []

    class Admin:
        def __init__(self, **kwargs): pass
        async def start(self): await asyncio.sleep(5)
        async def close(self): closed.append(1)
    fake = types.ModuleType("aiokafka.admin")
    fake.AIOKafkaAdminClient = Admin
    inspector = _kafka(monkeypatch, {0: 1}, ToolLimits(kafka_seconds=0.05))
    monkeypatch.setitem(sys.modules, "aiokafka.admin", fake)
    monkeypatch.delattr(inspector, "_partitions_of")
    assert (await inspector.tail("t")).error_code == "site_timeout" and closed == [1]


# ── 코드가 결과에 실린다 ──────────────────────────────────────────────

async def test_어댑터의_예외가_코드로_남는다(monkeypatch):
    import redis.exceptions as rx
    from pymongo.errors import ExecutionTimeout, ServerSelectionTimeoutError

    from tests.infrastructure.test_redis_reader import _Down
    for exc, code in ((rx.ConnectionError("Error 111 connecting to h"), "site_unreachable"), (rx.TimeoutError("Timeout reading from h"), "site_timeout"),
                      (rx.ResponseError("WRONGTYPE"), "site_refused")):
        reader = _redis(_Down(exc))
        for got in (await reader.get("k"), await reader.ttl("k")):
            assert got.error_code == code and type(exc).__name__ in got.error
        assert (await _redis(_Down(exc), ToolLimits()).scan("*")).error_code == code

    class Broken(_Mongo):
        def __init__(self, exc):
            self.exc = exc

        def __getitem__(self, name):
            raise self.exc

        async def list_collection_names(self):
            raise self.exc
    for exc, code in ((ServerSelectionTimeoutError("x"), "site_unreachable"), (ExecutionTimeout("x", 50), "site_timeout")):
        reader = _mongo(Broken(exc))
        assert {(await reader.find("c", {})).error_code, (await reader.count("c", {})).error_code, (await reader.list_collections()).error_code} == {code}

    inspector = _kafka(monkeypatch, {0: 1})

    async def refuse(self):
        raise ConnectionError("no")
    monkeypatch.setattr(_Consumer, "start", refuse)
    for got in (await inspector.tail("t"), await inspector.message_at("t", 0, 0), await inspector.offsets("t"),
                await inspector.count_type("t", field="f", values=["a"], max_messages=1, max_seconds=1)):
        assert got.error_code == "site_unreachable", got


async def test_없는_경로는_틀린_요청이고_성공에는_코드가_없다():
    reader, stub = _redis(_Redis({"k": '{"a": 1}'})), StubRedisReader({"k": '{"a": 1}'}, clock=clock)
    for redis in (reader, stub):
        assert (await redis.get("k", path="b")).error_code == "bad_request" and (await redis.get("k", path="a")).error_code is None


async def test_rest의_실패도_코드가_있다(monkeypatch):
    import httpx
    cfg = RestConfig.model_validate({"base_url": "http://h", "entries": {"e": {"method": "GET", "path": "/e", "params": {}}}})
    prober = RealRestProber(cfg, clock=clock)
    assert (await prober.query("nope", {})).error_code == (await prober.query("e", {"x": 1})).error_code == "bad_request"

    async def answer(self, url, params):
        if isinstance(answer.got, Exception):
            raise answer.got
        return httpx.Response(answer.got, text="x")
    monkeypatch.setattr(httpx.AsyncClient, "get", answer)
    for got, code in ((403, "site_refused"), (404, "site_refused"), (500, "failed"), (httpx.ReadTimeout("x"), "site_timeout"),
                      (httpx.ConnectError("x"), "site_unreachable"), (200, None)):
        answer.got = got
        assert (await prober.query("e", {})).error_code == code, got
    stub = StubRestProber(cfg, {}, clock=clock)
    assert [(await stub.query(e, p)).error_code for e, p in (("nope", {}), ("e", {"x": 1}), ("e", {}))] == ["bad_request", "bad_request", "site_refused"]


# ── 가짜도 같은 상한을 본다 ────────────────────────────────────────────

async def test_가짜도_크기와_건수_상한을_같은_말로_거절한다(monkeypatch):
    """가짜로는 되고 사내에서만 거절되면 도구 서버의 테스트가 초록인 채로 깨진다."""
    limits = ToolLimits(redis_value_bytes=10, mongo_rows=2, kafka_messages=2, kafka_bytes=20)
    redis = StubRedisReader({"k": "x" * 11, "ok": "x" * 10, "d": {"a": "xxxxxxxx"}}, clock=clock, limits=limits)
    real = await _redis(_Redis({"k": "x" * 11}), limits).get("k")
    assert (await redis.get("k")).error == real.error and (await redis.get("k")).error_code == "rejected_limit"
    assert (await redis.get("ok")).status == "ok" and (await redis.get("d")).error_code == "rejected_limit"
    mongo = StubMongoReader({"c": [{"i": i} for i in range(5)]}, clock=clock, limits=limits)
    real = await _mongo(_Mongo(), limits).find("c", {}, limit=3)
    assert (await mongo.find("c", {}, limit=3)).error == real.error and (await mongo.find("c", {}, limit=3)).error_code == "rejected_limit"
    some = await mongo.find("c", {})
    assert some.data == [{"i": 0}, {"i": 1}] and not some.envelope.complete
    kafka = StubKafkaInspector({"t": ["x" * 8] * 3, "big": ["x" * 9] * 3}, clock=clock, limits=limits)      # JSON 따옴표까지 10·11바이트
    real = await _kafka(monkeypatch, {0: 9}, limits).tail("t", limit=3)
    assert (await kafka.tail("t", limit=3)).error == real.error and (await kafka.tail("t", limit=3)).error_code == "rejected_limit"
    assert (await kafka.tail("t", limit=2)).status == "ok" and (await kafka.tail("big", limit=2)).error_code == "rejected_limit"


async def test_가짜도_상한을_안_주면_전과_같다():
    assert (await StubRedisReader({"k": "x" * 2_000_000}, clock=clock).get("k")).status == "ok"
    assert len((await StubMongoReader({"c": [{"i": i} for i in range(300)]}, clock=clock).find("c", {})).data) == 300
    assert len((await StubKafkaInspector({"t": ["x"] * 80}, clock=clock).tail("t", limit=70)).data["messages"]) == 70
