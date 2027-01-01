"""도구의 문 — 여는 것, 나가기 전의 거절, 자리와 시간, 내보내는 글, 감사."""
import asyncio
import json
import time
from datetime import datetime, timezone
from typing import get_args

import pytest

from src.config.schema_site import SiteConfig
from src.config.schema_tools import ToolLimits
from src.domain.actions import ACTIONS
from src.domain.envelope import ErrorCode, ProbeResult
from src.infrastructure.factory import Adapters
from src.toolkit.assemble import SiteTools, open_site
from src.toolkit.door import NEXT_STEP, OPEN, ToolDoor

T0 = datetime(2027, 1, 1, 9, 0, tzinfo=timezone.utc)


def clock():
    return T0


class Fake:
    """어댑터 하나 — 어느 메서드든 받은 것을 적고 `answer`를 준다. `gate`가 있으면 열릴 때까지 안 끝난다."""

    def __init__(self, answer="v", *, gate=None, seconds=0.0, cleanup=0.0):
        self.answer, self.gate, self.seconds, self.cleanup = answer, gate, seconds, cleanup
        self.calls, self.now, self.peak, self.cancelled = [], 0, 0, 0

    def __getattr__(self, method):
        if method.startswith("_") or method == "close":
            raise AttributeError(method)

        async def read(*args, **kwargs):
            self.calls.append((method, args, kwargs))
            self.now += 1
            self.peak = max(self.peak, self.now)
            try:
                if self.gate is not None:
                    await self.gate.wait()
                await asyncio.sleep(self.seconds)
            except asyncio.CancelledError:
                self.cancelled += 1
                await asyncio.sleep(self.cleanup)
                raise
            finally:
                self.now -= 1
            if isinstance(self.answer, BaseException):
                raise self.answer
            if isinstance(self.answer, ProbeResult):
                return self.answer
            return ProbeResult.succeeded(self.answer, source="redis:redis://h.example:6379/0:GET k", clock=clock)
        return read


def _tools(fct="gumi", **adapters) -> SiteTools:
    site = SiteConfig.model_validate({"site": {"gbm": "mx", "fct": fct}, "infra": {"redis": {"url": "redis://h:6379"}}})
    return SiteTools(site=site, adapters=Adapters(**{**dict.fromkeys(("redis", "mongo", "kafka", "rest", "code")), **adapters}), code=None, services=(),
                     flow_graph=None, graph_note="")


def _door(audit=None, **limits) -> ToolDoor:
    return ToolDoor(ToolLimits(**limits), clock, audit or (lambda record: None))


async def _until(ready, seconds=3.0):
    for _ in range(int(seconds / 0.005)):
        if ready():
            return
        await asyncio.sleep(0.005)
    raise AssertionError("기다리던 상태가 안 됐다")


GET = ("redis.get", {"key": "k"}, "c")
TAIL = ("kafka.tail", {"topic": "t"}, "c")


# ── 무엇을 여는가 ─────────────────────────────────────────────────────

def test_여는_것은_정확히_열일곱이고_전부_등재된_읽기다():
    assert len(OPEN) == 17 and OPEN <= set(ACTIONS) and OPEN == {
        "redis.get", "redis.scan", "redis.ttl",
        "mongo.find", "mongo.count", "mongo.list_collections",
        "kafka.list_topics", "kafka.group_offsets", "kafka.tail", "kafka.message_at", "kafka.offsets",
        "code.services", "code.flow", "code.trace", "code.callers", "code.uses", "code.resources"}


CLOSED = {"code.config": {"service": "s"}, "code.grep": {"patterns": ["p"]}, "code.read": {"service": "s", "path": "p"}, "rest.query": {"entry": "e", "params": {}},
          "kafka.count_type": {"topic": "t", "class": "C"}, "recompute.count": {"collection": "c", "filter": {}, "expect": {}},
          "recompute.sum": {"collection": "c", "filter": {}, "field": "f", "expect": {}}}


def test_등재된_읽기는_열었거나_닫았다():
    """등재 표에 새 줄이 생기면 여기서 걸린다 — 열지 닫을지는 사람이 정한다."""
    assert set(CLOSED) == set(ACTIONS) - OPEN


@pytest.mark.parametrize("action,params", [*CLOSED.items(), *((name, {}) for name in ("mongo.aggregate", "redis.close", "code", "", None, ["redis.get"]))])
async def test_안_연_것은_나가지_않고_틀린_요청이다(action, params):
    """인자는 맞게 준다 — 인자가 틀려서가 아니라 안 열어서 거절하는 것을 본다."""
    every = Fake()
    got = await _door().call(_tools(redis=every, mongo=every, kafka=every, rest=every, code=every), action, params, "c")
    assert (got.status, got.error_code, every.calls) == ("error", "bad_request", []) and got.observed_at == T0 and got.complete is False
    assert got.error.startswith("안 여는 읽기")


KAFKA = {"kafka.list_topics": {}, "kafka.group_offsets": {"group": "g"}, "kafka.tail": {"topic": "t"}, "kafka.message_at": {"topic": "t", "partition": 0, "offset": 1},
         "kafka.offsets": {"topic": "t"}}


@pytest.mark.parametrize("action,params", KAFKA.items())
async def test_연_kafka_읽기는_전부_차례와_시간과_크기를_지킨다(action, params):
    """어댑터의 시간 상한은 `tail`에만 있다 — 나머지 넷은 문이 안 끊으면 aiokafka의 40초를 기다린다."""
    got = await _door(kafka_seconds=0.05).call(_tools(kafka=Fake(seconds=1)), action, params, "c")
    assert got.error_code == "site_timeout" and "kafka_seconds" in got.error
    both, door = Fake(seconds=0.02), _door()
    await asyncio.gather(*(door.call(_tools(kafka=both), action, params, "c") for _ in range(3)))
    assert both.peak == 1 and len(both.calls) == 3
    assert (await _door(result_bytes=10).call(_tools(kafka=Fake("가" * 10)), action, params, "c")).error_code == "rejected_limit"


# ── 나가기 전의 거절 ──────────────────────────────────────────────────

@pytest.mark.parametrize("params", [{"key": "k", "pattern": "*"}, {}, None, [], "{", {"key": "k", "limit": 1}])
async def test_모르는_인자와_모자란_인자와_객체가_아닌_것은_틀린_요청이다(params):
    redis = Fake()
    assert (await _door().call(_tools(redis=redis), "redis.get", params, "c")).error_code == "bad_request" and redis.calls == []


async def test_그_사이트에_없는_시스템은_틀린_요청이다():
    got = await _door().call(_tools(redis=Fake()), "mongo.count", {"collection": "c", "filter": {}}, "c")
    assert got.error_code == "bad_request" and "mongo" in got.error


LIMITED = [("mongo.find", {"collection": "c", "filter": {}}), ("kafka.tail", {"topic": "t"})]


@pytest.mark.parametrize("limit,shown", [(0, "0"), (-1, "-1"), ("5", '"5"'), (5.0, "5.0"), (1000.0, "1000.0"), (True, "true"), (None, "null"), ([1], "[1]")])
@pytest.mark.parametrize("action,params", LIMITED)
async def test_limit가_1_이상의_정수가_아니면_틀린_요청이고_나가지_않는다(action, params, limit, shown):
    """`rejected_limit`이면 다음 할 일이 "limit를 줄여"라서, 0을 보낸 쪽이 더 줄여서 다시 부른다. 틀린 값은 보낸 그대로 보인다 — 글자 "5"를 5로
    적으면 무엇을 고칠지 모른다."""
    every = Fake()
    got = await _door(mongo_rows=7, kafka_messages=7).call(_tools(mongo=every, kafka=every), action, {**params, "limit": limit}, "c")
    assert got.error_code == "bad_request" and every.calls == [] and got.error == f"limit는 1 이상의 정수다 — {shown}" and "줄여" not in got.next_step


@pytest.mark.parametrize("action,params", LIMITED)
async def test_상한을_넘은_limit는_줄이라고_하고_나가지_않는다(action, params):
    every = Fake()
    got = await _door(mongo_rows=7, kafka_messages=7).call(_tools(mongo=every, kafka=every), action, {**params, "limit": 8}, "c")
    assert got.error_code == "rejected_limit" and every.calls == [] and "상한 7" in got.error and "줄여" in got.next_step


async def test_limit를_안_주면_상한값이_들어가고_준_값은_그대로_간다():
    every, door = Fake([]), _door(mongo_rows=7, kafka_messages=6)
    tools, find = _tools(mongo=every, kafka=every, code=every), {"collection": "c", "filter": {}}
    got = await door.call(tools, "mongo.find", find, "c")
    await door.call(tools, "mongo.find", {**find, "limit": 7}, "c")
    await door.call(tools, "mongo.find", {**find, "limit": 1}, "c")
    await door.call(tools, "kafka.tail", {"topic": "t"}, "c")
    assert [kwargs for _, _, kwargs in every.calls] == [{"limit": 7}, {"limit": 7}, {"limit": 1}, {"limit": 6}]
    assert "limit=7" in got.source and find == {"collection": "c", "filter": {}}         # 물은 것을 말하고, 부른 쪽의 dict는 안 고친다
    every.calls.clear()
    await door.call(tools, "code.flow", {"name": "n"}, "c")
    assert every.calls == [("flow", ("n",), {})]                                          # `limit`이 없는 읽기에는 안 넣는다


# ── 자리 ─────────────────────────────────────────────────────────────

async def test_동시에_여섯을_불러도_사이트당_둘이고_다른_사이트는_따로다():
    here, there, door = Fake(seconds=0.02), Fake(seconds=0.02), _door()
    got = await asyncio.gather(*(door.call(_tools(fct, redis=redis), *GET) for _ in range(6) for fct, redis in (("gumi", here), ("sevt", there))))
    assert {r.status for r in got} == {"ok"} and (here.peak, there.peak) == (2, 2) and len(here.calls) == 6


async def test_kafka는_사이트당_하나이고_사이트_자리_안에서다():
    gate = asyncio.Event()
    redis, kafka, door = Fake(gate=gate), Fake(gate=gate), _door()
    tools = _tools(redis=redis, kafka=kafka)
    jobs = [asyncio.ensure_future(door.call(tools, *TAIL)) for _ in range(2)]
    await _until(lambda: kafka.now == 1)
    jobs += [asyncio.ensure_future(door.call(tools, *GET)) for _ in range(2)]
    # 기다리는 둘째 kafka가 사이트 자리를 쥐고 있으면 redis가 하나도 못 읽는다.
    await _until(lambda: redis.now == 1)
    await asyncio.sleep(0.02)
    assert (kafka.now, redis.now) == (1, 1)                                               # 합쳐서 둘
    gate.set()
    assert {r.status for r in await asyncio.gather(*jobs)} == {"ok"} and kafka.peak == 1


async def test_code는_사이트와_상관없이_프로세스에_둘이고_사이트_자리를_안_쓴다():
    gate = asyncio.Event()
    code, redis, door = Fake(gate=gate), Fake(), _door()
    jobs = [asyncio.ensure_future(door.call(_tools(fct, code=code, redis=redis), "code.services", {}, "c")) for fct in ("gumi", "sevt", "a", "b")]
    await _until(lambda: code.now == 2)
    assert {(await door.call(_tools("gumi", redis=redis), *GET)).status for _ in range(2)} == {"ok"} and code.now == 2
    gate.set()
    await asyncio.gather(*jobs)
    assert code.peak == 2


# ── 시간 ─────────────────────────────────────────────────────────────

async def test_차례가_안_오면_busy이고_읽지_않는다():
    gate = asyncio.Event()
    redis, door = Fake(gate=gate), _door(per_site=1, call_seconds=30)
    first = asyncio.ensure_future(door.call(_tools(redis=redis), *GET))
    await _until(lambda: redis.now == 1)
    door._limits = ToolLimits(call_seconds=0.05)                   # 앞 읽기는 안 끝난 채로 뒤의 부름만 짧게
    got = await door.call(_tools(redis=redis), *GET)
    assert got.error_code == "busy" and len(redis.calls) == 1 and "0.05초" in got.error
    gate.set()
    assert (await first).status == "ok"


async def test_읽다가_끝나면_시간_초과이고_읽기를_취소하고_자리를_비운다():
    redis, door = Fake(seconds=30), _door(call_seconds=0.05, per_site=1)
    got = await door.call(_tools(redis=redis), *GET)
    assert got.error_code == "site_timeout" and "0.05초" in got.error and got.data is None
    await _until(lambda: redis.cancelled == 1)
    assert (await door.call(_tools(redis=Fake()), *GET)).status == "ok"


async def test_전체_시간에_기다린_시간이_든다():
    door, slow = _door(per_site=1, call_seconds=0.6), Fake(seconds=30)
    first = asyncio.ensure_future(door.call(_tools(redis=Fake(seconds=0.4)), *GET))
    await asyncio.sleep(0.01)
    started = time.monotonic()
    got = await door.call(_tools(redis=slow), *GET)
    assert got.error_code == "site_timeout" and len(slow.calls) == 1 and time.monotonic() - started < 0.9     # 안 들면 1.0초
    assert (await first).status == "ok"


async def test_kafka_읽기는_따로_짧고_차례를_기다린_시간은_안_든다():
    got = await _door(kafka_seconds=0.05).call(_tools(kafka=Fake(seconds=1)), *TAIL)
    assert got.error_code == "site_timeout" and "kafka_seconds" in got.error
    door, kafka = _door(kafka_seconds=0.5), Fake(seconds=0.3)
    both = await asyncio.gather(*(door.call(_tools(kafka=kafka), *TAIL) for _ in range(2)))
    assert [r.status for r in both] == ["ok", "ok"] and kafka.peak == 1
    # 다른 읽기에는 안 건다.
    assert (await _door(kafka_seconds=0.01).call(_tools(redis=Fake(seconds=0.05)), *GET)).status == "ok"


async def test_정리가_긴_읽기는_답을_안_늦추고_자리는_정말_끝나야_빈다():
    """자리를 바로 비우면 정리 중인 접속과 새 읽기가 겹치고, 정리를 기다리면 상한을 넘겨 답한다."""
    redis, door = Fake(seconds=30, cleanup=0.4), _door(per_site=1, call_seconds=0.05)
    started = time.monotonic()
    assert (await door.call(_tools(redis=redis), *GET)).error_code == "site_timeout" and time.monotonic() - started < 0.3
    after = Fake()
    assert (await door.call(_tools(redis=after), *GET)).error_code == "busy" and after.calls == []
    await _until(lambda: redis.now == 0)
    await asyncio.sleep(0)
    assert (await door.call(_tools(redis=after), *GET)).status == "ok"


async def test_부른_쪽이_그만두면_읽기도_그만두고_감사는_남는다():
    records, redis = [], Fake(seconds=30)
    door = _door(records.append, per_site=1)
    job = asyncio.ensure_future(door.call(_tools(redis=redis), *GET))
    await _until(lambda: redis.now == 1)
    job.cancel()
    with pytest.raises(asyncio.CancelledError):
        await job
    await _until(lambda: redis.now == 0)
    assert redis.cancelled == 1 and [r["code"] for r in records] == ["cancelled"]
    assert (await door.call(_tools(redis=Fake()), *GET)).status == "ok"


# ── 내보내는 것 ───────────────────────────────────────────────────────

async def test_결과의_JSON이_상한을_넘으면_거절하고_딱_상한은_통과한다():
    """글자가 아니라 바이트다 — `"가가가"`는 따옴표까지 11바이트."""
    for limit, code in ((11, None), (10, "rejected_limit")):
        got = await _door(result_bytes=limit).call(_tools(redis=Fake("가가가")), *GET)
        assert got.error_code == code and got.data == (None if code else "가가가")


async def test_성공은_데이터와_관측_시각과_잘림을_싣고_source에_주소가_없다():
    answer = ProbeResult.succeeded([{"at": T0, "n": (1, 2)}], source="mongo:mongodb://u:pw@h.example:27017/d", clock=lambda: datetime(2026, 1, 1, tzinfo=timezone.utc),
                                   truncated_reason="5건에서 끊음")
    got = await _door().call(_tools(mongo=Fake(answer)), "mongo.find", {"collection": "c", "filter": {"a": 1}, "limit": 5}, "c")
    assert got.source == "mongo.find collection='c' filter={'a': 1} limit=5" and got.site == "mx/gumi" and got.observed_at.year == 2026
    assert (got.complete, got.truncated_reason) == (False, "5건에서 끊음") and "없다" in got.next_step
    assert got.data == [{"at": str(T0), "n": [1, 2]}]                                     # 센 것과 나가는 것이 같은 JSON이다
    json.dumps(got.model_dump(mode="json"))
    # 짝 없는 서로게이트는 UTF-8로 못 적는다 — 그대로 실으면 여기서는 성공이고 서버가 적을 때 터진다.
    json.loads((await _door().call(_tools(redis=Fake(json.loads('"a\\ud800"'))), *GET)).model_dump_json())
    whole = await _door().call(_tools(redis=Fake()), *GET)
    assert (whole.complete, whole.next_step, whole.error, whole.data) == (True, None, None, "v")


@pytest.mark.parametrize("action,params,said", [
    ("kafka.tail", {"topic": "t"}, "끝에서 일부만 봤다 — '없다'고 말할 수 없다. limit를 줄여도 앞은 안 나온다. "
                                   "앞의 한 건은 kafka.offsets로 범위를 보고 kafka.message_at으로 읽는다"),
    ("redis.scan", {"pattern": "*"}, "전부가 아니다 — '없다'고 말할 수 없다. 개수에서 끊겼으면 pattern을 좁힌다. "
                                     "다 못 훑었으면 좁혀도 같다 — 키 이름을 알면 redis.get으로 읽는다"),
    ("mongo.find", {"collection": "c", "filter": {}}, "전부가 아니다 — 이 답으로 '없다'고 말할 수 없다. 범위를 좁혀 다시 부른다")])
async def test_잘린_답의_다음_할_일은_읽기마다_다르다(action, params, said):
    """`tail`에서 좁힐 것은 `limit`뿐이라 "범위를 좁혀"라고 하면 `limit`만 줄여 되풀이한다. 다 못 훑은 SCAN은 좁혀도 같은 자리에서 멈춘다."""
    def answer(why):
        return Fake(ProbeResult.succeeded([], source="s", clock=clock, truncated_reason=why))
    cut, whole = answer("끊음"), answer(None)
    got = await _door().call(_tools(redis=cut, mongo=cut, kafka=cut), action, params, "c")
    assert (got.complete, got.next_step) == (False, said)
    assert (await _door().call(_tools(redis=whole, mongo=whole, kafka=whole), action, params, "c")).next_step is None


def _failed(error, code):
    return Fake(ProbeResult.failed(error, source="redis:redis://h.example:6379/0:GET k", clock=clock, error_code=code))


@pytest.mark.parametrize("error,code,names", [
    ("ConnectionError: Error 111 connecting to h.example:6379. Connect call failed ('10.1.2.3', 6379).", "site_unreachable", ["ConnectionError"]),
    ("TimeoutError: Timeout reading from h.example:6379", "site_timeout", ["TimeoutError"]),
    ("ProxyAlsoFailed: 원 ConnectionError: Error 111 connecting to h.example:6379 → 프록시 TimeoutError: Timeout reading from p.example:1", "site_timeout",
     ["ConnectionError", "TimeoutError"]),
    ("20초 안에 안 끝났다(h.example)", "site_timeout", [])])
async def test_못_붙음과_시간_초과의_글에는_예외_이름만_남는다(error, code, names):
    got = await _door().call(_tools(redis=_failed(error, code)), *GET)
    assert got.error_code == code and all(name in got.error for name in names)
    assert "example" not in got.model_dump_json() and "10.1.2.3" not in got.model_dump_json() and "6379" not in got.model_dump_json()


@pytest.mark.parametrize("error,kept", [
    ("ProxyAlsoFailed: 원 ConnectionError: Error 111 connecting to h.example:6379 → 프록시 AuthenticationError: invalid password", "invalid password"),
    ("MovedError: MOVED 3999 10.1.2.3:6381", "MOVED 3999"),
    ("원 부트스트랩 주소에 TCP로 못 붙는다 — broker1:9092 ConnectionRefusedError → 프록시 토픽이 없거나 파티션을 못 찾았다 — t", "토픽이 없거나"),
    ("OperationFailure: no primary, servers: [<ServerDescription ('h.example', 27017) server_type: Unknown>]", "server_type: Unknown")])
async def test_다른_실패의_글에서도_주소_꼴은_가린다(error, kept):
    """프록시 예비 접속이 걸린 사이트는 원 주소의 실패 글이 프록시 쪽 오류 앞에 붙어 온다 — 코드는 프록시 쪽 것이다."""
    got = (await _door().call(_tools(redis=_failed(error, "site_refused")), *GET)).error
    assert kept in got and "<주소>" in got and not any(word in got for word in ("example", "10.1.2.3", "broker1", "27017", "9092", "6381"))


async def test_코드가_없는_실패는_failed이고_파일과_줄은_안_가린다():
    got = await _door().call(_tools(code=_failed("그런 자리가 없다 — src/a.py:120", None)), "code.services", {}, "c")
    assert got.error_code == "failed" and "src/a.py:120" in got.error


def test_다음에_할_일이_코드마다_있다():
    assert set(NEXT_STEP) == set(get_args(ErrorCode)) and all(NEXT_STEP.values())


async def test_던지지_않는다():
    assert (await _door().call(_tools(redis=Fake(RuntimeError("h.example:6379"))), *GET)).error_code == "failed"
    got = await _door().call(None, *GET)
    assert got.status == "error" and got.error_code == "failed"
    # 라이브러리가 안에서 스스로 취소한 읽기 — 부른 쪽이 그만둔 것으로 올리면 서버의 부름이 통째로 끊긴다.
    assert (await _door().call(_tools(redis=Fake(asyncio.CancelledError())), *GET)).error_code == "failed"
    # JSON에 없는 것은 글자로 — NaN을 그대로 두면 받는 쪽의 파서가 답 전체를 못 읽는다.
    assert (await _door().call(_tools(redis=Fake([float("nan"), T0])), *GET)).data == ["NaN", str(T0)]


async def test_죽은_주소를_불러도_결과에_그_주소가_없다(tmp_path):
    site = SiteConfig.model_validate({"site": {"gbm": "mx", "fct": "gumi"}, "infra": {
        "redis": {"url": "redis://127.0.0.1:1"}, "kafka": {"consumer": {"bootstrap_server": ["127.0.0.1:1"], "topic": {"t": "t"}}}}})
    tools = open_site(site, knowledge_root=tmp_path, graph_dir=tmp_path, clock=clock, limits=ToolLimits())
    try:
        for call in (GET, ("redis.scan", {"pattern": "*"}, "c"), ("redis.ttl", {"key": "k"}, "c"), *((name, params, "c") for name, params in KAFKA.items())):
            got = await _door().call(tools, *call)
            assert got.error_code == "site_unreachable" and "127.0.0.1" not in got.model_dump_json() and "ConnectionError" in got.error, got
    finally:
        await tools.close()


async def test_재생에서_녹화에_없는_키는_not_recorded이고_보통_스텁에서는_없음이다(tmp_path):
    site = _tools().site
    at = dict(knowledge_root=tmp_path, graph_dir=tmp_path, clock=clock, limits=ToolLimits())
    replay = {"snapshot": {"id": "s", "captured_at": "2026-12-01T09:00:00+09:00"}, "redis": {"k": "v"}}
    got = await _door().call(open_site(site, **at, seeds=replay), "redis.get", {"key": "x"}, "c")
    assert got.error_code == "not_recorded" and got.observed_at.month == 12
    got = await _door().call(open_site(site, **at, seeds={"redis": {"k": "v"}}), "redis.get", {"key": "x"}, "c")
    assert (got.status, got.data, got.complete) == ("ok", None, True)


def test_연_코드_읽기는_설정과_코드의_줄을_안_내보낸다(tmp_path, monkeypatch, capsys):
    """`code.config`·`grep`·`read`를 닫은 까닭은 대상 레포에 비밀값이 있다고 보기 때문이다. 흐름 그래프는 근거로 그 줄의 원문을 들고 있다 —
    한 줄로 붙여 쓴 설정이면 토픽 이름의 근거 줄에 비밀번호도 있다. 답에는 `파일:줄`만 나가야 한다."""
    from src.config.loader import load_site_config
    from tests.knowledge.test_cli_code import _flow_tree, _run
    from tests.support import git

    monkeypatch.setenv("GRAPHIFY_BIN", str(tmp_path / "없는-graphify"))
    root, checkout, graph = _flow_tree(tmp_path), tmp_path / "checkout", tmp_path / "out" / "graph" / "mx"
    config = checkout / "config/gbm/mx.json"
    config.write_text(json.dumps({**json.loads(config.read_text(encoding="utf-8")), "password": "아주비밀"}, ensure_ascii=False), encoding="utf-8")
    writer = checkout / "sink/writer.py"
    writer.write_text(writer.read_text(encoding="utf-8").replace(".insert_one(m)", '.insert_one({**m, "token": "아주비밀"})'), encoding="utf-8")
    git("add", "-A", cwd=checkout)
    git("commit", "-qm", "secret", cwd=checkout)
    assert _run(root, tmp_path, monkeypatch, capsys, "code", "graph")[0] == 0
    assert "아주비밀" in (graph / "overlay.json").read_text(encoding="utf-8")                  # 그래프는 들고 있다
    site, _ = load_site_config(root, "mx", "gumi", env={})
    tools, door = open_site(site, knowledge_root=tmp_path / "knowledge", graph_dir=graph, clock=clock, seeds={}, limits=ToolLimits()), _door()
    asks = [("code.services", {}), ("code.flow", {"name": "mx.alarm.main"}), ("code.flow", {"name": "sink"}), ("code.flow", {"name": "alarm_events"}),
            ("code.trace", {"endpoint": "/summary/badge"}), ("code.callers", {"name": "badge"}), ("code.uses", {"name": "alarm_events"}),
            ("code.resources", {"name": "sink.writer.run"}), ("code.flow", {"name": "없는이름"})]

    async def go():
        return [(action, await door.call(tools, action, params, "c")) for action, params in asks]
    *said, (_, unknown) = asyncio.run(go())
    assert all(got.status == "ok" and got.data for _, got in said), said
    assert {action for action, _ in said} == {name for name in OPEN if name.startswith("code.")}
    assert "아주비밀" not in "".join(got.model_dump_json() for _, got in said)
    assert "config/gbm/mx.json:L1" in said[1][1].data                                        # 근거의 자리는 나간다
    assert unknown.error_code == "failed" and "없는이름" in unknown.error


# ── 감사 ─────────────────────────────────────────────────────────────

async def test_감사는_부를_때마다_한_번이고_거절도_남고_데이터는_안_남는다():
    records = []
    door, tools = _door(records.append), _tools(redis=Fake("아주비밀"), mongo=Fake([1, 2, 3]), kafka=Fake({"topic": "t", "messages": ["아주비밀"] * 4}))
    await door.call(tools, "redis.get", {"key": "k"}, "누구")
    await door.call(tools, "mongo.find", {"collection": "c", "filter": {}}, "누구")
    await door.call(tools, *TAIL)
    await door.call(_tools(redis=Fake(None)), *GET)
    await door.call(tools, "rest.query", {"entry": "e"}, "누구")
    await door.call(tools, "mongo.find", {"collection": "c", "filter": {}, "limit": 0}, "누구")
    assert [list(r) for r in records] == [["at", "caller", "tool", "site", "params", "code", "rows", "ms"]] * 6
    assert [(r["tool"], r["code"], r["rows"]) for r in records] == [
        ("redis.get", None, 1), ("mongo.find", None, 3), ("kafka.tail", None, 4), ("redis.get", None, 0), ("rest.query", "bad_request", None),
        ("mongo.find", "bad_request", None)]
    assert records[0] | {"ms": 0} == {"at": T0.isoformat(), "caller": "누구", "tool": "redis.get", "site": "mx/gumi", "params": {"key": "k"}, "code": None,
                                      "rows": 1, "ms": 0}
    assert records[1]["params"]["limit"] == 200 and isinstance(records[0]["ms"], int) and "아주비밀" not in json.dumps(records, ensure_ascii=False)


@pytest.mark.parametrize("action,data,rows", [
    ("kafka.tail", {"topic": "t", "messages": [1, 2]}, 2), ("kafka.tail", {"topic": "t", "messages": []}, 0),
    ("kafka.group_offsets", {"group": "g", "total_lag": 9, "partitions": [1, 2, 3]}, 3), ("kafka.offsets", {"topic": "t", "partitions": [1], "messages": 70}, 1),
    ("kafka.message_at", {"found": True, "message": {"value": 1}}, 1), ("kafka.message_at", {"found": False, "message": None}, 0), ("kafka.list_topics", ["a", "b"], 2),
    # 모양이 달라도 감사는 안 빠진다.
    ("kafka.tail", "글", 1), ("kafka.tail", {"topic": "t"}, 1), ("kafka.tail", {"messages": None}, 0), ("kafka.tail", [1, 2], 2), ("kafka.tail", None, 0),
    ("kafka.message_at", "글", 1), ("kafka.offsets", {"partitions": 3}, 1)])
async def test_감사의_rows는_읽은_건수다(action, data, rows):
    records = []
    assert (await _door(records.append).call(_tools(kafka=Fake(data)), action, KAFKA[action], "c")).status == "ok" and [r["rows"] for r in records] == [rows]


async def test_감사의_ms는_기다린_시간까지다():
    records, door = [], None
    door = _door(records.append, per_site=1)
    await asyncio.gather(*(door.call(_tools(redis=Fake(seconds=0.1)), *GET) for _ in range(2)))
    assert 90 <= records[0]["ms"] < 190 <= records[1]["ms"]


async def test_감사는_비밀_이름의_인자를_가리고_문자열을_200자에서_자른다():
    records, mongo = [], Fake([])
    secret = {"password": "p1", "$or": [{"API_Token": "p2"}, {"user": {"clientSecret": ["p3"], "PWD": 4, "credentials": {"a": "p5"}}}], "memo": "가" * 300, "n": 1}
    await _door(records.append).call(_tools(mongo=mongo), "mongo.find", {"collection": "c", "filter": secret}, "x" * 300)
    shown = records[0]["params"]["filter"]
    assert shown == {"password": "***", "$or": [{"API_Token": "***"}, {"user": {"clientSecret": "***", "PWD": "***", "credentials": "***"}}],
                     "memo": "가" * 200, "n": 1}
    assert records[0]["caller"] == "x" * 200 and mongo.calls[0][1][1] is secret           # 대상에는 준 그대로 간다
    await _door(records.append).call(_tools(redis=Fake()), "y" * 300, {"passwd": "p6"}, "c")
    assert records[1]["tool"] == "y" * 200 and records[1]["params"] == {"passwd": "***"}
    await _door(records.append).call(_tools(redis=Fake()), "redis.get", '{"password": "p7"', "c")
    assert "p7" not in json.dumps(records[2])                                             # 객체가 아니면 이름을 못 가린다 — 내용을 안 적는다
    deep = {}
    for _ in range(900):
        deep = {"a": deep}
    await _door(records.append).call(_tools(mongo=mongo), "mongo.count", {"collection": "c", "filter": deep}, "c")
    assert len(records) == 4 and len(json.dumps(records[3])) < 1000                       # 깊은 인자로 감사를 못 비킨다


async def test_감사가_실패해도_결과는_돌려주고_stderr에_한_줄이다(capsys):
    def broken(record):
        raise OSError("디스크가 찼다")
    got = await _door(broken).call(_tools(redis=Fake("값")), *GET)
    assert got.status == "ok" and got.data == "값"
    err = capsys.readouterr().err
    assert len(err.splitlines()) == 1 and "감사" in err and "OSError" in err and "redis.get" in err and "값" not in err
