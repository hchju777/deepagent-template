"""노드가 쥔 통제 경계 — 게이트·소독·상한·무raise."""
from src.application.fakes import ExplodingRunner, ScriptedRunner
from src.application.nodes import make_nodes, route_after_select, runnable_tasks
from src.application.state import CaseState
from src.domain.case import EvidenceRef, Hypothesis, PlanTask
from src.domain.investigation import TaskOutcome

from tests.application.conftest import deps_for, ok, plan, task


def _ev(evidence_id: str) -> EvidenceRef:
    return EvidenceRef(id=evidence_id, source="s", summary="x")


# ── select 게이트 ───────────────────────────────────────────────────

def test_입력_증거가_전부_있어야_실행_가능하다(case):
    """`any()`가 아니라 `all()`이다.

    재계산 태스크는 "원천값"과 "로직 명세" 둘 다 있어야 성립한다. 하나만 있어도
    돌리면 절반의 입력으로 기대값을 만들고, 그게 실제와 다른 것을 "이상 발견"으로
    보고한다 — **틀린 케이스가 아니라 없는 이상을 만들어 내는 것**이라 더 나쁘다.
    """
    state = CaseState(case=case, evidence=[_ev("t-1.e1")], plan_tasks=[
        task("t-9", input_evidence_ids=["t-1.e1", "t-2.e1"])])
    assert runnable_tasks(state) == []

    state = state.model_copy(update={"evidence": [_ev("t-1.e1"), _ev("t-2.e1")]})
    assert [t.id for t in runnable_tasks(state)] == ["t-9"]


def test_입력_증거가_없는_태스크는_바로_실행된다(case):
    state = CaseState(case=case, plan_tasks=[task("t-1")])
    assert [t.id for t in runnable_tasks(state)] == ["t-1"]


def test_우선순위가_낮은_것부터_동률이면_FIFO(case):
    state = CaseState(case=case, plan_tasks=[
        task("t-1", priority=50), task("t-2", priority=10),
        task("t-3", priority=50), task("t-4", priority=1)])
    assert [t.id for t in runnable_tasks(state)] == ["t-4", "t-2", "t-1", "t-3"]


def test_pending이_아닌_태스크는_다시_안_고른다(case):
    state = CaseState(case=case, plan_tasks=[
        task("t-1", status="ok"), task("t-2", status="running"),
        task("t-3", status="error"), task("t-4")])
    assert [t.id for t in runnable_tasks(state)] == ["t-4"]


async def test_select는_병렬_폭만큼만_running으로_굴린다(case):
    nodes = make_nodes(deps_for(ScriptedRunner(), parallel_width=2))
    state = CaseState(case=case, plan_tasks=[task(f"t-{i}") for i in range(1, 5)])
    patch = await nodes["select"](state)
    assert [t.id for t in patch["plan_tasks"]] == ["t-1", "t-2"]
    assert all(t.status == "running" for t in patch["plan_tasks"])


def test_라우터는_select가_굴린_것만_발사한다(case):
    """이번 라운드 몫만 정확히 잡아야 한다 — 지난 라운드의 ok/error는 안 섞인다."""
    state = CaseState(case=case, plan_tasks=[
        task("t-1", status="ok"), task("t-2", status="running"),
        task("t-3", status="running"), task("t-4", status="pending")])
    sends = route_after_select(state)
    assert [s.arg["task"]["id"] for s in sends] == ["t-2", "t-3"]
    assert all(s.arg["case"]["id"] == "c-1" for s in sends)


def test_굴린_것이_없으면_integrate로_간다(case):
    state = CaseState(case=case, plan_tasks=[task("t-1", status="ok")])
    assert route_after_select(state) == "integrate"


# ── 소독 (규율 4) ──────────────────────────────────────────────────

async def test_만들어진_태스크의_수명주기_필드는_코드가_덮어쓴다(case):
    """10b에서 이 자리에 LLM이 들어온다.

    `{"status": "ok", "result_evidence_ids": ["ev-9"]}`를 실어 보내면 그 태스크는
    실행되지 않은 채 "끝난 것"이 되어 select 게이트를 통째로 우회한다. 그리고
    있지도 않은 증거 id가 State에 들어간다.
    """
    dirty = PlanTask(id="t-1", goal="g", role="data_prober", action="redis.get", params={"key": "k"}, status="ok",
                     result_summary="봤다고 치자", result_evidence_ids=["ev-9"],
                     error="아무 말")
    nodes = make_nodes(deps_for(ScriptedRunner(), first_tasks=[dirty]))
    patch = await nodes["frame"](CaseState(case=case))
    got = patch["plan_tasks"][0]
    assert (got.status, got.result_summary, got.result_evidence_ids, got.error) \
        == ("pending", None, [], None)


async def test_태스크_개수_상한을_넘겨_만들면_잘린다(case):
    nodes = make_nodes(deps_for(ScriptedRunner(),
                                first_tasks=[task(f"t-{i}") for i in range(10)],
                                max_tasks=3))
    patch = await nodes["frame"](CaseState(case=case))
    assert len(patch["plan_tasks"]) == 3


# ── execute 무raise ────────────────────────────────────────────────

async def test_실행기가_던져도_라운드가_살아남는다(case):
    """**대본이 아니라 실제로 던지는 실행기**로 본다.

    대본 실행기는 예약된 `status="error"`를 돌려줄 뿐이라 "얌전히 실패를 보고한
    것"이고, 그걸로는 방어를 지워도 초록이다. 이 리포에서 `ScriptedAdapter`가
    똑같은 거짓 초록을 만든 적이 있다.

    LangGraph에서 Send 가지 하나의 예외는 superstep 전체를 실패시켜 **같은 라운드의
    성공한 가지까지 지운다.**
    """
    nodes = make_nodes(deps_for(ExplodingRunner("대상이 터졌다")))
    patch = await nodes["execute"]({"task": task("t-1").model_dump(mode="json"),
                                    "case": case.model_dump(mode="json")})
    done = patch["plan_tasks"][0]
    assert done.status == "error"
    assert "RuntimeError" in done.error and "대상이 터졌다" in done.error
    assert patch["evidence"] == []


async def test_실행기가_낸_증거만_State에_오른다(case):
    """LLM이 "ev-9를 봤다"고 말해도 도구가 안 만들었으면 없어야 한다(규율 3)."""
    made = EvidenceRef(id="t-1.e1", source="redis.get", summary="512")
    runner = ScriptedRunner({"t-1": TaskOutcome(task_id="t-1", status="ok",
                                                summary="읽었다", evidence=[made])})
    nodes = make_nodes(deps_for(runner))
    patch = await nodes["execute"]({"task": task("t-1").model_dump(mode="json"),
                                    "case": case.model_dump(mode="json")})
    assert [e.id for e in patch["evidence"]] == ["t-1.e1"]
    assert patch["plan_tasks"][0].result_evidence_ids == ["t-1.e1"]


# ── integrate의 상한 ───────────────────────────────────────────────

async def test_상한에_닿으면_계속하자는_결정을_무시한다(case):
    nodes = make_nodes(deps_for(ScriptedRunner(), max_rounds=3))
    patch = await nodes["integrate"](CaseState(case=case, round=3,
                                               plan_tasks=[task("t-1")]))
    assert patch["decision"] == "conclude"
    assert patch["stopped_by"] == "max_rounds"


async def test_상한_전이면_계속하고_라운드가_오른다(case):
    nodes = make_nodes(deps_for(ScriptedRunner(), max_rounds=3))
    patch = await nodes["integrate"](CaseState(case=case, round=1,
                                               plan_tasks=[task("t-1")]))
    assert (patch["decision"], patch["round"]) == ("continue", 2)


async def test_돌릴_것이_없으면_빈_라운드를_안_돈다(case):
    """계속하자는데 실행 가능 태스크가 없으면 상한까지 빈 라운드를 돈다.

    그러면 보고서가 "N라운드 조사했다"고 적는데 실제로는 아무것도 안 했다 —
    **한 일이 없는 것이 한 일이 많은 것처럼 보이는** 형태라 조용히 거짓말이 된다.
    """
    nodes = make_nodes(deps_for(ScriptedRunner(), max_rounds=9))
    patch = await nodes["integrate"](CaseState(case=case, round=1,
                                               plan_tasks=[task("t-1", status="ok")]))
    assert patch["stopped_by"] == "no_runnable"


async def test_integrate가_새_태스크를_내면_계속한다(case):
    """"돌릴 것 없음" 판정은 방금 만들어진 태스크까지 합쳐서 본다."""
    async def adds(state):
        return {"decision": "continue", "plan_tasks": [task("t-2")]}

    nodes = make_nodes(deps_for(ScriptedRunner(), integrate=adds, max_rounds=9))
    patch = await nodes["integrate"](CaseState(case=case, round=1,
                                               plan_tasks=[task("t-1", status="ok")]))
    assert patch["decision"] == "continue"


def test_없는_증거를_인용하면_맞는_모양을_알려준다():
    """**"틀렸다"만 알려 주면 같은 형식으로 다시 틀린다.**

    이 메시지는 다음 라운드의 `<버려진 태스크>`로 리드에게 돌아간다. 사내
    측정에서 리드가 태스크 id(`t-5`)를 증거 id 자리에 썼고, 그때 우리가 돌려준
    말에는 **무엇이 맞는 모양인지가 없었다.**
    """
    from src.application.nodes import _accept_hypotheses

    kept, complaints = _accept_hypotheses(
        {"hypotheses": [Hypothesis(id="h-1", statement="가설", status="supported",
                                   supporting_ids=["t-5"])]},
        have={"t-5.e1"})
    assert kept[0].status == "open" and kept[0].supporting_ids == []
    assert len(complaints) == 1
    assert "t-5" in complaints[0]
    assert ".e" in complaints[0], "맞는 모양을 안 알려 준다"


# ── 거부 뒤 되묻기 ─────────────────────────────────────────────────────
#
# 두 번째 전체 트레이스에서 리드가 질의를 좁힌 유일한 계기는 `<버려진 태스크>`에서
# 자기 질의가 그 값 그대로 버려진 것을 본 일이었고, 그게 늘 한 라운드 뒤였다.


def _dup_of_t1():
    """t-1과 **같은 질의**(같은 action·params) — `done`에 걸려 거부된다."""
    return task("t-2", params={"key": "k-t-1"})


def _fresh_read(task_id="t-2"):
    """이름 인자가 없는 읽기 — 증거가 없어도 "찾지 않고 댔다"에 안 걸린다."""
    return task(task_id, action="mongo.list_collections", params={})


async def test_거부가_있으면_그_자리에서_한_번_되묻는다(case):
    from src.application.nodes import REDO_MARK, REDO_NOTE

    seen = []

    async def lead(state):
        seen.append(list(state.llm_errors))
        if len(seen) == 1:
            return {"decision": "continue", "plan_tasks": [_dup_of_t1()]}
        return {"decision": "continue", "plan_tasks": [_fresh_read()]}

    nodes = make_nodes(deps_for(ScriptedRunner(), integrate=lead, max_rounds=9))
    patch = await nodes["integrate"](CaseState(case=case, round=1,
                                               plan_tasks=[task("t-1", status="ok")]))
    assert len(seen) == 2
    # 되물을 때 **거부 사유가 그 프롬프트의 `<버려진 태스크>`에 실린다** — 다음 라운드가 아니라.
    assert any(e.startswith(REDO_MARK) and "t-2" in e for e in seen[1]), seen[1]
    # 되물은 답이 첫 답을 통째로 대신한다.
    assert [t.action for t in patch["plan_tasks"]] == ["mongo.list_collections"]
    assert patch["decision"] == "continue"
    # 첫 답의 거부는 기록에 남되, 되물었다는 표시가 붙는다 — 진단이 셀 수 있게.
    assert any(e.endswith(REDO_NOTE) for e in patch["llm_errors"]), patch["llm_errors"]


async def test_거부가_없으면_한_번만_묻는다(case):
    calls = []

    async def lead(state):
        calls.append(1)
        return {"decision": "continue", "plan_tasks": [_fresh_read()]}

    nodes = make_nodes(deps_for(ScriptedRunner(), integrate=lead, max_rounds=9))
    await nodes["integrate"](CaseState(case=case, round=1,
                                       plan_tasks=[task("t-1", status="ok")]))
    assert len(calls) == 1


async def test_찍은_이름은_거부가_아니라_되묻지_않는다(case):
    """"찾지 않고 이름을 댔다"는 **받았다는 기록**이다. 그걸로 되물으면 "받았는데 왜
    다시 묻나"가 되고, 증거가 없는 라운드마다 되묻게 된다."""
    calls = []

    async def lead(state):
        calls.append(1)
        return {"decision": "continue", "plan_tasks": [task("t-2", params={"key": "guess"})]}

    nodes = make_nodes(deps_for(ScriptedRunner(), integrate=lead, max_rounds=9))
    patch = await nodes["integrate"](CaseState(case=case, round=1,
                                               plan_tasks=[task("t-1", status="ok")]))
    assert len(calls) == 1
    assert any("찾지 않고" in e for e in patch["llm_errors"])


async def test_되물어도_거부되면_세_번은_안_묻는다(case):
    from src.application.nodes import REDO_NOTE

    calls = []

    async def lead(state):
        calls.append(1)
        return {"decision": "continue", "plan_tasks": [_dup_of_t1()]}

    nodes = make_nodes(deps_for(ScriptedRunner(), integrate=lead, max_rounds=9))
    patch = await nodes["integrate"](CaseState(case=case, round=1,
                                               plan_tasks=[task("t-1", status="ok")]))
    assert len(calls) == 2
    assert patch["plan_tasks"] == []
    refusals = [e for e in patch["llm_errors"] if "받지 않는다" in e]
    assert len(refusals) == 2 and refusals[0].endswith(REDO_NOTE)
    assert not refusals[1].endswith(REDO_NOTE)


async def test_마지막_라운드에는_되묻지_않는다(case):
    """어차피 상한으로 끝나는 라운드다 — 되물어 봐야 그 태스크는 안 돈다."""
    calls = []

    async def lead(state):
        calls.append(1)
        return {"decision": "continue", "plan_tasks": [_dup_of_t1()]}

    nodes = make_nodes(deps_for(ScriptedRunner(), integrate=lead, max_rounds=3))
    patch = await nodes["integrate"](CaseState(case=case, round=3,
                                               plan_tasks=[task("t-1", status="ok")]))
    assert len(calls) == 1 and patch["stopped_by"] == "max_rounds"


async def test_되묻기가_실패하면_첫_답으로_간다(case):
    """한 번 더 물어본 것이 라운드를 죽이면 안 된다 — 첫 답에서 받은 것은 그대로 돌고,
    실패 사유는 기록에 남는다."""
    calls = []

    async def lead(state):
        calls.append(1)
        if len(calls) == 1:
            return {"decision": "continue", "plan_tasks": [_dup_of_t1(), _fresh_read("t-3")]}
        return {"decision": "conclude", "stopped_by": "llm_error",
                "llm_errors": ["integrate: 2회 시도 실패 — 죽었다"]}

    nodes = make_nodes(deps_for(ScriptedRunner(), integrate=lead, max_rounds=9))
    patch = await nodes["integrate"](CaseState(case=case, round=1,
                                               plan_tasks=[task("t-1", status="ok")]))
    assert [t.id for t in patch["plan_tasks"]] == ["t-3"]
    assert patch["decision"] == "continue" and not patch.get("stopped_by")
    assert any("죽었다" in e for e in patch["llm_errors"])


async def test_되묻기를_끄면_한_번만_묻는다(case):
    import dataclasses

    calls = []

    async def lead(state):
        calls.append(1)
        return {"decision": "continue", "plan_tasks": [_dup_of_t1()]}

    deps = dataclasses.replace(deps_for(ScriptedRunner(), integrate=lead, max_rounds=9),
                               redo_on_rejection=False)
    await make_nodes(deps)["integrate"](CaseState(case=case, round=1,
                                                  plan_tasks=[task("t-1", status="ok")]))
    assert len(calls) == 1


# ── 대기 중인 태스크의 손질 ────────────────────────────────────────────


async def test_대기_중인_태스크는_같은_id로_다시_내면_갱신이다(case):
    """**로컬 대역 측정에서 잡힌 것이다.** 새 라운드의 태스크가 늘 앞 순위(10·20·30)라
    frame에서 40·50으로 낸 t-4·t-5는 폭 3에서 영원히 안 돌았고, 리드가 그걸 눈치채고
    다시 냈더니 "이미 있는 id"로 거부됐다. `taken`이 막을 것은 끝난 id의 부활이다."""
    async def lead(state):
        return {"decision": "continue",
                "plan_tasks": [task("t-4", priority=5, params={"key": "k-t-4"})]}

    nodes = make_nodes(deps_for(ScriptedRunner(), integrate=lead, max_rounds=9))
    waiting = task("t-4", status="pending", priority=40, params={"key": "k-t-4"})
    patch = await nodes["integrate"](CaseState(case=case, round=2,
                                               plan_tasks=[task("t-1", status="ok"), waiting]))
    assert [(t.id, t.priority, t.status) for t in patch["plan_tasks"]] == [("t-4", 5, "pending")]
    assert not [e for e in patch["llm_errors"] if "받지 않는다" in e], patch["llm_errors"]


async def test_끝난_태스크의_id는_여전히_받지_않는다(case):
    """갱신 허용이 끝난 태스크의 부활까지 열면 안 된다 — 그게 원래 `taken`의 이유다."""
    async def lead(state):
        return {"decision": "continue", "plan_tasks": [task("t-1", params={"key": "k-t-1"})]}

    nodes = make_nodes(deps_for(ScriptedRunner(), integrate=lead, max_rounds=9))
    patch = await nodes["integrate"](CaseState(case=case, round=2,
                                               plan_tasks=[task("t-1", status="ok")]))
    assert patch["plan_tasks"] == []
    assert any("이미 있는 태스크 id" in e for e in patch["llm_errors"])


async def test_대기_중인_질의를_새_id로_내면_그_태스크의_갱신이다(case):
    """리드는 "그 읽기를 원한다"고 말한 것이지 id를 아는 게 아니다. 로컬 대역 측정에서
    굶던 t-4와 같은 읽기를 t-12로 냈다가 거부 → 되물음 → 결정적 읽기 증발로 이어졌다."""
    async def lead(state):
        return {"decision": "continue",
                "plan_tasks": [task("t-12", priority=10, goal="다시", params={"key": "k-t-4"})]}

    nodes = make_nodes(deps_for(ScriptedRunner(), integrate=lead, max_rounds=9))
    waiting = task("t-4", status="pending", priority=40, params={"key": "k-t-4"})
    patch = await nodes["integrate"](CaseState(case=case, round=2,
                                               plan_tasks=[task("t-1", status="ok"), waiting]))
    assert [(t.id, t.priority, t.goal) for t in patch["plan_tasks"]] == [("t-4", 10, "다시")]
    assert not [e for e in patch["llm_errors"] if "받지 않는다" in e], patch["llm_errors"]


async def test_되물은_답은_첫_답에서_받은_것을_버리지_않는다(case):
    """되물음은 거부된 것을 고쳐 받으려는 것이다. 통째로 바꾸면 첫 답의 결정적 읽기가
    되물은 답에 없을 때 사라진다 — 로컬 대역 측정에서 `gumi-mx-sink` 오프셋이 그랬다."""
    calls = []

    async def lead(state):
        calls.append(1)
        if len(calls) == 1:
            return {"decision": "continue",
                    "plan_tasks": [task("t-1", params={"key": "k-t-1"}),      # 끝난 id → 거부
                                   _fresh_read("t-9")]}                       # 결정적 읽기
        return {"decision": "continue",
                "plan_tasks": [_fresh_read("t-11"),                           # 같은 읽기, 새 id
                               task("t-10", action="kafka.list_topics", params={})]}

    nodes = make_nodes(deps_for(ScriptedRunner(), integrate=lead, max_rounds=9))
    patch = await nodes["integrate"](CaseState(case=case, round=1,
                                               plan_tasks=[task("t-1", status="ok")]))
    assert len(calls) == 2
    # 첫 답의 t-9는 남고, 같은 읽기를 새 id로 또 낸 t-11은 하나로 접힌다.
    assert [t.id for t in patch["plan_tasks"]] == ["t-9", "t-10"]


async def test_되물은_답이_첫_답의_것을_빼도_남는다(case):
    calls = []

    async def lead(state):
        calls.append(1)
        if len(calls) == 1:
            return {"decision": "continue",
                    "plan_tasks": [task("t-1", params={"key": "k-t-1"}), _fresh_read("t-9")]}
        return {"decision": "continue",
                "plan_tasks": [task("t-10", action="kafka.list_topics", params={})]}

    nodes = make_nodes(deps_for(ScriptedRunner(), integrate=lead, max_rounds=9))
    patch = await nodes["integrate"](CaseState(case=case, round=1,
                                               plan_tasks=[task("t-1", status="ok")]))
    assert [t.id for t in patch["plan_tasks"]] == ["t-9", "t-10"]


async def test_되물을_때_첫_답에서_받은_것이_대기_태스크로_실린다(case):
    """**사내 세 번째 트레이스에서 잡힌 것이다.** 첫 답의 받은 것을 안 실으면 예시의 다음
    번호가 그대로라 리드가 같은 id로 **다른** 읽기를 내고, 합칠 때 그 id가 첫 답의 받은
    읽기를 덮는다 — 좁힌 `mongo.find`가 그렇게 `redis.scan`으로 바뀌어 사라졌다."""
    from src.application.briefing import next_task_number

    seen = []

    async def lead(state):
        seen.append(state)
        if len(seen) == 1:
            return {"decision": "continue",
                    "plan_tasks": [task("t-1", params={"key": "k-t-1"}),      # 끝난 id → 거부
                                   _fresh_read("t-8")]}                       # 받는다
        return {"decision": "continue",
                "plan_tasks": [task(f"t-{next_task_number(state)}",
                                    action="kafka.list_topics", params={})]}

    nodes = make_nodes(deps_for(ScriptedRunner(), integrate=lead, max_rounds=9))
    patch = await nodes["integrate"](CaseState(case=case, round=1,
                                               plan_tasks=[task("t-1", status="ok")]))
    again = seen[1]
    assert [(t.id, t.status) for t in again.plan_tasks] == [("t-1", "ok"), ("t-8", "pending")]
    assert next_task_number(again) == 9
    assert [(t.id, t.action) for t in patch["plan_tasks"]] == [
        ("t-8", "mongo.list_collections"), ("t-9", "kafka.list_topics")]



async def test_브리핑이_준_이름은_찍은_것이_아니다(case):
    """`<데이터 흐름>` 블록이 준 이름을 리드가 쓰면 "찾지 않고 댔다"가 아니다. 3b 측정에서
    블록에 적힌 컨슈머 그룹 이름이 매 판 그렇게 찍혔다 — 계측기가 블록에 **불리한** 거짓
    양성을 냈고, 그 숫자로는 블록의 효과를 잴 수 없다."""
    async def lead(state):
        return {"decision": "continue",
                "plan_tasks": [task("t-2", params={"key": "from-flow"})]}

    nodes = make_nodes(deps_for(ScriptedRunner(), integrate=lead, max_rounds=9,
                                known_names="sink\nfrom-flow"))
    patch = await nodes["integrate"](CaseState(case=case, round=1,
                                               plan_tasks=[task("t-1", status="ok")]))
    assert not any("찾지 않고" in e for e in patch["llm_errors"]), patch["llm_errors"]


async def test_템플릿_이름을_채운_값은_찍은_것이_아니다(case):
    """config의 `hb:{service}`를 리드가 `hb:sink`로 채워 부른 것이 여섯 판 전부에서 "찾지 않고
    이름을 댔다"로 찍혔다(3b). 템플릿의 `{` 앞부분이 아는 이름에 있으면 채운 값은 찾은 것이다."""
    async def lead(state):
        return {"decision": "continue",
                "plan_tasks": [task("t-2", params={"key": "hb:sink"})]}

    nodes = make_nodes(deps_for(ScriptedRunner(), integrate=lead, max_rounds=9,
                                known_names="hb:{service}"))
    patch = await nodes["integrate"](CaseState(case=case, round=1,
                                               plan_tasks=[task("t-1", status="ok")]))
    assert not any("찾지 않고" in e for e in patch["llm_errors"]), patch["llm_errors"]


# ── 원천 재집계의 입력 증거 (11b 3b) ───────────────────────────────────

def test_소독은_expect의_증거를_입력_증거로_강제한다():
    """리드가 `input_evidence_ids`를 비워 내도 코드가 넣는다(규율 4) — 그래야 select 게이트가 그 증거가
    생긴 뒤에만 돌린다. 이미 있으면 그대로."""
    from src.application.nodes import _sanitize_task
    expect = {"evidence": "t-1.e1", "path": "n"}
    kept = _sanitize_task(task("t-5", action="recompute.count", params={"collection": "c", "filter": {}, "expect": expect},
                               input_evidence_ids=["t-1.e1", "t-2.e1"], status="ok"))
    assert kept.status == "pending" and kept.input_evidence_ids == ["t-1.e1", "t-2.e1"]
    forced = _sanitize_task(task("t-6", action="recompute.count", params={"collection": "c", "filter": {}, "expect": expect}))
    assert forced.input_evidence_ids == ["t-1.e1"]
    plain = _sanitize_task(task("t-7", params={"key": "k", "expect": "not-a-dict"}))
    assert plain.input_evidence_ids == []


def test_expect가_가리키는_증거가_생기기_전에는_안_돈다(case):
    from src.application.nodes import _sanitize_task
    from tests.application.conftest import state_with
    t = _sanitize_task(task("t-6", action="recompute.count", params={
        "collection": "c", "filter": {}, "expect": {"evidence": "t-1.e1", "path": "n"}}))
    assert runnable_tasks(state_with(case, plan_tasks=[t])) == []
    ev = EvidenceRef(id="t-1.e1", source="rest.query entry='x'", summary="s")
    assert [x.id for x in runnable_tasks(state_with(case, plan_tasks=[t], evidence=[ev]))] == ["t-6"]


async def test_중복_질의_거부_사유에_기존_증거_id가_있다(case):
    """리드는 같은 읽기를 다시 낸다 — 거부만 하면 "왜"를 모른 채 또 낸다(사내 실측에서 세 번). 그 결과가 어느 증거에
    있는지를 사유에 적어 주면 거기를 읽는다."""
    from src.application.graph import build_engine
    from src.domain.case import EvidenceRef
    from src.domain.investigation import TaskOutcome

    runner = ScriptedRunner({"t-1": TaskOutcome(task_id="t-1", status="ok", summary="봤다",
                                                evidence=[EvidenceRef(id="t-1.e1", source="redis.get key=k-t-1",
                                                                      summary="값", body="{}")])})
    duplicate = task("t-7", params={"key": "k-t-1"})                 # t-1과 같은 질의, 새 id
    deps = deps_for(runner, first_tasks=[task("t-1")], integrate=plan([duplicate]), max_rounds=2)
    final = await build_engine(deps).ainvoke(CaseState(case=case))
    refused = [e for e in final["llm_errors"] if "t-7" in e and "이미 한 읽기" in e]
    assert refused and "t-1.e1" in refused[0]


# ── R3-1 ① — frame 전 입구 노드 ──

async def test_입구_노드는_frame_전에_접수를_읽고_대상_키를_State에_둔다(case):
    import dataclasses
    import json

    from src.application.fakes import ScriptedRunner
    from src.application.graph import build_engine
    from src.application.intake_map import IntakeSpec
    from src.domain.case import EvidenceRef
    from src.domain.investigation import TaskOutcome

    def ok(task_id, data, source):
        return TaskOutcome(task_id=task_id, status="ok", summary=source,
                           evidence=[EvidenceRef(id=f"{task_id}.e1", source=source, summary="x", body="raw")])

    rest = {"response": [{"group": "L1", "title": "Alarm"}]}
    value = {"type": "string", "value": json.dumps({"info": {"group": "L1", "title": "Alarm"}, "data": [], "event_type": "Writer"})}
    runner = ScriptedRunner({"t-0": ok("t-0", rest, "rest.query entry='summary_badge'"),
                             "t-0-1": ok("t-0-1", value, "redis.get key='alarm:stats:L1'"),
                             "t-1": ok("t-1", value, "redis.get key='alarm:stats:L1'")},
                            raws={"t-0.e1": rest, "t-0-1.e1": value, "t-1.e1": value})
    spec = IntakeSpec(read=("rest.query", {"entry": "summary_badge", "params": {}}), fields=("group", "title"))
    seen = []

    async def frame(state):
        seen.append(state.target)
        return {"plan_tasks": []}

    patrol = case.model_copy(update={"origin": "patrol", "check": "badge_all_zero", "target": "L1/Alarm"})
    deps = deps_for(runner, intake=spec, declared={"rediskey": ("alarm:stats:L1",)}, classes=frozenset({"Writer"}))
    deps = dataclasses.replace(deps, frame=frame)
    final = CaseState.model_validate(await build_engine(deps).ainvoke(CaseState(case=patrol)))
    assert seen[0] is not None and seen[0].key == "alarm:stats:L1"                 # frame이 볼 때 이미 있다
    assert final.target.key == "alarm:stats:L1" and [t.id for t in final.plan_tasks] == ["t-0", "t-1"]
    assert (final.target.writer, final.target.writer_at) == ("Writer", "event_type")           # 엔진이 클래스 이름 집합을 넘긴다
    assert {e.id for e in final.evidence} == {"t-0.e1", "t-1.e1"}                       # 후보 읽기(t-0-1)는 State에 없다
    # 대본 경로(`check_discovery=False`)와 접수 읽기가 없는 케이스(사람이 연 것)는 입구를 안 돈다.
    runner.ran.clear()
    loose = dataclasses.replace(deps_for(runner, intake=spec, check_discovery=False), frame=frame)
    await build_engine(loose).ainvoke(CaseState(case=patrol))
    plain = dataclasses.replace(deps_for(runner), frame=frame)
    await build_engine(plain).ainvoke(CaseState(case=case))
    assert runner.ran == []


# ── R3-1 ② — 태스크 id를 입력으로 낸 태스크 ──

async def test_입력이_태스크_id면_그_태스크의_증거_id로_바꾸고_실패했으면_의존을_뗀다(case):
    """사내 측정 #6 c-2: t-7이 `input_evidence_ids=['t-6']`(태스크 id, 그 태스크는 실패)을 내 영영 못 돌고 t-8도 t-7을 기다려
    `no_runnable`로 끝났다 — 리드는 continue였다. 판정 인용(R2-4 ⑥)과 같은 규칙: 끝난 태스크면 그 증거 id로, 실패했으면 의존을
    떼고 기록, 아직 안 돌았으면 그 첫 증거 id(`t-7.e1`) — 게이트가 그 태스크가 끝날 때 열린다."""
    from src.application.nodes import _accept_tasks, _inputs_of
    from tests.application.conftest import state_with

    done_ok = task("t-1", status="ok", result_evidence_ids=["t-1.e1"])
    done_two = task("t-2", status="ok", result_evidence_ids=["t-2.e1", "t-2.e2"])
    failed = task("t-3", status="error", error="연결 거부")
    state = state_with(case, plan_tasks=[done_ok, done_two, failed])
    patch = {"plan_tasks": [task("t-4", input_evidence_ids=["t-1"]),
                            task("t-5", input_evidence_ids=["t-2", "t-1.e1"]),
                            task("t-6", input_evidence_ids=["t-3"]),
                            task("t-7", action="recompute.count", params={"collection": "c", "filter": {},
                                                                          "expect": {"evidence": "t-1", "path": "n"}}),
                            task("t-8", input_evidence_ids=["t-7"])]}
    kept, refused, records = _accept_tasks(patch, room=10, taken=frozenset(t.id for t in state.plan_tasks),
                                           inputs_of=_inputs_of(state))
    by_id = {t.id: t for t in kept}
    assert by_id["t-4"].input_evidence_ids == ["t-1.e1"]
    assert by_id["t-5"].input_evidence_ids == ["t-2.e1", "t-2.e2", "t-1.e1"]          # 둘이면 둘 다 — 증거는 전부 입력이다
    assert by_id["t-6"].input_evidence_ids == [] and refused == []                      # 실패한 태스크 — 의존을 떼고 받는다
    assert any("t-6" in r and "t-3" in r and "의존을 뗐다" in r for r in records), records
    assert by_id["t-7"].params["expect"]["evidence"] == "t-1.e1"                        # 기대값의 증거도 같은 규칙
    assert by_id["t-7"].input_evidence_ids == ["t-1.e1"]
    assert by_id["t-8"].input_evidence_ids == ["t-7.e1"]                                # 같은 답의 태스크 — 그 첫 증거를 기다린다


async def test_integrate가_실패한_태스크_id를_입력으로_낸_태스크의_의존을_떼고_기록한다(case):
    """(a)가 integrate 경로에 실제로 배선됐는지 — 실패한 t-1을 입력으로 낸 t-2는 의존이 떼여 바로 돈다."""
    async def cites(state):
        return {"decision": "continue", "plan_tasks": [task("t-2", input_evidence_ids=["t-1"])]}

    nodes = make_nodes(deps_for(ScriptedRunner(), integrate=cites, max_rounds=9))
    patch = await nodes["integrate"](CaseState(case=case, round=1,
                                               plan_tasks=[task("t-1", status="error", error="끊김")]))
    assert patch["decision"] == "continue"
    assert [t.input_evidence_ids for t in patch["plan_tasks"]] == [[]]
    assert any("t-2" in e and "t-1" in e and "의존을 뗐다" in e for e in patch["llm_errors"]), patch["llm_errors"]


async def test_대기만_있고_돌릴_것이_없으면_한_번_되묻고_그래도_없으면_no_runnable이다(case):
    """(c) 막힌 채 `no_runnable`로 끝내지 않는다 — 리드에게 무엇이 막혔는지 주고 한 번 더. 케이스당 한 번."""
    from src.application.nodes import BLOCKED_MARK, REDO_NOTE

    seen = []

    async def lead(state):
        seen.append(list(state.llm_errors))
        if len(seen) == 1:
            return {"decision": "continue", "plan_tasks": [task("t-9", input_evidence_ids=["없는.e1"])]}
        return {"decision": "continue", "plan_tasks": [task("t-10")]}

    nodes = make_nodes(deps_for(ScriptedRunner(), integrate=lead, max_rounds=9))
    patch = await nodes["integrate"](CaseState(case=case, round=1, plan_tasks=[task("t-1", status="ok")]))
    assert len(seen) == 2 and any(BLOCKED_MARK in e and "t-9" in e and "없는.e1 없음" in e for e in seen[1]), seen[1]
    assert patch["decision"] == "continue" and "stopped_by" not in patch
    assert {t.id for t in patch["plan_tasks"]} == {"t-9", "t-10"}
    stuck = []

    async def still(state):
        stuck.append(1)
        return {"decision": "continue", "plan_tasks": [task("t-9", input_evidence_ids=["없는.e1"])]}

    nodes = make_nodes(deps_for(ScriptedRunner(), integrate=still, max_rounds=9))
    patch = await nodes["integrate"](CaseState(case=case, round=1, plan_tasks=[task("t-1", status="ok")]))
    assert len(stuck) == 2 and patch["stopped_by"] == "no_runnable"
    # 되물어도 막혔으면 끝내되 왜 막혔는지가 기록에 남는다 — 되물음 꼬리가 없는 줄이 그것이다
    assert any(BLOCKED_MARK in e and "t-9(입력 없는.e1 없음)" in e and not e.endswith(REDO_NOTE) for e in patch["llm_errors"]), patch["llm_errors"]
    # 이미 한 번 되물은 케이스는 다시 안 묻는다
    stuck.clear()
    once = CaseState(case=case, round=2, plan_tasks=[task("t-1", status="ok")], llm_errors=["t-9: " + BLOCKED_MARK + " — t-9(입력 없는.e1 없음)"])
    patch = await nodes["integrate"](once)
    assert len(stuck) == 1 and patch["stopped_by"] == "no_runnable"


async def test_같은_답에서_거부되거나_접힌_id를_입력으로_대면_그_읽기의_증거로_바꾼다(case):
    """입구 노드가 접수를 먼저 읽으므로 리드의 "증상 재현" 읽기는 으레 중복으로 거부된다 — 그 id를 다음 태스크의 입력으로 대면
    (측정판에서 실제로 그랬다) 거부된 읽기의 결과로, 대기 중인 같은 읽기의 갱신으로 접힌 id는 그 태스크의 첫 증거로."""
    from src.application.nodes import _accept_tasks, _done, _evidence_of, _inputs_of, _taken, _waiting
    from tests.application.conftest import state_with

    done = task("t-1", status="ok", result_evidence_ids=["t-1.e1"])
    held = task("t-2")                                                   # 아직 안 돈 읽기 — 같은 질의를 새 id로 또 내면 갱신
    state = state_with(case, plan_tasks=[done, held])
    patch = {"plan_tasks": [task("t-5", params={"key": "k-t-1"}),       # t-1과 같은 읽기 — 거부
                            task("t-6", input_evidence_ids=["t-5"]),
                            task("t-7", params={"key": "k-t-2"}),       # t-2와 같은 읽기 — t-2의 갱신으로 접힌다
                            task("t-8", input_evidence_ids=["t-7"])]}
    kept, refused, records = _accept_tasks(patch, room=10, taken=_taken(state), done=_done(state), pending=frozenset({"t-2"}),
                                           waiting=_waiting(state), evidence_of=_evidence_of(state), inputs_of=_inputs_of(state))
    by_id = {t.id: t for t in kept}
    assert "t-5" not in by_id and any(r.startswith("t-5:") and "t-1.e1" in r for r in refused)
    assert by_id["t-6"].input_evidence_ids == ["t-1.e1"]
    assert "t-7" not in by_id and by_id["t-2"].goal == "목표 t-7"
    assert by_id["t-8"].input_evidence_ids == ["t-2.e1"]


async def test_앞_라운드에서_거부된_중복_읽기의_id를_입력으로_대면_그_기록의_증거로_바꾼다(case):
    """frame 답의 "증상 재현"(t-1)은 입구 노드가 이미 읽어 거부된다 — 다음 라운드에 리드가 t-1을 입력으로 댄 t-3은 그 기록의
    `그 결과는 t-0.e1`로 바로 돈다(보드에서 막혀 되묻기까지 갔다)."""
    from src.application.nodes import DUP_KIND, DUP_WHERE

    async def chains(state):
        return {"decision": "continue", "plan_tasks": [task("t-3", input_evidence_ids=["t-1"])]}

    nodes = make_nodes(deps_for(ScriptedRunner(), integrate=chains, max_rounds=9))
    state = CaseState(case=case, round=1, plan_tasks=[task("t-0", status="ok", result_evidence_ids=["t-0.e1"])],
                      evidence=[_ev("t-0.e1")],
                      llm_errors=[f"t-1{DUP_KIND} — 받지 않는다 (rest.query entry='x' params={{}}){DUP_WHERE}t-0.e1"])
    patch = await nodes["integrate"](state)
    assert patch["decision"] == "continue"
    assert [t.input_evidence_ids for t in patch["plan_tasks"]] == [["t-0.e1"]]


# ── R3-1 ③ — 등재·인자 검사는 받을 때 ──

def test_모르는_인자나_빠진_인자나_없는_action은_받을_때_거부하고_받는_인자를_같이_적는다():
    """사내 측정 #6: `redis.scan limit`·`mongo.count expect`가 **실행**에서 "모르는 인자"로 죽어 그 라운드를 잃었다 — 리드는 한 라운드
    뒤에야 안다. 받을 때 거부하면 거부 되묻기가 그 자리에서 고쳐 받는다. 실행기의 검사는 그대로다(마지막 방어선)."""
    from src.application.nodes import _accept_tasks

    patch = {"plan_tasks": [task("t-1", action="redis.scan", params={"pattern": "a*", "limit": 5}),
                            task("t-2", action="mongo.count", params={"collection": "c", "filter": {},
                                                                     "expect": {"evidence": "t-0.e1", "path": "n"}}),
                            task("t-3", action="recompute.count", params={"collection": "c", "filter": {}}),
                            task("t-4", action=None, params={}),
                            task("t-5", action="redis.scan", params={"pattern": "a*"})]}
    kept, refused, _ = _accept_tasks(patch, room=10)
    assert [t.id for t in kept] == ["t-5"]
    assert any(r.startswith("t-1: 받지 않는다 — ") and "모르는 인자 — limit" in r and "(인자: pattern" in r for r in refused), refused
    assert any(r.startswith("t-2: 받지 않는다 — ") and "모르는 인자 — expect" in r for r in refused)
    assert any(r.startswith("t-3: 받지 않는다 — ") and "필요한 인자가 없다 — expect" in r for r in refused)
    assert any(r.startswith("t-4: 받지 않는다 — ") and "action이 없다" in r for r in refused)


# ── R3-1b ③ — 입구가 이미 한 읽기를 또 내면 거부 기록에 다음 홉 ──

def test_입구가_이미_한_읽기를_또_내면_거부_기록에_다음_홉을_적는다():
    from src.application.nodes import _accept_tasks, _query

    same = task("t-2", action="rest.query", params={"entry": "summary_badge", "params": {}})
    hint = "다음 홉: code.uses name='alarm:stats:{line}' — 이 키를 누가 쓰나(값이 어디서 오나)"
    _, refused, _ = _accept_tasks({"plan_tasks": [same]}, room=5, done=frozenset({_query(same)}), evidence_of={_query(same): ["t-0.e1"]},
                                  hint=hint, hint_for=frozenset({"t-0.e1", "t-1.e1"}))
    assert refused == [f"t-2: 이미 한 읽기를 또 냈다 — 받지 않는다 (rest.query entry='summary_badge' params={{}}) — 그 결과는 t-0.e1 — "
                       f"입구 노드가 이미 읽었다. {hint}"]
    _, other, _ = _accept_tasks({"plan_tasks": [same]}, room=5, done=frozenset({_query(same)}), evidence_of={_query(same): ["t-5.e1"]},
                                hint=hint, hint_for=frozenset({"t-0.e1", "t-1.e1"}))
    assert other[0].endswith(f"그 결과는 t-5.e1 — {hint}")                                    # 리드 자신의 읽기 중복에도 홉은 붙는다(R3-1c ③)
    _, bare, _ = _accept_tasks({"plan_tasks": [same]}, room=5, done=frozenset({_query(same)}), evidence_of={_query(same): ["t-5.e1"]})
    assert bare[0].endswith("그 결과는 t-5.e1")                                                # 홉이 없으면(인덱스 없음) 안 붙는다
    # 홉 **자체**를 또 냈으면 "다음 홉: <그 홉>"은 제자리걸음이다(보드에서 그렇게 나왔다) — 예시의 첫 칸(그 결과를 입력으로 한 다음 읽기)으로 보낸다.
    hop = ("code.resources", {"name": "SummaryRefresh"})
    again = task("t-6", action=hop[0], params=hop[1])
    _, circular, _ = _accept_tasks({"plan_tasks": [again]}, room=5, done=frozenset({_query(again)}), evidence_of={_query(again): ["t-2.e1"]},
                                   hint="다음 홉: code.resources name='SummaryRefresh' — 쓴 쪽이 읽는 자원(입력)", hint_for=frozenset({"t-0.e1", "t-1.e1"}),
                                   hop=hop)
    assert circular[0].endswith("그 결과는 t-2.e1 — 그 홉은 이미 돌았다. 예시의 첫 칸(그 결과를 입력으로 한 다음 읽기)을 내라")


def test_거부_기록의_증거_id는_홉_안내가_붙어도_그대로_읽힌다(case):
    """거부 기록 되읽기(`_rejected_reads`)는 `그 결과는 ` 뒤를 전부 증거 id로 봤다 — 홉 안내가 붙은 줄에서는 마지막 id에 안내문이 섞였다(R3-1b ③
    이후 입구 중복에서 이미 그랬고, ③이 안내를 모든 중복에 붙이니 늘 그렇게 된다). id는 다음 ` — ` 앞까지다."""
    from src.application.nodes import DUP_KIND, DUP_WHERE, _rejected_reads

    hint = "다음 홉: code.resources name='W' — 쓴 쪽이 읽는 자원(입력)"
    state = CaseState(case=case, llm_errors=[f"t-2{DUP_KIND} — 받지 않는다 (redis.get key='k'){DUP_WHERE}t-0.e1, t-1.e1 — {hint}"])
    assert _rejected_reads(state) == {"t-2": ["t-0.e1", "t-1.e1"]}


async def test_integrate는_입구_결과로_다음_홉_힌트를_넘긴다(case):
    from src.domain.case import TargetPick

    async def again(state):
        return {"decision": "continue", "plan_tasks": [task("t-2", action="rest.query", params={"entry": "summary_badge", "params": {}})]}

    patrol = case.model_copy(update={"origin": "patrol", "check": "badge_all_zero", "target": "L1/Alarm"})
    state = CaseState(case=patrol, round=1, target=TargetPick(key="alarm:stats:L1", declared="alarm:stats:{line}", basis="b"),
                      plan_tasks=[task("t-0", action="rest.query", params={"entry": "summary_badge", "params": {}}, status="ok",
                                       result_evidence_ids=["t-0.e1"])])
    nodes = make_nodes(deps_for(ScriptedRunner(), integrate=again, max_rounds=9, redo_on_rejection=False, code_index=True))
    patch = await nodes["integrate"](state)
    assert any("입구 노드가 이미 읽었다. 다음 홉: code.uses name='alarm:stats:{line}'" in e for e in patch["llm_errors"]), patch["llm_errors"]


# ── R3-1c ② — 코드가 지정한 홉을 그대로 낸 태스크는 pinned ──

def test_코드가_지정한_홉과_같은_태스크만_pinned이고_리드가_단_pinned는_지운다():
    """측정 #8 P0 2: 다음 홉(`code.uses`)의 결과가 다음 라운드 프롬프트에서 "예산에서 빠졌다" — 코드가 보라고 한 것을 코드가 안 보여 줬다.
    받을 때 홉과 action·params가 같은 태스크에 `pinned`를 단다(브리핑이 그 증거 본문을 예산에서 빼지 않는다). 리드가 스스로 단 `pinned`는
    수명주기 필드처럼 코드가 지운다(규율 4)."""
    from src.application.nodes import _accept_tasks

    hop = ("code.resources", {"name": "SummaryRefresh"})
    patch = {"plan_tasks": [task("t-2", action="code.resources", params={"name": "SummaryRefresh"}),
                            task("t-3", action="code.resources", params={"name": "Other"}),
                            task("t-4", pinned=True)]}
    kept, _, _ = _accept_tasks(patch, room=10, hop=hop)
    assert [(t.id, t.pinned) for t in kept] == [("t-2", True), ("t-3", False), ("t-4", False)]
    from src.application.nodes import _sanitize_task
    assert _sanitize_task(task("t-9", walked=True, pinned=True)).walked is False                 # `walked`도 코드만 단다(R3-4 ②)
    kept, _, _ = _accept_tasks(patch, room=10)
    assert all(not t.pinned for t in kept)                                                 # 홉이 없으면 아무것도 안 단다


async def test_integrate는_입구_결과의_홉을_받을_때_넘긴다(case):
    from src.domain.case import TargetPick

    async def follows(state):
        return {"decision": "continue", "plan_tasks": [task("t-2", action="code.resources", params={"name": "SummaryRefresh"}),
                                                         task("t-3")]}

    patrol = case.model_copy(update={"origin": "patrol", "check": "badge_all_zero", "target": "L1/Alarm"})
    state = CaseState(case=patrol, round=1, target=TargetPick(key="alarm:stats:L1", declared="alarm:stats:{line}", basis="b",
                                                             writer="SummaryRefresh", writer_at="metadata.event_type"),
                      plan_tasks=[task("t-1", action="redis.get", params={"key": "alarm:stats:L1"}, status="ok", result_evidence_ids=["t-1.e1"])],
                      evidence=[_ev("t-1.e1")])
    patch = await nodes_for(follows, code_index=True)["integrate"](state)
    assert {t.id: t.pinned for t in patch["plan_tasks"]} == {"t-2": True, "t-3": False}


def nodes_for(integrate, **kw):
    return make_nodes(deps_for(ScriptedRunner(), integrate=integrate, max_rounds=9, **kw))


# ── R3-3 ② — 걷기 노드 ──

async def test_걷기_노드는_입구_뒤_frame_전에_돌고_State에_walk를_둔다(case):
    """입구가 키와 쓴 쪽을 골랐으면 코드가 상류를 걷는다 — frame이 볼 때 홉 표가 이미 있다. 인덱스가 없으면(홉도 없는 문) 안 돈다."""
    import dataclasses
    import json

    from src.application.fakes import ScriptedRunner
    from src.application.graph import build_engine
    from src.application.intake_map import IntakeSpec
    from tests.application.conftest import T0

    def ok(task_id, data, source):
        return TaskOutcome(task_id=task_id, status="ok", summary=source,
                           evidence=[EvidenceRef(id=f"{task_id}.e1", source=source, summary="x", body="raw")])

    rest = {"response": [{"group": "L1", "title": "Alarm"}]}
    value = {"type": "string", "value": json.dumps({"info": {"group": "L1", "title": "Alarm"}, "data": [], "event_type": "Writer"})}
    res_text = "Writer (w.py:L1) [dt-core · sink]\n  읽기 1:\n    src:L1 [rediskey] — Writer._run (w.py:L3)"
    src = {"type": "string", "value": json.dumps([{"a": "x"}, {"a": "x"}])}                   # 단일값 — 조회가 가지의 repo=로 간다(R3-4 ③)
    from src.domain.case import FilterScan
    looked = []

    async def lookup(name, *, fields, **params):
        looked.append((name, dict(fields), params))
        return FilterScan(files=["w.py"], checked=list(fields))
    runner = ScriptedRunner({"t-0": ok("t-0", rest, "rest.query entry='summary_badge'"), "t-0-1": ok("t-0-1", value, "redis.get key='alarm:stats:L1'"),
                             "t-1": ok("t-1", value, "redis.get key='alarm:stats:L1'"), "t-2": ok("t-2", res_text, "code.resources name='Writer'"),
                             "t-3": ok("t-3", src, "redis.get key='src:L1'")},
                            raws={"t-0.e1": rest, "t-0-1.e1": value, "t-1.e1": value, "t-2.e1": res_text, "t-3.e1": src})
    spec = IntakeSpec(read=("rest.query", {"entry": "summary_badge", "params": {}}), fields=("group", "title"))
    seen = []

    async def frame(state):
        seen.append(state.walk)
        return {"plan_tasks": []}

    patrol = case.model_copy(update={"origin": "patrol", "check": "badge_all_zero", "target": "L1/Alarm"})
    deps = dataclasses.replace(deps_for(runner, intake=spec, declared={"rediskey": ("alarm:stats:L1",)}, classes=frozenset({"Writer"}),
                                        code_index=True, class_services={"Writer": ("api", "sink", "batch")}, declared_by={"alarm:stats:L1": ("sink",)},
                                        service_repos={"api": "dt-api", "sink": "dt-core", "batch": "dt-core"}, filter_lines=lookup,
                                        clock=lambda: T0), frame=frame)
    final = CaseState.model_validate(await build_engine(deps).ainvoke(CaseState(case=patrol)))
    assert seen[0] is not None and [h.key for h in seen[0].hops] == ["alarm:stats:L1", "src:L1"]          # frame이 볼 때 이미 걸었다
    assert final.walk.stopped == "입력이 다 정상 — Writer" and final.walk.next_hop() == ("code.read", {"service": "batch", "path": "w.py", "line": 3})
    assert (final.walk.hops[0].service, final.walk.hops[0].candidates) == ("dt-core(서비스 2개 공유)", ["batch", "sink"])
    # 엔진이 선언 서비스와 레포 지도를 넘긴다 — 레포 단위로 가른다(R3-4 ①)
    assert final.walk.notes == ["Writer는 레포 2곳(api, dt-core(서비스 2개 공유))에 있다 — alarm:stats:L1을 선언한 dt-core(서비스 2개 공유)로 골랐다"]
    assert [t.id for t in final.plan_tasks] == ["t-0", "t-1", "t-2", "t-3"] and runner.ran == ["t-0", "t-0-1", "t-1", "t-2", "t-3"]
    assert [t.walked for t in final.plan_tasks] == [False, False, True, True]                      # 걷기 읽기는 플래그로 — id 모양이 아니라
    assert final.walk.hops[0].status == "빈 배열 (data)"
    assert looked == [("Writer", {}, {"repo": "dt-core"}), ("Writer", {"a": "x"}, {"repo": "dt-core"})]    # 링크 한 번 + 단일값 한 번, 가지의 인자 그대로
    assert final.walk.hops[1].status.endswith("단일값 a='x' — 거르는 줄 없음(1/1 대조, 1파일)")
    runner.ran.clear()
    blind = dataclasses.replace(deps_for(runner, intake=spec, declared={"rediskey": ("alarm:stats:L1",)}, classes=frozenset({"Writer"}),
                                         clock=lambda: T0), frame=frame)
    final = CaseState.model_validate(await build_engine(blind).ainvoke(CaseState(case=patrol)))
    assert final.walk is None and "t-2" not in runner.ran


async def test_걷기_노드가_던지면_멈춤_사유가_State에_남고_케이스_블록에_보인다(case):
    """측정 #11 P0 2: 걷기 노드의 마지막 방어선(`except`)은 `Walk(stopped="걷기 노드가 던졌다…")`를 두지만 홉이 없어 케이스 블록·진단 어디에도 안 보였다 —
    두 케이스가 걷기 없이 돌았는데 아무도 몰랐다. 던진 걷기도 한 줄은 보인다."""
    import dataclasses
    import json
    from src.application import briefing
    from src.application.diagnose import diagnose
    from src.application.graph import build_engine
    from src.application.intake_map import IntakeSpec
    from tests.application.conftest import T0

    def ok(task_id, data, source):
        return TaskOutcome(task_id=task_id, status="ok", summary=source,
                           evidence=[EvidenceRef(id=f"{task_id}.e1", source=source, summary="x", body="raw")])

    rest = {"response": [{"group": "L1", "title": "Alarm"}]}
    value = {"type": "string", "value": json.dumps({"info": {"group": "L1", "title": "Alarm"}, "data": [], "event_type": "Writer"})}
    res_text = "Writer (w.py:L1) [dt-core · sink]\n  읽기 1:\n    src:L1 [rediskey] — Writer._run (w.py:L3)"
    src = {"type": "string", "value": json.dumps([{"a": "x"}, {"a": "x"}])}
    runner = ScriptedRunner({"t-0": ok("t-0", rest, "rest.query entry='summary_badge'"), "t-0-1": ok("t-0-1", value, "redis.get key='alarm:stats:L1'"),
                             "t-1": ok("t-1", value, "redis.get key='alarm:stats:L1'"), "t-2": ok("t-2", res_text, "code.resources name='Writer'"),
                             "t-3": ok("t-3", src, "redis.get key='src:L1'")},
                            raws={"t-0.e1": rest, "t-0-1.e1": value, "t-1.e1": value, "t-2.e1": res_text, "t-3.e1": src})
    spec = IntakeSpec(read=("rest.query", {"entry": "summary_badge", "params": {}}), fields=("group", "title"))

    async def boom(name, *, fields, **params):
        raise RuntimeError("boom")

    seen = []

    async def frame(state):
        seen.append(state)
        return {"plan_tasks": []}

    patrol = case.model_copy(update={"origin": "patrol", "check": "badge_all_zero", "target": "L1/Alarm"})
    deps = dataclasses.replace(deps_for(runner, intake=spec, declared={"rediskey": ("alarm:stats:L1",)}, classes=frozenset({"Writer"}),
                                        code_index=True, class_services={"Writer": ("sink",)}, filter_lines=boom, clock=lambda: T0), frame=frame)
    final = CaseState.model_validate(await build_engine(deps).ainvoke(CaseState(case=patrol)))
    assert final.walk is not None and final.walk.hops == [] and final.walk.stopped == "걷기 노드가 던졌다 — RuntimeError: boom"
    block = briefing.intake_lines(seen[0], code_index=True)
    assert "걷기(코드가 상류를 걸었다): 홉 0 · 읽기 0 · 0.0초 — 멈춤: 걷기 노드가 던졌다 — RuntimeError: boom" in block
    assert "다음 홉: code.resources name='Writer' — 쓴 쪽이 읽는 자원(입력)" in block          # 아무것도 못 읽었으니 입구 홉이 그대로 다음 홉
    assert "  걷기 홉 0 · 읽기 0 — 멈춤: 걷기 노드가 던졌다 — RuntimeError: boom" in diagnose(final)


async def test_걷기가_있으면_받을_때의_홉과_거부_기록의_홉은_걷기가_멈춘_자리다(case):
    from src.domain.case import Hop, Rung, TargetPick, Walk

    async def follows(state):
        return {"decision": "continue", "plan_tasks": [task("t-5", action="code.uses", params={"name": "alarm:source:{line}"}),
                                                         task("t-6", action="code.resources", params={"name": "SummaryRefresh"}),
                                                         task("t-7", action="redis.get", params={"key": "alarm:source:L1"})]}

    patrol = case.model_copy(update={"origin": "patrol", "check": "badge_all_zero", "target": "L1/Alarm"})
    walk = Walk(hops=[Hop(key="alarm:stats:L1", writer="SummaryRefresh", status="빈 배열 (record[0].data)", bad=True, evidence_id="t-1.e1"),
                      Hop(key="alarm:source:L1", depth=1, status="0행", bad=True, evidence_id="t-3.e1")],
                reads=2, stopped="쓴 쪽을 모른다 — alarm:source:L1(값에 인덱스의 클래스 이름이 없다)", stop_at="t-3.e1",
                rungs=[Rung(action="code.uses", params={"name": "alarm:source:{line}"}, evidence="t-3.e1")])
    state = CaseState(case=patrol, round=1, walk=walk,
                      target=TargetPick(key="alarm:stats:L1", declared="alarm:stats:{line}", basis="b", writer="SummaryRefresh", writer_at="metadata.event_type"),
                      plan_tasks=[task("t-1", action="redis.get", params={"key": "alarm:stats:L1"}, status="ok", result_evidence_ids=["t-1.e1"]),
                                  task("t-2", action="code.resources", params={"name": "SummaryRefresh"}, status="ok", result_evidence_ids=["t-2.e1"], walked=True),
                                  task("t-3", action="redis.get", params={"key": "alarm:source:L1"}, status="ok", result_evidence_ids=["t-3.e1"], walked=True)],
                      evidence=[_ev("t-1.e1"), _ev("t-2.e1"), _ev("t-3.e1")])
    patch = await nodes_for(follows, code_index=True)["integrate"](state)
    assert {t.id: t.pinned for t in patch["plan_tasks"]} == {"t-5": True}                       # 걷기의 다음 홉이 pinned, 입구 홉은 아니다
    refused = patch["llm_errors"]
    assert any(r.startswith("t-6: 이미 한 읽기를 또 냈다") and "그 결과는 t-2.e1 — 입구 노드가 이미 읽었다. 다음 홉: code.uses name='alarm:source:{line}' — 걷기가 멈춘 자리(쓴 쪽을 모른다" in r for r in refused), refused
    assert any(r.startswith("t-7: 이미 한 읽기를 또 냈다") and "그 결과는 t-3.e1 — 입구 노드가 이미 읽었다." in r for r in refused), refused

    async def clean(state):
        return {"decision": "continue", "plan_tasks": [task("t-8", action="code.uses", params={"name": "alarm:source:{line}"})]}

    patch = await nodes_for(clean, code_index=True)["integrate"](state)
    assert [(t.id, t.pinned) for t in patch["plan_tasks"]] == [("t-8", True)]             # 되묻기 없는 길(첫 받기)도 걷기의 홉을 본다
    # frame이 받을 때도 걷기의 홉이다 — 입구 홉(`code.resources SummaryRefresh`)이 아니라.
    first = make_nodes(deps_for(ScriptedRunner(), first_tasks=[task("t-9", action="code.uses", params={"name": "alarm:source:{line}"}),
                                                              task("t-10", action="code.resources", params={"name": "SummaryRefresh"})],
                                code_index=True))
    patch = await first["frame"](state.model_copy(update={"plan_tasks": [], "evidence": []}))
    assert {t.id: t.pinned for t in patch["plan_tasks"]} == {"t-9": True, "t-10": False}
    # 사다리의 둘째 칸(R3-4 ②): 첫 칸을 이미 냈으면 둘째 칸의 태스크가 pinned다. 칸이 없으면 입구 홉(`code.resources SummaryRefresh`)으로 돌아가지 않는다.
    two = walk.model_copy(update={"rungs": walk.rungs + [Rung(action="code.read", params={"service": "batch", "path": "batch/refresh.py", "line": 9}, evidence="t-2.e1")]})
    stepped = state.model_copy(update={"walk": two, "evidence": state.evidence + [_ev("t-4.e1")],
                                       "plan_tasks": state.plan_tasks + [task("t-4", action="code.uses", params={"name": "alarm:source:{line}"}, status="ok",
                                                                             result_evidence_ids=["t-4.e1"])]})

    async def second(state):
        return {"decision": "continue", "plan_tasks": [task("t-11", action="code.read", params={"service": "batch", "path": "batch/refresh.py", "line": 9})]}

    patch = await nodes_for(second, code_index=True)["integrate"](stepped)
    assert [(t.id, t.pinned) for t in patch["plan_tasks"]] == [("t-11", True)]
    none = state.model_copy(update={"walk": walk.model_copy(update={"rungs": []}), "plan_tasks": state.plan_tasks[:1], "evidence": state.evidence[:1]})

    async def back(state):
        return {"decision": "continue", "plan_tasks": [task("t-12", action="code.resources", params={"name": "SummaryRefresh"})]}

    patch = await nodes_for(back, code_index=True)["integrate"](none)
    assert [(t.id, t.pinned) for t in patch["plan_tasks"]] == [("t-12", False)]



async def test_한_라운드에_묶어_낸_걷기_칸은_전부_pinned다(case):
    """R3-5v ⑤: 예시가 걷기의 아직 안 낸 칸을 셋까지 한 라운드에 묶으므로, 둘째·셋째 칸은 "아직 안 낸 첫 칸"이 될 다음 라운드가 없다 — 첫 칸만
    pinned면 그 증거 본문이 예산에서 잘린다(R3-4 ②가 막던 것). 받을 때 묶음 안의 칸이면 다 pinned, 묶음 밖(넷째 칸)과 칸이 아닌 읽기는 아니다."""
    from src.domain.case import Hop, Rung, TargetPick, Walk

    rungs = [Rung(action="code.uses", params={"name": "alarm:source:{line}"}, evidence="t-3.e1"),
             Rung(action="code.read", params={"service": "batch", "path": "batch/refresh.py", "line": 9}, evidence="t-2.e1"),
             Rung(action="code.resources", params={"name": "SourceSink"}, evidence="t-3.e1"),
             Rung(action="code.callers", params={"name": "SourceSink"}, evidence="t-3.e1")]
    walk = Walk(hops=[Hop(key="alarm:stats:L1", writer="SummaryRefresh", status="빈 배열 (record[0].data)", bad=True, evidence_id="t-1.e1"),
                      Hop(key="alarm:source:L1", depth=1, status="0행", bad=True, evidence_id="t-3.e1")],
                reads=2, stopped="쓴 쪽을 모른다 — alarm:source:L1", stop_at="t-3.e1", rungs=rungs)
    state = CaseState(case=case.model_copy(update={"origin": "patrol", "check": "badge_all_zero", "target": "L1/Alarm"}), round=1, walk=walk,
                      target=TargetPick(key="alarm:stats:L1", declared="alarm:stats:{line}", basis="b", writer="SummaryRefresh", writer_at="metadata.event_type"),
                      plan_tasks=[task("t-1", action="redis.get", params={"key": "alarm:stats:L1"}, status="ok", result_evidence_ids=["t-1.e1"]),
                                  task("t-2", action="code.resources", params={"name": "SummaryRefresh"}, status="ok", result_evidence_ids=["t-2.e1"], walked=True),
                                  task("t-3", action="redis.get", params={"key": "alarm:source:L1"}, status="ok", result_evidence_ids=["t-3.e1"], walked=True)],
                      evidence=[_ev("t-1.e1"), _ev("t-2.e1"), _ev("t-3.e1")])

    async def bundled(state):
        return {"decision": "continue", "plan_tasks": [task(f"t-{5 + n}", action=r.action, params=dict(r.params)) for n, r in enumerate(rungs[:3])]
                + [task("t-8", action="redis.get", params={"key": "alarm:other:L1"})]}

    patch = await nodes_for(bundled, code_index=True)["integrate"](state)
    assert {t.id: t.pinned for t in patch["plan_tasks"]} == {"t-5": True, "t-6": True, "t-7": True, "t-8": False}
    first = make_nodes(deps_for(ScriptedRunner(), first_tasks=[task("t-9", action=rungs[1].action, params=dict(rungs[1].params)),
                                                              task("t-10", action=rungs[3].action, params=dict(rungs[3].params))],
                                code_index=True))
    patch = await first["frame"](state.model_copy(update={"plan_tasks": [], "evidence": []}))
    assert {t.id: t.pinned for t in patch["plan_tasks"]} == {"t-9": True, "t-10": False}          # 넷째 칸은 이번 묶음 밖이다


# ── R3-5v ④ — 정체 감지(R4에서 당김) ──

async def test_라운드의_새_증거가_0이면_사유를_주고_연달아_둘째면_리드가_계속이어도_판정한다(case):
    """검토 회신(11-03) 8: R4에서 정체 감지만 당긴다 — 라운드의 새 증거가 0(낸 읽기가 전부 반려·중복·실패)이면 사유를 주고 한 번 더, 또 0이면 판정. 상한까지 빈
    라운드를 돌지 않는다. frame이 라운드 시작의 진척(증거 수 + 끝난 태스크 수)을 표시하고(`progress_mark`), 표시가 없으면(직접 만든 State) 세지 않는다. 성공한 읽기가 있는 라운드는
    정체가 아니다(실접속에선 성공한 읽기가 늘 증거를 낸다 — 대본의 빈 성공도 진척으로 센다)."""
    from src.domain.case import EvidenceRef

    async def more(state):
        return {"decision": "continue", "plan_tasks": [task(f"t-{state.round + 5}")]}

    nodes = make_nodes(deps_for(ScriptedRunner(), integrate=more, max_rounds=9))
    ev = [EvidenceRef(id="t-1.e1", source="s", summary="x")]
    framed = await nodes["frame"](CaseState(case=case, evidence=ev))
    assert framed["progress_mark"] == 1                                       # 라운드 시작의 진척(입구·걷기가 실은 증거 하나)
    first = await nodes["integrate"](CaseState(case=case, round=2, evidence=ev, progress_mark=1, plan_tasks=[task("t-1", status="error")]))
    assert first["decision"] == "continue" and first["stalls"] == 1 and first["progress_mark"] == 1
    assert first["llm_errors"][-1] == "정체 — 라운드 2에서 새 증거 0(낸 읽기가 전부 반려·중복·실패) — 한 번 더: 다른 읽기를 내거나 conclude"
    second = await nodes["integrate"](CaseState(case=case, round=3, evidence=ev, progress_mark=1, stalls=1, plan_tasks=[task("t-1", status="error")]))
    assert second["decision"] == "conclude" and second["stopped_by"] == "stalled" and second["stalls"] == 2
    from src.application import briefing
    assert "두 라운드 연달아 새 증거가 없었다" in briefing.ended_line(CaseState(case=case, round=3, stopped_by="stalled"))   # 판정 재료가 끝난 이유를 말로
    grown = ev + [EvidenceRef(id="t-2.e1", source="s", summary="y")]
    moved = await nodes["integrate"](CaseState(case=case, round=3, evidence=grown, progress_mark=1, stalls=1, plan_tasks=[task("t-1", status="ok")]))
    assert moved["decision"] == "continue" and moved["stalls"] == 0 and moved["progress_mark"] == 3          # 증거 둘 + 끝난 태스크 하나
    unmarked = await nodes["integrate"](CaseState(case=case, round=2, plan_tasks=[task("t-1", status="error")]))
    assert unmarked["stalls"] == 0 and not any(e.startswith("정체") for e in unmarked["llm_errors"])


async def test_열린_가설이_없고_새_작업이_없으면_리드가_계속이어도_판정한다(case):
    """검토 회신(11-03) 8: 열린 가설 0 + 새 작업 없음으로도 판정 — 남은 대기 태스크가 있어도 리드가 다 닫았고 더 낼 것이 없으면 그 읽기는 남은 일이 아니다."""
    from src.domain.case import EvidenceRef

    def replying(status, tasks=()):
        async def reply(state):
            return {"decision": "continue", "plan_tasks": list(tasks),
                    "hypotheses": [Hypothesis(id="h1", statement="처리기가 거른다", status=status, supporting_ids=["t-1.e1"])]}
        return reply

    ev = [EvidenceRef(id="t-1.e1", source="s", summary="x")]
    state = CaseState(case=case, round=2, evidence=ev, plan_tasks=[task("t-1", status="ok"), task("t-2")])
    done = await make_nodes(deps_for(ScriptedRunner(), integrate=replying("supported"), max_rounds=9))["integrate"](state)
    assert done["decision"] == "conclude" and done["stopped_by"] == "settled"
    from src.application import briefing
    assert "열린 가설이 없고 새로 낼 읽기도 없었다" in briefing.ended_line(CaseState(case=case, round=2, stopped_by="settled"))
    still = await make_nodes(deps_for(ScriptedRunner(), integrate=replying("open"), max_rounds=9))["integrate"](state)
    assert still["decision"] == "continue"                                   # 열린 가설이 있으면 대기 태스크를 돌린다
    asks = await make_nodes(deps_for(ScriptedRunner(), integrate=replying("supported", [task("t-3")]), max_rounds=9))["integrate"](state)
    assert asks["decision"] == "continue"                                    # 새 작업을 냈으면 그것을 돌린다


# ── R3-5z ④ — 리드가 라우터 유형 이름을 토픽으로 넣으면 받기 전에 반려 ──

def test_kafka_읽기의_topic이_라우터_유형_이름이면_받을_때_거부하고_kafka_count_type을_알려_준다():
    """측정 #33 1: 리드가 메시지 유형 이름(`<유형>`)을 토픽으로 넣었다 — 그 이름이 섞인 행 문구에 있으니 "찾은 이름" 검사도 통과했고, 읽기는 없는 토픽으로 실패했다.
    걸으며 푼 유형표의 유형 멤버 이름이면 받기 전에 거부하고, 그 유형만 세는 읽기(`kafka.count_type {topic, class}`)를 같이 적는다. 다른 토픽은 그대로 받는다."""
    from src.application.nodes import _accept_tasks

    patch = {"plan_tasks": [task("t-1", action="kafka.tail", params={"topic": "COLOR", "limit": 5}),
                            task("t-2", action="kafka.tail", params={"topic": "t.raw", "limit": 5})]}
    kept, refused, _ = _accept_tasks(patch, room=10, not_topics=frozenset({"COLOR", "BOX"}))
    assert [t.id for t in kept] == ["t-2"]
    assert refused == ["t-1: 받지 않는다 — topic='COLOR'은 라우터의 메시지 유형 이름이지 토픽이 아니다 — 그 유형만 세는 읽기는 "
                       "kafka.count_type {topic: <걷기 표의 섞인 토픽>, class: <받는 클래스>}"]
    kept, refused, _ = _accept_tasks(patch, room=10)
    assert [t.id for t in kept] == ["t-1", "t-2"] and refused == []                                     # 유형표를 모르면 전처럼


async def test_frame은_코드가_아는_라우터_유형_이름을_받기_검사에_넘긴다(case):
    from dataclasses import replace

    tail = task("t-1", action="kafka.tail", params={"topic": "COLOR", "limit": 5})
    deps = replace(deps_for(ScriptedRunner(), first_tasks=[tail], check_discovery=False), router_types=lambda: frozenset({"COLOR"}))
    patch = await make_nodes(deps)["frame"](CaseState(case=case))
    assert patch["plan_tasks"] == [] and any("메시지 유형 이름이지 토픽이 아니다" in e for e in patch["llm_errors"])


async def test_integrate도_코드가_아는_라우터_유형_이름을_받기_검사에_넘긴다(case):
    from dataclasses import replace

    async def adds(state):
        return {"decision": "continue", "plan_tasks": [task("t-2", action="kafka.tail", params={"topic": "COLOR", "limit": 5})]}

    deps = replace(deps_for(ScriptedRunner(), integrate=adds, max_rounds=9, check_discovery=False), router_types=lambda: frozenset({"COLOR"}))
    patch = await make_nodes(deps)["integrate"](CaseState(case=case, round=1, plan_tasks=[task("t-1", status="ok")]))
    assert not any(t.id == "t-2" for t in patch.get("plan_tasks", [])) and any("메시지 유형 이름이지 토픽이 아니다" in e for e in patch["llm_errors"])



# ── R3-5z ⑨ — 실패한 읽기를 또 내면 중복 반려에 앞 읽기의 실패 사유 ──

def test_실패한_읽기를_또_내면_중복_반려에_앞_읽기의_id와_실패_사유를_적는다(case):
    """측정 #33 4: 리드가 지어낸 부모 클래스 파일 경로로 `code.read`를 냈고(없는 파일), 같은 실패 읽기를 또 내 정체로 끝났다 — 중복 반려에 "그 결과는"이 비어 있었고(증거가
    없다) 실패 사유도 안 붙었다. 앞 읽기가 실패했으면 그 id와 사유를 적는다(한 줄로 눕혀 400자까지 — 없는 경로면 후보가 그 안에 있다). 결과가 있는 중복은 전과 같다."""
    from src.application.nodes import _accept_tasks, _failed_of, _query

    params = {"service": "sink", "path": "common/base_pipeline.py"}
    why = ("fatal: path 'common/base_pipeline.py' does not exist in 'c0ffee'\n — 경로 끝 이름과 맞는 클래스를 정의한 파일: "
           "dt-core:pipe/base.py(class BasePipeline, service='sink') — 그 path로 다시 내라")
    state = CaseState(case=case, plan_tasks=[task("t-4", action="code.read", params=params, status="error", error=why),
                                             task("t-5", status="ok", result_evidence_ids=["t-5.e1"])])
    failed = _failed_of(state)
    assert failed == {_query(state.plan_tasks[0]): ("t-4", " ".join(why.split()))}                       # 실패한 것만, 한 줄로
    again = task("t-9", action="code.read", params=params)
    _, refused, _ = _accept_tasks({"plan_tasks": [again]}, room=5, done=frozenset({_query(again)}), failed_of=failed)
    assert refused[0].startswith("t-9: 이미 한 읽기를 또 냈다 — 받지 않는다 (code.read ")
    assert refused[0].endswith(" — 앞 읽기 t-4가 실패했다: " + " ".join(why.split()))
    # 결과가 있는 중복은 그 자리(앞 읽기 실패보다 먼저) — 실패 사유는 안 붙는다
    _, found, _ = _accept_tasks({"plan_tasks": [again]}, room=5, done=frozenset({_query(again)}), failed_of=failed,
                                evidence_of={_query(again): ["t-6.e1"]})
    assert found[0].endswith("그 결과는 t-6.e1") and "앞 읽기" not in found[0]
    long = CaseState(case=case, plan_tasks=[task("t-4", action="code.read", params=params, status="error", error="x" * 1000)])
    assert len(_failed_of(long)[_query(again)][1]) == 400


async def test_frame과_integrate는_실패한_읽기의_사유를_중복_반려에_넘긴다(case):
    from src.application.nodes import make_nodes

    params = {"service": "sink", "path": "common/base_pipeline.py"}
    failed = task("t-2", action="code.read", params=params, status="error", error="fatal: path 없음")
    again = task("t-3", action="code.read", params=params)

    async def lead(state):
        return {"decision": "continue", "plan_tasks": [again]}

    nodes = make_nodes(deps_for(ScriptedRunner(), first_tasks=[again], integrate=lead, max_rounds=9))
    for node in ("frame", "integrate"):
        patch = await nodes[node](CaseState(case=case, round=2, plan_tasks=[task("t-1", status="ok"), failed]))
        assert any(e.endswith(" — 앞 읽기 t-2가 실패했다: fatal: path 없음") for e in patch["llm_errors"]), (node, patch["llm_errors"])



# ── R3-5z ⑪ — 이미 있는 id를 다시 내면 다음 빈 id ──

def test_이미_있는_태스크_id를_다시_내면_반려에_다음_빈_id를_적는다():
    """측정 #33 4: "이미 있는 태스크 id를 다시 냈다" 23건 — 반려 문구에 다음 빈 id를 붙여 되묻기에서 바로 고쳐 내게 한다. 같은 답에서 받은 id도 센다."""
    from src.application.nodes import _accept_tasks

    patch = {"plan_tasks": [task("t-3", params={"key": "a"}), task("t-1", params={"key": "b"}), task("t-2", params={"key": "c"})]}
    kept, refused, _ = _accept_tasks(patch, room=5, taken=frozenset({"t-1", "t-2"}))
    assert [t.id for t in kept] == ["t-3"]
    assert refused == ["t-1: 이미 있는 태스크 id를 다시 냈다 — 받지 않는다 — 다음 빈 id는 t-4",
                       "t-2: 이미 있는 태스크 id를 다시 냈다 — 받지 않는다 — 다음 빈 id는 t-4"]


async def test_걷기_노드는_어댑터의_메시지_필드_조회를_걷기에_넘긴다(case, monkeypatch):
    """R3-5z ⑬: `message_keys`가 엔진 묶음(`EngineDeps`)을 거쳐 걷기에 닿는다 — 한 칸이라도 빠지면 걷기는 조용히 config 선언으로만 잇는다(측정 #34 재생 걷기의 끊긴 꼬리)."""
    import dataclasses

    from src.application import nodes as nodes_mod
    from src.domain.case import TargetPick

    got = {}

    async def fake(state, **kw):
        got.update(kw)
        return {}

    async def message_keys(*a, **k):
        return None

    monkeypatch.setattr(nodes_mod, "run_walk", fake)
    deps = dataclasses.replace(deps_for(ScriptedRunner(), code_index=True), message_keys=message_keys)
    await make_nodes(deps)["walk"](CaseState(case=case, target=TargetPick(key="k:L1", writer="W")))
    assert got["message_keys"] is message_keys
    await make_nodes(dataclasses.replace(deps, pair_sample=20))["walk"](CaseState(case=case, target=TargetPick(key="k:L1", writer="W")))
    assert got["pair_sample"] == 20                                                                              # 병합 짝 표본 건수(R3-5z ㉞)
