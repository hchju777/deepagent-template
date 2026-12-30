"""스케줄러가 5분마다 찾는 것 — **끝나지 않아서** 실패 알림이 못 가는 날. 여기는 찾기만 한다(알리는 것은 `scheduler.py`).

실패 알림은 예약 실행이 실패로 **끝나야** 간다. 보내는 중에 앱째 죽었거나, 사람이 터미널에서 돌린 실행이 보내다 죽었거나, 슬롯을
통째로 건너뛰었으면 끝나는 실행이 없다. 그래서 결과가 아니라 장부를 본다:

- `stuck` — 15분 넘게 `claimed`인 장부. 발송은 길어야 몇 분이라 그 뒤로도 그대로면 보내던 쪽이 죽은 것이다.
- `missing` — cron 슬롯 뒤 40분이 지나도 장부가 없는 날. 리포트 상한이 30분이라 그 안에 끝난 것은 장부가 있거나 실패 알림이 갔다.
"""
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

from src.presentation.api.sent import report_day, today_slot
from src.report import ledger

EVERY_S = 300.0
STUCK_AFTER = timedelta(minutes=15)
MISSING_AFTER = timedelta(minutes=40)


@dataclass(frozen=True)
class Trouble:
    kind: str                                  # stuck | missing
    name: str
    day: date                                  # 기준일
    record: ledger.SentRecord | None = None    # stuck일 때 — 그 장부
    slot: datetime | None = None               # missing일 때 — 지나간 슬롯


def find(output_dir: Path, scenarios: dict, now: datetime) -> list[Trouble]:
    """`scenarios`는 켜져 있는 것만. stuck은 config에서 빠진 시나리오의 장부도 본다 — 나갔는지 모르는 메일은 그래도 있다."""
    found = [Trouble("stuck", record.scenario, record.day, record=record) for record in ledger.records(output_dir)
             if record.state == "claimed" and now - _aware(record.sent_at, now) > STUCK_AFTER]
    # 40분 전의 "오늘"을 본다 — 자정 직전 슬롯은 날이 바뀐 뒤에야 40분이 지난다.
    then = now - MISSING_AFTER
    for name, scenario in scenarios.items():
        slot = today_slot(scenario.schedule, then)
        if slot is None or slot > then:
            continue
        day = report_day(scenario, slot.date())
        if not ledger.exists(output_dir, name, day):
            found.append(Trouble("missing", name, day, slot=slot))
    return found


def _aware(at: datetime, now: datetime) -> datetime:
    return at if at.tzinfo else at.replace(tzinfo=now.tzinfo)
