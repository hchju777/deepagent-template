"""메일 발송 설정.

수신자·Agent 주소는 **비밀이 아니므로 config에 적는다.** `.env`에 넣으면
"이 배치가 누구에게 보내는가"를 git에서 볼 수 없고, 그건 감사 대상이다.
`.env`에는 API 키와, 보낸 사람으로 표시되는 개인 주소(`user_email`)가 간다.
"""
import re

from pydantic import SecretStr, ValidationInfo, field_validator, model_validator

from src.config.schema_llm import TlsConfig
from src.domain.base import StrictModel

# 완전한 RFC 검증은 하지 않는다 — 정규식으로 이메일을 완벽히 가리려는 시도는
# 거의 항상 정상 주소를 거부하는 쪽으로 틀린다. 여기서 막으려는 것은
# **오타로 인한 조용한 미발송**과 **줄바꿈을 이용한 주입**이다.
_OBVIOUSLY_BAD = re.compile(r"[\s,;<>]")


class MailConfig(StrictModel):
    enabled: bool = False
    recipients: list[str] = []
    # 스케줄 실행이 실패하면 짧은 알림 한 통이 가는 곳(`src/presentation/api/notify.py`). 비면 알리지 않는다 — recipients로
    # 대신 채우지 않는다: 리포트 수신자(현장)와 실패를 고칠 사람(운영)은 다를 수 있고, 같다면 config에 같은 값을 적는다.
    notify_to: list[str] = []
    api_base: str = ""
    agent_id: str = ""
    # `${MAIL_CLIENT_KEY}`·`${MAIL_PASS_KEY}`로 참조한다. 어댑터가 os.environ을 몰래 읽으면
    # config만 봐서는 무엇이 필요한지 알 수 없고, **기동 검증이 빈 키를 미리
    # 말해 줄 수 없다** — 그러면 첫 발송에서야 401로 드러난다.
    # ⚠ LLM 설정과 이름이 같지만 **가는 헤더가 반대다**(저쪽은 pass_key가 client 헤더) — `auth_headers`.
    client_key: SecretStr | None = None
    pass_key: SecretStr | None = None
    # Agent를 만든 사람의 주소 — 받는 쪽에 보낸 사람으로 표시된다. 개인 주소라 `${MAIL_USER_EMAIL}`로 참조한다.
    user_email: str = ""
    subject_prefix: str = "[운영리포트]"
    # **전체** 상한(접속부터 마지막 조각까지). 첫 응답이 15초 걸린 적이 있다.
    timeout_s: float = 60.0
    # env의 `HTTP(S)_PROXY`를 따를지 — `false`면 **이 커넥션만** 프록시를 무시한다(LLM 설정과 같은 뜻).
    trust_env_proxy: bool = True
    # 본문 글자 상한(메일 ① — 리포트 HTML이 약 147000자인데 코드 상수 100000자에서 태그 중간에 잘렸다). 발송 API의 한도는 배치마다 다를 수 있어 config에 둔다.
    max_body_chars: int = 300_000
    tls: TlsConfig = TlsConfig()

    @field_validator("recipients", "notify_to")
    @classmethod
    def _addresses_are_sane(cls, v: list[str]) -> list[str]:
        for address in v:
            if not address or "@" not in address:
                raise ValueError(f"수신자가 이메일 주소로 보이지 않는다 — {address!r}")
            if _OBVIOUSLY_BAD.search(address):
                # Agent가 세미콜론으로 가르므로 구분자가 든 항목은 **적은 것과 다른 수신자**가 된다. 쉼표로 이은
                # 것은 더 나쁘다 — 완료라고 답하고 아무도 못 받는다(사내 확인).
                raise ValueError(
                    f"수신자에 공백·줄바꿈·구분자가 들어 있다 — {address!r}. "
                    f"여러 명은 리스트의 별도 항목으로 적어라")
        return v

    @field_validator("client_key", "pass_key", "user_email")
    @classmethod
    def _fits_in_headers(cls, v: SecretStr | str | None, info: ValidationInfo) -> SecretStr | str | None:
        """헤더에 못 싣는 값을 거부한다. 그대로 두면 첫 발송의 오류 글에 **키가 통째로** 찍힌다(`Illegal header value b'…'`).

        값은 메시지에 담지 않는다 — 어느 칸인지만 말한다.
        """
        value = (v.get_secret_value() if isinstance(v, SecretStr) else v) or ""
        if not (value.isascii() and value.isprintable() and value == value.strip()):
            raise ValueError(f"{info.field_name}에 HTTP 헤더로 못 싣는 글자가 있다 — 앞뒤 공백·줄바꿈이나 "
                             f"전각 문자가 같이 복사됐는지 확인하라")
        return v

    @field_validator("max_body_chars")
    @classmethod
    def _positive(cls, v: int) -> int:
        if v <= 0:
            raise ValueError(f"max_body_chars는 양수다 — {v}")
        return v

    @field_validator("api_base")
    @classmethod
    def _scheme(cls, v: str) -> str:
        if v and not v.startswith(("http://", "https://")):
            raise ValueError(f"api_base는 http(s)://로 시작해야 한다 — {v}")
        return v.rstrip("/")

    @model_validator(mode="after")
    def _enabled_needs_everything(self):
        # 켜 두고 반쯤 채우면 "보내는 줄 알았는데 안 갔다"가 된다.
        # 그 실패는 조용해서, 몇 주 뒤 "왜 메일이 안 오지"로 발견된다.
        if not self.enabled:
            return self
        missing = [name for name in ("recipients", "api_base", "agent_id", "client_key", "pass_key", "user_email")
                   if not getattr(self, name)]
        if missing:
            raise ValueError(f"mail.enabled=true인데 비어 있다 — {', '.join(missing)}")
        return self

    def auth_headers(self) -> dict[str, str]:
        """인증 헤더 셋. **조립은 여기 하나뿐이다**(`LlmConfig.gateway_headers`와 같은 이유)."""
        client = self.client_key.get_secret_value() if self.client_key else ""
        token = self.pass_key.get_secret_value() if self.pass_key else ""
        return {"x-generative-ai-client": client,
                "x-openapi-token": token if token.startswith("Bearer ") else f"Bearer {token}",
                "x-generative-ai-user-email": self.user_email}

    def describe(self) -> str:
        if not self.enabled:
            return "mail 꺼짐 (enabled=false)"
        tls = ("시스템 저장소" if self.tls.use_system_store
               else self.tls.ca_bundle or ("검증 켬" if self.tls.verify else "⚠ 검증 끔"))
        return (f"agent {self.agent_id} → {self.api_base} "
                f"[수신 {len(self.recipients)}명, TLS: {tls}]")
