"""인프로세스 가짜 게이트웨이 — **진짜 HTTP**로 어댑터를 검증한다.

httpx를 목으로 갈아끼우지 않는 이유: 그러면 "헤더가 실제로 소켓에 나갔는가"를
검증할 수 없다. 헤더 이름 오타(`X-OPENAI-TOKEN` vs `X-OPENAPI-TOKEN`)는 목에서는
절대 안 잡히고 사내에서 401로 나타난다.

서버가 헤더 셋을 검사해 틀리면 401을 돌려주므로, 200이 온 것 자체가
"헤더가 맞게 나갔다"는 증거다.
"""
import json
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer, ThreadingHTTPServer

import pytest

PASS_KEY, CLIENT_KEY, MODEL_ID = "pass-123", "client-456", "339"


class _Recorder:
    def __init__(self):
        self.requests: list[dict] = []
        self.reply = "pong"
        self.status = 200
        self.payload = None          # 설정하면 이 모양을 그대로 돌려준다
        self.rate_limit: list = []   # 비어 있지 않으면 요청마다 하나씩 꺼내 **429 본문**으로 돌려준다
        self.retry_after = None      # 429에 붙일 Retry-After 헤더
        self.stall: list = []        # 비어 있지 않으면 스트리밍 요청마다 하나씩 꺼내 — 조각을 보낸 뒤 끝 표시 없이 그 초만큼 멈춘다
        self.finish = "stop"         # 스트림 마지막 조각의 종료 사유 — `length`면 토큰 상한(R3-5c ②)
        self.usage = None            # 설정하면 끝 표시 뒤 본문 없는 뒷조각(스트림)·응답(비스트림)에 `usage`를 싣는다(R3-5d ②, R3-5e ⑤)


def _handler_for(recorder: _Recorder):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a): pass

        def _send(self, code, body):
            raw = json.dumps(body, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_POST(self):
            headers = {k.lower(): v for k, v in self.headers.items()}
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            recorder.requests.append({"path": self.path, "headers": headers, "body": body})

            wrong = [n for n, want in (("x-fabrix-client", PASS_KEY),
                                       ("x-openapi-token", CLIENT_KEY),
                                       ("x-llm-model-id", MODEL_ID))
                     if headers.get(n) != want]
            if wrong:
                return self._send(401, {"error": {"message": f"bad headers: {wrong}"}})
            if recorder.status >= 400:
                return self._send(recorder.status, {"error": {"message": "boom"}})
            if recorder.rate_limit:
                raw = json.dumps(recorder.rate_limit.pop(0), ensure_ascii=False).encode("utf-8")
                self.send_response(429)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                if recorder.retry_after is not None:
                    self.send_header("Retry-After", str(recorder.retry_after))
                self.end_headers()
                return self.wfile.write(raw)
            if recorder.payload is not None:
                return self._send(200, recorder.payload)
            if body.get("tools"):
                # 네이티브 함수 호출(R3-5v ⑦) — 강제된 함수 하나를 부르고 그 인자에 답을 싣는다.
                name = body["tools"][0]["function"]["name"]
                if body.get("stream"):
                    return self._stream_tool(body.get("model"), name, recorder.reply)
                call = {"id": "call_fake", "type": "function", "function": {"name": name, "arguments": recorder.reply}}
                return self._send(200, {"id": "chatcmpl-fake", "model": body.get("model"),
                                        "choices": [{"message": {"role": "assistant", "content": None, "tool_calls": [call]},
                                                     "finish_reason": "tool_calls"}]})
            if body.get("stream"):
                return self._stream(body.get("model"), recorder.reply)
            self._send(200, {"id": "chatcmpl-fake", "model": body.get("model"),
                             "choices": [{"message": {"role": "assistant",
                                                      "content": recorder.reply}}],
                             **({"usage": recorder.usage} if recorder.usage else {})})

        def _stream_tool(self, model, name, args):
            """SSE — 함수 호출의 인자를 두 조각으로(첫 조각에 id·이름), 끝은 `[DONE]`."""
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            half = max(1, len(args) // 2)
            deltas = [{"role": "assistant", "content": None,
                       "tool_calls": [{"index": 0, "id": "call_fake", "type": "function", "function": {"name": name, "arguments": args[:half]}}]},
                      {"tool_calls": [{"index": 0, "function": {"arguments": args[half:]}}]}]
            for n, delta in enumerate(deltas):
                chunk = {"id": "chatcmpl-fake", "object": "chat.completion.chunk", "model": model,
                         "choices": [{"index": 0, "delta": delta, "finish_reason": "tool_calls" if n == len(deltas) - 1 else None}]}
                self.wfile.write(f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n".encode("utf-8"))
                self.wfile.flush()
            self.wfile.write(b"data: [DONE]\n\n")

        def _stream(self, model, text):
            """SSE — 답을 두 조각으로 나눠 보낸다. 조각마다 `data:` 한 줄, 끝은 `[DONE]`(OpenAI 규약)."""
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            half = max(1, len(text) // 2)
            pieces = (text[:half], text[half:])
            # 사내 측정 #4: 조각 520개 뒤 끝 표시(`finish_reason`·`[DONE]`) 없이 멈췄다 — 그 모양.
            stall = recorder.stall.pop(0) if recorder.stall else None
            for n, piece in enumerate(pieces):
                # 마지막 조각에 `finish_reason: "stop"` — OpenAI 규약이고, langchain-openai는 **그 조각에서만** `model`을
                # `response_metadata.model_name`으로 올린다. 없으면 스트리밍 답의 reported_model이 비어 모델 확인이 죽는다.
                last = n == len(pieces) - 1 and stall is None
                chunk = {"id": "chatcmpl-fake", "object": "chat.completion.chunk", "model": model,
                         "choices": [{"index": 0, "delta": {"role": "assistant", "content": piece},
                                      "finish_reason": recorder.finish if last else None}]}
                self.wfile.write(f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n".encode("utf-8"))
                self.wfile.flush()
            if stall is not None:
                time.sleep(stall)
                return
            if recorder.usage:
                # 게이트웨이는 `stream_options` 없이도 usage를 싣는다(사람 확인 10-19) — 어느 조각에 싣는지는 게이트웨이의 일이고, 여기서는 끝 표시
                # **뒤** 본문 없는 조각에 싣는다. 그 뒷조각의 `response_metadata`가 비어 있지 않아(langchain-openai가 조각마다 붙이는 값) 종료
                # 사유를 덮던 것이 측정 #15 P1-6(30/30 "모름")의 모양이다.
                trailer = {"id": "chatcmpl-fake", "object": "chat.completion.chunk", "model": model,
                           "choices": [{"index": 0, "delta": {}, "finish_reason": None}], "usage": recorder.usage}
                self.wfile.write(f"data: {json.dumps(trailer, ensure_ascii=False)}\n\n".encode("utf-8"))
                self.wfile.flush()
            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()
    return Handler


@pytest.fixture
def gateway():
    """(base_url, recorder)를 돌려준다. 포트는 OS가 고른다."""
    recorder = _Recorder()
    server = HTTPServer(("127.0.0.1", 0), _handler_for(recorder))
    # poll_interval 기본값(0.5s)이면 shutdown()이 그만큼 기다린다 — 테스트마다
    # 0.5초가 쌓여 14개에 7초가 된다.
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01},
                              daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/v1", recorder
    finally:
        server.shutdown()
        server.server_close()


# ── 메일 Agent 대역 (A2A 1.0, SSE) ────────────────────────────────────

MAIL_CLIENT_KEY = "mail-client-1"
MAIL_PASS_KEY = "mail-pass-2"
MAIL_USER = "sender@example.com"

CUT, HANG = "끊는다", "멈춘다"          # 대본의 특별한 걸음


def rpc(result: dict) -> dict:
    return {"jsonrpc": "2.0", "id": 1, "result": result}


def rpc_error(message: str, code: int = -32603) -> dict:
    return {"jsonrpc": "2.0", "id": 1, "error": {"code": code, "message": message}}


def task_event(state: str = "TASK_STATE_SUBMITTED") -> dict:
    return rpc({"task": {"id": "task-1", "contextId": "c", "status": {"state": state}}})


def status_event(state: str, text: str | None = None) -> dict:
    status = {"state": state}
    if text is not None:
        status["message"] = {"messageId": "m", "role": "ROLE_AGENT", "parts": [{"text": text}]}
    return rpc({"statusUpdate": {"taskId": "task-1", "contextId": "c", "status": status}})


def answer_event(text: str) -> dict:
    return rpc({"artifactUpdate": {"taskId": "task-1", "contextId": "c",
                                   "artifact": {"artifactId": "a", "parts": [{"text": text}]}}})


def finished(answer: str = "보냈습니다", state: str = "TASK_STATE_COMPLETED") -> list:
    """사내에서 본 차례 그대로."""
    return [task_event(), status_event("TASK_STATE_WORKING"), answer_event(answer), status_event(state)]


class _AgentRecorder:
    """받은 것과, 어떻게 답할지의 대본."""

    def __init__(self):
        self.requests: list[dict] = []
        self.delivered: list[str] = []
        # 대본 — dict는 `data:` 한 줄, bytes는 그대로, float은 그만큼 쉼, CUT은 연결을 끊음, HANG은 시험이 끝날 때까지 멈춤.
        self.steps: list = finished()
        self.cut_before_reply = False
        self.hang_before_reply = False
        # 200이 아니거나 SSE가 아닌 답 — (상태 코드, JSON 본문).
        self.plain: tuple[int, dict] | None = None
        self.stalled_status: int | None = None      # 상태 줄과 헤더만 보내고 본문이 안 끝나는 답
        self.released = threading.Event()


def _agent_handler_for(recorder: "_AgentRecorder"):
    class Handler(BaseHTTPRequestHandler):
        # 1.1이어야 청크로 보내다 끊은 것(중간 끊김)과 다 보내고 닫은 것(정상 끝)이 받는 쪽에서 갈린다.
        protocol_version = "HTTP/1.1"

        def log_message(self, *a): pass

        def _json(self, code, body):
            raw = json.dumps(body, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def _cut(self):
            self.close_connection = True
            self.wfile.flush()
            self.connection.shutdown(socket.SHUT_RDWR)

        def _chunk(self, raw: bytes):
            self.wfile.write(f"{len(raw):x}\r\n".encode() + raw + b"\r\n")
            self.wfile.flush()

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            recorder.requests.append({"path": self.path, "headers": dict(self.headers.items()), "body": body})
            if (self.headers.get("x-generative-ai-client") != MAIL_CLIENT_KEY
                    or self.headers.get("x-openapi-token") != f"Bearer {MAIL_PASS_KEY}"
                    or self.headers.get("x-generative-ai-user-email") != MAIL_USER):
                return self._json(401, {"message": "unauthorized"})
            if recorder.plain is not None:
                return self._json(*recorder.plain)
            if recorder.stalled_status is not None:
                self.send_response(recorder.stalled_status)
                self.send_header("Content-Length", "100")
                self.end_headers()
                recorder.released.wait(10)
                return self._cut()
            # 실제 Agent는 text를 JS로 평가한다 — JSON은 그 부분집합이라 json으로 읽는다. 수신자는 세미콜론으로만 가른다:
            # 쉼표로 이으면 한 덩어리 주소가 되어 완료라고 답하고 아무에게도 안 간다(사내 확인).
            mail = json.loads(body["params"]["message"]["parts"][0]["text"])
            recorder.delivered += [a for a in mail["to"].split(";") if "," not in a and " " not in a]
            if recorder.cut_before_reply:
                return self._cut()
            if recorder.hang_before_reply:
                recorder.released.wait(10)
                return self._cut()
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Transfer-Encoding", "chunked")
            self.end_headers()
            try:
                for step in recorder.steps:
                    if step == CUT:
                        return self._cut()
                    if step == HANG:
                        recorder.released.wait(10)
                        return self._cut()
                    if isinstance(step, float):
                        time.sleep(step)
                        continue
                    self._chunk(step if isinstance(step, bytes)
                                else b"data: " + json.dumps(step, ensure_ascii=False).encode("utf-8") + b"\n\n")
                self.wfile.write(b"0\r\n\r\n")
            except OSError:                     # 상한에 걸린 클라이언트가 먼저 끊었다
                self.close_connection = True
    return Handler


@pytest.fixture
def mail_agent():
    """(api_base, recorder)를 돌려준다."""
    recorder = _AgentRecorder()
    server = ThreadingHTTPServer(("127.0.0.1", 0), _agent_handler_for(recorder))
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01},
                              daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/a2a", recorder
    finally:
        recorder.released.set()
        server.shutdown()
        server.server_close()
