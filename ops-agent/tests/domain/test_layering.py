"""의존 방향을 강제한다 — domain은 바깥 계층을 import하지 않고, **재료와 쓰는 쪽은 서로 import하지 않는다.**

```
presentation  →  application  →  domain  ←  infrastructure
```

화살표가 전부 domain을 향한다. 이게 지켜지면 도메인 테스트는 Redis도 Mongo도
LLM도 없이 돈다. 한 번 깨지면 되돌리기 어렵다 — domain이 infrastructure를
import하는 순간 그 아래 모든 테스트가 어댑터를 필요로 하게 되고, 그때는 이미
수십 개가 얽혀 있다.

참고로 원본 템플릿(`../src/`)은 `domain/envelope.py`가 `config.schema_app`에서
StrictModel을 가져와 이 규칙이 반쯤 깨져 있다. 우리는 StrictModel을
`domain/base.py`에 두어 domain을 완전히 닫았다.

## 재료와 쓰는 쪽

도구 서버는 재료(`toolkit`·`infrastructure`·`knowledge`·`config`·`domain`)만 갖고 뜬다. 재료가 조사·순찰·리포트를 import하면 서버가 그것까지
끌고 오고, 쓰는 쪽이 어댑터를 직접 import하면 조립이 다시 여러 벌이 된다 — `case walk`와 `case investigate`가 그랬다. 둘을 잇는 것은 맨 바깥의
`__main__`(과 `boot`)뿐이고, 그래서 그 둘은 아무도 import하지 않는다.
"""
import ast
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent

# domain이 의존해도 되는 것: 표준 라이브러리, pydantic, 그리고 domain 자신.
FORBIDDEN_FOR_DOMAIN = ("src.infrastructure", "src.application",
                        "src.presentation", "src.patrol", "src.config")


MATERIAL = ("toolkit", "infrastructure", "knowledge", "config", "domain")
USERS = ("application", "patrol", "report", "schedule", "presentation")
FORBIDDEN = {**{layer: (*USERS, "__main__", "boot") for layer in MATERIAL},
             **{layer: ("toolkit", "infrastructure", "knowledge", "__main__", "boot") for layer in USERS},
             "boot": ("__main__",)}               # `__main__`은 맨 바깥이라 무엇이든 import한다(`boot`도)

# 규칙보다 먼저 있던 것. **늘리지 않는다** — 고치면 여기서도 지운다(없는 예외가 남아 있어도 실패다).
KNOWN = {
    ("src/application/briefing.py", "src.knowledge.flow"),
    ("src/config/schema_schedule.py", "src.schedule.cron"),
    ("src/presentation/api/diag_llm.py", "src.infrastructure.tls"),
    ("src/presentation/api/routes_diag.py", "src.infrastructure.tls"),
    ("src/presentation/calls_html.py", "src.knowledge.index"),
    ("src/presentation/calls_html.py", "src.knowledge.query"),
    ("src/report/collect.py", "src.infrastructure.factory"),
}


def _is_module(root: Path, name: str) -> bool:
    at = root.joinpath(*name.split("."))
    return at.is_dir() or at.with_suffix(".py").exists()


def _imported_modules(path: Path, root: Path = PROJECT_ROOT) -> list[tuple[int, str]]:
    """이 파일이 import하는 모듈 이름들 — (줄번호, 모듈). `ast.walk`라 **함수 안의 import도** 나온다.

    `from src.knowledge import flow`의 `flow`는 이름이 아니라 모듈이다 — `src.knowledge.flow`로 적는다. 그대로 두면 `from src import boot`가
    `src`로만 보여 규칙을 빠져나간다. 상대 import(`from ..knowledge import flow`)도 같은 이름으로 편다.
    """
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found += [(node.lineno, alias.name) for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            base = [node.module] if node.module else []
            if node.level:
                package = path.relative_to(root).parent.parts
                base = [*package[:len(package) - node.level + 1], *base]
            name = ".".join(base)
            found += [(node.lineno, f"{name}.{alias.name}" if _is_module(root, f"{name}.{alias.name}") else name)
                      for alias in node.names]
    return list(dict.fromkeys(found))


def crossings(root: Path = PROJECT_ROOT) -> dict[tuple[str, str], int]:
    """규칙을 넘는 import 전부 — (파일, 모듈) → 줄번호."""
    found = {}
    for path in sorted((root / "src").rglob("*.py")):
        where = path.relative_to(root)
        layer = where.with_suffix("").parts[1]
        for line, module in _imported_modules(path, root):
            parts = module.split(".")
            if parts[0] == "src" and len(parts) > 1 and parts[1] in FORBIDDEN.get(layer, ()):
                found.setdefault((where.as_posix(), module), line)
    return found


def rule_problems(found: dict[tuple[str, str], int], known: set[tuple[str, str]]) -> list[str]:
    return ([f"{file}:{line} — {module}를 import한다" for (file, module), line in sorted(found.items()) if (file, module) not in known]
            + [f"{file} — {module}는 이제 import하지 않는다. KNOWN에서 지워라" for file, module in sorted(known - set(found))])


def layering_violations(path: Path, forbidden=FORBIDDEN_FOR_DOMAIN) -> list[str]:
    return [f"{path.name}:{line} — {module}"
            for line, module in _imported_modules(path)
            if module.startswith(forbidden)]


def test_domain은_바깥_계층을_import하지_않는다():
    violations = [v
                  for path in sorted((PROJECT_ROOT / "src" / "domain").rglob("*.py"))
                  for v in layering_violations(path)]
    assert not violations, (
        "domain이 바깥 계층을 import한다 — 이러면 도메인 테스트가 어댑터를 요구하게 된다:\n  "
        + "\n  ".join(violations))


def test_검사기가_위반을_실제로_잡는다(tmp_path):
    bad = tmp_path / "bad.py"
    bad.write_text("from src.infrastructure.redis_reader import RealRedis\n", encoding="utf-8")
    assert layering_violations(bad) == ["bad.py:1 — src.infrastructure.redis_reader"]


def test_검사기가_허용된_import를_오탐하지_않는다(tmp_path):
    good = tmp_path / "good.py"
    good.write_text(
        "from datetime import datetime\n"
        "from pydantic import BaseModel\n"
        "from src.domain.base import StrictModel\n",
        encoding="utf-8")
    assert layering_violations(good) == []


# ── 재료와 쓰는 쪽 ───────────────────────────────────────────────────

def test_재료와_쓰는_쪽은_적어_둔_예외_말고는_서로_import하지_않는다():
    problems = rule_problems(crossings(), KNOWN)
    assert not problems, "계층을 넘는 import:\n  " + "\n  ".join(problems)


def test_src의_폴더는_전부_어느_한쪽이다():
    """새 폴더가 어느 쪽인지 안 정하면 규칙이 그 폴더를 조용히 지나친다."""
    folders = {p.name for p in (PROJECT_ROOT / "src").iterdir() if p.is_dir() and any(p.glob("*.py"))}
    assert folders == {*MATERIAL, *USERS}


def _tree(root: Path, files: dict[str, str]) -> Path:
    for name in ("src/knowledge/flow.py", "src/boot.py", "src/__main__.py", "src/report/run.py"):
        files.setdefault(name, "")
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8")
    return root


@pytest.mark.parametrize("file,text,module", [
    ("src/report/a.py", "from src.knowledge.flow import x\n", "src.knowledge.flow"),
    ("src/report/a.py", "def f():\n    from src.knowledge import flow\n", "src.knowledge.flow"),
    ("src/report/a.py", "def f():\n    import src.knowledge.flow\n", "src.knowledge.flow"),
    ("src/report/a.py", "from ..knowledge import flow\n", "src.knowledge.flow"),
    ("src/presentation/api/a.py", "from ...knowledge.flow import x\n", "src.knowledge.flow"),
    ("src/toolkit/a.py", "async def f():\n    from src.report.run import x\n", "src.report.run"),
    ("src/knowledge/a.py", "from src import boot\n", "src.boot"),
    ("src/domain/a.py", "from src.__main__ import main\n", "src.__main__"),
    ("src/report/a.py", "if True:\n    from src import __main__ as m\n", "src.__main__"),
    ("src/boot.py", "def f():\n    from src.__main__ import main\n", "src.__main__")])
def test_검사기가_어떤_꼴의_import도_잡는다(tmp_path, file, text, module):
    assert list(crossings(_tree(tmp_path, {file: text}))) == [(file, module)]


def test_검사기가_허용된_방향을_오탐하지_않는다(tmp_path):
    assert crossings(_tree(tmp_path, {
        "src/__main__.py": "from src.boot import x\nfrom src.knowledge import flow\nfrom src.report.run import y\n",
        "src/boot.py": "from src.knowledge import flow\n",
        "src/toolkit/a.py": "from src.knowledge import flow\nfrom src.config.loader import z\n",
        "src/report/a.py": "from src.report.run import y\nfrom . import run\nimport json\nfrom src.config.loader import z\n"})) == {}


def test_목록에_없는_import도_이제_없는_예외도_실패다():
    found = {("src/report/a.py", "src.knowledge.flow"): 3}
    assert rule_problems(found, set(found)) == []
    assert rule_problems(found, set()) == ["src/report/a.py:3 — src.knowledge.flow를 import한다"]
    assert "KNOWN에서 지워라" in rule_problems({}, set(found))[0]
