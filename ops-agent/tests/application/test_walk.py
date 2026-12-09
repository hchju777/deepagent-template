"""R3-3 ② — 코드가 상류를 걷는다. 입구의 고리(키 값의 잎 = 클래스 → `code.resources` → 자원 키 읽기)를 키마다 반복하고, 리드는 표를 받는다.
나쁨은 없음·빈 배열·0행뿐(사람 결정 10-14 — 손 규칙 없음). 값이 그 클래스를 대는 키는 출력이라 입력에서 뺀다(측정 #9 P0 3)."""
import json
from datetime import timedelta

from src.application.state import CaseState
from src.application.walk import MAX_DEPTH, MAX_READS, MAX_SECONDS, SCAN_READS, run_walk, status_of
from src.domain.case import Case, EvidenceRef, FilterHit, FilterScan, Rung, TargetPick, Walk
from src.domain.investigation import TaskOutcome, TaskRunnerPort
from tests.application.conftest import T0, task

_NAME = ("name", "key", "pattern", "collection", "topic")


class _Reads(TaskRunnerPort):
    """`(action, 이름)` → 원본. 없는 조합은 읽기 실패. 값 None은 Redis의 없는 키(성공인데 원본이 없다)."""

    def __init__(self, table):
        self.table, self.ran, self.params, self._raws = dict(table), [], [], {}

    def describe(self):
        return "reads"

    def raw(self, evidence_id):
        return self._raws.get(evidence_id)

    async def run(self, task, *, case):
        name = task.params["patterns"][0] if "patterns" in task.params else next((task.params[k] for k in _NAME if k in task.params), None)
        self.ran.append((task.action, name))
        self.params.append((task.action, dict(task.params)))
        if (task.action, name) not in self.table:
            return TaskOutcome(task_id=task.id, status="error", error="대본 없음")
        ref = EvidenceRef(id=f"{task.id}.e1", source=f"{task.action} {name}", summary="x", body="raw")
        self._raws[ref.id] = self.table[(task.action, name)]
        return TaskOutcome(task_id=task.id, status="ok", summary="s", evidence=[ref])


class _Lookup:
    """어댑터의 단일값 조회(`filter_lines`) 대역 — `(클래스, 필드들)` → `FilterScan`. 필드 없는 호출은 링크만 묻는 것(멈춘 자리의 뒤 칸). 없는 조합은 거르는
    줄 없음(클래스 파일 하나, 전부 대조)."""

    def __init__(self, table):
        self.table, self.calls = dict(table), []

    async def __call__(self, name, *, fields, **params):
        key = (name, tuple(sorted(fields.items())))
        self.calls.append((name, dict(fields), dict(params)))
        return self.table.get(key, FilterScan(files=[f"{name.lower()}.py"], checked=list(fields)))


def _res(writer, reads, writes=()):
    text = f"{writer} (x.py:L1) [dt-core · batch]\n  읽기 {len(reads)}:\n" + "".join(f"    {n} [{k}] — {writer}._run (x.py:L9)\n" for n, k in reads)
    if writes:
        text += f"  쓰기 {len(writes)}:\n" + "".join(f"    {n} [{k}] — {writer}._run (x.py:L12)\n" for n, k in writes)
    return text.rstrip("\n")


def _value(**obj):
    return {"type": "string", "value": json.dumps(obj)}


def _state(writer="W0", empty=("record[0].data",)):
    case = Case(id="c-9", gbm="mx", fct="gumi", origin="patrol", symptom="배지 0", t0=T0, check="badge_all_zero", target="L1/Alarm")
    picked = TargetPick(key="alarm:stats:L1", declared="alarm:stats:{line}", basis="b", empty=list(empty), writer=writer, writer_at="metadata.event_type")
    return CaseState(case=case, target=picked,
                     plan_tasks=[task("t-1", action="redis.get", params={"key": "alarm:stats:L1"}, status="ok", result_evidence_ids=["t-1.e1"])],
                     evidence=[EvidenceRef(id="t-1.e1", source="s", summary="x", body="")])


async def test_걷기는_쓴_쪽의_입력을_읽고_나쁜_입력의_쓴_쪽으로_한_홉_더_가며_입력이_다_정상이면_멈춘다():
    """표 한 행 = 코드가 읽은 키 하나. 대상 키 자신(선언 이름이 입력 목록에 있다 — ①-b의 보수적 읽기 분류)은 다시 안 읽고, 값이 이 클래스를 대는
    키는 **출력**으로 표에만 남긴다. 컬렉션 입력은 `mongo.find`. 읽기마다 State 태스크(입구 뒤 다음 번호부터 `t-2`…, `walked` 플래그)와 증거 — 판정이 인용한다."""
    rows = [{"c": 1, "d": "-"}, {"c": 2, "d": "-"}]
    runner = _Reads({
        ("code.resources", "W0"): _res("W0", [("in:a:{line}", "rediskey"), ("alarm:stats:{line}", "rediskey"), ("out:{line}", "rediskey"),
                                              ("events", "collection")], writes=[("x:{line}", "rediskey")]),
        ("redis.get", "in:a:L1"): _value(record=[], metadata={"event_type": "W1"}),
        ("redis.get", "out:L1"): _value(metadata={"event_type": "W0"}, n=1),
        ("mongo.find", "events"): [{"a": 1}, {"a": 2}],
        ("code.resources", "W1"): _res("W1", [("src:{line}", "rediskey")]),
        ("redis.get", "src:L1"): {"type": "string", "value": json.dumps(rows)}})
    patch = await run_walk(_state(), runner=runner, classes=frozenset({"W0", "W1"}), class_services={"W0": ("batch",), "W1": ("collector",)},
                           clock=lambda: T0)
    walk = patch["walk"]
    assert [(h.key, h.depth, h.writer, h.status, h.bad) for h in walk.hops] == [
        ("alarm:stats:L1", 0, "W0", "빈 배열 (record[0].data)", True),
        ("in:a:L1", 1, "W1", "빈 배열 (record)", True),
        ("out:L1", 1, "W0", "출력 (W0 자신의 것 — 값의 metadata.event_type)", False),
        ("events", 1, "", "정상 — 행 2 · 필드 1", False),
        ("src:L1", 2, "", "정상 — 행 2 · 필드 2 · 모든 행이 같은 값: d='-'", False)]
    # 멈춘 자리는 가장 깊은 나쁜 홉(in:a:L1 — 그 쓴 쪽 W1의 입력이 다 정상), 다음 칸은 W1의 읽는 메서드 전체(`code.read line=`, R3-4 ②)
    assert walk.stopped == "입력이 다 정상 — W1" and walk.stop_at == "t-3.e1" and walk.chain_ids() == frozenset({"t-1.e1", "t-3.e1"})
    assert walk.next_hop() == ("code.read", {"service": "collector", "path": "x.py", "line": 9}) and walk.next_evidence == "t-6.e1"
    # 읽기 6 = 자원 2 + 입력 4 — 단일값 검사는 조회(R3-4 ③)라 읽기가 아니고, 조회가 없으면(인덱스 없음) 표시만
    assert walk.reads == 6 and [t.id for t in patch["plan_tasks"]] == [f"t-{i}" for i in range(2, 8)] and all(t.walked for t in patch["plan_tasks"])
    assert {e.id for e in patch["evidence"]} == {f"t-{i}.e1" for i in range(2, 8)} and ("code.grep", "d") not in runner.ran
    assert ("redis.get", "alarm:stats:L1") not in runner.ran and ("redis.get", "x:L1") not in runner.ran     # 대상 키·쓰기 구간은 안 읽는다
    assert walk.hops[1].evidence_id == "t-3.e1" and walk.bad_ids() == frozenset({"t-1.e1", "t-3.e1"})
    assert (walk.hops[0].service, walk.hops[1].service, walk.hops[2].kind, walk.hops[3].kind) == ("batch", "collector", "rediskey", "collection")
    assert walk.hops[1].basis == "W0가 읽는 자원 (t-2.e1)" and walk.hops[0].basis == "대상 키 — 값의 metadata.event_type이 W0"
    assert walk.lines()[0] == "걷기(코드가 상류를 걸었다): 홉 5 · 읽기 6 · 0.0초 — 멈춤: 입력이 다 정상 — W1"
    assert walk.lines()[2] == "  alarm:stats:L1 | W0 [batch] | 빈 배열 (record[0].data) | t-1.e1" and walk.lines()[5] == "  events | — | 정상 — 행 2 · 필드 1 | t-5.e1"
    # 쓴 쪽을 모르면(입구가 못 골랐다) 걷지 않는다 — 빈 패치
    assert await run_walk(_state(writer=""), runner=runner, classes=frozenset(), clock=lambda: T0) == {}


async def test_나쁜_입력의_쓴_쪽을_모르면_거기서_멈추고_다음_홉은_그_키의_uses이며_못_채우는_템플릿은_scan_뒤_다섯_개까지다():
    names = [f"q:s{i}:L1" for i in range(1, 8)]
    table = {("code.resources", "W0"): _res("W0", [("in:a:{line}", "rediskey"), ("q:{site}:{line}", "rediskey")]),
             ("redis.get", "in:a:L1"): None, ("redis.scan", "q:*"): names,
             **{("redis.get", n): {"type": "string", "value": "[]"} for n in names}}
    runner = _Reads(table)
    walk = (await run_walk(_state(), runner=runner, classes=frozenset({"W0"}), clock=lambda: T0))["walk"]
    assert [(h.key, h.status, h.bad) for h in walk.hops[1:]] == [("in:a:L1", "없음", True)] + [(n, "0행", True) for n in names[:SCAN_READS]]
    assert walk.stopped == "키가 없다 — in:a:L1"                                     # 값이 없으면 볼 것도 없다(R3-5d ①-a)
    assert walk.next_hop() == ("code.uses", {"name": "in:a:{line}"}) and walk.next_evidence == "t-3.e1"
    assert ("redis.get", names[SCAN_READS]) not in runner.ran and walk.reads == 1 + 1 + 1 + 1 + SCAN_READS   # 없는 키의 쓴 쪽 찾기(`code.uses`)도 한 번(R3-5p ①-c)
    # 읽기 실패는 나쁨이 아니다 — 모르는 것이지 비어 있는 것이 아니다. 그래서 멈춤도 "입력이 다 정상"이 아니라 "다 못 봤다"(R3-5b ②, 사람 결정 10-16 —
    # 전에는 여기서 "입력이 다 정상"을 단정했다)
    failing = _Reads({("code.resources", "W0"): _res("W0", [("k", "rediskey")])})
    walk = (await run_walk(_state(), runner=failing, classes=frozenset({"W0"}), clock=lambda: T0))["walk"]
    assert walk.hops[1].status == "읽기 실패 — 대본 없음" and not walk.hops[1].bad and walk.stopped == "입력을 다 못 봤다 — W0(읽기 실패 k)"
    # 쓴 쪽의 자원 자체를 못 읽었으면 거기서 멈춘다
    walk = (await run_walk(_state(), runner=_Reads({}), classes=frozenset({"W0"}), clock=lambda: T0))["walk"]
    assert walk.stopped == "W0의 자원을 못 읽었다 — 대본 없음" and walk.next_hop() == ("code.resources", {"name": "W0"}) and len(walk.hops) == 1
    assert walk.hops[0].status == "빈 배열 (record[0].data) · W0의 자원 못 읽음 — 대본 없음"              # 그 행에 적는다(R3-4 ①)


async def test_걷기의_상한은_깊이_읽기_시간이고_상한에서_멈추면_다음_홉은_그_자리의_resources다():
    chain = {}
    for i in range(5):
        chain[("code.resources", f"W{i}")] = _res(f"W{i}", [(f"k{i + 1}", "rediskey")])
        chain[("redis.get", f"k{i + 1}")] = _value(record=[], metadata={"event_type": f"W{i + 1}"})
    walk = (await run_walk(_state(), runner=_Reads(chain), classes=frozenset(f"W{i}" for i in range(6)), clock=lambda: T0))["walk"]
    assert [h.depth for h in walk.hops] == [0, 1, 2, 3, 4] and walk.stopped == f"깊이 {MAX_DEPTH} 상한 — W4부터는 리드가"
    assert walk.next_hop() == ("code.resources", {"name": "W4"}) and walk.next_evidence == walk.hops[4].evidence_id == "t-9.e1"
    many = {("code.resources", "W0"): _res("W0", [(f"k{i}", "rediskey") for i in range(1, 21)]),
            **{("redis.get", f"k{i}"): _value(n=i) for i in range(1, 21)}}
    runner = _Reads(many)
    walk = (await run_walk(_state(), runner=runner, classes=frozenset({"W0"}), clock=lambda: T0))["walk"]
    assert walk.reads == MAX_READS and len(walk.hops) == MAX_READS and walk.stopped == f"읽기 {MAX_READS} 상한 — W0의 k{MAX_READS}부터는 리드가"
    assert walk.next_hop() == ("code.resources", {"name": "W0"}) and walk.next_evidence == "t-1.e1"

    class Clock:
        def __init__(self):
            self.n = 0

        def __call__(self):                                                                  # 부를 때마다 상한의 2/3씩 — 두 번째 확인에서 넘는다
            self.n += 1
            return T0 + timedelta(seconds=MAX_SECONDS * 2 / 3 * (self.n - 1))

    walk = (await run_walk(_state(), runner=_Reads(many), classes=frozenset({"W0"}), clock=Clock()))["walk"]
    assert walk.stopped == f"{MAX_SECONDS:.0f}초 상한 — W0의 k1부터는 리드가" and walk.reads == 1 and walk.seconds > MAX_SECONDS


class _Timed:
    """읽기마다 그 초가 흐르는 실행기 — 실접속 읽기의 시간을 흉내. `clock`이 그 시간을 돌려준다."""

    def __init__(self, inner, seconds):
        self._inner, self._seconds, self._now = inner, seconds, 0.0

    def __getattr__(self, name):
        return getattr(self._inner, name)

    async def run(self, task, *, case):
        self._now += self._seconds
        return await self._inner.run(task, case=case)

    def clock(self):
        return T0 + timedelta(seconds=self._now)


async def test_걷기는_깊이와_읽기_수로_멈추고_시간_상한은_읽기_15건_x_8초의_안전장치다():
    """실접속 판 #41 2-a: 실접속 읽기 1건 ≈ 3.5초라 30초 상한이 홉 8에서 걷기를 멈췄고, 재생 판은 같은 데이터로 홉 9까지 갔다 — 걷기 결과가 망 속도에 따라
    달라졌다. 걷기는 깊이·읽기 수(4·15)로만 멈추고, 시간 상한은 읽기 15건 × 8초의 안전장치다(R3-5z ㉜)."""
    assert (MAX_DEPTH, MAX_READS, MAX_SECONDS) == (4, 15, 120.0)
    many = {("code.resources", "W0"): _res("W0", [(f"k{i}", "rediskey") for i in range(1, 21)]),
            **{("redis.get", f"k{i}"): _value(n=i) for i in range(1, 21)}}
    fast = (await run_walk(_state(), runner=_Reads(many), classes=frozenset({"W0"}), clock=lambda: T0))["walk"]
    for seconds in (3.5, 8.0):                                                               # 측정한 읽기 시간, 안전장치의 끝
        timed = _Timed(_Reads(many), seconds)
        walk = (await run_walk(_state(), runner=timed, classes=frozenset({"W0"}), clock=timed.clock))["walk"]
        assert walk.stopped == f"읽기 {MAX_READS} 상한 — W0의 k{MAX_READS}부터는 리드가" and walk.reads == MAX_READS, seconds
        assert walk.hops == fast.hops and walk.next_hop() == fast.next_hop() and walk.stopped == fast.stopped, seconds   # 닿는 시간만 다르다
    chain = {}
    for i in range(5):
        chain[("code.resources", f"W{i}")] = _res(f"W{i}", [(f"k{i + 1}", "rediskey")])
        chain[("redis.get", f"k{i + 1}")] = _value(record=[], metadata={"event_type": f"W{i + 1}"})
    timed = _Timed(_Reads(chain), 8.0)
    walk = (await run_walk(_state(), runner=timed, classes=frozenset(f"W{i}" for i in range(6)), clock=timed.clock))["walk"]
    assert walk.stopped == f"깊이 {MAX_DEPTH} 상한 — W4부터는 리드가"
    timed = _Timed(_Reads(many), 9.0)                                                         # 안전장치를 넘으면 지금처럼 그 사실로
    walk = (await run_walk(_state(), runner=timed, classes=frozenset({"W0"}), clock=timed.clock))["walk"]
    assert walk.stopped == "120초 상한 — W0의 k14부터는 리드가" and walk.reads == 14                       # 첫 읽기가 W0의 자원이라 14번째 다음은 k14


def test_상태는_없음_0행_빈_배열만_나쁘고_정상이면_행_요약을_단다():
    assert status_of(None) == ("없음", True)
    assert status_of({"type": "string", "value": "[]"}) == ("0행", True)
    assert status_of([]) == ("0행", True)
    assert status_of({"type": "string", "value": json.dumps({"record": [], "metadata": {"x": 1}})}) == ("빈 배열 (record)", True)
    assert status_of([{"a": 1, "b": "-"}, {"a": 2, "b": "-"}]) == ("정상 — 행 2 · 필드 2 · 모든 행이 같은 값: b='-'", False)
    assert status_of({"type": "string", "value": json.dumps({"record": [{"a": 1}], "meta": []})}) == ("정상 — record: 행 1 · 필드 1", False)
    assert status_of(["a", "b"]) == ("정상 — 2건", False) and status_of({"type": "string", "value": "7"}) == ("정상", False)


async def test_같은_클래스_이름이_두_레포면_그_키를_선언한_서비스로_가르고_못_가르면_둘_다_걷는다():
    """측정 #9 P1 4: 같은 클래스 이름이 수집기·처리기 두 레포에 있고 `파일:qualname`도 같다. 사람 결정: 대상 키를 config로 선언한 서비스(흐름
    그래프 `declares`)로 가른다 — 후보끼리 가를 때만, 표에 근거. 둘 다 선언이거나 선언이 없으면 둘 다 걷는다(판정의 component 후보도 둘 다).
    깊은 홉은 **그 입력 키의 선언 이름**으로 가른다. 한 곳뿐이면 가를 것이 없고 `service` 인자도 안 단다(리드의 중복이 같은 질의여야 잡힌다)."""
    table = {("code.resources", "W0"): _res("W0", [("in:a:{line}", "rediskey")]),
             ("redis.get", "in:a:L1"): _value(record=[], metadata={"event_type": "W1"}),
             ("code.resources", "W1"): _res("W1", [("src:{line}", "rediskey")]),
             ("redis.get", "src:L1"): _value(n=1)}
    runner = _Reads(table)
    walk = (await run_walk(_state(), runner=runner, classes=frozenset({"W0", "W1"}), class_services={"W0": ("a", "b"), "W1": ("a", "b")},
                           declared_by={"alarm:stats:{line}": ("a",), "in:a:{line}": ("b",)}, clock=lambda: T0))["walk"]
    assert [p for a, p in runner.params if a == "code.resources"] == [{"name": "W0", "service": "a"}, {"name": "W1", "service": "b"}]
    assert (walk.hops[0].service, walk.hops[1].service) == ("a", "b") and walk.hops[1].basis == "W0[a]가 읽는 자원 (t-2.e1)"
    assert walk.notes == ["W0는 레포 2곳(a, b)에 있다 — alarm:stats:{line}을 선언한 a로 골랐다", "W1는 레포 2곳(a, b)에 있다 — in:a:{line}을 선언한 b로 골랐다"]
    assert "  주: W0는 레포 2곳(a, b)에 있다 — alarm:stats:{line}을 선언한 a로 골랐다" in walk.lines()
    assert (walk.hops[0].candidates, walk.hops[1].candidates) == (["a"], ["b"])                 # 판정의 component 후보 — 가른 쪽
    both = _Reads(table)
    walk = (await run_walk(_state(), runner=both, classes=frozenset({"W0", "W1"}), class_services={"W0": ("a", "b")},
                           declared_by={"alarm:stats:{line}": ("a", "b")}, clock=lambda: T0))["walk"]
    assert [p for a, p in both.params if a == "code.resources"][:2] == [{"name": "W0", "service": "a"}, {"name": "W0", "service": "b"}]
    assert walk.hops[0].service == "a, b" and walk.notes[0].endswith("(둘 다 선언): 둘 다 걷는다") and walk.hops[0].candidates == ["a", "b"]
    assert [h.key for h in walk.hops] == ["alarm:stats:L1", "in:a:L1", "src:L1"]            # 둘째 가지의 같은 입력은 다시 안 읽는다
    walk = (await run_walk(_state(), runner=_Reads(table), classes=frozenset({"W0", "W1"}), class_services={"W0": ("a", "b")},
                           clock=lambda: T0))["walk"]
    assert walk.notes[0].endswith("(선언 없음): 둘 다 걷는다")
    one = _Reads(table)
    walk = (await run_walk(_state(), runner=one, classes=frozenset({"W0", "W1"}), class_services={"W0": ("a",), "W1": ("b",)}, clock=lambda: T0))["walk"]
    assert walk.notes == [] and [p for a, p in one.params if a == "code.resources"] == [{"name": "W0"}, {"name": "W1"}]
    assert (walk.hops[0].service, walk.hops[1].service, walk.hops[1].basis) == ("a", "b", "W0가 읽는 자원 (t-2.e1)")


# ── R3-4 ① — 레포 단위 가르기·가지 격리 ──

async def test_한_레포를_여러_서비스가_공유하면_레포_단위로_가르고_표에_공유로_적으며_그_레포를_resources에_넘긴다():
    """측정 #10 P0 2: 처리기 레포는 서비스 5개가 `path` 없이 한 레포·한 config를 공유한다 — 서비스로는 못 가르고 원천 키 셋이 수집기로 붙었다.
    사람 결정: 레포 단위로 가르고 표에 `<레포>(서비스 N개 공유)`, component 후보는 그 레포의 서비스 전부, 가른 레포를 `code.resources repo=`로
    넘긴다(공용 키 멈춤의 직접 원인). 한 레포뿐이면(공유라도) 인자 없이 — 리드의 중복이 같은 질의여야 잡힌다."""
    table = {("code.resources", "W0"): _res("W0", [("in:a:{line}", "rediskey")]),
             ("redis.get", "in:a:L1"): _value(record=[], metadata={"event_type": "W1"}),
             ("code.resources", "W1"): _res("W1", [("src:{line}", "rediskey")]),
             ("redis.get", "src:L1"): _value(n=1)}
    runner = _Reads(table)
    repos = {"col": "dt-col", "p1": "dt-proc", "p2": "dt-proc", "p3": "dt-proc"}
    walk = (await run_walk(_state(), runner=runner, classes=frozenset({"W0", "W1"}),
                           class_services={"W0": ("col", "p1", "p2", "p3"), "W1": ("p1", "p2", "p3")}, service_repos=repos,
                           declared_by={"alarm:stats:{line}": ("p1", "p2", "p3")}, clock=lambda: T0))["walk"]
    assert [p for a, p in runner.params if a == "code.resources"] == [{"name": "W0", "repo": "dt-proc"}, {"name": "W1"}]
    assert (walk.hops[0].service, walk.hops[0].candidates) == ("dt-proc(서비스 3개 공유)", ["p1", "p2", "p3"])
    assert (walk.hops[1].service, walk.hops[1].candidates) == ("dt-proc(서비스 3개 공유)", ["p1", "p2", "p3"])
    assert walk.hops[1].basis == "W0[dt-proc(서비스 3개 공유)]가 읽는 자원 (t-2.e1)"
    assert walk.notes == ["W0는 레포 2곳(col, dt-proc(서비스 3개 공유))에 있다 — alarm:stats:{line}을 선언한 dt-proc(서비스 3개 공유)로 골랐다"]
    assert walk.stopped == "입력이 다 정상 — W1"
    # 선언이 양쪽이면 레포 둘 다 걷는다 — 한 서비스 레포는 service=, 공유 레포는 repo=. 후보는 전부.
    both = _Reads(table)
    walk = (await run_walk(_state(), runner=both, classes=frozenset({"W0", "W1"}), class_services={"W0": ("col", "p1", "p2")},
                           service_repos=repos, declared_by={"alarm:stats:{line}": ("col", "p1")}, clock=lambda: T0))["walk"]
    assert [p for a, p in both.params if a == "code.resources"][:2] == [{"name": "W0", "service": "col"}, {"name": "W0", "repo": "dt-proc"}]
    assert (walk.hops[0].service, walk.hops[0].candidates) == ("col, dt-proc(서비스 2개 공유)", ["col", "p1", "p2"])
    assert walk.notes[0] == "W0는 레포 2곳(col, dt-proc(서비스 2개 공유))에 있다 — alarm:stats:{line}을 선언한 쪽으로 못 가른다(둘 다 선언): 둘 다 걷는다"


async def test_한_가지의_resources_실패는_그_행에만_적고_다른_가지는_계속_걷는다():
    """측정 #10 P0 2: 공용 키 하나의 쓴 쪽 `code.resources`가 실패하자 걷기 전체가 멈췄다. 실패는 그 입력 행에 `자원 못 읽음`으로 남기고 다른
    가지는 끝까지 걷는다. 멈춘 이유는 (모르는 쓴 쪽이 없으면) 그 실패고 다음 홉은 없다 — 증거는 그 행의 것."""
    table = {("code.resources", "W0"): _res("W0", [("in:a:{line}", "rediskey"), ("in:b:{line}", "rediskey")]),
             ("redis.get", "in:a:L1"): _value(record=[], metadata={"event_type": "W1"}),
             ("redis.get", "in:b:L1"): _value(record=[], metadata={"event_type": "W2"}),
             ("code.resources", "W2"): _res("W2", [("src:{line}", "rediskey")]),
             ("redis.get", "src:L1"): _value(n=1)}
    runner = _Reads(table)
    walk = (await run_walk(_state(), runner=runner, classes=frozenset({"W0", "W1", "W2"}), class_services={"W1": ("a",)}, clock=lambda: T0))["walk"]
    assert [h.key for h in walk.hops] == ["alarm:stats:L1", "in:a:L1", "in:b:L1", "src:L1"]
    assert walk.hops[1].status == "빈 배열 (record) · W1의 자원 못 읽음 — 대본 없음" and walk.hops[1].bad
    assert walk.hops[3].status.startswith("정상") and ("code.resources", "W2") in runner.ran
    assert walk.stopped == "W1의 자원을 못 읽었다 — 대본 없음" and walk.next_hop() == ("code.resources", {"name": "W1"}) and walk.next_evidence == "t-3.e1"


async def test_멈춘_자리는_가장_깊은_나쁜_홉이고_다음_칸은_늘_있으며_입력이_없으면_입력을_모른다고_적는다():
    """측정 #10 P0 3·4: 멈춘 이유가 "마지막 실패"였고 다음 홉이 없으면 frame 예시가 네 칸으로 돌아갔다. 사람 결정: 멈춘 자리 = 가장 깊은 나쁜 홉,
    다음 칸은 늘(리터럴 함수 → `code.uses` → `code.resources` → `_run` 전체), 입력 정상과 입력 모름(인덱스 자원 0 — 메시지 입력일 수 있다)을
    가른다. pinned 본문은 그 홉까지의 사슬만 — 다른 가지의 나쁜 홉은 접힌다."""
    table = {("code.resources", "W0"): _res("W0", [("in:a:{line}", "rediskey"), ("in:b:{line}", "rediskey")]),
             ("redis.get", "in:a:L1"): _value(record=[], metadata={"event_type": "W1"}),
             ("redis.get", "in:b:L1"): _value(record=[]),                                   # 쓴 쪽 모름, 깊이 1 — 먼저 생겼지만 얕다
             ("code.resources", "W1"): _res("W1", [("src:a:{line}", "rediskey")]),
             ("redis.get", "src:a:L1"): _value(record=[])}                                   # 쓴 쪽 모름, 깊이 2 — 멈춘 자리
    walk = (await run_walk(_state(), runner=_Reads(table), classes=frozenset({"W0", "W1"}), class_services={"W1": ("a",)}, clock=lambda: T0))["walk"]
    assert walk.stopped == "쓴 쪽을 모른다 — src:a:L1(값에 인덱스의 클래스 이름이 없다)" and walk.stop_at == "t-6.e1"
    assert walk.next_hop() == ("code.uses", {"name": "src:a:{line}"}) and walk.next_evidence == "t-6.e1"
    assert walk.chain_ids() == frozenset({"t-1.e1", "t-3.e1", "t-6.e1"}) and walk.bad_ids() == frozenset({"t-1.e1", "t-3.e1", "t-4.e1", "t-6.e1"})
    assert [h.parent for h in walk.hops] == ["", "t-1.e1", "t-1.e1", "t-3.e1"]
    # 입력이 0이면 "입력을 모른다" — 다음 칸은 그 클래스 본문(`code.read line=`이 머리 줄을 품은 심볼 전체를 준다)
    none = _Reads({("code.resources", "W0"): "W0 (x.py:L1) [dt-core · a]\n  읽거나 쓰는 자원이 인덱스에 없다 — 메서드 2개"})
    walk = (await run_walk(_state(), runner=none, classes=frozenset({"W0"}), class_services={"W0": ("a",)}, clock=lambda: T0))["walk"]
    assert walk.stopped == "입력을 모른다 — W0(인덱스 자원 0 — 메시지 입력일 수 있다 · 포인터 없음)" and walk.stop_at == "t-1.e1"
    assert walk.rungs == [Rung(action="code.read", params={"service": "a", "path": "x.py", "line": 1}, evidence="t-2.e1")]
    # 읽는 쪽 서비스를 모르면 code.read를 못 만든다 — 칸 없음
    walk = (await run_walk(_state(), runner=none, classes=frozenset({"W0"}), clock=lambda: T0))["walk"]
    assert walk.rungs == [] and walk.next_hop() is None and walk.next_evidence == ""


# ── R3-5 ① — 단일값 통과 뒤 두 레포 가르기(측정 #11 P0 1), 던진 걷기도 보인다(P0 2) ──

async def test_단일값_통과_뒤_두_레포_가르기가_같은_걷기에서_이어진다():
    """측정 #11 P0 1: 단일값 분기의 문자열 변수가 중첩 함수 이름을 덮어 그 뒤 `branches()`가 TypeError를 냈다 — 걷기 노드가 삼켜 케이스 블록에 아무것도
    안 떴고 리드가 혼자 걸었다(c-1이 #9 수준으로 되돌아간 원인). 통과한 입력 뒤에 두 레포인 쓴 쪽이 와도 가른다. 보드(palette-empty)는 가르기가 통과보다
    먼저라 못 잡았다 — 순서가 테스트에 있어야 한다."""
    rows = [{"code": f"A{i}", "lvl": "x"} for i in range(3)]
    table = {("code.resources", "W0"): _res("W0", [("in:a:{line}", "rediskey"), ("in:b:{line}", "rediskey")]),
             ("redis.get", "in:a:L1"): {"type": "string", "value": json.dumps({"record": rows})},        # 단일값 lvl='x' — 통과
             ("redis.get", "in:b:L1"): _value(record=[], metadata={"event_type": "W1"}),                  # 나쁨 — 쓴 쪽 W1은 레포 둘
             ("code.resources", "W1"): _res("W1", [("src:{line}", "rediskey")]),
             ("redis.get", "src:L1"): _value(n=1)}
    runner = _Reads(table)
    walk = (await run_walk(_state(), runner=runner, classes=frozenset({"W0", "W1"}), class_services={"W0": ("a",), "W1": ("a", "b")},
                           declared_by={"in:b:{line}": ("b",)}, lookup=_Lookup({}), clock=lambda: T0))["walk"]
    assert walk.hops[1].status.endswith("· 단일값 lvl='x' — 거르는 줄 없음(1/1 대조, 1파일)")
    assert walk.notes == ["W1는 레포 2곳(a, b)에 있다 — in:b:{line}을 선언한 b로 골랐다"]
    assert ("code.resources", {"name": "W1", "service": "b"}) in runner.params and walk.stopped == "입력이 다 정상 — W1"
    # 거르는 줄을 잡은 뒤(다른 문자열 분기)에도 같다
    hit = _Lookup({("W0", (("lvl", "x"),)): FilterScan(hits=[HIT], checked=["lvl"], files=["w0.py"])})
    walk = (await run_walk(_state(), runner=_Reads(table), classes=frozenset({"W0", "W1"}), class_services={"W0": ("a",), "W1": ("a", "b")},
                           declared_by={"in:b:{line}": ("b",)}, lookup=hit, clock=lambda: T0))["walk"]
    assert walk.hops[1].bad and walk.notes == ["W1는 레포 2곳(a, b)에 있다 — in:b:{line}을 선언한 b로 골랐다"]
    # 던진 걷기(홉 0)도 멈춤 사유 한 줄은 보인다 — 아무것도 없으면 걷기가 있었는지조차 모른다
    assert Walk(stopped="걷기 노드가 던졌다 — TypeError: 'str' object is not callable").lines() == [
        "걷기(코드가 상류를 걸었다): 홉 0 · 읽기 0 · 0.0초 — 멈춤: 걷기 노드가 던졌다 — TypeError: 'str' object is not callable"]
    assert Walk().lines() == []                                                                 # 걷기 자체가 없으면 전처럼 빈 목록


async def test_판정용_lines는_실제_걷기가_쓴_병합_주_두_꼴만_빼고_레포를_가른_주와_홉_표는_그대로_둔다():
    """R3-5l ①(사람 결정 10-25: 병합 주는 판정 프롬프트에서만 뺀다 — 걷기 표·`case walk`·조사 프롬프트에는 남긴다). 빠지는 줄은 **실제 걷기가** 쓴 두 꼴
    (inner 아닌 겹침 0, 겹침을 못 센 병합식)이고 표식은 `JOIN_NOTE_MARKS` 하나다 — 걷기 문구가 표식 밖으로 바뀌면 이 시험이 깨진다."""
    from src.domain.case import JOIN_NOTE_MARKS, MergeHit

    table = {("code.resources", "W0"): _res("W0", [("in:a:{line}", "rediskey"), ("ref:{line}", "rediskey")]),
             ("redis.get", "in:a:L1"): _value(rows=[{"ws": "", "n": 1}]),
             ("redis.get", "ref:L1"): _value(codes=[{"ws": "A"}, {"code": "B", "zz": None}])}
    merges = [MergeHit(path="w0.py", line=5, text="", left=["ws"], right=["ws"], how="left", left_from=["rediskey:in:a:{line}"], right_from=["rediskey:ref:{line}"]),
              MergeHit(path="w0.py", line=9, text="", left=["code"], right=["zz"], left_from=["rediskey:ref:{line}"], right_from=["rediskey:ref:{line}"])]
    lookup = _Lookup({("W0", ()): FilterScan(files=["w0.py"], merges=merges)})
    walk = (await run_walk(_state(), runner=_Reads(table), classes=frozenset({"W0"}), lookup=lookup, clock=lambda: T0))["walk"]
    assert len(walk.notes) == 2 and [any(m in n for m in JOIN_NOTE_MARKS) for n in walk.notes] == [True, True], walk.notes
    assert "left 병합이라 행은 남는다" in walk.notes[0] and "한 입력 ref:L1에만 있다" in walk.notes[1]
    repo_note = "W0는 레포 2곳(a, b)에 있다 — in:a:{line}을 선언한 a로 골랐다"
    both = walk.model_copy(update={"notes": [*walk.notes, repo_note]})
    full, verdict = both.lines(), both.lines(join_notes=False)
    assert full[-3:] == [f"  주: {n}" for n in both.notes]                                      # 기본은 전처럼 전부
    assert verdict == [line for line in full if not any(m in line for m in JOIN_NOTE_MARKS)]      # 판정용은 병합 주만 없다
    assert verdict[-1] == f"  주: {repo_note}" and verdict[1] == "  키 | 쓴 쪽 | 상태 | 증거" and len(verdict) == len(full) - 2
    thrown = both.model_copy(update={"hops": []})
    assert thrown.lines(join_notes=False) == thrown.lines() == thrown.lines()[:1]                   # 던진 걷기는 머리줄뿐(전처럼)
    # 판정용은 머리줄 아래에 뜻 한 줄(R3-5p ②, 평가자 분석 10-28: `정상`의 뜻이 표에 없어 리드가 `'-'`를 쓴 마지막 쪽을 탓했다) — 표식 하나, 다른 곳은 없다
    from src.domain.case import WALK_LEGEND
    told = both.lines(join_notes=False, legend=True)
    assert told[0] == full[0] and told[1] == WALK_LEGEND and told[2:] == verdict[1:] and WALK_LEGEND.startswith("  뜻: ")
    assert "거르는 비교식을 못 찾았다" in WALK_LEGEND and "'입력이 다 정상'" in WALK_LEGEND and WALK_LEGEND not in full
    assert thrown.lines(join_notes=False, legend=True) == thrown.lines()[:1]                        # 표가 없으면 뜻 줄도 없다


# ── R3-3 ③ → R3-4 ③ — 단일값 필드의 나쁨은 코드 줄이 정한다(어댑터 안의 조회) ──

HIT = FilterHit(path="proc/job.py", line=50, text='rows = [r for r in rows if r["wg"] != "-"]', repo="r", field="wg", value="-", op="!=")


async def test_단일값_필드는_읽는_쪽_코드_줄에_필드와_값이_한_비교식_양쪽에_있을_때만_나쁘고_그_값이_이어지는_동안_위로_간다():
    """측정 #9 c-2: 입력 키 554행의 두 필드가 전부 `'-'`였고, 읽는 쪽 코드에 `["<필드>"] != "-"` 줄이 있었다 — 코드가 그 값을 걸러 아무것도 안
    남는다. 측정 #10 P0 1: 레포 전체 grep은 사이트 상수 config 줄과 다른 처리기의 dict 줄을 가짜로 잡고 진짜 줄은 놓쳤다 — 조회는 어댑터 안에서
    (범위 = 읽는 클래스의 파일 + 이은 컴포넌트 파일, 짝 = 한 비교식의 양쪽), runner를 안 거쳐 읽기 상한·증거 밖(P0 4). 잡히면 입력에 같은 필드=
    같은 값이 있는 동안 위로(조회 없이), 통과한 필드는 전부 표에 적는다."""
    rows = [{"code": f"A{i}", "wg": "-", "lvl": "x"} for i in range(3)]
    table = {("code.resources", "W0"): _res("W0", [("in:{line}", "rediskey")]),
             ("redis.get", "in:L1"): {"type": "string", "value": json.dumps({"record": rows, "metadata": {"event_type": "W1"}})},
             ("code.resources", "W1"): _res("W1", [("src:{line}", "rediskey")]),
             ("redis.get", "src:L1"): {"type": "string", "value": json.dumps([{"id": i, "wg": "-"} for i in range(4)])}}
    both = (("lvl", "x"), ("wg", "-"))
    runner, lookup = _Reads(table), _Lookup({("W0", both): FilterScan(hits=[HIT], checked=["wg", "lvl"], files=["w0.py", "proc/job.py"], linked=["flt"])})
    walk = (await run_walk(_state(), runner=runner, classes=frozenset({"W0", "W1"}), class_services={"W0": ("a",)}, lookup=lookup, clock=lambda: T0))["walk"]
    # 문구는 사실만(사람 결정 10-15): 행 수·그 값인 필드·그 값이 든 비교식의 자리와 원문. "코드가 거른다"처럼 원인을 말하지 않는다.
    assert walk.hops[1].status == "나쁨 — 3행 전부 wg='-' · 이 필드 값이 든 비교식 proc/job.py:L50 'rows = [r for r in rows if r[\"wg\"] != \"-\"]'"
    assert walk.hops[1].bad and walk.hops[1].writer == "W1"
    # 단일값 전부를 한 번에 대조한다(상한 없음) — 조회는 클래스마다 링크 한 번 + 입력마다 한 번이고 읽기가 아니다
    # 이어 온 단일값이 있는 클래스(W1)의 링크 조회는 그 필드를 싣는다 — 어댑터가 그 필드 이름이 든 컴포넌트를 뒤 칸 앞에 둔다(R3-5 ④)
    assert lookup.calls == [("W0", {}, {}), ("W0", {"wg": "-", "lvl": "x"}, {}), ("W1", {"wg": "-"}, {})] and walk.reads == 4
    assert walk.hops[2].status == "나쁨 — 같은 단일값 wg='-' (아래 홉과 같다)" and walk.hops[2].bad                       # 조회 없이 이어진다
    # 멈춘 이유는 "쓴 쪽을 모른다"지만 리터럴 줄이 있으면 리드가 볼 곳은 그 줄의 함수다(사람 결정) — 입력은 그 입력 키의 읽기
    assert walk.stopped == "쓴 쪽을 모른다 — src:L1(값에 인덱스의 클래스 이름이 없다) (단일값이 든 비교식 proc/job.py:L50)"
    assert walk.next_hop() == ("code.read", {"service": "a", "path": "proc/job.py", "line": 50}) and walk.next_evidence == "t-3.e1"
    # 거르는 줄이 없으면 표시만 — 정상이고, 통과한 필드와 본 범위를 적는다
    rows2 = [{"code": f"A{i}", "lvl": "x"} for i in range(3)]
    plain = _Reads({**table, ("redis.get", "in:L1"): {"type": "string", "value": json.dumps({"record": rows2})}})
    walk = (await run_walk(_state(), runner=plain, classes=frozenset({"W0"}), class_services={"W0": ("a",)}, lookup=lookup, clock=lambda: T0))["walk"]
    assert walk.hops[1].status == "정상 — record: 행 3 · 필드 2 · 모든 행이 같은 값: lvl='x' · 단일값 lvl='x' — 거르는 줄 없음(1/1 대조, 1파일)" and not walk.hops[1].bad
    assert ("W0", {"lvl": "x"}, {}) in lookup.calls and walk.stopped == "입력이 다 정상 — W0"
    assert walk.next_hop() == ("code.read", {"service": "a", "path": "x.py", "line": 9})             # 입력이 다 정상 → 읽는 메서드 전체(R3-4 ②)
    # 가지의 인자(service·repo)가 조회에 그대로 간다 — 같은 이름이 두 레포면 그 레포의 파일이어야 한다
    two = _Lookup({})
    await run_walk(_state(), runner=_Reads(table), classes=frozenset({"W0", "W1"}), class_services={"W0": ("a", "b")}, declared_by={"alarm:stats:{line}": ("b",)},
                   lookup=two, clock=lambda: T0)
    assert two.calls[0] == ("W0", {}, {"service": "b"}) and two.calls[1] == ("W0", {"wg": "-", "lvl": "x"}, {"service": "b"})


async def test_이은_컴포넌트_클래스_본문은_멈춘_자리의_뒤_칸이_되고_못_이음은_일부만_검사로_정상이라_하지_않는다():
    """사람 결정(10-14·10-15): 입력이 정상에서 멈추면 읽는 메서드 전체 + `get("X")`↔`register(component="X")(<클래스>)`로 이은 **클래스 본문**이 다음
    칸들이다(등록 줄이 아니라 — 결정적인 줄은 컴포넌트에 있다). 링크는 단일값과 무관하게 클래스 파일에서 뽑는다(자원 0인 클래스도). 못 이은 컴포넌트가
    하나라도 있으면 `N=M`이라도 "일부만 검사"이고 행은 정상이 아니라 미확인, 멈춤은 `입력을 다 못 봤다`. 조회 실패는 `일부만 검사(0/M)`."""
    rows = [{"code": f"A{i}", "lvl": "x", "n": 1} for i in range(3)]
    table = {("code.resources", "W0"): _res("W0", [("in:{line}", "rediskey")]),
             ("redis.get", "in:L1"): {"type": "string", "value": json.dumps({"record": rows})}}
    at = FilterHit(path="comp/filters.py", line=7, text="class StateFilter", repo="r")
    base, lvl = ("W0", ()), ("W0", (("lvl", "x"),))
    linked = _Lookup({base: FilterScan(files=["w0.py", "comp/filters.py"], linked=["state_filter"], linked_at=[at]),
                      lvl: FilterScan(files=["w0.py", "comp/filters.py"], linked=["state_filter"], linked_at=[at], checked=["lvl"])})
    walk = (await run_walk(_state(), runner=_Reads(table), classes=frozenset({"W0"}), class_services={"W0": ("a",)}, lookup=linked, clock=lambda: T0))["walk"]
    # 문자열 아닌 단일값(n=1)은 대조 밖 — 따로 센다
    assert walk.hops[1].status.endswith("· 단일값 lvl='x' — 거르는 줄 없음(1/1 대조, 2파일, 이은 컴포넌트 state_filter) · 대조 안 함 1개(문자열 아님)")
    assert walk.stopped == "입력이 다 정상 — W0"
    assert walk.rungs == [Rung(action="code.read", params={"service": "a", "path": "x.py", "line": 9}, evidence="t-2.e1"),
                          Rung(action="code.read", params={"service": "a", "path": "comp/filters.py", "line": 7}, evidence="t-2.e1")]
    varied = _Lookup({lvl: FilterScan(files=["w0.py"], unlinked=["변수 name"], checked=["lvl"])})
    walk = (await run_walk(_state(), runner=_Reads(table), classes=frozenset({"W0"}), class_services={"W0": ("a",)}, lookup=varied, clock=lambda: T0))["walk"]
    assert walk.hops[1].status.startswith("미확인 — record: 행 3") and "— 일부만 검사(1/1, 못 이음: 변수 name)" in walk.hops[1].status and not walk.hops[1].bad
    assert walk.stopped == "입력을 다 못 봤다 — W0(일부만 검사)" and len(walk.rungs) == 1
    broken = _Lookup({lvl: FilterScan(problem="dt-core의 스냅샷을 못 받았다")})
    walk = (await run_walk(_state(), runner=_Reads(table), classes=frozenset({"W0"}), class_services={"W0": ("a",)}, lookup=broken, clock=lambda: T0))["walk"]
    assert "· 단일값 lvl='x' — 일부만 검사(0/1): dt-core의 스냅샷을 못 받았다" in walk.hops[1].status and walk.hops[1].status.startswith("미확인")
    assert walk.stopped == "입력을 다 못 봤다 — W0(일부만 검사)"
    # 조회가 없으면(인덱스 없음) 검사도 없다 — 행 요약의 단일값 표시만
    walk = (await run_walk(_state(), runner=_Reads(table), classes=frozenset({"W0"}), class_services={"W0": ("a",)}, clock=lambda: T0))["walk"]
    assert walk.hops[1].status == "정상 — record: 행 3 · 필드 3 · 모든 행이 같은 값: lvl='x', n=1"


async def test_리터럴_줄을_잡고도_위가_다_정상이면_다음_홉은_그_코드_줄_둘레다():
    """걷기가 멈췄는데 아래에 단일값이 든 비교식이 있었으면, 리드가 볼 곳은 그 줄을 품은 **함수**다(사람 결정 — ④-a: `code.read line=`이
    인덱스의 심볼 줄 범위로 함수 전체를 준다)."""
    rows = [{"code": f"A{i}", "wg": "-"} for i in range(3)]
    table = {("code.resources", "W0"): _res("W0", [("in:{line}", "rediskey")]),
             ("redis.get", "in:L1"): {"type": "string", "value": json.dumps({"record": rows, "metadata": {"event_type": "W1"}})},
             ("code.resources", "W1"): _res("W1", [("src:{line}", "rediskey")]),
             ("redis.get", "src:L1"): {"type": "string", "value": json.dumps([{"id": i, "v": i} for i in range(4)])}}
    lookup = _Lookup({("W0", (("wg", "-"),)): FilterScan(hits=[HIT], checked=["wg"], files=["proc/job.py"])})
    walk = (await run_walk(_state(), runner=_Reads(table), classes=frozenset({"W0", "W1"}), class_services={"W0": ("a",), "W1": ("a",)},
                           lookup=lookup, clock=lambda: T0))["walk"]
    assert walk.stopped == "입력이 다 정상 — W1 (단일값이 든 비교식 proc/job.py:L50)"
    assert walk.next_hop() == ("code.read", {"service": "a", "path": "proc/job.py", "line": 50}) and walk.next_evidence == "t-3.e1"
    # 리터럴 줄의 함수가 첫 칸, 멈춘 자리(W1 — 입력이 다 정상)의 읽는 메서드 전체가 둘째 칸(R3-4 ②)
    assert walk.rungs[1] == Rung(action="code.read", params={"service": "a", "path": "x.py", "line": 9}, evidence="t-4.e1") and len(walk.rungs) == 2
    # 케이스 블록의 다음 홉 줄은 인자가 `name`이 아니어도 그려야 한다 — 측정판에서 frame 노드가 KeyError로 죽었다(규율 1)
    from src.application.intake_map import hop_line
    line = hop_line(_state().target, code_index=True, walk=walk)
    assert line.startswith("다음 홉: code.read line=50 path='proc/job.py' service='a' — 걷기가 멈춘 자리(입력이 다 정상 — W1")
    # 읽는 쪽 서비스를 모르면 조회는 인자 없이 가고 `code.read`는 서비스가 필요해 칸이 없다
    free = _Lookup(lookup.table)
    walk = (await run_walk(_state(), runner=_Reads(table), classes=frozenset({"W0", "W1"}), lookup=free, clock=lambda: T0))["walk"]
    assert free.calls[1] == ("W0", {"wg": "-"}, {}) and walk.next_hop() is None and "proc/job.py:L50" in walk.stopped
    # 서비스를 모르고 쓴 쪽도 모르면 `code.uses`가 남는다
    unknown = _Reads({**table, ("redis.get", "src:L1"): {"type": "string", "value": "[]"}})
    walk = (await run_walk(_state(), runner=unknown, classes=frozenset({"W0", "W1"}), lookup=free, clock=lambda: T0))["walk"]
    assert walk.next_hop() == ("code.uses", {"name": "src:{line}"}) and walk.stopped.startswith("0행 — src:L1(값이 비어")


async def test_한_줄에_짝이_둘이면_한_줄로_센다():
    """측정판 c-2형(R3-5 ④): `r.get("state") != "-" and r.get("wg") != "-"` 한 줄에 짝이 둘이다 — 짝 수로 세면 "외 1줄"이 없는 줄을 말한다."""
    rows = [{"code": f"A{i}", "wg": "-", "st": "-"} for i in range(3)]
    table = {("code.resources", "W0"): _res("W0", [("in:{line}", "rediskey")]), ("redis.get", "in:L1"): _value(record=rows)}
    one = 'r for r in rows if r["st"] != "-" and r["wg"] != "-"'
    pair = [FilterHit(path="p.py", line=5, text=one, repo="r", field=f, value="-", op="!=") for f in ("st", "wg")]
    other = FilterHit(path="q.py", line=9, text='x["wg"] != "-"', repo="r", field="wg", value="-", op="!=")
    for hits, tail in ((pair, f"p.py:L5 '{one}'"), (pair + [other], f"p.py:L5 '{one}' 외 1줄")):
        lookup = _Lookup({("W0", (("st", "-"), ("wg", "-"))): FilterScan(hits=hits, checked=["wg", "st"], files=["p.py", "q.py"])})
        walk = (await run_walk(_state(), runner=_Reads(table), classes=frozenset({"W0"}), class_services={"W0": ("a",)}, lookup=lookup,
                               clock=lambda: T0))["walk"]
        assert walk.hops[1].status == f"나쁨 — 3행 전부 st='-' wg='-' · 이 필드 값이 든 비교식 {tail}"


# ── R3-5b ② — "비었다"는 한 판정, `입력이 다 정상`은 전부 읽고 전부 정상일 때만 ──

def test_빈_목록과_빈_객체는_한_판정이고_행이_든_목록이_하나라도_있으면_정상이다():
    """측정 #12: `<입력 키>`의 `record {}`를 정상이라 했다 — 걷기의 상태(`status_of`)와 대상 키 홉의 빈 자리(`_empty_lists`)가 따로 놀아 빈 객체를
    놓쳤다. 판정은 `empties` 하나(사람 결정 10-16): 객체 바로 아래에 행이 든 목록이 하나라도 있으면 정상, 없을 때만 빈 목록·빈 객체를 적는다."""
    from src.application.intake_map import empties, empty_text

    assert status_of(_value(metadata={"event_type": "X"}, record={})) == ("빈 객체 (record)", True)
    assert status_of({"type": "string", "value": "{}"}) == ("빈 객체", True)
    assert status_of(_value(a=[], b={})) == ("빈 배열 (a) · 빈 객체 (b)", True)
    assert status_of(_value(meta={}, rows=[{"x": 1}, {"x": 2}])) == ("정상 — rows: 행 2 · 필드 1", False)   # 행이 든 목록이 있으면 정상
    assert empties({"summary_info": {"g": "L1"}, "data": []}, "record[0]") == (["record[0].data"], [])
    assert empties({"data": {}, "rows": [{"x": 1}]}) == ([], []) and empties([]) == ([], [])
    assert empty_text([], []) == "" and empty_text(["a"], ["b", "c"]) == "빈 배열 (a) · 빈 객체 (b, c)"


async def test_대상_키_홉의_빈_객체도_같은_판정으로_나쁘다():
    state = _state(empty=())
    state = state.model_copy(update={"target": state.target.model_copy(update={"empty_objects": ["record[0].data"]})})
    walk = (await run_walk(state, runner=_Reads({("code.resources", "W0"): _res("W0", [])}), classes=frozenset({"W0"}), clock=lambda: T0))["walk"]
    assert walk.hops[0].status == "빈 객체 (record[0].data)" and walk.hops[0].bad


async def test_입력이_다_정상은_나열된_입력을_전부_읽고_전부_정상일_때만이고_읽은_입력이_없으면_모른다():
    """측정 #12(사람 결정 10-16): `<클래스>`는 인덱스 자원이 자기 출력뿐인데 "입력이 다 정상"이었다 — 입력 수를 자원 줄 수로 셌다. 읽기가 실패한
    입력도 나쁨이 아니라서 거기에 섞였다. 키 없음(None)은 읽기 실패가 아니다 — 사실 `없음`(나쁨)이고 둘을 섞지 않는다."""
    # 대상 키의 쓴 쪽이 읽는 자원이 대상 키(자기 출력)뿐 — 대상 홉은 정상이어도 "모른다", 다음 칸은 클래스 본문
    own = {("code.resources", "W0"): _res("W0", [("alarm:stats:{line}", "rediskey")])}
    walk = (await run_walk(_state(empty=()), runner=_Reads(own), classes=frozenset({"W0"}), class_services={"W0": ("a",)}, clock=lambda: T0))["walk"]
    assert walk.stopped == "입력을 모른다 — W0(인덱스 자원이 자기 출력뿐 · 포인터 없음)" and walk.rungs[0].params == {"service": "a", "path": "x.py", "line": 1}
    # 읽기 실패 — 그 행은 나쁨이 아니지만 멈춤은 "다 못 봤다"
    failed = {("code.resources", "W0"): _res("W0", [("in:{line}", "rediskey"), ("ok:{line}", "rediskey")]),
              ("redis.get", "ok:L1"): _value(rows=[{"a": 1}, {"a": 2}])}
    walk = (await run_walk(_state(empty=()), runner=_Reads(failed), classes=frozenset({"W0"}), class_services={"W0": ("a",)}, clock=lambda: T0))["walk"]
    assert walk.hops[1].status.startswith("읽기 실패") and not walk.hops[1].bad
    assert walk.stopped == "입력을 다 못 봤다 — W0(읽기 실패 in:L1)" and walk.rungs[0].params["line"] == 9           # 읽은 입력이 있다 → 읽는 메서드
    # 키 없음은 읽기 실패가 아니다 — 사실 `없음`, 나쁨(그 키에서 멈춘다)
    gone = {**failed, ("redis.get", "in:L1"): None}
    walk = (await run_walk(_state(empty=()), runner=_Reads(gone), classes=frozenset({"W0"}), class_services={"W0": ("a",)}, clock=lambda: T0))["walk"]
    assert walk.hops[1].status == "없음" and walk.hops[1].bad and walk.stopped == "키가 없다 — in:L1"
    # 다 읽고 다 정상일 때만 "입력이 다 정상"
    fine = {**failed, ("redis.get", "in:L1"): _value(rows=[{"a": 1}, {"a": 3}])}
    walk = (await run_walk(_state(empty=()), runner=_Reads(fine), classes=frozenset({"W0"}), class_services={"W0": ("a",)}, clock=lambda: T0))["walk"]
    assert walk.stopped == "입력이 다 정상 — W0"


async def test_못_채우는_템플릿을_다_못_읽었거나_scan이_실패하면_다_못_봤다():
    """scan이 돌려준 실재 키를 상한(다섯)에 걸려 다 못 읽었거나, 0개였거나, scan 자체가 실패하면 그 입력은 다 본 것이 아니다(사람 결정 10-16:
    `<템플릿> scan N개 중 M개`)."""
    n = SCAN_READS + 2
    many = {("code.resources", "W0"): _res("W0", [("x:{zone}", "rediskey")]), ("redis.scan", "x:*"): [f"x:{i}" for i in range(n)],
            **{("redis.get", f"x:{i}"): _value(rows=[{"a": i}, {"a": i + 1}]) for i in range(n)}}
    for table, why in ((many, f"x:{{zone}} scan {n}개 중 {SCAN_READS}개"), ({**many, ("redis.scan", "x:*"): []}, "x:{zone} scan 0개 중 0개"),
                       ({k: v for k, v in many.items() if k[0] != "redis.scan"}, "읽기 실패 x:{zone}(scan)")):
        walk = (await run_walk(_state(empty=()), runner=_Reads(table), classes=frozenset({"W0"}), class_services={"W0": ("a",)},
                               clock=lambda: T0))["walk"]
        assert walk.stopped == f"입력을 다 못 봤다 — W0({why})"


async def test_다른_클래스가_이미_읽은_입력은_그_읽기_결과를_따른다():
    """같은 입력을 두 클래스가 나열하면 두 번째는 다시 안 읽는다 — 그 입력의 읽기 결과(정상·실패)를 따라 센다(R3-5b ②). 안 세면 두 번째 클래스가
    "읽는 자원이 자기 출력뿐"이 되고, 실패를 안 따르면 "입력이 다 정상"이 된다."""
    table = {("code.resources", "W0"): _res("W0", [("in:{line}", "rediskey"), ("mid:{line}", "rediskey")]),
             ("redis.get", "in:L1"): _value(rows=[{"a": 1}, {"a": 2}]),
             ("redis.get", "mid:L1"): _value(record=[], metadata={"event_type": "W1"}),
             ("code.resources", "W1"): _res("W1", [("in:{line}", "rediskey")])}
    services = {"W0": ("a",), "W1": ("a",)}
    walk = (await run_walk(_state(), runner=_Reads(table), classes=frozenset({"W0", "W1"}), class_services=services, clock=lambda: T0))["walk"]
    assert walk.hops[-1].key == "mid:L1" and walk.hops[-1].bad and walk.stopped == "입력이 다 정상 — W1"
    failed = {k: v for k, v in table.items() if k != ("redis.get", "in:L1")}
    walk = (await run_walk(_state(), runner=_Reads(failed), classes=frozenset({"W0", "W1"}), class_services=services, clock=lambda: T0))["walk"]
    assert walk.stopped == "입력을 다 못 봤다 — W1(읽기 실패 in:L1)"



async def test_걷기의_입력도_행_안의_클래스_이름을_쓴_쪽으로_안_삼는다():
    """R3-5c ①(측정 #12b P0 1) — 쓴 쪽 판정은 입구·걷기의 입력·`--key`가 같은 함수를 쓴다. 행 안의 값이 클래스 이름과 같아도 쓴 쪽이 아니다."""
    table = {("code.resources", "W0"): _res("W0", [("in:{line}", "rediskey")]),
             ("redis.get", "in:L1"): {"type": "string", "value": json.dumps([{"view": "W1"}, {"view": "W1"}])}}
    walk = (await run_walk(_state(), runner=_Reads(table), classes=frozenset({"W0", "W1"}), class_services={"W0": ("a",)}, clock=lambda: T0))["walk"]
    assert walk.hops[1].key == "in:L1" and walk.hops[1].writer == ""



# ── R3-5d ①-a — 레포 가르기는 모든 홉에, 값 없는 홉의 멈춤 문구 ──

async def test_정상_홉의_쓴_쪽도_키_선언으로_레포를_가르고_못_가르면_둘_다_후보다():
    """측정 #13 고침 1: 걷기는 나쁜 홉에서만 레포를 갈랐다 — 정상 홉의 쓴 쪽은 두 레포의 서비스 전부가 후보로 실렸고, 판정 번역이 그 목록을 "가른
    결과"로 믿어 첫 것(`<수집기>`)을 골랐다. 정상 홉도 그 키의 선언으로 가른다(표의 쓴 쪽 칸·후보·주 줄). 못 가르면 "둘 다 후보"."""
    # `q:{z}`는 못 채우는 템플릿 — scan한 실재 키 둘의 쓴 쪽이 같은 두 레포 클래스라 주 줄이 두 번 나올 자리(한 번만 적어야 한다)
    table = {("code.resources", "W0"): _res("W0", [("in:{line}", "rediskey"), ("pal", "rediskey"), ("q:{z}", "rediskey")]),
             ("redis.get", "in:L1"): _value(rows=[{"a": 1}, {"a": 2}], metadata={"event_type": "W1"}),
             ("redis.get", "pal"): _value(colors=[{"c": 1}, {"c": 2}], metadata={"event_type": "W2"}),
             ("redis.scan", "q:*"): ["q:1", "q:2"],
             **{("redis.get", k): _value(rows=[{"a": 1}, {"a": 2}], metadata={"event_type": "W2"}) for k in ("q:1", "q:2")}}
    repos = {"api": "dt-api", "p1": "dt-core", "p2": "dt-core", "p3": "dt-core"}
    services = {"W0": ("p1",), "W1": ("api", "p1", "p2", "p3"), "W2": ("api", "p1", "p2", "p3")}
    walk = (await run_walk(_state(), runner=_Reads(table), classes=frozenset({"W0", "W1", "W2"}), class_services=services, service_repos=repos,
                           declared_by={"in:{line}": ("p1", "p2", "p3"), "pal": ("api", "p1")}, clock=lambda: T0))["walk"]
    by_key = {h.key: h for h in walk.hops}
    assert (by_key["in:L1"].service, by_key["in:L1"].candidates) == ("dt-core(서비스 3개 공유)", ["p1", "p2", "p3"])      # 선언으로 골랐다
    assert (by_key["pal"].service, by_key["pal"].candidates) == ("api, dt-core(서비스 3개 공유)", ["api", "p1", "p2", "p3"])   # 못 가른다 — 둘 다
    assert walk.notes == ["W1는 레포 2곳(api, dt-core(서비스 3개 공유))에 있다 — in:{line}을 선언한 dt-core(서비스 3개 공유)로 골랐다",
                          "W2는 레포 2곳(api, dt-core(서비스 3개 공유))에 있다 — pal을 선언한 쪽으로 못 가른다(둘 다 선언): 둘 다 후보",
                          "W2는 레포 2곳(api, dt-core(서비스 3개 공유))에 있다 — q:{z}을 선언한 쪽으로 못 가른다(선언 없음): 둘 다 후보"]   # q:1·q:2에 한 번
    assert walk.stopped == "입력이 다 정상 — W0" and walk.reads == 6                                                       # 정상 홉은 걷지 않는다


async def test_값이_없는_홉에서_멈추면_키가_없다_또는_0행이라_적는다():
    """측정 #13 추가분 4: 키가 없거나 컬렉션이 0행이어도 "값에 인덱스의 클래스 이름이 없다"였다 — 값이 없으면 볼 것도 없다. 다음 칸은 그대로
    `code.uses`(그 키를 누가 쓰나)."""
    base = {("code.resources", "W0"): _res("W0", [("in:{line}", "rediskey"), ("docs", "collection")])}
    walk = (await run_walk(_state(), runner=_Reads({**base, ("redis.get", "in:L1"): None, ("mongo.find", "docs"): []}), classes=frozenset({"W0"}),
                           clock=lambda: T0))["walk"]
    assert walk.stopped == "키가 없다 — in:L1" and walk.next_hop() == ("code.uses", {"name": "in:{line}"})
    walk = (await run_walk(_state(), runner=_Reads({**base, ("redis.get", "in:L1"): _value(n=1), ("mongo.find", "docs"): []}), classes=frozenset({"W0"}),
                           clock=lambda: T0))["walk"]
    assert walk.stopped == "0행 — docs(값이 비어 쓴 쪽을 알 수 없다)" and walk.next_hop() == ("code.uses", {"name": "docs"})
    walk = (await run_walk(_state(), runner=_Reads({**base, ("redis.get", "in:L1"): _value(record=[]), ("mongo.find", "docs"): [{"a": 1}]}),
                           classes=frozenset({"W0"}), clock=lambda: T0))["walk"]
    assert walk.stopped == "쓴 쪽을 모른다 — in:L1(값에 인덱스의 클래스 이름이 없다)"                                    # 값은 있는데 이름이 없다



# ── R3-5d ④ — 키를 만든 메시지 한 건을 입력으로(포인터 홉) ──

_POINTER = {"topic": "t", "partition": 0, "offset": 5, "at": "metadata.source"}
_NONE_RES = "W0 (x.py:L1) [dt-core · a]\n  읽거나 쓰는 자원이 인덱스에 없다 — 메서드 2개"


def _msg(value, *, found=True, begin=0, end=9):
    """`kafka.message_at`의 원본 모양(실어댑터·stub과 같다)."""
    return {"topic": "t", "partition": 0, "offset": 5, "begin": begin, "end": end, "found": found, "bytes": 30 if found else 0,
            "message": {"partition": 0, "offset": 5, "timestamp": None, "key": None, "value": value} if found else None,
            **({} if found else {"note": "보존 범위 밖"})}


def _pointed(state=None):
    state = state or _state()
    return state.model_copy(update={"target": state.target.model_copy(update={"pointer": dict(_POINTER)})})


async def test_포인터가_있으면_그_메시지_한_건을_입력으로_읽고_정상이면_다_정상_비었으면_거기서_멈춘다():
    """측정 #13 추가분 2(사람 결정 10-19): 메시지 입력은 인덱스가 못 세고 키 값의 포인터가 그 키를 만든 메시지를 가리킨다 — 한 건이면 충분하다. 발행 쪽은
    클래스가 아니라 config 발행 선언(같은 이름 클래스가 두 레포), 없으면 우리 밖. 그 메시지로 더 걷지는 않는다. 메시지만 읽은 클래스의 다음 칸은 본문."""
    rows = [{"ws": "A", "n": 1}, {"ws": "B", "n": 2}]
    table = {("code.resources", "W0"): _NONE_RES, ("kafka.message_at", "t"): _msg({"line": "L1", "rows": rows})}
    runner = _Reads(table)
    walk = (await run_walk(_pointed(), runner=runner, classes=frozenset({"W0"}), class_services={"W0": ("a",)}, topic_producers={"t": ("col", "pub")},
                           clock=lambda: T0))["walk"]
    assert runner.params[-1] == ("kafka.message_at", {"topic": "t", "partition": 0, "offset": 5})
    hop = walk.hops[-1]
    assert (hop.key, hop.kind, hop.writer, hop.service, hop.candidates, hop.status, hop.bad, hop.parent) == (
        "t[0]@5", "message", "", "발행 선언: col, pub", ["col", "pub"], "정상 — rows: 행 2 · 필드 2", False, "t-1.e1")
    assert hop.basis == "W0를 댄 키 값의 포인터 metadata.source (t-1.e1)" and hop.line() == "  t[0]@5 | 발행 선언: col, pub | 정상 — rows: 행 2 · 필드 2 | t-3.e1"
    assert walk.stopped == "입력이 다 정상 — W0" and walk.reads == 2
    assert walk.rungs == [Rung(action="code.read", params={"service": "a", "path": "x.py", "line": 1}, evidence="t-2.e1")]
    # 비었으면(봉투 없는 목록도 맨 위 목록으로 센다) 거기서 멈춘다 — 발행 선언이 없으면 우리 밖. 다음 칸: 그 메시지를 받는 클래스 본문 → 지금 오는 것
    empty = _Reads({**table, ("kafka.message_at", "t"): _msg([])})
    walk = (await run_walk(_pointed(), runner=empty, classes=frozenset({"W0"}), class_services={"W0": ("a",)}, clock=lambda: T0))["walk"]
    assert (walk.hops[-1].status, walk.hops[-1].bad, walk.hops[-1].service, walk.hops[-1].candidates) == ("0행", True, "발행 선언 없음(우리 밖)", [])
    assert walk.stopped == "입력 메시지가 나쁘다 — W0의 t[0]@5(발행 선언 없음(우리 밖))" and walk.stop_at == "t-3.e1"
    assert walk.rungs == [Rung(action="code.read", params={"service": "a", "path": "x.py", "line": 1}, evidence="t-2.e1"),
                          Rung(action="kafka.tail", params={"topic": "t", "limit": 5}, evidence="t-3.e1")]
    assert walk.chain_ids() == frozenset({"t-1.e1", "t-3.e1"})


async def test_포인터의_메시지가_보존_범위_밖이면_키를_만든_메시지가_토픽에_없다고_멈추고_다음_칸은_지금_오는_것이_먼저다():
    """측정 #13 추가분 2: 범위 밖 2개가 둘 다 진짜 원인 자리 — 읽기 실패가 아니라 사실 `없음`(나쁨, 키 없음과 같은 종류)."""
    table = {("code.resources", "W0"): _NONE_RES, ("kafka.message_at", "t"): _msg(None, found=False, begin=100, end=105)}
    walk = (await run_walk(_pointed(), runner=_Reads(table), classes=frozenset({"W0"}), class_services={"W0": ("a",)}, topic_producers={"t": ("col",)},
                           clock=lambda: T0))["walk"]
    assert walk.hops[-1].status == "없음 — 키를 만든 메시지가 토픽에 없다(보존 범위 100~105)" and walk.hops[-1].bad
    assert walk.stopped == "키를 만든 메시지가 토픽에 없다 — W0의 t[0]@5(보존 범위 100~105 · 발행 선언: col)"
    assert [r.action for r in walk.rungs] == ["kafka.tail", "code.read"] and walk.rungs[0].params == {"topic": "t", "limit": 5}


async def test_포인터가_없으면_그_사실만_적고_나쁜_입력의_쓴_쪽으로_내려가면_그_키_값의_포인터를_따라간다():
    """포인터가 없으면 토픽을 짐작하지 않는다(사람 결정 10-19: "포인터 없음"만). 아래 홉의 쓴 쪽은 **그 키 값**의 포인터로 메시지를 읽는다."""
    none = _Reads({("code.resources", "W0"): _NONE_RES})
    walk = (await run_walk(_state(), runner=none, classes=frozenset({"W0"}), class_services={"W0": ("a",)}, clock=lambda: T0))["walk"]
    assert walk.stopped == "입력을 모른다 — W0(인덱스 자원 0 — 메시지 입력일 수 있다 · 포인터 없음)" and walk.reads == 1
    table = {("code.resources", "W0"): _res("W0", [("in:{line}", "rediskey")]),
             ("redis.get", "in:L1"): _value(record=[], metadata={"event_type": "W1", "source": {"topic": "t", "partition": 0, "offset": 5}}),
             ("code.resources", "W1"): "W1 (y.py:L1) [dt-core · a]\n  읽거나 쓰는 자원이 인덱스에 없다 — 메서드 1개",
             ("kafka.message_at", "t"): _msg({"rows": [{"a": 1}]})}
    runner = _Reads(table)
    walk = (await run_walk(_state(), runner=runner, classes=frozenset({"W0", "W1"}), class_services={"W0": ("a",), "W1": ("a",)}, clock=lambda: T0))["walk"]
    assert [(h.key, h.parent) for h in walk.hops] == [("alarm:stats:L1", ""), ("in:L1", "t-1.e1"), ("t[0]@5", "t-3.e1")]
    assert walk.stopped == "입력이 다 정상 — W1" and ("kafka.message_at", "t") in runner.ran


async def test_메시지의_단일값도_읽는_쪽_코드_줄로_판정하고_그_줄의_함수가_첫_칸이다():
    """사내 `<작업자 배지>`의 모양: 메시지는 오는데 한 필드가 전부 같은 값이라 처리기가 거른다 — 키 값과 같은 단일값 판정(③)을 메시지에도."""
    rows = [{"ws": "-", "n": i} for i in range(3)]
    hit = FilterHit(path="p.py", line=7, text='if row.get("ws") != "-"', repo="r", field="ws", value="-", op="!=")
    lookup = _Lookup({("W0", (("ws", "-"),)): FilterScan(files=["w0.py", "p.py"], checked=["ws"], hits=[hit])})
    table = {("code.resources", "W0"): _NONE_RES, ("kafka.message_at", "t"): _msg({"rows": rows})}
    walk = (await run_walk(_pointed(), runner=_Reads(table), classes=frozenset({"W0"}), class_services={"W0": ("a",)}, lookup=lookup, clock=lambda: T0))["walk"]
    assert walk.hops[-1].status == "나쁨 — 3행 전부 ws='-' · 이 필드 값이 든 비교식 p.py:L7 'if row.get(\"ws\") != \"-\"'" and walk.hops[-1].bad
    assert walk.stopped == "입력 메시지가 나쁘다 — W0의 t[0]@5(발행 선언 없음(우리 밖)) (단일값이 든 비교식 p.py:L7)"
    assert [(r.action, r.params.get("line") or r.params.get("topic")) for r in walk.rungs] == [("code.read", 7), ("code.read", 1), ("kafka.tail", "t")]


async def test_포인터_메시지_읽기가_실패하면_다_못_봤다():
    """읽기 실패는 모르는 것이지 비어 있는 것이 아니다(R3-5b ②) — 메시지도 같다."""
    walk = (await run_walk(_pointed(), runner=_Reads({("code.resources", "W0"): _NONE_RES}), classes=frozenset({"W0"}), class_services={"W0": ("a",)},
                           clock=lambda: T0))["walk"]
    assert walk.hops[-1].status == "읽기 실패 — 대본 없음" and not walk.hops[-1].bad
    assert walk.stopped == "입력을 다 못 봤다 — W0(읽기 실패 t[0]@5)"


async def test_시간_상한은_메시지_읽기에_쓴_시간을_빼고_잰다():
    """측정 #15 메모: 메시지 한 건 읽기(브로커 왕복)로 걷기 두 건이 53초 — 30초 상한에 걸렸다. 그 시간은 상한 밖이다(읽기 수 상한은 그대로 — 세는 것이지
    재는 것이 아니다). 같은 시간이 키 읽기에 들면 전처럼 상한이다. `seconds`는 실제로 걸린 시간 그대로."""
    class Clock:
        def __init__(self):
            self.n = 0

        def __call__(self):                                                                  # 한 칸이 상한의 2/3 — 느린 읽기 한 번(두 칸)이 상한을 넘는다
            return T0 + timedelta(seconds=MAX_SECONDS * 2 / 3 * self.n)

    class Slow(_Reads):
        def __init__(self, table, clock, slow):
            super().__init__(table)
            self.clock, self.slow = clock, slow

        async def run(self, task, *, case):
            if task.action == self.slow:
                self.clock.n += 2                                                            # 그 읽기 한 번에 상한의 4/3
            return await super().run(task, case=case)

    table = {("code.resources", "W0"): _res("W0", [("in:a:{line}", "rediskey")]),
             ("redis.get", "in:a:L1"): _value(record=[], metadata={"event_type": "W1"}),
             ("kafka.message_at", "t"): _msg({"rows": [{"ws": "A", "n": 1}]}),
             ("code.resources", "W1"): _res("W1", [])}
    clock = Clock()
    walk = (await run_walk(_pointed(), runner=Slow(table, clock, "kafka.message_at"), classes=frozenset({"W0", "W1"}), clock=clock))["walk"]
    assert "상한" not in walk.stopped and walk.stopped.startswith("입력을 모른다 — W1") and walk.seconds >= MAX_SECONDS * 4 / 3
    assert [h.key for h in walk.hops] == ["alarm:stats:L1", "in:a:L1", "t[0]@5"]
    clock = Clock()
    walk = (await run_walk(_pointed(), runner=Slow(table, clock, "redis.get"), classes=frozenset({"W0", "W1"}), clock=clock))["walk"]
    assert walk.stopped == f"{MAX_SECONDS:.0f}초 상한 — W0의 메시지부터는 리드가"


async def test_메시지_읽기가_한_번_실패하면_같은_걷기의_다음_메시지_읽기는_건너뛴다():
    """측정 #17 메모: kafka 접속 실패는 메시지 한 건에 50~60초이고 시간 상한 밖(R3-5e ⑥)이라 c-9 걷기가 135초였다. 한 걷기에서 한 번 실패하면 다시 안 붙는다 —
    건너뛴 홉은 읽기 실패로 적고(사유에 앞 실패), 읽기 수·증거에 안 센다. 멈춤은 전처럼 "입력을 다 못 봤다"."""
    table = {("code.resources", "W0"): _res("W0", [("in:a:{line}", "rediskey")]),
             ("redis.get", "in:a:L1"): _value(record=[], metadata={"event_type": "W1", "source": {"topic": "t", "partition": 0, "offset": 6}}),
             ("code.resources", "W1"): _res("W1", [])}
    runner = _Reads(table)
    walk = (await run_walk(_pointed(), runner=runner, classes=frozenset({"W0", "W1"}), clock=lambda: T0))["walk"]
    assert [r for r in runner.ran if r[0] == "kafka.message_at"] == [("kafka.message_at", "t")]              # 두 번째는 안 읽었다
    first, second = [h for h in walk.hops if h.kind == "message"]
    assert first.key == "t[0]@5" and first.status == "읽기 실패 — 대본 없음"
    assert second.key == "t[0]@6" and second.status == "읽기 실패 — 앞 메시지 읽기가 실패해 건너뜀(대본 없음)" and second.evidence_id == ""
    assert walk.stopped == "입력을 다 못 봤다 — W1(읽기 실패 t[0]@6)" and walk.reads == 4


# ── R3-5g ④-b — 조인 검사: 병합식의 키 필드로 두 입력의 값이 겹치는지 ──

def test_join_check는_병합식의_키_필드를_가진_두_입력의_값이_하나도_안_겹칠_때만_짝_없음이다():
    """P1-5(사람 결정 10-20) → R3-5z ㊱(재생 판 #45 5): 왼쪽은 병합 호출의 왼쪽 피연산자가 온 읽은 입력, 오른쪽은 오른쪽 피연산자가 온 다른 읽은 입력(병합식 조회가 코드로
    거슬러 간 출처). 키 필드 이름만으로 고르면 두 입력이 두 이름을 다 가질 때 뒤바뀐 쌍이 나왔다. 한쪽을 못 정했거나 비었거나 겹치는 값이 하나라도 있으면 아니다."""
    from src.application.walk import join_check
    from src.domain.case import MergeHit

    m = MergeHit(path="j.py", line=7, text="x.merge(y, left_on='ws', right_on='code')", left=["ws"], right=["code"],
                 left_from=["rediskey:ev:{line}"], right_from=["rediskey:ref"])
    events = ("ev:L1", "t-2.e1", [{"ws": "", "n": 1}, {"ws": "", "n": 2}], "rediskey:ev:{line}")
    ref = ("ref", "t-3.e1", [{"code": "A1"}, {"code": "A2"}, {"code": "A3"}, {"code": "A4"}], "rediskey:ref")
    other = ("st:L1", "t-4.e1", [{"id": 1}, {"ws": "", "code": "Z"}], "rediskey:st:{line}")
    got = join_check([m], [events, ref, other])
    assert [(a, b, note) for a, b, note, _ in got] == [(("ev:L1", "t-2.e1"), ("ref", "t-3.e1"),
                                                        "ev:L1.ws {''} ↔ ref.code {'A1', 'A2', 'A3', …} 겹침 0 (inner 병합)")]
    assert join_check([m], [("ev:L1", "t-2.e1", [{"ws": "A2"}], "rediskey:ev:{line}"), ref]) == []            # 하나라도 겹치면 아니다
    assert join_check([m], [("ev:L1", "t-2.e1", [], "rediskey:ev:{line}"), ref]) == []                          # 빈 쪽은 겹침을 셀 수 없다
    assert join_check([m], [events]) == [] and join_check([], [events, ref]) == []
    # 출처를 모르거나 출처의 입력을 안 읽었으면 세지 않는다 — 같은 이름 필드를 가진 다른 입력(st:L1)으로 대신하지 않는다
    assert join_check([m.model_copy(update={"left_from": []})], [events, ref, other]) == []
    assert join_check([m.model_copy(update={"left_from": ["rediskey:gone"]})], [events, ref, other]) == []
    # 두 입력이 두 키 이름을 다 가져도 쌍은 피연산자가 온 입력 그대로 하나 — 뒤바뀐 쌍이 없다
    both = ("both", "t-5.e1", [{"ws": "Z", "code": "Z9"}], "rediskey:both")
    ref2 = ("ref", "t-3.e1", [{"code": "A1", "ws": "W"}], "rediskey:ref")
    flipped = m.model_copy(update={"left_from": ["rediskey:both"]})
    assert [(a, b) for a, b, _, _ in join_check([flipped], [ref2, both])] == [(("both", "t-5.e1"), ("ref", "t-3.e1"))]
    same = MergeHit(path="j.py", line=9, text="x.merge(y, on=['ws', 'd'])", left=["ws", "d"], right=["ws", "d"], left_from=["rediskey:a"], right_from=["rediskey:b"])
    pairs = join_check([same], [("a", "t-2.e1", [{"ws": "x", "d": 1}], "rediskey:a"), ("b", "t-3.e1", [{"ws": "x", "d": 2}], "rediskey:b")])
    assert len(pairs) == 1 and pairs[0][2] == "a.ws+d {('x', 1)} ↔ b.ws+d {('x', 2)} 겹침 0 (inner 병합)"        # 키는 묶음


async def test_걷기는_병합식의_두_입력이_안_겹치면_둘_다_나쁨으로_적고_쓴_쪽으로_한_홉_더_가며_멈춤은_병합_0건이다():
    """사내 작업자 배지: 원천의 빈 작업대 코드가 기준표에 없어 inner 병합이 0건 — 입력 둘은 각각 정상이다. 병합식은 어댑터(`FilterScan.merges`)가 주고 걷기가
    값을 센다. 첫 칸은 병합 줄, 그다음은 전처럼 그 입력의 칸. 나빠진 입력에 아는 쓴 쪽이 있으면 한 홉 더 간다."""
    from src.domain.case import MergeHit

    table = {("code.resources", "W0"): _res("W0", [("in:a:{line}", "rediskey"), ("ref:{line}", "rediskey")]),
             ("redis.get", "in:a:L1"): _value(metadata={"event_type": "W1"}, rows=[{"ws": "", "n": 1}, {"ws": "", "n": 2}]),
             ("redis.get", "ref:L1"): _value(codes=[{"ws": "A"}, {"ws": "B"}]),
             ("code.resources", "W1"): _res("W1", [("up:{line}", "rediskey")]),
             ("redis.get", "up:L1"): _value(rows=[{"ws": "", "n": 1}])}
    merge = MergeHit(path="w0.py", line=5, text="pd.merge(a, b, on='ws')", left=["ws"], right=["ws"], left_from=["rediskey:in:a:{line}"], right_from=["rediskey:ref:{line}"])
    lookup = _Lookup({("W0", ()): FilterScan(files=["w0.py"], merges=[merge])})
    walk = (await run_walk(_state(), runner=_Reads(table), classes=frozenset({"W0", "W1"}), lookup=lookup, clock=lambda: T0))["walk"]
    by_key = {h.key: h for h in walk.hops}
    note = "in:a:L1.ws {''} ↔ ref:L1.ws {'A', 'B'} 겹침 0 (inner 병합)"
    assert by_key["in:a:L1"].bad and by_key["in:a:L1"].status.startswith(f"나쁨 — 병합 짝 없음: {note} (w0.py:L5) · rows: 행 2")
    assert by_key["ref:L1"].bad and by_key["ref:L1"].status.startswith(f"나쁨 — 병합 짝 없음: {note} (w0.py:L5) · codes: 행 2")
    assert by_key["in:a:L1"].writer == "W1" and by_key["up:L1"].parent == by_key["in:a:L1"].evidence_id    # 쓴 쪽으로 한 홉 더
    assert walk.stopped == "입력이 다 정상 — W1"                                                                  # 더 깊은 홉이 정상이라 멈춤은 거기
    # 쓴 쪽을 모르는 쪽이 멈춘 자리면 사유는 병합 0건이고 첫 칸은 병합 줄
    flat = {k: v for k, v in table.items() if k[1] != "W1"}
    flat[("redis.get", "in:a:L1")] = _value(rows=[{"ws": "", "n": 1}, {"ws": "", "n": 2}])
    walk = (await run_walk(_state(), runner=_Reads(flat), classes=frozenset({"W0"}), lookup=lookup, clock=lambda: T0))["walk"]
    assert walk.stopped == f"병합이 0건 — W0: {note} (w0.py:L5)"
    assert [r.action for r in walk.rungs][:2] == ["code.read", "code.uses"] and walk.rungs[0].params == {"service": "", "path": "w0.py", "line": 5}


# ── R3-5h ① — 병합 짝 없음은 inner만, 나머지는 주 ──

async def test_inner가_아닌_병합의_겹침_0은_나쁨이_아니라_주로만_남고_걷기는_전처럼_멈춘다():
    """측정 #18 P0-b: `병합 짝 없음 … (left 병합)` 6행이 가짜 나쁨 — left 병합은 겹침 0이어도 왼쪽 행이 남는다(c-1이 `키가 없다` 대신 읽기 상한까지 갔다).
    나쁨은 inner만. inner 아닌 겹침 0은 사실이라 주(`주:` 줄)에 남기고 홉·멈춤은 그대로다."""
    from src.domain.case import MergeHit

    table = {("code.resources", "W0"): _res("W0", [("in:a:{line}", "rediskey"), ("ref:{line}", "rediskey")]),
             ("redis.get", "in:a:L1"): _value(rows=[{"ws": "", "n": 1}, {"ws": "", "n": 2}]),
             ("redis.get", "ref:L1"): _value(codes=[{"ws": "A"}, {"ws": "B"}])}
    for how in ("left", "outer"):
        merge = MergeHit(path="w0.py", line=5, text=f"pd.merge(a, b, on='ws', how='{how}')", left=["ws"], right=["ws"], how=how, left_from=["rediskey:in:a:{line}"], right_from=["rediskey:ref:{line}"])
        lookup = _Lookup({("W0", ()): FilterScan(files=["w0.py"], merges=[merge])})
        walk = (await run_walk(_state(), runner=_Reads(table), classes=frozenset({"W0"}), lookup=lookup, clock=lambda: T0))["walk"]
        by_key = {h.key: h for h in walk.hops}
        assert not by_key["in:a:L1"].bad and not by_key["ref:L1"].bad and by_key["in:a:L1"].status.startswith("정상 — rows: 행 2")
        assert walk.stopped == "입력이 다 정상 — W0"
        assert walk.notes == [f"W0: in:a:L1.ws {{''}} ↔ ref:L1.ws {{'A', 'B'}} 겹침 0 ({how} 병합) — {how} 병합이라 행은 남는다 (w0.py:L5)"]


async def test_병합식의_키_필드를_가진_입력_행이_없으면_겹침을_못_센다는_주가_남는다():
    """측정 #18 P0-a의 다른 가능성(키 필드가 읽은 입력 행에 없다) → R3-5z ㊱(재생 판 #45 2·5): 두 쪽 입력은 코드가 거슬러 간 출처로 고른다 — 그 쪽을 못 정하면(코드에서 못
    따라감·출처의 입력을 안 읽음·출처의 입력에 키 필드 없음·여럿) 어느 쪽이 왜인지 주에 남긴다. 이름만 같은 다른 입력은 후보가 아니다. 클래스가 받는 값은 메시지 입력과
    맞는다. 읽은 입력이 없으면(입력을 모른다) 이 주는 없다."""
    from src.application.walk import join_unmatched
    from src.domain.case import MergeHit

    table = {("code.resources", "W0"): _res("W0", [("in:a:{line}", "rediskey"), ("ref:{line}", "rediskey")]),
             ("redis.get", "in:a:L1"): _value(rows=[{"ws": "", "n": 1}, {"ws": "", "n": 2}]),
             ("redis.get", "ref:L1"): _value(codes=[{"ws": "A"}, {"ws": "B"}])}
    both = MergeHit(path="w0.py", line=5, text="pd.merge(a, b, on='code')", left=["code"], right=["code"], left_from=["rediskey:in:a:{line}"], right_from=["rediskey:ref:{line}"])
    right = MergeHit(path="w0.py", line=9, text="pd.merge(a, b, left_on='ws', right_on='code')", left=["ws"], right=["code"], left_from=["rediskey:in:a:{line}"], right_from=["rediskey:ref:{line}"])
    lookup = _Lookup({("W0", ()): FilterScan(files=["w0.py"], merges=[both, right])})
    walk = (await run_walk(_state(), runner=_Reads(table), classes=frozenset({"W0"}), lookup=lookup, clock=lambda: T0))["walk"]
    assert not any(h.bad for h in walk.hops[1:]) and walk.stopped == "입력이 다 정상 — W0"
    assert walk.notes == ["W0: 병합식 w0.py:L5의 키 필드(code ↔ code)의 입력을 못 정했다: 왼쪽 — in:a:L1에 키 필드 code가 없다 · 오른쪽 — ref:L1에 키 필드 code가 없다"
                          " — 겹침을 못 센다",
                          "W0: 병합식 w0.py:L9의 키 필드(ws ↔ code)의 입력을 못 정했다: 오른쪽 — ref:L1에 키 필드 code가 없다 — 겹침을 못 센다"]
    ev, ref = ("ev", "e1", [{"ws": "", "n": 1}], "rediskey:ev"), ("ref", "e2", [{"id": "A", "code": "A"}], "rediskey:ref")
    msg = ("t[0]@5", "e3", [{"ws": "Z", "code": "B"}], "topic:t")
    m = MergeHit(path="w0.py", line=1, text="", left=["ws"], right=["code"])
    whys = [why for _, why in join_unmatched([m, m.model_copy(update={"left_from": ["rediskey:gone"], "right_from": ["rediskey:ref"]}),
                                               m.model_copy(update={"left_from": ["rediskey:ev", "param:run.rows"], "right_from": ["rediskey:ref"]}),
                                               m.model_copy(update={"left_from": ["rediskey:ev"], "right_from": ["rediskey:ref"]})], [ev, ref, msg])]
    assert whys == ["키 필드(ws ↔ code)의 입력을 못 정했다: 왼쪽 — 코드에서 그 프레임이 어디서 오는지 못 따라갔다 · 오른쪽 — 코드에서 그 프레임이 어디서 오는지 못 따라갔다",
                    "키 필드(ws ↔ code)의 입력을 못 정했다: 왼쪽 — 그 프레임은 gone에서 오는데 이 걷기가 그 입력을 안 읽었다",
                    "키 필드(ws ↔ code)의 입력을 못 정했다: 왼쪽 — 출처와 맞고 키 필드를 가진 입력이 여럿이다(ev, t[0]@5)"]     # 받는 값은 메시지 입력과 맞는다
    # 출처로 고르면 이름이 같은 메시지 입력(code도 있다)은 상대 후보가 아니다 — 두 쪽이 다른 입력이면 여기 말고 join_check가 센다
    assert whys[3:] == []


# ── R3-5h ② — inner 아닌 병합의 겹침 0 + 이어진 호출의 채움값을 거르는 줄 ──

def test_fill_fields는_보존_안_되는_쪽_입력의_열을_채움값_후보로_하고_같은_이름의_키는_뺀다():
    from src.application.walk import fill_fields
    from src.domain.case import MergeHit

    left_rows, right_rows = [{"ws": "", "n": 1}], [{"ws": "A", "name": "x"}]
    on_ws = dict(path="w0.py", line=5, text="", left=["ws"], right=["ws"], chained=("pipe", "-"))
    assert fill_fields(MergeHit(how="left", **on_ws), left_rows, right_rows) == ({"name": "-"}, {"name": "오른쪽"})
    assert fill_fields(MergeHit(how="right", **on_ws), left_rows, right_rows) == ({"n": "-"}, {"n": "왼쪽"})
    assert fill_fields(MergeHit(how="outer", **on_ws), left_rows, right_rows) == ({"n": "-", "name": "-"}, {"n": "왼쪽", "name": "오른쪽"})
    # 이름이 다른 키는 둘 다 열로 남는다; 이어진 호출이 없으면 후보 없음
    diff = MergeHit(path="w0.py", line=5, text="", left=["ws"], right=["code"], how="outer", chained=("pipe", "-"))
    assert fill_fields(diff, [{"ws": ""}], [{"code": "A"}]) == ({"code": "-", "ws": "-"}, {"ws": "왼쪽", "code": "오른쪽"})
    assert fill_fields(MergeHit(path="w0.py", line=5, text="", left=["ws"], right=["ws"], how="outer"), left_rows, right_rows) == ({}, {})


async def test_inner가_아닌_병합의_겹침_0에_이어진_호출의_채움값을_거르는_줄이_있으면_두_홉이_나쁨이고_멈춤은_병합_뒤_채움값이다():
    """측정 #18 P0-a: 작업자 배지의 핵심 병합은 outer이고 결과에 바로 이어진 호출이 빈 칸을 '-'로 채우며 같은 파일의 비교식이 그 값을 거른다 — 결과가 비지
    않으니 "빈 결과"가 아니라 "짝 없는 행의 그 열이 전부 채움값"이 사실이고, 그것이 비교식과 이어진다. 채워지는 열(보존 안 되는 쪽의 열)을 채움값으로
    단일값 조회해 거르는 줄이 있을 때만 두 홉 나쁨; 멈춤 `병합 뒤 채움값을 거른다`, 칸은 거르는 줄 → 병합 줄 → 입력 칸. 거르는 줄이 없으면 ①의 주뿐."""
    from src.domain.case import FilterHit, MergeHit

    table = {("code.resources", "W0"): _res("W0", [("in:a:{line}", "rediskey"), ("ref:{line}", "rediskey")]),
             ("redis.get", "in:a:L1"): _value(rows=[{"ws": "", "n": 1}, {"ws": "", "n": 2}]),
             ("redis.get", "ref:L1"): _value(codes=[{"ws": "A"}, {"ws": "B"}])}
    merge = MergeHit(path="w0.py", line=5, text="pd.merge(a, b, on='ws', how='outer').pipe(fill_blanks, '-')", left=["ws"], right=["ws"], how="outer",
                     chained=("pipe", "-"), left_from=["rediskey:in:a:{line}"], right_from=["rediskey:ref:{line}"])
    hit = FilterHit(path="w0.py", line=9, text='rows = rows[rows["n"] != "-"]', repo="r", field="n", value="-", op="!=")
    lookup = _Lookup({("W0", ()): FilterScan(files=["w0.py"], merges=[merge]), ("W0", (("n", "-"),)): FilterScan(files=["w0.py"], checked=["n"], hits=[hit])})
    walk = (await run_walk(_state(), runner=_Reads(table), classes=frozenset({"W0"}), lookup=lookup, clock=lambda: T0))["walk"]
    by_key = {h.key: h for h in walk.hops}
    text = ("in:a:L1.ws {''} ↔ ref:L1.ws {'A', 'B'} 겹침 0 (outer 병합) → outer 병합이라 행은 남고 짝 없는 행의 n(왼쪽 열) 값이 '-'(pipe('-')) · "
            "이 값을 거르는 줄 w0.py:L9 'rows = rows[rows[\"n\"] != \"-\"]'")
    assert by_key["in:a:L1"].bad and by_key["in:a:L1"].status.startswith(f"나쁨 — 병합 뒤 채움값: {text} (w0.py:L5) · rows: 행 2")
    assert by_key["ref:L1"].bad and by_key["ref:L1"].status.startswith(f"나쁨 — 병합 뒤 채움값: {text} (w0.py:L5) · codes: 행 2")
    assert walk.stopped == f"병합 뒤 채움값을 거른다 — W0: {text} (w0.py:L5)" and walk.notes == []
    assert [(r.action, r.params) for r in walk.rungs][:3] == [("code.read", {"service": "", "path": "w0.py", "line": 9}),
                                                                ("code.read", {"service": "", "path": "w0.py", "line": 5}),
                                                                ("code.uses", {"name": "in:a:{line}"})]
    assert [c for c in lookup.calls if c[1] == {"n": "-"}] == [("W0", {"n": "-"}, {})]                   # 채움값 조회는 채워지는 열만(합쳐진 키 ws는 빼고)
    # 거르는 줄이 없으면 나쁨이 아니다 — ①의 주만
    plain = _Lookup({("W0", ()): FilterScan(files=["w0.py"], merges=[merge])})
    walk = (await run_walk(_state(), runner=_Reads(table), classes=frozenset({"W0"}), lookup=plain, clock=lambda: T0))["walk"]
    assert not any(h.bad for h in walk.hops[1:]) and walk.stopped == "입력이 다 정상 — W0"
    assert walk.notes == ["W0: in:a:L1.ws {''} ↔ ref:L1.ws {'A', 'B'} 겹침 0 (outer 병합) — outer 병합이라 행은 남는다 (w0.py:L5)"]


# ── R3-5i ① — 양쪽 키 필드를 가진 행이 한 입력에만 있으면 짝이 없다 ──

async def test_양쪽_키_필드를_가진_행이_한_입력에만_있으면_짝이_없어_못_센다는_주가_남고_값이_전부_None이면_그것도_적는다():
    """측정 #19 P0-a: 작업자 배지의 오른쪽 키 필드를 왼쪽 입력(기준표)의 전 행이 None으로 가진다 — 같은 입력이라 짝이 안 나오는데 양쪽 다 "있다"라 주도
    없었다. 진짜 오른쪽은 열 이름이 변환(camel → snake)을 거친 메시지라 AST 사실로는 못 잇는다(사람 결정 10-21: 이름 규칙 금지) — 여기까지만 적는다."""
    from src.application.walk import join_unmatched
    from src.domain.case import MergeHit

    table = {("code.resources", "W0"): _res("W0", [("in:a:{line}", "rediskey"), ("ref:{line}", "rediskey")]),
             ("redis.get", "in:a:L1"): _value(rows=[{"wsCode": "", "n": 1}, {"wsCode": "", "n": 2}]),
             ("redis.get", "ref:L1"): _value(codes=[{"code": "A", "ws": None}, {"code": "B", "ws": None}])}
    merge = MergeHit(path="w0.py", line=5, text="pd.merge(a, b, left_on='code', right_on='ws')", left=["code"], right=["ws"],
                     left_from=["rediskey:ref:{line}"], right_from=["rediskey:ref:{line}"])
    lookup = _Lookup({("W0", ()): FilterScan(files=["w0.py"], merges=[merge])})
    walk = (await run_walk(_state(), runner=_Reads(table), classes=frozenset({"W0"}), lookup=lookup, clock=lambda: T0))["walk"]
    assert not any(h.bad for h in walk.hops[1:]) and walk.stopped == "입력이 다 정상 — W0"
    assert walk.notes == ["W0: 병합식 w0.py:L5의 키 필드(code ↔ ws)를 가진 행이 한 입력 ref:L1에만 있다(오른쪽 ws 값 전부 None) — 겹침을 못 센다"]
    # 오른쪽 피연산자가 실제로 원천(in:a)에서 오면 — 그 입력에 ws가 없다(이름이 같은 기준표의 ws 열은 후보가 아니다, 재생 판 #45 5)
    real = merge.model_copy(update={"right_from": ["rediskey:in:a:{line}"]})
    walk = (await run_walk(_state(), runner=_Reads(table), classes=frozenset({"W0"}), lookup=_Lookup({("W0", ()): FilterScan(files=["w0.py"], merges=[real])}),
                           clock=lambda: T0))["walk"]
    assert walk.notes == ["W0: 병합식 w0.py:L5의 키 필드(code ↔ ws)의 입력을 못 정했다: 오른쪽 — in:a:L1에 키 필드 ws가 없다 — 겹침을 못 센다"]
    inputs = [("ref", "e2", [{"code": "A", "ws": None}, {"code": "B", "ws": "x"}], "rediskey:ref:{line}")]
    assert [why for _, why in join_unmatched([merge], inputs)] == ["키 필드(code ↔ ws)를 가진 행이 한 입력 ref에만 있다"]       # 값이 하나라도 있으면 꼬리 없음
    both = [("ref", "e2", [{"code": None, "ws": None}], "rediskey:ref:{line}")]
    assert [why for _, why in join_unmatched([merge], both)] == ["키 필드(code ↔ ws)를 가진 행이 한 입력 ref에만 있다(왼쪽 code·오른쪽 ws 값 전부 None)"]


# ── R3-5j ① — None 꼬리는 필드별 ──

def test_한_입력뿐일_때_None_꼬리는_필드별이다():
    """측정 #20: 오른쪽 키 3필드 중 하나만 전 행 None(라인 키 2개는 값 있음) — 튜플 전체 기준으로 달아 꼬리가 없었다. 필드별로 센다."""
    from src.application.walk import join_unmatched
    from src.domain.case import MergeHit

    m = MergeHit(path="w0.py", line=5, text="", left=["code"], right=["ws", "line", "shift"], left_from=["rediskey:ref"], right_from=["rediskey:ref"])
    rows = [{"code": "A", "ws": None, "line": "L1", "shift": None}, {"code": "B", "ws": None, "line": "L2", "shift": "D"}]
    inputs = [("ref", "e2", rows, "rediskey:ref")]
    assert [why for _, why in join_unmatched([m], inputs)] == ["키 필드(code ↔ ws+line+shift)를 가진 행이 한 입력 ref에만 있다(오른쪽 ws 값 전부 None)"]


# ── R3-5l ② — 단일값 나쁨은 거르는 쪽(`!=`) 짝만(사람 결정 10-25) ──

def _keep(path, line, field, value):
    return FilterHit(path=path, line=line, text=f'frame = frame[(frame["{field}"] == "{value}")]', repo="r", field=field, value=value, op="==")


async def test_같은_짝이라도_등호_비교식은_그_값을_남기는_쪽이라_나쁨이_아니고_사실_한_토막만_남는다():
    """측정 #22 (a)의 새 틀린 사실: `<기준 키> | 나쁨 — N행 전부 <f>='<v>' · … '(df["<f>"] == "<v>")'` — 그 줄은 `==`로 **남기는** 거름이라 그 값의 행은
    전부 산다. 어댑터가 연산자를 사실로 넘기고(`FilterHit.op`) 걷기는 `!=` 짝만 거르는 줄로 센다: `==` 짝은 나쁨도, 위로 이어 볼 단일값도, 첫 칸(`단일값이 든
    비교식`)도 아니고 상태에 사실 한 토막만 남는다. `!=` 짝이 같이 있으면 그것이 정하고 줄 수도 `!=` 줄만 센다. 한계: `if x == v: continue`처럼 `==`로
    **버리는** 줄은 이 규칙이 못 본다 — 결정이 연산자·리터럴까지다."""
    rows = [{"code": f"A{i}", "wg": "-", "lvl": "x"} for i in range(3)]
    table = {("code.resources", "W0"): _res("W0", [("in:{line}", "rediskey")]),
             ("redis.get", "in:L1"): {"type": "string", "value": json.dumps({"record": rows, "metadata": {"event_type": "W1"}})},
             ("code.resources", "W1"): _res("W1", [("src:{line}", "rediskey")]),
             ("redis.get", "src:L1"): {"type": "string", "value": json.dumps([{"id": i, "wg": "-"} for i in range(4)])}}
    both = (("lvl", "x"), ("wg", "-"))
    keep = _keep("proc/job.py", 51, "wg", "-")
    lookup = _Lookup({("W0", both): FilterScan(hits=[keep], checked=["wg", "lvl"], files=["w0.py", "proc/job.py"], linked=["flt"])})
    walk = (await run_walk(_state(), runner=_Reads(table), classes=frozenset({"W0", "W1"}), class_services={"W0": ("a",), "W1": ("a",)},
                           lookup=lookup, clock=lambda: T0))["walk"]
    assert not walk.hops[1].bad and walk.hops[1].status == ("정상 — record: 행 3 · 필드 3 · 모든 행이 같은 값: wg='-', lvl='x' · 단일값 wg='-', lvl='x' — 거르는 줄 없음"
                                                            "(2/2 대조, 2파일, 이은 컴포넌트 flt) · == 비교식 proc/job.py:L51 'frame = frame[(frame[\"wg\"] == \"-\")]'"
                                                            " — 그 값을 남기는 쪽이라 안 센다")
    # 정상 입력이라 위로 안 걷는다(이어 볼 단일값도 없다) — 멈춤은 읽는 클래스의 `입력이 다 정상`으로 옮겨 가고 첫 칸도 그 줄이 아니라 읽는 메서드다
    assert len(walk.hops) == 2 and lookup.calls == [("W0", {}, {}), ("W0", {"wg": "-", "lvl": "x"}, {})] and walk.reads == 2
    assert walk.stopped == "입력이 다 정상 — W0" and "단일값이 든 비교식" not in walk.stopped
    assert walk.rungs == [Rung(action="code.read", params={"service": "a", "path": "x.py", "line": 9}, evidence="t-2.e1")]
    # `!=` 짝이 같이 있으면 그것이 정한다 — 줄 수도 `!=` 줄만(`외 1줄` 없음), `==` 사실 토막도 없다
    mixed = _Lookup({("W0", both): FilterScan(hits=[keep, HIT], checked=["wg", "lvl"], files=["w0.py", "proc/job.py"], linked=["flt"])})
    walk = (await run_walk(_state(), runner=_Reads(table), classes=frozenset({"W0", "W1"}), class_services={"W0": ("a",)}, lookup=mixed, clock=lambda: T0))["walk"]
    assert walk.hops[1].status == "나쁨 — 3행 전부 wg='-' · 이 필드 값이 든 비교식 proc/job.py:L50 'rows = [r for r in rows if r[\"wg\"] != \"-\"]'"
    assert walk.hops[1].bad and walk.hops[2].status == "나쁨 — 같은 단일값 wg='-' (아래 홉과 같다)" and "proc/job.py:L50" in walk.stopped


async def test_채움값_검사도_등호_비교식은_거르는_줄로_안_세어_주로만_남는다():
    """R3-5h ②의 채움값 조회는 단일값 검사와 같은 조회라 같은 규칙 — 채움값을 `==`로 남기는 줄뿐이면 두 홉은 정상이고 inner 아닌 겹침 0의 주만 남는다."""
    from src.domain.case import MergeHit

    table = {("code.resources", "W0"): _res("W0", [("in:a:{line}", "rediskey"), ("ref:{line}", "rediskey")]),
             ("redis.get", "in:a:L1"): _value(rows=[{"ws": "", "n": 1}, {"ws": "", "n": 2}]),
             ("redis.get", "ref:L1"): _value(codes=[{"ws": "A"}, {"ws": "B"}])}
    merge = MergeHit(path="w0.py", line=5, text="pd.merge(a, b, on='ws', how='outer').pipe(fill_blanks, '-')", left=["ws"], right=["ws"], how="outer",
                     chained=("pipe", "-"), left_from=["rediskey:in:a:{line}"], right_from=["rediskey:ref:{line}"])
    lookup = _Lookup({("W0", ()): FilterScan(files=["w0.py"], merges=[merge]),
                      ("W0", (("n", "-"),)): FilterScan(files=["w0.py"], checked=["n"], hits=[_keep("w0.py", 9, "n", "-")])})
    walk = (await run_walk(_state(), runner=_Reads(table), classes=frozenset({"W0"}), lookup=lookup, clock=lambda: T0))["walk"]
    assert not any(h.bad for h in walk.hops[1:]) and walk.stopped == "입력이 다 정상 — W0" and lookup.calls[-1] == ("W0", {"n": "-"}, {})
    assert walk.notes == ["W0: in:a:L1.ws {''} ↔ ref:L1.ws {'A', 'B'} 겹침 0 (outer 병합) — outer 병합이라 행은 남는다 (w0.py:L5)"]


# ── R3-5p ①-c — 없는 키의 쓰는 클래스·구독 토픽·범위 홉(평가자 분석 10-28) ──

USES_W1 = ("in:{line} [rediskey]\n  쓰기 1:\n    proc.sink.W1.run (proc/sink.py:L4) [dt-core · a] — 진입점: 이 함수(부르는 곳 없음)\n"
           "  읽기 1:\n    batch.job.W0._run (x.py:L9) [dt-core · a] — 진입점: 이 함수(부르는 곳 없음)")


def _offsets(begin, end):
    return {"topic": "t.raw", "partitions": [{"partition": 0, "begin": begin, "end": end}], "messages": end - begin}


def test_writers_in은_code_uses_글의_쓰기_줄에서_인덱스_클래스와_서비스를_읽는다():
    from src.application.walk import writers_in

    text = ("k [rediskey]\n  쓰기 2:\n    proc.sink.W1.run (proc/sink.py:L4) [dt-core · a] — 진입점\n    sink.writer.run (sink/writer.py:L3) [dt-core · b] — 진입점\n"
            "  읽기 1:\n    batch.job.W0._run (x.py:L9) [dt-core · a] — 진입점")
    assert writers_in(text, frozenset({"W0", "W1"})) == [("W1", "a")]                         # 모듈 함수(클래스 없음)는 안 센다, 읽기 줄은 안 본다
    # 공유 레포의 쓰기 줄은 `[<레포>]`뿐(서비스 없음) — 측정 #27: 사내 `<AGV 키>`의 쓰기 줄이 이 꼴이라 빠졌다(R3-5q ①)
    shared = "k [rediskey]\n  쓰기 1:\n    proc.load.W1._load_initial_state (proc/load.py:L4) [dt-core] — 진입점"
    assert writers_in(shared, frozenset({"W1"})) == [("W1", "")]
    assert writers_in("k [rediskey]\n  읽기 1:\n    batch.job.W0._run (x.py:L9) [dt-core · a] — 진입점", frozenset({"W0"})) == []
    assert writers_in("", frozenset({"W1"})) == []


async def test_키가_없으면_인덱스의_쓰는_클래스와_그_클래스_코드의_구독_토픽과_토픽의_보존_범위를_홉으로_적는다():
    """평가자 분석(#22~#25): `키가 없다`에서 쓰는 클래스와 그 입력을 적지 않고 멈춰 판정이 "쓰는 주체를 확정 못 함" → inconclusive(2-a 전부). 쓴 쪽은 값이
    아니라 인덱스의 쓰기 자원(`code.uses`)과 그 키를 선언한 서비스로(R3-5p ①-c). 구독 토픽은 **그 클래스 코드**에서 — 그 클래스의 `code.resources` 읽기
    `[topic]`마다 `kafka.offsets`로 범위를 읽어 홉으로, 상한 없음(R3-5r ② — 평가자 회신 10-30 4(b): 공유 config의 서비스 선언은 법인마다 10~11개라 상한 3은
    고르는 규칙이 된다; 서비스 선언은 수만 주에). 토픽에 메시지가 남아 있으면 멈춤은 `키가 없다`에 그 사실을 붙이고(쓴 쪽이 입력을 받고도 키를 안 만든 것),
    비었으면 그 토픽 홉이 나쁨이고 멈춤이다. 쓰는 클래스로 더 걷지는 않는다 — 첫 칸은 그 클래스 본문."""
    table = {("code.resources", "W0"): _res("W0", [("in:{line}", "rediskey")]), ("code.resources", "W1"): _res("W1", [("t.raw", "topic")]),
             ("redis.get", "in:L1"): None, ("code.uses", "in:{line}"): USES_W1, ("kafka.offsets", "t.raw"): _offsets(40, 100)}
    kw = dict(classes=frozenset({"W0", "W1"}), class_services={"W0": ("a",), "W1": ("a",)}, declared_by={"in:{line}": ("a",)}, clock=lambda: T0)
    runner = _Reads(table)
    walk = (await run_walk(_state(), runner=runner, subscriptions={"a": ("t.raw", "t.main", "t.x")}, **kw))["walk"]
    assert walk.hops[1].line() == "  in:L1 | W1 [a] | 없음 | t-3.e1" and walk.hops[1].bad and walk.hops[1].candidates == ["a"]
    assert "쓴 쪽은 인덱스의 쓰기 자원(t-4.e1)" in walk.hops[1].basis
    # 쓴 쪽 칸은 발행 선언(R3-5t ① — 측정 #29 3부: `<ACS 토픽>`에 발행하는 레포가 없는데 행이 구독 클래스를 적어 그 사실이 안 보였고 AGV 6회 중 4회가 external로 못
    # 갔다), 후보도 그 서비스들; 구독 클래스는 상태 칸 꼬리 — 걸은 클래스의 토픽 행(R3-5s ⑥)과 같은 모양.
    # 비지 않은 행은 `정상 —`을 앞에(R3-5t ③ — 측정 #29 3부: 빈 행 `비었다 — …`과 구분되게 판정 낱말을 앞에).
    assert walk.hops[2].line() == "  t.raw | 발행 선언 없음(우리 밖) | 정상 — 보존 범위 40~100 · 남은 메시지 60 · 구독 W1 [a] | t-6.e1" and not walk.hops[2].bad
    assert walk.hops[2].candidates == [] and walk.hops[2].writer == ""
    assert walk.hops[2].kind == "topic" and walk.hops[2].depth == 2 and walk.hops[2].parent == "t-3.e1" and len(walk.hops) == 3   # 서비스 선언 셋은 안 읽는다
    assert walk.hops[2].basis.startswith("W1가 읽는 토픽(code.resources t-5.e1)")
    assert walk.stopped == "키가 없다 — in:L1(쓰는 W1 [a] · 구독 t.raw 범위 40~100, 남은 메시지 60)"
    assert walk.rungs == [Rung(action="code.read", params={"service": "a", "path": "x.py", "line": 1}, evidence="t-5.e1"),
                          Rung(action="kafka.tail", params={"topic": "t.raw", "limit": 5}, evidence="t-6.e1")]
    assert runner.ran[-3:] == [("code.uses", "in:{line}"), ("code.resources", "W1"), ("kafka.offsets", "t.raw")] and walk.reads == 5   # 더 걷지 않는다
    assert not walk.notes
    # 비었으면 그 토픽 홉이 나쁨 — 멈춤은 거기, 첫 칸은 지금 오는 것, 그다음 그 클래스 본문
    walk = (await run_walk(_state(), runner=_Reads({**table, ("kafka.offsets", "t.raw"): _offsets(100, 100)}), subscriptions={"a": ("t.raw",)}, **kw))["walk"]
    assert walk.hops[2].status == "비었다 — 보존 범위 100~100 · 남은 메시지 0 · 구독 W1 [a]" and walk.hops[2].bad
    assert walk.stopped == "구독 토픽이 비었다 — t.raw(W1 [a] · 발행 선언 없음(우리 밖))"
    assert walk.rungs == [Rung(action="kafka.tail", params={"topic": "t.raw", "limit": 5}, evidence="t-6.e1"),
                          Rung(action="code.read", params={"service": "a", "path": "x.py", "line": 1}, evidence="t-5.e1")]
    # 범위 읽기 실패는 모르는 것 — 나쁨이 아니고 멈춤은 `키가 없다`에 그 사실
    walk = (await run_walk(_state(), runner=_Reads({k: v for k, v in table.items() if k[0] != "kafka.offsets"}), subscriptions={"a": ("t.raw",)}, **kw))["walk"]
    assert walk.hops[2].status.startswith("읽기 실패 — ") and walk.hops[2].status.endswith(" · 구독 W1 [a]") and not walk.hops[2].bad
    assert walk.stopped == "키가 없다 — in:L1(쓰는 W1 [a] · 구독 t.raw 범위 읽기 실패)"
    # 발행 선언이 있으면 그 서비스들이 쓴 쪽 칸과 후보 — 멈춤에도 같이
    walk = (await run_walk(_state(), runner=_Reads({**table, ("kafka.offsets", "t.raw"): _offsets(100, 100)}), subscriptions={"a": ("t.raw",)},
                           topic_producers={"t.raw": ("pub",)}, **kw))["walk"]
    assert walk.hops[2].line() == "  t.raw | 발행 선언: pub | 비었다 — 보존 범위 100~100 · 남은 메시지 0 · 구독 W1 [a] | t-6.e1" and walk.hops[2].candidates == ["pub"]
    assert walk.stopped == "구독 토픽이 비었다 — t.raw(W1 [a] · 발행 선언: pub)"
    # 클래스 코드에 구독 토픽이 없으면 서비스 선언을 읽지 않는다 — 주 한 줄과 멈춤 꼬리에 선언 수만
    none_topic = {**table, ("code.resources", "W1"): _res("W1", [("k2", "rediskey")])}
    walk = (await run_walk(_state(), runner=_Reads(none_topic), subscriptions={"a": ("t.raw", "t.main")}, **kw))["walk"]
    assert len(walk.hops) == 2 and walk.stopped == "키가 없다 — in:L1(쓰는 W1 [a] · 구독 토픽 없음(클래스 코드 · 서비스 선언 2개))"
    assert walk.notes == ["W1: 클래스 코드에 구독 토픽이 없다(code.resources 읽기에 [topic] 0줄) — 서비스 선언 2개는 그 클래스의 것인지 몰라 안 읽는다"]
    assert walk.rungs[0] == Rung(action="code.read", params={"service": "a", "path": "x.py", "line": 1}, evidence="t-5.e1") and walk.reads == 4
    walk = (await run_walk(_state(), runner=_Reads(none_topic), subscriptions={}, **kw))["walk"]
    assert walk.stopped.endswith("구독 토픽 없음(클래스 코드 · 서비스 선언 0개))")
    # 값으로 안 풀린 config 경로(`…consumer.topic.<이름>` — 사이트 행이 못 바꿨다, R3-5s ③)는 토픽이 아니다 — 주 한 줄, 읽지 않는다
    pathed = {**table, ("code.resources", "W1"): _res("W1", [("infra.kafka.consumer.topic.site_topic", "topic"), ("t.raw", "topic")])}
    walk = (await run_walk(_state(), runner=_Reads(pathed), subscriptions={"a": ("t.raw",)}, **kw))["walk"]
    assert [h.key for h in walk.hops[2:]] == ["t.raw"] and walk.reads == 5
    assert walk.notes == ["W1: 토픽 경로 infra.kafka.consumer.topic.site_topic의 값을 모른다(사이트 선언에서 못 바꿨다) — 읽지 않는다"]
    only_path = {**table, ("code.resources", "W1"): _res("W1", [("infra.kafka.consumer.topic.site_topic", "topic")])}
    walk = (await run_walk(_state(), runner=_Reads(only_path), subscriptions={"a": ("t.raw",)}, **kw))["walk"]
    assert len(walk.hops) == 2 and walk.stopped == "키가 없다 — in:L1(쓰는 W1 [a] · 구독 토픽 경로 1개의 값을 모름(사이트 선언에 없음))"
    # 그 클래스의 `code.resources`가 실패하면 토픽을 모른다 — 주 한 줄, 첫 칸은 전처럼 그 질의
    walk = (await run_walk(_state(), runner=_Reads({k: v for k, v in table.items() if k != ("code.resources", "W1")}), subscriptions={"a": ("t.raw",)}, **kw))["walk"]
    assert walk.notes == ["W1: code.resources 실패 — 대본 없음 — 구독 토픽을 모른다"]
    assert walk.stopped == "키가 없다 — in:L1(쓰는 W1 [a] · 구독 토픽 모름(code.resources 실패))"
    assert walk.rungs[0] == Rung(action="code.resources", params={"name": "W1"}, evidence="t-3.e1")
    # 인덱스에 쓰는 클래스가 없거나 둘 이상이면 전처럼(값이 없어 쓴 쪽을 모른다) — 그 클래스의 자원도 안 읽는다
    none = {**table, ("code.uses", "in:{line}"): "in:{line} [rediskey]\n  읽기 1:\n    batch.job.W0._run (x.py:L9) [dt-core · a] — 진입점"}
    walk = (await run_walk(_state(), runner=_Reads(none), subscriptions={"a": ("t.raw",)}, **kw))["walk"]
    assert len(walk.hops) == 2 and walk.stopped == "키가 없다 — in:L1" and walk.next_hop() == ("code.uses", {"name": "in:{line}"}) and walk.reads == 3
    two = {**table, ("code.uses", "in:{line}"): USES_W1.replace("  읽기 1:", "    proc.other.W2.run (proc/other.py:L4) [dt-core · a] — 진입점\n  읽기 1:")}
    walk = (await run_walk(_state(), runner=_Reads(two), classes=frozenset({"W0", "W1", "W2"}), class_services={"W0": ("a",), "W1": ("a",), "W2": ("a",)},
                           declared_by={"in:{line}": ("a",)}, subscriptions={"a": ("t.raw",)}, clock=lambda: T0))["walk"]
    assert walk.stopped == "키가 없다 — in:L1" and "in:{line}을 쓰는 클래스가 여럿(W1, W2) — 쓴 쪽을 채우지 않는다" in walk.notes
    # 둘 중 그 키를 선언한 서비스의 것이 하나면 그것 — 선언이 가른다
    other = {**table, ("code.uses", "in:{line}"): USES_W1.replace("  읽기 1:", "    proc.other.W2.run (proc/other.py:L4) [dt-core · b] — 진입점\n  읽기 1:")}
    walk = (await run_walk(_state(), runner=_Reads(other), classes=frozenset({"W0", "W1", "W2"}), class_services={"W0": ("a",), "W1": ("a",), "W2": ("b",)},
                           declared_by={"in:{line}": ("a",)}, subscriptions={"a": ("t.raw",)}, clock=lambda: T0))["walk"]
    assert walk.hops[1].writer == "W1" and walk.stopped.startswith("키가 없다 — in:L1(쓰는 W1 [a]") and not walk.notes
    # 공유 레포의 쓰기 줄(서비스 없음)도 쓴 쪽이다 — 서비스는 인덱스의 클래스 → 서비스로(`split`), 토픽은 그 클래스 코드에서(R3-5q ①, 측정 #27 (a))
    shared = {**table, ("code.uses", "in:{line}"): USES_W1.replace("[dt-core · a] — 진입점: 이 함수(부르는 곳 없음)\n  읽기", "[dt-core] — 진입점\n  읽기")}
    walk = (await run_walk(_state(), runner=_Reads(shared), subscriptions={"a": ("t.raw",)}, **kw))["walk"]
    assert walk.hops[1].line() == "  in:L1 | W1 [a] | 없음 | t-3.e1" and walk.hops[2].key == "t.raw" and not walk.notes
    assert walk.stopped == "키가 없다 — in:L1(쓰는 W1 [a] · 구독 t.raw 범위 40~100, 남은 메시지 60)"
    # 쓰기 0줄·클래스 아닌 쓰기 줄·`code.uses` 실패는 조용히 넘기지 않고 주 한 줄(측정 #27 (b): `<PGM 키>`는 쓰기 0줄 — 인덱스가 쓴 쪽을 모른다)
    walk = (await run_walk(_state(), runner=_Reads(none), subscriptions={"a": ("t.raw",)}, **kw))["walk"]
    assert walk.notes == ["in:{line}: 인덱스에 쓰는 함수가 없다(code.uses 쓰기 줄 0) — 쓴 쪽을 채우지 않는다"]
    module = {**table, ("code.uses", "in:{line}"): "in:{line} [rediskey]\n  쓰기 1:\n    sink.writer.run (sink/writer.py:L3) [dt-core · a] — 진입점"}
    walk = (await run_walk(_state(), runner=_Reads(module), subscriptions={"a": ("t.raw",)}, **kw))["walk"]
    assert walk.notes == ["in:{line}: 쓰는 함수 1줄이 인덱스 클래스의 것이 아니다 — 쓴 쪽을 채우지 않는다"] and walk.stopped == "키가 없다 — in:L1"
    walk = (await run_walk(_state(), runner=_Reads({k: v for k, v in table.items() if k[0] != "code.uses"}), subscriptions={"a": ("t.raw",)}, **kw))["walk"]
    assert walk.notes == ["in:{line}: code.uses 실패 — 대본 없음"] and walk.stopped == "키가 없다 — in:L1"


# ── R3-5s ⑥ — 걸은 클래스의 구독 토픽 입력은 보존 범위·발행 선언으로(측정 #29 재측정 2부: `<ATR 토픽>`이 `쓴 쪽을 모른다`로 멈춤) ──


async def test_걸은_클래스의_구독_토픽_입력은_보존_범위로_읽고_쓴_쪽은_발행_선언이며_비었으면_거기서_멈춘다():
    """측정 #29 재측정 2부(평가자 10-31): ③으로 인덱스에 `[topic]` 자원이 돌아오자 걸은 클래스의 구독 토픽이 `kafka.tail` 입력 홉이 되어 `<ATR 토픽> | — | 빈 배열
    (messages)` → `쓴 쪽을 모른다 — <ATR 토픽>(값에 인덱스의 클래스 이름이 없다)`로 멈췄다 — 토픽의 값에 쓴 클래스 이름이 있을 리 없다. 요청: 토픽 홉은 값의 쓴
    쪽이 아니라 보존 범위(남은 메시지)와 발행 선언으로 — 비었으면 `구독 토픽이 비었다`(#28과 같은 멈춤). 발행 쪽으로 걷지 않는다(포인터 메시지 홉과 같다). 범위
    읽기 실패와 값으로 안 풀린 경로는 못 본 입력이다."""
    table = {("code.resources", "W0"): _res("W0", [("t.raw", "topic"), ("k:{line}", "rediskey")]),
             ("redis.get", "k:L1"): _value(rows=[{"a": 1}]), ("kafka.offsets", "t.raw"): _offsets(100, 100)}
    kw = dict(classes=frozenset({"W0"}), class_services={"W0": ("a",)}, topic_producers={"t.raw": ("col", "pub")}, clock=lambda: T0)
    runner = _Reads(table)
    walk = (await run_walk(_state(), runner=runner, **kw))["walk"]
    hop = walk.hops[1]
    assert (hop.key, hop.kind, hop.depth, hop.writer, hop.service, hop.candidates, hop.status, hop.bad, hop.parent) == (
        "t.raw", "topic", 1, "", "발행 선언: col, pub", ["col", "pub"], "비었다 — 보존 범위 100~100 · 남은 메시지 0 · 구독 W0 [a]", True, "t-1.e1")
    assert hop.line() == "  t.raw | 발행 선언: col, pub | 비었다 — 보존 범위 100~100 · 남은 메시지 0 · 구독 W0 [a] | t-3.e1"
    assert hop.basis == "W0가 구독하는 토픽 (t-2.e1) — 보존 범위, 발행 쪽은 config 선언"
    assert walk.stopped == "구독 토픽이 비었다 — t.raw(W0 [a] · 발행 선언: col, pub)" and walk.stop_at == "t-3.e1"
    assert walk.rungs == [Rung(action="kafka.tail", params={"topic": "t.raw", "limit": 5}, evidence="t-3.e1"),
                          Rung(action="code.read", params={"service": "a", "path": "x.py", "line": 1}, evidence="t-2.e1")]
    assert ("kafka.tail", "t.raw") not in runner.ran and ("code.uses", "t.raw") not in runner.ran and walk.reads == 3     # 발행 쪽으로 걷지 않는다
    # 메시지가 남아 있으면 그 홉은 나쁨이 아니고 읽은 입력이다 — 다른 입력도 정상이면 입력이 다 정상
    walk = (await run_walk(_state(), runner=_Reads({**table, ("kafka.offsets", "t.raw"): _offsets(40, 100)}), **kw))["walk"]
    assert walk.hops[1].status == "정상 — 보존 범위 40~100 · 남은 메시지 60 · 구독 W0 [a]" and not walk.hops[1].bad and walk.stopped == "입력이 다 정상 — W0"
    # 발행 선언이 없으면 우리 밖 — 후보도 없다
    walk = (await run_walk(_state(), runner=_Reads(table), **{**kw, "topic_producers": {}}))["walk"]
    assert (walk.hops[1].service, walk.hops[1].candidates) == ("발행 선언 없음(우리 밖)", [])
    assert walk.stopped == "구독 토픽이 비었다 — t.raw(W0 [a] · 발행 선언 없음(우리 밖))"
    # 범위 읽기 실패는 모르는 것 — 나쁨이 아니고 못 본 입력(다 못 봤다)
    walk = (await run_walk(_state(), runner=_Reads({k: v for k, v in table.items() if k[0] != "kafka.offsets"}), **kw))["walk"]
    assert walk.hops[1].status == "읽기 실패 — 대본 없음 · 구독 W0 [a]" and not walk.hops[1].bad
    assert walk.stopped == "입력을 다 못 봤다 — W0(읽기 실패 t.raw)"
    # 값으로 안 풀린 config 경로(`…consumer.topic.<이름>`, R3-5s ③)는 토픽이 아니다 — 주 한 줄, 읽지 않고 못 본 입력
    pathed = _Reads({**table, ("code.resources", "W0"): _res("W0", [("infra.kafka.consumer.topic.site_topic", "topic"), ("k:{line}", "rediskey")])})
    walk = (await run_walk(_state(), runner=pathed, **kw))["walk"]
    assert [h.key for h in walk.hops] == ["alarm:stats:L1", "k:L1"] and ("kafka.offsets", "infra.kafka.consumer.topic.site_topic") not in pathed.ran
    assert walk.notes == ["W0: 토픽 경로 infra.kafka.consumer.topic.site_topic의 값을 모른다(사이트 선언에서 못 바꿨다) — 읽지 않는다"]
    assert walk.stopped == "입력을 다 못 봤다 — W0(토픽 경로 infra.kafka.consumer.topic.site_topic 값 모름)"


# ── R3-5t ② — 인덱스에 쓰는 클래스가 없으면 다른 사이트의 같은 키 값이 대는 클래스로(측정 #29 3부: `<PGM>`의 주 줄 오독 → logic_bug) ──


class _Peer:
    """`peer(키, 템플릿)` 대역 — 키 → (사이트, 읽은 키, 값, 그 사이트 토픽 값 → 이 사이트 토픽 값). 셋짜리는 빈 표를 붙인다. 없는 키는 None. 던지는 키는 예외."""

    def __init__(self, table, *, raise_on=()):
        self.table, self.raise_on, self.asked = dict(table), set(raise_on), []

    async def __call__(self, key, template):
        self.asked.append((key, template))
        if key in self.raise_on:
            raise RuntimeError("peer down")
        hit = self.table.get(key)
        return hit if hit is None or len(hit) == 4 else (*hit, {})


async def test_인덱스에_쓰는_클래스가_없으면_다른_사이트의_같은_키_값이_대는_클래스를_쓴_쪽으로_채우고_출처를_칸에_적는다():
    """측정 #29 재측정 3부(평가자 10-31): `<없는 키>: 인덱스에 쓰는 함수가 없다(code.uses 쓰기 줄 0)` 주를 리드가 "쓰는 코드 누락"으로 읽어 `<PGM 케이스>` 1회차
    logic_bug `<배치 서비스>`(2-a의 유일한 틀림). 요청: 같은 키 꼬리가 다른 사이트에 있으면 그 값의 `metadata.event_type`으로 쓴 쪽을 채우고 칸에 출처(`<FCT> 값의
    event_type`)를 적어 걷기가 그 클래스의 입력(구독 토픽)까지 이어지게; 다른 사이트에도 없으면 지금 주 줄. 근본은 P1-7(레지스트리 경유 쓰기)."""
    no_writer = "in:{line} [rediskey]\n  읽기 1:\n    batch.job.W0._run (x.py:L9) [dt-core · a] — 진입점"
    table = {("code.resources", "W0"): _res("W0", [("in:{line}", "rediskey")]), ("code.resources", "W1"): _res("W1", [("t.raw", "topic")]),
             ("redis.get", "in:L1"): None, ("code.uses", "in:{line}"): no_writer, ("kafka.offsets", "t.raw"): _offsets(40, 100)}
    kw = dict(classes=frozenset({"W0", "W1"}), class_services={"W0": ("a",), "W1": ("a",)}, declared_by={"in:{line}": ("a",)}, clock=lambda: T0)
    peer = _Peer({"in:L1": ("sevt", "in:L1", _value(record=[], metadata={"event_type": "W1"}))})
    runner = _Reads(table)
    walk = (await run_walk(_state(), runner=runner, peer=peer, **kw))["walk"]
    assert peer.asked == [("in:L1", "in:{line}")]
    assert walk.hops[1].line() == "  in:L1 | W1 [a · sevt 값의 metadata.event_type] | 없음 | t-3.e1" and walk.hops[1].candidates == ["a"]
    assert walk.hops[1].basis == "W0가 읽는 자원 (t-2.e1) · 쓴 쪽은 sevt의 같은 키 값(metadata.event_type)에서 — 인덱스 쓰기 줄 0(t-4.e1)"
    assert walk.notes == ["in:{line}: 인덱스에 쓰는 함수가 없다(code.uses 쓰기 줄 0) — 쓴 쪽은 sevt의 같은 키 in:L1 값의 metadata.event_type에서 채웠다: W1"]
    # 그다음은 전처럼 그 클래스의 구독 토픽까지(R3-5p ①-c) — 멈춤과 칸도 같다
    assert walk.hops[2].line() == "  t.raw | 발행 선언 없음(우리 밖) | 정상 — 보존 범위 40~100 · 남은 메시지 60 · 구독 W1 [a · sevt 값의 metadata.event_type] | t-6.e1"
    assert walk.stopped == "키가 없다 — in:L1(쓰는 W1 [a · sevt 값의 metadata.event_type] · 구독 t.raw 범위 40~100, 남은 메시지 60)"
    assert walk.rungs[0] == Rung(action="code.read", params={"service": "a", "path": "x.py", "line": 1}, evidence="t-5.e1") and walk.reads == 5
    # 같은 키가 없어 같은 템플릿의 다른 키를 읽었으면 그 키를 적는다
    sibling = _Peer({"in:L1": ("suwon", "in:L7", _value(metadata={"event_type": "W1"}))})
    walk = (await run_walk(_state(), runner=_Reads(table), peer=sibling, **kw))["walk"]
    assert walk.notes == ["in:{line}: 인덱스에 쓰는 함수가 없다(code.uses 쓰기 줄 0) — 쓴 쪽은 suwon의 같은 키 in:L7 값의 metadata.event_type에서 채웠다: W1"]
    # 다른 사이트에도 없거나(None), 값이 인덱스 클래스를 안 대거나, 다른 사이트 읽기가 던지면 — 쓴 쪽을 채우지 않고 주 줄에 **그 까닭**(R3-5u ① (4): 안 물은
    # 키의 주가 "어디에도 없음"과 같았다)
    for peer_, reason in ((_Peer({}), "다른 사이트에도 없다"),
                          (_Peer({"in:L1": ("sevt", "in:L1", _value(metadata={"event_type": "refresh-job"}))}), "sevt의 같은 키 in:L1 값이 대는 이름은 인덱스 클래스가 아니다"),
                          (_Peer({}, raise_on={"in:L1"}), "다른 사이트 읽기 실패")):
        walk = (await run_walk(_state(), runner=_Reads(table), peer=peer_, **kw))["walk"]
        assert len(walk.hops) == 2 and walk.stopped == "키가 없다 — in:L1" and walk.hops[1].writer == ""
        assert walk.notes == [f"in:{{line}}: 인덱스에 쓰는 함수가 없다(code.uses 쓰기 줄 0) — {reason} — 쓴 쪽을 채우지 않는다"]
    # peer가 없으면(대본·사이트 하나) 전과 같다; 인덱스에 쓰는 클래스가 있으면 다른 사이트를 묻지 않는다
    walk = (await run_walk(_state(), runner=_Reads(table), **kw))["walk"]
    assert walk.stopped == "키가 없다 — in:L1"
    quiet = _Peer({"in:L1": ("sevt", "in:L1", _value(metadata={"event_type": "W1"}))})
    walk = (await run_walk(_state(), runner=_Reads({**table, ("code.uses", "in:{line}"): USES_W1}), peer=quiet, **kw))["walk"]
    assert quiet.asked == [] and walk.hops[1].line() == "  in:L1 | W1 [a] | 없음 | t-3.e1"


# ── R3-5u ① — 채운 쓴 쪽의 코드에 구독 토픽이 없으면 다른 사이트 값의 source.topic을 이 사이트 이름으로(측정 #30 재측정: `<PGM>` 0/3) ──


async def test_채운_쓴_쪽의_코드에_구독_토픽이_없으면_다른_사이트_값의_source_topic을_이_사이트_이름으로_바꿔_입력_토픽_홉으로_잇는다():
    """측정 #30 재측정(평가자 11-02): `<PGM 케이스>` 0/3 — 채운 쓴 쪽 `<PGM 클래스>`의 입력 토픽을 못 이어(`구독 토픽 없음`) 판정이 `<처리 서비스>`를 탓했다. 요청:
    다른 사이트 값의 `metadata.source.topic`(그 사이트 이름)을 ④처럼 이 사이트 이름으로 다시 만들어 그 클래스의 입력 토픽 홉(보존 범위, 발행 선언)으로; 값에
    source가 없으면 지금 멈춤 그대로. (4) 읽기 상한으로 다른 사이트를 안 물었으면 그 까닭을 주에 — "어디에도 없음"과 다르다."""
    no_writer = "in:{line} [rediskey]\n  읽기 1:\n    batch.job.W0._run (x.py:L9) [dt-core · a] — 진입점"
    value = _value(metadata={"event_type": "W1", "source": {"topic": "sevt.raw", "partition": 0, "offset": 3}})
    table = {("code.resources", "W0"): _res("W0", [("in:{line}", "rediskey")]),
             ("code.resources", "W1"): "W1 (y.py:L1) [dt-core · a]\n  읽거나 쓰는 자원이 인덱스에 없다 — 메서드 1개",
             ("redis.get", "in:L1"): None, ("code.uses", "in:{line}"): no_writer, ("kafka.offsets", "t.raw"): _offsets(40, 100)}
    kw = dict(classes=frozenset({"W0", "W1"}), class_services={"W0": ("a",), "W1": ("a",)}, declared_by={"in:{line}": ("a",)}, clock=lambda: T0)
    peer = _Peer({"in:L1": ("sevt", "sevt:in:L1", value, {"sevt.raw": "t.raw", "sevt.main": "t.main"})})
    runner = _Reads(table)
    walk = (await run_walk(_state(), runner=runner, peer=peer, topic_producers={"t.raw": ("col",)}, **kw))["walk"]
    assert walk.hops[2].line() == "  t.raw | 발행 선언: col | 정상 — 보존 범위 40~100 · 남은 메시지 60 · 구독 W1 [a · sevt 값의 metadata.event_type] | t-6.e1"
    assert walk.hops[2].basis == ("W1가 읽는 토픽(sevt 값의 metadata.source.topic sevt.raw, 이 사이트 이름으로) — in:{line}을 쓰는 클래스의 메시지 입력 (t-3.e1)"
                                  " · 발행 쪽은 config 선언")
    assert walk.notes == ["in:{line}: 인덱스에 쓰는 함수가 없다(code.uses 쓰기 줄 0) — 쓴 쪽은 sevt의 같은 키 sevt:in:L1 값의 metadata.event_type에서 채웠다: W1",
                          "W1: 클래스 코드에 구독 토픽이 없다 — sevt 값의 source.topic sevt.raw을 이 사이트 이름 t.raw으로 이었다"]
    assert walk.stopped == "키가 없다 — in:L1(쓰는 W1 [a · sevt 값의 metadata.event_type] · 구독 t.raw 범위 40~100, 남은 메시지 60)"
    assert ("kafka.offsets", "t.raw") in runner.ran and walk.rungs[0] == Rung(action="code.read", params={"service": "a", "path": "y.py", "line": 1}, evidence="t-5.e1")
    # 비었으면 거기서 멈춘다 — 다른 토픽 홉과 같은 멈춤(발행 선언 없으면 우리 밖)
    walk = (await run_walk(_state(), runner=_Reads({**table, ("kafka.offsets", "t.raw"): _offsets(100, 100)}), peer=peer, **kw))["walk"]
    assert walk.stopped == "구독 토픽이 비었다 — t.raw(W1 [a · sevt 값의 metadata.event_type] · 발행 선언 없음(우리 밖))"
    # 코드에 구독 토픽이 있으면 값의 source.topic은 안 쓴다 — 전처럼 코드의 것
    coded = {**table, ("code.resources", "W1"): _res("W1", [("t.main", "topic")]), ("kafka.offsets", "t.main"): _offsets(40, 100)}
    walk = (await run_walk(_state(), runner=_Reads(coded), peer=peer, **kw))["walk"]
    assert [h.key for h in walk.hops[2:]] == ["t.main"] and not [n for n in walk.notes if "source.topic" in n]
    # 이름으로 못 바꾸면(그 사이트 토픽이 이름 목록에 없음) 주 한 줄, 멈춤은 전처럼 `구독 토픽 없음`
    unknown = _Peer({"in:L1": ("sevt", "sevt:in:L1", value, {})})
    walk = (await run_walk(_state(), runner=_Reads(table), peer=unknown, **kw))["walk"]
    assert walk.notes[-1] == "W1: sevt 값의 source.topic sevt.raw을 이 사이트 이름으로 못 바꿨다(이름 목록에 없음) — 읽지 않는다"
    assert walk.stopped == "키가 없다 — in:L1(쓰는 W1 [a · sevt 값의 metadata.event_type] · 구독 토픽 없음(클래스 코드 · 서비스 선언 0개))"
    # 값에 source가 없으면 지금 멈춤 그대로
    plain = _Peer({"in:L1": ("sevt", "sevt:in:L1", _value(metadata={"event_type": "W1"}), {"sevt.raw": "t.raw"})})
    walk = (await run_walk(_state(), runner=_Reads(table), peer=plain, **kw))["walk"]
    assert walk.stopped.endswith("구독 토픽 없음(클래스 코드 · 서비스 선언 0개))")
    assert walk.notes[-1].startswith("W1: 클래스 코드에 구독 토픽이 없다(code.resources 읽기에 [topic] 0줄)")
    # (4) 읽기 상한에 걸려 다른 사이트를 안 물었으면 그 까닭이 주에 — 자원 1 + 정상 입력 13 뒤의 없는 키(15번째 읽기) → code.uses 뒤엔 상한
    many = [(f"n{i}:{{line}}", "rediskey") for i in range(13)] + [("in:{line}", "rediskey")]
    capped = {**table, ("code.resources", "W0"): _res("W0", many), **{("redis.get", f"n{i}:L1"): _value(rows=[{"a": 1}]) for i in range(13)}}
    walk = (await run_walk(_state(), runner=_Reads(capped), peer=peer, **kw))["walk"]
    assert walk.notes == ["in:{line}: 인덱스에 쓰는 함수가 없다(code.uses 쓰기 줄 0) — 다른 사이트 값은 안 물었다(읽기·시간 상한) — 쓴 쪽을 채우지 않는다"]
    assert walk.stopped == "키가 없다 — in:L1"


# ── R3-5v ② — 다른 사이트 값이 대는 쓴 쪽은 이 사이트에서 그 파이프라인이 돌 때만 ──

async def test_다른_사이트_값이_대는_쓴_쪽은_이_사이트에서_그_파이프라인이_돌_때만_채우고_아니면_그_사실을_주에_적는다():
    """검토 회신(11-03) 3: `<포장 계획 클래스>`는 두 사이트에만 켜져 있는데 이 사이트 키의 쓴 쪽으로 채워 토픽까지 이었다. 채우기 전에 이 사이트에서 그
    파이프라인이 도는지(`pipeline_here` — 병합 config의 켜짐, GBM 층에서만 켜졌으면 배포 커밋의 클래스 정의) 본다. 안 돌면 그 사실을 주에 적고 안 채운다(전처럼
    `키가 없다`). 확인이 던져도 채우지 않는다 — 모르는 것을 사실로 쓰지 않는다."""
    no_writer = "in:{line} [rediskey]\n  읽기 1:\n    batch.job.W0._run (x.py:L9) [dt-core · a] — 진입점"
    table = {("code.resources", "W0"): _res("W0", [("in:{line}", "rediskey")]), ("code.resources", "W1"): _res("W1", [("t.raw", "topic")]),
             ("redis.get", "in:L1"): None, ("code.uses", "in:{line}"): no_writer, ("kafka.offsets", "t.raw"): _offsets(40, 100)}
    kw = dict(classes=frozenset({"W0", "W1"}), class_services={"W0": ("a",), "W1": ("a",)}, declared_by={"in:{line}": ("a",)}, clock=lambda: T0)
    peer = _Peer({"in:L1": ("sevt", "in:L1", _value(record=[], metadata={"event_type": "W1"}))})
    asked = []

    async def runs(name):
        asked.append(name)
        return ""

    walk = (await run_walk(_state(), runner=_Reads(table), peer=peer, pipeline_here=runs, **kw))["walk"]
    assert asked == ["W1"] and walk.hops[1].writer == "W1" and walk.hops[2].key == "t.raw"          # 돌면 전처럼 채우고 그 구독 토픽까지

    async def off(name):
        return f"이 사이트 config에서 {name} 파이프라인이 꺼져 있다(pipelines.w1.enabled=false)"

    async def boom(name):
        raise RuntimeError("git down")

    for here, why in ((off, "이 사이트 config에서 W1 파이프라인이 꺼져 있다(pipelines.w1.enabled=false)"),
                      (boom, "이 사이트에서 도는지 확인하지 못했다(RuntimeError)")):
        walk = (await run_walk(_state(), runner=_Reads(table), peer=peer, pipeline_here=here, **kw))["walk"]
        assert len(walk.hops) == 2 and walk.stopped == "키가 없다 — in:L1" and walk.hops[1].writer == ""
        assert walk.notes == [f"in:{{line}}: 인덱스에 쓰는 함수가 없다(code.uses 쓰기 줄 0) — sevt의 같은 키 in:L1 값이 대는 W1 — {why} — 쓴 쪽을 채우지 않는다"]


# ── R3-5w ② — 라우터가 유형별로 나눠 보내는 토픽은 남은 메시지가 있어도 정상이 아니라 모름 ──

async def test_라우터가_유형별로_나눠_보내는_토픽은_남은_메시지가_있어도_정상이_아니라_모름이다():
    """측정 #31 a: `<원천 토픽>`의 `정상 — … 남은 메시지 10만`은 그 클래스 유형의 메시지가 오는지를 말하지 않는다 — 판정이 그 줄을 근거로 `<처리 서비스>`를
    탓했다. 구독 클래스가 라우터 유형표를 거쳐 받으면(`routed(클래스)`) 그 토픽 행은 `모름 — 유형 <N>개가 섞인 토픽 — …`이고 나쁨도 정상도 아니다 — 걸은
    클래스면 그 입력을 못 본 것(`입력이 다 정상`이라 쓰지 않는다), 없는 키의 쓴 쪽이면 멈춤 꼬리에 그 사실. 비었으면 어느 유형도 안 왔으니 그대로 나쁨.
    확인이 던지면 모르는 것이다 — 정상이라 쓰지 않는다."""
    mixed = "유형 3개가 섞인 토픽 — COLOR 유형의 메시지 수는 세지 않았다"

    async def routed(name):
        return mixed if name in ("W0", "W1") else ""

    async def boom(name):
        raise RuntimeError("git down")

    # 걸은 클래스의 구독 토픽(R3-5s ⑥의 길)
    table = {("code.resources", "W0"): _res("W0", [("t.raw", "topic"), ("k:{line}", "rediskey")]),
             ("redis.get", "k:L1"): _value(rows=[{"a": 1}]), ("kafka.offsets", "t.raw"): _offsets(40, 100)}
    kw = dict(classes=frozenset({"W0"}), class_services={"W0": ("a",)}, topic_producers={"t.raw": ("col", "pub")}, clock=lambda: T0)
    walk = (await run_walk(_state(), runner=_Reads(table), routed=routed, **kw))["walk"]
    assert walk.hops[1].status == f"모름 — {mixed} · 보존 범위 40~100 · 남은 메시지 60 · 구독 W0 [a]" and not walk.hops[1].bad
    assert walk.stopped == "입력을 다 못 봤다 — W0(t.raw 유형별 메시지 수 모름)"
    walk = (await run_walk(_state(), runner=_Reads(table), routed=boom, **kw))["walk"]
    assert walk.hops[1].status.startswith("모름 — 라우터 유형표를 확인하지 못했다(RuntimeError) · 보존 범위 40~100")
    walk = (await run_walk(_state(), runner=_Reads({**table, ("kafka.offsets", "t.raw"): _offsets(100, 100)}), routed=routed, **kw))["walk"]
    assert walk.hops[1].status == "비었다 — 보존 범위 100~100 · 남은 메시지 0 · 구독 W0 [a]" and walk.hops[1].bad     # 비었으면 그대로 나쁨
    walk = (await run_walk(_state(), runner=_Reads(table), **kw))["walk"]
    assert walk.hops[1].status.startswith("정상 — ") and walk.stopped == "입력이 다 정상 — W0"                  # 확인이 없으면 전처럼
    # 없는 키의 쓴 쪽(다른 사이트 값이 댄 W1)의 구독 토픽
    no_writer = "in:{line} [rediskey]\n  읽기 1:\n    batch.job.W0._run (x.py:L9) [dt-core · a] — 진입점"
    table = {("code.resources", "W0"): _res("W0", [("in:{line}", "rediskey")]), ("code.resources", "W1"): _res("W1", [("t.raw", "topic")]),
             ("redis.get", "in:L1"): None, ("code.uses", "in:{line}"): no_writer, ("kafka.offsets", "t.raw"): _offsets(40, 100)}
    kw = dict(classes=frozenset({"W0", "W1"}), class_services={"W0": ("a",), "W1": ("a",)}, declared_by={"in:{line}": ("a",)}, clock=lambda: T0)
    peer = _Peer({"in:L1": ("sevt", "in:L1", _value(record=[], metadata={"event_type": "W1"}))})
    walk = (await run_walk(_state(), runner=_Reads(table), peer=peer, routed=routed, **kw))["walk"]
    topic = walk.hops[2]
    assert topic.key == "t.raw" and topic.status.startswith(f"모름 — {mixed} · 보존 범위 40~100 · 남은 메시지 60 · 구독 W1 [") and not topic.bad
    assert walk.stopped.startswith("키가 없다 — in:L1(쓰는 W1 [") and walk.stopped.endswith(f"구독 t.raw 범위 40~100, 남은 메시지 60 — {mixed})")



# ── R3-5y ③ — 유형 세기 결과의 문장 ──

def test_유형_세기_문장은_0건_전부_0건_일부_k건_멈춤_유형_칸_없음을_가르고_센_창의_오프셋과_시각을_붙인다():
    """측정 #32 회신의 답 2(1)(2): 0건이고 보존 범위 전부 → 비었다(나쁨), 0건이고 일부(N건 창) → 비었다 + 센 범위(그 앞은 안 셌다, 나쁨), k건 → 정상 + 가장 최근 그
    유형 메시지, 시간 상한·빈 응답·실패 → 모름. 유형 칸이 든 메시지가 0건이면 모름(선언한 칸 이름이 틀렸을 때 "그 유형이 없다"가 되지 않게). 측정 #33 1: 창은
    **모든 갈래**(멈춤 포함 — 멈춘 문장에 창이 없었다)에 센 범위(조각 그대로)·첫·마지막 메시지 시각, 그리고 마지막 메시지가 부른 시각보다 얼마나 전인지 — 작은 메시지
    사이트의 "최근 456건(01:34~01:53)"은 부른 시각보다 13시간 전이었다. 창은 "최근"이 아니라 `끝 n건`(전부면 `보존 범위 전부 n건`)."""
    from src.application.runner_probe import type_count_status

    span = "2026-11-04T01:00:00+09:00~2026-11-04T09:00:00+09:00, 마지막 메시지는 부른 시각보다 13시간 전"

    def data(**over):
        base = {"field": "meta.kind", "values": ["7"], "types": ["COLOR"], "counted": 6, "with_field": 6, "matched": 0, "whole": False, "stopped": "",
                "first_at": "2026-11-04T01:00:00+09:00", "last_at": "2026-11-04T09:00:00+09:00", "latest": None, "called_at": "2026-11-04T22:00:00+09:00",
                "partitions": [{"partition": 0, "begin": 0, "end": 10, "spans": [[4, 10]], "counted": 6, "with_field": 6, "matched": 0}]}
        return {**base, **over}

    latest = {"partition": 0, "offset": 8, "at": "2026-11-04T08:00:00+09:00"}
    assert type_count_status(data(whole=True, counted=10, partitions=[{"partition": 0, "begin": 0, "end": 10, "spans": [[0, 10]]}]), "") == (
        f"비었다 — COLOR 0건, 보존 범위 0~10 전부(10건, {span})", True, "COLOR 0건(보존 범위 전부 10건)")
    assert type_count_status(data(), "") == (f"비었다 — COLOR 0건, 끝 6건(오프셋 4~10, {span})만 셌다 — 그 앞은 안 셌다", True, "COLOR 0건(끝 6건만)")
    assert type_count_status(data(matched=2, latest=latest), "") == (
        f"정상 — COLOR 2건, 끝 6건(오프셋 4~10, {span}) 중, 가장 최근 그 유형 메시지 오프셋 8, 시각 2026-11-04T08:00:00+09:00", False, "COLOR 2건/6건")
    assert type_count_status(data(matched=2, latest=latest, whole=True), "")[0].startswith(f"정상 — COLOR 2건, 보존 범위 전부 6건(오프셋 4~10, {span}) 중, ")
    # 멈춤도 창을 붙인다 — 조각이 둘이면 그대로
    cut = data(stopped="시간 상한 8초", counted=9, partitions=[{"partition": 0, "begin": 0, "end": 100, "spans": [[95, 100], [85, 89]]}])
    assert type_count_status(cut, "") == (f"모름 — COLOR 세다 멈춤(끝 9건까지 0건 — 오프셋 95~100·85~89, {span} · 시간 상한 8초)", False,
                                         "COLOR 세다 멈춤(끝 9건까지 0건)")
    none = data(stopped="시간 상한 0초", counted=0, first_at=None, last_at=None, partitions=[{"partition": 0, "begin": 0, "end": 100, "spans": []}])
    assert type_count_status(none, "")[0] == "모름 — COLOR 세다 멈춤(끝 0건까지 0건 — 센 메시지 없음 · 시간 상한 0초)"
    assert type_count_status(None, "BrokerError: down") == ("모름 — 유형 세기 실패 — BrokerError: down", False, "유형 세기 실패")
    assert type_count_status(data(with_field=0), "")[:2] == (f"모름 — 유형 칸 meta.kind이 든 메시지 0건(끝 6건, 오프셋 4~10, {span}) — 선언을 확인", False)
    two = data(matched=1, latest={"partition": 1, "offset": 55, "at": None},
               partitions=[{"partition": 0, "begin": 0, "end": 10, "spans": [[4, 10]]}, {"partition": 1, "begin": 50, "end": 60, "spans": [[54, 60]]}])
    assert type_count_status(two, "")[0].startswith("정상 — COLOR 1건, 끝 6건(p0 4~10, p1 54~60, ") and "파티션 1 오프셋 55" in type_count_status(two, "")[0]
    # 얼마나 전 — 분·일
    assert "마지막 메시지는 부른 시각보다 30분 전" in type_count_status(data(called_at="2026-11-04T09:30:00+09:00"), "")[0]
    assert "마지막 메시지는 부른 시각보다 3일 전" in type_count_status(data(called_at="2026-11-07T10:00:00+09:00"), "")[0]
    # 이전 녹화의 모양(`from`·`to`)도 읽는다
    old = data(partitions=[{"partition": 0, "begin": 0, "end": 10, "from": 4, "to": 10}])
    assert type_count_status(old, "")[0].startswith("비었다 — COLOR 0건, 끝 6건(오프셋 4~10, ")


# ── R3-5y ④ — 걷기의 유형 세기: 섞인 토픽 행에서만, 0건이면 나쁨으로 멈춤, tail 칸 바꿈·비움 ──

def _counted(matched, **over):
    """`kafka.count_type`의 원본(실행기가 `types`를 얹은 꼴) — 보존 범위 40~100을 전부 셌다."""
    return {"topic": "t.raw", "field": "meta.kind", "values": ["7"], "types": ["COLOR"], "max_messages": 20000, "max_seconds": 8.0,
            "counted": 60, "with_field": 60, "matched": matched, "whole": True, "stopped": "",
            "first_at": "2026-11-04T01:00:00+09:00", "last_at": "2026-11-04T09:00:00+09:00",
            "latest": {"partition": 0, "offset": 90, "at": "2026-11-04T08:00:00+09:00"} if matched else None,
            "partitions": [{"partition": 0, "begin": 40, "end": 100, "from": 40, "to": 100, "counted": 60, "with_field": 60, "matched": matched}], **over}


_SPAN = "2026-11-04T01:00:00+09:00~2026-11-04T09:00:00+09:00"


async def test_걸은_클래스의_섞인_구독_토픽은_그_클래스의_유형만_세고_0건이면_그_유형이_없다로_멈추며_tail_칸이_없다():
    """측정 #32 회신의 답 2 — 걷기 동결의 예외(사람 승인): 라우터가 유형별로 나눠 보내는 토픽 행(R3-5w ②)에서만 그 클래스의 유형을 센다. 인자는 토픽과 클래스뿐
    (`kafka.count_type {topic, class}` — 값·상한은 실행기가 푼다). 그 행의 상태가 센 문장이 되고 증거도 센 결과다. 0건이면 나쁨이고 멈춤은 `구독 토픽에 그 유형이
    없다`(토픽은 비지 않았다 — `구독 토픽이 비었다`와 다르다). 셌으니 그 토픽의 tail 칸은 없다. k건이면 정상 — 그 입력을 본 것이다. 세다 멈췄으면 여전히 모름.
    세기가 꺼졌으면(유형 칸 선언 없음 — `count_types` 없음) 전처럼 세지 않는다."""
    mixed = "유형 3개가 섞인 토픽 — COLOR 유형의 메시지 수는 세지 않았다"

    async def routed(name):
        return mixed if name == "W0" else ""

    table = {("code.resources", "W0"): _res("W0", [("t.raw", "topic"), ("k:{line}", "rediskey")]),
             ("redis.get", "k:L1"): _value(rows=[{"a": 1}]), ("kafka.offsets", "t.raw"): _offsets(40, 100), ("kafka.count_type", "t.raw"): _counted(0)}
    kw = dict(classes=frozenset({"W0"}), class_services={"W0": ("a",)}, topic_producers={"t.raw": ("col", "pub")}, routed=routed, clock=lambda: T0)
    runner = _Reads(table)
    walk = (await run_walk(_state(), runner=runner, count_types=True, **kw))["walk"]
    row = walk.hops[1]
    assert row.status == f"비었다 — COLOR 0건, 보존 범위 40~100 전부(60건, {_SPAN}) · 구독 W0 [a]" and row.bad
    assert ("kafka.count_type", {"topic": "t.raw", "class": "W0"}) in runner.params                      # 인자는 토픽과 클래스뿐
    assert runner.raw(row.evidence_id)["types"] == ["COLOR"] and "그 클래스의 유형만 셌다" in row.basis       # 행의 증거는 센 결과
    assert walk.stopped == "구독 토픽에 그 유형이 없다 — t.raw(COLOR 0건(보존 범위 전부 60건) · W0 [a] · 발행 선언: col, pub)"
    assert walk.rungs and all(r.action != "kafka.tail" for r in walk.rungs)                               # 셌다 — tail 칸이 없다
    assert walk.counts == 1 and "(유형 세기 1번 " in walk.lines()[0]
    made = await run_walk(_state(), runner=_Reads(table), count_types=True, **kw)
    assert [t.walked for t in made["plan_tasks"] if t.action == "kafka.count_type"] == [True]                # 걷기가 낸 읽기다 — 리드가 같은 인자로 내면 중복
    walk = (await run_walk(_state(), runner=_Reads({**table, ("kafka.count_type", "t.raw"): _counted(3)}), count_types=True, **kw))["walk"]
    assert walk.hops[1].status == (f"정상 — COLOR 3건, 보존 범위 전부 60건(오프셋 40~100, {_SPAN}) 중, 가장 최근 그 유형 메시지 오프셋 90, 시각 2026-11-04T08:00:00+09:00"
                                   " · 구독 W0 [a]") and not walk.hops[1].bad
    assert walk.stopped == "입력이 다 정상 — W0"                                                           # 그 클래스의 입력을 봤다
    stopped = _counted(0, whole=False, counted=30, stopped="시간 상한 8초")
    walk = (await run_walk(_state(), runner=_Reads({**table, ("kafka.count_type", "t.raw"): stopped}), count_types=True, **kw))["walk"]
    assert walk.hops[1].status == f"모름 — COLOR 세다 멈춤(끝 30건까지 0건 — 오프셋 40~100, {_SPAN} · 시간 상한 8초) · 구독 W0 [a]" and not walk.hops[1].bad
    assert walk.stopped == "입력을 다 못 봤다 — W0(t.raw COLOR 세다 멈춤(끝 30건까지 0건))"
    runner = _Reads(table)
    walk = (await run_walk(_state(), runner=runner, **kw))["walk"]                                         # 세기가 꺼졌다 — 전처럼
    assert walk.hops[1].status == f"모름 — {mixed} · 보존 범위 40~100 · 남은 메시지 60 · 구독 W0 [a]" and "kafka.count_type" not in [a for a, _ in runner.ran]
    assert walk.counts == 0 and "유형 세기" not in walk.lines()[0]


async def test_걷기는_섞인_행을_걷기가_끝난_뒤_멈출_자리에서만_세고_읽기_수와_시간_상한_밖이며_센_초는_머리줄에_따로_적는다():
    """측정 #33 1: 걷기 중에 세면 읽기 하나를 써 한 사이트 걷기가 한 홉 짧아졌다. 표본 상한(기본 20초)이 들면 걷기 30초 안에서는 돌 수 없다. 그래서 세기는 걷기가
    끝난 뒤, 멈출 자리(그 홉에서 나간 섞인 행)에서만 한다(R3-5z ③) — 읽기 수·시간 상한 밖, 자기 상한(T + 표본 상한)만. 멈출 자리 밖의 섞인 행은 안 센다. 센 초는 머리줄에
    따로 적는다(`(유형 세기 n번 s초)`)."""
    mixed = "유형 3개가 섞인 토픽 — COLOR 유형의 메시지 수는 세지 않았다"

    async def routed(name):
        return mixed

    class Late:
        def __init__(self):
            self.n = 0

        def __call__(self):
            self.n += 1
            return T0 if self.n == 1 else T0 + timedelta(seconds=25)

    table = {("code.resources", "W0"): _res("W0", [("t.raw", "topic")]), ("kafka.offsets", "t.raw"): _offsets(40, 100),
             ("kafka.count_type", "t.raw"): _counted(3)}
    kw = dict(classes=frozenset({"W0"}), class_services={"W0": ("a",)}, routed=routed)
    walk = (await run_walk(_state(), runner=_Reads(table), count_types=True, clock=Late(), **kw))["walk"]
    assert walk.counts == 1 and walk.stopped == "입력이 다 정상 — W0"                                     # 걷기가 25초를 써도 센다 — 30초 상한 밖

    class Ticking:
        def __init__(self):
            self.t = 0.0

        def __call__(self):
            return T0 + timedelta(seconds=self.t)

    class Slow(_Reads):
        def __init__(self, table, clock):
            super().__init__(table)
            self.clock = clock

        async def run(self, task, *, case):
            self.clock.t += 3.0 if task.action == "kafka.count_type" else 1.0
            return await super().run(task, case=case)

    clock = Ticking()
    walk = (await run_walk(_state(), runner=Slow(table, clock), count_types=True, clock=clock, **kw))["walk"]
    assert (walk.reads, walk.counts, walk.count_seconds) == (2, 1, 3.0) and walk.lines()[0].startswith(
        f"걷기(코드가 상류를 걸었다): 홉 2 · 읽기 2 · {walk.seconds:.1f}초(유형 세기 1번 3.0초) — 멈춤: ")            # 읽기 수에 안 든다
    # 멈출 자리 밖의 섞인 행은 안 센다 — 멈춘 자리는 형제 입력 k:L1(없음)이다
    elsewhere = {**table, ("code.resources", "W0"): _res("W0", [("t.raw", "topic"), ("k:{line}", "rediskey")]), ("redis.get", "k:L1"): None}
    runner = _Reads(elsewhere)
    walk = (await run_walk(_state(), runner=runner, count_types=True, clock=lambda: T0, **kw))["walk"]
    assert "kafka.count_type" not in [a for a, _ in runner.ran] and walk.counts == 0 and walk.stop_at != walk.hops[0].evidence_id
    assert next(h for h in walk.hops if h.key == "t.raw").status.startswith(f"모름 — {mixed}")


async def test_없는_키를_쓰는_클래스의_섞인_구독_토픽도_세고_셌으면_tail_칸을_비우며_안_셌으면_tail_대신_세기_칸이다():
    """측정 #32 회신의 답 2(4): 섞인 토픽 행 뒤 사다리 칸 `kafka.tail`이 리드의 tail 반복을 부추겼다 — 셌으면 그 칸을 비우고, 셀 수 있었는데 상한으로 못 셌으면
    `kafka.count_type {topic, class}`로 바꾼다(R3-5z ③ 뒤로는 멈출 자리에서 셀 수의 상한 밖이었던 행). 세기가 꺼졌으면(유형 칸 선언 없음) 전처럼 tail — 리드가 내도 셀 칸 이름을 몰라 못 센다. 멈춤 꼬리의 토막도 센 결과다.
    0건이면 그 토픽 행이 나쁨이고 멈춤은 `구독 토픽에 그 유형이 없다`(칸은 그 클래스 본문)."""
    mixed = "유형 3개가 섞인 토픽 — COLOR 유형의 메시지 수는 세지 않았다"

    async def routed(name):
        return mixed if name == "W1" else ""

    no_writer = "in:{line} [rediskey]\n  읽기 1:\n    batch.job.W0._run (x.py:L9) [dt-core · a] — 진입점"
    table = {("code.resources", "W0"): _res("W0", [("in:{line}", "rediskey")]), ("code.resources", "W1"): _res("W1", [("t.raw", "topic")]),
             ("redis.get", "in:L1"): None, ("code.uses", "in:{line}"): no_writer, ("kafka.offsets", "t.raw"): _offsets(40, 100),
             ("kafka.count_type", "t.raw"): _counted(2)}
    kw = dict(classes=frozenset({"W0", "W1"}), class_services={"W0": ("a",), "W1": ("a",)}, declared_by={"in:{line}": ("a",)}, routed=routed)
    peer = _Peer({"in:L1": ("sevt", "in:L1", _value(record=[], metadata={"event_type": "W1"}))})
    runner = _Reads(table)
    walk = (await run_walk(_state(), runner=runner, peer=peer, count_types=True, clock=lambda: T0, **kw))["walk"]
    assert ("kafka.count_type", {"topic": "t.raw", "class": "W1"}) in runner.params
    topic = walk.hops[2]
    assert topic.status.startswith(f"정상 — COLOR 2건, 보존 범위 전부 60건(오프셋 40~100, {_SPAN}) 중, ") and topic.status.endswith(" · 구독 W1 [a · sevt 값의 metadata.event_type]")
    assert walk.stopped.startswith("키가 없다 — in:L1(쓰는 W1 [") and walk.stopped.endswith(" · 구독 t.raw COLOR 2건/60건)")
    assert walk.rungs and all(r.action not in ("kafka.tail", "kafka.count_type") for r in walk.rungs)       # 셌다 — 그 토픽 칸이 없다
    walk = (await run_walk(_state(), runner=_Reads({**table, ("kafka.count_type", "t.raw"): _counted(0)}), peer=peer, count_types=True,
                           clock=lambda: T0, **kw))["walk"]
    assert walk.hops[2].bad and walk.stop_at == walk.hops[2].evidence_id
    assert walk.stopped.startswith("구독 토픽에 그 유형이 없다 — t.raw(COLOR 0건(보존 범위 전부 60건) · W1 [") and walk.stopped.endswith(" · 발행 선언 없음(우리 밖))")
    assert [r.action for r in walk.rungs] == ["code.read"]                                                  # 그 클래스 본문만

    # 멈출 자리의 섞인 행은 많아야 둘만 센다(세기 한 번이 T + 표본 상한까지) — 안 센 행은 tail 칸 대신 세기 칸
    three = {**table, ("code.resources", "W1"): _res("W1", [("t.raw", "topic"), ("t.b", "topic"), ("t.c", "topic")]),
             ("kafka.offsets", "t.b"): _offsets(40, 100), ("kafka.offsets", "t.c"): _offsets(40, 100),
             ("kafka.count_type", "t.b"): _counted(2), ("kafka.count_type", "t.c"): _counted(2)}
    runner = _Reads(three)
    walk = (await run_walk(_state(), runner=runner, peer=peer, count_types=True, clock=lambda: T0, **kw))["walk"]
    assert [n for a, n in runner.ran if a == "kafka.count_type"] == ["t.b", "t.c"] and walk.counts == 2
    assert walk.stopped.endswith(f"구독 t.raw 범위 40~100, 남은 메시지 60 — {mixed})")
    assert ("kafka.count_type", {"topic": "t.raw", "class": "W1"}) in [(r.action, dict(r.params)) for r in walk.rungs]
    assert [r.params.get("topic") for r in walk.rungs if r.action.startswith("kafka.")] == ["t.raw"]          # 센 둘은 칸이 없다, 안 센 하나는 세기 칸
    walk = (await run_walk(_state(), runner=_Reads(table), peer=peer, clock=lambda: T0, **kw))["walk"]       # 세기가 꺼졌다 — 전처럼 tail
    assert ("kafka.tail", {"topic": "t.raw", "limit": 5}) in [(r.action, dict(r.params)) for r in walk.rungs]


# ── R3-5z ② — 유형 세기 시각 표본의 문장 ──

def test_유형_세기_문장은_끝_창과_표본이_전부_0건이면_비었다_표본이고_표본에서_보면_마지막으로_본_창을_적는다():
    """측정 #33 회신의 답 1(나): 끝 연속 창 0건 + 표본 전부 0건 → 나쁨 `비었다(표본)`, 창마다 시각 범위와 센 건수. 표본에서 그 유형을 보면 `마지막으로 본 창` — 끝
    창을 끝까지 셌으면 그 창이 0건이라 나쁨 그대로, 끝 창이 멈췄으면 그 사이를 못 셌으니 모름. 표본이 상한에 멈춰 다 못 셌으면 0건이어도 모름(전부가 아니다).
    시드에서 센 결과(스텁)는 표본을 안 셌다고 적는다."""
    from src.application.runner_probe import type_count_status

    def window(age, a, b, matched=0, counted=20):
        return {"age": age, "at": None, "skipped": "", "counted": counted, "with_field": counted, "matched": matched, "first_at": f"2026-11-{a}+09:00",
                "last_at": f"2026-11-{b}+09:00", "partitions": [{"partition": 0, "spans": [[0, counted]]}],
                "latest": {"partition": 0, "offset": 5, "at": f"2026-11-{b}+09:00"} if matched else None}

    def data(**over):
        base = {"field": "meta.kind", "values": ["7"], "types": ["COLOR"], "counted": 6, "with_field": 6, "matched": 0, "whole": False, "stopped": "",
                "first_at": "2026-11-04T08:00:00+09:00", "last_at": "2026-11-04T09:00:00+09:00", "latest": None, "called_at": "2026-11-04T09:10:00+09:00",
                "partitions": [{"partition": 0, "begin": 0, "end": 10, "spans": [[4, 10]]}], "sample_messages": 20, "sample_stopped": "", "samples_skipped": [],
                "samples": [window(3600, "04T08:00:00", "04T08:01:00"), window(1814400, "14T09:00:00", "14T09:01:00"), window(None, "01T00:00:00", "01T00:01:00")]}
        return {**base, **over}

    tail = "끝 6건(오프셋 4~10, 2026-11-04T08:00:00+09:00~2026-11-04T09:00:00+09:00, 마지막 메시지는 부른 시각보다 10분 전)"
    windows = ("1시간 전 2026-11-04T08:00:00+09:00~2026-11-04T08:01:00+09:00 20건 · 21일 전 2026-11-14T09:00:00+09:00~2026-11-14T09:01:00+09:00 20건 · "
               "보존 처음 2026-11-01T00:00:00+09:00~2026-11-01T00:01:00+09:00 20건")
    assert type_count_status(data(), "") == (f"비었다(표본) — COLOR 0건: {tail} · 표본 3창(1시간~21일 전, 보존 처음), 창마다 파티션당 20건, 0건 — {windows}", True,
                                            "COLOR 0건(표본 3창)")
    seen = data(samples=[window(3600, "04T08:00:00", "04T08:01:00"), window(86400, "03T09:00:00", "03T09:01:00", matched=2), window(None, "01T00:00:00", "01T00:01:00", 1)])
    status, bad, piece = type_count_status(seen, "")
    assert status.startswith(f"비었다 — COLOR 0건, {tail}만 셌다 — 그 앞은 안 셌다 · 마지막으로 본 창: 1일 전 2026-11-03T09:00:00+09:00~2026-11-03T09:01:00+09:00 ")
    assert "20건 중 2건, 가장 최근 그 유형 메시지 2026-11-03T09:01:00+09:00" in status and bad and piece == "COLOR 마지막으로 본 창 1일 전"
    status, bad, _ = type_count_status({**seen, "stopped": "시간 상한 8초"}, "")
    assert status.startswith("모름 — COLOR 세다 멈춤(끝 6건까지 0건 — ") and "· 마지막으로 본 창: 1일 전 " in status and not bad
    status, bad, _ = type_count_status(data(sample_stopped="표본 시간 상한 20초"), "")
    assert status.startswith(f"모름 — COLOR 0건: {tail} · 표본 3창 0건(") and status.endswith("표본 시간 상한 20초에서 멈췄다 — 다 못 셌다") and not bad
    stub = data(samples=[], sample_note="스텁은 시각으로 seek하지 않는다")
    assert type_count_status(stub, "")[0].endswith("만 셌다 — 그 앞은 안 셌다 · 표본 안 셈(스텁은 시각으로 seek하지 않는다)")



# ── R3-5z ⑤ — 쓴 쪽이 성공으로 비워 썼다: 표시하고 거기서 멈춘다 ──

async def test_입력_키가_비었고_상태_자리가_성공_값이면_성공으로_비워_썼다로_멈추고_쓴_쪽으로_안_올라간다():
    """측정 #33 3: 걷기가 `<계획 키>`(행 0, 상태 성공)를 읽고 그 쓴 쪽을 쫓다 `읽기 15 상한`으로 끝나 inconclusive가 됐다 — 배지 처리기는 계획을 거쳐 걸러 계획이 0행이면
    배지가 비는 것이 맞다. 토폴로지가 선언한 상태 자리(`value_status`)가 성공 값이면 그 행에 `쓴 쪽이 성공으로 비워 썼다(<자리>=<값>)`를 붙이고 거기서 멈춘다(그 쓴 쪽으로
    더 걷지 않는다 — "0이 맞나"는 업무 뜻의 문제라 코드가 더 걸어도 못 가르고 예산만 먹는다). 멈춤은 `성공으로 비워 썼다 — <키>(쓴 쪽 <클래스>)`, 칸은 그 클래스의
    자원. 상태 자리가 성공 값이 아니거나 선언이 없으면 전처럼 올라간다."""
    table = {("code.resources", "W0"): _res("W0", [("plan:{line}", "rediskey")]),
             ("redis.get", "plan:L1"): _value(rows=[], metadata={"event_type": "W1", "state": "done"}),
             ("code.resources", "W1"): _res("W1", [("raw:{line}", "rediskey")]), ("redis.get", "raw:L1"): _value(rows=[{"a": 1}])}
    kw = dict(classes=frozenset({"W0", "W1"}), class_services={"W0": ("a",), "W1": ("b",)}, clock=lambda: T0)
    runner = _Reads(table)
    walk = (await run_walk(_state(), runner=runner, value_status=("metadata.state", frozenset({"done"})), **kw))["walk"]
    plan = walk.hops[1]
    assert plan.key == "plan:L1" and plan.bad and plan.status.endswith(" — 쓴 쪽이 성공으로 비워 썼다(metadata.state='done')")
    assert ("code.resources", "W1") not in runner.ran and len(walk.hops) == 2                       # 올라가지 않는다
    assert walk.stopped == "성공으로 비워 썼다 — plan:L1(쓴 쪽 W1 [b])" and walk.stop_at == plan.evidence_id
    assert [(r.action, dict(r.params)) for r in walk.rungs] == [("code.resources", {"name": "W1"})]
    walk = (await run_walk(_state(), runner=_Reads(table), value_status=("metadata.state", frozenset({"ok"})), **kw))["walk"]
    assert "성공으로 비워" not in walk.stopped and any(h.key == "raw:L1" for h in walk.hops)          # 성공 값이 아니다 — 전처럼 올라간다
    walk = (await run_walk(_state(), runner=_Reads(table), **kw))["walk"]
    assert "성공으로 비워" not in walk.stopped                                                       # 선언이 없다 — 전처럼



# ── R3-5z ⑥ — 없는 키의 쓰기 경로(측정 #33 2 패턴 A) ──

def test_outputs_in은_code_resources_글의_쓰기_구간에서_자원과_쓰기_줄_자리를_읽는다():
    from src.application.walk import outputs_in

    text = _res("W", [("t.raw", "topic"), ("k:in", "rediskey")], writes=[("t.cmd", "topic"), ("k:{line}", "rediskey")])
    assert outputs_in(text) == [("t.cmd", "topic", "x.py:L12"), ("k:{line}", "rediskey", "x.py:L12")]   # 읽기 구간(t.raw)은 안 든다
    assert outputs_in(text.replace("\n", "\\n")) == outputs_in(text)                                     # 눕힌 글에서도 줄마다 그 줄의 자리
    # 넘김 표시가 붙은 쓰기 줄(`· 키를 조립해 send()로 넘긴다`)과 실행기가 repr로 눕힌 글(개행이 `\\n` 두 글자)도 같다
    handed = "W (x.py:L1) [r · s]\n  쓰기 1:\n    k:{line} [rediskey] — m.W._run (m/w.py:L14) · 키를 조립해 send()로 넘긴다"
    assert outputs_in(handed) == [("k:{line}", "rediskey", "m/w.py:L14")]
    assert outputs_in(handed.replace("\n", "\\n")) == [("k:{line}", "rediskey", "m/w.py:L14")]
    assert outputs_in(_res("W", [("t.raw", "topic")])) == [] and outputs_in("") == []


async def test_없는_키를_쓰는_클래스가_토픽에_쓰면_그_토픽을_구독하고_그_키를_선언한_서비스까지의_쓰기_경로를_행과_멈춤에_적는다():
    """측정 #33 2 패턴 A: 걷기가 `키가 없다 — …(쓰는 <쓰는 클래스> …)`로 멈추고 판정은 "`<처리 서비스>`가 Kafka에만 쓰고 Redis에 안 쓴다 → logic_bug"였다. 실제로는
    명령을 토픽으로 내고 `<적재 서비스>`가 키에 쓴다. 키 없음 행의 쓴 쪽 칸과 멈춤에 쓰기 경로(사실만): 그 클래스 코드의 쓰기 줄 토픽 → 그 토픽을 config로 구독하고
    이 키를 선언한 서비스 → 키. 이어지지 않으면 이어진 데까지. 쓰기 줄에 토픽이 없으면 전과 같다."""
    w1 = _res("W1", [("t.raw", "topic")], writes=[("t.cmd", "topic"), ("in:{line}", "rediskey")])
    table = {("code.resources", "W0"): _res("W0", [("in:{line}", "rediskey")]), ("code.resources", "W1"): w1,
             ("redis.get", "in:L1"): None, ("code.uses", "in:{line}"): USES_W1, ("kafka.offsets", "t.raw"): _offsets(40, 100)}
    kw = dict(classes=frozenset({"W0", "W1"}), class_services={"W0": ("a",), "W1": ("a",)}, clock=lambda: T0)
    path = "→ t.cmd(코드의 쓰기 줄 x.py:L12) → b(config 구독 선언 · 이 키를 선언) → in:L1"
    walk = (await run_walk(_state(), runner=_Reads(table), declared_by={"in:{line}": ("a", "b")}, subscriptions={"a": ("t.raw",), "b": ("t.cmd",)}, **kw))["walk"]
    assert walk.hops[1].write_path == path and walk.hops[1].service == "a" and walk.hops[1].candidates == ["a"]    # 표시·후보는 그대로
    assert walk.hops[1].line() == f"  in:L1 | W1 [a] {path} | 없음 | t-3.e1"
    assert walk.stopped == f"키가 없다 — in:L1(쓰는 W1 [a] {path} · 구독 t.raw 범위 40~100, 남은 메시지 60)"
    assert walk.reads == 5 and [h.key for h in walk.hops] == ["alarm:stats:L1", "in:L1", "t.raw"]   # 쓴 토픽은 읽지 않는다 — 사실 한 칸
    # 이어지는 서비스가 둘이면 둘 다
    walk = (await run_walk(_state(), runner=_Reads(table), declared_by={"in:{line}": ("a", "b", "c")},
                           subscriptions={"a": ("t.raw",), "b": ("t.cmd",), "c": ("t.cmd", "t.x")}, **kw))["walk"]
    assert walk.hops[1].write_path == "→ t.cmd(코드의 쓰기 줄 x.py:L12) → b, c(config 구독 선언 · 이 키를 선언) → in:L1"
    # 구독하는 서비스가 그 키를 선언하지 않았으면 이어진 데까지
    walk = (await run_walk(_state(), runner=_Reads(table), declared_by={"in:{line}": ("a",)}, subscriptions={"a": ("t.raw",), "b": ("t.cmd",)}, **kw))["walk"]
    assert walk.hops[1].write_path == "→ t.cmd(코드의 쓰기 줄 x.py:L12) → 구독 b(이 키를 선언 안 함)"
    assert walk.stopped == "키가 없다 — in:L1(쓰는 W1 [a] → t.cmd(코드의 쓰기 줄 x.py:L12) → 구독 b(이 키를 선언 안 함) · 구독 t.raw 범위 40~100, 남은 메시지 60)"
    # 구독 선언이 없으면 그것까지
    walk = (await run_walk(_state(), runner=_Reads(table), declared_by={"in:{line}": ("a", "b")}, subscriptions={"a": ("t.raw",)}, **kw))["walk"]
    assert walk.hops[1].write_path == "→ t.cmd(코드의 쓰기 줄 x.py:L12) → 구독 선언 없음"
    # 이어지는 토픽이 있으면 그것만 — 안 이어진 토픽은 뺀다
    two = {**table, ("code.resources", "W1"): _res("W1", [("t.raw", "topic")], writes=[("t.cmd", "topic"), ("t.log", "topic")])}
    walk = (await run_walk(_state(), runner=_Reads(two), declared_by={"in:{line}": ("a", "b")}, subscriptions={"a": ("t.raw",), "b": ("t.cmd",)}, **kw))["walk"]
    assert walk.hops[1].write_path == path
    # 사이트 값으로 못 바꾼 발행 경로는 토픽 이름을 모른다 — 빼지 않고 이어진 데까지(R3-5z ⑫, 측정 #34 사전 점검: 빼면 쓰기가 있었다는 사실까지 사라진다). 구독 쪽은 못 잇는다.
    pathed = {**table, ("code.resources", "W1"): _res("W1", [("t.raw", "topic")], writes=[("infra.kafka.producer.topic.cmd", "topic")])}
    walk = (await run_walk(_state(), runner=_Reads(pathed), declared_by={"in:{line}": ("a", "b")},
                           subscriptions={"a": ("t.raw",), "b": ("infra.kafka.producer.topic.cmd",)}, **kw))["walk"]
    unnamed = "→ 토픽 경로 infra.kafka.producer.topic.cmd(코드의 쓰기 줄 x.py:L12) → 값을 모름(사이트 선언에서 못 바꿨다)"
    assert walk.hops[1].write_path == unnamed and walk.hops[1].line() == f"  in:L1 | W1 [a] {unnamed} | 없음 | t-3.e1"
    assert walk.stopped == f"키가 없다 — in:L1(쓰는 W1 [a] {unnamed} · 구독 t.raw 범위 40~100, 남은 메시지 60)"
    # 이어진 길이 있으면 그것만이다
    both = {**table, ("code.resources", "W1"): _res("W1", [("t.raw", "topic")], writes=[("infra.kafka.producer.topic.cmd", "topic"), ("t.cmd", "topic")])}
    walk = (await run_walk(_state(), runner=_Reads(both), declared_by={"in:{line}": ("a", "b")}, subscriptions={"a": ("t.raw",), "b": ("t.cmd",)}, **kw))["walk"]
    assert walk.hops[1].write_path == path
    # 읽는 토픽은 쓰기 경로가 아니다 — 그 토픽을 구독하고 키를 선언한 서비스가 있어도
    reads_only = {**table, ("code.resources", "W1"): _res("W1", [("t.raw", "topic")], writes=[("in:{line}", "rediskey")])}
    walk = (await run_walk(_state(), runner=_Reads(reads_only), declared_by={"in:{line}": ("a", "b")}, subscriptions={"a": ("t.raw",), "b": ("t.raw",)}, **kw))["walk"]
    assert walk.hops[1].write_path == ""
    # 다른 사이트 값으로 채운 쓴 쪽도 같은 길(쓴 쪽 칸의 출처 꼬리 뒤에)
    no_writer = "in:{line} [rediskey]\n  읽기 1:\n    batch.job.W0._run (x.py:L9) [dt-core · a] — 진입점"
    walk = (await run_walk(_state(), runner=_Reads({**table, ("code.uses", "in:{line}"): no_writer}), declared_by={"in:{line}": ("a", "b")},
                           subscriptions={"a": ("t.raw",), "b": ("t.cmd",)},
                           peer=_Peer({"in:L1": ("sevt", "in:L1", _value(record=[], metadata={"event_type": "W1"}))}), **kw))["walk"]
    assert walk.hops[1].line() == f"  in:L1 | W1 [a · sevt 값의 metadata.event_type] {path} | 없음 | t-3.e1"



# ── R3-5z ⑦ — 단일값 비교식 자리의 입력을 그대로 견준 수(측정 #33 2 패턴 B) ──

async def test_단일값이_든_비교식이_있으면_그_입력을_그대로_견준_통과_수와_빈_행_수와_멈춘_클래스_입력의_그_필드_빈_행을_걷기_주에_적는다():
    """측정 #33 2 패턴 B: 걷기가 `입력이 다 정상 — <파이프라인> (단일값이 든 비교식 <파일>:L<n>)`로 멈추고 판정 서술은 "원천 `<필드>`가 공백이라 '-'로 채워져 L<n>에서
    전부 걸렸다"고 정답을 말하는데 component는 '-'를 채운 코드를 골랐다. 사실 먼저(규칙 없음): 그 비교식의 입력을 그 비교식으로 **그대로** 견준 `통과 n/m`과 그 필드가 빈
    행 수 — 0/m이면 코드는 받은 대로 걸렀다. 코드가 비교 전에 값을 바꾸면(빈 값 → '-') 입력 그대로의 수는 코드가 본 수와 다르니, 멈춘 자리가 그 입력이고 걸은 클래스가 그
    쓴 쪽이면 그 클래스 입력에서 그 필드가 빈 행도 적는다(그 필드가 든 입력마다). 걷기 주로 적고 검증 사실 줄에도 실린다."""
    rows = [{"code": f"A{i}", "wg": "-"} for i in range(3)]
    source = [{"id": 0, "wg": ""}, {"id": 1, "wg": " "}, {"id": 2, "wg": "A"}, {"id": 3}]
    table = {("code.resources", "W0"): _res("W0", [("in:{line}", "rediskey")]),
             ("redis.get", "in:L1"): {"type": "string", "value": json.dumps({"record": rows, "metadata": {"event_type": "W1"}})},
             ("code.resources", "W1"): _res("W1", [("src:{line}", "rediskey"), ("ref:{line}", "rediskey")]),
             ("redis.get", "src:L1"): {"type": "string", "value": json.dumps(source)},
             ("redis.get", "ref:L1"): {"type": "string", "value": json.dumps([{"k": 1}, {"k": 2}])}}
    lookup = _Lookup({("W0", (("wg", "-"),)): FilterScan(hits=[HIT], checked=["wg"], files=["proc/job.py"])})
    kw = dict(classes=frozenset({"W0", "W1"}), class_services={"W0": ("a",), "W1": ("a",)}, lookup=lookup, clock=lambda: T0)
    walk = (await run_walk(_state(), runner=_Reads(table), **kw))["walk"]
    assert walk.stopped == "입력이 다 정상 — W1 (단일값이 든 비교식 proc/job.py:L50)"
    fact = "비교식 proc/job.py:L50 — 그 입력 in:L1 그대로 견주면 통과 0/3 · 그 필드가 빈 행 0 · 멈춘 W1의 입력에서 wg가 빈 행 src:L1 3/4"   # ref:L1엔 그 필드가 없다
    assert walk.facts == [fact]
    assert walk.lines()[-1] == f"  주: {fact}" and walk.lines(join_notes=False)[-1] == f"  주: {fact}"      # 병합 주가 아니다 — 판정용에도 남는다
    # 멈춘 클래스의 입력 어디에도 그 필드가 없으면 그 사실
    bare = {**table, ("redis.get", "src:L1"): {"type": "string", "value": json.dumps([{"id": i} for i in range(4)])}}
    walk = (await run_walk(_state(), runner=_Reads(bare), **kw))["walk"]
    assert walk.facts == ["비교식 proc/job.py:L50 — 그 입력 in:L1 그대로 견주면 통과 0/3 · 그 필드가 빈 행 0 · 멈춘 W1의 입력에 wg 필드가 없다"]
    # 멈춘 자리가 그 입력이 아니면(위로 더 나빴다) 그 입력의 수만
    deeper = {**table, ("redis.get", "src:L1"): {"type": "string", "value": json.dumps([{"id": i, "wg": "-"} for i in range(4)])}}
    walk = (await run_walk(_state(), runner=_Reads(deeper), **kw))["walk"]
    assert walk.stopped.startswith("쓴 쪽을 모른다 — src:L1") and walk.facts == ["비교식 proc/job.py:L50 — 그 입력 in:L1 그대로 견주면 통과 0/3 · 그 필드가 빈 행 0"]
    # 그 단일값이 그대로 이어진 홉에서 걸은 클래스가 멈췄으면 그 클래스의 입력(측정판 c-2형 — 원천 묶음까지 '-'가 이어지고 채운 쪽의 입력에 그 필드가 비었다)
    carried = {**table, ("redis.get", "src:L1"): {"type": "string", "value": json.dumps({"rows": [{"id": i, "wg": "-"} for i in range(4)], "metadata": {"event_type": "W2"}})},
               ("code.resources", "W2"): _res("W2", [("raw:{line}", "rediskey")]),
               ("redis.get", "raw:L1"): {"type": "string", "value": json.dumps([{"id": 0, "wg": ""}, {"id": 1, "wg": "B"}])}}
    walk = (await run_walk(_state(), runner=_Reads(carried), **{**kw, "classes": frozenset({"W0", "W1", "W2"}), "class_services": {"W0": ("a",), "W1": ("a",), "W2": ("a",)}}))["walk"]
    assert walk.stopped == "입력이 다 정상 — W2 (단일값이 든 비교식 proc/job.py:L50)" and walk.hops[2].status.startswith("나쁨 — 같은 단일값 wg='-'")
    assert walk.facts == ["비교식 proc/job.py:L50 — 그 입력 in:L1 그대로 견주면 통과 0/3 · 그 필드가 빈 행 0 · 멈춘 W2의 입력에서 wg가 빈 행 raw:L1 1/2"]
    # 분모는 그 입력의 행 수다
    two_rows = [{"code": "A0", "wg": "-"}, {"code": "A1", "wg": "-"}]
    once = {**table, ("redis.get", "in:L1"): {"type": "string", "value": json.dumps({"record": two_rows, "metadata": {"event_type": "W1"}})}}
    walk = (await run_walk(_state(), runner=_Reads(once), **kw))["walk"]
    assert walk.facts[0].startswith("비교식 proc/job.py:L50 — 그 입력 in:L1 그대로 견주면 통과 0/2 · 그 필드가 빈 행 0 · ")
    # 비교식이 없으면 사실 줄도 없다
    lookup_none = _Lookup({})
    walk = (await run_walk(_state(), runner=_Reads(table), **{**kw, "lookup": lookup_none}))["walk"]
    assert walk.facts == [] and walk.stopped.startswith("입력이 다 정상 — ") and not any(line.startswith("  주: 비교식") for line in walk.lines())



# ── R3-5z ⑧ — 멈춘 클래스 입력의 날짜 줄(측정 #33 2 패턴 C) ──

def test_latest_dates는_비지_않은_값이_전부_날짜_꼴인_필드마다_가장_늦은_값을_준다():
    from datetime import date

    from src.application.walk import latest_dates

    rows = [{"work_date": "2026-11-03", "at": "2026-11-04T09:00:00+09:00", "day": "20261101", "lot": "20261199", "code": "A", "n": 3},
            {"work_date": "2026-11-02", "at": "2026-11-04 08:00:00", "day": "", "lot": "20261101", "code": "2026-11-01", "n": 4},
            {"work_date": None}]
    # 없는 날짜(11-99)가 섞인 필드·날짜 아닌 값이 섞인 필드·문자열 아닌 값은 날짜 칸이 아니다. 빈 값은 건너뛴다.
    assert latest_dates(rows) == {"work_date": ("2026-11-03", date(2026, 11, 3)), "at": ("2026-11-04T09:00:00+09:00", date(2026, 11, 4)),
                                  "day": ("20261101", date(2026, 11, 1))}
    assert latest_dates([]) == {} and latest_dates([{"n": 1}]) == {} and latest_dates([{"d": ""}]) == {}


class _Dated(_Reads):
    """증거에 부른 시각을 단다 — 실 실행기는 봉투의 관측 시각, 재생은 녹화 시각이다."""

    async def run(self, task, *, case):
        got = await super().run(task, case=case)
        return got.model_copy(update={"evidence": [e.model_copy(update={"as_of": T0}) for e in got.evidence]})


async def test_멈춘_클래스의_입력에_날짜_꼴_필드가_있으면_코드가_읽는_필드의_가장_늦은_값과_부른_날의_차를_걷기_주에_적는다():
    """측정 #33 2 패턴 C: `<날짜 기준 필터>`(현재 주기를 찾는 함수)가 어제 날짜뿐인 입력을 전부 지운 것을 logic_bug/stale_data로 골랐다 — 오늘 활동이 없는 정상 상태였다.
    사실 한 줄(규칙 없음): 멈춘 클래스 입력의 날짜 꼴 필드 중 **그 클래스 코드가 읽는 필드**(평가자 덧붙임 — 입력엔 처리 시각처럼 오늘인 필드가 따로 있어 아무 필드나
    고르면 "0일 전"이 나온다; 단일값 조회와 같은 범위에 필드 이름이 리터럴로 든 것)의 가장 늦은 값과 부른 날(그 입력 증거의 시각 — 재생이면 녹화 시각)의 차. 읽는 필드를
    못 풀면 날짜 꼴 필드마다 가장 늦은 값을 다 적는다."""
    rows = [{"work_date": "2026-09-13", "updated_at": "2026-09-14T08:00:00", "n": 1}, {"work_date": "2026-09-12", "updated_at": "2026-09-14T07:00:00", "n": 2}]
    table = {("code.resources", "W0"): _res("W0", [("in:{line}", "rediskey")]),
             ("redis.get", "in:L1"): {"type": "string", "value": json.dumps(rows)}}
    asked = ("W0", (("updated_at", ""), ("work_date", "")))
    lookup = _Lookup({asked: FilterScan(files=["w0.py"], checked=["work_date", "updated_at"], read=["work_date"])})
    kw = dict(classes=frozenset({"W0"}), class_services={"W0": ("a",)}, clock=lambda: T0)
    walk = (await run_walk(_state(), runner=_Dated(table), lookup=lookup, **kw))["walk"]
    assert walk.stopped == "입력이 다 정상 — W0"
    assert walk.facts == ["멈춘 W0의 입력 날짜(코드가 읽는 필드): in:L1 가장 늦은 work_date 2026-09-13 — 부른 날 2026-09-14보다 1일 전"]
    assert ("W0", {"work_date": "", "updated_at": ""}, {}) in lookup.calls and walk.lines()[-1] == f"  주: {walk.facts[0]}"
    # 같은 이름이 두 레포면 가른 가지의 인자로 묻는다 — 그 레포의 파일이어야 한다
    split = _Lookup(lookup.table)
    await run_walk(_state(), runner=_Dated(table), lookup=split, **{**kw, "class_services": {"W0": ("a", "b")}}, declared_by={"alarm:stats:{line}": ("b",)})
    assert ("W0", {"work_date": "", "updated_at": ""}, {"service": "b"}) in split.calls
    every = ("멈춘 W0의 입력 날짜(코드가 읽는 필드를 못 풀어 날짜 꼴 필드 전부): in:L1 가장 늦은 work_date 2026-09-13 — 부른 날 2026-09-14보다 1일 전"
             " · in:L1 가장 늦은 updated_at 2026-09-14T08:00:00 — 부른 날 2026-09-14와 같은 날")
    # 읽는 필드를 못 풀면(조회 없음 · 조회 실패 · 못 이은 컴포넌트) 날짜 꼴 필드 전부
    walk = (await run_walk(_state(), runner=_Dated(table), **kw))["walk"]
    assert walk.facts == [every]
    walk = (await run_walk(_state(), runner=_Dated(table), lookup=_Lookup({asked: FilterScan(problem="dt-core의 스냅샷을 못 받았다")}), **kw))["walk"]
    assert walk.facts == [every]
    walk = (await run_walk(_state(), runner=_Dated(table), lookup=_Lookup({asked: FilterScan(unlinked=["변수 name"], read=["work_date"])}), **kw))["walk"]
    assert walk.facts == [every]
    # 풀었는데 코드가 날짜 꼴 필드를 하나도 안 읽으면 줄이 없다
    walk = (await run_walk(_state(), runner=_Dated(table), lookup=_Lookup({asked: FilterScan(files=["w0.py"], read=[])}), **kw))["walk"]
    assert walk.facts == []
    # 부른 시각이 없으면 차는 안 적는다 · 입력이 부른 날보다 늦으면 뒤
    walk = (await run_walk(_state(), runner=_Reads(table), lookup=lookup, **kw))["walk"]
    assert walk.facts == ["멈춘 W0의 입력 날짜(코드가 읽는 필드): in:L1 가장 늦은 work_date 2026-09-13"]
    later = {**table, ("redis.get", "in:L1"): {"type": "string", "value": json.dumps([{"work_date": "2026-09-16", "updated_at": "2026-09-14T08:00:00"}])}}
    walk = (await run_walk(_state(), runner=_Dated(later), lookup=lookup, **kw))["walk"]
    assert walk.facts == ["멈춘 W0의 입력 날짜(코드가 읽는 필드): in:L1 가장 늦은 work_date 2026-09-16 — 부른 날 2026-09-14보다 2일 뒤"]
    # 날짜 꼴 필드가 없으면 조회도 줄도 없다
    plain = {**table, ("redis.get", "in:L1"): {"type": "string", "value": json.dumps([{"n": 1}, {"n": 2}])}}
    quiet = _Lookup({})
    walk = (await run_walk(_state(), runner=_Dated(plain), lookup=quiet, **kw))["walk"]
    assert walk.facts == [] and all(fields == {} for _, fields, _ in quiet.calls)
    # 멈춘 자리가 걸은 클래스가 아니면(키가 없다) 날짜 줄은 없다
    gone = {**table, ("redis.get", "in:L1"): None}
    walk = (await run_walk(_state(), runner=_Dated(gone), lookup=lookup, **kw))["walk"]
    assert walk.stopped.startswith("키가 없다 — ") and walk.facts == []


# ── R3-5z ⑬ — 메시지 필드로 잇기(측정 #34 재생 걷기) ──

async def test_구독_서비스가_키를_선언하지_않아도_메시지_필드에서_키_이름을_받아_쓰면_쓰기_경로를_잇고_못_이으면_구독_서비스_이름을_적는다():
    """측정 #34 재생 걷기: A 꼬리 24번이 전부 `→ <데이터 토픽>(…) → 구독 선언 2곳 중 이 키를 선언한 곳 없음`이었다 — 받는 쪽 `<적재 서비스>`는 키를 config로 선언하지 않고
    `save(key=<메시지 봉투>.<대상 자원 필드>)`로 메시지가 실은 이름으로 쓴다. 받는 쪽이 이 키를 선언하지 않으면 그 서비스 코드가 키 이름을 메시지 필드에서 받아 쓰는지와 쓴
    쪽 명령이 그 필드를 채우는지(어댑터 `message_keys`)로 잇는다. 쓴 쪽이 안 채우면 이어진 데까지. 못 찾거나 못 보면 구독 서비스 이름을 적는다 — 이름이 없으면 "받는 쪽
    없음"처럼 읽혔다(#33 c-1 r1 오판 모양)."""
    from src.domain.case import MessageKeyHit, MessageKeys

    w1 = _res("W1", [("t.raw", "topic")], writes=[("t.cmd", "topic"), ("in:{line}", "rediskey")])
    table = {("code.resources", "W0"): _res("W0", [("in:{line}", "rediskey")]), ("code.resources", "W1"): w1,
             ("redis.get", "in:L1"): None, ("code.uses", "in:{line}"): USES_W1, ("kafka.offsets", "t.raw"): _offsets(40, 100)}
    kw = dict(classes=frozenset({"W0", "W1"}), class_services={"W0": ("a",), "W1": ("a",)}, declared_by={"in:{line}": ("a",)},
              subscriptions={"a": ("t.raw",), "b": ("t.cmd",)}, clock=lambda: T0)
    asked = []

    def keys(*hits, problem="", writer_problem=""):
        async def message_keys(topic, services, writer, *, at=(), service="", repo=""):
            asked.append((topic, tuple(services), writer, tuple(at), service, repo))
            return MessageKeys(hits=list(hits), problem=problem, writer_problem=writer_problem)
        return message_keys

    async def walked(message_keys, **more):
        return (await run_walk(_state(), runner=_Reads(table), message_keys=message_keys, **{**kw, **more}))["walk"]

    step = "→ t.cmd(코드의 쓰기 줄 x.py:L12)"
    hit = MessageKeyHit(service="b", field="target", path="load/l.py", line=9, filled_path="x.py", filled_line=12, carries=True)
    walk = await walked(keys(hit))
    path = f"{step} → b(config 구독 선언 · 메시지 필드 target에서 키 이름을 받아 쓴다 load/l.py:L9 · 쓴 쪽 명령의 target= 인자에 이 키 x.py:L12) → in:L1"
    assert walk.hops[1].write_path == path
    assert walk.stopped == f"키가 없다 — in:L1(쓰는 W1 [a] {path} · 구독 t.raw 범위 40~100, 남은 메시지 60)"
    assert asked == [("t.cmd", ("b",), "W1", ("x.py:L12",), "", "")]                # 쓴 쪽의 이 키 쓰기 줄을 함께 넘긴다
    # 채우는 자리가 이 키의 쓰기 줄을 안 품으면 그 자리만 · 그 토픽을 읽는 클래스 밖에서 찾은 줄은 그렇게 적는다
    loose = hit.model_copy(update={"carries": False, "broad": True})
    assert (await walked(keys(loose))).hops[1].write_path == (
        f"{step} → b(config 구독 선언 · 메시지 필드 target에서 키 이름을 받아 쓴다 load/l.py:L9 · 그 토픽을 읽는 클래스 밖 · 쓴 쪽 명령의 target= 인자 x.py:L12) → in:L1")
    # 쓴 쪽이 그 필드를 안 채우면 이어진 데까지 — 쓴 쪽을 못 봤으면 그 사실
    bare = hit.model_copy(update={"filled_path": "", "filled_line": 0, "carries": False})
    assert (await walked(keys(bare))).hops[1].write_path == (
        f"{step} → b(config 구독 선언 · 메시지 필드 target에서 키 이름을 받아 쓴다 load/l.py:L9) — 쓴 쪽 코드에 target= 인자 못 찾음")
    assert (await walked(keys(bare, writer_problem="W1: 여럿이다(2)"))).hops[1].write_path == (
        f"{step} → b(config 구독 선언 · 메시지 필드 target에서 키 이름을 받아 쓴다 load/l.py:L9) — 쓴 쪽 명령은 못 봤다(W1: 여럿이다(2))")
    # 못 찾음·못 봄·던짐·조회 없음 — 구독 서비스 이름을 적는다
    assert (await walked(keys())).hops[1].write_path == f"{step} → 구독 b(이 키를 선언 안 함 · 메시지 필드에서 키 이름을 받아 쓰는 줄 못 찾음)"
    assert (await walked(keys(problem="심볼 인덱스가 없다"))).hops[1].write_path == f"{step} → 구독 b(이 키를 선언 안 함 · 메시지 필드 확인 못 함 — 심볼 인덱스가 없다)"

    async def boom(*a, **k):
        raise RuntimeError("boom")

    assert (await walked(boom)).hops[1].write_path == f"{step} → 구독 b(이 키를 선언 안 함 · 메시지 필드 확인 못 함 — RuntimeError: boom)"
    assert (await walked(None)).hops[1].write_path == f"{step} → 구독 b(이 키를 선언 안 함)"
    # 선언으로 이어지거나 구독 선언이 없으면 묻지 않는다
    asked.clear()
    assert (await walked(keys(hit), declared_by={"in:{line}": ("a", "b")})).hops[1].write_path == f"{step} → b(config 구독 선언 · 이 키를 선언) → in:L1"
    assert (await walked(keys(hit), subscriptions={"a": ("t.raw",)})).hops[1].write_path == f"{step} → 구독 선언 없음" and asked == []


# ── R3-5z ⑯ — 쓴 쪽 명령의 `**` 펼침(측정 #34 2) ──

async def test_쓴_쪽_명령이_펼침으로_필드를_채우면_그_메서드의_반환_딕셔너리를_적고_못_따라가면_그렇게_적는다():
    """측정 #34 2: `<f>= 인자 못 찾음` 28건이 전부 `<명령 DTO>(topic=…, **<식>)` 펼침이었다. 펼침이 가리킨 메서드의 반환 딕셔너리가 채우면 그 메서드와 자리로 잇고, 못
    따라가면 `— 쓴 쪽 명령이 ** 펼침이라 못 따라감 <자리>`로 끊는다(못 찾음과 다르다)."""
    from src.domain.case import MessageKeyHit, MessageKeys

    w1 = _res("W1", [("t.raw", "topic")], writes=[("t.cmd", "topic"), ("in:{line}", "rediskey")])
    table = {("code.resources", "W0"): _res("W0", [("in:{line}", "rediskey")]), ("code.resources", "W1"): w1,
             ("redis.get", "in:L1"): None, ("code.uses", "in:{line}"): USES_W1, ("kafka.offsets", "t.raw"): _offsets(40, 100)}
    kw = dict(classes=frozenset({"W0", "W1"}), class_services={"W0": ("a",), "W1": ("a",)}, declared_by={"in:{line}": ("a",)},
              subscriptions={"a": ("t.raw",), "b": ("t.cmd",)}, clock=lambda: T0)

    async def walked(hit):
        async def message_keys(topic, services, writer, *, at=(), service="", repo=""):
            return MessageKeys(hits=[hit])
        return (await run_walk(_state(), runner=_Reads(table), message_keys=message_keys, **kw))["walk"].hops[1].write_path

    step = "→ t.cmd(코드의 쓰기 줄 x.py:L12) → b(config 구독 선언 · 메시지 필드 target에서 키 이름을 받아 쓴다 load/l.py:L9"
    base = MessageKeyHit(service="b", field="target", path="load/l.py", line=9)
    spread = base.model_copy(update={"filled_path": "proc/base.py", "filled_line": 3, "filled_via": "proc.base.ProcBase.result"})
    assert await walked(spread) == f'{step} · 쓴 쪽 명령의 ** 펼침 — proc.base.ProcBase.result() 반환 딕셔너리의 "target" 키 proc/base.py:L3) → in:L1'
    assert await walked(base.model_copy(update={"unfollowed": "proc/opaque.py:L3"})) == f"{step}) — 쓴 쪽 명령이 ** 펼침이라 못 따라감 proc/opaque.py:L3"
    assert await walked(base) == f"{step}) — 쓴 쪽 코드에 target= 인자 못 찾음"


# ── R3-5z ⑰ — 쓰기 경로는 걷기가 끝난 뒤 시간 상한 밖에서(측정 #34 3) ──

async def test_쓰기_경로는_걷기가_끝난_뒤_시간_상한_밖에서_보고_행과_멈춤은_같다():
    """측정 #34 3: A 꼬리가 있는 걷기만 20초 → 40초가 됐고 c-1은 3회 모두 원천 유형 0건 사실 전에 30초 상한에 걸렸다 — 쓰기 경로의 받는 쪽 코드 조회가 걷기 안(없는 키
    홉마다, 구독 토픽 범위를 읽기 전)에서 상한 시간을 먹었다. 쓰기 경로는 걷기가 끝난 뒤 본다 — 조회가 31초 걸려도 구독 토픽 범위까지 읽고, 행과 멈춤 문구는 같다."""
    from datetime import timedelta

    from src.domain.case import MessageKeyHit, MessageKeys

    w1 = _res("W1", [("t.raw", "topic")], writes=[("t.cmd", "topic"), ("in:{line}", "rediskey")])
    table = {("code.resources", "W0"): _res("W0", [("in:{line}", "rediskey")]), ("code.resources", "W1"): w1,
             ("redis.get", "in:L1"): None, ("code.uses", "in:{line}"): USES_W1, ("kafka.offsets", "t.raw"): _offsets(40, 100)}
    now = [T0]

    async def slow(topic, services, writer, *, at=(), service="", repo=""):
        now[0] += timedelta(seconds=31)
        return MessageKeys(hits=[MessageKeyHit(service="b", field="target", path="load/l.py", line=9, filled_path="x.py", filled_line=12, carries=True)])

    walk = (await run_walk(_state(), runner=_Reads(table), classes=frozenset({"W0", "W1"}), class_services={"W0": ("a",), "W1": ("a",)},
                           declared_by={"in:{line}": ("a",)}, subscriptions={"a": ("t.raw",), "b": ("t.cmd",)}, message_keys=slow,
                           clock=lambda: now[0]))["walk"]
    path = ("→ t.cmd(코드의 쓰기 줄 x.py:L12) → b(config 구독 선언 · 메시지 필드 target에서 키 이름을 받아 쓴다 load/l.py:L9 · "
            "쓴 쪽 명령의 target= 인자에 이 키 x.py:L12) → in:L1")
    assert walk.hops[1].write_path == path and walk.hops[1].line() == f"  in:L1 | W1 [a] {path} | 없음 | t-3.e1"
    assert walk.stopped == f"키가 없다 — in:L1(쓰는 W1 [a] {path} · 구독 t.raw 범위 40~100, 남은 메시지 60)"      # 범위까지 읽었다 — 상한에 안 걸렸다
    assert walk.seconds >= 31                                                                                   # 걸린 시간은 그대로 적는다


# ── R3-5z ⑱ — 병합 뒤 채움값이 이어 온 나쁜 값과 같으면 병합 키 ← 입력 필드(측정 #34 4) ──

async def test_병합_뒤_채움값이_이어_온_나쁜_단일값과_같으면_그_병합_키를_입력_필드까지_잇고_입력에서_단일값이면_멈춤_줄에_적는다():
    """측정 #34 4(작업자, 2-b 틀림 6 중 5): 걷기가 `<처리기>`에서 `입력이 다 정상`으로 멈추고 판정문이 원천 공백을 말하지 않았다. 나쁜 단일값 `<v>`는 그 클래스의 outer
    병합 바로 뒤 `fillna("<v>")`와 같고, 그 병합 키는 같은 클래스에서 `"<병합 키>": df.get("<입력 필드>")`로 만들며, 입력의 `<입력 필드>`는 모든 행이 공백이다. 이어 온 나쁜
    값이 범위 병합의 채움값과 같으면 그 병합 키를 입력 필드까지 잇고, 그 클래스 입력에서 그 필드가 모든 행에 같은 값이면 멈춤 줄에 그 사실. 아니면 전처럼."""
    from src.application.walk import fill_source
    from src.domain.case import MergeHit

    rows = [{"code": f"A{i}", "wg": "-", "lvl": "x"} for i in range(3)]
    table = {("code.resources", "W0"): _res("W0", [("in:{line}", "rediskey")]),
             ("redis.get", "in:L1"): {"type": "string", "value": json.dumps({"record": rows, "metadata": {"event_type": "W1"}})},
             ("code.resources", "W1"): _res("W1", [("src:{line}", "rediskey")]),
             ("redis.get", "src:L1"): {"type": "string", "value": json.dumps([{"id": i, "wsCode": ""} for i in range(4)])}}
    merge = MergeHit(path="w1.py", line=5, text="a.merge(b, left_on='code', right_on='ws', how='outer').fillna('-')", left=["code"], right=["ws"],
                     how="outer", chained=("fillna", "-"), sources=[("ws", "wsCode", "w1.py", 3)], source_from={"ws": ["rediskey:src:{line}"]}, left_from=["rediskey:ref"], right_from=["rediskey:src:{line}"])
    both = (("lvl", "x"), ("wg", "-"))

    async def walked(merges):
        lookup = _Lookup({("W0", both): FilterScan(hits=[HIT], checked=["wg", "lvl"], files=["w0.py", "proc/job.py"]),
                          ("W1", (("wg", "-"),)): FilterScan(files=["w1.py"], merges=merges)})
        return (await run_walk(_state(), runner=_Reads(table), classes=frozenset({"W0", "W1"}), class_services={"W0": ("a",), "W1": ("a",)},
                               lookup=lookup, clock=lambda: T0))["walk"]

    walk = await walked([merge])
    fact = "병합 뒤 fillna('-')가 이어 온 단일값 wg='-'와 같다(w1.py:L5) · 병합 키 ws ← 입력 필드 wsCode(w1.py:L3): src:L1 4행 전부 ''"
    assert walk.stopped == f"입력이 다 정상 — W1 · {fact} (단일값이 든 비교식 proc/job.py:L50)"
    assert walk.fill == fact                                         # 멈춤 글과 따로(R3-5z ㉙ — 측정 #37 후속) — 검증이 이것으로 그 클래스의 서비스 탓을 되묻는다
    # 채움값이 다르거나 키를 입력 필드로 만든 자리가 없으면 전처럼 — 채움 사실도 없다
    for other in (merge.model_copy(update={"chained": ("fillna", "?")}), merge.model_copy(update={"sources": []})):
        plain = await walked([other])
        assert plain.stopped == "입력이 다 정상 — W1 (단일값이 든 비교식 proc/job.py:L50)" and plain.fill == ""
    # 입력에서 그 필드가 단일값이 아니거나 어떤 행에 없으면 사실이 아니다
    mixed = [("src:L1", "e", [{"wsCode": ""}, {"wsCode": "B"}], "rediskey:src:{line}")]
    gone = [("src:L1", "e", [{"wsCode": ""}, {"id": 2}], "rediskey:src:{line}")]
    assert fill_source([merge], ("wg", "-"), mixed) == "" and fill_source([merge], ("wg", "-"), gone) == ""
    one = [("src:L1", "e", [{"wsCode": ""}], "rediskey:src:{line}")]
    assert fill_source([merge], None, one) == "" and fill_source([merge], ("wg", "-"), one).endswith("src:L1 1행 전부 ''")
    # 그 필드를 읽는 프레임이 다른 입력에서 오면 — 이름이 같은 필드를 가진 입력이라도 사실이 아니다(재생 판 #45 2)
    assert fill_source([merge.model_copy(update={"source_from": {"ws": ["rediskey:other"]}})], ("wg", "-"), one) == ""


# ── R3-5z ⑳ — 컬럼 이름 변환을 거쳐 입력 필드를 잇는다(측정 #35 후속 1) ──

def test_병합_키를_만든_필드가_입력_행에_없으면_컬럼_이름_변환을_거친_이름으로_잇고_사실_끝에_원이름을_적는다():
    """측정 #35 후속 1: 워커 처리기는 정규화 함수에서 camel → snake로 바꾼 뒤 snake 이름을 읽고, 원천 메시지 필드는 camel이라 `fill_source`가 둘을 잇지 못했다. 입력 행에
    그 이름이 없으면 병합식에 실린 컬럼 이름 변환 단계로 입력 행의 키를 바꿔 찾고, 사실 끝에 `— 입력 필드 <원이름>가 F(<자리>) 뒤 <변환이름>`. 변환이 없거나 이름이 그대로
    있으면 전과 같다."""
    from src.application.walk import fill_source, renamed_by
    from src.domain.case import MergeHit

    steps = [("sub", "(.)([A-Z][a-z]+)", "\\1_\\2"), ("sub", "([a-z0-9])([A-Z])", "\\1_\\2"), ("lower",)]
    merge = MergeHit(path="wk/proc.py", line=9, text="", left=["ws"], right=["code"], how="outer", chained=("fillna", "-"),
                     sources=[("ws", "ws_code", "wk/proc.py", 8)], rename=steps, rename_at="to_snake(wk/base.py:L7)", source_from={"ws": ["rediskey:src:{line}"]})
    camel = [("src:L1", "e", [{"wsCode": "", "n": 1}, {"wsCode": "", "n": 2}], "rediskey:src:{line}")]
    base = ("병합 뒤 fillna('-')가 이어 온 단일값 wg='-'와 같다(wk/proc.py:L9) · 병합 키 ws ← 입력 필드 ws_code(wk/proc.py:L8): src:L1 2행 전부 ''")
    assert fill_source([merge], ("wg", "-"), camel) == f"{base} — 입력 필드 wsCode가 to_snake(wk/base.py:L7) 뒤 ws_code"
    # 변환이 없으면 전처럼 못 잇는다 · 이름이 그대로 있으면 변환 없이(꼬리 없음)
    assert fill_source([merge.model_copy(update={"rename": [], "rename_at": ""})], ("wg", "-"), camel) == ""
    assert fill_source([merge], ("wg", "-"), [("src:L1", "e", [{"ws_code": ""}, {"ws_code": ""}], "rediskey:src:{line}")]) == base
    # 변환한 이름이 단일값이 아니면 사실이 아니다
    assert fill_source([merge], ("wg", "-"), [("src:L1", "e", [{"wsCode": ""}, {"wsCode": "B"}], "rediskey:src:{line}")]) == ""
    assert renamed_by(steps, "alarmCode") == "alarm_code" and renamed_by(steps, 3) is None and renamed_by([("sub", "(", "")], "x") is None


# ── R3-5z ㉝ — 병합 짝을 센다(실접속 판 #33 2-b c-8) ──

def test_join_pairs는_입력_필드로_이은_병합_키마다_공백_상대에_있는_값_없는_값을_센다():
    """실접속 판 #33 2-b c-8 → 재생 판 #45: 입력 쪽은 그 필드를 읽는 프레임의 출처와 맞는 읽은 입력, 상대 쪽은 병합 호출의 다른 피연산자의 출처와 맞는 읽은 입력(R3-5z ㊱).
    이름만 같은 필드를 가진 다른 입력은 후보가 아니다 — 못 정하면 세지 않고 까닭. 필드가 없는 행은 공백(null)이다. 짝 0은 있는 값이 0이고 공백 행도 상대와 짝이 안 될 때."""
    from src.application.walk import join_pairs
    from src.domain.case import MergeHit

    steps = [("sub", "(.)([A-Z][a-z]+)", "\\1_\\2"), ("sub", "([a-z0-9])([A-Z])", "\\1_\\2"), ("lower",)]
    merge = MergeHit(path="m.py", line=15, text="", left=["wg"], right=["code"], how="outer", chained=("fillna", "-"),
                     sources=[("wg", "ws_code", "m.py", 14)], rename=steps, rename_at="to_snake(t.py:L5)",
                     source_from={"wg": ["rediskey:feed:events:{line}"]}, left_from=["rediskey:feed:events:{line}"], right_from=["rediskey:feed:ref"])
    events = [{"wsCode": ""}] * 3 + [{"wsCode": "ZZ9"}, {"wsCode": "ZZ9"}, {"id": 9}]
    ref = [{"code": "A1"}, {"code": "B2"}]
    E, R = "rediskey:feed:events:{line}", "rediskey:feed:ref"
    inputs = [("feed:events:L1", "e1", events, E), ("feed:ref", "e2", ref, R)]
    [got] = join_pairs([merge], inputs)
    assert got.fact == ("m.py:L15(outer) 키 wg ← 입력 필드 ws_code(m.py:L14): feed:events:L1 6행 중 키 공백 4(NA 1행 · 상대와 짝 0행 — 병합 전 NA 바꾸기 없음) · "
                        "feed:ref.code에 있는 값 0행 · 없는 값 2행(예: 'ZZ9') — 입력 필드 wsCode가 to_snake(t.py:L5) 뒤 ws_code")
    assert got.unpaired and got.merge is merge and got.why == ""
    some = join_pairs([merge], [("feed:events:L1", "e1", events + [{"wsCode": "A1"}], E), ("feed:ref", "e2", ref, R)])[0]
    assert "feed:ref.code에 있는 값 1행(예: 'A1') · 없는 값 2행(예: 'ZZ9')" in some.fact and not some.unpaired
    plain = join_pairs([merge], [("feed:events:L1", "e1", [{"ws_code": "ZZ9"}], E), ("feed:ref", "e2", ref, R)])[0]
    assert plain.fact.endswith("1행 중 키 공백 0 · feed:ref.code에 있는 값 0행 · 없는 값 1행(예: 'ZZ9')")                    # 공백이 없으면 공백 꼬리도 없다
    many = join_pairs([merge], [("e", "e1", [{"ws_code": f"Z{i}"} for i in range(5)], E), ("feed:ref", "e2", ref, R)])[0]
    assert "없는 값 5행(예: 'Z0', 'Z1', 'Z2', …)" in many.fact                                                                    # 예시는 셋까지
    # 상대 키도 입력 필드로 만들었으면 그 프레임의 출처에서 그 필드로 읽는다
    two_src = merge.model_copy(update={"sources": [("wg", "ws_code", "m.py", 14), ("code", "codeNo", "m.py", 12)], "rename": [],
                                       "source_from": {"wg": [E], "code": [R]}})
    [two, _] = join_pairs([two_src], [("e", "e1", [{"ws_code": "A1"}], E), ("r", "e2", [{"codeNo": "A1"}], R)])
    assert "r.code에 있는 값 1행(예: 'A1')" in two.fact


def test_join_pairs는_이름만_같은_필드를_가진_다른_입력을_세지_않고_못_정한_까닭을_남긴다():
    """재생 판 #45 1·3: c-8 L54의 원천 키를 같은 이름 필드를 가진 달력 키에서 셌고 L184의 상대를 기준표로 적었다. 출처와 맞는 입력이 없거나 키 필드가 없거나 여럿이면
    세지 않는다 — `fact`는 비고 `why`에 쪽과 까닭. 입력 쪽 출처가 메시지인데 안 읽었으면 `lacking`(표본이면 셀 수 있다)."""
    from src.application.walk import join_pairs
    from src.domain.case import MergeHit

    m = MergeHit(path="m.py", line=54, text="", left=["code"], right=["lk"], how="left", sources=[("lk", "lc", "m.py", 154)],
                 source_from={"lk": ["param:handle.records"]}, left_from=["rediskey:ref"], right_from=["param:handle.records"])
    cal = ("cal:days", "e1", [{"lc": "A1", "code": "C1"}] * 4, "rediskey:cal:days")                   # 같은 이름 필드를 가진 다른 입력
    ref = ("ref", "e2", [{"code": "A1"}, {"code": "A2"}], "rediskey:ref")
    msg = ("src.t[0]@7", "e3", [{"lc": "A1"}, {"lc": "A9"}], "topic:src.t")
    [got] = join_pairs([m], [cal, ref, msg])
    assert got.fact.startswith("m.py:L54(left) 키 lk ← 입력 필드 lc(m.py:L154): src.t[0]@7 2행 중 키 공백 0 · ref.code에 있는 값 1행(예: 'A1')")
    [miss] = join_pairs([m], [cal, ref])
    assert (miss.fact, miss.unpaired, miss.lacking) == ("", False, True)
    assert miss.why == "입력 쪽 — 그 프레임은 클래스가 받는 값(handle.records)에서 오는데 이 걷기가 그 입력을 안 읽었다"
    assert join_pairs([m], [cal, msg])[0].why == "상대 쪽 — 그 프레임은 ref에서 오는데 이 걷기가 그 입력을 안 읽었다"
    two = ("src.u[0]@1", "e4", [{"lc": "A2"}], "topic:src.u")
    assert join_pairs([m], [ref, msg, two])[0].why == "입력 쪽 — 출처와 맞고 키 필드를 가진 입력이 여럿이다(src.t[0]@7, src.u[0]@1)"
    assert join_pairs([m], [ref, ("src.t[0]@7", "e3", [{"id": 1}], "topic:src.t")])[0].why == "입력 쪽 — src.t[0]@7에 키 필드 lc가 없다"
    assert join_pairs([m.model_copy(update={"source_from": {}})], [cal, ref, msg])[0].why == "입력 쪽 — 코드에서 그 프레임이 어디서 오는지 못 따라갔다"
    both = ("src.t[0]@7", "e3", [{"lc": "A1", "code": "A1"}], "topic:src.t")
    assert join_pairs([m.model_copy(update={"left_from": ["topic:src.t"]})], [ref, both])[0].why == "두 쪽이 같은 입력 src.t[0]@7이다"


def test_join_pairs의_공백_짝은_코드가_병합_전에_NA로_바꾸는_값을_따른다():
    """재생 판 #45 4: pandas 병합은 null 키끼리만 짝을 짓고 빈 문자열·공백 문자열은 값이다. c-8 원천의 공백 3,077행은 코드의 빈 값 바꾸기(`replace("", NA)`)에 안 걸리는
    값이라 상대의 없음 값과 짝이 될 수 없는데, 공백끼리 짝이라고 보아 짝 0을 놓쳤다. 쪽마다 그 피연산자의 길에서 만난 NA 바꾸기(열 한정이면 그 키·입력 필드만)를 적용한 값의
    같음으로 센다."""
    from src.application.walk import join_pairs
    from src.domain.case import MergeHit

    m = MergeHit(path="m.py", line=60, text="", left=["wg"], right=["wgc"], how="outer", chained=("fillna", "-"), sources=[("wg", "wg_code", "m.py", 154)],
                 source_from={"wg": ["topic:src.t"]}, left_from=["topic:src.t"], right_from=["rediskey:ref"],
                 nulls=[("left", "", "value", "", "m.py:L11")])
    ref = ("ref", "e2", [{"wgc": "G1"}, {"wgc": None}], "rediskey:ref")
    spaces = ("src.t[0]@7", "e3", [{"wg_code": " "}] * 3 + [{"wg_code": "L9"}], "topic:src.t")
    [got] = join_pairs([m], [spaces, ref])
    assert got.unpaired and "키 공백 3(NA 0행 · 상대와 짝 0행 — 병합 전 NA 바꾸기 m.py:L11) · ref.wgc에 있는 값 0행 · 없는 값 1행(예: 'L9')" in got.fact
    empty = ("src.t[0]@7", "e3", [{"wg_code": ""}] * 3 + [{"wg_code": "L9"}], "topic:src.t")
    caught = join_pairs([m], [empty, ref])[0]
    assert not caught.unpaired and "키 공백 3(NA 3행 · 상대와 짝 3행 — 병합 전 NA 바꾸기 m.py:L11)" in caught.fact      # 바꾸기에 걸리면 상대 None과 짝
    bare = m.model_copy(update={"nulls": []})
    assert join_pairs([bare], [empty, ref])[0].unpaired                                                                  # 바꾸기가 없으면 빈 문자열은 값
    assert not join_pairs([bare], [empty, ("ref", "e2", [{"wgc": ""}], "rediskey:ref")])[0].unpaired                     # 빈 문자열끼리는 같은 값이다
    other_col = m.model_copy(update={"nulls": [("left", "line_cd", "value", "", "m.py:L12"), ("right", "", "value", "", "m.py:L13")]})
    assert join_pairs([other_col], [empty, ref])[0].unpaired                                                             # 다른 열·다른 쪽의 바꾸기는 안 건다
    regex = m.model_copy(update={"nulls": [("left", "wg_code", "regex", "^\\s*$", "m.py:L11")]})
    assert not join_pairs([regex], [spaces, ref])[0].unpaired                                                            # 정규식은 그 키의 입력 필드 열 한정


async def test_걷기는_병합_클래스의_짝을_사실로_적고_짝_0에_채움값이_이어_온_값이면_멈춤_꼬리와_unpaired에_적는다():
    """실접속 판 #33 2-b c-8: ⑱의 채움 사실은 입력 필드가 모든 행에 같은 값일 때만 서서, 대부분 공백 + 기준표에 없는 값 하나인 원천에서는 멈춤이 `입력이 다 정상`뿐이었고
    판정이 병합 뒤 채움을 결함으로 읽었다. 짝은 사실 줄로(이미 읽은 입력으로 — 읽기 수 밖), 짝 0이고 채움값이 이어 온 나쁜 단일값과 같으면 멈춤 꼬리 + `Walk.unpaired`.
    홉·다음 칸은 그대로, 센 병합의 `겹침을 못 센다` 주는 빠진다. ⑱이 서면 그것이 먼저다."""
    from src.domain.case import MergeHit

    rows = [{"code": f"A{i}", "wg": "-", "lvl": "x"} for i in range(3)]

    def table(events):
        return {("code.resources", "W0"): _res("W0", [("in:{line}", "rediskey")]),
                ("redis.get", "in:L1"): {"type": "string", "value": json.dumps({"record": rows, "metadata": {"event_type": "W1"}})},
                ("code.resources", "W1"): _res("W1", [("src:{line}", "rediskey"), ("ref", "rediskey")]),
                ("redis.get", "src:L1"): {"type": "string", "value": json.dumps(events)},
                ("redis.get", "ref"): {"type": "string", "value": json.dumps({"codes": [{"code": "B1"}, {"code": "B2"}]})}}
    merge = MergeHit(path="w1.py", line=5, text="a.merge(b, left_on='code', right_on='ws', how='outer').fillna('-')", left=["code"], right=["ws"],
                     how="outer", chained=("fillna", "-"), sources=[("ws", "wsCode", "w1.py", 3)], source_from={"ws": ["rediskey:src:{line}"]}, left_from=["rediskey:ref"], right_from=["rediskey:src:{line}"])
    both = (("lvl", "x"), ("wg", "-"))

    async def walked(merges, events):
        lookup = _Lookup({("W0", both): FilterScan(hits=[HIT], checked=["wg", "lvl"], files=["w0.py", "proc/job.py"]),
                          ("W1", (("wg", "-"),)): FilterScan(files=["w1.py"], merges=merges)})
        runner = _Reads(table(events))
        walk = (await run_walk(_state(), runner=runner, classes=frozenset({"W0", "W1"}), class_services={"W0": ("a",), "W1": ("a",)},
                               lookup=lookup, clock=lambda: T0))["walk"]
        return walk, runner

    mostly_blank = [{"id": i, "wsCode": ""} for i in range(3)] + [{"id": 3, "wsCode": "ZZ9"}]
    walk, runner = await walked([merge], mostly_blank)
    base = ("w1.py:L5(outer) 키 ws ← 입력 필드 wsCode(w1.py:L3): src:L1 4행 중 키 공백 3(NA 0행 · 상대와 짝 0행 — 병합 전 NA 바꾸기 없음) · ref.code에 있는 값 0행 · "
            "없는 값 1행(예: 'ZZ9')")
    tail = f"병합 짝 0 — 채움값 fillna('-')은 짝 없음의 결과: {base}"
    assert walk.stopped == f"입력이 다 정상 — W1 · {tail} (단일값이 든 비교식 proc/job.py:L50)"
    assert walk.unpaired == tail and walk.fill == "" and f"W1: 병합 짝 {base}" in walk.facts
    assert not any("겹침을 못 센다" in n for n in walk.notes)
    plain, plain_runner = await walked([], mostly_blank)
    assert walk.hops == plain.hops and walk.rungs == plain.rungs and walk.reads == plain.reads and runner.ran == plain_runner.ran   # 읽기는 그대로
    # 채움값이 이어 온 값과 다르거나 짝이 하나라도 있으면 멈춤은 전처럼 — 짝 사실 줄만
    for merges, events, fact in (([merge.model_copy(update={"chained": ("fillna", "?")})], mostly_blank, f"W1: 병합 짝 {base}"),
                                 ([merge], mostly_blank + [{"id": 4, "wsCode": "B1"}], "W1: 병합 짝 w1.py:L5(outer) 키 ws ← 입력 필드 wsCode(w1.py:L3): src:L1 5행 중 "
                                                                                       "키 공백 3(NA 0행 · 상대와 짝 0행 — 병합 전 NA 바꾸기 없음) · ref.code에 있는 값 1행(예: 'B1') · "
                                                                                       "없는 값 1행(예: 'ZZ9')")):
        other, _ = await walked(merges, events)
        assert other.stopped == "입력이 다 정상 — W1 (단일값이 든 비교식 proc/job.py:L50)" and other.unpaired == "" and fact in other.facts
    # 입력 필드가 모든 행에 같은 값이면 ⑱의 채움 사실이 먼저다
    blank, _ = await walked([merge], [{"id": i, "wsCode": ""} for i in range(4)])
    assert blank.fill.startswith("병합 뒤 fillna('-')가 이어 온 단일값") and blank.unpaired == "" and "병합 짝 0" not in blank.stopped


def test_표본이_필요한_병합은_읽은_입력에_키의_입력_필드가_없고_상대_키는_있을_때뿐이다():
    """R3-5z ㉞ → ㊱: 입력 쪽 프레임이 클래스가 받는 값(메시지)에서 오는데 읽은 입력이 그것을 못 대면(안 읽음·키 필드 없음) 그 토픽 끝 표본으로 셀 수 있다. 상대 쪽을
    못 정하거나 입력 쪽 출처가 메시지가 아니면(다른 자원을 안 읽음) 표본으로도 못 센다."""
    from src.application.walk import _lacks_source
    from src.domain.case import MergeHit

    merge = MergeHit(path="w1.py", line=5, text="", left=["code"], right=["ws"], how="outer", chained=("fillna", "-"), sources=[("ws", "wsCode", "w1.py", 3)],
                     source_from={"ws": ["param:handle.rows"]}, left_from=["rediskey:ref"], right_from=["param:handle.rows"])
    ref = ("ref", "e2", [{"code": "B1"}], "rediskey:ref")
    assert _lacks_source(merge, [ref]) and _lacks_source(merge, [ref, ("t[0]@1", "e3", [{"id": 1}], "topic:t")])     # 안 읽음 · 키 필드 없음
    assert not _lacks_source(merge, [ref, ("t[0]@1", "e1", [{"wsCode": ""}], "topic:t")])                            # 읽은 입력으로 센다
    assert not _lacks_source(merge, [("x", "e3", [{"code": "B1"}], "rediskey:x")])                                     # 상대 쪽을 못 정하면 표본도 못 센다
    assert not _lacks_source(merge.model_copy(update={"source_from": {"ws": ["rediskey:src"]}}), [ref])                  # 메시지가 아니다
    assert not _lacks_source(merge.model_copy(update={"sources": []}), [ref])


async def test_읽은_입력에_병합_키_필드가_없으면_걷기_뒤에_그_클래스의_토픽_끝_표본으로_센다():
    """R3-5z ㉞(실접속 판 #33 2-b 4): 세기는 이미 읽은 입력으로 — 모자라면(멈출 클래스의 그 병합인데 읽은 입력에 키의 입력 필드가 하나도 없고 상대 키는 읽었다) 그
    클래스의 토픽 입력 끝 표본(`kafka.tail`, 유형 세기의 표본 건수)으로 센다. 걷기가 끝난 뒤라 읽기 수 밖이고 번호만 걷기 읽기 뒤로 잇는다. 섞인 토픽이면 다른 유형의
    메시지가 섞이니 그 필드가 든 행만 센다. 표본을 못 읽으면 그 사실 줄."""
    from src.domain.case import MergeHit

    rows = [{"code": f"A{i}", "wg": "-", "lvl": "x"} for i in range(3)]
    messages = [{"partition": 0, "offset": i, "value": v} for i, v in enumerate([{"wsCode": ""}, {"wsCode": ""}, {"wsCode": "ZZ9"}, {"kind": "other"}])]

    def table(tail=True):
        out = {("code.resources", "W0"): _res("W0", [("in:{line}", "rediskey")]),
               ("redis.get", "in:L1"): {"type": "string", "value": json.dumps({"record": rows, "metadata": {"event_type": "W1"}})},
               ("code.resources", "W1"): _res("W1", [("t.src", "topic"), ("ref", "rediskey")]),
               ("kafka.offsets", "t.src"): _offsets(40, 100),
               ("redis.get", "ref"): {"type": "string", "value": json.dumps({"codes": [{"code": "B1"}, {"code": "B2"}]})}}
        if tail:
            out[("kafka.tail", "t.src")] = {"topic": "t.src", "messages": messages}
        return out
    merge = MergeHit(path="w1.py", line=5, text="", left=["code"], right=["ws"], how="outer", chained=("fillna", "-"), sources=[("ws", "wsCode", "w1.py", 3)],
                     source_from={"ws": ["param:handle.rows"]}, left_from=["rediskey:ref"], right_from=["param:handle.rows"])
    lookup = _Lookup({("W0", (("lvl", "x"), ("wg", "-"))): FilterScan(hits=[HIT], checked=["wg", "lvl"], files=["w0.py", "proc/job.py"]),
                      ("W1", (("wg", "-"),)): FilterScan(files=["w1.py"], merges=[merge])})

    async def walked(sample, tail=True):
        runner = _Reads(table(tail))
        out = await run_walk(_state(), runner=runner, classes=frozenset({"W0", "W1"}), class_services={"W0": ("a",), "W1": ("a",)}, lookup=lookup,
                             pair_sample=sample, clock=lambda: T0)
        return out["walk"], out["plan_tasks"], runner

    walk, tasks, runner = await walked(20)
    base = ("w1.py:L5(outer) 키 ws ← 입력 필드 wsCode(w1.py:L3): t.src 끝 표본 4건(키 필드가 든 행만) 3행 중 키 공백 2(NA 0행 · 상대와 짝 0행 — 병합 전 NA 바꾸기 "
            "없음) · ref.code에 있는 값 0행 · 없는 값 1행(예: 'ZZ9')")
    assert f"W1: 병합 짝 {base}" in walk.facts
    assert walk.unpaired == f"병합 짝 0 — 채움값 fillna('-')은 짝 없음의 결과: {base}" and walk.stopped.startswith(f"입력이 다 정상 — W1 · {walk.unpaired}")
    [tail] = [t for t in tasks if t.action == "kafka.tail"]
    last = max(int(t.id.split("-")[1]) for t in tasks if t is not tail)
    assert tail.params == {"topic": "t.src", "limit": 20} and tail.walked and tail.id == f"t-{last + 1}"                      # 읽기 수 밖 — 번호만 뒤로
    plain, plain_tasks, _ = await walked(0)
    assert plain.reads == walk.reads and plain.hops == walk.hops and plain.rungs == walk.rungs                                   # 표본은 읽기 수·홉·칸을 안 바꾼다
    assert not any(t.action == "kafka.tail" for t in plain_tasks) and plain.unpaired == "" and not any("병합 짝" in f for f in plain.facts)
    # 표본이 센 키는 못 정했다는 주가 없고, 표본이 없으면 그 주가 남는다(R3-5z ㊱)
    undecided = ("W1: 병합식 w1.py:L5 키 ws의 입력을 못 정했다(입력 쪽 — 그 프레임은 클래스가 받는 값(handle.rows)에서 오는데 이 걷기가 그 입력을 안 읽었다)"
                 " — 겹침을 못 센다")
    assert undecided in plain.notes and not any("입력을 못 정했다" in n for n in walk.notes)
    failed, _, _ = await walked(20, tail=False)
    assert "W1: 병합 짝 표본 t.src를 못 읽었다 — 대본 없음" in failed.facts and failed.unpaired == ""
    messages[:] = [m["value"] for m in messages]                                                    # 스텁(재생)의 tail은 값 그대로 준다 — 같은 셈
    bare, _, _ = await walked(20)
    assert bare.unpaired == walk.unpaired and f"W1: 병합 짝 {base}" in bare.facts


# ── R3-5z ㉑ — 쓰기 경로는 그 키를 싣는 명령의 토픽 줄만(측정 #35 후속 2) ──

async def test_받는_쪽이_키를_선언하지_않으면_쓰기_경로는_그_키를_싣는_명령의_토픽_줄에_없는_토픽_출력을_건너뛴다():
    """측정 #35 후속 2: `topic`이 알람 토픽에서 데이터 토픽으로 다시 대입되는 함수에서 쓰기 경로가 알람 토픽 쓰기 줄과 그 키를 짝지었다. 받는 쪽이 그 키를 선언하지 않을 때
    (메시지 필드로 잇는 길) 조회가 준 그 키의 토픽 줄에 없는 토픽 출력은 건너뛴다 — 같은 조회 결과를 쓰므로 조회 수는 그대로다. 토픽 줄을 모르면(None) 전처럼."""
    from src.domain.case import MessageKeyHit, MessageKeys

    w1 = ("W1 (x.py:L1) [dt-core · batch]\n  읽기 1:\n    t.raw [topic] — W1._run (x.py:L9)\n"
          "  쓰기 3:\n    t.alarm [topic] — W1._run (x.py:L3)\n    t.cmd [topic] — W1._run (x.py:L6)\n    in:{line} [rediskey] — W1._run (x.py:L8)")
    table = {("code.resources", "W0"): _res("W0", [("in:{line}", "rediskey")]), ("code.resources", "W1"): w1,
             ("redis.get", "in:L1"): None, ("code.uses", "in:{line}"): USES_W1, ("kafka.offsets", "t.raw"): _offsets(40, 100)}
    kw = dict(classes=frozenset({"W0", "W1"}), class_services={"W0": ("a",), "W1": ("a",)}, declared_by={"in:{line}": ("a",)},
              subscriptions={"a": ("t.raw",), "b": ("t.alarm", "t.cmd")}, clock=lambda: T0)
    hit = MessageKeyHit(service="b", field="target", path="load/l.py", line=9, filled_path="x.py", filled_line=8, carries=True)
    asked = []

    def keys(lines):
        async def message_keys(topic, services, writer, *, at=(), service="", repo=""):
            asked.append(topic)
            return MessageKeys(hits=[hit], topic_lines=lines)
        return message_keys

    tail = "b(config 구독 선언 · 메시지 필드 target에서 키 이름을 받아 쓴다 load/l.py:L9 · 쓴 쪽 명령의 target= 인자에 이 키 x.py:L8) → in:L1"
    walk = (await run_walk(_state(), runner=_Reads(table), message_keys=keys(["x.py:L6"]), **kw))["walk"]
    assert walk.hops[1].write_path == f"→ t.cmd(코드의 쓰기 줄 x.py:L6) → {tail}" and asked == ["t.alarm", "t.cmd"]     # 알람 토픽 줄은 건너뛴다 — 조회 수는 그대로
    asked.clear()
    walk = (await run_walk(_state(), runner=_Reads(table), message_keys=keys(None), **kw))["walk"]
    assert walk.hops[1].write_path == f"→ t.alarm(코드의 쓰기 줄 x.py:L3) → {tail} / → t.cmd(코드의 쓰기 줄 x.py:L6) → {tail}"  # 모르면 전처럼
    assert asked == ["t.alarm", "t.cmd"]


async def test_쓰기_구간에_그_키가_없으면_쓰기_경로는_읽기_구간의_같은_키_자리로_그_키를_싣는_명령의_토픽_줄을_묻는다():
    """측정 #36 걷기 21b: `<알람 정리 파이프라인>`의 키는 인덱스에 읽기로만 적혀(루프 리터럴 config 키) 쓰기 구간의 키 자리가 비었다 — 조회가 키 줄 없이 불려 토픽 줄이
    None이었고 알람 토픽 꼬리가 남았다. 쓰기 구간에 그 키가 없으면 `code.resources` 글 전체(읽기 구간 포함)에서 같은 키 이름의 자리로 채운다. 쓰기 구간에 있으면 그것만."""
    from src.domain.case import MessageKeyHit, MessageKeys

    def resources(lines):
        return "W1 (x.py:L1) [dt-core · batch]\n" + lines

    reads_only = resources("  읽기 3:\n    t.raw [topic] — W1._run (x.py:L9)\n    cfg:{line} [rediskey] — W1._run (x.py:L5)\n"
                           "    in:{line} [rediskey] — W1._run (x.py:L8)\n"
                           "  쓰기 2:\n    t.alarm [topic] — W1._run (x.py:L3)\n    t.cmd [topic] — W1._run (x.py:L6)")
    both = resources("  읽기 2:\n    t.raw [topic] — W1._run (x.py:L9)\n    in:{line} [rediskey] — W1._run (x.py:L8)\n"
                     "  쓰기 3:\n    t.alarm [topic] — W1._run (x.py:L3)\n    t.cmd [topic] — W1._run (x.py:L6)\n    in:{line} [rediskey] — W1._run (x.py:L7)")
    kw = dict(classes=frozenset({"W0", "W1"}), class_services={"W0": ("a",), "W1": ("a",)}, declared_by={"in:{line}": ("a",)},
              subscriptions={"a": ("t.raw",), "b": ("t.alarm", "t.cmd")}, clock=lambda: T0)
    hit = MessageKeyHit(service="b", field="target", path="load/l.py", line=9, filled_path="x.py", filled_line=8, carries=True)
    asked = []

    async def message_keys(topic, services, writer, *, at=(), service="", repo=""):
        asked.append((topic, at))
        return MessageKeys(hits=[hit], topic_lines=["x.py:L6"] if at else None)                    # 키 줄을 주면 그 키의 토픽 줄을 안다

    def table(w1):
        return {("code.resources", "W0"): _res("W0", [("in:{line}", "rediskey")]), ("code.resources", "W1"): w1,
                ("redis.get", "in:L1"): None, ("code.uses", "in:{line}"): USES_W1, ("kafka.offsets", "t.raw"): _offsets(40, 100)}

    tail = "b(config 구독 선언 · 메시지 필드 target에서 키 이름을 받아 쓴다 load/l.py:L9 · 쓴 쪽 명령의 target= 인자에 이 키 x.py:L8) → in:L1"
    walk = (await run_walk(_state(), runner=_Reads(table(reads_only)), message_keys=message_keys, **kw))["walk"]
    assert walk.hops[1].write_path == f"→ t.cmd(코드의 쓰기 줄 x.py:L6) → {tail}"                       # 알람 토픽 꼬리가 없다
    assert asked == [("t.alarm", ("x.py:L8",)), ("t.cmd", ("x.py:L8",))]                                  # 읽기 구간의 그 키 자리만 — 조회 수는 그대로
    asked.clear()
    walk = (await run_walk(_state(), runner=_Reads(table(both)), message_keys=message_keys, **kw))["walk"]
    assert walk.hops[1].write_path == f"→ t.cmd(코드의 쓰기 줄 x.py:L6) → {tail}"
    assert asked == [("t.alarm", ("x.py:L7",)), ("t.cmd", ("x.py:L7",))]                                  # 쓰기 구간에 있으면 그 자리만


# ── R3-5z ㊱ — c-8 모양 걷기(재생 판 #45 7) ──

async def test_c8_모양의_걷기는_L54_L184_키의_입력을_원천_메시지로_L184_상대를_달력_키로_세고_짝_0_꼬리는_원천_공백_키에_붙는다():
    """재생 판 #45 7: 녹화는 사내에 있어 c-8 모양을 옮긴 고정물로 — 실제 병합식 조회(실제 인덱스로 피연산자 출처를 거슬러 간다)와 걷기. 원천 메시지 3,200행 중
    작업조 키 필드가 공백 3,077행(병합 전 바꾸기는 빈 문자열만 NA로 — 공백 문자열은 안 걸린다), 달력 키 789행에도 원천과 같은 이름의 라인 필드가 있다. L54·L184 키의 입력은
    원천 메시지, L184 상대는 달력 키, 짝 0 꼬리는 원천 공백 키(L60)에 붙는다. 홉·다음 칸·읽기 수는 병합식 없이 돈 걷기와 같다."""
    from src.domain.envelope import ProbeResult
    from src.infrastructure.deployed_code import DeployedCode
    from src.knowledge import index as ix
    from src.knowledge.flow import Name
    from src.knowledge.schema import Deployment, Service, Topology
    from tests.support import LM, line_merge_source

    files = {"wk/__init__.py": "", LM: line_merge_source()}

    class Reader:
        async def snapshot(self, repo, commit):
            return ProbeResult.succeeded(dict(files), source="s", clock=lambda: T0)

    class Src:
        async def files(self):
            return sorted(files)

        async def read(self, path):
            return files.get(path)

    code = DeployedCode(Reader(), Topology(services={"proc": Service(repo="dt-proc", role="가공한다")}), Deployment(), gbm="mx", fct="gumi", clock=lambda: T0)
    code.attach_index(await ix.build_index({"dt-proc": Src()}, names=[Name("rediskey", "ref:master", "redis_key.master"),
                                                                       Name("rediskey", "cal:days", "redis_key.calendar")], commits={"dt-proc": "c2"}))
    out_rows = [{"code": f"A{i}", "wg": "-", "lvl": "x"} for i in range(3)]
    source = {"rows": [{"line_cd": f"A{i % 9}", "wg_code": " " if i < 3077 else "L9"} for i in range(3200)]}
    master = [{"code": f"A{i}", "wg_code": None if i % 4 == 0 else f"G{i}", "wg_name": f"n{i}"} for i in range(9)]
    calendar = [{"code": f"A{i % 9}" if i % 7 else "", "line_cd": f"A{(i + 3) % 9}", "day": i} for i in range(789)]
    pointer = {"topic": "src.t", "partition": 0, "offset": 7}
    table = {("code.resources", "W0"): _res("W0", [("in:{line}", "rediskey")]),
             ("redis.get", "in:L1"): {"type": "string", "value": json.dumps({"record": out_rows, "metadata": {"event_type": "LineMerger", "source": pointer}})},
             ("code.resources", "LineMerger"): _res("LineMerger", [("cal:days", "rediskey"), ("ref:master", "rediskey")]),
             ("redis.get", "cal:days"): {"type": "string", "value": json.dumps(calendar)},
             ("redis.get", "ref:master"): {"type": "string", "value": json.dumps(master)},
             ("kafka.message_at", "src.t"): {**pointer, "begin": 0, "end": 9, "found": True, "bytes": 30,
                                              "message": {"partition": 0, "offset": 7, "timestamp": None, "key": None, "value": source}}}
    w0 = _Lookup({("W0", (("lvl", "x"), ("wg", "-"))): FilterScan(hits=[HIT], checked=["wg", "lvl"], files=["w0.py", "proc/job.py"])})

    async def walked(with_merges: bool):
        async def lookup(name, *, fields, **params):
            if name != "LineMerger":
                return await w0(name, fields=fields, **params)
            scan = await code.filter_lines(name, fields=fields)
            return scan if with_merges else scan.model_copy(update={"merges": []})
        runner = _Reads(table)
        walk = (await run_walk(_state(), runner=runner, classes=frozenset({"W0", "LineMerger"}), class_services={"W0": ("a",), "LineMerger": ("a",)},
                               lookup=lookup, clock=lambda: T0))["walk"]
        return walk, runner

    walk, runner = await walked(True)
    l54 = (f"{LM}:L54(left) 키 line_key ← 입력 필드 line_cd({LM}:L154): src.t[0]@7 3200행 중 키 공백 0 · ref:master.code에 있는 값 3200행(예: 'A0', 'A1', 'A2', …)"
           " · 없는 값 0행")
    l184 = (f"{LM}:L184(inner) 키 line_key ← 입력 필드 line_cd({LM}:L154): src.t[0]@7 3200행 중 키 공백 0 · cal:days.code에 있는 값 3200행(예: 'A0', 'A1', 'A2', …)"
            " · 없는 값 0행")
    l60 = (f"{LM}:L60(outer) 키 wg ← 입력 필드 wg_code({LM}:L154): src.t[0]@7 3200행 중 키 공백 3077(NA 0행 · 상대와 짝 0행 — 병합 전 NA 바꾸기 {LM}:L11) · "
           "ref:master.wg_code에 있는 값 0행 · 없는 값 123행(예: 'L9')")
    assert [f for f in walk.facts if "병합 짝" in f] == [f"LineMerger: 병합 짝 {x}" for x in (l54, l60, l184)]
    assert walk.unpaired == f"병합 짝 0 — 채움값 fillna('-')은 짝 없음의 결과: {l60}" and walk.unpaired in walk.stopped
    assert walk.stopped.startswith("입력이 다 정상 — LineMerger · ") and not any("입력을 못 정했다" in n for n in walk.notes)
    plain, plain_runner = await walked(False)
    assert walk.hops == plain.hops and walk.rungs == plain.rungs and walk.reads == plain.reads and runner.ran == plain_runner.ran


# ── R3-5z ㊲ — 같은 이름 키의 쪽·잘린 추적·c-8 모양 2(프레임 출처 추적 고치기) ──

def test_join_pairs는_같은_이름_키를_만든_자리의_쪽으로_입력과_상대를_고르고_잘린_추적은_못_따라갔다로_적는다():
    """사람 요청 12-09 5: 키 이름이 두 쪽에 같으면(`on=`) 열이 왼쪽 키에 있다는 것만으로 왼쪽으로 보아, 오른쪽 피연산자에서 만든 키의 상대가 자기 자신이 됐다. 병합식 조회가
    실은 쪽(`source_side`)으로 고른다. 3: 추적이 상한에 잘린 쪽(`cut`)은 받는 값이 아니라 `못 따라갔다(추적 상한에서 잘렸다)`."""
    from src.application.walk import join_pairs, join_unmatched
    from src.domain.case import MergeHit

    m = MergeHit(path="m.py", line=9, text="", left=["lk"], right=["lk"], how="inner", sources=[("lk", "lc", "m.py", 5)], source_side={"lk": "right"},
                 source_from={"lk": ["param:run.records"]}, left_from=["rediskey:cal"], right_from=["param:run.records"])
    cal = ("cal", "e1", [{"lk": "A0", "lc": "A0"}, {"lk": "C1", "lc": "C1"}], "rediskey:cal")
    msg = ("src.t[0]@7", "e2", [{"lc": "A0"}, {"lc": "Z0"}], "topic:src.t")
    [got] = join_pairs([m], [cal, msg])
    assert got.fact == "m.py:L9(inner) 키 lk ← 입력 필드 lc(m.py:L5): src.t[0]@7 2행 중 키 공백 0 · cal.lk에 있는 값 1행(예: 'A0') · 없는 값 1행(예: 'Z0')"
    [cut] = join_pairs([m.model_copy(update={"source_from": {"lk": []}, "cut": ["lk"]})], [cal, msg])
    assert cut.why == "입력 쪽 — 코드에서 그 프레임이 어디서 오는지 못 따라갔다(추적 상한에서 잘렸다)"
    [(_, why)] = join_unmatched([MergeHit(path="m.py", line=3, text="", left=["a"], right=["b"], right_from=["rediskey:cal"], cut=["left"])],
                                [("cal", "e1", [{"b": 1}], "rediskey:cal")])
    assert why == "키 필드(a ↔ b)의 입력을 못 정했다: 왼쪽 — 코드에서 그 프레임이 어디서 오는지 못 따라갔다(추적 상한에서 잘렸다)"


async def test_c8_모양_2의_걷기는_kwargs_단계와_파이프라인을_거쳐_같은_이름_키도_원천_메시지_쪽으로_세고_두_쪽이_같은_입력이_없다():
    """사람 요청 12-09 완료 기준(c-8)의 모양: 처리 클래스가 파이프라인 단계를 `**kwargs`로 받고 파이프라인이 기반 읽기에서 기준표·달력을 읽는다. 첫 병합(outer)의 작업조 키는
    원천 3,200행 중 공백 3,077(NA 0 · 짝 0)이고 기준표에 있는 값 0 · 없는 값 123 — 멈춤 꼬리. 같은 병합의 같은 이름 키 둘은 1446/655, 마지막 병합(`on=` 같은 이름 키) 대
    달력 282/1819. 두 쪽이 같은 입력·못 정한 키가 없다. 홉·다음 칸·읽기는 병합식 없이 돈 걷기와 같다."""
    from src.domain.envelope import ProbeResult
    from src.infrastructure.deployed_code import DeployedCode
    from src.knowledge import index as ix
    from src.knowledge.flow import Name
    from src.knowledge.schema import Deployment, Service, Topology
    from tests.support import LM2, line_merge2_source

    text = line_merge2_source()
    files = {"wk/__init__.py": "", LM2: text}

    class Reader:
        async def snapshot(self, repo, commit):
            return ProbeResult.succeeded(dict(files), source="s", clock=lambda: T0)

    class Src:
        async def files(self):
            return sorted(files)

        async def read(self, path):
            return files.get(path)

    def at(snippet):
        return next(i for i, line in enumerate(text.splitlines(), 1) if snippet in line)

    code = DeployedCode(Reader(), Topology(services={"proc": Service(repo="dt-proc", role="가공한다")}), Deployment(), gbm="mx", fct="gumi", clock=lambda: T0)
    code.attach_index(await ix.build_index({"dt-proc": Src()}, names=[Name("rediskey", "ref:master", "redis_key.master"), Name("rediskey", "cal:days", "redis_key.calendar"),
                                                                       Name("rediskey", "audit:rows", "redis_key.audit")], commits={"dt-proc": "c2"}))

    def line_of(i):
        if i < 1099:
            return "", ""
        return ("N0", "A0") if i < 1099 + 282 else ("N1", "A1") if i < 1099 + 1446 else ("X0", "Z0")
    source = {"rows": [{"wg_code": " " if i < 3077 else "L9", "line_nm": line_of(i)[0], "line_cd": line_of(i)[1]} for i in range(3200)]}
    master = [{"main_key": None if k % 4 == 0 else f"G{k}", "line_name": f"N{k}", "line_key": f"A{k}", "wg_name": f"n{k}"} for k in range(9)]
    calendar = [{"line_key": "A0" if i % 3 == 0 else f"C{i}", "line_cd": f"A{i % 9}", "day": i} for i in range(789)]
    out_rows = [{"code": f"A{i}", "wg": "-", "lvl": "x"} for i in range(3)]
    pointer = {"topic": "src.t", "partition": 0, "offset": 7}
    table = {("code.resources", "W0"): _res("W0", [("in:{line}", "rediskey")]),
             ("redis.get", "in:L1"): {"type": "string", "value": json.dumps({"record": out_rows, "metadata": {"event_type": "LineMerger2", "source": pointer}})},
             ("code.resources", "LineMerger2"): _res("LineMerger2", [("cal:days", "rediskey"), ("ref:master", "rediskey")]),
             ("redis.get", "cal:days"): {"type": "string", "value": json.dumps(calendar)},
             ("redis.get", "ref:master"): {"type": "string", "value": json.dumps(master)},
             ("kafka.message_at", "src.t"): {**pointer, "begin": 0, "end": 9, "found": True, "bytes": 30,
                                              "message": {"partition": 0, "offset": 7, "timestamp": None, "key": None, "value": source}}}
    w0 = _Lookup({("W0", (("lvl", "x"), ("wg", "-"))): FilterScan(hits=[HIT], checked=["wg", "lvl"], files=["w0.py", "proc/job.py"])})

    async def walked(with_merges: bool):
        async def lookup(name, *, fields, **params):
            if name != "LineMerger2":
                return await w0(name, fields=fields, **params)
            scan = await code.filter_lines(name, fields=fields)
            return scan if with_merges else scan.model_copy(update={"merges": []})
        runner = _Reads(table)
        walk = (await run_walk(_state(), runner=runner, classes=frozenset({"W0", "LineMerger2"}), class_services={"W0": ("a",), "LineMerger2": ("a",)},
                               lookup=lookup, clock=lambda: T0))["walk"]
        return walk, runner

    walk, runner = await walked(True)
    out, days, key, na = at("out = master.merge"), at("days = kwargs"), at('{"wg": r.get("wg_code")'), at(".replace(")
    head = f"{LM2}:L{out}(outer) 키"
    first = (f"{head} wg ← 입력 필드 wg_code({LM2}:L{key}): src.t[0]@7 3200행 중 키 공백 3077(NA 0행 · 상대와 짝 0행 — 병합 전 NA 바꾸기 {LM2}:L{na}) · "
             "ref:master.main_key에 있는 값 0행 · 없는 값 123행(예: 'L9')")
    facts = [f for f in walk.facts if "병합 짝" in f]
    assert f"LineMerger2: 병합 짝 {first}" in facts
    assert walk.unpaired == f"병합 짝 0 — 채움값 fillna('-')은 짝 없음의 결과: {first}" and walk.unpaired in walk.stopped
    blank = f"키 공백 1099(NA 1099행 · 상대와 짝 0행 — 병합 전 NA 바꾸기 {LM2}:L{na})"
    assert any(f.startswith(f"LineMerger2: 병합 짝 {head} line_name ← 입력 필드 line_nm") and f"{blank} · ref:master.line_name에 있는 값 1446행(예: 'N0', 'N1') · 없는 값 655행(예: 'X0')" in f
               for f in facts)
    assert any(f.startswith(f"LineMerger2: 병합 짝 {head} line_key ← 입력 필드 line_cd") and f"{blank} · ref:master.line_key에 있는 값 1446행(예: 'A0', 'A1') · 없는 값 655행(예: 'Z0')" in f
               for f in facts)
    assert any(f.startswith(f"LineMerger2: 병합 짝 {LM2}:L{days}(inner) 키 line_key ← 입력 필드 line_cd") and "cal:days.line_key에 있는 값 282행(예: 'A0') · 없는 값 1819행" in f
               for f in facts)
    assert len(facts) == 4 and not any("두 쪽이 같은 입력" in n or "입력을 못 정했다" in n for n in walk.notes)
    plain, plain_runner = await walked(False)
    assert walk.hops == plain.hops and walk.rungs == plain.rungs and walk.reads == plain.reads and runner.ran == plain_runner.ran
