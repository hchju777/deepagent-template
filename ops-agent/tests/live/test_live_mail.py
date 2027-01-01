"""**실제로 메일을 보내는** 테스트 — 사내에서 일부러 부를 때만 돈다.

```powershell
.venv\\Scripts\\python.exe -m pytest tests/live -m live_mail -v -s
```

기본 실행에서 빠지는 이유가 다른 live 테스트와 다르다. 여기는 **사람의 받은편지함에
흔적이 남는다.** 실수로 도는 테스트가 운영 배포 목록에 메일을 뿌리면 그 테스트는
곧 삭제된다.

오프라인 테스트(`tests/infrastructure/test_mail_agent.py`)가 잠그는 것은 **우리가 무엇을 보내고 답을 어떻게 읽는가**다.
여기서만 알 수 있는 것:

1. Agent가 실제로 받아 주는가 (주소·헤더·TLS)
2. **메일이 실제로 도착하는가** — 이건 사람만 확인할 수 있다. 완료 응답이 도착을 뜻하지 않는다(수신자를 쉼표로 이으면 완료라고 답하고
   아무도 못 받는다)
3. 특수문자가 든 본문이 받은 편지함에서 그대로 보이는가 — 상대가 우리 text를 JS로 평가한다
"""
import os
from datetime import datetime
from pathlib import Path

import pytest

from src.config.loader import ConfigError, load_app_config
from src.infrastructure.mail_factory import build_mail
from src.infrastructure.tls import tls_problems

pytestmark = pytest.mark.live_mail

CONFIG_ROOT = Path(os.environ.get("OPS_CONFIG_ROOT", "config"))


@pytest.fixture(scope="module")
def mail_config():
    from dotenv import load_dotenv
    load_dotenv()
    try:
        app = load_app_config(CONFIG_ROOT, env=os.environ)
    except (ConfigError, FileNotFoundError) as exc:
        pytest.skip(f"{CONFIG_ROOT}/app.json을 읽을 수 없다 — {exc}")
    if not app.mail.enabled:
        pytest.skip("app.json의 mail.enabled가 false다")
    problems = tls_problems(app.mail.tls)
    if problems:
        pytest.skip(f"TLS 설정 문제 — {problems[0]}")
    print(f"\n  {app.mail.describe()}")
    for address in app.mail.recipients:
        print(f"    → {address}")
    return app.mail


@pytest.fixture(scope="module")
def sender(mail_config):
    return build_mail(mail_config, clock=lambda: datetime.now().astimezone(), warn=print)


async def test_Agent가_받아_준다(sender, mail_config):
    result = await sender.send(sender.full_subject("발송 경로 확인"),
                               "운영 모니터링 에이전트의 발송 경로 확인용 메일입니다.\n"
                               "이 메일을 받으셨다면 Agent API 연결이 정상입니다.")
    print(f"\n  Agent 응답: {result.response}")
    assert result.status == "sent", result.error
    assert result.recipients == list(mail_config.recipients)


async def test_특수문자_본문(sender, mail_config):
    """받은 메일에서 사람이 볼 것: 아래 네 줄이 글자 그대로이고, 제목이 끝까지 있고, 수신자가 config 그대로인가."""
    result = await sender.send(
        sender.full_subject("특수문자 확인 \" ' \\ 끝"),
        "따옴표 \" ' ` 와 역슬래시 \\ \\n\n"
        "꺾쇠 <b>굵게 보이면 안 됩니다</b> & 앰퍼샌드\n"
        "${x} {{y}} 😀\n"
        "to : should-not-receive@example.com")
    print(f"\n  Agent 응답: {result.response}")
    assert result.status == "sent", result.error
    assert result.recipients == list(mail_config.recipients)
