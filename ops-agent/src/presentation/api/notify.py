"""알림 메일 — `mail.notify_to`로 가는 짧은 메일. 여기는 **무엇을 쓰나**만 정한다.

셋이다: 스케줄 실행이 `failed`·`timeout`으로 끝났다(`compose`), 보내다 멈춘 장부가 있다(`compose_stuck`), 슬롯이 지났는데 장부가
없다(`compose_missing`). 뒤의 둘은 `watch.py`가 찾는다.

보내는 것은 스케줄러가 작업 실행기에 `mail send --to=<notify_to>`로 넣는다(`scheduler.py`) — 발송 호출 자리를 늘리지 않고,
알림 자체도 `/jobs`에 작업으로 남는다.

## 왜 failed·timeout만인가

경고(일부 법인을 못 읽고 나간 리포트)는 28개 중 하나가 거의 매일 안 붙어서, 알리면 매일 간다 — 매일 오는 알림은 아무도 안
읽는다. 이미 보냄도 실패가 아니다. 사람이 Swagger에서 돌린 실행은 그 사람이 결과를 이미 봤다 — 알림은 아무도 안 보는 스케줄
실행을 위한 것이다.

## 본문 크기

본문은 명령줄 한 칸(`--body=`)으로 넘어간다. Windows 명령줄은 3만 2천 자가 상한이라, stderr 끝 30줄을 줄마다 300자로 자른다.
"""
from src.presentation.api.jobs import Job
from src.presentation.api.paths import OPS
from src.report.publish import subject_for_day
from src.report.window import WEEKDAY_LABEL

NOTIFY_ON = ("failed", "timeout")
TAIL_LINES = 30
LINE_MAX = 300


def kind_of(job: Job) -> tuple[str, str]:
    """(제목에 붙일 짧은 말, 본문의 실패 종류)."""
    if job.status == "timeout":
        return "시간 초과", f"시간 초과 — 상한 {job.timeout_s:g}초에 죽였다"
    if job.exit_code is None:
        return "실패", "실패 — 작업을 띄우지 못했다"
    return "실패", f"실패 — 종료 코드 {job.exit_code}"


def stderr_tail(text: str) -> list[str]:
    lines = text.rstrip("\n").splitlines()[-TAIL_LINES:] if text.strip() else []
    return [line if len(line) <= LINE_MAX else line[:LINE_MAX] + "…" for line in lines]


def _day(day) -> str:
    return f"{day.isoformat()}({WEEKDAY_LABEL[day.weekday()]})"


def _resend(day, *, force: bool) -> list[str]:
    """그날 것을 다시 보내는 길 둘. 장부가 남아 있으면 `force`까지 말해야 한다 — 그냥 부르면 409다."""
    flag = ", force=true" if force else ""
    return [f"{OPS}/report/resend (date={day.isoformat()}{flag})",
            f"그날 HTML이 없으면(파일을 쓰기 전에 멈췄으면) {OPS}/report/run (dry_run=false{flag})"]


def compose(*, name: str, scenario, day, job: Job, state: str | None = None) -> tuple[str, str]:
    """(제목, 본문). 제목의 접두(`[운영리포트]`)는 메일 포트가 붙인다.

    `state`는 그날 장부의 상태(없으면 None) — 나갔는지 모르는 날에 "다시 보내라"부터 말하면 읽은 사람이 두 통째를 보낸다.
    """
    short, kind = kind_of(job)
    title = subject_for_day(scenario, day)
    tail = stderr_tail(job.stderr) or [f"(비어 있다 — 출력 전체는 {OPS}/jobs/{job.id})"]
    resend, run = _resend(day, force=state is not None)
    if state == "sent":
        lead, todo = "메일은 나갔다(장부 sent).", [f"할 일: {OPS}/jobs/{job.id}에서 무엇이 실패했는지 본다. 다시 보내지 않는다"]
    elif state is not None:
        lead = f"오늘 리포트가 나갔는지 모른다(장부 {state})."
        todo = [f"할 일: 받은 편지함 먼저 확인. 안 왔으면 {resend}", run]
    else:
        lead, todo = "오늘 리포트가 안 나갔을 수 있다.", [f"할 일: {OPS}/jobs/{job.id} 보고 {resend}", run]
    body = "\n".join([
        f"스케줄 실행이 실패했다 — {lead}",
        "",
        f"- 시나리오: {name} ({scenario.title})",
        f"- 기준일: {_day(day)}",
        f"- 실패 종류: {kind}",
        f"- 작업: {job.id} ({job.started_at:%Y-%m-%d %H:%M} 시작, {job.took_s}초)",
        "",
        *todo,
        "",
        "자동 재시도는 없다. 이 알림은 시나리오마다 하루 한 통이다.",
        "",
        f"stderr 끝 {TAIL_LINES}줄:",
        *tail,
    ])
    return f"[실패 알림] {title} — {short}", body


def compose_stuck(*, scenario, record) -> tuple[str, str]:
    """보내다 멈춘 장부. `scenario`는 config에서 빠졌으면 None이다."""
    title = subject_for_day(scenario, record.day) if scenario else f"{record.scenario} {_day(record.day)}"
    resend, run = _resend(record.day, force=True)
    return f"[발송 알림] {title} — 나갔는지 모름", "\n".join([
        "리포트 메일을 보내던 실행이 끝을 적지 않고 사라졌다 — 메일이 나갔는지 모른다.",
        "",
        f"- 시나리오: {record.scenario}",
        f"- 기준일: {_day(record.day)}",
        f"- 보내기 시작: {record.sent_at:%Y-%m-%d %H:%M} ({record.trigger}, 작업 {record.job_id or '없음 — CLI에서 직접'})",
        f"- 수신: {record.recipients}명",
        "",
        f"할 일: 받은 편지함 먼저 확인. 안 왔으면 {resend}",
        run,
        "",
        "자동으로 다시 보내지 않는다. 이 알림 뒤 장부는 unknown(나갔는지 모름)이 된다.",
    ])


def compose_missing(*, name: str, scenario, day, slot, started_at, paused: bool) -> tuple[str, str]:
    """슬롯이 지났는데 장부가 없는 날."""
    resend, _ = _resend(day, force=False)
    notes = []
    if paused:
        notes.append("스케줄이 일시정지 중이다 — 그래서 안 돌았을 수 있다.")
    if started_at > slot:
        # 장부는 output에 있고 output은 재시작에 남지 않을 수 있다. 이 말이 없으면 이미 나간 날을 한 번 더 보낸다.
        notes.append(f"앱이 슬롯 뒤({started_at:%m-%d %H:%M})에 떴다 — 이미 보냈는데 재시작으로 장부가 사라졌을 수 있다. "
                     f"받은 편지함 먼저 확인")
    return f"[발송 알림] {subject_for_day(scenario, day)} — 장부 없음", "\n".join([
        f"{slot:%H:%M} 리포트의 발송 기록이 없다 — 안 나갔을 수 있다.",
        "",
        f"- 시나리오: {name} ({scenario.title})",
        f"- 기준일: {_day(day)}",
        f"- 슬롯: {slot:%Y-%m-%d %H:%M}",
        *[f"- {note}" for note in notes],
        "",
        f"할 일: {OPS}/schedule 의 최근 결과를 보고 {OPS}/report/run (dry_run=false)",
        f"그날 HTML이 이미 있으면 {resend}",
        "",
        "자동 재시도는 없다. 이 알림은 시나리오마다 하루 한 통이다.",
    ])
