"""발송 장부 — 보내기 직전에 잡고(claimed) 결과대로 적는다. 기준일로, 깨져도 "있음"."""
import json
import subprocess
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from src.report import ledger

DAY = date(2026, 10, 30)
AT = datetime(2026, 11, 2, 8, 3, tzinfo=ZoneInfo("Asia/Seoul"))


def record(**fields) -> ledger.SentRecord:
    base = dict(scenario="daily-alarm", day=DAY, sent_at=AT, subject="[운영리포트] 일일 알람 리포트 2026-10-30(금)",
                recipients=2, trigger="schedule", job_id="abc123")
    return ledger.SentRecord(**{**base, **fields})


def test_자리는_sent_아래_시나리오_기준일(tmp_path):
    assert ledger.path_for(tmp_path, "daily-alarm", DAY) == tmp_path / "sent" / "daily-alarm-2026-10-30.json"


def test_쓰고_읽으면_같다(tmp_path):
    assert ledger.write(tmp_path, record()) is None
    got, problem = ledger.read(tmp_path, "daily-alarm", DAY)
    assert problem is None and got == record()
    assert ledger.exists(tmp_path, "daily-alarm", DAY)
    assert not list((tmp_path / "sent").glob("*.tmp")), "임시 파일이 남았다"


def test_없으면_없음(tmp_path):
    assert ledger.read(tmp_path, "daily-alarm", DAY) == (None, None)
    assert not ledger.exists(tmp_path, "daily-alarm", DAY)


def test_깨진_장부도_있음이고_이유를_말한다(tmp_path):
    """읽을 수 없다고 없는 것으로 치면 깨진 장부 하나가 메일 두 통이 된다."""
    path = ledger.path_for(tmp_path, "daily-alarm", DAY)
    path.parent.mkdir(parents=True)
    path.write_text("{깨짐", encoding="utf-8")
    assert ledger.exists(tmp_path, "daily-alarm", DAY)
    got, problem = ledger.read(tmp_path, "daily-alarm", DAY)
    assert got is None and "daily-alarm-2026-10-30.json" in problem


def test_못_쓰면_던지지_않고_이유를_돌려준다(tmp_path):
    (tmp_path / "sent").write_text("폴더 자리에 파일", encoding="utf-8")
    problem = ledger.write(tmp_path, record())
    assert problem and "Error" in problem


def test_모아_보기는_기준일_최근_순이고_깨진_것도_보인다(tmp_path):
    ledger.write(tmp_path, record(day=date(2026, 10, 29)))
    ledger.write(tmp_path, record(day=date(2026, 10, 30), trigger="manual", job_id=None))
    (tmp_path / "sent" / "daily-alarm-2026-10-28.json").write_text("{깨짐", encoding="utf-8")
    rows = ledger.all_records(tmp_path)
    assert [row.get("day") for row in rows[:2]] == ["2026-10-30", "2026-10-29"]
    assert rows[0]["trigger"] == "manual" and rows[0]["job_id"] is None
    assert rows[2]["file"] == "daily-alarm-2026-10-28.json" and "problem" in rows[2]
    json.dumps(rows)                                      # 그대로 응답에 실을 수 있다


# ── 상태 ─────────────────────────────────────────────────────────────

def test_state가_없는_옛_장부는_sent로_읽는다(tmp_path):
    old = json.loads(record().model_dump_json())
    del old["state"]
    path = ledger.path_for(tmp_path, "daily-alarm", DAY)
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(old), encoding="utf-8")
    got, problem = ledger.read(tmp_path, "daily-alarm", DAY)
    assert problem is None and got.state == "sent"


@pytest.mark.parametrize("state,says", [("sent", "이미 보냈다"), ("claimed", "보내는 중"), ("unknown", "나갔는지 모른다")])
def test_장부가_왜_막는지_상태마다_다르게_말한다(state, says):
    said = ledger.explain(record(state=state))
    assert says in said and state in said
    assert ("받은 편지함 먼저 확인" in said) == (state != "sent")


def test_깨진_장부는_보냈는지_모른다고_말한다():
    assert "읽을 수 없다" in ledger.explain(None) and "받은 편지함 먼저 확인" in ledger.explain(None)


# ── 잡기 ─────────────────────────────────────────────────────────────

def on_disk(tmp_path):
    got, problem = ledger.read(tmp_path, "daily-alarm", DAY)
    assert problem is None, problem
    return got


def test_잡으면_claimed로_적힌다(tmp_path):
    assert isinstance(ledger.claim(tmp_path, record(state="sent")), ledger.Claim)
    assert on_disk(tmp_path) == record(state="claimed")


@pytest.mark.parametrize("state", ["claimed", "sent", "unknown"])
def test_이미_있으면_못_잡고_장부는_그대로다(tmp_path, state):
    ledger.write(tmp_path, record(state=state, job_id="먼저"))
    assert ledger.claim(tmp_path, record(job_id="나중")) == ledger.Refused(problem=None)
    assert on_disk(tmp_path) == record(state=state, job_id="먼저")


def test_깨진_장부가_있어도_못_잡는다(tmp_path):
    path = ledger.path_for(tmp_path, "daily-alarm", DAY)
    path.parent.mkdir(parents=True)
    path.write_text("", encoding="utf-8")
    assert ledger.claim(tmp_path, record()) == ledger.Refused(problem=None)


def test_못_쓰면_이미_있음이_아니라_이유다(tmp_path):
    """폴더를 못 만든 것도 `FileExistsError`다 — "이미 보냈다"로 읽으면 아무도 안 보내고 아무도 모른다."""
    (tmp_path / "sent").write_text("폴더 자리에 파일", encoding="utf-8")
    refused = ledger.claim(tmp_path, record())
    assert isinstance(refused, ledger.Refused) and "Error" in refused.problem


def test_쓰다_실패하면_빈_장부를_안_남긴다(tmp_path, monkeypatch):
    """남기면 그날은 "있음"이라 아무도 못 보낸다 — 디스크가 가득 찬 날의 모양."""
    import builtins
    real = builtins.open

    class Full:
        def __init__(self, handle): self._handle = handle
        def __enter__(self): return self
        def __exit__(self, *exc): self._handle.close()
        def write(self, data): raise OSError(28, "No space left on device")

    monkeypatch.setattr(builtins, "open", lambda path, mode="r", *a, **k: (
        Full(real(path, mode, *a, **k)) if "x" in mode else real(path, mode, *a, **k)))
    refused = ledger.claim(tmp_path, record())
    assert "No space left" in refused.problem
    assert not ledger.path_for(tmp_path, "daily-alarm", DAY).exists()


_RACER = """
import sys, time
from datetime import date, datetime
from pathlib import Path
from src.report import ledger
out, me = Path(sys.argv[1]), sys.argv[2]
record = ledger.SentRecord(scenario="daily-alarm", day=date(2026, 10, 30), sent_at=datetime(2026, 11, 2, 8, 0),
                           subject="s", recipients=1, trigger="manual", job_id=me)
(out / f"ready-{me}").touch()
while not (out / "go").exists():
    time.sleep(0.001)
print("잡음" if isinstance(ledger.claim(out, record), ledger.Claim) else "못 잡음")
"""


def test_여러_프로세스가_한꺼번에_잡아도_하나만_잡는다(tmp_path):
    root = Path(__file__).resolve().parents[2]
    racers = [subprocess.Popen([sys.executable, "-c", _RACER, str(tmp_path), str(n)], cwd=root, text=True, encoding="utf-8",
                               stdout=subprocess.PIPE, env={**__import__("os").environ, "PYTHONIOENCODING": "utf-8"})
              for n in range(6)]
    try:
        while len(list(tmp_path.glob("ready-*"))) < 6:
            assert all(r.poll() is None for r in racers), "출발선에 서기 전에 죽었다"
        (tmp_path / "go").touch()
        said = [r.communicate(timeout=30)[0].strip() for r in racers]
    finally:
        for r in racers:
            r.kill()
    assert sorted(said) == ["못 잡음"] * 5 + ["잡음"]


# ── 결과대로 적기 ─────────────────────────────────────────────────────

LATER = AT + timedelta(seconds=40)


@pytest.mark.parametrize("outcome", ["sent", "unknown"])
def test_보낸_뒤의_상태와_시각을_적는다(tmp_path, outcome):
    claim = ledger.claim(tmp_path, record())
    assert ledger.settle(claim, outcome, at=LATER) is None
    assert on_disk(tmp_path) == record(state=outcome, sent_at=LATER)


def test_확실히_안_나갔으면_장부를_지운다(tmp_path):
    claim = ledger.claim(tmp_path, record())
    assert ledger.settle(claim, "not_sent", at=LATER) is None
    assert not ledger.exists(tmp_path, "daily-alarm", DAY)
    assert isinstance(ledger.claim(tmp_path, record()), ledger.Claim)          # 다시 보낼 수 있다


def test_force로_잡았다_안_나갔으면_원래_장부로_되돌린다(tmp_path):
    path = ledger.path_for(tmp_path, "daily-alarm", DAY)
    ledger.write(tmp_path, record(job_id="먼저"))
    before = path.read_bytes()
    claim = ledger.claim(tmp_path, record(job_id="나중"), force=True)
    assert on_disk(tmp_path) == record(state="claimed", job_id="나중")
    assert ledger.settle(claim, "not_sent", at=LATER) is None
    assert path.read_bytes() == before


def test_덮을_장부가_없으면_force도_새로_잡는다(tmp_path):
    claim = ledger.claim(tmp_path, record(), force=True)
    assert isinstance(claim, ledger.Claim) and claim.before is None
    ledger.settle(claim, "not_sent", at=LATER)
    assert not ledger.exists(tmp_path, "daily-alarm", DAY)


def test_force는_깨진_장부도_덮고_되돌린다(tmp_path):
    path = ledger.path_for(tmp_path, "daily-alarm", DAY)
    path.parent.mkdir(parents=True)
    path.write_text("{깨짐", encoding="utf-8")
    claim = ledger.claim(tmp_path, record(), force=True)
    ledger.settle(claim, "not_sent", at=LATER)
    assert path.read_text(encoding="utf-8") == "{깨짐"


@pytest.mark.parametrize("outcome", ["not_sent", "unknown"])
def test_그_사이_force로_넘겨받은_장부는_안_건드린다(tmp_path, outcome):
    """지우면 지금 보내는 쪽의 자리가 사라져 셋째가 또 보낸다."""
    mine = ledger.claim(tmp_path, record(job_id="나"))
    theirs = ledger.claim(tmp_path, record(job_id="남"), force=True)
    assert ledger.settle(mine, outcome, at=LATER) is None
    assert on_disk(tmp_path) == record(state="claimed", job_id="남")
    ledger.settle(theirs, "sent", at=LATER)
    assert on_disk(tmp_path).state == "sent"


def test_나갔으면_넘겨받은_장부_위에도_적는다(tmp_path):
    """넘겨받은 쪽이 안 나갔다고 지우면 나간 메일의 기록이 사라진다."""
    mine = ledger.claim(tmp_path, record(job_id="나"))
    theirs = ledger.claim(tmp_path, record(job_id="남"), force=True)
    ledger.settle(mine, "sent", at=LATER)
    ledger.settle(theirs, "not_sent", at=LATER)
    assert on_disk(tmp_path) == record(state="sent", job_id="나", sent_at=LATER)


def test_결과를_못_적으면_이유를_돌려주고_장부는_claimed로_남는다(tmp_path, monkeypatch):
    claim = ledger.claim(tmp_path, record())

    def refuse(self, target): raise PermissionError("잠김")
    monkeypatch.setattr(Path, "replace", refuse)
    assert "잠김" in ledger.settle(claim, "sent", at=LATER)
    assert on_disk(tmp_path).state == "claimed"


# ── 알린 뒤 ──────────────────────────────────────────────────────────

def test_알린_claimed는_unknown이_되고_잡은_시각은_남는다(tmp_path):
    ledger.claim(tmp_path, record())
    assert ledger.mark_unknown(tmp_path, on_disk(tmp_path)) is None
    assert on_disk(tmp_path) == record(state="unknown")


def test_알리는_사이에_결과가_적혔으면_그대로_둔다(tmp_path):
    claim = ledger.claim(tmp_path, record())
    seen = on_disk(tmp_path)
    ledger.settle(claim, "sent", at=LATER)
    ledger.mark_unknown(tmp_path, seen)
    assert on_disk(tmp_path).state == "sent"
