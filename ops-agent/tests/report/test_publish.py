"""발행 — **파일이 먼저, 메일이 나중.** 그 순서와 "실패도 값"을 지킨다.

여기 있는 테스트들이 막으려는 사고는 하나다: **리포트가 안 나갔는데 아무도
모르는 것.** 메일 게이트웨이가 죽었을 때 파일이라도 남는가, 실패가 종료 코드로
드러나는가, dry-run이 정말 안 보내는가.
"""
from datetime import date, datetime

import pytest

from src.config.schema_mail import MailConfig
from src.domain.mail import MAYBE_SENT, MailPort, MailResult
from src.infrastructure.mail_fakes import RecordingMailSender
from src.report import ledger
from src.config.schema_report import WindowSpec
from src.report.publish import (output_path, preview_path, publish, subject_for, subject_for_day,
                                why_not_send)

from tests.support import YESTERDAY, scenario

HTML = "<!DOCTYPE html><html><body>리포트</body></html>"

ENABLED = MailConfig(enabled=True, recipients=["ops@example.com"],
                     api_base="https://agent.example.net/api", agent_id="a1",
                     client_key="hunter1-secret", pass_key="hunter2-secret", user_email="sender@example.com")


FIXED = lambda: datetime(2026, 9, 7, 8, 0)          # noqa: E731


async def _publish(tmp_path, window, *, mail=None, dry_run=False, html=HTML, **claim):
    return await publish(html, scenario=scenario(), scenario_name="daily-alarm",
                         window=window, output_dir=tmp_path / "output", mail=mail,
                         clock=FIXED, dry_run=dry_run, **claim)


def _ledger(tmp_path):
    record, problem = ledger.read(tmp_path / "output", "daily-alarm", YESTERDAY)
    assert problem is None, problem
    return record


class WatchingMail(RecordingMailSender):
    """`send`가 불린 **그 순간** 파일과 장부가 어땠는지를 기록한다."""

    def __init__(self, cfg, *, clock, path):
        super().__init__(cfg, clock=clock)
        self._path = path
        self.file_existed_at_send: bool | None = None
        self.ledger_at_send = None

    async def send(self, subject, body):
        self.file_existed_at_send = self._path.exists()
        self.ledger_at_send, _ = ledger.read(self._path.parent, "daily-alarm", YESTERDAY)
        return await super().send(subject, body)


class BrokenMail(MailPort):
    """계약을 어기고 **던지는** 어댑터. 최외곽 방어선이 실제로 있는지 본다."""

    @property
    def recipients(self):
        return ["ops@example.com"]

    def describe(self):
        return "(깨진 대역)"

    def full_subject(self, key):
        return key

    def preview(self, subject, body):
        return {"recipients": []}

    async def send(self, subject, body):
        raise RuntimeError("게이트웨이가 죽었다")


class FailingMail(RecordingMailSender):
    maybe_sent = False

    async def send(self, subject, body):
        return MailResult(status="error", sent_at=self._clock(),
                          recipients=list(self._cfg.recipients), subject=subject,
                          error="HTTP 503", maybe_sent=self.maybe_sent)


# ── 순서: 파일이 먼저 ─────────────────────────────────────────────────

async def test_파일은_메일보다_먼저_쓰인다(tmp_path, window, clock):
    """순서가 뒤집히면 발송 실패가 곧 "아무것도 없음"이 된다.

    "파일이 존재한다"만 보면 순서를 못 본다 — 메일이 성공하면 둘 다 있다.
    그래서 **send가 불린 순간**을 본다.
    """
    path = output_path(tmp_path / "output", "daily-alarm", window)
    mail = WatchingMail(ENABLED, clock=clock, path=path)

    await _publish(tmp_path, window, mail=mail)

    assert mail.file_existed_at_send is True, "메일이 파일보다 먼저 나갔다"


async def test_메일이_실패해도_파일은_남는다(tmp_path, window, clock):
    published = await _publish(tmp_path, window,
                              mail=FailingMail(ENABLED, clock=clock))

    assert published.path is not None and published.path.exists()
    assert published.path.read_text(encoding="utf-8") == HTML
    assert published.failed, "메일 실패가 결과에 안 드러난다"
    assert "503" in "\n".join(published.describe())


async def test_어댑터가_던져도_값으로_돌아온다(tmp_path, window):
    """무raise 규율의 최외곽. 스케줄러가 예외를 받으면 그 잡을 조용히 뺄 수 있다."""
    published = await _publish(tmp_path, window, mail=BrokenMail())

    assert published.mail is not None and published.mail.status == "error"
    assert "RuntimeError" in published.mail.error
    assert published.path is not None and published.path.exists()


# ── 메일이 없거나 꺼져 있어도 파일은 나온다 ───────────────────────────

async def test_메일이_꺼져_있으면_건너뛰고_파일은_나온다(tmp_path, window, clock):
    off = RecordingMailSender(MailConfig(enabled=False), clock=clock)

    published = await _publish(tmp_path, window, mail=off)

    assert published.path is not None and published.path.exists()
    assert published.mail is not None and published.mail.status == "skipped"
    assert not published.failed, "안 보내도록 설정한 것은 실패가 아니다"
    assert off.sent == []


async def test_메일_포트가_없어도_파일은_나온다(tmp_path, window):
    """`--no-mail`. 사람이 손으로 확인하려고 돌리는 경우다."""
    published = await _publish(tmp_path, window, mail=None)

    assert published.path is not None and published.path.exists()
    assert published.mail is None and published.preview is None
    assert not published.failed


# ── dry-run ───────────────────────────────────────────────────────────

async def test_dry_run은_보내지_않고_나갈_요청을_보여준다(tmp_path, window, clock):
    mail = RecordingMailSender(ENABLED, clock=clock)

    published = await _publish(tmp_path, window, mail=mail, dry_run=True)

    assert mail.sent == [], "dry-run인데 보냈다"
    assert published.mail is None
    assert published.preview is not None
    assert published.preview["recipients"] == ["ops@example.com"]
    # 파일은 쓴다 — dry-run의 목적은 **나갈 본문을 눈으로 보는 것**이다.
    assert published.path is not None and published.path.exists()
    assert not published.failed


async def test_dry_run_미리보기에_키가_없다(tmp_path, window, clock):
    published = await _publish(tmp_path, window,
                              mail=RecordingMailSender(ENABLED, clock=clock),
                              dry_run=True)

    assert published.preview["headers"]["x-openapi-token"] == "***"
    assert "-secret" not in str(published.preview)


# ── 장부가 있는 날 — 보낸 HTML을 덮지 않는다 ─────────────────────────────

def _already_sent(tmp_path):
    """그날 이미 나갔다 — 장부와 **실제로 나간** HTML."""
    out = tmp_path / "output"
    assert ledger.write(out, ledger.SentRecord(
        scenario="daily-alarm", day=YESTERDAY, sent_at=datetime(2026, 9, 7, 8, 1), subject="s",
        recipients=1, trigger="schedule", job_id="j1")) is None
    sent = out / f"daily-alarm-{YESTERDAY.isoformat()}.html"
    sent.write_text("실제로 나간 것", encoding="utf-8")
    return sent


@pytest.mark.parametrize("how", ["dry_run", "no_mail"])
async def test_장부가_있는_날의_안_보내는_실행은_보낸_HTML을_덮지_않고_따로_쓴다(tmp_path, window, clock, how):
    """덮으면 `/report/resend`가 실제로 나간 것과 **다른** HTML을 보낸다(4단계 사내 검증의 보완 제안)."""
    sent = _already_sent(tmp_path)
    mail = None if how == "no_mail" else RecordingMailSender(ENABLED, clock=clock)

    published = await _publish(tmp_path, window, mail=mail, dry_run=how == "dry_run")

    assert sent.read_text(encoding="utf-8") == "실제로 나간 것"
    assert published.path == preview_path(tmp_path / "output", "daily-alarm", YESTERDAY)
    assert published.path.name == "daily-alarm-2026-09-04.preview.html"
    assert published.path.read_text(encoding="utf-8") == HTML        # 볼 것은 그래도 남는다 — dry-run의 목적
    assert any(sent.name in line and "덮지 않" in line for line in published.describe())
    assert not published.failed


async def test_장부가_있어도_보내는_실행은_그_이름에_쓴다(tmp_path, window, clock):
    """`--force` — 새로 만들어 보내는 것이 그날의 HTML이 된다. 보낸 것과 파일이 같아야 resend가 맞다."""
    sent = _already_sent(tmp_path)

    published = await _publish(tmp_path, window, mail=RecordingMailSender(ENABLED, clock=clock), force=True)

    assert published.path == sent and sent.read_text(encoding="utf-8") == HTML
    assert not preview_path(tmp_path / "output", "daily-alarm", YESTERDAY).exists()


async def test_장부가_없으면_안_보내는_실행도_그_이름에_쓴다(tmp_path, window):
    published = await _publish(tmp_path, window, mail=None)

    assert published.path == output_path(tmp_path / "output", "daily-alarm", window)


# ── 파일을 못 써도 발송은 계속한다 ────────────────────────────────────

async def test_파일을_못_쓰면_값으로_돌아오고_메일은_그래도_간다(tmp_path, window, clock):
    """파일은 보관이고 메일이 목적이다 — 디스크가 가득 찼다고 발송을 멈추면
    사람이 오늘 리포트를 아예 못 본다. 대신 `failed`로 시끄럽게 말한다."""
    # HTML 자리만 막는다 — output을 통째로 막으면 장부도 못 잡아 안 보내는 것이 맞다.
    output_path(tmp_path / "output", "daily-alarm", window).mkdir(parents=True)
    mail = RecordingMailSender(ENABLED, clock=clock)

    published = await _publish(tmp_path, window, mail=mail)

    assert published.path is None and published.write_error
    assert published.failed
    assert len(mail.sent) == 1, "파일 실패가 발송까지 막았다"
    assert "파일을 쓰지 못했다" in "\n".join(published.describe())


# ── 보내기 직전에 장부를 잡는다 ───────────────────────────────────────

async def test_보내는_순간_장부는_이미_claimed다(tmp_path, window, clock):
    """보낸 뒤에 쓰면 보내다 죽었을 때 아무 기록이 없다 — 다시 돌리면 또 나간다."""
    mail = WatchingMail(ENABLED, clock=clock, path=output_path(tmp_path / "output", "daily-alarm", window))

    await _publish(tmp_path, window, mail=mail, trigger="schedule", job_id="j7")

    at_send = mail.ledger_at_send
    assert (at_send.state, at_send.trigger, at_send.job_id, at_send.recipients) == ("claimed", "schedule", "j7", 1)
    assert at_send.subject == mail.sent[0]["subject"]
    assert _ledger(tmp_path).state == "sent"


async def test_둘이_같이_발행해도_하나만_보내고_진_쪽은_HTML도_안_쓴다(tmp_path, window, clock):
    """진 쪽이 HTML을 쓰면 이긴 쪽이 **보낸** 것이 다른 숫자로 덮이고, resend가 그것을 보낸다."""
    import asyncio
    sending, go = asyncio.Event(), asyncio.Event()

    class SlowMail(RecordingMailSender):
        async def send(self, subject, body):
            sending.set()
            await go.wait()
            return await super().send(subject, body)

    mail = SlowMail(ENABLED, clock=clock)
    first = asyncio.create_task(_publish(tmp_path, window, mail=mail, html="<p>먼저</p>"))
    await sending.wait()
    second = await _publish(tmp_path, window, mail=mail, html="<p>나중</p>")
    go.set()
    first = await first

    assert len(mail.sent) == 1 and "먼저" in __import__("json").loads(mail.sent[0]["text"])["body"]
    assert second.already and second.mail is None and second.path is None and not second.failed
    assert not first.already and first.path.read_text(encoding="utf-8") == "<p>먼저</p>"
    assert _ledger(tmp_path).state == "sent"


async def test_장부를_못_쓰면_안_보내고_파일은_남긴다(tmp_path, window, clock):
    (tmp_path / "output").mkdir()
    (tmp_path / "output" / "sent").write_text("폴더 자리에 파일", encoding="utf-8")
    mail = RecordingMailSender(ENABLED, clock=clock)

    published = await _publish(tmp_path, window, mail=mail)

    assert mail.sent == [] and published.mail is None
    assert published.failed and not published.already
    assert "장부를 못 써서" in "\n".join(published.describe())
    assert published.path.read_text(encoding="utf-8") == HTML


# ── 결과대로 장부를 적는다 ────────────────────────────────────────────

async def test_나갔는지_모르면_unknown이고_다음_발행은_안_보낸다(tmp_path, window, clock):
    mail = FailingMail(ENABLED, clock=clock)
    mail.maybe_sent = True
    assert (await _publish(tmp_path, window, mail=mail)).failed
    assert _ledger(tmp_path).state == "unknown"

    again = RecordingMailSender(ENABLED, clock=clock)
    assert (await _publish(tmp_path, window, mail=again)).already and again.sent == []


async def test_확실히_안_나갔으면_장부가_없고_다음_발행이_보낸다(tmp_path, window, clock):
    await _publish(tmp_path, window, mail=FailingMail(ENABLED, clock=clock))
    assert _ledger(tmp_path) is None

    again = RecordingMailSender(ENABLED, clock=clock)
    assert not (await _publish(tmp_path, window, mail=again)).failed and len(again.sent) == 1


async def test_force가_확실히_실패하면_원래_장부가_남는다(tmp_path, window, clock):
    _already_sent(tmp_path)
    await _publish(tmp_path, window, mail=FailingMail(ENABLED, clock=clock), force=True, job_id="j2")
    assert (_ledger(tmp_path).state, _ledger(tmp_path).job_id) == ("sent", "j1")


async def test_발송_중_예외는_나갔는지_모르는_것이다(tmp_path, window):
    """어디서 던졌는지 모른다 — 안 나갔다고 단정하면 다음 실행이 두 통째를 보낸다."""
    published = await _publish(tmp_path, window, mail=BrokenMail())
    assert published.mail.maybe_sent is True and MAYBE_SENT in published.mail.error
    assert _ledger(tmp_path).state == "unknown"


async def test_메일이_꺼져_있으면_장부를_안_잡는다(tmp_path, window, clock):
    await _publish(tmp_path, window, mail=RecordingMailSender(MailConfig(enabled=False), clock=clock))
    assert not (tmp_path / "output" / "sent").exists()


async def test_보냈는데_결과를_못_적으면_실패로_말하고_claimed로_남는다(tmp_path, window, clock, monkeypatch):
    from pathlib import Path

    def refuse(self, target): raise PermissionError("잠김")
    monkeypatch.setattr(Path, "replace", refuse)
    mail = RecordingMailSender(ENABLED, clock=clock)

    published = await _publish(tmp_path, window, mail=mail)

    assert len(mail.sent) == 1 and published.failed
    assert "메일은 나갔는데" in published.ledger_error and "잠김" in published.ledger_error
    assert _ledger(tmp_path).state == "claimed"


# ── 보낼 만큼 읽었는가 ────────────────────────────────────────────────

def _facts(window, *statuses):
    from src.report.facts import Facts, SiteOutcome
    spec = scenario()
    return Facts(window=window, source=spec.source, thresholds=spec.thresholds, rows=(),
                 sites=tuple(SiteOutcome(gbm="mx", fct=f"f{n}", status=status) for n, status in enumerate(statuses)))


@pytest.mark.parametrize("statuses,sends", [
    (["ok"], True), (["ok", "ok", "error"], True), (["ok"] * 27 + ["error"], True),
    (["ok", "skipped", "skipped", "skipped"], True),        # 설정으로 뺀 법인은 안 센다
    (["error"], False), (["error"] * 3, False),
    (["ok", "error"], False),                               # 딱 절반도 막는다
    (["ok", "error", "skipped", "skipped"], False),         # 뺀 법인이 못 읽은 비율을 묽게 하지 않는다
    (["skipped", "skipped"], False), ([], False)])
def test_읽은_법인이_없거나_절반_이상_못_읽었으면_안_보낸다(window, statuses, sends):
    why = why_not_send(_facts(window, *statuses))
    assert (why is None) == sends, why


def test_안_보내는_이유에_수가_있다(window):
    assert "3곳 중 2곳" in why_not_send(_facts(window, "ok", "error", "error", "skipped"))


# ── 제목과 파일 이름의 기준일 ─────────────────────────────────────────

def test_제목의_날짜는_기준일이_아니라_그_다음_평일인_발송일이다(window):
    """받는 사람은 메일이 온 날로 찾는다(메일 ②) — 기준일 09-04(금)의 리포트는 09-07(월) 제목으로 간다."""
    subject = subject_for(scenario(), window)

    assert subject == "일일 알람 리포트 2026-09-07(월)", subject
    assert YESTERDAY.isoformat() not in subject, "기준일이 제목에 들어갔다"


@pytest.mark.parametrize("base, sent", [(date(2026, 12, 1), "2026-12-02(수)"), (date(2026, 12, 4), "2026-12-07(월)")])
def test_발송일은_기준일_다음_평일이다_화는_수_금은_월(base, sent):
    assert subject_for_day(scenario(), base) == f"일일 알람 리포트 {sent}"


def test_발송일은_시나리오가_빼는_요일을_건너뛰고_돌린_날로_세지_않는다():
    from src.report.window import build_window

    mondays_off = scenario().model_copy(update={"window": WindowSpec(exclude_weekdays=["sat", "sun", "mon"])})
    assert subject_for_day(mondays_off, date(2026, 12, 4)) == "일일 알람 리포트 2026-12-08(화)"
    # 토요일에 늦게 돌아도, 월요일에 돌아도 기준일이 같으면 제목이 같다 — 재발송·지연 실행이 같은 제목을 붙인다
    late, monday = (build_window(scenario().window, today=day) for day in (date(2026, 12, 5), date(2026, 12, 7)))
    assert late.yesterday == monday.yesterday == date(2026, 12, 4)
    assert subject_for(scenario(), late) == subject_for(scenario(), monday) == "일일 알람 리포트 2026-12-07(월)"


async def test_발행은_제목에_발송일_파일_이름에_기준일(tmp_path, window):
    mail = RecordingMailSender(ENABLED, clock=FIXED)
    published = await _publish(tmp_path, window, mail=mail)
    assert published.path.name == f"daily-alarm-{YESTERDAY.isoformat()}.html"
    assert mail.sent[0]["subject"] == published.subject == "[운영리포트] 일일 알람 리포트 2026-09-07(월)"


def test_제목에_시나리오_제목이_들어간다(window):
    assert "일일 알람 리포트" in subject_for(scenario(), window)


def test_파일_이름에_기준일이_들어간다(tmp_path, window):
    path = output_path(tmp_path, "daily-alarm", window)

    assert path.name == "daily-alarm-2026-09-04.html"


def test_같은_날_두_번_돌리면_같은_파일을_가리킨다(tmp_path, window):
    """덮어쓰기는 의도다 — 재실행이 파일을 늘리면 어느 것이 최신인지 모른다."""
    assert output_path(tmp_path, "d", window) == output_path(tmp_path, "d", window)


async def test_발송_제목에_config_접두사가_붙는다(tmp_path, window, clock):
    mail = RecordingMailSender(ENABLED, clock=clock)

    published = await _publish(tmp_path, window, mail=mail)

    assert published.subject.startswith("[운영리포트] ")
    assert mail.sent[0]["subject"] == published.subject


# ── 구조: 발행 조립이 한 곳뿐인가 ─────────────────────────────────────

# 메일을 **직접 보내도 되는 곳**. 산문 규율은 읽지 않으면 무력하므로 테스트가 지킨다.
MAY_SEND_MAIL = {
    "src/report/publish.py",     # 발행 조립의 유일한 지점
    "src/__main__.py",           # `mail send` — 사람이 연결 확인용으로 직접 부르는 명령
}


def test_메일_발송_호출은_정해진_곳에만_있다():
    """새 발행 경로가 "파일 쓰고 메일 보내기"를 따로 베끼는 것을 막는다.

    원본 템플릿에서 `case resume`이 그 조립을 베끼면서 메일 한 줄을 빠뜨렸고,
    한동안 아무도 몰랐다. 조립이 한 곳이면 빠뜨릴 자리가 없다.
    """
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent.parent
    offenders = []
    for path in sorted((root / "src").rglob("*.py")):
        relative = path.relative_to(root).as_posix()
        if relative in MAY_SEND_MAIL:
            continue
        for number, line in enumerate(
                path.read_text(encoding="utf-8").splitlines(), start=1):
            if ".send(" in line:
                offenders.append(f"{relative}:{number}")

    assert not offenders, (
        f"메일을 직접 보내는 곳이 늘었다 — {offenders}. "
        "발행은 src.report.publish.publish()를 거쳐야 한다 — 파일을 먼저 쓰는 순서와 "
        "제목의 기준일이 그 안에 있고, 베끼면 언젠가 하나가 빠진다")
