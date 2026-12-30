"""스케줄러가 5분마다 보는 것 — 15분 넘게 보내는 중인 장부, 슬롯 뒤 40분이 지나도 장부가 없는 날.

실패 알림(`test_notify.py`)은 예약 실행이 **끝나야** 간다. 앱이 죽었거나, 사람이 돌린 실행이 보내다 죽었거나, 슬롯을 통째로 건너뛴 날은
끝나는 실행이 없다 — 그런 날을 여기서 본다.
"""
import asyncio
import json
from datetime import date, datetime, timedelta

import pytest

from src.presentation.api.assembly import OPS
from src.report import ledger

from tests.presentation.api.conftest import (KST, SCENARIO, FakeTime, ScriptedRunner, make_app, real_parse, serve,
                                             until)
from tests.presentation.api.test_notify import NOTIFY, is_report, mail_jobs, with_notify

THU, FRI = date(2026, 10, 29), date(2026, 10, 30)
FRI_07 = datetime(2026, 10, 30, 7, 0, tzinfo=KST)          # 08:00 슬롯 전. 금요일에 도는 리포트의 기준일은 목요일이다


def at(hour, minute=0, day=30):
    return datetime(2026, 10, day, hour, minute, tzinfo=KST)


class Ticker:
    """5분 잠의 가짜 — `tick()`마다 한 번 깨고, 본 것이 끝나 **다시 잘 때까지** 기다린다."""

    def __init__(self):
        self.asked: list[float] = []
        self._go = asyncio.Semaphore(0)

    async def sleeper(self, seconds, stop):
        self.asked.append(seconds)
        go, stopped = asyncio.ensure_future(self._go.acquire()), asyncio.ensure_future(stop.wait())
        done, pending = await asyncio.wait({go, stopped}, return_when=asyncio.FIRST_COMPLETED)
        for task in pending:
            task.cancel()
        return go not in done

    async def tick(self, *, timeout=10.0):
        """`timeout`은 한 번 보고 알리는 데까지 — 알림을 진짜 하위 프로세스로 보내는 테스트는 길게 준다."""
        await until(lambda: self.asked)
        seen = len(self.asked)
        self._go.release()
        await until(lambda: len(self.asked) > seen, timeout=timeout)


class Watched:
    """앱 하나와 가짜 시간 — `see(at)`은 그 시각에 한 번 보게 하고 그때까지 나간 알림들을 돌려준다."""

    def __init__(self, cli_root, *, start=FRI_07, notify=True, **runner):
        if notify:
            with_notify(cli_root)
        self.output = cli_root / "output"
        self.time, self.ticker = FakeTime(start), Ticker()
        self.runner = ScriptedRunner(cli_root, self.time.clock, **runner)
        self.app = make_app(cli_root, clock=self.time.clock, sleeper=self.time.sleeper, runner=self.runner,
                            watch_sleeper=self.ticker.sleeper)

    async def see(self, moment):
        self.time.now = moment
        await self.ticker.tick()
        return self.mails()

    def mails(self):
        return [real_parse(job.argv) for job in reversed(mail_jobs(self.runner.recent()))]

    def claimed(self, day=THU, since=at(8, 1), state="claimed", **fields):
        record = ledger.SentRecord(**{"scenario": "daily-alarm", "day": day, "sent_at": since, "recipients": 2, "job_id": "dead",
                                      "subject": "[운영리포트] 일일 알람 리포트", "trigger": "schedule", "state": state, **fields})
        assert ledger.write(self.output, record) is None
        return record

    def state(self, day=THU):
        return ledger.read(self.output, "daily-alarm", day)[0].state


async def test_5분마다_본다(cli_root):
    watched = Watched(cli_root)
    async with serve(watched.app):
        await watched.see(at(7, 5))
        assert set(watched.ticker.asked) == {300.0}


# ── 15분 넘게 보내는 중 ────────────────────────────────────────────────

async def test_15분_넘은_claimed를_알리고_unknown으로_바꾼다(cli_root):
    watched = Watched(cli_root)
    watched.claimed(since=at(8, 1))
    async with serve(watched.app):
        assert await watched.see(at(8, 16)) == []                  # 딱 15분은 아직이다
        [mail] = await watched.see(at(8, 17))
        assert mail.to == NOTIFY
        assert "2026-10-30(금)" in mail.subject and "나갔는지 모름" in mail.subject
        for piece in ("기준일: 2026-10-29(목)", "2026-10-30 08:01", "dead", "받은 편지함 먼저 확인",
                      "date=2026-10-29, force=true"):
            assert piece in mail.body, piece
        assert watched.state() == "unknown"
        assert len(await watched.see(at(8, 22))) == 1              # 알린 것은 다시 안 알린다
        assert len(await watched.see(at(8, 20, day=31))) == 1


async def test_claimed_알림이_실패하면_그날은_끝이고_다음_날_다시_알린다(cli_root):
    watched = Watched(cli_root, exit_code=1, stderr="게이트웨이 500\n")
    watched.claimed()
    async with serve(watched.app) as c:
        assert len(await watched.see(at(8, 20))) == 1
        assert watched.state() == "claimed"
        [row] = (await c.get(f"{OPS}/schedule")).json()["scenarios"]
        assert (row["watch"]["status"], row["watch"]["kind"]) == ("failed", "stuck") and "게이트웨이 500" in row["watch"]["why"]
        assert len(await watched.see(at(8, 25))) == 1
        assert len(await watched.see(at(8, 25, day=31))) == 2


@pytest.mark.parametrize("state", ["sent", "unknown"])
async def test_끝난_장부는_알리지_않는다(cli_root, state):
    watched = Watched(cli_root)
    watched.claimed(state=state)
    async with serve(watched.app):
        assert await watched.see(at(12)) == []


async def test_시간대가_없는_장부의_시각도_읽는다(cli_root):
    watched = Watched(cli_root)
    watched.claimed(since=datetime(2026, 10, 30, 8, 1))
    async with serve(watched.app):
        assert len(await watched.see(at(8, 20))) == 1


async def test_config에서_빠진_시나리오의_claimed도_알린다(cli_root):
    watched = Watched(cli_root)
    watched.claimed(scenario="old-one")
    async with serve(watched.app):
        [mail] = await watched.see(at(8, 20))
    assert "old-one" in mail.subject + mail.body


# ── 슬롯 뒤 40분이 지나도 장부가 없는 날 ────────────────────────────────

async def test_슬롯_뒤_40분이_지나도_장부가_없으면_한_번_알린다(cli_root):
    """시각을 안 깨우니 08:00 발사가 없다 — 루프가 멈췄거나 앱이 그때 없었던 날의 모양이다."""
    watched = Watched(cli_root)
    async with serve(watched.app):
        assert await watched.see(at(8, 39)) == []
        [mail] = await watched.see(at(8, 40))
        assert mail.to == NOTIFY and "장부 없음" in mail.subject
        for piece in ("기준일: 2026-10-29(목)", "08:00", f"{OPS}/report/run (dry_run=false)"):
            assert piece in mail.body, piece
        assert "재시작" not in mail.body                             # 앱은 슬롯 전부터 떠 있었다
        assert len(await watched.see(at(8, 45))) == 1
        assert len(await watched.see(at(23, 55))) == 1
        assert len(await watched.see(at(0, 5, day=31))) == 1


async def test_앱이_슬롯_뒤에_떴으면_장부가_사라졌을_수_있다고_말한다(cli_root):
    """output이 재시작에 안 남는 배포에서는 이미 보낸 날도 장부가 없다 — 그 말이 없으면 읽은 사람이 두 통을 보낸다."""
    watched = Watched(cli_root, start=at(9))
    async with serve(watched.app):
        [mail] = await watched.see(at(9, 5))
    assert "재시작" in mail.body and "받은 편지함 먼저 확인" in mail.body


@pytest.mark.parametrize("state", ["sent", "unknown", "claimed"])
async def test_장부가_있으면_없는_날이_아니다(cli_root, state):
    watched = Watched(cli_root)
    watched.claimed(state=state, since=at(8, 35))
    async with serve(watched.app):
        assert await watched.see(at(8, 45)) == []


async def test_슬롯이_없는_날과_꺼진_시나리오는_안_본다(cli_root):
    watched = Watched(cli_root)
    async with serve(watched.app):
        assert await watched.see(at(12, day=31)) == []              # 토요일
    path = cli_root / "config" / "scenarios" / "daily-alarm.json"
    path.write_text(json.dumps({**SCENARIO, "schedule": {**SCENARIO["schedule"], "enabled": False}}), encoding="utf-8")
    off = Watched(cli_root, notify=False)
    async with serve(off.app):
        assert await off.see(at(12)) == []


async def test_자정_직전_슬롯은_날이_바뀐_뒤에_그날_것으로_본다(cli_root):
    watched = Watched(cli_root)
    path = cli_root / "config" / "scenarios" / "daily-alarm.json"
    path.write_text(json.dumps({**SCENARIO, "schedule": {**SCENARIO["schedule"], "cron": "50 23 * * 1-5"}}), encoding="utf-8")
    async with serve(watched.app):
        assert await watched.see(at(23, 55)) == []
        [mail] = await watched.see(at(0, 32, day=31))
    assert "기준일: 2026-10-29(목)" in mail.body


async def test_늦은_슬롯을_알린_뒤_날이_바뀌어도_다시_안_알린다(cli_root):
    """23:10 슬롯은 23:50에 알리고, 자정이 지나도 40분 전은 아직 어제다 — 같은 날을 두 번 알리면 안 된다."""
    watched = Watched(cli_root)
    path = cli_root / "config" / "scenarios" / "daily-alarm.json"
    path.write_text(json.dumps({**SCENARIO, "schedule": {**SCENARIO["schedule"], "cron": "10 23 * * 1-5"}}), encoding="utf-8")
    async with serve(watched.app):
        assert len(await watched.see(at(23, 50))) == 1
        assert len(await watched.see(at(0, 5, day=31))) == 1


async def test_작업이_돌고_있으면_이번에는_넘긴다(cli_root):
    """그 작업이 지금 그 장부를 쓰는 중일 수 있다 — 끝난 다음 번에 본다."""
    watched = Watched(cli_root)
    async with serve(watched.app):
        watched.runner.hold("manual")
        watched.runner.submit(["report", "run"], timeout_s=10.0, job_id="manual")
        assert await watched.see(at(8, 45)) == []
        watched.runner.release("manual")
        await until(lambda: watched.runner.running() is None)
        assert len(await watched.see(at(8, 50))) == 1


async def test_발사하는_중이면_실패_알림에_맡긴다(cli_root):
    """리포트가 끝나고 실패 알림을 넣기 직전의 틈 — 도는 작업은 없지만 곧 그쪽이 알린다. 여기서도 알리면 두 통이다."""
    watched = Watched(cli_root)
    async with serve(watched.app):
        firing = watched.app.state.ctx.scheduler._firing
        firing.add("daily-alarm")
        assert await watched.see(at(8, 45)) == []
        firing.discard("daily-alarm")
        assert len(await watched.see(at(8, 50))) == 1


async def test_일시정지_중이어도_알리고_그렇다고_말한다(cli_root):
    """멈춘 줄 모르는 상태가 제일 위험하다(`scheduler.py`)."""
    watched = Watched(cli_root)
    async with serve(watched.app) as c:
        await c.post(f"{OPS}/schedule/pause")
        [mail] = await watched.see(at(8, 45))
    assert "일시정지" in mail.body


# ── 실패 알림과 겹치지 않는다 ────────────────────────────────────────────

async def fire_at_8(watched):
    await until(lambda: len(watched.time.asked) == 1)
    watched.time.wake()
    await until(lambda: len(watched.time.asked) == 2)


async def test_실패_알림이_간_날은_다시_안_알린다(cli_root):
    watched = Watched(cli_root, exit_code=lambda argv: 1 if is_report(argv) else 0)
    async with serve(watched.app):
        await fire_at_8(watched)
        assert len(watched.mails()) == 1
        assert len(await watched.see(at(8, 45))) == 1               # 장부가 없지만 이미 알렸다
        watched.claimed(since=at(8, 1))
        assert len(await watched.see(at(8, 50))) == 1


async def test_실패_알림이_못_나간_날은_알린다(cli_root):
    """그날은 리포트도 알림도 안 갔다 — 게이트웨이가 돌아왔으면 이것이 유일한 알림이다."""
    down = {"now": True}
    watched = Watched(cli_root, exit_code=lambda argv: 1 if is_report(argv) or down["now"] else 0)
    async with serve(watched.app):
        await fire_at_8(watched)
        down["now"] = False
        assert len(await watched.see(at(8, 45))) == 2


# ── 못 알린 이유·살아남기 ────────────────────────────────────────────────

async def test_notify_to가_비면_이유를_남기고_채우면_다음_번에_알린다(cli_root):
    watched = Watched(cli_root, notify=False)
    async with serve(watched.app) as c:
        assert await watched.see(at(8, 45)) == []
        [row] = (await c.get(f"{OPS}/schedule")).json()["scenarios"]
        assert row["watch"]["status"] == "skipped" and "notify_to" in row["watch"]["why"]
        with_notify(cli_root)
        assert len(await watched.see(at(8, 50))) == 1


async def test_보다가_던져도_다음_번에_또_본다(cli_root, monkeypatch):
    from src.presentation.api import watch
    real, broken = watch.find, {"now": True}

    def sometimes(*args, **kwargs):
        if broken["now"]:
            raise RuntimeError("디스크")
        return real(*args, **kwargs)
    monkeypatch.setattr(watch, "find", sometimes)
    watched = Watched(cli_root)
    async with serve(watched.app) as c:
        assert await watched.see(at(8, 45)) == []
        assert "디스크" in (await c.get(f"{OPS}/schedule")).json()["watch_error"]
        broken["now"] = False
        assert len(await watched.see(at(8, 50))) == 1
        assert (await c.get(f"{OPS}/schedule")).json()["watch_error"] is None
