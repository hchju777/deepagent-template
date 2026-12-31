"""도구로 읽을 때의 상한 — 바깥의 에이전트가 도구 서버를 거쳐 대상을 읽을 때만 쓴다.

순찰·조사·리포트에는 안 준다. 그쪽은 무엇을 얼마나 읽을지 우리 코드와 config가 정하지만, 도구는 부르는 쪽이 정한다 — 큰 키 하나, 드문 패턴 하나가
대상과 서버를 붙잡을 수 있다. 사이트를 가로질러 하나인 까닭: 대상이 아니라 서버가 감당할 양이 정한다.

전부 1 이상이거나 0보다 크다. 0으로 "끈다"를 적을 수 있으면 Mongo의 시간 제한처럼 0이 무제한인 자리에서 상한이 조용히 사라진다.
"""
from pydantic import Field

from src.domain.base import StrictModel
from src.domain.ports import MAX_FIND_LIMIT


class ToolLimits(StrictModel):
    # ── 서버가 쥐는 것 — 부름 하나·사이트 하나를 본다 ──
    call_seconds: float = Field(default=50, gt=0)
    result_bytes: int = Field(default=1_000_000, ge=1)
    per_site: int = Field(default=2, ge=1)
    kafka_per_site: int = Field(default=1, ge=1)
    code_parallel: int = Field(default=2, ge=1)
    # ── 어댑터가 지키는 것 ──
    redis_value_bytes: int = Field(default=1_000_000, ge=1)      # 문자열은 값의 바이트, 나머지 타입은 Redis가 그 키에 쓰는 메모리
    redis_scan_rounds: int = Field(default=100, ge=1)
    redis_scan_seconds: float = Field(default=5, gt=0)
    mongo_rows: int = Field(default=200, ge=1, le=MAX_FIND_LIMIT)
    mongo_seconds: float = Field(default=10, gt=0)
    kafka_messages: int = Field(default=50, ge=1)
    kafka_bytes: int = Field(default=5_000_000, ge=1)
    kafka_seconds: float = Field(default=20, gt=0)               # 접속부터 닫기까지 `tail` 한 번 전체
