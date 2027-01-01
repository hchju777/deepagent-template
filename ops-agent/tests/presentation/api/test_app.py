"""경계 — CMD 한 줄(`uvicorn src.presentation.api.app:app`)이 실제로 뜨고, 진짜 CLI를 부르고, 스케줄러를 띄우고 내리는가.

경로 테스트는 가짜 CLI로 argv만 본다. 여기는 **실물 전 구간**이다: uvicorn 프로세스 → 작업 실행기 → 이 리포의
`python -m src schedule --list`. 다른 폴더에서 띄워도 리포 루트의 config를 읽는지(cwd에 안 기대는지)도 같이 본다.
"""
import os
import socket
import subprocess
import sys
import time

import httpx
import pytest

from src.presentation.api.jobs import REPO_ROOT

DUMMY_ENV = {"LLM_BASE_URL": "https://gw.example.com/v1", "LLM_PASS_KEY": "p", "LLM_CLIENT_KEY": "c",
             "MAIL_AGENT_ID": "a", "MAIL_CLIENT_KEY": "mc", "MAIL_PASS_KEY": "mp", "MAIL_USER_EMAIL": "sender@example.com",
             "OPS_API_USER": "fake-api-user", "OPS_API_PASSWORD": "fake-api-secret-9",
             "BUILD_COMMIT": "deadbee", "BUILD_TIME": "2026-10-30T08:00:00+09:00"}


AUTH = (DUMMY_ENV["OPS_API_USER"], DUMMY_ENV["OPS_API_PASSWORD"])


def test_uvicorn이_찾는_이름이_있다():
    from uvicorn.importer import import_from_string
    app = import_from_string("src.presentation.api.app:app")
    ctx = app.state.ctx
    assert ctx.root == REPO_ROOT
    assert str(ctx.clock().tzinfo) == "Asia/Seoul"            # app.json의 timezone — 컨테이너 TZ(UTC)가 아니다


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def served(tmp_path):
    port = _free_port()
    env = {**os.environ, **DUMMY_ENV, "PYTHONPATH": str(REPO_ROOT)}
    log = tmp_path / "uvicorn.log"
    with open(log, "wb") as sink:
        proc = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "src.presentation.api.app:app", "--host", "127.0.0.1",
             "--port", str(port)],
            cwd=tmp_path, env=env, stdout=sink, stderr=subprocess.STDOUT)
    base = f"http://127.0.0.1:{port}"
    try:
        deadline = time.monotonic() + 30
        while True:
            try:
                if httpx.get(f"{base}/health", timeout=1).status_code == 200:
                    break
            except httpx.HTTPError:
                pass
            if proc.poll() is not None or time.monotonic() > deadline:
                pytest.fail(f"uvicorn이 안 떴다 — {log.read_text(encoding='utf-8', errors='replace')}")
            time.sleep(0.2)
        yield base, log
    finally:
        proc.terminate()
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.kill()
            pytest.fail("종료 신호에 10초 안에 안 내려왔다 — lifespan(스케줄러)이 멈춤을 못 받는다")


def test_uvicorn으로_떠서_진짜_CLI를_부른다(served):
    served, log = served
    # 인증 없이 열리는 것은 /health·/ready뿐이다. 남의 페이지에서 온 쓰기는 인증이 맞아도 막는다.
    assert httpx.get(f"{served}/health").status_code == 200
    ready = httpx.get(f"{served}/ready")
    assert ready.status_code == 200, ready.text
    pause = f"{served}/internal/v1/ops/schedule/pause"
    for refused in (httpx.get(f"{served}/version"), httpx.get(f"{served}/docs"), httpx.post(pause),
                    httpx.get(f"{served}/version", auth=(AUTH[0], "wrong"))):
        assert refused.status_code == 401 and refused.headers["www-authenticate"].startswith("Basic")
    assert httpx.post(pause, auth=AUTH, headers={"Origin": "http://evil.example"}).status_code == 403

    with httpx.Client(auth=AUTH, headers={"Origin": served}) as c:
        _runs_real_cli(c, served)
    said = log.read_text(encoding="utf-8", errors="replace")
    assert "401" in said and not [value for value in AUTH if value in said]


def _runs_real_cli(client, served):
    version = client.get(f"{served}/version").json()
    assert version["commit"] == "deadbee"
    assert any(s["name"] == "daily-alarm" for s in version["scenarios"])

    response = client.post(f"{served}/internal/v1/ops/schedule/list", params={"wait_s": 50}, timeout=60)
    job = response.json()
    assert response.status_code == 200, job
    assert job["status"] == "ok", job["stderr"]
    assert job["command"].endswith("-u -m src schedule --list")
    assert "daily-alarm" in job["stdout"]

    listed = client.get(f"{served}/internal/v1/ops/jobs").json()
    assert listed["jobs"][0]["id"] == job["id"]

    # lifespan이 스케줄러를 띄웠다 — 컨테이너에 schedule 명령이 따로 없어도 리포트가 돈다.
    schedule = client.get(f"{served}/internal/v1/ops/schedule").json()
    assert schedule["running"] is True and schedule["error"] is None
    row = next(r for r in schedule["scenarios"] if r["name"] == "daily-alarm")
    assert row["on"] is True and row["next_run"]
    # 오늘 기준일 장부와 건너뜀 — 08:00 근처 재시작을 사람이 여기서 본다.
    assert {"day", "sent", "ledger", "slot", "missed", "app_started_at", "started_after_slot"} <= set(row["today"]), \
        row["today"]
