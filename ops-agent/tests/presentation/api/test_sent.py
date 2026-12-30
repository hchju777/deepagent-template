"""3단계 — 발송 장부를 API가 보는 자리: report/run의 409, resend, report/sent, GET /schedule의 오늘 상태.

기준일은 CLI와 같은 함수로 센다 — NOW(금 09:00)의 기준일은 목요일, 월요일의 기준일은 금요일이다.
"""
import json
from datetime import date, datetime

import pytest

from src.domain.mail import MAYBE_SENT
from src.presentation.api.assembly import OPS
from src.presentation.api.jobs import Job
from src.presentation.api.sent import mail_outcome
from src.report import ledger

from tests.presentation.api.conftest import (KST, NOW, SCENARIO, FakeTime, ScriptedRunner, make_app, real_parse, serve,
                                             until)

THU = date(2026, 10, 29)                 # NOW(금)의 기준일
FRI = date(2026, 10, 30)


def sent(output, day, **fields):
    record = ledger.SentRecord(**{"scenario": "daily-alarm", "day": day, "sent_at": datetime(2026, 10, 30, 8, 2, tzinfo=KST),
                                  "subject": "[운영리포트] 일일 알람 리포트", "recipients": 2, "trigger": "schedule",
                                  "job_id": "s1", **fields})
    assert ledger.write(output, record) is None
    return record


def html(output, day, text="<html>그날 리포트</html>"):
    path = output / f"daily-alarm-{day.isoformat()}.html"
    path.write_text(text, encoding="utf-8")
    return path


def fail_cli(cli_root, code):
    (cli_root / "src" / "__main__.py").write_text(f"import sys\nprint('가짜 실패', file=sys.stderr)\nsys.exit({code})\n",
                                                  encoding="utf-8")


# ── report/run ───────────────────────────────────────────────────────────

async def test_장부가_있으면_보내는_실행은_409와_장부(client, app, cli_root):
    sent(cli_root / "output", THU)
    response = await client.post(f"{OPS}/report/run", params={"dry_run": False})
    assert response.status_code == 409
    assert response.json()["ledger"]["day"] == THU.isoformat()
    assert app.state.ctx.runner.recent() == []                       # 30분짜리를 띄우지 않았다


@pytest.mark.parametrize("params", [{}, {"dry_run": True}, {"dry_run": False, "no_mail": True}])
async def test_보내지_않는_실행은_장부를_안_본다(client, cli_root, params):
    sent(cli_root / "output", THU)
    response = await client.post(f"{OPS}/report/run", params=params)
    assert response.status_code == 200, response.text


async def test_force면_장부가_있어도_보내고_CLI에_force를_넘긴다(client, cli_root):
    sent(cli_root / "output", THU)
    response = await client.post(f"{OPS}/report/run", params={"dry_run": False, "force": True})
    job = response.json()
    assert response.status_code == 200
    argv = json.loads(job["stdout"])["argv"]
    assert argv == ["report", "run", "--force", "--trigger", "manual", "--job-id", job["id"]]
    parsed = real_parse(argv)
    assert (parsed.force, parsed.trigger, parsed.job_id) == (True, "manual", job["id"])


async def test_today를_주면_그날의_기준일_장부를_본다(client, cli_root):
    """월요일(11-02)에 돌면 기준일은 금요일(10-30)이다 — 돌린 날이 아니다."""
    sent(cli_root / "output", FRI)
    blocked = await client.post(f"{OPS}/report/run", params={"dry_run": False, "today": "2026-11-02"})
    assert blocked.status_code == 409 and blocked.json()["ledger"]["day"] == FRI.isoformat()
    free = await client.post(f"{OPS}/report/run", params={"dry_run": False, "today": "2026-11-03"})
    assert free.status_code == 200


# ── report/resend ────────────────────────────────────────────────────────

async def test_resend는_그날_HTML을_원래_제목으로_보내고_끝나면_장부를_쓴다(client, cli_root):
    path = html(cli_root / "output", FRI)
    response = await client.post(f"{OPS}/report/resend", params={"date": "2026-10-30"})
    job = response.json()
    assert response.status_code == 200, job
    argv = json.loads(job["stdout"])["argv"]
    assert argv == ["mail", "send", f"--file={path}", "--subject=일일 알람 리포트 2026-11-02(월)"]
    parsed = real_parse(argv)
    assert (parsed.file, parsed.subject, parsed.dry_run) == (str(path), "일일 알람 리포트 2026-11-02(월)", False)
    record, _ = ledger.read(cli_root / "output", "daily-alarm", FRI)
    assert (record.trigger, record.job_id, record.recipients) == ("manual", job["id"], 2)
    assert record.subject == "[운영리포트] 일일 알람 리포트 2026-11-02(월)"


async def test_resend가_202로_돌아가도_끝난_뒤_장부를_쓴다(client, app, cli_root):
    html(cli_root / "output", FRI)
    response = await client.post(f"{OPS}/report/resend", params={"date": "2026-10-30", "wait_s": 0})
    job = app.state.ctx.runner.get(response.json()["id"])
    await app.state.ctx.runner.wait(job, 30)
    assert ledger.exists(cli_root / "output", "daily-alarm", FRI)


async def test_resend가_실패하면_장부가_없다(client, cli_root):
    html(cli_root / "output", FRI)
    fail_cli(cli_root, 1)
    response = await client.post(f"{OPS}/report/resend", params={"date": "2026-10-30"})
    assert response.json()["status"] == "failed"
    assert not ledger.exists(cli_root / "output", "daily-alarm", FRI)


async def test_resend는_장부가_있으면_409_force면_덮는다(client, cli_root):
    html(cli_root / "output", FRI)
    sent(cli_root / "output", FRI, job_id="old")
    blocked = await client.post(f"{OPS}/report/resend", params={"date": "2026-10-30"})
    assert blocked.status_code == 409 and blocked.json()["ledger"]["job_id"] == "old"
    forced = await client.post(f"{OPS}/report/resend", params={"date": "2026-10-30", "force": True})
    assert forced.status_code == 200
    record, _ = ledger.read(cli_root / "output", "daily-alarm", FRI)
    assert record.job_id == forced.json()["id"]


async def test_resend는_파일이_없으면_404(client):
    response = await client.post(f"{OPS}/report/resend", params={"date": "2026-10-30"})
    assert response.status_code == 404 and "daily-alarm-2026-10-30.html" in response.json()["detail"]


async def test_resend는_메일이_꺼져_있으면_안_보낸다(cli_root):
    """꺼져 있으면 `mail send`가 건너뛰고도 0으로 끝난다 — 그걸 발송으로 알고 장부를 쓰면 안 된다."""
    from tests.presentation.api.conftest import APP_JSON, write_config
    write_config(cli_root, app={**APP_JSON, "mail": {**APP_JSON["mail"], "enabled": False}})
    html(cli_root / "output", FRI)
    app = make_app(cli_root)
    async with serve(app) as c:
        response = await c.post(f"{OPS}/report/resend", params={"date": "2026-10-30"})
    assert response.status_code == 409 and "mail.enabled=false" in response.json()["detail"]
    assert app.state.ctx.runner.recent() == []


@pytest.mark.parametrize("state,says", [("sent", "이미 보냈다"), ("claimed", "보내는 중"), ("unknown", "나갔는지 모른다")])
async def test_409는_장부의_상태를_말한다(client, cli_root, state, says):
    """보내는 중인 것과 나갔는지 모르는 것은 할 일이 다르다 — 전부 "이미 보냈다"면 안 온 메일을 아무도 다시 안 보낸다."""
    html(cli_root / "output", THU)
    sent(cli_root / "output", THU, state=state)
    for path, params in ((f"{OPS}/report/run", {"dry_run": False}), (f"{OPS}/report/resend", {"date": THU.isoformat()})):
        response = await client.post(path, params=params)
        body = response.json()
        assert response.status_code == 409 and body["ledger"]["state"] == state
        assert says in body["detail"] and state in body["detail"] and "force" in body["detail"]


async def test_409는_깨진_장부도_말한다(client, cli_root):
    html(cli_root / "output", THU)
    path = ledger.path_for(cli_root / "output", "daily-alarm", THU)
    path.parent.mkdir(parents=True)
    path.write_text("{깨짐", encoding="utf-8")
    response = await client.post(f"{OPS}/report/resend", params={"date": THU.isoformat()})
    assert response.status_code == 409 and "읽을 수 없다" in response.json()["detail"]


# ── report/resend도 보내기 직전에 잡고 결과대로 적는다 ─────────────────────

def scripted(cli_root, **kwargs):
    runner = ScriptedRunner(cli_root, lambda: NOW, **kwargs)
    return make_app(cli_root, runner=runner), runner


def on_disk(cli_root, day=FRI):
    record, problem = ledger.read(cli_root / "output", "daily-alarm", day)
    assert problem is None, problem
    return record


async def test_resend가_보내는_동안_장부는_claimed고_또_누르면_409(cli_root):
    html(cli_root / "output", FRI)
    app, runner = scripted(cli_root)
    runner._new_id = iter(["r1", "r2"]).__next__
    runner.hold("r1")
    async with serve(app) as c:
        first = await c.post(f"{OPS}/report/resend", params={"date": FRI.isoformat(), "wait_s": 0})
        assert first.status_code == 202
        assert (on_disk(cli_root).state, on_disk(cli_root).job_id, on_disk(cli_root).trigger) == ("claimed", "r1", "manual")
        again = await c.post(f"{OPS}/report/resend", params={"date": FRI.isoformat()})
        assert again.status_code == 409 and "보내는 중" in again.json()["detail"]
        runner.release("r1")
        await runner.wait(runner.get("r1"), 10)
    assert (on_disk(cli_root).state, on_disk(cli_root).job_id) == ("sent", "r1")
    assert len(runner.recent()) == 1


@pytest.mark.parametrize("result", [
    dict(timed_out=True),
    dict(exit_code=1, stderr=f"  ❌ 메일 실패 — HTTP 504 — {MAYBE_SENT}\n"),
    dict(exit_code=-9),                                    # 밖에서 죽었다(메모리 부족 등) — 말을 남길 틈이 없다
])
async def test_resend가_나갔는지_모르면_unknown(cli_root, result):
    html(cli_root / "output", FRI)
    app, _ = scripted(cli_root, **result)
    async with serve(app) as c:
        await c.post(f"{OPS}/report/resend", params={"date": FRI.isoformat()})
    assert on_disk(cli_root).state == "unknown"


@pytest.mark.parametrize("exit_code", [-9, 1, None])
def test_시간_초과는_종료_코드와_상관없이_모르는_것이다(exit_code):
    """Windows에서 죽인 프로세스의 종료 코드는 1이고, 못 죽였으면 아예 없다."""
    job = Job(id="r1", argv=[], command=[], timeout_s=1.0, started_at=NOW, status="timeout", exit_code=exit_code)
    assert mail_outcome(job) == "unknown"


def test_못_띄운_작업은_안_나간_것이다():
    job = Job(id="r1", argv=[], command=[], timeout_s=1.0, started_at=NOW, status="failed", stderr="[작업 실행기] 못 띄웠다")
    assert mail_outcome(job) == "not_sent"


async def test_resend_force가_확실히_실패하면_원래_장부로_돌아온다(cli_root):
    html(cli_root / "output", FRI)
    before = sent(cli_root / "output", FRI, job_id="old")
    app, runner = scripted(cli_root, exit_code=1, stderr="  ❌ 메일 실패 — HTTP 401\n")
    async with serve(app) as c:
        await c.post(f"{OPS}/report/resend", params={"date": FRI.isoformat(), "force": True})
    assert on_disk(cli_root) == before and [job.status for job in runner.recent()] == ["failed"]


@pytest.mark.parametrize("force", [False, True])
async def test_resend가_자리가_없어_못_띄우면_장부를_놓는다(cli_root, force):
    """잡은 채로 두면 그날은 아무도 못 보내고, 15분 뒤 "보내다 죽었다"는 알림까지 간다."""
    html(cli_root / "output", FRI)
    before = sent(cli_root / "output", FRI, job_id="old") if force else None
    app, runner = scripted(cli_root)
    async with serve(app) as c:
        runner.hold("busy")
        runner.submit(["diag", "boot"], timeout_s=10.0, job_id="busy")
        response = await c.post(f"{OPS}/report/resend", params={"date": FRI.isoformat(), "force": force})
        assert response.status_code == 409 and response.json()["running"]["id"] == "busy"
        assert on_disk(cli_root) == before
        runner.release("busy")


async def test_resend는_장부를_못_쓰면_안_보낸다(cli_root):
    html(cli_root / "output", FRI)
    (cli_root / "output" / "sent").write_text("폴더 자리에 파일", encoding="utf-8")
    app, runner = scripted(cli_root)
    async with serve(app) as c:
        response = await c.post(f"{OPS}/report/resend", params={"date": FRI.isoformat()})
    assert response.status_code == 500 and "장부를 못 써서" in response.json()["detail"]
    assert runner.recent() == []


# ── report/sent ──────────────────────────────────────────────────────────

async def test_장부_목록과_하루(client, cli_root):
    sent(cli_root / "output", THU)
    sent(cli_root / "output", FRI, trigger="manual")
    listed = (await client.get(f"{OPS}/report/sent")).json()["records"]
    assert [r["day"] for r in listed] == [FRI.isoformat(), THU.isoformat()]
    one = await client.get(f"{OPS}/report/sent/2026-10-30")
    assert one.status_code == 200 and one.json()["trigger"] == "manual"
    assert (await client.get(f"{OPS}/report/sent/2026-10-28")).status_code == 404


# ── GET /schedule — 최근 결과의 나눔과 오늘 상태 ─────────────────────────────

@pytest.mark.parametrize("code,status", [(3, "warning"), (4, "already_sent"), (1, "failed")])
async def test_스케줄_최근_결과는_성공_경고_이미보냄_실패를_나눈다(cli_root, code, status):
    fake = FakeTime(datetime(2026, 10, 30, 7, 0, tzinfo=KST))
    app = make_app(cli_root, clock=fake.clock, sleeper=fake.sleeper,
                   runner=ScriptedRunner(cli_root, fake.clock, exit_code=code))
    async with serve(app) as c:
        await until(lambda: len(fake.asked) == 1)
        fake.wake()
        await until(lambda: len(fake.asked) == 2)
        [row] = (await c.get(f"{OPS}/schedule")).json()["scenarios"]
    assert (row["last"]["status"], row["last"]["exit_code"]) == (status, code)


async def today(cli_root, now, **kwargs):
    async with serve(make_app(cli_root, clock=lambda: now, **kwargs)) as c:
        [row] = (await c.get(f"{OPS}/schedule")).json()["scenarios"]
    return row["today"]


async def test_오늘_슬롯이_지났는데_발사도_장부도_없으면_missed(cli_root):
    """08:00 근처에 파드가 다시 뜨면 그날 슬롯은 건너뛰어지고 실패 알림도 안 간다 — 사람이 여기서 본다."""
    got = await today(cli_root, NOW)
    note = got.pop("note")
    assert got == {"day": THU.isoformat(), "sent": False, "ledger": None,
                   "slot": "2026-10-30T08:00:00+09:00", "missed": True,
                   "app_started_at": NOW.isoformat(), "started_after_slot": True}
    assert "08:00" in note and "09:00" in note and "재시작으로 장부가 사라졌다" in note


async def test_앱이_슬롯_전에_떴으면_슬롯_뒤라고_하지_않는다(cli_root):
    """재시작으로 장부가 사라진 경우와 가르는 칸이다 — 슬롯 전부터 떠 있었으면 그 설명은 틀린 말이다."""
    moments = iter([datetime(2026, 10, 30, 7, 0, tzinfo=KST)])
    app = make_app(cli_root, clock=lambda: next(moments, NOW))
    async with serve(app) as c:
        [row] = (await c.get(f"{OPS}/schedule")).json()["scenarios"]
    got = row["today"]
    assert (got["app_started_at"], got["started_after_slot"]) == ("2026-10-30T07:00:00+09:00", False)
    assert "note" not in got


async def test_장부가_있으면_슬롯_뒤에_떴어도_설명을_안_붙인다(cli_root):
    sent(cli_root / "output", THU)
    got = await today(cli_root, NOW)
    assert (got["missed"], got["started_after_slot"]) == (False, True) and "note" not in got


async def test_장부가_있으면_보냈고_missed가_아니다(cli_root):
    sent(cli_root / "output", THU)
    got = await today(cli_root, NOW)
    assert (got["sent"], got["missed"], got["ledger"]["job_id"]) == (True, False, "s1")


@pytest.mark.parametrize("state", ["claimed", "unknown"])
async def test_나갔는지_모르는_장부는_보냄도_missed도_아니다(cli_root, state):
    sent(cli_root / "output", THU, state=state)
    got = await today(cli_root, NOW)
    assert (got["sent"], got["missed"], got["ledger"]["state"]) == (False, False, state)


async def test_슬롯_전이면_missed가_아니다(cli_root):
    got = await today(cli_root, datetime(2026, 10, 30, 7, 59, tzinfo=KST))
    assert (got["sent"], got["missed"]) == (False, False)


async def test_주말엔_슬롯이_없다(cli_root):
    got = await today(cli_root, datetime(2026, 10, 31, 10, 0, tzinfo=KST))
    assert (got["slot"], got["missed"], got["day"]) == (None, False, FRI.isoformat())


async def test_오늘_발사했으면_장부가_없어도_missed가_아니다_결과가_말한다(cli_root):
    """실패한 발사는 최근 결과에 `failed`로 남는다(6단계에서 알림) — 건너뛴 것과 다르다."""
    fake = FakeTime(datetime(2026, 10, 30, 7, 0, tzinfo=KST))
    app = make_app(cli_root, clock=fake.clock, sleeper=fake.sleeper,
                   runner=ScriptedRunner(cli_root, fake.clock, exit_code=1))
    async with serve(app) as c:
        await until(lambda: len(fake.asked) == 1)
        fake.wake()
        await until(lambda: len(fake.asked) == 2)
        fake.now = datetime(2026, 10, 30, 9, 0, tzinfo=KST)
        [row] = (await c.get(f"{OPS}/schedule")).json()["scenarios"]
    assert row["last"]["status"] == "failed"
    assert (row["today"]["sent"], row["today"]["missed"]) == (False, False)


async def test_꺼진_시나리오는_missed가_아니다(cli_root):
    body = {**SCENARIO, "schedule": {**SCENARIO["schedule"], "enabled": False}}
    (cli_root / "config" / "scenarios" / "daily-alarm.json").write_text(json.dumps(body), encoding="utf-8")
    got = await today(cli_root, NOW)
    assert (got["slot"], got["missed"]) == (None, False)


async def test_일시정지_중이면_missed가_아니다(cli_root):
    app = make_app(cli_root, clock=lambda: NOW)
    async with serve(app) as c:
        [row] = (await c.post(f"{OPS}/schedule/pause")).json()["scenarios"]
    assert row["today"]["missed"] is False
