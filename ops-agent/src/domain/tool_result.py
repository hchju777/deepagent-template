"""도구 하나를 부른 답 — 바깥의 에이전트가 받는 것 그대로다.

`ProbeResult`와 따로 두는 까닭: 그쪽은 우리 안에서 도는 증거라 `source`와 `error`에 접속 주소가 든다. 이것은 밖으로 나간다 — 무엇을 담아도 되는지를
문(`toolkit/door.py`) 한 곳이 정한다.
"""
from datetime import datetime
from typing import Any, Literal

from pydantic import model_validator

from src.domain.base import StrictModel
from src.domain.envelope import ErrorCode


class ToolResult(StrictModel):
    status: Literal["ok", "error"]
    error_code: ErrorCode | None = None
    error: str | None = None
    site: str
    source: str                            # 무엇을 물었나 — action과 인자. 어느 주소에서 읽었는지는 안 적는다
    observed_at: datetime
    complete: bool                         # 다 봤나. 실패면 False다 — True면 부른 쪽이 "없다"로 읽는다
    truncated_reason: str | None = None
    next_step: str | None = None           # 부른 쪽이 다음에 할 일 한 줄. 전부 읽은 성공이면 None
    data: Any = None

    @model_validator(mode="after")
    def _status_and_rest_must_agree(self):
        if self.status == "error" and not (self.error and self.error_code):
            raise ValueError("status=error면 error와 error_code가 필요하다")
        if self.status == "error" and self.complete:
            raise ValueError("status=error면 complete=False다")
        if self.status == "ok" and (self.error or self.error_code):
            raise ValueError("status=ok면 error와 error_code가 없어야 한다")
        if self.status == "ok" and self.complete == bool(self.truncated_reason):
            raise ValueError("complete와 truncated_reason이 안 맞는다")
        return self
