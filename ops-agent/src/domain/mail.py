"""메일 발송 포트 — 보고서를 사람에게 보내는 유일한 표면.

## 왜 실패가 값인가 (2단계 규율 ③)

메일이 안 나갔다고 조사 결과가 사라져서는 안 된다. 보고서 파일은 이미 쓰였고,
발송은 그 뒤의 일이다. 여기서 raise하면 케이스 종결 경로가 죽고, 케이스는
`investigating`으로 남는다 — **메일 서버 장애가 조사 시스템을 멈추는** 형태다.

## 왜 send가 subject와 body를 따로 받는가

사내 Agent API는 수신자·제목·본문을 JSON 문자열 하나로 받지만, **그 직렬화는 어댑터의
몫**이다. 포트가 이미 합쳐진 문자열을 받으면 호출부마다 다른 형식으로 합치게 되고,
그러면 "본문이 수신자를 바꿀 수 없다"를 한 곳에서 보장할 수 없다.
"""
from abc import ABC, abstractmethod
from datetime import datetime
from typing import Any, Literal

from pydantic import model_validator

from src.domain.base import StrictModel


# 나갔는지 모르는 실패의 사유에 붙는 말. 코드는 `MailResult.maybe_sent`로 가른다 — 이 말은 사람과, 결과를 값으로 못 받는 쪽(`mail send`를 하위
# 프로세스로 띄우는 API)이 stderr에서 읽는다.
MAYBE_SENT = "메일이 나갔을 수 있다. 받은 편지함 확인"


class MailResult(StrictModel):
    """한 번 보낸 결과. 성공·실패·건너뜀이 이 한 타입이다."""

    status: Literal["sent", "skipped", "error"]
    sent_at: datetime
    recipients: list[str]        # **실제로** 보낸 대상 (config에서 온 것)
    subject: str
    error: str | None = None
    # 실패했지만 **나갔을 수 있는가**. False면 안 나간 것이 확실하다 — 발송 장부를 지워 다시 보내게 할지가 여기 달렸다.
    maybe_sent: bool = False
    # Agent가 한 답. 완료 응답이 도착을 보장하지 않으므로 남긴다 — 못 받았다는 말이 나오면 여기서부터 찾는다.
    response: Any = None
    reason: str | None = None    # skipped일 때 왜 건너뛰었는가

    @model_validator(mode="after")
    def _status_and_cause_must_agree(self):
        if self.status == "error" and not self.error:
            raise ValueError("status=error면 error 원인이 필요하다")
        if self.status == "skipped" and not self.reason:
            raise ValueError("status=skipped면 reason이 필요하다")
        if self.status == "sent" and self.error:
            raise ValueError("status=sent면 error가 없어야 한다")
        if self.maybe_sent and self.status != "error":
            raise ValueError("maybe_sent는 실패(status=error)에만 붙는다")
        return self


class MailPort(ABC):
    """**이 표면이 전부다.**"""

    @abstractmethod
    async def send(self, subject: str, body: str) -> MailResult:
        """수신자는 **인자가 아니다** — config가 정한다.

        인자로 받으면 호출부가 정할 수 있게 되고, 그 호출부에는 LLM이 만든
        문자열이 흘러든다. 수신자를 바꿀 수 있는 경로를 애초에 만들지 않는다.
        """

    @property
    @abstractmethod
    def recipients(self) -> list[str]:
        """지금 보내면 갈 대상. **꺼져 있으면 비어 있다**(`send`가 skipped를 낸다) — 발행은 이것으로 보내는 실행인지 안다."""

    @abstractmethod
    def full_subject(self, key: str) -> str:
        """config의 접두사를 붙인 최종 제목. **발행 경로가 접두사를 직접 붙이지
        않게** 하기 위해 포트에 있다 — 직접 붙이면 경로마다 접두사가 달라진다."""

    @abstractmethod
    def preview(self, subject: str, body: str) -> dict:
        """보내지 않고 **나갈 요청**만 돌려준다(`--dry-run`).

        포트에 있는 이유: 발행 경로가 `hasattr`로 구현을 넘겨다보면, 그 분기를 안
        타는 대역이 생겼을 때 dry-run이 조용히 아무것도 안 보여 준다.
        **키는 담지 않는다.**
        """

    @abstractmethod
    def describe(self) -> str:
        """사람이 읽을 한 줄 — 비밀값은 담지 않는다."""
