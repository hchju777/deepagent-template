"""`mail send --to` — 입력한 주소에**만** 보낸다.

config 수신자에 **더하지** 않는다. 더하면 "시험 삼아 나한테만"이 수신자 전원에게 간다 — 그 사고는 되돌릴 수 없다.
"""
import json

import pytest

from src.__main__ import main

ENV = {"MAIL_CLIENT_KEY": "c", "MAIL_PASS_KEY": "p"}


@pytest.fixture
def mail_config(tmp_path):
    root = tmp_path / "config"
    root.mkdir()
    (root / "app.json").write_text(json.dumps({
        "timezone": "Asia/Seoul",
        "mail": {"enabled": True, "recipients": ["all-1@example.com", "all-2@example.com"],
                 "api_base": "https://agent.example.net/api/v1/run", "agent_id": "a1",
                 "client_key": "${MAIL_CLIENT_KEY}", "pass_key": "${MAIL_PASS_KEY}",
                 "user_email": "sender@example.com"}}), encoding="utf-8")
    (root / "registry.json").write_text('{"sites": []}', encoding="utf-8")
    return root


def run(config_root, *argv, monkeypatch):
    for key, value in ENV.items():
        monkeypatch.setenv(key, value)
    return main(["--config-root", str(config_root), "--env-file", "/dev/null", "mail", "send", *argv])


def _mail(preview: dict) -> dict:
    return json.loads(preview["body"]["params"]["message"]["parts"][0]["text"])


def test_to를_주면_그_주소들만(mail_config, monkeypatch, capsys):
    code = run(mail_config, "--dry-run", "--to", "me@example.com", "--to=you@example.com",
               monkeypatch=monkeypatch)
    assert code == 0
    preview = json.loads(capsys.readouterr().out)
    assert preview["recipients"] == ["me@example.com", "you@example.com"]
    assert _mail(preview)["to"] == "me@example.com;you@example.com"


def test_to가_없으면_config_수신자(mail_config, monkeypatch, capsys):
    assert run(mail_config, "--dry-run", monkeypatch=monkeypatch) == 0
    assert json.loads(capsys.readouterr().out)["recipients"] == ["all-1@example.com", "all-2@example.com"]


@pytest.mark.parametrize("bad", ["주소아님", "a@example.com\nsubject : x", "a@example.com, b@example.com"])
def test_to도_config와_같은_규칙으로_거른다(mail_config, monkeypatch, capsys, bad):
    assert run(mail_config, "--dry-run", f"--to={bad}", monkeypatch=monkeypatch) == 1
    assert "--to" in capsys.readouterr().err


def test_실제_발송도_to로_바뀐_설정으로_간다(mail_config, monkeypatch, capsys):
    """미리보기만 바뀌고 발송은 config로 가는 갈림이 없어야 한다 — 조립 자리가 하나인지 본다."""
    from src.domain.mail import MailResult
    from src.infrastructure import mail_factory

    used = []

    class Sender:
        def __init__(self, cfg):
            self.cfg = cfg

        def full_subject(self, key):
            return key

        async def send(self, subject, body):
            return MailResult(status="sent", sent_at="2026-10-30T09:00:00+09:00",
                              recipients=list(self.cfg.recipients), subject=subject)

    def build(cfg, *, clock, warn=None):
        used.append(cfg)
        return Sender(cfg)
    monkeypatch.setattr(mail_factory, "build_mail", build)
    assert run(mail_config, "--to", "me@example.com", monkeypatch=monkeypatch) == 0
    assert [cfg.recipients for cfg in used] == [["me@example.com"]]
    assert json.loads(capsys.readouterr().out)["recipients"] == ["me@example.com"]


# ── 확인용 본문 — 실제로 받는 쪽을 적는다 ─────────────────────────────────

def _body(capsys) -> str:
    return _mail(json.loads(capsys.readouterr().out))["body"]


def test_to로_보내면_본문이_덮어쓴_주소를_말한다(mail_config, monkeypatch, capsys):
    """`--to`로 보냈는데 "수신자는 config가 정한다"고 쓰면 받은 사람이 틀린 말을 읽는다(사내 검증에서 나왔다)."""
    assert run(mail_config, "--dry-run", "--to", "me@example.com", monkeypatch=monkeypatch) == 0
    body = _body(capsys)
    assert "받는 사람: `--to`로 지정한 주소(config의 mail.recipients를 덮어씀) — 1명: me@example.com" in body
    assert "본문이 바꿀 수 없습니다" not in body and "all-1@example.com" not in body


def test_to가_없으면_본문이_config_수신자를_말한다(mail_config, monkeypatch, capsys):
    assert run(mail_config, "--dry-run", monkeypatch=monkeypatch) == 0
    body = _body(capsys)
    assert "받는 사람: config의 mail.recipients — 2명: all-1@example.com, all-2@example.com" in body
    assert "덮어씀" not in body


def test_본문을_주면_확인용_본문은_안_쓴다(mail_config, monkeypatch, capsys):
    assert run(mail_config, "--dry-run", "--to", "me@example.com", "--body", "직접 쓴 본문",
               monkeypatch=monkeypatch) == 0
    assert _body(capsys) == "직접 쓴 본문"


def test_파일과_to를_같이_주면_그_파일을_그_한_사람에게만(mail_config, monkeypatch, tmp_path):
    """API `POST /mail/test`가 내는 명령 그대로 — 그날 리포트를 시험 삼아 한 사람에게."""
    from src.domain.mail import MailResult
    from src.infrastructure import mail_factory

    sent = []

    class Sender:
        def __init__(self, cfg):
            self.cfg = cfg

        def full_subject(self, key):
            return f"{self.cfg.subject_prefix} {key}"

        async def send(self, subject, body):
            sent.append((list(self.cfg.recipients), subject, body))
            return MailResult(status="sent", sent_at="2026-10-30T09:00:00+09:00",
                              recipients=list(self.cfg.recipients), subject=subject)

    monkeypatch.setattr(mail_factory, "build_mail", lambda cfg, *, clock, warn=None: Sender(cfg))
    html = tmp_path / "daily-alarm-2026-10-29.html"
    html.write_text("<html>그날 리포트</html>", encoding="utf-8")
    assert run(mail_config, "--to=me@example.com", "--subject=[테스트] 일일 알람 리포트 2026-10-29(목)",
               f"--file={html}", monkeypatch=monkeypatch) == 0
    assert sent == [(["me@example.com"], "[운영리포트] [테스트] 일일 알람 리포트 2026-10-29(목)", "<html>그날 리포트</html>")]


# ── 미리보기 — 사람이 읽는 글로 ───────────────────────────────────────────

def test_dry_run은_제목과_본문을_한글로_보여준다(mail_config, monkeypatch, capsys):
    """나가는 text는 `\\uXXXX`로 이스케이프돼 있다 — 그대로 찍으면 보내기 전에 눈으로 확인할 수 없다."""
    assert run(mail_config, "--dry-run", "--subject", "연결 테스트", "--body", "직접 쓴 본문", monkeypatch=monkeypatch) == 0
    out = capsys.readouterr().out
    assert "[운영리포트] 연결 테스트" in out and "직접 쓴 본문" in out


def test_미리보기_머리는_본문만_길이로_바꾼다():
    from src.__main__ import _preview_head
    from src.config.schema_mail import MailConfig
    from src.infrastructure.mail_agent import preview_of

    preview = preview_of(MailConfig(recipients=["me@example.com"], api_base="https://agent.example.net/a2a", agent_id="a1"),
                         "제목", "<p>" + "가" * 5000 + "</p>")
    shown = _preview_head(preview)
    assert _mail(shown) == {"to": "me@example.com", "subject": "제목", "body": "…(본문 5,007자는 파일에서 본다)"}
    assert "제목" in shown["body"]["params"]["message"]["parts"][0]["text"]
    assert (shown["url"], shown["headers"], shown["recipients"]) == (preview["url"], preview["headers"], preview["recipients"])
    assert len(_mail(preview)["body"]) == 5007, "받은 미리보기를 고쳤다"


@pytest.mark.parametrize("preview", [
    {"recipients": []}, {"body": None}, {"body": {}}, {"body": {"params": {"message": {"parts": []}}}},
    {"body": {"params": {"message": {"parts": [{"text": "JSON이 아니다"}]}}}},
    {"body": {"params": {"message": {"parts": [{"text": "[1]"}]}}}}])
def test_미리보기_머리는_본문이_없거나_모양이_달라도_안_죽는다(preview):
    from src.__main__ import _preview_head
    assert _preview_head(preview) == preview


def test_나갔을_수_있는_실패는_결과와_stderr와_종료_코드로_드러난다(mail_config, monkeypatch, capsys):
    from src.domain.mail import MailResult
    from src.infrastructure import mail_factory

    class Sender:
        def full_subject(self, key):
            return key

        async def send(self, subject, body):
            return MailResult(status="error", sent_at="2026-10-30T09:00:00+09:00", recipients=["me@example.com"],
                              subject=subject, error="끊김 — 메일이 나갔을 수 있다. 받은 편지함 확인")
    monkeypatch.setattr(mail_factory, "build_mail", lambda cfg, *, clock, warn=None: Sender())
    assert run(mail_config, monkeypatch=monkeypatch) == 1
    captured = capsys.readouterr()
    assert "나갔을 수 있다" in json.loads(captured.out)["error"]
    assert "나갔을 수 있다" in captured.err.rstrip().splitlines()[-1]          # 스케줄러가 알림의 실패 이유로 읽는 줄


def test_발송이_던져도_나갔을_수_있다고_stderr에_남긴다(mail_config, monkeypatch, capsys):
    """`report/resend`는 이 명령을 하위 프로세스로 띄우고 stderr의 상수로 장부를 정한다 — 추적만 찍고 죽으면 안 나간 것으로 읽는다."""
    from src.domain.mail import MAYBE_SENT
    from src.infrastructure.mail_agent import AgentMailSender

    async def boom(self, subject, body):
        raise RuntimeError("예상 밖")
    monkeypatch.setattr(AgentMailSender, "send", boom)
    assert run(mail_config, monkeypatch=monkeypatch) == 1
    captured = capsys.readouterr()
    assert MAYBE_SENT in captured.err and "RuntimeError" in captured.err
    assert json.loads(captured.out)["maybe_sent"] is True
