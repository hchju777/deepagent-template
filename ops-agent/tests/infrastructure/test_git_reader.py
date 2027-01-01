"""**진짜 git 레포를 만들어서** 검증한다.

가짜로는 증명이 안 되는 자리다. 이 어댑터의 핵심 계약이 `git show <옛 커밋>:경로`가
**그 커밋 시점의 내용**을 준다는 것인데, 목을 세우면 목이 그렇게 답하도록 우리가
정해 놓고 "된다"고 확인하는 꼴이 된다 — 이 리포가 `ScriptedAdapter`로 이미 당한
거짓 초록이다.

git이 없는 환경에서는 건너뛴다. **조용히는 아니다** — skip 사유가 찍힌다.
"""
import asyncio
import shutil
import subprocess
import sys

import pytest

from src.config.schema_site import RepoConfig
from src.infrastructure.git_reader import RealCodeReader
from tests.support import declare_submodule_at, git, populate_submodule

pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="git이 없다")


def _run(*args, cwd):
    """`tests/support.git`로 돌린다 — 실패하면 **git이 한 말을 들고 죽는다.**

    로컬 경로 submodule 허용(`-c protocol.file.allow=always`)도 거기서 붙는다.
    빠지면 `fatal: transport 'file' not allowed`만 남고 무엇을 검증하다 실패한
    것인지 안 보인다.
    """
    assert args and args[0] == "git", args
    return git(*args[1:], cwd=cwd)


@pytest.fixture
def repo(tmp_path):
    """커밋 두 개짜리 레포. **옛 커밋과 새 커밋의 내용이 다르다** — 그게 요점이다."""
    root = tmp_path / "dt-core"
    (root / "config").mkdir(parents=True)
    # **레포 안에서** init한다. 부모에서 하면 `.git`이 한 층 위에 생기고, 그러면
    # 어댑터가 ".git이 없다"로 실패하는데 **다른 테스트가 그걸 통과로 읽는다** —
    # 처음에 그렇게 썼고, "없는 커밋" 테스트가 엉뚱한 이유로 초록이었다.
    _run("git", "init", "-q", "-b", "main", cwd=root)
    _run("git", "config", "user.email", "t@t", cwd=root)
    _run("git", "config", "user.name", "t", cwd=root)

    (root / "config" / "common.json").write_text(
        '{"mongo": {"source": "OLD_NAME"}}\n', encoding="utf-8")
    (root / "app.py").write_text("def handle():\n    pass\n", encoding="utf-8")
    _run("git", "add", "-A", cwd=root)
    _run("git", "commit", "-qm", "first", cwd=root)
    old = git("rev-parse", "HEAD", cwd=root).stdout.strip()

    (root / "config" / "common.json").write_text(
        '{"mongo": {"source": "NEW_NAME"}}\n', encoding="utf-8")
    _run("git", "add", "-A", cwd=root)
    _run("git", "commit", "-qm", "second", cwd=root)
    return root, old


@pytest.fixture
def reader(repo, clock):
    root, _ = repo
    return RealCodeReader([RepoConfig(name="dt-core", url="https://git.example.com/dt-core",
                                      path=str(root))], clock=clock)


async def test_옛_커밋의_내용을_읽는다(reader, repo):
    """**이 어댑터가 존재하는 이유다.**

    사이트가 뒤처져 있는데 최신 코드를 읽으면, 떠 있지도 않은 코드로 확신에 찬
    오답을 낸다. 배포 커밋을 지정해 읽을 수 있어야 그게 막힌다.
    """
    _, old = repo
    got = await reader.show("dt-core", old, "config/common.json")
    assert got.status == "ok", got.error
    assert "OLD_NAME" in got.data and "NEW_NAME" not in got.data

    fresh = await reader.show("dt-core", "main", "config/common.json")
    assert "NEW_NAME" in fresh.data


async def test_대상의_config_파일에서_이름을_찾는다(reader):
    """이름은 코드가 아니라 **대상의 config 파일**에 있다(사내 확인).
    그래서 `git grep`의 실제 쓸모가 여기다."""
    got = await reader.grep("dt-core", "main", ["NEW_NAME"])
    assert got.status == "ok", got.error
    assert "config/common.json" in got.data


async def test_문맥을_청하면_앞뒤_줄이_대시로_온다(reader):
    """`context=1`이면 `-C1`. 기본은 0이다 — 리드의 `code.grep` 출력이 불어나면 안 된다."""
    plain = await reader.grep("dt-core", "main", ["handle"])
    with_ctx = await reader.grep("dt-core", "main", ["handle"], context=1)
    assert plain.status == with_ctx.status == "ok", (plain.error, with_ctx.error)
    assert not [l for l in plain.data.splitlines() if "app.py-" in l]
    assert [l for l in with_ctx.data.splitlines() if "app.py-2-" in l and "pass" in l]


async def test_고정_문자열이면_점이_점이다(reader):
    """흐름 추출은 config의 리터럴을 찾는다 — `NEW.NAME`이 `NEW_NAME`에 맞으면 거짓 엣지다.
    기본은 정규식 그대로다(리드의 `code.grep`)."""
    loose = await reader.grep("dt-core", "main", ["NEW.NAME"])
    strict = await reader.grep("dt-core", "main", ["NEW.NAME"], fixed=True)
    assert "config/common.json" in loose.data
    assert strict.status == "ok" and strict.data.strip() == ""


async def test_흐름용_상한은_호출부가_따로_준다(reader, repo):
    """400줄은 리드에게 주는 봉투의 상한이다. 그래프 재료는 더 받되 잘리면 똑같이 말한다."""
    root, _ = repo
    (root / "big.txt").write_text("".join(f"ROW {i}\n" for i in range(1000)), encoding="utf-8")
    _run("git", "add", "-A", cwd=root)
    _run("git", "commit", "-qm", "big", cwd=root)
    default = await reader.grep("dt-core", "main", ["ROW"])
    assert default.envelope.complete is False and len(default.data.splitlines()) == 400
    wide = await reader.grep("dt-core", "main", ["ROW"], max_lines=5000, max_chars=10_000_000)
    assert wide.envelope.complete is True and len(wide.data.splitlines()) == 1000


async def test_결과가_없는_것은_오류가_아니다(reader):
    """`git grep`은 못 찾으면 1로 끝난다. 그걸 오류로 삼으면 **"없다"가 "못 봤다"가
    되고**, 둘은 완전히 다른 사실이다(5단계의 `unreachable`과 같은 계열)."""
    got = await reader.grep("dt-core", "main", ["존재하지_않는_문자열"])
    assert got.status == "ok", got.error
    assert got.data.strip() == ""


async def test_패턴이_대시로_시작해도_옵션으로_안_읽힌다(reader):
    """`-e`로 넘기는 이유다(decisions ⑨). 안 그러면 git이 죽거나 엉뚱하게 돈다."""
    got = await reader.grep("dt-core", "main", ["-NEW_NAME"])
    assert got.status == "ok", got.error


async def test_없는_커밋은_값으로_실패한다(reader):
    """배포 커밋 선언이 오래되면 **일상적으로** 일어난다 — 던지면 조사가 죽는다."""
    got = await reader.show("dt-core", "0" * 40, "app.py")
    assert got.status == "error"
    # **이유가 맞는지까지 본다.** 그냥 error면 ".git이 없다"로 실패해도 통과한다 —
    # 실제로 그랬다(픽스처가 부모에서 init했고 이 테스트만 초록이었다).
    assert ".git이 없다" not in got.error


async def test_등재되지_않은_레포는_포트에_닿기_전에_거부된다(reader):
    got = await reader.show("남의레포", "main", "app.py")
    assert got.status == "error"
    assert "등재되지 않은" in got.error


async def test_git이_아닌_디렉터리는_이유를_말한다(tmp_path, clock):
    """작업 트리만 복사되면 **우리 설계의 전제가 통째로 무너진다**(⑤-2).
    증상이 "코드 증거가 조용히 안 나온다"가 되면 안 된다."""
    plain = tmp_path / "plain"
    plain.mkdir()
    reader = RealCodeReader([RepoConfig(name="x", url="https://git.example.com/x",
                                        path=str(plain))], clock=clock)
    got = await reader.show("x", "main", "a.py")
    assert got.status == "error" and ".git이 없다" in got.error


async def test_파일_목록을_돌려준다(reader):
    got = await reader.ls("dt-core", "main")
    assert got.status == "ok" and "app.py" in got.data


# ── submodule 경계 ────────────────────────────────────────────────

@pytest.fixture
def nested(tmp_path):
    """부모 + 진짜 submodule. **안 채워진 클론**과 채워진 클론을 둘 다 준다.

    사내에서 기본으로 나오는 모양이 안 채워진 쪽이다(`git clone`에
    `--recurse-submodules`가 없으면). 그 상태에서 git이 하는 말을 목으로 흉내 내면
    이 테스트는 아무것도 증명하지 못한다 — 우리가 잡으려는 것이 정확히
    **git의 실제 행동**이기 때문이다.
    """
    lib = tmp_path / "libs"
    lib.mkdir()
    _run("git", "init", "-q", "-b", "main", cwd=lib)
    _run("git", "config", "user.email", "t@t", cwd=lib)
    _run("git", "config", "user.name", "t", cwd=lib)
    (lib / "kafka.json").write_text('{"topic": "ALARM_EVENT"}\n', encoding="utf-8")
    _run("git", "add", "-A", cwd=lib)
    _run("git", "commit", "-qm", "topic", cwd=lib)

    parent = tmp_path / "parent"
    parent.mkdir()
    _run("git", "init", "-q", "-b", "main", cwd=parent)
    _run("git", "config", "user.email", "t@t", cwd=parent)
    _run("git", "config", "user.name", "t", cwd=parent)
    (parent / "app.py").write_text("import libs\n", encoding="utf-8")
    _run("git", "add", "-A", cwd=parent)
    _run("git", "commit", "-qm", "first", cwd=parent)
    head = git("rev-parse", "HEAD", cwd=lib).stdout.strip()
    declare_submodule_at(parent, lib, head, path="vendor/libs")

    blind = tmp_path / "blind"
    _run("git", "clone", "-q", str(parent), str(blind), cwd=tmp_path)
    full = tmp_path / "full"
    _run("git", "clone", "-q", str(parent), str(full), cwd=tmp_path)
    populate_submodule(full, "vendor/libs")
    return blind, full


def _reader_at(path, clock):
    return RealCodeReader([RepoConfig(name="dt-core", url="https://git.example.com/dt-core",
                                      path=str(path))], clock=clock)


async def test_안_채워진_submodule의_파일은_없다고_하지_않는다(nested, clock):
    """git은 여기서 `does not exist in 'main'`이라고 한다 — **거짓말이다.** 있다.

    그 말을 그대로 흘리면 리드는 "그 파일은 없다"를 사실로 삼는다. 우리는
    "**우리가 못 보는 것**"이라고 말해야 한다(5단계의 `unreachable`과 같은 구별).
    """
    blind, _ = nested
    got = await _reader_at(blind, clock).show("dt-core", "main", "vendor/libs/kafka.json")
    assert got.status == "error"
    assert "submodule" in got.error and "안 채워져" in got.error


async def test_안_채워진_submodule이면_grep이_조용히_0건을_안_준다(nested, clock):
    """**이 파일에서 제일 위험한 자리다.**

    측정한 사실(git 2.43): 안 채워진 submodule을 두고 `git grep`은 종료코드 1에
    stdout도 stderr도 비어 있다. `--recurse-submodules`를 붙여도 똑같이 조용하다.
    우리 `_git`은 grep의 1을 "결과 없음"으로 읽으므로, 봉투가 말하지 않으면
    2차의 판정이 **"코드에 그런 게 없다"**를 단정하게 된다.
    """
    blind, _ = nested
    got = await _reader_at(blind, clock).grep("dt-core", "main", ["ALARM_EVENT"])
    assert got.status == "ok"
    assert got.data.strip() == ""          # git은 실제로 아무것도 안 준다
    assert not got.envelope.complete       # 그러나 "없다"고 주장할 수는 없다
    assert "submodule" in got.envelope.truncated_reason


async def test_채워진_submodule_안을_실제로_읽는다(nested, clock):
    """`git show <부모커밋>:서브/경로`는 채워져 있어도 안 들어간다 —
    gitlink를 직접 풀어야 한다. 그게 되는지 **내용으로** 확인한다."""
    _, full = nested
    got = await _reader_at(full, clock).show("dt-core", "main", "vendor/libs/kafka.json")
    assert got.status == "ok", got.error
    assert "ALARM_EVENT" in got.data


async def test_읽은_submodule_버전이_증거에_남는다(nested, clock):
    """**최신이 아니라 그 배포가 쓴 버전**을 읽었다는 것이 증거에 있어야 한다.
    `source`가 안 말하면 나중에 아무도 어느 코드를 본 건지 되짚을 수 없다."""
    _, full = nested
    got = await _reader_at(full, clock).show("dt-core", "main", "vendor/libs/kafka.json")
    assert "submodule vendor/libs@" in got.source


async def test_채워진_submodule_안까지_grep한다(nested, clock):
    _, full = nested
    got = await _reader_at(full, clock).grep("dt-core", "main", ["ALARM_EVENT"])
    assert got.status == "ok", got.error
    assert "vendor/libs/kafka.json" in got.data
    assert got.envelope.complete


async def test_submodule이_없으면_봉투가_멀쩡하다(reader):
    """경고를 오탐으로 남발하면 **진짜 경고가 묻힌다.** 대부분의 레포가 이 경우다."""
    got = await reader.grep("dt-core", "main", ["NEW_NAME"])
    assert got.envelope.complete and got.envelope.truncated_reason is None


async def test_목록도_submodule_안은_못_봤다고_말한다(nested, clock):
    """`ls-tree -r`는 submodule 안으로 안 들어간다 — 이름 하나만 나온다.
    그걸 "그 밑에 파일이 없다"로 읽으면 안 된다."""
    blind, _ = nested
    got = await _reader_at(blind, clock).ls("dt-core", "main")
    assert "vendor/libs" in got.data
    assert not got.envelope.complete and "submodule" in got.envelope.truncated_reason


@pytest.fixture
def behind(nested, tmp_path):
    """**채워졌지만 그 커밋의 버전이 없는** 트리 — 세 번째 상태.

    부모만 당겨지고 submodule은 안 당겨진 모양이다. `.git`이 있으므로 겉보기엔
    정상이고, `code status`가 이걸 안 보면 초록으로 나온다.
    """
    _, full = nested
    lib = tmp_path / "libs"
    (lib / "kafka.json").write_text('{"topic": "MOVED"}\n', encoding="utf-8")
    _run("git", "add", "-A", cwd=lib)
    _run("git", "commit", "-qm", "v2", cwd=lib)
    parent = tmp_path / "parent"
    moved = git("rev-parse", "HEAD", cwd=lib).stdout.strip()
    declare_submodule_at(parent, lib, moved, path="vendor/libs", message="sub moved")
    _run("git", "-c", "fetch.recurseSubmodules=no", "fetch", "-q", "origin", "main",
         cwd=full)
    _run("git", "-c", "submodule.recurse=false", "merge", "--ff-only", "-q",
         "FETCH_HEAD", cwd=full)
    return full


async def test_그_커밋의_submodule_버전이_없으면_우리_말로_실패한다(behind, clock):
    """git은 `exists on disk, but not in '<SHA>'`이라고 한다 — 사람도 리드도
    그걸 "파일이 없다"로 읽는다. 실제로는 **우리가 그 버전을 안 가진 것**이다."""
    got = await _reader_at(behind, clock).show("dt-core", "main", "vendor/libs/kafka.json")
    assert got.status == "error"
    assert "code sync" in got.error
    assert "exists on disk" not in got.error or "안 가진" in got.error


async def test_버전이_없으면_grep이_git의_원문을_안_흘린다(behind, clock):
    """측정: 이 상태의 `git grep --recurse-submodules`는 종료코드 128에
    `unable to read tree`만 남기고 **부모 쪽 결과까지 통째로** 잃는다.
    그 원문을 흘리면 리드가 무엇을 해야 할지 알 수 없다."""
    got = await _reader_at(behind, clock).grep("dt-core", "main", ["import"])
    assert got.status == "error"
    assert "unable to read tree" not in got.error
    assert "code sync" in got.error


# ── 목록이 submodule 안으로 (11d 6b-2) ───────────────────────────────────

async def test_채워진_submodule_안의_파일도_목록에_든다_부모가_박은_버전으로(nested, clock):
    """`ls-tree -r`는 submodule 안으로 안 들어간다 — 인덱서(11d)가 공유 라이브러리를 못 봤던 이유다(사내
    external 2228건 중 738건). `show`·`grep`은 이미 들어가는데 목록만 안 들어갔다. 채워진 것은 **부모가 박은
    SHA로** 한 단계 내려간다 — 서브모듈의 지금 HEAD가 아니다."""
    _, full = nested
    sub = full / "vendor" / "libs"
    git("config", "user.email", "t@t", cwd=sub)
    git("config", "user.name", "t", cwd=sub)
    (sub / "later.json").write_text("{}\n", encoding="utf-8")
    git("add", "-A", cwd=sub)
    git("commit", "-qm", "later", cwd=sub)                        # 서브모듈 HEAD만 옮긴다 — 부모는 옛 SHA 그대로
    reader = _reader_at(full, clock)
    got = await reader.ls("dt-core", "main")
    assert got.status == "ok", got.error
    assert "vendor/libs/kafka.json" in got.data and "app.py" in got.data
    assert "vendor/libs" not in got.data                          # gitlink 이름 하나 대신 그 안의 파일들
    assert "vendor/libs/later.json" not in got.data               # 지금 HEAD가 아니라 부모가 박은 버전
    assert got.envelope.complete
    assert (await reader.ls("dt-core", "main", "vendor/libs")).data == ["vendor/libs/kafka.json"]
    assert (await reader.ls("dt-core", "main", "vendor")).data == ["vendor/libs/kafka.json"]


async def test_그_커밋의_submodule_버전이_없으면_목록은_안_펼치고_이유를_말한다(behind, clock):
    got = await _reader_at(behind, clock).ls("dt-core", "main")
    assert got.status == "ok" and "app.py" in got.data and "vendor/libs" in got.data
    assert not any(n.startswith("vendor/libs/") for n in got.data)
    assert not got.envelope.complete and "code sync" in got.envelope.truncated_reason


async def test_submodule_안_파일을_여럿_읽어도_gitlink와_버전_확인은_한_번이다(nested, clock, monkeypatch):
    """인덱서는 공유 라이브러리 파일을 **하나씩** 읽는다 — 사내는 레포 다섯 × 수백 파일이다. 파일마다 gitlink를
    풀고 객체를 확인하면 Windows에서 subprocess가 수천 개다. gitlink는 커밋으로 주소가 매겨져 안 변하고,
    "그 버전이 있다"는 한 번 참이면 참이다(없다는 sync로 바뀔 수 있어 안 담는다)."""
    _, full = nested
    head = git("rev-parse", "HEAD", cwd=full).stdout.strip()       # 배포 핀은 SHA다 — 참조(`main`)는 움직인다
    reader = _reader_at(full, clock)
    calls = []
    real = reader._git

    async def counting(repo, args, **kw):
        calls.append(args[0])
        return await real(repo, args, **kw)

    monkeypatch.setattr(reader, "_git", counting)
    for _ in range(3):
        got = await reader.show("dt-core", head, "vendor/libs/kafka.json", whole=True)
        assert got.status == "ok", got.error
    assert calls.count("ls-tree") == 1 and calls.count("cat-file") == 1


# ── 커밋 전체를 한 번에 — snapshot (11e) ────────────────────────────

async def test_snapshot은_show와_같은_내용을_한_번에_준다(reader, repo):
    """인덱서가 파일마다 `show`를 띄우던 것이 사내 `code graph` 20분의 정체였다. 한 번에 받되 **내용은
    `show(whole=True)`와 같아야** 인덱스가 바이트까지 같다."""
    _, old = repo
    got = await reader.snapshot("dt-core", old)
    assert got.status == "ok", got.error
    assert got.envelope.complete
    assert set(got.data) == {"config/common.json", "app.py"}
    assert got.data["config/common.json"] == (await reader.show("dt-core", old, "config/common.json", whole=True)).data
    assert "OLD_NAME" in got.data["config/common.json"]
    assert "NEW_NAME" in (await reader.snapshot("dt-core", "main")).data["config/common.json"]


async def test_없는_커밋의_snapshot은_값으로_실패한다(reader):
    got = await reader.snapshot("dt-core", "0000000000000000000000000000000000000000")
    assert got.status == "error" and got.error


async def test_snapshot은_채워진_submodule을_부모가_박은_버전으로_넣는다(nested, clock):
    """`ls`와 같은 규칙 — 서브모듈의 지금 HEAD가 아니라 부모 커밋이 박은 SHA다."""
    _, full = nested
    sub = full / "vendor" / "libs"
    git("config", "user.email", "t@t", cwd=sub)
    git("config", "user.name", "t", cwd=sub)
    (sub / "later.json").write_text("{}\n", encoding="utf-8")
    git("add", "-A", cwd=sub)
    git("commit", "-qm", "later", cwd=sub)                        # 서브모듈 HEAD만 옮긴다
    got = await _reader_at(full, clock).snapshot("dt-core", "main")
    assert got.status == "ok", got.error
    assert got.envelope.complete, got.envelope.truncated_reason
    assert got.data["vendor/libs/kafka.json"] == '{"topic": "ALARM_EVENT"}\n'
    assert "vendor/libs/later.json" not in got.data
    assert "vendor/libs" not in got.data                          # gitlink는 파일이 아니다
    assert "app.py" in got.data and ".gitmodules" in got.data


async def test_snapshot은_안_채워진_submodule을_못_봤다고_말한다(nested, clock, monkeypatch):
    """못 보는 submodule에는 `cat-file`을 **띄우지도 않는다** — git이 거부해 결과가 같더라도 프로세스 하나가
    Windows에서 1초다. 그래서 봉투뿐 아니라 호출 수를 본다."""
    blind, _ = nested
    reader = _reader_at(blind, clock)
    spawned = _spawned(reader, monkeypatch)
    got = await reader.snapshot("dt-core", "main")
    assert got.status == "ok", got.error
    assert spawned.count("cat-file --batch") == 1
    assert not any(c.endswith("@vendor/libs") for c in spawned), spawned   # 그 안에서는 아무것도 안 띄운다
    assert not any(p.startswith("vendor/libs/") for p in got.data)
    assert not got.envelope.complete and "vendor/libs" in got.envelope.truncated_reason


async def test_snapshot은_버전_없는_submodule을_펼치지_않고_이유를_말한다(behind, clock, monkeypatch):
    reader = _reader_at(behind, clock)
    spawned = _spawned(reader, monkeypatch)
    got = await reader.snapshot("dt-core", "main")
    assert got.status == "ok", got.error
    assert spawned.count("cat-file --batch") == 1                  # 없는 버전의 본문을 받으러 가지 않는다
    assert "ls-tree@vendor/libs" not in spawned, spawned              # 그 안에서 띄우는 것은 stale 검사(`cat-file -e`)뿐
    assert not any(p.startswith("vendor/libs/") for p in got.data)
    assert not got.envelope.complete and "code sync" in got.envelope.truncated_reason


def _spawned(reader, monkeypatch) -> list[str]:
    """리더가 띄우는 git 하위 명령을 순서대로 모은다. `cat-file --batch`(스냅샷 본문)는 `cat-file -e`(stale 검사)와
    구분하고, submodule 안에서 띄운 것은 `@경로`를 붙인다 — "그 안에는 띄우지도 않는다"를 세려면 어디서 띄웠는지가 필요하다."""
    calls: list[str] = []
    real = reader._git_bytes

    async def counting(repo, args, **kw):
        name = " ".join(args[:2]) if args[:2] == ["cat-file", "--batch"] else args[0]
        calls.append(name + (f"@{kw['inside']}" if kw.get("inside") else ""))
        return await real(repo, args, **kw)

    monkeypatch.setattr(reader, "_git_bytes", counting)
    return calls


async def test_snapshot은_git을_레포당_한_번_submodule당_한_번만_띄운다(nested, clock, monkeypatch):
    """이게 11e의 요점이다. 레포당 `ls-tree`+`cat-file` 한 쌍(부모·서브모듈)이고 파일마다의 `show`는 없다."""
    _, full = nested
    head = git("rev-parse", "HEAD", cwd=full).stdout.strip()
    reader = _reader_at(full, clock)
    calls = _spawned(reader, monkeypatch)
    got = await reader.snapshot("dt-core", head)
    assert got.status == "ok" and "vendor/libs/kafka.json" in got.data
    assert [c for c in calls if c.startswith("cat-file --batch")] == ["cat-file --batch", "cat-file --batch@vendor/libs"]
    assert calls.count("show") == 1                                   # show는 .gitmodules 선언 읽기 하나뿐


async def test_snapshot은_export_ignore_파일도_show_없이_든다(repo, clock, monkeypatch):
    """`export-ignore`는 `git archive`의 규칙이다 — 저장소의 blob을 읽는 스냅샷에는 그런 구멍이 없어야 하고, 메우려고
    `show`를 띄워서도 안 된다(한때 그랬다: archive로 받고 목록과 대조해 메웠다)."""
    root, _ = repo
    (root / ".gitattributes").write_text("hidden.py export-ignore\n", encoding="utf-8")
    (root / "hidden.py").write_text("def h():\n    pass\n", encoding="utf-8")
    git("add", "-A", cwd=root)
    git("commit", "-qm", "attrs", cwd=root)
    reader = _reader_at(root, clock)
    spawned = _spawned(reader, monkeypatch)
    got = await reader.snapshot("dt-core", "main")
    assert got.status == "ok", got.error
    assert got.data["hidden.py"] == "def h():\n    pass\n"
    assert spawned.count("show") == 1                              # .gitmodules 선언 읽기뿐 — 파일용 show 없음


async def test_snapshot은_작업_트리용_변환을_안_타고_show와_바이트까지_같다(repo, clock):
    """**사내 Windows에서 실제로 난 일이다.** `core.autocrlf=true`에서 `git archive`가 CRLF를 돌려줘 `show`(LF)와
    달랐다 — archive는 체크아웃과 같은 변환(autocrlf, `.gitattributes`의 eol·filter)을 탄다. 스냅샷은 `show <커밋>:<경로>`와
    같은 저장소의 blob이어야 한다: 인덱스가 바이트까지 같고, LFS 같은 filter가 밖으로 나가려 들지도 않는다."""
    root, old = repo
    git("config", "core.autocrlf", "true", cwd=root)
    (root / ".gitattributes").write_text("*.json text eol=crlf\n", encoding="utf-8")
    git("add", "-A", cwd=root)
    git("commit", "-qm", "eol", cwd=root)
    reader = _reader_at(root, clock)
    got = await reader.snapshot("dt-core", "main")
    assert got.status == "ok", got.error
    for path in ("config/common.json", "app.py"):
        shown = await reader.show("dt-core", "main", path, whole=True)
        assert got.data[path] == shown.data, path
        assert "\r" not in got.data[path]
    assert (await reader.snapshot("dt-core", old)).data["config/common.json"] == \
        (await reader.show("dt-core", old, "config/common.json", whole=True)).data


async def test_snapshot은_내용이_같은_두_파일을_둘_다_준다(repo, clock):
    """같은 내용은 같은 blob 하나다 — blob 단위로 받으면 경로 둘에 같은 본문을 **둘 다** 돌려줘야 한다."""
    root, _ = repo
    (root / "twin_a.py").write_text("def same():\n    pass\n", encoding="utf-8")
    (root / "twin_b.py").write_text("def same():\n    pass\n", encoding="utf-8")
    git("add", "-A", cwd=root)
    git("commit", "-qm", "twins", cwd=root)
    got = await _reader_at(root, clock).snapshot("dt-core", "main")
    assert got.status == "ok", got.error
    assert got.data["twin_a.py"] == got.data["twin_b.py"] == "def same():\n    pass\n"


@pytest.mark.parametrize("how", ["취소", "시간 초과"])
async def test_그만_기다리면_git도_죽는다(reader, monkeypatch, how):
    """안 죽이면 도구의 "코드 읽기는 프로세스에 둘"이 거짓이 된다 — 답은 끝났는데 git은 돈다."""
    made, real = [], asyncio.create_subprocess_exec

    async def slow(*cmd, **kwargs):
        made.append(await real(sys.executable, "-c", "import time; time.sleep(60)", **kwargs))
        return made[0]
    monkeypatch.setattr(asyncio, "create_subprocess_exec", slow)
    reading = asyncio.ensure_future(reader._git_bytes("dt-core", ["log"], source="s", timeout=0.3 if how == "시간 초과" else 60))
    if how == "취소":
        for _ in range(500):
            if made:
                break
            await asyncio.sleep(0.01)
        reading.cancel()
        with pytest.raises(asyncio.CancelledError):
            await reading
    else:
        assert (await reading).status == "error"
    assert await asyncio.wait_for(made[0].wait(), 5) != 0
