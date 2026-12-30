"""사내 메일 Agent로 메일을 보낸다 — A2A 1.0, JSON-RPC `SendStreamingMessage`, 답은 SSE.

```
POST {api_base}/{agent_id}
{"jsonrpc": "2.0", "id": 1, "method": "SendStreamingMessage",
 "params": {"message": {"contextId": …, "messageId": …, "role": "ROLE_USER", "parts": [{"text": "<JSON 문자열>"}]}}}

data: {"result": {"task": {"id": …, "status": {"state": "TASK_STATE_SUBMITTED"}}}}
data: {"result": {"statusUpdate": {"status": {"state": "TASK_STATE_WORKING"}}}}
data: {"result": {"artifactUpdate": {"artifact": {"parts": [{"text": "<답>"}]}}}}
data: {"result": {"statusUpdate": {"status": {"state": "TASK_STATE_COMPLETED"}}}}
```

`text`는 `{"to": "a@x;b@x", "subject": …, "body": "<HTML>"}`를 직렬화한 것이다. **상대가 그것을 JS로 평가한다** — 글자를 이어 붙여
만들면 본문의 따옴표 하나가 식을 깨거나 바꾼다. 칸이 나뉘어 있으므로 본문이 수신자를 바꿀 길은 없다.

## 다시 보내지 않는다

상대에 중복 제거가 없다. 같은 `messageId`로 다시 보내도 두 통이 가고, 응답을 하나도 못 받고 끊긴 메일이 실제로 도착한 적이
있다. 그래서 실패를 읽는 쪽이 "다시 보내도 되는가"를 알아야 한다. `maybe_sent`인 실패(사유 끝에 `MAYBE_SENT`)는 받은 편지함을
먼저 봐야 하고, 아닌 실패는 안 나간 것이 확실하다. 기준은 **요청 본문을 소켓에 쓰기 시작했는가**와 상대가 마지막으로 말한 상태다.
"""
import asyncio
import json
import re
from html import escape
from typing import Any
from uuid import uuid4

from src.config.schema_mail import MailConfig
from src.domain.base import Clock
from src.domain.mail import MAYBE_SENT, MailPort, MailResult
from src.infrastructure.llm_pacing import next_access_text
from src.infrastructure.tls import verify_arg

_COMPLETED = "TASK_STATE_COMPLETED"
# 상대가 "안 했다"고 말한 끝. 취소(CANCELED)는 도구를 부른 뒤일 수 있어 여기 없다.
_NOT_DONE = frozenset({"TASK_STATE_FAILED", "TASK_STATE_REJECTED"})
_ANSWER_MAX = 4000
_REASON_MAX = 400
# 붙임말 앞의 사유는 짧게 — 실패 알림이 stderr를 줄마다 300자로 잘라(`notify.LINE_MAX`) 끝에 있는 붙임말부터 잃는다.
_MAYBE_REASON_MAX = 240

# 제어 문자는 뺀다(줄바꿈·탭 제외) — 메일 본문에 있어야 할 이유가 없다.
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_NEWLINE = re.compile(r"\r\n|\r|\n")

# 한도를 넘은 본문 자르기(메일 ① — 글자 자리에서 자르니 태그 중간이라 Outlook이 표를 통째로 잃었다). 표 행 끝에서 자르고 열린 태그를 닫는다. 안내는 주석이 아니라
# 보이는 행으로 — 받는 사람이 잘린 줄 알아야 한다. 배경을 명시한다(다크모드 반전에서 투명 칸이 어두운 바탕에 앉는다).
_TAG = re.compile(r"<!--.*?-->|<(/?)([a-zA-Z][a-zA-Z0-9]*)\b[^>]*>", re.S)
_ROW_END = re.compile(r"</tr\s*>", re.I)
# 자른 자리에 걸린 태그·엔티티. `값 < 3`처럼 뒤가 이름이 아닌 꺾쇠는 태그가 아니다 — 거기서부터 지우면 본문이 날아간다.
_PARTIAL = re.compile(r"(?:<(?:[/!a-zA-Z][^<>]*)?|&[#\w]{0,32})\Z")
_VOID = frozenset({"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"})
_SECTIONS = frozenset({"table", "tbody", "thead", "tfoot"})
# 안내 행과 닫는 태그의 자리 — 그만큼 앞의 행 끝에서 잘라 한도 안에 둔다.
_RESERVE = 2000
_CUT_ROW = ('<tr><td colspan="{cols}" style="padding:12px 10px;background:#fef0c7;color:#7a3a07;font-size:13px;line-height:1.6;'
            'border-top:2px solid #b54708;">{text}</td></tr>')


def _open_tags(html: str) -> list[list]:
    """닫히지 않은 태그들 `[이름, 그 표의 마지막 행 칸 수]` — 끝이 가장 안쪽. 짝이 안 맞는 끝 태그는 가장 가까운 같은 이름까지 닫는다."""
    stack: list[list] = []
    for m in _TAG.finditer(html):
        if m.group(2) is None:
            continue                                     # 주석
        name = m.group(2).lower()
        if m.group(1):
            at = next((i for i in range(len(stack) - 1, -1, -1) if stack[i][0] == name), None)
            if at is None:
                continue
            closed = stack[at]
            del stack[at:]
            if name == "tr" and (table := next((s for s in reversed(stack) if s[0] == "table"), None)) is not None:
                table[1] = closed[1]
        elif name not in _VOID and not m.group(0).endswith("/>"):
            if name in ("td", "th") and (row := next((s for s in reversed(stack) if s[0] == "tr"), None)) is not None:
                row[1] += 1
            stack.append([name, 0])
    return stack


def cut_body(body: str, limit: int) -> str:
    """한도를 넘은 본문 — 한도 안의 마지막 `</tr>` 직후에서 자르고, 그 표 안에 보이는 안내 행을 붙이고, 열린 태그를 차례로 닫는다. 표 행이 없는 본문(글 보고서)은
    글자 자리에서 자르되, 태그·엔티티 중간이면 그 앞에서 — `<b` 뒤에 붙은 안내는 태그 안이라 안 보인다."""
    if len(body) <= limit:
        return body
    ends = [m.end() for m in _ROW_END.finditer(body, 0, max(0, limit - _RESERVE))]
    for end in reversed(ends):
        kept = body[:end]
        stack = _open_tags(kept)
        text = f"…(본문이 {limit:,}자를 넘어 여기서 잘렸다 — 전체 {len(body):,}자 중 {end:,}자까지)"
        if stack and stack[-1][0] in _SECTIONS:
            cols = next((s[1] for s in reversed(stack) if s[0] == "table"), 0) or 1
            note = _CUT_ROW.format(cols=cols, text=text)
        else:
            note = f'<p style="padding:12px 10px;background:#fef0c7;color:#7a3a07;font-size:13px;">{text}</p>'
        out = kept + note + "".join(f"</{name}>" for name, _ in reversed(stack))
        if len(out) <= limit:
            return out
    return _PARTIAL.sub("", body[:limit]) + "\n\n…(본문이 너무 길어 잘렸다)"


def as_html(body: str) -> str:
    """상대는 본문을 HTML로 그린다 — 평문을 그대로 주면 줄이 전부 붙고 `<`부터 사라진다."""
    if body.lstrip().startswith("<"):
        return body
    return _NEWLINE.sub("<br>", escape(body))


def compose_text(cfg: MailConfig, subject: str, body: str) -> str:
    """Agent가 읽을 JSON 문자열. **조립은 여기 하나뿐이다.**

    수신자는 공백 없는 세미콜론으로 잇는다 — 쉼표로 이으면 완료라고 답하고 아무도 못 받는다. ASCII로 이스케이프한다(`json.dumps`
    기본값): JS로 평가하는 쪽에서 U+2028 같은 글자가 줄바꿈으로 읽히지 않는다.
    """
    return json.dumps({"to": ";".join(cfg.recipients),
                       "subject": " ".join(subject.split()),
                       "body": cut_body(as_html(_CONTROL.sub("", body)), cfg.max_body_chars)})


def _request(text: str, *, context_id: str, message_id: str) -> dict:
    return {"jsonrpc": "2.0", "id": 1, "method": "SendStreamingMessage",
            "params": {"message": {"contextId": context_id, "messageId": message_id,
                                   "role": "ROLE_USER", "parts": [{"text": text}]}}}


def _url(cfg: MailConfig) -> str:
    return f"{cfg.api_base}/{cfg.agent_id}"


def _headers(cfg: MailConfig) -> dict[str, str]:
    return {"Content-Type": "application/json", "A2A-Version": "1.0", **cfg.auth_headers()}


def preview_of(cfg: MailConfig, subject: str, body: str) -> dict:
    """나갈 요청. 보내기 전에 눈으로 확인하는 것이라 키는 가리고, 보낸 사람으로 표시될 주소는 남긴다."""
    fresh = "(보낼 때마다 새 uuid)"
    return {"url": _url(cfg),
            "headers": {**_headers(cfg), "x-generative-ai-client": "***", "x-openapi-token": "***"},
            "body": _request(compose_text(cfg, subject, body), context_id=fresh, message_id=fresh),
            "recipients": list(cfg.recipients)}


class AgentMailSender(MailPort):
    def __init__(self, cfg: MailConfig, *, clock: Clock):
        self._cfg = cfg
        self._clock = clock

    @property
    def recipients(self) -> list[str]:
        return list(self._cfg.recipients) if self._cfg.enabled else []

    def describe(self) -> str:
        return self._cfg.describe()

    def full_subject(self, key: str) -> str:
        prefix = self._cfg.subject_prefix
        return f"{prefix} {key}".strip() if prefix else key

    def preview(self, subject: str, body: str) -> dict:
        return preview_of(self._cfg, subject, body)

    async def send(self, subject: str, body: str) -> MailResult:
        if not self._cfg.enabled:
            # 조용히 아무것도 안 하면 "보낸 줄 알았는데 안 갔다"가 된다.
            return MailResult(status="skipped", sent_at=self._clock(),
                              recipients=[], subject=subject,
                              reason="mail.enabled=false")
        trip, broke = _Trip(), None
        try:
            async with asyncio.timeout(self._cfg.timeout_s):
                await self._talk(subject, body, trip)
        except TimeoutError:
            broke = f"{self._cfg.timeout_s:g}초 안에 안 끝났다"
        except Exception as exc:                                   # noqa: BLE001
            broke = f"{type(exc).__name__}: {exc}"
        problem, maybe_sent = trip.problem(broke)
        return MailResult(status="error" if problem else "sent", maybe_sent=maybe_sent, sent_at=self._clock(),
                          recipients=list(self._cfg.recipients), subject=subject,
                          error=" ".join(problem.split()) if problem else None, response=trip.heard())

    async def _talk(self, subject: str, body: str, trip: "_Trip") -> None:
        import httpx

        payload = json.dumps(_request(compose_text(self._cfg, subject, body),
                                      context_id=str(uuid4()), message_id=str(uuid4()))).encode("utf-8")
        # httpx의 타임아웃은 접속·읽기 한 번마다라 조각이 계속 오면 안 걸린다. 상한은 `send`의 전체 상한 하나로 잰다.
        async with httpx.AsyncClient(timeout=None, verify=verify_arg(self._cfg.tls),
                                     trust_env=self._cfg.trust_env_proxy) as client:
            async with client.stream("POST", _url(self._cfg), content=_marked(payload, trip),
                                     headers={**_headers(self._cfg), "Content-Length": str(len(payload))}) as response:
                trip.http = response.status_code
                async for line in _lines(response):
                    if trip.http == 200 and line.startswith(b"data:"):
                        trip.take(_loads(line[len(b"data:"):]))
                    else:
                        trip.rest += line


async def _marked(payload: bytes, trip: "_Trip"):
    """본문을 내주면서 **나가기 시작했다**고 적는다 — httpx는 접속(DNS·TCP·TLS·프록시)이 끝나야 본문을 꺼내 간다."""
    trip.asked = True
    yield payload


async def _lines(response):
    """바이트에서 `\\n`으로만 가른다. httpx의 `aiter_lines`는 U+2028·U+0085에서도 끊어 JSON 한 줄을 반으로 가른다."""
    tail = b""
    async for chunk in response.aiter_bytes():
        *lines, tail = (tail + chunk).split(b"\n")
        for line in lines:
            yield line
    if tail:
        yield tail


def _maybe(reason: str) -> tuple[str, bool]:
    short = reason if len(reason) <= _MAYBE_REASON_MAX else reason[:_MAYBE_REASON_MAX] + "…"
    return f"{short} — {MAYBE_SENT}", True


def _loads(raw: bytes) -> Any:
    try:
        return json.loads(raw)
    except ValueError:
        return None


def _dig(node: Any, *path: str) -> Any:
    for name in path:
        node = node.get(name) if isinstance(node, dict) else None
    return node


def _text_of(parts: Any) -> str:
    texts = [_dig(part, "text") for part in parts] if isinstance(parts, list) else []
    return "".join(text for text in texts if isinstance(text, str))


class _Trip:
    """한 번 보낸 것의 경과. 어디서 끝나든 **여기까지 본 것**으로 판정한다 — 끝난 까닭(끊김·시간)만으로는 나갔는지 모른다."""

    def __init__(self):
        self.asked = False                  # 요청 본문을 소켓에 쓰기 시작했는가
        self.http: int | None = None
        self.rest = b""                     # `data:` 줄이 아닌 것 — 오류 본문, 또는 SSE로 안 온 JSON
        self.accepted = False               # 상대가 `result`를 하나라도 보냈는가
        self.refusal: Any = None            # JSON-RPC error
        self.task_id: str | None = None
        self.state: str | None = None
        self.said = ""                      # 마지막 상태에 딸린 글
        self.answer = ""

    def take(self, event: Any) -> None:
        if _dig(event, "error") is not None:
            self.refusal = event["error"]
            return
        result = _dig(event, "result")
        if not isinstance(result, dict):
            return
        self.accepted = True
        self.task_id = (_dig(result, "task", "id") or _dig(result, "statusUpdate", "taskId")
                        or _dig(result, "artifactUpdate", "taskId") or self.task_id)
        status = _dig(result, "statusUpdate", "status") or _dig(result, "task", "status")
        if _dig(status, "state"):
            self.state, self.said = str(status["state"]), _text_of(_dig(status, "message", "parts"))
        self.answer += _text_of(_dig(result, "artifactUpdate", "artifact", "parts"))

    def heard(self) -> dict | None:
        """결과에 남길 답. **완료가 도착을 뜻하지는 않아서**(쉼표로 이은 수신자) 답의 글을 사람이 볼 수 있어야 한다."""
        if not self.accepted:
            return None
        answer = self.answer if len(self.answer) <= _ANSWER_MAX else self.answer[:_ANSWER_MAX] + "…"
        return {"task_id": self.task_id, "state": self.state, "answer": answer}

    def problem(self, broke: str | None) -> tuple[str | None, bool]:
        """(사유, 나갔을 수 있는가) — 완료면 (None, False). `broke`는 스트림이 도중에 끝난 까닭."""
        if not self.asked:
            return f"보내기 전에 실패 — {broke}", False
        body = " ".join(self.rest.decode("utf-8", errors="replace").split())[:_REASON_MAX]
        if self.http not in (None, 200):
            when = next_access_text(_loads(self.rest)) if self.http == 429 else None
            reason = " — ".join(filter(None, (f"HTTP {self.http}", when and f"다음 가능 시각 {when}", body)))
            # 3xx·4xx는 처리하지 않겠다는 답이다. 5xx는 게이트웨이가 뒤를 기다리다 낸 것일 수 있고, 다른 2xx는 받았다는 뜻이다.
            return (reason, False) if 300 <= self.http < 500 else _maybe(reason)
        if not self.accepted and self.refusal is None:
            self.take(_loads(self.rest))                           # 요청 자체의 오류는 SSE가 아니라 JSON 한 덩어리로 오기도 한다
        if self.refusal is not None:
            reason = f"JSON-RPC 오류 {_dig(self.refusal, 'code')}: {str(_dig(self.refusal, 'message') or self.refusal)[:_REASON_MAX]}"
            return _maybe(reason) if self.accepted else (reason, False)
        if self.state == _COMPLETED:
            return None, False
        if self.state in _NOT_DONE:
            return f"{self.state} — {(self.said or self.answer or '사유를 안 줬다')[:_REASON_MAX]}", False
        reason = " — ".join(filter(None, (broke or "최종 상태 없이 끝났다", f"마지막 상태 {self.state or '없음'}",
                                          (self.said or self.answer)[:_REASON_MAX] if self.accepted else body)))
        return _maybe(reason)
