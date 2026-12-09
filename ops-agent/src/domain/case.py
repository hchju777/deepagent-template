"""조사 사건 하나를 이루는 것들 — 케이스·가설·계획 태스크·증거 참조.

## 왜 수명주기 필드가 모델에 있는가

`PlanTask.status`는 LLM이 만드는 객체 안에 있지만 **LLM이 정하지 않는다.** frame이
`{"status": "ok", "result_summary": "확인함"}`을 실어 보내면 그 태스크는 실행되지 않은
채로 "끝난 것"이 되고, select 게이트를 통째로 우회한다. 필드를 빼면 그 구멍이
막히는 것처럼 보이지만, 그러면 코드도 상태를 못 적는다.

그래서 필드는 두고 **들어오는 길목에서 코드가 덮어쓴다**(`nodes._sanitize_task`).
경계가 어디인지를 한 곳으로 모으는 쪽이, 모델을 쪼개 놓고 "여기는 안 믿는다"를
여러 곳에 적는 것보다 안 틀린다.

## 증거 id는 왜 태스크 id에서 파생되는가

`ev-1`, `ev-2`처럼 전역 순번을 쓰려면 번호를 나눠 주는 곳이 하나 있어야 한다.
그런데 태스크는 **한 라운드에 여러 개가 동시에** 실행되고, 병렬 가지들은 서로의
State를 못 본다 — 공유 카운터를 두면 같은 번호가 두 번 나가거나, 실행 순서에 따라
번호가 달라져서 **같은 입력에 같은 결과가 안 나온다.**

`t-1.e1`처럼 태스크 id에서 파생하면 나눠 줄 것이 없어 충돌이 불가능하고, 덤으로
"이 증거가 어느 태스크에서 나왔나"가 id에 적혀 있다.
"""
from datetime import datetime
from typing import Literal

from pydantic import model_validator

from src.domain.base import StrictModel

# 서브에이전트 역할(11b). 10a는 이 값을 읽지 않지만, 태스크에 역할이 없으면
# frame이 "무엇을 시킬지"를 표현할 방법이 없어 계획이 라운드마다 달라진다.
Role = Literal["data_prober", "code_tracer", "recompute_verifier"]

TaskStatus = Literal["pending", "running", "ok", "error", "cancelled"]


class EvidenceRef(StrictModel):
    """State에 남는 증거 한 줄. **실제로 일어난 읽기만 여기 올라온다.**"""

    id: str
    source: str                       # 무엇을 물었는가 — "redis.get key=oee:L3"
    # 사람이 볼 **한 줄**. CLI의 태스크 행과 증거 행이 이걸 쓴다.
    summary: str
    # 리드가 **판단할 재료**. 둘을 한 필드로 쓰면 안 된다 — 적정 길이가 10배 다르고,
    # 짧은 쪽에 맞추면 리드가 자기가 읽은 것의 내용을 못 본다.
    #
    # 실제로 그랬다: 요약 160자에 제조 문서 한 건이 258자라, `alarm`·`caution`·
    # `normal`(조사가 확인하려던 바로 그 필드)이 잘려 나갔다. 리드는 매 라운드
    # 올바른 후속 질문을 했는데 **매번 같은 못 읽을 답**을 받아 같은 질의를 반복했다.
    body: str = ""
    as_of: datetime | None = None
    # 표본이 잘렸는가. 잘린 표본으로는 "없다"를 주장할 수 없다 — 12a의 verify가 본다.
    complete: bool = True

    @staticmethod
    def make_id(task_id: str, n: int) -> str:
        """`t-1.e1`. 모듈 맨 위 설명 참고 — 전역 카운터를 두지 않기 위해서다."""
        return f"{task_id}.e{n}"


class Hypothesis(StrictModel):
    id: str
    statement: str
    status: Literal["open", "supported", "refuted"] = "open"
    supporting_ids: list[str] = []
    refuting_ids: list[str] = []


class PlanTask(StrictModel):
    """"무엇을 볼 것인가" 하나."""

    id: str
    goal: str
    role: Role
    # 실행기가 읽는 등재 항목 이름과 인자(`ProbeRunner`). `role`은 여기서 코드가 정한다
    # (`actions.role_for`) — 서브에이전트가 스스로 도구를 고르는 구조가 아니라, action의
    # 종류가 곧 레인이다(decisions ⑰).
    action: str | None = None
    params: dict = {}
    # select 게이트: 여기 적힌 id가 **전부** State에 실재해야 실행 가능하다.
    # 재계산 태스크는 앞선 라운드의 증거를 입력으로 받으므로 이게 없으면
    # frame의 1차 계획이 라운드 1에 통째로 발사돼 입력 없이 전멸한다.
    input_evidence_ids: list[str] = []
    priority: int = 100                   # 낮을수록 먼저, 동률이면 FIFO
    status: TaskStatus = "pending"
    result_summary: str | None = None
    result_evidence_ids: list[str] = []
    error: str | None = None
    # 코드가 지정한 다음 홉을 리드가 그대로 냈다(R3-1c ②) — 브리핑이 이 태스크의 증거 본문을 예산에서 빼지 않는다. 받을 때 코드가 단다;
    # 리드가 실어 보낸 값은 수명주기 필드처럼 지운다(`_sanitize_task`).
    pinned: bool = False
    # 걷기 노드의 읽기다(R3-3 ② → R3-4 ②). id는 리드와 같은 한 단계(`t-2`…) — 두 단계(`t-1-N`)였을 때 리드가 `t-1`을 다시 냈다(측정 #10 P1 5).
    # 브리핑이 이 플래그로 접고, 중복 거부가 "입구가 이미 읽었다"로 센다. 리드가 실어 보낸 값은 지운다.
    walked: bool = False


class TargetPick(StrictModel):
    """접수 끝점의 대상 행 → 대상 키 매핑 결과(R3-1 ①). **frame 전에 코드가 읽고 대조해 정한다** — LLM도, 사람의 선언도 아니다.

    고른 키가 있으면 `basis`에 근거(어느 증거의 값 어느 자리에 identity가 그대로 있었나)가 있고, 없으면 `problem`에 이유가 있다.
    둘 다 케이스 블록에 문장으로 실린다 — 순서는 리드가 못 읽는 신호다(사내 측정 #5).
    """
    key: str | None = None
    basis: str = ""
    candidates: list[str] = []
    problem: str = ""
    # 후보 읽기의 집계(R3-1b ①) — 읽은 후보 수, 없는 키 이름, 읽기 실패 수, identity가 든 키 수. 본문은 State에 없다(모듈 설명).
    read: int = 0
    absent: list[str] = []
    failed: int = 0
    hits: int = 0
    # 고른 키가 나온 선언 이름(템플릿 `alarm:stats:{line}` 또는 리터럴) — 다음 홉 `code.uses`는 인덱스가 아는 이 이름으로 묻는다(R3-1b ③).
    declared: str = ""
    # identity가 든 객체 옆의 빈 목록·빈 객체 경로들(`record[0].data`) — 코드가 보는 사실(사내 c-1의 모양). 판정은 `intake_map.empties` 하나다
    # (R3-5b ②) — 걷기의 다른 홉과 같다.
    empty: list[str] = []
    empty_objects: list[str] = []
    # 쓴 쪽(R3-1c ①-a) — 값의 문자열 잎이 인덱스의 클래스 이름과 완전 일치한 그 클래스와 자리(`metadata.event_type`). 둘 이상 다른
    # 클래스면 `writer_problem`. 인덱스가 없으면 셋 다 비어 있고 아무 말도 안 한다.
    writer: str = ""
    writer_at: str = ""
    writer_problem: str = ""
    # 클래스 이름 집합을 **받고도** 못 골랐나 — 받지 않았으면(인덱스 없음) "모른다"를 말할 자격이 없다.
    writer_searched: bool = False
    # 키를 만든 메시지의 포인터(R3-5d ④) — 후보 읽기의 전체 값 안 `{"topic", "partition", "offset", "at"}`(사내 `metadata.source`, 측정 #13 추가분 2: 법인 둘
    # 122/122키). 없으면 빈 dict — 걷기가 "포인터 없음"이라 적는다. 좁힌 다시 읽기엔 형제 자리가 빠지니 전체 값에서(쓴 쪽과 같은 이유).
    pointer: dict = {}

    def line(self) -> str:
        if self.key:
            return f"대상 키: {self.key} — {self.basis}"
        return f"대상 키: 못 골랐다 — {self.problem}" if self.problem else ""

    def writer_line(self) -> str:
        if self.writer:
            return f"쓴 쪽: {self.writer} — 값의 {self.writer_at}과 인덱스의 클래스 이름이 완전 일치"
        if self.writer_problem:
            return f"쓴 쪽: 못 골랐다 — {self.writer_problem}"
        return "쓴 쪽: 모른다 — 값에 인덱스의 클래스 이름이 없다" if self.writer_searched else ""

    def fold_line(self) -> str:
        """후보 읽기를 접은 한 줄 — 증거 29줄 대신. 후보를 하나도 안 읽었으면 빈 줄."""
        if not self.read:
            return ""
        present = self.read - len(self.absent) - self.failed
        return (f"후보 {self.read}개 읽음 — 있음 {present} · 없음 {len(self.absent)} · identity 일치 {self.hits}"
                + (f" · 읽기 실패 {self.failed}" if self.failed else "") + (f" (대상 키 {self.key})" if self.key else ""))


class Hop(StrictModel):
    """걷기의 표 한 행(R3-3 ②) — 코드가 읽은 키 하나와 그 상태. `writer`는 그 키 값의 잎이 댄 클래스(`writer_of`), 없으면 빈 문자열.
    `bad`는 없음·빈 배열·0행뿐(사람 결정 10-14 — 손 규칙 없음)."""
    key: str
    kind: str = "rediskey"                  # rediskey·collection·topic, 포인터 메시지 홉은 "message"(키는 `토픽[파티션]@오프셋`, R3-5d ④)
    depth: int = 0
    writer: str = ""
    service: str = ""
    # 판정의 component 후보 서비스들(R3-4 ①) — 걷기가 가른 레포의 서비스 전부(한 레포를 여러 서비스가 공유하면 여럿). `service`는 표에 적는
    # 글자(`<레포>(서비스 N개 공유)`)라 거기서 서비스를 되읽지 않는다.
    candidates: list[str] = []
    status: str = ""
    bad: bool = False
    evidence_id: str = ""
    basis: str = ""
    # 여기로 오게 한 홉의 증거 id(R3-4 ②) — 멈춘 홉까지의 사슬(`Walk.chain_ids`)을 되짚는다. 대상 키 홉은 빈 문자열.
    parent: str = ""
    # 없는 키를 쓰는 클래스의 쓰기 경로(R3-5z ⑥) — `→ <토픽>(코드의 쓰기 줄 …) → <서비스>(config 구독 선언 · 이 키를 선언) → <키>`. 쓴 쪽 칸 꼬리에 붙는다. `service`는
    # 판정 번역이 그 글자로 서비스를 찾으니(`nodes`) 거기 섞지 않는다.
    write_path: str = ""

    def line(self) -> str:
        # 메시지 홉(R3-5d ④)과 걸은 클래스의 구독 토픽 홉(R3-5s ⑥)은 쓴 클래스가 없고 발행 쪽이 config 선언이라 `service`만 있다 — 그걸 쓴 쪽 칸에 적는다.
        who = (self.writer + (f" [{self.service}]" if self.service else "")) if self.writer else (self.service or "—")
        who += f" {self.write_path}" if self.write_path else ""
        return f"  {self.key} | {who} | {self.status} | {self.evidence_id or '—'}"


class FilterHit(StrictModel):
    """코드 줄 하나(R3-4 ③) — 필드와 값이 한 비교식의 양쪽에 리터럴로 든 줄(`x["f"] != "v"`; `field`·`value`가 그 짝), 또는 이은 컴포넌트 **클래스**의
    자리(R3-5 ③ — 등록 줄이 아니라 등록이 가리키는 클래스 정의 줄; 그 줄을 `code.read line=`에 주면 클래스 본문이 온다)."""
    path: str
    line: int
    text: str
    repo: str = ""
    field: str = ""
    value: str = ""
    # 비교식의 연산자(`==`·`!=`) — 사실만. 거르는 줄(`!=`)인지는 걷기가 정한다(R3-5l ②, 사람 결정 10-25). 컴포넌트 클래스 자리에는 없다.
    op: str = ""


class MergeHit(StrictModel):
    """pandas 병합식 한 줄(R3-5g ④ — 사람 결정 10-20: 사내 병합식은 pandas `merge`) — 어느 필드로 양쪽을 잇는지. 걷기가 그 클래스의 두 입력에서 그 필드
    값이 겹치는지 센다(P1-5 조인: 코드 비교식이 아니라 양쪽 데이터의 키 차이로만 보이는 거름)."""
    path: str
    line: int
    text: str
    left: list[str]
    right: list[str]
    how: str = "inner"
    # 결과에 바로 이어진 호출(이름, 문자열 인자 하나) — 채움값 **후보**(R3-5h ②, 측정 #18 P0-a: outer 병합 뒤 짝 없는 칸을 채운 값을 같은 파일의 비교식이
    # 거른다). 호출 이름은 정하지 않는다 — 어느 호출이든 그 값이 비교식에 있을 때만 뜻이 있고, 걷기가 그것을 가린다.
    chained: tuple[str, str] | None = None
    # 병합 키를 같은 범위에서 입력 필드로 만든 자리 `(열, 입력 필드, 파일, 줄)`(R3-5z ⑱ — 측정 #34 4: `"<병합 키>": df.get("<입력 필드>")`). 걷기가 채움값이 이어 온 나쁜 값과
    # 같은 병합에서 그 키를 입력 필드까지 잇는다.
    sources: list[tuple[str, str, str, int]] = []
    # 같은 범위의 컬럼 이름 변환 `<x>.columns = [F(v) for v in <x>.columns]`의 단계 `("sub", 패턴, 바꿈)`·`("lower",)`(R3-5z ⑳ — 측정 #35 후속 1: 워커 처리기가 camel →
    # snake로 바꾼 뒤 snake 이름을 읽는데 원천 메시지 필드는 camel이다). F의 본문이 그 둘로만 이뤄졌을 때만 있다. `rename_at`은 `F(<파일>:L<n>)`(그 대입 자리).
    rename: list[tuple[str, ...]] = []
    rename_at: str = ""
    # 두 피연산자가 온 곳(R3-5z ㉟ — 재생 판 #45: 짝 세기가 키 필드 이름을 가진 첫 읽은 입력을 골라 같은 이름 필드를 가진 다른 입력을 셌다). `<종류>:<이름>`은 인덱스의
    # 읽기 자원, `param:<함수>.<인자>`는 클래스가 받는 값(메시지). 비었으면 코드에서 못 따라갔다 — 걷기가 그 쪽 입력을 못 정한다.
    left_from: list[str] = []
    right_from: list[str] = []
    # 키 열 → 그 열을 만든 자리(`sources`)에서 입력 필드를 읽는 프레임이 온 곳.
    source_from: dict[str, list[str]] = {}
    # 병합 전 NA로 바꾸기 `(left|right, 열|"", value|regex, 리터럴, <파일>:L<n>)` — 그 쪽 피연산자의 길에서 만난 `replace(…, NA)`. 걷기가 공백끼리 짝을 이것으로 정한다
    # (pandas 병합은 null 키끼리만 짝이고 빈 문자열은 값이다).
    nulls: list[tuple[str, str, str, str, str]] = []
    # 키 열 → 그 열을 만든 자리가 있는 쪽(left|right) — 키 이름이 두 쪽에 같으면(`on=`) 걷기가 열 이름으로는 쪽을 못 가른다(R3-5z ㊲ 5).
    source_side: dict[str, str] = {}
    # 추적이 상한에 잘린 쪽(left|right)·키 열 — 그 출처는 비었다. 걷기가 "못 따라갔다(추적 상한)"라 적는다(R3-5z ㊲ 3).
    cut: list[str] = []


class FilterScan(StrictModel):
    """걷기의 단일값 검사 — 어댑터 안에서 한 조회의 결과(R3-4 ③, 사람 결정 10-14). 범위 = 그 입력을 읽는 클래스의 파일 + `get("X")`(리터럴)↔
    `register(component="X")`로 이은 컴포넌트 파일(config 제외). runner를 안 거치므로 읽기 상한·증거 밖이다 — 표에 적히는 것은 줄의 자리와 본문."""
    hits: list[FilterHit] = []               # 필드 값이 든 비교식 줄들(파일 차례) — 어느 필드·값·연산자인지 함께(`==`도 든다 — 거르는 줄은 걷기가 가린다)
    checked: list[str] = []                  # 대조한 필드들(N) — 조회가 안 되면 비어 있다(일부만 검사 0/M)
    files: list[str] = []                    # 본 파일들 — 클래스 파일 먼저, 그 뒤 이은 컴포넌트 클래스 파일
    linked: list[str] = []                   # 이은 컴포넌트 이름(리터럴)
    linked_at: list[FilterHit] = []          # 이은 컴포넌트 **클래스**의 자리(나쁜 필드 이름이 리터럴로 든 파일 먼저) — 뒤 칸
    unlinked: list[str] = []                 # 못 이은 것 — `변수 x`·`X: Cls(인덱스에 없음)`·`X(이 사이트의 등록 없음)`. 하나라도 있으면 "일부만 검사"
    problem: str = ""                        # 조회 자체가 안 됐을 때(인덱스·클래스·스냅샷) — "없음"과 다르다
    merges: list[MergeHit] = []              # 범위 파일의 pandas 병합식들(R3-5g ④) — 걷기의 조인 검사 재료
    read: list[str] = []                     # 대조할 필드 중 범위 파일에 이름이 리터럴로 든 것 — 그 클래스 코드가 읽는 필드(R3-5z ⑧, 날짜 줄)


class MessageKeyHit(StrictModel):
    """쓰기 경로의 받는 쪽 한 곳(R3-5z ⑬ — 측정 #34 재생 걷기: 받는 쪽이 키를 config로 선언하지 않고 `save(key=<메시지 봉투>.<대상 자원 필드>)`로 메시지가 실은
    이름으로 써서 A 꼬리 24번이 전부 끊겼다). 구독 서비스 코드에서 쓰기 동사 호출의 키 인자가 메시지 필드인 줄, 그리고 쓴 쪽 코드에서 생성자 호출이 그 필드를 키워드로
    채우는 자리. 사실만이다 — 그 필드에 실린 값이 이 키인지는 실행 때 메시지가 정한다(`carries`는 이 키의 쓰기 줄이 그 인자 안에 있다는 코드 사실)."""
    service: str
    field: str
    path: str
    line: int
    text: str = ""
    broad: bool = False                      # 그 토픽을 읽는 클래스 범위가 아니라 그 서비스 코드 전체에서 찾았다
    filled_path: str = ""                    # 쓴 쪽 생성자의 `<필드>=` 자리 — 못 찾으면 비어 있다
    filled_line: int = 0
    filled_via: str = ""                     # 그 자리가 `**` 펼침이 가리킨 메서드의 반환 딕셔너리면 그 메서드(qualname, R3-5z ⑯)
    unfollowed: str = ""                     # 채우는 자리가 없고 쓴 쪽 범위에 따라가지 못한 `**` 펼침이 있으면 그 자리(`<파일>:L<n>`)
    carries: bool = False                    # 쓴 쪽의 이 키 쓰기 줄이 그 인자 값 안에 있다


class MessageKeys(StrictModel):
    """`DeployedCode.message_keys`의 결과(R3-5z ⑬) — 구독 서비스마다 많아야 한 줄. 조회 자체가 안 되면 `problem`(못 찾음과 다르다), 쓴 쪽 범위를 못 보면
    `writer_problem`(채우는 자리를 못 찾은 것과 다르다)."""
    hits: list[MessageKeyHit] = []
    problem: str = ""
    writer_problem: str = ""
    # 그 키를 싣는 명령의 토픽 줄 `<파일>:L<n>`(R3-5z ㉑ — 측정 #35 후속 2: `topic`을 다시 대입하는 함수에서 키를 싣는 명령이 앞의 알람 토픽과도 짝지어졌다). 판단 못 하면 None —
    # 쓰기 경로가 전처럼 쓰기 구간의 토픽 전부를 본다.
    topic_lines: list[str] | None = None


class Rung(StrictModel):
    """걷기가 멈춘 자리의 다음 칸 하나(R3-4 ②) — 리드가 낼 질의와 그 입력 증거. 사다리가 한 라운드에 한 칸씩 밟는다(`briefing._ladder_step`)."""
    action: str
    params: dict = {}
    evidence: str = ""


# 걷기의 병합 주 두 꼴의 표식 — inner 아닌 겹침 0(행은 남는다, R3-5h ①)·겹침을 못 센 병합식(R3-5h ①·R3-5i ①). `walk.run_walk`가 이 표식으로 주를 쓰고 판정
# 블록(`briefing.conclude_fields`)과 `llm ab`가 같은 표식으로 뺀다(R3-5l ①, 사람 결정 10-25: 측정 #22 A/B에서 주가 든 판은 외부 상류 1/15, 뺀 판은 4/15).
JOIN_NOTE_MARKS = ("병합이라 행은 남는다", "— 겹침을 못 센다")
# 걷기 머리 아래 뜻 한 줄(R3-5p ②, 평가자 분석 10-28: `정상`·`입력이 다 정상`의 뜻이 표에 없어 리드가 `'-'`를 마지막으로 쓴 쪽을 원인으로 읽었다 — 작업자
# 배지 60/60). 측정 #27의 A/B(5건 × 3)에서 이 줄이 처리기 쪽 틀림을 늘려(2 → 4) 판정 블록에서도 뺐다(R3-5q ②, 사람 결정 10-29) — 어느 프롬프트에도 안 들어가고,
# `llm ab --legend`가 지난 트레이스에 끼워 재는 측정용 표식으로만 남는다.
WALK_LEGEND = ("  뜻: '정상'은 읽었고 거르는 비교식을 못 찾았다는 뜻이다 — 값이 뜻대로인지(예: '-'가 정상 값인지)는 보지 않았다. "
               "'입력이 다 정상'도 같다(그 클래스의 입력을 전부 읽었고 어느 값도 거르는 줄에 안 걸렸다).")


class Walk(StrictModel):
    """코드가 상류를 걸은 결과(R3-3 ②) — 홉 표, 멈춘 이유, 멈춘 자리의 다음 칸들. 브리핑의 다음 홉과 중복 거부의 홉은 입구 홉이 아니라 **이것**을
    본다(측정 #9: 입구 홉에 고정돼 있어 리드가 코드가 이미 읽은 자리로 또 갔다)."""
    hops: list[Hop] = []
    reads: int = 0
    seconds: float = 0.0
    # 섞인 토픽에서 그 클래스의 유형만 센 횟수와 초(R3-5y ④) — `seconds` 안이다(걷기의 시간 상한 안); 머리줄에 따로 적어 세기가 시간을 얼마나 먹었는지 보인다.
    counts: int = 0
    count_seconds: float = 0.0
    stopped: str = ""
    # 멈춘 자리 — **가장 깊은 나쁜 홉**의 증거 id(R3-4 ②; 측정 #10 P0 3: "마지막 실패"는 다른 가지의 일이었다). 나쁜 홉이 없으면 대상 키 홉.
    stop_at: str = ""
    # 멈춘 자리의 다음 칸들, 차례대로 — 리터럴 줄의 함수 → 그 자리의 질의(`code.uses`·`code.resources`·읽는 메서드 전체). 늘 하나는 두려 한다(없으면
    # frame 예시가 네 칸으로 돌아간다 — 측정 #10 P0 3).
    rungs: list[Rung] = []
    # 표 아래 주 — 같은 클래스 이름이 두 레포일 때 어느 서비스로 갈랐나(근거), 못 갈랐으면 둘 다 걸었다는 사실(R3-3 ②-b).
    notes: list[str] = []
    # 걷기가 세운 사실 줄(R3-5z ⑦·⑧ — 측정 #33 2 패턴 B·C) — 주 뒤에 같은 `주:`로 찍히고, 검증 사실 줄 꼬리에도 실린다(평가가 판정과 나란히 센다).
    facts: list[str] = []
    # 멈춘 클래스의 채움 사실(R3-5z ⑱의 `fill_source` 글) — 멈춤 글 꼬리에도 있지만 검증이 글을 되읽지 않게 따로 둔다(R3-5z ㉙ — 측정 #37 후속: 채움값이 입력 필드의
    # 한 값에서 왔는데 판정이 그 병합을 한 서비스를 탓했다).
    fill: str = ""
    # 멈춘 클래스의 병합 짝 0 사실(R3-5z ㉝ — 실접속 판 #33 2-b c-8: 채움값이 짝 없음의 결과인데 판정이 그 병합을 한 서비스를 탓했다) — `fill`과 같은 쓰임, `fill`이
    # 서면 비어 있다.
    unpaired: str = ""

    def next_hop(self) -> tuple[str, dict] | None:
        return (self.rungs[0].action, dict(self.rungs[0].params)) if self.rungs else None

    @property
    def next_evidence(self) -> str:
        return self.rungs[0].evidence if self.rungs else ""

    def bad_ids(self) -> frozenset[str]:
        return frozenset(h.evidence_id for h in self.hops if h.bad and h.evidence_id)

    def chain_ids(self) -> frozenset[str]:
        """멈춘 홉에서 대상 키 홉까지의 증거 id들 — pinned 본문은 이 사슬만(측정 #10 P0 4: 나쁜 홉 전부를 고정하니 r1이 22~28K였다)."""
        by_id: dict[str, Hop] = {}
        for h in self.hops:
            by_id.setdefault(h.evidence_id, h)
        ids: set[str] = set()
        cur = by_id.get(self.stop_at) if self.stop_at else None
        while cur is not None and cur.evidence_id and cur.evidence_id not in ids:
            ids.add(cur.evidence_id)
            cur = by_id.get(cur.parent) if cur.parent else None
        return frozenset(ids)

    def outside_topic(self) -> str:
        """발행 선언 없는(우리 밖) 구독 토픽에서 `구독 토픽이 비었다`로 멈췄으면 그 토픽 이름 — 판정이 바깥 쪽을 적을 **자리**(R3-5u ②, 측정 #30 재측정: 우리 밖
        토픽 7/7회에 리드가 원인 자리에 발행자 이름을 지어냈다 — 후보 목록이 서비스와 증거의 자원 이름뿐이라 바깥 쪽을 이름 없이 적을 자리가 없었다). 발행 선언이
        있는 토픽은 우리 안이라 아니고, 메시지 홉의 멈춤(`입력 메시지가 나쁘다`)은 내용의 문제라 여기 안 든다. 아니면 빈 문자열."""
        # 섞인 토픽에서 그 클래스의 유형이 0건인 멈춤(R3-5y ④)도 같다 — 우리 밖 발행자가 그 유형을 안 보냈다.
        if not self.stopped.startswith(("구독 토픽이 비었다", "구독 토픽에 그 유형이 없다")):
            return ""
        stop = next((h for h in self.hops if h.evidence_id == self.stop_at), None)
        if stop is None or stop.kind != "topic" or not stop.service.startswith("발행 선언 없음"):
            return ""
        return stop.key

    def lines(self, *, join_notes: bool = True, legend: bool = False) -> list[str]:
        """`join_notes=False`는 판정 프롬프트용 — 병합 주 두 꼴만 빠진다(R3-5l ①); `legend=True`도 판정용 — 머리 아래에 뜻 한 줄(R3-5p ②). 걷기 표·
        `case walk`·조사 프롬프트는 기본값 그대로."""
        if not self.hops and not self.stopped:
            return []
        counted = f"(유형 세기 {self.counts}번 {self.count_seconds:.1f}초)" if self.counts else ""
        head = [f"걷기(코드가 상류를 걸었다): 홉 {len(self.hops)} · 읽기 {self.reads} · {self.seconds:.1f}초{counted} — 멈춤: {self.stopped}"]
        if not self.hops:
            # 던진 걷기(홉 0)도 보인다(측정 #11 P0 2) — 사유 한 줄이 없으면 리드도 사람도 걷기가 있었는지 모른다.
            return head
        notes = self.notes if join_notes else [n for n in self.notes if not any(m in n for m in JOIN_NOTE_MARKS)]
        return (head + ([WALK_LEGEND] if legend else []) + ["  키 | 쓴 쪽 | 상태 | 증거"] + [h.line() for h in self.hops] + [f"  주: {note}" for note in notes]
                + [f"  주: {fact}" for fact in self.facts])


class Case(StrictModel):
    """조사 사건 하나.

    `origin`이 두 입구(사람·순찰)를 가르는 **유일한** 필드다. 나머지 경로가 같아야
    원인 판정 로직이 한 벌로 유지된다.
    """

    id: str
    gbm: str
    fct: str
    origin: Literal["human", "patrol"]
    symptom: str
    t0: datetime
    # 순찰이 연 케이스의 출발점 — 어느 점검, 어느 대상에서 왔나. 사람이 연 케이스는 None.
    # 브리핑이 config에서 점검 → 판정이 본 프로브 → REST 항목 → path를 되짚어 리드에게 "증상이
    # 관찰된 자리"(사다리의 첫 칸)를 준다. 여기엔 이름만 두고 해석은 briefing이 한다.
    check: str | None = None
    target: str | None = None

    @property
    def site(self) -> str:
        return f"{self.gbm}/{self.fct}"


# ── 판정 (12a) ──────────────────────────────────────────────────────
#
# `degraded`는 **코드만 찍는 낙인**이다 — "조사가 안 돌았다"(리드 LLM 실패·증거 0건·판정을 못
# 받음)를 "조사했는데 못 가렸다"(`inconclusive`)와 가르기 위한 값이라, 리드가 고르면 뜻이
# 사라진다. 리드가 낼 수 있는 집합은 `lead.ConcludeReply`가 이 하나를 뺀 것이다.
# `not_a_defect`(결함 아님, R3-5d ⑤ — 사람 결정 10-19 (3))는 원인이 없는 판정이다 — root_cause 없이 `basis`에 근거(증거 id)를 둔다. 리드가 낼 수
# 있지만 verify가 걷기와 대조해서만 통과시킨다: (a) 걷기 멈춤 `입력이 다 정상` (b) 홉 표에 `나쁨` 없음 (c) 멈춘 클래스의 코드 증거와 비지 않은 입력
# 증거를 함께 인용 (d) 확신 상한 medium. "증거 id 하나 이상"은 모든 판정이 지나 구분력이 없었다.
VerdictType = Literal["logic_bug", "data_loss", "config_error", "stale_data",
                      "external", "inconclusive", "degraded", "not_a_defect"]
Confidence = Literal["high", "medium", "low"]


class CauseLink(StrictModel):
    """인과 사슬의 다리 하나 — 부품과 그 근거.

    `component`는 토폴로지의 서비스 이름이거나 **리드가 본 증거에 나온 자원 이름**이어야 한다.
    verify가 그걸 검사한다 — 태스크의 "찾지 않고 이름을 댔다"가 판정에서는 "없는 부품을
    가리켰다"가 되고, 보고서가 그 이름을 그대로 싣기 때문이다.
    """

    component: str
    evidence_ids: list[str]
    # 기여 요인: 근본 원인과의 관계 / 후보: 왜 후보이고 왜 최상위가 아닌가.
    relation: str | None = None
    # 후보(alternates) 전용. 최상위의 신뢰도는 `Verdict.confidence` 하나다 — 둘 다 두면
    # 보고서가 두 값을 보인다. root_cause·contributing에서는 코드가 None으로 만든다.
    confidence: Confidence | None = None


class Verdict(StrictModel):
    verdict_type: VerdictType
    root_cause: CauseLink | None = None
    alternates: list[CauseLink] = []          # 최상위 다음의 후보들, 유력한 순
    contributing: list[CauseLink] = []
    confidence: Confidence
    recommendations: list[str] = []
    caveats: list[str] = []
    narrative: str
    # 원인 없는 판정(`not_a_defect`)의 근거 증거 id들(R3-5d ⑤) — 다리가 없으니 인용이 여기 실린다. verify가 실재·조건 (c)를 검사한다.
    basis: list[str] = []

    @model_validator(mode="after")
    def _conclusive_needs_root_cause(self):
        if self.verdict_type not in ("inconclusive", "degraded", "not_a_defect") and self.root_cause is None:
            raise ValueError("결론이 있는 판정에는 root_cause가 필요하다")
        if self.verdict_type == "not_a_defect" and self.root_cause is not None:
            raise ValueError("결함 아님(not_a_defect)에는 root_cause가 없다 — 근거는 basis에")
        return self
