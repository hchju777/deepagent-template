"""서비스 이름으로 배포된 코드를 읽는다 — **진짜 git 레포로** 검증한다.

목을 세우면 "층을 합쳤다"는 것을 우리가 정해 놓고 확인하는 꼴이 된다. 여기서
잡으려는 것은 **여러 파일을 실제로 읽어 합친 결과**라서, 커밋에 진짜로 파일이
들어 있어야 증명이 된다.
"""
import json
import shutil

import pytest

from src.config.schema_site import RepoConfig
from src.domain.envelope import ProbeResult
from src.infrastructure.deployed_code import DeployedCode
from src.infrastructure.git_reader import RealCodeReader
from src.knowledge.schema import Deployment, Service, Topology
from tests.support import git, make_git_repo

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git이 없다")

LAYERS = ["config/gbm/{gbm}.json", "config/factories/{fct}/common.json",
          "config/factories/{fct}/{gbm}.json"]


@pytest.fixture
def code(tmp_path, clock):
    """사내 확인대로 층 셋. **gumi와 sevt가 밑바닥 층을 공유한다.**"""
    root = make_git_repo(tmp_path / "dt-core",
                         origin="https://git.example.com/team/dt-core")
    def write(path, value):
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")

    write("config/gbm/mx.json", {"kafka": {"topic": "BASE_TOPIC", "group": "G"},
                                 "mongo": {"collection": "base_docs"}})
    write("config/factories/gumi/common.json", {"mongo": {"collection": "gumi_docs"}})
    write("config/factories/gumi/mx.json", {"kafka": {"topic": "GUMI_ALARM_EVENT"}})
    write("config/factories/sevt/common.json", {"mongo": {"collection": "sevt_docs"}})
    (root / "handler.py").write_text(
        'TOPIC = "GUMI_ALARM_EVENT"\ndef handle(): pass\n', encoding="utf-8")
    git("add", "-A", cwd=root)
    git("commit", "-qm", "config", cwd=root)

    topology = Topology(services={"processor": Service(repo="dt-core", role="가공한다")},
                        config_paths=LAYERS)
    def build(fct: str) -> DeployedCode:
        reader = RealCodeReader([RepoConfig(name="dt-core", path=str(root),
                                            url="https://git.example.com/team/dt-core")],
                                clock=clock)
        return DeployedCode(reader, topology, Deployment(), gbm="mx", fct=fct,
                            clock=clock)
    return build


async def test_층을_합친_값을_돌려준다(code):
    """**이 파일의 존재 이유다.**

    `config/factories/gumi/mx.json`만 읽으면 토픽은 보이지만 컬렉션은 안 보이고,
    밑바닥만 읽으면 둘 다 틀린다. 합쳐야 "이 사이트가 실제로 보는 값"이 된다.
    """
    got = await code("gumi").config("processor")
    assert got.status == "ok", got.error
    assert got.data["kafka"]["topic"] == "GUMI_ALARM_EVENT"   # 맨 위 층이 덮었다
    assert got.data["kafka"]["group"] == "G"                  # 밑바닥이 살아남았다
    assert got.data["mongo"]["collection"] == "gumi_docs"     # 가운데 층이 덮었다


async def test_법인이_다르면_다른_값이_나온다(code):
    """`fct`는 **케이스의 사이트**에서 온다 — 리드가 고르는 값이 아니다.
    같은 커밋인데 답이 갈린다는 것이 층이 실제로 먹혔다는 증거다."""
    gumi = await code("gumi").config("processor")
    sevt = await code("sevt").config("processor")
    assert gumi.data["mongo"]["collection"] == "gumi_docs"
    assert sevt.data["mongo"]["collection"] == "sevt_docs"
    # sevt에는 mx 층이 없다 — 층은 **선택이다**. 밑바닥 값이 그대로 보여야 한다.
    assert sevt.data["kafka"]["topic"] == "BASE_TOPIC"
    assert sevt.status == "ok" and sevt.envelope.complete


async def test_어느_층을_읽었는지_증거에_남는다(code):
    """나중에 "그 값이 어디서 왔냐"를 되짚을 수 없으면 판정을 검증할 수 없다."""
    got = await code("gumi").config("processor")
    assert "config/gbm/mx.json" in got.source
    assert "config/factories/gumi/mx.json" in got.source


async def test_깨진_층이_있으면_완전하다고_안_한다(code, tmp_path):
    """합친 값이 **틀렸는데** 완전하다고 적으면 리드가 그걸 단정한다."""
    broken = tmp_path / "dt-core" / "config" / "factories" / "gumi" / "mx.json"
    broken.write_text("{ not json", encoding="utf-8")
    git("add", "-A", cwd=tmp_path / "dt-core")
    git("commit", "-qm", "broken", cwd=tmp_path / "dt-core")

    got = await code("gumi").config("processor")
    assert got.status == "ok"                    # 나머지 층은 읽혔다
    assert not got.envelope.complete
    assert "JSON이 아니다" in got.envelope.truncated_reason


async def test_없는_서비스는_아는_것을_알려준다(code):
    got = await code("gumi").config("없는서비스")
    assert got.status == "error"
    assert "processor" in got.error


async def test_이름을_누가_쓰는지_찾는다(code):
    """11a가 존재하는 이유. **서비스를 안 줘도** 된다 — 어느 서비스 것인지
    모르는 상태가 정상이다(decisions ⑮)."""
    got = await code("gumi").grep(["GUMI_ALARM_EVENT"])
    assert got.status == "ok", got.error
    assert "handler.py" in got.data


async def test_grep이_읽은_커밋을_적는다(code):
    got = await code("gumi").grep(["GUMI_ALARM_EVENT"])
    assert "dt-core @" in got.data


async def test_파일_하나를_읽는다(code):
    got = await code("gumi").read("processor", "handler.py")
    assert got.status == "ok", got.error
    assert "def handle" in got.data


async def test_서비스_목록에_역할과_커밋이_있다(code):
    """리드가 "누구를 봐야 하나"를 고르는 유일한 단서가 `role`이다."""
    got = await code("gumi").services()
    assert got.status == "ok"
    row = got.data[0]
    assert row["service"] == "processor" and row["repo"] == "dt-core"
    assert row["role"] == "가공한다" and row["commit"]


async def test_400줄이_넘는_층도_통째로_읽는다(tmp_path, clock, code):
    """**사내에서 실제로 난 일이다.**

    리더의 기본 상한은 400줄이다. 소스 파일은 앞부분만 봐도 쓸모가 있지만
    **config는 다르다** — 잘린 JSON은 파싱이 실패하고, 그 실패가
    "대상 파일이 깨졌다"로 읽힌다. 사람을 **멀쩡한 파일** 고치러 보낸다.
    """
    root = tmp_path / "dt-core"
    big = {"kafka": {"topic": "BASE_TOPIC", "group": "G"},
           "mongo": {"collection": "base_docs"},
           "rules": {f"r{i}": {"threshold": i} for i in range(300)}}
    (root / "config" / "gbm" / "mx.json").write_text(
        json.dumps(big, ensure_ascii=False, indent=2), encoding="utf-8")
    assert len((root / "config" / "gbm" / "mx.json")
               .read_text(encoding="utf-8").splitlines()) > 400
    git("add", "-A", cwd=root)
    git("commit", "-qm", "big", cwd=root)

    got = await code("gumi").config("processor")
    assert got.status == "ok", got.error
    # 상한을 넘는 덤프는 키 지도만 온다(R2-2b-1) — 끝까지 읽었는지는 `key=`로 그 자리를 골라 확인한다.
    assert not got.envelope.complete and "key=" in got.envelope.truncated_reason
    assert got.data["_키_지도"]["rules"].startswith("객체 · 키 300개")
    # 사내 측정 #5: 리드가 지도의 경로(`mongodb_collection.<이름>`)를 컬렉션 이름으로 썼다 — 지도가 스스로 말한다(실행기도 막는다).
    assert list(got.data)[0] == "_주의" and "이름이 아니다" in got.data["_주의"] and "key=" in got.data["_주의"]
    end = await code("gumi").config("processor", key="rules.r299")
    assert end.envelope.complete and end.data == {"threshold": 299}   # 끝까지 읽었다
    topic = await code("gumi").config("processor", key="kafka.topic")
    winning = json.loads((root / "config" / "factories" / "gumi" / "mx.json").read_text(encoding="utf-8"))
    assert topic.data == winning["kafka"]["topic"]                     # 덮어쓰기도 그대로 — 맨 위 층의 값


class _Truncating:
    """**항상 잘라서** 돌려주는 리더. 잘린 층을 만나면 어떻게 말하는지만 본다.

    여기서 진짜 git을 쓸 수 없다 — `whole=True`의 상한(1MB)을 넘기려면 그만한
    파일을 만들어야 하고, 그건 이 테스트가 재려는 것이 아니다. 재려는 것은
    **봉투가 불완전하다고 할 때 우리가 어떻게 분기하는가**다.
    """

    def __init__(self, clock):
        self._clock = clock

    async def show(self, repo, commit, path, *, whole=False):
        from src.domain.envelope import ProbeResult
        return ProbeResult.succeeded('{"kafka": {"topic": "GUMI', source=f"x:{path}",
                                     clock=self._clock, truncated_reason="400줄에서 끊음")


async def test_우리가_자른_것을_대상_탓으로_돌리지_않는다(clock):
    """**이게 이번 버그의 핵심이다.**

    봉투가 "불완전하다"고 말하는데 그걸 안 보고 파싱하면 `JSONDecodeError`가 나고,
    메시지가 "JSON이 아니다"가 된다. 원인은 우리인데 대상이 지목된다 —
    `unreachable`을 `finding`으로 적는 것과 같은 종류의 거짓말이다(⑪).
    """
    from src.infrastructure.deployed_code import DeployedCode
    from src.knowledge.schema import Deployment, Service, Topology

    topology = Topology(services={"processor": Service(repo="dt-core")},
                        config_paths=["config/gbm/{gbm}.json"])
    code = DeployedCode(_Truncating(clock), topology, Deployment(), gbm="mx",
                        fct="gumi", clock=clock)
    got = await code.config("processor")

    assert got.status == "error"          # 쓸 수 있는 층이 하나도 없다
    assert "JSON이 아니다" not in got.error, "우리가 자른 것을 대상 탓으로 돌렸다"
    assert "잘라서" in got.error, "왜 못 읽었는지가 안 적혀 있다"
    assert "경로" not in got.error, "경로를 고치라고 하면 맞는 경로를 고치러 간다"


def test_역할은_이름_옆에_붙일_수_있게_따로_준다(code):
    """`Service.role`은 "리드가 누구를 봐야 하나를 고르는 유일한 단서"인데, `code.services`를
    불러야만 보였다. 브리핑이 이름 옆에 붙이려면 호출부가 토폴로지를 안 뒤지고 받을 수
    있어야 한다. 역할이 빈 서비스는 뺀다 — 빈 괄호는 정보가 아니다."""
    assert code("gumi").service_roles() == {"processor": "가공한다"}


@pytest.fixture
def flow_code(tmp_path, clock):
    """사내 모양의 config를 든 진짜 레포 — 흐름 그래프 재료를 실제 git으로 뽑는다."""
    root = make_git_repo(tmp_path / "dt-core", origin="https://git.example.com/team/dt-core")

    def write(path, value):
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(value if isinstance(value, str) else json.dumps(value, ensure_ascii=False),
                          encoding="utf-8")

    write("config/gbm/mx.json", {"infra": {"kafka": {"consumer": {"group_id": "mx-core",
                                                                   "topic": {"topic1": "mx.alarm.main"}}}},
                                 "mongodb_collection": {"alarm": "alarm_events"}})
    # gumi 층이 그룹을 덮는다 — 근거 줄은 이긴 층이어야 한다.
    write("config/factories/gumi/mx.json",
          '{\n  "infra": {"kafka": {"consumer": {"group_id": "gumi-mx-core"}}}\n}\n')
    # 이 사이트에 안 쓰이는 층. 값이 똑같이 적혀 있고 알파벳순으로 앞선다 — 레포 grep으로
    # 근거를 집으면 여기가 찍힌다(사내 `_dev`).
    write("config/factories/_dev/mx.json",
          '{\n  "infra": {"kafka": {"consumer": {"topic": {"topic1": "mx.alarm.main"}}}}\n}\n')
    write("sink/writer.py", 'def run(cfg, consumer, mongo):\n'
          '    for m in consumer.subscribe(cfg["infra"]["kafka"]["consumer"]["topic"]["topic1"]):\n'
          '        mongo[cfg["mongodb_collection"]["alarm"]].insert_one(m)\n')
    # FastAPI 모양의 라우트 선언 — 끝점 노드(11c 커밋 5)의 재료. 테스트 파일의 데코레이터는 빠져야 한다.
    write("api/routes.py", 'router = APIRouter(prefix="/summary")\n\n\n@router.post("/badge")\n'
          'def badge():\n    return {}\n')
    write("tests/test_routes.py", '@router.get("/not-real")\ndef t():\n    pass\n')
    git("add", "-A", cwd=root)
    git("commit", "-qm", "flow", cwd=root)
    topology = Topology(services={"sink": Service(repo="dt-core", role="저장한다")},
                        config_paths=LAYERS)
    reader = RealCodeReader([RepoConfig(name="dt-core", path=str(root),
                                        url="https://git.example.com/team/dt-core")], clock=clock)
    return DeployedCode(reader, topology, Deployment(), gbm="mx", fct="gumi", clock=clock)


async def test_흐름_이름은_합친_config에서_나온다(flow_code):
    names, problems = await flow_code.flow_names()
    assert problems == []
    assert {(n.kind, n.value, n.relation) for n in names} == {
        ("topic", "mx.alarm.main", "consumes"), ("group", "gumi-mx-core", "consumes_as"),
        ("collection", "alarm_events", None)}
    assert all(n.services == ("sink",) for n in names), "어느 서비스의 config인지 이름이 안다"
    where = {n.value: [(e[0], e[1], e[2]) for e in n.evidence] for n in names}
    assert where["gumi-mx-core"] == [("sink", "config/factories/gumi/mx.json", 2)]   # 이긴 층
    assert where["mx.alarm.main"] == [("sink", "config/gbm/mx.json", 1)]              # `_dev`가 아니다


async def test_code_flow는_붙인_그래프의_이웃을_주고_없으면_실패로_답한다(flow_code):
    missing = await flow_code.flow("alarm_events")
    assert missing.status == "error" and "code graph" in missing.error
    graph = {"nodes": [{"id": "service_sink", "label": "sink", "type": "service", "repo": "dt-core"},
                       {"id": "collection_alarm_events", "label": "alarm_events", "type": "collection"}],
             "links": [{"source": "service_sink", "target": "collection_alarm_events", "relation": "declares",
                        "origin": "config", "confidence": "EXTRACTED",
                        "source_file": "config/gbm/mx.json", "source_location": "L1"}]}
    flow_code.attach_flow_graph(graph)
    got = await flow_code.flow("alarm_events")
    assert got.status == "ok" and got.envelope.complete
    assert got.data == "sink —declares→ alarm_events [collection]  [config·EXTRACTED] config/gbm/mx.json:L1"
    unknown = await flow_code.flow("없는이름")
    assert unknown.status == "error" and "그래프에 없다" in unknown.error


async def test_code_trace는_붙인_그래프의_끝점_사슬을_주고_없으면_실패로_답한다(flow_code):
    """조사 중에 다시 추적하지 않는다(⑥) — `code graph`가 오버레이에 남긴 사슬을 읽는다."""
    missing = await flow_code.trace("/summary/badge")
    assert missing.status == "error" and "code graph" in missing.error
    graph = {"nodes": [{"id": "endpoint_summary_badge", "label": "/summary/badge", "type": "endpoint",
                        "traced": "ok", "chain": ["api/r.py:L6 badge", "api/q.py:L3 AlarmRepo.recent"],
                        "chain_parent": [None, 0], "gaps": []},
                       {"id": "endpoint_summary_raw", "label": "/summary/raw", "type": "endpoint"},
                       {"id": "collection_alarm_events", "label": "alarm_events", "type": "collection"}],
             "links": [{"source": "endpoint_summary_badge", "target": "collection_alarm_events",
                        "relation": "reads", "origin": "trace", "confidence": "EXTRACTED", "via": "literal",
                        "step": 1, "source_file": "api/q.py", "source_location": "L3"}]}
    flow_code.attach_flow_graph(graph)
    got = await flow_code.trace("/summary/badge")
    assert got.status == "ok" and got.envelope.complete
    assert got.data.splitlines()[0] == "api/r.py:L6 badge"
    assert "AlarmRepo.recent — reads: alarm_events [collection] 확실" in got.data
    untraced = await flow_code.trace("/summary/raw")
    assert untraced.status == "error" and "추적" in untraced.error
    unknown = await flow_code.trace("/nope")
    assert unknown.status == "error" and "끝점에 없다" in unknown.error
    # 등재 항목은 `POST /path` 모양으로 보인다 — 사내 실측에서 리드가 그대로 넘겨 거부당했다. 메서드는 떼고 맞춘다.
    assert (await flow_code.trace("POST /summary/badge")).data == got.data
    assert (await flow_code.trace("get /summary/badge")).data == got.data


async def test_흐름_히트는_배포_커밋의_git_grep이다(flow_code):
    table, notes = await flow_code.flow_hits(["alarm"])
    files = {(h.file, h.line) for h in table["alarm"]}
    assert ("sink/writer.py", 3) in files and ("config/gbm/mx.json", 1) in files
    assert all(h.repo == "dt-core" and h.commit for h in table["alarm"])
    assert notes == [] and flow_code.pinned() == {"dt-core": "main"}


def _no_snapshot(flow_code, monkeypatch):
    """스냅샷을 못 받는 리더로 — 옛 git·시간 초과의 길."""
    clock = flow_code._clock

    async def failing(repo, commit):
        return ProbeResult.failed("옛 git", source=f"code.snapshot {repo}@{commit}", clock=clock)

    monkeypatch.setattr(flow_code._reader, "snapshot", failing)
    flow_code._snapshots.clear()


async def test_흐름_히트는_스냅샷에서_찾고_git_grep은_안_띄운다(flow_code, monkeypatch):
    """11e-3. 패턴 20개씩 묶어도 사내는 레포당 19번 × 5레포 = 231초였다 — 본문은 이미 스냅샷에 있다. 라우트 선언도
    같다. 스냅샷을 못 받으면 전처럼 묶어 묻는다(패턴마다 한 번이면 600번이던 그 길 그대로)."""
    calls = []
    real = flow_code._reader.grep

    async def spy(*a, **kw):
        calls.append(kw)
        return await real(*a, **kw)

    flow_code._reader.grep = spy
    table, notes = await flow_code.flow_hits(["alarm", "topic1", "없는것"])
    routes, _ = await flow_code.route_hits()
    assert calls == [] and notes == []
    assert {(h.file, h.line) for h in table["topic1"]} == {
        ("config/gbm/mx.json", 1), ("config/factories/_dev/mx.json", 2), ("sink/writer.py", 2)}
    assert table["없는것"] == []
    assert all(p in h.text for p, hits in table.items() for h in hits)
    # 테스트 파일의 데코레이터도 줄로는 온다 — 빼는 것은 조립(`routes_from_hits`)의 일이고 git grep도 그랬다.
    assert [(h.file, h.line) for h in routes] == [("api/routes.py", 1), ("api/routes.py", 4), ("tests/test_routes.py", 1)]
    _no_snapshot(flow_code, monkeypatch)
    again, _ = await flow_code.flow_hits(["alarm", "topic1", "없는것"])
    again_routes, _ = await flow_code.route_hits()
    assert len(calls) == 2 and calls[0]["fixed"] is True and calls[0]["context"] == 1
    assert again == table and again_routes == routes                  # 두 길의 답이 같다


async def test_잘린_코드_찾기는_버리지_않고_사유로_남는다(flow_code, monkeypatch):
    """git grep으로 내려간 길의 상한. 스냅샷 길은 상한이 없다 — 봉투를 안 거친다."""
    from src.infrastructure import deployed_code as dc
    _no_snapshot(flow_code, monkeypatch)
    monkeypatch.setattr(dc, "FLOW_MAX_LINES", 2)
    _, notes = await flow_code.flow_hits(["alarm"])
    assert notes and "잘렸다" in notes[0] and "엣지가 빠졌을 수" in notes[0]


async def test_흐름_히트는_스냅샷이_못_본_submodule을_사유로_남긴다(clock):
    """`git grep --recurse-submodules`가 안 채워진 submodule을 조용히 건너뛸 때 봉투가 말하던 것 — 스냅샷 길에서도
    같은 말이 나와야 한다(그래프에 엣지가 빠졌을 수 있다)."""
    class Reader:
        async def snapshot(self, repo, commit):
            return ProbeResult.succeeded({"a.py": "alarm = 1\n", "api/r.py": "x = APIRouter()\n"}, source="s", clock=clock,
                                         truncated_reason="submodule vendor/libs을 못 봤다(안 채워져 있다) — 그 안은 이 결과에 없다")

        async def grep(self, *a, **k):
            raise AssertionError("스냅샷이 있으면 grep을 안 부른다")

    code = DeployedCode(Reader(), Topology(services={"sink": Service(repo="dt-core", role="저장한다")}, config_paths=LAYERS),
                        Deployment(), gbm="mx", fct="gumi", clock=clock)
    table, notes = await code.flow_hits(["alarm"])
    assert [(h.file, h.line) for h in table["alarm"]] == [("a.py", 1)]
    assert len(notes) == 1 and "vendor/libs" in notes[0] and "엣지가 빠졌을 수" in notes[0]
    routes, route_notes = await code.route_hits()
    assert [(h.file, h.line) for h in routes] == [("api/r.py", 1)]
    assert len(route_notes) == 1 and "vendor/libs" in route_notes[0] and "끝점이 빠졌을 수" in route_notes[0]


async def test_흐름_히트에는_앞뒤_한_줄이_실려_온다(flow_code):
    """진짜 git → `-C1` → 파서까지 한 줄로. 이름 줄 옆의 동사를 흐름 추출이 읽는 근거다."""
    table, _ = await flow_code.flow_hits(["alarm"])
    hits = {(h.file, h.line): h for h in table["alarm"]}
    assert hits[("sink/writer.py", 3)].context == \
        '    for m in consumer.subscribe(cfg["infra"]["kafka"]["consumer"]["topic"]["topic1"]):'
    assert hits[("config/gbm/mx.json", 1)].context == ""      # 한 줄짜리 파일



async def test_라우트_히트는_배포_커밋의_git_grep이고_테스트_파일은_뺀다(flow_code):
    from src.knowledge import flow

    hits, notes = await flow_code.route_hits()
    assert notes == []
    assert {("api/routes.py", 1), ("api/routes.py", 4)} <= {(h.file, h.line) for h in hits}
    routes = flow.routes_from_hits(hits)        # 테스트 파일의 데코레이터는 여기서 빠진다
    assert [(r.method, r.path, r.confidence, r.file, r.line) for r in routes] == \
        [("POST", "/summary/badge", "EXTRACTED", "api/routes.py", 4)]


async def test_source_for는_배포_커밋의_파일과_리터럴_grep을_준다(flow_code):
    """추적기의 `Source` — 실제 git으로. grep은 `-F`라 패턴이 리터럴이다."""
    src = flow_code.source_for("dt-core")
    text = await src.read("api/routes.py")
    assert text is not None and 'APIRouter(prefix="/summary")' in text
    assert await src.read("no/such.py") is None
    hits = await src.grep(["def badge("])
    assert [(h.file, h.line) for h in hits] == [("api/routes.py", 5)]
    assert all(h.repo == "dt-core" and h.commit for h in hits)


class _Src:
    """인덱스 재료 — 같은 이름 `run`이 둘(sink·jobs)이라 모호함을, 라우트 `badge → recent` 사슬로 진입점 경로를 본다."""
    FILES = {
        "sink/__init__.py": "", "api/__init__.py": "", "jobs/__init__.py": "",
        "sink/writer.py": "def run(cfg, mongo):\n    mongo[cfg[\"mongodb_collection\"][\"alarm\"]].insert_one({})\n",
        "api/q.py": "def recent(db):\n    return db[\"alarm_events\"].find({})\n",
        "api/r.py": "from api.q import recent\n\n\n@router.post('/badge')\ndef badge(db):\n    return recent(db)\n",
        "jobs/run.py": "def run():\n    pass\n",
    }

    async def files(self):
        return sorted(self.FILES)

    async def read(self, path):
        return self.FILES.get(path)


async def test_code_callers와_uses는_붙인_인덱스로_답하고_없거나_모호하면_실패로_답한다(flow_code):
    """11d 6d-1 — 리드가 "이 컬렉션에 누가 쓰나"·"이 함수를 누가 부르나"를 묻는다. 출력은 사람이 CLI로 보는 것과
    같은 조립이고, 이름이 여럿이면 코드가 고르지 않고 후보를 돌려준다(사람이 CLI에서 받는 것과 같다)."""
    from src.knowledge import index as ix
    from src.knowledge.flow import Name

    missing = await flow_code.uses("alarm_events")
    assert missing.status == "error" and "code graph" in missing.error
    idx = await ix.build_index({"dt-core": _Src()}, names=[Name("collection", "alarm_events", "mongodb_collection.alarm")],
                               commits={"dt-core": "c0ffee"})
    flow_code.attach_index(idx)
    uses = await flow_code.uses("alarm_events")
    assert uses.status == "ok" and uses.envelope.complete
    assert "alarm_events [collection]" in uses.data and "쓰기 1" in uses.data and "읽기 1" in uses.data
    assert "sink.writer.run (sink/writer.py:L2) [dt-core · sink]" in uses.data        # 서비스 이름이 붙는다
    assert "api.q.recent (api/q.py:L2) [dt-core" in uses.data
    assert "진입점: r.badge(라우트 router.post('/badge'))" in uses.data           # 읽는 함수가 어느 끝점에서 오나
    none = await flow_code.uses("없는이름")
    assert none.status == "error" and "인덱스에 없다" in none.error

    callers = await flow_code.callers("badge")
    assert callers.status == "ok" and callers.data.splitlines()[0].startswith("대상 api.r.badge (api/r.py:L")
    assert "부르는 곳이 없다" in callers.data and "라우트" in callers.data
    chain = await flow_code.callers("recent")
    assert "바로 부르는 곳 1" in chain.data and "api.r.badge (api/r.py:L6)" in chain.data   # 줄은 부르는 자리
    assert "진입점 1:" in chain.data and "[dt-core] r.badge → q.recent   (라우트 router.post('/badge'))" in chain.data
    many = await flow_code.callers("run")
    assert many.status == "error" and "여럿" in many.error
    assert "sink.writer.run" in many.error and "jobs.run.run" in many.error
    unknown = await flow_code.callers("nope")
    assert unknown.status == "error" and "인덱스에 없다" in unknown.error
    flow_code.attach_index(None)
    assert (await flow_code.callers("badge")).status == "error"


# ── 인덱스 소스는 스냅샷을 먼저 쓴다 (11e) ──────────────────────────

class _Counting:
    """스냅샷을 주거나(`ok`) 못 주는(`fail`) 리더. 어느 길을 탔는지 호출 수로 본다."""

    def __init__(self, clock, *, snapshot_ok: bool):
        from src.domain.envelope import ProbeResult
        self._clock, self._ok, self._P = clock, snapshot_ok, ProbeResult
        self.calls: list[str] = []
        self.files = {"a.py": "def a():\n    pass\n", ".gitmodules": ""}

    async def snapshot(self, repo, commit):
        self.calls.append("snapshot")
        if not self._ok:
            return self._P.failed("옛 git — archive 없음", source="s", clock=self._clock)
        return self._P.succeeded(dict(self.files), source="s", clock=self._clock)

    async def ls(self, repo, commit, path="", *, max_names=400):
        self.calls.append("ls")
        return self._P.succeeded(sorted(self.files), source="l", clock=self._clock)

    async def show(self, repo, commit, path, *, whole=False):
        self.calls.append("show")
        text = self.files.get(path)
        return (self._P.succeeded(text, source="w", clock=self._clock) if text is not None
                else self._P.failed("없다", source="w", clock=self._clock))

    async def grep(self, *a, **k):
        raise AssertionError("안 부른다")


def _source_with(reader):
    from src.infrastructure.deployed_code import _GitSource
    return _GitSource(reader, "dt-core", "c0ffee")


async def test_인덱스_소스는_스냅샷_한_번으로_목록과_내용을_다_답한다(clock):
    reader = _Counting(clock, snapshot_ok=True)
    src = _source_with(reader)
    assert await src.files() == [".gitmodules", "a.py"]
    assert await src.read("a.py") == "def a():\n    pass\n"
    assert await src.read(".gitmodules") == ""
    assert await src.read("없다.py") is None
    assert reader.calls == ["snapshot"]                 # ls도 show도 없다


async def test_스냅샷을_못_받으면_예전처럼_파일별로_읽는다(clock):
    """옛 git·시간 초과에서 느려질 뿐 결과는 같아야 한다 — 스냅샷은 지름길이지 새 계약이 아니다."""
    reader = _Counting(clock, snapshot_ok=False)
    src = _source_with(reader)
    assert await src.files() == [".gitmodules", "a.py"]
    assert await src.read("a.py") == "def a():\n    pass\n"
    assert reader.calls == ["snapshot", "ls", "show"]   # 스냅샷은 한 번만 시도한다


# ── 11e-2 — 사이트 층은 스냅샷에서, GBM 기준과의 차이만 ──────────────────

async def test_names_for는_층을_스냅샷에서_읽고_GBM_층만으로도_뽑는다(flow_code):
    """`code graph --gbm mx`가 사이트 28개의 층을 읽을 때 git을 다시 띄우면 안 된다(28×서비스×층). 레포 스냅샷
    (11e-1)에서 병합한다. `fct=""`는 `{fct}`가 든 층을 빼고 GBM 층만 — 그래프의 기준값이다."""
    base, problems = await flow_code.names_for("")
    gumi, _ = await flow_code.names_for("gumi")
    key = "infra.kafka.consumer.group_id"
    assert problems == []
    assert {n.value for n in base if n.key_path == key} == {"mx-core"}
    assert {n.value for n in gumi if n.key_path == key} == {"gumi-mx-core"}
    assert {(n.kind, n.value) for n in base if n.kind != "group"} == {(n.kind, n.value) for n in gumi if n.kind != "group"}


async def test_site_overrides는_GBM_값과_다른_것만_적는다(flow_code):
    base, _ = await flow_code.names_for("")
    rows = await flow_code.site_overrides("gumi", base)
    # `base`는 그 키의 GBM 값 — 인덱스의 함수별 자원은 key_path를 모르므로 "무엇이 무엇으로"가 있어야 입힌다.
    assert rows == [{"kind": "group", "key_path": "infra.kafka.consumer.group_id", "value": "gumi-mx-core",
                     "base": "mx-core", "services": ["sink"], "relation": "consumes_as"}]


async def test_스냅샷이_없으면_사이트_층도_통째로_읽는다(tmp_path, flow_code, monkeypatch, clock):
    """`_layers_in`의 되돌아가는 길도 `_layers`와 같은 규칙이다 — 리더 기본 상한 400줄에 잘린 config는 파싱이
    실패하고, 그 실패가 "대상 파일이 깨졌다"로 읽힌다(사내에서 실제로 났던 일, `test_400줄이_넘는_층도_통째로_읽는다`)."""
    root = tmp_path / "dt-core"
    big = {"infra": {"kafka": {"consumer": {"group_id": "mx-core", "topic": {"topic1": "mx.alarm.main"}}}},
           "mongodb_collection": {"alarm": "alarm_events"},
           "rules": {f"r{i}": {"threshold": i} for i in range(300)}}
    (root / "config" / "gbm" / "mx.json").write_text(json.dumps(big, indent=2), encoding="utf-8")
    assert len((root / "config" / "gbm" / "mx.json").read_text(encoding="utf-8").splitlines()) > 400
    git("add", "-A", cwd=root)
    git("commit", "-qm", "big", cwd=root)

    async def no_snapshot(repo, commit):
        return ProbeResult.failed("옛 git — archive 없음", source=f"code.snapshot {repo}@{commit}", clock=clock)

    monkeypatch.setattr(flow_code._reader, "snapshot", no_snapshot)
    base, problems = await flow_code.names_for("")
    assert problems == []
    assert {n.value for n in base if n.kind == "group"} == {"mx-core"}


async def test_사이트_층_읽기는_스냅샷_뒤로는_git을_안_띄운다(flow_code, monkeypatch):
    """`code graph`는 흐름 히트를 위해 스냅샷을 어차피 받는다 — 그 뒤의 사이트 28개 × 서비스 × 층은 메모리에서. 스냅샷이 없을 때의 길(R3-5v ③)은 아래 테스트."""
    reader = flow_code._reader
    calls = []
    real = reader._git_bytes

    async def counting(repo, args, **kw):
        calls.append(list(args))
        return await real(repo, args, **kw)

    monkeypatch.setattr(reader, "_git_bytes", counting)
    await flow_code.snapshot_for("dt-core")
    base, _ = await flow_code.names_for("")
    first = len(calls)
    assert sum(1 for a in calls if a[:2] == ["cat-file", "--batch"]) == 1
    # 스냅샷 자체는 `ls-tree`·`.gitmodules`를 더 묻는다(blob 목록·submodule 규칙). 층 파일(`config/…`)을
    # `show`로 읽으면 안 된다 — 그게 사이트 28개 × 서비스 × 층의 프로세스였다.
    assert [a for a in calls if a[0] == "show" and "config/" in a[-1]] == []
    await flow_code.names_for("gumi")
    await flow_code.site_overrides("gumi", base)
    assert len(calls) == first                                     # 두 번째부터는 메모리에서


async def test_이름_목록은_스냅샷이_없으면_레포_전체를_받지_않고_층_파일만_경로마다_한_번_읽는다(flow_code, monkeypatch):
    """R3-5v ③ — 검토 회신(11-03) 7: 걷기의 다른 사이트 조회가 이름 목록 하나 때문에 레포 전체 git 스냅샷(사내 12초)을 받아 걷기 30초 상한을 먹었다. 스냅샷이
    이미 있으면 쓰고(위 테스트), 없으면 층 파일만 `show` — 경로마다 한 번(사이트를 바꿔 다시 물어도 GBM 층은 다시 안 읽는다). 값은 스냅샷 길과 같다."""
    reader = flow_code._reader
    calls = []
    real = reader._git_bytes

    async def counting(repo, args, **kw):
        calls.append(list(args))
        return await real(repo, args, **kw)

    monkeypatch.setattr(reader, "_git_bytes", counting)
    base, problems = await flow_code.names_for("")
    gumi, _ = await flow_code.names_for("gumi")
    again, _ = await flow_code.names_for("gumi")
    key = "infra.kafka.consumer.group_id"
    assert problems == [] and {n.value for n in base if n.key_path == key} == {"mx-core"}
    assert {n.value for n in gumi if n.key_path == key} == {"gumi-mx-core"} and again == gumi
    assert not any(a[:2] == ["cat-file", "--batch"] for a in calls)                    # 레포 전체를 안 받았다
    shown = [a[-1] for a in calls if a[0] == "show" and "config/" in a[-1]]
    assert shown and len(shown) == len(set(shown))                                      # 층 파일만, 경로마다 한 번


# ── R2-2b-1 — 골라서 전부: code.read 범위 · code.config key · grep은 코드 줄 먼저 ──

async def test_code_read는_범위를_주면_그_범위를_전부_준다(flow_code):
    """사내 실측: 라우터 파일이 400줄에서 잘려 핸들러를 못 봤다. `offset`·`limit`을 주면 그 줄들을 자르지 않고 준다."""
    whole = await flow_code.read("sink", "sink/writer.py")
    assert whole.status == "ok" and len(whole.data.splitlines()) == 3
    part = await flow_code.read("sink", "sink/writer.py", offset=2, limit=1)
    assert part.status == "ok" and part.data == whole.data.splitlines()[1]
    assert "L2-L2 / 전체 3줄" in part.source and part.envelope.complete
    tail = await flow_code.read("sink", "sink/writer.py", offset=3)
    assert tail.data == whole.data.splitlines()[2] and "L3-L3 / 전체 3줄" in tail.source
    beyond = await flow_code.read("sink", "sink/writer.py", offset=9)
    assert beyond.status == "error" and "전체 3줄" in beyond.error
    bad = await flow_code.read("sink", "sink/writer.py", offset=0)
    assert bad.status == "error" and "1 이상" in bad.error


async def test_code_config는_key로_좁히고_크면_키_지도를_준다(flow_code, monkeypatch):
    """통째 덤프는 첫 키에서 잘린다(사내 실측). `key`면 그 부분을 통째로, 없이 부르면 상한을 넘을 때 키 지도로 — 리드가
    어디를 좁혀 물을지 보이게."""
    from src.infrastructure import deployed_code as dc

    part = await flow_code.config("sink", key="infra.kafka.consumer.group_id")
    assert part.status == "ok" and part.data == "gumi-mx-core" and "key=infra.kafka.consumer.group_id" in part.source
    missing = await flow_code.config("sink", key="infra.nope")
    assert missing.status == "error" and "nope" in missing.error and "kafka" in missing.error
    whole = await flow_code.config("sink")
    assert whole.status == "ok" and whole.data["mongodb_collection"] == {"alarm": "alarm_events"}
    monkeypatch.setattr(dc, "_CONFIG_INLINE_CHARS", 20)
    big = await flow_code.config("sink")
    assert big.status == "ok" and "_키_지도" in big.data
    assert any(path.startswith("infra.") for path in big.data["_키_지도"])      # 두 단계 경로 — key=에 그대로 쓴다
    assert not big.envelope.complete and "key=" in big.envelope.truncated_reason


async def test_code_grep은_코드_줄을_먼저_문서_줄을_뒤에_둔다(tmp_path, flow_code):
    """사내 실측: 끝점 path로 grep하니 README만 걸려 증거 예산을 다 먹었다. 문서 줄을 버리지는 않는다 — 뒤로 보낸다."""
    root = tmp_path / "dt-core"
    # 리더의 기본 상한(400줄)보다 많은 문서 줄 — 리더가 먼저 자르면 트리 순서상 앞서는 README가 전부를 먹고 config 줄은
    # 영영 안 온다. 그래서 어댑터가 더 크게 받아 코드 줄을 앞세운 뒤 자기 상한(400줄)에서 자른다.
    (root / "README.md").write_text("alarm_events 컬렉션 설명\n" * 500, encoding="utf-8")
    git("add", "-A", cwd=root)
    git("commit", "-qm", "readme", cwd=root)
    got = await flow_code.grep(["alarm_events"])
    assert got.status == "ok"
    paths = [line.split(":", 2)[1] for line in got.data.splitlines() if line.startswith("main:")]   # <커밋>:경로:줄:…
    code_lines = [i for i, path in enumerate(paths) if path.startswith("config/")]
    doc_lines = [i for i, path in enumerate(paths) if path == "README.md"]
    assert code_lines and doc_lines and max(code_lines) < min(doc_lines)
    assert "문서 줄" in got.data and len(got.data.splitlines()) <= 400
    assert not got.envelope.complete and "코드 줄 먼저" in got.envelope.truncated_reason


# ── R3-0 ③ — 서비스 이름으로 낸 code.flow·code.uses ──

async def test_code_flow에_서비스_이름을_주면_엣지_나열_대신_관계별_요약이다(flow_code):
    """사내 측정 #5: 서비스 하나의 이웃이 684줄이라 40줄에서 잘렸고 리드는 잘린 조각을 전부로 봤다. 서비스 단위에서 리드가 묻는 것은
    "무엇을 갖나"지 엣지의 출처가 아니다 — 관계별 개수와 이름 몇 개, 그리고 자원 이름으로 다시 내라는 안내."""
    graph = {"nodes": [{"id": "service_sink", "label": "sink", "type": "service", "repo": "dt-core"},
                       {"id": "topic_main", "label": "mx.alarm.main", "type": "topic"}]
             + [{"id": f"collection_c{i:02d}", "label": f"c{i:02d}", "type": "collection"} for i in range(12)],
             "links": [{"source": "service_sink", "target": "topic_main", "relation": "consumes", "origin": "config",
                        "confidence": "EXTRACTED", "source_file": "config/gbm/mx.json", "source_location": "L1"}]
             + [{"source": "service_sink", "target": f"collection_c{i:02d}", "relation": "declares", "origin": "config",
                 "confidence": "EXTRACTED", "source_file": "config/gbm/mx.json", "source_location": f"L{i + 2}"} for i in range(12)]}
    flow_code.attach_flow_graph(graph)
    got = await flow_code.flow("sink")
    assert got.status == "ok" and got.envelope.complete, got.error
    lines = got.data.splitlines()
    assert lines[0] == "sink [service · dt-core]: 관계 13개 — 엣지 나열 대신 관계별 요약"
    assert "  declares: 컬렉션 12 — c00, c01, c02, c03, c04, c05, c06, c07 외 4개" in lines
    assert "  consumes: 토픽 1 — mx.alarm.main" in lines
    assert lines[-1].startswith("  자원 하나의 배선") and "code.flow" in lines[-1]
    assert "—declares→" not in got.data                                           # 엣지 줄은 없다
    resource = await flow_code.flow("c00")
    assert resource.data.startswith("sink —declares→ c00 [collection]")             # 자원은 전처럼 엣지


async def test_code_uses에_서비스_이름을_주면_code_flow로_안내한다(flow_code):
    """사내 측정 #5: `code.uses name=<서비스>`가 "인덱스에 없다"로만 실패해 리드가 같은 이름으로 또 냈다."""
    from src.knowledge import index as ix
    from src.knowledge.flow import Name

    flow_code.attach_index(await ix.build_index({"dt-core": _Src()}, names=[Name("collection", "alarm_events", "mongodb_collection.alarm")],
                                                commits={"dt-core": "c0ffee"}))
    got = await flow_code.uses("sink")
    assert got.status == "error" and "서비스 이름이다" in got.error and "code.flow name='sink'" in got.error
    assert (await flow_code.uses("alarm_events")).status == "ok"


# ── R3-1c ①-a — code.resources ──

class _WithClass(_Src):
    FILES = {**_Src.FILES, "batch/__init__.py": "", "batch/job.py": (
        "class Refresh:\n"
        "    def _run(self, cfg, redis, producer):\n"
        "        src = redis.get(cfg[\"redis_key\"][\"alarm_source\"].format(line=\"L1\"))\n"
        "        producer.send(cfg[\"infra\"][\"kafka\"][\"producer\"][\"topic\"][\"topic1\"], src)\n"),
        "jobs/again.py": "class Refresh:\n    def go(self):\n        return 1\n"}


class _WithBase(_Src):
    """읽기는 부모(믹스인)의 `_run`에, 쓰기는 자식에 — 사내 처리기의 모양(측정 #13 추가분 3: 상속 38파일, 공용 필터 믹스인 셋)."""
    FILES = {**_Src.FILES, "batch/__init__.py": "",
             # `workday`는 부모에 있지만 Sub의 진입(`_run` → `handle`)에서 안 닿는다 — 다른 자식(Other)만 부른다(측정 #15 P0-2의 `<근무일 키>` 모양).
             "batch/base.py": ("class Base:\n"
                               "    def _run(self, cfg, redis):\n"
                               "        src = redis.get(cfg[\"redis_key\"][\"alarm_source\"].format(line=\"L1\"))\n"
                               "        return self.handle(cfg, src)\n"
                               "\n"
                               "    def workday(self, cfg, redis):\n"
                               "        return redis.get(cfg[\"redis_key\"][\"workday\"].format(line=\"L1\"))\n"),
             "batch/mid.py": "from batch.base import Base\n\n\nclass Mid(Base):\n    pass\n",
             "batch/other.py": ("from batch.mid import Mid\n\n\n"
                                "class Other(Mid):\n"
                                "    def handle(self, cfg, src):\n"
                                "        return self.workday(cfg, self.redis)\n"),
             "batch/sub.py": ("from batch.mid import Mid\n\n\n"
                              "class Sub(Mid):\n"
                              "    def handle(self, cfg, src):\n"
                              "        self.producer.send(cfg[\"infra\"][\"kafka\"][\"producer\"][\"topic\"][\"topic1\"], src)\n"),
             "batch/loop.py": "class A(B):\n    pass\n\n\nclass B(A):\n    pass\n"}


async def test_code_resources는_클래스가_읽고_쓰는_자원을_주고_없거나_여럿이면_실패로_답한다(flow_code):
    """입구가 값에서 고른 쓴 쪽 클래스의 **입력**이 다음 홉이다(R3-1c ①-a). 이름이 여럿이면 코드가 고르지 않는다(`callers`와 같다)."""
    from src.knowledge import index as ix
    from src.knowledge.flow import Name

    assert (await flow_code.resources("Refresh")).status == "error"                                   # 인덱스 없음
    idx = await ix.build_index({"dt-core": _WithClass()}, names=[Name("rediskey", "alarm:source:{line}", "redis_key.alarm_source"),
                                                                 Name("topic", "mx.alarm.main", "infra.kafka.producer.topic.topic1")],
                               commits={"dt-core": "c0ffee"})
    flow_code.attach_index(idx)
    many = await flow_code.resources("Refresh")
    assert many.status == "error" and "여럿" in many.error and "batch.job.Refresh" in many.error
    one = await flow_code.resources("batch.job.Refresh")
    assert one.status == "ok" and one.data.splitlines()[0].startswith("batch.job.Refresh (batch/job.py:L1) [dt-core")
    assert "  읽기 1:" in one.data and "alarm:source:{line} [rediskey] — batch.job.Refresh._run (batch/job.py:L3)" in one.data
    none = await flow_code.resources("Nope")
    assert none.status == "error" and "인덱스에 없다" in none.error
    assert flow_code.class_names() == frozenset({"Refresh"})
    flow_code.attach_index(None)
    assert flow_code.class_names() == frozenset()


# ── R3-1c ③ — code.read에 다른 서비스의 경로 ──

async def test_code_read에_다른_서비스의_경로를_주면_그_경로가_어느_서비스에_있는지_안내한다(clock):
    """측정 #8 P1 5: 리드가 `code.uses` 증거의 경로를 다른 서비스 이름으로 읽어 git의 `fatal: path`만 받았다. 인덱스가 그 경로를 **다른 레포**의
    모듈로 알면 그 서비스를 말한다 — 같은 레포에서 없는 경로는 git 말 그대로(인덱스와 배포 커밋이 다를 수 있어 꾸미지 않는다)."""
    from src.domain.envelope import ProbeResult
    from src.infrastructure.deployed_code import DeployedCode
    from src.knowledge import index as ix
    from src.knowledge.schema import Deployment, Service, Topology

    class Reader:
        async def show(self, repo, commit, path, *, whole=False):
            return ProbeResult.failed(f"fatal: path '{path}' does not exist in '{commit}'", source="w", clock=clock)

    topology = Topology(services={"api": Service(repo="dt-api", role="화면"), "sink": Service(repo="dt-core", role="저장한다")},
                        config_paths=LAYERS)
    code = DeployedCode(Reader(), topology, Deployment(), gbm="mx", fct="gumi", clock=clock)
    plain = await code.read("api", "sink/writer.py")
    assert plain.status == "error" and plain.error.startswith("fatal: path") and "이 경로는" not in plain.error    # 인덱스 없으면 git 말 그대로
    code.attach_index(await ix.build_index({"dt-core": _Src()}, commits={"dt-core": "c0ffee"}))
    got = await code.read("api", "sink/writer.py")
    assert got.status == "error" and got.error.startswith("fatal: path")
    assert "이 경로는 sink(dt-core)에 있다 — service='sink'로 다시 내라" in got.error
    same = await code.read("sink", "sink/nope.py")
    assert same.status == "error" and "이 경로는" not in same.error and "같은 이름" not in same.error
    # 어느 레포에도 없는 경로 — 인덱스에서 **같은 파일 이름**의 모듈을 댄다(R3-5u ③ — 측정 #30 재측정: 리드가 3/3회 같은 틀린 디렉터리로 읽어 `fatal: path`만
    # 받았다). 경로가 없다고 단정하지는 않는다 — 인덱스가 아는 같은 이름을 말할 뿐이다.
    moved = await code.read("sink", "sink/pipelines/writer.py")
    assert moved.status == "error" and moved.error.startswith("fatal: path")
    assert moved.error.endswith(" — 인덱스에 같은 이름의 파일: dt-core:sink/writer.py(service='sink') — 그 path로 다시 내라")

    class _Two:
        FILES = {"sink/writer.py": "x = 1\n", "api/writer.py": "y = 2\n"}

        async def files(self):
            return sorted(self.FILES)

        async def read(self, path):
            return self.FILES.get(path)

    code.attach_index(await ix.build_index({"dt-core": _Two()}, commits={"dt-core": "c0ffee"}))
    known = await code.read("sink", "sink/writer.py")
    assert known.status == "error" and "같은 이름" not in known.error and "이 경로는" not in known.error   # 인덱스가 아는 경로 — 커밋이 다른 것이지 경로가 틀린 게 아니다


# ── R3-3 ① — code.uses에 클래스 이름 ──

async def test_code_uses에_클래스_이름을_주면_code_resources로_안내한다(flow_code):
    """측정 #9 P1 6: 케이스 블록의 `쓴 쪽: <클래스>`를 보고 리드가 `code.uses <클래스>`를 냈다(r2·r3) — 클래스는 자원이 아니다. 어디로
    가야 하는지까지 말한다(서비스 이름 때와 같은 이유)."""
    from src.knowledge import index as ix

    class Src:
        FILES = {"batch/__init__.py": "",
                 "batch/refresh.py": "class SummaryRefresh:\n    def _run(self, redis):\n        return redis.get('alarm:source')\n"}

        async def files(self):
            return sorted(self.FILES)

        async def read(self, path):
            return self.FILES.get(path)

    flow_code.attach_index(await ix.build_index({"dt-core": Src()}, commits={"dt-core": "c0ffee"}))
    got = await flow_code.uses("SummaryRefresh")
    assert got.status == "error" and "클래스 이름이다" in got.error and "code.resources name='SummaryRefresh'" in got.error
    assert "인덱스에 없다" in (await flow_code.uses("없는이름")).error


# ── R3-3 ② — 클래스 → 서비스 ──

async def test_class_services는_클래스_이름을_그_파일의_서비스에_잇는다(flow_code):
    from src.knowledge import index as ix

    class Src:
        FILES = {"batch/__init__.py": "", "batch/refresh.py": "class SummaryRefresh:\n    pass\n\n\nclass Other:\n    pass\n"}

        async def files(self):
            return sorted(self.FILES)

        async def read(self, path):
            return self.FILES.get(path)

    assert flow_code.class_services() == {}
    flow_code.attach_index(await ix.build_index({"dt-core": Src()}, commits={"dt-core": "c0ffee"}))
    assert flow_code.class_services() == {"SummaryRefresh": ("sink",), "Other": ("sink",)}        # flow_code 토폴로지는 dt-core에 sink 하나


# ── R3-3 ②-b — code.resources service= ──

async def test_code_resources는_service로_레포를_좁히고_같은_이름이_두_서비스에_있으면_그렇게_안내한다(clock):
    """측정 #9 P1 4: 같은 클래스 이름이 두 레포에 있고 `파일:qualname`도 같아 그 안내로는 못 골랐다. `service=`로 레포를 좁힌다 — 걷기가
    선언 서비스로 가른 뒤 그 인자로 묻고, 사람은 CLI `--service`로. R3-4 ①(측정 #10 P0 2·P1 6·7): 한 레포를 여러 서비스가 `path` 없이
    공유하면 `owner`가 못 가른다 — `class_services`는 그 파일을 버리지 않고 **그 레포의 서비스 전부**로 잇고, 안내는 레포 단위로 세며,
    `repo=`로도 좁힌다. `code.uses`도 `service=`를 받는다(리드가 `code.resources`의 인자를 여기에도 냈다가 거부당했다)."""
    from src.domain.actions import action_problem
    from src.infrastructure.deployed_code import DeployedCode
    from src.knowledge import index as ix
    from src.knowledge.flow import Name
    from src.knowledge.schema import Deployment, Service, Topology

    class Src:
        def __init__(self, body):
            self.FILES = {"pipe/__init__.py": "", "pipe/job.py": body}

        async def files(self):
            return sorted(self.FILES)

        async def read(self, path):
            return self.FILES.get(path)

    body = "class Refresh:\n    def _run(self, redis):\n        return redis.get('alarm:source')\n"
    # dt-proc은 서비스 둘(processor·p2)이 `path` 없이 공유한다 — 사내 처리기 레포의 모양(서비스 5개)
    topology = Topology(services={"collector": Service(repo="dt-col", role="모은다"), "processor": Service(repo="dt-proc", role="가공한다"),
                                  "p2": Service(repo="dt-proc", role="가공한다")}, config_paths=LAYERS)
    code = DeployedCode(object(), topology, Deployment(), gbm="mx", fct="gumi", clock=clock)
    assert code.service_repos() == {"collector": "dt-col", "processor": "dt-proc", "p2": "dt-proc"}
    code.attach_index(await ix.build_index({"dt-col": Src(body), "dt-proc": Src(body)}, commits={"dt-col": "c1", "dt-proc": "c2"},
                                           names=[Name("rediskey", "alarm:source", "redis_key.alarm_source")]))
    assert code.class_services() == {"Refresh": ("collector", "p2", "processor")}               # 못 가른 파일 → 그 레포의 서비스 전부
    many = await code.resources("Refresh")
    assert many.status == "error" and "여럿" in many.error
    assert "같은 이름이 레포 2곳에 있다 — repo= 인자(또는 그 레포의 서비스로 service=)로 고른다: dt-col(collector), dt-proc(p2, processor)" in many.error
    one = await code.resources("Refresh", service="processor")
    assert one.status == "ok" and one.data.splitlines()[0].startswith("pipe.job.Refresh (pipe/job.py:L1) [dt-proc]")
    assert "service=processor" in one.source
    bad = await code.resources("Refresh", service="nope")
    assert bad.status == "error" and "없는 서비스" in bad.error
    byrepo = await code.resources("Refresh", repo="dt-proc")
    assert byrepo.status == "ok" and byrepo.data == one.data and "repo=dt-proc" in byrepo.source
    assert "없는 레포 — nope. 아는 것: dt-col, dt-proc" in (await code.resources("Refresh", repo="nope")).error
    assert action_problem("code.resources", {"name": "Refresh", "service": "processor"}) is None          # 등재 목록의 선택 인자
    assert action_problem("code.resources", {"name": "Refresh", "repo": "dt-proc"}) is None
    # code.uses service= — 그 서비스의 레포 안에서만
    everywhere = await code.uses("alarm:source")
    assert everywhere.status == "ok" and "[dt-col" in everywhere.data and "[dt-proc" in everywhere.data
    narrowed = await code.uses("alarm:source", service="collector")
    assert narrowed.status == "ok" and "[dt-col" in narrowed.data and "[dt-proc" not in narrowed.data and "service=collector" in narrowed.source
    assert "없는 서비스" in (await code.uses("alarm:source", service="nope")).error
    assert action_problem("code.uses", {"name": "alarm:source", "service": "collector"}) is None


# ── R3-3 ④-a — code.read line= : 그 줄을 품은 함수 전체 ──

async def test_code_read에_line을_주면_그_줄을_품은_가장_안쪽_함수_전체를_준다(tmp_path, flow_code):
    """걷기가 잡은 리터럴 줄(③)의 다음 홉은 "그 줄을 품은 함수"다(사람 결정). 인덱스의 심볼 줄 범위로 가장 안쪽 함수·메서드·클래스를
    통째로 — 줄 둘레 40줄은 함수가 길면 잘리고 짧으면 옆 함수를 섞는다. 인덱스에 그 줄을 품은 심볼이 없으면 줄 둘레로."""
    from src.domain.actions import action_problem
    from src.knowledge import index as ix

    text = "class Job:\n    def a(self):\n        return 1\n\n    def b(self):\n        x = 1\n        return x\n\n\ndef top():\n    pass\n"
    root = tmp_path / "dt-core"
    (root / "jobs").mkdir(exist_ok=True)
    (root / "jobs" / "run2.py").write_text(text, encoding="utf-8")
    git("add", "-A", cwd=root)
    git("commit", "-qm", "fn", cwd=root)

    class Src:
        FILES = {"jobs/__init__.py": "", "jobs/run2.py": text}

        async def files(self):
            return sorted(self.FILES)

        async def read(self, path):
            return self.FILES.get(path)

    blind = await flow_code.read("sink", "jobs/run2.py", line=6)
    assert blind.status == "ok" and "줄 둘레" in blind.source and blind.data == text.rstrip("\n")                 # 인덱스 없음 → 둘레(파일이 짧다)
    flow_code.attach_index(await ix.build_index({"dt-core": Src()}, commits={"dt-core": "c0ffee"}))
    got = await flow_code.read("sink", "jobs/run2.py", line=6)
    assert got.status == "ok" and got.data == "    def b(self):\n        x = 1\n        return x"
    assert "L5-L7" in got.source and "jobs.run2.Job.b 전체" in got.source and got.envelope.complete
    whole = await flow_code.read("sink", "jobs/run2.py", line=1)
    assert whole.data.startswith("class Job:") and whole.data.endswith("return x") and "jobs.run2.Job 전체" in whole.source  # 클래스 줄은 클래스
    between = await flow_code.read("sink", "jobs/run2.py", line=9)
    assert between.status == "ok" and "품은 함수가 인덱스에 없어 줄 둘레" in between.source
    bad = await flow_code.read("sink", "jobs/run2.py", line=0)
    assert bad.status == "error" and "1 이상" in bad.error
    assert action_problem("code.read", {"service": "sink", "path": "jobs/run2.py", "line": 6}) is None       # 등재 목록의 선택 인자


# ── R3-4 ③ → R3-5 ③ — 단일값 검사의 범위와 짝 ──

REGISTRY = (
    'import pipe.filters as flt\n'
    'from pipe.filters import StateFilter\n'
    'from pipe.shapes import ShapeFilter\n'
    '\n'
    'register(component="state_filter")(StateFilter)\n'                                        # (a) 한 줄 단순 이름
    'register(component="state_filter", gbm="mx", factory="gumi")(flt.SiteFilter)\n'            # (b) 사이트 인자 + (c) 점 표기
    'register(component="state_filter", gbm="mx", factory="other")(flt.OtherFilter)\n'           # (b) 다른 사이트 — 후보 아님
    'register(\n'
    '    component="shape_filter",\n'
    ')(\n'
    '    ShapeFilter\n'                                                                           # (d) 여러 줄
    ')\n'
    'HELP = """예시: @register(component="doc_only")(Cls) — 문서 문자열, 등록 아님"""\n'
    'register(component="ghost")(GhostFilter)\n'                                                 # 인덱스에 없는 클래스 — 못 이음
)
FILES = {"pipe/__init__.py": "",
         "pipe/job.py": 'class Job:\n    def _run(self, rows):\n        self.components.get("shape_filter")\n'
                        '        rows = self.components.get("state_filter").apply(rows)\n        self.components.get("ghost")\n        kind = self.cfg.get("kind")\n'
                        '        if "-" == rows[0].get("state"):\n            return []\n        return rows\n',
         "pipe/filters.py": 'class StateFilter:\n    def apply(self, rows):\n        return [r for r in rows if r["state"] != "-"]\n\n\n'
                            'class SiteFilter:\n    def apply(self, rows):\n        return [r for r in rows if r.get("state") != "-" and r["kind"] != "x"]\n\n\n'
                            'class OtherFilter:\n    def apply(self, rows):\n        return [r for r in rows if r["other"] == "-"]\n',
         "pipe/shapes.py": 'class ShapeFilter:\n    def apply(self, rows):\n        return rows\n',
         "pipe/registry.py": REGISTRY,
         "pipe/other.py": 'DEFAULTS = {"state": "-"}\n\n\ndef lookup(r):\n    return r.get("state")\n',                 # 사전 리터럴 — 비교식이 아니다
         "config/gbm/mx.json": '{"state": "-", "k": {"state": "-"}}\n',                                                  # config — 범위 밖
         "pipe/var.py": 'class Var:\n    def _run(self, name):\n        self.components.get("state_filter")\n        return self.components.get(name)\n',
         # 변수가 같은 함수의 컴프리헨션에서 문자열 리터럴 튜플을 도는 대상(R3-5m ①, 측정 #23 `<지그 클래스>`의 유력한 줄) — 그 리터럴 전부로 잇는다
         "pipe/looper.py": ('class Looper:\n    def _run(self, rows):\n        self.components.get("ghost")\n'
                            '        return [self.components.get(key).apply(rows) for key in ("state_filter", "shape_filter")]\n'),
         # 인자 기본값이 리터럴이고 범위 안 호출이 그 인자를 안 넘긴다 — 그 리터럴로 잇는다(R3-5e ③). Passer는 다른 값을 넘겨 못 잇는다.
         "pipe/dflt.py": ('class Dflt:\n    def _run(self, rows, shape="shape_filter"):\n        rows = self.components.get("state_filter").apply(rows)\n'
                          '        return self.components.get(shape).apply(rows)\n'),
         "pipe/passer.py": 'from pipe.dflt import Dflt\n\n\nclass Passer(Dflt):\n    def go(self, rows):\n        return self._run(rows, "state_filter")\n',
         # 실코드 모양(측정 #16 P0-3): `get(<변수>)`를 품은 부모에는 기본값이 없고 기본값은 재정의에 있으며 재정의가 super()로 그 인자를 넘긴다(R3-5f ②).
         "pipe/based.py": 'class Based:\n    def _run(self, rows, shape):\n        return self.components.get(shape).apply(rows)\n',
         "pipe/overrider.py": ('from pipe.based import Based\n\n\nclass Overrider(Based):\n    def _run(self, rows, shape="shape_filter"):\n'
                               '        return super()._run(rows, shape)\n'),
         # pandas 병합식(R3-5g ④ — 사람 결정 10-20: 사내 병합식은 pandas merge). 범위 파일의 병합식을 어댑터가 뽑아 걷기에 준다.
         "pipe/joiner.py": ('import pandas as pd\n\n\nclass Joiner:\n    def _run(self, rows, ref):\n'
                            '        return pd.DataFrame(rows).merge(pd.DataFrame(ref), left_on="alarm_code", right_on="code").to_dict("records")\n')}


class _FilterSrc:
    async def files(self):
        return sorted(FILES)

    async def read(self, path):
        return FILES.get(path)


def test_registrations는_AST로_네_모양의_등록을_읽고_문서_문자열_속_예시는_등록으로_안_센다():
    """사람 결정(10-15): 등록 모음 파일의 모양은 (a) 한 줄 단순 이름, (b) 사이트 인자, (c) 점 표기(import 별칭), (d) 여러 줄 — 정규식은 (c)(d)를 놓치고
    문서 문자열 속 `@register` 예시를 등록으로 센다. AST: `register` 호출의 `component` 상수 + 바깥 호출 인자(Name, 또는 Attribute의 끝 이름 — 별칭은 모듈)."""
    from src.infrastructure.deployed_code import registrations
    got = [(r.component, r.cls, r.module, r.site, r.line) for r in registrations("pipe/registry.py", REGISTRY)]
    assert got == [("state_filter", "StateFilter", None, {}, 5),
                   ("state_filter", "SiteFilter", "pipe.filters", {"gbm": "mx", "factory": "gumi"}, 6),
                   ("state_filter", "OtherFilter", "pipe.filters", {"gbm": "mx", "factory": "other"}, 7),
                   ("shape_filter", "ShapeFilter", None, {}, 8),
                   ("ghost", "GhostFilter", None, {}, 14)]
    deco = "@register(component=\"x\")\nclass Deco:\n    pass\n"
    assert [(r.component, r.cls, r.line) for r in registrations("d.py", deco)] == [("x", "Deco", 2)]        # 데코레이터 형도 같은 모양
    assert registrations("bad.py", "def (:\n") == []                                                      # 못 읽는 파일은 등록 없음(던지지 않는다)


async def test_filter_lines는_이_사이트의_등록이_가리키는_클래스_파일을_범위로_비교식을_먼저_뽑아_단일값_전부와_맞춘다(clock):
    """측정 #10 P0 1 → #11 P0 3: 범위는 등록 **줄**의 파일이 아니라 `register(component="X")(<클래스>)`의 클래스를 인덱스로 푼 파일. 사이트 인자가 전부
    이 사이트 값과 같은 등록만 후보이고 그중 명시 인자가 많은 것(같으면 여럿). 비교식을 먼저 뽑아 단일값 전부와 맞춘다(상한 없음). 못 이은 것(변수·
    등록 없음·인덱스에 없음)은 `unlinked`. 던지지 않는다 — 조회가 안 되면 `problem`."""
    from src.domain.envelope import ProbeResult
    from src.infrastructure.deployed_code import DeployedCode, comparison_lines, comparison_pairs, component_names
    from src.knowledge import index as ix
    from src.knowledge.schema import Deployment, Service, Topology

    class Reader:
        def __init__(self, ok=True):
            self.ok = ok

        async def snapshot(self, repo, commit):
            return (ProbeResult.succeeded(dict(FILES), source="s", clock=clock) if self.ok
                    else ProbeResult.failed("옛 git", source="s", clock=clock))

    topology = Topology(services={"processor": Service(repo="dt-proc", role="가공한다")})
    code = DeployedCode(Reader(), topology, Deployment(), gbm="mx", fct="gumi", clock=clock)
    assert (await code.filter_lines("Job", fields={"state": "-"})).problem == "심볼 인덱스가 없다"
    index = await ix.build_index({"dt-proc": _FilterSrc()}, commits={"dt-proc": "c2"})
    code.attach_index(index)
    scan = await code.filter_lines("Job", fields={"state": "-", "kind": "x"})
    assert scan.problem == "" and scan.checked == ["state", "kind"] and scan.read == ["state", "kind"]
    # 코드가 읽는 필드(R3-5z ⑧ — 날짜 줄이 쓴다) = 대조할 필드 중 범위 파일에 이름이 리터럴로 든 것. 범위 밖(config·다른 모듈)은 안 센다.
    assert (await code.filter_lines("Job", fields={"state": "", "other": "", "nowhere": "", "k": ""})).read == ["state", "other"]
    assert scan.files == ["pipe/job.py", "pipe/shapes.py", "pipe/filters.py"] and scan.linked == ["shape_filter", "state_filter"]
    # 범위는 **파일**(사람 결정) — 사이트 인자가 맞는 등록(SiteFilter)의 파일에 (a)의 StateFilter도 있어 그 줄(L3)도 든다. 두 필드가 한 줄의 비교식에 각각
    assert [(h.path, h.line, h.field, h.value) for h in scan.hits] == [("pipe/job.py", 7, "state", "-"), ("pipe/filters.py", 3, "state", "-"),
                                                                       ("pipe/filters.py", 8, "state", "-"), ("pipe/filters.py", 8, "kind", "x")]   # 파일 차례: 클래스 → 이은 것
    assert scan.hits[2].text == 'return [r for r in rows if r.get("state") != "-" and r["kind"] != "x"]' and scan.hits[0].repo == "dt-proc"
    assert [h.op for h in scan.hits] == ["==", "!=", "!=", "!="]                                  # 뒤집힌 `"-" == …`도 연산자 그대로(R3-5l ②)
    # 뒤 칸의 자리는 등록 줄이 아니라 **클래스**의 자리 — 나쁜 필드 이름이 리터럴로 든 파일 먼저
    assert [(h.path, h.line) for h in scan.linked_at] == [("pipe/filters.py", 6), ("pipe/shapes.py", 1)] and "register(component='state_filter')" in scan.linked_at[0].text
    assert scan.unlinked == ["ghost: GhostFilter(인덱스에 없음)"]                                                 # 사전 get("kind")은 등록이 없다 — 못 이음 아님
    plain = await code.filter_lines("Job", fields={})
    assert plain.hits == [] and plain.checked == [] and [(h.path, h.line) for h in plain.linked_at] == [("pipe/shapes.py", 1), ("pipe/filters.py", 6)]   # 필드 없으면 부른 차례
    assert (await code.filter_lines("Job", fields={"state": "x"})).hits == []
    var = await code.filter_lines("Var", fields={"state": "-"})
    assert var.files == ["pipe/var.py", "pipe/filters.py"] and var.unlinked == ["변수 name"] and [h.line for h in var.hits] == [3, 8]
    # 기본값 리터럴로 이은 변수(R3-5e ③) — 못 이음이 아니고 그 컴포넌트 파일이 범위에 든다; 범위 안 호출이 리터럴을 넘기면 그 리터럴로
    dflt = await code.filter_lines("Dflt", fields={"state": "-"})
    assert dflt.unlinked == [] and dflt.linked == ["state_filter", "shape_filter"] and dflt.files == ["pipe/dflt.py", "pipe/filters.py", "pipe/shapes.py"]
    # 리터럴 튜플을 도는 변수(R3-5m ①) — 못 이음이 아니고 그 리터럴들의 컴포넌트 파일이 전부 범위에 든다
    looper = await code.filter_lines("Looper", fields={"state": "-"})
    assert "변수 key" not in looper.unlinked and looper.linked == ["state_filter", "shape_filter"]
    assert looper.files == ["pipe/looper.py", "pipe/filters.py", "pipe/shapes.py"] and [h.line for h in looper.hits] == [3, 8]
    passer = await code.filter_lines("Passer", fields={"state": "-"})
    assert passer.unlinked == [] and passer.linked == ["state_filter"] and passer.files == ["pipe/passer.py", "pipe/dflt.py", "pipe/filters.py"]
    # 기본값 없는 부모 + 기본값 있는 재정의가 super()로 넘김(실코드 모양, R3-5f ②) — 재정의의 기본값으로 잇는다
    over = await code.filter_lines("Overrider", fields={"state": "-"})
    assert over.unlinked == [] and over.linked == ["shape_filter"] and over.files == ["pipe/overrider.py", "pipe/based.py", "pipe/shapes.py"]
    # 범위 파일의 pandas 병합식(R3-5g ④-a) — 걷기가 두 입력의 그 필드 값이 겹치는지 센다. 병합식이 없는 클래스는 빈 목록.
    joiner = await code.filter_lines("Joiner")
    assert [(m.path, m.line, m.left, m.right, m.how) for m in joiner.merges] == [("pipe/joiner.py", 6, ["alarm_code"], ["code"], "inner")]
    assert joiner.merges[0].text.startswith("return pd.DataFrame(rows).merge(") and over.merges == []
    assert joiner.merges[0].chained == ("to_dict", "records")                                     # 이어진 호출(R3-5h ②) — 후보일 뿐, 걷기가 비교식으로 가린다
    assert "인덱스에 없다" in (await code.filter_lines("Nope", fields={})).problem
    assert "없는 서비스" in (await code.filter_lines("Job", fields={}, service="nope")).problem
    assert "없는 레포" in (await code.filter_lines("Job", fields={}, repo="nope")).problem
    assert (await code.filter_lines("Job", fields={}, service="processor")).files[0] == "pipe/job.py"
    assert (await code.filter_lines("Job", fields={}, repo="dt-proc")).files[0] == "pipe/job.py"
    broken = DeployedCode(Reader(ok=False), topology, Deployment(), gbm="mx", fct="gumi", clock=clock)
    broken.attach_index(index)
    assert (await broken.filter_lines("Job", fields={"state": "-"})).problem == "dt-proc의 스냅샷을 못 받았다"
    # 다른 사이트면 (b)의 다른 등록 — 후보가 없으면 "이 사이트의 등록 없음"
    other = DeployedCode(Reader(), topology, Deployment(), gbm="mx", fct="other", clock=clock)
    other.attach_index(index)
    assert [(h.path, h.line) for h in (await other.filter_lines("Job", fields={})).linked_at] == [("pipe/shapes.py", 1), ("pipe/filters.py", 11)]
    third = DeployedCode(Reader(), topology, Deployment(), gbm="mx", fct="third", clock=clock)
    third.attach_index(index)
    scan3 = await third.filter_lines("Job", fields={})
    assert [(h.path, h.line) for h in scan3.linked_at] == [("pipe/shapes.py", 1), ("pipe/filters.py", 1)]        # 사이트 인자 없는 (a)만 후보
    # 순수 조각 — 짝 전부, 특정 짝, 컴포넌트 이름(같은 수신자의 변수만 "못 이음")
    text = 'x = {"f": "v"}\n# r["f"] != "v"\nok = r["f"] != "v"\nrev = "v" == r.get("f", None)\nnm = r[f] != "v"\nraw = r["f"] != v\nat = getattr(r, "f") == "v"\n'
    # 연산자도 사실로(R3-5l ②) — 거르는 쪽(`!=`)인지는 걷기가 정한다
    assert comparison_pairs(text) == [(3, "f", "v", "!=", 'ok = r["f"] != "v"'), (4, "f", "v", "==", 'rev = "v" == r.get("f", None)'),
                                      (7, "f", "v", "==", 'at = getattr(r, "f") == "v"')]
    assert comparison_lines(text, "f", "v") == [(3, 'ok = r["f"] != "v"'), (4, 'rev = "v" == r.get("f", None)'), (7, 'at = getattr(r, "f") == "v"')]
    assert component_names('a = reg.get("x")\nb = reg.get(\'y\', None)\nc = reg.get(key)\nd = reg.get("x")\ne = cfg.get(other)\n') == (["x", "y"], ["key"])



# ── R3-5d ③ — 상속: 부모 클래스의 자원과 파일 ──

async def test_code_resources는_부모_클래스의_멤버_자원까지_세고_어느_부모의_것인지_적는다(flow_code):
    """측정 #13 추가분 3: 읽기가 부모(믹스인)의 `_run`에 있는 클래스는 "인덱스 자원이 자기 출력뿐"이었다(`<BMS 배지>` 5종). 인덱스는 처음부터
    `inherits` 엣지를 저장하니 그 엣지로 부모의 멤버까지 — 줄의 메서드 자리가 부모의 것이라 어느 부모인지 보인다. 순환은 한 번만."""
    from src.knowledge import index as ix
    from src.knowledge import query as qy
    from src.knowledge.flow import Name

    idx = await ix.build_index({"dt-core": _WithBase()}, names=[Name("rediskey", "alarm:source:{line}", "redis_key.alarm_source"),
                                                                Name("topic", "mx.alarm.main", "infra.kafka.producer.topic.topic1")],
                               commits={"dt-core": "c0ffee"})
    flow_code.attach_index(idx)
    sub = await flow_code.resources("Sub")
    assert sub.status == "ok" and sub.data.splitlines()[0].startswith("batch.sub.Sub (batch/sub.py:L4)")
    assert "  부모 클래스의 자원 포함: batch.mid.Mid, batch.base.Base" in sub.data.splitlines()[1]
    assert "  읽기 1:" in sub.data and "alarm:source:{line} [rediskey] — batch.base.Base._run (batch/base.py:L3)" in sub.data
    assert "  쓰기 1:" in sub.data and "mx.alarm.main [topic] — batch.sub.Sub.handle (batch/sub.py:L6)" in sub.data
    base = await flow_code.resources("Base")
    assert "부모 클래스" not in base.data and "  읽기 1:" in base.data                                       # 부모가 없으면 줄도 없다
    sid = next(s.id for s in idx.symbols if s.kind == "class" and s.name == "Sub")
    assert [idx.symbols[a].name for a in qy.ancestors(idx, sid)] == ["Mid", "Base"]                       # 가까운 것부터
    loop = next(s.id for s in idx.symbols if s.kind == "class" and s.name == "A")
    assert [idx.symbols[a].name for a in qy.ancestors(idx, loop)] == ["B"]                                   # 순환은 한 번만


async def test_filter_lines의_범위와_컴포넌트_링크에_부모_클래스_파일이_든다(clock):
    """측정 #13 추가분 3: 단일값 검사 범위에 부모 믹스인 파일이 없었다 — 비교식이 거기 있으면 못 잡는다. 부모의 `_run`이 부르는 `get("X")`도 링크다."""
    from src.domain.envelope import ProbeResult
    from src.infrastructure.deployed_code import DeployedCode
    from src.knowledge import index as ix
    from src.knowledge.schema import Deployment, Service, Topology

    # `Audit.audit`은 Child의 진입에서 안 닿는 부모 메서드(다른 자식 Keeper만 부른다) — 그 파일의 비교식은 범위 밖이다(R3-5e ②).
    files = {**FILES, "pipe/base.py": 'class JobBase:\n    def _run(self, rows):\n        rows = self.components.get("shape_filter").apply(rows)\n'
                                       '        return [r for r in rows if r["state"] != "-"]\n',
             "pipe/mixin.py": 'class Audit:\n    def audit(self, rows):\n        return [r for r in rows if r["state"] != "-"]\n',
             "pipe/keeper.py": "from pipe.mixin import Audit\n\n\nclass Keeper(Audit):\n    def run(self, rows):\n        return self.audit(rows)\n",
             "pipe/child.py": "from pipe.base import JobBase\nfrom pipe.mixin import Audit\n\n\nclass Child(JobBase, Audit):\n    pass\n"}

    class Src:
        async def files(self):
            return sorted(files)

        async def read(self, path):
            return files.get(path)

    class Reader:
        async def snapshot(self, repo, commit):
            return ProbeResult.succeeded(dict(files), source="s", clock=clock)

    code = DeployedCode(Reader(), Topology(services={"processor": Service(repo="dt-proc", role="가공한다")}), Deployment(), gbm="mx", fct="gumi", clock=clock)
    code.attach_index(await ix.build_index({"dt-proc": Src()}, commits={"dt-proc": "c2"}))
    scan = await code.filter_lines("Child", fields={"state": "-"})
    assert scan.files == ["pipe/child.py", "pipe/base.py", "pipe/shapes.py"] and scan.linked == ["shape_filter"]
    assert [(h.path, h.line) for h in scan.hits] == [("pipe/base.py", 4)] and "pipe/mixin.py" not in scan.files



async def test_code_resources는_진입에서_호출_그래프로_닿는_부모_메서드의_자원만_센다(flow_code):
    """측정 #15 P0-2: 부모 믹스인의 멤버 자원을 전부 붙이니 `<근무일 키>` 읽기가 홉 29/33에 실렸다 — 그 메서드를 부르는 파일은 75개 중 6개였고 정상 배지에
    가짜 멈춤 `키가 없다`가 났다. 진입 = 자기 메서드 + 호출 엣지가 하나도 없는 부모 메서드(프레임워크가 부르는 `_run`); 거기서 `calls`로 닿는 부모 메서드만.
    둘째 줄에 뺀 수를 적는다."""
    from src.knowledge import index as ix
    from src.knowledge.flow import Name

    idx = await ix.build_index({"dt-core": _WithBase()}, names=[Name("rediskey", "alarm:source:{line}", "redis_key.alarm_source"),
                                                                Name("rediskey", "workday:{line}", "redis_key.workday"),
                                                                Name("topic", "mx.alarm.main", "infra.kafka.producer.topic.topic1")],
                               commits={"dt-core": "c0ffee"})
    flow_code.attach_index(idx)
    sub = await flow_code.resources("Sub")
    assert sub.status == "ok" and "  읽기 1:" in sub.data and "workday" not in sub.data
    assert sub.data.splitlines()[1] == "  부모 클래스의 자원 포함: batch.mid.Mid, batch.base.Base · 진입에서 안 닿은 부모 메서드 1개 뺌"
    other = await flow_code.resources("Other")
    assert "  읽기 2:" in other.data and "workday:{line} [rediskey] — batch.base.Base.workday (batch/base.py:L7)" in other.data
    assert "뺌" not in other.data.splitlines()[1]



def test_get_변수가_같은_함수의_for나_컴프리헨션에서_문자열_리터럴_튜플을_도는_대상이면_그_리터럴_전부로_잇는다():
    """측정 #23 (3): `<지그 클래스>`의 `못 이음: 변수 key` — 유력한 줄은 `<인덱스>.get(key) for key in ("<a>", "<b>")`. 변수의 값은 그 리터럴들 전부라는 것이 AST
    사실이다(R3-5m ①). 전부-또는-전무: 묶음에 리터럴 아닌 원소가 있거나 같은 이름의 다른 묶음을 못 읽으면 못 잇는다. 호출이 그 반복 안에 있어야 한다 — 반복
    뒤의 `get(key)`는 마지막 값이라 안 잇는다. 런타임 객체의 속성(`get(handler.kind)`)은 변수 그대로."""
    from src.infrastructure.deployed_code import loop_links

    comp = 'class L:\n    def _run(self, rows):\n        return [self.c.get(key).apply(rows) for key in ("state_filter", "shape_filter")]\n'
    assert loop_links({"l.py": comp}) == {"key": ("state_filter", "shape_filter")}
    loop = 'class L:\n    def _run(self, rows):\n        out = []\n        for key in ["a", "b"]:\n            out.append(self.c.get(key))\n        return out\n'
    assert loop_links({"l.py": loop}) == {"key": ("a", "b")}
    nested = 'class L:\n    def _run(self, rows):\n        return [r for key in ("a",) for r in self.c.get(key).apply(rows) if r]\n'
    assert loop_links({"l.py": nested}) == {"key": ("a",)}
    # 같은 이름의 두 묶음은 합친다; 하나라도 못 읽으면(변수 묶음·리터럴 아닌 원소) 그 이름은 못 잇는다
    assert loop_links({"l.py": comp, "m.py": loop.replace("key", "key").replace('["a", "b"]', '("shape_filter", "c")')}) == {"key": ("state_filter", "shape_filter", "c")}
    assert loop_links({"l.py": comp, "m.py": 'class M:\n    def go(self):\n        return [self.c.get(key) for key in self.keys]\n'}) == {}
    assert loop_links({"l.py": 'class L:\n    def go(self, name):\n        return [self.c.get(key) for key in ("a", name)]\n'}) == {}
    # 반복 밖의 get(key)·반복 변수가 아닌 변수·런타임 객체의 속성은 안 잇는다; 깨진 파일은 없는 것
    assert loop_links({"l.py": 'class L:\n    def go(self):\n        for key in ("a",):\n            pass\n        return self.c.get(key)\n'}) == {}
    assert loop_links({"l.py": 'class L:\n    def go(self, msg):\n        handler = self.f.create(msg.code)\n        return self.c.get(handler.kind)\n'}) == {}
    assert loop_links({"l.py": 'class L:\n    def go(self):\n        return [self.c.get(key) for key in "state_filter"]\n'}) == {}      # 문자열 하나는 글자를 돈다
    assert loop_links({"bad.py": "def (:\n"}) == {}


def test_get_변수는_인자_기본값_리터럴로_잇되_범위_안_호출이_그_인자를_넘기면_안_잇는다():
    """측정 #15 P0-3: 부모 파일의 `get(<변수>)` 둘이 "못 이음"으로 세어져 N/N 대조에도 `미확인` 59행, `입력을 다 못 봤다(일부만 검사)` 6건. 사람 결정 10-19:
    변수가 그 호출을 품은 함수의 인자이고 기본값이 문자열 리터럴이며 호출이 그 인자를 안 넘기면 그 리터럴(AST 사실), 넘긴 값이 또 그런 인자면 한 단계 더.
    못 이으면 지금처럼."""
    from src.infrastructure.deployed_code import default_links

    base = 'class D:\n    def _run(self, rows, shape="shape_filter"):\n        return self.components.get(shape).apply(rows)\n'
    assert default_links({"d.py": base}) == {"shape": "shape_filter"}
    assert default_links({"d.py": base, "p.py": "class P(D):\n    def go(self, rows):\n        return self._run(rows)\n"}) == {"shape": "shape_filter"}
    # 호출이 리터럴을 넘기면 그 리터럴(AST 사실) — 둘이 다른 리터럴을 넘기거나 변수·식을 넘기면 못 잇는다
    assert default_links({"d.py": base, "p.py": 'class P(D):\n    def go(self, rows):\n        return self._run(rows, "other")\n'}) == {"shape": "other"}
    assert default_links({"d.py": base, "p.py": 'class P(D):\n    def go(self, rows):\n        return self._run(rows, shape="other")\n'}) == {"shape": "other"}
    assert default_links({"d.py": base, "p.py": 'class P(D):\n    def go(self, rows):\n        return self._run(rows, "other")\n',
                          "q.py": 'class Q(D):\n    def go(self, rows):\n        return self._run(rows, "third")\n'}) == {}
    assert default_links({"d.py": base, "p.py": 'class P(D):\n    def go(self, rows):\n        return self._run(rows, pick())\n'}) == {}
    # 넘긴 것이 그 함수의 같은 기본값 인자면 한 단계 더 — 그 위에서 아무도 안 넘기면 그 기본값, 넘기면 그 값
    chain = 'class P(D):\n    def go(self, rows, shape="shape_filter"):\n        return self._run(rows, shape)\n'
    assert default_links({"d.py": base, "p.py": chain}) == {"shape": "shape_filter"}
    assert default_links({"d.py": base, "p.py": chain, "q.py": 'class Q(P):\n    def run(self, rows):\n        return self.go(rows, "other")\n'}) == {"shape": "other"}
    # 기본값이 없거나 리터럴이 아니면, 변수가 인자가 아니면 못 잇는다; 깨진 파일은 없는 것
    assert default_links({"v.py": "class V:\n    def _run(self, name):\n        return self.components.get(name)\n"}) == {}
    # 측정 #16 P0-3(실코드, 사람 결정 10-20): 기본값 없는 부모 + 기본값 있는 재정의가 super()로 그 인자를 넘김 + 인자 없이 부르는 하위 클래스 — 이름 단위로 푼다.
    # super() 전달은 호출이 아니고, 안 넘긴 호출은 같은 이름 정의들의 기본값(하나일 때만)을 쓴다.
    parent = "class B:\n    def _run(self, rows, shape):\n        return self.components.get(shape).apply(rows)\n"
    mid = 'class M(B):\n    def _run(self, rows, shape="shape_filter"):\n        return super()._run(rows, shape)\n'
    leaf = "class L(M):\n    def go(self, rows):\n        return self._run(rows)\n"
    assert default_links({"b.py": parent, "m.py": mid, "l.py": leaf}) == {"shape": "shape_filter"}
    assert default_links({"b.py": parent, "m.py": mid}) == {"shape": "shape_filter"}                                   # 부르는 쪽이 없어도 재정의의 기본값
    assert default_links({"b.py": parent, "m.py": mid, "l.py": 'class L(M):\n    def go(self, rows):\n        return self._run(rows, "other")\n'}) == {"shape": "other"}
    narrow = 'class N(B):\n    def _run(self, rows, shape="narrow"):\n        return super()._run(rows, shape)\n'
    assert default_links({"b.py": parent, "m.py": mid, "n.py": narrow}) == {}                                       # 재정의 둘의 기본값이 다르다
    assert default_links({"b.py": parent, "m.py": mid, "n.py": narrow, "l.py": leaf}) == {}                         # 안 넘긴 호출이 있어도 하나를 고르지 않는다
    assert default_links({"b.py": parent, "l.py": leaf}) == {}                                                         # 기본값이 어디에도 없다
    assert default_links({"v.py": "class V:\n    def _run(self, name=NAME):\n        return self.components.get(name)\n"}) == {}
    assert default_links({"v.py": "class V:\n    def _run(self):\n        name = pick()\n        return self.components.get(name)\n"}) == {}
    assert default_links({"v.py": "class V(:\n"}) == {}


def test_merge_pairs는_pandas_병합식의_키_필드와_how를_뽑는다():
    """측정 #17 사람 결정(10-20): P1-5 조인의 동결을 푼다 — 사내 병합식은 pandas `merge`. `on`·`left_on`/`right_on`(문자열·문자열 목록)과 `how`(없으면
    inner)를 AST로 뽑는다. 키가 변수면 모른다(실행이 아니라 사실만). 깨진 파일은 빈 목록."""
    from src.infrastructure.deployed_code import merge_pairs

    text = ('import pandas as pd\n'
            'def f(a, b, k):\n'
            '    x = a.merge(b, on="ws")\n'
            '    y = pd.merge(a, b, left_on=["ws", "d"], right_on=["code", "d"], how="left")\n'
            '    z = a.merge(b, on=k)\n'
            '    w = a.merge(b, left_on="ws")\n'
            '    v = a.merge(b, on="ws", how="outer").pipe(fill_blanks, "-")\n'
            '    u = a.merge(b, on="ws").to_dict("records")\n'
            '    t = a.merge(b, on="ws").replace("x", "y")\n'
            '    return x, y, z, w, v, u, t\n')
    # 결과에 바로 이어진 호출의 문자열 인자 하나(R3-5h ②) — 채움값 후보. 호출 이름은 정하지 않는다(어느 호출이든 그 값이 비교식에 있을 때만 뜻이 있다);
    # 문자열 인자가 둘이면 모른다.
    assert merge_pairs(text) == [(3, ("ws",), ("ws",), "inner", 'x = a.merge(b, on="ws")', None),
                                 (4, ("ws", "d"), ("code", "d"), "left", 'y = pd.merge(a, b, left_on=["ws", "d"], right_on=["code", "d"], how="left")', None),
                                 (7, ("ws",), ("ws",), "outer", 'v = a.merge(b, on="ws", how="outer").pipe(fill_blanks, "-")', ("pipe", "-")),
                                 (8, ("ws",), ("ws",), "inner", 'u = a.merge(b, on="ws").to_dict("records")', ("to_dict", "records")),
                                 (9, ("ws",), ("ws",), "inner", 't = a.merge(b, on="ws").replace("x", "y")', None)]
    assert merge_pairs("def f(:\n") == [] and merge_pairs("") == []


# ── R3-5v ② — 다른 사이트 값이 댄 쓴 쪽이 이 사이트에서 도는가 ──

async def test_pipeline_here는_이_사이트_병합_config의_켜짐을_보고_GBM_층에서만_켜졌으면_배포_커밋의_클래스_정의를_본다(tmp_path, clock):
    """검토 회신(11-03) 3: 다른 사이트 값이 댄 쓴 쪽 `<포장 계획 클래스>`는 두 사이트에만 켜져 있었는데 이 사이트 키의 쓴 쪽으로 채워 토픽까지 이었다. 채우기
    전에 이 사이트의 병합 config에서 클래스 키 값이 그 클래스인 항목의 켜짐 값을 본다 — 없으면·꺼졌으면 그 사실. 켜짐이 GBM 층에서만 오면(사이트 층이 안 덮는다)
    이 사이트 배포 커밋의 그 클래스 파일에 정의가 있는지 git으로(`<PGM 클래스>`의 모양 — GBM 층의 항목은 모든 사이트에 같지만 배포 커밋은 사이트마다 다르다).
    사이트 층이 켰으면 그 사이트가 일부러 켠 것이라 git을 안 본다. 선언(토폴로지 `pipelines`)이 없으면 확인할 수 없다는 사실을 돌려준다."""
    from src.knowledge import index as ix
    from src.knowledge.schema import Pin, PipelineSpec

    root = make_git_repo(tmp_path / "dt-core", origin="https://git.example.com/team/dt-core")

    def write(path, value):
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(value if isinstance(value, str) else json.dumps(value), encoding="utf-8")

    def entry(cls, on):
        return {"enabled": on, "module": "jobs.x", "class": cls}

    write("config/gbm/mx.json", {"pipelines": {"seed": entry("Seeder", True), "pack": entry("Packer", False), "shape": entry("Shaper", False)}})
    write("config/factories/gumi/mx.json", {"pipelines": {"shape": {"enabled": True}}})
    write("config/factories/sevt/mx.json", {"pipelines": {"pack": {"enabled": True}}})
    files = {"jobs/__init__.py": "", "jobs/pack.py": "class Packer:\n    pass\n", "jobs/lonely.py": "class Lonely:\n    pass\n",
             "jobs/seed.py": "class OldSeeder:\n    pass\n"}
    for path, text in files.items():
        write(path, text)
    git("add", "-A", cwd=root)
    git("commit", "-qm", "old", cwd=root)
    old = git("rev-parse", "HEAD", cwd=root).stdout.strip()
    files["jobs/seed.py"] = "class OldSeeder:\n    pass\n\n\nclass Seeder:\n    pass\n"
    files["jobs/shape.py"] = "class Shaper:\n    pass\n"
    for path in ("jobs/seed.py", "jobs/shape.py"):
        write(path, files[path])
    git("add", "-A", cwd=root)
    git("commit", "-qm", "head", cwd=root)

    class _Head:
        async def files(self):
            return sorted(files)

        async def read(self, path):
            return files.get(path)

    topology = Topology(services={"jobs": Service(repo="dt-core", role="일을 한다")}, config_paths=LAYERS,
                        pipelines=PipelineSpec(class_key="class", enabled_key="enabled"))
    reader = RealCodeReader([RepoConfig(name="dt-core", path=str(root), url="https://git.example.com/team/dt-core")], clock=clock)
    index = await ix.build_index({"dt-core": _Head()}, commits={"dt-core": "head"})

    def code_at(deployment, topo=topology):
        made = DeployedCode(reader, topo, deployment, gbm="mx", fct="gumi", clock=clock)
        made.attach_index(index)
        return made

    here = code_at(Deployment())
    assert await here.pipeline_here("Seeder") == ""                       # GBM 층에서 켜졌고 배포 커밋(main)에 정의가 있다
    assert await here.pipeline_here("Shaper") == ""                       # 이 사이트 층이 켰다
    assert await here.pipeline_here("Packer") == "이 사이트 config에서 Packer 파이프라인이 꺼져 있다(pipelines.pack.enabled=false)"
    assert await here.pipeline_here("Lonely") == "이 사이트 config에 Lonely 파이프라인이 없다"
    behind = code_at(Deployment(sites={"gumi": {"jobs": Pin(commit=old, how="declared")}}))
    assert await behind.pipeline_here("Seeder") == f"이 사이트 배포 커밋 {old[:12]}의 jobs/seed.py에 Seeder 정의가 없다 — 아직 배포되지 않았을 수 있다"
    assert await behind.pipeline_here("Shaper") == ""                     # 사이트가 일부러 켠 것 — 배포 커밋을 안 본다
    bare = code_at(Deployment(), topology.model_copy(update={"pipelines": None}))
    assert await bare.pipeline_here("Seeder") == "이 사이트에서 도는지 확인할 선언이 없다(토폴로지 pipelines)"


# ── R3-5w ② — 라우터가 유형별로 나눠 보내는 토픽 ──

async def test_routed_types는_클래스가_라우터_유형표를_거쳐_받으면_섞인_유형_수와_그_클래스의_유형을_적는다(tmp_path, clock):
    """측정 #31 a: `<원천 토픽>`은 라우터가 여러 유형을 나눠 보내는 토픽이라 `정상 — 남은 메시지 10만`이 그 클래스 유형의 메시지가 오는지를 말하지 않았고 판정이
    `<처리 서비스>`를 탓했다. 라우터의 모양(검토 회신 11-03 4): 메시지의 유형 필드로 유형표 `(<유형 열거>.X, <파이프라인 열거>.Y, …)` 짝 목록에서 파이프라인
    이름을 꺼내 config 항목(클래스 키)의 파이프라인을 돌린다. 토폴로지 `pipelines.router`가 두 열거의 이름을 선언한다. 클래스의 항목 이름을 값으로 가진 파이프라인
    열거 멤버가 짝에 있으면 라우터를 거치는 클래스다 — `유형 <N>개가 섞인 토픽 — <그 클래스의 유형들> 유형의 메시지 수는 세지 않았다`. 짝에 없거나 유형이
    하나뿐이면 섞이지 않았다(빈 문자열). 선언이 없으면 모른다(빈 문자열 — 전처럼)."""
    from src.knowledge import index as ix
    from src.knowledge.schema import PipelineSpec, RouterSpec

    root = make_git_repo(tmp_path / "dt-core", origin="https://git.example.com/team/dt-core")

    def write(path, value):
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(value if isinstance(value, str) else json.dumps(value), encoding="utf-8")

    def entry(cls):
        return {"enabled": True, "module": "jobs.x", "class": cls}

    write("config/gbm/mx.json", {"pipelines": {"seed": entry("Seeder"), "pack": entry("Packer"), "lone": entry("Lonely"), "solo": entry("Solo")}})
    files = {"jobs/__init__.py": "",
             "jobs/kinds.py": ("from enum import Enum\n\n\nclass Kind(Enum):\n    COLOR = \"color\"\n    BOX = \"box\"\n    NOTE = \"note\"\n\n\n"
                               "class Flow(Enum):\n    SEED = \"seed\"\n    PACK = \"pack\"\n    SOLO = \"solo\"\n"),
             "jobs/route.py": ("from jobs.kinds import Flow, Kind\n\nPAIRS = [\n    (Kind.COLOR, Flow.SEED),\n    (Kind.BOX, Flow.PACK, Flow.SEED),\n"
                               "    (Kind.NOTE, Flow.PACK),\n]\n"),
             "jobs/seed.py": "class Seeder:\n    pass\n", "jobs/pack.py": "class Packer:\n    pass\n", "jobs/lonely.py": "class Lonely:\n    pass\n",
             "jobs/solo.py": "class Solo:\n    pass\n"}
    for path, text in files.items():
        write(path, text)
    git("add", "-A", cwd=root)
    git("commit", "-qm", "head", cwd=root)

    class _Head:
        async def files(self):
            return sorted(files)

        async def read(self, path):
            return files.get(path)

    topology = Topology(services={"jobs": Service(repo="dt-core", role="일을 한다")}, config_paths=LAYERS,
                        pipelines=PipelineSpec(class_key="class", enabled_key="enabled", router=RouterSpec(type_enum="Kind", pipeline_enum="Flow")))
    reader = RealCodeReader([RepoConfig(name="dt-core", path=str(root), url="https://git.example.com/team/dt-core")], clock=clock)
    index = await ix.build_index({"dt-core": _Head()}, commits={"dt-core": "head"})

    def code_at(topo=topology):
        made = DeployedCode(reader, topo, Deployment(), gbm="mx", fct="gumi", clock=clock)
        made.attach_index(index)
        return made

    here = code_at()
    # 측정 #33 1(R3-5z ④): 리드가 유형 이름을 토픽으로 넣었다 — 그 행이 유형은 토픽이 아니라고, 그 유형만 세는 읽기가 무엇인지 말한다.
    assert await here.routed_types("Seeder") == "유형 3개가 섞인 토픽 — BOX·COLOR 유형의 메시지 수는 세지 않았다(유형 이름은 토픽이 아니다 — 그 유형만 세는 읽기는 kafka.count_type {topic, class})"
    assert await here.routed_types("Packer") == "유형 3개가 섞인 토픽 — BOX·NOTE 유형의 메시지 수는 세지 않았다(유형 이름은 토픽이 아니다 — 그 유형만 세는 읽기는 kafka.count_type {topic, class})"
    assert await here.routed_types("Lonely") == ""                       # 짝에 없다 — 라우터를 거치지 않는다
    assert await here.routed_types("Solo") == ""                         # 열거 멤버는 있지만 짝에 없다
    assert await here.routed_types("Nobody") == ""                       # 파이프라인 항목이 없다
    # 유형표는 (레포, 커밋)마다 한 번만 푼다(R3-5x ③ — 측정 #32 사전 점검 3: 클래스마다 grep·show를 다시 띄워 걷기 하나에 35번, 약 1.3초). 클래스마다 다른
    # 것은 파이프라인 항목 이름뿐이다.
    calls = []

    class _Counting:
        def __getattr__(self, name):
            return getattr(reader, name)

        async def grep(self, repo, commit, patterns, **kwargs):
            calls.append(("grep", commit))
            return await reader.grep(repo, commit, patterns, **kwargs)

        async def show(self, repo, commit, path, **kwargs):
            if path.endswith(".py"):
                calls.append(("show", path))
            return await reader.show(repo, commit, path, **kwargs)

    counted = DeployedCode(_Counting(), topology, Deployment(), gbm="mx", fct="gumi", clock=clock)
    counted.attach_index(index)
    got = [await counted.routed_types(name) for name in ("Seeder", "Packer", "Lonely", "Solo")]
    assert got == [await here.routed_types(name) for name in ("Seeder", "Packer", "Lonely", "Solo")]
    assert [kind for kind, _ in calls].count("grep") == 1 and sorted(p for kind, p in calls if kind == "show") == ["jobs/kinds.py", "jobs/route.py"]
    # 확인이 실패하면(git grep 실패) 그 사실 — 빈 문자열이면 걷기가 정상이라 쓴다
    from src.domain.envelope import ProbeResult

    class _NoGrep:
        def __getattr__(self, name):
            return getattr(reader, name)

        async def grep(self, *args, **kwargs):
            return ProbeResult.failed("git down", source="grep", clock=clock)

    down = DeployedCode(_NoGrep(), topology, Deployment(), gbm="mx", fct="gumi", clock=clock)
    down.attach_index(index)
    assert await down.routed_types("Seeder") == "라우터 유형표를 확인하지 못했다(RuntimeError)"
    # 유형이 하나뿐인 짝 목록이면 섞이지 않았다
    files["jobs/route.py"] = "from jobs.kinds import Flow, Kind\n\nPAIRS = [(Kind.COLOR, Flow.SEED)]\n"
    write("jobs/route.py", files["jobs/route.py"])
    git("add", "-A", cwd=root)
    git("commit", "-qm", "one", cwd=root)
    assert await code_at().routed_types("Seeder") == ""
    # 선언이 없으면 모른다 — 전처럼
    bare = code_at(topology.model_copy(update={"pipelines": PipelineSpec(class_key="class", enabled_key="enabled")}))
    assert await bare.routed_types("Seeder") == ""



# ── R3-5y ③ — 유형 세기의 인자: 클래스 → 짝인 유형 멤버의 **값**, 선언한 유형 칸 ──

async def test_type_count_spec은_클래스와_짝인_유형_열거_멤버의_값과_선언한_유형_칸을_준다(tmp_path, clock):
    """측정 #32 회신의 답 2: 세는 유형은 유형표에서 그 클래스의 파이프라인과 짝인 유형 열거 멤버들이고, 메시지와 견주는 것은 멤버의 **값**이다(라우터가 그 값으로
    가른다 — 이름이 아니다). 리드는 값을 대지 않는다 — 클래스만, 값은 여기서. 유형 칸은 `pipelines.router.type_field`. 멤버 값이 리터럴이 아니면 셀 값을
    모른다. 유형 열거가 짝 목록과 다른 파일에 있어도 찾는다."""
    from src.knowledge import index as ix
    from src.knowledge.schema import PipelineSpec, RouterSpec

    root = make_git_repo(tmp_path / "dt-core", origin="https://git.example.com/team/dt-core")

    def write(path, value):
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(value if isinstance(value, str) else json.dumps(value), encoding="utf-8")

    write("config/gbm/mx.json", {"pipelines": {"seed": {"enabled": True, "class": "Seeder"}, "pack": {"enabled": True, "class": "Packer"},
                                               "lone": {"enabled": True, "class": "Lonely"}}})
    files = {"jobs/__init__.py": "",
             "jobs/kinds.py": ("from enum import Enum, auto\n\n\nclass Kind(Enum):\n    COLOR = \"color\"\n    BOX = 2\n    NOTE = auto()\n"),
             "jobs/flows.py": "from enum import Enum\n\n\nclass Flow(Enum):\n    SEED = \"seed\"\n    PACK = \"pack\"\n",
             "jobs/route.py": ("from jobs.flows import Flow\nfrom jobs.kinds import Kind\n\nPAIRS = [\n    (Kind.COLOR, Flow.SEED),\n    (Kind.BOX, Flow.PACK, Flow.SEED),\n"
                               "    (Kind.NOTE, Flow.PACK),\n]\n"),
             "jobs/seed.py": "class Seeder:\n    pass\n", "jobs/pack.py": "class Packer:\n    pass\n", "jobs/lonely.py": "class Lonely:\n    pass\n"}
    for path, text in files.items():
        write(path, text)
    git("add", "-A", cwd=root)
    git("commit", "-qm", "head", cwd=root)

    class _Head:
        async def files(self):
            return sorted(files)

        async def read(self, path):
            return files.get(path)

    router = RouterSpec(type_enum="Kind", pipeline_enum="Flow", type_field="meta.kind")
    topology = Topology(services={"jobs": Service(repo="dt-core", role="일을 한다")}, config_paths=LAYERS,
                        pipelines=PipelineSpec(class_key="class", enabled_key="enabled", router=router))
    reader = RealCodeReader([RepoConfig(name="dt-core", path=str(root), url="https://git.example.com/team/dt-core")], clock=clock)
    index = await ix.build_index({"dt-core": _Head()}, commits={"dt-core": "head"})

    def code_at(topo=topology):
        made = DeployedCode(reader, topo, Deployment(), gbm="mx", fct="gumi", clock=clock)
        made.attach_index(index)
        return made

    here = code_at()
    # 값 — 이름이 아니다. 정수 값도 리터럴이다(문자열로 견준다 — 세는 쪽이 메시지의 값도 문자열로 바꿔 견준다).
    assert await here.type_count_spec("Seeder") == ("meta.kind", ["2", "color"], ["BOX", "COLOR"])
    assert await here.type_count_spec("Packer") == "유형 열거 멤버 NOTE의 값이 리터럴이 아니다 — 셀 값을 모른다"
    assert await here.type_count_spec("Lonely") == "Lonely은 라우터 유형표를 거치지 않는다 — 셀 유형이 없다"
    assert await here.routed_types("Seeder") == "유형 3개가 섞인 토픽 — BOX·COLOR 유형의 메시지 수는 세지 않았다(유형 이름은 토픽이 아니다 — 그 유형만 세는 읽기는 kafka.count_type {topic, class})"     # 판별은 그대로
    # 걸으며 푼 유형표의 유형 멤버 이름 — 리드가 그 이름을 토픽으로 넣으면 받기 전에 반려한다(R3-5z ④). 푼 표가 없으면 빈 집합.
    assert here.type_names() == {"BOX", "COLOR", "NOTE"} and code_at().type_names() == frozenset()
    bare = code_at(topology.model_copy(update={"pipelines": PipelineSpec(class_key="class", enabled_key="enabled",
                                                                          router=RouterSpec(type_enum="Kind", pipeline_enum="Flow"))}))
    assert await bare.type_count_spec("Seeder") == "유형 칸 선언 없음(토폴로지 pipelines.router.type_field) — 셀 수 없다"



# ── R3-5z ⑨ — 없는 경로의 후보: 경로 끝 이름과 맞는 클래스를 정의한 파일 ──

async def test_code_read가_없는_경로면_경로_끝_이름과_맞는_클래스를_정의한_파일을_후보로_댄다(clock):
    """측정 #33 4: 리드가 부모 클래스 파일 경로를 지어냈다(없는 파일) — 같은 실패 읽기를 또 내고 정체로 끝났다. 실제 경로는 이미 읽은 파일의 import 줄에 있었다. 없는 경로의
    꼬리에 같은 파일 이름(R3-5u ③)에 더해 **경로 끝 이름과 맞는 클래스를 정의한 파일**(`base_pipeline.py` ↔ `BasePipeline` — 밑줄·대소문자를 떼고 같은 이름)을 댄다.
    합쳐 다섯까지, 나머지는 `외 n`. 경로가 없다고 단정하지는 않는다 — 인덱스가 아는 것을 말할 뿐이다."""
    from src.domain.envelope import ProbeResult
    from src.infrastructure.deployed_code import DeployedCode
    from src.knowledge import index as ix
    from src.knowledge.schema import Deployment, Service, Topology

    class Reader:
        async def show(self, repo, commit, path, *, whole=False):
            return ProbeResult.failed(f"fatal: path '{path}' does not exist in '{commit}'", source="w", clock=clock)

    def source(files):
        class Src:
            async def files(self):
                return sorted(files)

            async def read(self, path):
                return files.get(path)
        return Src()

    topology = Topology(services={"api": Service(repo="dt-api", role="화면"), "sink": Service(repo="dt-core", role="저장한다")}, config_paths=LAYERS)
    code = DeployedCode(Reader(), topology, Deployment(), gbm="mx", fct="gumi", clock=clock)
    files = {"pipe/base.py": "class BasePipeline:\n    pass\n", "pipe/job.py": "from pipe.base import BasePipeline\n\n\nclass Job(BasePipeline):\n    pass\n"}
    code.attach_index(await ix.build_index({"dt-core": source(files)}, commits={"dt-core": "c0ffee"}))
    got = await code.read("sink", "common/base_pipeline.py")
    assert got.status == "error" and got.error.startswith("fatal: path")
    assert got.error.endswith(" — 경로 끝 이름과 맞는 클래스를 정의한 파일: dt-core:pipe/base.py(class BasePipeline, service='sink') — 그 path로 다시 내라")
    # 같은 파일 이름이 있으면 그것이 먼저, 클래스 파일이 뒤
    both = {**files, "lib/base_pipeline.py": "x = 1\n"}
    code.attach_index(await ix.build_index({"dt-core": source(both)}, commits={"dt-core": "c0ffee"}))
    got = await code.read("sink", "common/base_pipeline.py")
    assert got.error.endswith(" — 인덱스에 같은 이름의 파일: dt-core:lib/base_pipeline.py(service='sink') · 경로 끝 이름과 맞는 클래스를 정의한 파일: "
                              "dt-core:pipe/base.py(class BasePipeline, service='sink') — 그 path로 다시 내라")
    # 합쳐 다섯까지
    many = {f"p{i}/w.py": "class Writer:\n    pass\n" for i in range(7)}
    code.attach_index(await ix.build_index({"dt-core": source(many)}, commits={"dt-core": "c0ffee"}))
    got = await code.read("sink", "q/writer.py")
    assert got.error.count("(class Writer, service='sink')") == 5 and got.error.endswith(" 외 2 — 그 path로 다시 내라")
    # 맞는 이름이 없으면 git 말 그대로
    got = await code.read("sink", "q/nothing_here.py")
    assert got.error.startswith("fatal: path 'q/nothing_here.py' does not exist") and "다시 내라" not in got.error


# ── R3-5z ⑬ — 메시지 필드로 잇기(측정 #34 재생 걷기: A 꼬리 24번이 전부 "구독 n곳 중 이 키를 선언한 곳 없음") ──

LOADER = (
    'import keys\n'
    '\n'
    '\n'
    'class Loader:\n'
    '    def _run(self, message):\n'
    '        self.repository.save(key=message.target, value=message.rows)\n'
    '        self.redis.set(message["name"], 1)\n'
    '        self.redis.hset(message.get("bucket"), "f", 1)\n'
    '        target = message.envelope.dest\n'
    '        self.redis.set(target, 1)\n'
    '        self.redis.set(self.key, 1)\n'
    '        self.redis.set(self.config.get("redis_key"), 1)\n'
    '        self.redis.set(cfg.get("k"), 1)\n'
    '        self.redis.set(keys.summary, 1)\n'
    '        self.redis.set(Prefix.summary, 1)\n'
    '        self.redis.set(message.SUMMARY, 1)\n'
    '        self.producer.send("t", key=message.id, value=message)\n'
    '        self.mongo.insert(message.doc)\n'
    '        other = message.a\n'
    '        other = message.b\n'
    '        self.redis.set(other, 1)\n'
    '        self.redis.get(message.target)\n'
    '        self.repository.save(command)\n'
)


def test_message_key_lines는_쓰기_동사의_키_인자가_메시지_필드인_줄을_읽는다():
    """측정 #34 재생 걷기: `<적재 서비스>`는 키를 config로 선언하지 않고 `save(key=<메시지 봉투>.<대상 자원 필드>)`로 메시지가 실은 이름으로 쓴다. 쓰기 동사 호출의 키 인자
    (키워드 `key`, 없으면 키-값 동사의 첫 위치 인자)가 `<변수>.<필드>`·`<변수>["<필드>"]`·`<변수>.get("<필드>")`면 그 필드다 — 같은 함수에서 한 번만 받은 변수도(한 단계).
    self·cls·설정 꼴·import한 이름·대문자 이름(상수 자리)과 토픽 동사의 `key=`(Kafka 메시지 키)·컬렉션 동사의 첫 인자(문서)·두 번 받은 변수·읽기 동사는 아니다."""
    from src.infrastructure.deployed_code import message_key_lines

    assert message_key_lines(LOADER) == [(6, "target", "self.repository.save(key=message.target, value=message.rows)"),
                                         (7, "name", 'self.redis.set(message["name"], 1)'),
                                         (8, "bucket", 'self.redis.hset(message.get("bucket"), "f", 1)'),
                                         (10, "dest", "self.redis.set(target, 1)")]
    assert message_key_lines("def (:\n") == [] and message_key_lines("store.save(key=message.target)\n") == []      # 못 읽는 파일·함수 밖은 없음


def test_filled_fields는_생성자_호출이_키워드로_채우는_필드의_자리와_값의_끝_줄을_준다():
    """쓴 쪽 명령(R3-5z ⑬)이 그 필드를 싣는가 — 이름이 대문자로 시작하는 호출의 키워드 `<필드>=`. 값이 여러 줄이면 끝 줄까지(이 키의 쓰기 줄이 그 안에 드는지 본다).
    소문자 호출(`dict(…)`·함수)은 명령이 아니다."""
    from src.infrastructure.deployed_code import filled_fields

    text = ('class W:\n    def run(self, line):\n        command = Command(topic=self.topic,\n                          target=self.cfg.get("redis_key", "k")\n'
            '                          .format(line=line), rows=[])\n        self.repository.save(command)\n        make(target=1)\n        d = dict(target=2)\n')
    assert filled_fields(text, "target") == [(4, 5, 'target=self.cfg.get("redis_key", "k")')]
    assert filled_fields(text, "nope") == [] and filled_fields("def (:\n", "target") == []


def _repo_src(files):
    class Src:
        async def files(self):
            return sorted(files)

        async def read(self, path):
            return files.get(path)
    return Src()


MK_REPOS = {
    "dt-core": {"proc/__init__.py": "",
                "proc/feed.py": ('class Feed:\n    def run(self, line):\n'
                                 '        command = Command(topic=self.cfg.get("infra", "kafka", "producer", "topic", "out"),\n'
                                 '                          target=self.cfg.get("redis_key", "feed").format(line=line))\n'
                                 '        self.repository.save(command)\n'),
                "proc/bare.py": ('class Bare:\n    def run(self, line):\n'
                                 '        self.repository.save(Command(topic=self.cfg.get("infra", "kafka", "producer", "topic", "out"), line=line))\n')},
    "dt-load": {"load/__init__.py": "",
                "load/loader.py": ('class Loader:\n    def run(self):\n'
                                   '        for message in self.consumer.subscribe(self.cfg.get("infra", "kafka", "consumer", "topic", "in")):\n'
                                   '            self.redis.set(message.audit, 1)\n'
                                   '            self.repository.save(key=message.target, value=message.rows)\n'),
                # 그 토픽을 읽는 클래스 밖 — 클래스 범위에 줄이 있으면 안 본다
                "load/side.py": 'def side(message, store):\n    store.save(key=message.other)\n'},
    # 그 토픽을 읽는 클래스를 인덱스가 모른다(프레임워크가 구독한다) — 서비스 코드 전체에서
    "dt-other": {"other/__init__.py": "", "other/job.py": 'def go(msg, store):\n    store.save(key=msg.target)\n'},
}


async def test_message_keys는_구독_서비스가_키_이름을_메시지_필드에서_받아_쓰는_줄과_쓴_쪽_명령이_그_필드를_채우는_자리를_준다(clock, monkeypatch):
    """R3-5z ⑬: 구독 서비스마다 그 토픽을 읽는 인덱스 클래스 범위(진입에서 닿는 부모 메서드 파일까지)에서 먼저, 없으면 그 서비스 코드 전체에서(`broad`). 쓴 쪽 클래스 범위의
    생성자가 그 필드를 키워드로 채우면 그 자리 — 이 키의 쓰기 줄(`at`)이 그 인자 안이면 `carries`. 서비스마다 많아야 한 줄이고 쓴 쪽이 채우는 필드가 먼저다. 쓴 쪽을 못
    보면 `writer_problem`, 조회 자체가 안 되면 `problem`(못 찾음과 다르다). 던지지 않는다."""
    from src.domain.envelope import ProbeResult
    from src.infrastructure.deployed_code import DeployedCode
    from src.knowledge import index as ix
    from src.knowledge.flow import Name
    from src.knowledge.schema import Deployment, Service, Topology

    class Reader:
        async def snapshot(self, repo, commit):
            return ProbeResult.succeeded(dict(MK_REPOS[repo]), source="s", clock=clock)

    topology = Topology(services={"sink": Service(repo="dt-core", role="낸다"), "loader": Service(repo="dt-load", role="싣는다"),
                                  "other": Service(repo="dt-other", role="딴 일")})
    code = DeployedCode(Reader(), topology, Deployment(), gbm="mx", fct="gumi", clock=clock)
    assert (await code.message_keys("t.load", ["loader"], "Feed")).problem == "심볼 인덱스가 없다"
    names = [Name("topic", "t.load", "infra.kafka.consumer.topic.in"), Name("rediskey", "feed:{line}", "redis_key.feed")]
    code.attach_index(await ix.build_index({repo: _repo_src(files) for repo, files in MK_REPOS.items()}, names=names,
                                           commits={repo: "c0ffee" for repo in MK_REPOS}))
    got = await code.message_keys("t.load", ["loader", "other", "ghost"], "Feed", at=("proc/feed.py:L4",), service="sink")
    assert got.problem == "" and got.writer_problem == ""
    assert [(h.service, h.field, h.path, h.line, h.broad, h.filled_path, h.filled_line, h.carries) for h in got.hits] == [
        ("loader", "target", "load/loader.py", 5, False, "proc/feed.py", 4, True),        # 쓴 쪽이 채우는 필드가 먼저(L4의 audit보다)
        ("other", "target", "other/job.py", 2, True, "proc/feed.py", 4, True)]            # 그 토픽을 읽는 클래스가 없다 — 서비스 코드 전체
    assert got.hits[0].text == "self.repository.save(key=message.target, value=message.rows)"
    # 이 키의 쓰기 줄이 그 인자 밖이면 채우는 자리만(이 키를 싣는다고 안 한다)
    assert [h.carries for h in (await code.message_keys("t.load", ["loader"], "Feed", at=("proc/feed.py:L9",), service="sink")).hits] == [False]
    # 쓴 쪽이 아무 필드도 안 채우면 받는 쪽의 첫 줄, 채우는 자리는 비어 있다
    bare = await code.message_keys("t.load", ["loader"], "Bare", repo="dt-core")
    assert [(h.field, h.line, h.filled_path) for h in bare.hits] == [("audit", 4, "")] and bare.writer_problem == ""
    # 쓴 쪽을 못 보면 그 사실(못 찾음과 다르다)
    ghost = await code.message_keys("t.load", ["loader"], "Nope")
    assert ghost.writer_problem == "Nope: 인덱스에 없다" and [h.field for h in ghost.hits] == ["audit"]
    # 받는 쪽에 그런 줄이 없으면 빈 결과 — 조회는 됐다. 받는 쪽을 못 읽었으면 그 사실
    none = await code.message_keys("t.load", ["sink"], "Feed")
    assert none.hits == [] and none.problem == ""
    assert (await code.message_keys("t.load", ["ghost"], "Feed")).problem == "ghost: 토폴로지에 없다"

    async def boom(*a, **k):
        raise RuntimeError("boom")

    monkeypatch.setattr(code, "_message_keys", boom)
    assert (await code.message_keys("t.load", ["loader"], "Feed")).problem == "메시지 필드를 확인하지 못했다(RuntimeError)"


# ── R3-5z ⑮ — 받는 쪽 범위는 구독 토픽 문자열을 정의한 클래스(측정 #34 1) ──

SUB_REPOS = {
    "dt-core": MK_REPOS["dt-core"],
    "dt-sub": {"sub/__init__.py": "",
               "sub/base.py": ('class LoaderBase:\n    def run(self):\n'
                               '        for message in self.consumer.subscribe(self.config.get("infra", "kafka", "consumer", "topic", self._topic_key)):\n'
                               '            self.handle(message)\n\n'
                               '    def handle(self, message):\n'
                               '        self.repository.save(key=message.target, value=message.rows)\n'),
               # 하위 클래스가 받는 메서드를 재정의한다 — 그 줄은 하위 클래스 파일에 있다
               "sub/alarm.py": ('from sub.base import LoaderBase\n\n\nclass AlarmLoader(LoaderBase):\n    _topic_key = "alarm_load"\n\n'
                                '    def handle(self, message):\n        self.repository.save(key=message.target, value=message.rows)\n'),
               "sub/audit.py": 'from sub.base import LoaderBase\n\n\nclass AuditLoader(LoaderBase):\n    _topic_key = "audit_load"\n',
               # 그 토픽을 읽는 클래스 밖 — 범위 안에 줄이 있으면 안 본다
               "sub/other.py": 'def keep(msg, store):\n    store.save(key=msg.other)\n'},
}


async def test_message_keys의_받는_쪽_범위는_부모가_self_속성으로_구독해도_그_토픽_문자열을_정의한_하위_클래스다(clock):
    """측정 #34 1: 부모가 `config.get(<소비 토픽 경로>, self._<속성>)`로 구독하고 하위 클래스마다 설정 키를 둔다 — 인덱스가 그 경로를 토픽으로 풀면(`attr:<속성>:<클래스>`)
    받는 쪽 범위는 그 문자열을 정의한 클래스다(그 파일과 진입에서 닿는 부모 메서드 파일). 그 범위에 메시지 필드로 쓰는 줄이 있으니 서비스 코드 전체로 안 넓힌다."""
    from src.domain.envelope import ProbeResult
    from src.infrastructure.deployed_code import DeployedCode
    from src.knowledge import index as ix
    from src.knowledge.flow import Name
    from src.knowledge.schema import Deployment, Service, Topology

    class Reader:
        async def snapshot(self, repo, commit):
            return ProbeResult.succeeded(dict(SUB_REPOS[repo]), source="s", clock=clock)

    topology = Topology(services={"sink": Service(repo="dt-core", role="낸다"), "subl": Service(repo="dt-sub", role="싣는다")})
    code = DeployedCode(Reader(), topology, Deployment(), gbm="mx", fct="gumi", clock=clock)
    names = [Name("topic", "t.audit", "infra.kafka.consumer.topic.audit_load"), Name("rediskey", "feed:{line}", "redis_key.feed")]
    index = await ix.build_index({repo: _repo_src(files) for repo, files in SUB_REPOS.items()}, names=names,
                                 commits={repo: "c0ffee" for repo in SUB_REPOS})
    code.attach_index(index.renamed({("topic", "infra.kafka.consumer.topic.alarm_load"): "t.alarm"}))
    for topic, at in (("t.alarm", ("sub/alarm.py", 8)), ("t.audit", ("sub/base.py", 7))):
        got = await code.message_keys(topic, ["subl"], "Feed", at=("proc/feed.py:L4",), service="sink")
        assert [(h.service, h.field, h.path, h.line, h.broad, h.carries) for h in got.hits] == [("subl", "target", *at, False, True)], topic


# ── R3-5z ⑯ — 쓴 쪽 명령의 `**` 펼침(측정 #34 2: `<f>= 인자 못 찾음` 28건이 전부 `<명령 DTO>(topic=…, **<식>)`) ──

def test_unpacked_calls는_생성자의_펼침이_가리키는_메서드를_읽고_못_따라가면_빈_칸이다():
    """측정 #34 2: (a) `**<처리기 결과>` — 처리기 부모 메서드가 `{"<f>": self.<f>, …}` 리터럴을 돌려준다, (b) `**<페이로드 DTO>(…).<변환 메서드>()`. 생성자 호출(대문자)의
    `**<식>`이 `self.<메서드>()`·`self.<프로퍼티>`면 `("self", 이름)`, `<클래스>(…).<메서드>()`면 `("class", 클래스, 메서드)`, 그 식을 한 번 받은 변수도 같다. 매개변수·
    `dict(…)`·다른 객체의 메서드는 `()`(못 따라감). 소문자 호출의 펼침은 명령이 아니다."""
    from src.infrastructure.deployed_code import unpacked_calls

    text = ('class W:\n'
            '    def run(self, extra):\n'
            '        a = Command(**self.result())\n'
            '        b = Command(**self.payload)\n'
            '        c = Command(**Payload(x=1).to_dict())\n'
            '        built = Payload(x=2).as_dict()\n'
            '        d = Command(**built)\n'
            '        e = Command(**extra)\n'
            '        f = Command(**dict(x=1))\n'
            '        g = make(**self.result())\n'
            '        h = Command(**self.helper.build())\n')
    assert unpacked_calls(text) == [(3, ("self", "result")), (4, ("self", "payload")), (5, ("class", "Payload", "to_dict")),
                                    (7, ("class", "Payload", "as_dict")), (8, ()), (9, ()), (11, ())]
    assert unpacked_calls("def (:\n") == [] and unpacked_calls("x = Command(**self.result())\n") == []


def test_returned_dicts는_함수가_돌려주는_딕셔너리_리터럴의_키_자리를_준다():
    """펼침이 가리킨 메서드(R3-5z ⑯)의 `return {…}` 리터럴마다 `{키: (키 줄, 값의 끝 줄)}`, 줄 차례. 정의 줄이든 데코레이터 줄이든 그 함수다. 함수가 없으면 None,
    딕셔너리 리터럴을 안 돌려주면 빈 목록 — 둘 다 못 따라감."""
    from src.infrastructure.deployed_code import returned_dicts

    text = ('class P:\n    def a(self):\n        return {"target": self.t,\n                "rows": 1}\n\n'
            '    @property\n    def b(self):\n        return self.__dict__\n\n'
            '    def c(self):\n        if self.x:\n            return {"k": 1}\n        return {"target": 2}\n')
    assert returned_dicts(text, 2) == [{"target": (3, 3), "rows": (4, 4)}]
    assert returned_dicts(text, 7) == [] and returned_dicts(text, 6) == []
    assert returned_dicts(text, 10) == [{"k": (12, 12)}, {"target": (13, 13)}]
    assert returned_dicts(text, 99) is None and returned_dicts("def (:\n", 1) is None


SPREAD_REPOS = {
    "dt-load": MK_REPOS["dt-load"],
    "dt-core": {"proc/__init__.py": "",
                "proc/base.py": ('class ProcBase:\n    def result(self):\n        return {"target": self.target,\n                "rows": self.rows}\n\n'
                                 '    @property\n    def meta(self):\n        return {"other": 1}\n\n'
                                 '    def state(self):\n        return self.__dict__\n'),
                "proc/payload.py": 'class Payload:\n    def to_dict(self):\n        return {"target": self.key}\n',
                "proc/proc.py": ('from proc.base import ProcBase\n\n\nclass Proc(ProcBase):\n    def run(self):\n'
                                 '        self.repository.save(Command(topic=self.topic, **self.result()))\n'),
                "proc/pay.py": ('class Pay:\n    def run(self, line):\n        payload = Payload(line=line).to_dict()\n'
                                '        self.repository.save(Command(topic=self.topic, **payload))\n'),
                "proc/opaque.py": 'class Opaque:\n    def run(self, extra):\n        self.repository.save(Command(topic=self.topic, **extra))\n',
                "proc/lacks.py": ('from proc.base import ProcBase\n\n\nclass Lacks(ProcBase):\n    def run(self):\n'
                                  '        self.repository.save(Command(topic=self.topic, **self.meta))\n'),
                # 딕셔너리 리터럴을 안 돌려주는 메서드 — 따라갈 수 없다
                "proc/raw.py": ('from proc.base import ProcBase\n\n\nclass Raw(ProcBase):\n    def run(self):\n'
                                '        self.repository.save(Command(topic=self.topic, **self.state()))\n')},
}


async def test_message_keys는_쓴_쪽_명령의_펼침이_가리키는_메서드의_반환_딕셔너리에서_필드를_찾고_못_따라가면_그_자리를_준다(clock):
    """R3-5z ⑯: 쓴 쪽 명령이 `**self.<메서드>()`(부모 메서드)나 `**<클래스>(…).<메서드>()`(변수로 한 번 받은 것도)로 채우면 그 메서드의 반환 딕셔너리 리터럴의 `"<f>"` 키가
    채우는 자리다(`filled_via` — 그 메서드). 못 따라가는 펼침(매개변수 등)뿐이면 그 자리(`unfollowed`) — "못 찾음"과 가른다. 따라갔는데 그 키가 없으면 못 찾음이다."""
    from src.domain.envelope import ProbeResult
    from src.infrastructure.deployed_code import DeployedCode
    from src.knowledge import index as ix
    from src.knowledge.flow import Name
    from src.knowledge.schema import Deployment, Service, Topology

    class Reader:
        async def snapshot(self, repo, commit):
            return ProbeResult.succeeded(dict(SPREAD_REPOS[repo]), source="s", clock=clock)

    topology = Topology(services={"sink": Service(repo="dt-core", role="낸다"), "loader": Service(repo="dt-load", role="싣는다")})
    code = DeployedCode(Reader(), topology, Deployment(), gbm="mx", fct="gumi", clock=clock)
    names = [Name("topic", "t.load", "infra.kafka.consumer.topic.in"), Name("rediskey", "feed:{line}", "redis_key.feed")]
    code.attach_index(await ix.build_index({repo: _repo_src(files) for repo, files in SPREAD_REPOS.items()}, names=names,
                                           commits={repo: "c0ffee" for repo in SPREAD_REPOS}))

    async def hit(writer):
        got = await code.message_keys("t.load", ["loader"], writer, service="sink")
        assert got.problem == "" and got.writer_problem == "" and len(got.hits) == 1, writer
        h = got.hits[0]
        return h.field, h.line, h.filled_path, h.filled_line, h.filled_via, h.unfollowed

    assert await hit("Proc") == ("target", 5, "proc/base.py", 3, "proc.base.ProcBase.result", "")          # 부모 메서드의 반환 딕셔너리
    assert await hit("Pay") == ("target", 5, "proc/payload.py", 3, "proc.payload.Payload.to_dict", "")     # 변수로 받은 DTO 변환 메서드
    assert await hit("Opaque") == ("audit", 4, "", 0, "", "proc/opaque.py:L3")                             # 매개변수 펼침 — 못 따라감
    assert await hit("Lacks") == ("audit", 4, "", 0, "", "")                                               # 따라갔는데 그 키가 없다 — 못 찾음
    assert await hit("Raw") == ("audit", 4, "", 0, "", "proc/raw.py:L6")                                    # 딕셔너리 리터럴을 안 돌려준다 — 못 따라감


# ── R3-5z ⑰ — 받는 쪽·쓴 쪽 조회의 기억(측정 #34 3: A 꼬리 걷기 20초 → 40초) ──

async def test_message_keys는_같은_질의를_다시_안_하고_파일마다_한_번만_파싱하며_인덱스를_붙이면_비운다(clock, monkeypatch):
    """측정 #34 3: 없는 키 홉 50갈래가 같은 받는 쪽을 갈래마다 다시 봤다 — 질의마다 인덱스 심볼 전부를 훑고 서비스 코드 파일을 전부 다시 파싱했다. 같은 질의는 기억한
    결과를 돌려주고, 다른 질의(다른 쓰기 줄)도 파일은 다시 파싱하지 않는다. 스냅샷은 배포 커밋으로 고정이라 인덱스를 붙일 때만 비운다."""
    from src.domain.envelope import ProbeResult
    from src.infrastructure import deployed_code as dc
    from src.knowledge import index as ix
    from src.knowledge.flow import Name
    from src.knowledge.schema import Deployment, Service, Topology

    class Reader:
        async def snapshot(self, repo, commit):
            return ProbeResult.succeeded(dict(MK_REPOS[repo]), source="s", clock=clock)

    topology = Topology(services={"sink": Service(repo="dt-core", role="낸다"), "loader": Service(repo="dt-load", role="싣는다"),
                                  "other": Service(repo="dt-other", role="딴 일")})
    code = dc.DeployedCode(Reader(), topology, Deployment(), gbm="mx", fct="gumi", clock=clock)
    names = [Name("topic", "t.load", "infra.kafka.consumer.topic.in"), Name("rediskey", "feed:{line}", "redis_key.feed")]
    code.attach_index(await ix.build_index({repo: _repo_src(files) for repo, files in MK_REPOS.items()}, names=names,
                                           commits={repo: "c0ffee" for repo in MK_REPOS}))
    parsed = []
    real = dc.message_key_lines
    monkeypatch.setattr(dc, "message_key_lines", lambda text: parsed.append(text) or real(text))
    first = await code.message_keys("t.load", ["loader", "other"], "Feed", at=("proc/feed.py:L4",), service="sink")
    n = len(parsed)
    assert n > 0 and [h.carries for h in first.hits] == [True, True]
    again = await code.message_keys("t.load", ["other", "loader"], "Feed", at=("proc/feed.py:L4",), service="sink")
    assert again is first and len(parsed) == n                                          # 같은 질의(서비스 차례만 다르다)는 기억한 결과
    moved = await code.message_keys("t.load", ["loader", "other"], "Feed", at=("proc/feed.py:L9",), service="sink")
    assert len(parsed) == n and [h.carries for h in moved.hits] == [False, False]         # 다른 질의도 파일은 다시 안 파싱한다
    code.attach_index(code._index)
    await code.message_keys("t.load", ["loader", "other"], "Feed", at=("proc/feed.py:L4",), service="sink")
    assert len(parsed) == 2 * n                                                         # 인덱스를 붙이면 비운다


# ── R3-5z ⑱ — 병합 키를 입력 필드로 만든 자리(측정 #34 4) ──

def test_key_sources는_딕셔너리_리터럴과_대괄호_대입에서_입력_필드로_만든_열을_읽는다():
    """측정 #34 4: 작업자 처리기는 병합 키를 같은 클래스에서 `"<병합 키>": df.get("<입력 필드>")`로 만든다. 딕셔너리 리터럴의 `"<열>": <식>.get("<필드>")`·`<식>["<필드>"]`와
    `<식>["<열>"] = <식>.get("<필드>")`·`<식>["<필드>"]`가 `(열, 입력 필드, 줄)`이다. 리터럴 값·변수 키는 아니다."""
    from src.infrastructure.deployed_code import key_sources

    text = ('def build(df, row):\n'
            '    out = {"ws": df.get("wsCode"),\n'
            '           "line": row["lineCode"],\n'
            '           "fixed": "-",\n'
            '           name: df.get("x")}\n'
            '    df["code"] = df.get("alarmCode")\n'
            '    df["copy"] = df["src"]\n'
            '    df[name] = df.get("y")\n'
            '    return out\n')
    assert key_sources(text) == [("ws", "wsCode", 2), ("line", "lineCode", 3), ("code", "alarmCode", 6), ("copy", "src", 7)]
    assert key_sources("def (:\n") == []


async def test_filter_lines의_병합식에는_같은_범위에서_그_키를_입력_필드로_만든_자리가_붙는다(clock):
    """R3-5z ⑱: 걷기가 채움값이 나쁜 값과 같은 병합의 키를 입력 필드까지 잇도록, 병합식마다 같은 범위 파일에서 그 키(왼쪽·오른쪽)를 입력 필드로 만든 자리를 싣는다."""
    from src.domain.envelope import ProbeResult
    from src.infrastructure.deployed_code import DeployedCode
    from src.knowledge import index as ix
    from src.knowledge.schema import Deployment, Service, Topology

    files = {"wk/__init__.py": "",
             "wk/proc.py": ('import pandas as pd\n\n\nclass Proc:\n    def _run(self, rows, ref):\n'
                            '        left = pd.DataFrame([{"ws": r.get("wsCode"), "n": r["n"]} for r in rows])\n'
                            '        out = left.merge(pd.DataFrame(ref), left_on="ws", right_on="code", how="outer").fillna("-")\n'
                            '        return out\n')}

    class Reader:
        async def snapshot(self, repo, commit):
            return ProbeResult.succeeded(dict(files), source="s", clock=clock)

    code = DeployedCode(Reader(), Topology(services={"processor": Service(repo="dt-proc", role="가공한다")}), Deployment(), gbm="mx", fct="gumi", clock=clock)
    code.attach_index(await ix.build_index({"dt-proc": _repo_src(files)}, commits={"dt-proc": "c2"}))
    scan = await code.filter_lines("Proc")
    assert [(m.line, m.left, m.right, m.how, m.chained, m.sources) for m in scan.merges] == [
        (7, ["ws"], ["code"], "outer", ("fillna", "-"), [("ws", "wsCode", "wk/proc.py", 6)])]


# ── R3-5z ⑳ — 컬럼 이름 변환(측정 #35 후속 1: 워커 처리기가 camel → snake로 바꾼 뒤 snake 이름을 읽는다) ──

SNAKE = ('import re\n\n\n'
         'def to_snake(name):\n'
         '    """camel → snake."""\n'
         '    s = re.sub(r"(.)([A-Z][a-z]+)", r"\\1_\\2", name)\n'
         '    return re.sub(r"([a-z0-9])([A-Z])", r"\\1_\\2", s).lower()\n\n\n'
         'def tidy(name):\n'
         '    return re.sub(r"\\s+", "_", name.strip()).lower()\n\n\n'
         'def upper(name):\n'
         '    return name.upper()\n\n\n'
         'def noisy(name):\n'
         '    log(name)\n'
         '    return re.sub(r"-", "_", name).lower()\n')


def test_column_renames와_rename_steps는_컬럼_이름_변환과_그_함수가_re_sub와_lower로만_이뤄졌는지_읽는다():
    """측정 #35 후속 1: `<x>.columns = [F(v) for v in <x>.columns]`가 컬럼 이름 변환이다(두 `<x>`가 같은 식, 거르는 조건 없음). F는 맨이름이나 `<모듈>.<이름>`. F의 본문이
    `re.sub(<리터럴>, <리터럴>, …)` 단계와 `.lower()`로만 이뤄졌을 때만 그 단계를 쓴다 — `strip`·`upper`·다른 호출이 하나라도 있으면 None."""
    from src.infrastructure.deployed_code import column_renames, rename_steps

    text = ('def normalize(df, other):\n'
            '    df.columns = [to_snake(c) for c in df.columns]\n'
            '    other.columns = [text.to_snake(c) for c in other.columns]\n'
            '    df.columns = [to_snake(c) for c in other.columns]\n'
            '    df.columns = [c.lower() for c in df.columns]\n'
            '    df.columns = [to_snake(c) for c in df.columns if c]\n'
            '    return df\n')
    assert column_renames(text) == [("to_snake", 2), ("text.to_snake", 3)]
    assert rename_steps(SNAKE, "to_snake") == [("sub", "(.)([A-Z][a-z]+)", "\\1_\\2"), ("sub", "([a-z0-9])([A-Z])", "\\1_\\2"), ("lower",)]
    assert rename_steps(SNAKE, "tidy") is None and rename_steps(SNAKE, "upper") is None and rename_steps(SNAKE, "nope") is None
    assert rename_steps(SNAKE, "noisy") is None                                                            # 대입·return 밖 문장이 있다
    assert rename_steps("def f(x):\n    return x\n", "f") is None                                         # 단계가 없으면 이름 변환이 아니다
    assert rename_steps('import re\n\n\ndef f(x):\n    return re.sub("(", "", x)\n', "f") is None              # 정규식으로 안 읽힌다
    assert column_renames("def (:\n") == [] and rename_steps("def (:\n", "f") is None


async def test_filter_lines의_병합식에는_범위의_컬럼_이름_변환_단계가_붙고_변환_함수는_import_대상에서도_찾는다(clock):
    """R3-5z ⑳: 병합 키를 입력 필드로 만든 자리가 있는 병합식에 같은 범위(클래스·부모 멤버 파일)의 컬럼 이름 변환 단계와 그 자리 `F(<파일>:L<n>)`를 싣는다. F는 같은 파일,
    아니면 import 대상 파일의 것이다. F의 본문이 `re.sub`·`lower`로만 이뤄지지 않았으면 안 싣는다."""
    from src.domain.envelope import ProbeResult
    from src.infrastructure.deployed_code import DeployedCode
    from src.knowledge import index as ix
    from src.knowledge.schema import Deployment, Service, Topology

    files = {"wk/__init__.py": "", "common/__init__.py": "", "common/text.py": SNAKE,
             "wk/base.py": ('import pandas as pd\nfrom common.text import to_snake\n\n\nclass Base:\n    def _normalize(self, df):\n'
                            '        df.columns = [to_snake(c) for c in df.columns]\n        return df\n'),
             "wk/proc.py": ('import pandas as pd\nfrom wk.base import Base\n\n\nclass Proc(Base):\n    def _run(self, rows, ref):\n'
                            '        events = self._normalize(pd.DataFrame(rows))\n'
                            '        left = pd.DataFrame([{"ws": r.get("ws_code"), "n": r["n"]} for r in events.to_dict("records")])\n'
                            '        return left.merge(pd.DataFrame(ref), left_on="ws", right_on="code", how="outer").fillna("-")\n'),
             "wk/tidy.py": ('import pandas as pd\nfrom common.text import tidy\n\n\nclass Tidy:\n    def _run(self, rows, ref):\n'
                            '        events = pd.DataFrame(rows)\n        events.columns = [tidy(c) for c in events.columns]\n'
                            '        left = pd.DataFrame([{"ws": r.get("ws_code")} for r in events.to_dict("records")])\n'
                            '        return left.merge(pd.DataFrame(ref), left_on="ws", right_on="code", how="outer").fillna("-")\n')}

    class Reader:
        async def snapshot(self, repo, commit):
            return ProbeResult.succeeded(dict(files), source="s", clock=clock)

    code = DeployedCode(Reader(), Topology(services={"processor": Service(repo="dt-proc", role="가공한다")}), Deployment(), gbm="mx", fct="gumi", clock=clock)
    code.attach_index(await ix.build_index({"dt-proc": _repo_src(files)}, commits={"dt-proc": "c2"}))
    scan = await code.filter_lines("Proc")
    assert [(m.sources, m.rename, m.rename_at) for m in scan.merges] == [
        ([("ws", "ws_code", "wk/proc.py", 8)], [("sub", "(.)([A-Z][a-z]+)", "\\1_\\2"), ("sub", "([a-z0-9])([A-Z])", "\\1_\\2"), ("lower",)],
         "to_snake(wk/base.py:L7)")]
    tidy = await code.filter_lines("Tidy")
    assert [(m.rename, m.rename_at) for m in tidy.merges] == [([], "")]                     # strip이 든 변환은 안 쓴다


async def test_filter_lines의_이름_변환은_이은_컴포넌트_클래스가_진입에서_닿는_부모_멤버_파일에서도_찾고_비교_범위는_안_넓힌다(clock):
    """R3-5z ⑳b(측정 #36 걷기 20b): 실제 변환(`<x>.columns = [F(v) …]`)은 이은 컴포넌트의 **부모** 클래스 파일에 있었다 — 비교 범위(`files`)에는 컴포넌트의
    클래스 파일만 들어 변환 사실이 0건이었다. 이름 변환 조회에만 이은 컴포넌트 클래스마다 진입에서 닿는 멤버 파일을 더한다. 비교 범위는 그대로다."""
    from src.domain.envelope import ProbeResult
    from src.infrastructure.deployed_code import DeployedCode
    from src.knowledge import index as ix
    from src.knowledge.schema import Deployment, Service, Topology

    files = {"wk/__init__.py": "", "common/__init__.py": "", "common/text.py": SNAKE,
             "wk/norm_base.py": ('import pandas as pd\nfrom common.text import to_snake\n\n\nclass NormBase:\n    def _normalize(self, df):\n'
                                 '        df.columns = [to_snake(c) for c in df.columns]\n        return df\n'),
             "wk/norm.py": ('from wk.norm_base import NormBase\n\n\nclass NormComp(NormBase):\n    def apply(self, df):\n'
                            '        return self._normalize(df)\n'),
             "wk/registry.py": 'from wk.norm import NormComp\n\nregister(component="normalizer")(NormComp)\n',
             "wk/proc.py": ('import pandas as pd\n\n\nclass Proc:\n    def _run(self, rows, ref):\n'
                            '        events = self.components.get("normalizer").apply(pd.DataFrame(rows))\n'
                            '        left = pd.DataFrame([{"ws": r.get("ws_code"), "n": r["n"]} for r in events.to_dict("records")])\n'
                            '        return left.merge(pd.DataFrame(ref), left_on="ws", right_on="code", how="outer").fillna("-")\n'),
             "wk/plain.py": ('import pandas as pd\n\n\nclass Plain:\n    def _run(self, rows, ref):\n'
                             '        events = self.components.get("normalizer").apply(pd.DataFrame(rows))\n'
                             '        return events.merge(pd.DataFrame(ref), left_on="ws", right_on="code", how="outer").fillna("-")\n')}

    class Reader:
        async def snapshot(self, repo, commit):
            return ProbeResult.succeeded(dict(files), source="s", clock=clock)

    code = DeployedCode(Reader(), Topology(services={"processor": Service(repo="dt-proc", role="가공한다")}), Deployment(), gbm="mx", fct="gumi", clock=clock)
    code.attach_index(await ix.build_index({"dt-proc": _repo_src(files)}, commits={"dt-proc": "c2"}))
    scan = await code.filter_lines("Proc", fields={"ws": "-"})
    assert scan.files == ["wk/proc.py", "wk/norm.py"] and scan.linked == ["normalizer"]                   # 비교 범위는 그대로
    assert [(m.sources, m.rename, m.rename_at) for m in scan.merges] == [
        ([("ws", "ws_code", "wk/proc.py", 7)], [("sub", "(.)([A-Z][a-z]+)", "\\1_\\2"), ("sub", "([a-z0-9])([A-Z])", "\\1_\\2"), ("lower",)],
         "to_snake(wk/norm_base.py:L7)")]
    assert scan.hits == []                                                                                   # 부모 파일의 비교식은 안 센다
    # 병합 키를 입력 필드로 만든 자리가 없으면 이름 변환은 안 싣는다(전과 같다)
    assert [(m.sources, m.rename, m.rename_at) for m in (await code.filter_lines("Plain")).merges] == [([], [], "")]


# ── R3-5z ㉑ — 그 키를 싣는 명령의 토픽 줄·받는 쪽 폴백(측정 #35 후속 2) ──

CLEANUP = ('class Cleanup:\n'
           '    def run(self, rows):\n'
           '        topic = self.config.get("infra", "kafka", "producer", "topic", "alarm")\n'
           '        for row in rows:\n'
           '            self.repository.save(Alarm(topic=topic, row=row))\n'
           '        topic = self.config.get("infra", "kafka", "producer", "topic",\n'
           '                                "data")\n'
           '        for name in ("summary_a", "summary_b"):\n'
           '            key = self.config.get("redis_key", name)\n'
           '            payload = {"target": key}\n'
           '            self.repository.save(Command(topic=topic, **payload))\n\n'
           '    def branch(self, flag):\n'
           '        topic = "a"\n'
           '        if flag:\n'
           '            topic = "b"\n'
           '        self.repository.save(Command(topic=topic, target=self.config.get("redis_key", "k2")))\n\n'
           '    def param(self, topic):\n'
           '        self.repository.save(Command(topic=topic, target=self.config.get("redis_key", "k3")))\n\n'
           '    def attr(self):\n'
           '        self.repository.save(Command(topic=self.topic, target=self.config.get("redis_key", "k4")))\n\n'
           '    def inner(self, rows):\n'
           '        topic = "outer"\n'
           '        for row in rows:\n'
           '            topic = "inner"\n'
           '            self.repository.save(Command(topic=topic, target=self.config.get("redis_key", "k5")))\n\n'
           '    def none(self):\n'
           '        key = self.config.get("redis_key", "k6")\n'
           '        self.redis.set(key, 1)\n')


def test_key_topic_lines는_키_줄부터_오염을_퍼뜨려_그_키를_싣는_명령의_topic_인자에_마지막으로_대입한_줄을_준다():
    """측정 #35 후속 2: `<알람 정리 파이프라인>.run`에서 `topic`이 알람 토픽(L<a>)에서 데이터 토픽(L<b>)으로 다시 대입되는데, 키를 싣는 명령(`<명령 DTO>(topic=topic,
    **payload…)`)이 L<a>의 알람 토픽과 짝지어졌다. 키 줄부터 for·컴프리헨션 대상과 대입으로 오염을 고정점까지 퍼뜨리고, `topic=`을 가진 생성자 호출의 다른 인자가 오염됐으면
    그 호출 앞 같은 문장 목록(바깥으로 올라가며)에서 그 이름에 마지막으로 대입한 문장의 줄들. 판단 못 하면 None."""
    from src.infrastructure.deployed_code import key_topic_lines

    assert key_topic_lines(CLEANUP, [8]) == [6, 7]                     # for 대상 → 대입 → ** 펼침 — 다시 대입한 데이터 토픽(두 줄 문장)
    assert key_topic_lines(CLEANUP, [9]) == [6, 7]                     # config 조회 줄에서 시작해도 같다
    assert key_topic_lines(CLEANUP, [29]) == [28]                      # 같은 목록 안 대입이 바깥 대입보다 가깝다
    assert key_topic_lines(CLEANUP, [17]) is None                      # 앞 문장의 갈래 안에서도 바꾼다 — 어느 값인지 모른다
    assert key_topic_lines(CLEANUP, [20]) is None                      # 매개변수 — 대입이 없다
    assert key_topic_lines(CLEANUP, [23]) is None                      # topic= 이 이름이 아니다
    assert key_topic_lines(CLEANUP, [32]) is None                      # 그 키를 싣는 명령이 없다
    assert key_topic_lines("def (:\n", [1]) is None


async def test_message_keys는_그_키를_싣는_명령의_토픽_줄을_주고_읽는_클래스를_알면_서비스_전체로_안_넓힌다(clock):
    """R3-5z ㉑: 쓴 쪽 파일의 키 줄(`at`)로 그 키를 싣는 명령의 토픽 줄 `<파일>:L<n>`을 준다(판단 못 하면 None). 받는 쪽은 그 토픽을 읽는 클래스를 알면 그 범위에 줄이 없어도
    서비스 코드 전체로 넓히지 않는다 — 넓힌 줄은 "그 토픽을 읽는 클래스 밖"으로 엉뚱하게 이어졌다."""
    from src.domain.envelope import ProbeResult
    from src.infrastructure.deployed_code import DeployedCode
    from src.knowledge import index as ix
    from src.knowledge.flow import Name
    from src.knowledge.schema import Deployment, Service, Topology

    repos = {"dt-core": {"proc/__init__.py": "", "proc/cleanup.py": CLEANUP},
             "dt-load": {"load/__init__.py": "",
                         "load/reader.py": ('class Reader:\n    def run(self):\n'
                                            '        for message in self.consumer.subscribe(self.cfg.get("infra", "kafka", "consumer", "topic", "in")):\n'
                                            '            self.store.put(message)\n'),
                         "load/elsewhere.py": 'def keep(msg, store):\n    store.save(key=msg.target)\n'}}

    class SnapReader:
        async def snapshot(self, repo, commit):
            return ProbeResult.succeeded(dict(repos[repo]), source="s", clock=clock)

    topology = Topology(services={"sink": Service(repo="dt-core", role="낸다"), "loader": Service(repo="dt-load", role="싣는다")})
    code = DeployedCode(SnapReader(), topology, Deployment(), gbm="mx", fct="gumi", clock=clock)
    names = [Name("topic", "t.load", "infra.kafka.consumer.topic.in")]
    code.attach_index(await ix.build_index({r: _repo_src(f) for r, f in repos.items()}, names=names, commits={r: "c0ffee" for r in repos}))
    got = await code.message_keys("t.load", ["loader"], "Cleanup", at=("proc/cleanup.py:L8",), service="sink")
    assert got.topic_lines == ["proc/cleanup.py:L6", "proc/cleanup.py:L7"]
    assert got.hits == [] and got.problem == ""                         # 읽는 클래스(Reader)를 안다 — 범위 밖 elsewhere.py로 안 넓힌다
    assert (await code.message_keys("t.load", ["loader"], "Cleanup", at=("proc/cleanup.py:L17",), service="sink")).topic_lines is None


# ── R3-5z ㉟ — 병합 피연산자의 출처(재생 판 #45) ──

from tests.support import LM, line_merge_source  # noqa: E402

LM_READS = {(LM, 121): ("rediskey:ref:master",), (LM, 131): ("rediskey:cal:days",)}


def test_merge_flows는_c8_모양에서_두_피연산자를_메서드_반환_함수_인자_반복_변수를_거슬러_자원과_받는_값까지_잇는다():
    """재생 판 #45: 짝 세기가 키 필드 이름을 가진 첫 읽은 입력을 골라 L54의 원천 키를 같은 이름 필드를 가진 달력 키에서 셌고, L184의 상대를 기준표로 적었다. 병합 호출의
    두 피연산자를 AST로 거슬러 — 대입·`self.<메서드>()`의 return(인자를 이어서)·함수 인자(범위 안 호출 자리, 없으면 클래스가 받는 값)·for 변수의 반복 대상·`append` —
    닿은 식의 줄에 있는 인덱스 자원 참조를 출처로. 병합 전 NA 바꾸기(`replace(…, NA)`)도 길에서 줍는다."""
    from src.infrastructure.deployed_code import merge_flows

    flows = merge_flows({LM: line_merge_source()}, LM_READS, [LM])
    assert sorted(flows) == [(LM, 54), (LM, 60), (LM, 184)]
    left, right = flows[(LM, 54)]
    assert left.origins == ("rediskey:ref:master",) and right.origins == ("param:handle.records",)
    assert (LM, 154) in right.lines and (LM, 154) not in left.lines                                      # 키를 만든 자리는 오른쪽 길에 있다
    assert right.nulls == (("", "value", "", f"{LM}:L11"),) and left.nulls == ()
    left, right = flows[(LM, 60)]
    assert left.origins == ("param:handle.records",) and right.origins == ("rediskey:ref:master",)       # 열 고르기(`master[[…]]`)를 거쳐도 기준표
    left, right = flows[(LM, 184)]
    assert left.origins == ("param:handle.records",) and right.origins == ("rediskey:cal:days",)         # 상대는 달력 키로 만든 프레임
    assert right.nulls == (("code", "value", "", f"{LM}:L181"),)                                         # 사전 꼴은 그 열 한정


def test_source_flows는_키를_만든_자리의_프레임을_for_컴프리헨션_lambda_변수의_반복_대상으로_거슬러_간다():
    from src.infrastructure.deployed_code import source_flows

    got = source_flows({LM: line_merge_source()}, LM_READS, [("line_key", "line_cd", LM, 154), ("wg", "wg_code", LM, 154)])
    assert got[("line_key", LM, 154)].origins == ("param:handle.records",)
    assert got[("wg", LM, 154)].nulls == (("", "value", "", f"{LM}:L11"),)
    text = ("import pandas as pd\n\n\nclass P:\n    def run(self, rows):\n"
            '        a = pd.DataFrame([{"k": e.get("kf")} for e in self.redis.hgetall(self.cfg["redis_key"]["feed"])])\n'
            '        b = pd.DataFrame(rows).apply(lambda r: {"k": r["kf"]}, axis=1)\n'
            '        c = {"k": rows.get("kf")}\n')
    reads = {("p.py", 6): ("rediskey:feed",)}
    got = source_flows({"p.py": text}, reads, [("k", "kf", "p.py", 6), ("k", "kf", "p.py", 7), ("k", "kf", "p.py", 8), ("k", "kf", "p.py", 99)])
    assert got[("k", "p.py", 6)].origins == ("rediskey:feed",)                                          # 컴프리헨션 변수 → 반복 대상(읽기 호출)
    assert got[("k", "p.py", 7)].origins == ("param:run.rows",)                                          # lambda 인자 → 그 lambda를 받는 호출의 받는 쪽
    assert got[("k", "p.py", 8)].origins == ("param:run.rows",)
    assert got[("k", "p.py", 99)].origins == ()                                                          # 자리를 못 찾으면 빈 흐름


def test_merge_flows는_읽기_호출의_받는_쪽과_키를_출처로_안_세고_호출_자리가_출처를_못_대면_받는_값이다():
    """`redis.get(cfg[…])`의 `redis`·`cfg`가 진입 메서드의 인자여도 그것은 접속 객체와 키다 — 출처는 그 읽기의 자원 참조뿐이다(인자 표지가 섞이면 걷기가 메시지 입력을
    후보로 더해 같은 이름 필드에서 여럿이 된다). 키를 변수로 받아도 그 변수의 대입 줄의 자원 참조를 줍는다. 설정 꼴 식(`cfg[…]`)과 키워드 인자는 키 자리다. 한 줄
    병합에서 한쪽이 읽는 자원을 다른 쪽이 줍지 않는다. 같은 메서드를 두 번 부르면 부른 자리의 인자를 잇는다. 범위 안 호출 자리를 따라가도 출처가 없으면 그 인자가
    받는 값이다."""
    from src.infrastructure.deployed_code import merge_flows

    text = ("import json\nimport pandas as pd\nfrom feed import load_rows\n\n\n"
            "class Base:\n    def loop(self):\n        for msg in self.consumer:\n            self.handle(self.cfg, self.redis, msg.value, self.names)\n\n\n"
            "class P(Base):\n    def handle(self, cfg, redis, rows, names):\n"
            '        key = cfg["redis_key"]["ref"]\n'
            "        doc = json.loads(redis.get(key))\n"
            '        ref = pd.DataFrame(doc.get("codes", []), columns=names)\n'
            '        left = pd.merge(pd.DataFrame(rows), ref, left_on="a", right_on="b")\n'
            '        other = pd.merge(left=ref, right=pd.DataFrame(rows), on="b")\n'
            '        ghost = self.unknown.merge(ref, on="b")\n'
            '        inline = pd.DataFrame(rows).merge(pd.DataFrame(json.loads(redis.get(cfg["redis_key"]["ref"]))), on="b")\n'
            '        extra = pd.DataFrame(load_rows(cfg["redis_key"]["feed"])).merge(ref, on="b")\n'
            "        a = self._frame(rows)\n"
            "        b = self._frame(ref)\n"
            '        both = a.merge(b, on="b")\n'
            "\n    def _frame(self, x):\n        return pd.DataFrame(x)\n"
            "\n    def other(self, redis, slot):\n        return pd.DataFrame(json.loads(redis.get(slot))).merge(self.ref_df, on=\"b\")\n")
    reads = {("p.py", 14): ("rediskey:ref",), ("p.py", 20): ("rediskey:ref",), ("p.py", 21): ("rediskey:feed",)}
    flows = {line: (left.origins, right.origins) for (_, line), (left, right) in merge_flows({"p.py": text}, reads, ["p.py"]).items()}
    assert flows[17] == (("param:handle.rows",), ("rediskey:ref",))                                     # `doc.get("codes", [])`는 사전 읽기, `columns=`는 키 자리
    assert flows[18] == (("rediskey:ref",), ("param:handle.rows",))                                     # 키워드 left=·right=
    assert flows[19] == ((), ("rediskey:ref",))                                                         # 따라갈 수 없으면 비었다(걷기가 못 정한다)
    assert flows[20] == (("param:handle.rows",), ("rediskey:ref",))                                     # 한 줄 병합 — 오른쪽이 읽는 자원은 오른쪽 것
    assert flows[21] == (("rediskey:feed",), ("rediskey:ref",))                                         # 설정 꼴 식의 자원 참조(읽기 동사가 없어도)
    assert flows[24] == (("param:handle.rows",), ("rediskey:ref",))                                     # 부른 자리마다 그 인자
    assert flows[30] == ((), ())                                                                         # 읽기의 키 인자는 받는 값이 아니다


def test_na_rules는_replace가_NA로_바꾸는_값_정규식_사전_열_한정을_읽고_NA가_아니면_없다():
    import ast

    from src.infrastructure.deployed_code import na_rules

    def rules(src):
        return na_rules(ast.parse(src).body[0].value)
    assert rules('df.replace("", np.nan)') == [("", "value", "")]
    assert rules('df.replace(["", " "], pd.NA)') == [("", "value", ""), ("", "value", " ")]
    assert rules('df.replace({"": None, "-": "x"})') == [("", "value", "")]
    assert rules('df.replace({"code": {"": None}})') == [("code", "value", "")]
    assert rules('df.replace(r"^\\s*$", np.nan, regex=True)') == [("", "regex", "^\\s*$")]
    assert rules('df.replace(regex=r"^\\s*$", value=float("nan"))') == [("", "regex", "^\\s*$")]
    assert rules('df["ws"].replace("", numpy.nan)') == [("ws", "value", "")]
    assert rules('df.replace("", "-")') == [] and rules('df.replace("", fill)') == [] and rules('df.fillna("")') == [] and rules("name.replace") == []


async def test_filter_lines의_병합식에는_쪽마다_출처와_NA_바꾸기_키_열마다_프레임_출처가_붙고_피연산자로_안_흐르는_sources는_빠진다(clock):
    """R3-5z ㉟: 병합식 조회가 범위(클래스·진입에서 닿는 부모 멤버·이은 컴포넌트 파일)의 AST로 두 피연산자와 키를 만든 프레임을 거슬러 인덱스의 읽기 자원 참조까지 잇는다.
    `sources`는 그 쪽 피연산자의 길에 있는 자리만 — 이름만 같은 다른 프레임에서 만든 열은 그 병합의 것이 아니다."""
    from src.domain.envelope import ProbeResult
    from src.infrastructure.deployed_code import DeployedCode
    from src.knowledge import index as ix
    from src.knowledge.flow import Name
    from src.knowledge.schema import Deployment, Service, Topology

    files = {"wk/__init__.py": "", LM: line_merge_source() + ('\n\nclass Elsewhere:\n    def run(self, rows):\n'
                                                              '        return pd.DataFrame([{"line_key": r.get("cal_line")} for r in rows])\n')}

    class Reader:
        async def snapshot(self, repo, commit):
            return ProbeResult.succeeded(dict(files), source="s", clock=clock)

    code = DeployedCode(Reader(), Topology(services={"processor": Service(repo="dt-proc", role="가공한다")}), Deployment(), gbm="mx", fct="gumi", clock=clock)
    code.attach_index(await ix.build_index({"dt-proc": _repo_src(files)}, names=[Name("rediskey", "ref:master", "redis_key.master"),
                                                                                 Name("rediskey", "cal:days", "redis_key.calendar")],
                                           commits={"dt-proc": "c2"}))
    scan = await code.filter_lines("LineMerger")
    by = {m.line: m for m in scan.merges}
    assert sorted(by) == [54, 60, 184]
    m = by[54]
    assert (m.left_from, m.right_from) == (["rediskey:ref:master"], ["param:handle.records"])
    assert m.sources == [("line_key", "line_cd", LM, 154)] and m.source_from == {"line_key": ["param:handle.records"]}
    assert m.nulls == [("right", "", "value", "", f"{LM}:L11")]
    assert (by[184].right_from, by[184].nulls) == (["rediskey:cal:days"], [("left", "", "value", "", f"{LM}:L11"), ("right", "code", "value", "", f"{LM}:L181")])
    assert by[60].sources == [("wg", "wg_code", LM, 154)] and by[60].right_from == ["rediskey:ref:master"]


# ── R3-5z ㊲ — 프레임 출처 추적 고치기(kwargs·MRO·긴 길·생성자·같은 이름 키) ──

def _at(text: str, snippet: str) -> int:
    return next(i for i, line in enumerate(text.splitlines(), 1) if snippet in line)


def test_merge_flows는_kwargs의_키워드를_부르는_자리의_같은_이름_키워드로_펼침과_사전을_거쳐_따라간다():
    """요청 1: `**kwargs`를 받는 메서드의 `kwargs.get("<이름>")`·`kwargs["<이름>"]`는 부르는 자리의 같은 이름 키워드 값이다 — 매개변수로 안 보여 끊기고, 펼침(`**kw`) 자리에서
    인자 짝을 못 지어 "받는 값"으로 떨어졌다. 펼침이 부른 쪽의 `**kwargs`면 그 메서드를 부르는 자리로, 사전 리터럴·`dict(…)`이면 그 키로. 이은 호출(`self.pick(frame=…)`)은 그
    자리의 키워드만. 부르는 자리가 없을 때만 받는 값."""
    from src.infrastructure.deployed_code import merge_flows

    text = ("import json\nimport pandas as pd\n\n\nclass P:\n"
            "    def handle(self, records):\n"
            "        src = pd.DataFrame(records)\n"
            '        ref = pd.DataFrame(json.loads(self.redis.get(self.cfg["redis_key"]["ref"])))\n'
            "        self.relay(frame=src, master=ref)\n"
            '        self.other(**{"frame": self.alt(), "master": ref})\n'
            "        return self.step(frame=src, master=self.extra())\n\n"
            "    def relay(self, **kw):\n"
            "        return self.step(**kw)\n\n"
            "    def other(self, **opts):\n"
            "        return self.step(**dict(frame=opts['frame'], master=opts.get('master')))\n\n"
            "    def step(self, **kwargs):\n"
            '        frame = kwargs.get("frame")\n'
            '        master = kwargs["master"]\n'
            '        return frame.merge(master, on="k")\n\n'
            "    def alt(self):\n"
            '        return pd.DataFrame(json.loads(self.redis.get(self.cfg["redis_key"]["alt"])))\n\n'
            "    def extra(self):\n"
            '        return pd.DataFrame(json.loads(self.redis.get(self.cfg["redis_key"]["extra"])))\n\n'
            "    def twice(self, records):\n"
            "        src = pd.DataFrame(records)\n"
            "        x = self.pick(frame=src)\n"
            "        y = self.pick(frame=self.alt())\n"
            '        return x.merge(y, on="k")\n\n'
            "    def pick(self, **kw):\n"
            '        return kw["frame"]\n\n\n'
            "class Q:\n"
            "    def run(self, **kwargs):\n"
            '        return kwargs["a"].merge(kwargs["b"], on="k")\n')
    reads = {("p.py", _at(text, '["ref"]')): ("rediskey:ref",), ("p.py", _at(text, '["alt"]')): ("rediskey:alt",),
             ("p.py", _at(text, '["extra"]')): ("rediskey:extra",)}
    flows = {line: (set(left.origins), set(right.origins)) for (_, line), (left, right) in merge_flows({"p.py": text}, reads, ["p.py"]).items()}
    # 직접 부른 자리·`**kw` 펼침(relay)·사전 리터럴과 `dict(…)` 펼침(other)이 저마다 댄 것
    assert flows[_at(text, "return frame.merge")] == ({"param:handle.records", "rediskey:alt"}, {"rediskey:ref", "rediskey:extra"})
    assert flows[_at(text, "return x.merge")] == ({"param:twice.records"}, {"rediskey:alt"})                    # 이은 호출은 그 자리의 키워드만
    assert flows[_at(text, 'kwargs["a"].merge')] == ({"param:run.**a"}, {"param:run.**b"})                   # 부르는 자리가 없으면 받는 값


def test_merge_flows는_self_메서드와_호출_자리를_시작_클래스의_C3_MRO로_풀어_같은_정의만_쓴다():
    """요청 2: `self.<메서드>`가 같은 파일의 첫 정의로 풀리고, 인자를 거슬러 갈 호출 자리에 다른 클래스의 같은 이름 메서드 호출이 섞였다. 추적을 시작한 클래스의 MRO(C3)에
    든 클래스의 메서드에서 `self`는 그 클래스다 — 그 MRO로 정의를 풀고, 호출 자리는 그렇게 풀어 같은 정의에 닿는 것만. MRO 밖 클래스의 `self`는 그 클래스다."""
    from src.infrastructure.deployed_code import merge_flows

    text = ("import json\nimport pandas as pd\n\n\n"
            "class Mixin:\n    def _load(self, rows):\n"
            '        return pd.DataFrame(json.loads(self.redis.get(self.cfg["redis_key"]["mixin"])))\n\n\n'
            "class Base:\n    def run(self, rows):\n        a = self._load(rows)\n        b = self._mix(rows)\n"
            '        return a.merge(b, on="k")\n\n'
            "    def kick(self):\n        return self.run(self.feed)\n\n\n"
            "class A(Mixin, Base):\n    def _mix(self, rows):\n"
            '        return pd.DataFrame(rows).merge(self._load(rows), on="j")\n\n\n'
            "class B(Base):\n    def _load(self, rows):\n        return pd.DataFrame(rows)\n\n"
            "    def _mix(self, rows):\n"
            '        return pd.DataFrame(json.loads(self.redis.get(self.cfg["redis_key"]["b"])))\n\n\n'
            "class C:\n    def go(self, other):\n        return self._mix(other)\n\n"
            "    def _mix(self, rows):\n"
            '        return pd.DataFrame(json.loads(self.redis.get(self.cfg["redis_key"]["c"])))\n')
    reads = {("p.py", _at(text, '["mixin"]')): ("rediskey:mixin",), ("p.py", _at(text, '["b"]')): ("rediskey:b",), ("p.py", _at(text, '["c"]')): ("rediskey:c",)}
    run = _at(text, 'return a.merge(b, on="k")')
    in_a = _at(text, 'return pd.DataFrame(rows).merge(self._load(rows), on="j")')

    def origins(start):
        return {line: (left.origins, right.origins) for (_, line), (left, right) in merge_flows({"p.py": text}, reads, ["p.py"], start=start).items()}
    a = origins(("p.py", _at(text, "class A(Mixin, Base):")))
    assert a[run] == (("rediskey:mixin",), ("param:run.rows", "rediskey:mixin"))          # A의 MRO: A → Mixin → Base — `_load`는 Mixin의 것
    assert a[in_a] == (("param:run.rows",), ("rediskey:mixin",))                            # C의 `self._mix(other)`는 C의 정의라 A의 호출 자리가 아니다
    # `run`을 부르는 자리(kick)는 있지만 출처를 못 댄다(`self.feed`는 대입이 없다) — 그래도 받는 값이다(잘린 것이 아니다)
    b = origins(("p.py", _at(text, "class B(Base):")))
    assert b[run] == (("param:run.rows",), ("rediskey:b",))
    # 시작 클래스를 모르면 그 메서드가 든 클래스(Base)의 MRO — 거기 `_load`가 없어 풀리지 않는다(다른 클래스의 같은 이름 정의를 고르지 않는다), 모르는 변환 호출로 본다
    assert origins(None)[run][0] == ("param:run.rows",)


def test_merge_flows는_긴_길을_끝까지_따라가고_상한에_잘리면_받는_값이_아니라_잘림이다():
    """요청 3: <처리 클래스> → 파이프라인 → 기반 읽기까지 가는 긴 길이 깊이 상한에 잘려 받는 값으로 떨어졌다(잘림에 표시가 없어 호출 자리가 출처를 못 댄 것과 같게 보였다).
    깊이는 걸음으로 세고 크게 둔다. 그래도 잘리면 그 흐름은 출처 없이 `cut` — 받는 값을 더하지 않고, 잘리기 전에 주운 출처도 버린다(덜 본 출처로 입력을 고르지 않게).
    병합식에는 잘린 쪽이 실린다."""
    from src.domain.case import MergeHit
    from src.infrastructure.deployed_code import _with_flows, merge_flows

    def chain(n, near=False):
        body = ["import json", "import pandas as pd", "", "", "class P:",
                "    def handle(self):", '        raw = self.redis.get(self.cfg["redis_key"]["deep"])', "        return self.s0(raw)", "",
                "    def near(self):", '        return pd.DataFrame(json.loads(self.redis.get(self.cfg["redis_key"]["near"])))', ""]
        for i in range(n):
            body += [f"    def s{i}(self, d{i}):", f"        x{i} = d{i}", f"        return self.s{i + 1}(x{i})", ""]
        left = "pd.concat([self.near(), pd.DataFrame(json.loads(d))])" if near else "pd.DataFrame(json.loads(d))"
        body += [f"    def s{n}(self, d):", f'        return {left}.merge(pd.DataFrame(), on="k")', ""]
        return "\n".join(body)
    reads = {("p.py", 7): ("rediskey:deep",), ("p.py", 11): ("rediskey:near",)}
    [(left, _)] = merge_flows({"p.py": chain(30)}, reads, ["p.py"]).values()
    assert left.origins == ("rediskey:deep",) and not left.cut
    flows = merge_flows({"p.py": chain(400, near=True)}, reads, ["p.py"])
    [((path, line), (left, right))] = flows.items()
    assert left.cut and left.origins == () and not right.cut                               # 잘렸으면 받는 값이 아니고, 먼저 주운 near도 버린다
    m = _with_flows(MergeHit(path=path, line=line, text="", left=["k"], right=["k"]), flows, {}, [])
    assert (m.left_from, m.cut) == ([], ["left"])


def test_c3_order는_파이썬_MRO와_같다():
    """요청 2의 MRO는 파이썬의 C3다 — 마름모 상속에서 깊이 우선과 다르다."""
    from src.infrastructure.deployed_code import c3_order

    class O: pass
    class A(O): pass
    class B(O): pass
    class C(A, B): pass
    class D(B): pass
    class E(C, D): pass
    bases = {k: [b.__name__ for b in v.__bases__ if b is not object] for k, v in {"O": O, "A": A, "B": B, "C": C, "D": D, "E": E}.items()}
    assert c3_order("E", lambda c: bases[c]) == [k.__name__ for k in E.__mro__ if k is not object]
    assert c3_order("X", lambda c: {"X": ["Y"], "Y": ["X"]}.get(c, [])) == ["X", "Y"]             # 순환도 던지지 않는다


def test_merge_flows는_생성자_인자_init_매개변수_설정_이름_딕셔너리_키를_데이터로_안_따라간다():
    """요청 4: 생성자 인자는 들어오는 데이터가 아니다(프레임 라이브러리의 생성자 `pd.DataFrame(…)`만 변환 호출). `__init__`의 매개변수·설정 이름(`cfg`)도 받는 값이 아니다.
    딕셔너리 리터럴의 키는 필드 이름 자리 — 값만 데이터다."""
    from src.infrastructure.deployed_code import merge_flows

    text = ("import json\nimport pandas as pd\nfrom pandas import DataFrame\nfrom pipe import Pipeline\n\n\n"
            "class P:\n    def __init__(self, options, loader):\n        self.pipe = Pipeline(options, loader)\n        self.base = options\n\n"
            "    def handle(self, records, col, cfg):\n"
            "        src = DataFrame(records)\n"
            "        piped = self.pipe.run()\n"
            "        named = pd.DataFrame([{col: r} for r in self.base])\n"
            "        conf = pd.DataFrame(cfg)\n"
            '        a = src.merge(piped, on="k")\n'
            '        b = src.merge(named, on="k")\n'
            '        c = src.merge(conf, on="k")\n'
            '        d = src.merge(Holder(records).frame(), on="k")\n')
    flows = {line: (left.origins, right.origins) for (_, line), (left, right) in merge_flows({"p.py": text}, {}, ["p.py"]).items()}
    assert flows[_at(text, "a = src.merge")] == (("param:handle.records",), ())             # `from pandas import DataFrame`은 변환 호출
    assert flows[_at(text, "b = src.merge")] == (("param:handle.records",), ())
    assert flows[_at(text, "c = src.merge")] == (("param:handle.records",), ())
    assert flows[_at(text, "d = src.merge")] == (("param:handle.records",), ())             # 생성자에 넘긴 원천도 그 객체의 데이터가 아니다


async def test_filter_lines의_병합식은_같은_이름_키를_만든_자리의_쪽과_잘린_쪽을_싣는다(clock):
    """요청 5: 키 이름이 두 쪽에 같으면(`on=`) 걷기가 늘 왼쪽으로 보아 오른쪽 피연산자에서 만든 키의 상대가 자기 자신이 됐다("두 쪽이 같은 입력"). 그 자리가 길에 있는
    피연산자를 `source_side`에 싣는다. 잘린 흐름의 쪽은 `cut`."""
    from src.domain.envelope import ProbeResult
    from src.infrastructure.deployed_code import DeployedCode
    from src.knowledge import index as ix
    from src.knowledge.flow import Name
    from src.knowledge.schema import Deployment, Service, Topology
    from tests.support import LM2, line_merge2_source

    files = {"wk/__init__.py": "", LM2: line_merge2_source()}

    class Reader:
        async def snapshot(self, repo, commit):
            return ProbeResult.succeeded(dict(files), source="s", clock=clock)

    code = DeployedCode(Reader(), Topology(services={"processor": Service(repo="dt-proc", role="가공한다")}), Deployment(), gbm="mx", fct="gumi", clock=clock)
    code.attach_index(await ix.build_index({"dt-proc": _repo_src(files)}, names=[Name("rediskey", "ref:master", "redis_key.master"),
                                                                                 Name("rediskey", "cal:days", "redis_key.calendar"),
                                                                                 Name("rediskey", "audit:rows", "redis_key.audit")],
                                           commits={"dt-proc": "c2"}))
    scan = await code.filter_lines("LineMerger2")
    text = line_merge2_source()
    out, days = sorted(scan.merges, key=lambda m: m.line)
    assert out.line == _at(text, "out = master.merge") and days.line == _at(text, "days = kwargs")
    assert (out.left_from, out.right_from) == (["rediskey:ref:master"], ["param:run.records"])
    assert out.source_side == {"wg": "right", "line_name": "right", "line_key": "right"} and out.cut == []
    assert {c: o for c, o in out.source_from.items()} == {"wg": ["param:run.records"], "line_name": ["param:run.records"], "line_key": ["param:run.records"]}
    assert (days.left_from, days.right_from, days.source_side) == (["rediskey:cal:days"], ["param:run.records"], {"line_key": "right"})
    na_line = _at(text, ".replace(")
    assert out.nulls == [("right", "", "value", "", f"{LM2}:L{na_line}")]
