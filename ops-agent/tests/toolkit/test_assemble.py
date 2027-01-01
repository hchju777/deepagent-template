"""사이트 하나를 여는 조립 — `case walk`·`case investigate`·도구 서버가 같은 것을 쓴다.

코드 쪽(번들이 신선한가, 사이트 값을 입히는가)은 `tests/knowledge/test_cli_code.py`가 본다. 여기는 그것과 어댑터를 묶는 자리다.
"""
import ast
import inspect
from datetime import datetime

from src.config.loader import load_site_config
from src.config.schema_tools import ToolLimits
from src.infrastructure.stubs import StubDeployedCode
from src.toolkit.assemble import code_if_ready, open_site

from tests.knowledge.test_cli_code import _tree, _with_submodule

URL = "https://git.example.com/team/dt-core"


def clock():
    return datetime(2026, 12, 30, 9, 0, 0)


def _site(tmp_path):
    checkout = _with_submodule(tmp_path, URL, populate=True)
    site, _ = load_site_config(_tree(tmp_path, repo_path=str(checkout), url=URL), "mx", "gumi", env={})
    return site


def test_코드와_어댑터를_한_번에_연다(tmp_path):
    site = _site(tmp_path)
    tools = open_site(site, knowledge_root=tmp_path / "knowledge", graph_dir=tmp_path / "없는-번들", clock=clock, seeds={"redis": {"k": "v"}})
    assert tools.site is site and tools.services == ("processor",)
    assert tools.code is not None and tools.adapters.code is tools.code          # 읽기(`code.*`)와 걷기가 같은 코드를 본다
    # `code_if_ready`를 따로 부른 것과 같은 답이다.
    _, services, graph, note = code_if_ready(site, "mx", "gumi", knowledge_root=tmp_path / "knowledge", clock=clock, graph_dir=tmp_path / "없는-번들")
    assert (tools.services, tools.flow_graph, tools.graph_note) == (services, graph, note) and "code graph" in note


async def test_가짜_데이터는_어댑터까지_간다(tmp_path):
    site = _site(tmp_path)
    assert site.infra.redis is not None
    tools = open_site(site, knowledge_root=tmp_path / "knowledge", graph_dir=tmp_path / "x", clock=clock, seeds={"redis": {"k": "v"}})
    got = await tools.adapters.redis.get("k")
    assert got.status == "ok" and "v" in str(got.data) and got.envelope.observed_at == clock()


def test_코드를_못_읽는_사이트도_열린다(tmp_path):
    """토폴로지를 안 적은 사이트가 정상이다. 가짜 데이터의 `code` 절은 읽기에만 선다 — 걷기가 쓰는 `code`는 없는 그대로다."""
    tools = open_site(_site(tmp_path), knowledge_root=tmp_path / "없는지식", graph_dir=tmp_path / "x", clock=clock,
                      seeds={"code": {"trace": {"/lines": "x"}}})
    assert (tools.code, tools.services, tools.flow_graph, tools.graph_note) == (None, (), None, "코드 없음")
    assert isinstance(tools.adapters.code, StubDeployedCode)


async def test_상한은_준_것이_어댑터까지_가고_안_주면_없다(tmp_path):
    site, at = _site(tmp_path), dict(knowledge_root=tmp_path / "knowledge", graph_dir=tmp_path / "x", clock=clock, seeds={"redis": {"k": "v" * 11}})
    capped = open_site(site, **at, limits=ToolLimits(redis_value_bytes=10))
    assert (await capped.adapters.redis.get("k")).error_code == "rejected_limit"
    assert (await open_site(site, **at).adapters.redis.get("k")).status == "ok"


async def test_닫으면_어댑터를_닫는다(tmp_path):
    tools = open_site(_site(tmp_path), knowledge_root=tmp_path / "knowledge", graph_dir=tmp_path / "x", clock=clock, seeds={})
    closed = []

    class Closing:
        async def close(self):
            closed.append(1)
    tools.adapters.redis = Closing()
    await tools.close()
    assert closed == [1]


def test_case_walk와_case_investigate는_스스로_조립하지_않고_같은_인자로_연다():
    """조립이 두 벌이면 한쪽에만 새 칸이 들어간다 — `case walk`가 조사와 다른 걷기를 보여 주게 된다. 인자가 갈려도 같다(걷기 쪽 인자는 측정판이 지킨다)."""
    from src import __main__ as cli
    opened = []
    for command in (cli.cmd_case_walk, cli.cmd_case_investigate):
        # 글자가 아니라 구문으로 본다 — 포매터가 호출을 여러 줄로 나누면 줄로 견주는 검사는 깨진다(사내에서 났다).
        calls = [(ast.unparse(node.func), ast.unparse(node)) for node in ast.walk(ast.parse(inspect.getsource(command))) if isinstance(node, ast.Call)]
        assert not {"build_adapters", "code_if_ready", "build_code", "tools.adapters.close"} & {name for name, _ in calls}, command.__name__
        opened.append([call for name, call in calls if name == "open_site"])
    assert opened[0] == opened[1] and len(opened[0]) == 1


def test_상한은_도구_쪽만_준다():
    """순찰·조사·리포트가 상한을 주면 리포트의 표본 12만 건이 거절되고, 걷기가 읽던 큰 키를 못 읽는다."""
    from pathlib import Path
    src = Path(__file__).resolve().parents[2] / "src"
    giving = {f"{path.relative_to(src).as_posix()}:{getattr(top, 'name', '')}" for path in src.rglob("*.py")
              for top in ast.parse(path.read_text(encoding="utf-8")).body for node in ast.walk(top)
              if isinstance(node, ast.Call) and ast.unparse(node.func).split(".")[-1] in ("open_site", "build_adapters")
              and "limits" in {k.arg for k in node.keywords}}
    # `__main__`에는 순찰·조사·리포트의 명령도 있다 — 파일이 아니라 `tool` 명령의 함수 하나만 허용한다.
    assert giving == {"toolkit/assemble.py:open_site", "__main__.py:cmd_tool"}
