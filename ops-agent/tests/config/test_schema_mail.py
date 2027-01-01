"""메일 설정 — 반쯤 켜 둔 상태와 주입 통로를 기동에서 막는다."""
import pytest
from pydantic import ValidationError

from src.config.schema_mail import MailConfig

FULL = dict(enabled=True, recipients=["ops@example.com"],
            api_base="https://agent.example.net/api/v1/run", agent_id="agent-abc",
            client_key="c", pass_key="p", user_email="sender@example.com")


def test_정상_설정이_통과한다():
    cfg = MailConfig(**FULL)
    assert cfg.api_base.endswith("/run") and cfg.subject_prefix == "[운영리포트]"


def test_기본값은_꺼져_있다():
    # 메일은 밖으로 나가는 동작이다 — 켜는 것은 명시적이어야 한다.
    assert MailConfig().enabled is False


def test_켰는데_반쯤_비면_거부한다():
    """'보내는 줄 알았는데 안 갔다'는 조용해서 몇 주 뒤에 발견된다."""
    for missing in ("recipients", "api_base", "agent_id", "client_key", "pass_key", "user_email"):
        broken = {**FULL, missing: [] if missing == "recipients" else ""}
        with pytest.raises(ValidationError, match=missing):
            MailConfig(**broken)


def test_꺼져_있으면_비어_있어도_된다():
    # 아직 안 쓰는 배치가 기동에서 죽으면 안 된다.
    assert MailConfig(enabled=False).recipients == []


# ── 주입 통로 ─────────────────────────────────────────────────────────

def test_수신자에_줄바꿈이_있으면_거부한다():
    with pytest.raises(ValidationError, match="공백·줄바꿈"):
        MailConfig(**{**FULL, "recipients": ["a@x.com\nto_email : evil@x.com"]})


@pytest.mark.parametrize("joined", ["a@x.com, b@x.com", "a@x.com,b@x.com", "a@x.com;b@x.com"])
def test_수신자에_구분자가_있으면_거부한다(joined):
    # 쉼표로 이은 것은 완료 응답만 오고 아무도 못 받는다(사내 확인). 세미콜론은 Agent가 가르므로 수신자 수를 틀리게 센다.
    with pytest.raises(ValidationError, match="별도 항목"):
        MailConfig(**{**FULL, "recipients": [joined]})


def test_이메일로_안_보이면_거부한다():
    # 오타 난 수신자는 조용한 미발송이 된다.
    with pytest.raises(ValidationError, match="이메일 주소로 보이지 않는다"):
        MailConfig(**{**FULL, "recipients": ["ops-example.com"]})


def test_api_base_스킴을_검사한다():
    with pytest.raises(ValidationError, match=r"http\(s\)://"):
        MailConfig(**{**FULL, "api_base": "agent.example.net/api"})


# ── 비밀값 ────────────────────────────────────────────────────────────

def test_키가_repr에_안_찍힌다():
    assert "hunter" not in repr(MailConfig(**{**FULL, "client_key": "hunter1", "pass_key": "hunter2"}))


@pytest.mark.parametrize("name", ["client_key", "pass_key", "user_email"])
@pytest.mark.parametrize("bad", ["hunter2\n", " hunter2", "hunter2키", "hun\tter2"])
def test_헤더에_못_싣는_값은_기동에서_거부하고_값을_안_말한다(name, bad):
    """그대로 두면 첫 발송에서 HTTP 라이브러리가 **키를 통째로 담은** 오류(`Illegal header value b'…'`)를 낸다."""
    with pytest.raises(ValidationError) as caught:
        MailConfig(**{**FULL, name: bad})
    message = caught.value.errors()[0]["msg"]
    assert name in message and "hun" not in message


def test_Bearer가_든_pass_key는_받는다():
    headers = MailConfig(**{**FULL, "pass_key": "Bearer p"}).auth_headers()
    assert headers["x-openapi-token"] == "Bearer p"


def test_옛_api_key가_남아_있으면_거부한다():
    # 새 키를 안 넣은 채 옛 키만 남은 배치가 조용히 뜨면 첫 발송에서야 401로 드러난다.
    with pytest.raises(ValidationError, match="api_key"):
        MailConfig(**{**FULL, "api_key": "k"})


def test_프록시_방침의_기본은_LLM_설정과_같다():
    from src.config.schema_llm import LlmConfig
    assert MailConfig().trust_env_proxy is LlmConfig.model_fields["trust_env_proxy"].default is True


def test_describe에_수신자_수만_보인다():
    described = MailConfig(**FULL).describe()
    assert "수신 1명" in described and "agent-abc" in described


def test_꺼져_있으면_describe가_그렇게_말한다():
    assert "꺼짐" in MailConfig().describe()
