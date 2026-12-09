"""**배포된 커밋의 코드를 서비스 이름으로** 읽는다. 조사(2차)가 쓰는 표면이다.

## 왜 포트를 그대로 안 쓰는가

`CodeReaderPort`는 `show(repo, commit, path)`다. 이걸 그대로 등재표에 올리면 **리드가
레포 이름과 커밋을 고르게 된다.** 리드는 SHA를 모르고, 모르면 지어낸다 — 그러면
우리는 떠 있지도 않은 코드를 읽고 확신에 찬 오답을 낸다. 규율 3(LLM이 인용한 id를
신뢰하지 않는다)이 막으려던 것과 같은 구멍이다.

그래서 **리드가 대는 것은 서비스 이름뿐**이고, 레포·커밋·법인·config 경로는 전부
여기서 정해진다(규율 6: 재현 가능·상한·감사 가능한 것은 코드가 쥔다).

| 리드가 정한다 | 코드가 정한다 |
|---|---|
| 어느 서비스를 볼지 · 무엇을 찾을지 · 어느 파일을 읽을지 | 레포 · 커밋 · 법인 · config 층 경로 · 병합 규칙 |

## "파일 하나 읽기"와 "이름이 무엇인가"는 다른 물음이다

이름은 대상의 config에 사는데 그 config는 **층으로 갈린다**(gumi면 셋). 층 하나만
읽으면 위 층이 덮어쓴 값을 사실로 단정한다. 그래서 `config()`는 층 전부를 읽어
`merge_target`으로 합친다 — `read()`와 아예 다른 메서드인 이유다.

`read()`의 `path`는 리드가 지어내는 것이 아니라 **`grep()`이 돌려준 경로**다.

## 실패는 값이다

전부 `ProbeResult`로 흡수한다. 없는 서비스, 안 읽히는 층, 잘린 파일 — 운영 중에
정상적으로 일어나는 일이고, 여기서 던지면 조사 그래프가 통째로 죽는다(규율 1).
"""
import ast
import json
import re
import sys
from dataclasses import dataclass, replace
from typing import Any, Callable, NamedTuple

from src.domain.base import Clock
from src.domain.case import FilterHit, FilterScan, MergeHit, MessageKeyHit, MessageKeys
from src.domain.envelope import ProbeResult
from src.domain.jsonpath import select
from src.domain.ports import CodeReaderPort, DeployedCodePort
from src.knowledge import flow as flowgraph
from src.knowledge.flow import Hit, Name, names_from_config
from src.knowledge.graph_build import grep_snapshot, parse_grep
from src.knowledge.schema import Deployment, Topology
from src.knowledge.target_config import merge_target, parse_layer

_MAX_CHARS = 20000
# 리드에게 주는 grep·read의 줄 상한 — 리더의 기본값(`git_reader._MAX_LINES`)과 같은 수. grep은 리더에서 더 크게 받아
# 코드 줄을 앞세운 뒤 **여기서** 자른다 — 리더가 먼저 400줄에서 자르면 트리 순서상 앞에 오는 README가 전부를 먹는다
# (사내 실측: 끝점 path로 grep하니 문서 줄만 왔다).
_LINES = 400
_GREP_RAW_LINES, _GREP_RAW_CHARS = 4000, 400_000
# 코드가 아니라 **문서**인 줄. 버리지 않고 뒤로 보낸다 — 설명서의 한 줄이 단서일 때도 있다.
_DOC_SUFFIXES = (".md", ".rst", ".txt", ".adoc")
# 합친 설정을 그대로 실을 상한. 증거 한 건의 기본 예산(`evidence_chars` 2400)과 같은 수다 — 그 안에 안 들어가는
# 덤프는 어차피 첫 키에서 잘리므로(사내 실측), 그때는 **키 지도**를 주고 `key=`로 골라 읽게 한다.
_CONFIG_INLINE_CHARS = 2400
_MAP_DEPTH, _MAP_FANOUT, _MAP_VALUE_CHARS = 2, 24, 60

# 흐름 재료용 상한. 리더의 400줄·2만 자는 리드에게 주는 증거 봉투의 상한이지 그래프 재료의
# 상한이 아니다 — `alarm` 같은 키 토큰은 큰 레포에서 수백 줄이 정상이다.
FLOW_MAX_LINES = 50_000
FLOW_MAX_CHARS = 5_000_000
# 한 번의 `git grep`에 넘기는 패턴 수. 명령줄 길이(Windows 32K)와 출력 한 덩어리 크기의 균형.
FLOW_CHUNK = 20


# ── R3-4 ③ → R3-5 ③ — 단일값 검사의 범위와 짝(사람 결정 10-14·10-15) ──
_CODE_SUFFIX = ".py"
# 컴포넌트를 부르는 자리 `<수신자>.get("X")`. 변수 인자는 **같은 수신자**에 리터럴 get이 있는 파일에서만 "못 이음 — 변수"로 센다 — 사전의 `cfg.get(key)`까지
# 세면 어느 파일이나 못 이음이 된다.
_GET_LITERAL = re.compile(r"""(?P<recv>[\w.\]\)]+)\.get\(\s*(?P<q>["'])(?P<name>[^"'\n]+)(?P=q)\s*[,)]""")
_GET_VARIABLE = re.compile(r"""(?P<recv>[\w.\]\)]+)\.get\(\s*(?P<var>[A-Za-z_][\w.]*)\s*[,)]""")
_ACCESS = r"""(?:\[\s*(?P<q1>["'])(?P<f1>[^"'\n]+)(?P=q1)\s*\]|\.get\(\s*(?P<q2>["'])(?P<f2>[^"'\n]+)(?P=q2)[^()]*\)|getattr\([^(),]+,\s*(?P<q3>["'])(?P<f3>[^"'\n]+)(?P=q3)[^()]*\))"""
_LITERAL = r"""(?P<q4>["'])(?P<v>[^"'\n]*)(?P=q4)"""
_FORWARD = re.compile(_ACCESS + r"\s*(?P<op>==|!=)\s*" + _LITERAL)
# 뒤집힌 순서는 연산자와 접근 사이에 수신자(`rows[0]`·`self.row`)가 온다 — 공백·따옴표·연산자가 없는 한 토막까지 허용한다.
_REVERSED = re.compile(_LITERAL + r"""\s*(?P<op>==|!=)\s*[^\s=!"']*""" + _ACCESS)
# 등록의 사이트 인자 — 명시한 값이 전부 이 사이트와 같은 등록만 후보다(사람 결정 10-15: 같은 X가 사이트마다 다른 클래스).
_SITE_KEYS = ("gbm", "factory", "fct")


def component_names(text: str) -> tuple[list[str], list[str]]:
    """`<수신자>.get("X")` 리터럴들과, 같은 수신자의 `get(<변수>)` 변수 이름들(차례, 중복 없이). 리터럴만 잇는다 — 사내 `get("…")`은 리터럴이 대부분이고
    변수는 여섯뿐이라 새 데이터 링크 없이 그 둘로 잇고, 변수면 "못 이음 — 변수"다(사람 결정 10-14·10-15)."""
    literals: list[str] = []
    receivers: set[str] = set()
    for m in _GET_LITERAL.finditer(text):
        receivers.add(m.group("recv"))
        if m.group("name") not in literals:
            literals.append(m.group("name"))
    variables = [m.group("var") for m in _GET_VARIABLE.finditer(text) if m.group("recv") in receivers]
    return literals, list(dict.fromkeys(variables))


def _param_defaults(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> dict[str, str]:
    """함수 인자 → 문자열 리터럴 기본값(있는 것만). 위치 인자는 뒤에서부터 기본값이 붙는다."""
    out: dict[str, str] = {}
    args = fn.args
    for arg, default in zip(args.args[len(args.args) - len(args.defaults):], args.defaults):
        if isinstance(default, ast.Constant) and isinstance(default.value, str):
            out[arg.arg] = default.value
    for arg, default in zip(args.kwonlyargs, args.kw_defaults):
        if isinstance(default, ast.Constant) and isinstance(default.value, str):
            out[arg.arg] = default.value
    return out


def _param_names(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> list[str]:
    a = fn.args
    return [x.arg for x in (*a.posonlyargs, *a.args, *a.kwonlyargs)]


def _positional_index(fn: ast.FunctionDef | ast.AsyncFunctionDef, name: str) -> int | None:
    """호출이 위치로 넘길 때의 자리 — 첫 인자가 `self`·`cls`면 뺀다(메서드 호출 `self.m(a, b)`의 인자 자리)."""
    names = [a.arg for a in fn.args.args]
    if names and names[0] in ("self", "cls"):
        names = names[1:]
    return names.index(name) if name in names else None


def default_links(sources: dict[str, str]) -> dict[str, str]:
    """`<수신자>.get(<변수>)`의 변수 → 이을 리터럴(R3-5e ③ → R3-5f ②, 사람 결정 10-19·10-20). 그 변수가 그 호출을 품은 함수의 **인자**일 때, **같은 이름**의
    정의들과 호출들을 한 묶음으로 본다 — 함수 하나가 아니라 이름 단위. 측정 #16 P0-3: 실코드는 `get(<변수>)`를 품은 부모에 기본값이 없고 기본값은 재정의에
    있으며 재정의가 `super()`로 그 인자를 넘긴다 — 함수 단위로는 부모에서 "기본값 없음"으로 바로 못 잇고, `super()` 호출을 재정의 자신의 호출로 세어 자기
    인자로 되돌았다. 범위 안 호출이 넘긴 값(리터럴, 호출한 쪽의 인자면 그 이름에서 한 단계 더 — 깊이 3), 안 넘긴 호출이 쓸 기본값(같은 이름 정의들의 문자열
    기본값 — 하나일 때만), 호출이 하나도 없으면 그 기본값 — 전부 같은 하나여야 잇는다. 재정의가 자기 인자를 `super()`로 넘기는 것은 호출이 아니라 전달이다.
    값이 갈리거나 변수·식을 넘기면 못 잇는다(지금처럼 "못 이음 — 변수"). AST 사실이지 실행이 아니다. 깨진 파일은 없는 것."""
    funcs: list[ast.FunctionDef | ast.AsyncFunctionDef] = []
    calls: list[tuple[ast.Call, ast.FunctionDef | ast.AsyncFunctionDef | None]] = []
    for text in sources.values():
        try:
            tree = ast.parse(text)
        except (SyntaxError, ValueError):
            continue
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                funcs.append(node)
                for inner in ast.walk(node):
                    if isinstance(inner, ast.Call):
                        calls.append((inner, node))
    by_name: dict[str, list] = {}
    for fn in funcs:
        by_name.setdefault(fn.name, []).append(fn)

    def called_name(call: ast.Call) -> str | None:
        if isinstance(call.func, ast.Attribute):
            return call.func.attr
        return call.func.id if isinstance(call.func, ast.Name) else None

    def resolve(name: str, param: str, depth: int) -> str | None:
        """이 이름(정의 전부)의 이 인자가 실행 때 가질 **하나의** 리터럴 — 호출들이 넘긴 값과 안 넘긴 호출의 기본값이 전부 같은 하나여야 한다."""
        defs = [d for d in by_name.get(name, []) if param in _param_names(d)]
        if not defs or depth > 3:
            return None
        default_values = {_param_defaults(d).get(param) for d in defs} - {None}
        positions = {_positional_index(d, param) for d in defs}
        if len(positions) != 1:
            return None                                                 # 정의마다 자리가 다르면 위치 인자를 못 읽는다
        pos = next(iter(positions))
        values: set[str] = set()
        for call, caller in calls:
            if called_name(call) != name:
                continue
            passed = next((kw.value for kw in call.keywords if kw.arg == param), None)
            if passed is None and pos is not None and pos < len(call.args):
                passed = call.args[pos]
            if isinstance(passed, ast.Name) and caller in defs and passed.id == param:
                continue                                                # 재정의가 자기 인자를 super()로 넘긴다 — 호출이 아니라 전달
            if passed is None:
                if len(default_values) != 1:
                    return None                                         # 안 넘겼는데 쓸 기본값이 없거나 갈린다
                values.add(next(iter(default_values)))
            elif isinstance(passed, ast.Constant) and isinstance(passed.value, str):
                values.add(passed.value)
            elif isinstance(passed, ast.Name) and caller is not None and passed.id in _param_names(caller):
                got = resolve(caller.name, passed.id, depth + 1)        # 넘긴 것이 호출한 쪽의 인자 — 그 이름에서 한 단계 더
                if got is None:
                    return None
                values.add(got)
            else:
                return None                                             # 변수·식을 넘겼다 — 실행 때 값은 모른다
        if not values:
            values = default_values
        return next(iter(values)) if len(values) == 1 else None

    out: dict[str, str] = {}
    for fn in funcs:
        for node in ast.walk(fn):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "get" and node.args
                    and isinstance(node.args[0], ast.Name) and node.args[0].id in _param_names(fn)):
                var = node.args[0].id
                got = resolve(fn.name, var, 0)
                if got is not None and var not in out:
                    out[var] = got
    return out


def _literal_items(node) -> tuple[str, ...]:
    """반복이 도는 묶음이 **문자열 리터럴만 든 튜플·목록·집합**이면 그 원소들, 아니면 빈 튜플(못 읽는다). 문자열 하나는 묶음이 아니다 — 글자를 돈다."""
    if isinstance(node, (ast.List, ast.Tuple, ast.Set)) and node.elts and all(isinstance(e, ast.Constant) and isinstance(e.value, str) for e in node.elts):
        return tuple(e.value for e in node.elts)
    return ()


def _loop_items(call: ast.Call, var: str, parents: dict[int, ast.AST]) -> tuple[str, ...] | None:
    """호출을 품은 가장 가까운 for·컴프리헨션 중 `var`를 도는 것의 묶음 — 리터럴만이면 그 원소들, 못 읽으면 빈 튜플, 그런 반복이 없으면 None(반복 변수가
    아니다). 호출이 그 반복의 묶음 식 자체에 있으면(`for key in c.get(key)`) 변수는 아직 안 묶였다 — 그 반복은 아니다."""
    node, child = parents.get(id(call)), call
    while node is not None and not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef, ast.Module)):
        if isinstance(node, (ast.ListComp, ast.SetComp, ast.GeneratorExp, ast.DictComp)):
            for gen in node.generators:
                if isinstance(gen.target, ast.Name) and gen.target.id == var and child is not gen.iter:
                    return _literal_items(gen.iter)
        elif isinstance(node, (ast.For, ast.AsyncFor)) and isinstance(node.target, ast.Name) and node.target.id == var and child is not node.iter:
            return _literal_items(node.iter)
        node, child = parents.get(id(node)), node
    return None


def loop_links(sources: dict[str, str]) -> dict[str, tuple[str, ...]]:
    """`<수신자>.get(<변수>)`의 변수가 **같은 함수의 for·컴프리헨션에서 문자열 리터럴만 든 묶음을 도는 대상**이면 → 그 리터럴들 전부(R3-5m ①, 측정 #23
    `<지그 클래스>`의 유력한 줄 `<인덱스>.get(key) for key in ("<a>", "<b>")`). AST 사실이지 실행이 아니다 — 값은 그 묶음의 원소뿐이다. 이름 단위·전부-또는-전무
    (`default_links`와 같은 규칙): 같은 이름의 묶음이 여럿이면 합치고, 하나라도 못 읽으면(변수 묶음·리터럴 아닌 원소) 그 이름은 못 잇는다. 호출이 그 반복 **안**에
    있어야 한다 — 반복 뒤의 변수는 마지막 값이다. 런타임 객체의 속성(`get(handler.kind)`)은 `ast.Name`이 아니라 여기 오지 않는다(못 이음 그대로 — 측정 #23의
    `<이벤트 처리 클래스>`, P1-8). 깨진 파일은 없는 것."""
    found: dict[str, list[str]] = {}
    broken: set[str] = set()
    for text in sources.values():
        try:
            tree = ast.parse(text)
        except (SyntaxError, ValueError):
            continue
        parents: dict[int, ast.AST] = {}
        for node in ast.walk(tree):
            for child in ast.iter_child_nodes(node):
                parents[id(child)] = node
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "get" and node.args
                    and isinstance(node.args[0], ast.Name)):
                continue
            var = node.args[0].id
            items = _loop_items(node, var, parents)
            if items is None:
                continue
            if items:
                found.setdefault(var, [])
                found[var] += [x for x in items if x not in found[var]]
            else:
                broken.add(var)
    return {var: tuple(lits) for var, lits in found.items() if var not in broken}


def comparison_pairs(text: str) -> list[tuple[int, str, str, str, str]]:
    """코드 줄의 비교식에서 **필드와 리터럴이 양쪽**인 짝 `(줄, 필드, 값, 연산자, 본문)` 전부 — `x["f"] != "v"`·`r.get("f") == "v"`·`getattr(r, "f") == "v"`,
    뒤집힌 순서도. 사전 리터럴(`{"f": "v"}`)·주석·변수(`r[f]`, `!= v`)는 아니다. 먼저 전부 뽑아 두고 단일값 전부와 맞춘다(R3-5 ③ (a) — 필드 상한 없음).
    연산자(`==`·`!=`)는 사실로만 넘긴다 — 거르는 쪽인지는 걷기가 정한다(R3-5l ②, 측정 #22: `==`로 남기는 줄을 거름으로 셌다)."""
    out: list[tuple[int, str, str, str, str]] = []
    for i, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith("#"):
            continue
        for m in (*_FORWARD.finditer(line), *_REVERSED.finditer(line)):
            out.append((i, m.group("f1") or m.group("f2") or m.group("f3"), m.group("v"), m.group("op"), line.strip()))
    return out


def _str_list(node) -> tuple[str, ...]:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return (node.value,)
    if isinstance(node, (ast.List, ast.Tuple)) and node.elts and all(isinstance(e, ast.Constant) and isinstance(e.value, str) for e in node.elts):
        return tuple(e.value for e in node.elts)
    return ()


def merge_pairs(text: str) -> list[tuple[int, tuple[str, ...], tuple[str, ...], str, str, tuple[str, str] | None]]:
    """코드의 pandas 병합식 — `(줄, 왼쪽 키 필드들, 오른쪽 키 필드들, how, 본문, 이어진 호출)`. `x.merge(y, on=…)`·`pd.merge(x, y, on=…)`, `left_on`/`right_on`,
    `how`(없으면 inner). 키가 리터럴(문자열·문자열 목록)일 때만 — 변수면 모른다(실행이 아니라 사실만). R3-5g ④(사람 결정 10-20: P1-5 조인의 동결을 푼다,
    사내 병합식은 pandas merge). 이어진 호출은 병합식 결과에 바로 붙은 `.<이름>(…)` 중 문자열 인자가 꼭 하나인 것 — `(이름, 그 문자열)`, 없으면 None
    (R3-5h ②: 채움값 후보. 호출 이름은 정하지 않는다). 깨진 파일은 빈 목록."""
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return []
    lines = text.splitlines()
    chained: dict[int, tuple[str, str]] = {}
    for call in ast.walk(tree):
        if isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute) and isinstance(call.func.value, ast.Call):
            literals = [a.value for a in (*call.args, *(k.value for k in call.keywords)) if isinstance(a, ast.Constant) and isinstance(a.value, str)]
            if len(literals) == 1:
                chained[id(call.func.value)] = (call.func.attr, literals[0])
    out: list[tuple[int, tuple[str, ...], tuple[str, ...], str, str, tuple[str, str] | None]] = []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "merge"):
            continue
        kw = {k.arg: k.value for k in node.keywords if k.arg}
        on = _str_list(kw.get("on"))
        left, right = _str_list(kw.get("left_on")) or on, _str_list(kw.get("right_on")) or on
        if not left or not right or len(left) != len(right):
            continue
        how = kw["how"].value if isinstance(kw.get("how"), ast.Constant) and isinstance(kw["how"].value, str) else "inner"
        body = lines[node.lineno - 1].strip() if 0 < node.lineno <= len(lines) else ""
        out.append((node.lineno, left, right, how, body, chained.get(id(node))))
    return sorted(out)


def comparison_lines(text: str, field: str, value: str) -> list[tuple[int, str]]:
    return [(i, body) for i, f, v, _op, body in comparison_pairs(text) if f == field and v == value]


# ── R3-5z ㉟ — 병합 피연산자의 출처(재생 판 #45: 짝 세기가 키 필드 이름을 가진 첫 읽은 입력을 골라, 같은 이름 필드를 가진 다른 입력을 셌다) ──
# 병합 호출의 두 피연산자와 키를 만든 프레임을 범위 파일의 AST로 거슬러, 닿은 식의 줄에 있는 인덱스 읽기 자원 참조를 출처로 삼는다. 실행이 아니라 사실만 — 이름은 그
# 함수에서 그 줄 앞의 가장 가까운 대입(그 뒤 그 이름을 바꾸는 문장까지), 변환 호출은 받는 쪽과 위치 인자를 따라간다. 읽기 동사 호출(`redis.get(…)`)의 받는 쪽은 접속
# 객체이고 인자는 키라 출처가 아니다 — 키 자리로만 본다(자원 참조만 줍는다). 진입 메서드의 `redis`·`cfg` 인자가 받는 값 표지로 섞이면 걷기가 메시지 입력까지 후보로
# 더해 같은 이름 필드에서 여럿이 된다. 범위 안 호출 자리가 없거나 그 자리들이 출처를 못 대는 함수 인자는 "클래스가 받는 값"(`param:<함수>.<인자>`)이다.
_NA_ATTRS = frozenset(("nan", "NaN", "NA", "NaT"))
# 키 인자로 읽는 접속 객체의 동사 — `get`은 첫 인자가 문자열 리터럴이면 프레임·행·사전의 필드 읽기(`r.get("f")`·`doc.get("k", [])`)라 뺀다(그 줄에 자원
# 참조가 있으면 읽기). 그 밖의 읽기 동사(`query`·`select`·`count` …)는 프레임 메서드와 이름이 겹쳐 그 줄에 자원 참조가 있을 때만 읽기로 본다.
_CLIENT_VERBS = frozenset(("get", "mget", "hget", "hgetall", "lrange", "smembers", "xread", "scan", "find", "find_one", "aggregate", "poll", "consume"))
_DATA_KEYWORDS = frozenset(("left", "right", "data", "other", "objs"))
# 깊이는 걸음(이름·호출 들어가기·속성·호출 자리)으로 센다(R3-5z ㊲ — 사람 요청 12-09 3: <처리 클래스> → 파이프라인 → 기반 읽기의 긴 길이 식 중첩까지 세던 상한 24에 잘려
# 받는 값으로 떨어졌다). 그래도 잘리면 그 흐름은 출처 없이 `cut` — 받는 값을 더하지 않는다.
_TRACE_STEPS = 60000
_TRACE_HOPS = 150
# 생성자 인자는 들어오는 데이터가 아니다(R3-5z ㊲ 4) — 대문자 호출 중 프레임 라이브러리에서 온 이름(`pd.DataFrame`·`from pandas import DataFrame`)만 변환 호출이다.
_FRAME_LIBS = frozenset(("pandas", "polars", "numpy"))


class Flow(NamedTuple):
    origins: tuple[str, ...]                        # `<종류>:<이름>`(인덱스 읽기 자원) · `param:<함수>.<인자>`(클래스가 받는 값)
    lines: frozenset                                # 닿은 식의 자리 `(파일, 줄)` — 키를 만든 자리가 이 길에 있는가
    nulls: tuple[tuple[str, str, str, str], ...]    # 병합 전 NA로 바꾸기 `(열|"", value|regex, 리터럴, <파일>:L<n>)`
    cut: bool = False                               # 걸음·깊이 상한에 잘렸다 — 출처는 비운다(R3-5z ㊲)


def _is_na(node) -> bool:
    if isinstance(node, ast.Constant):
        return node.value is None
    if isinstance(node, ast.Attribute):
        return node.attr in _NA_ATTRS
    return (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "float" and len(node.args) == 1
            and isinstance(node.args[0], ast.Constant) and str(node.args[0].value).lower() == "nan")


def _column(node) -> str:
    return node.slice.value if isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Constant) and isinstance(node.slice.value, str) else ""


def na_rules(call) -> list[tuple[str, str, str]]:
    """`<x>.replace(…)`가 NA로 바꾸는 것 — `(열|"", value|regex, 리터럴)`(R3-5z ㉟ — 재생 판 #45 4: 원천의 공백은 코드의 바꾸기에 안 걸리는 값이라 상대의 없음 값과 짝이
    될 수 없었다). 값·값 목록 + NA, `{값: NA}`, `{열: {값: NA}}`, `regex=True`면 패턴, `regex=<패턴>`. 받는 쪽이 `<x>["<열>"]`이면 그 열 한정. NA는 `None`·
    `<모듈>.nan|NA|NaN|NaT`·`float("nan")`. 값이 NA가 아니거나 변수면 없음."""
    if not (isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute) and call.func.attr == "replace"):
        return []
    col = _column(call.func.value)
    kw = {k.arg: k.value for k in call.keywords if k.arg}
    flag = kw.get("regex")
    if isinstance(flag, ast.Constant) and isinstance(flag.value, str):
        value = call.args[0] if call.args else kw.get("value")
        return [(col, "regex", flag.value)] if value is not None and _is_na(value) else []
    kind = "regex" if isinstance(flag, ast.Constant) and flag.value is True else "value"
    to = call.args[0] if call.args else kw.get("to_replace")
    value = call.args[1] if len(call.args) > 1 else kw.get("value")
    if isinstance(to, ast.Dict) and value is None:
        out: list[tuple[str, str, str]] = []
        for k, v in zip(to.keys, to.values):
            if not (isinstance(k, ast.Constant) and isinstance(k.value, str)):
                continue
            if isinstance(v, ast.Dict):
                out += [(k.value, kind, kk.value) for kk, vv in zip(v.keys, v.values)
                        if isinstance(kk, ast.Constant) and isinstance(kk.value, str) and _is_na(vv)]
            elif _is_na(v):
                out.append((col, kind, k.value))
        return out
    if value is None or not _is_na(value):
        return []
    if isinstance(to, ast.Constant) and isinstance(to.value, str):
        return [(col, kind, to.value)]
    if isinstance(to, (ast.List, ast.Tuple)):
        return [(col, kind, e.value) for e in to.elts if isinstance(e, ast.Constant) and isinstance(e.value, str)]
    return []


def _own_nodes(fn):
    """함수 본문의 노드 — 안쪽 함수·클래스 정의 밑은 뺀다(그 이름은 그 안의 것이다)."""
    stack = list(ast.iter_child_nodes(fn))
    while stack:
        node = stack.pop()
        yield node
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            stack.extend(ast.iter_child_nodes(node))


def _bound_names(target) -> set[str]:
    return {n.id for n in ast.walk(target) if isinstance(n, ast.Name)}


def _params(fn) -> list[str]:
    a = fn.args
    return [p.arg for p in (*a.posonlyargs, *a.args, *a.kwonlyargs)]


_SETTING_ROOTS = frozenset(("cfg", "config", "conf", "settings"))


def _setting(node) -> bool:
    """식의 사슬(첨자·속성·호출 받는 쪽)에 설정 이름(`cfg`·`config`·`conf`·`settings`, `self.<그것>`)이 있는가."""
    while isinstance(node, (ast.Subscript, ast.Attribute, ast.Call)):
        if isinstance(node, ast.Attribute) and node.attr.lower() in _SETTING_ROOTS:
            return True
        node = node.func if isinstance(node, ast.Call) else node.value
    return isinstance(node, ast.Name) and node.id.lower() in _SETTING_ROOTS


def _base_name(node) -> str:
    while isinstance(node, (ast.Subscript, ast.Attribute)):
        node = node.value
    return node.id if isinstance(node, ast.Name) else ""


def _parse_all(texts: dict[str, str]) -> dict:
    trees = {}
    for path, text in texts.items():
        try:
            trees[path] = ast.parse(text)
        except (SyntaxError, ValueError):
            continue
    return trees


def _kwarg_of(fn) -> str | None:
    return fn.args.kwarg.arg if getattr(fn.args, "kwarg", None) is not None else None


def c3_order(cls, bases_of) -> list:
    """C3 선형화(파이썬 MRO) — `bases_of(c)`는 정의 차례의 부모들. 일관되지 않으면 남은 것을 깊이 우선 차례로 잇는다(던지지 않는다)."""
    memo: dict = {}

    def walk(c, trail):
        if c in memo:
            return memo[c]
        if c in trail:
            return [c]
        bases = list(bases_of(c))
        seqs = [list(walk(b, trail | {c})) for b in bases] + [bases]
        seqs = [s for s in seqs if s]
        out = [c]
        while seqs:
            head = next((s[0] for s in seqs if not any(s[0] in t[1:] for t in seqs)), None)
            if head is None:
                out += [x for s in seqs for x in s if x not in out]
                break
            out.append(head)
            seqs = [[x for x in s if x != head] for s in seqs]
            seqs = [s for s in seqs if s]
        memo[c] = list(dict.fromkeys(out))
        return memo[c]
    return walk(cls, frozenset())


class _Tracer:
    """범위 파일 안에서 프레임 식을 거슬러 간다. `reads`는 `(경로, 줄)` → 그 줄의 인덱스 읽기 자원 표지. 클래스는 `(경로, 정의 줄)`로 가리키고 `hier`는 그 MRO(C3) —
    없으면 범위 AST의 부모 이름으로 만든다. `start`는 추적을 시작한 클래스 — 그 MRO에 든 클래스의 메서드에서 `self`는 그 클래스다(R3-5z ㊲ 2)."""

    def __init__(self, trees: dict, reads: dict, *, hier: dict | None = None, start: tuple[str, int] | None = None):
        self.reads = reads
        self.parent: dict[int, ast.AST] = {}
        self.fn_of: dict[int, Any] = {}
        self.cls_of: dict[int, tuple[str, int]] = {}
        self.methods: dict[tuple[str, int], dict[str, Any]] = {}
        self.module_funcs: dict[str, list[tuple[str, Any]]] = {}
        self.self_calls: dict[str, list[tuple[str, ast.Call]]] = {}
        self.name_calls: dict[str, list[tuple[str, ast.Call]]] = {}
        self.attrs: dict[str, list[tuple[str, ast.AST, tuple[str, int] | None]]] = {}
        self.imports: dict[str, dict[str, str]] = {}
        self.modules: dict[str, set[str]] = {}
        classes: dict[tuple[str, int], ast.ClassDef] = {}
        for path, tree in trees.items():
            aliases: dict[str, str] = {}
            for n in ast.walk(tree):
                if isinstance(n, ast.Import):
                    aliases.update({(a.asname or a.name).split(".")[0]: a.name.split(".")[0] for a in n.names})
                elif isinstance(n, ast.ImportFrom):
                    aliases.update({a.asname or a.name: (n.module or "").split(".")[0] for a in n.names})
            self.imports[path], self.modules[path] = aliases, set(aliases)
            for node in ast.walk(tree):
                for child in ast.iter_child_nodes(node):
                    self.parent[id(child)] = node
                if isinstance(node, ast.ClassDef):
                    key = (path, node.lineno)
                    classes[key] = node
                    self.methods[key] = {}
                    for item in node.body:
                        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                            self.methods[key][item.name] = item
                            self.cls_of[id(item)] = key
                elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    for inner in _own_nodes(node):
                        self.fn_of[id(inner)] = node
                elif isinstance(node, ast.Call):
                    f = node.func
                    if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name) and f.value.id in ("self", "cls"):
                        self.self_calls.setdefault(f.attr, []).append((path, node))
                    elif isinstance(f, ast.Name):
                        self.name_calls.setdefault(f.id, []).append((path, node))
            for node in tree.body:
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    self.module_funcs.setdefault(node.name, []).append((path, node))
        for path, tree in trees.items():
            for node in ast.walk(tree):
                if isinstance(node, (ast.Assign, ast.AnnAssign)) and node.value is not None:
                    for t in (node.targets if isinstance(node, ast.Assign) else [node.target]):
                        if isinstance(t, ast.Attribute) and isinstance(t.value, ast.Name) and t.value.id == "self":
                            fn = self.fn_of.get(id(node))
                            self.attrs.setdefault(t.attr, []).append((path, node.value, self.cls_of.get(id(fn)) if fn is not None else None))
        if hier is None:
            by_name: dict[str, list[tuple[str, int]]] = {}
            for key, c in classes.items():
                by_name.setdefault(c.name, []).append(key)

            def bases_of(key):
                out = []
                for b in classes[key].bases if key in classes else []:
                    name = b.id if isinstance(b, ast.Name) else b.attr if isinstance(b, ast.Attribute) else ""
                    found = by_name.get(name, [])
                    pick = next((k for k in found if k[0] == key[0]), found[0] if found else None)
                    if pick is not None and pick != key:
                        out.append(pick)
                return out
            hier = {key: c3_order(key, bases_of) for key in classes}
        self.hier = hier
        self.start = start
        self.reset()

    def reset(self) -> None:
        self.steps, self.seen, self.origins, self.lines, self.nulls, self.cut = 0, set(), {}, set(), {}, False

    def flow(self) -> Flow:
        return Flow(() if self.cut else tuple(self.origins), frozenset(self.lines), tuple(self.nulls), self.cut)

    def _mro(self, key) -> list:
        return self.hier.get(key) or [key]

    def _runtime(self, key):
        """그 클래스의 메서드에서 `self`가 가리키는 클래스 — 시작 클래스의 MRO에 들면 시작 클래스, 아니면 그 클래스."""
        return self.start if self.start is not None and key in self._mro(self.start) else key

    def _self_method(self, node, name: str):
        """`self.<name>` — 그 자리를 품은 메서드의 클래스에서 `self`가 가리키는 클래스의 MRO로 푼 정의 `(경로, 함수)`. 클래스 밖이면 None."""
        fn = self.fn_of.get(id(node))
        key = self.cls_of.get(id(fn)) if fn is not None else None
        if key is None:
            return None
        for c in self._mro(self._runtime(key)):
            found = self.methods.get(c, {}).get(name)
            if found is not None:
                return c[0], found
        return None

    def _module_func(self, path: str, name: str):
        found = self.module_funcs.get(name, [])
        return next((f for f in found if f[0] == path), found[0] if found else None)

    def _sites(self, fn) -> list[tuple[str, ast.Call]]:
        """그 함수를 부르는 범위 안 자리 — 메서드면 `self.<이름>(…)` 중 MRO로 풀어 그 정의에 닿는 것만(R3-5z ㊲ 2), 모듈 함수면 `<이름>(…)`."""
        if id(fn) in self.cls_of:
            return [(p, c) for p, c in self.self_calls.get(fn.name, []) if (got := self._self_method(c, fn.name)) is not None and got[1] is fn]
        return list(self.name_calls.get(fn.name, []))

    def _constructor(self, path: str, f) -> bool:
        name = f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else ""
        if not name[:1].isupper():
            return False
        lib = self.imports.get(path, {}).get(f.value.id if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name) else name, "")
        return lib not in _FRAME_LIBS

    def _tokens(self, path: str, node) -> None:
        for ln in range(node.lineno, (node.end_lineno or node.lineno) + 1):
            for tok in self.reads.get((path, ln), ()):
                self.origins.setdefault(tok, None)

    def _over(self, depth: int) -> bool:
        if depth > _TRACE_HOPS or self.steps > _TRACE_STEPS:
            self.cut = True
            return True
        return False

    def expr(self, path: str, node, *, keys: bool = False, bind: dict | None = None, depth: int = 0) -> None:
        """식 하나. `keys`면 키 자리 — 그 줄들의 자원 참조만 줍고 받는 값·NA 바꾸기는 안 줍는다. 값 자리는 읽기 호출·설정 꼴 식에서만 자원 참조를 줍는다 — 참조는 줄
        단위라 식 전체로 주우면 한 줄 병합에서 다른 쪽 피연산자가 읽은 자원이 섞인다."""
        self.steps += 1
        if node is None or self._over(depth):
            return
        for ln in range(node.lineno, (node.end_lineno or node.lineno) + 1):
            self.lines.add((path, ln))
        if keys:
            self._tokens(path, node)
        bound: set[str] = set()
        for n in ast.walk(node):
            if isinstance(n, ast.comprehension):
                bound |= _bound_names(n.target)
            elif isinstance(n, ast.Lambda):
                bound |= set(_params(n))
        self._walk(path, node, keys, bind or {}, depth, bound)

    def _kwarg_key(self, node) -> str | None:
        """`<kwargs>["<이름>"]`·`<kwargs>.get("<이름>", …)`의 이름 — `<kwargs>`가 그 함수의 `**` 매개변수일 때만."""
        if isinstance(node, ast.Subscript):
            base, key = node.value, _column(node)
        elif (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "get" and node.args
              and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str)):
            base, key = node.func.value, node.args[0].value
        else:
            return None
        fn = self.fn_of.get(id(node))
        return key if key and isinstance(base, ast.Name) and fn is not None and _kwarg_of(fn) == base.id else None

    def _walk(self, path, node, keys, bind, depth, bound) -> None:
        if not keys and isinstance(node, (ast.Subscript, ast.Attribute, ast.Call)) and _setting(node):
            # 설정 꼴 식(`cfg["redis_key"][…]`·`self.config.get(…)`) — 자원 이름을 고르는 키 자리다. 읽기 동사 없이 넘겨도(`load_rows(cfg[…])`) 그 참조가 출처다.
            self._tokens(path, node)
            keys = True
        if (key := self._kwarg_key(node)) is not None:
            self._kwarg(path, self.fn_of.get(id(node)), key, keys=keys, bind=bind, depth=depth)
            return
        if isinstance(node, ast.Name):
            if isinstance(node.ctx, ast.Load) and node.id not in bound and node.id not in ("self", "cls") and node.id not in self.modules.get(path, ()):
                # 설정 이름 자체(`cfg`)는 받는 값이 아니다 — 키 자리로 본다(R3-5z ㊲ 4).
                self.name(path, self.fn_of.get(id(node)), node.id, node.lineno, keys=keys or node.id.lower() in _SETTING_ROOTS, bind=bind, depth=depth)
            return
        if isinstance(node, ast.JoinedStr):
            keys = True
        if isinstance(node, ast.Dict):
            # 딕셔너리 리터럴의 키는 필드 이름 자리 — 값만 데이터다(R3-5z ㊲ 4).
            for k in node.keys:
                if k is not None:
                    self._walk(path, k, True, bind, depth, bound)
            for v in node.values:
                self._walk(path, v, keys, bind, depth, bound)
            return
        if isinstance(node, ast.Subscript):
            self._walk(path, node.value, keys, bind, depth, bound)
            self._walk(path, node.slice, True, bind, depth, bound)
            return
        if isinstance(node, ast.Attribute):
            up = self.parent.get(id(node))
            if isinstance(node.value, ast.Name) and node.value.id == "self" and not (isinstance(up, ast.Call) and up.func is node):
                self._attr(path, node, keys, depth)
                return
            self._walk(path, node.value, keys, bind, depth, bound)
            return
        if isinstance(node, ast.Call):
            self._call(path, node, keys, bind, depth, bound)
            return
        for child in ast.iter_child_nodes(node):
            self._walk(path, child, keys, bind, depth, bound)

    def _attr(self, path: str, node, keys: bool, depth: int) -> None:
        """`self.<속성>` — 그 자리의 `self`가 가리키는 클래스의 MRO에 든 클래스에서 한 대입만(R3-5z ㊲ 2)."""
        fn = self.fn_of.get(id(node))
        key = self.cls_of.get(id(fn)) if fn is not None else None
        mro = set(self._mro(self._runtime(key))) if key is not None else None
        seen = ("attr", node.attr, keys, tuple(sorted(mro)) if mro else None)
        if seen in self.seen:
            return
        self.seen.add(seen)
        for p2, value, owner in self.attrs.get(node.attr, []):
            if mro is None or owner is None or owner in mro:
                self.expr(p2, value, keys=keys, depth=depth + 1)

    def _call(self, path, call, keys, bind, depth, bound) -> None:
        f = call.func
        if not keys:
            for rule in na_rules(call):
                self.nulls.setdefault((*rule, f"{path}:L{call.lineno}"), None)
        if self._constructor(path, f):
            # 생성자 인자는 들어오는 데이터가 아니다 — 키 자리로만 본다(R3-5z ㊲ 4).
            for a in (*call.args, *(k.value for k in call.keywords)):
                self._walk(path, a.value if isinstance(a, ast.Starred) else a, True, bind, depth, bound)
            return
        if isinstance(f, ast.Attribute):
            verb, recv = f.attr, f.value
            read_line = any(self.reads.get((path, ln)) for ln in range(call.lineno, (call.end_lineno or call.lineno) + 1))
            literal = bool(call.args) and isinstance(call.args[0], ast.Constant) and isinstance(call.args[0].value, str)
            if verb in flowgraph.READ_VERBS and read_line or verb in _CLIENT_VERBS and not (verb == "get" and literal):
                self._tokens(path, call)
                for a in (*call.args, *(k.value for k in call.keywords)):
                    self._walk(path, a, True, bind, depth, bound)
                return
            if isinstance(recv, ast.Name) and recv.id in ("self", "cls"):
                target = self._self_method(call, verb)
                if target is not None:
                    self._enter(path, call, target, keys, bind, depth)
                    return
            elif isinstance(recv, ast.Name) and recv.id in self.modules.get(path, ()):
                recv = None                                                  # `pd.DataFrame(…)`·`json.loads(…)` — 모듈 이름은 출처가 아니다
            if recv is not None:
                self._walk(path, recv, keys, bind, depth, bound)
        elif isinstance(f, ast.Name):
            target = self._module_func(path, f.id) if f.id not in bound else None
            if target is not None:
                self._enter(path, call, target, keys, bind, depth)
                return
        else:
            self._walk(path, f, keys, bind, depth, bound)
        for a in call.args:
            self._walk(path, a.value if isinstance(a, ast.Starred) else a, keys, bind, depth, bound)
        for k in call.keywords:
            # 키워드는 설정 자리(`on=`·`columns=`·`format(line=…)`) — 자원 참조만 줍는다. 데이터 키워드(`left=`·`right=`·`data=`·`other=`·`objs=`)만 값이다.
            self._walk(path, k.value, keys or k.arg not in _DATA_KEYWORDS, bind, depth, bound)

    def _enter(self, path, call, target, keys, bind, depth) -> None:
        """`self.<메서드>(…)`·같은 범위 함수 — 그 return 식들을 인자를 이어서 따라간다. 이름 없는 키워드는 그 함수의 `**` 매개변수로, `**<사전>` 펼침은 그 사전으로 잇는다."""
        p2, fn = target
        params = _params(fn)
        if params[:1] in (["self"], ["cls"]):
            params = params[1:]
        kw = _kwarg_of(fn)
        given: dict = {}
        for i, a in enumerate(call.args):
            if isinstance(a, ast.Starred):
                break
            if i < len(params):
                given[(id(fn), params[i])] = (path, a, bind)
        for k in call.keywords:
            if k.arg is None:
                given[(id(fn), "**")] = (path, k.value, bind)
            elif k.arg in params:
                given[(id(fn), k.arg)] = (path, k.value, bind)
            elif kw is not None:
                given[(id(fn), "**" + k.arg)] = (path, k.value, bind)
        memo = ("enter", id(call), keys, tuple(sorted((k[1], id(v[1])) for k, v in bind.items())))
        if memo in self.seen:
            return
        self.seen.add(memo)
        for node in _own_nodes(fn):
            if isinstance(node, ast.Return) and node.value is not None:
                self.expr(p2, node.value, keys=keys, bind=given, depth=depth + 1)

    def _assigned(self, fn, name: str, before: int):
        """그 함수에서 그 줄 앞의 가장 가까운 대입 `(줄, 값)` — for·with·`:=`도. 없으면 None."""
        latest = None
        for node in _own_nodes(fn):
            line = getattr(node, "lineno", 0)
            if not line or line >= before:
                continue
            value = None
            if isinstance(node, ast.Assign) and any(name in _bound_names(t) for t in node.targets if isinstance(t, (ast.Name, ast.Tuple, ast.List))):
                value = node.value
            elif isinstance(node, (ast.AnnAssign, ast.AugAssign, ast.NamedExpr)) and isinstance(node.target, ast.Name) and node.target.id == name:
                value = node.value
            elif isinstance(node, (ast.For, ast.AsyncFor)) and name in _bound_names(node.target):
                value = node.iter
            elif isinstance(node, (ast.With, ast.AsyncWith)):
                value = next((i.context_expr for i in node.items if i.optional_vars is not None and name in _bound_names(i.optional_vars)), None)
            if value is not None and (latest is None or line >= latest[0]):
                latest = (line, value)
        return latest

    def name(self, path: str, fn, name: str, before: int, *, keys: bool, bind: dict, depth: int) -> None:
        """이름 하나 — 그 함수에서 그 줄 앞의 가장 가까운 대입(그 뒤 그 이름을 바꾸는 문장까지), 없으면 함수 인자(이은 호출의 인자 → MRO로 거른 호출 자리 → 받는 값).
        `__init__`의 매개변수는 들어오는 데이터가 아니다(R3-5z ㊲ 4)."""
        if fn is None or self._over(depth):
            return
        key = (path, id(fn), name, before, keys, id(bind.get((id(fn), name), (None, None))[1]))
        if key in self.seen:
            return
        self.seen.add(key)
        latest = self._assigned(fn, name, before)
        if latest is not None:
            self.expr(path, latest[1], keys=keys, bind=bind, depth=depth + 1)
            self._changes(path, fn, name, latest[0], before, keys, bind, depth)
            return
        params = _params(fn)
        if name not in params or fn.name == "__init__":
            return
        if (id(fn), name) in bind:
            p0, arg, outer = bind[(id(fn), name)]
            self.expr(p0, arg, keys=keys, bind=outer, depth=depth + 1)
            return
        if (id(fn), "**") in bind:
            p0, spread, outer = bind[(id(fn), "**")]
            self._spread(p0, spread, name, keys=keys, bind=outer, depth=depth + 1)
            return
        at = params.index(name) - (1 if params[:1] in (["self"], ["cls"]) else 0)
        had, was_cut = len(self.origins), self.cut
        for p0, call in self._sites(fn):
            arg = next((k.value for k in call.keywords if k.arg == name), None)
            if arg is None and 0 <= at < len(call.args) and not any(isinstance(a, ast.Starred) for a in call.args[:at + 1]):
                arg = call.args[at]
            if arg is not None:
                self.expr(p0, arg, keys=keys, depth=depth + 1)
            else:
                for k in call.keywords:
                    if k.arg is None:
                        self._spread(p0, k.value, name, keys=keys, bind={}, depth=depth + 1)
        # 호출 자리가 출처를 못 대면 받는 값 — 상한에 잘려 못 댄 것은 아니다(R3-5z ㊲ 3)
        if len(self.origins) == had and not keys and not (self.cut and not was_cut):
            self.origins.setdefault(f"param:{fn.name}.{name}", None)

    def _kwarg(self, path: str, fn, key: str, *, keys: bool, bind: dict, depth: int) -> None:
        """`**` 매개변수의 키 — 이은 호출의 같은 이름 키워드(또는 `**<사전>` 펼침), 없으면 MRO로 거른 호출 자리의 같은 이름 키워드. 부르는 자리가 없을 때만 받는 값
        (R3-5z ㊲ 1 — 매개변수로 안 보여 끊기고, 펼침 자리에서 인자 짝을 못 지어 받는 값으로 떨어졌다)."""
        if fn is None or self._over(depth):
            return
        memo = ("**", id(fn), key, keys, id(bind.get((id(fn), "**" + key), bind.get((id(fn), "**"), (None, None)))[1]))
        if memo in self.seen:
            return
        self.seen.add(memo)
        if (id(fn), "**" + key) in bind:
            p0, arg, outer = bind[(id(fn), "**" + key)]
            self.expr(p0, arg, keys=keys, bind=outer, depth=depth + 1)
            return
        if (id(fn), "**") in bind:
            p0, spread, outer = bind[(id(fn), "**")]
            self._spread(p0, spread, key, keys=keys, bind=outer, depth=depth + 1)
            return
        sites = self._sites(fn)
        for p0, call in sites:
            arg = next((k.value for k in call.keywords if k.arg == key), None)
            if arg is not None:
                self.expr(p0, arg, keys=keys, depth=depth + 1)
                continue
            for k in call.keywords:
                if k.arg is None:
                    self._spread(p0, k.value, key, keys=keys, bind={}, depth=depth + 1)
        if not sites and not keys:
            self.origins.setdefault(f"param:{fn.name}.**{key}", None)

    def _spread(self, path: str, node, key: str, *, keys: bool, bind: dict, depth: int) -> None:
        """`**<식>` 펼침에서 그 키의 값 — 사전 리터럴·`dict(…)`의 그 키, 부른 쪽의 `**` 매개변수면 그 함수의 그 키, 이름이면 그 대입."""
        if self._over(depth):
            return
        if isinstance(node, ast.Dict):
            for k, v in zip(node.keys, node.values):
                if k is None:
                    self._spread(path, v, key, keys=keys, bind=bind, depth=depth + 1)
                elif isinstance(k, ast.Constant) and k.value == key:
                    self.expr(path, v, keys=keys, bind=bind, depth=depth + 1)
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "dict":
            for k in node.keywords:
                if k.arg == key:
                    self.expr(path, k.value, keys=keys, bind=bind, depth=depth + 1)
                elif k.arg is None:
                    self._spread(path, k.value, key, keys=keys, bind=bind, depth=depth + 1)
        elif isinstance(node, ast.Name):
            fn = self.fn_of.get(id(node))
            if fn is not None and _kwarg_of(fn) == node.id:
                self._kwarg(path, fn, key, keys=keys, bind=bind, depth=depth + 1)
            elif fn is not None and (latest := self._assigned(fn, node.id, node.lineno)) is not None:
                self._spread(path, latest[1], key, keys=keys, bind=bind, depth=depth + 1)

    def _changes(self, path, fn, name, after: int, before: int, keys, bind, depth) -> None:
        """대입과 쓰는 줄 사이에서 그 이름을 바꾸는 문장 — `x[…] = v`·`x.<속성> = v`·`x.append(v)`·`x[…].replace(…, inplace=True)`."""
        for node in _own_nodes(fn):
            if not (after < getattr(node, "lineno", 0) < before):
                continue
            if isinstance(node, ast.Assign):
                if any(isinstance(t, (ast.Subscript, ast.Attribute)) and _base_name(t) == name for t in node.targets):
                    self.expr(path, node.value, keys=keys, bind=bind, depth=depth + 1)
            elif isinstance(node, ast.Expr) and isinstance(node.value, ast.Call) and isinstance(node.value.func, ast.Attribute) \
                    and _base_name(node.value.func.value) == name:
                call = node.value
                if call.func.attr in ("append", "extend", "insert", "update"):
                    for a in call.args:
                        self.expr(path, a, keys=keys, bind=bind, depth=depth + 1)
                elif not keys and any(k.arg == "inplace" and isinstance(k.value, ast.Constant) and k.value.value is True for k in call.keywords):
                    for rule in na_rules(call):
                        self.nulls.setdefault((*rule, f"{path}:L{call.lineno}"), None)

    def frame_at(self, path: str, node) -> None:
        """키를 만든 자리의 프레임 식 — 컴프리헨션·for 변수면 그 반복 대상, lambda 인자면 그 lambda를 받는 호출의 받는 쪽."""
        if not isinstance(node, ast.Name):
            self.expr(path, node)
            return
        up = self.parent.get(id(node))
        while up is not None and not isinstance(up, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Module)):
            if isinstance(up, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
                gen = next((g for g in up.generators if node.id in _bound_names(g.target)), None)
                if gen is not None:
                    self.expr(path, gen.iter)
                    return
            if isinstance(up, ast.Lambda) and node.id in _params(up):
                holder = self.parent.get(id(up))
                if isinstance(holder, ast.Call) and isinstance(holder.func, ast.Attribute):
                    self.expr(path, holder.func.value)
                return
            up = self.parent.get(id(up))
        self.name(path, self.fn_of.get(id(node)), node.id, node.lineno, keys=False, bind={}, depth=0)

    def run(self, step) -> Flow:
        """한 흐름 — 파이썬 재귀 한도에 닿아도 던지지 않고 잘림으로 둔다."""
        self.reset()
        try:
            step()
        except RecursionError:
            self.cut = True
        return self.flow()


def _merge_operands(call, modules: set[str]):
    """병합 호출의 `(왼쪽 식, 오른쪽 식)` — `x.merge(y)`는 x·y, `pd.merge(x, y)`(받는 쪽이 모듈 이름)는 첫 두 인자, 키워드 `left=`·`right=`도."""
    kw = {k.arg: k.value for k in call.keywords if k.arg}
    recv = call.func.value
    if isinstance(recv, ast.Name) and recv.id in modules:
        return kw.get("left", call.args[0] if call.args else None), kw.get("right", call.args[1] if len(call.args) > 1 else None)
    return recv, kw.get("right", call.args[0] if call.args else None)


def _with_flows(m: MergeHit, flows: dict, by_source: dict, made: list[tuple[str, str, str, int]]) -> MergeHit:
    """병합식에 쪽마다 출처·NA 바꾸기·잘림, 그 쪽 피연산자의 길에 있는 키를 만든 자리와 그 프레임의 출처·쪽을 싣는다(R3-5z ㉟·㊲). 키 이름이 두 쪽에 같으면 그 자리가 길에
    있는 피연산자, 둘 다면 그 프레임의 출처가 든 피연산자 쪽이다(㊲ 5 — 걷기가 늘 왼쪽으로 보아 오른쪽에서 만든 키의 상대가 자기 자신이 됐다)."""
    empty = Flow((), frozenset(), ())
    left, right = flows.get((m.path, m.line), (empty, empty))
    sources, sides = [], {}
    for s in made:
        col = s[0]
        on = [side for side, keys, flow in (("left", m.left, left), ("right", m.right, right)) if col in keys and (s[2], s[3]) in flow.lines]
        if not on:
            continue
        if len(on) > 1:
            mine = set(by_source.get((col, s[2], s[3]), empty).origins)
            picked = [side for side in on if mine & set((left if side == "left" else right).origins)]
            on = picked if len(picked) == 1 else on[:1]
        sources.append(s)
        sides[col] = on[0]
    cut = [side for side, flow in (("left", left), ("right", right)) if flow.cut]
    cut += [s[0] for s in sources if by_source.get((s[0], s[2], s[3]), empty).cut]
    return m.model_copy(update={"sources": sources, "left_from": list(left.origins), "right_from": list(right.origins),
                                "source_from": {s[0]: list(by_source.get((s[0], s[2], s[3]), empty).origins) for s in sources},
                                "source_side": sides, "cut": cut,
                                "nulls": [("left", *n) for n in left.nulls] + [("right", *n) for n in right.nulls]})


def _deep():
    """추적 동안만 파이썬 재귀 한도를 올린다 — 걸음 상한(`_TRACE_HOPS`) 안의 긴 길이 한도에 먼저 닿지 않게. 돌려놓을 값을 돌려준다."""
    old = sys.getrecursionlimit()
    sys.setrecursionlimit(max(old, 10000))
    return old


def merge_flows(texts: dict[str, str], reads: dict, within: list[str], *, hier: dict | None = None,
                start: tuple[str, int] | None = None) -> dict[tuple[str, int], tuple[Flow, Flow]]:
    """`within` 파일의 병합 호출마다 `(파일, 줄) → (왼쪽 흐름, 오른쪽 흐름)`(R3-5z ㉟). `merge_pairs`와 같은 호출(리터럴 키)만, 한 줄에 첫 것. 따라가는 범위는 `texts`
    전부. `hier`·`start`는 클래스 MRO와 추적을 시작한 클래스(R3-5z ㊲ 2). 깨진 파일은 없음 — 던지지 않는다."""
    trees = _parse_all(texts)
    tracer = _Tracer(trees, reads, hier=hier, start=start)
    out: dict[tuple[str, int], tuple[Flow, Flow]] = {}
    old = _deep()
    try:
        for path in within:
            if path not in trees:
                continue
            lines = {i for i, *_ in merge_pairs(texts[path])}
            for call in ast.walk(trees[path]):
                if not (isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute) and call.func.attr == "merge" and call.lineno in lines):
                    continue
                sides = [tracer.run(lambda operand=operand: tracer.expr(path, operand)) for operand in _merge_operands(call, tracer.modules.get(path, set()))]
                out.setdefault((path, call.lineno), (sides[0], sides[1]))
    finally:
        sys.setrecursionlimit(old)
    return out


def source_flows(texts: dict[str, str], reads: dict, made: list[tuple[str, str, str, int]], *, hier: dict | None = None,
                 start: tuple[str, int] | None = None) -> dict[tuple[str, str, int], Flow]:
    """키를 만든 자리 `(열, 입력 필드, 파일, 줄)`마다 그 필드를 읽는 프레임(`<프레임>.get("<필드>")`·`<프레임>["<필드>"]`의 `<프레임>`)의 흐름 — `(열, 파일, 줄) → 흐름`
    (R3-5z ㉟ — 재생 판 #45 2). 자리를 못 찾으면 빈 흐름."""
    trees = _parse_all(texts)
    tracer = _Tracer(trees, reads, hier=hier, start=start)
    out: dict[tuple[str, str, int], Flow] = {}
    old = _deep()
    try:
        for col, field, path, line in made:
            node = None
            for n in (ast.walk(trees[path]) if path in trees else ()):
                if getattr(n, "lineno", None) != line:
                    continue
                if isinstance(n, ast.Subscript) and _column(n) == field:
                    node = n.value
                elif (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "get" and n.args
                      and isinstance(n.args[0], ast.Constant) and n.args[0].value == field):
                    node = n.func.value
                if node is not None:
                    break
            out[(col, path, line)] = tracer.run(lambda node=node, path=path: tracer.frame_at(path, node) if node is not None else None)
    finally:
        sys.setrecursionlimit(old)
    return out


# ── R3-5z ⑬ — 메시지 필드로 잇기(측정 #34 재생 걷기: 받는 쪽이 키를 config로 선언하지 않고 메시지가 실은 이름으로 쓴다) ──
# 토픽 동사의 `key=`는 Kafka 메시지 키다 — 저장소 키가 아니다. 첫 위치 인자가 키인 것은 키-값 저장소 꼴 동사만(컬렉션 동사의 첫 인자는 문서·조건이다).
_TOPIC_VERBS = frozenset(("send", "produce", "publish", "emit"))
_KEY_FIRST = frozenset(("set", "hset", "lpush", "rpush", "xadd", "expire", "incr", "save"))
_SETTING_WORD = re.compile(r"config|cfg|settings", re.IGNORECASE)


def _callee(func) -> str:
    return func.attr if isinstance(func, ast.Attribute) else func.id if isinstance(func, ast.Name) else ""


def _message_field(node, outside: set[str]) -> str | None:
    """`<변수>.<필드>`·`<변수>["<필드>"]`·`<변수>.get("<필드>")` → 필드. 변수가 self·cls·설정 꼴·import한 이름·대문자로 시작하는 이름(클래스·열거)이거나 필드가 전부
    대문자면 메시지가 아니다 — 상수 자리(`Keys.SUMMARY`)와 설정 값이다."""
    if isinstance(node, ast.Attribute):
        base, name = node.value, node.attr
        if name.isupper():
            return None
    elif isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Constant) and isinstance(node.slice.value, str):
        base, name = node.value, node.slice.value
    elif (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "get" and node.args
          and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str)):
        base, name = node.func.value, node.args[0].value
    else:
        return None
    parts = []
    while isinstance(base, ast.Attribute):
        parts.append(base.attr)
        base = base.value
    if not isinstance(base, ast.Name):
        return None
    root = base.id
    if root in ("self", "cls") or root in outside or root[:1].isupper() or any(_SETTING_WORD.search(p) for p in (root, *parts)):
        return None
    return name


def message_key_lines(text: str) -> list[tuple[int, str, str]]:
    """쓰기 동사 호출의 키 인자(키워드 `key`, 없으면 키-값 동사의 첫 위치 인자)가 메시지 필드인 줄 → `(줄, 필드, 줄 본문)`(R3-5z ⑬). 같은 함수에서 메시지 필드를
    한 번만 받은 변수도 그 필드다(한 단계 — 두 번 받으면 어느 값인지 모른다). 함수 밖 줄은 안 본다. 못 읽는 파일은 없음 — 던지지 않는다."""
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return []
    outside = {(a.asname or a.name).split(".")[0] for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names}
    lines = text.splitlines()
    found: dict[tuple[int, str], str] = {}
    for fn in (n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))):
        given = _assigned(fn)
        for call in (n for n in ast.walk(fn) if isinstance(n, ast.Call)):
            verb = _callee(call.func)
            if verb not in flowgraph.WRITE_VERBS or verb in _TOPIC_VERBS:
                continue
            arg = next((k.value for k in call.keywords if k.arg == "key"), None)
            if arg is None and verb in _KEY_FIRST and call.args:
                arg = call.args[0]
            if isinstance(arg, ast.Name) and len(given.get(arg.id, ())) == 1:
                arg = given[arg.id][0]
            field = _message_field(arg, outside) if arg is not None else None
            if field and (call.lineno, field) not in found:
                found[(call.lineno, field)] = lines[call.lineno - 1].strip() if 0 < call.lineno <= len(lines) else ""
    return [(line, field, body) for (line, field), body in sorted(found.items())]


def filled_fields(text: str, field: str) -> list[tuple[int, int, str]]:
    """생성자 호출(이름이 대문자로 시작)이 키워드 `<필드>=`로 채우는 자리 → `(인자 줄, 값의 끝 줄, 줄 본문)`(R3-5z ⑬ — 쓴 쪽 명령이 그 필드를 싣는가). 소문자
    호출(`dict(…)`·함수)은 명령이 아니다. 못 읽는 파일은 없음."""
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return []
    lines = text.splitlines()
    out = []
    for call in (n for n in ast.walk(tree) if isinstance(n, ast.Call)):
        if not _callee(call.func)[:1].isupper():
            continue
        for k in call.keywords:
            if k.arg == field:
                body = lines[k.lineno - 1].strip() if 0 < k.lineno <= len(lines) else ""
                out.append((k.lineno, k.value.end_lineno or k.lineno, body))
    return sorted(out)


def _assigned(fn) -> dict[str, list]:
    """함수 안에서 이름 하나에 대입한 식들 — `이름 → [식, …]`(한 단계 잇기용: 한 번만 받았을 때만 그 식이다)."""
    given: dict[str, list] = {}
    for n in ast.walk(fn):
        if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name):
            given.setdefault(n.targets[0].id, []).append(n.value)
        elif isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name) and n.value is not None:
            given.setdefault(n.target.id, []).append(n.value)
    return given


def _spread_target(expr) -> tuple:
    """`**` 뒤 식이 가리키는 곳 — `("self", 이름)`(`self.<메서드>()`·`self.<프로퍼티>`), `("class", 클래스, 메서드)`(`<클래스>(…).<메서드>()`), 그 밖은 `()`."""
    if isinstance(expr, ast.Call):
        f = expr.func
        if isinstance(f, ast.Attribute):
            if isinstance(f.value, ast.Name) and f.value.id == "self":
                return ("self", f.attr)
            if isinstance(f.value, ast.Call) and _callee(f.value.func)[:1].isupper():
                return ("class", _callee(f.value.func), f.attr)
        return ()
    if isinstance(expr, ast.Attribute) and isinstance(expr.value, ast.Name) and expr.value.id == "self":
        return ("self", expr.attr)
    return ()


def unpacked_calls(text: str) -> list[tuple[int, tuple]]:
    """생성자 호출(이름이 대문자로 시작)의 `**<식>` 펼침 → `(줄, 가리키는 곳)`(R3-5z ⑯ — 측정 #34 2: 쓴 쪽 명령 28건이 `<명령 DTO>(topic=…, **<식>)`라 키워드 인자
    이름으로는 못 찾았다). 가리키는 곳은 `_spread_target` — 그 식을 같은 함수에서 한 번만 받은 변수도 같다. 매개변수·`dict(…)`·다른 객체의 메서드는 `()`(못 따라간다).
    함수 밖 줄은 안 본다. 못 읽는 파일은 없음."""
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return []
    found: dict[int, tuple] = {}
    for fn in (n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))):
        given = _assigned(fn)
        for call in (n for n in ast.walk(fn) if isinstance(n, ast.Call)):
            if not _callee(call.func)[:1].isupper():
                continue
            for k in call.keywords:
                if k.arg is not None:
                    continue
                expr = k.value
                if isinstance(expr, ast.Name) and len(given.get(expr.id, ())) == 1:
                    expr = given[expr.id][0]
                found.setdefault(k.value.lineno, _spread_target(expr))
    return sorted(found.items())


def returned_dicts(text: str, line: int) -> list[dict[str, tuple[int, int]]] | None:
    """그 줄(정의 줄 또는 데코레이터 줄)에서 시작하는 함수의 `return {…}` 딕셔너리 리터럴마다 `{키: (키 줄, 값의 끝 줄)}`, 줄 차례(R3-5z ⑯). 함수를 못 찾으면 None,
    딕셔너리 리터럴을 안 돌려주면 빈 목록 — 둘 다 "못 따라감"이다."""
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return None
    fn = next((n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
               and (n.lineno == line or any(d.lineno == line for d in n.decorator_list))), None)
    if fn is None:
        return None
    returns = sorted((r for r in ast.walk(fn) if isinstance(r, ast.Return) and isinstance(r.value, ast.Dict)), key=lambda r: r.lineno)
    return [{k.value: (k.lineno, v.end_lineno or v.lineno) for k, v in zip(r.value.keys, r.value.values)
             if isinstance(k, ast.Constant) and isinstance(k.value, str)} for r in returns]


def key_sources(text: str) -> list[tuple[str, str, int]]:
    """입력 필드로 만든 열 — `(열, 입력 필드, 줄)`(R3-5z ⑱ — 측정 #34 4: 작업자 처리기는 병합 키 `<병합 키>`를 같은 클래스에서 `"<병합 키>": df.get("<입력 필드>")`로
    만든다). 딕셔너리 리터럴의 `"<열>": <식>.get("<필드>")`·`<식>["<필드>"]`, 그리고 `<식>["<열>"] = <식>.get("<필드>")`·`<식>["<필드>"]`. 못 읽는 파일은 없음."""
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return []

    def field_of(node) -> str | None:
        if isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Constant) and isinstance(node.slice.value, str):
            return node.slice.value
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "get" and node.args
                and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str)):
            return node.args[0].value
        return None

    out: dict[tuple[str, str, int], None] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Dict):
            for k, v in zip(node.keys, node.values):
                f = field_of(v)
                if isinstance(k, ast.Constant) and isinstance(k.value, str) and f is not None:
                    out[(k.value, f, k.lineno)] = None
        elif isinstance(node, ast.Assign) and len(node.targets) == 1:
            t, f = node.targets[0], field_of(node.value)
            if f is not None and isinstance(t, ast.Subscript) and isinstance(t.slice, ast.Constant) and isinstance(t.slice.value, str):
                out[(t.slice.value, f, node.lineno)] = None
    return sorted(out, key=lambda x: (x[2], x[0]))


def column_renames(text: str) -> list[tuple[str, int]]:
    """컬럼 이름 변환 `<x>.columns = [F(v) for v in <x>.columns]` → `(F, 줄)`(R3-5z ⑳ — 측정 #35 후속 1: 워커 처리기가 정규화 함수에서 camel → snake로 바꾼 뒤 snake 이름을
    읽는다). F는 맨이름 또는 `<모듈>.<이름>` — 어디 정의됐는지는 부르는 쪽이 푼다. 두 `<x>`가 같은 식일 때만. 못 읽는 파일은 없음."""
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return []
    out: list[tuple[str, int]] = []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Attribute)
                and node.targets[0].attr == "columns" and isinstance(node.value, ast.ListComp) and len(node.value.generators) == 1):
            continue
        gen, elt = node.value.generators[0], node.value.elt
        if not (isinstance(gen.iter, ast.Attribute) and gen.iter.attr == "columns" and ast.dump(gen.iter.value) == ast.dump(node.targets[0].value)
                and isinstance(gen.target, ast.Name) and not gen.ifs and isinstance(elt, ast.Call) and len(elt.args) == 1 and not elt.keywords
                and isinstance(elt.args[0], ast.Name) and elt.args[0].id == gen.target.id):
            continue
        f = elt.func
        if isinstance(f, ast.Name):
            out.append((f.id, node.lineno))
        elif isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name):
            out.append((f"{f.value.id}.{f.attr}", node.lineno))
    return sorted(out, key=lambda x: x[1])


def rename_steps(text: str, name: str) -> list[tuple[str, ...]] | None:
    """모듈 수준 함수 `name`(인자 하나)의 본문이 `re.sub(<리터럴>, <리터럴>, …)` 단계와 `.lower()`로만 이뤄졌으면 그 단계들 `[("sub", 패턴, 바꿈) | ("lower",)]`, 아니면 None
    (R3-5z ⑳). 문장은 이름 하나에 대입과 return뿐이고(앞 문서 문자열은 된다), 식은 인자·앞서 대입한 이름에 그 둘을 겹친 것뿐이다 — 그 밖이 하나라도 있으면 이름 변환으로
    안 쓴다(평가자 결정: 그 모양일 때만). 패턴이 정규식으로 안 읽히면 None."""
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return None
    fn = next((n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name), None)
    if fn is None or len(fn.args.args) != 1 or fn.args.vararg or fn.args.kwarg or fn.args.kwonlyargs or fn.args.posonlyargs:
        return None
    env: dict[str, list[tuple[str, ...]]] = {fn.args.args[0].arg: []}

    def flat(e) -> list[tuple[str, ...]] | None:
        if isinstance(e, ast.Name):
            return list(env[e.id]) if e.id in env else None
        if isinstance(e, ast.Call) and isinstance(e.func, ast.Attribute):
            f = e.func
            if (isinstance(f.value, ast.Name) and f.value.id == "re" and f.attr == "sub" and len(e.args) == 3 and not e.keywords
                    and all(isinstance(a, ast.Constant) and isinstance(a.value, str) for a in e.args[:2])):
                inner = flat(e.args[2])
                return None if inner is None else inner + [("sub", e.args[0].value, e.args[1].value)]
            if f.attr == "lower" and not e.args and not e.keywords:
                inner = flat(f.value)
                return None if inner is None else inner + [("lower",)]
        return None

    body = fn.body[1:] if fn.body and isinstance(fn.body[0], ast.Expr) and isinstance(fn.body[0].value, ast.Constant) else fn.body
    for st in body:
        if isinstance(st, ast.Assign) and len(st.targets) == 1 and isinstance(st.targets[0], ast.Name):
            steps = flat(st.value)
            if steps is None:
                return None
            env[st.targets[0].id] = steps
        elif isinstance(st, ast.Return) and st.value is not None:
            steps = flat(st.value)
            if not steps:
                return None
            try:
                for step in steps:
                    if step[0] == "sub":
                        re.compile(step[1])
            except re.error:
                return None
            return steps
        else:
            return None
    return None


def _import_of(text: str, path: str, name: str) -> tuple[list[str], str] | None:
    """그 파일에서 `name`(맨이름 또는 `<별칭>.<이름>`)이 가리키는 모듈의 파일 후보와 그 모듈 안 이름 — `from m import F [as G]`, `import m [as a]` + `a.F`, 상대 import.
    모르면 None."""
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return None
    head, _, tail = name.partition(".")
    pkg = path.split("/")[:-1]
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            base = pkg[:len(pkg) - (node.level - 1)] if node.level else []
            if node.level and node.level - 1 > len(pkg):
                continue
            module = [*base, *(node.module.split(".") if node.module else [])]
            for a in list(node.names):
                if not tail and (a.asname or a.name) == head:
                    return _module_files(module), a.name
                if tail and (a.asname or a.name) == head:
                    return _module_files([*module, a.name]), tail
        elif isinstance(node, ast.Import) and tail:
            for a in list(node.names):
                if (a.asname or a.name) == head:
                    return _module_files(a.name.split(".")), tail
    return None


def _module_files(parts: list[str]) -> list[str]:
    joined = "/".join(p for p in parts if p)
    return [f"{joined}.py", f"{joined}/__init__.py"] if joined else []


def key_topic_lines(text: str, key_lines: list[int]) -> list[int] | None:
    """그 키를 싣는 명령의 토픽 줄(R3-5z ㉑ — 측정 #35 후속 2: `<알람 정리 파이프라인>.run`에서 `topic`이 알람 토픽에서 데이터 토픽으로 다시 대입되는데, 쓰기 경로가 키를
    싣는 명령을 앞의 알람 토픽과도 짝지었다). 키 줄을 품은 함수에서 그 줄부터 for·컴프리헨션 대상과 대입으로 오염을 고정점까지 퍼뜨린다. `topic=` 키워드를 가진 생성자
    호출(이름이 대문자로 시작)의 다른 인자가 오염됐으면 그 호출이 키를 싣는다 — 그 `topic=` 이름에 그 호출 앞 같은 문장 목록에서(바깥 목록으로 올라가며) 마지막으로 대입한
    문장의 줄들. 판단 못 하면(싣는 호출 없음, `topic=`이 이름이 아님, 앞 문장 안쪽 갈래에서도 대입, 대입 없음 — 매개변수 등) None — 부르는 쪽이 전처럼 둔다."""
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return None
    keys = set(key_lines)
    out: set[int] = set()
    carried = False
    for fn in (n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))):
        if not any(fn.lineno <= k <= (fn.end_lineno or fn.lineno) for k in keys):
            continue
        tainted: set[str] = set()

        def hot(node) -> bool:
            return any(getattr(n, "lineno", None) in keys or (isinstance(n, ast.Name) and n.id in tainted) for n in ast.walk(node))

        def names(node) -> set[str]:
            return {n.id for n in ast.walk(node) if isinstance(n, ast.Name)}

        changed = True
        while changed:
            changed = False
            for n in ast.walk(fn):
                got: set[str] = set()
                if isinstance(n, (ast.For, ast.AsyncFor, ast.comprehension)) and hot(n.iter):
                    got = names(n.target)
                elif isinstance(n, ast.Assign) and hot(n.value):
                    got = set().union(*(names(t) for t in n.targets))
                elif isinstance(n, (ast.AnnAssign, ast.AugAssign)) and n.value is not None and hot(n.value):
                    got = names(n.target)
                if got - tainted:
                    tainted |= got
                    changed = True
        parents = {id(c): p for p in ast.walk(fn) for c in ast.iter_child_nodes(p)}
        for call in (n for n in ast.walk(fn) if isinstance(n, ast.Call) and _callee(n.func)[:1].isupper()):
            topic = next((k.value for k in call.keywords if k.arg == "topic"), None)
            if topic is None or not any(hot(a) for a in [*call.args, *(k.value for k in call.keywords if k.arg != "topic")]):
                continue
            carried = True
            if not isinstance(topic, ast.Name):
                return None
            line = _last_assignment(fn, call, topic.id, parents)
            if line is None:
                return None
            out.update(line)
    return sorted(out) if carried else None


def _last_assignment(fn, node, name: str, parents: dict) -> list[int] | None:
    """`node`를 품은 문장 앞, 같은 문장 목록에서(못 찾으면 바깥 목록으로 올라가며) `name`에 마지막으로 대입한 문장의 줄들. 그 사이 문장 안쪽(갈래·반복·with·try)에서도
    `name`을 바꾸면 어느 값인지 모른다 — None. 함수 몸까지 없으면 None."""
    stmt = node
    while stmt is not fn:
        parent = parents.get(id(stmt))
        if parent is None:
            return None
        if isinstance(stmt, ast.stmt):
            for field in ("body", "orelse", "finalbody"):
                block = getattr(parent, field, None)
                if isinstance(block, list) and any(s is stmt for s in block):
                    for prev in reversed(block[:next(i for i, s in enumerate(block) if s is stmt)]):
                        direct = (isinstance(prev, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in prev.targets)) or (
                            isinstance(prev, ast.AnnAssign) and isinstance(prev.target, ast.Name) and prev.target.id == name and prev.value is not None)
                        if direct:
                            return list(range(prev.lineno, (prev.end_lineno or prev.lineno) + 1))
                        if any(isinstance(n, ast.Name) and n.id == name and isinstance(n.ctx, ast.Store) for n in ast.walk(prev)):
                            return None
                    break
        stmt = parent
    return None


@dataclass(frozen=True)
class Registration:
    """등록 모음 파일의 `register(component="X", <사이트 인자>)(<클래스>)` 한 건 — 데코레이터 형도 같은 모양으로 둔다."""
    component: str
    cls: str
    module: str | None            # `alias.Cls`면 import 별칭이 가리키는 모듈, 아니면 None
    site: dict
    path: str
    line: int


def _is_register(func) -> bool:
    return (isinstance(func, ast.Name) and func.id == "register") or (isinstance(func, ast.Attribute) and func.attr == "register")


def _register_args(call) -> tuple[str | None, dict]:
    component, site = None, {}
    for kw in call.keywords:
        if not isinstance(kw.value, ast.Constant) or not isinstance(kw.value.value, str):
            continue
        if kw.arg == "component":
            component = kw.value.value
        elif kw.arg in _SITE_KEYS:
            site[kw.arg] = kw.value.value
    return component, site


def registrations(path: str, text: str) -> list[Registration]:
    """한 파일의 등록들 — **AST**로(사람 결정 10-15): 정규식은 여러 줄 등록과 점 표기를 놓치고 문서 문자열 속 `@register` 예시를 등록으로 센다. 모양은
    (a) `register(component="X")(Cls)`, (b) 사이트 인자 `register(component="X", gbm=…, factory=…)(Cls)`, (c) 점 표기 `alias.Cls`(별칭은 import한 모듈),
    (d) 여러 줄, 그리고 데코레이터 `@register(component="X")` 아래의 클래스. 못 읽는 파일은 등록 없음 — 던지지 않는다."""
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return []
    aliases: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for name in node.names:
                aliases[name.asname or name.name.split(".")[0]] = name.name
        elif isinstance(node, ast.ImportFrom) and node.module:
            for name in node.names:
                aliases[name.asname or name.name] = f"{node.module}.{name.name}"
    out: list[Registration] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Call) and _is_register(node.func.func) and len(node.args) == 1:
            component, site = _register_args(node.func)
            target = node.args[0]
            if component is None:
                continue
            if isinstance(target, ast.Name):
                out.append(Registration(component, target.id, None, site, path, node.lineno))
            elif isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name):
                out.append(Registration(component, target.attr, aliases.get(target.value.id, target.value.id), site, path, node.lineno))
        elif isinstance(node, ast.ClassDef):
            for deco in node.decorator_list:
                if isinstance(deco, ast.Call) and _is_register(deco.func):
                    component, site = _register_args(deco)
                    if component is not None:
                        out.append(Registration(component, node.name, None, site, path, node.lineno))
    return sorted(out, key=lambda r: r.line)


def _evidence(layers: list[tuple[str, str, dict]], value: str) -> tuple[str, int, str] | None:
    """값이 적힌 **실제로 합친 층**의 줄 — `(경로, 줄, 본문)`. 마지막에 이긴 층부터 본다.

    레포의 config 파일을 grep해서 첫 파일을 붙이면 `config/factories/_dev/…`처럼 이 사이트에
    안 쓰이는 층이 근거로 찍힌다(사내 첫 실행). 근거는 그 서비스가 실제로 읽은 층이어야 한다.
    """
    quoted = (f'"{value}"', f"'{value}'")
    for path, text, _ in reversed(layers):
        for lineno, line in enumerate(text.splitlines(), 1):
            if any(q in line for q in quoted):
                return path, lineno, line.strip()
    for path, text, _ in reversed(layers):        # YAML·TOML은 따옴표 없이 적기도 한다
        for lineno, line in enumerate(text.splitlines(), 1):
            if value in line:
                return path, lineno, line.strip()
    return None


def _entries_naming(node, key: str, name: str, where: tuple = ()):
    """합친 config에서 `key` 잎이 그 클래스 이름인 객체 — `(경로, 객체)`. 값이 점 표기(`<모듈>.<클래스>`)여도 끝 이름으로 본다."""
    if isinstance(node, dict):
        value = node.get(key)
        if isinstance(value, str) and value.rsplit(".", 1)[-1] == name:
            yield list(where), node
        for k, v in node.items():
            yield from _entries_naming(v, key, name, (*where, str(k)))
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from _entries_naming(v, key, name, (*where, str(i)))


def _has_path(node, path: list[str]) -> bool:
    """그 층이 그 잎을 직접 적었나 — 병합 결과가 아니라 층 하나의 값에서."""
    for part in path:
        if isinstance(node, dict) and part in node:
            node = node[part]
        elif isinstance(node, list) and part.isdigit() and int(part) < len(node):
            node = node[int(part)]
        else:
            return False
    return True


def _enum_ref(node, enum: str) -> str | None:
    """`<열거>.X`(또는 `<모듈>.<열거>.X`)면 X."""
    if isinstance(node, ast.Attribute):
        base = node.value
        if (isinstance(base, ast.Name) and base.id == enum) or (isinstance(base, ast.Attribute) and base.attr == enum):
            return node.attr
    return None


def _enum_members(tree, enum: str) -> dict[str, str]:
    """`class <열거>(…)`의 멤버 이름 → 값(문자열·정수 상수만 — 정수는 문자열로, 아니면 빈 문자열). 유형 열거 값이 정수여도 셀 수 있게(R3-5y ③) —
    유형 세기는 메시지의 값도 문자열로 바꿔 견준다."""
    out: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and node.name == enum:
            for item in node.body:
                if isinstance(item, ast.Assign) and len(item.targets) == 1 and isinstance(item.targets[0], ast.Name):
                    literal = item.value.value if isinstance(item.value, ast.Constant) else None
                    value = str(literal) if isinstance(literal, (str, int)) and not isinstance(literal, bool) else ""
                    out[item.targets[0].id] = value
    return out


def _type_pairs(tree, type_enum: str, pipeline_enum: str) -> list[tuple[str, tuple[str, ...]]]:
    """유형표 짝 `(<유형 열거>.X, <파이프라인 열거>.Y, …)` — 첫 원소가 유형, 나머지가 전부 파이프라인인 튜플·리스트만."""
    out = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.Tuple, ast.List)) and len(node.elts) >= 2:
            kind = _enum_ref(node.elts[0], type_enum)
            flows = [_enum_ref(e, pipeline_enum) for e in node.elts[1:]]
            if kind is not None and all(f is not None for f in flows):
                out.append((kind, tuple(flows)))
    return out


def _truthy(value) -> bool:
    """켜짐 잎 — JSON 참, 1, 문자열 "true"·"on"·"yes"·"1"."""
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value == 1
    return isinstance(value, str) and value.strip().lower() in ("true", "1", "yes", "on")


class DeployedCode(DeployedCodePort):
    """`Adapters.code`에 꽂히는 어댑터. 사이트 하나(=`(gbm, fct)`) 기준이다."""

    def __init__(self, reader: CodeReaderPort, topology: Topology,
                 deployment: Deployment, *, gbm: str, fct: str, clock: Clock):
        self._reader = reader
        self._topology = topology
        self._deployment = deployment
        self._gbm, self._fct = gbm, fct
        self._clock = clock
        # 흐름 그래프(오버레이). 생성자가 아니라 뒤에 붙이는 이유: 낡았는지 보려면 배포 커밋을
        # 실제 SHA로 풀어야 하고, 그 일에 이 어댑터 자신이 필요하다.
        self._flow_graph: dict | None = None
        # 심볼 인덱스(11d)와 그 질의 그래프 — 같은 번들에서 같은 신선도로 붙는다. 질의 그래프는 한 번만 만든다.
        self._index = None
        self._qgraph = None
        # 레포 스냅샷(11e) — `(repo, commit)` → `경로 → 본문`. 커밋으로 주소가 매겨져 안 변하므로 한 번만 받는다.
        # `code graph`가 사이트 28개의 config 층을 병합할 때 여기서 읽는다 — git은 레포당 한 번이다.
        # (파일들 또는 None, 못 본 것의 사유) — 사유는 흐름 히트의 "잘렸다" 메모가 된다(안 채워진 submodule 등).
        self._snapshots: dict[tuple[str, str], tuple[dict[str, str] | None, str]] = {}
        # 스냅샷 없이 읽은 층 파일 — `(레포, 커밋, 경로) → 원문 | None`(R3-5v ③). 사이트를 바꿔 다시 물어도 같은 경로는 다시 안 읽는다.
        self._layer_texts: dict[tuple[str, str, str], str | None] = {}
        # 레포 스냅샷의 등록들(AST) — `(repo, commit)`마다 한 번(R3-5 ③). 걷기가 클래스마다 묻는다.
        self._registrations: dict[tuple[str, str], list[Registration]] = {}
        # 클래스 → 라우터 유형표 확인 결과(R3-5w ②). 걷기가 토픽 홉마다 묻는다.
        self._routed: dict[str, str] = {}
        # (레포, 커밋, 유형 열거, 파이프라인 열거) → 유형표(파이프라인 멤버, 유형 멤버, 짝 목록)(R3-5x ③·R3-5y ③). 클래스가 달라도 같은 표다 — git grep·show는
        # 여기서 한 번.
        self._router_tables: dict[tuple[str, str, str, str], tuple[dict[str, str], dict[str, str], list[tuple[str, tuple[str, ...]]]]] = {}
        # 클래스 → 메서드 이름 → sid(R3-5z ⑯ — `**` 펼침이 가리킨 메서드를 MRO로 찾는다). 인덱스를 붙일 때 비운다.
        self._methods: dict[int, dict[str, int]] | None = None
        # 받는 쪽·쓴 쪽 조회의 기억(R3-5z ⑰ — 측정 #34 3) — 질의 결과, 레포별 토픽 → 받는 클래스, 클래스별 범위 파일, 파일별 파싱, 서비스별 파일. 인덱스를 붙일 때 비운다.
        self._mk_done: dict[tuple, MessageKeys] = {}
        self._readers: dict[str, dict[str, set[int]]] = {}
        self._members: dict[int, list[str]] = {}
        self._parsed: dict[tuple[str, str], list[tuple[int, str, str]]] = {}
        self._owned: dict[str, list[str]] = {}
        self._fills: dict[tuple[str, str, str], list[tuple[int, int, str]]] = {}
        self._scopes: dict[tuple[str, str, str], tuple | str] = {}
        self._spread_done: dict[int | None, list] = {}

    def attach_flow_graph(self, graph: dict | None) -> None:
        self._flow_graph = graph

    def attach_index(self, index) -> None:
        from src.knowledge import query as qy

        self._index = index
        self._qgraph = qy.Graph(index) if index is not None else None
        self._methods = None
        self._mk_done, self._readers, self._members, self._parsed, self._owned, self._fills = {}, {}, {}, {}, {}, {}
        self._scopes, self._spread_done = {}, {}

    def has_index(self) -> bool:
        return self._index is not None

    def class_names(self) -> frozenset[str]:
        """인덱스의 클래스 이름들 — 입구 노드가 키 값의 문자열 잎과 완전 일치로 "쓴 쪽"을 고르는 닫힌 집합(R3-1c ①-a)."""
        if self._index is None:
            return frozenset()
        return frozenset(s.name for s in self._index.symbols if s.kind == "class")

    def _repo_hint(self, found: list[int]) -> list[str]:
        """같은 이름이 **두 레포**에 있으면 `파일:qualname`으로는 못 가른다(측정 #9 P1 4 — 파일도 같았다). 레포 단위로 센다 — 서비스 단위 셈은 한
        레포를 여러 서비스가 `path` 없이 공유할 때 그 파일을 못 세어 안내가 안 떴다(측정 #10 P1 6)."""
        from src.knowledge import query as qy

        return qy.repo_hint(self._index, found, flowgraph.repo_services(self._topology), how="repo= 인자(또는 그 레포의 서비스로 service=)")

    def class_services(self) -> dict[str, tuple[str, ...]]:
        """클래스 이름 → 그 클래스가 있는 파일의 서비스들(`flow.owner`). 같은 이름이 두 레포에 있으면 둘 다(측정 #9 P1 4). `owner`가 못 가른
        파일(한 레포를 여러 서비스가 `path` 없이 공유)은 **그 레포의 서비스 전부** — 버리면 걷기가 그 클래스를 "한 곳"으로 보고 레포를 못 가른다
        (측정 #10 P0 2: 원천 키 셋이 수집기로 붙고 공용 키에서 걷기가 멈췄다). 홉 표의 `[서비스]`와 verify의 클래스→서비스 번역(⑤)이 쓴다."""
        if self._index is None:
            return {}
        shared = flowgraph.repo_services(self._topology)
        out: dict[str, set[str]] = {}
        for s in self._index.symbols:
            if s.kind == "class":
                svc = flowgraph.owner(s.file, s.repo, self._topology)[0]
                out.setdefault(s.name, set()).update([svc] if svc else shared.get(s.repo, ()))
        return {name: tuple(sorted(services)) for name, services in out.items()}

    def service_repos(self) -> dict[str, str]:
        """서비스 → 레포(토폴로지). 걷기가 클래스의 서비스들을 레포로 묶어 레포 단위로 가르는 데 쓴다(R3-4 ①)."""
        return {name: svc.repo for name, svc in self._topology.services.items()}

    def _where(self, sid: int) -> str:
        s = self._index.symbols[sid]
        svc = flowgraph.owner(s.file, s.repo, self._topology)[0]
        return f"[{s.repo}{' · ' + svc if svc else ''}]"

    async def callers(self, name: str) -> ProbeResult:
        from src.knowledge import query as qy

        source = f"code.callers {name}"
        if self._index is None:
            return ProbeResult.failed("심볼 인덱스가 없다 — `python -m src code graph`로 만든다",
                                      source=source, clock=self._clock)
        found = qy.find(self._index, name)
        if not found:
            return ProbeResult.failed(f"{name}: 인덱스에 없다 — code.trace·code.uses 출력에 나온 이름 끝부분"
                                      f"(`Class.method`)이나 `파일:qualname`으로", source=source, clock=self._clock)
        if len(found) > 1:
            return ProbeResult.failed("\n".join(qy.ambiguous_lines(self._index, name, found)),
                                      source=source, clock=self._clock)
        lines = qy.callers_lines(self._index, self._qgraph, found[0], where=self._where)
        return ProbeResult.succeeded("\n".join(lines), source=source, clock=self._clock)

    async def resources(self, name: str, service: str = "", repo: str = "") -> ProbeResult:
        from src.knowledge import query as qy

        source = f"code.resources {name}" + (f" service={service}" if service else f" repo={repo}" if repo else "")
        if self._index is None:
            return ProbeResult.failed("심볼 인덱스가 없다 — `python -m src code graph`로 만든다",
                                      source=source, clock=self._clock)
        text = name
        if service:
            known = self._topology.services.get(service)
            if known is None:
                return ProbeResult.failed(f"없는 서비스 — {service}. 아는 것: {', '.join(sorted(self._topology.services)) or '없음'}",
                                          source=source, clock=self._clock)
            text = f"{known.repo}:{name}"
        elif repo:
            # 한 레포를 여러 서비스가 공유하면 걷기는 레포로 가른다(R3-4 ①) — 서비스 하나를 대표로 대면 표와 기록이 거짓이 된다.
            known_repos = flowgraph.repo_services(self._topology)
            if repo not in known_repos:
                return ProbeResult.failed(f"없는 레포 — {repo}. 아는 것: {', '.join(known_repos) or '없음'}", source=source, clock=self._clock)
            text = f"{repo}:{name}"
        found = qy.find(self._index, text)
        if not found:
            return ProbeResult.failed(f"{name}: 인덱스에 없다 — 케이스 블록의 쓴 쪽 이름 그대로나 `파일:qualname`으로",
                                      source=source, clock=self._clock)
        if len(found) > 1:
            lines = qy.ambiguous_lines(self._index, name, found)
            lines += self._repo_hint(found)
            return ProbeResult.failed("\n".join(lines), source=source, clock=self._clock)
        return ProbeResult.succeeded("\n".join(qy.resources_lines(self._index, found[0], where=self._where)),
                                     source=source, clock=self._clock)

    def _registered(self, repo: str, snap: dict[str, str]) -> list[Registration]:
        key = (repo, self.pinned().get(repo, ""))
        if key not in self._registrations:
            self._registrations[key] = [r for path in sorted(snap) if path.endswith(_CODE_SUFFIX) for r in registrations(path, snap[path])]
        return self._registrations[key]

    def _site_picks(self, regs: list[Registration], component: str) -> list[Registration]:
        """이 사이트의 등록 — 명시한 사이트 인자가 전부 이 사이트 값과 같은 것만 후보, 그중 명시 인자가 많은 것, 수가 같으면 여럿(사람 결정 10-15)."""
        mine = {"gbm": self._gbm, "factory": self._fct, "fct": self._fct}
        ok = [r for r in regs if r.component == component and all(mine.get(k) == v for k, v in r.site.items())]
        if not ok:
            return []
        best = max(len(r.site) for r in ok)
        return [r for r in ok if len(r.site) == best]

    def _class_of(self, repo: str, reg: Registration):
        """등록이 가리키는 클래스 심볼 — 별칭이 있으면 그 모듈의 것. `(심볼 또는 None, 못 푼 사유)`."""
        from src.knowledge import query as qy

        found = [sid for sid in qy.find(self._index, f"{repo}:{reg.cls}") if self._index.symbols[sid].kind == "class"]
        if reg.module:
            found = [sid for sid in found if self._index.symbols[sid].qualname == f"{reg.module}.{reg.cls}"] or found
        if not found:
            return None, f"{reg.cls}(인덱스에 없음)"
        if len(found) > 1:
            return None, f"{reg.cls}(여럿)"
        return self._index.symbols[found[0]], ""

    async def filter_lines(self, name: str, *, fields: dict[str, str] | None = None, service: str = "", repo: str = "") -> FilterScan:
        """걷기의 단일값 검사(R3-4 ③ → R3-5 ③) — **범위**는 그 입력을 읽는 클래스의 파일 + 거기서 `get("X")` 리터럴로 부르는 컴포넌트의 **클래스 파일**
        (등록 모음 파일의 `register(component="X", …)(<클래스>)`를 AST로 읽고 클래스를 인덱스로 푼다; 등록 줄의 파일이 아니다 — 측정 #11 P0 3), **짝**은
        필드와 값이 한 비교식의 양쪽(연산자는 `op`에 사실로 — 거르는 쪽인지는 걷기가 정한다, R3-5l ②). 비교식을 먼저 뽑아 `fields` 전부와 맞춘다(상한
        없음). 못 이은 것(변수·이 사이트의 등록 없음·인덱스에 없음·여럿)은
        `unlinked` — 하나라도 있으면 걷기가 "일부만 검사"로 적는다. runner를 안 거친다 — 읽기 상한·증거 밖. 던지지 않는다 — 조회가 안 되면 `problem`."""
        from src.knowledge import query as qy

        fields = dict(fields or {})
        if self._index is None:
            return FilterScan(problem="심볼 인덱스가 없다")
        text = name
        if service:
            known = self._topology.services.get(service)
            if known is None:
                return FilterScan(problem=f"없는 서비스 — {service}")
            text = f"{known.repo}:{name}"
        elif repo:
            if repo not in flowgraph.repo_services(self._topology):
                return FilterScan(problem=f"없는 레포 — {repo}")
            text = f"{repo}:{name}"
        found = [sid for sid in qy.find(self._index, text) if self._index.symbols[sid].kind == "class"]
        if not found:
            return FilterScan(problem=f"{name}: 인덱스에 없다")
        if len(found) > 1:
            return FilterScan(problem=f"{name}: 여럿이다({len(found)}) — 레포 {', '.join(sorted({self._index.symbols[sid].repo for sid in found}))}")
        sym = self._index.symbols[found[0]]
        try:
            snap = await self.snapshot_for(sym.repo)
        except Exception as exc:                                    # noqa: BLE001
            return FilterScan(problem=f"{sym.repo}의 스냅샷을 못 받았다 — {type(exc).__name__}: {exc}")
        if snap is None:
            return FilterScan(problem=f"{sym.repo}의 스냅샷을 못 받았다")
        if sym.file not in snap:
            return FilterScan(problem=f"{sym.repo}의 스냅샷에 {sym.file}이 없다")
        # 범위 = 클래스 파일 + **진입에서 닿는** 부모 메서드들의 파일(R3-5d ③ → R3-5e ②: 부모 파일 전부를 넣으니 안 부르는 믹스인의 `get(<변수>)`가
        # "못 이음"으로 세어졌다 — 측정 #15 P0-3의 절반) + 이은 컴포넌트 클래스 파일
        files = [sym.file]
        _, reached, _ = qy.reachable_members(self._index, found[0])
        for mid in reached:
            path = self._index.symbols[mid].file
            if path in snap and path not in files:
                files.append(path)
        literals, variables = component_names("\n".join(snap.get(path, "") for path in files))
        regs = self._registered(sym.repo, snap)
        # 변수 인자의 기본값 리터럴로 잇는다(R3-5e ③) — 범위 파일 안에서 그 인자를 안 넘기면 실행 때 값은 그 기본값이다. 못 이으면 전처럼 "못 이음".
        resolved = default_links({path: snap.get(path, "") for path in files})
        # 반복 변수(R3-5m ①) — 같은 함수의 for·컴프리헨션이 리터럴 묶음을 돌면 그 리터럴 전부. 기본값 리터럴과 합쳐 "변수 → 리터럴들"로 본다.
        linked_vars: dict[str, tuple[str, ...]] = {v: (lit,) for v, lit in resolved.items()}
        for v, lits in loop_links({path: snap.get(path, "") for path in files}).items():
            linked_vars[v] = tuple(dict.fromkeys((*linked_vars.get(v, ()), *lits)))
        # 수신자에 리터럴 get이 하나도 없는 범위(뼈대의 `get(<변수>)`뿐 — 측정 #16 P0-3의 실코드 모양)에서는 `component_names`가 그 변수를 안 센다(사전 get과 못
        # 가른다). 이은 리터럴이 등록된 컴포넌트면 그 변수도 컴포넌트 변수다(R3-5f ②).
        variables += [v for v, lits in linked_vars.items() if v not in variables and any(r.component == lit for r in regs for lit in lits)]
        literals += [lit for v in variables for lit in linked_vars.get(v, ()) if lit not in literals]
        linked: list[str] = []
        linked_at: list[FilterHit] = []
        linked_ids: list[int] = []
        unlinked = [f"변수 {v}" for v in variables if v not in linked_vars]
        for comp in literals:
            picked = self._site_picks(regs, comp)
            if not picked:
                # 등록이 아예 없는 이름(`cfg.get("kind")` 같은 사전 get)은 컴포넌트가 아니다 — 못 이음도 아니다. 있는데 이 사이트 것이 없으면 못 이음.
                if any(r.component == comp for r in regs):
                    unlinked.append(f"{comp}(이 사이트의 등록 없음)")
                continue
            for reg in picked:
                csym, why = self._class_of(sym.repo, reg)
                if csym is None:
                    unlinked.append(f"{comp}: {why}")
                    continue
                if csym.file not in files:
                    files.append(csym.file)
                if csym.id not in linked_ids:
                    linked_ids.append(csym.id)
                if comp not in linked:
                    linked.append(comp)
                linked_at.append(FilterHit(path=csym.file, line=csym.line, repo=sym.repo,
                                           text=f"class {csym.name} — register(component={comp!r}) {reg.path}:L{reg.line}"))
        if fields:
            # 뒤 칸의 차례 — 나쁜 필드 이름이 리터럴로 든 클래스 파일 먼저(사람 결정 10-15 (c))
            quoted = [q + f + q for f in fields for q in ("'", '"')]
            linked_at.sort(key=lambda h: 0 if any(q in snap.get(h.path, "") for q in quoted) else 1)
        hits = [FilterHit(path=path, line=i, text=body, repo=sym.repo, field=f, value=v, op=op)
                for path in files for i, f, v, op, body in comparison_pairs(snap.get(path, "")) if f in fields and fields[f] == v]
        # 범위 파일의 pandas 병합식(R3-5g ④) — 걷기가 두 입력의 그 필드 값이 겹치는지 센다. 비교식과 같은 범위, 같은 사실의 종류(코드가 무엇으로 잇나).
        merges = [MergeHit(path=path, line=i, text=body, left=list(left), right=list(right), how=how, chained=follow)
                  for path in files for i, left, right, how, body, follow in merge_pairs(snap.get(path, ""))]
        # 병합 키를 입력 필드로 만든 자리(R3-5z ⑱) — 같은 범위의 파일에서. 걷기가 채움값이 나쁜 값과 같은 병합의 키를 입력 필드까지 잇는다.
        made = [(col, field, path, line) for path in files for col, field, line in key_sources(snap.get(path, ""))]
        # 두 피연산자와 키를 만든 프레임이 온 곳(R3-5z ㉟ — 재생 판 #45) — 따라가는 범위는 비교 범위에 이은 컴포넌트가 진입에서 닿는 멤버 파일까지(⑳b와 같다). 키를 만든
        # 자리는 그 쪽 피연산자의 길에 있는 것만 그 병합의 것이다 — 이름만 같은 다른 프레임에서 만든 열이 붙으면 걷기가 엉뚱한 필드를 센다.
        extra = [p for cid in linked_ids for p in self._member_files(cid) if p in snap]
        texts = {p: snap.get(p, "") for p in dict.fromkeys([*files, *extra])}
        reads = self._read_lines(sym.repo, set(texts))
        # 클래스 MRO(C3)와 시작 클래스(R3-5z ㊲ 2) — `self.<메서드>`·`self.<속성>`·인자를 거슬러 갈 호출 자리를 그것으로 푼다.
        hier, start = self._class_orders(sym.repo, set(texts)), (sym.file, sym.line)
        flows = merge_flows(texts, reads, files, hier=hier, start=start)
        by_source = source_flows(texts, reads, made, hier=hier, start=start) if made else {}
        merges = [_with_flows(m, flows, by_source, made) for m in merges]
        # 같은 범위의 컬럼 이름 변환(R3-5z ⑳ — 측정 #35 후속 1) — 병합 키를 만든 코드의 필드 이름이 변환 뒤 이름이면 걷기가 입력 행의 키를 이 단계로 바꿔 잇는다.
        # 조회 범위만 이은 컴포넌트 클래스가 진입에서 닿는 멤버 파일까지(⑳b — 측정 #36 걷기: 변환은 컴포넌트의 부모 파일에 있었다). 비교 범위는 안 넓힌다.
        if any(m.sources for m in merges):
            steps, at = self._column_rename(snap, list(texts))
            if steps:
                merges = [m.model_copy(update={"rename": steps, "rename_at": at}) if m.sources else m for m in merges]
        # 코드가 읽는 필드(R3-5z ⑧) — 이름이 범위 파일에 리터럴로 든 것(`r["f"]`·`get("f")`·`df["f"]`). 속성 접근(`df.f`)은 못 본다.
        read = [f for f in fields if any(q + f + q in snap.get(path, "") for path in files for q in ("'", '"'))]
        return FilterScan(hits=hits, checked=list(fields), files=files, linked=linked, linked_at=linked_at, unlinked=unlinked, merges=merges, read=read)

    async def message_keys(self, topic: str, services, writer: str, *, at=(), service: str = "", repo: str = "") -> MessageKeys:
        """쓰기 경로의 받는 쪽이 키 이름을 메시지 필드에서 받아 쓰는가(R3-5z ⑬ — 측정 #34 재생 걷기: `<적재 서비스>`는 키를 config로 선언하지 않고
        `save(key=<메시지 봉투>.<대상 자원 필드>)`로 써서 "구독 + 이 키 선언" 조건이 늘 비었다). 구독 서비스마다 그 토픽을 읽는 인덱스 클래스 범위(진입에서 닿는 부모
        메서드 파일까지)의 `message_key_lines`, 거기 없으면 그 서비스의 코드 파일 전부(`broad`). 쓴 쪽 클래스 범위의 생성자가 그 필드를 키워드로 채우면 그 자리 — 이
        키의 쓰기 줄(`at`, `<파일>:L<n>`)이 그 인자 안이면 `carries`. 서비스마다 많아야 한 줄이고 쓴 쪽이 채우는 필드가 먼저다. 걷기 노드만 부른다(읽기 상한·증거
        밖). 던지지 않는다 — 조회가 안 되면 `problem`."""
        # 같은 질의는 한 번(R3-5z ⑰ — 측정 #34 3: 없는 키 홉 50갈래가 같은 받는 쪽을 갈래마다 다시 봐 A 꼬리 걷기가 20초 → 40초). 인덱스를 붙일 때 비운다.
        key = (topic, tuple(sorted(set(services))), writer, tuple(at), service, repo)
        if key in self._mk_done:
            return self._mk_done[key]
        try:
            got = await self._message_keys(topic, tuple(services), writer, at=tuple(at), service=service, repo=repo)
        except Exception as exc:                                    # noqa: BLE001
            return MessageKeys(problem=f"메시지 필드를 확인하지 못했다({type(exc).__name__})")
        self._mk_done[key] = got
        return got

    async def _message_keys(self, topic: str, services: tuple[str, ...], writer: str, *, at: tuple[str, ...], service: str, repo: str) -> MessageKeys:
        from src.knowledge import index as ix
        from src.knowledge import query as qy

        if self._index is None:
            return MessageKeys(problem="심볼 인덱스가 없다")
        skey = (writer, service, repo)
        if skey not in self._scopes:
            self._scopes[skey] = await self._class_scope(writer, service=service, repo=repo)
        scope = self._scopes[skey]
        writer_problem = scope if isinstance(scope, str) else ""
        wsnap, wfiles, wsid = ({}, [], None) if isinstance(scope, str) else scope
        keyed = [(p, int(n)) for p, _, n in (a.rpartition(":L") for a in at) if n.isdigit()]
        fills: dict[str, list[tuple[str, int, int, str]]] = {}
        # `**` 펼침(R3-5z ⑯ — 측정 #34 2: 못 찾음 28건이 전부 `<명령 DTO>(topic=…, **<식>)`) — 가리키는 메서드의 반환 딕셔너리 리터럴이 키워드 인자처럼 채운다.
        spreads = await self._spreads(wsnap, wfiles, wsid)
        unfollowed = [f"{path}:L{line}" for path, line, _, dicts in spreads if dicts is None]

        def filled(field: str) -> list[tuple[str, int, int, str]]:
            if field not in fills:
                fills[field] = ([(path, line, end, "") for path in wfiles for line, end, _ in self._filled(wsid, path, field, wsnap)]
                                + [(self._index.symbols[m].file, *d[field], self._index.symbols[m].qualname)
                                   for _, _, m, dicts in spreads if dicts for d in dicts if field in d])
            return fills[field]

        hits: list[MessageKeyHit] = []
        unread: list[str] = []
        for name in sorted(set(services)):
            svc = self._topology.services.get(name)
            if svc is None:
                unread.append(f"{name}: 토폴로지에 없다")
                continue
            snap = await self.snapshot_for(svc.repo)
            if snap is None:
                unread.append(f"{name}: {svc.repo}의 스냅샷을 못 받았다")
                continue

            def mine(path: str, name=name, svc_repo=svc.repo) -> bool:
                return flowgraph.owner(path, svc_repo, self._topology)[0] in (name, None)

            readers = sorted(sid for sid in self._topic_readers(svc.repo).get(topic, ()) if mine(self._index.symbols[sid].file))
            files: list[str] = []
            for sid in readers:
                for path in self._member_files(sid):
                    if path in snap and path not in files:
                        files.append(path)
            found = [(path, line, field, body, False) for path in files for line, field, body in self._key_lines(svc.repo, path, snap)]
            if not found and not readers:
                # 그 토픽을 읽는 클래스를 인덱스가 모른다(프레임워크가 구독한다) — 그 서비스 코드 전체에서. 걷기가 "그 토픽을 읽는 클래스 밖"으로 적는다. 읽는 클래스를 알면
                # 그 범위에 줄이 없어도 넓히지 않는다(R3-5z ㉑ — 측정 #35 후속 2: 읽는 클래스를 알면서도 서비스 전체로 넓혀 "클래스 밖" 줄을 엉뚱하게 이었다).
                found = [(path, line, field, body, True) for path in self._own_files(name, svc.repo, snap)
                         for line, field, body in self._key_lines(svc.repo, path, snap)]
            if not found:
                continue
            path, line, field, body, broad = next((f for f in found if filled(f[2])), found[0])
            spots = filled(field)
            carried = [s for s in spots if any(p == s[0] and s[1] <= n <= s[2] for p, n in keyed)]
            spot = (carried or spots or [("", 0, 0, "")])[0]
            hits.append(MessageKeyHit(service=name, field=field, path=path, line=line, text=body, broad=broad,
                                      filled_path=spot[0], filled_line=spot[1], filled_via=spot[3],
                                      unfollowed=unfollowed[0] if unfollowed and not spots else "", carries=bool(carried)))
        problem = "; ".join(unread[:2]) if unread and not hits else ""
        # 그 키를 싣는 명령의 토픽 줄(R3-5z ㉑) — 쓴 쪽 파일마다, 그 파일의 키 줄로. 한 파일이라도 판단 못 하면 None(쓰기 경로가 전처럼 둔다).
        lines: list[str] | None = []
        for path in wfiles:
            mine = [n for p, n in keyed if p == path]
            if not mine:
                continue
            got = key_topic_lines(wsnap.get(path, ""), mine)
            if got is None:
                lines = None
                break
            lines += [f"{path}:L{n}" for n in got]
        return MessageKeys(hits=hits, problem=problem, writer_problem=writer_problem if hits else "", topic_lines=lines or None)

    async def _spreads(self, wsnap: dict[str, str], wfiles: list[str], wsid: int | None) -> list[tuple[str, int, int | None, list | None]]:
        """쓴 쪽 범위의 `**` 펼침마다 `(경로, 줄, 가리킨 메서드, 그 메서드의 반환 딕셔너리들)`(R3-5z ⑯). `self.<이름>`은 쓴 클래스의 MRO, `<클래스>(…).<메서드>()`는 그
        클래스(같은 레포에 하나, 아니면 모든 레포에서 하나)의 MRO에서 찾는다. 못 따라가면(식 모양·메서드 없음·딕셔너리 리터럴을 안 돌려줌) 메서드·딕셔너리가 None."""
        if wsid in self._spread_done:
            return self._spread_done[wsid]
        out: list[tuple[str, int, int | None, list | None]] = []
        repo = self._index.symbols[wsid].repo if wsid is not None else ""
        for path in wfiles:
            for line, target in unpacked_calls(wsnap.get(path, "")):
                msid = None
                if target and target[0] == "self" and wsid is not None:
                    msid = self._method_in(wsid, target[1])
                elif target and target[0] == "class":
                    cls = self._class_named(target[1], repo)
                    msid = self._method_in(cls, target[2]) if cls is not None else None
                dicts = None
                if msid is not None:
                    m = self._index.symbols[msid]
                    msnap = await self.snapshot_for(m.repo)
                    dicts = returned_dicts(msnap.get(m.file, ""), m.line) if msnap is not None else None
                out.append((path, line, msid if dicts else None, dicts or None))
        self._spread_done[wsid] = out
        return out

    def _method_in(self, csid: int, name: str) -> int | None:
        """그 클래스의 MRO(자기, 그다음 부모 — 가까운 것부터)에서 그 이름의 메서드(R3-5z ⑯). 클래스 → 메서드 표는 인덱스마다 한 번 만든다."""
        from src.knowledge import query as qy

        if self._methods is None:
            self._methods = {}
            for s in self._index.symbols:
                if s.class_id is not None:
                    self._methods.setdefault(s.class_id, {}).setdefault(s.name, s.id)
        for c in [csid, *qy.ancestors(self._index, csid)]:
            sid = self._methods.get(c, {}).get(name)
            if sid is not None:
                return sid
        return None

    def _class_named(self, name: str, repo: str) -> int | None:
        """그 이름의 클래스 하나 — 같은 레포에 하나면 그것, 같은 레포에 없으면 모든 레포에서 하나일 때만(여럿이면 못 고른다)."""
        from src.knowledge import query as qy

        for text in ([f"{repo}:{name}"] if repo else []) + [name]:
            found = [sid for sid in qy.find(self._index, text) if self._index.symbols[sid].kind == "class"]
            if len(found) == 1:
                return found[0]
            if found:
                return None
        return None

    # ── R3-5z ⑰ — 받는 쪽·쓴 쪽 조회의 기억(측정 #34 3). 스냅샷은 배포 커밋으로 고정이라 파일별 결과는 안 변한다 — 인덱스를 붙일 때만 비운다. ──

    def _topic_readers(self, repo: str) -> dict[str, set[int]]:
        """그 레포의 토픽 → 받는 클래스들(`_reader_of`) — 레포마다 한 번. 전에는 질의마다 인덱스 심볼 전부를 훑었다."""
        if repo not in self._readers:
            table: dict[str, set[int]] = {}
            for s in self._index.symbols:
                if s.repo != repo:
                    continue
                for r in s.resources:
                    if r.kind == "topic" and r.direction == "reads" and (sid := self._reader_of(s, r)) is not None:
                        table.setdefault(r.name, set()).add(sid)
            self._readers[repo] = table
        return self._readers[repo]

    def _read_lines(self, repo: str, scope: set[str]) -> dict[tuple[str, int], tuple[str, ...]]:
        """범위 파일의 인덱스 읽기 자원 참조 — `(파일, 줄) → (<종류>:<이름>, …)`(R3-5z ㉟). 그 줄을 품은 식이 그 자원에서 온 값이다."""
        out: dict[tuple[str, int], tuple[str, ...]] = {}
        for s in self._index.symbols:
            if s.repo != repo or s.file not in scope:
                continue
            for r in s.resources:
                tok = f"{r.kind}:{r.name}"
                if r.direction == "reads" and tok not in out.get((s.file, r.line), ()):
                    out[(s.file, r.line)] = (*out.get((s.file, r.line), ()), tok)
        return out

    def _class_orders(self, repo: str, scope: set[str]) -> dict[tuple[str, int], list[tuple[str, int]]]:
        """범위 파일의 클래스마다 MRO(C3) — `(파일, 정의 줄)`로. 부모는 인덱스의 `inherits`(정의 차례)라 범위 밖 파일의 부모도 차례에 든다(R3-5z ㊲ 2)."""
        bases: dict[int, list[int]] = {}
        for e in self._index.edges:
            if e.type == "inherits":
                bases.setdefault(e.src, []).append(e.dst)
        at = {s.id: (s.file, s.line) for s in self._index.symbols if s.kind == "class" and s.repo == repo}
        return {at[s.id]: [at[c] for c in c3_order(s.id, lambda c: bases.get(c, [])) if c in at]
                for s in self._index.symbols if s.kind == "class" and s.repo == repo and s.file in scope}

    def _member_files(self, sid: int) -> list[str]:
        """그 클래스 파일과 진입에서 닿는 부모 메서드 파일 — 클래스마다 한 번(`reachable_members`는 부모 메서드마다 엣지를 훑는다)."""
        from src.knowledge import query as qy

        if sid not in self._members:
            self._members[sid] = list(dict.fromkeys([self._index.symbols[sid].file,
                                                     *(self._index.symbols[m].file for m in qy.reachable_members(self._index, sid)[1])]))
        return self._members[sid]

    def _key_lines(self, repo: str, path: str, snap: dict[str, str]) -> list[tuple[int, str, str]]:
        """`message_key_lines`를 파일마다 한 번 — 서비스 코드 전체를 볼 때 갈래마다 다시 파싱하던 것."""
        if (repo, path) not in self._parsed:
            self._parsed[(repo, path)] = message_key_lines(snap.get(path, ""))
        return self._parsed[(repo, path)]

    def _own_files(self, service: str, repo: str, snap: dict[str, str]) -> list[str]:
        """그 서비스의 코드 파일(인덱스에 드는 것, 소유를 못 가르면 든다) — 서비스마다 한 번."""
        from src.knowledge import index as ix

        if service not in self._owned:
            self._owned[service] = [path for path in sorted(snap) if ix.is_indexed(path)
                                    and flowgraph.owner(path, repo, self._topology)[0] in (service, None)]
        return self._owned[service]

    def _filled(self, wsid: int | None, path: str, field: str, wsnap: dict[str, str]) -> list[tuple[int, int, str]]:
        """`filled_fields`를 (파일, 필드)마다 한 번."""
        repo = self._index.symbols[wsid].repo if wsid is not None else ""
        if (repo, path, field) not in self._fills:
            self._fills[(repo, path, field)] = filled_fields(wsnap.get(path, ""), field)
        return self._fills[(repo, path, field)]

    def _column_rename(self, snap: dict[str, str], files: list[str]) -> tuple[list[tuple[str, ...]], str]:
        """범위 파일의 컬럼 이름 변환 중 첫 것의 단계와 자리 `F(<파일>:L<n>)`(R3-5z ⑳). F는 같은 파일의 모듈 수준 함수, 아니면 import 대상 파일(레포 뿌리에서 못 찾으면
        경로 끝이 같은 파일 하나)의 것. 본문이 `re.sub`·`lower`로만 이뤄졌을 때만 — 아니면 `([], "")`."""
        for path in files:
            text = snap.get(path, "")
            for name, line in column_renames(text):
                steps = rename_steps(text, name) if "." not in name else None
                if steps is None:
                    target = _import_of(text, path, name)
                    if target is not None:
                        cands, real = target
                        found = next((c for c in cands if c in snap), None)
                        if found is None:
                            ends = [p for p in snap for c in cands if p.endswith("/" + c)]
                            found = ends[0] if len(ends) == 1 else None
                        steps = rename_steps(snap[found], real) if found is not None else None
                if steps:
                    return steps, f"{name.rsplit('.', 1)[-1]}({path}:L{line})"
        return [], ""

    def _reader_of(self, sym, resource) -> int | None:
        """토픽 읽기 자원의 받는 클래스 — `self.<속성>`으로 푼 경로(`attr:<속성>:<클래스>`, R3-5z ⑮)면 그 문자열을 정의한 클래스(부모의 구독 메서드는 진입에서 닿는
        부모 메서드로 그 범위에 든다), 아니면 그 함수의 클래스(함수면 자기)."""
        if resource.via.startswith("attr:"):
            return self._index.lookup(sym.repo, resource.via.split(":", 2)[2])
        return sym.class_id if sym.class_id is not None else sym.id

    async def _class_scope(self, name: str, *, service: str, repo: str) -> tuple[dict[str, str], list[str], int] | str:
        """클래스 하나의 범위 `(스냅샷, 파일들, 클래스)` — 클래스 파일과 진입에서 닿는 부모 메서드 파일(단일값 조회의 범위에서 컴포넌트 링크만 뺀 것). 못 고르면 그 까닭."""
        from src.knowledge import query as qy

        text = name
        if service:
            known = self._topology.services.get(service)
            if known is None:
                return f"없는 서비스 — {service}"
            text = f"{known.repo}:{name}"
        elif repo:
            text = f"{repo}:{name}"
        found = [sid for sid in qy.find(self._index, text) if self._index.symbols[sid].kind == "class"]
        if not found:
            return f"{name}: 인덱스에 없다"
        if len(found) > 1:
            return f"{name}: 여럿이다({len(found)})"
        sym = self._index.symbols[found[0]]
        snap = await self.snapshot_for(sym.repo)
        if snap is None:
            return f"{sym.repo}의 스냅샷을 못 받았다"
        files = [sym.file] if sym.file in snap else []
        for mid in qy.reachable_members(self._index, found[0])[1]:
            path = self._index.symbols[mid].file
            if path in snap and path not in files:
                files.append(path)
        return snap, files, found[0]

    async def uses(self, name: str, service: str = "") -> ProbeResult:
        from src.knowledge import query as qy

        source = f"code.uses {name}" + (f" service={service}" if service else "")
        if self._index is None:
            return ProbeResult.failed("심볼 인덱스가 없다 — `python -m src code graph`로 만든다",
                                      source=source, clock=self._clock)
        known = None
        if service:
            # 측정 #10 P1 7: 리드가 `code.resources`의 service=를 여기에도 냈다가 거부당했다 — 받아서 그 서비스의 레포 안으로 좁힌다.
            known = self._topology.services.get(service)
            if known is None:
                return ProbeResult.failed(f"없는 서비스 — {service}. 아는 것: {', '.join(sorted(self._topology.services)) or '없음'}",
                                          source=source, clock=self._clock)
        if name in self._topology.services:
            # 사내 측정 #5: 서비스 이름으로 내고 "인덱스에 없다"를 받자 같은 이름으로 또 냈다 — 어디로 가야 하는지까지 말한다.
            return ProbeResult.failed(f"{name}: 서비스 이름이다 — 서비스의 배선은 code.flow name={name!r}, 자원을 쓰는 함수는 "
                                      f"그 자원 이름(컬렉션·토픽·키)으로 code.uses", source=source, clock=self._clock)
        found = qy.uses(self._index, name)
        if known is not None:
            found = [u for u in found if self._index.symbols[u.sid].repo == known.repo]
        if not found:
            # 측정 #9: 케이스 블록의 `쓴 쪽: <클래스>`를 보고 `code.uses <클래스>`를 냈다(r2·r3) — 클래스는 자원이 아니다. 서비스 이름 때처럼
            # 어디로 가야 하는지까지 말한다.
            if any(self._index.symbols[sid].kind == "class" for sid in qy.find(self._index, name)):
                return ProbeResult.failed(f"{name}: 클래스 이름이다 — 그 클래스가 읽고 쓰는 자원은 code.resources name={name!r}, "
                                          f"자원을 쓰는 함수는 그 자원 이름(컬렉션·토픽·키)으로 code.uses", source=source, clock=self._clock)
            inside = f"({service}의 레포 {known.repo} 안에서) " if known is not None else ""
            return ProbeResult.failed(f"{name}: 이 이름의 자원을 쓰거나 읽는 함수가 인덱스에 없다{inside} — "
                                      f"<데이터 흐름>이나 증거에 나온 이름 그대로 써라", source=source, clock=self._clock)
        lines = qy.uses_lines(self._index, self._qgraph, found, where=self._where)
        return ProbeResult.succeeded("\n".join(lines), source=source, clock=self._clock)

    async def flow(self, name: str) -> ProbeResult:
        source = f"code.flow {name}"
        if self._flow_graph is None:
            return ProbeResult.failed("흐름 그래프가 없다 — `python -m src code graph`로 만든다",
                                      source=source, clock=self._clock)
        near = flowgraph.neighbors(self._flow_graph, name, depth=1)
        if not near:
            return ProbeResult.failed(
                f"{name}: 그래프에 없다 — <데이터 흐름>이나 증거에 나온 이름 그대로 써라",
                source=source, clock=self._clock)
        services = [n["id"] for n in self._flow_graph["nodes"] if n.get("type") == "service" and name in (n["id"], n["label"])]
        if services:
            # 서비스는 엣지 나열이 아니라 관계별 요약(사내 측정 #5: 684줄이 40줄에서 잘렸다). 자원은 전처럼 엣지.
            return ProbeResult.succeeded("\n".join(flowgraph.service_summary(self._flow_graph, services[0])),
                                         source=source, clock=self._clock)
        lines, left = flowgraph.neighbor_lines(self._flow_graph, near)
        return ProbeResult.succeeded(
            "\n".join(lines), source=source, clock=self._clock,
            truncated_reason=f"{left}줄 더 있다 — 관계가 많은 이름이다" if left else None)

    async def trace(self, endpoint: str) -> ProbeResult:
        source = f"code.trace {endpoint}"
        if self._flow_graph is None:
            return ProbeResult.failed("흐름 그래프가 없다 — `python -m src code graph`로 만든다",
                                      source=source, clock=self._clock)
        endpoint = flowgraph.endpoint_path(endpoint)
        node_id = flowgraph.endpoint_id(endpoint)
        if not any(n["id"] == node_id for n in self._flow_graph.get("nodes", [])):
            return ProbeResult.failed(
                f"{endpoint}: 그래프의 끝점에 없다 — 등재 항목의 path나 증거에 나온 path 그대로 써라",
                source=source, clock=self._clock)
        lines = flowgraph.trace_lines(self._flow_graph, node_id)
        if lines is None:
            return ProbeResult.failed(
                f"{endpoint}: 추적이 안 된 끝점이다 — 라우트 선언을 못 찾았거나 서빙 서비스를 모른다. "
                f"code.grep으로 핸들러를 찾아 code.read로 본다", source=source, clock=self._clock)
        return ProbeResult.succeeded("\n".join(lines), source=source, clock=self._clock)

    def service_names(self) -> tuple[str, ...]:
        """브리핑이 목록과 예시에 박을 이름들. **호출부가 토폴로지를 뒤지지 않게** 한다."""
        return tuple(sorted(self._topology.services))

    def service_roles(self) -> dict[str, str]:
        """이름 → 역할. 역할이 빈 서비스는 뺀다 — 빈 괄호는 정보가 아니라 소음이다."""
        return {name: svc.role for name, svc in sorted(self._topology.services.items())
                if svc.role}

    def describe(self) -> str:
        return f"code({self._gbm}/{self._fct}, 서비스 {len(self._topology.services)}개)"

    # ── 흐름 그래프(11c) 재료 ────────────────────────────────────

    def pinned(self) -> dict[str, str]:
        """레포 → 이 사이트의 배포 커밋(참조 그대로). 같은 레포는 커밋도 같다."""
        out: dict[str, str] = {}
        for name, svc in sorted(self._topology.services.items()):
            out.setdefault(svc.repo, self._deployment.pin_for(name, fct=self._fct).commit)
        return out

    async def flow_names(self) -> tuple[list[Name], list[str]]:
        """모든 서비스의 합친 config에서 뽑은 이름들(어느 서비스가 가졌는지 포함)과, 못 읽은
        서비스의 사유. 같은 레포의 서비스라도 환경변수로 고른 층이 다르면 합친 config가
        다르다 — 그래서 이름마다 서비스를 기억한다."""
        found: dict[tuple, Name] = {}
        holders: dict[tuple, set[str]] = {}
        evidence: dict[tuple, list] = {}
        problems = []
        for service in sorted(self._topology.services):
            got = await self._layers(service, f"code.config {service}")
            if isinstance(got, ProbeResult):
                problems.append(f"{service}: {got.error}")
                continue
            _, layers, _, _ = got
            merged = merge_target([(path, value) for path, _, value in layers])
            for n in names_from_config(merged, self._topology.flow.sources):
                key = (n.kind, n.value, n.key_path)
                found.setdefault(key, n)
                holders.setdefault(key, set()).add(service)
                where = _evidence(layers, n.value)
                if where:
                    evidence.setdefault(key, []).append((service, *where))
        return ([replace(n, services=tuple(sorted(holders[k])),
                         evidence=tuple(sorted(evidence.get(k, []))))
                 for k, n in found.items()], problems)

    async def flow_hits(self, patterns: list[str], *,
                        progress: Callable[[str], None] | None = None
                        ) -> tuple[dict[str, list[Hit]], list[str]]:
        """배포 커밋의 **스냅샷에서**(11e-3) `git grep -n -F -C1`과 같은 히트를 — `(패턴 → 히트, 잘림 사유)`.
        스냅샷을 못 받으면 `git grep`을 레포마다 몇 번(패턴 `FLOW_CHUNK`개씩)으로.

        패턴마다 한 번씩 띄우면 이름 100개·레포 3개에 600번이고, 20개씩 묶어도 사내는 레포당 19번 × 5레포 =
        231초였다 — 본문은 이미 스냅샷에 있다. 히트는 줄 본문에 패턴이 들어 있는지로 패턴별로 나눈다
        — `-F`라 git이 맞춘 것도 정확히 그 부분 문자열이다. 잘린 결과는 버리지 않고 사유로
        돌려준다(그래프에 엣지가 빠졌을 수 있다) — 스냅샷 길에서는 못 본 submodule이 그 사유다. 실패한 레포는
        조용히 빈다 — `code status`가 레포 상태를 따로 말한다. 앞뒤 한 줄은 `Hit.context`로 간다.
        """
        table: dict[str, list[Hit]] = {p: [] for p in patterns}
        notes: list[str] = []
        chunks = [patterns[i:i + FLOW_CHUNK] for i in range(0, len(patterns), FLOW_CHUNK)]
        for repo, commit in self.pinned().items():
            snap, unseen = await self._snapshot_result(repo)
            if snap is not None:
                if progress:
                    progress(f"{repo}: 코드에서 이름 찾는 중 (패턴 {len(patterns)}개, 스냅샷에서)")
                if unseen:
                    notes.append(f"{repo}: 코드 찾기가 잘렸다({unseen}) — 그래프에 엣지가 빠졌을 수 있다")
                for hit in grep_snapshot(repo, commit, snap, patterns, fixed=True, context=1):
                    for p in patterns:
                        if p in hit.text:
                            table[p].append(hit)
                continue
            if progress:
                progress(f"{repo}: 코드에서 이름 찾는 중 (패턴 {len(patterns)}개, git grep {len(chunks)}번)")
            for chunk in chunks:
                got = await self._reader.grep(repo, commit, chunk, context=1, fixed=True,
                                              max_lines=FLOW_MAX_LINES, max_chars=FLOW_MAX_CHARS)
                if got.status == "error" or not isinstance(got.data, str):
                    continue
                if not got.envelope.complete:
                    notes.append(f"{repo}: 코드 찾기가 잘렸다({got.envelope.truncated_reason}) — "
                                 f"그래프에 엣지가 빠졌을 수 있다")
                for hit in parse_grep(repo, commit, got.data):
                    for p in chunk:
                        if p in hit.text:
                            table[p].append(hit)
        return table, notes

    async def route_hits(self, *, progress: Callable[[str], None] | None = None
                         ) -> tuple[list[Hit], list[str]]:
        """배포 커밋의 스냅샷에서 라우트 선언 줄(FastAPI 모양)을 — 스냅샷이 없으면 레포마다 `git grep -n`(정규식) 한 번.
        `(히트, 잘림 사유)`. 조립은 `flow.routes_from_hits`가 한다 — 여기는 줄을 모을 뿐이다."""
        hits: list[Hit] = []
        notes: list[str] = []
        for repo, commit in self.pinned().items():
            if progress:
                progress(f"{repo}: 라우트 선언 찾는 중")
            snap, unseen = await self._snapshot_result(repo)
            if snap is not None:
                if unseen:
                    notes.append(f"{repo}: 라우트 찾기가 잘렸다({unseen}) — 끝점이 빠졌을 수 있다")
                hits += grep_snapshot(repo, commit, snap, list(flowgraph.ROUTE_REGEXES), fixed=False)
                continue
            got = await self._reader.grep(repo, commit, list(flowgraph.ROUTE_PATTERNS),
                                          max_lines=FLOW_MAX_LINES, max_chars=FLOW_MAX_CHARS)
            if got.status == "error" or not isinstance(got.data, str):
                continue
            if not got.envelope.complete:
                notes.append(f"{repo}: 라우트 찾기가 잘렸다({got.envelope.truncated_reason}) — "
                             f"끝점이 빠졌을 수 있다")
            hits += parse_grep(repo, commit, got.data)
        return hits, notes

    async def snapshot_for(self, repo: str) -> dict[str, str] | None:
        """그 레포의 배포 커밋 스냅샷. 못 받으면 None — 호출자가 `show`로 간다."""
        return (await self._snapshot_result(repo))[0]

    async def _snapshot_result(self, repo: str) -> tuple[dict[str, str] | None, str]:
        """`(파일들 또는 None, 못 본 것의 사유)` — 한 번만 받는다."""
        commit = self.pinned()[repo]
        key = (repo, commit)
        if key not in self._snapshots:
            got = await self._reader.snapshot(repo, commit)
            ok = got.status == "ok" and isinstance(got.data, dict)
            self._snapshots[key] = (got.data if ok else None, (got.envelope.truncated_reason or "") if ok else "")
        return self._snapshots[key]

    def _layer_paths(self, fct: str) -> list[str]:
        """그 사이트가 볼 층. `fct=""`는 **GBM 층만**(`{fct}`가 든 경로를 뺀다) — 그래프의 기준값이다."""
        if fct:
            return self._topology.resolved_config_paths(self._gbm, fct)
        return [p.replace("{gbm}", self._gbm) for p in self._topology.config_paths if "{fct}" not in p]

    async def _layers_in(self, service: str, fct: str):
        """`_layers`와 같은 `[(경로, 원문, 값)]`을 **이미 받은 스냅샷에서** — 사이트 28개 × 서비스 × 층을 git에 다시 묻지 않기 위해서다(`code graph`는
        흐름 히트를 위해 스냅샷을 어차피 받는다). 스냅샷이 아직 없으면 **받지 않고** 그 경로들만 `show`로, 경로마다 한 번(R3-5v ③ — 검토 회신 11-03 7: 걷기의
        다른 사이트 조회가 이름 목록 하나 때문에 레포 전체 스냅샷(사내 12초)을 받아 걷기 30초 상한을 먹었다). 같은 결과다. 못 읽으면 실패 `ProbeResult`."""
        source = f"code.config {service}" + (f" @{fct}" if fct else " @gbm")
        resolved = self._resolve(service, source)
        if isinstance(resolved, ProbeResult):
            return resolved
        known, commit, _ = resolved
        wanted = self._layer_paths(fct)
        if not wanted:
            return ProbeResult.failed("config_paths가 선언돼 있지 않다", source=source, clock=self._clock)
        taken = self._snapshots.get((known.repo, self.pinned()[known.repo]))
        snap = taken[0] if taken is not None else None
        layers = []
        for path in wanted:
            if snap is not None:
                text = snap.get(path)
            else:
                text = await self._layer_text(known.repo, commit, path)
            if text is None:
                continue                    # 없는 층은 정상이다(층은 선택)
            value, _ = parse_layer(path, text)
            if value is not None:
                layers.append((path, text, value))
        if not layers:
            return ProbeResult.failed(f"쓸 수 있는 config 층이 없다 — 찾은 자리: {', '.join(wanted)}",
                                      source=source, clock=self._clock)
        return layers

    async def _layer_text(self, repo: str, commit: str, path: str) -> str | None:
        """층 파일 하나를 통째로 — 경로마다 한 번만 git을 띄운다. 없거나 잘렸으면 None(없는 층은 정상이다)."""
        key = (repo, commit, path)
        if key not in self._layer_texts:
            got = await self._reader.show(repo, commit, path, whole=True)
            self._layer_texts[key] = got.data if got.status == "ok" and got.envelope.complete and isinstance(got.data, str) else None
        return self._layer_texts[key]

    async def names_for(self, fct: str) -> tuple[list[Name], list[str]]:
        """`flow_names`와 같은 이름들을 **그 사이트의 층**(스냅샷)에서. `fct=""`면 GBM 층만."""
        found: dict[tuple, Name] = {}
        holders: dict[tuple, set[str]] = {}
        evidence: dict[tuple, list] = {}
        problems = []
        for service in sorted(self._topology.services):
            got = await self._layers_in(service, fct)
            if isinstance(got, ProbeResult):
                problems.append(f"{service}: {got.error}")
                continue
            merged = merge_target([(path, value) for path, _, value in got])
            for n in names_from_config(merged, self._topology.flow.sources):
                key = (n.kind, n.value, n.key_path)
                found.setdefault(key, n)
                holders.setdefault(key, set()).add(service)
                where = _evidence(got, n.value)
                if where:
                    evidence.setdefault(key, []).append((service, *where))
        return ([replace(n, services=tuple(sorted(holders[k])), evidence=tuple(sorted(evidence.get(k, []))))
                 for k, n in found.items()], problems)

    async def site_overrides(self, fct: str, base: list[Name]) -> list[dict]:
        """그 사이트 층이 GBM 기준(`base`)과 **다르게** 정한 값만 — `sites/<fct>.json`의 내용(`flow.site_rows`: 서비스마다 그 서비스의 GBM 값과
        견준다, R3-5f ①)."""
        mine, _ = await self.names_for(fct)
        return flowgraph.site_rows(mine, base)

    def source_for(self, repo: str) -> "_GitSource":
        """추적기(`knowledge.trace`)의 `Source` — 그 레포의 배포 커밋에서 파일과 리터럴 grep."""
        return _GitSource(self._reader, repo, self.pinned()[repo], shared=self.snapshot_for)

    # ── 서비스 해석 ──────────────────────────────────────────────

    def _resolve(self, service: str, source: str):
        """서비스 이름 → `(레포, 커밋, 선언인가)`. 못 찾으면 `ProbeResult`."""
        known = self._topology.services.get(service)
        if known is None:
            return ProbeResult.failed(
                f"없는 서비스 — {service}. 아는 것: "
                f"{', '.join(sorted(self._topology.services)) or '없음'}",
                source=source, clock=self._clock)
        pin = self._deployment.pin_for(service, fct=self._fct)
        return known, pin.commit, pin.how

    def _pinned(self, source: str, commit: str, how: str) -> str:
        """증거에 **어느 커밋을 읽었는지**가 남아야 판정을 되짚을 수 있다."""
        return f"{source} @ {commit[:12]}" + ("" if how == "declared" else " (가정)")

    async def pipeline_here(self, class_name: str) -> str:
        """이 사이트에서 그 클래스의 파이프라인이 도는가 — 돌면 빈 문자열, 아니면 그 사실 한 줄(R3-5v ② — 검토 회신 11-03 3: 다른 사이트 값이 댄 쓴 쪽
        `<포장 계획 클래스>`는 두 사이트에만 켜져 있었는데 이 사이트 키의 쓴 쪽으로 채워 토픽까지 이었다). 이 사이트의 병합 config에서 클래스 키 값이 그 클래스인
        항목(토폴로지 `pipelines`)의 켜짐 값을 본다. 켜짐이 GBM 층에서만 오면(사이트 층이 안 덮는다) 이 사이트 배포 커밋의 그 클래스 파일에 정의가 있는지
        git으로 — GBM 층의 항목은 모든 사이트에 같지만 배포 커밋은 사이트마다 다르다. 사이트 층이 켰으면 그 사이트가 일부러 켠 것이다. 선언이 없으면 확인할
        수 없다는 사실을 돌려준다(걷기가 채우지 않게). 던지지 않는다."""
        try:
            return await self._pipeline_here(class_name)
        except Exception as exc:                                    # noqa: BLE001
            return f"이 사이트에서 도는지 확인하지 못했다({type(exc).__name__})"

    async def _pipeline_here(self, class_name: str) -> str:
        spec = self._topology.pipelines
        if spec is None:
            return "이 사이트에서 도는지 확인할 선언이 없다(토폴로지 pipelines)"
        services = sorted(self.class_services().get(class_name, ()))
        if not services:
            return f"인덱스에 {class_name}의 서비스가 없다"
        base = set(self._layer_paths(""))
        found, unread = [], []
        for service in services:
            got = await self._layers_in(service, self._fct)
            if isinstance(got, ProbeResult):
                unread.append(f"{service}: {got.error}")
                continue
            merged = merge_target([(path, value) for path, _, value in got])
            site_values = [value for path, _, value in got if path not in base]
            for where, entry in _entries_naming(merged, spec.class_key, class_name):
                by_site = any(_has_path(value, [*where, spec.enabled_key]) for value in site_values)
                found.append((service, where, entry.get(spec.enabled_key), by_site))
        if not found:
            if unread and len(unread) == len(services):
                return f"이 사이트 config를 못 읽었다 — {unread[0]}"
            return f"이 사이트 config에 {class_name} 파이프라인이 없다"
        on = [f for f in found if _truthy(f[2])]
        if not on:
            _, where, enabled, _ = found[0]
            return f"이 사이트 config에서 {class_name} 파이프라인이 꺼져 있다({'.'.join([*where, spec.enabled_key])}={json.dumps(enabled, ensure_ascii=False)})"
        if any(by_site for *_, by_site in on):
            return ""
        return await self._defined_at_pin(class_name, on[0][0])

    async def routed_types(self, class_name: str) -> str:
        """그 클래스가 라우터의 유형표를 거쳐 받으면 그 사실 한 줄 `유형 <N>개가 섞인 토픽 — <그 클래스의 유형들> 유형의 메시지 수는 세지 않았다`, 아니면 빈
        문자열(R3-5w ② — 측정 #31 a: `<원천 토픽>`은 라우터가 여러 유형을 나눠 보내는 토픽이라 `정상 — 남은 메시지 10만`이 그 유형의 메시지가 오는지를 말하지
        않았고 판정이 처리 서비스를 탓했다). 그 클래스의 파이프라인 항목 이름(이 사이트 병합 config에서 클래스 키 값이 그 클래스인 항목)을 값이나 이름으로 가진
        파이프라인 열거 멤버가 유형표 짝에 있으면 라우터를 거친다. 짝 목록의 유형이 하나뿐이면 섞이지 않았다. 선언(토폴로지 `pipelines.router`)이 없으면 빈 문자열 —
        모른다(전처럼). 던지지 않는다 — 확인이 실패하면 그 사실을 돌려준다(정상이라 쓰지 않게)."""
        if class_name not in self._routed:
            try:
                self._routed[class_name] = await self._routed_types(class_name)
            except Exception as exc:                                # noqa: BLE001
                self._routed[class_name] = f"라우터 유형표를 확인하지 못했다({type(exc).__name__})"
        return self._routed[class_name]

    async def _routed_types(self, class_name: str) -> str:
        found = await self._class_types(class_name)
        if found is None:
            return ""
        hit, kinds, _ = found
        if hit and len(kinds) > 1:
            # 유형 이름이 행에 보이니 리드가 그것을 토픽으로 넣었다(측정 #33 1) — 토픽이 아니라는 것과 그 유형만 세는 읽기를 같이 말한다(R3-5z ④).
            return (f"유형 {len(kinds)}개가 섞인 토픽 — {'·'.join(hit)} 유형의 메시지 수는 세지 않았다"
                    "(유형 이름은 토픽이 아니다 — 그 유형만 세는 읽기는 kafka.count_type {topic, class})")
        return ""

    def value_status(self) -> tuple[str, frozenset[str]] | None:
        """키 값의 상태 자리와 성공 값들(토폴로지 `value_status`, R3-5z ⑤) — 없으면 None."""
        spec = self._topology.value_status
        return (spec.field, frozenset(spec.success)) if spec is not None else None

    def type_names(self) -> frozenset[str]:
        """걸으며 푼 유형표의 유형 열거 멤버 이름(R3-5z ④) — 리드가 그 이름을 토픽으로 넣으면 받기 전에 반려한다(측정 #33 1). 푼 표가 없으면(섞인 토픽을 안
        만났다) 빈 집합."""
        return frozenset(name for _, kinds_of, _ in self._router_tables.values() for name in kinds_of)

    def type_field(self) -> str | None:
        """유형 세기의 유형 칸(토폴로지 `pipelines.router.type_field`) — 없으면 None. 걷기가 섞인 토픽 행을 셀지를 이것으로 정한다(R3-5y ④)."""
        spec = self._topology.pipelines
        return spec.router.type_field if spec is not None and spec.router is not None else None

    async def type_count_spec(self, class_name: str) -> tuple[str, list[str], list[str]] | str:
        """유형 세기(R3-5y ③)의 인자 `(유형 칸, 셀 값들, 유형 멤버 이름들)` 또는 못 세는 까닭. 값은 유형 열거 멤버의 **값**이다 — 라우터가 그 값으로 가른다(측정 #32
        회신의 답 2: 이름이 아니다). 리드는 값을 대지 않는다 — 클래스만 받고 여기서 푼다. 유형 칸은 토폴로지 `pipelines.router.type_field`(사내 값은 사내
        토폴로지에만). 멤버 값이 리터럴이 아니면 셀 값을 모른다. 던지지 않는다."""
        try:
            spec = self._topology.pipelines
            router = spec.router if spec is not None else None
            if router is None or not router.type_field:
                return "유형 칸 선언 없음(토폴로지 pipelines.router.type_field) — 셀 수 없다"
            found = await self._class_types(class_name)
            if found is None:
                return f"{class_name}은 라우터 유형표를 거치지 않는다 — 셀 유형이 없다"
            hit, _, kinds_of = found
            unknown = [name for name in hit if not kinds_of.get(name)]
            if unknown:
                return f"유형 열거 멤버 {', '.join(unknown)}의 값이 리터럴이 아니다 — 셀 값을 모른다"
            return router.type_field, [kinds_of[name] for name in hit], hit
        except Exception as exc:                                    # noqa: BLE001
            return f"라우터 유형표를 확인하지 못했다({type(exc).__name__})"

    async def _class_types(self, class_name: str):
        """그 클래스가 유형표에서 짝인 것 `(유형 멤버 이름들, 짝 목록의 유형 전부, 유형 열거 멤버 이름 → 값)` — 선언이 없거나 라우터를 거치지 않으면 None. 못
        읽으면 던진다(부르는 쪽이 그 사실로 바꾼다)."""
        spec = self._topology.pipelines
        router = spec.router if spec is not None else None
        if router is None:
            return None
        wanted: set[str] = set()
        repos: dict[str, str] = {}
        for service in sorted(self.class_services().get(class_name, ())):
            got = await self._layers_in(service, self._fct)
            if isinstance(got, ProbeResult):
                continue
            merged = merge_target([(path, value) for path, _, value in got])
            wanted |= {where[-1] for where, _ in _entries_naming(merged, spec.class_key, class_name) if where}
            known = self._topology.services[service]
            repos.setdefault(known.repo, self._deployment.pin_for(service, fct=self._fct).commit or self._deployment.default_ref)
        if not wanted:
            return None
        for repo, commit in sorted(repos.items()):
            members, kinds_of, pairs = await self._router_table(repo, commit, router)
            mine = {m for m, v in members.items() if m in wanted or v in wanted}
            kinds = {t for t, _ in pairs}
            hit = sorted({t for t, flows in pairs if mine & set(flows)})
            if hit:
                return hit, kinds, kinds_of
        return None

    async def _router_table(self, repo: str, commit: str, router) -> tuple[dict[str, str], dict[str, str], list[tuple[str, tuple[str, ...]]]]:
        """그 커밋의 유형표 — 파이프라인 열거 멤버(이름 → 값), 유형 열거 멤버(이름 → 값 — 유형 세기가 메시지와 견주는 것), 짝 목록. (레포, 커밋)마다 한 번 푼다(R3-5x ③ — 측정 #32 사전 점검 3: 클래스마다 git grep·show를
        다시 띄워 걷기 하나에 35번, 약 1.3초였다; 배치의 첫 걷기는 캐시가 차가워 시간 상한에 걸렸다). 못 읽으면 던진다 — `routed_types`가 그 사실로 바꾸고,
        실패는 캐시하지 않는다."""
        key = (repo, commit, router.type_enum, router.pipeline_enum)
        if key not in self._router_tables:
            got = await self._reader.grep(repo, commit, [f"class {router.pipeline_enum}", f"class {router.type_enum}", f"{router.type_enum}."], fixed=True,
                                          max_lines=FLOW_MAX_LINES, max_chars=FLOW_MAX_CHARS)
            if got.status != "ok" or not isinstance(got.data, str):
                raise RuntimeError(got.error or "grep 실패")
            files = sorted({hit.file for hit in parse_grep(repo, commit, got.data) if hit.file.endswith(_CODE_SUFFIX)})
            members: dict[str, str] = {}
            kinds_of: dict[str, str] = {}
            pairs: list[tuple[str, tuple[str, ...]]] = []
            for path in files:
                shown = await self._reader.show(repo, commit, path, whole=True)
                if shown.status != "ok" or not isinstance(shown.data, str):
                    continue
                try:
                    tree = ast.parse(shown.data)
                except SyntaxError:
                    continue
                members.update(_enum_members(tree, router.pipeline_enum))
                kinds_of.update(_enum_members(tree, router.type_enum))
                pairs += _type_pairs(tree, router.type_enum, router.pipeline_enum)
            self._router_tables[key] = (members, kinds_of, pairs)
        return self._router_tables[key]

    async def _defined_at_pin(self, class_name: str, service: str) -> str:
        """이 사이트 배포 커밋의 그 클래스 파일에 정의가 있나 — 있으면 빈 문자열."""
        known = self._topology.services[service]
        files = sorted({s.file for s in self._index.symbols if s.kind == "class" and s.name == class_name and s.repo == known.repo})
        if not files:
            return f"인덱스에 {class_name}의 파일이 없다"
        commit = self._deployment.pin_for(service, fct=self._fct).commit or self._deployment.default_ref
        got = await self._reader.show(known.repo, commit, files[0], whole=True)
        if got.status != "ok" or not isinstance(got.data, str):
            return f"이 사이트 배포 커밋 {commit[:12]}에 {files[0]} 파일이 없다 — {class_name} 정의가 아직 배포되지 않았을 수 있다"
        try:
            tree = ast.parse(got.data)
        except SyntaxError:
            return f"이 사이트 배포 커밋 {commit[:12]}의 {files[0]}를 파싱하지 못했다"
        if not any(isinstance(node, ast.ClassDef) and node.name == class_name for node in ast.walk(tree)):
            return f"이 사이트 배포 커밋 {commit[:12]}의 {files[0]}에 {class_name} 정의가 없다 — 아직 배포되지 않았을 수 있다"
        return ""

    def _elsewhere(self, path: str, repo: str) -> str:
        """`code.read`가 git에서 실패했을 때의 꼬리 — 인덱스가 이 경로를 **다른 레포**의 모듈로 알면 그 서비스를 말한다(측정 #8 P1 5: 리드가
        `code.uses` 증거의 경로를 다른 서비스 이름으로 읽어 git의 `fatal: path`만 받았다). 어느 레포에도 없는 경로면 인덱스에서 **같은 파일 이름**의
        모듈을 댄다(R3-5u ③ — 측정 #30 재측정: 리드가 3/3회 같은 틀린 디렉터리로 읽어 `fatal: path`만 받았다). 경로가 없다고 단정하지는 않는다 —
        인덱스와 배포 커밋이 다를 수 있다; 인덱스가 이 레포의 그 경로를 알면 꾸미지 않고, 아니면 인덱스가 아는 같은 이름을 말할 뿐이다."""
        if self._index is None:
            return ""
        modules = [s for s in self._index.symbols if s.kind == "module"]
        repos = sorted({s.repo for s in modules if s.file == path and s.repo != repo})
        if repos:
            other = repos[0]
            svc = flowgraph.owner(path, other, self._topology)[0]
            svcs = [svc] if svc else sorted(n for n, s in self._topology.services.items() if s.repo == other)
            if not svcs:
                return f" — 이 경로는 {other} 레포에 있다(토폴로지에 그 레포의 서비스가 없다)"
            return f" — 이 경로는 {'·'.join(svcs)}({other})에 있다 — service={svcs[0]!r}로 다시 내라"
        if any(s.file == path and s.repo == repo for s in modules):
            return ""
        base = path.rsplit("/", 1)[-1]
        same = sorted({(s.repo, s.file) for s in modules if s.file != path and s.file.rsplit("/", 1)[-1] == base})
        # 경로 끝 이름과 맞는 클래스를 정의한 파일(R3-5z ⑨ — 측정 #33 4: 리드가 부모 클래스 파일 경로를 지어냈고 같은 실패 읽기를 또 냈다; 실제 경로는 이미 읽은 파일의
        # import 줄에 있었다). `base_pipeline.py` ↔ `BasePipeline` — 밑줄·대소문자를 떼고 같은 이름. 같은 파일 이름이 먼저, 합쳐 다섯.
        stem = base.rsplit(".", 1)[0].replace("_", "").lower()
        defined = sorted({(s.repo, s.file, s.name) for s in self._index.symbols
                          if s.kind == "class" and (s.repo, s.file) not in same and s.name.replace("_", "").lower() == stem})
        if not same and not defined:
            return ""

        def shown(r: str, f: str, cls: str = "") -> str:
            svc = flowgraph.owner(f, r, self._topology)[0]
            inner = ", ".join(x for x in ((f"class {cls}" if cls else ""), (f"service={svc!r}" if svc else "")) if x)
            return f"{r}:{f}" + (f"({inner})" if inner else "")

        named = [shown(r, f) for r, f in same][:5]
        classed = [shown(r, f, c) for r, f, c in defined][:5 - len(named)]
        parts = ([f"인덱스에 같은 이름의 파일: {', '.join(named)}"] if named else []) + ([f"경로 끝 이름과 맞는 클래스를 정의한 파일: {', '.join(classed)}"] if classed else [])
        left = len(same) + len(defined) - len(named) - len(classed)
        return f" — {' · '.join(parts)}{f' 외 {left}' if left else ''} — 그 path로 다시 내라"

    # ── action 넷 ────────────────────────────────────────────────

    async def services(self) -> ProbeResult:
        """무엇을 조사할 수 있나. **인자가 없는 것이 정상이다** — 발견용이다."""
        source = f"code.services {self._gbm}"
        rows = []
        for name, service in sorted(self._topology.services.items()):
            pin = self._deployment.pin_for(name, fct=self._fct)
            rows.append({"service": name, "repo": service.repo, "role": service.role,
                         "commit": pin.commit[:12],
                         **({"selects": service.selects} if service.selects else {})})
        return ProbeResult.succeeded(rows, source=source, clock=self._clock)

    async def config(self, service: str, *, key: str | None = None) -> ProbeResult:
        """그 서비스가 배포 시점에 **실제로 보는 설정.** 층을 전부 합친 결과다.

        `key`면 그 자리만 통째로. 없이 불렀는데 상한을 넘으면 키 지도만 — 사내 실측에서 통째 덤프는 첫 키에서
        잘렸고 리드는 그 뒤에 무엇이 있는지 몰라 좁혀 물을 수도 없었다.
        """
        source = f"code.config {service}" + (f" key={key}" if key else "")
        got = await self._layers(service, source)
        if isinstance(got, ProbeResult):
            return got
        _, layers, broken, source = got
        read = " → ".join(path for path, _, _ in layers)
        merged = merge_target([(path, value) for path, _, value in layers])
        # 깨진 층이 있으면 **합친 결과가 틀렸다.** 그걸 완전하다고 적으면
        # 리드가 "이 설정은 이렇다"를 단정한다.
        problems = [" · ".join(broken) + " — 합친 값이 실제와 다를 수 있다"] if broken else []
        if key:
            ok, picked = select(merged, key)
            if not ok:
                return ProbeResult.failed(picked, source=f"{source} [{read}]", clock=self._clock)
            merged = picked
        elif len(json.dumps(merged, ensure_ascii=False)) > _CONFIG_INLINE_CHARS:
            # 지도의 경로를 컬렉션 이름으로 쓴 사내 측정 #5 — 지도가 스스로 말하고(`_주의`가 첫 키), 실행기도 막는다(`runner_probe`).
            merged = {"_주의": "아래 경로는 설정 안의 위치이지 컬렉션·키 이름이 아니다 — 그 자리의 값은 code.config key=<경로>로 읽는다",
                      "_키_지도": key_map(merged)}
            problems.append(f"합친 설정이 {_CONFIG_INLINE_CHARS}자를 넘어 키 지도만 실었다 — "
                            f"key=<지도의 경로>로 그 부분을 통째로 읽어라")
        return ProbeResult.succeeded(
            merged, source=f"{source} [{read}]", clock=self._clock,
            truncated_reason=" · ".join(problems) if problems else None)

    async def _layers(self, service: str, source: str):
        """그 서비스의 config 층들 — `(커밋, [(경로, 원문, 값)], 깨진 층, source)`. 못 읽으면
        실패 `ProbeResult`. `config()`와 `flow_names()`가 같이 쓴다 — 근거 줄을 찾으려면
        합친 값만이 아니라 **어느 층의 몇 번째 줄**인지가 필요하다."""
        resolved = self._resolve(service, source)
        if isinstance(resolved, ProbeResult):
            return resolved
        known, commit, how = resolved
        source = self._pinned(source, commit, how)

        wanted = self._topology.resolved_config_paths(self._gbm, self._fct)
        if not wanted:
            return ProbeResult.failed(
                f"config_paths가 선언돼 있지 않다 — knowledge/topology/{self._gbm}.json에 "
                f"이름이 사는 파일들을 적어야 한다",
                source=source, clock=self._clock)

        layers, broken = [], []
        for path in wanted:
            # **통째로 읽는다.** 잘린 JSON은 못 쓴다 — 400줄 상한에 걸린 층을
            # 그냥 파싱하면 "JSON이 아니다"가 나오고, 그 말은 **대상 파일이
            # 깨졌다**는 뜻으로 읽힌다. 사내에서 실제로 그랬다.
            got = await self._reader.show(known.repo, commit, path, whole=True)
            if got.status == "error":
                continue                    # 없는 층은 **정상이다**(층은 선택)
            if not got.envelope.complete:
                # **파싱하기 전에** 본다. 우리가 자른 것을 대상 탓으로 돌리지 않는다.
                broken.append(f"{path}: 우리가 잘라서 읽었다 — "
                              f"{got.envelope.truncated_reason}. 이 층은 안 썼다")
                continue
            value, why = parse_layer(path, got.data)
            if value is None:
                broken.append(why)
                continue
            layers.append((path, got.data, value))

        if not layers:
            # **왜 없는지까지 말한다.** 읽다가 실패한 층이 있으면 그게 원인이고,
            # 그걸 빼면 "경로가 틀렸다"로 읽혀서 사람이 맞는 경로를 고치러 간다.
            why = (" · ".join(broken) if broken
                   else f"찾은 자리: {', '.join(wanted)}. `code status`를 보라")
            return ProbeResult.failed(
                f"쓸 수 있는 config 층이 하나도 없다 — {why}",
                source=source, clock=self._clock)
        return commit, layers, broken, source

    async def grep(self, patterns: list[str], service: str = "") -> ProbeResult:
        """**이 이름을 누가 쓰나.** 11a가 존재하는 이유다.

        `service`를 안 주면 모든 레포를 본다 — 이름이 어느 서비스 것인지 모르는
        상태가 정상이기 때문이다(decisions ⑮).
        """
        source = f"code.grep {patterns}" + (f" in {service}" if service else "")
        if not patterns:
            return ProbeResult.failed("찾을 문자열이 없다", source=source, clock=self._clock)

        if service:
            resolved = self._resolve(service, source)
            if isinstance(resolved, ProbeResult):
                return resolved
            known, commit, how = resolved
            targets = [(service, known.repo, commit, how, known.path)]
        else:
            # 레포가 같으면 커밋도 같다(코드는 GBM 단위로 같다) — 한 번만 본다.
            seen, targets = set(), []
            for name, known in sorted(self._topology.services.items()):
                pin = self._deployment.pin_for(name, fct=self._fct)
                key = (known.repo, pin.commit)
                if key in seen:
                    continue
                seen.add(key)
                targets.append((name, known.repo, pin.commit, pin.how, ""))

        chunks, docs, problems, complete = [], [], [], True
        for _, repo, commit, how, path in targets:
            # 리더의 기본 상한(400줄)보다 크게 받는다 — 자르는 것은 코드 줄을 앞세운 뒤 우리가 한다(`_LINES`).
            got = await self._reader.grep(repo, commit, patterns, path=path,
                                          max_lines=_GREP_RAW_LINES, max_chars=_GREP_RAW_CHARS)
            if got.status == "error":
                problems.append(f"{repo}: {got.error}")
                continue
            if not got.envelope.complete:
                complete = False
                problems.append(f"{repo}: {got.envelope.truncated_reason}")
            code_lines, doc_lines = split_doc_lines(got.data, commit)
            head = f"# {repo} @ {commit[:12]}"
            if code_lines:
                chunks.append("\n".join([head, *code_lines]))
            if doc_lines:
                docs.append("\n".join([head, *doc_lines]))
        if docs:
            chunks.append("# ── 문서 줄(" + "·".join(_DOC_SUFFIXES) + ") — 코드 줄 뒤에 둔다 ──")
            chunks += docs

        lines = "\n".join(chunks).splitlines()
        if len(lines) > _LINES:
            lines, complete = lines[:_LINES], False
            problems.append(f"{_LINES}줄에서 끊음(코드 줄 먼저)")
        text = "\n".join(lines)
        if len(text) > _MAX_CHARS:
            text, complete = text[:_MAX_CHARS], False
            problems.append(f"{_MAX_CHARS}자에서 끊음")
        if not chunks and problems and len(problems) == len(targets):
            # 전부 실패했으면 "못 찾았다"가 아니라 **못 봤다**이다(⑪).
            return ProbeResult.failed(" · ".join(problems), source=source,
                                      clock=self._clock)
        return ProbeResult.succeeded(
            text, source=source, clock=self._clock,
            truncated_reason=(" · ".join(problems) + " — 더 있을 수 있다"
                              if (problems or not complete) else None))

    async def read(self, service: str, path: str, *, offset: int | None = None,
                   limit: int | None = None, line: int | None = None) -> ProbeResult:
        """파일 하나. **`path`는 `grep`이 돌려준 경로다** — 지어내는 자리가 아니다.

        `offset`(1부터)·`limit`은 줄 범위다. 범위를 주면 파일을 통째로 받아 그 줄들을 **자르지 않고** 준다 — 사내
        실측에서 라우터 파일이 400줄에서 잘려 핸들러를 못 봤다. `offset`만 주면 거기서 기본 상한만큼이다.
        `line`은 그 줄을 **품은 함수 전체**(R3-3 ④-a) — 인덱스의 심볼 줄 범위로 가장 안쪽 함수·메서드·클래스를 통째로. 줄 둘레 N줄은 함수가
        길면 잘리고 짧으면 옆 함수를 섞는다. 인덱스에 그 줄을 품은 심볼이 없으면 줄 둘레다.
        """
        if line is not None:
            if isinstance(line, bool) or not isinstance(line, int) or line < 1:
                return ProbeResult.failed("line은 1 이상의 정수다", source=f"code.read {service}:{path}", clock=self._clock)
            span = f" L{line} 함수"
        else:
            ranged = offset is not None or limit is not None
            span = f" L{offset or 1}" + (f"+{limit}" if limit is not None else "") if ranged else ""
        source = f"code.read {service}:{path}{span}"
        resolved = self._resolve(service, source)
        if isinstance(resolved, ProbeResult):
            return resolved
        known, commit, how = resolved
        pinned = self._pinned(source, commit, how)
        whole_fn = ""
        if line is not None:
            sym = self._enclosing(known.repo, path, line)
            if sym is not None:
                offset, limit, whole_fn = sym.line, sym.end_line - sym.line + 1, f" — {sym.qualname} 전체"
            else:
                offset, limit, whole_fn = max(1, line - _WINDOW // 2), _WINDOW, " — 그 줄을 품은 함수가 인덱스에 없어 줄 둘레"
        ranged = offset is not None or limit is not None
        problem = _range_problem(offset, limit)
        if problem:
            return ProbeResult.failed(problem, source=pinned, clock=self._clock)
        got = await self._reader.show(known.repo, commit, path, whole=ranged)
        if got.status == "error":
            return ProbeResult.failed(got.error + self._elsewhere(path, known.repo), source=pinned, clock=self._clock)
        if not ranged:
            return ProbeResult.succeeded(
                got.data, source=f"{pinned} ({got.source})", clock=self._clock,
                truncated_reason=got.envelope.truncated_reason)
        lines = got.data.splitlines()
        start = int(offset or 1)
        if start > len(lines):
            return ProbeResult.failed(f"{path}는 전체 {len(lines)}줄이라 L{start}부터는 없다",
                                      source=pinned, clock=self._clock)
        count = int(limit) if limit is not None else _LINES
        picked = lines[start - 1:start - 1 + count]
        end = start + len(picked) - 1
        reasons = [got.envelope.truncated_reason] if not got.envelope.complete else []
        if limit is None and end < len(lines):
            reasons.append(f"L{end}까지 — offset만 주면 기본 {_LINES}줄이다. limit을 주면 더 본다")
        return ProbeResult.succeeded(
            "\n".join(picked), source=f"{pinned} ({got.source}) L{start}-L{end} / 전체 {len(lines)}줄{whole_fn}",
            clock=self._clock, truncated_reason=" · ".join(reasons) if reasons else None)

    def _enclosing(self, repo: str, path: str, line: int):
        """그 줄을 품은 **가장 안쪽** 심볼(함수·메서드·클래스) — 인덱스가 없거나 품은 것이 없으면 None."""
        if self._index is None:
            return None
        inside = [s for s in self._index.symbols if s.repo == repo and s.file == path and s.kind in ("function", "method", "class")
                  and s.line <= line <= s.end_line]
        return min(inside, key=lambda s: s.end_line - s.line) if inside else None


# `line=`에 그 줄을 품은 심볼이 없을 때의 줄 둘레.
_WINDOW = 40


def _range_problem(offset, limit) -> str | None:
    """`offset`·`limit`은 리드가 적은 값이다 — 소켓 전에 거른다(`actions.action_problem`과 같은 이유)."""
    for name, value, floor in (("offset", offset, 1), ("limit", limit, 1)):
        if value is None:
            continue
        if isinstance(value, bool) or not isinstance(value, int) or value < floor:
            return f"{name}은 {floor} 이상의 정수여야 한다 — {value!r}"
    return None


def split_doc_lines(text: str, commit: str) -> tuple[list[str], list[str]]:
    """grep 출력(`<커밋>:경로:줄:내용`, `parse_grep`과 같은 모양)을 코드 줄과 문서 줄로 가른다. 줄은 그대로 둔다 —
    경로는 커밋 접두사 뒤 첫 `:` 앞이고, git 경로는 레포 상대라 드라이브 문자가 없다."""
    code, docs, prefix = [], [], f"{commit}:"
    for line in text.splitlines():
        if not line.strip():
            continue
        bare = line[len(prefix):] if line.startswith(prefix) else line
        path = bare.split(":", 1)[0]
        (docs if path.lower().endswith(_DOC_SUFFIXES) else code).append(line)
    return code, docs


def key_map(value: Any, *, depth: int = _MAP_DEPTH) -> dict[str, str]:
    """합친 설정의 **지도** — `경로 → 거기 무엇이 있나`(두 단계까지). 값 전체를 잘라 보여 주는 대신 리드가 어디를 `key=`로
    좁혀 물을지 보이게 한다."""
    out: dict[str, str] = {}

    def walk(node, prefix: str, left: int):
        for k, v in node.items():
            path = f"{prefix}.{k}" if prefix else str(k)
            # 자식이 많은 객체(`rules.r0…r299`)는 안 내려간다 — 지도가 덤프만큼 커지면 지도가 아니다.
            if isinstance(v, dict) and left > 1 and 0 < len(v) <= _MAP_FANOUT:
                walk(v, path, left - 1)
            else:
                out[path] = _brief(v)

    walk(value, "", depth) if isinstance(value, dict) else out.update({"(맨 위)": _brief(value)})
    return out


def _brief(value: Any) -> str:
    if isinstance(value, dict):
        keys = ", ".join(str(k) for k in list(value)[:8]) + (" …" if len(value) > 8 else "")
        return f"객체 · 키 {len(value)}개: {keys}"
    if isinstance(value, list):
        return f"목록 {len(value)}개"
    text = repr(value)
    return text if len(text) <= _MAP_VALUE_CHARS else text[:_MAP_VALUE_CHARS] + "…"


class _GitSource:
    """인덱서가 읽는 창 — 배포 커밋의 파일들과 리터럴 grep(`-F`). 던지지 않는다: 못 읽으면 None,
    grep이 실패하면 빈 목록.

    **커밋 전체를 한 번에 받는다**(`snapshot`, 11e). 파일마다 `show`를 띄우던 것이 사내 `code graph`
    20분의 정체였다. 스냅샷을 못 받으면(옛 git·시간 초과) 예전처럼 파일별 `show`로 간다 — 느려질 뿐
    결과는 같다."""

    def __init__(self, reader: CodeReaderPort, repo: str, commit: str, *, shared=None):
        self._reader, self._repo, self._commit = reader, repo, commit
        self._snapshot: dict[str, str] | None = None
        self._tried = False
        # `DeployedCode.snapshot_for` — 어댑터가 이미 받은 스냅샷을 같이 쓴다(레포당 archive 한 번).
        self._shared = shared

    async def _snap(self) -> dict[str, str] | None:
        if not self._tried:
            self._tried = True
            if self._shared is not None:
                self._snapshot = await self._shared(self._repo)
                return self._snapshot
            got = await self._reader.snapshot(self._repo, self._commit)
            if got.status == "ok" and isinstance(got.data, dict):
                self._snapshot = got.data
        return self._snapshot

    async def read(self, path: str) -> str | None:
        snap = await self._snap()
        if snap is not None:
            return snap.get(path)
        got = await self._reader.show(self._repo, self._commit, path, whole=True)
        return got.data if got.status == "ok" and isinstance(got.data, str) else None

    async def files(self) -> list[str]:
        """배포 커밋의 파일 전부(인덱서용). **채워진 서브모듈 안도** 부모가 박은 버전으로 든다(리더의 `ls`·
        `snapshot`이 같은 규칙) — 공유 라이브러리를 따로 등재하지 않고 레포마다 자기 핀으로 인덱싱한다(11d 6b-2).
        안 채워진 것은 빠지고 그쪽 import는 `external_shared`로 남는다."""
        snap = await self._snap()
        if snap is not None:
            return sorted(snap)
        got = await self._reader.ls(self._repo, self._commit, max_names=200_000)
        if got.status != "ok" or not isinstance(got.data, list):
            return []
        return [n for n in got.data if isinstance(n, str)]

    async def grep(self, patterns: list[str]) -> list[Hit]:
        got = await self._reader.grep(self._repo, self._commit, list(patterns), fixed=True,
                                      max_lines=FLOW_MAX_LINES, max_chars=FLOW_MAX_CHARS)
        if got.status == "error" or not isinstance(got.data, str):
            return []
        return parse_grep(self._repo, self._commit, got.data)
