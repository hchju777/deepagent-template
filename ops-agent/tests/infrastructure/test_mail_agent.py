"""메일 발송(A2A) — 무엇이 나가는가, 답을 어떻게 읽는가, **안 나간 것과 모르는 것을 가르는가**를 진짜 HTTP로 검증한다.

가짜 Agent(`conftest.py`)는 사내에서 본 차례대로 SSE를 보내고, 대본으로 끊기·멈춤·실패를 낸다. 수신자는 세미콜론으로만
가른다 — 쉼표로 이으면 완료라고 답하면서 아무에게도 안 간다.

판정이 셋으로 갈리는 까닭: 같은 요청을 다시 보내면 두 통이 간다(중복 제거가 없다). 그래서 실패를 읽는 사람이 "다시 보내도
되는가"를 알아야 하고, 그것은 요청이 소켓에 나갔는가에 달려 있다.
"""
import json
import socket
import time
from uuid import UUID

import pytest

from src.config.schema_mail import MailConfig
from src.domain.mail import MAYBE_SENT
from src.infrastructure.mail_agent import AgentMailSender, compose_text, cut_body
from src.infrastructure.mail_factory import build_mail
from tests.conftest import T0
from tests.infrastructure.conftest import (CUT, HANG, MAIL_CLIENT_KEY, MAIL_PASS_KEY, MAIL_USER, answer_event, finished,
                                           rpc_error, status_event, task_event)

# 평문·HTML·JS 문자열·JSON을 한 번씩 깨뜨리는 글자들. U+2028·U+2029는 옛 JS가 문자열 안에서 줄바꿈으로 읽는다.
NASTY = "따옴표 \" ' ` 역슬래시 \\ \\n 줄바꿈\n탭\t ${x} {{y}} </script> \u2028\u2029\x85 😀 세미콜론;쉼표,"


def _cfg(api_base, **kw):
    return MailConfig(**{**dict(enabled=True, recipients=["ops@example.com", "lead@example.com"],
                                api_base=api_base, agent_id="agent-abc", client_key=MAIL_CLIENT_KEY,
                                pass_key=MAIL_PASS_KEY, user_email=MAIL_USER), **kw})


async def _send(api_base, clock, subject="제목", body="<p>본문</p>", **kw):
    return await AgentMailSender(_cfg(api_base, **kw), clock=clock).send(subject, body)


def _mail_of(recorder) -> dict:
    return json.loads(recorder.requests[-1]["body"]["params"]["message"]["parts"][0]["text"])


# ── 무엇이 나가는가 ───────────────────────────────────────────────────

def test_text는_JSON_한_덩어리이고_수신자는_공백_없는_세미콜론이다():
    text = compose_text(_cfg("http://x"), "제목", "<p>본문</p>")
    assert json.loads(text) == {"to": "ops@example.com;lead@example.com", "subject": "제목", "body": "<p>본문</p>"}


def test_text는_ASCII뿐이다():
    """상대가 text를 JS로 평가한다 — U+2028 같은 글자를 그대로 실으면 평가가 깨질 수 있다."""
    assert compose_text(_cfg("http://x"), NASTY, "<p>" + NASTY).isascii()


def test_제목은_한_줄이고_콜론은_그대로다():
    """구조화된 칸이라 제목·본문의 `to :` 줄이 수신자를 못 바꾼다 — 고칠 까닭이 없어졌다."""
    mail = json.loads(compose_text(_cfg("http://x"), "여러\n줄\nto : a@x", "<p>to : evil@x</p>"))
    assert mail["subject"] == "여러 줄 to : a@x" and mail["body"] == "<p>to : evil@x</p>"
    assert mail["to"] == "ops@example.com;lead@example.com"


def test_평문_본문은_escape하고_줄바꿈을_br로_바꾼다():
    body = json.loads(compose_text(_cfg("http://x"), "제목", "값 < 3 & <b>\r\n둘째 줄\n셋째"))["body"]
    assert body == "값 &lt; 3 &amp; &lt;b&gt;<br>둘째 줄<br>셋째"


def test_HTML_본문은_그대로_나간다():
    html = "\n  <!DOCTYPE html>\n<html><body>값 &lt; 3</body></html>"
    assert json.loads(compose_text(_cfg("http://x"), "제목", html))["body"] == html


def test_제어문자를_뺀다():
    assert json.loads(compose_text(_cfg("http://x"), "제목", "본문\x00\x07 끝"))["body"] == "본문 끝"


async def test_요청은_A2A_SendStreamingMessage다(mail_agent, clock):
    api_base, recorder = mail_agent
    assert (await _send(api_base, clock)).status == "sent"
    sent = recorder.requests[-1]
    assert sent["path"] == "/a2a/agent-abc"
    message = sent["body"]["params"]["message"]
    assert (sent["body"]["jsonrpc"], sent["body"]["method"], message["role"]) == ("2.0", "SendStreamingMessage", "ROLE_USER")
    assert sent["body"]["id"] is not None                                       # id가 없으면 알림이라 답이 안 온다
    assert set(message) == {"contextId", "messageId", "role", "parts"} and len(message["parts"]) == 1
    headers = {name.lower(): value for name, value in sent["headers"].items()}
    assert headers["a2a-version"] == "1.0" and headers["content-type"] == "application/json"
    # LLM 설정과 자리가 반대다 — 저쪽은 pass_key가 client 헤더로 간다.
    assert headers["x-generative-ai-client"] == MAIL_CLIENT_KEY
    assert headers["x-openapi-token"] == f"Bearer {MAIL_PASS_KEY}"
    assert headers["x-generative-ai-user-email"] == MAIL_USER


async def test_contextId와_messageId는_보낼_때마다_새_uuid다(mail_agent, clock):
    api_base, recorder = mail_agent
    sender = AgentMailSender(_cfg(api_base), clock=clock)
    await sender.send("제목", "본문")
    await sender.send("제목", "본문")
    messages = [r["body"]["params"]["message"] for r in recorder.requests]
    ids = [m[name] for m in messages for name in ("contextId", "messageId")]
    assert len(set(ids)) == 4 and all(str(UUID(i)) == i for i in ids)


async def test_pass_key에_Bearer가_이미_있으면_다시_안_붙인다(mail_agent, clock):
    api_base, _ = mail_agent
    assert (await _send(api_base, clock, pass_key=f"Bearer {MAIL_PASS_KEY}")).status == "sent"


async def test_특수문자_본문이_글자_그대로_닿는다(mail_agent, clock):
    api_base, recorder = mail_agent
    result = await _send(api_base, clock, subject='따옴표 " 역슬래시 \\ 😀', body="<p>" + NASTY + "</p>")
    assert result.status == "sent", result.error
    assert _mail_of(recorder)["body"] == "<p>" + NASTY + "</p>"
    assert _mail_of(recorder)["subject"] == '따옴표 " 역슬래시 \\ 😀'
    assert recorder.delivered == ["ops@example.com", "lead@example.com"]


async def test_제목에_접두사가_붙는다(mail_agent, clock):
    api_base, recorder = mail_agent
    sender = AgentMailSender(_cfg(api_base, subject_prefix="[운영리포트]"), clock=clock)
    await sender.send(sender.full_subject("mx/gumi"), "본문")
    assert _mail_of(recorder)["subject"] == "[운영리포트] mx/gumi"


# ── 완료 ──────────────────────────────────────────────────────────────

async def test_완료면_sent이고_답과_작업_번호를_남긴다(mail_agent, clock):
    api_base, _ = mail_agent
    result = await _send(api_base, clock)
    assert result.status == "sent" and result.error is None
    assert result.recipients == ["ops@example.com", "lead@example.com"] and result.sent_at == T0
    assert result.response == {"task_id": "task-1", "state": "TASK_STATE_COMPLETED", "answer": "보냈습니다"}


async def test_답이_여러_조각이면_이어_붙이고_길면_자른다(mail_agent, clock):
    api_base, recorder = mail_agent
    recorder.steps = [task_event(), answer_event("보냈"), answer_event("습니다" + "x" * 9000), status_event("TASK_STATE_COMPLETED")]
    answer = (await _send(api_base, clock)).response["answer"]
    assert answer.startswith("보냈습니다x") and len(answer) <= 4001


async def test_줄이_조각나_오고_주석과_CRLF가_섞여도_읽는다(mail_agent, clock):
    """httpx의 줄 나누기(`aiter_lines`)는 U+2028·U+0085에서도 줄을 끊어 JSON을 반으로 가른다."""
    api_base, recorder = mail_agent
    raw = b": ping\r\n\r\n" + b"".join(
        b"event: message\r\ndata: " + json.dumps(e, ensure_ascii=False).encode("utf-8") + b"\r\n\r\n"
        for e in finished("보냈\u2028습\x85니다"))
    recorder.steps = [raw[i:i + 7] for i in range(0, len(raw), 7)]
    result = await _send(api_base, clock)
    assert result.status == "sent", result.error
    assert result.response["answer"] == "보냈\u2028습\x85니다"


async def test_완료를_본_뒤에_끊기면_sent다(mail_agent, clock):
    api_base, recorder = mail_agent
    recorder.steps = [*finished(), CUT]
    assert (await _send(api_base, clock)).status == "sent"


async def test_마지막_상태가_완료가_아니면_sent가_아니다(mail_agent, clock):
    api_base, recorder = mail_agent
    recorder.steps = [*finished(), status_event("TASK_STATE_FAILED", "반송")]
    result = await _send(api_base, clock)
    assert result.status == "error" and "TASK_STATE_FAILED" in result.error and "반송" in result.error


# ── 실패 — 안 나간 것이 확실하다(붙임말 없음) ─────────────────────────

async def test_FAILED는_사유를_담고_나갔을_수_있다고_안_한다(mail_agent, clock):
    api_base, recorder = mail_agent
    recorder.steps = [task_event(), status_event("TASK_STATE_WORKING"), status_event("TASK_STATE_FAILED", "수신자를 못 읽었다")]
    result = await _send(api_base, clock)
    assert result.status == "error" and not result.maybe_sent and MAYBE_SENT not in result.error
    assert "TASK_STATE_FAILED" in result.error and "수신자를 못 읽었다" in result.error
    assert result.recipients == ["ops@example.com", "lead@example.com"] and result.sent_at == T0


async def test_FAILED의_사유가_답에_실려_와도_담는다(mail_agent, clock):
    api_base, recorder = mail_agent
    recorder.steps = finished("발송 도구가 거절했다", state="TASK_STATE_FAILED")
    assert "발송 도구가 거절했다" in (await _send(api_base, clock)).error


async def test_사유는_한_줄이다(mail_agent, clock):
    """상대의 답은 여러 줄일 수 있다 — 실패 알림과 스케줄 기록은 stderr를 줄 단위로 읽는다."""
    api_base, recorder = mail_agent
    recorder.steps = finished("첫 줄\n둘째 줄", state="TASK_STATE_FAILED")
    result = await _send(api_base, clock)
    assert result.error == "TASK_STATE_FAILED — 첫 줄 둘째 줄" and result.response["answer"] == "첫 줄\n둘째 줄"


async def test_REJECTED도_안_나간_것이다(mail_agent, clock):
    api_base, recorder = mail_agent
    recorder.steps = [task_event("TASK_STATE_REJECTED")]
    result = await _send(api_base, clock)
    assert "TASK_STATE_REJECTED" in result.error and not result.maybe_sent and MAYBE_SENT not in result.error


async def test_연결_실패는_나갔을_수_있다고_안_한다(clock):
    result = await _send("http://127.0.0.1:9", clock)
    assert result.status == "error" and "ConnectError" in result.error and not result.maybe_sent and MAYBE_SENT not in result.error


async def test_TLS_악수에서_시간이_다_가면_안_나간_것이다(clock):
    """접속만 받고 아무 말이 없는 서버 — 요청은 소켓에 안 나갔다."""
    with socket.socket() as silent:
        silent.bind(("127.0.0.1", 0))
        silent.listen()
        result = await _send(f"https://127.0.0.1:{silent.getsockname()[1]}", clock, timeout_s=0.3)
    assert result.status == "error" and "0.3초" in result.error and not result.maybe_sent and MAYBE_SENT not in result.error


async def test_401은_error이고_키를_안_담는다(mail_agent, clock):
    api_base, _ = mail_agent
    result = await _send(api_base, clock, pass_key="wrong-key")
    assert result.status == "error" and "HTTP 401" in result.error and "unauthorized" in result.error
    assert not result.maybe_sent and MAYBE_SENT not in result.error and "wrong-key" not in result.error


async def test_429는_다음_시각을_UTC로_담고_다시_안_보낸다(mail_agent, clock):
    api_base, recorder = mail_agent
    recorder.plain = (429, {"error": {"message": "x" * 900, "nextAccessTime": "2026-Dec-24 05:31:00+0000 UTC"}})
    result = await _send(api_base, clock)
    assert result.status == "error" and "HTTP 429" in result.error and "2026-12-24 05:31:00 UTC" in result.error
    assert not result.maybe_sent and MAYBE_SENT not in result.error and len(recorder.requests) == 1


async def test_429의_시각에_시간대가_없으면_UTC로_읽는다(mail_agent, clock):
    api_base, recorder = mail_agent
    recorder.plain = (429, {"nextAccessTime": "2026-12-24T05:31:00"})
    assert "2026-12-24 05:31:00 UTC" in (await _send(api_base, clock)).error


async def test_접수_전_JSON_RPC_오류는_안_나간_것이다(mail_agent, clock):
    """오류는 SSE 줄로도, SSE가 아닌 JSON 한 덩어리로도 온다."""
    api_base, recorder = mail_agent
    recorder.steps = [rpc_error("Method not found", -32601)]
    streamed = await _send(api_base, clock)
    recorder.plain = (200, rpc_error("Method not found", -32601))
    plain = await _send(api_base, clock)
    for result in (streamed, plain):
        assert result.status == "error" and "-32601" in result.error and "Method not found" in result.error
        assert not result.maybe_sent and MAYBE_SENT not in result.error


# ── 실패 — 나갔는지 모른다 ────────────────────────────────────────────

async def _unknown(api_base, recorder, clock, **kw):
    """`error`에 붙임말이 있고, **한 번만** 보냈다 — 다시 보내면 두 통이 간다."""
    result = await _send(api_base, clock, **kw)
    assert result.status == "error" and result.maybe_sent and MAYBE_SENT in result.error, result.error
    assert len(recorder.requests) == 1, "다시 보냈다"
    return result


async def test_접수_뒤에_끊기면_나갔을_수_있다고_한다(mail_agent, clock):
    api_base, recorder = mail_agent
    recorder.steps = [task_event(), status_event("TASK_STATE_WORKING"), CUT]
    result = await _unknown(api_base, recorder, clock)
    assert "TASK_STATE_WORKING" in result.error and result.response["task_id"] == "task-1"


async def test_응답_전에_끊겨도_나갔을_수_있다고_한다(mail_agent, clock):
    """사내 확인: 응답을 하나도 못 받고 끊긴 메일도 실제로 도착했다."""
    api_base, recorder = mail_agent
    recorder.cut_before_reply = True
    result = await _unknown(api_base, recorder, clock)
    assert result.response is None


async def test_504는_나갔을_수_있다고_한다(mail_agent, clock):
    api_base, recorder = mail_agent
    recorder.plain = (504, {"message": "upstream timeout"})
    assert "HTTP 504" in (await _unknown(api_base, recorder, clock)).error


async def test_사유가_길어도_나갔을_수_있다가_알림의_한_줄_안에_남는다(mail_agent, clock):
    """실패 알림은 stderr를 줄마다 `LINE_MAX`자로 자른다 — 붙임말은 끝에 있어 먼저 잘린다."""
    from src.presentation.api.notify import LINE_MAX

    api_base, recorder = mail_agent
    recorder.plain = (504, {"message": "x" * 5000})
    error = (await _unknown(api_base, recorder, clock)).error
    assert error.endswith(MAYBE_SENT) and len(f"  ❌ 메일 실패 — {error}") <= LINE_MAX


async def test_200이_아닌_2xx도_sent가_아니다(mail_agent, clock):
    api_base, recorder = mail_agent
    recorder.plain = (202, {"message": "accepted"})
    assert "HTTP 202" in (await _unknown(api_base, recorder, clock)).error


@pytest.mark.parametrize("last", ["TASK_STATE_WORKING", "TASK_STATE_INPUT_REQUIRED", "TASK_STATE_CANCELED"])
async def test_최종_상태_없이_끝나면_나갔을_수_있다고_한다(mail_agent, clock, last):
    api_base, recorder = mail_agent
    recorder.steps = [task_event(), status_event(last)]
    assert last in (await _unknown(api_base, recorder, clock)).error


async def test_상태가_하나도_없으면_나갔을_수_있다고_한다(mail_agent, clock):
    api_base, recorder = mail_agent
    recorder.plain = (200, {"message": "welcome"})
    assert "welcome" in (await _unknown(api_base, recorder, clock)).error


async def test_접수_뒤의_JSON_RPC_오류는_나갔을_수_있다고_한다(mail_agent, clock):
    api_base, recorder = mail_agent
    recorder.steps = [*finished(), rpc_error("Internal error")]
    assert "Internal error" in (await _unknown(api_base, recorder, clock)).error


async def test_응답_없이_시간이_다_가면_나갔을_수_있다고_한다(mail_agent, clock):
    api_base, recorder = mail_agent
    recorder.hang_before_reply = True
    assert "0.3초" in (await _unknown(api_base, recorder, clock, timeout_s=0.3)).error


async def test_timeout_s는_전체_상한이다(mail_agent, clock):
    """조각이 계속 오면 읽기 한 번마다의 상한은 영원히 안 걸린다."""
    api_base, recorder = mail_agent
    recorder.steps = [task_event()] + [0.1, status_event("TASK_STATE_WORKING")] * 30
    started = time.perf_counter()
    result = await _unknown(api_base, recorder, clock, timeout_s=0.5)
    assert time.perf_counter() - started < 1.5 and "0.5초" in result.error


async def test_4xx의_본문이_안_끝나도_상태_코드로_판정한다(mail_agent, clock):
    """오류 본문을 읽다 시간이 다 가도 4xx는 4xx다 — 안 나갔다."""
    api_base, recorder = mail_agent
    recorder.stalled_status = 403
    result = await _send(api_base, clock, timeout_s=0.3)
    assert result.status == "error" and "HTTP 403" in result.error and not result.maybe_sent and MAYBE_SENT not in result.error


# ── 프록시 ────────────────────────────────────────────────────────────

async def test_trust_env_proxy가_이_커넥션의_프록시를_정한다(mail_agent, clock, monkeypatch):
    api_base, recorder = mail_agent
    for name in ("NO_PROXY", "no_proxy", "ALL_PROXY", "all_proxy"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:9")
    monkeypatch.setenv("http_proxy", "http://127.0.0.1:9")
    assert (await _send(api_base, clock, trust_env_proxy=False)).status == "sent"
    through = await _send(api_base, clock)
    assert through.status == "error" and not through.maybe_sent and MAYBE_SENT not in through.error and len(recorder.requests) == 1


# ── 꺼져 있을 때 ──────────────────────────────────────────────────────

async def test_꺼져_있으면_보내지_않고_건너뜀을_돌려준다(clock):
    """조용히 아무것도 안 하면 '보낸 줄 알았는데 안 갔다'가 된다."""
    result = await build_mail(MailConfig(), clock=clock).send("제목", "본문")
    assert result.status == "skipped"
    assert result.reason == "mail.enabled=false"
    assert result.recipients == []


async def test_꺼져_있으면_네트워크를_안_탄다(clock):
    # api_base가 없는 주소여도 연결 오류가 아니라 skipped여야 한다.
    cfg = MailConfig(enabled=False, api_base="http://127.0.0.1:9", agent_id="x")
    assert (await build_mail(cfg, clock=clock).send("제", "본")).status == "skipped"


# ── 미리보기·대역 ─────────────────────────────────────────────────────

def test_preview는_나갈_요청이고_키가_안_담긴다(clock):
    preview = AgentMailSender(_cfg("http://x"), clock=clock).preview("제목", "본문")
    assert preview["url"] == "http://x/agent-abc" and preview["body"]["method"] == "SendStreamingMessage"
    assert json.loads(preview["body"]["params"]["message"]["parts"][0]["text"])["subject"] == "제목"
    assert preview["headers"]["x-generative-ai-user-email"] == MAIL_USER                    # 누구로 보내지는지는 보여야 한다
    assert preview["headers"]["x-generative-ai-client"] == preview["headers"]["x-openapi-token"] == "***"
    assert MAIL_CLIENT_KEY not in str(preview) and MAIL_PASS_KEY not in str(preview)


def test_꺼진_설정도_미리보기는_된다(clock):
    """`mail send --dry-run`은 꺼져 있어도 나갈 모양을 보인다 — 키가 없다고 죽으면 안 된다."""
    assert AgentMailSender(MailConfig(), clock=clock).preview("제목", "본문")["recipients"] == []


async def test_기록만_하는_대역이_같은_요청을_만든다(clock):
    """대역이 다른 것을 만들면 테스트가 검증하는 것과 실제가 달라진다."""
    from src.infrastructure.mail_fakes import RecordingMailSender

    cfg = _cfg("http://x")
    recorder = RecordingMailSender(cfg, clock=clock)
    assert (await recorder.send("제목", NASTY)).status == "sent"
    assert recorder.sent == [{"subject": "제목", "text": compose_text(cfg, "제목", NASTY)}]
    assert recorder.preview("제목", NASTY) == AgentMailSender(cfg, clock=clock).preview("제목", NASTY)


# ── 본문 한도(메일 ① — 리포트 HTML 약 147000자가 100000자에서 태그 중간에 잘렸다) ──

def _report_like(total: int) -> str:
    """리포트 HTML 꼴 — 바깥 720px 표 안에 두 칸짜리 행이 이어지는 문서를 `total`자 남짓으로."""
    head = ('<!DOCTYPE html>\n<html lang="ko"><head><meta charset="utf-8"><title>t</title></head><body style="margin:0;">'
            '<table role="presentation" width="720" style="width:720px;"><tr><td style="padding:0 28px;">'
            '<table role="presentation" width="100%" style="border-collapse:collapse;">')
    tail = "</table></td></tr></table></body></html>"
    rows, i = [], 0
    while len(head) + sum(map(len, rows)) + len(tail) < total:
        rows.append(f'<tr valign="top"><td style="padding:9px 10px;color:#1a1a1a;">구미 {i}라인</td>'
                    f'<td align="right" style="padding:9px 10px;color:#1a1a1a;">{i * 7}</td></tr>')
        i += 1
    return head + "".join(rows) + tail


def _balanced(html: str) -> list[str]:
    from html.parser import HTMLParser

    class Balance(HTMLParser):
        def __init__(self):
            super().__init__()
            self.stack, self.problems = [], []

        def handle_starttag(self, tag, attrs):
            if tag not in {"meta", "br", "img", "hr", "input", "link"}:
                self.stack.append(tag)

        def handle_endtag(self, tag):
            if not self.stack or self.stack[-1] != tag:
                self.problems.append(f"{self.stack[-1:]} vs </{tag}>")
            else:
                self.stack.pop()
    parser = Balance()
    parser.feed(html)
    return parser.problems + [f"안 닫힘 <{t}>" for t in parser.stack]


def _body_of(text: str) -> str:
    return json.loads(text)["body"]


def test_본문_한도는_config에_있고_기본_300000자다():
    from pydantic import ValidationError

    assert MailConfig().max_body_chars == 300_000 and _cfg("http://x", max_body_chars=5000).max_body_chars == 5000
    with pytest.raises(ValidationError, match="max_body_chars"):
        MailConfig(max_body_chars=0)
    import src.infrastructure.mail_agent as agent
    assert not hasattr(agent, "MAX_BODY_CHARS")                     # 한도는 한 곳 — 상수가 남으면 둘 중 하나가 거짓말을 한다


def test_한도_안의_리포트_본문은_안_잘린다():
    body = _report_like(150_000)
    assert len(body) >= 150_000
    assert _body_of(compose_text(_cfg("http://x"), "제목", body)) == body


def test_한도를_넘은_리포트_본문은_마지막_행_끝에서_잘리고_열린_태그를_닫고_안내가_보이는_행으로_붙는다():
    body = _report_like(400_000)
    out = _body_of(compose_text(_cfg("http://x"), "제목", body))
    assert len(out) <= 300_000 and _balanced(out) == []
    row = out.index('<tr><td colspan="2" ')
    kept = out[:row]
    assert kept.endswith("</tr>") and body.startswith(kept)                                     # 태그 중간이 아니라 행 경계
    note = out[row:out.index("</tr>", row) + len("</tr>")]
    assert "본문이 300,000자를 넘어 여기서 잘렸다" in note and f"전체 {len(body):,}자" in note and "background:" in note
    assert out[row + len(note):] == "</table></td></tr></table></body></html>"                   # 안내 행은 그 표 안, 남은 태그는 차례로 닫는다
    small = _body_of(compose_text(_cfg("http://x", max_body_chars=5000), "제목", body))
    assert len(small) <= 5000 and _balanced(small) == [] and "본문이 5,000자를 넘어" in small


def test_표_행이_없는_본문은_전처럼_글자_자리에서_잘린다():
    out = _body_of(compose_text(_cfg("http://x", max_body_chars=1000), "제목", "가" * 5000))
    assert out == "가" * 1000 + "\n\n…(본문이 너무 길어 잘렸다)"


def test_글자_자리에서_자를_때_태그나_엔티티_중간이면_그_앞에서_자른다():
    """평문도 이제 HTML로 나간다 — `<b` 뒤에 안내가 붙으면 안내가 태그 안으로 들어가 받는 사람에게 안 보인다."""
    note = "\n\n…(본문이 너무 길어 잘렸다)"
    assert cut_body("<p>" + "가" * 95 + "<br>나", 100) == "<p>" + "가" * 95 + note
    assert cut_body("<p>" + "가" * 94 + "&amp;나", 100) == "<p>" + "가" * 94 + note
    assert cut_body("<p>" + "가" * 92 + "<br>나나나", 100) == "<p>" + "가" * 92 + "<br>나" + note      # 다 들어간 태그는 둔다


def test_나갔을_수_있다는_실패에만_붙는다(clock):
    """보냈다면서 나갔을 수 있다고 하면 장부가 어느 쪽인지 정할 수 없다."""
    from pydantic import ValidationError

    from src.domain.mail import MailResult
    base = dict(sent_at=clock(), recipients=[], subject="s")
    assert MailResult(status="error", error="끊김", **base).maybe_sent is False
    with pytest.raises(ValidationError):
        MailResult(status="sent", maybe_sent=True, **base)


def test_수신자는_켜져_있을_때만_있다(clock):
    """발행이 이것으로 "보낼 실행인가"를 안다 — 꺼진 설정에서 장부를 잡으면 안 된다."""
    on = _cfg("http://127.0.0.1:9")
    assert AgentMailSender(on, clock=clock).recipients == on.recipients
    off = on.model_copy(update={"enabled": False})
    assert AgentMailSender(off, clock=clock).recipients == []
