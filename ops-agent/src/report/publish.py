"""리포트 발행 — **장부를 잡고, 파일을 쓰고, 그다음 메일.** 조립은 여기 한 곳뿐이다.

## 왜 조립이 한 곳이어야 하는가

지금 여기를 거치는 것은 `report run`과 상주 명령 `schedule` 둘이다(`report render`는 파일만
쓰는 검토 도구라 발행이 아니다). 앞으로 는다 — 순찰에서의 자동 발행, 웹 UI의 "지금
보내기". 각 경로가 "파일 쓰고 메일 보내기"를 따로 베끼면 **언젠가 하나가 빠뜨린다.**
원본 템플릿에서 `case resume`이 한동안 메일을 안 보냈고, 아무도 몰랐다.

그래서 새 발행 경로를 추가한다면 반드시 `publish()`를 거쳐야 한다.
`tests/report/test_publish.py`가 `.send(` 호출 위치를 구조로 못 박는다.

## 왜 장부를 파일보다도 먼저 잡는가

집계·LLM이 도는 몇 분 사이 다른 실행이 같은 날을 보냈을 수 있다. 그때 파일부터 쓰면 **실제로 나간 HTML이 다른 숫자로 덮이고**,
`/report/resend`가 받은 사람이 본 것과 다른 것을 보낸다. 그래서 잡지 못한 쪽은 파일도 안 쓴다. 상태의 뜻은 `ledger.py`.

## 왜 메일보다 파일이 먼저인가

메일이 실패하는 이유는 많다 — 게이트웨이 점검, 키 만료, 방화벽. 그때 **파일이라도
남아 있으면** 사람이 열어 보거나 직접 첨부해 보낼 수 있다. 순서를 뒤집으면 발송
실패가 곧 "아무것도 없음"이 된다.

같은 이유로 메일 실패가 파일 쓰기를 되돌리지 않는다. 반쪽이라도 남는 편이 낫다.

## 장부가 있는 날의 안 보내는 실행은 다른 이름으로 쓴다

dry-run·`--no-mail`도 파일은 쓴다(나갈 본문을 눈으로 보는 것이 목적이다). 그런데 그날이 이미 나간 날이면(발송 장부가
있으면) 같은 이름에 쓰는 순간 **실제로 나간 HTML이 덮인다** — 그 뒤 `/report/resend`가 받은 사람이 본 것과 다른 숫자를
보낸다. 그래서 그때만 `<시나리오>-<기준일>.preview.html`로 쓴다. 보내는 실행(`--force`)은 원래 이름에 쓴다 — 새로
보낸 것이 그날의 HTML이 된다(4단계 사내 검증의 보완 제안).

## 제목에 발송일이 들어간다

매일 같은 제목이면 받는 쪽 메일함에서 어제 것과 구분이 안 되고, 검색도 안 된다. 받는 사람은 메일이 온 날로 찾으므로 제목 날짜는
기준일(리포트가 다루는 날)이 아니라 **발송일**, 곧 기준일 다음 평일이다 — 기준일 12-01(화)이면 `[운영리포트] 일일 알람 리포트 2026-12-02(수)`,
금요일 기준일이면 다음 월요일. 빼는 요일은 시나리오의 `window.exclude_weekdays`를 따른다.

발송일은 시계(돌린 날)가 아니라 기준일에서 센다 — 재발송·지연 실행·실패 알림·테스트 메일이 같은 기준일에 같은 제목을 붙여야 한다. 파일 이름과 발송
장부의 키는 기준일 그대로다(그날 파일을 찾는 열쇠다).
"""
from dataclasses import dataclass
from pathlib import Path

from src.config.schema_report import ReportScenario
from src.domain.base import Clock
from src.domain.mail import MAYBE_SENT, MailPort, MailResult
from src.report import ledger
from src.report.facts import Facts
from src.report.window import WEEKDAY_LABEL, ReportWindow, next_business_day


@dataclass(frozen=True)
class Published:
    """발행 한 번의 결과. **실패도 결과다.**"""
    path: Path | None
    # 메일을 조립했다면 config의 접두사가 붙은 **실제로 나간 제목**, 안 했다면
    # (`--no-mail`) 접두사 없는 것. 접두사는 메일 설정의 것이라 포트가 붙인다.
    subject: str
    write_error: str | None = None
    mail: MailResult | None = None
    preview: dict | None = None          # --dry-run일 때 나갈 요청
    kept_sent: Path | None = None        # 장부가 있어 덮지 않고 남겨 둔, 실제로 나간 HTML
    already: bool = False                # 다른 실행이 먼저 잡았다 — 파일도 메일도 안 냈다
    ledger_error: str | None = None      # 장부를 못 잡아 안 보냈거나, 보낸 결과를 못 적었다

    @property
    def failed(self) -> bool:
        return bool(self.write_error or self.ledger_error) or (self.mail is not None
                                                               and self.mail.status == "error")

    def describe(self) -> list[str]:
        if self.already:
            return ["다른 실행이 먼저 잡았다 — 파일도 메일도 내지 않았다"]
        lines = []
        if self.write_error:
            lines.append(f"파일을 쓰지 못했다 — {self.write_error}")
        elif self.path:
            lines.append(f"파일: {self.path}")
        if self.kept_sent is not None:
            lines.append(f"그날 장부가 있어 보낸 HTML({self.kept_sent.name})은 덮지 않았다 — resend는 그것을 보낸다")
        if self.preview is not None:
            lines.append(f"보내지 않았다(dry-run) — 수신자 "
                         f"{', '.join(self.preview['recipients'])}")
        elif self.mail is not None:
            if self.mail.status == "sent":
                lines.append(f"메일 발송: {', '.join(self.mail.recipients)}")
            elif self.mail.status == "skipped":
                lines.append(f"메일 건너뜀 — {self.mail.reason or 'mail.enabled=false'}")
            else:
                lines.append(f"메일 실패 — {self.mail.error}")
        if self.ledger_error:
            lines.append(self.ledger_error)
        return lines


def why_not_send(facts: Facts) -> str | None:
    """보내면 안 될 만큼 못 읽었으면 그 이유. 0으로 가득 찬 리포트는 "알람이 없었다"로 읽힌다 — 안 가는 것보다 나쁘다.

    설정으로 뺀 법인(skipped)은 어느 쪽으로도 안 센다. 세면 뺀 법인이 많을수록 못 읽은 비율이 묽어진다.
    """
    read, unread = len(facts.ok_sites), sum(site.status == "error" for site in facts.sites)
    if read and unread * 2 < read + unread:
        return None
    if not unread:
        return "읽을 법인이 없다(전부 설정에서 빠져 있다) — 빈 리포트를 보내지 않는다"
    return f"법인 {read + unread}곳 중 {unread}곳을 못 읽었다(절반 이상) — 리포트를 만들지도 보내지도 않는다"


async def deliver(mail: MailPort, subject: str, body: str, *, clock: Clock) -> MailResult:
    """한 통 보낸다. 어댑터가 계약을 어기고 던져도 값으로 돌아온다 — 어디서 던졌는지 모르므로 **나갔을 수 있다**."""
    try:
        return await mail.send(subject, body)
    except Exception as exc:                                       # noqa: BLE001
        return MailResult(status="error", maybe_sent=True, sent_at=clock(), recipients=[], subject=subject,
                          error=f"{type(exc).__name__}: {exc} — {MAYBE_SENT}")


def outcome_of(result: MailResult) -> str:
    """장부에 적을 결과(`ledger.settle`)."""
    return "sent" if result.status == "sent" else "unknown" if result.maybe_sent else "not_sent"


# 결과를 장부에 못 적었을 때 — 장부는 claimed로 남아 다음 실행이 안 보낸다. 무엇을 할지는 나갔는지에 달렸다.
UNRECORDED = {"sent": "메일은 나갔는데 장부를 못 썼다",
              "unknown": "메일이 나갔는지 모르는데 장부에도 못 적었다",
              "not_sent": "메일은 안 나갔는데 장부를 못 지웠다(다시 보내려면 force)"}


def subject_for(scenario: ReportScenario, window: ReportWindow) -> str:
    """제목은 **기준일(어제)**에서 센다 — 돌린 날이 아니다. 돌린 날로 세면 재실행·지연 실행에서 같은 데이터가 다른 제목으로 두 번 간다."""
    return subject_for_day(scenario, window.yesterday)


def subject_for_day(scenario: ReportScenario, day) -> str:
    """기준일 하나로 — 제목 날짜는 그 다음 평일인 발송일이다. 재발송(`report/resend`)·실패 알림·테스트 메일이 이것만 불러 그날 파일에 원래와 **같은 제목**을
    붙인다."""
    sent = next_business_day(day, excluded=scenario.window.excluded())
    return f"{scenario.title} {sent.isoformat()}({WEEKDAY_LABEL[sent.weekday()]})"


def output_path(directory: Path, scenario_name: str, window: ReportWindow) -> Path:
    """`output/daily-alarm-2026-09-04.html`.

    기준일을 파일 이름에 넣는 이유: 매일 덮어쓰면 "어제 리포트를 다시 보고 싶다"가
    불가능해진다. 정렬도 날짜순으로 맞는다.
    """
    return report_path(directory, scenario_name, window.yesterday)


def report_path(directory: Path, scenario_name: str, day) -> Path:
    """기준일 하나로 — 재발송이 그날 파일을 같은 규칙으로 찾는다."""
    return directory / f"{scenario_name}-{day.isoformat()}.html"


def preview_path(directory: Path, scenario_name: str, day) -> Path:
    return directory / f"{scenario_name}-{day.isoformat()}.preview.html"


def _already_sent(output_dir: Path, scenario_name: str, day) -> bool:
    try:
        return ledger.exists(output_dir, scenario_name, day)
    except OSError:
        # 모르면 덮지 않는 쪽 — 따로 쓴 미리보기는 지우면 그만이지만, 덮인 보낸 HTML은 되돌릴 수 없다.
        return True


async def publish(html: str, *, scenario: ReportScenario, scenario_name: str,
                  window: ReportWindow, output_dir: Path, mail: MailPort | None,
                  clock: Clock, dry_run: bool = False, force: bool = False,
                  trigger: str = "manual", job_id: str | None = None) -> Published:
    """장부를 잡고, 파일을 쓰고, 메일을 보내고, 결과를 장부에 적는다. **이 순서는 바뀌지 않는다.**

    무raise: 디스크가 가득 차도, 게이트웨이가 죽어도 예외를 올리지 않는다. 스케줄러가
    예외를 받으면 그 잡을 조용히 스케줄에서 뺄 수 있고, 그러면 리포트가 안 나가는
    것을 아무도 모르게 된다.
    """
    subject = subject_for(scenario, window)
    if mail is not None:
        subject = mail.full_subject(subject)
    sending = mail is not None and not dry_run and bool(mail.recipients)
    claim, ledger_error = None, None
    if sending:
        claim = ledger.claim(output_dir, ledger.SentRecord(
            scenario=scenario_name, day=window.yesterday, sent_at=clock(), subject=subject,
            recipients=len(mail.recipients), trigger=trigger, job_id=job_id), force=force)
        if isinstance(claim, ledger.Refused):
            if claim.problem is None:
                return Published(path=None, subject=subject, already=True)
            ledger_error = f"장부를 못 써서 메일을 안 보냈다 — {claim.problem}"

    path: Path | None = output_path(output_dir, scenario_name, window)
    kept_sent: Path | None = None
    if (mail is None or dry_run or ledger_error) and _already_sent(output_dir, scenario_name, window.yesterday):
        kept_sent, path = path, preview_path(output_dir, scenario_name, window.yesterday)
    write_error: str | None = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(html, encoding="utf-8")
    except (OSError, ValueError) as exc:                           # ValueError — UTF-8로 못 쓰는 글자. 던지면 잡은 장부가 남는다
        write_error, path = f"{type(exc).__name__}: {exc}", None

    if mail is None or ledger_error:
        return Published(path=path, subject=subject, write_error=write_error, kept_sent=kept_sent,
                         ledger_error=ledger_error)
    if dry_run:
        return Published(path=path, subject=subject, write_error=write_error,
                         preview=mail.preview(subject, html), kept_sent=kept_sent)

    result = await deliver(mail, subject, html, clock=clock)
    if claim is not None:
        outcome = outcome_of(result)
        problem = ledger.settle(claim, outcome, at=result.sent_at)
        ledger_error = f"{UNRECORDED[outcome]} — {problem}" if problem else None
    return Published(path=path, subject=subject, write_error=write_error, mail=result, ledger_error=ledger_error)
