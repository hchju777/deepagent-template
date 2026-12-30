"""리포트 메일이 두 번 나가지 않는다 — **진짜 CLI 프로세스**와 진짜 HTTP로 보는 완료 기준 셋(메일 ④).

장부의 규칙 하나하나는 `tests/report/test_ledger.py`·`test_publish.py`가 본다. 여기서 보는 것은 프로세스 경계에서만 일어나는 일이다:
두 프로세스가 동시에 돌기, 보내는 중에 죽기, 죽은 뒤 다른 프로세스(API)가 그것을 알아채기. 메일 서버는 이 프로세스 안의 가짜다.
"""
import json
import os
import subprocess
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from src.report import exit_codes, ledger

from tests.infrastructure.conftest import MAIL_CLIENT_KEY, MAIL_PASS_KEY, MAIL_USER, finished
from tests.infrastructure.conftest import mail_agent  # noqa: F401 — 픽스처
from tests.presentation.api.conftest import make_app, serve
from tests.presentation.api.test_watch import Ticker

ROOT = Path(__file__).resolve().parents[1]
TODAY, DAY = "2026-09-07", date(2026, 9, 4)
# 파이썬 하나가 뜨고 메일을 보내고 끝나기까지. 바쁜 사내 PC는 기동만 수 초라 넉넉히 둔다 — 멎은 것을 잡는 상한이지 재는 값이 아니다.
PROCESS_S = 60.0
KST = ZoneInfo("Asia/Seoul")


@pytest.fixture
def world(tmp_path, mail_agent):  # noqa: F811
    """`src/`와 `config/`가 나란히 있는 루트 — API의 작업 실행기가 여기서 `python -m src`를 띄우고, 그것이 진짜 CLI다."""
    api_base, recorder = mail_agent
    root = tmp_path / "repo"
    (root / "src").mkdir(parents=True)
    # 폴더를 링크하지 않는다 — Windows에서는 권한이 있어야 한다.
    (root / "src" / "__init__.py").write_text(f"__path__ = [{str(ROOT / 'src')!r}]\n", encoding="utf-8")
    config = root / "config"
    (config / "scenarios").mkdir(parents=True)
    (config / "app.json").write_text(json.dumps({
        "timezone": "Asia/Seoul", "output_dir": "output", "llm": {"adapter": "echo", "model": "dev"},
        "mail": {"enabled": True, "recipients": ["ops@example.com"], "notify_to": ["oncall@example.com"],
                 "api_base": api_base, "agent_id": "a1", "client_key": MAIL_CLIENT_KEY, "pass_key": MAIL_PASS_KEY,
                 "user_email": MAIL_USER, "trust_env_proxy": False}}), encoding="utf-8")
    (config / "registry.json").write_text(json.dumps({"sites": [{"gbm": "mx", "fct": f} for f in ("gumi", "sevt")]}),
                                          encoding="utf-8")
    for fct in ("gumi", "sevt"):
        (config / "fct" / fct).mkdir(parents=True)
        (config / "fct" / fct / "mx.json").write_text(json.dumps({"infra": {
            "redis": {"url": "redis://h:6379"}, "mongodb": {"url": "mongodb://h:27017", "database": "twin"}}}),
            encoding="utf-8")
    (config / "scenarios" / "daily-alarm.json").write_text(json.dumps({
        "kind": "alarm_daily", "title": "일일 알람 리포트", "source": {"collection": "alarm", "date_field": "occ_date"},
        "scope": {"gbms": ["mx"], "sites": ["mx/gumi", "mx/sevt"]},
        # 꺼 둔다 — 켜 두면 테스트를 돌린 요일과 시각에 따라 **오늘 슬롯**의 "장부 없음" 알림이 한 통 더 간다.
        "schedule": {"enabled": False, "kind": "cron", "cron": "0 8 * * 1-5"}}), encoding="utf-8")
    seeds = {"mongo": {"alarm": [{"occ_date": "2026-09-04 09:00:00", "gbm": "mx", "plant": "gumi", "part_code": "PN100",
                                  "line_code": "P222", "line_name": "조립2라인", "scen_id": "S01", "scen_name": "재고 불일치",
                                  "status": 0}]}}
    (root / "seeds.json").write_text(json.dumps({"mx/gumi": seeds, "mx/sevt": seeds}), encoding="utf-8")
    return root, recorder


def start(root) -> subprocess.Popen:
    return subprocess.Popen([sys.executable, "-m", "src", "report", "run", "--today", TODAY, "--stub-seeds", "seeds.json"],
                            cwd=root, env={**os.environ, "PYTHONIOENCODING": "utf-8"}, text=True, encoding="utf-8",
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def finish(proc) -> tuple[int, str]:
    out, err = proc.communicate(timeout=PROCESS_S)
    return proc.returncode, out + err


def state(root) -> str | None:
    record, _ = ledger.read(root / "output", "daily-alarm", DAY)
    return record.state if record else None


def mail_of(request) -> dict:
    return json.loads(request["body"]["params"]["message"]["parts"][0]["text"])


def test_전_법인을_못_읽으면_한_통도_안_나간다(world):
    root, recorder = world
    for fct in ("gumi", "sevt"):
        (root / "config" / "fct" / fct / "mx.json").write_text("{깨짐", encoding="utf-8")
    code, said = finish(start(root))
    assert code == exit_codes.FAILED and "2곳 중 2곳" in said, said
    assert recorder.requests == [] and not (root / "output").exists()


def test_CLI_둘이_동시에_돌아도_한_통이다(world):
    root, recorder = world
    recorder.steps = [1.5, *finished()]                       # 이긴 쪽이 아직 보내는 중일 때 진 쪽이 온다
    results = [finish(proc) for proc in [start(root), start(root)]]
    assert sorted(code for code, _ in results) == [exit_codes.OK, exit_codes.ALREADY_SENT], results
    assert len(recorder.requests) == 1 and state(root) == "sent"


async def test_보내다_죽으면_다시_돌려도_안_나가고_알림이_한_번_간다(world):
    root, recorder = world
    recorder.hang_before_reply = True
    proc = start(root)
    deadline = time.monotonic() + PROCESS_S
    while not recorder.requests:                              # 요청을 다 받았다 — 메일은 나갔을 수 있다
        assert proc.poll() is None and time.monotonic() < deadline, finish(proc)
        time.sleep(0.01)
    proc.kill()
    proc.communicate(timeout=30)
    recorder.hang_before_reply = False
    assert state(root) == "claimed"

    code, said = finish(start(root))
    assert code == exit_codes.ALREADY_SENT and "보내는 중" in said, said
    assert len(recorder.requests) == 1

    # 앱은 다른 프로세스다. 시각만 가짜이고 알림은 진짜 `mail send`가 보낸다.
    now = datetime.now(KST) + timedelta(minutes=16)
    ticker = Ticker()

    async def never(seconds, stop):
        return await stop.wait()
    app = make_app(root, clock=lambda: now, env=dict(os.environ), sleeper=never, watch_sleeper=ticker.sleeper)
    async with serve(app):
        await ticker.tick(timeout=PROCESS_S)
        assert state(root) == "unknown", app.state.ctx.runner.recent()      # 알림을 못 보냈으면 그 작업의 출력에 이유가 있다
        await ticker.tick(timeout=PROCESS_S)
    assert finish(start(root))[0] == exit_codes.ALREADY_SENT
    assert [mail_of(r)["to"] for r in recorder.requests] == ["ops@example.com", "oncall@example.com"]
    assert "나갔는지 모름" in mail_of(recorder.requests[1])["subject"]
