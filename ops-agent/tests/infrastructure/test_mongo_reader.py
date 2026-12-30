"""Mongo 어댑터 — 필터 방어와 잘림 판정.

실서버가 없어도 검증되는 부분: 서버측 JS 연산자를 막는가, 잘렸는지 아는가,
ObjectId 같은 것을 사람이 읽을 형태로 바꾸는가. **실접속 자체**는
`python -m src doctor`가 사내에서 확인한다.
"""
from datetime import UTC, datetime

import pytest

from src.config.schema_site import MongoConfig
from src.infrastructure.mongo_reader import (RealMongoReader, filter_problems, to_jsonable)
from src.infrastructure.stubs import StubMongoReader

CFG = MongoConfig(url="mongodb://h:27017", database="data",
                  user="dmfReadOnly", password="x", auth_source="admin")


# ── 필터 방어 ────────────────────────────────────────────────────────

def test_보통_질의는_통과한다():
    assert filter_problems({"line": "L3", "ts": {"$gte": 1000}}) == []


def test_서버측_JS_연산자를_막는다():
    # $where는 서버에서 자바스크립트를 실행한다 — 읽기 전용 계정이어도 CPU를 태운다.
    assert filter_problems({"$where": "this.oee > 100"}) == \
        ["filter: 허용되지 않은 연산자 — $where"]


def test_중첩된_곳에_숨은_연산자도_찾는다():
    problems = filter_problems({"$or": [{"a": 1}, {"$function": {"body": "..."}}]})
    assert problems == ["filter.$or[1]: 허용되지 않은 연산자 — $function"]


def test_모르는_연산자는_거부한다():
    # 금지 목록이 아니라 허용 목록인 이유: 새 연산자는 계속 생기고 금지 목록은 항상 뒤늦다.
    assert filter_problems({"x": {"$내년에나올연산자": 1}})


# ── 표시용 변환 ──────────────────────────────────────────────────────

def test_datetime과_모르는_타입을_문자열로_바꾼다():
    class _ObjectId:
        def __str__(self): return "665f1c..."

    out = to_jsonable({"_id": _ObjectId(), "ts": datetime(2026, 3, 1, tzinfo=UTC),
                       "rows": [1, {"n": _ObjectId()}]})
    assert out == {"_id": "665f1c...", "ts": "2026-03-01T00:00:00+00:00",
                   "rows": [1, {"n": "665f1c..."}]}


# ── 잘림 판정 (실서버 없이) ────────────────────────────────────────────

class _FakeCursor:
    def __init__(self, docs): self._docs = docs
    def sort(self, *_): return self
    def limit(self, n): return _FakeCursor(self._docs[:n])
    def __aiter__(self):
        async def gen():
            for doc in self._docs:
                yield doc
        return gen()


class _FakeCollection:
    """pymongo의 `find(filter, projection)` 자리 인자를 그대로 받는다.

    투영을 받기만 하고 **적용하지 않으면** 필드를 좁히는 코드가 여기서는 통과하고
    실서버에서만 "없는 필드"로 깨진다.
    """

    def __init__(self, docs): self._docs = docs

    def find(self, filter, projection=None):
        rows = [d for d in self._docs if all(d.get(k) == v for k, v in filter.items())]
        if projection:
            keep = {k for k, v in projection.items() if v}
            rows = [{k: v for k, v in row.items() if k in keep} for row in rows]
        return _FakeCursor(rows)

    async def count_documents(self, filter): return len(self._docs)


class _FakeDatabase:
    def __init__(self, docs): self._docs = docs
    def __getitem__(self, _name): return _FakeCollection(self._docs)


def _reader(docs, clock):
    return RealMongoReader(CFG, clock=clock, database_factory=lambda: _FakeDatabase(docs))


async def test_상한에_안_걸리면_완전한_봉투다(clock):
    result = await _reader([{"i": 1}, {"i": 2}], clock).find("oee", {}, limit=5)
    assert result.status == "ok" and len(result.data) == 2
    assert result.envelope.complete is True


async def test_상한에_걸리면_잘렸다고_말한다(clock):
    # limit=2로 2건이 나왔을 때 "딱 2건"인지 "더 있는데 잘린 것"인지 구별해야 한다.
    result = await _reader([{"i": i} for i in range(10)], clock).find("oee", {}, limit=2)
    assert len(result.data) == 2
    assert result.envelope.complete is False
    assert "limit=2" in result.envelope.truncated_reason


async def test_딱_상한만큼_있으면_잘리지_않았다(clock):
    result = await _reader([{"i": 1}, {"i": 2}], clock).find("oee", {}, limit=2)
    assert result.envelope.complete is True, "limit+1을 읽지 않으면 여기서 틀린다"


async def test_필터가_거부되면_소켓에_안_나간다(clock):
    def _boom():
        raise AssertionError("거부됐어야 하는데 DB에 접근했다")

    reader = RealMongoReader(CFG, clock=clock, database_factory=_boom)
    result = await reader.find("oee", {"$where": "1"})
    assert result.status == "error" and "$where" in result.error


# ── limit 검사 ───────────────────────────────────────────────────────

class _Asked:
    """DB에 닿았는지와, 커서에 실제로 간 limit를 적는 가짜."""

    def __init__(self):
        self.opened, self.limits = 0, []

    def database(self):
        self.opened += 1
        asked = self

        class Cursor(_FakeCursor):
            def limit(self, n):
                asked.limits.append(n)
                return super().limit(n)

        class Collection:
            def find(self, *args): return Cursor([{"i": 1}])
        return {"oee": Collection()}


# -1은 limit+1에서 0이 되고, Mongo에서 0은 **무제한**이다.
BAD_LIMITS = [-1, 0, True, False, "5", 200_001, -200_000, 5.0, [5]]


@pytest.mark.parametrize("limit", BAD_LIMITS)
async def test_범위를_벗어난_limit는_DB에_안_나가고_실패다(clock, limit):
    asked = _Asked()
    result = await RealMongoReader(CFG, clock=clock, database_factory=asked.database).find("oee", {}, limit=limit)
    assert asked.opened == 0
    assert result.status == "error" and "limit" in result.error and repr(limit) in result.error


@pytest.mark.parametrize("limit", [1, 120_000, 200_000])
async def test_범위_안의_limit는_하나_더_읽는다(clock, limit):
    asked = _Asked()
    result = await RealMongoReader(CFG, clock=clock, database_factory=asked.database).find("oee", {}, limit=limit)
    assert result.status == "ok" and asked.limits == [limit + 1]


async def test_limit를_안_줬을_때만_기본값이다(clock):
    asked = _Asked()
    result = await RealMongoReader(CFG, clock=clock, database_factory=asked.database).find("oee", {})
    assert result.status == "ok" and asked.limits == [51]


async def test_기본값도_같은_범위로_본다(clock):
    asked = _Asked()
    reader = RealMongoReader(CFG, clock=clock, database_factory=asked.database, default_limit=-1)
    assert (await reader.find("oee", {})).status == "error" and asked.opened == 0


@pytest.mark.parametrize("limit", BAD_LIMITS)
async def test_가짜도_같은_limit를_같은_말로_거부한다(clock, limit):
    """가짜가 받아 주면 스텁으로는 초록이고 실서버에서만 실패한다."""
    stub = await StubMongoReader({"oee": [{"i": 1}, {"i": 2}]}, clock=clock).find("oee", {}, limit=limit)
    real = await RealMongoReader(CFG, clock=clock, database_factory=_Asked().database).find("oee", {}, limit=limit)
    assert stub.status == "error" and stub.error == real.error


async def test_가짜도_범위_안의_limit는_받는다(clock):
    stub = StubMongoReader({"oee": [{"i": 1}, {"i": 2}]}, clock=clock)
    assert (await stub.find("oee", {}, limit=120_000)).data == [{"i": 1}, {"i": 2}]
    cut = await stub.find("oee", {}, limit=1)
    assert cut.data == [{"i": 1}] and cut.envelope.complete is False


async def test_투영은_요청한_필드만_돌려준다(clock):
    """리포트는 필드 8개만 쓴다 — 문서 전체를 5만 건 끌어오면 대상의 네트워크와
    디코딩을 그만큼 더 쓴다. 읽기 전용은 성능에 개입하지 않는 것까지 포함한다."""
    docs = [{"_id": "x1", "occ_date": "2026-08-21 00:00:00", "line_code": "P222",
             "payload": "쓰지 않는 큰 값"}]
    result = await _reader(docs, clock).find("alarm", {}, limit=5,
                                            projection=["occ_date", "line_code"])
    assert result.status == "ok"
    assert result.data == [{"occ_date": "2026-08-21 00:00:00", "line_code": "P222"}]


async def test_투영하면_무엇을_물었는지_source에_남는다(clock):
    """`source`가 "무엇을 물었는가"를 남기지 않으면, 필드가 빈 것이 "데이터가
    없어서"인지 "투영에서 빠져서"인지 구별할 수 없다."""
    result = await _reader([{"a": 1}], clock).find("alarm", {}, projection=["b", "a"])
    assert "fields=['a', 'b']" in result.source


async def test_투영을_안_주면_문서_전체가_온다(clock):
    result = await _reader([{"_id": "x1", "a": 1}], clock).find("alarm", {})
    assert result.data == [{"_id": "x1", "a": 1}]


# ── 발견용 읽기 ──────────────────────────────────────────────────────

async def test_컬렉션_목록을_못_읽어도_던지지_않는다(monkeypatch):
    """`dmfReadOnly` 계정에 권한이 없을 수 있다. **그때는 그 길이 막힌 것이고**,
    error로 흡수돼 조사 기록에 "못 찾았다"가 남아야 한다 — 순찰이 죽으면 안 된다.

    실접속 대신 `_database`가 던지게 한다. 못 붙는 주소를 쓰면
    `serverSelectionTimeoutMS`(5초)를 그대로 기다린다 — 테스트 묶음에 5초를 더할
    이유가 없고, 여기서 보려는 것은 **예외를 흡수하는가**뿐이다.
    """
    reader = RealMongoReader(CFG, clock=lambda: datetime(2026, 9, 18, tzinfo=UTC))
    monkeypatch.setattr(reader, "_database",
                        lambda: (_ for _ in ()).throw(RuntimeError("권한이 없다")))
    result = await reader.list_collections()
    assert result.status == "error" and "권한이 없다" in result.error
    assert "collections" in result.source          # 무엇을 물었는지가 남는다


def test_스텁도_같은_표면을_갖는다():
    """스텁이 포트를 다 구현했는지는 ABC가 강제한다 — 인스턴스가 만들어지면 통과다."""
    from src.infrastructure.stubs import StubMongoReader

    StubMongoReader({"alarm": []}, clock=lambda: datetime(2026, 9, 18, tzinfo=UTC))


async def test_스텁이_컬렉션_이름을_정렬해_돌려준다():
    """순서가 흔들리면 같은 입력에 리드가 다른 컬렉션을 먼저 본다 — 재현이 안 된다."""
    from src.infrastructure.stubs import StubMongoReader

    stub = StubMongoReader({"zeta": [], "alpha": [], "mid": []},
                           clock=lambda: datetime(2026, 9, 18, tzinfo=UTC))
    result = await stub.list_collections()
    assert result.data == ["alpha", "mid", "zeta"]


# ── 프록시 예비 주소(R3-5z ㉕) — 실서버 없이 `client_factory`로 주소마다 가짜 클라이언트 ──

class _Raising:
    """클라이언트·DB·컬렉션 자리 모두 — 질의마다 그 오류를 낸다(pymongo는 질의 때 서버를 고른다). 불린 수를 센다."""

    def __init__(self, exc):
        self._exc, self.calls = exc, 0

    def __getitem__(self, _name):
        return self

    def find(self, *args, **kwargs):
        self.calls += 1
        raise self._exc

    async def count_documents(self, *args, **kwargs):
        self.calls += 1
        raise self._exc


def _unreachable(host="h:27017"):
    from pymongo.errors import ServerSelectionTimeoutError
    return ServerSelectionTimeoutError(f"{host}: [Errno 111] Connection refused")


def _fallback_mongo(origin, proxy=None, *, proxy_url="mongodb://p:17017", fallback=True, pins=None):
    opened = []

    def factory(url, **kwargs):
        opened.append((url, kwargs))
        return {"mongodb://h:27017": origin, "mongodb://p:17017": proxy}[url]
    cfg = MongoConfig(url="mongodb://h:27017", database="data", proxy_url=proxy_url)
    reader = RealMongoReader(cfg, clock=lambda: datetime(2026, 9, 18, tzinfo=UTC), site="mx/gumi", fallback=fallback,
                             pinned=set() if pins is None else pins, client_factory=factory)
    return reader, opened


async def test_mongo_원이_되면_원으로_읽고_원_접속은_짧은_타임아웃이고_source에_경로가_남는다():
    reader, opened = _fallback_mongo({"data": _FakeDatabase([{"i": 1}])})
    got = await reader.find("oee", {}, limit=5)
    assert got.status == "ok" and got.data == [{"i": 1}] and got.source == "mongo:data.oee find={} limit=5 · 경로=원"
    [(url, kwargs)] = opened
    assert url == "mongodb://h:27017" and kwargs["serverSelectionTimeoutMS"] == 3000 and kwargs["connectTimeoutMS"] == 3000


async def test_mongo_원이_서버를_못_고르면_프록시로_읽고_고정해_다음엔_원을_다시_안_친다():
    origin, pins = _Raising(_unreachable()), set()
    reader, opened = _fallback_mongo(origin, {"data": _FakeDatabase([{"i": 1}, {"i": 2}])}, pins=pins)
    got = await reader.count("oee", {})
    assert got.status == "ok" and got.data == 2 and got.source == "mongo:data.oee count={} · 경로=프록시"
    assert pins == {("mx/gumi", "mongo")} and origin.calls == 1
    url, kwargs = opened[1]
    assert url == "mongodb://p:17017" and kwargs["serverSelectionTimeoutMS"] == 5000 and "connectTimeoutMS" not in kwargs
    again = await reader.find("oee", {}, limit=1)
    assert again.status == "ok" and again.source.endswith(" · 경로=프록시") and again.envelope.complete is False and origin.calls == 1


async def test_mongo_둘_다_실패하면_두_오류를_다_든_실패이고_대상이_답한_실패는_대체하지_않는다():
    from pymongo.errors import OperationFailure

    reader, _ = _fallback_mongo(_Raising(_unreachable()), _Raising(_unreachable("p:17017")))
    got = await reader.find("oee", {})
    assert got.status == "error" and got.source.endswith(" · 경로=프록시")
    assert got.error == ("ProxyAlsoFailed: 원 ServerSelectionTimeoutError: h:27017: [Errno 111] Connection refused → "
                         "프록시 ServerSelectionTimeoutError: p:17017: [Errno 111] Connection refused")
    for answered in (OperationFailure("Authentication failed.", code=18), OperationFailure("not authorized on data", code=13)):
        pins = set()
        reader, opened = _fallback_mongo(_Raising(answered), {"data": _FakeDatabase([])}, pins=pins)
        got = await reader.count("oee", {})
        assert got.status == "error" and got.error.startswith("OperationFailure") and got.source.endswith(" · 경로=원")
        assert pins == set() and [u for u, _ in opened] == ["mongodb://h:27017"]


async def test_mongo_예비_주소가_없거나_비었거나_스위치가_꺼지면_지금과_같다():
    for proxy_url, fallback in ((None, True), ("", True), ("mongodb://p:17017", False)):
        reader, opened = _fallback_mongo(_Raising(_unreachable()), {"data": _FakeDatabase([])}, proxy_url=proxy_url, fallback=fallback,
                                         pins={("mx/gumi", "mongo")})
        got = await reader.count("oee", {})
        assert got.status == "error" and got.error == "ServerSelectionTimeoutError: h:27017: [Errno 111] Connection refused"
        assert got.source == "mongo:data.oee count={}"
        [(url, kwargs)] = opened
        assert url == "mongodb://h:27017" and kwargs == {"serverSelectionTimeoutMS": 5000}


# ── 첫 요청 무응답(R3-5z ㉚) — 서버를 고른 뒤 첫 질의에 답이 없으면 원 실패 ──

def test_mongo_무응답_판정은_답이_없는_것까지이고_대상의_답은_아니다():
    from pymongo.errors import AutoReconnect, ConfigurationError, NetworkTimeout, NotPrimaryError, OperationFailure, WaitQueueTimeoutError
    from src.infrastructure.mongo_reader import no_answer

    for silent in (NetworkTimeout("h:27017: timed out"), AutoReconnect("h:27017: connection closed"), _unreachable()):
        assert no_answer(silent), silent
    for answered in (NotPrimaryError("not primary"), OperationFailure("Authentication failed.", code=18), ConfigurationError("bad uri"),
                     WaitQueueTimeoutError("pool full"), ValueError("x")):
        assert not no_answer(answered), answered


async def test_mongo_고른_서버가_첫_질의에_답이_없으면_프록시로_읽고_고정한다():
    from pymongo.errors import AutoReconnect, NetworkTimeout

    for silent in (NetworkTimeout("h:27017: timed out"), AutoReconnect("h:27017: connection closed")):
        origin, pins = _Raising(silent), set()
        reader, opened = _fallback_mongo(origin, {"data": _FakeDatabase([{"i": 1}])}, pins=pins)
        got = await reader.count("oee", {})
        assert got.status == "ok" and got.data == 1 and got.source == "mongo:data.oee count={} · 경로=프록시", silent
        assert pins == {("mx/gumi", "mongo")} and origin.calls == 1


class _MongoBreaks:
    """처음엔 그 DB로 답하고, `broken`을 켜면 질의마다 그 오류 — 원이 한 번 답한 뒤에 느려진 것."""

    def __init__(self, database, exc):
        self._database, self._raising, self.broken = database, _Raising(exc), False

    def __getitem__(self, name):
        return self._raising if self.broken else {"data": self._database}[name]


async def test_mongo_원이_한_번_답한_뒤의_시간_초과는_대체하지_않는다():
    from pymongo.errors import NetworkTimeout

    origin, pins = _MongoBreaks(_FakeDatabase([{"i": 1}]), NetworkTimeout("h:27017: timed out")), set()
    reader, opened = _fallback_mongo(origin, {"data": _FakeDatabase([])}, pins=pins)
    assert (await reader.count("oee", {})).source == "mongo:data.oee count={} · 경로=원"
    origin.broken = True
    got = await reader.count("oee", {})
    assert got.status == "error" and got.error == "NetworkTimeout: h:27017: timed out" and got.source.endswith(" · 경로=원")
    assert pins == set() and [u for u, _ in opened] == ["mongodb://h:27017"]

