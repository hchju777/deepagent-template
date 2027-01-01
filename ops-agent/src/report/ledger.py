"""발송 장부 — 그 기준일 리포트를 **누가 보냈는가, 보내는 중인가**. `output/sent/<시나리오>-<기준일>.json` 한 파일이 한 번이다.

## 왜 필요한가

스케줄·Swagger·CLI 세 곳에서 같은 리포트를 돌릴 수 있다. 장부가 없으면 "08:00에 나갔는데 사람이 9시에 Swagger에서 또
누름"이 메일 두 통이 되고, 받는 쪽은 어느 것이 맞는지 모른다. 그래서 있으면 안 보낸다.

## 왜 보내기 **전에** 쓰는가

보낸 뒤에 쓰면 집계·LLM이 도는 몇 분 동안 들어온 다른 실행이 장부를 못 보고, 보내다 죽으면 아무 기록이 없다 — 둘 다 두 통이 된다.
그래서 보내기 직전에 **잡고**(`claim` — `open("x")`라 여럿이 와도 하나만 성공한다) 결과대로 적는다(`settle`):

| 상태 | 뜻 |
|---|---|
| `claimed` | 보내는 중. 15분이 지나도 그대로면 보내다 죽은 것이다 — 스케줄러가 알리고 `unknown`으로 바꾼다 |
| `sent` | 나갔다 |
| `unknown` | 나갔는지 모른다. 상대에 중복 제거가 없어 코드가 다시 보내지 않는다 — 사람이 받은 편지함을 보고 정한다 |

확실히 안 나갔으면 장부를 지운다. 그래야 고치고 바로 다시 돌릴 수 있다.

## 왜 날짜가 기준일인가

돌린 날이 아니라 리포트가 다루는 날(어제)이다 — HTML 파일 이름(`<시나리오>-<기준일>.html`)과 같아야 재발송이 그날
파일을 바로 찾는다. 월요일에 도는 리포트의 기준일은 금요일이다.

## 왜 파일인가

replica 하나, output 폴더 하나다. 리포트 파일 옆에 두면 사람이 열어 볼 수 있고, 보관 정리(4단계)가 같은 규칙으로 지운다.

**장부가 깨져 있어도 "있음"이다** — 읽을 수 없다고 없는 것으로 치면, 깨진 장부 하나가 메일 두 통이 된다. 덮으려면 `--force`.
"""
import json
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Literal

from src.domain.base import StrictModel

SENT_DIR = "sent"


class SentRecord(StrictModel):
    scenario: str
    day: date                      # 기준일
    sent_at: datetime              # claimed면 잡은 시각
    subject: str
    recipients: int                # 수 — 주소는 config에 있다
    trigger: Literal["schedule", "manual"]
    job_id: str | None = None      # 작업 실행기가 띄웠을 때만(사람이 CLI를 직접 치면 없다)
    # 이 칸이 없는 옛 장부는 발송에 성공한 뒤에만 쓰였다.
    state: Literal["claimed", "sent", "unknown"] = "sent"


@dataclass(frozen=True)
class Claim:
    """잡은 자리. 보낸 뒤 `settle`에 그대로 넘긴다."""
    output_dir: Path
    record: SentRecord
    written: bytes                 # 잡으며 적은 것 — 아직 내 자리인지 이것으로 안다
    before: bytes | None           # `force`가 덮은 원래 장부


@dataclass(frozen=True)
class Refused:
    """못 잡았다 — 보내면 안 된다. `problem`이 없으면 이미 장부가 있는 것이다."""
    problem: str | None = None


def path_for(output_dir: Path, scenario: str, day: date) -> Path:
    return output_dir / SENT_DIR / f"{scenario}-{day.isoformat()}.json"


def exists(output_dir: Path, scenario: str, day: date) -> bool:
    return path_for(output_dir, scenario, day).is_file()


def read(output_dir: Path, scenario: str, day: date) -> tuple[SentRecord | None, str | None]:
    """(장부, 문제). 없으면 (None, None), 깨졌으면 (None, 이유) — 깨진 것도 `exists`는 참이다."""
    return _load(path_for(output_dir, scenario, day))


def _load(path: Path) -> tuple[SentRecord | None, str | None]:
    if not path.is_file():
        return None, None
    try:
        return SentRecord.model_validate_json(path.read_text(encoding="utf-8")), None
    except Exception as exc:                                       # noqa: BLE001
        return None, f"장부를 읽을 수 없다 — {path.name}: {type(exc).__name__}: {exc}"


def explain(record: SentRecord | None) -> str:
    """장부가 있어 안 보낼 때 사람에게 할 말 — 상태마다 할 일이 다르다. None은 깨진 장부다."""
    if record is None:
        return "장부를 읽을 수 없다 — 보냈는지 모른다. 받은 편지함 먼저 확인"
    if record.state == "claimed":
        return (f"보내는 중이다(claimed, {record.sent_at:%m-%d %H:%M}부터) — 15분이 지났으면 보내다 죽은 것이다. "
                f"받은 편지함 먼저 확인")
    if record.state == "unknown":
        return "나갔는지 모른다(unknown) — 받은 편지함 먼저 확인"
    return "이미 보냈다(sent)"


def claim(output_dir: Path, record: SentRecord, *, force: bool = False) -> Claim | Refused:
    """보내기 직전에 그날을 잡는다. **던지지 않는다.**

    `force`는 지금 있는 장부를 덮고 원래 것을 쥐고 있는다. 장부가 없으면 `force`도 `open("x")`로 잡는다 — 사람이 덮겠다고 한 것은 본
    장부이지, 그 사이 다른 실행이 보내기 시작한 것이 아니다.
    """
    path = path_for(output_dir, record.scenario, record.day)
    record = record.model_copy(update={"state": "claimed"})
    raw, before = _bytes(record), None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        # 폴더 자리에 파일이 있으면 이것도 FileExistsError다 — 아래의 "이미 잡혔다"와 섞이면 아무도 안 보내고 아무도 모른다.
        return Refused(f"{type(exc).__name__}: {exc}")
    try:
        if force and path.is_file():
            before = path.read_bytes()
            _swap(path, raw)
        else:
            _create(path, raw)
    except FileExistsError:
        return Refused()
    except OSError as exc:
        return Refused(f"{type(exc).__name__}: {exc}")
    return Claim(output_dir=output_dir, record=record, written=raw, before=before)


def settle(claim: Claim, outcome: Literal["sent", "unknown", "not_sent"], *, at: datetime) -> str | None:
    """보낸 결과를 적는다. **던지지 않는다** — 못 적으면 이유를 돌려주고, 장부는 claimed로 남는다(안 보내는 쪽).

    장부가 내가 잡은 그대로가 아니면 `--force`가 그 사이 넘겨받은 것이다. 그때는 **나갔다**는 사실만 적는다 — 지우거나 모름으로 바꾸면 지금
    보내는 쪽의 자리가 사라진다.
    """
    path = path_for(claim.output_dir, claim.record.scenario, claim.record.day)
    try:
        current = path.read_bytes() if path.is_file() else None
        if outcome != "sent" and current not in (None, claim.written):
            return None
        if outcome != "not_sent":
            path.parent.mkdir(parents=True, exist_ok=True)
            _swap(path, _bytes(claim.record.model_copy(update={"state": outcome, "sent_at": at})))
        elif claim.before is not None:
            _swap(path, claim.before)
        else:
            path.unlink(missing_ok=True)
    except OSError as exc:
        return f"{type(exc).__name__}: {exc}"
    return None


def mark_unknown(output_dir: Path, seen: SentRecord) -> str | None:
    """사람에게 알린 claimed를 unknown으로 — 알리는 사이에 바뀌었으면(결과가 적혔으면) 그대로 둔다."""
    current, _ = read(output_dir, seen.scenario, seen.day)
    if current != seen:
        return None
    return write(output_dir, seen.model_copy(update={"state": "unknown"}))


def write(output_dir: Path, record: SentRecord) -> str | None:
    """**던지지 않는다** — 못 쓰면 이유를 돌려준다."""
    path = path_for(output_dir, record.scenario, record.day)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        _swap(path, _bytes(record))
    except OSError as exc:
        return f"{type(exc).__name__}: {exc}"
    return None


def _bytes(record: SentRecord) -> bytes:
    return record.model_dump_json(indent=2).encode("utf-8")


def _swap(path: Path, raw: bytes) -> None:
    """임시 파일에 쓰고 바꿔 끼운다 — 반쯤 쓴 장부가 남지 않게."""
    temp = path.with_name(path.name + ".tmp")
    temp.write_bytes(raw)
    temp.replace(path)


def _create(path: Path, raw: bytes) -> None:
    """**없을 때만** 만든다(있으면 FileExistsError). 만들고 못 썼으면 지운다 — 빈 장부도 "있음"이라 그날을 통째로 막는다."""
    handle = open(path, "xb")
    try:
        with handle:
            handle.write(raw)
    except OSError:
        path.unlink(missing_ok=True)                # 닫은 뒤에 — Windows는 열린 파일을 못 지운다
        raise


def records(output_dir: Path) -> list[SentRecord]:
    """읽히는 장부 전부 — 순서는 이름순."""
    return [record for _, record, _ in _loaded(output_dir / SENT_DIR) if record is not None]


def _loaded(directory: Path):
    for path in sorted(directory.glob("*.json")):
        yield path, *_load(path)


def all_records(output_dir: Path) -> list[dict]:
    """장부 전부 — 기준일 최근 순. 깨진 것도 이름과 이유로 보인다."""
    directory = output_dir / SENT_DIR
    if not directory.is_dir():
        return []
    rows = []
    for path, record, problem in _loaded(directory):
        if record is not None:
            rows.append(json.loads(record.model_dump_json()))
        else:
            rows.append({"file": path.name, "problem": problem})
    return sorted(rows, key=lambda row: (row.get("day") or "", row.get("scenario") or row.get("file", "")),
                  reverse=True)
