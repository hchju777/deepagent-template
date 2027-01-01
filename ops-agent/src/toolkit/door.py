"""도구의 문 — 바깥의 에이전트가 대상을 읽는 길은 이것 하나다.

읽기 자체는 `run_action`이 한다(순찰·조사와 같은 등재 표). 여기는 그 앞뒤만 본다: 무엇을 여는가, 나가기 전에 무엇을 거절하는가, 몇 개가 동시에 도는가,
얼마나 기다리는가, 무엇을 내보내는가, 무엇을 남기는가. **던지지 않는다** — 단 하나, 부른 쪽이 그만둔 것(`CancelledError`)은 그대로 올린다.

동시 읽기는 **프로세스마다 센다.** 자리(`_seats`)가 문에 있으므로 문은 프로세스에 하나만 만든다 — 둘이면 사이트당 둘이 넷이 된다. 같은 까닭으로 도구 서버를
POD 2개(워커 1개씩)로 띄우면 한 사이트에 최대 4(그중 kafka 2)까지 나간다. POD끼리 나눠 세지는 않는다.
"""
import asyncio
import json
import re
import sys
from collections.abc import Callable
from contextlib import AsyncExitStack
from typing import Any

from src.config.schema_tools import ToolLimits
from src.domain.actions import ACTIONS, action_problem, describe, run_action
from src.domain.base import Clock
from src.domain.envelope import ErrorCode, ProbeResult
from src.domain.tool_result import ToolResult
from src.toolkit.assemble import SiteTools

# 여는 읽기. 등재 표에 새 줄이 생겨도 여기 적기 전에는 안 열린다.
# `code.config`·`code.grep`·`code.read`는 닫아 둔다: 대상 레포의 줄을 원문으로 주는데 거기 비밀값이 있다고 본다. 값을 가리게 된 뒤에 연다.
# 나머지 `code.*`는 이름과 `파일:줄`만 준다.
OPEN = frozenset({
    "redis.get", "redis.scan", "redis.ttl",
    "mongo.find", "mongo.count", "mongo.list_collections",
    "kafka.list_topics", "kafka.group_offsets", "kafka.tail", "kafka.message_at", "kafka.offsets",
    "code.services", "code.flow", "code.trace", "code.callers", "code.uses", "code.resources",
})
# `limit`의 상한을 가진 읽기 → `ToolLimits`의 칸. 안 주면 이 값을 넣는다(`kafka.tail`은 포트에 기본값이 없다).
_LIMIT_FIELD = {"mongo.find": "mongo_rows", "kafka.tail": "kafka_messages"}
# 답이 겉봉에 싸여 오는 읽기 → 감사의 `rows`로 셀 칸. 겉봉을 세면 늘 1이다.
_ROWS_FIELD = {"kafka.tail": "messages", "kafka.group_offsets": "partitions", "kafka.offsets": "partitions", "kafka.message_at": "message"}

NEXT_STEP: dict[ErrorCode, str] = {
    "site_unreachable": "잠시 뒤 한 번만 더 부른다. 또 못 붙으면 이 시스템은 지금 못 읽는 것이다 — 데이터가 없다는 뜻이 아니다",
    "site_timeout": "범위를 좁혀(pattern·filter·limit) 다시 부른다. 데이터가 없다는 뜻이 아니다",
    "site_refused": "같은 부름을 되풀이하지 않는다 — 권한이나 명령의 문제라 사람이 봐야 한다",
    "decode_failed": "이 값은 도구로 못 읽는다 — 다른 읽기로 확인한다",
    "bad_request": "error가 말하는 것을 고쳐 다시 부른다 — 그대로는 같은 답이다",
    "rejected_limit": "범위나 limit를 줄여 다시 부른다. 줄일 인자가 없으면 그 값은 도구로 못 읽는다",
    "not_recorded": "이 재생에 안 떠 있다 — 데이터가 없다는 뜻이 아니다. 떠 있는 것으로만 답한다",
    "busy": "읽지 못했다 — 잠시 뒤 같은 인자로 다시 부른다",
    "failed": "한 번만 더 부르고, 또 실패하면 다른 읽기로 확인한다",
}
_PARTIAL = "전부가 아니다 — 이 답으로 '없다'고 말할 수 없다. 범위를 좁혀 다시 부른다"
# 좁혀도 더 안 나오는 읽기 — 위의 글을 주면 부른 쪽이 `limit`나 `pattern`만 줄여 되풀이한다.
_PARTIAL_OF = {
    "kafka.tail": "끝에서 일부만 봤다 — '없다'고 말할 수 없다. limit를 줄여도 앞은 안 나온다. "
                  "앞의 한 건은 kafka.offsets로 범위를 보고 kafka.message_at으로 읽는다",
    "redis.scan": "전부가 아니다 — '없다'고 말할 수 없다. 개수에서 끊겼으면 pattern을 좁힌다. "
                  "다 못 훑었으면 좁혀도 같다 — 키 이름을 알면 redis.get으로 읽는다",
}

_NO_ADDRESS = {"site_unreachable": "못 붙었다", "site_timeout": "제때 안 끝났다"}
# 어댑터의 실패 글은 `예외 이름: 글`이고, 프록시까지 실패하면 `… 원 이름: 글 → 프록시 이름: 글`이다.
_EXCEPTION = re.compile(r"(?:^|원 |프록시 )([A-Za-z_]\w*): ")
# 주소 꼴 — URL, `호스트:포트`, pymongo·소켓의 `('호스트', 포트)`, IPv4.
_ADDRESS = re.compile(r"\w+://\S+|\('[^']*', ?\d+[^)]*\)|\b\d{1,3}(?:\.\d{1,3}){3}(?::\d+)?\b|[\w.-]+:\d{2,5}\b")

_SECRET = re.compile(r"pass|secret|token|credential|pwd", re.IGNORECASE)
_MAX_TEXT = 200
_MAX_DEPTH = 8


class ToolDoor:
    def __init__(self, limits: ToolLimits, clock: Clock, audit: Callable[[dict], None]):
        """`clock`은 실시계다(감사의 `at`) — 재생이어도 부른 것은 지금이다. `audit`는 JSON으로 적을 수 있는 dict 하나를 받는다."""
        self._limits, self._clock, self._audit = limits, clock, audit
        self._seats: dict[str, tuple[asyncio.Semaphore, asyncio.Semaphore]] = {}          # 사이트 → (kafka 차례, 사이트 자리)
        self._code = asyncio.Semaphore(limits.code_parallel)
        self._reads: set[asyncio.Task] = set()                                             # 취소한 뒤 정리 중인 읽기가 중간에 사라지지 않게

    async def call(self, site_tools: SiteTools, action: str, params: dict, caller: str) -> ToolResult:
        loop = asyncio.get_running_loop()
        started, site, result = loop.time(), "", None
        try:
            site = str(site_tools.site.site)
            refused = self._refusal(site_tools, action, params)
            if refused is not None:
                result = self._error(*refused, site=site, source=_source(action, params))
            else:
                params = self._with_limit(action, params)
                result = await self._read(site_tools, action, params, site=site)
        except Exception as exc:                                   # noqa: BLE001 — 글은 안 싣는다: 어디서 온 예외인지 몰라 주소가 들었는지도 모른다
            result = self._error("failed", f"도구가 던졌다 — {type(exc).__name__}", site=site, source=_text(action))
        finally:
            # 부른 쪽이 그만둬도(결과가 없다) 읽기는 나갔다 — 감사는 남긴다.
            self._record(caller=caller, action=action, site=site, params=params, result=result, ms=round((loop.time() - started) * 1000))
        return result

    # ── 나가기 전 ──────────────────────────────────────────────────

    def _refusal(self, site_tools: SiteTools, action: Any, params: Any) -> tuple[ErrorCode, str] | None:
        if not isinstance(action, str) or action not in OPEN:
            return "bad_request", f"안 여는 읽기 — {_text(action)}. 여는 것: {', '.join(sorted(OPEN))}"
        if not isinstance(params, dict):
            return "bad_request", "params는 JSON 객체여야 한다"
        problem = action_problem(action, params)
        if problem is not None:
            return "bad_request", problem
        system = ACTIONS[action][0]
        if getattr(site_tools.adapters, system) is None:
            return "bad_request", f"이 사이트에 없는 시스템 — {system}"
        if "limit" in params:
            limit, most = params["limit"], self._most(action)
            if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
                # `rejected_limit`이 아니다 — 그 코드의 다음 할 일은 "줄여 다시"라서, 0을 보낸 쪽이 더 줄여서 또 부른다.
                return "bad_request", f"limit는 1 이상의 정수다 — {_text(json.dumps(limit, ensure_ascii=False, default=str))}"
            # 어댑터도 같은 상한을 본다. 여기서도 보는 까닭: 상한 없이 연 사이트를 넘겨받으면 어댑터는 안 막는다.
            if most is not None and limit > most:
                return "rejected_limit", f"limit={limit}은 상한 {most}({_LIMIT_FIELD[action]})을 넘는다"
        return None

    def _most(self, action: str) -> int | None:
        return getattr(self._limits, _LIMIT_FIELD[action]) if action in _LIMIT_FIELD else None

    def _with_limit(self, action: str, params: dict) -> dict:
        most = self._most(action)
        return params if most is None or "limit" in params else {**params, "limit": most}

    # ── 자리와 시간 ────────────────────────────────────────────────

    def _lanes(self, action: str, site: str) -> tuple[asyncio.Semaphore, ...]:
        """이 읽기가 차례로 잡을 자리. **kafka 차례가 사이트 자리보다 먼저다** — 거꾸로면 둘째 kafka가 사이트 자리를 쥔 채 첫째를 기다려 redis·mongo가 막힌다."""
        if action.startswith("code."):
            return (self._code,)                                   # 대상에 안 나간다 — 이 기계의 git이 드는 일이라 사이트와 상관없이 센다
        if site not in self._seats:
            self._seats[site] = (asyncio.Semaphore(self._limits.kafka_per_site), asyncio.Semaphore(self._limits.per_site))
        kafka, seat = self._seats[site]
        return (kafka, seat) if action.startswith("kafka.") else (seat,)

    async def _in_turn(self, lanes, turn: asyncio.Future, site_tools: SiteTools, action: str, params: dict) -> ProbeResult:
        """차례를 잡고 읽는다. 자리는 이 태스크가 **정말 끝날 때** 빈다 — 취소된 뒤 접속을 정리하는 동안은 아직 대상을 쓰고 있다."""
        async with AsyncExitStack() as held:
            for lane in lanes:
                await held.enter_async_context(lane)
            turn.set_result(None)
            return await run_action(site_tools.adapters, action, params, clock=self._clock)

    async def _read(self, site_tools: SiteTools, action: str, params: dict, *, site: str) -> ToolResult:
        loop, source = asyncio.get_running_loop(), _source(action, params)
        seconds, which = self._limits.call_seconds, "call_seconds"
        deadline, turn = loop.time() + seconds, loop.create_future()
        task = loop.create_task(self._in_turn(self._lanes(action, site), turn, site_tools, action, params))
        self._reads.add(task)
        task.add_done_callback(self._ended)
        try:
            await asyncio.wait({task, turn}, timeout=seconds, return_when=asyncio.FIRST_COMPLETED)
            if not turn.done() and not task.done():
                return self._error("busy", f"{seconds:g}초 동안 차례가 안 왔다({which}) — 다른 읽기가 안 끝났다", site=site, source=source)
            left = max(0.0, deadline - loop.time())
            if action.startswith("kafka.") and self._limits.kafka_seconds < left:
                left = seconds = self._limits.kafka_seconds
                which = "kafka_seconds"
            # `wait_for`가 아니다 — 그것은 취소한 읽기의 정리까지 기다려 상한을 넘긴다.
            await asyncio.wait({task}, timeout=left)
            if not task.done():
                return self._error("site_timeout", f"{seconds:g}초 안에 안 끝났다({which})", site=site, source=source)
            if task.cancelled():                                   # 우리가 아니라 라이브러리가 안에서 취소했다 — 부른 쪽이 그만둔 것으로 올리지 않는다
                return self._error("failed", "읽기가 안에서 취소됐다", site=site, source=source)
            return self._shown(task.result(), site=site, action=action, source=source)
        finally:
            task.cancel()                                          # 끝났으면 아무 일도 없다

    def _ended(self, task: asyncio.Task) -> None:
        self._reads.discard(task)
        if not task.cancelled():
            task.exception()                                       # 취소한 읽기가 정리하다 던진 것 — 안 꺼내면 asyncio가 글째로 찍는다

    # ── 내보내는 것 ────────────────────────────────────────────────

    def _shown(self, got: ProbeResult, *, site: str, action: str, source: str) -> ToolResult:
        seen = got.envelope
        if got.status == "error":
            code = got.error_code or "failed"
            return self._error(code, _public(got.error, code, action), site=site, source=source, observed_at=seen.observed_at)
        raw = json.dumps(got.data, ensure_ascii=False, default=str).encode("utf-8", "replace")
        size, most = len(raw), self._limits.result_bytes
        if size > most:
            return self._error("rejected_limit", f"결과가 {size:,}바이트다 — 상한 {most:,}바이트(result_bytes)", site=site, source=source,
                               observed_at=seen.observed_at)
        # 잰 글을 도로 푼 것을 싣는다 — 날짜·튜플이 남으면 서버가 적을 때 잰 것과 달라진다. NaN은 JSON에 없는 수라 글자로.
        return ToolResult(status="ok", site=site, source=source, observed_at=seen.observed_at, complete=seen.complete, truncated_reason=seen.truncated_reason,
                          next_step=None if seen.complete else _PARTIAL_OF.get(action, _PARTIAL), data=json.loads(raw, parse_constant=str))

    def _error(self, code: ErrorCode, error: str, *, site: str, source: str, observed_at=None) -> ToolResult:
        return ToolResult(status="error", error_code=code, error=error, site=site, source=source, observed_at=observed_at or self._clock(), complete=False,
                          next_step=NEXT_STEP[code])

    # ── 감사 ───────────────────────────────────────────────────────

    def _record(self, *, caller: Any, action: Any, site: str, params: Any, result: ToolResult | None, ms: int) -> None:
        """부를 때마다 한 줄. **조회한 데이터는 안 넣는다** — 몇 건이었는지만."""
        try:
            self._audit({"at": self._clock().isoformat(), "caller": _text(caller), "tool": _text(action), "site": site,
                         # 객체가 아니면 어느 것이 비밀인지 이름으로 못 가린다 — 내용을 안 적는다.
                         "params": _masked(params) if isinstance(params, dict) else "(객체가 아니다)",
                         "code": "cancelled" if result is None else result.error_code,
                         "rows": _rows(action, result.data) if result is not None and result.status == "ok" else None, "ms": ms})
        except Exception as exc:                                   # noqa: BLE001 — 감사가 막혀도 읽은 것은 돌려준다
            try:
                print(f"감사 기록 실패 — {type(exc).__name__} · {_text(action)!r}", file=sys.stderr)
            except Exception:                                      # noqa: BLE001 — stderr가 닫혔다. 더 말할 곳이 없다
                pass


def _source(action: Any, params: Any) -> str:
    """무엇을 물었나. 어댑터의 `source`를 안 쓰는 까닭: 거기엔 접속 주소가 있다."""
    return describe(action, params) if isinstance(action, str) and isinstance(params, dict) else _text(action)


def _public(error: str, code: ErrorCode, action: str) -> str:
    """밖으로 내보낼 실패 글 — 접속 주소를 뺀다.

    못 붙음·시간 초과의 글은 거의 전부가 주소라 예외 이름만 남긴다. 나머지는 글이 쓸모 있어 주소 꼴만 가린다: 프록시 예비 접속이 걸린 사이트에서는 원 주소의
    실패 글이 프록시 쪽 오류 앞에 붙어 오고(코드는 프록시 쪽 것이다), redis 클러스터의 `MOVED`도 주소를 말한다.
    """
    if code in _NO_ADDRESS:
        names = [name for name in dict.fromkeys(_EXCEPTION.findall(error)) if name != "ProxyAlsoFailed"]
        return " — ".join(filter(None, (_NO_ADDRESS[code], " → ".join(names))))
    return error if action.startswith("code.") else _ADDRESS.sub("<주소>", error)          # 코드 읽기의 `파일:줄`은 주소가 아니다


def _rows(action: str, data: Any) -> int:
    field = _ROWS_FIELD.get(action)
    if isinstance(data, dict) and field in data and isinstance(data[field], (list, dict, type(None))):
        data = data[field]
    return 0 if data is None else len(data) if isinstance(data, list) else 1


def _text(value: Any) -> str:
    return str(value)[:_MAX_TEXT]


def _masked(value: Any, depth: int = 0) -> Any:
    """감사에 적을 인자. 비밀 이름은 `filter` 안쪽까지 가리고, 너무 깊으면 자른다 — 끝까지 따라가면 깊은 인자 하나로 감사를 못 쓰게 만들 수 있다."""
    if isinstance(value, (dict, list, tuple)) and depth >= _MAX_DEPTH:
        return "…"
    if isinstance(value, dict):
        return {_text(k): "***" if _SECRET.search(str(k)) else _masked(v, depth + 1) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_masked(v, depth + 1) for v in value]
    return value if value is None or isinstance(value, (bool, int, float)) else _text(value)
