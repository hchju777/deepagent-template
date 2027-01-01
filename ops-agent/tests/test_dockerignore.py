"""이미지에 들어가면 안 되는 것 — `.dockerignore`는 지워져도 빌드가 성공하므로 아무도 모른다.

`COPY . /`는 폴더를 통째로 담는다. 비밀(`.env`)과 히스토리(`.git`)가 레이어에 한 번 들어가면 나중 레이어에서 지워도 남는다.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KEEP_OUT = {".env", ".env.*", ".git", ".venv", ".vscode", ".claude", ".pytest_cache", "**/__pycache__", "output"}


def test_비밀과_산출물은_이미지에_안_들어간다():
    lines = (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()
    rules = [line for line in lines if line.strip() and not line.startswith("#")]
    assert KEEP_OUT <= set(rules)
    # 되살리는 규칙은 뒤에 오면 이긴다. 줄 끝 주석은 Docker가 패턴의 일부로 읽는다.
    assert not [rule for rule in rules if rule.startswith("!") or "#" in rule or rule != rule.strip()]
