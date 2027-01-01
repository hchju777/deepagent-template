"""사이트 하나를 여는 조립 — 대상 코드(번들까지)와 어댑터를 한 번에.

**CLI의 `case walk`·`case investigate`와 도구 서버가 같은 것을 쓴다.** 명령마다 베끼면 한쪽에만 새 칸이 들어간다 — `case walk`가 조사와 다른
걷기를 보여 주는데 둘 다 오류는 안 난다(규율 8과 같은 까닭). `__main__`에 두면 서버가 못 가져다 쓴다.

여기까지가 **재료**다. 조사·순찰·리포트(`application`·`patrol`·…)를 import하지 않는다 — 서버가 그것까지 끌고 오지 않게. 무엇을 조사할지 정하는
쪽의 조립(`EngineDeps`, 다른 사이트를 읽는 `_peer_reader`)이 `__main__`에 남은 까닭이다. `tests/domain/test_layering.py`가 지킨다.
"""
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from src.config.schema_site import SiteConfig
from src.config.schema_tools import ToolLimits
from src.domain.base import Clock
from src.infrastructure.factory import Adapters, build_adapters


@dataclass(frozen=True)
class SiteTools:
    """열어 둔 사이트 하나. 다 쓰면 `close()`."""

    site: SiteConfig
    adapters: Adapters
    # 배포된 코드. 못 읽는 사이트면 None이다. 가짜 데이터에 `code` 절이 있으면 `adapters.code`는 대본이고 여기는 None 그대로다 — 걷기는 진짜 코드만 걷는다.
    code: Any
    services: tuple[str, ...]
    flow_graph: dict | None
    graph_note: str

    async def close(self) -> None:
        await self.adapters.close()


def open_site(site: SiteConfig, *, knowledge_root: Path, graph_dir: Path, clock: Clock,
              seeds: dict[str, Any] | None = None, limits: ToolLimits | None = None) -> SiteTools:
    """`seeds`를 주면 어댑터가 가짜다. 코드는 가짜 데이터가 있어도 진짜 체크아웃에서 읽는다. `limits`는 도구 서버만 준다 — `case walk`·`case investigate`는 전처럼
    상한 없이 읽는다."""
    code, services, flow_graph, graph_note = code_if_ready(
        site, site.site.gbm, site.site.fct, knowledge_root=knowledge_root, clock=clock, graph_dir=graph_dir)
    return SiteTools(site=site, adapters=build_adapters(site, clock=clock, seeds=seeds, code=code, limits=limits), code=code,
                     services=services, flow_graph=flow_graph, graph_note=graph_note)


def build_code(site, gbm: str, fct: str, *, knowledge_root, clock):
    """`DeployedCode` 하나. **CLI와 조사가 같은 조립을 쓴다.**

    따로 조립하면 CLI로는 되는데 조사에서는 안 되는(또는 반대의) 상태가 생기고,
    그때 원인이 1차인지 2차인지 섞인다 — 규율 8이 막는 그 실패다.
    """
    from src.infrastructure.deployed_code import DeployedCode
    from src.infrastructure.git_reader import RealCodeReader
    from src.knowledge.loader import load_deployment, load_topology

    topology = load_topology(knowledge_root, gbm)
    deployment = load_deployment(knowledge_root, gbm)
    reader = RealCodeReader(list(site.code.repos), clock=clock)
    return DeployedCode(reader, topology, deployment, gbm=gbm, fct=fct, clock=clock)


def code_if_ready(site, gbm: str, fct: str, *, knowledge_root, clock, graph_dir=None):
    """조사용. `(code, 서비스 이름들, 흐름 그래프 또는 None, 그래프 한 줄)`. 코드를 못 읽는
    사이트면 **`(None, (), None, …)`** — 던지지 않는다.

    토폴로지를 안 적은 사이트가 정상이다(코드 확보는 선택이다). 여기서 죽으면
    코드와 무관한 조사까지 통째로 못 돈다. 대신 비어 있으면 `code.*`가 목록에도
    예시에도 안 나가므로, 리드가 없는 문을 두드릴 일도 없다.

    흐름 그래프는 **배포 커밋과 같을 때만** 붙인다. 낡은 배선을 실으면 리드가 떠 있지도
    않은 코드의 흐름을 믿는다 — 그래서 없음과 낡음은 같은 취급(None)이다.
    """
    if not site.code.repos:
        return None, (), None, "코드 없음"
    try:
        code = build_code(site, gbm, fct, knowledge_root=knowledge_root, clock=clock)
    except Exception:                                              # noqa: BLE001
        return None, (), None, "코드 없음"
    graph, note = (None, "그래프 없음")
    index = None
    if graph_dir is not None:
        commits, _ = resolved_commits(site, code)
        graph, note = flow_graph_if_fresh(Path(graph_dir), commits)
        if graph is not None:
            # 번들은 GBM 하나다(11e-2) — 이 사이트 층이 덮은 값을 입혀야 리드가 보는 이름(컨슈머 그룹 등)이 이 사이트 것이다.
            from src.knowledge import flow as flowmod
            from src.knowledge import graph_build as gbm_bundle
            rows = gbm_bundle.read_site(Path(graph_dir), fct)
            if rows is None:
                note += f" · 사이트 덮어쓰기 없음(`code graph --gbm {gbm}`으로 다시 만든다)"
            else:
                graph = flowmod.apply_site(graph, rows)
                note += f" · 사이트 값 {len(rows)}개"
            # 심볼 인덱스(11d)는 같은 번들에 같은 커밋으로 박혀 있다 — 그래프가 신선하면 인덱스도 신선하다.
            # 옛 번들(6a 전)엔 없다 — 그러면 역질문 action이 목록에서 빠진다(`briefing._hidden`).
            from src.knowledge import graph_build as gb
            index = gb.read_index(Path(graph_dir))
            if index is None:
                note += " · 심볼 인덱스 없음(`code graph`로 다시 만든다)"
            elif rows:
                # 인덱스의 함수별 자원도 그 사이트의 이름으로 — 리드가 <데이터 흐름>에서 본 이름으로 `code.uses`를 묻는다.
                # 같은 key_path를 레포마다 다른 값으로 쓰면 레포마다 바꾼다(R3-5z ⑫ — 측정 #34 사전 점검: 발행 경로가 경로 그대로 남아 쓰기 경로가 끊겼다).
                index = index.renamed(flowmod.site_renames(rows), by_repo=flowmod.site_renames_by_repo(rows, code.service_repos()))
    code.attach_flow_graph(graph)
    code.attach_index(index)
    return code, code.service_names(), graph, note


def resolved_commits(site, code) -> tuple[dict[str, str], list[str]]:
    """레포 → 배포 커밋의 **실제 SHA**. `main`은 움직이므로 그래프는 SHA에 박는다."""
    from src.knowledge.checkout import resolve_commit

    declared = {r.name: r for r in site.code.repos}
    out, problems = {}, []
    for repo, ref in code.pinned().items():
        sha = resolve_commit(declared[repo], ref) if repo in declared else ""
        if sha:
            out[repo] = sha
        else:
            problems.append(f"{repo}: {ref}를 SHA로 못 풀었다 — 체크아웃이 없거나 그 커밋이 없다")
    return out, problems


def flow_graph_if_fresh(graph_dir: Path, commits: dict[str, str]) -> tuple[dict | None, str]:
    """번들의 오버레이와 그 상태 한 줄. 없거나 깨졌거나 **배포 커밋과 다르면 None**."""
    from src.knowledge import graph_build as gb

    got = gb.read_bundle(graph_dir)
    if got is None:
        return None, "그래프 없음 — `code graph`로 만든다"
    _, meta = got
    stale = gb.check_bundle(meta, commits)
    if stale:
        return None, "그래프 낡음 — 브리핑에 안 싣는다: " + " · ".join(stale)
    try:
        overlay = json.loads((graph_dir / "overlay.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return None, f"그래프 못 읽음 — {exc}"
    return overlay, f"그래프 실림 ({meta.built_at})"
