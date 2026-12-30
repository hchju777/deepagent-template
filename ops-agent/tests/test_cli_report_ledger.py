"""`report run`과 발송 장부·종료 코드 — 스케줄·Swagger·CLI가 같은 규칙을 지키는 자리는 여기 하나다.

메일만 가짜다(`build_mail`을 바꾼다). 집계·HTML·파일은 진짜 경로를 탄다 — 대상 데이터는 시드로.
"""
import json
from datetime import datetime

import pytest

from src.__main__ import main
from src.report import exit_codes, ledger

TODAY = "2026-09-07"            # 월요일 → 기준일은 금요일
DAY = "2026-09-04"


@pytest.fixture
def config(tmp_path):
    root = tmp_path / "config"
    (root / "gbm").mkdir(parents=True)
    for fct in ("gumi", "sevt"):
        (root / "fct" / fct).mkdir(parents=True)
    (root / "app.json").write_text(json.dumps({
        "timezone": "Asia/Seoul", "llm": {"adapter": "echo", "model": "dev"},
        "mail": {"enabled": True, "recipients": ["ops@example.com", "lead@example.com"],
                 "api_base": "https://agent.example.net/api", "agent_id": "a1",
                 "client_key": "c", "pass_key": "p", "user_email": "sender@example.com"}}),
        encoding="utf-8")
    (root / "registry.json").write_text(json.dumps({"sites": [
        {"gbm": "mx", "fct": "gumi"}, {"gbm": "mx", "fct": "sevt"}]}), encoding="utf-8")
    (root / "fct" / "gumi" / "mx.json").write_text(json.dumps({"infra": {
        "redis": {"url": "redis://h:6379"}, "mongodb": {"url": "mongodb://h:27017", "database": "twin"}}}),
        encoding="utf-8")
    # sevt에는 mongodb가 없다 — 범위에 넣으면 그 법인을 못 읽는다(경고 시험용).
    (root / "fct" / "sevt" / "mx.json").write_text(json.dumps({"infra": {"redis": {"url": "redis://h:6379"}}}),
                                                   encoding="utf-8")
    (root / "scenarios").mkdir()
    scenario(root, sites=["mx/gumi"])
    seeds = tmp_path / "seeds.json"
    seeds.write_text(json.dumps({"mx/gumi": {"mongo": {"alarm": [
        {"occ_date": f"2026-09-0{d} 09:00:00", "gbm": "mx", "plant": "gumi", "part_code": "PN100",
         "line_code": "P222", "line_name": "조립2라인", "scen_id": "S01", "scen_name": "재고 불일치", "status": 0}
        for d in (1, 2, 3, 4)]}}}), encoding="utf-8")
    return root, str(seeds), tmp_path / "out"


def scenario(root, *, sites):
    (root / "scenarios" / "daily-alarm.json").write_text(json.dumps({
        "kind": "alarm_daily", "title": "일일 알람 리포트",
        "source": {"collection": "alarm", "date_field": "occ_date"},
        "scope": {"gbms": ["mx"], "sites": sites}}), encoding="utf-8")


class Mail:
    """가짜 발송 — 보낸 횟수를 센다. `status`로 실패를 흉내 낸다. `during`은 보내는 도중에 부른다."""

    def __init__(self, status="sent", maybe_sent=False, during=None):
        self.status, self.maybe_sent, self.during, self.sent = status, maybe_sent, during, []

    def install(self, monkeypatch):
        from src.domain.mail import MailResult
        from src.infrastructure import mail_factory
        outer = self

        class Sender:
            def __init__(self, cfg):
                self.cfg = cfg

            @property
            def recipients(self):
                return list(self.cfg.recipients) if self.cfg.enabled else []

            def full_subject(self, key):
                return f"{self.cfg.subject_prefix} {key}"

            def preview(self, subject, body):
                return {"recipients": list(self.cfg.recipients)}

            async def send(self, subject, body):
                outer.sent.append(subject)
                if outer.during:
                    outer.during()
                if outer.status == "error":
                    return MailResult(status="error", sent_at=datetime(2026, 9, 7, 8, 1), recipients=[],
                                      subject=subject, error="게이트웨이 500", maybe_sent=outer.maybe_sent)
                if not self.cfg.enabled:
                    return MailResult(status="skipped", sent_at=datetime(2026, 9, 7, 8, 1), recipients=[],
                                      subject=subject, reason="mail.enabled=false")
                return MailResult(status="sent", sent_at=datetime(2026, 9, 7, 8, 1),
                                  recipients=list(self.cfg.recipients), subject=subject)

        monkeypatch.setattr(mail_factory, "build_mail", lambda cfg, *, clock, warn=None: Sender(cfg))
        return self


def run(config, *extra):
    root, seeds, out = config
    return main(["--config-root", str(root), "--env-file", "/dev/null", "report", "run", "--today", TODAY,
                 "--stub-seeds", seeds, "--out-dir", str(out), *extra])


def read_ledger(out):
    from datetime import date
    record, problem = ledger.read(out, "daily-alarm", date.fromisoformat(DAY))
    assert problem is None
    return record


def test_보내면_기준일_장부를_쓴다(config, monkeypatch):
    mail = Mail().install(monkeypatch)
    assert run(config) == exit_codes.OK
    record = read_ledger(config[2])
    assert (record.scenario, record.day.isoformat(), record.recipients) == ("daily-alarm", DAY, 2)
    assert record.subject == mail.sent[0] == "[운영리포트] 일일 알람 리포트 2026-09-07(월)"
    assert (record.trigger, record.job_id) == ("manual", None)          # 사람이 CLI를 직접 쳤다


def test_계기와_작업_id를_장부에_적는다(config, monkeypatch):
    Mail().install(monkeypatch)
    assert run(config, "--trigger", "schedule", "--job-id", "job42") == exit_codes.OK
    record = read_ledger(config[2])
    assert (record.trigger, record.job_id) == ("schedule", "job42")


def test_장부가_있으면_집계_전에_멈추고_이미_보냄으로_끝난다(config, monkeypatch, capsys):
    mail = Mail().install(monkeypatch)
    assert run(config) == exit_codes.OK
    html = config[2] / f"daily-alarm-{DAY}.html"
    before = html.read_text(encoding="utf-8")

    def no_collect(*args, **kwargs):
        raise AssertionError("이미 보냈는데 집계를 다시 돌렸다")
    monkeypatch.setattr("src.report.collect.collect", no_collect)
    capsys.readouterr()
    assert run(config) == exit_codes.ALREADY_SENT
    out = capsys.readouterr().out
    assert "이미 보냈다" in out and "--force" in out
    assert len(mail.sent) == 1
    assert html.read_text(encoding="utf-8") == before                    # 보낸 HTML을 덮어쓰지 않았다


def test_force면_다시_보내고_장부를_덮는다(config, monkeypatch):
    mail = Mail().install(monkeypatch)
    run(config, "--job-id", "first")
    assert run(config, "--force", "--job-id", "second") == exit_codes.OK
    assert len(mail.sent) == 2
    assert read_ledger(config[2]).job_id == "second"


@pytest.mark.parametrize("flag", ["--dry-run", "--no-mail"])
def test_보내지_않는_실행은_장부를_안_본다(config, monkeypatch, flag):
    mail = Mail().install(monkeypatch)
    run(config, "--job-id", "first")
    assert run(config, flag) == exit_codes.OK
    assert len(mail.sent) == 1
    assert read_ledger(config[2]).job_id == "first"


@pytest.mark.parametrize("flag", ["--dry-run", "--no-mail"])
def test_보낸_날을_안_보내는_실행으로_돌려도_보낸_HTML은_그대로다(config, monkeypatch, capsys, flag):
    """덮으면 `/report/resend`가 실제로 나간 것과 다른 HTML을 보낸다. 안 보내는 실행의 결과는 `.preview.html`로 간다."""
    mail = Mail().install(monkeypatch)
    out = config[2]
    assert run(config) == exit_codes.OK
    sent_html = out / f"daily-alarm-{DAY}.html"
    sent_html.write_text("실제로 나간 것", encoding="utf-8")      # 다시 만든 HTML과 구별되게
    capsys.readouterr()

    assert run(config, flag) == exit_codes.OK

    assert sent_html.read_text(encoding="utf-8") == "실제로 나간 것"
    preview = out / f"daily-alarm-{DAY}.preview.html"
    assert preview.read_text(encoding="utf-8").startswith("<!DOCTYPE html>")
    shown = capsys.readouterr().out
    assert preview.name in shown and "덮지 않" in shown
    assert len(mail.sent) == 1


def test_메일이_실패하면_장부가_없고_실패다(config, monkeypatch):
    Mail(status="error").install(monkeypatch)
    assert run(config) == exit_codes.FAILED
    assert read_ledger(config[2]) is None


def test_메일이_꺼져_있으면_장부가_없다(config, monkeypatch):
    Mail().install(monkeypatch)
    app = json.loads((config[0] / "app.json").read_text(encoding="utf-8"))
    app["mail"]["enabled"] = False
    (config[0] / "app.json").write_text(json.dumps(app), encoding="utf-8")
    assert run(config) == exit_codes.OK
    assert read_ledger(config[2]) is None


def test_일부_법인을_못_읽고_보냈으면_경고이고_장부는_쓴다(config, monkeypatch, capsys):
    """사내 11-01: 법인 둘의 Mongo가 안 닿아 리포트는 나갔는데 종료 코드 1 → 작업 failed. 나간 것은 실패가 아니다."""
    Mail().install(monkeypatch)
    scenario(config[0], sites=["mx/gumi", "mx/sevt"])
    assert run(config) == exit_codes.WARNING
    assert read_ledger(config[2]) is not None
    assert "mx/sevt" in capsys.readouterr().err


def test_장부를_못_쓰면_안_보내고_실패다(config, monkeypatch, capsys):
    """기록 없이 보내면 다음에 누가 다시 돌릴 때 두 통이 된다."""
    mail = Mail().install(monkeypatch)
    config[2].mkdir(parents=True)
    (config[2] / "sent").write_text("폴더 자리에 파일", encoding="utf-8")
    assert run(config) == exit_codes.FAILED
    assert mail.sent == []
    assert "장부를 못 써서" in capsys.readouterr().err


def test_깨진_장부도_있음으로_보고_안_보낸다(config, monkeypatch, capsys):
    mail = Mail().install(monkeypatch)
    path = config[2] / "sent" / f"daily-alarm-{DAY}.json"
    path.parent.mkdir(parents=True)
    path.write_text("{깨짐", encoding="utf-8")
    assert run(config) == exit_codes.ALREADY_SENT
    assert mail.sent == []
    assert "장부를 읽을 수 없다" in capsys.readouterr().err


def test_aggregate도_못_읽은_법인은_경고다(config, capsys):
    root, seeds, _ = config
    scenario(root, sites=["mx/gumi", "mx/sevt"])
    code = main(["--config-root", str(root), "--env-file", "/dev/null", "report", "aggregate", "--today", TODAY,
                 "--stub-seeds", seeds])
    assert code == exit_codes.WARNING, capsys.readouterr().err
    scenario(root, sites=["mx/gumi"])
    assert main(["--config-root", str(root), "--env-file", "/dev/null", "report", "aggregate", "--today", TODAY,
                 "--stub-seeds", seeds]) == exit_codes.OK


def test_종료_코드_2는_비워_둔다():
    """argparse가 인자 오류에 2를 낸다 — 잘못 친 명령이 경고·이미 보냄으로 보이면 안 된다."""
    assert 2 not in {exit_codes.OK, exit_codes.FAILED, exit_codes.WARNING, exit_codes.ALREADY_SENT}
    with pytest.raises(SystemExit) as exit_:
        main(["report", "run", "--trigger", "모름"])
    assert exit_.value.code == 2


# ── 출력 보관(keep_days) — 파일을 쓴 직후 ─────────────────────────────────

def with_keep(config, keep_days):
    root = config[0]
    path = root / "scenarios" / "daily-alarm.json"
    body = json.loads(path.read_text(encoding="utf-8"))
    body["keep_days"] = keep_days
    path.write_text(json.dumps(body), encoding="utf-8")


def old_files(out):
    out.mkdir(parents=True, exist_ok=True)
    (out / "sent").mkdir(exist_ok=True)
    for day in ("2026-08-31", "2026-09-01", "2026-09-02", "2026-09-03"):
        (out / f"daily-alarm-{day}.html").write_text("옛 리포트", encoding="utf-8")
        (out / "sent" / f"daily-alarm-{day}.json").write_text("{}", encoding="utf-8")
    (out / "cases.json").write_text("{}", encoding="utf-8")
    (out / "traces").mkdir(exist_ok=True)


def test_파일을_쓴_직후_최근_N개_날짜만_남긴다(config, monkeypatch, capsys):
    Mail().install(monkeypatch)
    with_keep(config, 2)
    out = config[2]
    old_files(out)
    assert run(config) == exit_codes.OK
    assert sorted(p.name for p in out.glob("daily-alarm-*.html")) == [
        "daily-alarm-2026-09-03.html", f"daily-alarm-{DAY}.html"]
    assert sorted(p.name for p in (out / "sent").glob("*.json")) == [
        "daily-alarm-2026-09-03.json", f"daily-alarm-{DAY}.json"]
    assert (out / "cases.json").exists() and (out / "traces").is_dir()
    assert "보관: 최근 2개 날짜 — 6개 지움" in capsys.readouterr().out


def test_keep_days가_없으면_안_지운다(config, monkeypatch):
    Mail().install(monkeypatch)
    old_files(config[2])
    assert run(config) == exit_codes.OK
    assert len(list(config[2].glob("daily-alarm-*.html"))) == 5


def test_옛_날을_다시_만들면_그_파일은_남는다(config, monkeypatch):
    Mail().install(monkeypatch)
    with_keep(config, 1)
    out = config[2]
    old_files(out)
    (out / f"daily-alarm-{DAY}.html").write_text("최근 것", encoding="utf-8")
    root, seeds, _ = config
    # 09-02(수)에 돌았다고 치면 기준일은 09-01(화) — 최근 1개(09-04) 밖이지만 방금 쓴 날이다.
    code = main(["--config-root", str(root), "--env-file", "/dev/null", "report", "run", "--today", "2026-09-02",
                 "--stub-seeds", seeds, "--out-dir", str(out), "--no-mail"])
    assert code == exit_codes.OK
    assert (out / "daily-alarm-2026-09-01.html").exists()
    assert (out / f"daily-alarm-{DAY}.html").exists()
    assert not (out / "daily-alarm-2026-08-31.html").exists()


def test_이미_보냈으면_파일을_안_쓰니_정리도_안_한다(config, monkeypatch):
    Mail().install(monkeypatch)
    run(config)
    with_keep(config, 1)
    old_files(config[2])
    assert run(config) == exit_codes.ALREADY_SENT
    assert (config[2] / "daily-alarm-2026-08-31.html").exists()


def test_발송_실패의_사유가_실패_알림에_실리는_stderr_끝에_나온다(config, monkeypatch, capsys):
    """알림은 "resend 하라"고 안내하면서 stderr 끝만 싣는다 — "나갔을 수 있다"가 stdout에만 있으면 읽은 사람이 두 통을 보낸다."""
    from src.presentation.api.notify import stderr_tail

    Mail(status="error").install(monkeypatch)
    assert run(config) == exit_codes.FAILED
    assert "메일 실패 — 게이트웨이 500" in stderr_tail(capsys.readouterr().err)[-1]


# ── 빈 리포트를 보내지 않는다 ───────────────────────────────────────────

def unreadable(config, *fcts):
    """그 법인들의 설정을 깨뜨린다 — 못 읽은 법인(error)이 된다. 새 이름이면 registry에도 넣는다."""
    root = config[0]
    registry = json.loads((root / "registry.json").read_text(encoding="utf-8"))
    for fct in fcts:
        (root / "fct" / fct).mkdir(parents=True, exist_ok=True)
        (root / "fct" / fct / "mx.json").write_text("{깨짐", encoding="utf-8")
        if fct not in {s["fct"] for s in registry["sites"]}:
            registry["sites"].append({"gbm": "mx", "fct": fct})
    (root / "registry.json").write_text(json.dumps(registry), encoding="utf-8")


def test_전_법인을_못_읽으면_파일도_메일도_장부도_없이_실패다(config, monkeypatch, capsys):
    mail = Mail().install(monkeypatch)
    unreadable(config, "gumi")

    def no_llm(*args, **kwargs):
        raise AssertionError("보내지 않을 리포트에 LLM을 불렀다")
    monkeypatch.setattr("src.__main__._comments", no_llm)

    assert run(config) == exit_codes.FAILED
    assert mail.sent == [] and not list(config[2].rglob("*.*"))
    err = capsys.readouterr().err
    assert "mx/gumi" in err and "1곳 중 1곳" in err.rstrip().splitlines()[-1]      # 실패 알림은 stderr 끝을 싣는다


@pytest.mark.parametrize("sites,broken,code", [
    (["mx/gumi", "mx/a"], ["a"], exit_codes.FAILED),                            # 절반
    (["mx/gumi", "mx/a", "mx/sevt"], ["a"], exit_codes.FAILED),                 # sevt는 설정에서 빠졌다 — 분모가 아니다
])
def test_절반_이상_못_읽으면_안_보낸다(config, monkeypatch, sites, broken, code):
    mail = Mail().install(monkeypatch)
    unreadable(config, *broken)
    scenario(config[0], sites=sites)
    assert run(config) == code
    assert mail.sent == [] and read_ledger(config[2]) is None


def test_절반보다_적게_못_읽었으면_보내고_경고다(config, monkeypatch):
    mail = Mail().install(monkeypatch)
    root = config[0]
    unreadable(config, "a")
    (root / "fct" / "b").mkdir()
    (root / "fct" / "b" / "mx.json").write_text((root / "fct" / "gumi" / "mx.json").read_text(encoding="utf-8"),
                                                encoding="utf-8")
    scenario(root, sites=["mx/gumi", "mx/b", "mx/a"])
    assert run(config) == exit_codes.WARNING
    assert len(mail.sent) == 1


@pytest.mark.parametrize("how", ["--dry-run", "--no-mail", "enabled=false"])
def test_보내지_않는_실행은_다_못_읽어도_파일을_만든다(config, monkeypatch, how):
    mail = Mail().install(monkeypatch)
    unreadable(config, "gumi")
    if how == "enabled=false":
        mail_off(config)
    assert run(config, *([how] if how.startswith("--") else [])) == exit_codes.WARNING
    assert (config[2] / f"daily-alarm-{DAY}.html").exists()
    assert read_ledger(config[2]) is None


def mail_off(config):
    app = json.loads((config[0] / "app.json").read_text(encoding="utf-8"))
    app["mail"]["enabled"] = False
    (config[0] / "app.json").write_text(json.dumps(app), encoding="utf-8")


# ── 장부의 상태 ─────────────────────────────────────────────────────────

def test_나갔는지_모르는_실패는_unknown이고_다시_돌려도_안_보낸다(config, monkeypatch, capsys):
    Mail(status="error", maybe_sent=True).install(monkeypatch)
    assert run(config) == exit_codes.FAILED
    assert read_ledger(config[2]).state == "unknown"
    again = Mail().install(monkeypatch)
    capsys.readouterr()
    assert run(config) == exit_codes.ALREADY_SENT
    out = capsys.readouterr().out
    assert again.sent == [] and "나갔는지 모른다" in out and "이미 보냈다" not in out


def test_집계하는_사이_남이_잡았으면_안_보내고_이미_보냄이다(config, monkeypatch, capsys):
    """장부를 처음 볼 때는 없었다 — 집계·LLM이 도는 몇 분이 틈이다."""
    from datetime import date
    mail = Mail().install(monkeypatch)
    from src import __main__ as cli
    real = cli._comments

    def someone_else_claims(*args, **kwargs):
        ledger.claim(config[2], ledger.SentRecord(
            scenario="daily-alarm", day=date.fromisoformat(DAY), sent_at=datetime(2026, 9, 7, 8, 0), subject="s",
            recipients=1, trigger="schedule", job_id="남"))
        return real(*args, **kwargs)
    monkeypatch.setattr(cli, "_comments", someone_else_claims)

    assert run(config) == exit_codes.ALREADY_SENT
    assert mail.sent == [] and read_ledger(config[2]).job_id == "남"
    assert not list(config[2].glob("*.html"))
    assert "보내는 중" in capsys.readouterr().out


def test_force가_확실히_실패하면_보낸_장부가_남는다(config, monkeypatch):
    Mail().install(monkeypatch)
    run(config, "--job-id", "first")
    Mail(status="error").install(monkeypatch)
    assert run(config, "--force", "--job-id", "second") == exit_codes.FAILED
    assert (read_ledger(config[2]).state, read_ledger(config[2]).job_id) == ("sent", "first")


# ── 상주 명령 `schedule`도 같은 발행을 거친다 ─────────────────────────────

def forever(config, *extra):
    root, seeds, out = config
    path = root / "scenarios" / "daily-alarm.json"
    body = json.loads(path.read_text(encoding="utf-8"))
    body["schedule"] = {"enabled": True, "kind": "interval", "interval_seconds": 1, "run_on_start": True}
    path.write_text(json.dumps(body), encoding="utf-8")
    return main(["--config-root", str(root), "--env-file", "/dev/null", "schedule", "--stub-seeds", seeds,
                 "--out-dir", str(out), "--max-runs", "1", *extra])


def test_schedule_명령도_장부를_잡고_이미_보낸_날은_안_보낸다(config, monkeypatch, capsys):
    mail = Mail().install(monkeypatch)
    assert forever(config) == 0
    [path] = (config[2] / "sent").glob("*.json")
    assert json.loads(path.read_text(encoding="utf-8"))["trigger"] == "schedule"
    assert forever(config) == 0
    assert len(mail.sent) == 1 and "이미 보냈다" in capsys.readouterr().out


def test_schedule_명령도_빈_리포트를_안_보낸다(config, monkeypatch, capsys):
    mail = Mail().install(monkeypatch)
    unreadable(config, "gumi")
    assert forever(config) == 1
    assert mail.sent == [] and "1곳 중 1곳" in capsys.readouterr().out
