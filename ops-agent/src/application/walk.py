"""R3-3 ② — 코드가 상류를 걷는다.

측정 #9: 쓴 쪽 링크·pinned·예시 한 칸이 작동해도 c-1은 원천 키까지 세 홉이 걸렸고, c-2는 첫 나쁜 값을 읽고도 못 봤다 — 리드가 한 홉씩 걷는
구조의 한계다. 입구 노드의 고리(키 값의 잎 = 클래스 → `code.resources` → 자원 키 읽기)를 **코드가 키마다 반복**하고, 리드는 표를 받는다.

규칙(사람 결정 10-14): 나쁨은 없음·빈 배열·0행뿐 — 손 규칙 없음(단일값 필드는 읽는 쪽 코드 줄이 정한다 — R3-4 ③: 어댑터 안의 조회, 범위는
그 클래스의 파일 + `get("X")`↔`register(component="X")`로 이은 컴포넌트 파일, 짝은 한 비교식의 양쪽; runner를 안 거쳐 읽기 상한·증거 밖). 값이 그 클래스를 대는 키는
그 클래스의 **출력**이라 입력에서 뺀다(측정 #9 P0 3: `code.resources`가 발행 명령의 대상 자원 줄을 읽기로 세어 자기 출력이 입력에 섞였다).
나쁜 입력의 쓴 쪽을 알면 한 홉 더, 모르면 거기서 멈춘다(다음 홉은 그 키의 `code.uses`). 입력이 다 정상이면 멈춘다(그 자리의 다음 홉은 ④).
같은 클래스 이름이 두 레포에 있으면 **레포 단위**로 가른다(R3-4 ①, 측정 #10 P0 2) — 한 레포를 여러 서비스가 `path` 없이 공유하면 표에
`<레포>(서비스 N개 공유)`로 적고 그 레포를 `code.resources repo=`로 넘긴다. 한 가지의 `code.resources` 실패는 그 행에만 적고 다른 가지는 계속 걷는다.
멈춘 자리는 **가장 깊은 나쁜 홉**이고(R3-4 ②, 측정 #10 P0 3: "마지막 실패"는 다른 가지의 일이었다) 다음 칸은 늘 낸다 — 리터럴 줄의 함수 → 그 자리의
질의(쓴 쪽 모름 `code.uses`, 못 걸음 `code.resources`, 걸었는데 입력이 다 정상이면 읽는 메서드 전체, 입력이 0이면 "입력을 모른다"와 클래스 본문).
pinned 본문은 그 홉까지의 사슬만(P0 4). 읽기의 id는 리드와 같은 한 단계(`t-2`…, `walked` 플래그 — P1 5).
상한 깊이 4·읽기 15, 시간 120초(주입 시계, 안전장치 — R3-5z ㉜) — 상한에서 멈추면 다음 홉은 그 자리의 `code.resources`(리드가 이어 걷는다; 이미 읽은
것이면 ③의 입력 칸 사다리가 이어 받는다). 걸은 읽기는 State에 증거로 남고(판정이 인용한다) 브리핑이 접는다. 던지지 않는다 — 호출부(노드)가 한 번 더 감싼다.
메시지 입력(R3-5d ④, 사람 결정 10-19): 인덱스는 토픽 입력을 자원으로 못 센다 — 걸은 클래스를 댄 키 값의 포인터(`metadata.source`: 토픽·파티션·오프셋)가
그 키를 만든 메시지 **한 건**을 가리키니 그 한 건을 입력으로 읽는다(`kafka.message_at`, 증거는 세기만). 값 판정·단일값 판정은 키 값과 같다. 보존 범위
밖이면 "키를 만든 메시지가 토픽에 없다"(나쁨), 포인터가 없으면 "포인터 없음"만(토픽을 짐작하지 않는다). 발행 쪽은 클래스가 아니라 config 발행 선언
(같은 이름 클래스가 두 레포)이고 그쪽으로 걷지는 않는다 — 선언이 없으면 우리 밖.
구독 토픽 입력(R3-5s ⑥): 걸은 클래스의 `[topic]` 입력은 값이 아니라 **보존 범위**(`kafka.offsets`)로 읽고 쓴 쪽 칸은 발행 선언이다 — 토픽의 값에 쓴 클래스 이름이
있을 리 없다(측정 #29 재측정 2부: `kafka.tail`로 읽어 `쓴 쪽을 모른다`로 멈췄다). 비었으면 `구독 토픽이 비었다`(없는 키의 쓰는 클래스의 토픽 홉과 같다), 발행
쪽으로 걷지는 않는다.
없는 키의 쓴 쪽을 인덱스가 모르면(R3-5t ②, 측정 #29 3부: `인덱스에 쓰는 함수가 없다` 주를 리드가 "쓰는 코드 누락"으로 읽어 logic_bug): 같은 GBM의 **다른 사이트**에서
같은 키(없으면 같은 템플릿의 첫 키)의 값을 읽어(`peer` — 호출부가 준다, 읽기 전용) 그 값이 대는 인덱스 클래스를 쓴 쪽으로, 쓴 쪽 칸에 출처(`<FCT> 값의 <자리>`)를
적고 그 클래스의 구독 토픽까지 전처럼 걷는다. 다른 사이트에도 없으면 주 줄 그대로. 근본은 P1-7(레지스트리 경유 쓰기)이라 그때까지의 메움이다.
"""
import json
import re
from datetime import date, datetime
from typing import Any, Awaitable, Callable, NamedTuple

from src.application.facts import key_head
from src.application.intake_map import _finish, _task, _unwrap, empties, empty_text, pointer_of, writer_of
from src.application.runner_probe import _same_valued, profile, type_count_status
from src.application.state import CaseState
from src.domain.jsonpath import select
from src.domain.case import JOIN_NOTE_MARKS, EvidenceRef, FilterHit, FilterScan, Hop, MessageKeys, PlanTask, Rung, Walk
from src.domain.investigation import TaskRunnerPort

MAX_DEPTH = 4
MAX_READS = 15
# 시간은 안전장치일 뿐이다(R3-5z ㉜ — 실접속 판 #41 2-a): 30초였을 때 실접속 읽기 1건 ≈ 3.5초라 같은 데이터·같은 코드의 걷기가 재생 판(홉 9)보다 짧게(홉 8)
# 멈췄다 — 걷기 결과가 망 속도에 따라 달라졌다. 걷기는 깊이·읽기 수로 멈추고, 이 값은 읽기 15건 × 8초. 짧게 둔 까닭이던 죽은 원 주소는 ㉚·㉛ 뒤로
# 3~6초 안에 프록시로 고정된다.
MAX_SECONDS = 120.0
# 걷기가 끝난 뒤 멈출 자리의 섞인 토픽 행을 세는 횟수의 상한(R3-5z ③) — 세기 한 번이 T + 표본 상한(기본 28초)까지라 둘.
MAX_COUNTS = 2
# 쓴 쪽이 성공으로 비워 쓴 키에서 멈춘 걷기의 멈춤 머리(R3-5z ⑤) — 결함 아님 조건 (a)와 그 주의 줄이 이 머리로 안다.
EMPTIED_STOP = "성공으로 비워 썼다"
# 못 채우는 템플릿(대상 키에 없는 자리) — scan 뒤 읽는 실재 키 수.
SCAN_READS = 5
# 단일값 필드의 나쁨은 **코드 줄**이 정한다(R3-3 ③ → R3-5 ③, 사람 결정 10-14·10-15 — 자리표시자 목록 같은 손 규칙은 두지 않는다): 입력을 읽는 쪽(걷고
# 있는 클래스)의 파일과 이은 컴포넌트 클래스 파일에서 필드 이름과 그 값이 한 비교식의 양쪽에 리터럴로 있고 **연산자가 `!=`면**(실측 `["<필드>"] != "-"`)
# 그 값의 행은 그 줄을 지나지 못한다. `==`는 그 값을 남기는 쪽이라 거름이 아니다(R3-5l ②, 사람 결정 10-25 — 측정 #22: `(df["<f>"] == "<v>")`를 거름으로
# 세어 기준 키가 가짜 나쁨). 필드 수 상한은 없다 — 어댑터가 비교식을 먼저 뽑아 단일값 전부와 맞춘다(측정 #11: 상한 6에 가려 7번째 필드를 못 봤다).


def dropping(hits: list[FilterHit]) -> list[FilterHit]:
    """거르는 줄 — `!=` 짝만(R3-5l ②). 한계(적어 둔다): `if r["f"] == "v": continue`처럼 `==`로 **버리는** 줄은 못 본다 — 결정이 연산자·리터럴까지라
    거기서 멈춘다."""
    return [h for h in hits if h.op == "!="]


def _blank(value: Any) -> bool:
    """빈 값 — 없음(필드 없음 포함)·빈 문자열·공백뿐인 문자열. 코드가 비교 전에 채우는 자리다(R3-5z ⑦)."""
    return value is None or (isinstance(value, str) and not value.strip())


# 날짜 꼴 값(R3-5z ⑧) — ISO 날짜(뒤에 시각이 붙어도)와 `YYYYMMDD` 문자열. 날짜로 안 서는 값(11-99)은 아니다.
_DATE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})(?:[T ][\d:.+\-Z]*)?$|^(\d{4})(\d{2})(\d{2})$")


def _date_of(value: Any) -> date | None:
    m = _DATE.match(value.strip()) if isinstance(value, str) else None
    if m is None:
        return None
    y, mo, d = m.group(1, 2, 3) if m.group(1) else m.group(4, 5, 6)
    try:
        return date(int(y), int(mo), int(d))
    except ValueError:
        return None


def latest_dates(rows: list[dict]) -> dict[str, tuple[str, date]]:
    """행들의 날짜 꼴 필드마다 가장 늦은 값 `(원문, 날짜)`(R3-5z ⑧) — 비지 않은 값이 **전부** 날짜 꼴인 필드만(하나라도 아니면 그 필드는 날짜 칸이 아니다)."""
    out: dict[str, tuple[str, date]] = {}
    for f in dict.fromkeys(f for r in rows for f in r):
        seen = [(v, _date_of(v)) for v in (r.get(f) for r in rows) if not _blank(v)]
        if seen and all(d is not None for _, d in seen):
            out[f] = max(seen, key=lambda p: p[1])
    return out


def _hashable(value: Any):
    return value if isinstance(value, (str, int, float, bool, type(None))) else json.dumps(value, sort_keys=True, ensure_ascii=False)


def _shown_keys(keys: set) -> str:
    shown = sorted(keys, key=repr)[:3]
    return "{" + ", ".join(repr(k[0] if len(k) == 1 else k) for k in shown) + (", …" if len(keys) > 3 else "") + "}"


# ── R3-5z ㊱ — 병합의 두 쪽 입력은 코드가 거슬러 간 출처로 고른다(재생 판 #45: 키 필드 이름을 가진 첫 읽은 입력을 골라 같은 이름 필드를 가진 다른 입력을 셌고,
# 상대도 상대 키 이름을 가진 다른 첫 입력이라 병합 호출의 다른 피연산자가 아니었다) ──
# 읽은 입력의 출처 표지는 `<종류>:<선언 이름>`(redis·mongo), 메시지·표본은 `topic:<토픽>`. 병합식 조회의 출처(R3-5z ㉟)와 같은 표지면 맞고, "클래스가 받는 값"(`param:`)은
# 그 클래스의 메시지 입력과 맞는다. 맞는 입력 중 키 필드를 가진 것이 꼭 하나일 때만 그 쪽 입력이다 — 이름만 같은 다른 입력은 후보가 아니다.
_NA = ("<NA>",)                                                                           # 병합 키의 null — pandas 병합은 null 키끼리 짝을 짓는다


def _origin_matches(origins, token: str) -> bool:
    return token in origins or (token.startswith("topic:") and any(o.startswith("param:") for o in origins))


def _shown_origins(origins) -> str:
    return ", ".join(f"클래스가 받는 값({o[len('param:'):]})" if o.startswith("param:") else o.split(":", 1)[-1] for o in origins)


def _field_key(rows: list, name: str, m) -> tuple[str, str] | None:
    """행에서 그 필드를 찾는 이름과 이름 변환 꼬리 — 그대로, 없으면 ⑳의 컬럼 이름 변환을 거친 이름. 없으면 None."""
    if any(isinstance(r, dict) and name in r for r in rows):
        return name, ""
    if m.rename:
        key = next((k for k in dict.fromkeys(k for r in rows if isinstance(r, dict) for k in r) if renamed_by(m.rename, k) == name), None)
        if key is not None:
            return key, f" — 입력 필드 {key}가 {m.rename_at} 뒤 {name}"
    return None


class _Side(NamedTuple):
    entry: Any                 # 고른 읽은 입력 `(라벨, 증거, 행들, …, 출처 표지)` — 못 정했으면 None
    keys: tuple = ()           # 그 입력 행에서 키 필드를 찾는 이름들
    renamed: str = ""          # 이름 변환 꼬리(⑳)
    why: str = ""              # 못 정한 까닭
    lacking: bool = False      # 출처는 아는데 읽은 입력이 그것을 못 댄다(안 읽음·키 필드 없음) — 표본이면 셀 수 있다(R3-5z ㉞)


def _side(origins, inputs, fields, m, cut: bool = False) -> _Side:
    """출처와 맞는 읽은 입력 중 키 필드(전부)를 가진 꼭 하나(R3-5z ㊱). 못 정하면 그 까닭."""
    if not origins:
        # 추적이 상한에 잘렸으면 그렇게 적는다 — 받는 값으로 떨어뜨리지 않는다(R3-5z ㊲ 3)
        return _Side(None, why="코드에서 그 프레임이 어디서 오는지 못 따라갔다" + ("(추적 상한에서 잘렸다)" if cut else ""))
    matched = [e for e in inputs if _origin_matches(origins, e[-1])]
    if not matched:
        return _Side(None, why=f"그 프레임은 {_shown_origins(origins)}에서 오는데 이 걷기가 그 입력을 안 읽었다", lacking=True)
    having = []
    for e in matched:
        found = [_field_key(e[2], f, m) for f in fields]
        if e[2] and all(found):
            having.append(_Side(e, tuple(k for k, _ in found), "".join(t for _, t in found)))
    if not having:
        empty = all(not e[2] for e in matched)
        return _Side(None, why=f"{', '.join(e[0] for e in matched)}에 " + ("행이 없다" if empty else f"키 필드 {'+'.join(fields)}가 없다"), lacking=not empty)
    if len(having) > 1:
        return _Side(None, why=f"출처와 맞고 키 필드를 가진 입력이 여럿이다({', '.join(s.entry[0] for s in having)})")
    return having[0]


def _merge_value(value: Any, rules) -> Any:
    """병합이 보는 키 값 — null(없음·NaN)과 코드가 병합 전에 NA로 바꾸는 값은 `_NA`, 그 밖은 값 그대로. 빈 문자열·공백 문자열은 값이다."""
    if value is None or (isinstance(value, float) and value != value):
        return _NA
    if isinstance(value, str):
        for kind, lit in rules:
            try:
                if (value == lit) if kind == "value" else re.search(lit, value):
                    return _NA
            except re.error:
                continue
    return _hashable(value)


def _null_rules(m, side: str, names) -> tuple[list[tuple[str, str]], list[str]]:
    """그 쪽 피연산자의 길에서 만난 NA 바꾸기 중 그 키에 걸리는 것(열 한정이 없거나 그 키·입력 필드 이름) — `([(종류, 리터럴)], [자리])`."""
    picked = [(kind, lit, place) for s, col, kind, lit, place in m.nulls if s == side and (not col or col in names)]
    return [(k, lit) for k, lit, _ in picked], list(dict.fromkeys(place for _, _, place in picked))


def join_unmatched(merges, inputs) -> list[tuple[Any, str]]:
    """겹침을 못 센 병합식과 그 까닭(R3-5h ①·R3-5i ① → R3-5z ㊱). 두 쪽 입력은 코드가 거슬러 간 출처로 고른다 — 한쪽이라도 못 정하면
    `키 필드(…)의 입력을 못 정했다: <쪽> — <까닭>`, 두 쪽이 같은 입력이면 `키 필드(…)를 가진 행이 한 입력 <라벨>에만 있다(<쪽> 값 전부 None)`. 두 쪽이 다른 입력이면 여기
    말고 `join_check`가 센다. `inputs`는 `(라벨, 증거, 행들, …, 출처 표지)`."""
    out = []
    for m in merges:
        fields = f"키 필드({'+'.join(m.left)} ↔ {'+'.join(m.right)})"
        a, b = _side(m.left_from, inputs, m.left, m, "left" in m.cut), _side(m.right_from, inputs, m.right, m, "right" in m.cut)
        if a.entry is None or b.entry is None:
            parts = [f"{side} — {s.why}" for side, s in (("왼쪽", a), ("오른쪽", b)) if s.entry is None]
            out.append((m, f"{fields}의 입력을 못 정했다: {' · '.join(parts)}"))
            continue
        if a.entry[1] != b.entry[1]:
            continue
        # 두 쪽이 한 입력이다 — 짝이 안 나온다. 그 입력에서 한쪽 키 값이 전부 None이면 그 사실도 — **필드별로**(측정 #20: 오른쪽 3필드 중 하나만 전 행 None).
        rows = [r for r in a.entry[2] if isinstance(r, dict)]
        blank = []
        for side, keys, names in (("왼쪽", a.keys, m.left), ("오른쪽", b.keys, m.right)):
            empty = [n for k, n in zip(keys, names) if rows and all(r.get(k) is None for r in rows)]
            if empty:
                blank.append(f"{side} {'+'.join(empty)}")
        tail = f"({'·'.join(blank)} 값 전부 None)" if blank else ""
        out.append((m, f"{fields}를 가진 행이 한 입력 {a.entry[0]}에만 있다{tail}"))
    return out


def fill_fields(merge, left_rows: list, right_rows: list) -> tuple[dict[str, str], dict[str, str]]:
    """채움값 후보 열(R3-5h ②) — 이어진 호출의 문자열을 받는 열은 보존 안 되는 쪽 입력의 열이다: left면 오른쪽, right면 왼쪽, outer면 양쪽. 양쪽 이름이 같은
    키는 하나로 합쳐져 채워지지 않으니 뺀다. → ({열: 채움값}, {열: 왼쪽|오른쪽}). 이어진 호출이 없으면 둘 다 빈 사전."""
    if not merge.chained:
        return {}, {}
    value = merge.chained[1]
    left_cols = {k for r in left_rows if isinstance(r, dict) for k in r}
    right_cols = {k for r in right_rows if isinstance(r, dict) for k in r}
    coalesced = {f for f, g in zip(merge.left, merge.right) if f == g}
    sides: dict[str, str] = {}
    if merge.how in ("right", "outer"):
        sides.update({c: "왼쪽" for c in left_cols - coalesced})
    if merge.how in ("left", "outer"):
        sides.update({c: "오른쪽" for c in right_cols - coalesced})
    return {c: value for c in sorted(sides)}, sides


def fill_source(merges, watch: tuple[str, str] | None, inputs) -> str:
    """병합 뒤 채움값이 이어 온 나쁜 단일값과 같으면 그 병합 키 ← 입력 필드 사실(R3-5z ⑱ — 측정 #34 4: 작업자 걷기가 처리기에서 `입력이 다 정상`으로 멈췄는데 나쁜 값은
    그 클래스의 outer 병합 바로 뒤 `fillna("<v>")`와 같았고, 그 병합 키는 입력 필드로 만들며 입력에서 그 필드가 전부 공백이었다). 입력은 그 필드를 읽는 프레임의 출처로
    고른 것(R3-5z ㊱)이고, 그 필드가 모든 행에 있고 값이 하나일 때만 — `병합 뒤 <호출>(<v>)가 이어 온 단일값 <f>=<v>와 같다(<병합 자리>) · 병합 키 <열> ← 입력 필드
    <필드>(<자리>): <입력> n행 전부 <값>`. 아니면 빈 문자열. `inputs`는 `(라벨, 증거, 행들, …, 출처 표지)`."""
    if watch is None:
        return ""
    field, value = watch
    for m in merges:
        if not m.chained or m.chained[1] != value:
            continue
        for col, src, path, line in m.sources:
            mine = _side(m.source_from.get(col, []), inputs, [src], m, col in m.cut)
            if mine.entry is None:
                continue
            label, rows, key = mine.entry[0], mine.entry[2], mine.keys[0]
            vals = [r[key] for r in rows if isinstance(r, dict) and key in r]
            if rows and len(vals) == len(rows) and len({json.dumps(v, sort_keys=True, default=str) for v in vals}) == 1:
                return (f"병합 뒤 {m.chained[0]}({value!r})가 이어 온 단일값 {field}={value!r}와 같다({m.path}:L{m.line}) · "
                        f"병합 키 {col} ← 입력 필드 {src}({path}:L{line}): {label} {len(rows)}행 전부 {vals[0]!r}{mine.renamed}")
    return ""


class Pairs(NamedTuple):
    merge: Any
    col: str
    fact: str          # `<자리>(<how>) 키 <열> ← 입력 필드 <필드>(<자리>): <입력> n행 중 키 공백 a(NA x행 · 상대와 짝 y행 — <NA 바꾸기>) · <상대>.<키>에 있는 값 b행(예) · 없는 값 c행(예)`
    unpaired: bool     # 짝 0 — 있는 값 0이고 공백 행도 상대와 짝이 안 된다
    why: str = ""      # 못 셌다 — 두 쪽 입력 중 못 정한 쪽과 그 까닭(그때 `fact`는 빈 문자열)
    lacking: bool = False  # 입력 쪽 출처는 아는데 읽은 입력이 못 댄다 — 표본이면 셀 수 있다(R3-5z ㉞)


def _examples(values: list) -> str:
    shown = list(dict.fromkeys(_hashable(v) for v in values))
    return f"(예: {', '.join(repr(v) for v in shown[:3])}{', …' if len(shown) > 3 else ''})" if shown else ""


def _key_side(m, col: str) -> str:
    """키 열을 만든 자리가 있는 쪽 — 병합식 조회가 실은 쪽(`source_side`), 없으면 열이 든 쪽(왼쪽 먼저). 키 이름이 두 쪽에 같으면(`on=`) 열 이름으로는 못 가른다(R3-5z ㊲ 5:
    늘 왼쪽으로 보아 오른쪽 피연산자에서 만든 키의 상대가 자기 자신이 됐다)."""
    side = m.source_side.get(col)
    if side == "right" and col in m.right or side == "left" and col in m.left:
        return side
    return "left" if col in m.left else "right"


def _other(m, col: str) -> tuple[str, str | None, list[str], bool]:
    """키 열의 상대 — `(상대 열, 상대 키를 만든 입력 필드 또는 None, 상대 쪽 출처, 그 추적이 잘렸나)`. 상대 키도 입력 필드로 만들었으면 그 프레임의 출처, 아니면 병합 호출의
    다른 피연산자의 출처."""
    side = _key_side(m, col)
    other = m.right[m.left.index(col)] if side == "left" else m.left[m.right.index(col)]
    o_src = next((s for c, s, _, _ in m.sources if c == other and c != col), None)
    o_side = "right" if side == "left" else "left"
    return (other, o_src, m.source_from.get(other, []) if o_src else (m.right_from if side == "left" else m.left_from),
            (other in m.cut) if o_src else (o_side in m.cut))


def join_pairs(merges, inputs) -> list[Pairs]:
    """병합 짝(R3-5z ㉝ → ㊱). 키 열이 `sources`로 입력 필드에 이어진 병합 키마다 — 입력 쪽은 그 필드를 읽는 프레임의 출처와 맞는 읽은 입력, 상대 쪽은 병합 호출의 다른
    피연산자의 출처와 맞는 읽은 입력(상대 키도 입력 필드로 만들었으면 그 프레임의 출처). 둘 중 하나라도 못 정하면 세지 않고 `why`에 까닭(재생 판 #45 2·3: 이름만 같은 다른
    입력을 셌다). 짝은 pandas처럼 값이 같을 때 — null 키끼리는 짝이고, 빈 문자열·공백 문자열은 값이다. 코드가 병합 전에 NA로 바꾸는 값(병합식 조회의 `nulls`)은 null로
    본다(재생 판 #45 4: 원천 공백은 그 바꾸기에 안 걸려 상대의 없음 값과 짝이 될 수 없었는데 공백끼리 짝이라고 보았다). `inputs`는 `(라벨, 증거, 행들, …, 출처 표지)`."""
    out: list[Pairs] = []
    for m in merges:
        if len(m.left) != len(m.right):
            continue
        for col, src, path, line in m.sources:
            if col not in m.left and col not in m.right:
                continue
            side = _key_side(m, col)
            o_side = "right" if side == "left" else "left"
            other, o_src, o_origins, o_cut = _other(m, col)
            mine = _side(m.source_from.get(col, []), inputs, [src], m, col in m.cut)
            if mine.entry is None:
                out.append(Pairs(m, col, "", False, f"입력 쪽 — {mine.why}", mine.lacking))
                continue
            theirs = _side(o_origins, inputs, [o_src or other], m, o_cut)
            if theirs.entry is None or theirs.entry[1] == mine.entry[1]:
                why = f"상대 쪽 — {theirs.why}" if theirs.entry is None else f"두 쪽이 같은 입력 {mine.entry[0]}이다"
                out.append(Pairs(m, col, "", False, why))
                continue
            key, o_key = mine.keys[0], theirs.keys[0]
            rules, places = _null_rules(m, side, {col, src, key})
            o_rules, _ = _null_rules(m, o_side, {other, o_src or other, o_key})
            values = [r.get(key) if isinstance(r, dict) else None for r in mine.entry[2]]
            o_keys = {_merge_value(r.get(o_key) if isinstance(r, dict) else None, o_rules) for r in theirs.entry[2]}
            blank = [v for v in values if _blank(v)]
            hit = [v for v in values if not _blank(v) and _merge_value(v, rules) in o_keys]
            miss = [v for v in values if not _blank(v) and _merge_value(v, rules) not in o_keys]
            na = sum(1 for v in blank if _merge_value(v, rules) == _NA)
            paired = sum(1 for v in blank if _merge_value(v, rules) in o_keys)
            tail = (f"(NA {na}행 · 상대와 짝 {paired}행 — " + (f"병합 전 NA 바꾸기 {', '.join(places)}" if places else "병합 전 NA 바꾸기 없음") + ")") if blank else ""
            fact = (f"{m.path}:L{m.line}({m.how}) 키 {col} ← 입력 필드 {src}({path}:L{line}): {mine.entry[0]} {len(values)}행 중 키 공백 {len(blank)}{tail} · "
                    f"{theirs.entry[0]}.{other}에 있는 값 {len(hit)}행{_examples(hit)} · 없는 값 {len(miss)}행{_examples(miss)}{mine.renamed}")
            out.append(Pairs(m, col, fact, not hit and not paired))
    return out


def _lacks_source(m, inputs) -> bool:
    """입력 쪽 출처가 메시지(클래스가 받는 값·토픽)인데 읽은 입력이 그것을 못 대고(안 읽음·키 필드 없음) 상대 쪽은 정해진다 — 그 토픽 끝 표본이면 셀 수 있다(R3-5z ㉞ → ㊱).
    입력 쪽 출처가 다른 자원이면 표본(토픽 끝)으로는 못 센다."""
    if len(m.left) != len(m.right):
        return False
    for col, src, _, _ in m.sources:
        origins = m.source_from.get(col, [])
        if (col in m.left or col in m.right) and any(o.startswith(("param:", "topic:")) for o in origins):
            if _side(origins, inputs, [src], m).lacking:
                other, o_src, o_origins, _ = _other(m, col)
                if _side(o_origins, inputs, [o_src or other], m).entry is not None:
                    return True
    return False


def _message_rows(message: Any) -> list[dict]:
    """tail 메시지 하나의 행들 — 값 안의 첫 문서 목록, 목록이 없고 값이 객체면 그 객체 하나(메시지 하나가 한 행인 토픽). 실어댑터는 메시지를
    `{partition, offset, …, value}`로, 스텁(재생)은 값 그대로 준다 — 둘 다 받는다."""
    value = message["value"] if isinstance(message, dict) and "offset" in message and "value" in message else message
    rows = rows_of({"value": value})
    if rows:
        return rows
    value = _unwrap({"value": value})
    return [value] if isinstance(value, dict) else []


def renamed_by(steps, name) -> str | None:
    """컬럼 이름 변환 단계(R3-5z ⑳)를 이름 하나에 — `re.sub`·`lower`만. 문자열이 아니거나 정규식이 안 읽히면 None."""
    if not isinstance(name, str):
        return None
    try:
        for step in steps:
            name = re.sub(step[1], step[2], name) if step[0] == "sub" else name.lower() if step[0] == "lower" else None
            if name is None:
                return None
    except re.error:
        return None
    return name


def join_check(merges, inputs) -> list[tuple[tuple[str, str], tuple[str, str], str, Any]]:
    """조인 검사(R3-5g ④-b, P1-5 — 사람 결정 10-20 → R3-5z ㊱): 병합식마다 두 쪽 입력의 키 값 집합이 겹치는지. 안 겹치면 `((왼쪽 라벨, 증거), (오른쪽 라벨, 증거),
    문구, 병합식)`. 왼쪽은 병합 호출의 왼쪽 피연산자가 온 읽은 입력, 오른쪽은 오른쪽 피연산자가 온 다른 읽은 입력(병합식 조회가 코드로 거슬러 간 출처) — 키 필드 이름만으로
    고르면 두 입력이 두 이름을 다 가질 때 뒤바뀐 쌍이 나왔다(재생 판 #45 5). 못 정했거나 한쪽이 비었거나 겹치는 값이 하나라도 있으면 아니다. 코드 비교식이 아니라 양쪽
    데이터의 키 차이로만 보이는 거름(사내 작업자 배지: 원천의 빈 작업대 코드가 기준표에 없어 inner 병합이 0건)을 이것으로 본다. `inputs`는 `(라벨, 증거, 행들, …, 출처 표지)`."""
    out: list[tuple[tuple[str, str], tuple[str, str], str, Any]] = []
    for m in merges:
        a, b = _side(m.left_from, inputs, m.left, m), _side(m.right_from, inputs, m.right, m)
        if a.entry is None or b.entry is None or a.entry[1] == b.entry[1]:
            continue
        a_keys = {tuple(_hashable(r.get(k)) for k in a.keys) for r in a.entry[2] if isinstance(r, dict) and all(k in r for k in a.keys)}
        b_keys = {tuple(_hashable(r.get(k)) for k in b.keys) for r in b.entry[2] if isinstance(r, dict) and all(k in r for k in b.keys)}
        if not a_keys or not b_keys or (a_keys & b_keys):
            continue
        note = f"{a.entry[0]}.{'+'.join(m.left)} {_shown_keys(a_keys)} ↔ {b.entry[0]}.{'+'.join(m.right)} {_shown_keys(b_keys)} 겹침 0 ({m.how} 병합)"
        out.append(((a.entry[0], a.entry[1]), (b.entry[0], b.entry[1]), note, m))
    return out


def rows_of(raw: Any) -> list[dict]:
    """값 안의 첫 문서 목록 — 맨 위 목록이거나 객체의 첫 목록 값(`status_of`와 같은 자리). 없으면 빈 목록."""
    value = _unwrap(raw)
    if isinstance(value, list):
        return value if value and all(isinstance(r, dict) for r in value) else []
    if isinstance(value, dict):
        for v in value.values():
            if isinstance(v, list) and v and all(isinstance(r, dict) for r in v):
                return v
    return []


# `code.resources` 본문의 자원 줄 — `    <이름> [<종류>] — <메서드> (<파일>:L<줄>)`. 읽기 구간이 앞, 쓰기 구간이 뒤(`query.resources_lines`).
# 실행기가 repr로 눕힌 텍스트(개행이 `\n` 두 글자)도 받는다 — 브리핑이 증거 본문에서 같은 것을 뽑는다.
_RESOURCE = re.compile(r"(?:\\n|\n) {4}(\S+) \[(rediskey|collection|topic)\] — ")
_WRITES_AT = re.compile(r"(?:\\n|\n) {2}쓰기 \d+:")


def inputs_in(text: str) -> list[tuple[str, str]]:
    """`code.resources` 텍스트에서 그 클래스가 **읽는** 자원 `(이름, 종류)`들 — 쓰기 구간은 뺀다."""
    m = _WRITES_AT.search(text)
    return _RESOURCE.findall(text[:m.start()] if m else text)


# 쓰기 줄의 자리 — 줄 끝에 넘김 표시(` · 키를 조립해 send()로 넘긴다`)가 붙어도 첫 `(<파일>:L<줄>)`이 그 줄의 메서드 자리다.
_OUTPUT = re.compile(r"(?:\\n|\n) {4}(\S+) \[(rediskey|collection|topic)\] — [^\n]*?\(([^()\s]+:L\d+)\)")


def outputs_in(text: str) -> list[tuple[str, str, str]]:
    """`code.resources` 텍스트에서 그 클래스가 **쓰는** 자원 `(이름, 종류, 쓰기 줄 자리)`들(R3-5z ⑥) — 읽기 구간은 뺀다."""
    m = _WRITES_AT.search(text or "")
    return _OUTPUT.findall(text[m.start():]) if m else []


_LOC = re.compile(r"\(([^()\s]+):L(\d+)\)")


def class_at(text: str) -> tuple[str, int] | None:
    """`code.resources` 본문 머리줄의 클래스 자리 `(경로, 줄)` — 입력이 0인 클래스의 다음 칸은 그 본문이다(`code.read line=`이 머리 줄을 품은 심볼을 준다)."""
    head = re.split(r"\\n|\n", text, maxsplit=1)[0]
    m = _LOC.search(head)
    return (m.group(1), int(m.group(2))) if m else None


def reader_at(text: str) -> tuple[str, int] | None:
    """첫 읽기 자원 줄의 메서드 자리 `(경로, 줄)` — 입력이 다 정상인 클래스의 다음 칸은 **읽는 메서드 전체**다(사람 결정: `_run` 전체)."""
    m = _WRITES_AT.search(text)
    head = text[:m.start()] if m else text
    r = _RESOURCE.search(head)
    if r is None:
        return None
    at = _LOC.search(head, r.end())
    return (at.group(1), int(at.group(2))) if at else None


def fill_key(template: str, *, declared: str, key: str) -> str | None:
    """입력 템플릿의 자리를 대상 키에서 채운다 — 선언 `alarm:stats:{line}`과 실재 키 `alarm:stats:L1`에서 `{line}`=`L1`. 못 채우는 자리가 있으면
    None(호출부가 scan으로 간다)."""
    if "{" not in template:
        return template
    try:
        m = re.match("^" + re.sub(r"\\\{(\w+)\\\}", r"(?P<\1>.+?)", re.escape(declared)) + "$", key)
        return template.format_map(m.groupdict() if m else {})
    except (re.error, KeyError, IndexError, ValueError):
        return None


# 쓰기 줄의 자리표는 `[<레포> · <서비스>]` 또는 공유 레포의 `[<레포>]`(서비스 없음 — 측정 #27: 사내 `<AGV 키>`의 쓰기 줄이 이 꼴이라 빠졌다, R3-5q ①).
_USES_ENTRY = re.compile(r"^\s*(?P<qual>[\w.]+) \([^)]*\) \[(?P<repo>[^\]·]+?)(?: · (?P<service>[^\]]+))?\]")
_USES_WRITES = re.compile(r"^\s*쓰기 (\d+):$")


def writers_in(text: str, classes: frozenset[str]) -> list[tuple[str, str]]:
    """`code.uses` 글의 **쓰기** 줄에서 `(인덱스 클래스, 서비스)`들 — 없는 키의 쓴 쪽 후보(R3-5p ①-c). 읽기 줄은 안 보고, 클래스 이름이 안 든 모듈 함수는
    안 센다(쓴 쪽은 늘 클래스였다 — 측정 #8). 글의 모양은 `query.uses_lines`가 정한다."""
    found: list[tuple[str, str]] = []
    writing = False
    for line in (text or "").splitlines():
        head = line.strip()
        if re.match(r"^(쓰기|읽기) \d+:$", head):
            writing = head.startswith("쓰기")
            continue
        m = _USES_ENTRY.match(line) if writing else None
        if m is None:
            continue
        cls = next((part for part in m.group("qual").split(".") if part in classes), "")
        service = (m.group("service") or "").strip()
        if cls and (cls, service) not in found:
            found.append((cls, service))
    return found


def writes_in(text: str) -> int:
    """`code.uses` 글의 쓰기 줄 수(머리의 `쓰기 N:`) — 0이면 인덱스가 쓴 쪽을 모른다(측정 #27 (b): `<PGM 키>`)."""
    for line in (text or "").splitlines():
        m = _USES_WRITES.match(line)
        if m:
            return int(m.group(1))
    return 0


def _topic_status(data: Any, error: str, mixed: str = "") -> tuple[str, bool, str]:
    """구독 토픽의 보존 범위 홉 상태 `(문장, 나쁜가, 멈춤에 붙일 토막)` — 비었으면(남은 메시지 0) 나쁨, 남아 있으면 `정상 —`(R3-5t ③, 측정 #29 3부: 판정 낱말이
    없어 빈 행과 한눈에 안 갈렸다 — 키 행의 `정상 — …`과 같은 꼴). 못 읽었으면 모르는 것. `mixed`는 라우터가 유형별로 나눠 보내는 토픽이라는 사실(R3-5w ② —
    측정 #31 a: `정상 — 남은 메시지 10만`이 그 클래스 유형의 메시지가 오는지를 말하지 않았다) — 남아 있어도 `모름 —`이다. 비었으면 어느 유형도 안 왔으니 나쁨."""
    if not isinstance(data, dict):
        return f"읽기 실패 — {error}", False, "범위 읽기 실패"
    parts = data.get("partitions") or []
    rng = (f"{parts[0]['begin']}~{parts[0]['end']}" if len(parts) == 1
           else ", ".join(f"{p['partition']}: {p['begin']}~{p['end']}" for p in parts))
    left = data.get("messages", 0)
    text = f"보존 범위 {rng} · 남은 메시지 {left}"
    if left and mixed:
        return f"모름 — {mixed} · {text}", False, f"범위 {rng}, 남은 메시지 {left} — {mixed}"
    return (f"비었다 — {text}" if not left else f"정상 — {text}"), not left, f"범위 {rng}, 남은 메시지 {left}"


def status_of(raw: Any) -> tuple[str, bool]:
    """읽은 값의 상태 `(문장, 나쁜가)` — 없음·0행·빈 배열·빈 객체만 나쁘다. 정상이면 행 요약(`profile`)을 같이 — 표 한 줄에서 "554행 두 필드 전부 '-'"가
    보여야 한다(측정 #9 P0 2)."""
    if raw is None:
        return "없음", True
    value = _unwrap(raw)
    if isinstance(value, list):
        if not value:
            return "0행", True
        return (f"정상 — {profile(value)}" if all(isinstance(r, dict) for r in value) else f"정상 — {len(value)}건"), False
    if isinstance(value, dict):
        docs = [(k, v) for k, v in value.items() if isinstance(v, list) and v and all(isinstance(r, dict) for r in v)]
        if docs:
            name, rows = docs[0]
            return f"정상 — {name}: {profile(rows)}", False
        # 빈 목록·빈 객체는 판정 하나(`empties` — 대상 키 홉과 같다, R3-5b ②). 측정 #12: `record {}`를 정상이라 했다.
        arrays, objects = empties(value)
        if arrays or objects:
            return empty_text(arrays, objects), True
        if not value:
            return "빈 객체", True
    return "정상", False


class _Walked(NamedTuple):
    """걸은 클래스 하나의 기록 — 멈춘 자리가 이 클래스면 사유와 다음 칸을 여기서 만든다(R3-4 ②)."""
    writer: str
    tag: str
    scope: str
    inputs: int                         # 실제로 읽은 입력 수 — 자기 출력과 읽기 실패는 안 센다(R3-5b ②)
    res_id: str
    at: tuple[str, int] | None          # 읽은 입력이 있으면 읽는 메서드의 자리, 없으면 클래스 머리 줄
    listed: int = 0                     # 인덱스가 적은 읽기 자원 수
    missed: tuple[str, ...] = ()        # 못 본 입력 — `읽기 실패 <키>`, `<템플릿> scan N개 중 M개`


class _Branch(NamedTuple):
    """걸을 가지 하나 — `code.resources`에 더 줄 인자(한 레포뿐이면 없음, 한 서비스 레포면 `service`, 공유 레포면 `repo`), 표·기록의 꼬리표,
    판정의 component 후보 서비스들(공유 레포면 그 서비스 전부)."""
    params: dict
    tag: str
    candidates: tuple[str, ...]


async def run_walk(state: CaseState, *, runner: TaskRunnerPort, classes: frozenset[str],
                   class_services: dict[str, tuple[str, ...]] | None = None,
                   service_repos: dict[str, str] | None = None,
                   declared_by: dict[str, tuple[str, ...]] | None = None,
                   topic_producers: dict[str, tuple[str, ...]] | None = None,
                   subscriptions: dict[str, tuple[str, ...]] | None = None,
                   lookup: Callable[..., Awaitable[FilterScan]] | None = None,
                   peer: Callable[[str, str], Awaitable[tuple[str, str, Any] | None]] | None = None,
                   pipeline_here: Callable[[str], Awaitable[str]] | None = None,
                   routed: Callable[[str], Awaitable[str]] | None = None,
                   message_keys: Callable[..., Awaitable[MessageKeys]] | None = None,
                   count_types: bool = False,
                   value_status: tuple[str, frozenset[str]] | None = None,
                   pair_sample: int = 0,
                   clock: Callable[[], datetime] | None = None) -> dict:
    """걷기 노드의 본문 — State 패치(`plan_tasks`·`evidence`·`walk`). 입구가 키와 쓴 쪽을 못 골랐으면 빈 패치. `lookup`은 어댑터의 단일값 조회
    (`DeployedCodePort.filter_lines` — `lookup(클래스, fields=, service=|repo=)`); 없으면(인덱스 없음) 단일값은 표시만. `peer(키, 템플릿)`은 같은 GBM 다른
    사이트의 같은 키 값 `(사이트, 읽은 키, 값)`(R3-5t ②); 없으면(사이트 하나·대본) 인덱스가 모르는 쓴 쪽은 전처럼 비운다. `pipeline_here(클래스)`는 그 값이 댄
    클래스가 이 사이트에서 도는지 — 돌면 빈 문자열, 아니면 까닭(R3-5v ②); 없으면(대본) 확인 없이 채운다. `routed(클래스)`는 그 클래스가 라우터 유형표를 거쳐
    받는지 — 그러면 구독 토픽 행은 정상이 아니라 모름(R3-5w ②); 없으면 전처럼. `message_keys(토픽, 구독 서비스들, 쓴 쪽, at=, service=|repo=)`는
    받는 쪽이 키 이름을 메시지 필드에서 받아 쓰는지(R3-5z ⑬); 없으면(대본) 쓰기 경로는 config 선언으로만 잇는다. `count_types`면 그 모름 행에서 그 클래스의 유형만 센다(R3-5y ④ —
    `kafka.count_type {topic, class}`, 셀 값·상한은 실행기가 config에서) — 걷기가 끝난 뒤 멈출 자리의 행만, 읽기 수·시간 상한 밖에서(R3-5z ③). 꺼져 있으면(대본·유형 칸
    선언 없음) 세지 않는다. `value_status`는 키 값의 상태 자리와 성공 값들(R3-5z ⑤) — 비었는데 성공이면 그 쓴 쪽으로 올라가지 않고 거기서
    멈춘다."""
    target = state.target
    if target is None or not target.key or not target.writer:
        return {}
    services = class_services or {}
    repos = service_repos or {}
    owners = declared_by or {}
    producers = topic_producers or {}
    notes: list[str] = []

    def remember(note: str) -> None:
        if note not in notes:
            notes.append(note)

    async def mixed_of(cls: str) -> str:
        """구독 클래스가 라우터 유형표를 거쳐 받으면 그 사실(R3-5w ②). 확인이 던지면 모르는 것 — 정상이라 쓰지 않게 그 사실을 돌려준다."""
        if routed is None:
            return ""
        try:
            return await routed(cls)
        except Exception as exc:                                                            # noqa: BLE001
            return f"라우터 유형표를 확인하지 못했다({type(exc).__name__})"

    tasks: list[PlanTask] = []
    evidence: list[EvidenceRef] = []
    started = clock() if clock is not None else None
    counter = 0
    aside = 0.0                                                    # 메시지 읽기에 쓴 초 — 시간 상한 밖(R3-5e ⑥)
    message_failed = ""                                            # 이 걷기에서 처음 실패한 메시지 읽기의 사유 — 있으면 다음 메시지는 안 읽는다(R3-5g ③)
    from src.application.briefing import next_task_number          # 지연 import — briefing이 이 모듈을 import한다

    start = next_task_number(state)

    def elapsed() -> float:
        return (clock() - started).total_seconds() if started is not None else 0.0

    def over(writer: str, label: str) -> str:
        """읽기 수·시간 상한에 걸렸으면 그 문장(깊이는 호출부가 본다). 상한은 코드가 쥔다(규율 6)."""
        if counter >= MAX_READS:
            return f"읽기 {MAX_READS} 상한 — {writer}의 {label}부터는 리드가"
        if elapsed() - aside > MAX_SECONDS:
            return f"{MAX_SECONDS:.0f}초 상한 — {writer}의 {label}부터는 리드가"
        return ""

    async def run(goal: str, action: str, params: dict):
        nonlocal counter
        counter += 1
        # 리드와 같은 한 단계 번호(입구 뒤 다음 빈 번호부터) + `walked` — 두 단계 `t-1-N`은 리드가 `t-1`을 다시 내게 했다(측정 #10 P1 5).
        task = _task(f"t-{start + counter - 1}", goal, action, params).model_copy(update={"walked": True})
        outcome = await runner.run(task, case=state.case)
        done = _finish(task, outcome)
        tasks.append(done)
        evidence.extend(outcome.evidence)
        return done, outcome

    count_spent, count_runs = 0.0, 0                               # 유형 세기에 쓴 초·횟수 — 읽기 수·시간 상한 밖(R3-5z ③); 머리줄에 따로 적는다
    counted_at: dict[str, str] = {}                                # 센 토픽 홉의 증거 → 멈춤 토막 — 셌으니 그 토픽의 tail 칸은 없다
    uncounted: set[str] = set()                                    # 멈출 자리의 섞인 행인데 세기 수 상한으로 안 센 홉의 증거 — tail 칸 대신 세기 칸
    mixed_rows: list[dict] = []                                    # 섞인 토픽 행 — 걷기가 끝난 뒤 멈출 자리의 것만 센다(R3-5z ③)
    emptied: dict[str, tuple[str, dict] | None] = {}               # 쓴 쪽이 성공으로 비워 쓴 키 홉의 증거 → (쓴 쪽, 그 클래스의 자원 인자)(R3-5z ⑤)

    def succeeded(value) -> str:
        """값의 상태 자리가 성공 값이면 `<자리>=<값>`, 아니면 빈 문자열."""
        if value_status is None or not isinstance(value, dict):
            return ""
        field, ok_values = value_status
        found, got = select(value, field)
        return f"{field}={got!r}" if found and not isinstance(got, (dict, list)) and str(got) in ok_values else ""

    async def count_mixed(cls: str, topic: str, number: int):
        """섞인 토픽에서 그 클래스의 유형만 센다(R3-5y ④ — 측정 #32 회신의 답 2: 걷기 동결의 예외, 사람 승인). → (문장, 나쁜가, 멈춤 토막, 증거). 걷기가 끝난 뒤에
        부른다(R3-5z ③ — 측정 #33: 걷기 중에 세면 읽기 하나를 써 한 사이트 걷기가 한 홉 짧아졌고, 표본 상한이 들면 30초 안에서 돌 수 없다). 읽기 수에 안 세는
        태스크다 — 번호만 걷기 읽기 뒤로 잇는다."""
        nonlocal count_spent, count_runs
        before = elapsed()
        task = _task(f"t-{start + counter + number}", f"걷기 — {cls}가 받는 유형만 {topic}에서 센다", "kafka.count_type",
                     {"topic": topic, "class": cls}).model_copy(update={"walked": True})
        got = await runner.run(task, case=state.case)
        tasks.append(_finish(task, got))
        evidence.extend(got.evidence)
        count_spent += elapsed() - before
        count_runs += 1
        cev = got.evidence[0].id if got.evidence else ""
        data = runner.raw(cev) if got.status == "ok" and cev else None
        status, bad, piece = type_count_status(data, (got.error or "증거 없음").splitlines()[0])
        return status, bad, piece, cev

    def homes(name: str) -> list[tuple[str, tuple[str, ...]]]:
        """이 클래스가 있는 레포들과 레포마다 그 레포를 쓰는 서비스들(레포 이름순). 레포 지도가 없으면 서비스가 곧 레포다(전과 같다)."""
        by_repo: dict[str, list[str]] = {}
        for s in services.get(name, ()):
            by_repo.setdefault(repos.get(s, s), []).append(s)
        return [(repo, tuple(sorted(by_repo[repo]))) for repo in sorted(by_repo)]

    def shown_as(repo: str, svcs: tuple[str, ...]) -> str:
        # 한 레포를 여러 서비스가 `path` 없이 공유하면 어느 것인지 코드로는 못 가른다(사내 처리기 레포: 다섯이 같은 config를 읽는다) — 표에 그렇게
        # 적고 판정의 component 후보는 그 전부다(사람 결정 10-14).
        return svcs[0] if len(svcs) == 1 else f"{repo}(서비스 {len(svcs)}개 공유)"

    def params_for(repo: str, svcs: tuple[str, ...]) -> dict:
        # 이 함수 안의 이름은 아래 분기의 지역 변수와 겹치면 안 된다 — 측정 #11 P0 1: 단일값 분기의 문자열 `where = …`가 이 중첩 함수를 덮어 그 뒤
        # `branches()`가 문자열을 불렀고(TypeError), 걷기가 통째로 사라졌다.
        return {"service": svcs[0]} if len(svcs) == 1 else {"repo": repo}

    def who(name: str) -> str:
        return ", ".join(shown_as(r, s) for r, s in homes(name))

    def published(topic: str) -> tuple[str, tuple[str, ...]]:
        """토픽의 발행 쪽 — 클래스가 아니라 config 발행 선언(같은 이름 클래스가 두 레포, R3-5d ④), 없으면 우리 밖 → (표에 적을 글자, 후보 서비스들). 메시지 홉·
        걸은 클래스의 구독 토픽 홉·없는 키의 쓰는 클래스의 구독 토픽 홉의 쓴 쪽 칸이 전부 이것이다(R3-5t ① — 측정 #29 3부: `<ACS 토픽>`에 발행하는 레포가 없는데 그
        행이 구독 클래스를 적어 그 사실이 안 보였고, AGV 6회 중 4회가 external로 못 갔다)."""
        svcs = tuple(producers.get(topic, ()))
        return (f"발행 선언: {', '.join(svcs)}" if svcs else "발행 선언 없음(우리 밖)"), svcs

    async def keys_of(topic: str, readers: list[str], writer: str, at: list[str], params: dict) -> MessageKeys | None:
        """받는 쪽이 키 이름을 메시지 필드에서 받아 쓰는지(R3-5z ⑬) — 조회가 없으면(대본) None, 던지면 그 사실을 `problem`으로."""
        if message_keys is None:
            return None
        try:
            return await message_keys(topic, readers, writer, at=tuple(at), service=params.get("service", ""), repo=params.get("repo", ""))
        except Exception as exc:                                                            # noqa: BLE001
            return MessageKeys(problem=f"{type(exc).__name__}: {exc}")

    async def write_path(rtext: str, template: str, key: str, writer: str, params: dict) -> str:
        """없는 키를 쓰는 클래스의 쓰기 경로(R3-5z ⑥ — 측정 #33 2 패턴 A: 판정이 "쓰는 서비스가 토픽에만 쓰고 키에 안 쓴다 → logic_bug"였는데, 명령을 토픽으로 내고 다른
        서비스가 키에 썼다) — 그 클래스 코드의 쓰기 줄 토픽 → 그 토픽을 config로 구독하고 그 키를 선언한 서비스 → 키. 이어진 길이 있으면 그것만, 없으면 이어진 데까지.
        쓰기 줄에 토픽이 없으면 빈 문자열. 사실만이다 — 그 토픽을 읽지도, 그 서비스로 걷지도 않는다. 구독 서비스가 이 키를 선언하지 않으면 그 서비스 코드가 키 이름을
        메시지 필드에서 받아 쓰는지와 쓴 쪽 명령이 그 필드를 채우는지로 잇는다(R3-5z ⑬ — 측정 #34 재생 걷기: A 꼬리 24번이 전부 "구독 n곳 중 선언 없음"이었다). 끊긴
        문장은 구독 서비스 이름을 적는다 — 이름이 없으면 "받는 쪽 없음"처럼 읽혔다."""
        declared = set(owners.get(template, ()))
        at_key = [at for name, _, at in outputs_in(rtext) if name == template]
        if not at_key:
            # 인덱스가 그 키를 읽기로만 적으면(㉑b — 측정 #36 걷기: 루프 리터럴 config 키) 쓰기 구간이 비어 토픽 줄을 못 물었다 — 글 전체에서 같은 이름의 자리로.
            at_key = [at for name, _, at in _OUTPUT.findall(rtext or "") if name == template]
        joined, cut = [], []
        for topic, _, at in (o for o in outputs_in(rtext) if o[1] == "topic"):
            if ".topic." in topic:
                # 사이트 값으로 못 바꾼 발행 경로(R3-5z ⑫ — 측정 #34 사전 점검: 빼면 쓰기가 있었다는 사실까지 사라진다). 이름을 모르니 구독 쪽은 못 잇는다.
                cut.append(f"→ 토픽 경로 {topic}(코드의 쓰기 줄 {at}) → 값을 모름(사이트 선언에서 못 바꿨다)")
                continue
            readers = sorted(s for s, ts in subscribed.items() if topic in ts)
            loaders = [s for s in readers if s in declared]
            step = f"→ {topic}(코드의 쓰기 줄 {at})"
            if loaders:
                joined.append(f"{step} → {', '.join(loaders)}(config 구독 선언 · 이 키를 선언) → {key}")
                continue
            if not readers:
                cut.append(f"{step} → 구독 선언 없음")
                continue
            got = await keys_of(topic, readers, writer, at_key, params)
            if got is not None and got.topic_lines is not None and at not in got.topic_lines:
                # 그 키를 싣는 명령의 토픽 줄이 아니다(R3-5z ㉑ — 측정 #35 후속 2: 다시 대입되기 전의 알람 토픽 쓰기 줄이 그 키와 짝지어졌다) — 이 토픽은 이 키의 길이 아니다.
                continue
            for h in (got.hits if got is not None else ()):
                where = f"메시지 필드 {h.field}에서 키 이름을 받아 쓴다 {h.path}:L{h.line}" + (" · 그 토픽을 읽는 클래스 밖" if h.broad else "")
                if h.filled_path:
                    what = f"** 펼침 — {h.filled_via}() 반환 딕셔너리의 \"{h.field}\" 키" if h.filled_via else f"{h.field}= 인자"
                    filled = f"쓴 쪽 명령의 {what}{'에 이 키' if h.carries else ''} {h.filled_path}:L{h.filled_line}"
                    joined.append(f"{step} → {h.service}(config 구독 선언 · {where} · {filled}) → {key}")
                else:
                    cut.append(f"{step} → {h.service}(config 구독 선언 · {where}) — "
                               + (f"쓴 쪽 명령은 못 봤다({got.writer_problem})" if got.writer_problem
                                  else f"쓴 쪽 명령이 ** 펼침이라 못 따라감 {h.unfollowed}" if h.unfollowed else f"쓴 쪽 코드에 {h.field}= 인자 못 찾음"))
            if got is None or not got.hits:
                why = "" if got is None else f" · 메시지 필드 확인 못 함 — {got.problem}" if got.problem else " · 메시지 필드에서 키 이름을 받아 쓰는 줄 못 찾음"
                cut.append(f"{step} → 구독 {', '.join(readers)}(이 키를 선언 안 함{why})")
        paths = joined or cut
        return " / ".join(paths[:3]) + (f" 외 {len(paths) - 3}" if len(paths) > 3 else "")

    def split(writer: str, template: str, *, walking: bool) -> tuple[list[tuple[str, tuple[str, ...]]], str, tuple[str, ...]]:
        """레포 가르기 → (고른 레포들 `(레포, 서비스들)`, 표에 적을 이름, 판정의 component 후보 서비스들). 레포 둘이면 **그 키를 선언한 서비스가
        있는 레포**로 가른다(측정 #9 P1 4: `파일:qualname`도 같아 그걸로는 못 가른다 → 측정 #10 P0 2: 서비스가 아니라 **레포** 단위 — 공유 레포의
        서비스들은 같은 config를 읽어 선언으로 서로를 못 가른다; 사람 결정: 후보끼리 가를 때만, 표에 근거). 둘 다 선언이거나 선언이 없으면 둘 다 —
        후보도 전부. **모든 홉**에 쓴다(R3-5d ①-a, 측정 #13 고침 1: 나쁜 홉에서만 갈라 정상 홉의 쓴 쪽은 두 레포의 서비스 전부가 후보로 실렸고,
        판정 번역이 그 목록을 가른 결과로 믿어 첫 것을 골랐다). 주 줄은 한 번만."""
        found = homes(writer)
        if len(found) <= 1:
            return found, who(writer), (found[0][1] if found else ())
        declared = set(owners.get(template, ()))
        picked = [(r, s) for r, s in found if declared & set(s)]
        shown = ", ".join(shown_as(r, s) for r, s in found)
        if len(picked) == 1:
            repo, svcs = picked[0]
            note = f"{writer}는 레포 {len(found)}곳({shown})에 있다 — {template}을 선언한 {shown_as(repo, svcs)}로 골랐다"
            result = picked, shown_as(repo, svcs), svcs
        else:
            note = (f"{writer}는 레포 {len(found)}곳({shown})에 있다 — {template}을 선언한 쪽으로 못 가른다"
                    f"({'둘 다 선언' if picked else '선언 없음'}): {'둘 다 걷는다' if walking else '둘 다 후보'}")
            result = found, shown, tuple(x for _, s in found for x in s)
        remember(note)
        return result

    def branches(writer: str, template: str) -> tuple[list[_Branch], str, tuple[str, ...]]:
        """→ (걸을 가지들, 표에 적을 이름, 후보 서비스들). 한 레포뿐이면 인자 없이(리드의 중복이 같은 질의여야 잡힌다). 가른 레포를 `code.resources`에
        넘겨야 같은 이름 둘 중 하나가 열린다."""
        found, shown, cands = split(writer, template, walking=True)
        if len(homes(writer)) <= 1:
            return [_Branch({}, "", cands)], shown, cands
        return [_Branch(params_for(r, s), shown_as(r, s), s) for r, s in found], shown, cands

    async def peer_writer(template: str, key: str) -> tuple[str, str, str, str, str, str] | str:
        """다른 사이트의 같은 키 값이 대는 인덱스 클래스 → (클래스, 값의 자리, 사이트, 읽은 키, 값의 source.topic(그 사이트 이름), 그것의 이 사이트 이름)(R3-5t ②,
        R3-5u ①). 못 채우면 **까닭 문자열**(R3-5u ① (4) — 측정 #30 재측정: 읽기 상한으로 안 물은 키의 주가 "어디에도 없음"과 같았다) — peer가 없으면 빈 문자열.
        읽기 수·시간 상한 안에서만(그 읽기는 runner 밖이라 수에 안 세고 증거도 아니다 — 표의 사실로만 간다). 던지지 않는다 — 다른 사이트 읽기 실패는 쓴 쪽을 못
        채운 것일 뿐이다."""
        if peer is None:
            return ""
        if over(template, "다른 사이트 값"):
            return "다른 사이트 값은 안 물었다(읽기·시간 상한)"
        try:
            hit = await peer(key, template)
        except Exception:                                                                   # noqa: BLE001
            return "다른 사이트 읽기 실패"
        if hit is None:
            return "다른 사이트에도 없다"
        fct, read_key, raw, topics_map = hit
        value = _unwrap(raw)
        w, at, _ = writer_of(value, classes)
        if not w:
            return f"{fct}의 같은 키 {read_key} 값이 대는 이름은 인덱스 클래스가 아니다"
        if pipeline_here is not None:
            # 그 클래스가 이 사이트에서 도는가(R3-5v ② — 검토 회신 11-03 3: 두 사이트에만 켜진 클래스가 이 사이트 키의 쓴 쪽으로 채워져 토픽까지 이어졌다).
            # 확인이 던지면 모르는 것이다 — 채우지 않는다.
            try:
                off = await pipeline_here(w)
            except Exception as exc:                                                        # noqa: BLE001
                off = f"이 사이트에서 도는지 확인하지 못했다({type(exc).__name__})"
            if off:
                return f"{fct}의 같은 키 {read_key} 값이 대는 {w} — {off}"
        src_topic = pointer_of(value).get("topic", "")
        return w, at, fct, read_key, src_topic, (topics_map or {}).get(src_topic, "")

    async def keyed_writer(template: str, key: str):
        """없는 키의 쓴 쪽 — 값에는 없으니 인덱스의 쓰기 자원(`code.uses`)에서, 그 키를 선언한 서비스의 클래스를 먼저(R3-5p ①-c, 평가자 분석 10-28). 인덱스에
        쓰는 클래스가 없으면 같은 GBM 다른 사이트의 같은 키 값이 대는 클래스로(`peer_writer`, R3-5t ② — 측정 #29 3부: `인덱스에 쓰는 함수가 없다` 주를 리드가
        "쓰는 코드 누락"으로 읽어 logic_bug; 근본은 P1-7). 한 클래스로 좁혀지면 `(클래스, 표시, 후보 서비스들, 질의 인자, 증거, 근거 토막, 값의 source.topic
        (사이트, 그 사이트 이름, 이 사이트 이름) 또는 None)`, 아니면 None(전처럼 `키가 없다`)."""
        _, got = await run(f"걷기 — 없는 키 {template}을 쓰는 클래스(인덱스)", "code.uses", {"name": template})
        uev = got.evidence[0].id if got.evidence else ""
        text = runner.raw(uev) if got.status == "ok" and uev else None
        if not isinstance(text, str):
            # 조용히 넘기지 않는다(측정 #27: 쓴 쪽 0이 어디서 났는지 표에 안 보였다) — 사실 한 줄.
            remember(f"{template}: code.uses 실패 — {(got.error or '증거 없음').splitlines()[0][:120]}")
            return None
        found = writers_in(text, classes)
        if not found:
            lines = writes_in(text)
            why = "인덱스에 쓰는 함수가 없다(code.uses 쓰기 줄 0)" if not lines else f"쓰는 함수 {lines}줄이 인덱스 클래스의 것이 아니다"
            elsewhere = await peer_writer(template, key)
            if isinstance(elsewhere, str):
                # 못 채운 까닭을 같이(R3-5u ① (4)) — 안 물은 것(상한)과 어디에도 없는 것은 다른 사실이다.
                remember(f"{template}: {why} — {elsewhere + ' — ' if elsewhere else ''}쓴 쪽을 채우지 않는다")
                return None
            w, at, fct, read_key, src_topic, src_here = elsewhere
            found_homes, shown, cands = split(w, template, walking=False)
            params = params_for(*found_homes[0]) if len(homes(w)) > 1 and found_homes else {}
            remember(f"{template}: {why} — 쓴 쪽은 {fct}의 같은 키 {read_key} 값의 {at}에서 채웠다: {w}")
            # 출처는 쓴 쪽 칸에(리드가 그 칸을 베낀다) — 그 사이트의 값이 대는 것이지 이 사이트의 값도 인덱스도 아니다.
            return (w, f"{shown} · {fct} 값의 {at}", cands, params, uev, f"쓴 쪽은 {fct}의 같은 키 값({at})에서 — 인덱스 쓰기 줄 0({uev})",
                    (fct, src_topic, src_here))
        declared = set(owners.get(template, ()))
        picked = [(c, s) for c, s in found if s in declared] or found
        writers = list(dict.fromkeys(c for c, _ in picked))
        if len(writers) != 1:
            remember(f"{template}을 쓰는 클래스가 여럿({', '.join(writers)}) — 쓴 쪽을 채우지 않는다")
            return None
        found_homes, shown, cands = split(writers[0], template, walking=False)
        params = params_for(*found_homes[0]) if len(homes(writers[0])) > 1 and found_homes else {}
        return writers[0], shown, cands, params, uev, f"쓴 쪽은 인덱스의 쓰기 자원({uev})에서, {template}을 선언한 서비스의 것", None

    async def judged(rows: list, status: str, bad: bool, ev: str) -> tuple[str, bool, tuple[str, str] | None]:
        """단일값 필드(③) — 아래 홉에서 잡힌 `(필드, 값)`이 여기도 그대로면 나쁨(grep 없이 이어진다). 아니면 읽는 쪽 코드 줄이 정한다. 키 값과
        포인터 메시지(④)가 같은 판정을 받는다. → (상태, 나쁜가, 위로 이어 볼 단일값). 걷고 있는 클래스·가지·이어 온 단일값은 바깥 루프의 것."""
        nonlocal literal, compared
        carry = None
        same_all = dict(_same_valued(rows))
        same = {k: v for k, v in same_all.items() if isinstance(v, str)}
        if not bad and watch is not None and same.get(watch[0]) == watch[1]:
            status, bad, carry = f"나쁨 — 같은 단일값 {watch[0]}={watch[1]!r} (아래 홉과 같다)", True, watch
            carried[ev] = watch
        elif not bad and same and status.startswith("정상") and lookup is not None:
            # 어댑터 안의 조회(R3-4 ③ → R3-5 ③) — 가지의 인자(service·repo)를 그대로 넘겨 같은 이름 둘 중 그 레포의 파일을 본다. 단일값 전부를 한 번에
            # 대조한다(상한 없음). runner를 안 거치므로 읽기 상한·증거 밖이다. 문구는 사실만 — 행 수·그 값인 필드·그 값이 든 비교식의 자리(사람 결정 10-15).
            scan = await lookup(writer, fields=same, **branch.params)
            passed = ", ".join(f"{f}={v!r}" for f, v in same.items())
            drops = dropping(scan.hits)
            kept = [h for h in scan.hits if h.op != "!="]
            if drops:
                hit = drops[0]
                caught = dict.fromkeys((h.field, h.value) for h in drops)
                shown_fields = " ".join(f"{f}={v!r}" for f, v in caught)
                # 줄로 센다 — 한 줄에 짝이 둘(`r.get("state") != "-" and r.get("wg") != "-"`)이면 짝 수로 센 "외 1줄"은 없는 줄을 말한다(R3-5 ④).
                lines_hit = len(dict.fromkeys((h.path, h.line) for h in drops))
                more = f" 외 {lines_hit - 1}줄" if lines_hit > 1 else ""
                status, bad, carry = (f"나쁨 — {len(rows)}행 전부 {shown_fields} · 이 필드 값이 든 비교식 {hit.path}:L{hit.line} '{hit.text}'{more}", True,
                                      (hit.field, hit.value))
                if literal is None:
                    literal = (scope, hit.path, hit.line, ev)
                    # 그 입력을 그 비교식으로 **그대로** 견준다(R3-5z ⑦ — 측정 #33 2 패턴 B) — 행마다, 값을 바꾸지 않고.
                    compared = (hit, sum(1 for r in rows if r.get(hit.field) != hit.value), len(rows), sum(1 for r in rows if _blank(r.get(hit.field))), ev)
            elif scan.problem:
                # 조회가 안 됐으면 대조한 것이 없다(0/M) — 정상이라 하지 않는다(사람 결정 10-15: 일부만 봤으면 "일부만 검사").
                status = "미확인" + status[len("정상"):] + f" · 단일값 {passed} — 일부만 검사(0/{len(same)}): {scan.problem}"
                partial.add(came_from)
            elif scan.unlinked:
                # 못 이은 컴포넌트가 하나라도 있으면 N=M이라도 일부만이다 — 그 컴포넌트에 비교식이 있을 수 있다.
                status = ("미확인" + status[len("정상"):]
                          + f" · 단일값 {passed} — 일부만 검사({len(scan.checked)}/{len(same)}, 못 이음: {', '.join(scan.unlinked[:3])})")
                partial.add(came_from)
            else:
                scope_note = f"{len(scan.checked)}/{len(same)} 대조, {len(scan.files)}파일" + (f", 이은 컴포넌트 {', '.join(scan.linked)}" if scan.linked else "")
                status += f" · 단일값 {passed} — 거르는 줄 없음({scope_note})"
            if kept and not drops:
                # 같은 짝의 `==` 줄은 사실로만 — 리드가 그 줄을 보고 "코드가 거른다"로 읽지 않게 왜 안 세는지까지(측정 #22의 틀린 사실 모양).
                k = kept[0]
                more_kept = len(dict.fromkeys((h.path, h.line) for h in kept)) - 1
                status += f" · == 비교식 {k.path}:L{k.line} '{k.text}'" + (f" 외 {more_kept}줄" if more_kept else "") + " — 그 값을 남기는 쪽이라 안 센다"
            if len(same_all) > len(same):
                status += f" · 대조 안 함 {len(same_all) - len(same)}개(문자열 아님)"
        return status, bad, carry

    first = next((t for t in state.plan_tasks if t.id == "t-1" and t.result_evidence_ids), None)
    first_branches, first_shown, first_cands = branches(target.writer, target.declared)
    hops = [Hop(key=target.key, depth=0, writer=target.writer, service=first_shown, candidates=list(first_cands),
                status=empty_text(target.empty, target.empty_objects) or "정상", bad=bool(target.empty or target.empty_objects),
                evidence_id=first.result_evidence_ids[0] if first else "",
                basis=f"대상 키 — 값의 {target.writer_at}이 {target.writer}")]
    seen = {target.key, target.declared}
    # (쓴 클래스, 가지 — 인자·꼬리표·후보, 깊이, 여기로 오게 한 증거, 이어 볼 단일값 `(필드, 값)` — ③, 그 키 값의 메시지 포인터 — ④)
    frontier: list[tuple[str, _Branch, int, str, tuple[str, str] | None, dict]] = [(target.writer, b, 0, hops[0].evidence_id, None, dict(target.pointer))
                                                                                  for b in first_branches]
    declared_names: dict[str, str] = {}                                                     # 홉의 증거 → 그 키의 선언 이름(`code.uses`는 선언 이름으로 묻는다)
    failed_at: dict[str, tuple[str, str, dict]] = {}                                        # 자원을 못 읽은 가지 — 그 홉의 증거 → (쓴 쪽[꼬리표], 사유, 질의 인자)
    walked_at: dict[str, _Walked] = {}                                                      # 걸은 가지 — 그 홉의 증거 → 기록
    linked_at: dict[str, list[FilterHit]] = {}                                              # 걸은 가지 — 그 홉의 증거 → 이은 컴포넌트 클래스들의 자리(③)
    partial: set[str] = set()                                                               # 입력을 다 못 본 가지 — 그 홉의 증거(일부만 검사한 입력이 있다)
    pointerless: set[str] = set()                                                           # 입력을 못 본 가지 중 포인터도 없는 것 — 그 홉의 증거(④)
    pointed_at: dict[str, tuple[str, Any, Any]] = {}                                        # 메시지 홉의 증거 → (토픽, 보존 시작, 끝)
    joined_at: dict[str, tuple[Any, str, str, tuple[str, int] | None]] = {}                 # 병합으로 나빠진 홉의 증거 → (병합식, 문구, 멈춤 머리, 거르는 줄)(④-b·R3-5h ②)
    subscribed = dict(subscriptions or {})                                                  # 서비스 → config로 구독을 선언한 토픽들(R3-5p ①-b) — 수만 센다(R3-5r ②)
    # 없는 키의 홉 증거 → (쓰는 클래스, 표시, 질의 인자, [(토픽, 범위 토막, 증거)], 토픽 없을 때의 멈춤 꼬리, 그 클래스 code.resources 증거, 본문 자리, 후보 서비스들)(①-c·R3-5r ②)
    keyed_at: dict[str, tuple[str, str, dict, list[tuple[str, str, str]], str, str, tuple[str, int] | None, tuple[str, ...]]] = {}
    topics_at: dict[str, tuple[str, str, dict, str]] = {}                                   # 구독 토픽 홉의 증거 → (쓰는 클래스, 표시, 질의 인자, 없는 키 홉의 증거)
    paths_at: dict[str, str] = {}                                                           # 없는 키 홉의 증거 → 쓰는 클래스의 쓰기 경로(R3-5z ⑥)
    later: list[tuple] = []                                                                 # 쓰기 경로를 걷기 뒤에 볼 없는 키 홉 — (증거, 행, 자원 글, 선언 이름, 키, 쓰는 클래스, 인자)(R3-5z ⑰)
    subscribed_at: dict[str, tuple[str, str, tuple[str, int] | None, str]] = {}            # 걸은 클래스의 구독 토픽 홉의 증거 → (클래스 [서비스], 레포 범위, 본문 자리, 자원 증거)(R3-5s ⑥)
    literal: tuple[str, str, int, str] | None = None                                        # 첫 리터럴 줄 — (서비스, 경로, 줄, grep 증거)
    compared: tuple[FilterHit, int, int, int, str] | None = None                            # 그 줄의 입력을 그대로 견준 수 — (줄, 통과, 행, 빈 행, 그 입력 홉의 증거)(R3-5z ⑦)
    inputs_at: dict[str, list[tuple[str, str, list]]] = {}                                  # 걸은 가지 — 그 홉의 증거 → 그 클래스가 읽은 입력 (라벨, 증거, 행들)(R3-5z ⑦)
    watched_at: dict[str, tuple[str, str] | None] = {}                                      # 걸은 가지 — 그 홉의 증거 → 이어 온 나쁜 단일값(R3-5z ⑱)
    merges_at: dict[str, list] = {}                                                         # 걸은 가지 — 그 홉의 증거 → 그 클래스 범위의 병합식(R3-5z ⑱)
    paired_at: dict[str, list[Pairs]] = {}                                                  # 걸은 가지 — 그 홉의 증거 → 그 클래스의 병합 짝(R3-5z ㉝)
    pair_facts: list[str] = []                                                              # 병합 짝 사실 줄 — 걸은 차례(R3-5z ㉝)
    undecided: list[tuple[str, str, Pairs]] = []                                            # 입력을 못 정한 병합 키 — (홉, 클래스, 짝)(R3-5z ㊱)
    params_at: dict[str, dict] = {}                                                         # 걸은 가지 — 그 홉의 증거 → 그 클래스의 조회 인자(service·repo)(R3-5z ⑧)
    carried: dict[str, tuple[str, str]] = {}                                                # 아래 홉의 단일값이 그대로 이어진 홉의 증거 → 그 (필드, 값)(R3-5z ⑦)
    # 읽은 키 → (읽기 결과 "ok"·"fail", 값이 댄 쓴 쪽) — 이미 읽은 키를 다른 클래스가 또 나열하면 그 결과를 따르고, 값이 그 클래스를 대면 자기
    # 출력이라 입력으로 안 센다(R3-5b ②). 대상 키는 입구가 읽었다.
    readings: dict[str, tuple[str, str]] = {target.key: ("ok", target.writer), target.declared: ("ok", target.writer)}
    stopped, nxt, nxt_ev, last = "", None, "", target.writer
    while frontier and not stopped:
        writer, branch, depth, came_from, watch, pointer = frontier.pop(0)
        last = writer
        here = {"name": writer, **branch.params}
        tag = f"[{branch.tag}]" if branch.tag else ""
        # 단일값 검사의 grep 범위 — 가지의 레포(그 레포의 서비스 하나면 된다 — 어댑터가 서비스를 레포로 푼다). 모르면 전체.
        scope = branch.candidates[0] if branch.candidates else ""
        if depth >= MAX_DEPTH:
            stopped, nxt, nxt_ev = f"깊이 {MAX_DEPTH} 상한 — {writer}부터는 리드가", ("code.resources", here), came_from
            break
        if (why := over(writer, "자원")):
            stopped, nxt, nxt_ev = why, ("code.resources", here), came_from
            break
        _, res = await run(f"걷기 — {writer}{tag}가 읽고 쓰는 자원", "code.resources", here)
        if res.status != "ok" or not res.evidence:
            # 이 가지만 접는다(측정 #10 P0 2: 공용 키 하나의 실패가 걷기 전체를 끊었다) — 여기로 오게 한 행에 적고 다른 가지는 계속 걷는다.
            why = res.error or "증거 없음"
            at = next((i for i, h in enumerate(hops) if h.evidence_id == came_from and h.writer == writer), len(hops) - 1)
            hops[at] = hops[at].model_copy(update={"status": f"{hops[at].status} · {writer}{tag}의 자원 못 읽음 — {why}"})
            failed_at[came_from] = (f"{writer}{tag}", why, here)
            continue
        res_id = res.evidence[0].id
        text = runner.raw(res_id)
        text = text if isinstance(text, str) else ""
        found_inputs = inputs_in(text)
        walked_at[came_from] = _Walked(writer, tag, scope, 0, res_id, class_at(text), len(found_inputs))
        params_at[came_from] = dict(branch.params)
        watched_at[came_from] = watch
        real, missed = 0, []                                                                # 실제로 읽은 입력 수, 못 본 입력(R3-5b ②)
        # 이 클래스가 읽은 입력 — (라벨, 증거, 행들, 쓴 쪽, 원본, 선언 이름, 출처 표지). 출처 표지는 병합식 조회의 출처와 맞춰 병합의 두 쪽 입력을 고른다(R3-5z ㊱).
        read_inputs: list[tuple[str, str, list, str, Any, str, str]] = []
        merges: list = []
        if lookup is not None:
            # 컴포넌트 링크는 입력의 단일값과 무관하게 클래스 파일에서 뽑는다(사람 결정 10-15: 자원 0인 클래스도 `get("X")` 리터럴이 있다) — 멈춘 자리의 뒤 칸.
            # 이어 온 단일값이 있으면 그 필드로 묻는다 — 어댑터가 그 필드 이름이 리터럴로 든 컴포넌트를 앞에 둔다(10-15 (c)). 필드 없이 물으면 코드
            # 차례 그대로라 뒤 칸 셋에서 잘릴 수 있다(측정판 R3-5 ④).
            scan0 = await lookup(writer, fields=dict([watch]) if watch else {}, **branch.params)
            linked_at[came_from], merges = list(scan0.linked_at), list(scan0.merges)
        merges_at[came_from] = merges
        for name, kind in found_inputs:
            if kind == "topic":
                # 구독 토픽 입력은 **보존 범위**로 읽고 쓴 쪽 칸은 **발행 선언**(config)이다(R3-5s ⑥ — 측정 #29 재측정 2부: ③으로 인덱스에 [topic]이 돌아오자 걸은
                # 클래스의 구독 토픽이 `kafka.tail` 입력 홉이 되어 `<ATR 토픽> | — | 빈 배열 (messages)` → `쓴 쪽을 모른다`로 멈췄다 — 토픽의 값에 쓴 클래스 이름이
                # 있을 리 없다). 비었으면 그 홉이 나쁨이고 멈춤은 `구독 토픽이 비었다`(없는 키의 쓰는 클래스의 토픽 홉과 같다). 발행 쪽으로 걷지는 않는다(포인터
                # 메시지 홉과 같다 — 선언이 없으면 우리 밖). 값으로 안 풀린 config 경로(R3-5s ③)는 토픽이 아니다 — 주 한 줄, 못 본 입력.
                if ".topic." in name:
                    remember(f"{writer}: 토픽 경로 {name}의 값을 모른다(사이트 선언에서 못 바꿨다) — 읽지 않는다")
                    missed.append(f"토픽 경로 {name} 값 모름")
                    continue
                if name in seen:
                    result, _ = readings.get(name, ("", ""))
                    if result == "ok":
                        real += 1
                    elif result == "fail":
                        missed.append(f"읽기 실패 {name}")
                    elif result == "mixed":
                        missed.append(f"{name} 유형별 메시지 수 모름")
                    continue
                if (why := over(writer, name)):
                    stopped, nxt, nxt_ev = why, ("code.resources", here), came_from
                    break
                seen.add(name)
                _, tgot = await run(f"걷기 — {writer}{tag}가 구독하는 토픽 {name}의 보존 범위", "kafka.offsets", {"topic": name})
                tev = tgot.evidence[0].id if tgot.evidence else ""
                tdata = runner.raw(tev) if tgot.status == "ok" and tev else None
                tstatus, tbad, _ = _topic_status(tdata, tgot.error or "증거 없음", await mixed_of(writer))
                shown, svcs = published(name)
                # 섞인 토픽(R3-5w ②)은 읽었어도 그 클래스의 입력을 본 것이 아니다 — `입력이 다 정상`이라 쓰지 않는다. 세는 것은 걷기가 끝난 뒤 멈출 자리일
                # 때만이다(R3-5z ③) — 그때 행 상태가 센 문장이 된다.
                unsure = isinstance(tdata, dict) and tstatus.startswith("모름 — ")
                readings[name] = ("mixed" if unsure else "ok" if isinstance(tdata, dict) else "fail", "")
                if unsure:
                    missed.append(f"{name} 유형별 메시지 수 모름")
                elif isinstance(tdata, dict):
                    real += 1
                else:
                    missed.append(f"읽기 실패 {name}")
                # 구독 클래스는 상태 칸 꼬리에(R3-5t ①) — 쓴 쪽 칸은 발행 선언 하나로(없는 키 경로의 토픽 행과 같은 모양). 서비스는 여기로 오게 한 홉의 표시
                # (`W [서비스]`), 가지 꼬리표는 레포가 둘일 때만 있다.
                svc = branch.tag or next((h.service for h in hops if h.evidence_id == came_from and h.writer == writer), "")
                who_ = f"{writer} [{svc}]" if svc else writer
                hops.append(Hop(key=name, kind="topic", depth=depth + 1, service=shown, candidates=list(svcs), status=f"{tstatus} · 구독 {who_}", bad=tbad, evidence_id=tev,
                                basis=f"{writer}{tag}가 구독하는 토픽 ({res_id}) — 보존 범위, 발행 쪽은 config 선언", parent=came_from))
                if tev:
                    subscribed_at[tev] = (who_, scope, class_at(text), res_id)
                if unsure and count_types:
                    mixed_rows.append({"at": len(hops) - 1, "cls": writer, "topic": name, "who": who_, "walked": came_from,
                                       "basis": f"{writer}{tag}가 구독하는 토픽 ({res_id}) — 그 클래스의 유형만 셌다, 발행 쪽은 config 선언"})
                continue
            if kind == "rediskey":
                filled = fill_key(name, declared=target.declared, key=target.key)
                if filled is not None:
                    reads = [("redis.get", {"key": filled}, filled)]
                else:
                    if (why := over(writer, name)):
                        stopped, nxt, nxt_ev = why, ("code.resources", here), came_from
                        break
                    _, scanned = await run(f"걷기 — {writer}의 입력 {name}의 실재 키", "redis.scan", {"pattern": f"{key_head(name)}*"})
                    names = runner.raw(scanned.evidence[0].id) if scanned.status == "ok" and scanned.evidence else None
                    scanned_keys = [k for k in names if isinstance(k, str)] if isinstance(names, list) else []
                    reads = [("redis.get", {"key": k}, k) for k in scanned_keys[:SCAN_READS]]
                    # scan이 실패했거나 실재 키를 다 못 읽었거나 0개면 그 입력은 다 본 것이 아니다(사람 결정 10-16: `<템플릿> scan N개 중 M개`).
                    if not isinstance(names, list):
                        missed.append(f"읽기 실패 {name}(scan)")
                    elif len(reads) < len(scanned_keys) or not scanned_keys:
                        missed.append(f"{name} scan {len(scanned_keys)}개 중 {len(reads)}개")
            else:
                reads = [("mongo.find", {"collection": name, "filter": {}, "limit": 5}, name)]
            for action, params, label in reads:
                if label in seen:
                    # 이미 읽은 키 — 값이 이 클래스를 대면 자기 출력이라 입력으로 안 센다(사람 결정 10-16: 자원이 자기 출력뿐이면 "입력을 모른다"). 다른
                    # 쪽이 읽어 둔 입력이면 그 결과를 따른다.
                    result, named = readings.get(label, ("", ""))
                    if named != writer:
                        if result == "ok":
                            real += 1
                        elif result == "fail":
                            missed.append(f"읽기 실패 {label}")
                    continue
                if (why := over(writer, label)):
                    stopped, nxt, nxt_ev = why, ("code.resources", here), came_from
                    break
                seen.add(label)
                _, got = await run(f"걷기 — {writer}의 입력 {label}", action, params)
                ev = got.evidence[0].id if got.evidence else ""
                raw = runner.raw(ev) if got.status == "ok" and ev else None
                if got.status != "ok":
                    status, bad = f"읽기 실패 — {got.error or '증거 없음'}", False        # 모르는 것이지 비어 있는 것이 아니다
                else:
                    status, bad = status_of(raw)
                w, at, _ = writer_of(_unwrap(raw), classes) if raw is not None else ("", "", "")
                if w and w == writer:
                    # 값이 이 클래스를 댄다 — 이 클래스의 **출력**이지 입력이 아니다(측정 #9 P0 3). 표에는 남긴다(리드가 또 읽지 않게).
                    status, bad = f"출력 ({writer} 자신의 것 — 값의 {at})", False
                # 읽기 실패는 모르는 것이지 나쁜 것이 아니다 — 행은 나쁨이 아니고, 멈춤은 "다 못 봤다"다. 키 없음(None)은 읽은 것이다 — 사실 `없음`(나쁨).
                readings[label] = ("ok" if got.status == "ok" else "fail", w)
                if got.status != "ok":
                    missed.append(f"읽기 실패 {label}")
                elif w != writer:
                    real += 1
                status, bad, carry = await judged(rows_of(raw) if raw is not None else [], status, bad, ev)
                # 쓴 쪽이 성공으로 비워 썼다(R3-5z ⑤ — 측정 #33 3: 걷기가 그 쓴 쪽을 쫓다 읽기 상한으로 끝났다). 값이 비었고(나쁨) 상태 자리가 성공 값이면 그 사실을 행에
                # 적고 그 쓴 쪽으로 올라가지 않는다 — "0이 맞나"는 업무 뜻의 문제라 코드가 더 걸어도 못 가르고 예산만 먹는다.
                if bad and raw is not None and w != writer and (mark := succeeded(_unwrap(raw))):
                    status = f"{status} — 쓴 쪽이 성공으로 비워 썼다({mark})"
                    emptied[ev] = None
                # 없는 키의 쓴 쪽은 값에 없다 — 인덱스의 쓰기 자원과 그 키를 선언한 서비스로 채운다(R3-5p ①-c). 그 클래스로 더 걷지는 않고(다른 입력은 리드의
                # `code.resources` 칸), 그 서비스가 구독하는 토픽의 보존 범위만 아래에서 홉으로 적는다.
                keyed = (await keyed_writer(name, label)) if (got.status == "ok" and raw is None and not w and kind == "rediskey") else None
                # 나쁜 입력의 쓴 쪽은 **그 입력 키의 선언 이름**으로 가른다 — 대상 키를 선언한 쪽이 상류 키까지 선언했으리란 법은 없다. 정상 홉의 쓴 쪽도
                # 같은 가르기로(걷지는 않는다) — 표의 쓴 쪽 칸과 판정의 후보가 같은 근거를 갖는다.
                if keyed is not None:
                    w, shown, cands, params_k, uses_ev, origin, source = keyed
                    next_branches = []
                elif bad and w:
                    next_branches, shown, cands = branches(w, name)
                    if ev in emptied:
                        emptied[ev] = (w, dict(next_branches[0].params) if next_branches else {})
                        next_branches = []                                          # 성공으로 비워 썼다 — 올라가지 않는다
                elif w:
                    next_branches, (_, shown, cands) = [], split(w, name, walking=False)
                else:
                    next_branches, shown, cands = [], "", ()
                declared_names[ev] = name
                basis = f"{writer}{tag}가 읽는 자원 ({res_id})"
                if keyed is not None:
                    basis += f" · {origin}"
                hops.append(Hop(key=label, kind=kind, depth=depth + 1, writer=w, service=shown, candidates=list(cands), status=status, bad=bad,
                                evidence_id=ev, basis=basis, parent=came_from))
                if got.status == "ok" and raw is not None and w != writer:
                    read_inputs.append((label, ev, rows_of(raw), w, raw, name, f"{kind}:{name}"))
                if keyed is not None:
                    # 구독 토픽은 **그 클래스 코드**에서(R3-5r ② — 평가자 회신 10-30 4(b): 공유 config의 서비스 선언은 법인마다 10~11개라 상한 3은 고르는 규칙이
                    # 된다): 그 클래스의 `code.resources` 읽기 `[topic]`마다 보존 범위 한 번(`kafka.offsets`, 본문 없음, 상한 없음) — 비었으면 그 홉이 나쁨이다.
                    # 서비스 선언(`subscribed`)은 수만 주 줄에 적는다. 그 클래스로 더 걷지는 않는다(다른 입력은 그 클래스 본문 칸).
                    ranges: list[tuple[str, str, str]] = []
                    row = len(hops) - 1                                                     # 방금 적은 없는 키 행 — 토픽 행은 아래에서 붙는다
                    declared_n = len({t for s in cands for t in subscribed.get(s, ())})
                    topics: list[str] = []
                    tail_note, rev, body_at = "구독 토픽 모름", "", None
                    # 채운 쓴 쪽(다른 사이트 값)의 코드에 구독 토픽이 없으면 그 값의 `metadata.source.topic`을 이 사이트 이름으로 바꿔 입력 토픽으로(R3-5u ① — 측정 #30
                    # 재측정: `<PGM 클래스>`가 `구독 토픽 없음`에서 멈춰 판정이 처리 서비스를 탓했다, 0/3). 값에 source가 없거나 이름으로 못 바꾸면 전처럼.
                    src_fct, src_topic, src_here = source if source is not None else ("", "", "")
                    topic_basis = ""
                    if (why := over(writer, f"{w}의 자원")):
                        stopped, nxt, nxt_ev = why, ("code.resources", here), came_from
                    else:
                        _, rgot = await run(f"걷기 — {w}가 읽는 토픽(인덱스)", "code.resources", {"name": w, **params_k})
                        rev = rgot.evidence[0].id if rgot.evidence else ""
                        rtext = runner.raw(rev) if rgot.status == "ok" and rev else None
                        if not isinstance(rtext, str):
                            remember(f"{w}: code.resources 실패 — {(rgot.error or '증거 없음').splitlines()[0][:120]} — 구독 토픽을 모른다")
                            tail_note, rev = "구독 토픽 모름(code.resources 실패)", ""
                        else:
                            body_at = class_at(rtext)
                            # 쓰기 경로는 걷기가 끝난 뒤 한 번에(R3-5z ⑰ — 측정 #34 3: 받는 쪽 코드 조회가 여기서 30초 상한을 먹어 c-1이 원천 유형 사실 전에 멈췄다).
                            later.append((ev, row, rtext, name, label, w, dict(params_k)))
                            listed = sorted({n for n, k in inputs_in(rtext) if k == "topic"})
                            # 값으로 안 풀린 config 경로(`…consumer.topic.<이름>`, R3-5s ③ — 사이트 행이 못 바꿨다: 선언이 없거나 서비스마다 값이 다르다)는 토픽이
                            # 아니다 — 주 한 줄, 읽지 않는다(그 이름으로 범위를 읽으면 "없는 토픽"이 된다).
                            topics = [n for n in listed if ".topic." not in n]
                            for path in (n for n in listed if ".topic." in n):
                                remember(f"{w}: 토픽 경로 {path}의 값을 모른다(사이트 선언에서 못 바꿨다) — 읽지 않는다")
                            if not topics:
                                unknown = len(listed) - len(topics)
                                if unknown:
                                    tail_note = f"구독 토픽 경로 {unknown}개의 값을 모름(사이트 선언에 없음)"
                                elif not src_here:
                                    remember(f"{w}: 클래스 코드에 구독 토픽이 없다(code.resources 읽기에 [topic] 0줄) — 서비스 선언 {declared_n}개는 그 클래스의 것인지 몰라 안 읽는다")
                                    tail_note = f"구독 토픽 없음(클래스 코드 · 서비스 선언 {declared_n}개)"
                    if not topics and not stopped and src_here:
                        topics = [src_here]
                        topic_basis = f"{w}가 읽는 토픽({src_fct} 값의 metadata.source.topic {src_topic}, 이 사이트 이름으로)"
                        remember(f"{w}: 클래스 코드에 구독 토픽이 없다 — {src_fct} 값의 source.topic {src_topic}을 이 사이트 이름 {src_here}으로 이었다")
                    elif not topics and not stopped and src_topic:
                        remember(f"{w}: {src_fct} 값의 source.topic {src_topic}을 이 사이트 이름으로 못 바꿨다(이름 목록에 없음) — 읽지 않는다")
                    topic_basis = topic_basis or f"{w}가 읽는 토픽(code.resources {rev})"
                    for topic in topics:
                        if (why := over(writer, topic)):
                            stopped, nxt, nxt_ev = why, ("code.resources", here), came_from
                            break
                        _, tgot = await run(f"걷기 — {w}가 구독하는 토픽 {topic}의 보존 범위", "kafka.offsets", {"topic": topic})
                        tev = tgot.evidence[0].id if tgot.evidence else ""
                        tdata = runner.raw(tev) if tgot.status == "ok" and tev else None
                        tstatus, tbad, piece = _topic_status(tdata, tgot.error or "증거 없음", await mixed_of(w))
                        # 쓴 쪽 칸은 발행 선언, 후보도 그 서비스들, 구독 클래스는 상태 꼬리(R3-5t ① — 걸은 클래스의 토픽 행과 같은 모양; 측정 #29 3부: 쓴 쪽 칸의
                        # `<AGV 클래스> [<서비스>] 구독`이 "발행하는 레포가 없다"를 가렸다).
                        pub, pub_svcs = published(topic)
                        hops.append(Hop(key=topic, kind="topic", depth=depth + 2, service=pub, candidates=list(pub_svcs), status=f"{tstatus} · 구독 {w} [{shown}]",
                                        bad=tbad, evidence_id=tev, parent=ev,
                                        basis=f"{topic_basis} — {name}을 쓰는 클래스의 메시지 입력 ({ev}) · 발행 쪽은 config 선언"))
                        ranges.append((topic, piece, tev))
                        topics_at[tev] = (w, shown, params_k, ev)
                        if count_types and isinstance(tdata, dict) and tstatus.startswith("모름 — "):
                            mixed_rows.append({"at": len(hops) - 1, "cls": w, "topic": topic, "who": f"{w} [{shown}]", "key": ev,
                                               "basis": f"{topic_basis} — {name}을 쓰는 클래스의 메시지 입력 ({ev}) · 그 클래스의 유형만 셌다 · 발행 쪽은 config 선언"})
                    keyed_at[ev] = (w, shown, params_k, ranges, tail_note, rev, body_at, tuple(cands))
                if stopped:
                    break
                # 나쁜 입력의 아는 쓴 쪽만 — 그때만 가지가 있다. 그 키 값의 포인터를 들고 간다(④) — 그 클래스를 만든 메시지가 거기 적혀 있다.
                frontier += [(w, b, depth + 1, ev, carry, pointer_of(_unwrap(raw)) if raw is not None else {}) for b in next_branches]
            if stopped:
                break
        if not stopped and pointer:
            # 키를 만든 메시지 한 건(④, 사람 결정 10-19) — 이 클래스를 댄 키 값의 포인터가 가리키는 메시지를 입력으로 읽는다. 메시지(토픽) 입력은 인덱스가
            # 자원으로 못 센다(측정 #12 "입력을 모른다"의 자리). 발행 쪽은 클래스가 아니라 config 발행 선언 — 같은 이름 클래스가 두 레포(F1); 선언이 없으면
            # 우리 밖이다. 그 메시지로는 더 걷지 않는다.
            topic, part, off = pointer["topic"], pointer["partition"], pointer["offset"]
            label = f"{topic}[{part}]@{off}"
            shown, svcs = published(topic)
            if label in seen:
                result, _ = readings.get(label, ("", ""))
                if result == "ok":
                    real += 1
                elif result == "fail":
                    missed.append(f"읽기 실패 {label}")
            elif message_failed:
                # 같은 걷기에서 앞 메시지 읽기가 실패했으면 다시 안 붙는다(R3-5g ③) — 측정 #17: 접속 실패가 한 건에 50~60초이고 시간 상한 밖(R3-5e ⑥)이라 한
                # 걷기가 135초였다. 읽기 수에 안 세고 증거도 없다 — 못 본 입력으로만 적는다(멈춤은 전처럼 "입력을 다 못 봤다").
                seen.add(label)
                readings[label] = ("fail", "")
                missed.append(f"읽기 실패 {label}")
                hops.append(Hop(key=label, kind="message", depth=depth + 1, service=shown, candidates=list(svcs),
                                status=f"읽기 실패 — 앞 메시지 읽기가 실패해 건너뜀({message_failed})", bad=False, evidence_id="",
                                basis=f"{writer}{tag}를 댄 키 값의 포인터 {pointer.get('at', '')} ({came_from})", parent=came_from))
            elif (why := over(writer, "메시지")):
                stopped, nxt, nxt_ev = why, ("code.resources", here), came_from
            else:
                seen.add(label)
                before = elapsed()
                _, got = await run(f"걷기 — {writer}{tag}를 댄 키의 포인터 메시지 {label}", "kafka.message_at",
                                   {"topic": topic, "partition": part, "offset": off})
                # 메시지 한 건 읽기는 브로커 왕복이라 걷기의 시간 상한 밖이다(R3-5e ⑥, 측정 #15 메모: 두 건이 53초로 상한에 걸렸다). 읽기 수 상한은
                # 그대로 — 세는 것이지 재는 것이 아니다. `seconds`는 실제 시간 그대로.
                aside += elapsed() - before
                ev = got.evidence[0].id if got.evidence else ""
                data = runner.raw(ev) if got.status == "ok" and ev else None
                readings[label] = ("ok" if isinstance(data, dict) else "fail", "")
                carry = None
                if not isinstance(data, dict):
                    status, bad = f"읽기 실패 — {got.error or '증거 없음'}", False
                    missed.append(f"읽기 실패 {label}")
                    message_failed = message_failed or (got.error or "증거 없음").splitlines()[0][:80]
                elif not data.get("found"):
                    # 보존 범위 밖·압축 구멍 — 읽은 것이고 사실 `없음`(나쁨)이다(측정 #13: 범위 밖 2개가 둘 다 진짜 원인 자리). 키 없음과 같은 종류.
                    status, bad = f"없음 — 키를 만든 메시지가 토픽에 없다(보존 범위 {data.get('begin')}~{data.get('end')})", True
                    real += 1                                                          # 읽었고 없다 — 키 없음과 같은 종류
                    pointed_at[ev] = (topic, data.get("begin"), data.get("end"))
                else:
                    # 값 판정은 키 값과 하나(`status_of` — 봉투 없는 목록도 맨 위 목록으로 센다). 포장은 `redis.get` 원본 모양으로 — 메시지 자신의 `value`
                    # 필드가 풀리지 않게.
                    boxed = {"value": (data.get("message") or {}).get("value")}
                    # 값이 null인 레코드(톰스톤)는 "없다"가 아니라 "비었다"다 — `status_of(None)`의 `없음`은 키 없음의 말이라 여기선 안 쓴다.
                    status, bad = status_of(boxed) if boxed["value"] is not None else ("빈 메시지 — 값이 null", True)
                    real += 1                                                          # 메시지도 읽은 입력이다 — 정상이면 "입력이 다 정상"에 든다
                    pointed_at[ev] = (topic, data.get("begin"), data.get("end"))
                    status, bad, carry = await judged(rows_of(boxed), status, bad, ev)
                    read_inputs.append((label, ev, rows_of(boxed), "", None, topic, f"topic:{topic}"))
                hops.append(Hop(key=label, kind="message", depth=depth + 1, service=shown, candidates=list(svcs), status=status, bad=bad,
                                evidence_id=ev, basis=f"{writer}{tag}를 댄 키 값의 포인터 {pointer.get('at', '')} ({came_from})", parent=came_from))
        elif not stopped and not real and not missed:
            pointerless.add(came_from)
        if merges and not stopped:
            # 조인 검사(④-b, P1-5): 병합식의 키 필드로 두 입력의 값이 겹치는지 — 안 겹치면 두 홉이 나쁨이고, 읽을 때는 정상이라 안 낸 가지(아는 쓴 쪽)를 지금 낸다.
            for (a_label, a_ev), (b_label, b_ev), note, merge in join_check(merges, read_inputs):
                head, what, text, first = "병합이 0건", "병합 짝 없음", note, None
                if merge.how != "inner":
                    # inner가 아니면 겹침 0이어도 행은 남는다(측정 #18 P0-b: left 병합의 겹침 0이 가짜 나쁨 6행 — c-1이 `키가 없다` 대신 읽기 상한까지).
                    # 사실은 주로만 — 결과에 바로 이어진 호출이 빈 칸을 채우고 **그 값을 거르는 줄이 범위에 있을 때만**(P0-a: 작업자 배지 — outer 병합 뒤
                    # '-' 채움을 같은 파일의 비교식이 거른다) 두 홉이 나쁨이다. 채워지는 열은 보존 안 되는 쪽의 열(`fill_fields`), 조회는 단일값 검사와 같은 조회.
                    filled = None
                    if merge.chained and lookup is not None:
                        fields, sides = fill_fields(merge, next(e[2] for e in read_inputs if e[1] == a_ev), next(e[2] for e in read_inputs if e[1] == b_ev))
                        scan = await lookup(writer, fields=fields, **branch.params) if fields else None
                        drops = dropping(scan.hits) if scan is not None else []
                        if drops:
                            hit, (call, value) = drops[0], merge.chained
                            filled = (f"{note} → {merge.how} 병합이라 행은 남고 짝 없는 행의 {hit.field}({sides.get(hit.field, '?')} 열) 값이 {value!r}"
                                      f"({call}({value!r})) · 이 값을 거르는 줄 {hit.path}:L{hit.line} '{hit.text}'", (hit.path, hit.line))
                    if filled is None:
                        remember(f"{writer}: {note} — {merge.how} {JOIN_NOTE_MARKS[0]} ({merge.path}:L{merge.line})")
                        continue
                    head, what, (text, first) = "병합 뒤 채움값을 거른다", "병합 뒤 채움값", filled
                for ev_ in (a_ev, b_ev):
                    at = next((i for i, h in enumerate(hops) if h.evidence_id == ev_), None)
                    if at is None or hops[at].bad:
                        continue
                    old = hops[at].status
                    hops[at] = hops[at].model_copy(update={"bad": True, "status": f"나쁨 — {what}: {text} ({merge.path}:L{merge.line}) · "
                                                                                    + (old[len("정상 — "):] if old.startswith("정상 — ") else old)})
                    joined_at[ev_] = (merge, text, head, first)
                    _, _, _, w_, raw_, name_, _ = next(e for e in read_inputs if e[1] == ev_)
                    if w_:
                        next_branches, shown_, cands_ = branches(w_, name_)
                        hops[at] = hops[at].model_copy(update={"service": shown_, "candidates": list(cands_)})
                        frontier += [(w_, b, depth + 1, ev_, None, pointer_of(_unwrap(raw_)) if raw_ is not None else {}) for b in next_branches]
            if read_inputs:
                # 키를 입력 필드로 만든 병합 키의 짝(R3-5z ㉝) — 이미 읽은 입력으로, 읽기 수 밖. 두 쪽 입력은 코드가 거슬러 간 출처로 고르고(㊱), 못 정한 키는 주로 —
                # 걷기 뒤 표본(㉞)이 셀 수 있으니 그 주는 표본 뒤에 단다. 센(또는 못 정한) 병합은 아래 "못 센다" 주가 겹친다.
                paired_at[came_from] = join_pairs(merges, read_inputs)
                pair_facts.extend(f"{writer}: 병합 짝 {p.fact}" for p in paired_at[came_from] if p.fact)
                undecided += [(came_from, writer, p) for p in paired_at[came_from] if p.why]
                counted = {id(p.merge) for p in paired_at[came_from]}
                # 키 필드를 가진 입력 행이 없는 병합식(측정 #18 P0-a의 다른 가능성 — 변환 뒤 이름이 다르면 겹침을 못 센다). 읽은 입력이 없으면 "입력을 모른다"가 말한다.
                for merge, why in join_unmatched(merges, read_inputs):
                    if id(merge) not in counted:
                        remember(f"{writer}: 병합식 {merge.path}:L{merge.line}의 {why} {JOIN_NOTE_MARKS[1]}")
        # 이 클래스가 실제로 읽은 입력과 못 본 입력 — 멈춘 자리가 이 클래스면 사유가 여기서 나온다. 다음 칸은 읽기가 있었으면(실패한 읽기도) 읽는 메서드,
        # 읽은 입력이 없으면("모른다") 클래스 본문. 메시지만 읽은 클래스(인덱스 자원 0)는 읽는 메서드 줄이 없어 클래스 본문이다.
        walked_at[came_from] = walked_at[came_from]._replace(inputs=real, missed=tuple(missed),
                                                             at=(reader_at(text) if real or missed else None) or class_at(text))
        inputs_at[came_from] = [(e[0], e[1], e[2], e[6]) for e in read_inputs]
    # 쓰기 경로(R3-5z ⑥·⑬)는 걷기가 끝난 뒤 — 읽기 수·시간 상한 밖에서(R3-5z ⑰ — 측정 #34 3: 없는 키 홉마다 받는 쪽 코드를 보느라 A 꼬리 걷기가 20초 → 40초, c-1이 30초
    # 상한에 걸려 원천 유형 0건 사실 전에 멈췄다). 행과 멈춤 문구는 같다 — 멈춤은 아래에서 만든다.
    for ev_, row_, rtext_, name_, label_, w_, params_ in later:
        if (path := await write_path(rtext_, name_, label_, w_, params_)):
            paths_at[ev_] = path
            hops[row_] = hops[row_].model_copy(update={"write_path": path})
    if mixed_rows and not stopped:
        # 걷기가 끝난 뒤 멈출 자리(가장 깊은 나쁜 홉 — 없으면 대상 키 홉)에서 나간 섞인 행만 센다(R3-5z ③), 많아야 MAX_COUNTS번. 0건이면 그 행이 나쁨이 되어 멈출 자리를
        # 아래에서 다시 고른다. 행·기록(걸은 클래스의 못 본 입력, 없는 키의 쓴 쪽 범위)을 센 결과로 바꾼다.
        bad_now = [h for h in hops if h.bad]
        at_stop = (max(bad_now, key=lambda h: h.depth) if bad_now else hops[0]).evidence_id
        mine = [row for row in mixed_rows if hops[row["at"]].parent == at_stop]
        for number, row in enumerate(mine[:MAX_COUNTS]):
            status, bad_, piece, cev = await count_mixed(row["cls"], row["topic"], number)
            old = hops[row["at"]]
            hev = cev or old.evidence_id
            counted_at[hev] = piece
            hops[row["at"]] = old.model_copy(update={"status": f"{status} · 구독 {row['who']}", "bad": bad_, "evidence_id": hev, "basis": row["basis"]})
            if "walked" in row:
                if old.evidence_id in subscribed_at:
                    subscribed_at[hev] = subscribed_at.pop(old.evidence_id)
                info, lack = walked_at[row["walked"]], f"{row['topic']} 유형별 메시지 수 모름"
                if status.startswith("모름 — "):
                    walked_at[row["walked"]] = info._replace(missed=tuple(f"{row['topic']} {piece}" if m == lack else m for m in info.missed))
                else:
                    walked_at[row["walked"]] = info._replace(inputs=info.inputs + 1, missed=tuple(m for m in info.missed if m != lack))
            else:
                topics_at[hev] = topics_at.pop(old.evidence_id)
                kw_, shown_k, params_kk, ranges_k, *rest_k = keyed_at[row["key"]]
                keyed_at[row["key"]] = (kw_, shown_k, params_kk, [(t, piece if tev_ == old.evidence_id else p_, hev if tev_ == old.evidence_id else tev_)
                                                                  for t, p_, tev_ in ranges_k], *rest_k)
        uncounted.update(hops[row["at"]].evidence_id for row in mine[MAX_COUNTS:])
    if pair_sample and not stopped:
        # 모자라면 표본(R3-5z ㉞ — 실접속 판 #33 2-b 4): 멈출 클래스에서 채움값이 이어 온 값과 같은 병합인데 읽은 입력에 그 키의 입력 필드가 하나도 없고(상대 키는
        # 읽었다) 그 클래스의 토픽 입력(구독 토픽·포인터 메시지)을 알면 그 토픽 끝 표본으로 센다 — 유형 세기의 표본 건수. 걷기가 끝난 뒤라 읽기 수·시간 상한 밖이고
        # 번호만 걷기 읽기 뒤로 잇는다(유형 세기와 같다). 섞인 토픽이면 다른 유형이 섞이니 그 필드가 든 행만 센다. 한 걷기에 한 번. ⑱이 서면 셀 일이 없다.
        bad_now = [h for h in hops if h.bad]
        at = (max(bad_now, key=lambda h: h.depth) if bad_now else hops[0]).evidence_id
        watch, have = watched_at.get(at), inputs_at.get(at, [])
        lacking = [m for m in merges_at.get(at, []) if watch is not None and m.chained and m.chained[1] == watch[1] and _lacks_source(m, have)]
        topics = list(dict.fromkeys(h.key if h.kind == "topic" else h.key.rsplit("[", 1)[0] for h in hops if h.parent == at and h.kind in ("topic", "message")))
        if lacking and topics and at in walked_at and not fill_source(merges_at.get(at, []), watch, have):
            topic, who_ = topics[0], walked_at[at].writer
            task = _task(f"t-{start + counter + count_runs}", f"걷기 — {who_}의 병합 키 짝을 {topic} 끝 표본으로 센다", "kafka.tail",
                         {"topic": topic, "limit": pair_sample}).model_copy(update={"walked": True})
            got = await runner.run(task, case=state.case)
            tasks.append(_finish(task, got))
            evidence.extend(got.evidence)
            sev = got.evidence[0].id if got.evidence else ""
            data = runner.raw(sev) if got.status == "ok" and sev else None
            if not isinstance(data, dict):
                pair_facts.append(f"{who_}: 병합 짝 표본 {topic}를 못 읽었다 — {(got.error or '증거 없음').splitlines()[0]}")
            else:
                wanted = {s for m in lacking for _, s, _, _ in m.sources}
                renames = [m.rename for m in lacking if m.rename]
                messages = data.get("messages") or []
                rows = [r for msg in messages for r in _message_rows(msg)
                        if any(k in wanted or any(renamed_by(steps, k) in wanted for steps in renames) for k in r)]
                done = {(id(p.merge), p.col) for p in paired_at.get(at, []) if p.fact}
                found = [p for p in join_pairs(lacking, [(f"{topic} 끝 표본 {len(messages)}건(키 필드가 든 행만)", sev, rows, f"topic:{topic}"), *have])
                         if p.fact and (id(p.merge), p.col) not in done]
                paired_at.setdefault(at, []).extend(found)
                pair_facts.extend(f"{who_}: 병합 짝 {p.fact}" for p in found)
                if not rows:
                    pair_facts.append(f"{who_}: 병합 짝 표본 {topic} 끝 {len(messages)}건에 키 필드({', '.join(sorted(wanted))})가 든 행이 없다")
    # 입력을 못 정한 병합 키(R3-5z ㊱ — 재생 판 #45 2: 못 정하면 세지 말고 주로). 표본이 센 키는 뺀다.
    for at_, who_, p in undecided:
        if not any(q.fact and q.merge is p.merge and q.col == p.col for q in paired_at.get(at_, [])):
            remember(f"{who_}: 병합식 {p.merge.path}:L{p.merge.line} 키 {p.col}의 입력을 못 정했다({p.why}) {JOIN_NOTE_MARKS[1]}")
    # 멈춘 자리 = 가장 깊은 나쁜 홉(같은 깊이면 먼저 읽은 것). 사유와 다음 칸은 **그 홉**의 일로 만든다 — 마지막 실패나 첫 "모름"이 아니라.
    bad_hops = [h for h in hops if h.bad]
    stop_hop = max(bad_hops, key=lambda h: h.depth) if bad_hops else hops[0]
    fill = ""
    unpaired = ""
    ev = stop_hop.evidence_id
    rungs: list[Rung] = []
    dated: _Walked | None = None                                                            # 걸은 클래스에서 멈췄으면 그 기록 — 날짜 줄(R3-5z ⑧)

    def body_rungs(key_ev: str) -> list[Rung]:
        """없는 키를 쓰는 클래스의 칸 — 그 클래스 본문(`code.read`; 걷기가 이미 읽은 `code.resources`의 머리 줄, R3-5r ②). 자원을 못 읽었으면 전처럼 그 질의."""
        w_, _, params_, _, _, rev_, body_, cands_ = keyed_at[key_ev]
        if body_ is None or not rev_:
            return [Rung(action="code.resources", params={"name": w_, **params_}, evidence=key_ev)]
        return [Rung(action="code.read", params={"service": cands_[0] if cands_ else "", "path": body_[0], "line": body_[1]}, evidence=rev_)]

    if not stopped:
        if stop_hop.kind == "topic" and ev in topics_at:
            # 없는 키를 쓰는 클래스가 구독하는 토픽이 비었다(R3-5p ①-c) — 입력이 없다. 첫 칸은 지금 오는 것, 그다음 그 클래스 본문.
            w_, shown_, params_, key_ev = topics_at[ev]
            if ev in counted_at:
                # 섞인 토픽에서 그 클래스의 유형이 0건(R3-5y ④) — 토픽은 비지 않았다. 셌으니 tail 칸은 없다 — 칸은 그 클래스 본문.
                stopped = f"구독 토픽에 그 유형이 없다 — {stop_hop.key}({counted_at[ev]} · {w_} [{shown_}] · {stop_hop.service})"
                rungs += body_rungs(key_ev)
            else:
                stopped = f"구독 토픽이 비었다 — {stop_hop.key}({w_} [{shown_}] · {stop_hop.service})"
                rungs += [Rung(action="kafka.tail", params={"topic": stop_hop.key, "limit": 5}, evidence=ev), *body_rungs(key_ev)]
        elif stop_hop.kind == "topic" and ev in subscribed_at:
            # 걸은 클래스가 구독하는 토픽이 비었다(R3-5s ⑥) — 값의 쓴 쪽이 아니라 보존 범위가 사실이고 발행 쪽은 config 선언(홉의 쓴 쪽 칸). 첫 칸은 지금 오는 것,
            # 그다음 그 클래스 본문.
            who, scope_, body_, rev_ = subscribed_at[ev]
            if ev in counted_at:
                # 섞인 토픽에서 그 클래스의 유형이 0건(R3-5y ④) — 셌으니 tail 칸은 없다.
                stopped = f"구독 토픽에 그 유형이 없다 — {stop_hop.key}({counted_at[ev]} · {who} · {stop_hop.service})"
            else:
                stopped = f"구독 토픽이 비었다 — {stop_hop.key}({who} · {stop_hop.service})"
                rungs.append(Rung(action="kafka.tail", params={"topic": stop_hop.key, "limit": 5}, evidence=ev))
            if scope_ and body_ is not None:
                rungs.append(Rung(action="code.read", params={"service": scope_, "path": body_[0], "line": body_[1]}, evidence=rev_))
        elif ev in emptied:
            # 쓴 쪽이 성공으로 비워 썼다(R3-5z ⑤) — 거기서 멈춘다. 칸은 그 쓴 쪽의 자원(쓴 쪽을 모르면 그 키를 누가 쓰나).
            known = emptied[ev]
            where = f" [{stop_hop.service}]" if stop_hop.service else ""
            stopped = f"{EMPTIED_STOP} — {stop_hop.key}(쓴 쪽 {stop_hop.writer or '모름'}{where})"
            if known is not None:
                rungs.append(Rung(action="code.resources", params={"name": known[0], **known[1]}, evidence=ev))
            else:
                rungs.append(Rung(action="code.uses", params={"name": declared_names.get(ev, stop_hop.key)}, evidence=ev))
        elif ev in keyed_at:
            # 키가 없는데 쓰는 클래스는 안다(R3-5p ①-c) — 그 클래스 코드가 구독하는 토픽에 남은 것이 멈춤 문구에 같이 간다(입력을 받고도 키를 안 만든 것인지를
            # 리드가 사실로 가른다). 토픽이 없으면 그 사실(클래스 코드에 없음·서비스 선언 수). 첫 칸은 그 클래스 본문, 그다음 토픽마다 지금 오는 것.
            w_, shown_, _, ranges_, tail_note, _, _, _ = keyed_at[ev]
            tail = " / ".join(f"구독 {t} {piece}" for t, piece, _ in ranges_) or tail_note
            path = paths_at.get(ev, "")
            stopped = f"키가 없다 — {stop_hop.key}(쓰는 {w_} [{shown_}]{' ' + path if path else ''} · {tail})"
            rungs += body_rungs(ev)
            # 셌으면 그 토픽 칸은 없고, 셀 수 있었는데 세기 수 상한으로 안 셌으면 tail 대신 세기 칸(R3-5y ④ — 측정 #32: tail 칸이 리드의 tail 반복을 부추겼다).
            rungs += [Rung(action="kafka.count_type", params={"topic": t, "class": w_}, evidence=tev) if tev in uncounted
                      else Rung(action="kafka.tail", params={"topic": t, "limit": 5}, evidence=tev)
                      for t, _, tev in ranges_ if tev and tev not in counted_at]
        elif ev in joined_at and ev not in walked_at and ev not in failed_at:
            # 병합 0건(④-b) — 짝 없는 입력의 쓴 쪽으로 더 걸었으면 멈춤은 전처럼 거기(그쪽 입력의 사유 — 홉 상태에 병합이 남는다). 더 못 걸었으면(쓴 쪽
            # 모름·메시지) 사유는 병합이고 첫 칸은 병합 줄(그 클래스의 레포), 그다음은 전처럼 그 입력의 칸.
            merge, text, head, first = joined_at[ev]
            owner = walked_at.get(stop_hop.parent)
            stopped = f"{head} — {owner.writer if owner else '?'}: {text} ({merge.path}:L{merge.line})"
            scope_, gev = (owner.scope, owner.res_id) if owner else ("", ev)
            if first is not None:
                # 채움값을 거르는 줄(R3-5h ②)이 먼저 — 리드가 먼저 볼 곳은 그 비교식을 품은 함수다(단일값 비교식과 같은 자리). 그다음이 병합 줄.
                rungs.append(Rung(action="code.read", params={"service": scope_, "path": first[0], "line": first[1]}, evidence=gev))
            rungs.append(Rung(action="code.read", params={"service": scope_, "path": merge.path, "line": merge.line}, evidence=gev))
            if stop_hop.kind == "message":
                rungs.append(Rung(action="kafka.tail", params={"topic": stop_hop.key.split("[", 1)[0], "limit": 5}, evidence=ev))
            else:
                rungs.append(Rung(action="code.uses", params={"name": declared_names.get(ev, stop_hop.key)}, evidence=ev))
        elif stop_hop is not hops[0] and stop_hop.kind == "message":
            # 키를 만든 메시지가 나쁘거나 없다(④) — 그 메시지를 받는 클래스가 멈춘 자리다. 발행 쪽은 config 선언(없으면 우리 밖)이고 그쪽으로 걷지는 않는다.
            # 다음 칸: 없음이면 지금 토픽에 오는 것(`kafka.tail`)이 먼저, 나쁨이면 그 메시지를 받는 클래스 본문과 이은 컴포넌트가 먼저.
            info = walked_at.get(stop_hop.parent)
            who = f"{info.writer}의 " if info is not None else ""
            topic, begin, end = pointed_at.get(ev, (stop_hop.key.split("[", 1)[0], None, None))
            tail = Rung(action="kafka.tail", params={"topic": topic, "limit": 5}, evidence=ev)
            code: list[Rung] = []
            if info is not None and info.scope and info.at is not None:
                code.append(Rung(action="code.read", params={"service": info.scope, "path": info.at[0], "line": info.at[1]}, evidence=info.res_id))
                code += [Rung(action="code.read", params={"service": info.scope, "path": found_at.path, "line": found_at.line}, evidence=info.res_id)
                         for found_at in linked_at.get(stop_hop.parent, [])[:3]]
            if stop_hop.status.startswith("없음"):
                stopped = f"키를 만든 메시지가 토픽에 없다 — {who}{stop_hop.key}(보존 범위 {begin}~{end} · {stop_hop.service})"
                rungs += [tail, *code]
            else:
                stopped = f"입력 메시지가 나쁘다 — {who}{stop_hop.key}({stop_hop.service})"
                rungs += [*code, tail]
        elif stop_hop is not hops[0] and not stop_hop.writer:
            # 값이 없으면 볼 것도 없다 — "값에 클래스 이름이 없다"는 값이 있을 때의 말이다(측정 #13 추가분 4). 다음 칸은 셋 다 그 키를 누가 쓰나.
            stopped = (f"키가 없다 — {stop_hop.key}" if stop_hop.status == "없음"
                       else f"0행 — {stop_hop.key}(값이 비어 쓴 쪽을 알 수 없다)" if stop_hop.status == "0행"
                       else f"쓴 쪽을 모른다 — {stop_hop.key}(값에 인덱스의 클래스 이름이 없다)")
            rungs.append(Rung(action="code.uses", params={"name": declared_names.get(ev, stop_hop.key)}, evidence=ev))
        elif ev in failed_at:
            tag, why, here = failed_at[ev]
            stopped = f"{tag}의 자원을 못 읽었다 — {why}"
            rungs.append(Rung(action="code.resources", params=here, evidence=ev))
        elif ev in walked_at:
            info = dated = walked_at[ev]
            # `입력이 다 정상`은 나열된 입력을 전부 실제로 읽었고 전부 정상이고 단일값 검사도 완전할 때만이다(사람 결정 10-16). 못 본 입력(읽기 실패·
            # scan 일부)이나 일부만 검사(못 이은 컴포넌트에 비교식이 있을 수 있다, 10-15)가 있으면 "다 못 봤다". 실제로 읽은 입력이 0이면 "모름" — 메시지
            # (토픽) 입력은 인덱스가 자원으로 못 세고, 읽는 자원이 자기 출력뿐인 클래스도 있다(측정 #12).
            unseen = [*info.missed, *(["일부만 검사"] if ev in partial else [])]
            # 포인터가 없으면 그 사실만(사람 결정 10-19) — 토픽을 짐작하지 않는다.
            none = " · 포인터 없음" if ev in pointerless else ""
            # 읽은 입력이 하나라도 있으면(포인터 메시지만 읽은 클래스 — 인덱스 자원 0 — 도) 그 결과가 말한다.
            stopped = (f"입력을 다 못 봤다 — {info.writer}({' · '.join(unseen)})" if unseen
                       else f"입력이 다 정상 — {info.writer}" if info.inputs
                       else f"입력을 모른다 — {info.writer}(인덱스 자원 0 — 메시지 입력일 수 있다{none})" if not info.listed
                       else f"입력을 모른다 — {info.writer}(인덱스 자원이 자기 출력뿐{none})")
            # 이어 온 나쁜 값이 그 클래스 병합 뒤 채움값과 같으면 병합 키 ← 입력 필드 단일값(R3-5z ⑱ — 측정 #34 4: 작업자 걷기가 처리기에서 `입력이 다 정상`으로 멈추고
            # 판정문이 원천 공백을 말하지 않았다).
            if (source := fill_source(merges_at.get(ev, []), watched_at.get(ev), inputs_at.get(ev, []))):
                fill = source
                stopped += f" · {source}"
            elif (watch := watched_at.get(ev)) is not None and (zero := next((p for p in paired_at.get(ev, []) if p.unpaired and p.merge.chained
                                                                              and p.merge.chained[1] == watch[1]), None)):
                # 짝 0이고 그 병합의 채움값이 이어 온 나쁜 단일값과 같으면 채움값은 짝 없음의 결과다(R3-5z ㉝). ⑱이 서면 그것이 먼저다 — 같은 자리에 둘을 겹쳐 적지 않는다.
                unpaired = f"병합 짝 0 — 채움값 {zero.merge.chained[0]}({watch[1]!r})은 짝 없음의 결과: {zero.fact}"
                stopped += f" · {unpaired}"
            if info.scope and info.at is not None:
                rungs.append(Rung(action="code.read", params={"service": info.scope, "path": info.at[0], "line": info.at[1]}, evidence=info.res_id))
                # 이은 컴포넌트 **클래스 본문**이 그 뒤 칸들 — 결정적인 줄은 컴포넌트에 있다(사람 결정 10-14·10-15: 등록 줄이 아니라 그 클래스).
                rungs += [Rung(action="code.read", params={"service": info.scope, "path": found_at.path, "line": found_at.line}, evidence=info.res_id)
                          for found_at in linked_at.get(ev, [])[:3]]
        else:
            stopped = f"입력이 다 정상 — {last}"
    elif nxt is not None:
        rungs.append(Rung(action=nxt[0], params=nxt[1], evidence=nxt_ev))
    if literal is not None:
        # 아래에 단일값이 든 비교식이 있었다 — 멈춘 이유가 무엇이든 리드가 먼저 볼 곳은 **그 줄을 품은 함수**다(사람 결정; `code.read line=`이
        # 인덱스의 심볼 줄 범위로 함수 전체를 준다 — ④-a). 그 뒤 칸이 멈춘 자리의 질의다. 읽는 쪽 서비스를 모르면 `code.read`를 못 만든다.
        scope, path, line, gev = literal
        stopped += f" (단일값이 든 비교식 {path}:L{line})"
        if scope:
            head = Rung(action="code.read", params={"service": scope, "path": path, "line": line}, evidence=gev)
            rungs = [head] + [r for r in rungs if r != head]
    async def date_line(info: _Walked, at_ev: str) -> str:
        """멈춘 클래스 입력의 날짜 줄(R3-5z ⑧ — 측정 #33 2 패턴 C: 날짜 기준 함수가 어제 날짜뿐인 입력을 지운 정상 상태를 logic_bug로 골랐다). 날짜 꼴 필드 중
        **그 클래스 코드가 읽는 필드**(평가자 덧붙임 — 처리 시각처럼 오늘인 필드를 고르면 "0일 전"이 나온다; 단일값 조회와 같은 범위에 필드 이름이 리터럴로 든 것)의
        가장 늦은 값과 부른 날(그 입력 증거의 시각 — 재생이면 녹화 시각; 걷기의 시계는 지금이다)의 차. 읽는 필드를 못 풀면(조회 없음·실패·못 이은 컴포넌트) 날짜 꼴
        필드 전부. 풀었는데 하나도 안 읽으면 빈 문자열."""
        found = [(lab, iev, latest_dates(rows_)) for lab, iev, rows_, _ in inputs_at[at_ev]]
        dated_fields = list(dict.fromkeys(f for _, _, got in found for f in got))
        if not dated_fields:
            return ""
        read: set[str] | None = None
        if lookup is not None:
            scan = await lookup(info.writer, fields={f: "" for f in dated_fields}, **params_at.get(at_ev, {}))
            if not scan.problem and not scan.unlinked:
                read = set(scan.read)
        parts = []
        for lab, iev, got in found:
            as_of = next((e.as_of for e in evidence if e.id == iev), None)
            for f, (raw, day) in got.items():
                if read is not None and f not in read:
                    continue
                gap = (as_of.date() - day).days if as_of is not None else None
                when = ("" if gap is None else f" — 부른 날 {as_of:%Y-%m-%d}와 같은 날" if gap == 0
                        else f" — 부른 날 {as_of:%Y-%m-%d}보다 {gap}일 전" if gap > 0 else f" — 부른 날 {as_of:%Y-%m-%d}보다 {-gap}일 뒤")
                parts.append(f"{lab} 가장 늦은 {f} {raw}{when}")
        if not parts:
            return ""
        how = "코드가 읽는 필드" if read is not None else "코드가 읽는 필드를 못 풀어 날짜 꼴 필드 전부"
        return f"멈춘 {info.writer}의 입력 날짜({how}): " + " · ".join(parts[:6]) + (f" 외 {len(parts) - 6}" if len(parts) > 6 else "")

    facts: list[str] = []
    if compared is not None:
        # 사실만(R3-5z ⑦, 규칙 없음 — 판정 하향은 이 줄의 효과를 한 판 잰 뒤에): 0/m이면 코드는 받은 대로 걸렀다. 코드가 비교 전에 값을 바꾸면(빈 값 → '-') 입력
        # 그대로의 수는 코드가 본 수와 다르다 — 멈춘 자리가 그 입력이거나 그 단일값이 그대로 이어진 홉이고 걸은 클래스가 그 쓴 쪽이면, 그 클래스 입력에서 그 필드가
        # 빈 행을 같이 적는다(측정판 c-2형: 원천 묶음까지 '-'가 이어지고 채운 쪽의 입력엔 그 필드가 없다).
        hit, passed_n, rows_n, blank_n, at_ev = compared
        fact = (f"비교식 {hit.path}:L{hit.line} — 그 입력 {next((h.key for h in hops if h.evidence_id == at_ev), '?')} 그대로 견주면 통과 {passed_n}/{rows_n}"
                f" · 그 필드가 빈 행 {blank_n}")
        up = walked_at.get(ev)
        if (ev == at_ev or carried.get(ev) == (hit.field, hit.value)) and up is not None and inputs_at.get(ev):
            parts = [f"{lab} {sum(1 for r in rows_ if _blank(r.get(hit.field)))}/{len(rows_)}"
                     for lab, _, rows_, _ in inputs_at[ev] if any(hit.field in r for r in rows_)]
            fact += f" · 멈춘 {up.writer}의 입력에서 {hit.field}가 빈 행 {', '.join(parts)}" if parts else f" · 멈춘 {up.writer}의 입력에 {hit.field} 필드가 없다"
        facts.append(fact)
    if dated is not None and inputs_at.get(ev) and (line := await date_line(dated, ev)):
        facts.append(line)
    facts += pair_facts
    return {"plan_tasks": tasks, "evidence": evidence,
            "walk": Walk(hops=hops, reads=counter, seconds=elapsed(), counts=count_runs, count_seconds=count_spent, stopped=stopped, stop_at=ev, rungs=rungs,
                         notes=notes, facts=facts, fill=fill, unpaired=unpaired)}
