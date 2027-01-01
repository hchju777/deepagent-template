"""**방어를 하나씩 지워서 테스트가 정말로 빨개지는지 본다** (RED 스윕).

`pytest`가 초록인 것은 "테스트가 통과한다"는 뜻이지 "테스트가 무언가를 지킨다"는
뜻이 아니다. 이 리포는 그 차이로 여러 번 당했다 — 방어를 지워도 초록인 테스트가
실제로 여러 개 있었다(handover.md "초록불이 아무것도 증명하지 않았던 세 번").

여기 모아 둔 것은 11a(대상 코드 확보)의 submodule 관련 방어들이다. 사내 Windows에서
네 라운드에 걸쳐 터진 자리라, **고칠 때마다 전부 다시 돌린다.**

    .venv/bin/python tools/red_sweep.py

각 항목은 제품 소스의 한 조각을 망가뜨리고 → 짝이 되는 테스트를 돌리고 →
**원래대로 되돌린다.** 되돌리기는 `finally`에 있고, 끝나고 작업 트리가 깨끗한지
스스로 확인한다.

`tests/` 밖에 있는 이유: pytest가 수집하면 안 된다. 이건 테스트가 아니라
**테스트를 검사하는 도구**다.

## 되돌린 뒤 `__pycache__`도 지운다

되돌리기만으로는 부족하다. 파이썬은 `.pyc`가 최신인지 **소스의 mtime과 크기**로
판단하는데, 망가뜨린 내용이 원본과 **같은 길이**이고(예: `1200` → `2400`) 같은 초
안에 되돌리면 **둘 다 그대로다.** 그러면 파이썬은 망가진 `.pyc`를 계속 쓴다.

실제로 그렇게 당했다: 트리는 `git status`로 깨끗한데 테스트 둘이 계속 빨간불이었고,
`evidence_chars`가 디스크에는 2400인데 런타임에는 1200이었다. 원인이 안 보이는
종류의 실패라 여기서 막는다.

## 중간에 끊겨도 소스를 되돌린다

`finally`만으로는 부족하다. Ctrl-C나 종료 신호로 프로세스가 끊기면 그 자리에서
죽고, **망가뜨린 소스가 그대로 남는다.** 실제로 그렇게 한 번 남겼고, 그 뒤 전체
테스트가 빨간불이 나서 원인을 찾는 데 시간이 들었다. 그래서 건드린 파일을 전부
기억해 두고, 신호로 끊길 때도 복구한 뒤 나간다.
"""
import atexit
import signal
import subprocess
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
R, C, M, S = (ROOT/"src/infrastructure/git_reader.py", ROOT/"src/knowledge/checkout.py",
              ROOT/"src/__main__.py", ROOT/"tests/support.py")
T = ROOT / "src/knowledge/target_config.py"
D = ROOT / "src/infrastructure/deployed_code.py"
B = ROOT / "src/application/briefing.py"
IM = ROOT / "src/application/intake_map.py"
GR = ROOT / "src/infrastructure/git_reader.py"
MN = ROOT / "src/__main__.py"
TK = ROOT / "src/toolkit/assemble.py"          # 사이트 하나를 여는 조립(1-1) — 전에는 `__main__`에 있었다
ND = ROOT / "src/application/nodes.py"
RP = ROOT / "src/application/runner_probe.py"
SA = ROOT / "src/config/schema_app.py"
TD = ROOT / "src/application/trace_digest.py"
K = "tests/knowledge/test_checkout.py"
K2 = "tests/knowledge/test_target_config.py"
K3 = "tests/infrastructure/test_deployed_code.py"
K4 = "tests/application/test_briefing.py"
K5 = "tests/knowledge/test_cli_code.py"; G = "tests/infrastructure/test_git_reader.py"
L = "tests/knowledge/test_cli_code.py"; P = "tests/test_portability.py"
CASES = [
 ("show가 경계를 안 넘는다", R,
  '        sub = containing_submodule(await self._declared_subs(repo, commit), path)\n        if sub:',
  '        sub = ""\n        if sub:',
  [f"{G}::test_안_채워진_submodule의_파일은_없다고_하지_않는다", f"{G}::test_채워진_submodule_안을_실제로_읽는다"]),
 ("grep이 못 본 구석을 안 말한다", R,
  'unseen=await self._blind(repo, commit),', 'unseen=[],',
  [f"{G}::test_안_채워진_submodule이면_grep이_조용히_0건을_안_준다"]),
 ("grep이 submodule로 안 들어간다", R,
  '"grep", "-n", "-I", "--no-color", "--recurse-submodules"', '"grep", "-n", "-I", "--no-color"',
  [f"{G}::test_채워진_submodule_안까지_grep한다"]),
 ("ls가 못 본 구석을 안 말한다", R,
  '        reasons += _unseen_reasons(blind) + notes', '        reasons += notes',
  [f"{G}::test_목록도_submodule_안은_못_봤다고_말한다"]),
 ("봉투가 늘 불완전하다고 우긴다", R,
  '    if not blind:\n        return []', '    if not blind:\n        return ["아무튼 못 봤다"]',
  [f"{G}::test_submodule이_없으면_봉투가_멀쩡하다"]),
 ("show가 stale을 안 본다", R,
  '        if sub in blind:\n            return ProbeResult.failed(', '        if False:\n            return ProbeResult.failed(',
  [f"{G}::test_안_채워진_submodule의_파일은_없다고_하지_않는다"]),
 ("grep이 stale에 git 원문을 흘린다", R,
  '        behind = await self._stale(repo, commit, subs)\n        if behind:', '        behind = []\n        if behind:',
  [f"{G}::test_버전이_없으면_grep이_git의_원문을_안_흘린다"]),
 ("등록을 안 본다(.git만 본다)", C,
  '                   if name not in registered\n                   or not (Path(repo.path) / path / ".git").exists()})',
  '                   if not (Path(repo.path) / path / ".git").exists()})',
  [f"{K}::test_채워도_등록이_안_되면_여전히_못_본다"]),
 ("등록 정보가 없으면 괜찮다고 한다", C,
  '    registered = {match.group(1) for line in out.splitlines()',
  '    if not out:\n        return []\n    registered = {match.group(1) for line in out.splitlines()',
  [f"{K}::test_물어볼_수_없으면_읽을_수_있다고_말하지_않는다"]),
 ("이름 대신 경로로 등록을 찾는다", C,
  '        if match and name:\n            entries[name] = match.group(1).strip()',
  '        if match and name:\n            entries[match.group(1).strip()] = match.group(1).strip()',
  [f"{K}::test_이름이_경로와_다른_submodule도_등록을_알아본다"]),
 ("path로 시작하는 키를 다 먹는다", C,
  '_PATH_LINE = re.compile(r"path\\s*=\\s*(.+)$")', '_PATH_LINE = re.compile(r"path\\S*\\s*=?\\s*(.*)$")',
  [f"{K}::test_path로_시작하는_다른_키를_안_먹는다"]),
 ("경로 검사가 경계를 안 넘는다", C,
  '    sub = containing_submodule(subs, path)\n    if not sub:', '    sub = ""\n    if not sub:',
  [f"{K}::test_submodule_안의_config_층을_없다고_하지_않는다", f"{L}::test_submodule_안의_config_층을_없다고_하지_않는다"]),
 ("경계를 넘으며 아무거나 통과시킨다", C,
  '    code, _, _ = _git(Path(repo.path) / sub, "cat-file", "-e", f"{sha}:{rest}")\n    return code == 0', '    return True',
  [f"{K}::test_진짜로_없는_경로는_여전히_없다고_한다"]),
 ("stale을 안 본다", C,
  '        if code != 0:\n            behind.append(sub)\n    return behind', '        if code != 0:\n            pass\n    return behind',
  [f"{K}::test_채워졌어도_그_커밋의_버전이_없으면_찾아낸다"]),
 ("토큰 헤더를 호스트에 안 묶는다", C,
  '    return ["-c", f"http.{host.group(1)}/.extraHeader=Authorization: Basic "',
  '    return ["-c", f"http.extraHeader=Authorization: Basic "',
  [f"{K}::test_토큰_헤더는_호스트에_묶인다"]),
 ("ssh url에도 헤더를 붙인다", C,
  '    host = _HTTP_HOST.match(repo.url)\n    if not host:\n        return []',
  '    host = _HTTP_HOST.match(repo.url) or _HTTP_HOST.match("https://x")',
  [f"{K}::test_ssh_url에는_토큰_헤더를_안_붙인다"]),
 ("sync가 submodule을 안 채운다", C,
  '    code, out, err = _git(Path(repo.path), *header, "submodule", "update",\n                          "--init", "--recursive", timeout=_TIMEOUT_S)',
  '    code, out, err = 0, "", ""', [f"{K}::test_sync가_안_채워진_submodule을_채운다"]),
 ("plan이 fetch 한 줄만 준다", C,
  '    return [f"git -C {repo.path} fetch --all --prune --recurse-submodules",\n            f"git -C {repo.path} submodule update --init --recursive"]',
  '    return [f"git -C {repo.path} fetch --all --prune --recurse-submodules"]',
  [f"{K}::test_plan이_submodule_채우는_줄까지_준다"]),
 ("_git이 로캘로 디코딩한다", C,
  '                              text=True, encoding="utf-8", errors="replace",\n                              timeout=timeout)',
  '                              text=True, timeout=timeout)', [f"{P}::test_자식_프로세스_출력도_인코딩을_명시한다"]),
 ("sync clone이 로캘로 디코딩한다", C,
  '                capture_output=True, text=True, encoding="utf-8", errors="replace",\n                timeout=_TIMEOUT_S)',
  '                capture_output=True, text=True, timeout=_TIMEOUT_S)', [f"{P}::test_자식_프로세스_출력도_인코딩을_명시한다"]),
 ("status가 submodule을 안 본다", M,
  '                blocked = _report_submodules(repo, pin.commit)', '                blocked = 0',
  [f"{L}::test_안_채워진_submodule을_status가_말한다"]),
 ("status가 submodule 탓을 config에 돌린다", M,
  '                if blocked:\n                    print(f"       (먼저 위의 submodule부터 — 그 안의 층은 지금 안 읽힌다)")\n                else:',
  '                if False:\n                    pass\n                else:',
  [f"{L}::test_submodule이_안_읽히면_config_경로를_탓하지_않는다"]),
 ("윈도우 경로를 그대로 .gitmodules에", S,
  '    return str(path).replace("\\\\", "/")', '    return str(path)',
  [f"{K}::test_윈도우_경로가_gitmodules에서_깨지지_않는다"]),
 ("픽스처가 안 채워져도 말 안 한다", S,
  '    git("-c", "protocol.file.allow=always", "submodule", "update", "--init", "--",\n        path, cwd=checkout)',
  '    pass', [f"{K}::test_채워졌으면_신고하지_않는다"]),
 ("픽스처가 file 허락을 탄다", S,
  '    git("update-index", "--add", "--cacheinfo", f"160000,{at},{path}", cwd=parent)',
  '    git("submodule", "add", "-q", str(sub), path, cwd=parent)',
  [f"{K}::test_submodule_픽스처가_file_프로토콜_허락을_안_탄다"]),
 # ── 대상 config 층 병합 (11a 2차) ──────────────────────────────────
 ("나중 층이 안 덮는다(앞이 이긴다)", T,
  '    for _, layer in layers:\n        _overlay(merged, layer)',
  '    for _, layer in reversed(layers):\n        _overlay(merged, layer)',
  [f"{K2}::test_나중_층이_덮는다"]),
 ("dict를 재귀 안 하고 통째로 교체", T,
  '        if isinstance(value, dict) and isinstance(into.get(key), dict):\n            _overlay(into[key], value)\n        else:',
  '        if False:\n            pass\n        else:', [f"{K2}::test_dict는_재귀로_합친다"]),
 ("결과가 입력을 그대로 가리킨다(deepcopy 제거)", T,
  '            into[key] = deepcopy(value) if isinstance(value, (dict, list)) else value',
  '            into[key] = value', [f"{K2}::test_층이_하나뿐이어도_입력과_공유하지_않는다"]),
 ("null을 우리 규칙(삭제)으로 처리", T,
  '            into[key] = deepcopy(value) if isinstance(value, (dict, list)) else value',
  '            if value is None:\n                into.pop(key, None)\n                continue\n            into[key] = deepcopy(value) if isinstance(value, (dict, list)) else value',
  [f"{K2}::test_null은_값이다_우리_로더와_다르다"]),
 ("리스트를 이어붙인다", T,
  '            into[key] = deepcopy(value) if isinstance(value, (dict, list)) else value',
  '            if isinstance(value, list) and isinstance(into.get(key), list):\n                into[key] = into[key] + value\n                continue\n            into[key] = deepcopy(value) if isinstance(value, (dict, list)) else value',
  [f"{K2}::test_리스트는_교체다"]),
 ("파싱 실패에 파일 이름을 안 적는다", T,
  '        return None, f"{path}: JSON이 아니다 — {type(exc).__name__}: {exc}"',
  '        return None, f"JSON이 아니다 — {type(exc).__name__}: {exc}"',
  [f"{K2}::test_json이_아니면_이유를_돌려준다"]),
 ("최상위 객체 검사를 뺀다", T,
  '    if not isinstance(value, dict):\n        return None, f"{path}: 최상위가 객체가 아니다 — {type(value).__name__}"',
  '    if False:\n        pass', [f"{K2}::test_최상위가_객체가_아니면_거부한다"]),
 # ── 서비스 이름으로 읽기 (11a 2차) ────────────────────────────────
 ("config가 층 하나만 읽는다", D,
  '        read = " → ".join(path for path, _, _ in layers)\n        merged = merge_target([(path, value) for path, _, value in layers])',
  '        read = " → ".join(path for path, _, _ in layers)\n        merged = layers[-1][2]',
  [f"{K3}::test_층을_합친_값을_돌려준다"]),
 ("법인 자리를 안 치환한다", D,
  '        wanted = self._topology.resolved_config_paths(self._gbm, self._fct)',
  '        wanted = self._topology.resolved_config_paths(self._gbm, "gumi")',
  [f"{K3}::test_법인이_다르면_다른_값이_나온다"]),
 ("어느 층을 읽었는지 안 남긴다", D,
  '        read = " → ".join(path for path, _, _ in layers)', '        read = ""',
  [f"{K3}::test_어느_층을_읽었는지_증거에_남는다"]),
 ("깨진 층을 조용히 넘긴다", D,
  '            if value is None:\n                broken.append(why)\n                continue',
  '            if value is None:\n                continue',
  [f"{K3}::test_깨진_층이_있으면_완전하다고_안_한다"]),
 ("없는 서비스에 아는 것을 안 알려준다", D,
  '                f"없는 서비스 — {service}. 아는 것: "\n                f"{\', \'.join(sorted(self._topology.services)) or \'없음\'}",',
  '                f"없는 서비스 — {service}",',
  [f"{K3}::test_없는_서비스는_아는_것을_알려준다"]),
 ("grep이 어느 커밋인지 안 적는다", D,
  '            head = f"# {repo} @ {commit[:12]}"',
  '            head = f"# {repo}"', [f"{K3}::test_grep이_읽은_커밋을_적는다"]),
 ("코드가 없어도 목록에 적는다", B,
  '    if adapter == "code":\n        return bool(services)',
  '    if adapter == "code":\n        return True', [f"{K4}::test_코드가_없으면_목록에_안_나온다"]),
 ("서비스 이름을 목록에 안 적는다", B,
  '        lines.insert(after + 1, f"  (service 자리에 쓸 이름: {\' / \'.join(named)}"\n                                + (" — 설명 전문은 code.services" if clipped else "") + ")")',
  '        pass',
  [f"{K4}::test_코드가_있으면_서비스_이름까지_적는다"]),
 ("모르는 어댑터를 통과시킨다", B,
  '    field = _INFRA_FIELD.get(adapter)\n    return field is not None and getattr(site_config.infra, field, None) is not None',
  '    return True', [f"{K4}::test_모르는_어댑터는_목록에_안_샌다"]),
 # ── 잘린 층을 대상 탓으로 돌리지 않는다 ─────────────────────────────
 ("config를 400줄에서 자른다", D,
  '깨졌다**는 뜻으로 읽힌다. 사내에서 실제로 그랬다.\n            got = await self._reader.show(known.repo, commit, path, whole=True)',
  '깨졌다**는 뜻으로 읽힌다. 사내에서 실제로 그랬다.\n            got = await self._reader.show(known.repo, commit, path)',
  [f"{K3}::test_400줄이_넘는_층도_통째로_읽는다"]),
 ("whole인데도 줄 수로 자른다", GR,
  '    if not whole:\n        lines = text.splitlines()',
  '    if True:\n        lines = text.splitlines()',
  [f"{K3}::test_400줄이_넘는_층도_통째로_읽는다"]),
 ("잘린 층을 그냥 파싱한다", D,
  '            if not got.envelope.complete:\n                # **파싱하기 전에** 본다. 우리가 자른 것을 대상 탓으로 돌리지 않는다.',
  '            if False:\n                # **파싱하기 전에** 본다. 우리가 자른 것을 대상 탓으로 돌리지 않는다.',
  [f"{K3}::test_우리가_자른_것을_대상_탓으로_돌리지_않는다"]),
 ("층이 없는 이유를 안 말한다", D,
  '            why = (" · ".join(broken) if broken\n                   else f"찾은 자리: {\', \'.join(wanted)}. `code status`를 보라")',
  '            why = f"찾은 자리: {\', \'.join(wanted)}. `code status`를 보라"',
  [f"{K3}::test_우리가_자른_것을_대상_탓으로_돌리지_않는다"]),
 # ── 예시가 리드를 코드로 보내는가 (11a 2차 마무리) ─────────────────
 ("발견 예시에 코드를 안 넣는다", B,
  '    return (("code.config", {"service": services[0]}),) + _DISCOVERY',
  '    return _DISCOVERY', [f"{K4}::test_코드가_있으면_발견의_첫_수가_config다"]),
 ("service 자리에 지시문을 넣는다", B,
  '    return (("code.config", {"service": services[0]}),) + _DISCOVERY',
  '    return (("code.config", {"service": "조사할 서비스 이름"}),) + _DISCOVERY',
  [f"{K4}::test_코드가_있으면_발견의_첫_수가_config다"]),
 ("다음 수에 grep을 안 넣는다", B,
  '    return (("code.grep", {"patterns": ["위 증거에서 본 이름"]}),) + _NAMED_READ',
  '    return _NAMED_READ', [f"{K4}::test_코드가_있으면_다음_수가_grep이다"]),
 ("코드가 없어도 예시에 넣는다", B,
  '    if not services:\n        return _DISCOVERY',
  '    if False:\n        return _DISCOVERY', [f"{K4}::test_코드가_없으면_예시에_안_나온다"]),
 ("지식이 없으면 조사가 죽는다", TK,
  '    try:\n        code = build_code(site, gbm, fct, knowledge_root=knowledge_root, clock=clock)\n    except Exception:                                              # noqa: BLE001\n        return None, ()',
  '    code = build_code(site, gbm, fct, knowledge_root=knowledge_root, clock=clock)',
  [f"{K5}::test_코드가_없어도_조사가_죽지_않는다"]),
 ("지식이 있어도 비어 있다고 한다", TK,
  '    return code, code.service_names()', '    return None, ()',
  [f"{K5}::test_지식이_있으면_서비스_이름이_나온다"]),
 # ── 우리가 자른 것도 잘린 것이다 ───────────────────────────────────
 ("우리가 자른 것을 완전하다고 적는다", RP,
  '            complete=result.envelope.complete and not ours)',
  '            complete=result.envelope.complete)',
  ["tests/application/test_runner_probe.py::test_예산에서_자르면_완전하다고_안_한다"]),
 ("늘 불완전하다고 우긴다", RP,
  '            complete=result.envelope.complete and not ours)',
  '            complete=False)',
  ["tests/application/test_runner_probe.py::test_안_자르면_완전하다고_한다"]),
 ("무엇이 잘렸는지 안 말한다", ROOT / "src/application/diagnose.py",
  '        *[f"    ✂ {ref.source}" for ref in state.evidence if not ref.complete],',
  '        *[],',
  ["tests/application/test_diagnose.py::test_무엇이_잘렸는지_말한다"]),
 ("_line이 자르고도 안 알린다", RP,
  '    return flat[:limit] + " …(잘림)", True', '    return flat[:limit] + " …(잘림)", False',
  [f"{K4}::test_예산에서_자른_것을_호출부에_알린다"]),
 ("dict에 키 목록을 안 준다", RP,
  '    return [f"키 {len(mapping)}개: {head}"] + rows, cut_head or cut_rows',
  '    return rows, cut_head or cut_rows', [f"{K4}::test_dict는_키_목록이_먼저_나온다"]),
 ("큰 키에서 멈춘다", RP,
  '            skipped += 1\n            continue', '            break',
  [f"{K4}::test_큰_키_하나가_뒤의_키를_가리지_않는다"]),
 # ── 거부를 리드에게 돌려준다 ───────────────────────────────────────
 ("잘린 증거가 또 읽으라고 한다", B,
  '               "같은 질의는 같은 답이다 — 좁혀서 물어라")',
  '               "")',
  [f"{K4}::test_잘린_증거가_또_읽으라고_말하지_않는다"]),
 ("예산에서 빠진 것을 또 읽으라고 한다", B,
  '            lines.append("    (내용은 예산에서 빠졌다 — 같은 질의를 또 내지 마라. "\n                         "필요하면 더 좁혀서 물어라)")',
  '            lines.append("    (내용은 예산에서 빠졌다 — 필요하면 다시 읽어라)")',
  [f"{K4}::test_예산에서_빠진_내용도_또_읽으라고_안_한다"]),
 ("버려진 것을 리드에게 안 돌려준다", B,
  '    return "\\n".join(f"- {_oneline(reason)}" for reason in state.llm_errors)',
  '    return "(없음)"', [f"{K4}::test_버려진_태스크가_리드에게_돌아간다"]),
 ("프롬프트가 거부 자리를 안 쓴다", ROOT / "config/prompts/investigate-integrate.md",
  '<버려진 태스크>\n{rejected}\n</버려진 태스크>\n\n', '',
  [f"{K4}::test_프롬프트가_모든_자리를_실제로_쓴다"]),
 # ── 증거 예산 ─────────────────────────────────────────────────────
 ("개별 상한이 총 예산을 놀린다", SA,
  '    evidence_chars: int = Field(default=2400, ge=200)',
  '    evidence_chars: int = Field(default=1200, ge=200)',
  ["tests/config/test_schema_app.py::test_개별_상한이_총_예산을_놀리지_않는다"]),
 ("예시가 읽을 수 없는 건수를 낸다", B,
  '                               "limit": 3}),',
  '                               "limit": 9}),',
  [f"{K4}::test_예시의_건수가_읽을_수_있는_크기다"]),
 # ── 예시가 중복을 만들지 않는다 ───────────────────────────────────
 ("예시가 이미 한 읽기를 또 보여준다", B,
  '        unused = tuple(shape for shape in _named_reads(services) if shape[0] not in used)',
  '        unused = tuple(_named_reads(services))',
  [f"{K4}::test_예시가_이미_한_읽기를_다시_보여주지_않는다"]),
 ("전부 썼을 때 예시가 빈다", B,
  '        shapes = (_available(site_config, fresh, 1, services)\n                  or _available(site_config, _named_reads(services), 1, services))',
  '        shapes = _available(site_config, fresh, 1, services)',
  [f"{K4}::test_전부_써_봤으면_그래도_보여준다"]),
 ("예시가 좁히는 모양을 안 보여준다", B,
  '                               "filter": {"위 증거에서 본 필드 이름": "찾으려는 값"},',
  '                               "filter": {},', [f"{K4}::test_좁히는_모양을_예시가_보여준다"]),
 # ── 인용 형식을 가르친다 ──────────────────────────────────────────
 ("예시가 증거 id의 모양을 안 보여준다", B,
  '                                "supporting_ids": ["위 <모은 증거>에 실제로 있는 id "\n                                                   "— `t-3.e1` 같은 모양"],',
  '                                "supporting_ids": ["위 <모은 증거>에 실제로 있는 id"],',
  [f"{K4}::test_예시가_증거_id의_모양을_보여준다"]),
 ("거부가 맞는 모양을 안 알려준다", ND,
  '                          + ". 증거 id는 `t-3.e1` 모양이다 — 태스크 id가 아니다")',
  '                          )',
  ["tests/application/test_nodes.py::test_없는_증거를_인용하면_맞는_모양을_알려준다"]),
 ("마지막 수단에 지시문을 박는다", B,
  '            entry = _free_rest_entry(site_config)\n            shapes = [entry] if entry else []',
  '            shapes = [("rest.query", {"entry": "등재 목록의 항목 이름", "params": {}})]',
  [f"{K4}::test_마지막_수단도_실재하는_것을_보여준다"]),
 # ── 트레이스 요약 ─────────────────────────────────────────────────
 ("예시를 안 찍는다", TD,
  '    out.append("  예시가 보여준 것 : "',
  '    out.append("  (예시 생략) : "',
  ["tests/application/test_trace_digest.py::test_예시와_리드가_낸_것을_나란히_놓는다"]),
 ("증거에 없는 이름을 안 짚는다", TD,
  '        if ghosts:\n            marks.append(f"증거에 없는 이름 {\', \'.join(ghosts)}")',
  '        if False:\n            marks.append("")',
  ["tests/application/test_trace_digest.py::test_증거에_없는_이름을_표시한다"]),
 ("보이는 반복과 안 보이는 반복을 안 가른다", TD,
  '        elif spoken in visible:\n            marks.append("**이미 한 질의 — 증거에 보이는데도 또 냈다**")',
  '        elif False:\n            marks.append("")',
  ["tests/application/test_trace_digest.py::test_증거에_보이는_질의를_또_내면_구별한다"]),
 ("증거 내용을 찍는다", TD,
  '    return sum(1 for line in block.splitlines() if line.startswith("- "))',
  '    return block',
  ["tests/application/test_trace_digest.py::test_증거_내용은_안_찍는다"]),
 ("비밀처럼 생긴 인자를 안 가린다", TD,
  '        f"{k}:{\'***\' if _SECRETISH.search(str(k)) else _clip(v)}"',
  '        f"{k}:{_clip(v)}"',
  ["tests/application/test_trace_digest.py::test_비밀처럼_생긴_인자는_가린다",
   "tests/application/test_trace_digest.py::test_키_이름은_안_가린다"]),
 ("못 읽는 응답에 죽는다", TD,
  '    if not parsed.ok:\n        out.append("  리드가 낸 것 : (응답을 JSON으로 못 읽었다 — "',
  '    if not parsed.ok:\n        raise ValueError("못 읽었다")\n        out.append("  리드가 낸 것 : (응답을 JSON으로 못 읽었다 — "',
  ["tests/application/test_trace_digest.py::test_못_읽는_응답에도_안_죽는다"]),
 # ── 첫 전체 트레이스가 드러낸 것 ─────────────────────────────────
 ("좁힐 수 있는 읽기도 한 번 쓰면 예시에서 뺀다", B,
  '        again = tuple(shape for shape in _named_reads(services) if shape[0] in used and _refinable(shape[1]))',
  '        again = ()',
  [f"{K4}::test_좁힐_수_있는_읽기는_이미_썼어도_보여준다"]),
 ("빈 filter도 좁힐 수 있다고 본다", B,
  '    return bool(params.get("filter"))',
  '    return "filter" in params',
  [f"{K4}::test_좁힐_축이_있는_것만_다시_보여준다"]),
 ("프롬프트 총량만 찍는다", TD,
  '           f" = {_sizes(prompt, evidence)}"',
  '           f""',
  ["tests/application/test_trace_digest.py::test_프롬프트가_어디로_가는지_블록별로_센다"]),
 ("결정을 안 찍는다", TD,
  '        + (f" · decision={body[\'decision\']}" if body.get("decision") else ""))',
  '        )',
  ["tests/application/test_trace_digest.py::test_가설과_결정을_찍는다"]),
 ("재시도를 새 라운드처럼 찍는다", TD,
  '    elif attempt > 1:\n        labels.append(f"재시도 {attempt}회째")',
  '    elif False:\n        pass',
  ["tests/application/test_trace_digest.py::test_같은_라운드가_두_번이면_재시도라고_적는다"]),
 ("못 읽은 응답의 앞머리를 안 보여준다", TD,
  '    return f"시작: {head!r}" if head else "빈 응답"',
  '    return "?"',
  ["tests/application/test_trace_digest.py::test_못_읽은_응답의_앞머리를_보여준다"]), # ── 두 번째 전체 트레이스: 거부 뒤 되묻기 ─────────────────────────
 ("거부가 있어도 되묻지 않는다", ND,
  '        if (refused and deps.redo_on_rejection and not patch.get("stopped_by")',
  '        if (False and deps.redo_on_rejection and not patch.get("stopped_by")',
  ["tests/application/test_nodes.py::test_거부가_있으면_그_자리에서_한_번_되묻는다"]),
 ("찍은 이름으로도 되묻는다", ND,
  '            return fresh, hypotheses, ghosts + rejected, guessed',
  '            return fresh, hypotheses, ghosts + rejected + guessed, []',
  ["tests/application/test_nodes.py::test_찍은_이름은_거부가_아니라_되묻지_않는다"]),
 ("마지막 라운드에도 되묻는다", ND,
  '                and state.round < deps.max_rounds):',
  '                and True):',
  ["tests/application/test_nodes.py::test_마지막_라운드에는_되묻지_않는다"]),
 ("되묻기가 실패하면 라운드가 죽는다", ND,
  '            if second.get("stopped_by"):\n                refused += list(second.get("llm_errors", []))\n            else:',
  '            if False:\n                pass\n            else:',
  ["tests/application/test_nodes.py::test_되묻기가_실패하면_첫_답으로_간다"]),
 ("되물었다는 표시를 안 남긴다", ND,
  '            refused = [c + REDO_NOTE for c in refused]',
  '            refused = list(refused)',
  ["tests/application/test_nodes.py::test_거부가_있으면_그_자리에서_한_번_되묻는다"]),
 ("되묻기 스위치를 무시한다", ND,
  '        if (refused and deps.redo_on_rejection and not patch.get("stopped_by")',
  '        if (refused and True and not patch.get("stopped_by")',
  ["tests/application/test_nodes.py::test_되묻기를_끄면_한_번만_묻는다"]),
 ("대본 경로가 되묻는다", ROOT / "src/application/dryrun.py",
  '                      redo_on_rejection=False)',
  '                      redo_on_rejection=True)',
  ["tests/application/test_dryrun.py::test_대본_경로는_되묻지_않는다"]),
 ("요약이 우리 판정을 안 찍는다", TD,
  '           + (f" · 결과: {verdict}" if verdict else "")]',
  '           ]',
  ["tests/application/test_trace_digest.py::test_우리_판정을_시도마다_찍는다"]),
 ("frame 가설에 물음표를 찍는다", TD,
  '    if node == "frame":',
  '    if False:',
  ["tests/application/test_trace_digest.py::test_frame_가설은_status를_안_찍는다"]),
 ("되물음을 JSON 재시도로 찍는다", TD,
  '    if REDO_MARK in rejected:',
  '    if False:',
  ["tests/application/test_trace_digest.py::test_거부_뒤_되물은_것을_재시도와_가른다"]), ("리드가 되물을 때 첫 프롬프트를 재사용한다", ROOT / "src/application/lead.py",
  '                      briefing.integrate_fields(state, site_config=site_config,',
  '                      briefing.integrate_fields(state.model_copy(update={"llm_errors": []}), site_config=site_config,',
  ["tests/application/test_lead.py::test_거부되면_같은_프롬프트에_사유를_얹어_되묻는다"]), # ── 로컬 대역 측정을 위한 것들 ────────────────────────────────────
 ("역할을 이름 옆에 안 붙인다", B,
  '        named = [f"{name} — {briefs[name]}" if name in briefs else name for name in services]',
  '        named = list(services)',
  [f"{K4}::test_역할이_있으면_이름_옆에_붙는다"]),
 ("증거 없는 태스크의 질의를 안 보여준다", B,
  '        if task.status != "pending" and not task.result_evidence_ids and task.action:',
  '        if False:',
  [f"{K4}::test_증거를_못_만든_태스크는_질의를_보여준다"]),
 ("트레이스 폴더를 안 비운다", ROOT / "src/__main__.py",
  '    for stale in list(folder.glob("*.md")):\n        stale.unlink()',
  '    for stale in []:\n        pass',
  ["tests/test_cli.py::test_트레이스_폴더는_실행마다_비운다"]),
 ("지난 답 파일을 새 답으로 읽는다", ROOT / "src/infrastructure/llm_fakes.py",
  '            reply.unlink(missing_ok=True)          # 지난 실행의 답을 새 답으로 오인하지 않게',
  '            pass',
  ["tests/infrastructure/test_llm_file_turn.py::test_지난_실행의_답_파일을_새_답으로_읽지_않는다"]),
 ("답이 안 온 이유를 안 남긴다", ROOT / "src/infrastructure/llm_fakes.py",
  '                                    error=f"{reply.name}이 {self._timeout:.0f}초 안에 안 왔다")',
  '                                    error="x")',
  ["tests/infrastructure/test_llm_file_turn.py::test_답이_안_오면_오류로_흡수한다"]),
 ("file 어댑터가 조립 안 된다", ROOT / "src/infrastructure/llm_factory.py",
  '    if cfg.adapter == "file":',
  '    if False:',
  ["tests/infrastructure/test_llm_file_turn.py::test_config로_조립된다"]),
 ("역할을 안 준다", ROOT / "src/infrastructure/deployed_code.py",
  '        return {name: svc.role for name, svc in sorted(self._topology.services.items())\n                if svc.role}',
  '        return {}',
  ["tests/infrastructure/test_deployed_code.py::test_역할은_이름_옆에_붙일_수_있게_따로_준다"]),
 ("리드가 역할을 안 넘긴다", ROOT / "src/application/lead.py",
  'briefing.frame_fields(state, site_config=site_config,\n                                            services=services, roles=roles,',
  'briefing.frame_fields(state, site_config=site_config,\n                                            services=services, roles=None,',
  ["tests/application/test_lead.py::test_역할이_리드_프롬프트까지_간다"]),
 ("file 어댑터에 turn_dir을 안 요구한다", ROOT / "src/config/schema_llm.py",
  '        if self.adapter == "file" and not self.turn_dir:',
  '        if False:',
  ["tests/infrastructure/test_llm_file_turn.py::test_file_어댑터는_turn_dir이_필요하다"]), ("대기 중인 태스크의 갱신을 거부한다", ND,
  '        if task.id in pending and task.id not in used - set(taken):',
  '        if False:',
  ["tests/application/test_nodes.py::test_대기_중인_태스크는_같은_id로_다시_내면_갱신이다"]),
 ("끝난 태스크의 부활까지 연다", ND,
  '        if task.id in pending and task.id not in used - set(taken):',
  '        if task.id in taken:',
  ["tests/application/test_nodes.py::test_끝난_태스크의_id는_여전히_받지_않는다"]),
 ("버려진 답의 질의를 이미 한 질의로 든다", TD,
  '            for query in last_added:\n                asked.pop(query, None)',
  '            pass',
  ["tests/application/test_trace_digest.py::test_되물음_앞의_버려진_답은_이미_한_질의가_아니다"]), ("대기 중인 질의를 새 id로 내면 거부한다", ND,
  '        held = (waiting or {}).get(query)',
  '        held = None',
  ["tests/application/test_nodes.py::test_대기_중인_질의를_새_id로_내면_그_태스크의_갱신이다"]),
 ("되물은 답이 첫 답의 받은 것을 버린다", ND,
  '                fresh = merge_by_id(fresh, more)',
  '                fresh = more',
  ["tests/application/test_nodes.py::test_되물은_답이_첫_답의_것을_빼도_남는다"]),
 ("전송 오류에도 수리 프롬프트를 보낸다", ROOT / "src/application/lead.py",
  '            if kind in ("connection", "empty") or (kind == "length" and not text):',
  '            if False:',
  ["tests/application/test_lead.py::test_전송_오류는_같은_프롬프트로_다시_묻는다"]),
 ("brief가 아무것도 안 뺀다", TD,
  '    if not brief and node != "conclude":',
  '    if node != "conclude":',
  ["tests/application/test_trace_digest.py::test_brief는_옮길_줄만_남긴다"]),
 # ── 사내 네 번째 트레이스: role·낱개 검증 ─────────────────────────────
 ("role을 리드가 정하게 둔다", ROOT / "src/application/lead.py",
  '    return {**task, "role": role_for(str(task.get("action", "")))}',
  '    return dict(task)',
  ["tests/application/test_lead.py::test_role은_코드가_정한다"]),
 ("틀린 항목을 안 거른다", ROOT / "src/application/lead.py",
  '        if not got.ok:\n            notes.append(f"{label}: {kind} 모양이 틀렸다 — {got.error} — 받지 않는다")\n            continue',
  '        if False:\n            continue',
  ["tests/application/test_lead.py::test_모양이_틀린_태스크만_버리고_나머지는_받는다",
   "tests/application/test_lead.py::test_모양이_틀린_가설만_버린다"]),
 ("예시에 role을 다시 넣는다", B,
  '    return {"id": f"t-{index}", "goal": _GOAL,\n',
  '    return {"id": f"t-{index}", "goal": _GOAL, "role": "data_prober",\n',
  [f"{K4}::test_예시에_role이_없다"]),
 ("못 읽은 시도의 질의를 이미 한 질의로 든다", TD,
  '        elif not verdict.startswith("**못 읽었다**"):',
  '        else:',
  ["tests/application/test_trace_digest.py::test_못_읽은_시도의_질의는_이미_한_질의가_아니다"]),
 # ── 11a를 닫으며 ─────────────────────────────────────────────────
 ("예시 회전에 컨슈머 lag가 없다", B,
  '               ("kafka.group_offsets", {"group": "위 증거에서 본 컨슈머 그룹 이름"}),\n',
  '',
  [f"{K4}::test_예시_회전에_컨슈머_lag_읽기가_있다"]),
 ("라운드 상한 기본값이 돌아간다", ROOT / "src/config/schema_app.py",
  '    max_rounds: int = Field(default=6, ge=1)',
  '    max_rounds: int = Field(default=4, ge=1)',
  ["tests/config/test_schema_app.py::test_라운드_상한_기본값은_6이다"]),
 # ── 11c 흐름 그래프 ────────────────────────────────────────────────
 ("키 토큰을 부모 키 없이 맞춘다", ROOT / "src/knowledge/flow.py",
  '                if confidence == "INFERRED" and any(\n                        tok not in hit.text for tok in name.required_tokens\n                ) and not _quoted_whole(name.key_token, hit.text):\n                    continue',
  '                if False:\n                    continue',
  ["tests/knowledge/test_flow.py::test_키_토큰은_조상_둘을_요구한다",
   "tests/knowledge/test_flow.py::test_키_토큰은_조상_키가_같은_줄에_있어야_한다"]),
 ("동사를 조각이 아니라 통째로 맞춘다", ROOT / "src/knowledge/flow.py",
  '        for chunk in word.split("_"):',
  '        for chunk in [word]:',
  ["tests/knowledge/test_flow.py::test_동사로_방향을_정한다",
   "tests/knowledge/test_flow.py::test_코드가_공유_레포의_서비스를_가른다"]),
 ("동사 없는 줄을 버린다", ROOT / "src/knowledge/flow.py",
  '                relation = (RELATION[name.kind][verb] if verb in ("reads", "writes")\n                            else "mentions")',
  '                if verb not in ("reads", "writes"):\n                    continue\n                relation = RELATION[name.kind][verb]',
  ["tests/knowledge/test_flow.py::test_동사가_없는_줄은_mentions로_남긴다"]),
 ("경로가 흐름 방향을 무시한다", ROOT / "src/knowledge/flow.py",
  '    if undirected or edge["relation"] == _BRIDGE:\n        if node == edge["source"]:',
  '    if True:\n        if node == edge["source"]:',
  ["tests/knowledge/test_flow.py::test_processor에서_sink까지_경로는_토픽을_지난다",
   "tests/knowledge/test_flow.py::test_흐름이_없으면_경로도_없다"]),
 ("모르는 자원 종류를 받는다", ROOT / "src/knowledge/schema.py",
  '    kind: Literal["topic", "group", "collection", "rediskey"]',
  '    kind: str',
  ["tests/knowledge/test_flow.py::test_모르는_자원_종류나_관계는_거부한다"]),
 ("디렉터리 이름 귀속을 안 한다", ROOT / "src/knowledge/flow.py",
  '    head = file.split("/", 1)[0]\n    if head in candidates:\n        return head, "INFERRED"',
  '    pass',
  ["tests/knowledge/test_flow.py::test_파일을_서비스에_붙인다"]),
 ("관계 있는 출처를 선언으로만 적는다", ROOT / "src/knowledge/flow.py",
  '                                  "relation": name.relation or "declares",',
  '                                  "relation": "declares",',
  ["tests/knowledge/test_flow.py::test_관계_있는_출처는_config_선언이_곧_엣지다"]),
 ("키 토큰이 부모 하나만 요구한다", ROOT / "src/knowledge/flow.py",
  '        return tuple(parts[-3:-1])',
  '        return tuple(parts[-2:-1])',
  ["tests/knowledge/test_flow.py::test_키_토큰은_조상_둘을_요구한다",
   "tests/knowledge/test_flow.py::test_코드가_공유_레포의_서비스를_가른다"]),
 ("공유 레포의 config를 첫 서비스 것으로 친다", ROOT / "src/knowledge/flow.py",
  '    return mine[0] if len(mine) == 1 else None',
  '    return mine[0] if mine else None',
  ["tests/knowledge/test_flow.py::test_config는_레포당_하나라_공유_레포면_주인이_없다"]),
 ("git grep의 커밋 접두를 안 벗긴다", ROOT / "src/knowledge/graph_build.py",
  '        if raw.startswith(prefix):\n            raw = raw[len(prefix):]',
  '        pass',
  ["tests/knowledge/test_graph_build.py::test_git_grep_출력을_읽는다"]),
 ("커밋이 달라도 낡았다고 안 한다", ROOT / "src/knowledge/graph_build.py",
  '        elif have != sha:',
  '        elif False:',
  ["tests/knowledge/test_graph_build.py::test_번들을_쓰고_읽고_커밋을_대조한다",
   "tests/knowledge/test_cli_code.py::test_code_status가_낡은_그래프를_말한다"]),
 ("객체 안의 이름을 못 뽑는다", ROOT / "src/knowledge/flow.py",
  '                if isinstance(value, dict):\n                    value = value.get(field)',
  '                pass',
  ["tests/knowledge/test_flow.py::test_이름이_객체_안에_있어도_뽑는다"]),
 ("객체의 필드를 못 바꾼다", ROOT / "src/knowledge/flow.py",
  '        field = src.field or FLOW_FIELDS.get(src.kind, "")',
  '        field = FLOW_FIELDS.get(src.kind, "")',
  ["tests/knowledge/test_flow.py::test_객체의_필드는_종류별_기본이고_바꿀_수_있다"]),
 ("없는 config 경로에서 죽는다", ROOT / "src/knowledge/flow.py",
  '            node = node.get(key) if isinstance(node, dict) else None',
  '            node = node[key]',
  ["tests/knowledge/test_flow.py::test_kafka가_없는_서비스도_정상이다"]),
 ("옆 줄의 동사를 안 본다", ROOT / "src/knowledge/flow.py",
  '                verb = verb or direction(hit.context)',
  '                verb = verb',
  ["tests/knowledge/test_flow.py::test_옆_줄의_동사는_쓰되_INFERRED다"]),
 ("옆 줄의 동사도 EXTRACTED로 친다", ROOT / "src/knowledge/flow.py",
  '                sure_verb = "EXTRACTED" if verb else "INFERRED"',
  '                sure_verb = "EXTRACTED"',
  ["tests/knowledge/test_flow.py::test_옆_줄의_동사는_쓰되_INFERRED다"]),
 ("문맥 줄을 히트에 안 붙인다", ROOT / "src/knowledge/graph_build.py",
  '        around = [lines[(f, k)] for k in (n - 1, n + 1) if (f, k) in lines]',
  '        around = []',
  ["tests/knowledge/test_graph_build.py::test_문맥은_줄_번호로_앞뒤_한_줄만_붙는다"]),
 ("문맥 줄의 파일을 안 가른다", ROOT / "src/knowledge/graph_build.py",
  '        around = [lines[(f, k)] for k in (n - 1, n + 1) if (f, k) in lines]',
  '        around = [v for (_, k), v in lines.items() if k in (n - 1, n + 1)]',
  ["tests/knowledge/test_graph_build.py::test_문맥_없이_이웃한_줄_번호는_파일이_다르면_안_섞인다"]),
 ("흐름 추출이 문맥을 안 청한다(git grep 길)", ROOT / "src/infrastructure/deployed_code.py",
  '                got = await self._reader.grep(repo, commit, chunk, context=1, fixed=True,',
  '                got = await self._reader.grep(repo, commit, chunk, context=0, fixed=True,',
  ["tests/infrastructure/test_deployed_code.py::test_흐름_히트는_스냅샷에서_찾고_git_grep은_안_띄운다"]),
 ("흐름 추출이 문맥을 안 청한다(스냅샷 길)", ROOT / "src/infrastructure/deployed_code.py",
  '                for hit in grep_snapshot(repo, commit, snap, patterns, fixed=True, context=1):',
  '                for hit in grep_snapshot(repo, commit, snap, patterns, fixed=True, context=0):',
  ["tests/infrastructure/test_deployed_code.py::test_흐름_히트에는_앞뒤_한_줄이_실려_온다"]),
 ("흐름 추출이 패턴마다 git을 띄운다", ROOT / "src/infrastructure/deployed_code.py",
  'FLOW_CHUNK = 20', 'FLOW_CHUNK = 1',
  ["tests/infrastructure/test_deployed_code.py::test_흐름_히트는_스냅샷에서_찾고_git_grep은_안_띄운다"]),
 ("히트를 패턴별로 안 나눈다", ROOT / "src/infrastructure/deployed_code.py",
  '                        if p in hit.text:', '                        if True:',
  ["tests/infrastructure/test_deployed_code.py::test_흐름_히트는_스냅샷에서_찾고_git_grep은_안_띄운다"]),
 ("잘린 코드 찾기를 조용히 버린다", ROOT / "src/infrastructure/deployed_code.py",
  '                if not got.envelope.complete:', '                if False:',
  ["tests/infrastructure/test_deployed_code.py::test_잘린_코드_찾기는_버리지_않고_사유로_남는다"]),
 ("-F가 안 붙는다", ROOT / "src/infrastructure/git_reader.py",
  '        if fixed:\n            args.append("-F")', '        if False:\n            pass',
  ["tests/infrastructure/test_git_reader.py::test_고정_문자열이면_점이_점이다"]),
 ("흐름용 상한이 안 먹는다", ROOT / "src/infrastructure/git_reader.py",
  '                     max_lines=max_lines, max_chars=max_chars)', '                     )',
  ["tests/infrastructure/test_git_reader.py::test_흐름용_상한은_호출부가_따로_준다"]),
 ("python 옆의 graphify를 안 본다", ROOT / "src/knowledge/graph_build.py",
  '    if beside.exists():\n        return str(beside)', '    if False:\n        pass',
  ["tests/knowledge/test_graph_build.py::test_python_옆의_graphify를_PATH보다_먼저_본다"]),
 ("worktree 경로를 절대 경로로 안 바꾼다", ROOT / "src/knowledge/graph_build.py",
  '    repo_dir, scratch = Path(os.path.abspath(repo_dir)), Path(os.path.abspath(scratch))',
  '    pass',
  ["tests/knowledge/test_graph_build.py::test_worktree_자리는_상대_경로여도_레포_밖에_생긴다"]),
 ("config 엣지를 서비스별로 안 만든다", ROOT / "src/knowledge/flow.py",
  '        if name.services:\n            _declare_per_service(name, target, topology, hits_for, commits, put_node, links)',
  '        if False:\n            pass',
  ["tests/knowledge/test_flow.py::test_config_엣지는_서비스마다_그_서비스의_합친_config에서_만든다"]),
 ("서비스→레포 다리가 없다", ROOT / "src/knowledge/flow.py",
  '                      "relation": "runs", "confidence": "EXTRACTED", "attributed": "service",',
  '                      "relation": "member", "confidence": "EXTRACTED", "attributed": "service",',
  ["tests/knowledge/test_flow.py::test_같은_코드를_띄우는_서비스는_레포를_거쳐_경로가_난다"]),
 ("다리를 자원 경로보다 먼저 탄다", ROOT / "src/knowledge/flow.py",
  '    for bridge in (False, True):', '    for bridge in (True, False):',
  ["tests/knowledge/test_flow.py::test_processor에서_sink까지_경로는_토픽을_지난다"]),
 ("문서·테스트·주석을 코드 엣지로 센다", ROOT / "src/knowledge/flow.py",
  '                if not _is_config(hit.file) and _is_noise(hit.file, hit.text):\n                    continue',
  '                if False:\n                    continue',
  ["tests/knowledge/test_flow.py::test_문서_테스트_주석_줄은_코드_엣지가_아니다"]),
 ("따옴표 통째 키를 안 받는다", ROOT / "src/knowledge/flow.py",
  '                ) and not _quoted_whole(name.key_token, hit.text):',
  '                ) and True:',
  ["tests/knowledge/test_flow.py::test_따옴표로_통째_적힌_config_키는_조상_없이도_잡는다"]),
 ("공유 레포를 권고에서 안 말한다", ROOT / "src/knowledge/flow.py",
  '    for repo, n in sorted(shared_code.items()):', '    for repo, n in []:',
  ["tests/knowledge/test_flow.py::test_같은_코드를_띄우는_서비스는_레포를_거쳐_경로가_난다"]),
 ("코드에서 못 찾은 이름을 안 센다", ROOT / "src/knowledge/flow.py",
  '            "unreferenced": len(resources - coded),', '            "unreferenced": 0,',
  ["tests/knowledge/test_flow.py::test_요약과_권고"]),
 ("근거 줄이 합친 층보다 레포 grep을 먼저 집는다", ROOT / "src/knowledge/flow.py",
  '        if svc_name in own:', '        if False:',
  ["tests/knowledge/test_flow.py::test_config_엣지의_근거는_그_서비스가_실제로_합친_층이다"]),
 ("자원 노드에 종류를 안 붙인다", ROOT / "src/knowledge/flow.py",
  '    return f"{node[\'label\']} [{node[\'type\']}]"', '    return node["label"]',
  ["tests/knowledge/test_cli_code.py::test_code_flow가_흐름_경로를_보여준다"]),
 ("CLI가 콘솔을 UTF-8로 안 바꾼다", ROOT / "src/__main__.py",
  '    _utf8_console()\n    args = parse_args(argv)', '    args = parse_args(argv)',
  ["tests/test_cli.py::test_콘솔이_cp949여도_한글과_대시가_안_죽는다"]),
 ("데이터 속 닫는 태그를 안 피한다", ROOT / "src/presentation/flow_html.py",
  '    blob = json.dumps(data, ensure_ascii=False).replace("</", "<\\\\/")',
  '    blob = json.dumps(data, ensure_ascii=False)',
  ["tests/presentation/test_flow_html.py::test_데이터_속_닫는_태그와_제목이_문서를_못_끊는다"]),
 ("아홉 번째 레포에 색을 돌려 쓴다", ROOT / "src/presentation/flow_html.py",
  '    colors = {r: (REPO_COLORS[i] if i < len(REPO_COLORS) else OTHER_COLOR)',
  '    colors = {r: (REPO_COLORS[i % len(REPO_COLORS)])',
  ["tests/presentation/test_flow_html.py::test_아홉_번째_레포부터는_회색이다"]),
 ("flow.html을 안 쓴다", ROOT / "src/__main__.py",
  '    (out_dir / "flow.html").write_text(', '    (out_dir / "flow.txt").write_text(',
  ["tests/knowledge/test_cli_code.py::test_code_graph가_배포_커밋에_그래프를_박는다"]),
 ("GRAPH_REPORT를 worktree와 함께 버린다", ROOT / "src/knowledge/graph_build.py",
  '        report = _read_optional(path.parent / "GRAPH_REPORT.md")', '        report = None',
  ["tests/knowledge/test_graph_build.py::test_레포별_GRAPH_REPORT를_worktree와_함께_안_버린다"]),
 ("wiki 대신 다른 것을 내보낸다", ROOT / "src/knowledge/graph_build.py",
  '        done = subprocess.run([binary, "export", "wiki", "--graph", str(graph_json)],',
  '        done = subprocess.run([binary, "export", "graphml", "--graph", str(graph_json)],',
  ["tests/knowledge/test_graph_build.py::test_wiki는_graph_json_옆에_생기고_없으면_건너뛴다"]),
 ("흐름 텍스트에 코드 층이 섞인다", ROOT / "src/knowledge/flow.py",
  '             if (e.get("origin") in ("config", "trace") or e["relation"] == "serves")',
  '             if (e.get("origin") != "runs" or e["relation"] == "serves")',
  ["tests/knowledge/test_flow.py::test_흐름_텍스트는_config_층만_씨앗의_이웃_그리고_닿은_서비스의_토픽"]),
 ("흐름 텍스트가 예산을 안 지킨다", ROOT / "src/knowledge/flow.py",
  '        if used + len(line) + 1 > budget and (out or pinned):', '        if False:',
  ["tests/knowledge/test_flow.py::test_흐름_텍스트는_예산에서_끊고_끊었다고_적는다"]),
 ("그래프가 없어도 code.flow를 목록에 둔다", ROOT / "src/application/briefing.py",
  '    if flow_graph is None:\n        out |= {"code.flow", "code.trace"}',
  '    if False:\n        out |= {"code.flow", "code.trace"}',
  ["tests/application/test_briefing.py::test_그래프가_없으면_없다고_적고_code_flow를_목록에서_뺀다"]),
 ("증거의 이름을 씨앗으로 안 쓴다", ROOT / "src/application/briefing.py",
  '    seeds_from += [f"{ref.summary}\\n{ref.body}" for ref in state.evidence]', '    seeds_from += []',
  ["tests/application/test_briefing.py::test_흐름_블록은_증상과_증거의_이름을_씨앗으로_config_층만_싣는다"]),
 ("낡은 그래프를 조사에 싣는다", TK,
  '    if stale:\n        return None, "그래프 낡음 — 브리핑에 안 싣는다: " + " · ".join(stale)',
  '    if False:\n        pass',
  ["tests/knowledge/test_cli_code.py::test_조사에는_배포_커밋과_같은_그래프만_실린다"]),
 ("graphify 단계를 안 알린다", ROOT / "src/knowledge/graph_build.py",
  '        if progress:\n            progress(f"graphify {args[0]} 중 (최대 {GRAPHIFY_TIMEOUT_S // 60}분)")',
  '        if False:\n            pass',
  ["tests/knowledge/test_graph_build.py::test_graphify_단계를_알린다"]),
 ("-C 옵션이 안 붙는다", ROOT / "src/infrastructure/git_reader.py",
  '        if context > 0:\n            args.append(f"-C{context}")',
  '        if False:\n            pass',
  ["tests/infrastructure/test_git_reader.py::test_문맥을_청하면_앞뒤_줄이_대시로_온다"]),
 ("대기 태스크의 갱신을 반복으로 찍는다", TD,
  '        if task_id in waiting:\n            marks.append("대기 중이던 태스크의 갱신")\n        elif spoken in visible:',
  '        if spoken in visible:',
  ["tests/application/test_trace_digest.py::test_대기_중이던_태스크를_같은_id로_다시_내면_갱신이라고_적는다"]),
 ("스텁이 파티션을 지어낸다", ROOT / "src/infrastructure/stubs.py",
  '            rows, total = [], lag',
  '            rows, total = [{"topic": "stub", "partition": 0, "committed": 0, "end": lag, "lag": lag}], lag',
  ["tests/infrastructure/test_stubs.py::test_group_offsets는_총량만_알면_파티션을_지어내지_않는다"]),
 ("브리핑이 준 이름을 찍은 것으로 센다", ND,
  '    return _seen(state) + "\\n" + deps.known_names', '    return _seen(state)',
  ["tests/application/test_nodes.py::test_브리핑이_준_이름은_찍은_것이_아니다"]),
 ("요약이 흐름 블록을 안 본다", TD,
  '    seen_names = evidence + "\\n" + _block(prompt, "데이터 흐름")', '    seen_names = evidence',
  ["tests/application/test_trace_digest.py::test_데이터_흐름_블록의_이름은_증거에_없는_이름이_아니다"]),
 ("known_names가 빈다", ROOT / "src/knowledge/flow.py",
  '    return "\\n".join(sorted({n["label"] for n in graph.get("nodes", []) if n.get("label")}))',
  '    return ""',
  ["tests/knowledge/test_flow.py::test_known_names는_그래프의_이름_전부이고_없으면_빈다"]),
 ("접수 경로가 점검을 못 찾는다", IM,
  '    return checks[case.check]', '    return None',
  ["tests/application/test_briefing.py::test_접수_경로가_config에서_출발점을_되짚는다"]),
 ("frame 예시가 출발 읽기를 뺀다", B,
  '            shapes.append(first_read)', '            pass',
  ["tests/application/test_briefing.py::test_frame_예시는_출발_읽기로_시작한다"]),
 ("관계당 이름 상한이 없다", ROOT / "src/knowledge/flow.py",
  '_MAX_NAMES = 8', '_MAX_NAMES = 80',
  ["tests/knowledge/test_flow.py::test_관계당_여덟_개까지만_적고_나머지는_센다"]),
 ("2단계 서비스를 안 접는다", ROOT / "src/knowledge/flow.py",
  '            if len(ids) > 1:\n                out.append(f"{repo}', '            if False:\n                out.append(f"{repo}',
  ["tests/knowledge/test_flow.py::test_2단계_서비스도_같은_config면_접는다"]),
 ("코드 층 방향을 안 보탠다", ROOT / "src/knowledge/flow.py",
  '        tail = code_direction(node_id, directions) if (with_code or ambiguous) else ""', '        tail = ""',
  ["tests/knowledge/test_flow.py::test_config가_못_가른_방향은_코드_층_한_줄로_보탠다"]),
 ("씨앗을 부분 문자열로 맞춘다", ROOT / "src/knowledge/flow.py",
  '             and _as_token(n["label"], blob)]', '             and n["label"] in blob]',
  ["tests/knowledge/test_flow.py::test_씨앗은_토큰_단위로_맞추고_자원은_셋까지다"]),
 ("템플릿 이름을 채운 값을 찍은 것으로 센다", ROOT / "src/domain/actions.py",
  '    return any(value.startswith(head) for head in _TEMPLATE_HEAD.findall(seen))', '    return False',
  ["tests/application/test_nodes.py::test_템플릿_이름을_채운_값은_찍은_것이_아니다",
   "tests/application/test_trace_digest.py::test_템플릿_이름을_채운_값은_증거에_없는_이름이_아니다"]),
 ("스텁이 모르는 그룹에 lag 0을 준다", ROOT / "src/infrastructure/stubs.py",
  '        if lag is None:\n            # 모르는 그룹에', '        if False:\n            # 모르는 그룹에',
  ["tests/infrastructure/test_stubs.py::test_group_offsets는_모르는_그룹에_lag_0을_지어내지_않는다"]),
 ("include_router의 prefix를 안 붙인다", ROOT / "src/knowledge/flow.py",
  '                prefix = _join_path(outer[0], prefix)', '                prefix = prefix',
  ["tests/knowledge/test_flow.py::test_라우트_줄에서_끝점을_조립한다"]),
 ("못 이은 prefix를 EXTRACTED로 속인다", ROOT / "src/knowledge/flow.py",
  '                confidence = "INFERRED"', '                confidence = "EXTRACTED"',
  ["tests/knowledge/test_flow.py::test_라우트_줄에서_끝점을_조립한다"]),
 ("라우트에서 테스트 파일을 안 뺀다", ROOT / "src/knowledge/flow.py",
  '        if _is_noise(hit.file, hit.text):\n            continue\n        m = _ROUTER_DEF.search(hit.text)',
  '        if False:\n            continue\n        m = _ROUTER_DEF.search(hit.text)',
  ["tests/knowledge/test_flow.py::test_라우트_줄에서_끝점을_조립한다",
   "tests/infrastructure/test_deployed_code.py::test_라우트_히트는_배포_커밋의_git_grep이고_테스트_파일은_뺀다"]),
 ("등재 path의 꼬리로 안 잇는다", ROOT / "src/knowledge/flow.py",
  '            if len(tails) == 1:\n                target = tails[0]', '            if False:\n                target = tails[0]',
  ["tests/knowledge/test_flow.py::test_등재_path와_코드_끝점을_잇는다"]),
 ("서빙 미상을 안 센다", ROOT / "src/knowledge/flow.py",
  '            "endpoints_unserved": sum(1 for n in endpoints if n["id"] not in served),',
  '            "endpoints_unserved": 0,',
  ["tests/knowledge/test_flow.py::test_등재_path와_코드_끝점을_잇는다"]),
 ("블록이 serves를 뺀다", ROOT / "src/knowledge/flow.py",
  '             if (e.get("origin") in ("config", "trace") or e["relation"] == "serves")',
  '             if (e.get("origin") in ("config", "trace"))',
  ["tests/knowledge/test_flow.py::test_끝점_씨앗은_serves_줄이_맨_앞이고_서비스_다음_순위다"]),
 ("블록이 접수 경로를 씨앗으로 안 쓴다", B,
  '    seeds_from = [state.case.symptom, *texts]', '    seeds_from = [state.case.symptom]',
  ["tests/application/test_briefing.py::test_흐름_블록은_접수_경로의_path를_씨앗으로_쓴다"]),
 ("예시의 code.grep이 서빙 서비스를 안 채운다", B,
  '                                             **({"service": served[0]} if len(served) == 1 else {})}))',
  '                                             }))',
  ["tests/application/test_briefing.py::test_frame_예시의_code_grep은_서빙_서비스를_안다"]),
 ("추정 읽기를 EXTRACTED로 싣는다", ROOT / "src/knowledge/flow.py",
  '                      "confidence": "EXTRACTED" if r.grade == "확실" else "INFERRED", "grade": r.grade,',
  '                      "confidence": "EXTRACTED", "grade": r.grade,',
  ["tests/knowledge/test_flow.py::test_add_trace는_읽기_엣지를_등급과_함께_싣고_노드에_사슬을_남긴다"]),
 ("블록이 확실·추정 읽기를 안 가른다", ROOT / "src/knowledge/flow.py",
  '                    rel = "reads" + _READ_MARK[read_mark(e)]', '                    rel = "reads"',
  ["tests/knowledge/test_flow.py::test_끝점_줄에_reads가_붙고_2단계로_그_자원과_쓰는_서비스가_온다"]),
 ("끝점이 읽는 자원 줄을 안 낸다", ROOT / "src/knowledge/flow.py",
  '            lines.append(line_for(rid, with_code=True))', '            pass',
  ["tests/knowledge/test_flow.py::test_끝점_줄에_reads가_붙고_2단계로_그_자원과_쓰는_서비스가_온다"]),
 ("지도가 추적 엣지를 데이터에서 뺀다", ROOT / "src/presentation/flow_html.py",
  '                  for e in overlay["links"] if e["relation"] != "runs"],', '                  for e in overlay["links"] if e["relation"] != "runs" and e.get("origin") != "trace"],',
  ["tests/presentation/test_flow_html.py::test_추적_엣지는_데이터에_싣되_기본은_숨기고_초점에서만_켠다"]),
 ("상류 2홉(자원을 쓰는 서비스)을 안 잇는다", ROOT / "src/presentation/flow_html.py",
  '_UP_WRITERS = ("writes", "produces")          # 자원 → 그 자원을 만드는 서비스', '_UP_WRITERS = ()          # 자원 → 그 자원을 만드는 서비스',
  ["tests/presentation/test_flow_html.py::test_끝점의_상류_3홉을_계산해_싣는다"]),
 ("초점에서도 추적 엣지를 안 켠다", ROOT / "src/presentation/flow_html.py",
  '.edge.trace{display:none}\nsvg.focused .edge.trace.on{display:inline}', '.edge.trace{display:none}',
  ["tests/presentation/test_flow_html.py::test_추적_엣지는_데이터에_싣되_기본은_숨기고_초점에서만_켠다"]), ('따옴표 밖의 리터럴도 읽기로 친다', ROOT / "src/knowledge/trace.py",
  '    m = re.search(r"""["\'][^"\'\\n]*""" + re.escape(needle), segment)', '    m = re.search(re.escape(needle), segment)',
  ['tests/knowledge/test_reads.py::test_템플릿_리터럴은_따옴표_안에_있어야_읽기다']),
 ('읽기의 출처를 안 적는다', ROOT / "src/knowledge/trace.py",
  '            add_read(n.kind, n.value, "추정", path, _line_of(segment, ident, base), "alias")',
  '            add_read(n.kind, n.value, "추정", path, _line_of(segment, ident, base), "literal")',
  ['tests/knowledge/test_reads.py::test_별칭_경유와_추정_길은_출처와_등급으로_남는다']),
 ('한 단어 config 키를 조상 키 없이도 읽기로 친다', ROOT / "src/knowledge/trace.py",
  '        if all(t in line for t in n.required_tokens) or _quoted_whole(tok, line):', '        if True:',
  ['tests/knowledge/test_reads.py::test_한_단어_config_키는_조상_키가_같은_줄에_있어야_읽기다']),
 ('사슬을 안 쳐내고 통째로 보여 준다', ROOT / "src/knowledge/flow.py",
  '    if not keep:\n        keep = set(range(min(_TRACE_HEAD, len(chain))))', '    if True:\n        keep = set(range(len(chain)))',
  ['tests/knowledge/test_flow.py::test_trace_lines는_읽기로_이어진_걸음만_남기고_표시_셋으로_적는다']),
 ('config 키 경유 읽기를 추정과 안 가른다', ROOT / "src/knowledge/flow.py",
  '    return "config키" if edge.get("via") == "key" else "추정"', '    return "추정"',
  ['tests/knowledge/test_flow.py::test_끝점_줄에_reads가_붙고_2단계로_그_자원과_쓰는_서비스가_온다', 'tests/knowledge/test_flow.py::test_trace_lines는_읽기로_이어진_걸음만_남기고_표시_셋으로_적는다']),
 ('추적 안 된 끝점을 code.trace가 실패로 안 답한다', ROOT / "src/infrastructure/deployed_code.py",
  '        if lines is None:\n            return ProbeResult.failed(\n                f"{endpoint}: 추적이 안 된 끝점이다', '        if False:\n            return ProbeResult.failed(\n                f"{endpoint}: 추적이 안 된 끝점이다',
  ['tests/infrastructure/test_deployed_code.py::test_code_trace는_붙인_그래프의_끝점_사슬을_주고_없으면_실패로_답한다']),
 ('code.* 레인이 data_prober다', ROOT / "src/domain/actions.py",
  '    if action.startswith("code."):\n        return "code_tracer"', '    if False:\n        return "code_tracer"',
  ['tests/domain/test_actions.py::test_레인은_action에서_정해진다']),
 ('그래프 없는 조사에 code.trace가 목록에 뜬다', ROOT / "src/application/briefing.py",
  '        out |= {"code.flow", "code.trace"}', '        out |= {"code.flow"}',
  ['tests/application/test_briefing.py::test_그래프가_없으면_없다고_적고_code_flow를_목록에서_뺀다']),
 ("code trace가 없는 끝점을 없다고 안 한다", ROOT / "src/__main__.py",
  '    if not any(n["id"] == node_id for n in graph["nodes"]):\n        print(f"  {path}: 그래프의 끝점에 없다', '    if False:\n        print(f"  {path}: 그래프의 끝점에 없다',
  ["tests/knowledge/test_cli_code.py::test_code_graph가_끝점을_싣고_flow와_status가_말한다"]),
 ('접두사 leaf를 키 자원으로 만든다', ROOT / "src/knowledge/flow.py",
  '                if src.prefix and key == src.prefix:\n                    continue', '                if False:\n                    continue',
  ['tests/knowledge/test_flow.py::test_접두사_leaf가_있으면_키는_접두사를_붙인_이름이고_코드에는_원래_값으로_찾는다']),
 ('키에 접두사를 안 붙인다', ROOT / "src/knowledge/flow.py",
  '                    if pre:\n                        found.append(Name(src.kind, f"{pre}{src.join}{value}"', '                    if False:\n                        found.append(Name(src.kind, f"{pre}{src.join}{value}"',
  ['tests/knowledge/test_flow.py::test_접두사_leaf가_있으면_키는_접두사를_붙인_이름이고_코드에는_원래_값으로_찾는다']),
 ('grep 판정이 한 단어 리터럴을 동사 없이 받는다', ROOT / "src/knowledge/flow.py",
  '                        and not _DISTINCTIVE.search(pattern) and direction(hit.text) is None):', '                        and False):',
  ['tests/knowledge/test_flow.py::test_한_단어_리터럴은_같은_줄에_읽기쓰기_동사가_있어야_잡는다']),
 ('추적기가 한 단어 리터럴을 동사 없이 읽기로 친다', ROOT / "src/knowledge/trace.py",
  '            at = None       # 한 단어 리터럴은 같은 줄에 읽기/쓰기 동사가 있어야 읽기다 — 배지 상태값 "alarm"', '            pass',
  ['tests/knowledge/test_reads.py::test_한_단어_리터럴은_같은_줄에_읽기쓰기_동사가_있어야_읽기다']),
 ("코드 쪽 키 템플릿을 안 본다", ROOT / "src/knowledge/trace.py",
  '        for head in _KEY_TEMPLATE.findall(line):', '        for head in ():',
  ['tests/knowledge/test_reads.py::test_코드가_키_토큰을_템플릿으로_조립하면_그_머리로_시작하는_키_전부가_읽기다']),
 ('소독이 expect의 증거를 입력 증거로 안 넣는다', ROOT / "src/application/nodes.py",
  '    if isinstance(expect, dict) and isinstance(expect.get("evidence"), str) and expect["evidence"] not in ids:', '    if False:',
  ['tests/application/test_nodes.py::test_소독은_expect의_증거를_입력_증거로_강제한다', 'tests/application/test_nodes.py::test_expect가_가리키는_증거가_생기기_전에는_안_돈다']),
 ('실행기가 원본을 안 보관한다', ROOT / "src/application/runner_probe.py",
  '        self._raw[ref.id] = result.data', '        pass',
  ['tests/application/test_runner_probe.py::test_실행기는_자기가_만든_원본을_보관하고_recompute가_그것으로_대조한다']),
 ('recompute가 표의 인자 검사를 건너뛴다', ROOT / "src/application/runner_probe.py",
  '            if problem is not None:\n                return TaskOutcome(task_id=task.id, status="error", error=f"{source} — {problem}")', '            if False:\n                return TaskOutcome(task_id=task.id, status="error", error=f"{source} — {problem}")',
  ['tests/application/test_runner_probe.py::test_recompute도_등재_검사를_먼저_받고_mongo가_없으면_거부된다']),
 ('숫자가 아닌 기대값을 대조한다', ROOT / "src/application/recompute.py",
  '        if isinstance(value, bool) or not isinstance(value, (int, float)):', '        if False:',
  ['tests/application/test_recompute.py::test_기대값을_못_찾으면_불일치가_아니라_error다']),
 ('잘린 표본으로 합계를 낸다', ROOT / "src/application/recompute.py",
  '        if not got.envelope.complete:', '        if False:',
  ['tests/application/test_recompute.py::test_표본이_잘리면_합계를_안_낸다']),
 ('mongo 없는 사이트에도 recompute가 목록에 뜬다', ROOT / "src/application/briefing.py",
  '"rest": "rest", "recompute": "mongodb"}', '"rest": "rest", "recompute": "redis"}',
  ['tests/application/test_briefing.py::test_원천_재집계는_mongo가_있는_사이트에서만_목록에_있다']),
 # ── 11b 3b-2: 브리핑 예시의 사다리 칸 · 대본의 코드 자리 ──
 ('추적 안 된 끝점에도 code.trace를 예시로 보여 준다', ROOT / "src/application/briefing.py",
  'or flowgraph.trace_lines(flow_graph, flowgraph.endpoint_id(path)) is None):', 'or False):',
  ['tests/application/test_briefing.py::test_추적_안_된_끝점_그래프_없음_코드_없음이면_code_trace_예시가_없다']),
 ('이미 낸 recompute·mongo 없는 사이트에도 recompute 예시가 뜬다', ROOT / "src/application/briefing.py",
  'if "recompute.count" in used or not _has(site_config, "recompute", services):', 'if False:',
  ['tests/application/test_briefing.py::test_recompute_예시는_이미_냈거나_mongo가_없으면_안_나온다']),
 ('code.trace 예시의 입력 증거가 비어 있다', ROOT / "src/application/briefing.py",
  'return ("code.trace", {"endpoint": path}), [rest_id]', 'return ("code.trace", {"endpoint": path}), []',
  ['tests/application/test_briefing.py::test_rest_증거가_있고_끝점이_추적됐으면_integrate_예시_첫_수가_그_path의_code_trace다']),
 ('recompute 예시의 컬렉션이 추적 읽기에서 안 온다', ROOT / "src/application/briefing.py",
  '    collections = flowgraph.traced_reads(flow_graph, ep, kind="collection")',
  '    collections = flowgraph.traced_reads(flow_graph, ep, kind="topic")',
  ['tests/application/test_briefing.py::test_trace_증거가_있으면_다음_수가_그_끝점이_읽는_컬렉션의_recompute_count다']),
 ('integrate_fields가 태스크를 예시에 안 넘긴다', ROOT / "src/application/briefing.py",
  'tasks=tuple(state.plan_tasks), flow_graph=flow_graph,', 'tasks=(), flow_graph=flow_graph,',
  ['tests/application/test_briefing.py::test_rest_증거가_있고_끝점이_추적됐으면_integrate_예시_첫_수가_그_path의_code_trace다']),
 ('추적 읽기 목록이 확실을 앞세우지 않는다', ROOT / "src/knowledge/flow.py",
  'found.append((_MARK_ORDER[read_mark(e)], ', 'found.append((0, ',
  ['tests/knowledge/test_flow.py::test_traced_reads는_끝점의_추적_읽기를_종류별로_확실_먼저_준다']),
 ('스텁 코드가 seed의 사슬을 안 준다', ROOT / "src/infrastructure/stubs.py",
  '        self._trace = dict(seeds.get("trace") or {})', '        self._trace = {}',
  ['tests/infrastructure/test_stubs.py::test_스텁_코드는_seed의_사슬만_주고_나머지는_없다고_한다',
   'tests/application/test_dryrun.py::test_사다리_대본이_게이트를_한_칸씩_거쳐_스텁으로_끝까지_돈다']),
 ('seeds의 code 절이 스텁 코드를 안 만든다', ROOT / "src/infrastructure/factory.py",
  'if code is None and "code" in seeds:', 'if False:',
  ['tests/infrastructure/test_factory.py::test_seeds에_code_절이_있을_때만_스텁_코드를_조립하고_만들어진_것이_있으면_그것이_이긴다']),
 ('다른 path로 낸 code.trace가 실패하면 칸이 사라진다', ROOT / "src/application/briefing.py",
  '        if (_issued(tasks, "code.trace", endpoint=path) or flow_graph is None',
  '        if ("code.trace" in used or flow_graph is None',
  ['tests/application/test_briefing.py::test_다른_이름으로_낸_code_trace가_실패해도_그_path의_칸은_남는다']),
 # ── 11d 6a: 심볼 인덱스 ──
 ('stoplist를 안 지킨다', ROOT / "src/knowledge/index.py",
  '        if meth in STOPLIST:\n            self._count("stoplist")\n            return None',
  '        if False:\n            self._count("stoplist")\n            return None',
  ['tests/knowledge/test_index.py::test_전부_실패하면_같은_이름_메서드에_candidate이되_stoplist와_상한을_지킨다']),
 ('후보 상한을 안 지킨다', ROOT / "src/knowledge/index.py",
  '        if len(cands) > MAX_CANDIDATES:\n            # 재정의 뿌리로 접는다',
  '        if False:\n            # 재정의 뿌리로 접는다',
  ['tests/knowledge/test_index.py::test_전부_실패하면_같은_이름_메서드에_candidate이되_stoplist와_상한을_지킨다']),
 ('self 호출 미해석을 레포 전체로 푼다', ROOT / "src/knowledge/index.py",
  'for s in self.descendants(fn.class_sid)', 'for s in self.classes',
  ['tests/knowledge/test_index.py::test_self_호출은_조상에서_찾고_못_찾으면_하위_클래스로만_좁힌다']),
 ('candidate가 exact를 끌어내린다', ROOT / "src/knowledge/index.py",
  '        if cur.certainty == "candidate" and certainty == "exact":', '        if True:',
  ['tests/knowledge/test_index.py::test_같은_엣지는_candidate에서_exact로만_승격한다']),
 ('생성 지점 역전파를 안 한다', ROOT / "src/knowledge/index.py",
  '            types = self._types_at_construction(csid, init_fn, param)', '            types = []',
  ['tests/knowledge/test_index.py::test_생성_지점이_하나면_힌트_없는_주입도_확실이고_그_타입으로_푼다']),
 ('컨테이너 어노테이션을 벗긴다', ROOT / "src/knowledge/index.py",
  '            if head and head[-1] in _UNWRAP:', '            if head:',
  ['tests/knowledge/test_index.py::test_어노테이션은_Optional_Annotated_문자열을_벗기고_컨테이너는_안_벗긴다']),
 ('동명 클래스를 전부 구현체로 잇는다', ROOT / "src/knowledge/index.py",
  '            chosen = [c for c in ranked if score(c) == top]', '            chosen = ranked',
  ['tests/knowledge/test_index.py::test_동명_클래스는_메서드_단위로_implements이고_없는_메서드는_엣지가_없으며_경로가_가까운_쪽이다']),
 ('Depends 제공자를 안 본다', ROOT / "src/knowledge/index.py",
  '                    provided = self._depends_provider_class(mod, inner.elts[1:])', '                    provided = None',
  ['tests/knowledge/test_index.py::test_Depends_제공자의_반환_클래스가_수신_타입이다']),
 ('커버리지 누락을 안 잡는다', ROOT / "src/knowledge/index_check.py",
  '        if missing or extra:', '        if False:',
  ['tests/knowledge/test_index_check.py::test_불변식은_id_엣지_class_id_줄_범위_커버리지_위반을_각각_잡는다']),
 ('정밀도 표본이 데코레이터를 안 본다', ROOT / "src/knowledge/index_check.py",
  '        body = "\\n".join(lines[src.line - 1:src.end_line]) + "\\n" + "\\n".join(src.decorators)',
  '        body = "\\n".join(lines[src.line - 1:src.end_line])',
  ['tests/knowledge/test_index_check.py::test_정밀도_표본은_exact_calls의_대상_이름이_호출자_본문이나_데코레이터에_있는지_본다']),
 ('code graph가 인덱스를 안 쓴다', ROOT / "src/__main__.py",
  '    gb.write_index(out_dir, symbol_index)', '    pass  # gb.write_index(out_dir, symbol_index)',
  ['tests/knowledge/test_cli_code.py::test_code_graph가_심볼_인덱스를_쓰고_status와_check가_말한다']),
 ('파라미터가 모듈 이름을 안 가린다', ROOT / "src/knowledge/index.py",
  '            if name in fn.params or (name in fn.free and name not in fn.locals_):',
  '            if name in fn.free and name not in fn.locals_:',
  ['tests/knowledge/test_index.py::test_파라미터나_지역변수_호출은_이름이_같은_함수에_안_잇고_별칭_지역은_확정으로_푼다']),
 ('함수 안 import를 안 본다', ROOT / "src/knowledge/index.py",
  '            elif isinstance(node, (ast.Import, ast.ImportFrom)):\n                self._imports(node, overwrite=False)',
  '            elif isinstance(node, (ast.Import, ast.ImportFrom)):\n                pass',
  ['tests/knowledge/test_index.py::test_함수_안_import도_해석하고_from_import는_정의한_모듈로_imports_엣지를_건다']),
 ('서드파티 호출을 동명 후보로 떨어뜨린다', ROOT / "src/knowledge/index.py",
  '        if self.is_external(fn, chain):\n            self._count("external")\n            self._note_external(fn, chain)\n            return None\n        # (c′)',
  '        if False:\n            self._count("external")\n            self._note_external(fn, chain)\n            return None\n        # (c′)',
  ['tests/knowledge/test_index.py::test_서드파티_호출과_호출_가능한_필드는_따로_세고_후보를_안_만든다']),
 ('순환 대입의 타입 추론을 안 끊는다', ROOT / "src/knowledge/index.py",
  '                target = self._call_target(fn, chain, hops=hops + 1)', '                target = self._call_target(fn, chain)',
  ['tests/knowledge/test_index.py::test_자기_자신으로_도는_대입은_타입_추론을_끊고_인덱스는_끝난다']),
 ('테스트 파일을 인덱싱한다', ROOT / "src/knowledge/index.py",
  '    return path.endswith(".py") and not _skipped(path) and not _is_test_file(path)',
  '    return path.endswith(".py") and not _skipped(path)',
  ['tests/knowledge/test_index.py::test_테스트_파일은_입구에서_건너뛰어_심볼도_엣지도_안_만든다']),
 ('overrides가 조상 전부에 걸린다', ROOT / "src/knowledge/index.py",
  '                        break           # 가장 가까운 조상 하나', '                        pass            # 가장 가까운 조상 하나',
  ['tests/knowledge/test_index.py::test_상속과_재정의_엣지_던더는_제외']),
 ('정밀도 표본이 하위 클래스 생성자를 거짓 실패로 본다', ROOT / "src/knowledge/index_check.py",
  '            needles = {index.symbols[c].name for c in _with_descendants(dst.class_id, subs)}',
  '            needles = {index.symbols[dst.class_id].name}',
  ['tests/knowledge/test_index_check.py::test_정밀도_표본은_하위_클래스_생성이_베이스_생성자로_풀린_것을_맞은_것으로_본다']),
 ('공유 라이브러리 접두사를 서드파티와 안 가른다', ROOT / "src/knowledge/index.py",
  '        return any(fqn == p or fqn.startswith(p + ".") for p in self.shared.get(repo, ()))',
  '        return False',
  ['tests/knowledge/test_index.py::test_미해석_호출은_수신자_모양별로_세어_6b가_무엇을_먼저_지을지_숫자로_정한다']),
 ('못 푼 호출의 모양을 안 센다', ROOT / "src/knowledge/index.py",
  '        if not self._quiet:\n            self.shapes[shape][name] += 1',
  '        if False:\n            self.shapes[shape][name] += 1',
  ['tests/knowledge/test_index.py::test_미해석_호출은_수신자_모양별로_세어_6b가_무엇을_먼저_지을지_숫자로_정한다']),
 ('super 호출을 조상에서 안 찾는다', ROOT / "src/knowledge/index.py",
  '            if head_chain == ("super",) and fn.class_sid is not None and len(tail) == 1:',
  '            if False:',
  ['tests/knowledge/test_index.py::test_super_호출은_조상에서_확실로_풀고_조상이_갈리면_그_조상들만_후보다']),
 ('f().m()을 반환 클래스로 안 푼다', ROOT / "src/knowledge/index.py",
  '            if c is None and plain:', '            if False:',
  ['tests/knowledge/test_index.py::test_함수_호출_결과에_대한_호출은_그_함수의_반환_클래스에서_푼다']),
 ('동명 후보를 재정의 뿌리로 안 접는다', ROOT / "src/knowledge/index.py",
  '            if len(roots) <= MAX_CANDIDATES:\n                return "candidate", roots, "root"',
  '            if False:\n                return "candidate", roots, "root"',
  ['tests/knowledge/test_index.py::test_동명_후보가_상한을_넘으면_재정의_뿌리로_접어_베이스_메서드_하나에_candidate다']),
 ('ls가 채워진 서브모듈 안으로 안 내려간다', ROOT / 'src/infrastructure/git_reader.py',
  '        subs = await self._declared_subs(repo, commit)\n        if not subs:\n            return names, []',
  '        subs = await self._declared_subs(repo, commit)\n        if True:\n            return names, []',
  ['tests/infrastructure/test_git_reader.py::test_채워진_submodule_안의_파일도_목록에_든다_부모가_박은_버전으로', 'tests/knowledge/test_cli_code.py::test_code_graph가_채워진_공유_서브모듈까지_인덱싱해_소비_코드에서_확실로_잇는다']),
 ('ls가 부모가 박은 버전이 아니라 지금 HEAD로 내려간다', ROOT / 'src/infrastructure/git_reader.py',
  '            args = ["ls-tree", "-r", "--name-only", sha]',
  '            args = ["ls-tree", "-r", "--name-only", "HEAD"]',
  ['tests/infrastructure/test_git_reader.py::test_채워진_submodule_안의_파일도_목록에_든다_부모가_박은_버전으로']),
 ('버전 없는 서브모듈을 목록이 완전하다고 한다', ROOT / 'src/infrastructure/git_reader.py',
  '        if stale:\n            notes.append(self._stale_error(stale))',
  '        if False:\n            notes.append(self._stale_error(stale))',
  ['tests/infrastructure/test_git_reader.py::test_그_커밋의_submodule_버전이_없으면_목록은_안_펼치고_이유를_말한다']),
 ('gitlink를 파일마다 다시 푼다', ROOT / 'src/infrastructure/git_reader.py',
  '                if _FULL_SHA.fullmatch(commit):\n                    self._gitlinks[key] = sha',
  '                if False:\n                    self._gitlinks[key] = sha',
  ['tests/infrastructure/test_git_reader.py::test_submodule_안_파일을_여럿_읽어도_gitlink와_버전_확인은_한_번이다']),
 ('추정 후보 풀이 레포를 건넌다', ROOT / 'src/knowledge/index.py',
  '        return [s for s in pool if s != fn.sid and self.index.symbols[s].repo == repo]',
  '        return [s for s in pool if s != fn.sid]',
  ['tests/knowledge/test_index.py::test_추정_후보는_부르는_쪽_레포_안에서만_고른다']),
 ('재수출(import *)을 안 따라간다', ROOT / 'src/knowledge/index.py',
  '                return self._via_star(mod, rest, _seen)',
  '                return None',
  ['tests/knowledge/test_index.py::test_import_별표로_재수출한_이름을_따라가되_all과_밑줄과_순환을_지킨다']),
 ('import * 뒤 맨 이름을 안 찾는다', ROOT / 'src/knowledge/index.py',
  '        return self._via_star(mod, [name])',
  '        return None',
  ['tests/knowledge/test_index.py::test_import_별표로_재수출한_이름을_따라가되_all과_밑줄과_순환을_지킨다']),
 ('재수출이 __all__을 안 지킨다', ROOT / 'src/knowledge/index.py',
  '        return any(isinstance(e, ast.Constant) and e.value == name for e in declared.elts)',
  '        return True',
  ['tests/knowledge/test_index.py::test_import_별표로_재수출한_이름을_따라가되_all과_밑줄과_순환을_지킨다']),
 ('공유 라이브러리 미해석을 이유별로 안 가른다', ROOT / 'src/knowledge/index.py',
  '            return self._note("shared_absent", repo)',
  '            return self._note("shared_unnamed", repo)',
  ['tests/knowledge/test_index.py::test_공유_라이브러리_미해석은_레포에_안_들어옴과_이름_못_찾음으로_가른다']),
 ('클로저 변수를 맨 이름으로 센다', ROOT / 'src/knowledge/index.py',
  '            if name in fn.params or (name in fn.free and name not in fn.locals_):',
  '            if name in fn.params:',
  ['tests/knowledge/test_index.py::test_바깥_함수의_인자를_부르는_클로저는_변수_호출이다']),
 ('정밀도 표본이 import 별칭을 안 본다', ROOT / 'src/knowledge/index_check.py',
  '        needles |= {a for n in needles for a in aliases.get(n, ())}',
  '        needles |= set()',
  ['tests/knowledge/test_index_check.py::test_정밀도_표본은_import_별칭으로_부른_것을_맞은_것으로_본다']),
 ('다른 모듈의 모듈 수준 값을 안 따라간다', ROOT / 'src/knowledge/index.py',
  '                if rest[0] in mod.aliases:\n                    return self._value(mod, mod.aliases[rest[0]], rest[1:])',
  '                if False:\n                    return self._value(mod, mod.aliases[rest[0]], rest[1:])',
  ['tests/knowledge/test_index.py::test_다른_모듈의_싱글턴은_정의한_모듈에서_값의_클래스를_정하고_서드파티_값이면_서드파티로_센다']),
 ('싱글턴의 클래스를 부르는 쪽 모듈에서 찾는다', ROOT / 'src/knowledge/index.py',
  '                    or self._class_of_value(owner, got[1], hops + 1)',
  '                    or self._class_of_value(mod, got[1], hops + 1)',
  ['tests/knowledge/test_index.py::test_다른_모듈의_싱글턴은_정의한_모듈에서_값의_클래스를_정하고_서드파티_값이면_서드파티로_센다']),
 ('다시 내보낸 서드파티를 공유 라이브러리로 센다', ROOT / 'src/knowledge/index.py',
  '        origin = self._origin(repo, target)',
  '        origin = target',
  ['tests/knowledge/test_index.py::test_다른_모듈의_싱글턴은_정의한_모듈에서_값의_클래스를_정하고_서드파티_값이면_서드파티로_센다']),
 ('서드파티 값의 싱글턴 호출을 안 세고 버린다', ROOT / 'src/knowledge/index.py',
  '                    if origin is not None:\n                        self._count("external")',
  '                    if False:\n                        self._count("external")',
  ['tests/knowledge/test_index.py::test_다른_모듈의_싱글턴은_정의한_모듈에서_값의_클래스를_정하고_서드파티_값이면_서드파티로_센다']),
 ('정밀도 표본이 super 경유 엣지를 거짓 실패로 본다', ROOT / 'src/knowledge/index_check.py',
  '        if e.via == "super":\n            needles.add("super")',
  '        if False:\n            needles.add("super")',
  ['tests/knowledge/test_index_check.py::test_정밀도_표본은_super_경유_엣지를_본문의_super로_확인한다']),
 ('질의가 베이스·포트를 거친 디스패치를 안 본다', ROOT / 'src/knowledge/query.py',
  '            elif e.type in ("overrides", "implements"):',
  '            elif False:',
  ['tests/knowledge/test_query.py::test_부르는_쪽은_디스패치를_거쳐_진입점까지_가고_베이스_메서드는_진입점이_아니다']),
 ('디스패치로만 닿은 베이스 메서드를 진입점이라 한다', ROOT / 'src/knowledge/query.py',
  '                (dead if parent[node].mark == DISPATCH else roots).append(node)',
  '                roots.append(node)',
  ['tests/knowledge/test_query.py::test_디스패치로만_닿은_베이스_메서드는_진입점이_아니라_막다른_곳으로_따로_말한다']),
 ('이름 찾기가 정확한 qualname을 앞세우지 않는다', ROOT / 'src/knowledge/query.py',
  '    return exact or [s.id for s in pool if s.qualname.endswith("." + name)]',
  '    return exact + [s.id for s in pool if s.qualname.endswith("." + name)]',
  ['tests/knowledge/test_query.py::test_이름은_qualname_끝부분_파일_레포로_찾고_정확한_qualname이_끝부분보다_앞선다']),
 ('라우트 핸들러를 못 알아본다', ROOT / 'src/knowledge/query.py',
  '    return next((d for d in index.symbols[sid].decorators if _ROUTE.search(d)), None)',
  '    return None',
  ['tests/knowledge/test_query.py::test_부르는_쪽은_디스패치를_거쳐_진입점까지_가고_베이스_메서드는_진입점이_아니다']),
 ('자원 이름이 정확하지 않으면 못 찾는다', ROOT / 'src/knowledge/query.py',
  '    return collect(lambda n: n == name) or collect(lambda n: name in n)',
  '    return collect(lambda n: n == name)',
  ['tests/knowledge/test_query.py::test_자원을_쓰고_읽는_함수를_이름으로_찾고_정확한_이름이_없으면_부분_일치다']),
 ('이름이 모호해도 아무거나 고른다', ROOT / 'src/__main__.py',
  '    if len(found) > 1:\n        for line in qy.ambiguous_lines(index, text, found):',
  '    if False:\n        for line in qy.ambiguous_lines(index, text, found):',
  ['tests/knowledge/test_cli_code.py::test_code_callers_path_uses가_인덱스로_역질문에_답한다']),
 ('이름이 다른 포트와 구현을 안 잇는다', ROOT / 'src/knowledge/index.py',
  '            ruled = [c for a in _port_aliases(port.node.name) for c in pool(a)',
  '            ruled = [c for a in [] for c in pool(a)',
  ['tests/knowledge/test_index.py::test_이름_규칙이_다른_포트와_구현을_메서드_단위로_잇고_메서드가_없으면_안_잇는다', 'tests/knowledge/test_query.py::test_포트_타입으로_부르는_곳도_구현의_부르는_쪽으로_모인다']),
 ('이름만 닮은 클래스를 구현으로 본다', ROOT / 'src/knowledge/index.py',
  '                     if c not in same and any(self.find_method(c, n) is not None for n in declared)]',
  '                     if c not in same]',
  ['tests/knowledge/test_index.py::test_이름_규칙이_다른_포트와_구현을_메서드_단위로_잇고_메서드가_없으면_안_잇는다']),
 ('포트를 상속한 구현에 implements를 또 건다', ROOT / 'src/knowledge/index.py',
  '                        and psid not in self.ancestors(c)]',
  '                        ]',
  ['tests/knowledge/test_index.py::test_이름_규칙이_다른_포트와_구현을_메서드_단위로_잇고_메서드가_없으면_안_잇는다']),
 ('기본값 자리 Depends의 공급자를 안 본다', ROOT / 'src/knowledge/index.py',
  '                c = provided if provided is not None else self.class_of_annotation(fn.mod, ann)',
  '                c = self.class_of_annotation(fn.mod, ann) or provided',
  ['tests/knowledge/test_index.py::test_기본값_자리의_Depends도_공급자가_돌려주는_구현이_수신_타입이다']),
 ('질의 그래프가 같은 디스패치를 두 번 담는다', ROOT / 'src/knowledge/query.py',
  '            if link in seen:            # 같은 짝이',
  '            if False:            # 같은 짝이',
  ['tests/knowledge/test_query.py::test_같은_디스패치가_두_길로_들어와도_그래프에는_한_번이다']),
 ('calls.html이 베이스 메서드를 진입점이라 한다', ROOT / 'src/presentation/calls_html.py',
  '            entry = "base" if any(l.mark == qy.DISPATCH for l in graph.out.get(sid, [])) else "entry"',
  '            entry = "entry"',
  ['tests/presentation/test_calls_html.py::test_진입점_라우트_베이스와_함수마다_쓰고_읽는_자원을_표시한다']),
 ('calls.html이 자원의 진입점 경로를 안 싣는다', ROOT / 'src/presentation/calls_html.py',
  '                flows[sid] = {"p": entries[:PATHS_PER_USE],',
  '                flows[sid] = {"p": [],',
  ['tests/presentation/test_calls_html.py::test_자원마다_쓰고_읽는_함수와_진입점_경로를_질의로_미리_계산해_싣는다']),
 ('calls.html이 쓰기와 읽기를 가르지 않는다', ROOT / 'src/presentation/calls_html.py',
  '            d = "w" if r.direction == "writes" else "r"',
  '            d = "w"',
  ['tests/presentation/test_calls_html.py::test_자원마다_쓰고_읽는_함수와_진입점_경로를_질의로_미리_계산해_싣는다']),
 ('calls.html 데이터의 닫는 태그가 문서를 끊는다', ROOT / 'src/presentation/calls_html.py',
  '    blob = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\\\/")',
  '    blob = json.dumps(data, ensure_ascii=False, separators=(",", ":"))',
  ['tests/presentation/test_calls_html.py::test_외부_참조가_없고_데이터_속_닫는_태그와_제목이_문서를_못_끊는다']),
 ('code graph가 calls.html을 안 쓴다', ROOT / 'src/__main__.py',
  '    (out_dir / "calls.html").write_text(',
  '    (out_dir / "calls-off.html").write_text(',
  ['tests/knowledge/test_cli_code.py::test_code_graph가_심볼_인덱스를_쓰고_status와_check가_말한다']),
 ('드라이브 문자 없는 path도 되돌린다', ROOT / 'src/knowledge/flow.py',
  '    if not shell_mangled(arg):\n        return None\n    tail',
  '    tail',
  ['tests/knowledge/test_flow.py::test_Git_Bash가_바꾼_끝점_path를_가장_길게_맞는_path로_되돌린다']),
 ('가장 짧게 맞는 path로 되돌린다', ROOT / 'src/knowledge/flow.py',
  '    return max(hits, key=len) if hits else None',
  '    return min(hits, key=len) if hits else None',
  ['tests/knowledge/test_flow.py::test_Git_Bash가_바꾼_끝점_path를_가장_길게_맞는_path로_되돌린다']),
 ('code trace가 Git Bash 인자를 안 되돌린다', ROOT / 'src/__main__.py',
  '    path = flow.endpoint_path(_shell_path(args.path, graph) or "")',
  '    path = flow.endpoint_path(args.path or "")',
  ['tests/knowledge/test_cli_code.py::test_code_trace와_flow는_Git_Bash가_바꾼_끝점_path를_되돌려_읽는다']),
 ('code flow가 Git Bash 인자를 안 되돌린다', ROOT / 'src/__main__.py',
  '    args.name, args.to = _shell_path(args.name, graph), _shell_path(args.to, graph)\n',
  '',
  ['tests/knowledge/test_cli_code.py::test_code_trace와_flow는_Git_Bash가_바꾼_끝점_path를_되돌려_읽는다']),
 ('없는 끝점에 MSYS 안내를 안 한다', ROOT / 'src/__main__.py',
  '                 if flow.shell_mangled(path) else ""))',
  '                 if False else ""))',
  ['tests/knowledge/test_cli_code.py::test_code_trace와_flow는_Git_Bash가_바꾼_끝점_path를_되돌려_읽는다']),
 ('역질문 action이 등재에서 빠진다', ROOT / 'src/domain/actions.py',
  '    "code.callers":        ("code",  "callers",       ("name",),               ()),\n',
  '',
  ['tests/domain/test_actions.py::test_역질문_둘이_이름_하나로_등재돼_있고_코드_추적_레인이다']),
 ('인덱스 없이도 역질문을 목록에 둔다', ROOT / 'src/application/briefing.py',
  '    if not code_index:\n        out |= {"code.callers", "code.uses", "code.resources"}',
  '    if False:\n        out |= {"code.callers", "code.uses", "code.resources"}',
  ['tests/application/test_briefing.py::test_그래프가_없으면_없다고_적고_code_flow를_목록에서_뺀다']),
 ('리드에 인덱스 유무를 안 넘긴다', ROOT / 'src/application/lead.py',
  '                                            flow_graph=flow_graph, code_index=code_index))\n        got = await ask_json(llm, prompt, FrameReply',
  '                                            flow_graph=flow_graph))\n        got = await ask_json(llm, prompt, FrameReply',
  ['tests/application/test_lead.py::test_심볼_인덱스가_있을_때만_역질문_action이_프롬프트에_실린다']),
 ('조사가 심볼 인덱스를 안 붙인다', TK,
  '    code.attach_index(index)\n    return code, code.service_names(), graph, note',
  '    code.attach_index(None)\n    return code, code.service_names(), graph, note',
  ['tests/knowledge/test_cli_code.py::test_조사에는_신선한_번들의_심볼_인덱스도_실리고_낡으면_같이_빠진다']),
 ('낡은 번들의 인덱스를 붙인다', TK,
  '        if graph is not None:\n            # 번들은 GBM 하나다(11e-2)',
  '        if True:\n            # 번들은 GBM 하나다(11e-2)',
  ['tests/knowledge/test_cli_code.py::test_조사에는_신선한_번들의_심볼_인덱스도_실리고_낡으면_같이_빠진다']),
 ('모호한 이름을 코드가 고른다', ROOT / 'src/infrastructure/deployed_code.py',
  '        if len(found) > 1:\n            return ProbeResult.failed("\\n".join(qy.ambiguous_lines',
  '        if False:\n            return ProbeResult.failed("\\n".join(qy.ambiguous_lines',
  ['tests/infrastructure/test_deployed_code.py::test_code_callers와_uses는_붙인_인덱스로_답하고_없거나_모호하면_실패로_답한다']),
 ('역질문 답에 서비스 이름을 안 붙인다', ROOT / 'src/infrastructure/deployed_code.py',
  '        svc = flowgraph.owner(s.file, s.repo, self._topology)[0]\n        return f"[{s.repo}{\' · \' + svc if svc else \'\'}]"',
  '        svc = flowgraph.owner(s.file, s.repo, self._topology)[0]\n        return f"[{s.repo}]"',
  ['tests/infrastructure/test_deployed_code.py::test_code_callers와_uses는_붙인_인덱스로_답하고_없거나_모호하면_실패로_답한다']),
 ('스텁이 seed의 uses를 안 준다', ROOT / 'src/infrastructure/stubs.py',
  '        self._uses = dict(seeds.get("uses") or {})',
  '        self._uses = {}',
  ['tests/infrastructure/test_stubs.py::test_스텁_코드는_seed의_callers와_uses도_그대로_준다']),
 ('callers 조립이 진입점 경로를 안 그린다', ROOT / 'src/knowledge/query.py',
  '    if res.entries:\n        lines.append(f"진입점 {len(res.entries)}:")',
  '    if False:\n        lines.append(f"진입점 {len(res.entries)}:")',
  ['tests/infrastructure/test_deployed_code.py::test_code_callers와_uses는_붙인_인덱스로_답하고_없거나_모호하면_실패로_답한다']),
 ('uses 조립이 진입점 꼬리를 안 붙인다', ROOT / 'src/knowledge/query.py',
  '            lines += [f"    {display(index, u.sid, u.line)} {where(u.sid)} — {entry_brief(index, graph, u.sid)}{handoff_note(u.handoff, kind)}"',
  '            lines += [f"    {display(index, u.sid, u.line)} {where(u.sid)}{handoff_note(u.handoff, kind)}"',
  ['tests/knowledge/test_cli_code.py::test_code_callers_path_uses가_인덱스로_역질문에_답한다']),
 ('재집계 뒤 uses 칸이 없다', ROOT / 'src/application/briefing.py',
  '    if not code_index or flow_graph is None:\n        return None\n    keys =',
  '    if True:\n        return None\n    keys =',
  ['tests/application/test_briefing.py::test_재집계_뒤_넷째_칸은_code_uses이고_이름은_일치면_컬렉션_불일치면_끝점이_읽은_키다']),
 ('인덱스 없어도 uses 칸을 보여 준다', ROOT / 'src/application/briefing.py',
  '    if not code_index or flow_graph is None:',
  '    if flow_graph is None:',
  ['tests/application/test_briefing.py::test_재집계_뒤_넷째_칸은_code_uses이고_이름은_일치면_컬렉션_불일치면_끝점이_읽은_키다']),
 ('불일치에서 끝점이 읽은 키 대신 컬렉션을 묻는다', ROOT / 'src/application/briefing.py',
  '    name = keys[0] if (match is False and keys) else',
  '    name = keys[0] if False else',
  ['tests/application/test_briefing.py::test_재집계_뒤_넷째_칸은_code_uses이고_이름은_일치면_컬렉션_불일치면_끝점이_읽은_키다']),
 ('일치·불일치를 안 가리고 키를 묻는다', ROOT / 'src/application/briefing.py',
  '    name = keys[0] if (match is False and keys) else',
  '    name = keys[0] if keys else',
  ['tests/application/test_briefing.py::test_재집계_뒤_넷째_칸은_code_uses이고_이름은_일치면_컬렉션_불일치면_끝점이_읽은_키다']),
 ('uses 칸 억제가 없다', ROOT / 'src/application/briefing.py',
  '        if _issued(tasks, "code.uses", name=name):\n            return None',
  '        if False:\n            return None',
  ['tests/application/test_briefing.py::test_재집계_뒤_넷째_칸은_code_uses이고_이름은_일치면_컬렉션_불일치면_끝점이_읽은_키다']),
 ('쓰는 함수가 없어도 callers 칸을 낸다', ROOT / 'src/application/briefing.py',
  '    if writer is None or _issued(tasks, "code.callers", name=writer):',
  '    if _issued(tasks, "code.callers", name=writer):',
  ['tests/application/test_briefing.py::test_uses_증거_뒤_다섯째_칸은_그_자원을_쓰는_함수의_code_callers다']),
 ('callers 칸 억제가 없다', ROOT / 'src/application/briefing.py',
  '    if writer is None or _issued(tasks, "code.callers", name=writer):',
  '    if writer is None:',
  ['tests/application/test_briefing.py::test_uses_증거_뒤_다섯째_칸은_그_자원을_쓰는_함수의_code_callers다']),
 ('integrate가 증거를 예시에 안 넘긴다', ROOT / 'src/application/briefing.py',
  '                                     evidence=tuple(state.evidence), code_index=code_index, target=target, walk=state.walk,',
  '                                     evidence=(), code_index=code_index, target=target, walk=state.walk,',
  ['tests/application/test_briefing.py::test_uses_증거_뒤_다섯째_칸은_그_자원을_쓰는_함수의_code_callers다']),
 ('쓰는 함수 대신 읽는 함수를 집는다', ROOT / 'src/application/briefing.py',
  '_WRITER = re.compile(r"쓰기 \\d+:',
  '_WRITER = re.compile(r"읽기 \\d+:',
  ['tests/application/test_briefing.py::test_uses_증거_뒤_다섯째_칸은_그_자원을_쓰는_함수의_code_callers다']),
 ('인덱스 사슬이 깊이 상한을 안 지킨다', ROOT / 'src/knowledge/index_trace.py',
  '        if node.depth >= max_depth and any(c.depth > node.depth for c in children):',
  '        if node.depth > max_depth and any(c.depth > node.depth for c in children):',
  ['tests/knowledge/test_index_trace.py::test_깊이_상한에서_멈추고_그렇다고_적는다']),
 ('후보 아래 읽기를 확실로 둔다', ROOT / 'src/knowledge/index_trace.py',
  '            out.append(_Node(link.dst, node.depth + 1, step, "추정"))',
  '            out.append(_Node(link.dst, node.depth + 1, step, node.cap))',
  ['tests/knowledge/test_index_trace.py::test_이름만_같은_후보를_거친_읽기는_추정이고_gap에_후보_수가_남는다']),
 ('후보 수 gap을 안 남긴다', ROOT / 'src/knowledge/index_trace.py',
  '        gaps.append(Gap(s.file, line, f"{name}: 받는 쪽을 못 좁혀 후보 {len(group)}개 — 전부 따라가되 읽기는 추정"))',
  '        pass',
  ['tests/knowledge/test_index_trace.py::test_이름만_같은_후보를_거친_읽기는_추정이고_gap에_후보_수가_남는다']),
 ('디스패치가 깊이를 먹는다', ROOT / 'src/knowledge/index_trace.py',
  '            out.append(_Node(link.dst, node.depth, step, dispatch_cap))',
  '            out.append(_Node(link.dst, node.depth + 1, step, dispatch_cap))',
  ['tests/knowledge/test_index_trace.py::test_디스패치는_깊이를_안_먹는다']),
 ('같은 path의 라우트 선언 전부가 뿌리가 아니다', ROOT / 'src/knowledge/index_trace.py',
  '        if sid not in roots:\n            roots.append(sid)',
  '        if not roots:\n            roots.append(sid)',
  ['tests/knowledge/test_index_trace.py::test_같은_path의_라우트_선언_전부가_뿌리이고_확실_호출을_따라_읽기를_모은다']),
 ('getattr gap을 안 남긴다', ROOT / 'src/knowledge/index_trace.py',
  '            if why == "getattr":\n                gaps.append(Gap(s.file, line, _GETATTR))',
  '            if False:\n                gaps.append(Gap(s.file, line, _GETATTR))',
  ['tests/knowledge/test_index_trace.py::test_측정판_핸들러는_캐시_키를_지나_컬렉션까지_닿고_getattr_gap_하나를_남긴다']),
 ('config 키 경유 읽기를 확실로 둔다', ROOT / 'src/knowledge/index_trace.py',
  '            grade = "추정" if node.cap == "추정" or r.via != "literal" else "확실"',
  '            grade = "추정" if node.cap == "추정" else "확실"',
  ['tests/knowledge/test_index_trace.py::test_측정판_핸들러는_캐시_키를_지나_컬렉션까지_닿고_getattr_gap_하나를_남긴다']),
 ('라우트 줄 아래 함수가 없는 것을 말하지 않는다', ROOT / 'src/knowledge/index_trace.py',
  '            missing.append(f"{rt.file}:L{rt.line}")',
  '            pass',
  ['tests/knowledge/test_index_trace.py::test_라우트_선언이_없거나_그_줄_아래_함수가_인덱스에_없으면_not_found다']),
 ('함수별 미해석 호출을 안 남긴다', ROOT / 'src/knowledge/index.py',
  '                    if self._last_why not in ("builtin", "stoplist"):\n                        missed.append(',
  '                    if False:\n                        missed.append(',
  ['tests/knowledge/test_index.py::test_함수마다_못_푼_호출과_getattr_자리가_심볼에_남고_번들을_오간다']),
 ('getattr 자리를 안 남긴다', ROOT / 'src/knowledge/index.py',
  '            missed: list[tuple[int, str, str]] = _getattr_sites(fn)',
  '            missed: list[tuple[int, str, str]] = []',
  ['tests/knowledge/test_index.py::test_함수마다_못_푼_호출과_getattr_자리가_심볼에_남고_번들을_오간다']),
 ('내장 호출도 미해석으로 남긴다', ROOT / 'src/knowledge/index.py',
  '                    if self._last_why not in ("builtin", "stoplist"):',
  '                    if self._last_why not in ("stoplist",):',
  ['tests/knowledge/test_index.py::test_함수마다_못_푼_호출과_getattr_자리가_심볼에_남고_번들을_오간다']),
 ('번들에서 함수별 미해석을 안 읽는다', ROOT / 'src/knowledge/index.py',
  '            d["unresolved"] = tuple(tuple(u) for u in d.get("unresolved", ()))',
  '            d["unresolved"] = ()',
  ['tests/knowledge/test_index.py::test_함수마다_못_푼_호출과_getattr_자리가_심볼에_남고_번들을_오간다']),
 ("막힌 끝점을 안 센다", ROOT / "src/knowledge/flow.py",
  '                                     and n.get("traced") == "ok" and n.get("gaps"))}',
  '                                     and False)}',
  ["tests/knowledge/test_flow.py::test_막힌_끝점을_센다"]),
]
# 건드린 파일의 **원본**을 들고 있는다. 신호로 끊겨도 이걸로 되돌린다.
_ORIGINAL: dict = {}


def _drop_pyc(path: Path) -> None:
    """그 소스의 컴파일 캐시를 지운다 — 같은 길이·같은 초면 무효화가 안 된다."""
    cache = path.parent / "__pycache__"
    for stale in cache.glob(f"{path.stem}.*.pyc") if cache.is_dir() else ():
        stale.unlink(missing_ok=True)


def _restore_all(*_signal) -> None:
    for path, text in _ORIGINAL.items():
        path.write_text(text, encoding="utf-8")
        _drop_pyc(path)
    if _signal:
        print("\n끊겼다 — 건드린 소스를 되돌렸다.")
        sys.exit(130)


atexit.register(_restore_all)
for _sig in (signal.SIGINT, signal.SIGTERM):
    signal.signal(_sig, _restore_all)

# **케이스를 붙이다 조용히 놓치는 일**이 실제로 있었다 — 문자열 치환이 안 맞아도
# 파이썬은 아무 말도 안 한다. 수가 줄면 여기서 드러난다.

# ── 12a — conclude + verify ─────────────────────────────────────────
LD = ROOT / "src/application/lead.py"
DR = ROOT / "src/application/dryrun.py"
DG = ROOT / "src/application/diagnose.py"
CS = ROOT / "src/domain/case.py"
V = "tests/application/test_verdict.py"
CASES += [
 ("죽은 조사에도 LLM을 묻는다(증거 0건)", ND,
  '        if not state.evidence:\n            why = (',
  '        if False:\n            why = (',
  [f"{V}::test_조사가_안_돌았으면_LLM을_묻지_않고_degraded다"]),
 ("증거 0건에도 판정을 묻는다", ND,
  '        if not state.evidence:\n            why = (',
  '        if False:\n            why = (',
  [f"{V}::test_증거가_하나도_없으면_degraded이고_실패한_태스크가_caveat에_남는다"]),
 ("판정자의 예외를 흡수하지 않는다", ND,
  '            # 판정자는 LLM 어댑터를 품고 있다. 여기서 죽으면 케이스가 investigating으로 남는다.\n            reply = {"llm_errors": [f"conclude: {type(exc).__name__}: {exc}"]}',
  '            # 판정자는 LLM 어댑터를 품고 있다. 여기서 죽으면 케이스가 investigating으로 남는다.\n            raise',
  [f"{V}::test_판정자가_던져도_흡수한다"]),
 ("llm_error 뒤 판정자의 예외를 흡수하지 않는다", ND,
  '            except Exception as exc:                                # noqa: BLE001\n                reply = {"llm_errors": [f"conclude: {type(exc).__name__}: {exc}"]}',
  '            except Exception as exc:                                # noqa: BLE001\n                raise',
  [f"{V}::test_llm_error여도_증거가_있으면_판정을_한_번_묻는다"]),
 ("비LLM 사유를 caveat에 안 남긴다", ND,
  '            reasons = notes + ([str(reply["note"])] if reply.get("note") else [])',
  '            reasons = notes',
  [f"{V}::test_판정자의_비LLM_사유는_caveat에만_남는다"]),
 ("없는 id 인용을 안 본다", ND,
  '            if evidence_id not in citable:\n                problems.append(_missing_citation(evidence_id, link.component, failed))',
  '            if False:\n                problems.append(_missing_citation(evidence_id, link.component, failed))',
  [f"{V}::test_verify는_리드가_본_증거만_인용으로_친다"]),
 ("잘린 인용에 caveat을 안 단다", ND,
  '    missing = sorted({e for e in cited if e in incomplete and not _id_mentioned(e, verdict.caveats)})',
  '    missing = []',
  [f"{V}::test_잘린_증거_인용은_되묻지_않고_코드가_caveat를_단다"]),
 ("id 경계를 안 본다", ND,
  '    pattern = re.compile(rf"(?<![A-Za-z0-9_.-]){re.escape(evidence_id)}(?![A-Za-z0-9_-])")',
  '    pattern = re.compile(re.escape(evidence_id))',
  [f"{V}::test_잘린_증거_인용은_되묻지_않고_코드가_caveat를_단다"]),
 ("인용 없는 다리를 받는다", ND,
  '        if not link.evidence_ids:\n            problems.append(f"다리에 인용 없음: {link.component}")\n            continue',
  '        if not link.evidence_ids:\n            continue',
  [f"{V}::test_후보와_기여_요인의_인용도_검사한다"]),
 ("component를 안 본다", ND,
  '        if problem:\n            problems.append(problem)',
  '        if False:\n            problems.append(problem)',
  [f"{V}::test_component는_토폴로지나_증거에_있어야_한다"]),
 ("component 우주에 토폴로지가 빠진다", ND,
  '        if component in deps.components:\n            return None',
  '        if False:\n            return None',
  [f"{V}::test_verify_노드의_component는_토폴로지_서비스여야_하고_external만_증거의_이름을_허용한다"]),
 ("대본 경로도 component를 검사한다", ND,
  '    if not deps.check_discovery:\n        return lambda component: None',
  '    if False:\n        return lambda component: None',
  [f"{V}::test_verify_노드의_component는_토폴로지_서비스여야_하고_external만_증거의_이름을_허용한다"]),
 ("되묻지 않고 바로 강등한다", ND,
  '        if state.verify_attempts < VERIFY_REWRITES:',
  '        if False:',
  [f"{V}::test_첫_실패는_재작성을_요구하고_두_번째_실패는_강등한다", f"{V}::test_재작성_한_번_뒤_통과한다"]),
 ("강등해도 확신을 안 낮춘다", ND,
  '        "contributing": contributing, "confidence": "low", "caveats": caveats})',
  '        "contributing": contributing, "confidence": verdict.confidence, "caveats": caveats})',
  [f"{V}::test_첫_실패는_재작성을_요구하고_두_번째_실패는_강등한다"]),
 ("없는 인용을 안 걷어낸다", ND,
  '        return link.model_copy(update={"evidence_ids": [e for e in link.evidence_ids if e in citable]})',
  '        return link.model_copy(update={"evidence_ids": list(link.evidence_ids)})',
  [f"{V}::test_첫_실패는_재작성을_요구하고_두_번째_실패는_강등한다"]),
 ("근거 잃은 최상위를 결론으로 둔다", ND,
  '    if verdict.root_cause is not None and root is None:\n        verdict_type = "inconclusive"',
  '    if verdict.root_cause is not None and root is None:\n        verdict_type = verdict.verdict_type',
  [f"{V}::test_첫_실패는_재작성을_요구하고_두_번째_실패는_강등한다"]),
 ("verify가 되묻는 길이 없다", ND,
  '    return "conclude" if state.verify_problems else "__end__"',
  '    return "__end__"',
  [f"{V}::test_첫_실패는_재작성을_요구하고_두_번째_실패는_강등한다", f"{V}::test_재작성_한_번_뒤_통과한다"]),
 ("죽은 frame이 판정 없이 끝난다", ND,
  '    return "conclude" if state.stopped_by else "select"',
  '    return "__end__" if state.stopped_by else "select"',
  [f"{V}::test_라우터들", f"{V}::test_frame이_죽어도_판정은_남는다"]),
 ("후보 상한이 없다", ND,
  '        if link.component in seen or len(kept) >= MAX_ALTERNATES:',
  '        if link.component in seen:',
  [f"{V}::test_인과_사슬의_형태는_코드가_정한다"]),
 ("최상위에도 confidence를 둔다", ND,
  '        "confidence": link.confidence if own_confidence else None})',
  '        "confidence": link.confidence})',
  [f"{V}::test_인과_사슬의_형태는_코드가_정한다"]),
 ("리드가 degraded를 낼 수 있다", LD,
  '                          "external", "inconclusive", "not_a_defect"]\n    root_cause: CauseLink | None = None',
  '                          "external", "inconclusive", "not_a_defect", "degraded"]\n    root_cause: CauseLink | None = None',
  ["tests/application/test_lead.py::test_degraded_판정은_LLM이_못_낸다",
   "tests/domain/test_verdict_model.py::test_degraded는_판정_어휘에_있지만_LLM_어휘에는_없다"]),
 ("판정 턴이 트레이스에 안 남는다", LD,
  '        got = await ask_json(conclude_llm or llm, prompt, ConcludeReply, on_exchange=_hook("conclude", state),\n                             schema=conclude_schema([e.id for e in state.evidence]))',
  '        got = await ask_json(llm, prompt, ConcludeReply,\n                             schema=conclude_schema([e.id for e in state.evidence]))',
  ["tests/application/test_lead.py::test_conclude가_판정_JSON을_Verdict로_받고_프롬프트에_본_것만_싣는다"]),
 ("판정 예시가 degraded를 보여 준다", B,
  '        "verdict_type": "<logic_bug | data_loss | config_error | stale_data | external | not_a_defect | inconclusive 중 하나>",',
  '        "verdict_type": "<logic_bug | data_loss | config_error | stale_data | external | not_a_defect | inconclusive | degraded 중 하나>",',
  ["tests/application/test_briefing.py::test_판정_예시는_degraded를_안_보여주고_component_후보를_서비스에서_만든다"]),
 ("재작성 블록이 늘 실린다", B,
  '    if not state.verify_problems:\n        return ""\n    return ("## 재작성',
  '    if False:\n        return ""\n    return ("## 재작성',
  ["tests/application/test_briefing.py::test_재작성_블록은_문제가_있을_때만_실린다"]),
 ("component 후보에 서비스가 빠진다", B,
  '    line = ("서비스 " + ", ".join(services) + " — 또는 " + tail) if services else (tail + " 또는 <데이터 흐름>의 서비스 이름")',
  '    line = tail + " 또는 <데이터 흐름>의 서비스 이름"',
  ["tests/application/test_briefing.py::test_판정_예시는_degraded를_안_보여주고_component_후보를_서비스에서_만든다"]),
 ("태스크 오류율을 안 센다", B,
  '    errors = sum(1 for t in state.plan_tasks if t.status == "error")\n    return (f"라운드 {state.round}에서 끝났다',
  '    errors = 0\n    return (f"라운드 {state.round}에서 끝났다',
  ["tests/application/test_briefing.py::test_판정_재료의_증거_블록은_리드가_본_것이고_접속_정보가_없다"]),
 ("대본의 판정을 안 낸다", DR,
  '        return {"verdict": self._script.verdict}',
  '        return {"note": "대본에 verdict가 없다"}',
  ["tests/application/test_dryrun.py::test_대본의_판정을_conclude가_내고_없으면_사유를_남긴다",
   "tests/application/test_dryrun.py::test_사다리_대본은_판정까지_가고_인용이_실재한다"]),
 ("진단에 판정 줄이 없다", DG,
  '    lines.append("  " + verdict_summary(state))',
  '    pass',
  ["tests/application/test_diagnose.py::test_판정_줄이_있다"]),
 ("강등을 통과로 적는다", DG,
  '    if _demoted(state):\n        return "검증 미통과 → 강등"',
  '    if False:\n        return "검증 미통과 → 강등"',
  ["tests/application/test_diagnose.py::test_판정_줄이_있다"]),
 ("판정 트레이스를 태스크처럼 읽는다", TD,
  '    if node == "conclude":',
  '    if False:',
  ["tests/application/test_trace_digest.py::test_conclude_트레이스는_판정을_한_줄로_찍는다"]),
 ("판정 트레이스가 없는 id를 안 찍는다", TD,
  '    if ghosts:\n        line += f" · **증거에 없는 id',
  '    if False:\n        line += f" · **증거에 없는 id',
  ["tests/application/test_trace_digest.py::test_conclude_트레이스는_판정을_한_줄로_찍는다"]),
 ("판정 프롬프트에 actions를 요구한다", MN,
  '                                             slots=briefing.CONCLUDE_SLOTS,\n                                             required=briefing.CONCLUDE_REQUIRED)}',
  '                                             slots=briefing.CONCLUDE_SLOTS)}',
  ["tests/application/test_lead.py::test_CLI가_실제로_돈다"]),
 ("CLI가 판정을 안 찍는다", MN,
  '    print("\\n".join(verdict_lines(CaseState.model_validate(final))) + "\\n")',
  '    pass',
  ["tests/application/test_lead.py::test_CLI가_실제로_돈다"]),
 ("dryrun CLI가 판정을 안 찍는다", MN,
  '    print("\\n".join(verdict_lines(CaseState.model_validate(final))))',
  '    pass',
  ["tests/application/test_dryrun.py::test_CLI가_사다리_대본을_돈다"]),
 ("결론에 root_cause가 없어도 선다", CS,
  '        if self.verdict_type not in ("inconclusive", "degraded", "not_a_defect") and self.root_cause is None:',
  '        if False:',
  ["tests/domain/test_verdict_model.py::test_결론이_있는_판정에는_root_cause가_필요하다"]),
 ("판정 프롬프트 기본값이 바뀐다", SA,
  '    conclude_prompt: str = Field(default="prompts/investigate-conclude.md", min_length=1)',
  '    conclude_prompt: str = Field(default="prompts/conclude.md", min_length=1)',
  ["tests/config/test_schema_app.py::test_판정_프롬프트_경로도_config에_있다"]),
]


# ── 11e-1 — 인덱스 소스를 커밋 스냅샷에서 ─────────────────────────────
GRT = "tests/infrastructure/test_git_reader.py"
DCT = "tests/infrastructure/test_deployed_code.py"
CASES += [
 ("스냅샷이 안 채워진 submodule을 넣는다", GR,
  '                if sub in blind or sub in stale:\n                    continue\n                sha = await self._gitlink(repo, commit, sub)',
  '                if sub in stale:\n                    continue\n                sha = await self._gitlink(repo, commit, sub)',
  [f"{GRT}::test_snapshot은_안_채워진_submodule을_못_봤다고_말한다"]),
 ("스냅샷이 버전 없는 submodule을 넣는다", GR,
  '                if sub in blind or sub in stale:\n                    continue\n                sha = await self._gitlink(repo, commit, sub)',
  '                if sub in blind:\n                    continue\n                sha = await self._gitlink(repo, commit, sub)',
  [f"{GRT}::test_snapshot은_버전_없는_submodule을_펼치지_않고_이유를_말한다"]),
 ("스냅샷이 submodule을 부모 SHA가 아니라 HEAD로 받는다", GR,
  '                inner = await self._blobs(repo, sha, source=f"{source} (submodule {sub}@{sha[:12]})",',
  '                inner = await self._blobs(repo, "HEAD", source=f"{source} (submodule {sub}@{sha[:12]})",',
  [f"{GRT}::test_snapshot은_채워진_submodule을_부모가_박은_버전으로_넣는다"]),
 ("스냅샷이 같은 내용의 파일을 하나만 준다", GR,
  '                for path in paths_by_sha.get(header[0].decode("ascii", "replace"), ()):',
  '                for path in paths_by_sha.get(header[0].decode("ascii", "replace"), ())[:1]:',
  [f"{GRT}::test_snapshot은_내용이_같은_두_파일을_둘_다_준다"]),
 ("스냅샷이 cat-file 머리줄 자리를 잘못 짚는다", GR,
  '                pos += size + 1                     # 본문 뒤에 줄바꿈 하나',
  '                pos += size + 2',
  [f"{GRT}::test_snapshot은_내용이_같은_두_파일을_둘_다_준다"]),
 ("스냅샷이 blob 마지막 글자를 빠뜨린다", GR,
  '                text = data[pos:pos + size].decode("utf-8", "replace")[:_WHOLE_MAX_CHARS]',
  '                text = data[pos:pos + size - 1].decode("utf-8", "replace")[:_WHOLE_MAX_CHARS]',
  [f"{GRT}::test_snapshot은_show와_같은_내용을_한_번에_준다"]),
 ("인덱스 소스가 스냅샷을 안 쓴다", D,
  '            got = await self._reader.snapshot(self._repo, self._commit)\n            if got.status == "ok" and isinstance(got.data, dict):',
  '            got = await self._reader.snapshot(self._repo, self._commit)\n            if False:',
  [f"{DCT}::test_인덱스_소스는_스냅샷_한_번으로_목록과_내용을_다_답한다",
   "tests/knowledge/test_cli_code.py::test_code_graph가_심볼_인덱스를_쓰고_status와_check가_말한다"]),
 ("스냅샷이 실패하면 목록이 빈다", D,
  '        snap = await self._snap()\n        if snap is not None:\n            return sorted(snap)\n        got = await self._reader.ls(',
  '        snap = await self._snap()\n        if snap is not None:\n            return sorted(snap)\n        return []\n        got = await self._reader.ls(',
  [f"{DCT}::test_스냅샷을_못_받으면_예전처럼_파일별로_읽는다"]),
]


# ── 11e-2 — 번들은 GBM 단위, 사이트는 덮은 값 파일 ─────────────────────
FLW = ROOT / "src/knowledge/flow.py"
GBD = ROOT / "src/knowledge/graph_build.py"
IX = ROOT / "src/knowledge/index.py"
GBT = "tests/knowledge/test_graph_build.py"
FLT = "tests/knowledge/test_flow.py"
CLI_GBM = "tests/knowledge/test_cli_code.py::test_code_graph는_GBM_하나에_번들을_만들고_사이트는_덮은_값만_적는다"
CASES += [
 ("번들이 사이트 단위로 돌아간다", GBD,
  '    return Path(output_dir) / "graph" / gbm\n',
  '    return Path(output_dir) / "graph" / f"{gbm}-gumi"\n',
  [f"{GBT}::test_번들은_GBM_단위이고_사이트는_덮은_값_파일이다"]),
 ("없는 사이트 파일이 빈 목록으로 읽힌다", GBD,
  '        rows = json.loads(site_file(bundle, fct).read_text(encoding="utf-8"))\n    except (OSError, ValueError):\n        return None\n    return [r for r in rows',
  '        rows = json.loads(site_file(bundle, fct).read_text(encoding="utf-8"))\n    except (OSError, ValueError):\n        return []\n    return [r for r in rows',
  [f"{GBT}::test_번들은_GBM_단위이고_사이트는_덮은_값_파일이다",
   "tests/knowledge/test_cli_code.py::test_사이트_파일이_없으면_GBM_값_그대로_싣고_말한다"]),
 ("덮은 값을 입혀도 엣지가 옛 노드를 가리킨다", FLW,
  '            rename[old["id"]] = new_id\n            if existing is None:',
  '            if existing is None:',
  [f"{FLT}::test_덮은_값은_같은_key_path의_노드를_이름만_바꾸고_엣지를_따라간다"]),
 ("덮은 값이 노드 이름을 안 바꾼다", FLW,
  '                old["id"], old["label"] = new_id, value\n                by_label[(kind, value)] = old',
  '                by_label[(kind, value)] = old',
  [f"{FLT}::test_덮은_값은_같은_key_path의_노드를_이름만_바꾸고_엣지를_따라간다", CLI_GBM]),
 ("GBM 층에 없는 이름이 config 엣지 없이 든다", FLW,
  '        for svc in sorted(row.get("services") or []):\n            repo = repo_of.get(svc, "")',
  '        for svc in []:\n            repo = repo_of.get(svc, "")',
  [f"{FLT}::test_GBM_층에_없는_이름은_config_엣지만_달고_새_노드로_든다"]),
 ("GBM 기준값에 사이트 층이 섞인다", D,
  '        return [p.replace("{gbm}", self._gbm) for p in self._topology.config_paths if "{fct}" not in p]',
  '        return self._topology.resolved_config_paths(self._gbm, self._fct)',
  [f"{DCT}::test_names_for는_층을_스냅샷에서_읽고_GBM_층만으로도_뽑는다", CLI_GBM]),
 ("사이트 파일에 GBM과 같은 값도 적는다", FLW,
  '            if b == n.value:\n                continue',
  '            if False:\n                continue',
  [f"{DCT}::test_site_overrides는_GBM_값과_다른_것만_적는다", CLI_GBM]),
 ("사이트 층을 스냅샷 대신 show로 읽는다", D,
  '        snap = taken[0] if taken is not None else None\n        layers = []',
  '        snap = None\n        layers = []',
  [f"{DCT}::test_사이트_층_읽기는_스냅샷_뒤로는_git을_안_띄운다", CLI_GBM]),
 ("code graph가 사이트 층을 기준으로 삼는다", MN,
  '        names, problems = await code.names_for("")\n        if not names:',
  '        names, problems = await code.names_for(fct)\n        if not names:',
  [CLI_GBM]),
 ("code graph가 사이트 파일을 안 쓴다", MN,
  '        rows = _run(code.site_overrides(one, names))\n        gb.write_site(out_dir, one, rows)',
  '        rows = _run(code.site_overrides(one, names))',
  [CLI_GBM]),
 ("meta에 번들의 사이트 목록이 안 실린다", MN,
  '                        graphify=gb.graphify_version(binary), notes=problems + states, sites=fcts)',
  '                        graphify=gb.graphify_version(binary), notes=problems + states, sites=[])',
  [CLI_GBM]),
 ("끝점 등재가 고른 사이트 것만 든다", MN,
  '        for name, pair in _rest_entries(other).items():\n            entries.setdefault(name, pair)',
  '        for name, pair in []:\n            entries.setdefault(name, pair)',
  ["tests/knowledge/test_cli_code.py::test_끝점_등재는_GBM의_사이트_전부를_합친다"]),
 ("조사가 사이트 값을 안 입힌다", TK,
  '                graph = flowmod.apply_site(graph, rows)\n                note += f" · 사이트 값 {len(rows)}개"',
  '                note += f" · 사이트 값 {len(rows)}개"',
  [CLI_GBM]),
 ("사이트 파일이 없어도 조사가 말하지 않는다", TK,
  '            if rows is None:\n                note += f" · 사이트 덮어쓰기 없음(`code graph --gbm {gbm}`으로 다시 만든다)"',
  '            if rows is None:\n                rows = []',
  ["tests/knowledge/test_cli_code.py::test_사이트_파일이_없으면_GBM_값_그대로_싣고_말한다"]),
 ("code status가 덮은 값 수를 안 센다", MN,
  '    rows = gb.read_site(out_dir, fct)\n    listed = ", ".join(meta.sites)',
  '    rows = []\n    listed = ", ".join(meta.sites)',
  ["tests/knowledge/test_cli_code.py::test_code_status와_flow는_그_사이트의_값으로_말한다"]),
 ("사이트 층의 되돌아가는 길이 400줄에서 자른다", D,
  '            got = await self._reader.show(repo, commit, path, whole=True)\n',
  '            got = await self._reader.show(repo, commit, path)\n',
  [f"{DCT}::test_스냅샷이_없으면_사이트_층도_통째로_읽는다"]),
 ("사이트 파일 행이 GBM 값을 안 든다", FLW,
  '            rows.append({"kind": n.kind, "key_path": n.key_path, "value": n.value, "base": b,',
  '            rows.append({"kind": n.kind, "key_path": n.key_path, "value": n.value, "base": None,',
  [f"{DCT}::test_site_overrides는_GBM_값과_다른_것만_적는다", CLI_GBM]),
 ("자원 이름 표가 같은 값도 바꾼다", FLW,
  '        if kind and base and value and str(base) != value:',
  '        if kind and base and value:',
  [f"{FLT}::test_덮은_값_행은_인덱스의_자원_이름을_바꿀_표도_준다"]),
 ("인덱스가 자원 이름을 안 바꾼다", IX,
  '        if not table and not by_repo:\n            return self\n        symbols = []',
  '        if True:\n            return self\n        symbols = []',
  ["tests/knowledge/test_index.py::test_renamed는_자원_이름만_바꾼_새_인덱스를_준다", CLI_GBM]),
 ("조사가 인덱스에는 사이트 값을 안 입힌다", TK,
  '            elif rows:\n                # 인덱스의 함수별 자원도 그 사이트의 이름으로',
  '            elif False:\n                # 인덱스의 함수별 자원도 그 사이트의 이름으로',
  [CLI_GBM]),
 ("code uses가 GBM 값 그대로 묻는다", MN,
  '    if site_values:\n        # 레포마다 바꾸는 표도',
  '    if False:\n        # 레포마다 바꾸는 표도',
  [CLI_GBM]),
 ("code flow가 사이트 값을 안 입힌다", MN,
  '    graph = flow.apply_site(graph, gb.read_site(_graph_dir(args, env, gbm), fct) or [])\n    args.name, args.to =',
  '    args.name, args.to =',
  ["tests/knowledge/test_cli_code.py::test_code_status와_flow는_그_사이트의_값으로_말한다"]),
]

# ── 11e-3 — 이름·라우트 찾기를 스냅샷에서, graphify는 레포 병렬 ─────────────
PARITY = "tests/knowledge/test_graph_build.py::test_스냅샷_grep은_git_grep과_같은_Hit를_준다"
SNAP_HITS = f"{DCT}::test_흐름_히트는_스냅샷에서_찾고_git_grep은_안_띄운다"
MANY = "tests/knowledge/test_graph_build.py::test_graphify는_레포를_병렬로_돌리고_결과는_레포_순서다"
CASES += [
 ("이름 찾기가 스냅샷을 두고 git grep을 띄운다", D,
  '            snap, unseen = await self._snapshot_result(repo)\n            if snap is not None:\n                if progress:',
  '            snap, unseen = await self._snapshot_result(repo)\n            if False:\n                if progress:',
  [SNAP_HITS, "tests/knowledge/test_cli_code.py::test_code_graph가_심볼_인덱스를_쓰고_status와_check가_말한다"]),
 ("라우트 찾기가 스냅샷을 두고 git grep을 띄운다", D,
  '            snap, unseen = await self._snapshot_result(repo)\n            if snap is not None:\n                if unseen:\n                    notes.append(f"{repo}: 라우트 찾기가',
  '            snap, unseen = await self._snapshot_result(repo)\n            if False:\n                if unseen:\n                    notes.append(f"{repo}: 라우트 찾기가',
  [SNAP_HITS]),
 ("스냅샷 길이 못 본 submodule을 말하지 않는다", D,
  '            self._snapshots[key] = (got.data if ok else None, (got.envelope.truncated_reason or "") if ok else "")',
  '            self._snapshots[key] = (got.data if ok else None, "")',
  [f"{DCT}::test_흐름_히트는_스냅샷이_못_본_submodule을_사유로_남긴다"]),
 ("스냅샷 grep이 파일을 트리 순서로 안 본다", GBD,
  '    for path in sorted(files):\n        text = files[path]',
  '    for path in files:\n        text = files[path]',
  [PARITY]),
 ("스냅샷 grep이 이진 파일을 안 뺀다", GBD,
  '        if "\\x00" in text[:8000]:\n            continue',
  '        if False:\n            continue',
  [PARITY]),
 ("스냅샷 grep이 CR을 안 뗀다", GBD,
  '        lines = [line[:-1] if line.endswith("\\r") else line for line in lines]',
  '        lines = list(lines)',
  [PARITY]),
 ("스냅샷 grep의 문맥이 앞뒤가 아니다", GBD,
  '            around = [lines[k - 1] for k in (n - 1, n + 1) if k in visible]',
  '            around = [lines[k - 1] for k in (n + 1,) if k in visible]',
  [PARITY]),
 ("라우트 정규식이 git 패턴과 갈린다", FLW,
  'ROUTE_REGEXES = tuple(re.compile(p.replace("(", r"\\(")) for p in ROUTE_PATTERNS)',
  'ROUTE_REGEXES = tuple(re.compile(p.replace("(", r"\\(")) for p in ROUTE_PATTERNS[:-1])',
  [PARITY]),
 ("graphify 결과를 끝난 순서로 합친다", GBD,
  '        return list(pool.map(one, jobs))',
  '        return list(pool.map(one, jobs))[::-1]',
  [MANY]),
 ("graphify 폭이 항상 1이다", GBD,
  '    return max(1, min(4, os.cpu_count() or 1, n))',
  '    return 1',
  [MANY]),
 ("code graph가 graphify를 레포마다 차례로 돌린다", MN,
  '                        gb.run_graphify_many(jobs, binary, width=width, progress=lambda r, m: progress(f"{r}: {m}"),\n                                             cache_root=out_dir / "graphify-cache")))',
  '                        [gb.run_graphify_at(d, s, binary, sc, progress=lambda m, r=n: progress(f"{r}: {m}")) for n, d, s, sc in jobs]))',
  ["tests/knowledge/test_cli_code.py::test_code_graph는_graphify를_레포_병렬_길로_돌리고_config_순서로_합친다"]),
]

# ── 12a-R1 — 사내 실측(sevt) 뒤: 시간 초과·트레이스 초·메서드 접두·degraded 표기·프록시 안내 ──
SL = ROOT / "src/config/schema_llm.py"
LD = ROOT / "src/application/lead.py"
DG = ROOT / "src/application/diagnose.py"
RPB = ROOT / "src/infrastructure/rest_prober.py"
CASES += [
 ("LLM 기본 상한이 60초로 돌아간다", SL,
  '    timeout_s: float = 300.0', '    timeout_s: float = 60.0',
  ["tests/config/test_schema_llm.py::test_기본_시간_상한은_생각하는_모델_기준이고_SDK_재시도는_없다"]),
 ("SDK 재시도 기본이 되살아난다", SL,
  '    max_retries: int = 0', '    max_retries: int = 2',
  ["tests/config/test_schema_llm.py::test_기본_시간_상한은_생각하는_모델_기준이고_SDK_재시도는_없다"]),
 ("시간 초과를 한 번 더 기다린다", LD,
  '        if timed_out:\n            break', '        if False:\n            break',
  ["tests/application/test_lead.py::test_시간_초과는_되묻지_않는다"]),
 ("시간 초과를 못 알아본다", LD,
  '    return bool(_TIMEOUT_WORDS.search(error))', '    return False',
  ["tests/application/test_lead.py::test_시간_초과는_되묻지_않는다"]),
 ("걸린 초가 트레이스로 안 간다", LD,
  '        _tell(on_exchange, asked, text, failure, latency, waited, source, note, stats)', '        _tell(on_exchange, asked, text, failure, None, waited, source, note, stats)',
  ["tests/application/test_lead.py::test_응답_시간이_트레이스로_간다"]),
 ("트레이스 파일에 응답 초를 안 적는다", MN,
  '        took = f"응답: {latency_s:.1f}초\\n" if latency_s is not None else ""', '        took = ""',
  ["tests/test_cli.py::test_트레이스_폴더는_실행마다_비운다"]),
 ("요약 머리줄이 응답 초를 안 올린다", TD,
  '           + (f" · 응답 {latency}초" if latency else "")', '',
  ["tests/application/test_trace_digest.py::test_요약_머리줄에_호출이_걸린_초가_붙는다"]),
 ("code.trace가 메서드 접두를 안 뗀다", D,
  '        endpoint = flowgraph.endpoint_path(endpoint)\n        node_id = flowgraph.endpoint_id(endpoint)',
  '        node_id = flowgraph.endpoint_id(endpoint)',
  [f"{DCT}::test_code_trace는_붙인_그래프의_끝점_사슬을_주고_없으면_실패로_답한다"]),
 ("degraded에 검증 통과가 붙는다", DG,
  '    if state.verdict is not None and state.verdict.verdict_type == "degraded":', '    if False:',
  ["tests/application/test_verdict.py::test_degraded_판정에는_검증_해당_없음이_붙는다"]),
 ("프록시 의심을 말하지 않는다", RPB,
  '            hint = proxy_suspicion(at) if isinstance(last, httpx.TransportError) else ""', '            hint = ""',
  ["tests/infrastructure/test_rest_prober.py::test_프록시_env가_있고_호스트가_NO_PROXY에_없으면_의심을_말한다"]),
 ("NO_PROXY를 안 본다", RPB,
  '    if proxy_bypass_environment(host, {"no": no_proxy}):\n        return ""', '    if False:\n        return ""',
  ["tests/infrastructure/test_rest_prober.py::test_NO_PROXY에_있거나_프록시_env가_없으면_의심을_안_말한다"]),
]

# ── 12a-R2-1 — 역할별 LLM·토큰 상한·스트리밍 ─────────────────────────────
SAP = ROOT / "src/config/schema_app.py"
LCM = ROOT / "src/infrastructure/llm_chat_model.py"
LHT = ROOT / "src/infrastructure/llm_http.py"
ROLE_T = "tests/config/test_schema_app.py::test_역할별_LLM은_기본_위에_부분_덮어쓰기다"
CASES += [
 ("역할 덮어쓰기를 무시하고 기본만 쓴다", SAP,
  "        merged = _merged(_merged(base, _ROLE_DEFAULTS.get(role, {})), getattr(self.llm_roles, role))",
  "        merged = _merged(base, _ROLE_DEFAULTS.get(role, {}))",
  [ROLE_T]),
 ("역할 덮어쓰기가 중첩을 통째로 바꾼다", SAP,
  '        out[key] = _merged(out[key], value) if isinstance(value, dict) and isinstance(out.get(key), dict) else value',
  '        out[key] = value',
  [ROLE_T]),
 ("역할 덮어쓰기의 오류를 기동에서 안 잡는다", SAP,
  '        for role in used:\n            try:\n                self.llm_for(role)',
  '        for role in []:\n            try:\n                self.llm_for(role)',
  ["tests/config/test_schema_app.py::test_역할_덮어쓰기의_모르는_키와_모르는_역할은_막는다"]),
 ("describe가 실효 상한을 안 찍는다", SL,
  '        limits = (f" · 상한 {self.timeout_s:g}s · 재시도 {self.max_retries}"', '        limits = ("" + ""',
  ["tests/config/test_schema_llm.py::test_토큰_상한과_스트리밍은_config이고_설명에_실효값이_보인다"]),
 ("스트리밍 조각을 모으지 않는다", LCM,
  '                    parts.append(str(getattr(chunk, "content", "") or ""))', '                    pass',
  ["tests/infrastructure/test_llm_adapters.py::test_스트리밍이면_조각을_모아_한_답으로_주고_첫_토큰_시각을_적는다"]),
 ("첫 토큰 시각을 안 적는다", LCM,
  '                    if first is None:\n                        first = round(self._ticker() - started, 3)',
  '                    if False:\n                        first = round(self._ticker() - started, 3)',
  ["tests/infrastructure/test_llm_adapters.py::test_스트리밍이면_조각을_모아_한_답으로_주고_첫_토큰_시각을_적는다"]),
 ("chat_model이 토큰 상한을 안 보낸다", LCM,
  '            if self._cfg.max_tokens is not None:\n                extra["max_tokens"] = self._cfg.max_tokens',
  '            if False:\n                extra["max_tokens"] = self._cfg.max_tokens',
  ["tests/infrastructure/test_llm_adapters.py::test_토큰_상한이_요청에_실린다"]),
 ("http가 토큰 상한을 안 보낸다", LHT,
  '        if self._cfg.max_tokens is not None:\n            body["max_tokens"] = self._cfg.max_tokens',
  '        if False:\n            body["max_tokens"] = self._cfg.max_tokens',
  ["tests/infrastructure/test_llm_adapters.py::test_토큰_상한이_요청에_실린다"]),
 ("판정 턴이 액션 LLM에게 간다", LD,
  '        got = await ask_json(conclude_llm or llm, prompt, ConcludeReply, on_exchange=_hook("conclude", state),\n                             schema=conclude_schema([e.id for e in state.evidence]))',
  '        got = await ask_json(llm, prompt, ConcludeReply, on_exchange=_hook("conclude", state),\n                             schema=conclude_schema([e.id for e in state.evidence]))',
  ["tests/application/test_lead.py::test_판정_턴은_다른_LLM을_쓸_수_있다", "tests/application/test_lead.py::test_CLI가_역할별_LLM을_따로_꽂는다"]),
 ("investigate가 판정 LLM을 안 꽂는다", MN,
  '                flow_graph=flow_graph, code_index=code.has_index() if code else False,\n                conclude_llm=conclude_llm,',
  '                flow_graph=flow_graph, code_index=code.has_index() if code else False,\n                conclude_llm=None,',
  ["tests/application/test_lead.py::test_CLI가_역할별_LLM을_따로_꽂는다"]),
 ("llm describe가 역할을 안 찍는다", MN,
  '        if cfg is not base:\n            print(f"  역할 {role}: {cfg.describe()}")',
  '        if False:\n            print(f"  역할 {role}: {cfg.describe()}")',
  ["tests/test_cli.py::test_llm_describe는_역할별_실효값을_찍고_ask는_역할을_고른다"]),
]

# ── 12a-R2-2a — 엔진 P0: llm_error 뒤 판정 1회·사실 서술·미실행·중복 사유·열린 질문 ──
VT = "tests/application/test_verdict.py"
CASES += [
 ("llm_error 뒤 판정이 와도 degraded로 찍는다", ND,
  '            if reply.get("verdict") is not None:\n                return {"verdict": sanitize_verdict(resolve_task_citations(',
  '            if False:\n                return {"verdict": sanitize_verdict(resolve_task_citations(',
  [f"{VT}::test_llm_error여도_증거가_있으면_판정을_한_번_묻는다"]),
 ("증거가 없어도 죽은 리드 뒤에 판정을 묻는다", ND,
  '        if not state.evidence:\n            why = (', '        if False:\n            why = (',
  [f"{VT}::test_증거가_없으면_죽은_리드_뒤에_판정을_묻지_않는다"]),
 ("degraded 서술이 읽기 수를 안 센다", ND,
  '    return (f"조사 중단 — {why}. {state.round}라운드 · 읽기 {len(ran)}회(성공 {good}) · "',
  '    return (f"조사 중단 — {why}. {state.round}라운드 · 읽기 0회(성공 {good}) · "',
  [f"{VT}::test_llm_error여도_증거가_있으면_판정을_한_번_묻는다"]),
 ("미실행 태스크를 안 센다", ROOT / "src/application/diagnose.py",
  '    if unrun:\n        lines.append(f"  미실행', '    if False:\n        lines.append(f"  미실행',
  ["tests/application/test_diagnose.py::test_끝까지_안_돈_태스크를_미실행으로_센다"]),
 ("중복 거부 사유에 증거 id를 안 적는다", ND,
  '            where = (evidence_of or {}).get(query) or []',
  '            where = []',
  ["tests/application/test_nodes.py::test_중복_질의_거부_사유에_기존_증거_id가_있다"]),
 ("열린 질문이 잘린 증거를 안 적는다", B,
  '    if cut:\n        lines.append(f"- 잘린 증거', '    if False:\n        lines.append(f"- 잘린 증거',
  ["tests/application/test_briefing.py::test_열린_질문_블록은_잘린_증거_실패한_읽기_거부된_중복을_모은다"]),
 ("열린 질문이 실패한 읽기를 안 적는다", B,
  '    if failed:\n        lines.append(f"- 실패한 읽기', '    if False:\n        lines.append(f"- 실패한 읽기',
  ["tests/application/test_briefing.py::test_열린_질문_블록은_잘린_증거_실패한_읽기_거부된_중복을_모은다"]),
 ("열린 질문이 거부된 중복을 안 적는다", B,
  '    if dup:\n        found = sorted(', '    if False:\n        found = sorted(',
  ["tests/application/test_briefing.py::test_열린_질문_블록은_잘린_증거_실패한_읽기_거부된_중복을_모은다"]),
 ("integrate 재료에 열린 질문이 없다", B,
  '            "rejected": rejected_block(state),\n            "open": open_questions_block(state),',
  '            "rejected": rejected_block(state),',
  ["tests/application/test_briefing.py::test_열린_질문은_integrate와_conclude_프롬프트에_자리가_있다"]),
]

# ── 12a-R2-2b-1 — 도구: 골라서 전부(jsonpath·redis path·code.read 범위·code.config key·grep 코드 줄 먼저·예시 하나) ──
JP = ROOT / "src/domain/jsonpath.py"
AC = ROOT / "src/domain/actions.py"
RR = ROOT / "src/infrastructure/redis_reader.py"
ST = ROOT / "src/infrastructure/stubs.py"
IT = ROOT / "config/prompts/investigate-integrate.md"
JPT = "tests/domain/test_jsonpath.py"
DCT2 = "tests/infrastructure/test_deployed_code.py"
NARROW_T = "tests/domain/test_actions.py::test_범위_경로_키_인자는_선택이다"
CASES += [
 ("jsonpath가 없는 키에서 있는 키를 안 말한다", JP,
  '                return False, f"{where}에 {key!r}가 없다 — 있는 키: {_keys(cur)}"',
  '                return False, f"{where}에 {key!r}가 없다"',
  [f"{JPT}::test_없는_자리는_있는_것을_알려_주며_실패한다"]),
 ("jsonpath가 JSON 문자열을 안 푼다", JP,
  "    if isinstance(value, str):\n        try:\n            value = json.loads(value)",
  "    if False:\n        try:\n            value = json.loads(value)",
  [f"{JPT}::test_JSON_문자열이면_먼저_푼다"]),
 ("jsonpath가 목록 범위를 안 본다", JP,
  "            if n >= len(cur):", "            if False:",
  [f"{JPT}::test_없는_자리는_있는_것을_알려_주며_실패한다"]),
 ("stub redis가 path를 무시한다", ST,
  '        if path is None:\n            return ProbeResult.succeeded({"type": "string", "value": found}',
  '        if True:\n            return ProbeResult.succeeded({"type": "string", "value": found}',
  ["tests/infrastructure/test_stubs.py::test_stub_redis_get은_JSON_경로로_고른_부분만_준다"]),
 ("실제 redis가 path를 무시한다", RR,
  '            if path is None:\n                return ProbeResult.succeeded({"type": kind, "value": data},',
  '            if True:\n                return ProbeResult.succeeded({"type": kind, "value": data},',
  ["tests/infrastructure/test_redis_reader.py::test_path를_주면_JSON_값_안의_그_자리만_준다"]),
 ("redis.get에 path가 등재돼 있지 않다", AC,
  '("redis", "get",           ("key",),                ("path",)),',
  '("redis", "get",           ("key",),                ()),',
  [NARROW_T]),
 ("좁힘 판정이 필수 인자 이름도 센다", AC,
  "    return bool(spec and NARROWING_ARGS & set(spec[3]) & set(params))",
  "    return bool(spec and NARROWING_ARGS & set(params))",
  [NARROW_T]),
 ("좁힌 읽기도 증거 한 건 예산에서 자른다", RP,
  "        body, ours = detail(result.data, limit=(self._narrowed_chars if narrowed(task.action, task.params)",
  "        body, ours = detail(result.data, limit=(self._detail_chars if narrowed(task.action, task.params)",
  ["tests/application/test_runner_probe.py::test_경로로_고른_redis_값은_예산에_안_잘린다"]),
 ("code.read가 범위를 무시한다", D,
  "        picked = lines[start - 1:start - 1 + count]", "        picked = lines[:count]",
  [f"{DCT2}::test_code_read는_범위를_주면_그_범위를_전부_준다"]),
 ("code.read가 파일 끝 너머 offset을 오류로 안 본다", D,
  "        if start > len(lines):", "        if False:",
  [f"{DCT2}::test_code_read는_범위를_주면_그_범위를_전부_준다"]),
 ("code.read가 offset 0을 거르지 않는다", D,
  "        if isinstance(value, bool) or not isinstance(value, int) or value < floor:",
  "        if isinstance(value, bool) or not isinstance(value, int):",
  [f"{DCT2}::test_code_read는_범위를_주면_그_범위를_전부_준다"]),
 ("code.config가 key를 무시한다", D,
  "        if key:\n            ok, picked = select(merged, key)", "        if False:\n            ok, picked = select(merged, key)",
  [f"{DCT2}::test_code_config는_key로_좁히고_크면_키_지도를_준다"]),
 ("code.config가 큰 덤프를 그대로 싣는다", D,
  "        elif len(json.dumps(merged, ensure_ascii=False)) > _CONFIG_INLINE_CHARS:", "        elif False:",
  [f"{DCT2}::test_code_config는_key로_좁히고_크면_키_지도를_준다"]),
 ("키 지도가 큰 부채꼴 안으로 내려간다", D,
  "            if isinstance(v, dict) and left > 1 and 0 < len(v) <= _MAP_FANOUT:",
  "            if isinstance(v, dict) and left > 1 and 0 < len(v):",
  [f"{DCT2}::test_400줄이_넘는_층도_통째로_읽는다"]),
 ("grep이 문서 줄을 뒤로 안 보낸다", D,
  "        (docs if path.lower().endswith(_DOC_SUFFIXES) else code).append(line)", "        code.append(line)",
  [f"{DCT2}::test_code_grep은_코드_줄을_먼저_문서_줄을_뒤에_둔다"]),
 ("grep을 리더 기본 상한으로 받는다", D,
  "                                          max_lines=_GREP_RAW_LINES, max_chars=_GREP_RAW_CHARS)",
  "                                          )",
  [f"{DCT2}::test_code_grep은_코드_줄을_먼저_문서_줄을_뒤에_둔다"]),
 ("integrate 예시가 읽기를 둘 보여 준다", B,
  "        shapes = (_available(site_config, fresh, 1, services)\n                  or _available(site_config, _named_reads(services), 1, services))",
  "        shapes = (_available(site_config, fresh, 2, services)\n                  or _available(site_config, _named_reads(services), 2, services))",
  ["tests/application/test_briefing.py::test_integrate_예시는_사다리_수와_읽기_하나뿐이다"]),
 ("예시 회전이 좁힐 수 있는 것을 먼저 둔다", B,
  "        fresh = unused + again", "        fresh = again + unused",
  ["tests/application/test_briefing.py::test_예시_회전에_컨슈머_lag_읽기가_있다"]),
 ("integrate 규칙에 좁혀 읽기 줄이 없다", IT,
  "- **큰 것은 잘라 보지 말고 골라서 전부 봐라.**", "- **큰 것은 잘 봐라.**",
  ["tests/application/test_briefing.py::test_좁혀_읽기_규칙이_integrate_프롬프트에_있다"]),
]

# ── 12a-R2-2b-2 — 증거 모양: 대상 행 먼저·항목당 한 줄·찾은 이름·선언됐는데 없는 키·끝점 줄 고정·이름 순서 ──
FC = ROOT / "src/application/facts.py"
LC = ROOT / "tools/local_case.py"
RPT = "tests/application/test_runner_probe.py"
GT = "tests/application/test_graph.py"
FT2 = "tests/knowledge/test_flow.py"
CASES += [
 ("대상 행을 앞에 안 둔다", RP,
  "        hits = [i for i, text in enumerate(texts) if focus and all(value in text for value in focus)]",
  "        hits = []",
  [f"{RPT}::test_대상_값이_든_행을_앞에_통째로_두고_나머지는_한_줄씩"]),
 ("target의 식별 값을 안 푼다", RP,
  '    return tuple(part for part in target.split("/") if len(part) >= 2)', "    return ()",
  [f"{RPT}::test_대상_값이_든_행을_앞에_통째로_두고_나머지는_한_줄씩"]),
 ("dict 안의 문서 목록을 한 줄로 눕힌다", RP,
  "        if _doc_list(value):", "        if False:",
  [f"{RPT}::test_rest_응답의_response_목록은_항목당_한_줄이다"]),
 ("발견 읽기의 이름을 안 남긴다", RP,
  "                           found=_found(task.action, result.data))", "                           found=[])",
  [f"{RPT}::test_발견_읽기는_찾은_이름을_outcome에_싣는다"]),
 ("잘린 scan으로도 없다고 한다", FC,
  "            or not outcome.evidence[0].complete or not declared.get(kind)):", "            or not declared.get(kind)):",
  [f"{GT}::test_패턴이_안_덮는_키와_잘린_scan은_없다고_하지_않는다"]),
 ("패턴이 안 덮는 키도 없다고 한다", FC,
  "    return head.startswith(prefix) or prefix.startswith(head)", "    return True",
  [f"{GT}::test_패턴이_안_덮는_키와_잘린_scan은_없다고_하지_않는다"]),
 ("템플릿 키를 앞부분으로 안 맞춘다", FC,
  "        return any(name.startswith(head) for name in found)", "        return False",
  [f"{GT}::test_완전한_scan에_선언된_키가_없으면_사실로_남긴다"]),
 ("사실을 State에 안 남긴다", ND,
  '        return {"plan_tasks": [done], "evidence": list(outcome.evidence), "facts": facts}',
  '        return {"plan_tasks": [done], "evidence": list(outcome.evidence)}',
  [f"{GT}::test_완전한_scan에_선언된_키가_없으면_사실로_남긴다"]),
 ("사실을 태스크 요약에 안 붙인다", ND,
  '            "result_summary": " · ".join([outcome.summary, *facts]) if facts else (outcome.summary or None),',
  '            "result_summary": outcome.summary or None,',
  [f"{GT}::test_완전한_scan에_선언된_키가_없으면_사실로_남긴다"]),
 ("끝점 씨앗 줄을 예산 안에 둔다", FLW,
  '                (pinned if by_id[sid]["type"] == "endpoint" else lines).append(line_for(sid))',
  "                lines.append(line_for(sid))",
  [f"{FT2}::test_흐름_텍스트는_끝점_씨앗_줄을_맨_앞에_두고_예산에_센다"]),
 ("이름을 알파벳순으로만 둔다", FLW,
  "        names = sorted(names, key=lambda n: (0 if _preferred(n, prefer) else 1, n))", "        names = sorted(names)",
  [f"{FT2}::test_이름_목록은_prefer_단어가_든_것이_먼저다"]),
 ("끝점이 읽는 키가 있어도 전부를 준다", FLW,
  "        if keys:\n            return tuple(keys)", "        if False:\n            return tuple(keys)",
  [f"{FT2}::test_선언된_키는_끝점이_읽는_것_없으면_config의_전부다"]),
 ("끝점을 모르면 선언된 키를 안 준다", FLW,
  '    return tuple(sorted({n["label"] for n in graph.get("nodes", []) if n.get("type") == "rediskey"}))', "    return ()",
  [f"{FT2}::test_선언된_키는_끝점이_읽는_것_없으면_config의_전부다"]),
 ("열린 질문에 사실이 없다", B,
  '        lines.append(f"- {fact}")\n    cut = [', "        pass\n    cut = [",
  ["tests/application/test_briefing.py::test_열린_질문에_코드가_남긴_사실이_실린다"]),
 ("같은 이름의 사실을 두 번 싣는다", B,
  "        if names in seen:\n            continue", "        if False:\n            continue",
  ["tests/application/test_briefing.py::test_열린_질문에_코드가_남긴_사실이_실린다"]),
 ("흐름 블록이 케이스 단어를 안 넘긴다", B,
  "                               texts=(origin_line(state.case, site_config) or \"\",), prefer=((target.key,) if target.key else ())),\n            \"example\"",
  "                               texts=(origin_line(state.case, site_config) or \"\",)),\n            \"example\"",
  ["tests/application/test_briefing.py::test_케이스_블록이_입구_노드가_고른_대상_키를_근거와_함께_말하고_흐름_줄은_그_키를_앞세운다"]),
 ("cache-missing 변형이 캐시 키를 만든다", LC,
  '            **({} if variant == "cache-missing" else', '            **({} if False else',
  ["tests/test_local_case.py::test_cache_missing은_캐시_키가_아예_없고_배지는_0이다"]),
]

# ── 12a-R2-2c — 운영: LLM 클라이언트 닫기·종료 소음 거름망 ──
LCM2 = ROOT / "src/infrastructure/llm_chat_model.py"
CASES += [
 ("chat_model이 httpx 클라이언트를 안 닫는다", LCM2,
  '                await client.aclose() if hasattr(client, "aclose") else client.close()', "                continue",
  ["tests/infrastructure/test_llm_adapters.py::test_close는_chat_model의_httpx_클라이언트를_닫는다"]),
 ("조사가 끝나도 LLM을 안 닫는다", MN,
  "            await close_peers()\n            await _close_llms(llm, conclude_llm)", "            await close_peers()",
  ["tests/application/test_lead.py::test_CLI가_역할별_LLM을_따로_꽂는다"]),
 ("거름망이 태스크 예외까지 삼킨다", MN,
  "    if transport_level and quiet:", "    if quiet:",
  ["tests/test_cli.py::test_종료_소음_처리기는_transport의_끊김만_거른다"]),
 ("unraisable 거름망이 다른 객체의 것도 삼킨다", MN,
  '        if "_ProactorBasePipeTransport" in where and (', "        if (",
  ["tests/test_cli.py::test_unraisable_거름망은_proactor_transport의_닫힌_루프만_삼킨다"]),
 ("_run이 거름망을 안 단다", MN,
  "        asyncio.get_running_loop().set_exception_handler(_shutdown_noise_handler)", "        pass",
  ["tests/test_cli.py::test_run은_루프에_종료_소음_처리기를_단다"]),
]

# ── 12a-R2-3 ① — llm check 한 번만 닫기 · 사실 머리줄 · kafka tail 루프 ──
KI = ROOT / "src/infrastructure/kafka_inspector.py"
CASES += [
 ("llm check가 질문마다 닫는다", MN,
  "                reply = await llm.ask(prompt)\n                reported = reported or reply.reported_model",
  "                reply = await llm.ask(prompt)\n                await _close_llms(llm)\n                reported = reported or reply.reported_model",
  ["tests/test_cli.py::test_llm_check는_끝에서_한_번만_닫는다"]),
 ("LLM 오류 머리줄이 판정을 안 적는다", DG,
  '        verdict = f"판정 {state.verdict.verdict_type}" if state.verdict is not None else "판정 없음"\n        return head + f"조사 중단(llm_error) · {verdict}"',
  '        return head + "**이 조사는 안 돌았다**"',
  ["tests/application/test_diagnose.py::test_LLM_오류_머리줄은_판정_유무를_사실대로_적는다"]),
 ("kafka tail이 getmany를 한 번만 부른다", KI,
  "                records.extend(got)", "                records.extend(got)\n                break",
  ["tests/infrastructure/test_kafka_inspector.py::test_tail은_limit을_채울_때까지_getmany를_돈다"]),
]

# ── 12a-R2-3 ② — 429 대기·호출 간격·트레이스의 대기 초 ──
PC = ROOT / "src/infrastructure/llm_pacing.py"
LH = ROOT / "src/infrastructure/llm_http.py"
PCT = "tests/infrastructure/test_llm_pacing.py"
LAT = "tests/infrastructure/test_llm_adapters.py"
CASES += [
 ("epoch 밀리초를 초로 읽는다", PC,
  "        seconds = raw / 1000.0 if raw > 1e11 else float(raw)", "        seconds = float(raw)",
  [f"{PCT}::test_nextAccessTime을_여러_모양으로_읽는다"]),
 ("naive 시각에 시간대를 안 붙인다", PC,
  "        if when.tzinfo is None:\n            when = when.replace(tzinfo=timezone.utc if named_utc else tz)", "        if False:\n            when = when.replace(tzinfo=timezone.utc if named_utc else tz)",
  [f"{PCT}::test_nextAccessTime을_여러_모양으로_읽는다"]),
 ("429 대기를 상한으로 안 자른다", PC,
  "    return min(max(0.0, wait), cap)", "    return max(0.0, wait)",
  [f"{LAT}::test_시각이_없으면_Retry_After나_기본값을_상한_안에서_기다린다"]),
 ("pacer가 간격을 안 기다린다", PC,
  "            if remaining > 0:\n                await sleep(remaining)", "            if False:\n                await sleep(remaining)",
  [f"{PCT}::test_pacer는_게이트웨이_단위로_최소_간격을_지킨다"]),
 ("끝 슬래시만 다른 게이트웨이를 둘로 센다", PC,
  '    key = (base_url or "").rstrip("/")', '    key = base_url or ""',
  [f"{PCT}::test_pacer는_게이트웨이_단위로_최소_간격을_지킨다"]),
 ("http 어댑터가 429 뒤 안 기다린다", LH,
  "            if quota is None or attempt:", "            if True:",
  [f"{LAT}::test_429면_nextAccessTime까지_기다렸다_한_번_다시_묻는다"]),
 ("chat_model 어댑터가 429 뒤 안 기다린다", LCM2,
  "            if quota is None or attempt:", "            if True:",
  [f"{LAT}::test_429면_nextAccessTime까지_기다렸다_한_번_다시_묻는다"]),
 ("chat_model이 429 예외를 못 알아본다", LCM2,
  '    if getattr(exc, "status_code", None) != 429:\n        return None', "    if True:\n        return None",
  [f"{LAT}::test_429면_nextAccessTime까지_기다렸다_한_번_다시_묻는다"]),
 ("리드가 대기 초를 트레이스에 안 넘긴다", LD,
  "            waited = reply.waited_s or None", "            waited = None",
  ["tests/application/test_lead.py::test_트레이스가_시도마다_날것을_건넨다"]),
 ("트레이스 파일이 대기 초를 안 적는다", MN,
  '        took += f"대기: {waited_s:.1f}초(429{\'·\' + wait_source if wait_source else \'\'})\\n" if waited_s else ""', '        took += ""',
  ["tests/test_cli.py::test_트레이스가_429_대기_초를_적는다"]),
 ("요약 머리줄에 대기가 없다", TD,
  '           + (f" · 대기 {waited}초" if waited else "")', "",
  ["tests/application/test_trace_digest.py::test_요약_머리줄과_끝줄에_429_대기가_붙는다"]),
 ("요약 끝줄에 429 합계가 없다", TD,
  "    if waits:", "    if False:",
  ["tests/application/test_trace_digest.py::test_요약_머리줄과_끝줄에_429_대기가_붙는다"]),
 ("음수 간격을 받는다", ROOT / "src/config/schema_llm.py",
  '        if v < 0:\n            raise ValueError(f"min_interval_s는 0 이상 — {v}")', '        if False:\n            raise ValueError(f"min_interval_s는 0 이상 — {v}")',
  ["tests/config/test_schema_llm.py::test_호출_간격과_429_대기_상한은_음수가_아니고_describe에_보인다"]),
]

# ── 12a-R2-3 ③ — 답 스키마를 response_format으로 ──
LLS = ROOT / "src/domain/llm_schema.py"
LFM = ROOT / "src/infrastructure/llm_format.py"
LLST = "tests/domain/test_llm_schema.py"
FMT_T = "tests/infrastructure/test_llm_adapters.py::test_스키마를_주면_response_format으로_나가고_닫힌_것만_strict다"
CASES += [
 ("선택 속성이 남아도 닫힌 것으로 본다", LLS,
  '            if set(schema.get("required", ())) != set(props):', "            if False:",
  [f"{LLST}::test_닫힌_스키마만_strict로_보낼_수_있다"]),
 ("strictify가 전부를 required로 안 만든다", LLS,
  '                node["required"] = list(node["properties"])', "                pass",
  [f"{LLST}::test_strictify는_전부_required로_닫고_default를_지우고_null은_남긴다"]),
 ("strictify가 default를 안 지운다", LLS,
  '            node.pop("default", None)', "            pass",
  [f"{LLST}::test_strictify는_전부_required로_닫고_default를_지우고_null은_남긴다"]),
 ("json_object 설정을 무시한다", LFM,
  '    if mode == "json_object":\n        return {"type": "json_object"}', '    if False:\n        return {"type": "json_object"}',
  [FMT_T]),
 ("닫힌 스키마도 strict로 안 보낸다", LFM,
  '"strict": is_closed(schema)}}', '"strict": False}}',
  [FMT_T]),
 ("http 어댑터가 response_format을 안 보낸다", LH,
  '        body.update(request_fields(self._cfg.response_format, schema))', '        body.update({})',
  [FMT_T]),
 ("chat_model 어댑터가 response_format을 안 보낸다", LCM2,
  '        extra = request_fields(self._cfg.response_format, schema)', "        extra = {}",
  [FMT_T]),
 ("리드가 스키마를 어댑터에 안 넘긴다", LD,
  '            reply = await (llm.ask(asked, schema=use_schema, brief=True) if briefed else llm.ask(asked, schema=use_schema))', '            reply = await (llm.ask(asked, brief=True) if briefed else llm.ask(asked))',
  ["tests/application/test_lead.py::test_ask_json은_답_스키마를_어댑터에_넘긴다"]),
 ("판정 스키마를 안 닫는다", LD,
  "    schema = strictify(model.model_json_schema())", "    schema = model.model_json_schema()",
  ["tests/application/test_lead.py::test_답_스키마는_턴마다_모양이_다르고_판정만_닫힌다"]),
 ("response_format 기본이 none이다", ROOT / "src/config/schema_llm.py",
  '    response_format: Literal["json_schema", "json_object", "none", "tools"] = "json_schema"',
  '    response_format: Literal["json_schema", "json_object", "none", "tools"] = "none"',
  ["tests/config/test_schema_llm.py::test_response_format은_셋_중_하나이고_describe에_보인다"]),
]

# ── 12a-R2-3 ④ — stream 기본 켬 ──
CASES += [
 ("stream 기본값이 chat_model에서도 꺼져 있다", ROOT / "src/config/schema_llm.py",
  '            self.stream = self.adapter == "chat_model"', "            self.stream = False",
  ["tests/config/test_schema_llm.py::test_stream_기본값은_chat_model이면_켬_http면_끔이고_명시가_이긴다"]),
]

# ── 12a-R2-3 ⑤ — 프롬프트 상한 ──
CASES += [
 ("프롬프트 상한을 넘어도 증거를 안 접는다", LD,
  "    while len(prompt) > cap and budget > _EVIDENCE_FLOOR:", "    while False:",
  ["tests/application/test_lead.py::test_프롬프트_상한을_넘으면_오래된_증거부터_접고_최신은_통째로_남는다"]),
 ("증거 바닥 뒤에도 태스크를 안 접는다", LD,
  "    if len(prompt) > cap:\n        prompt = render(budget, True)", "    if False:\n        prompt = render(budget, True)",
  ["tests/application/test_lead.py::test_증거를_바닥까지_접어도_넘으면_끝난_태스크_줄을_접는다"]),
 ("integrate가 상한을 안 넘긴다", LD,
  '        prompt, _ = fit_prompt(render, cap=(prompt_caps or {}).get("integrate"), budget=evidence_budget)',
  "        prompt, _ = fit_prompt(render, cap=None, budget=evidence_budget)",
  ["tests/application/test_lead.py::test_프롬프트_상한을_넘으면_오래된_증거부터_접고_최신은_통째로_남는다"]),
 ("태스크 접기가 끝난 것을 안 줄인다", B,
  '        if fold and task.status in ("ok", "error"):', "        if False:",
  ["tests/application/test_briefing.py::test_태스크_블록을_접으면_끝난_것만_짧아지고_대기는_그대로다"]),
 ("프롬프트 상한 기본값이 다르다", SAP,
  "    integrate_prompt_chars: int = Field(default=8000, ge=2000)", "    integrate_prompt_chars: int = Field(default=80000, ge=2000)",
  ["tests/config/test_schema_app.py::test_프롬프트_상한은_integrate_8000_conclude_10000이고_2000_아래는_막는다"]),
]

# ── 12a-R2-3 ⑥ — verify component는 서비스만 · integrate 규칙 두 줄 ──
VT2 = "tests/application/test_verdict.py::test_verify_노드의_component는_토폴로지_서비스여야_하고_external만_증거의_이름을_허용한다"
CASES += [
 ("증거에 나온 키 이름을 원인으로 통과시킨다", ND,
  '        if deps.components and verdict.verdict_type != "external":', "        if False:",
  [VT2]),
 ("external 판정에도 서비스만 허용한다", ND,
  '        if deps.components and verdict.verdict_type != "external":', '        if deps.components and verdict.verdict_type != "__none__":',
  [VT2]),
 ("빈 값의 다음 홉 규칙이 없다", IT,
  "- **값이 비었으면**(빈 배열·0건) 다음 홉은", "- 값이 차 있으면 다음 홉은",
  ["tests/application/test_briefing.py::test_integrate_규칙에_빈_값의_다음_홉과_인자_규칙이_있다"]),
 ("인자 규칙이 없다", IT,
  "- **인자는 그 읽기의 것만.**", "- **인자.**",
  ["tests/application/test_briefing.py::test_integrate_규칙에_빈_값의_다음_홉과_인자_규칙이_있다"]),
]

# ── 12a-R2-4 ① — 10054는 콜백 실패로도 온다 ──
CASES += [
 ("거름망이 proactor 콜백 실패를 못 알아본다", MN,
  '    transport_level = transport_level or _callback_name(context.get("handle")).endswith(',
  '    transport_level = transport_level or False and _callback_name(context.get("handle")).endswith(',
  ["tests/test_cli.py::test_종료_소음_처리기는_proactor의_connection_lost_콜백_실패도_거른다"]),
 ("거름망이 아무 콜백의 connection_lost나 삼킨다", MN,
  '        "_ProactorBasePipeTransport._call_connection_lost")', '        "_call_connection_lost")',
  ["tests/test_cli.py::test_종료_소음_처리기는_proactor의_connection_lost_콜백_실패도_거른다"]),
]

# ── 12a-R2-4 ② — 429 시각 형식·원문 본문·대기 근거 ──
PCT2 = "tests/infrastructure/test_llm_pacing.py"
CASES += [
 ("월 약어를 숫자로 안 바꾼다", PC,
  "    if match and match.group(2).lower() in _MONTHS:", "    if False:",
  [f"{PCT2}::test_사내_게이트웨이의_월_약어_시각을_읽는다"]),
 ("끝의 UTC를 안 뗀다", PC,
  '    text = _ZONE_NAME.sub("", text)', "    pass",
  [f"{PCT2}::test_사내_게이트웨이의_월_약어_시각을_읽는다"]),
 ("오프셋 없는 UTC를 로컬 시간대로 본다", PC,
  "        when = when.replace(tzinfo=timezone.utc if named_utc else tz)", "        when = when.replace(tzinfo=tz)",
  [f"{PCT2}::test_사내_게이트웨이의_월_약어_시각을_읽는다"]),
 ("대기 근거를 안 준다", PC,
  '        wait, source = _RATE_FALLBACK_S, "기본값"', '        wait, source = _RATE_FALLBACK_S, "nextAccessTime"',
  [f"{PCT2}::test_quota_wait는_기다린_근거를_같이_준다"]),
 ("chat_model이 429 원문 본문을 안 본다", LCM2,
  '    return {"sdk": getattr(exc, "body", None), "raw": raw}, getattr(response, "headers", None)',
  '    return {"sdk": getattr(exc, "body", None)}, getattr(response, "headers", None)',
  ["tests/infrastructure/test_llm_adapters.py::test_error_옆에_있는_nextAccessTime도_원문에서_찾는다"]),
 ("트레이스 대기 줄에 근거가 없다", MN,
  "        took += f\"대기: {waited_s:.1f}초(429{'·' + wait_source if wait_source else ''})\\n\" if waited_s else \"\"",
  "        took += f\"대기: {waited_s:.1f}초(429)\\n\" if waited_s else \"\"",
  ["tests/test_cli.py::test_트레이스_대기_줄에_근거가_붙는다"]),
 ("요약 끝줄에 근거별 횟수가 없다", TD,
  '        why = " · 근거 " + " · ".join(f"{k} {v}" for k, v in sorted(sources.items())) if sources else ""',
  '        why = ""',
  ["tests/application/test_trace_digest.py::test_요약_끝줄에_429_대기_근거별_횟수가_붙는다"]),
]

# ── 12a-R2-4 ③ — kafka tail은 빈 배치 한 번에 멈추지 않는다 ──
KIT = "tests/infrastructure/test_kafka_inspector.py"
CASES += [
 ("kafka tail이 첫 빈 배치에 멈춘다", KI,
  "                    if empties >= EMPTY_POLLS:\n                        break", "                    if True:\n                        break",
  [f"{KIT}::test_tail은_첫_배치가_비어도_멈추지_않는다"]),
 ("kafka tail이 빈 배치가 이어져도 안 멈춘다", KI,
  "                    if empties >= EMPTY_POLLS:\n                        break", "                    if False:\n                        break",
  [f"{KIT}::test_tail은_빈_배치가_연속_세_번이면_멈추고_모자란다고_적는다"]),
 ("kafka tail이 받은 뒤 빈 횟수를 안 지운다", KI,
  "                empties = 0\n                records.extend(got)", "                records.extend(got)",
  [f"{KIT}::test_tail은_받는_사이사이_빈_배치는_연속으로_세지_않는다"]),
]

# ── 12a-R2-4 ④ — 판정 역할의 기본 형식 none · 깨진 답의 재시도는 스키마 없이 ──
ROLE_RF = "tests/config/test_schema_app.py::test_판정_역할은_따로_안_적으면_response_format이_none이다"
CASES += [
 ("판정 역할도 기본 형식이 json_schema다", SAP,
  '_ROLE_DEFAULTS: dict[str, dict] = {"conclude": {"response_format": "none", "stream_idle_s": 170.0}}', '_ROLE_DEFAULTS: dict[str, dict] = {"conclude": {"stream_idle_s": 170.0}}',
  [ROLE_RF]),
 ("역할 기본값이 덮어쓰기를 이긴다", SAP,
  "        merged = _merged(_merged(base, _ROLE_DEFAULTS.get(role, {})), getattr(self.llm_roles, role))",
  "        merged = _merged(_merged(base, getattr(self.llm_roles, role)), _ROLE_DEFAULTS.get(role, {}))",
  [ROLE_RF]),
 ("바뀌는 게 없어도 새 설정 객체를 만든다", SAP,
  "        if merged == base:\n            return self.llm", "        if False:\n            return self.llm",
  [ROLE_RF]),
 ("깨진 답의 재시도에도 스키마를 건다", LD,
  "            use_schema = None", "            pass",
  ["tests/application/test_lead.py::test_스키마를_건_답이_깨지면_재시도는_스키마_없이_묻는다"]),
 ("호출 실패의 재시도는 스키마를 뗀다", LD,
  "                await asyncio.sleep(_pause(kind, budget[\"connection\"]))\n                asked = brief_prompt(prompt) if briefed else prompt",
  "                await asyncio.sleep(_pause(kind, budget[\"connection\"]))\n                asked = brief_prompt(prompt) if briefed else prompt\n                use_schema = None",
  ["tests/application/test_lead.py::test_호출이_실패한_재시도는_스키마를_그대로_건다"]),
]

# ── 12a-R2-4 ⑤ — 고정부 줄이기 ──
BT5 = "tests/application/test_briefing.py"
CASES += [
 ("서비스 설명을 통째로 싣는다", B,
  "        briefs = {name: _role_brief(roles[name]) for name in services if roles.get(name)}",
  "        briefs = {name: roles[name] for name in services if roles.get(name)}",
  [f"{BT5}::test_읽기_목록의_서비스_설명은_첫_구절_40자까지다"]),
 ("잘린 설명이라고 안 적는다", B,
  '                                + (" — 설명 전문은 code.services" if clipped else "") + ")")',
  '                                + ")")',
  [f"{BT5}::test_읽기_목록의_서비스_설명은_첫_구절_40자까지다"]),
 ("조건부 규칙 줄을 안 뺀다", LD,
  "            dropping = fields.get(mark.group(1), \"\").strip() in _EMPTY_BLOCK",
  "            dropping = False",
  [f"{BT5}::test_fill의_조건부_줄은_이어지는_들여쓴_줄까지_같이_빠진다", f"{BT5}::test_해당_없는_규칙_줄은_프롬프트에서_빠진다"]),
 ("조건부 규칙의 이어지는 줄을 남긴다", LD,
  '        if dropping and line.startswith("  "):\n            continue', '        if False:\n            continue',
  [f"{BT5}::test_fill의_조건부_줄은_이어지는_들여쓴_줄까지_같이_빠진다"]),
 ("integrate 템플릿에 조건부 표지가 없다", IT,
  "- {?open}`<열린 질문>`은 아직 모르는 것이다", "- `<열린 질문>`은 아직 모르는 것이다",
  [f"{BT5}::test_해당_없는_규칙_줄은_프롬프트에서_빠진다"]),
 ("끝점 줄을 흐름 예산에 안 센다", FLW,
  "    out, used = [], sum(len(line) + 1 for line in pinned)", "    out, used = [], 0",
  ["tests/knowledge/test_flow.py::test_흐름_텍스트는_끝점_씨앗_줄을_맨_앞에_두고_예산에_센다"]),
 ("증거 바닥이 4K보다 낮다", LD,
  "_EVIDENCE_FLOOR = 4000", "_EVIDENCE_FLOOR = 1500",
  ["tests/application/test_lead.py::test_증거는_4K_밑으로_깎지_않고_그래도_넘으면_태스크를_접고_보낸다"]),
 ("요약이 고정부를 안 쪼갠다", TD,
  '             "읽기 목록": len(_block(prompt, "부를 수 있는 읽기")),', "",
  ["tests/application/test_trace_digest.py::test_요약_머리줄은_고정부를_읽기_목록_흐름_케이스_열린_질문으로_쪼갠다"]),
]

# ── 12a-R2-4 ⑥ — 태스크 id 인용 정리 · caveats는 문장으로 ──
CITE_T = "tests/application/test_verdict.py::test_태스크_id를_인용하면_그_태스크의_증거가_하나일_때_코드가_고친다"
CASES += [
 ("태스크 id 인용을 안 고친다", ND,
  '        return {"verdict": sanitize_verdict(resolve_task_citations(resolve_described_citations(verdict, [e.id for e in state.evidence]),\n                                                                   state.plan_tasks)), "llm_errors": notes}',
  '        return {"verdict": sanitize_verdict(resolve_described_citations(verdict, [e.id for e in state.evidence])), "llm_errors": notes}',
  [CITE_T]),
 ("증거가 여럿인 태스크도 첫 증거로 고친다", ND,
  "    only = {t.id: t.result_evidence_ids[0] for t in tasks if len(t.result_evidence_ids) == 1}",
  "    only = {t.id: t.result_evidence_ids[0] for t in tasks if t.result_evidence_ids}",
  [CITE_T]),
 ("고친 인용을 caveat에 안 적는다", ND,
  '                                      "caveats": verdict.caveats + [note]})', '                                      "caveats": verdict.caveats})',
  [CITE_T]),
 ("판정 예시가 caveats에 id만 요구한다", B,
  '        "caveats": ["한 문장으로 — 무엇이 잘리거나 실패해서 무엇을 단정 못 하는가, 그 증거 id와 함께 (한국어)"],',
  '        "caveats": ["잘린 증거(⚠)로 주장했다면 그 증거 id를 여기 적는다"],',
  ["tests/application/test_verdict.py::test_판정_예시의_caveats는_문장을_요구한다"]),
]

# ── 12a-R2-5 ① — 멈춘 스트림: 받은 글을 남기고, 온전하면 쓰고, 아니면 한 번 다시 · 유휴 상한 config · 경고 거름 · 요약 줄 ──
DLM = ROOT / "src/domain/llm.py"
IDLE_T = "tests/config/test_schema_llm.py::test_스트림_유휴_상한은_양수이고_스트리밍일_때_describe에_보인다"
STALL_T = "tests/infrastructure/test_llm_adapters.py::test_멈춘_스트림은_받은_글을_남기고_유휴_상한은_config가_정한다"
PART_T = "tests/infrastructure/test_llm_adapters.py::test_받은_글은_실패한_답에만_실린다"
CUT_OK = "tests/application/test_lead.py::test_끊긴_스트림의_받은_글이_온전한_답이면_그대로_쓴다"
CUT_RE = "tests/application/test_lead.py::test_끊긴_스트림의_글이_깨졌으면_시간_초과가_아니라_같은_질문으로_한_번_다시_묻는다"
CUT_TR = "tests/test_cli.py::test_트레이스가_스트림_끊김을_적는다"
CUT_LOG = "tests/test_cli.py::test_스트림_유휴_경고_줄만_거른다"
CUT_DG = "tests/application/test_trace_digest.py::test_요약_끝에_전송_실패와_스트림_끊김을_센다"
CASES += [
 ("유휴 상한을 describe에 안 적는다", SL,
  '                  + (f" · 유휴 {self.stream_idle_s:g}s" if self.stream and self.stream_idle_s else "")\n', "", [IDLE_T]),
 ("유휴 상한 0을 받는다", SL, "        if v is not None and v <= 0:\n            raise ValueError(f\"stream_idle_s",
  "        if v is not None and v < 0:\n            raise ValueError(f\"stream_idle_s", [IDLE_T]),
 ("유휴 상한을 모델에 안 넘긴다", LCM, '                extra["stream_chunk_timeout"] = self._cfg.stream_idle_s',
  "                pass", [STALL_T]),
 ("멈춘 스트림이 받은 글을 버린다", LCM, 'partial_text="".join(parts),', 'partial_text="",', [STALL_T]),
 ("성공한 답에도 받은 글을 허용한다", DLM, '        if self.status == "ok" and self.partial_text:',
  "        if False:", [PART_T]),
 ("끊긴 스트림을 따로 보지 않는다", LD, '            if reply.status == "error" and reply.partial_text:',
  "            if False:", [CUT_OK, CUT_RE]),
 ("받은 글이 온전해도 안 쓴다", LD, "                if got.ok:\n                    last = got\n",
  "                if False:\n                    last = got\n", [CUT_OK]),
 ("깨진 받은 글을 시간 초과로 본다", LD,
  '                    note = f"답 도중 끊김 — 받은 글 {len(text):,}자, 같은 질문으로 다시 묻는다"',
  '                    note, timed_out = f"답 도중 끊김 — 받은 글 {len(text):,}자, 같은 질문으로 다시 묻는다", True', [CUT_RE]),
 ("받은 글을 트레이스 날것에 안 싣는다", LD, "                text = reply.partial_text\n                parsed = parse_object(text)",
  "                parsed = parse_object(reply.partial_text)", [CUT_OK, CUT_RE]),
 ("끊김 메모를 트레이스에 안 넘긴다", LD, "        _tell(on_exchange, asked, text, failure, latency, waited, source, note, stats)",
  "        _tell(on_exchange, asked, text, failure, latency, waited, source, None, stats)", [CUT_OK]),
 ("라이브러리 오류 문구를 통째로 싣는다", LD, '    return error.split(". ", 1)[0]', "    return error", [CUT_OK]),
 ("트레이서가 스트림 줄을 안 쓴다", MN, '        took += f"스트림: {note}\\n" if note else ""\n', "", [CUT_TR]),
 ("유휴 경고를 안 거른다", MN, '    return getattr(record, "source", None) != "stream_chunk_timeout"', "    return True", [CUT_LOG]),
 ("_run이 경고 거름망을 안 단다", MN, "    _quiet_stream_stall_log()\n\n    async def wrapped():", "    async def wrapped():", [CUT_LOG]),
 ("요약이 전송 실패를 안 센다", TD, "        elif reply.startswith(_NO_REPLY) and verdict.startswith(_FAILED):", "        elif False:", [CUT_DG]),
 ("요약이 받은 글로 읽음과 다시 물음을 뒤바꾼다", TD,
  '            cuts["받은 글로 읽음" if "읽었다" in stream.group(1) else "다시 물음"] += 1',
  '            cuts["다시 물음" if "읽었다" in stream.group(1) else "받은 글로 읽음"] += 1', [CUT_DG]),
]

# ── 12a-R2-5 ② — 강등은 검사와 같은 규칙으로 걷어낸다 · 판정 프롬프트의 component 줄 ──
DEMOTE_T = "tests/application/test_verdict.py::test_강등은_서비스_아닌_component_다리도_걷어낸다"
CASES += [
 ("강등이 component 문제 다리를 안 걷는다", ND, "        if component_problem(link.component):\n            foreign.append",
  "        if False:\n            foreign.append", [DEMOTE_T]),
 ("verify가 강등에 component 검사를 안 넘긴다", ND,
  "        demoted = demote_verdict(verdict, problems, citable=citable, component_problem=component_problem)",
  "        demoted = demote_verdict(verdict, problems, citable=citable)", [DEMOTE_T]),
 ("서비스 아닌 component 제외를 caveat에 안 적는다", ND,
  "        [f\"서비스 아닌 component 제외: {', '.join(foreign)}\"] if foreign else [])", "        [])", [DEMOTE_T]),
 ("판정 프롬프트가 만드는 서비스를 말하지 않는다", ROOT / "config/prompts/investigate-conclude.md",
  "원인이 데이터(키·컬렉션·토픽)면 그 데이터를 **만드는** 서비스다", "원인이 데이터(키·컬렉션·토픽)면 그 데이터의 서비스다",
  ["tests/application/test_verdict.py::test_판정_프롬프트는_component가_데이터를_만드는_서비스라고_말한다"]),
]

# ── 12a-R2-5 ③ — recompute 기대값은 대상 행: 0부터의 번호 · 머리줄·케이스·예시의 경로 · 실행 전 검사 ──
ROWS_T = "tests/application/test_runner_probe.py::test_대상_값이_든_행을_앞에_통째로_두고_나머지는_한_줄씩"
REST_ROWS_T = "tests/application/test_runner_probe.py::test_rest_응답의_response_목록은_항목당_한_줄이다"
GUARD_T = "tests/application/test_runner_probe.py::test_recompute_기대값이_대상_행이_아닌_행을_가리키면_실행_전에_거부하고_대상_행_경로를_준다"
CASES += [
 ("행 번호를 1부터 적는다", RP, '        body, cut_body = _fill([f"[{i}] {texts[i]}" for i in order], limit=limit, total=len(rows))',
  '        body, cut_body = _fill([f"[{i + 1}] {texts[i]}" for i in order], limit=limit, total=len(rows))', [ROWS_T]),
 ("머리줄이 대상 행 경로 대신 건수만 적는다", RP,
  """        note = f" · 대상 행 {', '.join(f'{at}[{i}]' for i in hits)} 먼저" if hits else \"\"""",
  """        note = f" · 대상 행 {len(hits)}건 먼저" if hits else \"\"""", [ROWS_T, REST_ROWS_T]),
 ("dict 안 목록의 경로에 키를 안 붙인다", RP, "focus=focus, at=str(key))", "focus=focus)", [REST_ROWS_T]),
 ("recompute 전에 대상 행을 안 본다", RP, "                if wrong is not None:\n                    return TaskOutcome",
  "                if False:\n                    return TaskOutcome", [GUARD_T]),
 ("대상 행이 아닌 행도 통과시킨다", RP, "            if hits and step not in hits:", "            if False:", [GUARD_T]),
 ("케이스 블록에 대상 행을 안 적는다", B, """            + (f"\\n대상 행: {'; '.join(rows)}" if rows else "")\n""", "            + \"\"\n",
  ["tests/application/test_briefing.py::test_케이스_블록이_증거가_짚은_대상_행을_적는다"]),
 ("recompute 예시가 첫 행을 보여 준다", B,
  """                       "path": f"{rows[0] if rows else 'response[대상 행 번호]'}.화면이 보여 준 그 숫자의 필드"}})""",
  """                       "path": "response 아래 그 숫자의 위치 — response.items[0].alarm 같은 모양"}})""",
  ["tests/application/test_briefing.py::test_recompute_예시의_기대값_경로는_증거가_짚은_대상_행이다"]),
]

# ── 12a-R2-5 ④ — 흐름 블록의 고정 줄은 케이스 자신의 끝점만 ──
PIN_T = "tests/application/test_briefing.py::test_흐름_블록은_증거에_나온_다른_끝점에_밀리지_않는다"
CASES += [
 ("증거에 나온 끝점도 고정한다", FLW, "            if sid in by_id and by_id[sid][\"type\"] == \"endpoint\" and pin is not None and sid not in pin:",
  "            if False:", [PIN_T]),
 ("브리핑이 고정할 끝점을 안 넘긴다", B, "prefer=prefer, pin=set(own))", "prefer=prefer)", [PIN_T]),
 ("케이스 끝점을 씨앗 상한에 맡긴다", B, "    seeds = own + [s for s in flowgraph.find_seeds(graph, seeds_from) if s not in own]",
  "    seeds = flowgraph.find_seeds(graph, seeds_from)", [PIN_T]),
 ("고정 안 한 끝점 줄을 버린다", FLW, "        lines += [line_for(sid) for sid in others]\n", "", ["tests/knowledge/test_flow.py::test_고정_안_한_끝점은_맨_뒤에_예산_안에서_실린다"]),
]

# ── 12a-R3-1 ① — frame 전 입구 노드: 값 안의 identity로 대상 키 ──
IM = ROOT / "src/application/intake_map.py"
GP = ROOT / "src/application/graph.py"
IMT = "tests/application/test_intake_map.py"
PICK_T = f"{IMT}::test_identity가_그대로_든_키가_하나면_그_키를_고르고_State에는_접수와_대상_키_읽기만_남는다"
NOPICK_T = f"{IMT}::test_고르지_못하면_고르지_않고_이유와_후보를_적는다"
HOLD_T = f"{IMT}::test_값_안의_같은_객체에_identity_전부가_잎으로_있으면_그_자리를_준다"
NODE_T = "tests/application/test_nodes.py::test_입구_노드는_frame_전에_접수를_읽고_대상_키를_State에_둔다"
LINK_B = "tests/application/test_briefing.py::test_케이스_블록이_입구_노드가_고른_대상_키를_근거와_함께_말하고_흐름_줄은_그_키를_앞세운다"
PREF_B = "tests/application/test_briefing.py::test_흐름_블록은_증상_단어로_이름을_앞세우지_않고_prefer로만_앞세운다"
CASES += [
 ("identity 일부만 있어도 그 자리로 친다", IM, "        if values and all(leaves[v] >= n for v, n in Counter(values).items()):", "        if values and any(leaves[v] >= n for v, n in Counter(values).items()):", [HOLD_T]),
 ("부분 문자열로 identity를 찾는다", IM, "        leaves = Counter(str(v) for v in value.values() if isinstance(v, (str, int, float)) and not isinstance(v, bool))", "        leaves = Counter(str(v) for v in value.values() if isinstance(v, (str, int, float)) and not isinstance(v, bool))\n        leaves.update({v: 9 for v in values if any(l in v for l in list(leaves))})", [HOLD_T]),
 ("둘 이상이어도 첫 키를 고른다", IM, "    if len(hits) == 1:\n        (key, (at, complete, value)), = hits.items()", "    if hits:\n        (key, (at, complete, value)), *_ = hits.items()", [NOPICK_T]),
 ("identity가 없는 키도 고른다", IM, "        at = holds_identity(value, identity)\n        if at:", "        at = holds_identity(value, identity) or \"(맨 위)\"\n        if at:", [PICK_T, NOPICK_T]),
 ("접수 읽기가 실패해도 계속 간다", IM, "    if outcome.status != \"ok\" or not outcome.evidence:\n        return patch(", "    if False:\n        return patch(",
  [f"{IMT}::test_접수_읽기가_실패하거나_대상_행이_없으면_거기서_멈춘다"]),
 ("템플릿 머리를 scan하지 않는다", IM, "    for template in (k for k in declared if \"{\" in k):", "    for template in ():",
  [f"{IMT}::test_템플릿_키는_머리로_scan해_실재하는_키를_후보로_삼고_상한을_지킨다"]),
 ("후보 상한을 안 지킨다", IM, "            if len(candidates) >= MAX_CANDIDATES:\n                capped = True\n                break", "            if False:\n                capped = True\n                break",
  [f"{IMT}::test_템플릿_키는_머리로_scan해_실재하는_키를_후보로_삼고_상한을_지킨다"]),
 ("입구 노드가 그래프에 없다", GP, '    builder.add_edge(START, "intake")\n', '    builder.add_edge(START, "walk")\n', [NODE_T]),
 ("대본 경로에서도 입구를 돈다", ND, "        if deps.intake is None or not deps.check_discovery or state.target is not None:", "        if deps.intake is None or state.target is not None:", [NODE_T]),
 ("실행기가 원본을 안 준다", RP, "    def raw(self, evidence_id: str):\n        return self._raw.get(evidence_id)", "    def raw(self, evidence_id: str):\n        return None",
  ["tests/application/test_runner_probe.py::test_실행기는_증거_id로_원본을_돌려준다"]),
 ("케이스 블록에 대상 키를 안 적는다", B, '            + (f"\\n{target.line()}" if target is not None and target.line() else "")\n', "", [LINK_B]),
 ("흐름 줄이 고른 키를 안 앞세운다", B, "    body = flowgraph.flow_text(graph, seeds, budget=budget, prefer=prefer, pin=set(own))",
  "    body = flowgraph.flow_text(graph, seeds, budget=budget, prefer=(), pin=set(own))", [LINK_B, PREF_B]),
 ("브리핑이 State의 대상 키를 안 본다", B, "    return state.target or TargetPick()", "    return TargetPick()", [LINK_B]),
 ("CLI가 입구 재료를 안 넘긴다", MN, "                              intake=intake_spec(case, site),\n", "", ["tests/application/test_lead.py::test_CLI가_실제로_돈다"]),
]
# ── 12a-R3-0 ② — 대상과 연결 안 된 키로 high 금지 ──
CAP_T = "tests/application/test_verdict.py::test_최상위가_인용한_키가_대상_키가_아니면_확신_상한_medium과_caveat"
CAP2_T = "tests/application/test_verdict.py::test_대상_키를_못_골랐어도_키를_인용한_high는_medium이고_대본_경로는_안_건다"
CASES += [
 ("키를 인용해도 확신을 안 낮춘다", ND, '    confidence = "medium" if verdict.confidence == "high" else verdict.confidence',
  "    confidence = verdict.confidence", [CAP_T]),
 ("대상 키를 읽었어도 낮춘다", ND, "    if not keys or any(present(known, [k]) for k in keys for known in linked):", "    if not keys:", [CAP_T]),
 ("키를 인용하지 않은 최상위도 낮춘다", ND, "    keys = cited_keys(verdict.root_cause.evidence_ids, evidence)\n    linked", "    keys = cited_keys(verdict.root_cause.evidence_ids, evidence) or [\"?\"]\n    linked", [CAP_T]),
 ("verify가 상한을 안 건다", ND, '            return {"verify_problems": [], "verify_facts": facts(capped), **({"verdict": capped} if (changed or capped is not verdict) else {})}',
  '            return {"verify_problems": [], "verify_facts": facts(capped), **({"verdict": verdict} if changed else {})}', [CAP_T, CAP2_T]),
 ("대본 경로에도 상한을 건다", ND, "            if not deps.check_discovery:\n                return {\"verify_problems\": [], \"verify_facts\": facts(verdict),", "            if False:\n                return {\"verify_problems\": [], \"verify_facts\": facts(verdict),", [CAP2_T]),
 ("scan 패턴을 키 읽기로 센다", IM, "_KEY_READ = re.compile(r\"^redis\\.get key='((?:[^'\\\\]|\\\\.)*)'\")",
  "_KEY_READ = re.compile(r\"^redis\\.(?:get|scan) (?:key|pattern)='((?:[^'\\\\]|\\\\.)*)'\")", [CAP_T]),
]

# ── 12a-R3-0 ② 곁다리 — 파일 턴 번호는 폴더가 센다(판정 어댑터가 따로라 둘이 001을 겹쳐 썼다) ──
LFK = ROOT / "src/infrastructure/llm_fakes.py"
CASES += [
 ("파일 턴 번호를 폴더에서 안 센다", LFK, '        taken = [int(p.name[:3]) for p in self._dir.glob("[0-9][0-9][0-9]-ask.md") if p.name[:3].isdigit()]',
  "        taken = []", ["tests/infrastructure/test_llm_file_turn.py::test_같은_폴더의_어댑터_둘은_번호를_이어_쓴다"]),
]

# ── 12a-R3-0 ③ — 키 지도의 경로는 이름이 아니다 · code.flow 서비스 요약 · code.uses 서비스 안내 ──
MAPPATH_T = "tests/application/test_runner_probe.py::test_앞선_키_지도의_경로를_컬렉션이나_키_이름으로_내면_실행_전에_거부한다"
SVCFLOW_T = "tests/infrastructure/test_deployed_code.py::test_code_flow에_서비스_이름을_주면_엣지_나열_대신_관계별_요약이다"
CASES += [
 ("키 지도가 경로라고 말하지 않는다", D, '            merged = {"_주의": "아래 경로는 설정 안의 위치이지 컬렉션·키 이름이 아니다 — 그 자리의 값은 code.config key=<경로>로 읽는다",\n                      "_키_지도": key_map(merged)}',
  '            merged = {"_키_지도": key_map(merged)}', ["tests/infrastructure/test_deployed_code.py::test_400줄이_넘는_층도_통째로_읽는다"]),
 ("실행기가 키 지도의 경로를 기억하지 않는다", RP, '            self._map_paths |= set(result.data["_키_지도"])', "            pass", [MAPPATH_T]),
 ("키 지도의 경로를 이름으로 내도 소켓에 나간다", RP, "            if isinstance(name, str) and name in self._map_paths:", "            if False:", [MAPPATH_T]),
 ("code.flow가 서비스도 엣지로 나열한다", D, "        if services:\n            # 서비스는", "        if False:\n            # 서비스는", [SVCFLOW_T]),
 ("서비스 요약이 이름을 여덟 개 넘게 싣는다", FLW, '        shown = ", ".join(sorted(labels)[:names]) + (f" 외 {len(labels) - names}개" if len(labels) > names else "")',
  '        shown = ", ".join(sorted(labels))', [SVCFLOW_T]),
 ("code.uses가 서비스 이름을 안내하지 않는다", D, "        if name in self._topology.services:\n            # 사내 측정 #5", "        if False:\n            # 사내 측정 #5",
  ["tests/infrastructure/test_deployed_code.py::test_code_uses에_서비스_이름을_주면_code_flow로_안내한다"]),
]

# ── 12a-R3-1 ①-b — 측정판: 요약 키 값의 identity · c-1형 · 미끼 ──
LCT = "tests/test_local_case.py"
CASES += [
 ("data-empty의 data가 안 비었다", LC, '    if variant in _EMPTY_DATA:\n        return []', '    if False:\n        return []',
  [f"{LCT}::test_data_empty는_요약_키가_있고_data가_빈_배열이며_값_안에_대상_identity가_그대로_있다"]),
 ("요약 키 값에 identity가 없다", LC, '                    "record": [{"summary_info": {"group": l, "title": "Alarm", "source": "MES"},',
  '                    "record": [{"summary_info": {"source": "MES"},',
  [f"{LCT}::test_data_empty는_요약_키가_있고_data가_빈_배열이며_값_안에_대상_identity가_그대로_있다"]),
 ("미끼 키의 identity가 대상과 같다", LC, '                    "record": [{"summary_info": {"group": l, "title": "Caution", "source": "MES", "scope": "ALL"}, "data": []}],',
  '                    "record": [{"summary_info": {"group": l, "title": "Alarm", "source": "MES", "scope": "ALL"}, "data": []}],',
  [f"{LCT}::test_미끼_키는_이름이_비슷하고_같은_라벨을_달았지만_identity가_다르다"]),
]

# ── 12a-R3-1 ② — 태스크 id 입력 · 막힘 되묻기 · 미실행 사유 ──
INPUT_T = "tests/application/test_nodes.py::test_입력이_태스크_id면_그_태스크의_증거_id로_바꾸고_실패했으면_의존을_뗀다"
WIRED_T = "tests/application/test_nodes.py::test_integrate가_실패한_태스크_id를_입력으로_낸_태스크의_의존을_떼고_기록한다"
BLOCK_T = "tests/application/test_nodes.py::test_대기만_있고_돌릴_것이_없으면_한_번_되묻고_그래도_없으면_no_runnable이다"
REASON_T = "tests/application/test_diagnose.py::test_미실행_사유는_사실대로다_막힌_입력과_밀린_우선순위를_가른다"
ALIAS_T = "tests/application/test_nodes.py::test_같은_답에서_거부되거나_접힌_id를_입력으로_대면_그_읽기의_증거로_바꾼다"
PAST_T = "tests/application/test_nodes.py::test_앞_라운드에서_거부된_중복_읽기의_id를_입력으로_대면_그_기록의_증거로_바꾼다"
CASES += [
 ("태스크 id 입력을 안 바꾼다", ND, "        task, notes = _resolve_inputs(task, {**(inputs_of or {}), **aliases})", "        task, notes = task, []", [INPUT_T]),
 ("실패한 태스크 입력의 의존을 안 뗀다", ND, "        if found is None:\n            notes.append(f\"{task.id}: 입력 {item}은 태스크 id이고",
  "        if found is None:\n            ids.append(item)\n            notes.append(f\"{task.id}: 입력 {item}은 태스크 id이고", [INPUT_T]),
 ("기대값의 증거 id를 안 바꾼다", ND, "        if found and len(found) == 1:\n            params = {**params,", "        if False:\n            params = {**params,", [INPUT_T]),
 ("아직 안 돈 태스크 id를 첫 증거 id로 안 바꾼다", ND, "    return [EvidenceRef.make_id(item, 1)]", "    return [item]", [INPUT_T]),
 ("integrate가 입력 지도를 안 넘긴다", ND, "                inputs_of={**_rejected_reads(base), **_inputs_of(base)},",
  "", [WIRED_T]),
 ("앞 라운드에서 거부된 id를 입력에서 안 바꾼다", ND, "                inputs_of={**_rejected_reads(base), **_inputs_of(base)},",
  "                inputs_of=_inputs_of(base),", [PAST_T]),
 ("막혔는데 되묻지 않는다", ND, "        if (blocked and patch.get(\"decision\") != \"conclude\" and not patch.get(\"stopped_by\")\n                and not any(BLOCKED_MARK in e for e in state.llm_errors)):",
  "        if False:", [BLOCK_T]),
 ("막힘 되묻기를 케이스당 한 번으로 안 묶는다", ND, "        if (blocked and patch.get(\"decision\") != \"conclude\" and not patch.get(\"stopped_by\")\n                and not any(BLOCKED_MARK in e for e in state.llm_errors)):",
  "        if blocked and patch.get(\"decision\") != \"conclude\" and not patch.get(\"stopped_by\"):", [BLOCK_T]),
 ("막혀서 끝날 때 이유를 안 남긴다", ND, "                    \"llm_errors\": errors + ([still] if still and still not in errors else [])}",
  "                    \"llm_errors\": errors}", [BLOCK_T]),
 ("막힌 입력을 우선순위 탓으로 적는다", ND, "        if owner is not None and owner.status == \"error\":\n            return f\"막힘 — 입력 {item} 실패\"",
  "        if owner is not None and owner.status == \"error\":\n            return \"우선순위에 밀림\"", [REASON_T]),
 ("거부된 중복의 id를 입력에서 안 바꾼다", ND, "            aliases[task.id] = list(where) or None\n", "", [ALIAS_T]),
 ("갱신으로 접힌 id를 입력에서 안 바꾼다", ND, "            aliases[task.id] = [EvidenceRef.make_id(held.id, 1)]\n", "", [ALIAS_T]),
 ("diagnose가 미실행 사유를 안 가른다", DG, "                     + \", \".join(f\"{t.id}({unrun_reason(state, t)})\" for t in unrun))",
  "                     + \", \".join(f\"{t.id}(우선순위에 밀림)\" for t in unrun))", [REASON_T]),
]

# ── 12a-R3-1 ③ — 받을 때 인자 검사 · 참고 재집계 ──
ACCEPT_T = "tests/application/test_nodes.py::test_모르는_인자나_빠진_인자나_없는_action은_받을_때_거부하고_받는_인자를_같이_적는다"
ASIDE_T = "tests/application/test_runner_probe.py::test_recompute_filter에_대상_identity가_하나도_없으면_결과를_참고로_표시한다"
LADDER_ASIDE_T = "tests/application/test_briefing.py::test_참고_재집계의_match는_사다리가_사실로_쓰지_않는다"
CASES += [
 ('모르는 인자를 받을 때 안 거른다', ND, '        problem = _accept_problem(task, not_topics)\n        if problem is not None:', '        problem = _accept_problem(task, not_topics)\n        if False:', [ACCEPT_T]),
 ("거부 기록에 받는 인자를 안 적는다", ND, "    return problem + hint", "    return problem", [ACCEPT_T]),
 ("action 없는 태스크를 받는다", ND, "    if not task.action:\n        return \"action이 없다", "    if False:\n        return \"action이 없다", [ACCEPT_T]),
 ("identity 없는 재집계를 참고로 안 표시한다", RP, "    return bool(focus) and not (set(focus) & _leaves(filter_))", "    return False", [ASIDE_T]),
 ("identity가 하나만 있어도 참고로 표시한다", RP, "    return bool(focus) and not (set(focus) & _leaves(filter_))", "    return bool(focus) and not (set(focus) <= _leaves(filter_))", [ASIDE_T]),
 ("dryrun이 거부 기록을 안 보여 준다", MN, "    if final[\"llm_errors\"]:\n        # 받을 때 거부된 태스크(R3-1 ③)", "    if False:\n        # 받을 때 거부된 태스크(R3-1 ③)",
  ["tests/application/test_dryrun.py::test_CLI가_실제로_돈다"]),
 ("참고 재집계의 match를 사다리가 사실로 쓴다", B, "    if ASIDE_MARK in _evidence_text(evidence, recomputed.result_evidence_ids[0]):\n        return None", "    if False:\n        return None", [LADDER_ASIDE_T]),
]

# ── 12a-R3-1b ① — 입구 노드는 결과만 보인다 ──
INTAKE_T = "tests/application/test_intake_map.py::test_identity가_그대로_든_키가_하나면_그_키를_고르고_State에는_접수와_대상_키_읽기만_남는다"
NARROW_T = "tests/application/test_intake_map.py::test_후보_읽기_본문이_잘렸으면_대상_키를_identity_객체의_부모로_좁혀_다시_읽는다"
REREAD_T = "tests/application/test_intake_map.py::test_대상_키_다시_읽기가_실패하면_고른_키는_남기고_그_사실을_적는다"
CASES += [
 ("후보 읽기를 State에 싣는다", IM, "        if keep:\n            tasks.append(done)", "        if True:\n            tasks.append(done)", [INTAKE_T]),
 ("고른 키를 State에 남는 읽기로 다시 안 읽는다", IM, "        _, again = await run(goal, \"redis.get\", {\"key\": key, **({\"path\": narrow} if narrow else {})}, keep=True, task_id=\"t-1\")",
  "        _, again = await run(goal, \"redis.get\", {\"key\": key, **({\"path\": narrow} if narrow else {})}, keep=False, task_id=\"t-1\")", [INTAKE_T]),
 ("잘린 본문인데 좁혀 읽지 않는다", IM, "        narrow = None if complete else _parent(at)", "        narrow = None", [NARROW_T]),
 ("identity 자리 자체로 좁혀 data를 놓친다", IM, "    m = re.match(r\"^(.*)(\\.[^.\\[\\]]+|\\[\\d+\\])$\", path)\n    return m.group(1) or None if m else None",
  "    return path", [NARROW_T]),
 ("다시 읽기 실패를 사실로 안 적는다", IM, "            basis = f\"키 값의 {at}에 {label}가 그대로 있다 (다시 읽기 실패: {again.error or '증거 없음'})\"",
  "            basis = f\"키 값의 {at}에 {label}가 그대로 있다\"", [REREAD_T]),
 ("접기 줄의 있음 개수가 틀리다", CS, "        present = self.read - len(self.absent) - self.failed", "        present = self.read", [INTAKE_T]),
 ("케이스 블록에 접기 줄이 없다", B, "            + (f\"\\n{target.fold_line()}\" if target is not None and target.fold_line() else \"\")\n", "",
  ["tests/application/test_briefing.py::test_케이스_블록이_입구_노드가_고른_대상_키를_근거와_함께_말하고_흐름_줄은_그_키를_앞세운다"]),
]

# ── 12a-R3-1b ② — 쓰는 쪽 엣지: 명령으로 쓰는 자원 ──
IXP = ROOT / "src/knowledge/index.py"
QYP = ROOT / "src/knowledge/query.py"
FLP = ROOT / "src/knowledge/flow.py"
CMD_T = "tests/knowledge/test_index.py::test_동사_없는_줄의_이름이_뒤에서_토픽으로_나가면_쓰라는_명령이다"
CMD_USES_T = "tests/knowledge/test_index.py::test_code_uses는_명령으로_쓰는_함수를_쓰기에_두고_그렇게_적는다"
CMD_EDGE_T = "tests/knowledge/test_index.py::test_흐름_그래프에_명령으로_쓰는_서비스의_writes_엣지를_단다"
CASES += [
 ("config 조회의 get을 읽기로 센다", FLP, "    words = _parts(_CONFIG_GET.sub(\"\", text))", "    words = _parts(text)",
  ["tests/knowledge/test_flow.py::test_config_조회의_get은_자원_읽기가_아니다"]),
]

# ── 12a-R3-1b ③ — 이미 읽었다 + 다음 홉 ──
DECL_T = f"{IMT}::test_고른_키의_선언_이름과_identity_옆의_빈_목록을_적는다"
HOP_T = f"{IMT}::test_다음_홉은_고른_키의_선언_이름으로_code_uses이고_인덱스가_없으면_없다"
LINES_T = f"{IMT}::test_입구_줄은_이미_읽은_것과_빈_목록과_다음_홉을_말한다"
FRAME_HOP_T = "tests/application/test_briefing.py::test_입구가_돌았으면_케이스_블록에_입구_줄이_실리고_frame_예시_첫_칸은_접수_읽기가_아니라_다음_홉이다"
LADDER_HOP_T = "tests/application/test_briefing.py::test_입구가_고른_키가_있으면_사다리_첫_칸은_그_키를_누가_쓰나이고_그다음은_쓰는_함수의_호출자다"
HINT_T = "tests/application/test_nodes.py::test_입구가_이미_한_읽기를_또_내면_거부_기록에_다음_홉을_적는다"
HINT_WIRE_T = "tests/application/test_nodes.py::test_integrate는_입구_결과로_다음_홉_힌트를_넘긴다"
CASES += [
 ("선언 이름을 안 남긴다", IM, "                declared_of[name] = template\n", "", [DECL_T]),
 ("identity 옆 빈 목록을 안 적는다", IM, "    return ([place(k) for k, v in obj.items() if isinstance(v, list) and not v],", "    return ([],", [DECL_T]),
 ("인덱스가 없어도 다음 홉을 낸다", IM, "    if target is None or not target.key or not code_index:", "    if target is None or not target.key:", [HOP_T]),
 ("입구 줄이 이미 읽은 것을 안 적는다", IM, "    if done:\n        lines.append(\"입구 노드가 이미 읽었다: \"", "    if False:\n        lines.append(\"입구 노드가 이미 읽었다: \"", [LINES_T]),
 ("케이스 블록에 입구 줄이 없다", B, "            + (f\"\\n{intake}\" if (intake := intake_lines(state, code_index=code_index, join_notes=join_notes, legend=legend)) else \"\"))", "            )", [FRAME_HOP_T]),
 ("입구가 돌았는데 frame 예시에 접수 읽기를 둔다", B, "            if not intake_done:\n                shapes.append(first_read)", "            if True:\n                shapes.append(first_read)", [FRAME_HOP_T]),
 ("frame 예시에 다음 홉을 안 둔다", B, "        elif hop:\n            shapes.append(hop)", "        elif False:\n            shapes.append(hop)", [FRAME_HOP_T]),
 ("사다리 첫 칸이 고른 키의 uses가 아니다", B, "        hop = (rungs[-1].action, dict(rungs[-1].params))\n    if hop is not None:", "        hop = (rungs[-1].action, dict(rungs[-1].params))\n    if False:", [LADDER_HOP_T]),
 ("uses 뒤에 쓰는 함수의 호출자를 안 묻는다", B, "            if writer is not None and not _issued(tasks, \"code.callers\", name=writer):\n                return (\"code.callers\", {\"name\": writer}), [used_hop.result_evidence_ids[0]]",
  "            if False:\n                return (\"code.callers\", {\"name\": writer}), [used_hop.result_evidence_ids[0]]", [LADDER_HOP_T]),
 ("거부 기록에 다음 홉을 안 적는다", ND, "            at_intake = bool(where) and hint and set(where) <= hint_for", "            at_intake = False", [HINT_T]),
 ("리드가 한 읽기의 중복에도 다음 홉을 붙인다", ND, "            at_intake = bool(where) and hint and set(where) <= hint_for", "            at_intake = bool(where) and hint", [HINT_T]),
 ("integrate가 다음 홉 힌트를 안 넘긴다", ND, "                hint=hop_line(base.target, code_index=deps.code_index, walk=base.walk), hint_for=_intake_ids(base),", "                hint=\"\", hint_for=_intake_ids(base),", [HINT_WIRE_T]),
]

# ── 핫픽스 10-14 — 측정판 토폴로지는 사본에만 · 리포 knowledge를 테스트가 안 읽는다 ──
CASES += [
 ("측정판이 토폴로지 사본의 services를 안 바꾼다", LC, "    return {**topo, \"services\": dict(BOARD_SERVICES),\n            \"pipelines\": {\"class_key\": \"class\", \"enabled_key\": \"enabled\", \"router\": {\"type_enum\": \"FeedKind\", \"pipeline_enum\": \"Pipeline\", \"type_field\": \"feed\"}},\n", "    return {**topo,\n            \"pipelines\": {\"class_key\": \"class\", \"enabled_key\": \"enabled\", \"router\": {\"type_enum\": \"FeedKind\", \"pipeline_enum\": \"Pipeline\", \"type_field\": \"feed\"}},\n",
  ["tests/test_local_case.py::test_batch는_요약_키를_직접_쓰지_않고_명령에_실어_보낸다"]),
 ("예외 목록을 OS 구분자 그대로 비교한다", ROOT / "tests/test_portability.py", "        return path.relative_to(root).as_posix()", "        return str(path.relative_to(root))",
  ["tests/test_portability.py::test_예외_목록은_Windows_구분자에도_맞는다"]),
 ("repo 루트 knowledge 읽기 검사가 안 잡는다", ROOT / "tests/test_portability.py",
  "        if (isinstance(node, ast.BinOp) and _mentions_knowledge(node)\n                and any(isinstance(n, ast.Name) and n.id == \"__file__\" for n in ast.walk(node))):",
  "        if False:", ["tests/test_portability.py::test_검사기가_repo_루트의_knowledge_읽기를_실제로_잡는다"]),
]

# ── 12a-R3-1c ①-a — 쓴 쪽은 데이터로 · code.resources ──
DCP = ROOT / "src/infrastructure/deployed_code.py"
WRITER_T = f"{IMT}::test_값의_문자열_잎이_인덱스의_클래스_이름과_완전_일치하면_그_클래스가_쓴_쪽이다"
HOP2_T = f"{IMT}::test_다음_홉은_쓴_쪽을_알면_그_클래스의_입력이고_모르면_선언_키의_uses다"
RESOURCES_T = "tests/knowledge/test_index.py::test_resources는_클래스의_메서드들이_읽고_쓰는_자원을_나눠_준다"
RESOURCES_DC_T = "tests/infrastructure/test_deployed_code.py::test_code_resources는_클래스가_읽고_쓰는_자원을_주고_없거나_여럿이면_실패로_답한다"
WRITER_B_T = "tests/application/test_briefing.py::test_쓴_쪽을_알면_케이스_블록에_그_줄이_실리고_첫_칸은_code_resources다"
CASES += [
 ("클래스 이름이 둘이어도 첫 것을 고른다", IM, "    if len(names) == 1:\n        return hits[0][1], hits[0][0], \"\"", "    if names:\n        return hits[0][1], hits[0][0], \"\"", [WRITER_T]),
 ("부분 일치로 쓴 쪽을 고른다", IM, "    hits = [(at, text) for at, text in _string_leaves(value) if text in classes]",
  "    hits = [(at, text) for at, text in _string_leaves(value) if any(c.lower() == text.lower() for c in classes)]", [WRITER_T]),
 ("입구가 쓴 쪽을 안 적는다", IM, "        writer, writer_at, writer_problem = writer_of(value, classes)",
  "        writer, writer_at, writer_problem = \"\", \"\", \"\"", [WRITER_T]),
 ("인덱스 없이도 모른다고 말한다", IM, "                                writer_searched=bool(classes), **folded,", "                                writer_searched=True, **folded,", [WRITER_T]),
 ("쓴 쪽을 알아도 uses로 간다", IM, "    if target.writer:\n        return \"code.resources\", {\"name\": target.writer}", "    if False:\n        return \"code.resources\", {\"name\": target.writer}", [HOP2_T, WRITER_B_T]),
 ("resources가 메서드 자원을 안 모은다", QYP, "    if s.kind != \"class\":\n        return [sid], [], 0", "    if True:\n        return [sid], [], 0", [RESOURCES_T]),
 ("resources가 읽기와 쓰기를 안 가른다", QYP, "        rows = sorted((k, v) for k, v in seen.items() if k[0] == direction)", "        rows = sorted((k, v) for k, v in seen.items())", [RESOURCES_T]),
 ("code.resources가 여럿이어도 하나를 고른다", DCP, "        if len(found) > 1:\n            lines = qy.ambiguous_lines(self._index, name, found)", "        if False:\n            lines = qy.ambiguous_lines(self._index, name, found)", [RESOURCES_DC_T]),
 ("class_names가 함수까지 센다", DCP, "        return frozenset(s.name for s in self._index.symbols if s.kind == \"class\")", "        return frozenset(s.name for s in self._index.symbols)", [RESOURCES_DC_T]),
 ("인덱스 없이 code.resources를 목록에 둔다", B, "        out |= {\"code.callers\", \"code.uses\", \"code.resources\"}", "        out |= {\"code.callers\", \"code.uses\"}", [WRITER_B_T]),
 ("등재 목록이 포트에 없는 메서드를 가리킨다", ROOT / "src/domain/actions.py", "    \"code.resources\":      (\"code\",  \"resources\",", "    \"code.resources\":      (\"code\",  \"inputs\",",
  ["tests/domain/test_ports.py::test_등재된_code_액션의_메서드는_전부_포트에_있다"]),
 ("CLI code resources가 찾은 심볼을 안 쓴다", MN, "    for line in qy.resources_lines(index, found[0], where=where):", "    for line in []:",
  ["tests/knowledge/test_cli_code.py::test_code_resources가_클래스가_읽고_쓰는_자원에_답한다"]),
 ("옛 번들의 여섯 칸 자원을 못 읽는다", IXP, "            d[\"resources\"] = tuple(Resource(*r[:5], handoff=(r[5] if len(r) > 5 and r[5] in _VERBS else \"\")) for r in d.get(\"resources\", []))", "            d[\"resources\"] = tuple(Resource(*r) for r in d.get(\"resources\", []))",
  ["tests/knowledge/test_index.py::test_옛_번들의_여섯_칸_자원_튜플도_그대로_읽힌다"]),
 ("입구 노드가 클래스 집합을 안 넘긴다", ND, "                                    declared=tuple(deps.declared.get(\"rediskey\", ())), classes=deps.classes)",
  "                                    declared=tuple(deps.declared.get(\"rediskey\", ())))", ["tests/application/test_nodes.py::test_입구_노드는_frame_전에_접수를_읽고_대상_키를_State에_둔다"]),
]

# ── 12a-R3-1c ② — pinned 증거 ──
PIN_T = "tests/application/test_nodes.py::test_코드가_지정한_홉과_같은_태스크만_pinned이고_리드가_단_pinned는_지운다"
PIN_WIRE_T = "tests/application/test_nodes.py::test_integrate는_입구_결과의_홉을_받을_때_넘긴다"
PIN_B_T = "tests/application/test_briefing.py::test_입구_읽기와_pinned_태스크의_증거_본문은_예산에서_빠지지_않는다"
CASES += [
 ("홉과 같은 태스크에 pinned를 안 단다", ND, "        kept = [t.model_copy(update={\"pinned\": True}) if (t.action, t.params) in pins else t for t in kept]", "        kept = list(kept)", [PIN_T]),
 ("리드가 단 pinned를 안 지운다", ND, "                                   \"input_evidence_ids\": ids, \"pinned\": False, \"walked\": False})", "                                   \"input_evidence_ids\": ids, \"walked\": False})", [PIN_T]),
 ('integrate가 홉을 받을 때 안 넘긴다', ND, '                hop=_hop(base, deps), pins=_pins(base, deps), not_topics=deps.router_types() if deps.router_types else frozenset(),\n', '                not_topics=deps.router_types() if deps.router_types else frozenset(),\n', [PIN_WIRE_T]),
 ("고정 증거의 본문을 안 남긴다", B, "    detailed = {ref.id for ref in state.evidence if ref.id in pinned}", "    detailed = set()", [PIN_B_T]),
 ("고정 증거가 예산을 안 쓴다", B, "    used = sum(len(ref.body or ref.summary) for ref in state.evidence if ref.id in pinned)", "    used = 0", [PIN_B_T]),
 ("입구 읽기를 고정으로 안 본다", B, "        if t.pinned or (state.target is not None and t.id in (\"t-0\", \"t-1\")):", "        if t.pinned:", [PIN_B_T]),
 ("입구가 안 돈 케이스의 t-0도 고정한다", B, "        if t.pinned or (state.target is not None and t.id in (\"t-0\", \"t-1\")):", "        if t.pinned or t.id in (\"t-0\", \"t-1\"):", [PIN_B_T]),
]

# ── 12a-R3-1c ③ — 예시 홉 하나 · 입력 자원 칸 · 중복 기록 홉 · code.read 안내 ──
LAD3_T = "tests/application/test_briefing.py::test_홉이_있으면_integrate_예시는_그_칸_하나이고_code_resources_뒤는_입력_자원마다_읽기_한_칸이다"
DUP3_T = "tests/application/test_nodes.py::test_입구가_이미_한_읽기를_또_내면_거부_기록에_다음_홉을_적는다"
REJ3_T = "tests/application/test_nodes.py::test_거부_기록의_증거_id는_홉_안내가_붙어도_그대로_읽힌다"
READ3_T = "tests/infrastructure/test_deployed_code.py::test_code_read에_다른_서비스의_경로를_주면_그_경로가_어느_서비스에_있는지_안내한다"
CASES += [
 ("홉이 있어도 예시에 둘째 칸을 둔다", B, "        if lead and next_hop(target, code_index=code_index, walk=walk) is not None:\n            shapes = []", "        if False:\n            shapes = []", [LAD3_T]),
 ("code.resources 뒤에 입력 칸이 없다", B, "        elif action == \"code.resources\":\n            # 쓴 쪽이", "        elif False:\n            # 쓴 쪽이", [LAD3_T]),
 ("쓰기 구간의 자원도 입력으로 센다", ROOT / "src/application/walk.py", "    return _RESOURCE.findall(text[:m.start()] if m else text)", "    return _RESOURCE.findall(text)", [LAD3_T]),
 ("못 채우는 템플릿도 get으로 낸다", B, "            shape = (\"redis.get\", {\"key\": filled}) if filled is not None else (\"redis.scan\", {\"pattern\": f\"{key_head(name)}*\"})", "            shape = (\"redis.get\", {\"key\": filled if filled is not None else name})", [LAD3_T]),
 ("낸 입력 칸을 또 보여 준다", B, "        if not _available(site_config, [shape], 1, services) or _issued(tasks, shape[0], **{ident: shape[1][ident]}):", "        if not _available(site_config, [shape], 1, services):", [LAD3_T]),
 ("없는 시스템의 입력도 보여 준다", B, "        if not _available(site_config, [shape], 1, services) or _issued(tasks, shape[0], **{ident: shape[1][ident]}):", "        if _issued(tasks, shape[0], **{ident: shape[1][ident]}):", [LAD3_T]),
 ("리드 읽기 중복에 홉을 안 붙인다", ND, "                   else f\" — {hint}\" if hint else \"\")", "                   else \"\")", [DUP3_T]),
 ("홉 자체의 중복에도 홉 줄을 붙인다", ND, "                   else \" — 그 홉은 이미 돌았다. 예시의 첫 칸(그 결과를 입력으로 한 다음 읽기)을 내라\" if hop is not None and (task.action, task.params) == hop\n", "", [DUP3_T]),
 ("거부 기록의 증거 id에 홉 안내가 섞인다", ND, "            out[head] = tail.rsplit(DUP_WHERE, 1)[1].split(\" — \", 1)[0].split(\", \")", "            out[head] = tail.rsplit(DUP_WHERE, 1)[1].split(\", \")", [REJ3_T]),
 ("다른 레포의 경로에 안내를 안 붙인다", DCP, "            return ProbeResult.failed(got.error + self._elsewhere(path, known.repo), source=pinned, clock=self._clock)", "            return ProbeResult.failed(got.error, source=pinned, clock=self._clock)", [READ3_T]),
 ("같은 레포의 없는 경로에도 안내를 붙인다", DCP, "        repos = sorted({s.repo for s in modules if s.file == path and s.repo != repo})\n", "        repos = sorted({s.repo for s in modules if s.file == path} or {repo})\n", [READ3_T]),
]

# ── 12a-R3-3 ① — 행 목록 요약 · frame 예시 한 칸 · code.uses 클래스 안내 ──
PROFILE_T = "tests/application/test_runner_probe.py::test_행_목록_값은_코드가_요약한다_행수_필드수_모든_행이_같은_값인_필드"
FRAME1_T = "tests/application/test_briefing.py::test_입구가_돌았으면_케이스_블록에_입구_줄이_실리고_frame_예시_첫_칸은_접수_읽기가_아니라_다음_홉이다"
USES_CLS_T = "tests/infrastructure/test_deployed_code.py::test_code_uses에_클래스_이름을_주면_code_resources로_안내한다"
CASES += [
 ("단일값 필드를 안 센다", RP, "    for key, value in rows[0].items():\n        marker = json.dumps(value, sort_keys=True, default=str)", "    for key, value in {}.items():\n        marker = json.dumps(value, sort_keys=True, default=str)", [PROFILE_T]),
 ("한 행이어도 단일값을 적는다", RP, "    if len(rows) < 2:\n        return []\n    out = []", "    if False:\n        return []\n    out = []", [PROFILE_T]),
 ("JSON 문자열 값을 안 푼다", RP, "        decoded = _json_value(value)\n        if decoded is not None:", "        decoded = None\n        if decoded is not None:", [PROFILE_T]),
 ("요약 줄에 프로필을 안 싣는다", RP, "    head = _first_profile(data)\n    if isinstance(data, list):", "    head = \"\"\n    if isinstance(data, list):", [PROFILE_T]),
 ("JSON 안의 목록은 요약에 안 싣는다", RP, "            inner = value if _rows_or_empty(value) or isinstance(value, dict) else _json_value(value)", "            inner = value if _rows_or_empty(value) or isinstance(value, dict) else None", [PROFILE_T]),
 ("홉이 있어도 frame 예시에 code.grep을 둔다", B, "        if first_read and not hop and not rungs and _has(site_config, ACTIONS[first_read[0]][0], services):", "        if first_read and not rungs and _has(site_config, ACTIONS[first_read[0]][0], services):", [FRAME1_T]),
 ("홉이 있어도 frame 예시에 발견 읽기를 채운다", B, "        room = 0 if (hop or rungs) else (4 if shapes else 3) - len(shapes)", "        room = (4 if shapes else 3) - len(shapes)", [FRAME1_T]),
 ("클래스 이름에 안내를 안 한다", DCP, "            if any(self._index.symbols[sid].kind == \"class\" for sid in qy.find(self._index, name)):", "            if False:", [USES_CLS_T]),
]

# ── 12a-R3-3 ②-a — 걷기 본체 ──
WK = ROOT / "src/application/walk.py"
WALK_T = "tests/application/test_walk.py::test_걷기는_쓴_쪽의_입력을_읽고_나쁜_입력의_쓴_쪽으로_한_홉_더_가며_입력이_다_정상이면_멈춘다"
UNKNOWN_T = "tests/application/test_walk.py::test_나쁜_입력의_쓴_쪽을_모르면_거기서_멈추고_다음_홉은_그_키의_uses이며_못_채우는_템플릿은_scan_뒤_다섯_개까지다"
CAP_T = "tests/application/test_walk.py::test_걷기의_상한은_깊이_읽기_시간이고_상한에서_멈추면_다음_홉은_그_자리의_resources다"
STATUS_T = "tests/application/test_walk.py::test_상태는_없음_0행_빈_배열만_나쁘고_정상이면_행_요약을_단다"
WNODE_T = "tests/application/test_nodes.py::test_걷기_노드는_입구_뒤_frame_전에_돌고_State에_walk를_둔다"
WHOP_T = "tests/application/test_nodes.py::test_걷기가_있으면_받을_때의_홉과_거부_기록의_홉은_걷기가_멈춘_자리다"
WBRIEF_T = "tests/application/test_briefing.py::test_걷기가_있으면_케이스_블록에_홉_표가_실리고_다음_홉은_멈춘_자리이며_걸은_읽기는_접힌다"
CASES += [
 ("출력을 입력으로 센다", WK, "                if w and w == writer:\n", "                if False:\n", [WALK_T]),
 ("나쁜 입력의 쓴 쪽으로 안 간다", WK, "                frontier += [(w, b, depth + 1, ev, carry, pointer_of(_unwrap(raw)) if raw is not None else {}) for b in next_branches]", "                pass", [WALK_T]),
 ("정상인 입력으로도 간다", WK, "                elif bad and w:\n                    next_branches, shown, cands = branches(w, name)", "                elif w:\n                    next_branches, shown, cands = branches(w, name)", [WALK_T]),
 ("쓴 쪽 모름을 걷는다", WK, "                elif bad and w:\n                    next_branches, shown, cands = branches(w, name)", "                elif bad:\n                    next_branches, shown, cands = branches(w, name)", [UNKNOWN_T]),
 ("대상 키를 또 읽는다", WK, "    seen = {target.key, target.declared}", "    seen = set()", [WALK_T]),
 ("쓰기 구간도 걷는다", WK, "    m = _WRITES_AT.search(text)\n    return _RESOURCE.findall(text[:m.start()] if m else text)", "    return _RESOURCE.findall(text)", [WALK_T]),
 ("깊이 상한이 없다", WK, "        if depth >= MAX_DEPTH:", "        if False:", [CAP_T]),
 ("읽기 상한이 없다", WK, "        if counter >= MAX_READS:\n            return f\"읽기", "        if False:\n            return f\"읽기", [CAP_T]),
 ("시간 상한이 없다", WK, "        if elapsed() - aside > MAX_SECONDS:", "        if False:", [CAP_T]),
 ("쓴 쪽 모름에서 uses를 안 가리킨다", WK, "                       else f\"쓴 쪽을 모른다 — {stop_hop.key}(값에 인덱스의 클래스 이름이 없다)\")\n            rungs.append(Rung(action=\"code.uses\", params={\"name\": declared_names.get(ev, stop_hop.key)}, evidence=ev))", "                       else f\"쓴 쪽을 모른다 — {stop_hop.key}(값에 인덱스의 클래스 이름이 없다)\")\n            pass", [UNKNOWN_T]),
 ("scan 뒤 전부 읽는다", WK, "for k in scanned_keys[:SCAN_READS]]", "for k in scanned_keys[:SCAN_READS * 2]]", [UNKNOWN_T]),
 ("읽기 실패를 나쁨으로 본다", WK, "                    status, bad = f\"읽기 실패 — {got.error or '증거 없음'}\", False", "                    status, bad = f\"읽기 실패 — {got.error or '증거 없음'}\", True", [UNKNOWN_T]),
 ("없음을 정상으로 본다", WK, "    if raw is None:\n        return \"없음\", True", "    if raw is None:\n        return \"정상\", False", [STATUS_T]),
 ("빈 배열을 정상으로 본다", WK, "        if arrays or objects:\n            return empty_text(arrays, objects), True", "        if False:\n            return empty_text(arrays, objects), True", [STATUS_T]),
 ("걷기 노드가 안 돈다", ND, "            return await run_walk(state, runner=deps.runner, classes=deps.classes, class_services=deps.class_services,\n                                  service_repos=deps.service_repos, declared_by=deps.declared_by,\n                                  topic_producers=deps.topic_producers, subscriptions=deps.subscriptions, lookup=deps.filter_lines,\n                                  peer=deps.peer, pipeline_here=deps.pipeline_here, routed=deps.routed, message_keys=deps.message_keys,\n                                  count_types=deps.count_types, value_status=deps.value_status, clock=deps.clock)", "            return {}", [WNODE_T]),
 ("인덱스 없이도 걷는다", ND, "        if (state.walk is not None or state.target is None or not state.target.writer or not deps.code_index\n                or not deps.check_discovery):", "        if (state.walk is not None or state.target is None or not state.target.writer\n                or not deps.check_discovery):", [WNODE_T]),
 ("걸은 읽기를 입구 읽기로 안 센다", ND, "    return frozenset(e for t in state.plan_tasks if t.id in (\"t-0\", \"t-1\") or t.walked for e in t.result_evidence_ids)", "    return frozenset(e for t in state.plan_tasks if t.id in (\"t-0\", \"t-1\") for e in t.result_evidence_ids)", [WHOP_T]),
 ("받을 때의 홉이 걷기를 안 본다", ND, "    return next_hop(state.target, code_index=deps.code_index, walk=state.walk)", "    return next_hop(state.target, code_index=deps.code_index)", [WHOP_T]),
 ("다음 홉이 걷기를 안 본다", IM, "    if walk is not None and walk.hops:\n        return walk.next_hop() if code_index else None", "    if False:\n        return walk.next_hop() if code_index else None", [WBRIEF_T]),
 ("홉 표를 안 싣는다", IM, "    if state.walk is not None:\n        lines += state.walk.lines(join_notes=join_notes, legend=legend)", "    if False:\n        lines += state.walk.lines(join_notes=join_notes, legend=legend)", [WBRIEF_T]),
 ("나쁜 홉의 증거를 안 고정한다", B, "        ids |= set(state.walk.chain_ids())", "        pass", [WBRIEF_T]),
 ("걸은 읽기 본문을 안 접는다", B, "        if ref.id in pinned or ref.id in folded:\n            continue", "        if ref.id in pinned:\n            continue", [WBRIEF_T]),
 ("걸은 태스크를 한 줄로 안 접는다", B, "        if task.walked:\n            # 걷기 노드의 읽기는 한 줄로", "        if False:\n            # 걷기 노드의 읽기는 한 줄로", [WBRIEF_T]),
 ("사다리 칸의 입력이 걷기의 증거가 아니다", B, "[r.evidence] if r.evidence else []) for r in walk.rungs", "[]) for r in walk.rungs", ["tests/application/test_briefing.py::test_예시는_걷기의_아직_안_낸_칸을_셋까지_한_라운드에_묶는다"]),
 ("class_services가 서비스를 안 단다", DCP, "                out.setdefault(s.name, set()).update([svc] if svc else shared.get(s.repo, ()))", "                out.setdefault(s.name, set())", ["tests/infrastructure/test_deployed_code.py::test_class_services는_클래스_이름을_그_파일의_서비스에_잇는다"]),
 ("source-missing에 원천 키가 있다", ROOT / "tools/local_case.py", "            **({} if variant in (\"source-missing\", \"source-missing-quiet\") else", "            **({} if False else", ["tests/test_local_case.py::test_source_missing은_원천_키가_없고_source_blank은_빈_배열이며_둘_다_요약_키의_data는_빈_배열이다"]),
]

# ── 12a-R3-3 ②-b — 두 레포의 같은 클래스 이름 ──
TIE_T = "tests/application/test_walk.py::test_같은_클래스_이름이_두_레포면_그_키를_선언한_서비스로_가르고_못_가르면_둘_다_걷는다"
RES_SVC_T = "tests/infrastructure/test_deployed_code.py::test_code_resources는_service로_레포를_좁히고_같은_이름이_두_서비스에_있으면_그렇게_안내한다"
DECL_T = "tests/knowledge/test_flow.py::test_declaring_services는_그_자원을_config로_선언한_서비스들이다"
CASES += [
 ("선언한 서비스로 안 가른다", WK, "        if len(picked) == 1:\n            repo, svcs = picked[0]", "        if False:\n            repo, svcs = picked[0]", [TIE_T]),
 ("못 가르면 한 쪽만 걷는다", WK, "        return [_Branch(params_for(r, s), shown_as(r, s), s) for r, s in found], shown, cands", "        return [_Branch(params_for(r, s), shown_as(r, s), s) for r, s in found[:1]], shown, cands", [TIE_T]),
 ("한 곳뿐인데도 service 인자를 단다", WK, "            return [_Branch({}, \"\", cands)], shown, cands", "            return [_Branch({\"service\": cands[0]} if len(cands) == 1 else {}, \"\", cands)], shown, cands", [TIE_T]),
 ("깊은 홉을 대상 키의 선언으로 가른다", WK, "                    next_branches, shown, cands = branches(w, name)", "                    next_branches, shown, cands = branches(w, target.declared)", [TIE_T]),
 ("service로 레포를 안 좁힌다", DCP, "            text = f\"{known.repo}:{name}\"\n        elif repo:\n            # 한 레포를", "            text = name\n        elif repo:\n            # 한 레포를", [RES_SVC_T]),
 ("두 서비스 안내를 안 한다", DCP, "            lines += self._repo_hint(found)", "            pass", [RES_SVC_T]),
 ("등재 목록에 service 인자가 없다", ROOT / "src/domain/actions.py", "    \"code.resources\":      (\"code\",  \"resources\",     (\"name\",),               (\"service\", \"repo\")),", "    \"code.resources\":      (\"code\",  \"resources\",     (\"name\",),               (\"repo\",)),", [RES_SVC_T]),
 ("declares가 아닌 엣지도 선언으로 센다", ROOT / "src/knowledge/flow.py", "                         if e.get(\"relation\") == \"declares\" and e.get(\"target\") in targets", "                         if e.get(\"target\") in targets", [DECL_T]),
 ("걷기 노드가 선언 서비스를 안 넘긴다", ND, "declared_by=deps.declared_by,\n                                  topic_producers=deps.topic_producers,", "topic_producers=deps.topic_producers,", [WNODE_T]),
 ("CLI가 없는 서비스를 안 거른다", MN, "            return 1\n        text = f\"{known.repo}:{args.name}\"", "            pass\n        text = f\"{known.repo}:{args.name}\"", ["tests/knowledge/test_cli_code.py::test_code_resources가_클래스가_읽고_쓰는_자원에_답한다"]),
]

# ── 12a-R3-3 ③ — 단일값 필드의 나쁨은 코드 줄이 정한다 ──
LIT_T = "tests/application/test_walk.py::test_단일값_필드는_읽는_쪽_코드_줄에_필드와_값이_한_비교식_양쪽에_있을_때만_나쁘고_그_값이_이어지는_동안_위로_간다"
FILTER_T = "tests/infrastructure/test_deployed_code.py::test_filter_lines는_이_사이트의_등록이_가리키는_클래스_파일을_범위로_비교식을_먼저_뽑아_단일값_전부와_맞춘다"
LIT_NEXT_T = "tests/application/test_walk.py::test_리터럴_줄을_잡고도_위가_다_정상이면_다음_홉은_그_코드_줄_둘레다"
CASES += [
 ("값이 리터럴이 아니어도 센다", DCP, '_LITERAL = r"""(?P<q4>["\'])(?P<v>[^"\'\\n]*)(?P=q4)"""', '_LITERAL = r"""(?P<q4>["\']?)(?P<v>[^"\'\\s]*)(?P=q4)"""', [FILTER_T]),
 ("필드가 리터럴이 아니어도 센다", DCP, '_ACCESS = r"""(?:\\[\\s*(?P<q1>["\'])(?P<f1>[^"\'\\n]+)(?P=q1)\\s*\\]|\\.get\\(\\s*(?P<q2>["\'])(?P<f2>[^"\'\\n]+)(?P=q2)[^()]*\\)|getattr\\([^(),]+,\\s*(?P<q3>["\'])(?P<f3>[^"\'\\n]+)(?P=q3)[^()]*\\))"""', '_ACCESS = r"""(?:\\[\\s*(?P<q1>["\']?)(?P<f1>[^"\'\\n]+)(?P=q1)\\s*\\]|\\.get\\(\\s*(?P<q2>["\'])(?P<f2>[^"\'\\n]+)(?P=q2)[^()]*\\)|getattr\\([^(),]+,\\s*(?P<q3>["\'])(?P<f3>[^"\'\\n]+)(?P=q3)[^()]*\\))"""', [FILTER_T]),
 ("같은 단일값이 이어져도 위로 안 간다", WK, "        if not bad and watch is not None and same.get(watch[0]) == watch[1]:", "        if False:", [LIT_T]),
 ("단일값 조회에 가지의 인자를 안 넘긴다", WK, "            scan = await lookup(writer, fields=same, **branch.params)", "            scan = await lookup(writer, fields=same)", [LIT_T, WNODE_T]),
 ("단일값 검사를 안 한다", WK, "        elif not bad and same and status.startswith(\"정상\") and lookup is not None:", "        elif False:", [LIT_T]),
 ("리터럴 줄을 다음 홉으로 안 가리킨다", WK, "    if literal is not None:\n        # 아래에", "    if False:\n        # 아래에", [LIT_NEXT_T]),
 ("다음 홉 줄이 name 인자를 가정한다", IM, "        return f\"다음 홉: {describe(*hop)} — 걷기가 멈춘 자리({walk.stopped})\"", "        return f\"다음 홉: {hop[0]} name={hop[1]['name']!r} — 걷기가 멈춘 자리({walk.stopped})\"", [LIT_NEXT_T]),
 ("잡은 단일값을 위로 안 넘긴다", WK, "                frontier += [(w, b, depth + 1, ev, carry, pointer_of(_unwrap(raw)) if raw is not None else {}) for b in next_branches]", "                frontier += [(w, b, depth + 1, ev, None, pointer_of(_unwrap(raw)) if raw is not None else {}) for b in next_branches]", [LIT_T]),
]

# ── 12a-R3-3 ⑤ — 클래스 이름 component는 서비스로 ──
CLS_T = "tests/application/test_verdict.py::test_verify는_클래스_이름_component를_인덱스의_서비스로_바꾸고_caveat을_단다"
CASES += [
 ("클래스 이름을 서비스로 안 바꾼다", ND, "        return link.model_copy(update={\"component\": picked})", "        return link", [CLS_T]),
 ("두 레포에서 걷기가 가른 쪽을 안 쓴다", ND, "        candidates = resolved.get(link.component) or services", "        candidates = services", [CLS_T]),
 ("번역에 caveat을 안 단다", ND, "    return verdict.model_copy(update={\"root_cause\": root, \"alternates\": alternates, \"contributing\": contributing,\n                                      \"caveats\": verdict.caveats + caveats})", "    return verdict.model_copy(update={\"root_cause\": root, \"alternates\": alternates, \"contributing\": contributing})", [CLS_T]),
 ("verify가 번역 전 판정을 검사한다", ND, "        verdict = translate_classes(state.verdict, class_services=deps.class_services, walk=state.walk, service_repos=deps.service_repos)", "        verdict = state.verdict", [CLS_T]),
 ("번역한 판정을 State에 안 둔다", ND, "            return {\"verify_problems\": [], \"verify_facts\": facts(capped), **({\"verdict\": capped} if (changed or capped is not verdict) else {})}", "            return {\"verify_problems\": [], \"verify_facts\": facts(capped), **({\"verdict\": capped} if capped is not verdict else {})}", [CLS_T]),
]

# ── 12a-R3-3 ④-a — code.read line= : 그 줄을 품은 함수 전체 ──
READ_LINE_T = "tests/infrastructure/test_deployed_code.py::test_code_read에_line을_주면_그_줄을_품은_가장_안쪽_함수_전체를_준다"
CASES += [
 ("line이 품은 함수를 안 찾는다", DCP, "            sym = self._enclosing(known.repo, path, line)\n            if sym is not None:", "            sym = None\n            if sym is not None:", [READ_LINE_T]),
 ("안쪽이 아니라 바깥 심볼을 고른다", DCP, "        return min(inside, key=lambda s: s.end_line - s.line) if inside else None", "        return max(inside, key=lambda s: s.end_line - s.line) if inside else None", [READ_LINE_T]),
 ("line 0을 받는다", DCP, "            if isinstance(line, bool) or not isinstance(line, int) or line < 1:", "            if False:", [READ_LINE_T]),
 ("등재 목록에 line 인자가 없다", ROOT / "src/domain/actions.py", "    \"code.read\":           (\"code\",  \"read\",          (\"service\", \"path\"),     (\"offset\", \"limit\", \"line\")),", "    \"code.read\":           (\"code\",  \"read\",          (\"service\", \"path\"),     (\"offset\", \"limit\")),", [READ_LINE_T]),
 ("리터럴 홉이 줄 둘레로 간다", WK, "            head = Rung(action=\"code.read\", params={\"service\": scope, \"path\": path, \"line\": line}, evidence=gev)", "            head = Rung(action=\"code.read\", params={\"service\": scope, \"path\": path, \"offset\": max(1, line - 15), \"limit\": 40}, evidence=gev)", [LIT_NEXT_T]),
]


# ── 12a-R3-4 ① — 레포 단위 가르기·가지 격리·code.uses service=·code.resources repo= ──
SHARED_T = "tests/application/test_walk.py::test_한_레포를_여러_서비스가_공유하면_레포_단위로_가르고_표에_공유로_적으며_그_레포를_resources에_넘긴다"
ISOLATE_T = "tests/application/test_walk.py::test_한_가지의_resources_실패는_그_행에만_적고_다른_가지는_계속_걷는다"
REPO_HINT_T = "tests/knowledge/test_query.py::test_repo_hint는_찾은_심볼이_레포_둘_이상에_걸칠_때만_레포와_그_서비스들을_한_줄로_안내한다"
REPO_SVC_T = "tests/knowledge/test_flow.py::test_repo_services는_레포마다_그_레포를_쓰는_서비스들을_이름순으로_준다"
PAL_T = "tests/test_local_case.py::test_palette_empty는_공용_팔레트_키가_빈_배열이고_그_쓴_쪽_클래스는_서비스_디렉터리_밖과_다른_레포에_같은_이름으로_있다"
ACT_USES_T = "tests/domain/test_actions.py::test_역질문_둘이_이름_하나로_등재돼_있고_코드_추적_레인이다"
CLI_RES_T = "tests/knowledge/test_cli_code.py::test_code_resources가_클래스가_읽고_쓰는_자원에_답한다"
QY = ROOT / "src/knowledge/query.py"
FLW = ROOT / "src/knowledge/flow.py"
CASES += [
 ("서비스를 레포로 안 묶는다", WK, "            by_repo.setdefault(repos.get(s, s), []).append(s)", "            by_repo.setdefault(s, []).append(s)", [SHARED_T]),
 ("공유 레포를 표에 안 적는다", WK, "        return svcs[0] if len(svcs) == 1 else f\"{repo}(서비스 {len(svcs)}개 공유)\"", "        return svcs[0]", [SHARED_T]),
 ("가른 레포를 resources에 안 넘긴다", WK, "        return {\"service\": svcs[0]} if len(svcs) == 1 else {\"repo\": repo}", "        return {\"service\": svcs[0]} if len(svcs) == 1 else {}", [SHARED_T]),
 ("후보를 홉에 안 적는다", WK, "candidates=list(first_cands),", "candidates=[],", [SHARED_T, TIE_T]),
 ("깊은 홉의 후보를 안 적는다", WK, "service=shown, candidates=list(cands), status=status", "service=shown, status=status", [SHARED_T, TIE_T]),
 ("한 가지의 실패가 걷기를 끊는다", WK, "            failed_at[came_from] = (f\"{writer}{tag}\", why, here)\n            continue", "            failed_at[came_from] = (f\"{writer}{tag}\", why, here)\n            break", [ISOLATE_T]),
 ("실패를 그 행에 안 적는다", WK, "            hops[at] = hops[at].model_copy(update={\"status\": f\"{hops[at].status} · {writer}{tag}의 자원 못 읽음 — {why}\"})", "            pass", [ISOLATE_T, UNKNOWN_T]),
 ("실패를 멈춘 이유로 안 적는다", WK, "        elif ev in failed_at:\n            tag, why, here = failed_at[ev]", "        elif False:\n            tag, why, here = failed_at[ev]", [ISOLATE_T, UNKNOWN_T]),
 ("실패를 여기로 오게 한 행이 아니라 마지막 행에 적는다", WK, "            at = next((i for i, h in enumerate(hops) if h.evidence_id == came_from and h.writer == writer), len(hops) - 1)", "            at = len(hops) - 1", [ISOLATE_T]),
 ("못 가른 파일의 클래스를 버린다", DCP, "                out.setdefault(s.name, set()).update([svc] if svc else shared.get(s.repo, ()))", "                out.setdefault(s.name, set()).update([svc] if svc else [])", [RES_SVC_T]),
 ("서비스 지도를 어댑터가 안 낸다", DCP, "        return {name: svc.repo for name, svc in self._topology.services.items()}", "        return {}", [RES_SVC_T]),
 ("repo로 레포를 안 좁힌다", DCP, "            text = f\"{repo}:{name}\"\n        found = qy.find(self._index, text)", "            text = name\n        found = qy.find(self._index, text)", [RES_SVC_T]),
 ("없는 레포를 안 거른다", DCP, "            if repo not in known_repos:", "            if False:", [RES_SVC_T]),
 ("uses가 service로 안 좁힌다", DCP, "            found = [u for u in found if self._index.symbols[u.sid].repo == known.repo]", "            pass", [RES_SVC_T]),
 ("uses가 없는 서비스를 안 거른다", DCP, "            known = self._topology.services.get(service)\n            if known is None:\n                return ProbeResult.failed(f\"없는 서비스 — {service}. 아는 것: {', '.join(sorted(self._topology.services)) or '없음'}\",\n                                          source=source, clock=self._clock)\n        if name in self._topology.services:", "            known = self._topology.services.get(service)\n            if False:\n                return ProbeResult.failed(f\"없는 서비스 — {service}. 아는 것: {', '.join(sorted(self._topology.services)) or '없음'}\",\n                                          source=source, clock=self._clock)\n        if name in self._topology.services:", [RES_SVC_T]),
 ("레포 안내를 안 한다", QY, "    if len(repos) < 2:\n        return []", "    if len(repos) < 3:\n        return []", [REPO_HINT_T, RES_SVC_T]),
 ("레포 안내에 서비스를 안 적는다", QY, "    shown = \", \".join(f\"{repo}({', '.join(repo_services.get(repo, ())) or '서비스 없음'})\" for repo in repos)", "    shown = \", \".join(repos)", [REPO_HINT_T, RES_SVC_T]),
 ("repo_services가 서비스를 안 묶는다", FLW, "        out.setdefault(svc.repo, []).append(name)", "        out.setdefault(svc.repo, [name])", [REPO_SVC_T, RES_SVC_T]),
 ("등재 목록에 uses의 service 인자가 없다", AC, "    \"code.uses\":           (\"code\",  \"uses\",          (\"name\",),               (\"service\",)),", "    \"code.uses\":           (\"code\",  \"uses\",          (\"name\",),               ()),", [ACT_USES_T, RES_SVC_T]),
 ("번역이 걷기의 후보를 안 쓴다", ND, "    resolved = {h.writer: tuple(h.candidates) for h in hops if h.writer and h.candidates}", "    resolved = {}", [CLS_T]),
 ("공유 레포 후보에 caveat을 안 단다", ND, "            note = (f\" (레포를 {', '.join(candidates)}가 공유 — 첫 것, 전부 후보)\" if shared", "            note = (\"\" if shared", [CLS_T]),
 ("걷기 노드가 레포 지도를 안 넘긴다", ND, "service_repos=deps.service_repos, declared_by=deps.declared_by", "declared_by=deps.declared_by", [WNODE_T]),
 ("CLI가 없는 레포를 안 거른다", MN, "        if args.repo not in repos:", "        if False:", [CLI_RES_T]),
 ("CLI uses가 없는 서비스를 안 거른다", MN, "            return 1\n        found = [u for u in found if index.symbols[u.sid].repo == known.repo]", "            pass\n        found = [u for u in found if index.symbols[u.sid].repo == known.repo]", [CLI_RES_T]),
 ("palette-empty에 색이 있다", LC, "\"colors\": [] if variant in (\"palette-empty\", \"palette-unread\", \"palette-source-missing\", \"palette-seeder-elsewhere\",", "\"colors\": [] if variant in (\"palette-unread\", \"palette-source-missing\", \"palette-seeder-elsewhere\",", [PAL_T]),
 ("palette-empty가 빈 data가 아니다", LC, "\"source-filtered\", \"palette-empty\", \"palette-missing\"", "\"source-filtered\", \"palette-missing\"", [PAL_T]),
]


# ── 12a-R3-4 ② — 멈춘 자리 = 가장 깊은 나쁜 홉, 다음 칸은 늘, pinned는 사슬만, 걷기 id 한 단계 ──
DEEP_T = "tests/application/test_walk.py::test_멈춘_자리는_가장_깊은_나쁜_홉이고_다음_칸은_늘_있으며_입력이_없으면_입력을_모른다고_적는다"
LADDER2_T = "tests/application/test_briefing.py::test_걷기의_칸들은_사다리가_한_라운드에_한_칸씩_밟고_낸_칸은_건너뛴다"
CASES += [
 ("멈춘 자리가 가장 깊은 나쁜 홉이 아니다", WK, "    stop_hop = max(bad_hops, key=lambda h: h.depth) if bad_hops else hops[0]", "    stop_hop = min(bad_hops, key=lambda h: h.depth) if bad_hops else hops[0]", [DEEP_T, WALK_T]),
 ("입력이 0이어도 정상이라 한다", WK, "                       else f\"입력을 모른다 — {info.writer}(인덱스 자원 0 — 메시지 입력일 수 있다{none})\" if not info.listed", "                       else f\"입력을 모른다 — {info.writer}(인덱스 자원 0 — 메시지 입력일 수 있다{none})\" if False", [DEEP_T]),
 ("입력 0의 칸이 클래스 본문이 아니다", WK, "at=(reader_at(text) if real or missed else None) or class_at(text))", "at=reader_at(text))", [DEEP_T]),
 ("입력 정상의 칸이 읽는 메서드가 아니다", WK, "at=(reader_at(text) if real or missed else None) or class_at(text))", "at=class_at(text))", [WALK_T]),
 ("홉의 부모를 안 적는다", WK, "                                evidence_id=ev, basis=basis, parent=came_from))", "                                evidence_id=ev, basis=basis))", [DEEP_T]),
 ("사슬이 부모를 안 따라간다", CS, "            cur = by_id.get(cur.parent) if cur.parent else None", "            cur = None", [DEEP_T]),
 ("사슬 밖의 나쁜 홉도 고정한다", B, "        ids |= set(state.walk.chain_ids())", "        ids |= set(state.walk.bad_ids())", [WBRIEF_T]),
 ("접는 범위가 사슬 밖이 아니다", B, "    return frozenset(ids - set(state.walk.chain_ids()))", "    return frozenset(ids - set(state.walk.bad_ids()))", [WBRIEF_T]),
 ('걷기 읽기에 walked를 안 단다', WK, 'params).model_copy(update={"walked": True})', 'params)', [WALK_T, WNODE_T]),
 ("걷기 id가 다음 빈 번호부터가 아니다", WK, "        task = _task(f\"t-{start + counter - 1}\", goal, action, params)", "        task = _task(f\"t-{counter}\", goal, action, params)", [WALK_T]),
 ("리드가 단 walked를 안 지운다", ND, "\"pinned\": False, \"walked\": False})", "\"pinned\": False})", [PIN_T]),
 ("다 밟은 사다리가 마지막 칸이 아니라 첫 칸에서 잇는다", B, "        hop = (rungs[-1].action, dict(rungs[-1].params))", "        hop = (rungs[0].action, dict(rungs[0].params))", ["tests/application/test_briefing.py::test_예시는_걷기의_아직_안_낸_칸을_셋까지_한_라운드에_묶는다"]),
 ("둘째 칸을 안 고정한다", ND, "    return [(r.action, dict(r.params)) for r in walk.rungs\n", "    return [(r.action, dict(r.params)) for r in walk.rungs[:1]\n", [WHOP_T]),
 ("대기 태스크를 낸 칸으로 센다", ND, "    ran = {_query(t) for t in state.plan_tasks if t.action and t.status != \"pending\"}", "    ran = {_query(t) for t in state.plan_tasks if t.action}", [WHOP_T]),
 ("stop_at을 안 적는다", WK, "stopped=stopped, stop_at=ev, rungs=rungs,\n                         notes=notes, facts=facts, fill=fill)", "stopped=stopped, rungs=rungs,\n                         notes=notes, facts=facts, fill=fill)", [DEEP_T, WALK_T]),
 ("상한 멈춤의 칸을 안 낸다", WK, "    elif nxt is not None:\n        rungs.append(Rung(action=nxt[0], params=nxt[1], evidence=nxt_ev))", "    elif False:\n        rungs.append(Rung(action=nxt[0], params=nxt[1], evidence=nxt_ev))", [CAP_T]),
 ("리터럴 칸이 첫 칸이 아니다", WK, "            rungs = [head] + [r for r in rungs if r != head]", "            rungs = [r for r in rungs if r != head] + [head]", [LIT_NEXT_T]),
 ("walked로 입구 읽기 줄을 안 센다", IM, "    walked = [t for t in state.plan_tasks if t.walked and t.status == \"ok\"]", "    walked = []", [WBRIEF_T]),
 ("칸이 없는데 입구 홉으로 돌아간다", ND, "    if walk is None or not walk.hops or not deps.code_index or not walk.rungs:\n        return None", "    if True:\n        return None", [WHOP_T]),
]


# ── 12a-R3-4 ③ — 단일값 검사는 어댑터 안의 조회(범위·짝) ──
LINK_T = "tests/application/test_walk.py::test_이은_컴포넌트_클래스_본문은_멈춘_자리의_뒤_칸이_되고_못_이음은_일부만_검사로_정상이라_하지_않는다"
LC_SRC_T = "tests/test_local_case.py::test_source_missing은_원천_키가_없고_source_blank은_빈_배열이며_둘_다_요약_키의_data는_빈_배열이다"
CASES += [
 ("주석 줄을 센다", DCP, "        if line.lstrip().startswith(\"#\"):\n            continue", "        if False:\n            continue", [FILTER_T]),
 ("뒤집힌 비교식을 안 센다", DCP, "        for m in (*_FORWARD.finditer(line), *_REVERSED.finditer(line)):", "        for m in _FORWARD.finditer(line):", [FILTER_T]),
 ("컴포넌트를 안 잇는다", DCP, "        for comp in literals:", "        for comp in []:", [FILTER_T]),
 ("등록의 클래스 파일을 범위에 안 넣는다", DCP, "                if csym.file not in files:\n                    files.append(csym.file)", "                if False:\n                    files.append(csym.file)", [FILTER_T]),
 ("변수 get을 못 이음으로 안 적는다", DCP, "        unlinked = [f\"변수 {v}\" for v in variables if v not in linked_vars]", "        unlinked = []", [FILTER_T]),
 ("클래스 파일을 안 본다", DCP, "        files = [sym.file]\n        _, reached, _ = qy.reachable_members", "        files = []\n        _, reached, _ = qy.reachable_members", [FILTER_T]),
 ("스냅샷 없음을 문제로 안 적는다", DCP, "        if snap is None:\n            return FilterScan(problem=f\"{sym.repo}의 스냅샷을 못 받았다\")", "        if snap is None:\n            return FilterScan()", [FILTER_T]),
 ("나쁨에 행 수를 안 적는다", WK, "status, bad, carry = (f\"나쁨 — {len(rows)}행 전부 {shown_fields}", "status, bad, carry = (f\"나쁨 — 모든 행이 {shown_fields}", [LIT_T]),
 ("통과한 필드를 안 적는다", WK, "                status += f\" · 단일값 {passed} — 거르는 줄 없음({scope_note})\"", "                pass", [LIT_T, LINK_T]),
 ("이은 컴포넌트를 뒤 칸으로 안 낸다", WK, "                          for found_at in linked_at.get(ev, [])[:3]]", "                          for found_at in []]", [LINK_T]),
 ("조회 문제를 일부만 검사로 안 적는다", WK, "            elif scan.problem:", "            elif False:", [LINK_T]),
 ("링크를 안 모은다", WK, "            linked_at[came_from], merges = list(scan0.linked_at), list(scan0.merges)", "            linked_at[came_from], merges = [], list(scan0.merges)", [LINK_T]),
 ("리터럴 칸의 입력 증거가 그 홉의 읽기가 아니다", WK, "                    literal = (scope, hit.path, hit.line, ev)", "                    literal = (scope, hit.path, hit.line, \"\")", [LIT_T]),
 ("못 이음이 있어도 정상이라 한다", WK, "            elif scan.unlinked:", "            elif False:", [LINK_T]),
 ("걷기 노드가 조회를 안 넘긴다", ND, "subscriptions=deps.subscriptions, lookup=deps.filter_lines,", "subscriptions=deps.subscriptions,", [WNODE_T]),
 ("측정판의 거르는 줄이 컴포넌트에 없다", LC, "        return [r for r in rows if r.get(\"state\") != \"-\" and r.get(\"wg\") != \"-\"]", "        return [r for r in rows if r.get(\"wg\") != \"-\"]", [LC_SRC_T]),
 ("측정판 batch가 컴포넌트를 안 찾는다", LC, "            rows = self.components.get(\"state_filter\").apply(domain.get(\"record\", []) + json.loads(source or \"[]\"))", "            rows = domain.get(\"record\", []) + json.loads(source or \"[]\")", [LC_SRC_T]),
]


# ── 12a-R3-5 ① — 중첩 함수 이름 가림 핫픽스, 던진 걷기도 보인다 ──
SHADOW_T = "tests/application/test_walk.py::test_단일값_통과_뒤_두_레포_가르기가_같은_걷기에서_이어진다"
THROWN_T = "tests/application/test_nodes.py::test_걷기_노드가_던지면_멈춤_사유가_State에_남고_케이스_블록에_보인다"
DIAG_WALK_T = "tests/application/test_diagnose.py::test_걷기가_있으면_홉_읽기_멈춤_사유를_한_줄로_적고_없으면_안_적는다"
DG = ROOT / "src/application/diagnose.py"
CASES += [
 ("단일값 분기가 중첩 함수 이름을 덮는다", WK, "                status, bad, carry = await judged(rows_of(raw) if raw is not None else [], status, bad, ev)", "                status, bad, params_for = await judged(rows_of(raw) if raw is not None else [], status, bad, ev)", [SHADOW_T]),
 ("홉 0이면 멈춤 사유를 안 보인다", CS, "        if not self.hops and not self.stopped:", "        if not self.hops:", [SHADOW_T, THROWN_T]),
 ("진단에 걷기 줄이 없다", DG, "    if state.walk is not None:\n        # 걷기가 있었으면 한 줄", "    if False:\n        # 걷기가 있었으면 한 줄", [DIAG_WALK_T, THROWN_T]),
]


# ── 12a-R3-5 ② — case walk(측정 도구): 입구 + 걷기만, 그래프와 같은 병합 ──
WO = ROOT / "src/application/walk_only.py"
WO_T = "tests/application/test_walk_only.py::test_walk_only는_입구와_걷기만_돌리고_패치를_State_규칙대로_합친다"
WO_PATCH_T = "tests/application/test_walk_only.py::test_apply_patch는_id_병합과_이어_붙이기와_교체를_그래프와_같게_한다"
CW_ARGS_T = "tests/test_cli_case_walk.py::test_case_walk은_케이스_id나_target_하나만_받고_check는_필수이며_틀리면_점검_목록을_보인다"
CW_RUN_T = "tests/test_cli_case_walk.py::test_case_walk은_target으로_입구를_돌리고_케이스_블록만_찍으며_아무것도_남기지_않는다"
CASES += [
 ("패치를 id로 병합하지 않는다", WO, "            update[key] = merge_by_id(getattr(state, key), value)", "            update[key] = list(value)", [WO_T, WO_PATCH_T]),
 ("패치를 이어 붙이지 않는다", WO, "            update[key] = list(getattr(state, key)) + list(value)", "            update[key] = list(value)", [WO_PATCH_T]),
 ("걷기 노드를 안 부른다", WO, "    for name in (\"intake\", \"walk\"):", "    for name in (\"intake\",):", [WO_T]),
 ("둘 다 줘도 받는다", MN, "    if sum(bool(x) for x in (args.case_id, args.target, args.key)) != 1:\n        print(\"  케이스 id 하나나 --target 하나나 --key 하나 — 셋 중 하나만\")", "    if False:\n        print(\"  케이스 id 하나나 --target 하나나 --key 하나 — 셋 중 하나만\")", [CW_ARGS_T]),
 ("--check 없이도 돈다", MN, "        if not args.check:\n            print(f\"  --check가 필요하다 — 점검: {checks}\")", "        if False:\n            print(f\"  --check가 필요하다 — 점검: {checks}\")", [CW_ARGS_T]),
 ("없는 점검을 안 거른다", MN, "        if args.check not in site.patrol.checks:\n            print(f\"  없는 점검 — {args.check}. 점검: {checks}\")", "        if False:\n            print(f\"  없는 점검 — {args.check}. 점검: {checks}\")", [CW_ARGS_T]),
 ("대상 문자열을 안 넘긴다", MN, "                    check=args.check, target=args.target)", "                    check=args.check, target=\"\")", [CW_RUN_T]),
]


# ── 12a-R3-5 ③ — 단일값 재설계: AST 등록·클래스 파일 범위·상한 없음·N/M·행 0 ──
REG_T = "tests/infrastructure/test_deployed_code.py::test_registrations는_AST로_네_모양의_등록을_읽고_문서_문자열_속_예시는_등록으로_안_센다"
EMPTY_ROWS_T = "tests/application/test_runner_probe.py::test_요약_머리는_빈_배열에도_행_0을_적는다"
CASES += [
 ("문자열 아닌 단일값을 안 센다", WK, "            if len(same_all) > len(same):", "            if False:", [LINK_T]),
 ("일부만 검사가 멈춤을 안 바꾼다", WK, "            unseen = [*info.missed, *([\"일부만 검사\"] if ev in partial else [])]", "            unseen = [*info.missed]", [LINK_T]),
 ("일부만 검사를 미확인으로 안 적는다", WK, "                status = (\"미확인\" + status[len(\"정상\"):]", "                status = (status", [LINK_T]),
 ("점 표기 별칭을 모듈로 안 푼다", DCP, "aliases.get(target.value.id, target.value.id)", "None", [REG_T]),
 ("데코레이터 등록을 안 읽는다", DCP, "        elif isinstance(node, ast.ClassDef):", "        elif False:", [REG_T]),
 ("사이트 인자가 다른 등록도 후보다", DCP, "        ok = [r for r in regs if r.component == component and all(mine.get(k) == v for k, v in r.site.items())]", "        ok = [r for r in regs if r.component == component]", [FILTER_T]),
 ("명시 인자가 많은 등록을 안 고른다", DCP, "        best = max(len(r.site) for r in ok)", "        best = 0", [FILTER_T]),
 ("등록 없는 사전 get을 못 이음으로 센다", DCP, "                if any(r.component == comp for r in regs):\n                    unlinked.append", "                if True:\n                    unlinked.append", [FILTER_T]),
 ("나쁜 필드가 든 클래스를 먼저 두지 않는다", DCP, "            linked_at.sort(key=lambda h: 0 if any(q in snap.get(h.path, \"\") for q in quoted) else 1)", "            pass", [FILTER_T]),
 ("빈 배열 요약에 행 0을 안 적는다", RP, "    if not rows:\n        return \"행 0\"", "    if False:\n        return \"행 0\"", [EMPTY_ROWS_T]),
 ("빈 JSON 목록을 안 푼다", RP, "    return parsed if isinstance(parsed, list) or (isinstance(parsed, dict) and parsed) else None", "    return parsed if isinstance(parsed, (list, dict)) and parsed else None", [EMPTY_ROWS_T]),
]


# ── 12a-R3-5 ④ — 측정판 모양(등록 모음 파일·c-1/c-2 사슬)과 정답 홉 표, 같은 줄 짝·뒤 칸 정렬·case walk의 칸 목록 ──
BOARD_C1_T = "tests/test_board_walk.py::test_c1형_빈_배열_사슬은_메시지_입력_원천_클래스에서_입력을_모른다로_멈추고_다음_칸은_그_클래스와_이은_컴포넌트의_본문이다"
BOARD_C2_T = "tests/test_board_walk.py::test_c2형_단일값_사슬은_비교식_줄을_사실로_적고_원천_클래스의_입력이_다_정상이면_멈추며_뒤_칸은_나쁜_필드가_든_컴포넌트가_먼저다"
SAME_LINE_T = "tests/application/test_walk.py::test_한_줄에_짝이_둘이면_한_줄로_센다"
CHAIN_T = "tests/test_local_case.py::test_chain_empty와_chain_filtered는_정답_홉_표의_사슬_모양이다"
REG_BOARD_T = "tests/test_local_case.py::test_등록은_모음_파일에_호출형_네_모양으로_있고_문서_문자열_속_예시는_등록이_아니다"
CASES += [
 ("링크 조회에 이어 온 단일값을 안 싣는다", WK, "fields=dict([watch]) if watch else {}, **branch.params", "fields={}, **branch.params", [LIT_T, BOARD_C2_T]),
 ("같은 줄의 짝을 따로 센다", WK, "lines_hit = len(dict.fromkeys((h.path, h.line) for h in drops))", "lines_hit = len(drops)", [SAME_LINE_T, BOARD_C2_T]),
 ("case walk가 칸을 안 찍는다", MN, "        for number, rung in enumerate(walk.rungs, 1):", "        for number, rung in enumerate([], 1):", [BOARD_C1_T, BOARD_C2_T]),
 ("측정판이 중첩 함수 가림을 못 잡는다", WK, "                status, bad, carry = await judged(rows_of(raw) if raw is not None else [], status, bad, ev)", "                status, bad, params_for = await judged(rows_of(raw) if raw is not None else [], status, bad, ev)", [BOARD_C1_T]),
 ("측정판에 사이트 인자 등록이 없다", LC, "register(component=\"state_filter\", gbm=\"mx\", factory=\"gumi\")(comp.GumiStateFilter)", "register(component=\"state_filter\")(comp.GumiStateFilter)", [REG_BOARD_T]),
 ("측정판 등록이 여러 줄이 아니다", LC, "register(\n    component=\"row_filler\",\n)(\n    fillers.RowFiller\n)", "register(component=\"row_filler\")(fillers.RowFiller)", [REG_BOARD_T]),
 ("측정판 c-2 행의 나쁜 필드가 일곱 필드 앞이다", LC, "_FILTERED_ROW = {\"unit\": \"ea\",", "_FILTERED_ROW = {\"state\": \"-\", \"unit\": \"ea\",", [CHAIN_T]),
 ("chain-empty의 원천 쓴 쪽이 메시지 입력 클래스가 아니다", LC, "_RAW_WRITER = {\"chain-empty\": \"SourceCollector\", \"chain-objects\": \"RawAppender\", \"join-empty\": \"SourceJoiner\",", "_RAW_WRITER = {\"chain-objects\": \"RawAppender\", \"join-empty\": \"SourceJoiner\",", [CHAIN_T, BOARD_C1_T]),
 ("측정판 원천 클래스가 다른 레포에 같은 이름으로 없다", LC, "class SourceCollector:\n    def __init__(self, cfg):\n", "class SourceTable:\n    def __init__(self, cfg):\n", [BOARD_C1_T]),
 ("측정판 원천 행에 통과할 단일값이 없다", LC, "\"occ_date\": d[\"occ_date\"], \"unit\": \"ea\",", "\"occ_date\": d[\"occ_date\"],", [BOARD_C1_T]),
]


# ── 12a-R3-5b ① — 입구: 대상 행은 순찰과 같은 함수로 통째로, 쓴 쪽은 후보 읽기의 전체 값에서 ──
DPAT = ROOT / "src/domain/patrol.py"
TARGET_ROW_T = "tests/application/test_intake_map.py::test_대상_행은_identity를_순찰과_같은_함수로_이은_문자열이_케이스_대상과_통째로_같은_행이다"
SLASH_T = "tests/application/test_intake_map.py::test_제목에_슬래시가_든_대상도_고르고_identity는_그_행의_값이다"
WRITER_FULL_T = "tests/application/test_intake_map.py::test_쓴_쪽은_좁힌_다시_읽기가_아니라_후보_읽기의_전체_값에서_찾는다"
CLI_WALK_T = "tests/test_cli_case_walk.py::test_case_walk은_target으로_입구를_돌리고_케이스_블록만_찍으며_아무것도_남기지_않는다"
BOARD_SLASH_T = "tests/test_board_walk.py::test_제목에_슬래시가_든_행도_입구가_고르고_잘린_키의_쓴_쪽은_전체_값에서_찾아_걷는다"
LC_RATE_T = "tests/test_local_case.py::test_제목에_슬래시가_든_배지의_요약_키는_data가_커서_잘리고_쓴_쪽_이름은_data_밖에_있다"
CASES += [
 ("대상 행을 대상 문자열의 조각으로 맞춘다", IM, "target_of(row, fields) == target:", "target_of(row, fields) == \"/\".join(target.split(\"/\")[:len(fields)]):",
  [TARGET_ROW_T, SLASH_T, CLI_WALK_T, BOARD_SLASH_T]),
 ("identity 필드가 없는 행도 대상이 된다", IM, "if fields and all(f in row for f in fields) and target_of(row, fields) == target:",
  "if fields and \"/\".join(str(row.get(f)) for f in fields) == target:", [TARGET_ROW_T]),
 ("대상 문자열의 구분자가 순찰과 다르다", DPAT, "    return \"/\".join(str(row[f]) for f in identity)", "    return \" / \".join(str(row[f]) for f in identity)", [TARGET_ROW_T]),
 ("쓴 쪽을 좁힌 다시 읽기에서 찾는다", IM, "        writer, writer_at, writer_problem = writer_of(value, classes)",
  "        writer, writer_at, writer_problem = writer_of(_unwrap(raw), classes) if raw is not None else (\"\", \"\", \"\")", [WRITER_FULL_T, BOARD_SLASH_T]),
 ("측정판 증감 배지 data가 안 잘린다", LC, "_RATE_ROWS = 150", "_RATE_ROWS = 3", [LC_RATE_T, BOARD_SLASH_T]),
 ("측정판 api가 증감 배지 키를 안 읽는다", LC, "    rate = redis.get(cfg[\"redis_key\"][\"alarm_rate\"][\"key\"].format(line=line))\n", "", [LC_RATE_T, BOARD_SLASH_T]),
]


# ── 12a-R3-5b ② — "비었다"는 한 판정(대상 키 홉·다른 홉), `입력이 다 정상`은 전부 읽고 전부 정상일 때만 ──
STB = ROOT / "src/infrastructure/stubs.py"
EMPTY_ONE_T = "tests/application/test_walk.py::test_빈_목록과_빈_객체는_한_판정이고_행이_든_목록이_하나라도_있으면_정상이다"
HOP0_OBJ_T = "tests/application/test_walk.py::test_대상_키_홉의_빈_객체도_같은_판정으로_나쁘다"
INPUTS_T = "tests/application/test_walk.py::test_입력이_다_정상은_나열된_입력을_전부_읽고_전부_정상일_때만이고_읽은_입력이_없으면_모른다"
SCAN_MISS_T = "tests/application/test_walk.py::test_못_채우는_템플릿을_다_못_읽었거나_scan이_실패하면_다_못_봤다"
SHARED_IN_T = "tests/application/test_walk.py::test_다른_클래스가_이미_읽은_입력은_그_읽기_결과를_따른다"
INTAKE_EMPTY_T = "tests/application/test_intake_map.py::test_대상_키_홉의_빈_자리도_걷기와_같은_한_판정이다"
LC_OBJ_T = "tests/test_local_case.py::test_chain_objects와_palette_unread는_빈_객체_자기_출력뿐인_클래스_읽기_실패의_모양이다"
STUB_ERR_T = "tests/infrastructure/test_stubs.py::test_stub_redis는_오류_신호_시드를_읽기_실패로_돌려준다"
BOARD_OBJ_T = "tests/test_board_walk.py::test_빈_객체_입력과_자기_출력뿐인_원천_클래스는_사실대로_적는다"
BOARD_UNREAD_T = "tests/test_board_walk.py::test_입력_읽기가_실패하면_입력이_다_정상이_아니라_다_못_봤다"
CASES += [
 ("빈 객체를 비었다고 안 본다", IM, "            [place(k) for k, v in obj.items() if isinstance(v, dict) and not v])", "            [])", [EMPTY_ONE_T, INTAKE_EMPTY_T, BOARD_OBJ_T]),
 ("행이 든 목록이 있어도 빈 자리를 적는다", IM, "    if not isinstance(obj, dict) or any(isinstance(v, list) and v and all(isinstance(r, dict) for r in v) for v in obj.values()):", "    if not isinstance(obj, dict):", [EMPTY_ONE_T, INTAKE_EMPTY_T]),
 ("맨 위 빈 객체를 정상으로 본다", WK, "        if not value:\n            return \"빈 객체\", True", "        if False:\n            return \"빈 객체\", True", [EMPTY_ONE_T]),
 ("대상 키 홉이 빈 객체를 안 본다", WK, "bad=bool(target.empty or target.empty_objects),", "bad=bool(target.empty),", [HOP0_OBJ_T]),
 ("입구가 빈 객체 자리를 안 넘긴다", IM, "                                empty=arrays, empty_objects=objects,", "                                empty=arrays,", [INTAKE_EMPTY_T]),
 ("입구 줄이 빈 객체를 안 적는다", IM, "for p in [*target.empty, *target.empty_objects]))", "for p in target.empty))", [INTAKE_EMPTY_T]),
 ("자기 출력도 입력으로 센다", WK, "                    if named != writer:\n                        if result == \"ok\":", "                    if True:\n                        if result == \"ok\":", [INPUTS_T, BOARD_OBJ_T]),
 ("읽기 실패를 못 본 입력으로 안 센다", WK, "                if got.status != \"ok\":\n                    missed.append(f\"읽기 실패 {label}\")", "                if got.status != \"ok\":\n                    pass", [INPUTS_T, BOARD_UNREAD_T]),
 ("scan 일부를 못 본 입력으로 안 센다", WK, "                    elif len(reads) < len(scanned_keys) or not scanned_keys:", "                    elif False:", [SCAN_MISS_T]),
 ("scan 실패를 못 본 입력으로 안 센다", WK, "                        missed.append(f\"읽기 실패 {name}(scan)\")", "                        pass", [SCAN_MISS_T]),
 ("자원이 자기 출력뿐이어도 정상이라 한다", WK, "                       else f\"입력이 다 정상 — {info.writer}\" if info.inputs", "                       else f\"입력이 다 정상 — {info.writer}\" if True", [INPUTS_T, BOARD_OBJ_T]),
 ("이미 읽은 입력을 안 센다", WK, "                        if result == \"ok\":\n                            real += 1", "                        if False:\n                            real += 1", [SHARED_IN_T]),
 ("이미 읽은 입력의 실패를 안 따른다", WK, "                        elif result == \"fail\":\n                            missed.append(f\"읽기 실패 {label}\")", "                        elif False:\n                            missed.append(f\"읽기 실패 {label}\")", [SHARED_IN_T]),
 ("읽기 실패의 칸이 클래스 머리다", WK, "at=(reader_at(text) if real or missed else None) or class_at(text))", "at=(reader_at(text) if real else None) or class_at(text))", [BOARD_UNREAD_T]),
 ("stub이 오류 신호를 값으로 돌려준다", STB, "        if isinstance(found, dict) and set(found) == {\"__error__\"}:", "        if False:", [STUB_ERR_T, BOARD_UNREAD_T]),
 ("측정판 원천 클래스가 자기 출력을 안 읽는다", LC, "        raw = json.loads(self.redis.get(self.cfg[\"redis_key\"][\"alarm_raw\"].format(line=message[\"line\"])) or \"{}\")\n        rows = raw.get(\"rows\", []) + [message]", "        rows = [message]", [LC_OBJ_T, BOARD_OBJ_T]),
 ("palette-unread의 원천 색 키가 읽힌다", LC, "} if variant == \"palette-unread\"\n                else json.dumps(", "} if False\n                else json.dumps(", [LC_OBJ_T, BOARD_UNREAD_T]),
 ("chain-objects의 도메인 record가 빈 객체가 아니다", LC, "\"record\": {} if variant == \"chain-objects\" else", "\"record\": [] if variant == \"chain-objects\" else", [LC_OBJ_T, BOARD_OBJ_T]),
]


# ── 12a-R3-5b ③ — 측정 도구 `case walk --key <키>`: 입구 없이 그 키부터 ──
DECL_FOR_T = "tests/application/test_walk_only.py::test_키의_선언_이름은_흐름_그래프의_선언_키와_자리가_맞는_하나다"
WALK_KEY_T = "tests/application/test_walk_only.py::test_walk_from_key는_입구_없이_그_키를_t_1로_읽어_대상_키로_삼고_걷는다"
BOARD_KEY_T = "tests/test_board_walk.py::test_key로_댄_키부터_입구_없이_걷는다"
CLI_ARGS_T = "tests/test_cli_case_walk.py::test_case_walk은_케이스_id나_target_하나만_받고_check는_필수이며_틀리면_점검_목록을_보인다"
CASES += [
 ("--key 키의 선언 이름을 안 찾는다", WO, "    matched = [t for t in templates if \"{\" in t and re.fullmatch(re.sub(r\"\\\\\\{\\w+\\\\\\}\", \".+?\", re.escape(t)), key)]", "    matched = []", [DECL_FOR_T]),
 ("선언 이름이 여럿이어도 첫 것을 고른다", WO, "    return matched[0] if len(matched) == 1 else key", "    return matched[0] if matched else key", [DECL_FOR_T]),
 ("--key가 쓴 쪽을 안 찾는다", WO, "        writer, writer_at, writer_problem = writer_of(value, deps.classes)", "        writer, writer_at, writer_problem = \"\", \"\", \"\"", [WALK_KEY_T, BOARD_KEY_T]),
 ("--key가 빈 자리를 안 본다", WO, "        arrays, objects = empties(value)", "        arrays, objects = [], []", [WALK_KEY_T, BOARD_KEY_T]),
 ("--key가 키 없음을 대상 키로 삼는다", WO, "    elif raw is None:\n        pick = TargetPick(problem=", "    elif False:\n        pick = TargetPick(problem=", [WALK_KEY_T]),
 ("case walk가 --key를 안 쓴다", MN, "            state = await (walk_from_key(case, args.key, deps) if args.key else walk_only(case, deps))", "            state = await walk_only(case, deps)", [BOARD_KEY_T]),
 ("case walk가 셋 중 둘을 받는다", MN, "    if sum(bool(x) for x in (args.case_id, args.target, args.key)) != 1:", "    if bool(args.case_id) == bool(args.target):", [CLI_ARGS_T]),
]


# ── 12a-R3-5c ① — 쓴 쪽은 문서 목록(행) 밖의 잎에서만, identity는 개수까지 ──
WRITER_ROWS_T = "tests/application/test_intake_map.py::test_쓴_쪽은_문서_목록_밖의_잎에서만_찾는다"
IDENT_COUNT_T = "tests/application/test_intake_map.py::test_identity가_같은_값_둘이면_그_값이_두_번_든_객체만_맞는다"
WALK_ROWS_T = "tests/application/test_walk.py::test_걷기의_입력도_행_안의_클래스_이름을_쓴_쪽으로_안_삼는다"
LC_ALL_T = "tests/test_local_case.py::test_그룹과_제목이_같은_배지와_행_안의_클래스_이름_미끼"
BOARD_ALL_T = "tests/test_board_walk.py::test_그룹과_제목이_같은_배지는_그_값이_한_번_든_키와_안_맞는다"
CASES += [
 ("행 안의 잎도 쓴 쪽으로 본다", IM, "        if value and all(isinstance(r, dict) for r in value):\n            return\n", "", [WRITER_ROWS_T, WALK_ROWS_T, BOARD_SLASH_T]),
 ("identity를 집합으로 비교한다", IM, "        if values and all(leaves[v] >= n for v, n in Counter(values).items()):", "        if values and all(leaves[v] >= 1 for v in values):", [IDENT_COUNT_T, BOARD_ALL_T]),
 ("측정판에 그룹=제목 배지가 없다", LC, "+ [{\"group\": \"ALL\", \"title\": \"ALL\",", "+ [{\"group\": \"ALL\", \"title\": \"NONE\",", [LC_ALL_T, BOARD_ALL_T]),
 ("측정판 미끼 키에 그룹=제목 값이 없다", LC, "\"source\": \"MES\", \"scope\": \"ALL\"}", "\"source\": \"MES\"}", [LC_ALL_T]),
 ("측정판 행 안의 라벨이 클래스 이름이 아니다", LC, "\"v\": i, \"view\": \"Overview\"}", "\"v\": i, \"view\": \"overview\"}", [LC_ALL_T]),
]


# ── 12a-R3-5c ② — 판정 턴: 조각 뒤 멈춤·빈 응답·유휴 상한, 판정 프롬프트의 사슬 중간 홉 접기 ──
ADAPTER_T = "tests/infrastructure/test_llm_adapters.py::test_스트림의_조각_수와_종료_사유가_답에_남는다"
STALL_T = "tests/application/test_lead.py::test_조각이_온_뒤의_멈춤은_본문이_없어도_시간_초과가_아니라_같은_질문으로_한_번_다시_묻는다"
EMPTY_T = "tests/application/test_lead.py::test_빈_응답은_종료_사유와_무관하게_같은_질문으로_한_번_다시_묻는다"
IDLE_T = "tests/config/test_schema_app.py::test_판정_역할의_유휴_상한_기본은_게이트웨이_유휴_끊김_바로_아래다"
FOLD_T = "tests/application/test_briefing.py::test_판정_프롬프트는_사슬_중간_홉의_본문을_접고_대상_키와_멈춘_홉은_남기며_접힌_id는_인용할_수_있다"
CASES += [
 ("성공한 답에 조각 수와 종료 사유를 안 남긴다", LCM, "                        chunks=len(parts), finish_reason=str(metadata.get(\"finish_reason\") or \"\"), **_tokens(usage)), None", "                        ), None", [ADAPTER_T]),
 ("실패한 답에 조각 수를 안 남긴다", LCM, "                              chunks=len(parts), finish_reason=str(metadata.get(\"finish_reason\") or \"\"), **_tokens(usage))", "                              )", [ADAPTER_T]),
 ("조각이 온 뒤의 멈춤도 시간 초과다", LD, "timed_out = _is_timeout(last.error or \"\") and not reply.chunks", "timed_out = _is_timeout(last.error or \"\")", [STALL_T]),
 ("빈 응답을 고칠 글로 다시 묻는다", LD, "                last = Parsed(False, error=f\"빈 응답(조각 {reply.chunks}개, 종료 사유 {reply.finish_reason or '모름'})\")\n                kind = \"length\" if reply.finish_reason == \"length\" else \"empty\"", "                last = Parsed(False, error=f\"빈 응답(조각 {reply.chunks}개, 종료 사유 {reply.finish_reason or '모름'})\")\n                kind = \"format\"", [EMPTY_T]),
 ("빈 응답을 다시 안 묻는다", LD, "                kind = \"length\" if reply.finish_reason == \"length\" else \"empty\"\n                if kind == \"length\":", "                kind = \"length\" if reply.finish_reason == \"length\" else \"empty\"\n                timed_out = True\n                if kind == \"length\":", [EMPTY_T]),
 ("빈 응답을 형식 오류로 본다", LD, "            elif not (reply.text or \"\").strip():", "            elif False:", [EMPTY_T]),
 ("판정 역할에 유휴 상한 기본이 없다", SAP, "_ROLE_DEFAULTS: dict[str, dict] = {\"conclude\": {\"response_format\": \"none\", \"stream_idle_s\": 170.0}}", "_ROLE_DEFAULTS: dict[str, dict] = {\"conclude\": {\"response_format\": \"none\"}}", [IDLE_T]),
 ("판정 턴이 사슬 중간 홉을 안 접는다", B, "            \"evidence\": evidence_block(state, budget=evidence_budget, fold_chain=True),", "            \"evidence\": evidence_block(state, budget=evidence_budget),", [FOLD_T]),
 ("멈춘 홉의 본문도 접는다", B, "    keep = {state.walk.stop_at} | {e for t in state.plan_tasks if t.id == \"t-1\" for e in t.result_evidence_ids}", "    keep = {e for t in state.plan_tasks if t.id == \"t-1\" for e in t.result_evidence_ids}", [FOLD_T]),
]


# ── 12a-R3-5c ③ — 인용한 코드 증거의 레포가 component의 레포와 다르면 caveat ──
CAVEAT_T = "tests/application/test_verdict.py::test_component의_근거로_인용한_코드가_다른_레포의_것이면_그_레포의_서비스를_후보로_caveat에_적는다"
CASES += [
 ("인용한 코드의 레포를 안 본다", ND, "            if repo and repo != home:", "            if False:", [CAVEAT_T]),
 ("verify가 코드 레포 caveat를 안 건다", ND, "        verdict = caveat_code_repos(verdict, plan_tasks=state.plan_tasks, service_repos=deps.service_repos)\n", "", [CAVEAT_T]),
 ("코드 증거의 레포 인자를 안 본다", ND, "            repo = str(made.params.get(\"repo\") or service_repos.get(str(made.params.get(\"service\", \"\")), \"\"))", "            repo = str(service_repos.get(str(made.params.get(\"service\", \"\")), \"\"))", [CAVEAT_T]),
 ("그 레포의 서비스를 후보로 안 적는다", ND, "의 코드다 — 그 레포의 서비스 {others}도 후보\")", "의 코드다\")", [CAVEAT_T]),
]


# ── 12a-R3-5d ①-a — 레포 가르기는 모든 홉에, 값 없는 홉의 멈춤 문구 ──
SPLIT_ALL_T = "tests/application/test_walk.py::test_정상_홉의_쓴_쪽도_키_선언으로_레포를_가르고_못_가르면_둘_다_후보다"
NOVALUE_T = "tests/application/test_walk.py::test_값이_없는_홉에서_멈추면_키가_없다_또는_0행이라_적는다"
CASES += [
 ("정상 홉의 쓴 쪽을 안 가른다", WK, "                    next_branches, (_, shown, cands) = [], split(w, name, walking=False)", "                    next_branches, shown, cands = [], who(w), tuple(x for _, s in homes(w) for x in s)", [SPLIT_ALL_T, BOARD_C1_T]),
 ("정상 홉의 주 줄이 걷는다고 말한다", WK, "{'둘 다 걷는다' if walking else '둘 다 후보'}", "'둘 다 걷는다'", [SPLIT_ALL_T]),
 ("같은 주 줄을 두 번 적는다", WK, "        if note not in notes:\n            notes.append(note)", "        notes.append(note)", [SPLIT_ALL_T]),
 ("키 없음을 쓴 쪽 모름이라 한다", WK, "            stopped = (f\"키가 없다 — {stop_hop.key}\" if stop_hop.status == \"없음\"", "            stopped = (f\"키가 없다 — {stop_hop.key}\" if False", [NOVALUE_T]),
 ("0행을 쓴 쪽 모름이라 한다", WK, "                       else f\"0행 — {stop_hop.key}(값이 비어 쓴 쪽을 알 수 없다)\" if stop_hop.status == \"0행\"", "                       else f\"0행 — {stop_hop.key}(값이 비어 쓴 쪽을 알 수 없다)\" if False", [NOVALUE_T]),
]


# ── 12a-R3-5d ①-b — 번역의 공유/못 가름, 연결 확인에 걷기 키, 걷기와 어긋남, 후보의 토픽 ──
XLATE_REPO_T = "tests/application/test_verdict.py::test_번역은_레포_지도로_한_레포_공유와_두_레포_못_가름을_가른다"
XLATE_NODE_T = "tests/application/test_verdict.py::test_verify_노드가_번역에_레포_지도를_넘긴다"
LINKED_T = "tests/application/test_verdict.py::test_걷기_홉의_키를_인용한_최상위는_연결이_확인된_것이다"
DISAGREE_T = "tests/application/test_verdict.py::test_판정이_걷기가_멈춘_자리와_어긋나면_caveat에_멈춘_홉의_서비스를_후보로_적는다"
TOPIC_ALT_T = "tests/application/test_verdict.py::test_후보의_component가_케이스에_나온_토픽과_같으면_통과하고_그_밖의_서비스_아닌_후보는_재작성_없이_제외한다"
CASES += [
 ("번역이 레포 지도를 안 본다", ND, "            shared = (len({service_repos.get(s, s) for s in candidates}) == 1) if service_repos else link.component in resolved", "            shared = link.component in resolved", [XLATE_REPO_T]),
 ("verify가 번역에 레포 지도를 안 넘긴다", ND, "walk=state.walk, service_repos=deps.service_repos)", "walk=state.walk)", [XLATE_NODE_T, CLS_T]),
 ("걷기 홉의 키를 연결로 안 본다", ND, "    linked = [k for k in [target.key, *(h.key for h in (walk.hops if walk is not None else []))] if k]", "    linked = [k for k in [target.key] if k]", [LINKED_T]),
 ("verify가 연결 확인에 걷기를 안 넘긴다", ND, "evidence=state.evidence, walk=state.walk)", "evidence=state.evidence)", [LINKED_T]),
 ("걷기와 어긋나도 caveat가 없다", ND, "    if stop is None or component not in components or component in stop.candidates:", "    if True:", [DISAGREE_T]),
 ("정상으로 본 홉을 안 적는다", ND, "    if normal is not None:\n        note +=", "    if False:\n        note +=", [DISAGREE_T]),
 ("입력을 안 본 멈춤에서도 어긋났다 한다", ND, "or not walk.stopped.startswith(\"입력\"):", ":", [DISAGREE_T]),
 ("케이스의 토픽을 component로 안 받는다", ND, "        if component in topics:\n            return None", "        if False:\n            return None", [TOPIC_ALT_T]),
 ("서비스 아닌 후보를 되묻는다", ND, "            verdict = drop_foreign_alternates(verdict, component_problem)", "            pass", [TOPIC_ALT_T]),
]


# ── 12a-R3-5d ② — length도 1회 다시, usage, 트레이스 머리의 턴 줄 ──
TD = ROOT / "src/application/trace_digest.py"
USAGE_T = "tests/infrastructure/test_llm_adapters.py::test_게이트웨이가_실은_usage가_답에_남는다"
STATS_T = "tests/application/test_lead.py::test_턴의_조각_수_종료_사유_토큰이_트레이스로_간다"
TRACE_TURN_T = "tests/test_cli.py::test_트레이스가_턴의_조각_수_종료_사유_토큰을_적는다"
DIGEST_TURN_T = "tests/application/test_trace_digest.py::test_요약_머리줄에_턴의_조각_수_종료_사유_토큰이_붙는다"
CASES += [
 ("스트림의 usage를 안 읽는다", LCM, "                    usage = getattr(chunk, \"usage_metadata\", None) or usage\n", "", [USAGE_T]),
 ("비스트림의 usage를 안 읽는다", LCM, "                usage = getattr(message, \"usage_metadata\", None) or {}\n", "                usage = {}\n", [USAGE_T]),
 ("성공한 답에 토큰을 안 싣는다", LCM, "finish_reason=str(metadata.get(\"finish_reason\") or \"\"), **_tokens(usage)), None", "finish_reason=str(metadata.get(\"finish_reason\") or \"\")), None", [USAGE_T]),
 ("턴 통계를 트레이스에 안 넘긴다", LD, "        _tell(on_exchange, asked, text, failure, latency, waited, source, note, stats)", "        _tell(on_exchange, asked, text, failure, latency, waited, source, note, None)", [STATS_T]),
 ("성공한 턴의 통계를 안 만든다", LD, "            stats = {\"chunks\": reply.chunks, \"finish_reason\": reply.finish_reason, \"input_tokens\": reply.input_tokens, \"output_tokens\": reply.output_tokens,\n                     \"schema\": schema_label(use_schema), **({\"extra_body\": list(reply.extra_body)} if reply.extra_body else {})}", "            stats = {\"chunks\": reply.chunks, \"finish_reason\": reply.finish_reason, \"input_tokens\": reply.input_tokens, \"output_tokens\": reply.output_tokens,\n                     \"schema\": schema_label(use_schema), **({\"extra_body\": list(reply.extra_body)} if reply.extra_body else {})} if reply.status == \"error\" else None", [STATS_T]),
 ("트레이스 머리에 턴 줄이 없다", MN, "            took += f\"턴: 조각 {stats.get('chunks', 0):,} · 종료 {stats.get('finish_reason') or '모름'} · {tokens}{schema}\\n\"", "            pass", [TRACE_TURN_T]),
 ("토큰을 모르는데 0으로 적는다", MN, "                      if stats.get(\"input_tokens\") or stats.get(\"output_tokens\") else \"토큰 모름\")", "                      if True else \"토큰 모름\")", [TRACE_TURN_T]),
 ("요약이 턴 줄을 안 올린다", TD, "           + (f\" · {turn}\" if turn else \"\")\n", "", [DIGEST_TURN_T]),
]


# ── 12a-R3-5d ③ — 상속: 부모 클래스의 자원과 파일 ──
INHERIT_RES_T = "tests/infrastructure/test_deployed_code.py::test_code_resources는_부모_클래스의_멤버_자원까지_세고_어느_부모의_것인지_적는다"
INHERIT_SCOPE_T = "tests/infrastructure/test_deployed_code.py::test_filter_lines의_범위와_컴포넌트_링크에_부모_클래스_파일이_든다"
CASES += [
 ("부모 클래스의 멤버 자원을 안 센다", QYP, "    members = own + reached", "    members = list(own)", [INHERIT_RES_T, BOARD_C1_T]),
 ("부모를 한 단계만 따라간다", QYP, "        stack += [e.dst for e in index.edges_from(base, \"inherits\")]\n", "", [INHERIT_RES_T]),
 ("순환 상속에서 자기 자신으로 돌아온다", QYP, "    seen = {sid}\n    stack = [e.dst for e in index.edges_from(sid, \"inherits\")]", "    seen = set()\n    stack = [e.dst for e in index.edges_from(sid, \"inherits\")]", [INHERIT_RES_T]),
 ("부모 포함 줄이 없다", QYP, "        lines.append(f\"  부모 클래스의 자원 포함: {', '.join(index.symbols[b].qualname for b in bases)}\"\n                     + (f\" · 진입에서 안 닿은 부모 메서드 {skipped}개 뺌\" if skipped else \"\"))\n", "", [INHERIT_RES_T]),
 ("단일값 범위에 부모 파일이 없다", DCP, "        for mid in reached:\n            path = self._index.symbols[mid].file", "        for mid in []:\n            path = self._index.symbols[mid].file", [INHERIT_SCOPE_T]),
 ("부모 파일의 get을 링크로 안 본다", DCP, "        literals, variables = component_names(\"\\n\".join(snap.get(path, \"\") for path in files))", "        literals, variables = component_names(snap[sym.file])", [INHERIT_SCOPE_T]),
]


# ── 12a-R3-5d ④-a — Kafka 포인터 읽기: 포트·stub·실어댑터·등재·증거는 세기만 ──
PTS = ROOT / "src/domain/ports.py"
PORT_MSG_T = "tests/domain/test_ports.py::test_포인터_메시지_한_건을_읽을_수_있다"
PORT_SURF_T = "tests/domain/test_actions.py::test_등재_목록이_포트_표면_안에_있다"
ACT_MSG_T = "tests/domain/test_actions.py::test_포인터_메시지_읽기가_등재돼_있고_본문은_증거에_안_싣는다"
KI_FOUND_T = "tests/infrastructure/test_kafka_inspector.py::test_message_at은_포인터의_그_메시지_한_건만_읽고_그룹에_안_들어간다"
KI_RANGE_T = "tests/infrastructure/test_kafka_inspector.py::test_message_at은_보존_범위_밖이면_없다고_하고_오류가_아니다"
KI_HOLE_T = "tests/infrastructure/test_kafka_inspector.py::test_message_at은_압축으로_빠진_오프셋의_다음_레코드를_그_메시지라_하지_않는다"
KI_STALL_T = "tests/infrastructure/test_kafka_inspector.py::test_message_at은_브로커가_안_주면_빈_응답_셋_뒤_실패로_답한다"
STUB_MSG_T = "tests/infrastructure/test_stubs.py::test_stub_kafka는_포인터의_메시지_한_건을_주고_보존_범위_밖이면_없다고_한다"
RP_MSG_T = "tests/application/test_runner_probe.py::test_포인터_메시지_읽기의_증거는_크기와_행_요약만이고_본문은_안_싣는다"
CAT_MSG_T = "tests/application/test_briefing.py::test_걷기의_포인터_읽기는_리드_목록에_없다"
CASES += [
 ("포트에 포인터 읽기가 없다", PTS, "    async def message_at(self, topic: str, partition: int, offset: int) -> ProbeResult:\n        \"\"\"포인터(토픽·파티션·오프셋)가 가리키는 메시지 **한 건**(R3-5d ④).", "    async def message_at_(self, topic: str, partition: int, offset: int) -> ProbeResult:\n        \"\"\"포인터(토픽·파티션·오프셋)가 가리키는 메시지 **한 건**(R3-5d ④).", [PORT_MSG_T, PORT_SURF_T]),
 ("포인터 읽기가 등재 목록에 없다", AC, "    \"kafka.message_at\":    (\"kafka\", \"message_at\",    (\"topic\", \"partition\", \"offset\"), ()),\n", "", [ACT_MSG_T]),
 ("본문을 안 싣는 읽기 목록이 비었다", AC, "SUMMARY_ONLY = frozenset({\"kafka.message_at\"})", "SUMMARY_ONLY = frozenset()", [ACT_MSG_T, RP_MSG_T]),
 ("포인터 읽기의 본문을 증거에 싣는다", RP, "        elif task.action in SUMMARY_ONLY:", "        elif False:", [RP_MSG_T]),
 ("요약 줄은 여전히 원본 repr이다", RP, "            summary=aside + head,", "            summary=aside + _summarize(result.data),", [RP_MSG_T]),
 ("범위 밖 오프셋을 읽으러 간다", KI, "            if not begin <= offset < end:", "            if False:", [KI_RANGE_T]),
 ("압축된 오프셋의 다음 레코드를 그 메시지라 한다", KI, "            if record.offset != offset:", "            if False:", [KI_HOLE_T]),
 ("브로커가 안 주면 바로 포기한다", KI, "                    if empties >= EMPTY_POLLS:          # 한 건도 안 오면 tail과 같은 기준으로 그만둔다", "                    if True:          # 한 건도 안 오면 tail과 같은 기준으로 그만둔다", [KI_STALL_T]),
 ("메시지 크기를 안 센다", KI, "\"bytes\": len(record.value or b\"\")}", "\"bytes\": 0}", [KI_FOUND_T]),
 ("스텁이 보존 시작을 무시한다", ST, "        begin, end = self._begins[topic], self._ends[topic]\n", "        begin, end = 0, self._ends[topic]\n", [STUB_MSG_T]),
 ("스텁이 범위 밖에도 메시지를 지어낸다", ST, "        if not begin <= int(offset) < end:", "        if False:", [STUB_MSG_T]),
 ("리드 목록에 포인터 읽기가 보인다", B, "        if name in _RENDERED_SEPARATELY or name in _WALK_READS or name in hide:", "        if name in _RENDERED_SEPARATELY or name in hide:", [CAT_MSG_T]),
]


# ── 12a-R3-5d ④-b — 걷기의 메시지 포인터 홉·발행 선언·측정판 ──
WALK_MSG_T = "tests/application/test_walk.py::test_포인터가_있으면_그_메시지_한_건을_입력으로_읽고_정상이면_다_정상_비었으면_거기서_멈춘다"
WALK_GONE_T = "tests/application/test_walk.py::test_포인터의_메시지가_보존_범위_밖이면_키를_만든_메시지가_토픽에_없다고_멈추고_다음_칸은_지금_오는_것이_먼저다"
WALK_NONE_T = "tests/application/test_walk.py::test_포인터가_없으면_그_사실만_적고_나쁜_입력의_쓴_쪽으로_내려가면_그_키_값의_포인터를_따라간다"
WALK_SAME_T = "tests/application/test_walk.py::test_메시지의_단일값도_읽는_쪽_코드_줄로_판정하고_그_줄의_함수가_첫_칸이다"
WALK_FAIL_T = "tests/application/test_walk.py::test_포인터_메시지_읽기가_실패하면_다_못_봤다"
INTAKE_PTR_T = "tests/application/test_intake_map.py::test_값_안의_포인터는_topic_partition_offset이_함께_든_객체이고_입구가_대상_키에_적는다"
PRODUCING_T = "tests/knowledge/test_flow.py::test_producing_map은_토픽마다_config로_발행을_선언한_서비스들이다"
LC_MSG_T = "tests/test_local_case.py::test_message_변형_셋은_원천_묶음_키_값에_포인터가_있고_그_메시지가_비었거나_지워졌거나_행이_전부_자리_표시다"
BOARD_MSG_T = "tests/test_board_walk.py::test_메시지_변형_빈_메시지는_메시지_홉에서_멈추고_다음_칸은_받는_클래스_본문_이은_컴포넌트_지금_오는_것이다"
BOARD_GONE_T = "tests/test_board_walk.py::test_메시지_변형_지워진_메시지는_키를_만든_메시지가_토픽에_없다이고_발행_선언은_config에서_온다"
CASES += [
 ("걷기가 포인터 메시지를 안 읽는다", WK, "        if not stopped and pointer:", "        if False:", [WALK_MSG_T]),
 ("범위 밖 메시지를 정상이라 한다", WK, "                elif not data.get(\"found\"):", "                elif False:", [WALK_GONE_T]),
 ("메시지 홉을 읽은 입력으로 안 센다", WK, "                    real += 1                                                          # 메시지도 읽은 입력이다 — 정상이면 \"입력이 다 정상\"에 든다\n", "", [WALK_MSG_T]),
 ("포인터 없음을 안 적는다", WK, "            none = \" · 포인터 없음\" if ev in pointerless else \"\"", "            none = \"\"", [WALK_NONE_T]),
 ("아래 홉으로 포인터를 안 들고 간다", WK, "pointer_of(_unwrap(raw)) if raw is not None else {}) for b in next_branches]", "{}) for b in next_branches]", [WALK_NONE_T]),
 ("메시지의 단일값을 안 본다", WK, "                    status, bad, carry = await judged(rows_of(boxed), status, bad, ev)", "                    pass", [WALK_SAME_T]),
 ("없음의 다음 칸이 지금 오는 것이 아니다", WK, "                rungs += [tail, *code]", "                rungs += [*code, tail]", [WALK_GONE_T]),
 ("메시지만 읽은 클래스의 다음 칸이 없다", WK, "at=(reader_at(text) if real or missed else None) or class_at(text))", "at=reader_at(text) if real or missed else class_at(text))", [WALK_MSG_T]),
 ("메시지 읽기 실패를 못 본 입력으로 안 센다", WK, "                    missed.append(f\"읽기 실패 {label}\")\n                    message_failed = message_failed or (got.error or \"증거 없음\").splitlines()[0][:80]\n                elif not data.get(\"found\"):", "                    message_failed = message_failed or (got.error or \"증거 없음\").splitlines()[0][:80]\n                elif not data.get(\"found\"):", [WALK_FAIL_T]),
 ("입구가 포인터를 안 적는다", IM, "                                empty=arrays, empty_objects=objects, pointer=pointer_of(value),", "                                empty=arrays, empty_objects=objects,", [INTAKE_PTR_T]),
 ("포인터가 행 안의 것도 집는다", IM, "        if value and all(isinstance(r, dict) for r in value):\n            return\n        for i, v in enumerate(value):\n            yield from _objects(v, f\"{path}[{i}]\")", "        for i, v in enumerate(value):\n            yield from _objects(v, f\"{path}[{i}]\")", [INTAKE_PTR_T]),
 ("--key가 포인터를 안 적는다", WO, "empty=arrays, empty_objects=objects, pointer=pointer_of(value), writer=writer,", "empty=arrays, empty_objects=objects, writer=writer,", [WALK_KEY_T]),
 ("발행 선언을 코드 추정에서도 센다", FLW, "        if e.get(\"relation\") == \"produces\" and e.get(\"origin\") == \"config\" and src.get(\"type\") == \"service\" and dst.get(\"label\") in out:", "        if e.get(\"relation\") == \"produces\" and src.get(\"type\") == \"service\" and dst.get(\"label\") in out:", [PRODUCING_T]),
 ("걷기 노드가 발행 선언을 안 넘긴다", ND, "                                  topic_producers=deps.topic_producers, subscriptions=deps.subscriptions, lookup=deps.filter_lines,", "                                  subscriptions=deps.subscriptions, lookup=deps.filter_lines,", [WALK_KEY_T]),
 ("어긋남 caveat가 메시지 홉의 발행 선언을 안 적는다", ND, "    where = f\"쓴 쪽 {stop.writer} [{', '.join(stop.candidates)}]\" if stop.writer else stop.service", "    where = f\"쓴 쪽 {stop.writer} [{', '.join(stop.candidates)}]\"", [DISAGREE_T]),
 ("메시지 홉의 발행 선언이 표에 안 보인다", CS, "        who = (self.writer + (f\" [{self.service}]\" if self.service else \"\")) if self.writer else (self.service or \"—\")", "        who = (self.writer + (f\" [{self.service}]\" if self.service else \"\")) if self.writer else \"—\"", [WALK_MSG_T]),
 ("CLI가 발행 선언을 안 넘긴다", MN, "topic_producers=flow.producing_map(flow_graph),\n                              subscriptions=flow.consuming_map(flow_graph), peer=peer, clock=_wall_clock(args, env))", "subscriptions=flow.consuming_map(flow_graph), peer=peer, clock=_wall_clock(args, env))", [BOARD_GONE_T]),
 ("측정판에 포인터가 없다", LC, "\"offset\": _POINTER_OFFSET[l]}} if variant in _MESSAGE_VARIANTS else {})},", "\"offset\": _POINTER_OFFSET[l]}} if False else {})},", [LC_MSG_T, BOARD_MSG_T]),
]


# ── 12a-R3-5d ⑤ — 결함 아님(not_a_defect)은 걷기가 지킨다 ──
ICP = ROOT / "config/prompts/investigate-conclude.md"
VOCAB_T = "tests/domain/test_verdict_model.py::test_degraded는_판정_어휘에_있지만_LLM_어휘에는_없다"
MODEL_NAD_T = "tests/domain/test_verdict_model.py::test_결함_아님은_root_cause_없이_basis로_서고_root_cause가_있으면_거부한다"
LEAD_NAD_T = "tests/application/test_lead.py::test_결함_아님_판정은_root_cause_없이_basis를_요구한다"
VERIFY_NAD_T = "tests/application/test_verdict.py::test_결함_아님은_걷기가_다_정상에서_멈췄고_나쁨이_없고_basis가_코드와_입력_증거를_함께_인용할_때만_지나고_확신_상한은_medium"
CITE_NAD_T = "tests/application/test_verdict.py::test_basis의_태스크_id도_그_태스크의_유일한_증거_id로_고친다"
EXAMPLE_NAD_T = "tests/application/test_verdict.py::test_판정_예시와_프롬프트가_결함_아님과_basis를_말한다"
CASES += [
 ("결함 아님이 판정 어휘에 없다", CS, "                      \"external\", \"inconclusive\", \"degraded\", \"not_a_defect\"]", "                      \"external\", \"inconclusive\", \"degraded\"]", [VOCAB_T, MODEL_NAD_T]),
 ("결함 아님에 root_cause가 있어도 선다", CS, "        if self.verdict_type == \"not_a_defect\" and self.root_cause is not None:", "        if False:", [MODEL_NAD_T]),
 ("리드가 결함 아님에 basis 없이 낸다", LD, "        if self.verdict_type == \"not_a_defect\" and (self.root_cause is not None or not self.basis):", "        if False:", [LEAD_NAD_T]),
 ("결함 아님 조건을 안 본다", ND, "            problems += not_a_defect_problems(verdict, walk=state.walk, plan_tasks=state.plan_tasks)", "            pass", [VERIFY_NAD_T]),
 ("걷기 없는 결함 아님을 지난다", ND, "        return [\"결함 아님은 걷기가 있을 때만 — 걷기가 없다(입구가 키나 쓴 쪽을 못 골랐다)\"]", "        return []", [VERIFY_NAD_T]),
 ("멈춤이 다 정상이 아니어도 결함 아님을 지난다", ND, "    if not (walk.stopped.startswith(\"입력이 다 정상\") or emptied):", "    if False:", [VERIFY_NAD_T]),
 ("홉 표의 나쁨을 안 본다", ND, "    bad = [h.key for h in walk.hops if h.status.startswith(\"나쁨\")]", "    bad = [h.key for h in walk.hops if False]", [VERIFY_NAD_T]),
 ("코드 증거 없이도 지난다", ND, "    if not cited & set(code_ids):\n        problems.append(f\"basis에 멈춘 클래스", "    if False:\n        problems.append(f\"basis에 멈춘 클래스", [VERIFY_NAD_T]),
 ("입력 증거 없이도 지난다", ND, "    if not cited & set(input_ids):", "    if False:", [VERIFY_NAD_T]),
 ("결함 아님의 확신 상한이 없다", ND, "    if verdict.verdict_type != \"not_a_defect\" or verdict.confidence != \"high\":", "    if True:", [VERIFY_NAD_T]),
 ("강등이 결함 아님을 그대로 둔다", ND, "    if verdict.verdict_type == \"not_a_defect\":\n        verdict_type = \"inconclusive\"\n", "", [VERIFY_NAD_T]),
 ("basis의 태스크 id를 안 고친다", ND, "    basis = fix(CauseLink(component=\"basis\", evidence_ids=list(verdict.basis))).evidence_ids if verdict.basis else list(verdict.basis)", "    basis = list(verdict.basis)", [CITE_NAD_T]),
 ("basis의 없는 id를 안 잡는다", ND, "    for evidence_id in verdict.basis:\n        if evidence_id not in citable:", "    for evidence_id in []:\n        if evidence_id not in citable:", [VERIFY_NAD_T]),
 ("예시에 결함 아님이 없다", B, "| external | not_a_defect | inconclusive 중 하나>", "| external | inconclusive 중 하나>", [EXAMPLE_NAD_T]),
 ("프롬프트가 결함 아님을 설명하지 않는다", ICP, "- `not_a_defect`는 걷기가 `입력이 다 정상`에서 멈췄고 홉 표에 `나쁨`이 없을 때만 — 비어 있는 것이 그 클래스 코드의 의도된 결과일 때다. `root_cause`\n  없이 `basis`에 멈춘 클래스의 코드 증거 id와 그 클래스의 비지 않은 입력 증거 id를 **함께** 적어라(코드가 걷기와 대조한다).\n", "", [EXAMPLE_NAD_T]),
]


# ── 12a-R3-5e ① — 사이트가 덮은 같은 값의 둘째 행도 그 관계로 config 엣지 ──
SITE_DUP_T = "tests/knowledge/test_flow.py::test_같은_값을_다른_key_path로_덮은_둘째_행도_그_관계로_config_엣지를_단다"
CASES += [
 ("같은 값의 둘째 행에 엣지를 안 단다", FLW, "        if existing is None:\n            existing = {\"id\": new_id, \"label\": value, \"type\": kind, \"source_file\": \"config(site)\",", "        if existing is not None:\n            continue\n        if existing is None:\n            existing = {\"id\": new_id, \"label\": value, \"type\": kind, \"source_file\": \"config(site)\",", [SITE_DUP_T, BOARD_GONE_T]),
 ("둘째 행의 엣지를 두 번 단다", FLW, "            if any(e[\"source\"] == source and rename.get(e[\"target\"], e[\"target\"]) == new_id and e[\"relation\"] == relation\n                   and e.get(\"origin\") == \"config\" for e in links):\n                continue\n", "", [SITE_DUP_T]),
 ("측정판 사이트 층이 발행 토픽을 안 덮는다", LC, "\"consumer\": {\"group_id\": \"gumi-mx-core\", \"topic\": {\"topic3\": \"gumi.alarm.audit\"}},\n                            \"producer\": {\"topic\": {\"topic2\": \"gumi.alarm.audit\"}}}}},", "\"consumer\": {\"group_id\": \"gumi-mx-core\", \"topic\": {\"topic3\": \"gumi.alarm.audit\"}}}}},", [LC_MSG_T, BOARD_GONE_T]),
]


# ── 12a-R3-5e ② — 진입에서 호출 그래프로 닿는 부모 메서드의 자원만 ──
REACH_T = "tests/infrastructure/test_deployed_code.py::test_code_resources는_진입에서_호출_그래프로_닿는_부모_메서드의_자원만_센다"
CASES += [
 ("호출 그래프로 안 좁힌다", QYP, "    reached = [m for m in parents if m in seen]", "    reached = list(parents)", [REACH_T, INHERIT_SCOPE_T]),
 ("호출 없는 부모 메서드를 진입으로 안 잡는다", QYP, "    roots = own + [m for m in parents if not index.edges_to(m, \"calls\")]", "    roots = list(own)", [INHERIT_RES_T]),
 ("뺀 메서드 수를 안 적는다", QYP, "                     + (f\" · 진입에서 안 닿은 부모 메서드 {skipped}개 뺌\" if skipped else \"\"))", "                     )", [REACH_T]),
 ("단일값 범위가 전 조상 파일이다", DCP, "        _, reached, _ = qy.reachable_members(self._index, found[0])\n        for mid in reached:", "        for mid in [m.id for b in qy.ancestors(self._index, found[0]) for m in self._index.symbols if m.class_id == b]:", [INHERIT_SCOPE_T]),
]


# ── 12a-R3-5e ③ — get(<변수>)를 인자 기본값 리터럴로 잇는다 ──
DEFAULT_LINK_T = "tests/infrastructure/test_deployed_code.py::test_get_변수는_인자_기본값_리터럴로_잇되_범위_안_호출이_그_인자를_넘기면_안_잇는다"
FILTER_T = "tests/infrastructure/test_deployed_code.py::test_filter_lines는_이_사이트의_등록이_가리키는_클래스_파일을_범위로_비교식을_먼저_뽑아_단일값_전부와_맞춘다"
CASES += [
 ("기본값 리터럴로 안 잇는다", DCP, "        default_values = {_param_defaults(d).get(param) for d in defs} - {None}", "        default_values = set()", [DEFAULT_LINK_T, FILTER_T]),
 ("호출이 넘긴 값을 안 본다", DCP, "            if called_name(call) != name:\n                continue", "            if True:\n                continue", [DEFAULT_LINK_T]),
 ("다른 리터럴 둘을 하나로 잇는다", DCP, "        return next(iter(values)) if len(values) == 1 else None", "        return next(iter(values))", [DEFAULT_LINK_T]),
 ("이은 변수를 여전히 못 이음으로 센다", DCP, "        unlinked = [f\"변수 {v}\" for v in variables if v not in linked_vars]", "        unlinked = [f\"변수 {v}\" for v in variables]", [FILTER_T]),
]

# ── 12a-R3-5e ④ — 잘린 인용은 되묻지 않고 코드가 caveat ──
TRUNC_T = "tests/application/test_verdict.py::test_잘린_증거_인용은_되묻지_않고_코드가_caveat를_단다"
TRUNC_NODE_T = "tests/application/test_verdict.py::test_verify_노드는_잘린_인용에_caveat를_달고_되묻지_않는다"
CASES += [
 ("잘린 caveat을 노드가 안 거친다", ND, "        verdict = caveat_truncated(verdict, incomplete={e.id for e in state.evidence if not e.complete})", "        verdict = verdict", [TRUNC_NODE_T]),
 ("basis의 잘린 인용을 안 본다", ND, "    cited = [e for link in _links(verdict) for e in link.evidence_ids] + list(verdict.basis)", "    cited = [e for link in _links(verdict) for e in link.evidence_ids]", [TRUNC_T]),
 ("리드가 이미 적은 id에도 또 단다", ND, "if e in incomplete and not _id_mentioned(e, verdict.caveats)})", "if e in incomplete})", [TRUNC_T]),
]


# ── 12a-R3-5e ⑤ — 조각 메타데이터는 비지 않은 값만 덮는다 ──
USAGE_T = "tests/infrastructure/test_llm_adapters.py::test_게이트웨이가_실은_usage가_답에_남는다"
MERGE_T = "tests/infrastructure/test_llm_adapters.py::test_조각_메타데이터는_비지_않은_값만_덮는다"
CASES += [
 ("조각 메타데이터를 통째로 덮는다", LCM, "                    metadata = merge_metadata(metadata, getattr(chunk, \"response_metadata\", None))", "                    metadata = getattr(chunk, \"response_metadata\", None) or metadata", [USAGE_T]),
 ("빈 값이 이전 값을 지운다", LCM, "        return {**so_far, **{k: v for k, v in dict(fresh or {}).items() if v not in (None, \"\")}}", "        return {**so_far, **{k: v for k, v in dict(fresh or {}).items()}}", [MERGE_T]),
]

# ── 12a-R3-5e ⑥ — 레포 이름 번역, 못 본 멈춤 뒤의 상한, 메시지 읽기 시간 ──
REPO_T = "tests/application/test_verdict.py::test_번역은_레포_이름과_홉_표의_쓴_쪽_글자도_그_레포의_서비스로_바꾼다"
UNSEEN_T = "tests/application/test_verdict.py::test_걷기가_멈춘_자리를_못_봤으면_high는_medium이고_caveat에_그_멈춤이_남는다"
TIME_T = "tests/application/test_walk.py::test_시간_상한은_메시지_읽기에_쓴_시간을_빼고_잰다"
CASES += [
 ("레포 이름 component를 안 바꾼다", ND, "        if link.component in by_repo and link.component not in class_services:", "        if False:", [REPO_T]),
 ("홉 표의 쓴 쪽 글자를 레포로 안 본다", ND, "        if len(h.candidates) > 1 and h.service and h.service not in by_repo:", "        if False:", [REPO_T]),
 ("못 본 멈춤에 상한을 안 건다", ND, "    if not (stopped.startswith(UNSEEN_STOPS) or \" 상한 — \" in stopped or \"의 자원을 못 읽었다 — \" in stopped):\n        return verdict", "    if True:\n        return verdict", [UNSEEN_T]),
 ("본 멈춤에도 상한을 건다", ND, "    if not (stopped.startswith(UNSEEN_STOPS) or \" 상한 — \" in stopped or \"의 자원을 못 읽었다 — \" in stopped):\n        return verdict", "    if False:\n        return verdict", [UNSEEN_T]),
 ("verify 노드가 못 본 멈춤 상한을 안 거친다", ND, "            capped = cap_not_a_defect(cap_unread_upstream(cap_unseen_stop(\n                cap_unlinked_key(capped, target=state.target or TargetPick(), evidence=state.evidence, walk=state.walk), walk=state.walk), walk=state.walk))", "            capped = cap_not_a_defect(cap_unread_upstream(cap_unlinked_key(capped, target=state.target or TargetPick(), evidence=state.evidence, walk=state.walk), walk=state.walk))", [UNSEEN_T]),
 ("메시지 읽기 시간을 상한에서 안 뺀다", WK, "                aside += elapsed() - before", "                aside += 0.0", [TIME_T]),
]

# ── 12a-R3-5f ① — 사이트 행의 정체는 (종류, key_path, 서비스) ──
BASE_ROW_T = "tests/knowledge/test_flow.py::test_base_있는_행은_그_값의_노드를_바꾸고_사이트_값이_이미_다른_노드면_합친다"
SITE_ROWS_T = "tests/knowledge/test_flow.py::test_site_rows는_서비스마다_그_서비스의_GBM_값과_견준다"
DCT_SITE_T = "tests/infrastructure/test_deployed_code.py::test_site_overrides는_GBM_값과_다른_것만_적는다"
CASES += [
 ("합칠 때 옛 노드를 안 뺀다", FLW, "            elif existing is not old:\n                nodes.remove(old)", "            elif existing is not old:\n                pass", [BASE_ROW_T]),
 ("서비스별 GBM 값을 안 본다", FLW, "            b = by_service.get((n.kind, n.key_path, svc)) if svc else any_value.get((n.kind, n.key_path))", "            b = any_value.get((n.kind, n.key_path))", [SITE_ROWS_T]),
 ("base가 갈리는 서비스를 한 행에 넣는다", FLW, "            split.setdefault(b, []).append(svc)", "            split.setdefault(None, []).append(svc)", [SITE_ROWS_T]),
 ("site_overrides가 옛 셈을 쓴다", D, "        return flowgraph.site_rows(mine, base)", "        return [{\"kind\": n.kind, \"key_path\": n.key_path, \"value\": n.value, \"base\": None, \"services\": sorted(n.services), \"relation\": n.relation} for n in sorted(mine, key=lambda n: (n.kind, n.key_path, n.value)) if n.value not in {b.value for b in base}]", [DCT_SITE_T]),
]

# ── 12a-R3-5f ② — get(<변수>)를 이름 단위로 잇는다 ──
CASES += [
 ("수신자에 리터럴 get이 없는 변수를 안 센다", DCP, "        variables += [v for v, lits in linked_vars.items() if v not in variables and any(r.component == lit for r in regs for lit in lits)]", "        variables += []", [FILTER_T]),
 ("super() 전달을 호출로 센다", DCP, "            if isinstance(passed, ast.Name) and caller in defs and passed.id == param:\n                continue", "            if False:\n                continue", [DEFAULT_LINK_T]),
 ("기본값은 첫 정의 것만 본다", DCP, "        default_values = {_param_defaults(d).get(param) for d in defs} - {None}", "        default_values = {_param_defaults(defs[0]).get(param)} - {None}", [DEFAULT_LINK_T, FILTER_T]),
 ("기본값이 갈려도 하나를 고른다", DCP, "                if len(default_values) != 1:\n                    return None", "                if not default_values:\n                    return None", [DEFAULT_LINK_T]),
]

# ── 12a-R3-5f ③ — 클래스 속성 리터럴은 그 클래스의 것 ──
IDX = ROOT / "src/knowledge/index.py"
QRY = ROOT / "src/knowledge/query.py"
INDEX_ATTR_T = "tests/knowledge/test_index.py::test_클래스_속성_리터럴은_모듈_별칭이_아니라_self_속성을_읽는_메서드에_가족_클래스마다_붙는다"
QUERY_ATTR_T = "tests/knowledge/test_query.py::test_resources는_self_속성_키를_질의_클래스의_MRO에서_가장_가까운_정의로_풀고_없으면_못_이음을_적는다"
BOARD_ATTR_T = "tests/test_board_walk.py::test_클래스_속성으로_키를_고르는_부모_메서드는_하위_클래스마다_자기_속성의_키만_읽는다"
CASES += [
 ("클래스 속성을 모듈 별칭으로 삼는다", IDX, "                        class_.attr_consts[t.id] = st.value.value", "                        self.mod.string_consts[t.id] = st.value.value", [INDEX_ATTR_T, BOARD_ATTR_T]),
 ("속성 자원을 자기 클래스에만 붙인다", IDX, "            stack += self.base_of.get(c, []) + self.sub_of.get(c, [])", "            pass", [INDEX_ATTR_T]),
 ("가장 가까운 정의만이 아니라 전부 싣는다", QRY, "            for o, r in cands:\n                if o == nearest:", "            for o, r in cands:\n                if True:", [QUERY_ATTR_T]),
 ("못 푼 속성을 조용히 뺀다", QRY, "                unresolved.setdefault(attr, set()).update(owners)", "                pass", [QUERY_ATTR_T, BOARD_ATTR_T]),
]

# ── 12a-R3-5f ④ — length 뒤 재질문에 짧게 한 줄 ──
EMPTY_RETRY_T = "tests/application/test_lead.py::test_빈_응답은_종료_사유와_무관하게_같은_질문으로_한_번_다시_묻는다"
CUT_RETRY_T = "tests/application/test_lead.py::test_길이_상한에서_깨진_답의_재질문에는_사유와_짧게가_같이_붙는다"
CASES += [
 ("length 뒤에도 같은 질문을 그대로 보낸다", LD, "                asked = brief_prompt(prompt) if briefed else prompt", "                asked = prompt", [EMPTY_RETRY_T]),
 ("깨진 긴 답의 재질문에 짧게를 안 붙인다", LD, "                if briefed:\n                    asked = brief_prompt(asked)", "                if False:\n                    asked = brief_prompt(asked)", [CUT_RETRY_T]),
]

# ── 12a-R3-5g ① — 속성 리터럴은 자원이 아니어도 정의다 ──
CONSTS_T = "tests/knowledge/test_index.py::test_클래스_속성_리터럴은_자원이_아니어도_클래스_심볼에_남고_빈_리터럴은_정의가_아니다"
LEGACY_ATTR_T = "tests/knowledge/test_query.py::test_옛_번들에_속성_리터럴이_없으면_전처럼_후보_중_가장_가까운_것을_고른다"
CASES += [
 ("속성 리터럴을 클래스 심볼에 안 둔다", IDX, "        if cls.attr_consts:\n            self.index.symbols[sym.id] = replace(self.index.symbols[sym.id], consts=tuple(sorted(cls.attr_consts.items())))", "        if False:\n            self.index.symbols[sym.id] = replace(self.index.symbols[sym.id], consts=tuple(sorted(cls.attr_consts.items())))", [CONSTS_T, QUERY_ATTR_T]),
 ("자원 아닌 정의를 못 이음으로 센다", QRY, "            nearest = next((q for q in order if ((q in owners) if legacy else (attr in consts[q]))), None)", "            nearest = next((q for q in order if q in owners), None)", [QUERY_ATTR_T, BOARD_ATTR_T]),
 ("옛 번들에서 전부 못 이음으로 본다", QRY, "    legacy = not any(consts.values())", "    legacy = False", [LEGACY_ATTR_T]),
]

# ── 12a-R3-5g ③ — 메시지 읽기 실패 뒤 건너뛰기 ──
SKIP_MSG_T = "tests/application/test_walk.py::test_메시지_읽기가_한_번_실패하면_같은_걷기의_다음_메시지_읽기는_건너뛴다"
CASES += [
 ("실패 뒤에도 메시지를 또 읽는다", WK, "            elif message_failed:", "            elif False:", [SKIP_MSG_T]),
]

# ── 12a-R3-5g ④-a — pandas 병합식 ──
MERGE_PAIRS_T = "tests/infrastructure/test_deployed_code.py::test_merge_pairs는_pandas_병합식의_키_필드와_how를_뽑는다"
CASES += [
 ("병합식을 안 뽑는다", DCP, "        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == \"merge\"):\n            continue", "        if True:\n            continue", [MERGE_PAIRS_T, FILTER_T]),
 ("키가 변수인 병합식도 뽑는다", DCP, "        if not left or not right or len(left) != len(right):\n            continue", "        if False:\n            continue", [MERGE_PAIRS_T]),
 ("filter_lines가 병합식을 안 싣는다", DCP, "        return FilterScan(hits=hits, checked=list(fields), files=files, linked=linked, linked_at=linked_at, unlinked=unlinked, merges=merges, read=read)", "        return FilterScan(hits=hits, checked=list(fields), files=files, linked=linked, linked_at=linked_at, unlinked=unlinked, read=read)", [FILTER_T]),
]

# ── 12a-R3-5g ④-b — 걷기의 조인 검사 ──
JOIN_CHECK_T = "tests/application/test_walk.py::test_join_check는_병합식의_키_필드를_가진_두_입력의_값이_하나도_안_겹칠_때만_짝_없음이다"
JOIN_WALK_T = "tests/application/test_walk.py::test_걷기는_병합식의_두_입력이_안_겹치면_둘_다_나쁨으로_적고_쓴_쪽으로_한_홉_더_가며_멈춤은_병합_0건이다"
BOARD_JOIN_T = "tests/test_board_walk.py::test_조인_변형은_이벤트_행과_기준표가_각각_정상인데_병합이_0건이라_두_홉이_나쁨이고_첫_칸은_병합_줄이다"
CASES += [
 ("겹침이 있어도 짝 없음으로 본다", WK, "                if a_ev == b_ev or pair in done or not a_keys or not b_keys or (a_keys & b_keys):", "                if a_ev == b_ev or pair in done or not a_keys or not b_keys:", [JOIN_CHECK_T]),
 ("조인 결과로 홉을 나쁨으로 안 바꾼다", WK, "                    hops[at] = hops[at].model_copy(update={\"bad\": True, \"status\": f\"나쁨 — {what}: {text} ({merge.path}:L{merge.line}) · \"", "                    hops[at] = hops[at].model_copy(update={\"bad\": False, \"status\": f\"나쁨 — {what}: {text} ({merge.path}:L{merge.line}) · \"", [JOIN_WALK_T, BOARD_JOIN_T]),
 ("조인 멈춤 사유를 안 쓴다", WK, "        elif ev in joined_at and ev not in walked_at and ev not in failed_at:\n            # 병합 0건(④-b)", "        elif False:\n            # 병합 0건(④-b)", [JOIN_WALK_T, BOARD_JOIN_T]),
 ("나빠진 입력의 쓴 쪽으로 안 걷는다", WK, "                        frontier += [(w_, b, depth + 1, ev_, None, pointer_of(_unwrap(raw_)) if raw_ is not None else {}) for b in next_branches]", "                        pass", [JOIN_WALK_T]),
]

# ── 12a-R3-5h ① — 병합 짝 없음은 inner만, 나머지는 주 ──
NONINNER_T = "tests/application/test_walk.py::test_inner가_아닌_병합의_겹침_0은_나쁨이_아니라_주로만_남고_걷기는_전처럼_멈춘다"
UNMATCHED_T = "tests/application/test_walk.py::test_병합식의_키_필드를_가진_입력_행이_없으면_겹침을_못_센다는_주가_남는다"
CASES += [
 ("inner 아닌 병합의 겹침 0도 나쁨으로 본다", WK, "                if merge.how != \"inner\":", "                if False:", [NONINNER_T]),
 ("inner 아닌 겹침 0의 주를 안 남긴다", WK, "                    remember(f\"{writer}: {note} — {merge.how} {JOIN_NOTE_MARKS[0]} ({merge.path}:L{merge.line})\")", "                    pass", [NONINNER_T]),
 ("키 필드 없는 병합식의 주를 안 남긴다", WK, "            if read_inputs:\n                # 키 필드를 가진 입력 행이 없는 병합식", "            if False:\n                # 키 필드를 가진 입력 행이 없는 병합식", [UNMATCHED_T]),
 ("키 필드가 없는 쪽을 안 가른다", WK, "            side = \"양쪽\" if not lefts and not rights else \"왼쪽\" if not lefts else \"오른쪽\"", "            side = \"양쪽\"", [UNMATCHED_T]),
]

# ── 12a-R3-5h ② — 이어진 호출의 채움값을 거르는 줄 ──
FILL_PAIRS_T = "tests/infrastructure/test_deployed_code.py::test_merge_pairs는_pandas_병합식의_키_필드와_how를_뽑는다"
FILL_FIELDS_T = "tests/application/test_walk.py::test_fill_fields는_보존_안_되는_쪽_입력의_열을_채움값_후보로_하고_같은_이름의_키는_뺀다"
FILL_WALK_T = "tests/application/test_walk.py::test_inner가_아닌_병합의_겹침_0에_이어진_호출의_채움값을_거르는_줄이_있으면_두_홉이_나쁨이고_멈춤은_병합_뒤_채움값이다"
BOARD_OUTER_T = "tests/test_board_walk.py::test_조인_outer_변형은_행이_남지만_짝_없는_행의_채움값을_거르는_줄이_있어_두_홉이_나쁨이고_첫_칸은_그_거르는_줄이다"
CASES += [
 ("이어진 호출의 문자열 인자를 안 뽑는다", D, "        out.append((node.lineno, left, right, how, body, chained.get(id(node))))", "        out.append((node.lineno, left, right, how, body, None))", [FILL_PAIRS_T, BOARD_OUTER_T]),
 ("문자열 인자가 둘인 호출도 이어진 호출로 본다", D, "            if len(literals) == 1:", "            if literals:", [FILL_PAIRS_T]),
 ("채움값 조회를 안 한다", WK, "                    if merge.chained and lookup is not None:", "                    if False:", [FILL_WALK_T, BOARD_OUTER_T]),
 ("채움값 거르는 줄을 첫 칸으로 안 댄다", WK, "            if first is not None:\n                # 채움값을 거르는 줄(R3-5h ②)이 먼저", "            if False:\n                # 채움값을 거르는 줄(R3-5h ②)이 먼저", [FILL_WALK_T, BOARD_OUTER_T]),
 ("합쳐진 키 열도 채움 후보로 본다", WK, "    coalesced = {f for f, g in zip(merge.left, merge.right) if f == g}", "    coalesced = set()", [FILL_FIELDS_T, FILL_WALK_T]),
]

# ── 12a-R3-5h ③ — 결함 아님의 root_cause를 코드가 basis로 ──
CAUSE_T = "tests/application/test_lead.py::test_결함_아님_판정에_root_cause가_실려_오면_코드가_비우고_증거_id를_basis로_옮기며_caveat을_남긴다"
CASES += [
 ("결함 아님의 root_cause를 코드가 안 옮긴다", LD, "        if data.get(\"root_cause\") is None:\n            return data", "        if True:\n            return data", [CAUSE_T]),
 ("root_cause의 증거 id를 basis로 안 옮긴다", LD, "        return {**data, \"root_cause\": None, \"basis\": basis + [i for i in ids if i not in basis],", "        return {**data, \"root_cause\": None, \"basis\": basis,", [CAUSE_T]),
 ("옮긴 것을 caveat에 안 남긴다", LD, "                \"caveats\": [*(caveats or []), CAUSE_MOVED]}", "                \"caveats\": [*(caveats or [])]}", [CAUSE_T]),
]

# ── 12a-R3-5i ① — 양쪽 키 필드를 가진 행이 한 입력에만 ──
SAMEIN_T = "tests/application/test_walk.py::test_양쪽_키_필드를_가진_행이_한_입력에만_있으면_짝이_없어_못_센다는_주가_남고_값이_전부_None이면_그것도_적는다"
CASES += [
 ("같은 입력뿐인 키 필드를 못 센다로 안 적는다", WK, "        if any(a_ev != b_ev for _, a_ev, _ in lefts for _, b_ev, _ in rights):\n            continue", "        if True:\n            continue", [SAMEIN_T]),
 ("한 입력뿐일 때 값 전부 None을 안 적는다", WK, "        tail = f\"({'·'.join(blank)} 값 전부 None)\" if blank else \"\"", "        tail = \"\"", [SAMEIN_T]),
]

# ── 12a-R3-5i ② — basis enum·설명이 붙은 인용 ──
SCHEMA_ENUM_T = "tests/application/test_lead.py::test_판정_스키마는_그_케이스_증거_id를_basis와_evidence_ids의_enum으로_건다"
SCHEMA_PASS_T = "tests/application/test_lead.py::test_판정_턴은_그_케이스_증거_id_enum이_든_스키마를_어댑터에_넘긴다"
DESCRIBED_T = "tests/application/test_verdict.py::test_설명이_붙은_증거_id_인용은_그_id가_실재하면_id만으로_고치고_caveat에_적는다"
DESCRIBED_NODE_T = "tests/application/test_verdict.py::test_conclude_노드는_설명이_붙은_인용을_id만으로_고친_뒤_태스크_id_정리를_한다"
CASES += [
 ("판정 스키마에 증거 id enum을 안 건다", LD, "    if not ids:\n        return schema", "    if True:\n        return schema", [SCHEMA_ENUM_T, SCHEMA_PASS_T]),
 ("evidence_ids 항목엔 enum을 안 건다", LD, "        link[\"evidence_ids\"][\"items\"] = dict(item)", "        pass", [SCHEMA_ENUM_T]),
 ("판정 턴이 케이스 스키마를 안 넘긴다", LD, "                             schema=conclude_schema([e.id for e in state.evidence]))", "                             schema=None)", [SCHEMA_PASS_T]),
 ("설명이 붙은 인용을 안 고친다", ND, "    if not described:\n        return verdict", "    if True:\n        return verdict", [DESCRIBED_T, DESCRIBED_NODE_T]),
 ("conclude 노드가 설명 인용 정리를 안 한다", ND, "        return {\"verdict\": sanitize_verdict(resolve_task_citations(resolve_described_citations(verdict, [e.id for e in state.evidence]),\n                                                                   state.plan_tasks)), \"llm_errors\": notes}", "        return {\"verdict\": sanitize_verdict(resolve_task_citations(verdict, state.plan_tasks)), \"llm_errors\": notes}", [DESCRIBED_NODE_T]),
]

# ── 12a-R3-5i ③ — config로 푼 이름은 쓰임새로 흐를 때만 자원 ──
KEY_FLOW_T = "tests/knowledge/test_index.py::test_config_키_토큰으로_푼_이름은_풀린_값이_쓰임새로_흐를_때만_그_함수의_자원이다"
CASES += [
 ("조건식에만 쓰인 config 키도 자원으로 센다", IDX, "                    if n is not None and not _flows(fn, resolve, line=line, token=n.key_token):\n                        return", "                    if False:\n                        return", [KEY_FLOW_T]),
 ("풀린 변수의 흐름을 안 따라간다", IDX, "            if len(names) != len(targets) or _tainted_reaches_sink(fn, names, resolve):\n                return True", "            if len(names) != len(targets):\n                return True", [KEY_FLOW_T]),
 ("모르는 모양을 자원에서 뺀다", IDX, "        if isinstance(up, _CONDITION):\n            continue\n        return True", "        if isinstance(up, _CONDITION):\n            continue\n        return False", [KEY_FLOW_T]),
]

# ── 12a-R3-5j ① — None 꼬리는 필드별 ──
FIELD_NONE_T = "tests/application/test_walk.py::test_한_입력뿐일_때_None_꼬리는_필드별이다"
CASES += [
 ("None 꼬리를 필드별로 안 센다", WK, "            if empty:\n                blank.append(f\"{side} {'+'.join(empty)}\")", "            if len(empty) == len(side_fields):\n                blank.append(f\"{side} {'+'.join(empty)}\")", [FIELD_NONE_T]),
]

# ── 12a-R3-5j ② — 길이 재질문의 스키마·원소 안 id 나누기 ──
LENGTH_SCHEMA_T = "tests/application/test_lead.py::test_길이_상한에서_깨진_답의_재질문에는_사유와_짧게가_같이_붙는다"
CASES += [
 ("길이 재질문에서도 스키마를 뗀다", LD, "                if kind == \"format\":\n                    use_schema = None", "                if True:\n                    use_schema = None", [LENGTH_SCHEMA_T]),
 ("원소 안의 여러 증거 id를 안 나눈다", ND, "        if found:\n            # 원소 안에 든 케이스 증거 id들로 나눈다", "        if False:\n            # 원소 안에 든 케이스 증거 id들로 나눈다", [DESCRIBED_T]),
]

# ── 12a-R3-5j ③ — attr 표식 흐름 검사·받는 함수까지 ──
ATTR_FLOW_T = "tests/knowledge/test_index.py::test_속성으로_푼_토큰도_흐름을_보고_호출_인자로_넘기면_받는_함수의_매개변수_쓰임새까지_이어_본다"
CASES += [
 ("attr 표식은 흐름 검사를 안 한다", IDX, "                elif via.startswith(\"attr:\"):", "                elif False:", [ATTR_FLOW_T]),
 ("받는 함수의 매개변수 쓰임새를 안 이어 본다", IDX, "    callee = resolve(fn, call) if resolve is not None else None\n    if callee is None or depth >= _FLOW_DEPTH:\n        return True", "    callee = None\n    if callee is None or depth >= _FLOW_DEPTH:\n        return True", [ATTR_FLOW_T]),
 ("람다 인자를 쓰임새로 본다", IDX, "    if isinstance(arg, ast.Lambda):\n        return False", "    if isinstance(arg, ast.Lambda):\n        return True", [ATTR_FLOW_T]),
 ("config 조회의 기본값 자리를 쓰임새로 본다", IDX, "                if node is start and (token is not None or _lookup_default(up, start)):", "                if node is start and token is not None:", [ATTR_FLOW_T]),
]

# ── 12a-R3-5k ① — 키워드 인자의 값도 받는 함수로 ──
KW_FLOW_T = "tests/knowledge/test_index.py::test_키워드_인자로_넘긴_값도_받는_함수의_매개변수_쓰임새까지_이어_본다"
CASES += [
 ("키워드 인자를 호출 인자로 안 본다", IDX, "                parents[kw.value] = call\n    if token is not None:", "                pass\n    if token is not None:", [KW_FLOW_T]),
]

# ── 12a-R3-5k ② — 턴의 스키마를 트레이스에 ──
SCHEMA_STAT_T = "tests/application/test_lead.py::test_트레이스의_턴_통계에_그_턴에_보낸_스키마가_남고_길이_재질문에도_판정_스키마가_간다"
SCHEMA_LINE_T = "tests/test_cli.py::test_트레이스_턴_줄_끝에_그_턴의_스키마를_적는다"
CASES += [
 ("턴 통계에 스키마를 안 싣는다", LD, '                     "schema": schema_label(use_schema), **(', '                     "schema": "", **(', [SCHEMA_STAT_T]),
 ("판정 스키마 이름에 증거 id 수를 안 붙인다", LD, "    return str(schema.get(\"title\") or \"이름 없음\") + (f\"(증거 id {len(ids)})\" if ids else \"\")", "    return str(schema.get(\"title\") or \"이름 없음\")", [SCHEMA_STAT_T]),
 ("트레이스 턴 줄에 스키마를 안 적는다", MN, "            schema = f\" · 스키마 {stats['schema']}\" if stats.get(\"schema\") else \"\"", "            schema = \"\"", [SCHEMA_LINE_T]),
]

# ── 12a-R3-5k ③ — 결함 아님의 문자열 basis·caveats ──
STR_BASIS_T = "tests/application/test_lead.py::test_결함_아님의_basis나_caveats가_문자열_하나여도_root_cause를_옮기고_한_원소_목록으로_받는다"
CASES += [
 ("문자열 basis를 한 원소 목록으로 안 받는다", LD, "        data = {**data, **{k: [data[k]] for k in (\"basis\", \"caveats\") if isinstance(data.get(k), str)}}", "        pass", [STR_BASIS_T]),
 ("목록 아닌 basis면 root_cause를 안 옮긴다", LD, "            return {**data, \"root_cause\": None}                                 # 다른 모양은", "            return data                                 # 다른 모양은", [STR_BASIS_T]),
]

# ── 12a-R3-5k ④ — 판정 턴 A/B 측정 명령 ──
ABM = ROOT / "src/application/conclude_ab.py"
AB_STRIP_T = "tests/application/test_conclude_ab.py::test_병합_주의_두_꼴을_실제_걷기_출력에서_빼고_다른_주와_나머지는_그대로_둔다"
AB_RUN_T = "tests/application/test_conclude_ab.py::test_두_판을_번갈아_물어_유형_component_확신만_세고_판정_스키마에_그_프롬프트의_증거_id를_건다"
AB_CLI_T = "tests/test_cli.py::test_llm_ab는_판정_트레이스_파일의_병합_주_줄을_넣은_판과_뺀_판으로_묻는다"
CASES += [
 ("병합 주 줄을 안 뺀다", ABM, "        (removed if line.startswith(_NOTE) and any(m in line for m in JOIN_NOTE_MARKS) else kept).append(line)", "        kept.append(line)", [AB_STRIP_T, AB_CLI_T]),
 ("B판에도 원래 프롬프트를 묻는다", ABM, "        for arm, text in ((\"A\", with_notes), (\"B\", without)):", "        for arm, text in ((\"A\", with_notes), (\"B\", with_notes)):", [AB_RUN_T]),
 ("A/B에 판정 스키마를 안 건다", ABM, "            rows.append((arm, i, _line(await ask_json(llm, text, ConcludeReply, schema=schema))))", "            rows.append((arm, i, _line(await ask_json(llm, text, ConcludeReply))))", [AB_RUN_T]),
 ("못 읽은 답의 발췌를 찍는다", ABM, "        reason = re.split(r\"\\s—\\s['\\\"]\", ((got.error or \"\").splitlines() or [\"\"])[0], maxsplit=1)[0]", "        reason = ((got.error or \"\").splitlines() or [\"\"])[0]", [AB_RUN_T, AB_CLI_T]),
 ("병합 주가 없어도 묻는다", MN, "    if not removed and not notes:\n        print(\"  병합 주 줄이 없다 — 두 판이 같아 묻지 않는다\"", "    if False:\n        print(\"  병합 주 줄이 없다 — 두 판이 같아 묻지 않는다\"", [AB_CLI_T]),
 ("dry-run도 묻는다", MN, "    if args.dry_run:\n        return 0\n    cfg = _llm_config(args, env, \"conclude\")", "    if False:\n        return 0\n    cfg = _llm_config(args, env, \"conclude\")", [AB_CLI_T]),
]

# ── 12a-R3-5l ① — 병합 주는 판정 프롬프트에서만 뺀다 ──
WALK_JOIN_T = "tests/application/test_walk.py::test_판정용_lines는_실제_걷기가_쓴_병합_주_두_꼴만_빼고_레포를_가른_주와_홉_표는_그대로_둔다"
BRIEF_JOIN_T = "tests/application/test_briefing.py::test_판정_블록만_걷기의_병합_주를_빼고_조사_프롬프트와_레포를_가른_주는_그대로다"
CASES += [
 ("판정 블록이 병합 주를 안 뺀다", B, "    return {\"case\": case_block(state, site_config=site_config, target=target, join_notes=False),", "    return {\"case\": case_block(state, site_config=site_config, target=target),", [BRIEF_JOIN_T]),
 ("판정용 lines가 병합 주를 그대로 싣는다", CS, "        notes = self.notes if join_notes else [n for n in self.notes if not any(m in n for m in JOIN_NOTE_MARKS)]", "        notes = self.notes", [WALK_JOIN_T, BRIEF_JOIN_T]),
 ("lines의 기본이 병합 주를 뺀다", CS, "    def lines(self, *, join_notes: bool = True, legend: bool = False) -> list[str]:", "    def lines(self, *, join_notes: bool = False, legend: bool = False) -> list[str]:", [WALK_JOIN_T, BRIEF_JOIN_T]),
 ("intake_lines가 선택을 안 넘긴다", IM, "        lines += state.walk.lines(join_notes=join_notes, legend=legend)", "        lines += state.walk.lines(legend=legend)", [BRIEF_JOIN_T]),
 ("걷기가 표식 밖의 글로 못 센다 주를 쓴다", WK, "                    remember(f\"{writer}: 병합식 {merge.path}:L{merge.line}의 {why} {JOIN_NOTE_MARKS[1]}\")", "                    remember(f\"{writer}: 병합식 {merge.path}:L{merge.line}의 {why} — 겹침을 못 셌다\")", [WALK_JOIN_T, UNMATCHED_T]),
 ("A/B 도구가 자기 표식을 따로 둔다", ABM, "from src.domain.case import JOIN_NOTE_MARKS", "JOIN_NOTE_MARKS = (\"병합이라 행은 남는다\", \"— 겹침을 못 센다\")", [AB_STRIP_T]),
]

# ── 12a-R3-5l ② — 단일값 나쁨은 거르는 쪽(`!=`) 짝만 ──
WALK_OP_T = "tests/application/test_walk.py::test_같은_짝이라도_등호_비교식은_그_값을_남기는_쪽이라_나쁨이_아니고_사실_한_토막만_남는다"
WALK_FILL_OP_T = "tests/application/test_walk.py::test_채움값_검사도_등호_비교식은_거르는_줄로_안_세어_주로만_남는다"
CASES += [
 ("비교식의 연산자를 안 넘긴다", D, "            out.append((i, m.group(\"f1\") or m.group(\"f2\") or m.group(\"f3\"), m.group(\"v\"), m.group(\"op\"), line.strip()))", "            out.append((i, m.group(\"f1\") or m.group(\"f2\") or m.group(\"f3\"), m.group(\"v\"), \"!=\", line.strip()))", [FILTER_T, BOARD_C1_T]),
 ("조회가 FilterHit에 연산자를 안 싣는다", D, "        hits = [FilterHit(path=path, line=i, text=body, repo=sym.repo, field=f, value=v, op=op)", "        hits = [FilterHit(path=path, line=i, text=body, repo=sym.repo, field=f, value=v)", [FILTER_T, BOARD_C1_T]),
 ("== 짝도 거르는 줄로 센다", WK, "    return [h for h in hits if h.op == \"!=\"]", "    return list(hits)", [WALK_OP_T, WALK_FILL_OP_T, BOARD_C1_T]),
 ("거르는 줄 없음에 == 사실을 안 적는다", WK, "            if kept and not drops:", "            if False:", [WALK_OP_T, BOARD_C1_T]),
 ("채움값 검사가 == 짝도 거른다", WK, "                        drops = dropping(scan.hits) if scan is not None else []", "                        drops = list(scan.hits) if scan is not None else []", [WALK_FILL_OP_T]),
 ("거르는 줄 수에 == 줄을 센다", WK, "                lines_hit = len(dict.fromkeys((h.path, h.line) for h in drops))", "                lines_hit = len(dict.fromkeys((h.path, h.line) for h in scan.hits))", [WALK_OP_T]),
]

# ── 12a-R3-5m ① — 리터럴 묶음을 도는 반복 변수로 잇는다 ──
LOOP_T = "tests/infrastructure/test_deployed_code.py::test_get_변수가_같은_함수의_for나_컴프리헨션에서_문자열_리터럴_튜플을_도는_대상이면_그_리터럴_전부로_잇는다"
CASES += [
 ("반복 변수를 안 잇는다", DCP, "        for v, lits in loop_links({path: snap.get(path, \"\") for path in files}).items():", "        for v, lits in {}.items():", [FILTER_T]),
 ("못 읽는 묶음이 있어도 잇는다", DCP, "    return {var: tuple(lits) for var, lits in found.items() if var not in broken}", "    return {var: tuple(lits) for var, lits in found.items()}", [LOOP_T]),
 ("for 문의 묶음을 안 본다", DCP, "        elif isinstance(node, (ast.For, ast.AsyncFor)) and isinstance(node.target, ast.Name) and node.target.id == var and child is not node.iter:", "        elif False:", [LOOP_T]),
 ("컴프리헨션의 묶음을 안 본다", DCP, "        if isinstance(node, (ast.ListComp, ast.SetComp, ast.GeneratorExp, ast.DictComp)):", "        if False:", [LOOP_T, FILTER_T]),
 ("문자열 하나를 묶음으로 본다", DCP, "    if isinstance(node, (ast.List, ast.Tuple, ast.Set)) and node.elts and all(isinstance(e, ast.Constant) and isinstance(e.value, str) for e in node.elts):\n        return tuple(e.value for e in node.elts)", "    if isinstance(node, (ast.List, ast.Tuple, ast.Set)) and node.elts and all(isinstance(e, ast.Constant) and isinstance(e.value, str) for e in node.elts):\n        return tuple(e.value for e in node.elts)\n    if isinstance(node, ast.Constant) and isinstance(node.value, str):\n        return (node.value,)", [LOOP_T]),
]

# ── 12a-R3-5m ② — 짧게 재질문은 별도의 한 번 ──
BRIEF_ONCE_T = "tests/application/test_lead.py::test_길이_상한의_짧게_재질문은_전송_형식_재시도와_별도의_예산이다"
GARBAGE_T = "tests/application/test_lead.py::test_쓰레기_응답은_재시도_한_번_뒤에_포기한다"
CASES += [
 ("짧게 재질문이 예산을 나눠 쓴다", LD, "    budget = {\"connection\": CONNECTION_RETRIES, \"empty\": 1, \"length\": BRIEF_RETRIES, \"format\": RETRIES}", "    budget = {\"connection\": CONNECTION_RETRIES, \"empty\": 1, \"length\": 0, \"format\": RETRIES}", [CUT_RETRY_T]),
 ("짧게 안 쓴 턴도 3회 묻는다", LD, "\"format\": RETRIES}", "\"format\": RETRIES + 1}", [BRIEF_ONCE_T, GARBAGE_T]),
]

# ── 12a-R3-5m ③ — `llm ab --notes-from` ──
AB_NOTES_T = "tests/application/test_conclude_ab.py::test_판정_턴에_주가_없으면_frame_턴의_병합_주를_걷기_표_아래에_끼운_판이_A다"
AB_NOTES_CLI_T = "tests/test_cli.py::test_llm_ab는_notes_from으로_frame_턴의_병합_주를_판정_프롬프트의_걷기_표_아래에_끼운_판을_A로_묻는다"
CASES += [
 ("끼운 주를 A판에 안 넣는다", ABM, "    with_notes, without = (add_join_notes(prompt, notes) or prompt, prompt) if notes else (prompt, strip_join_notes(prompt)[0])", "    with_notes, without = (prompt, prompt) if notes else (prompt, strip_join_notes(prompt)[0])", [AB_NOTES_T]),
 ("병합 주를 걷기 표 앞에 끼운다", ABM, "    return \"\\n\".join([*lines[:end], *notes, *lines[end:]])", "    return \"\\n\".join([*lines[:head + 1], *notes, *lines[head + 1:]])", [AB_NOTES_T]),
 ("걷기 표가 없어도 끼운다", ABM, "    if head is None:\n        return None\n    end = head + 1", "    if head is None:\n        return \"\\n\".join([*lines, *notes])\n    end = head + 1", [AB_NOTES_T, AB_NOTES_CLI_T]),
 ("frame 턴의 주를 안 읽는다", MN, "    notes = join_notes_of(turn_prompt(args.notes_from, \"frame 턴\")) if args.notes_from and not removed else []", "    notes = []", [AB_NOTES_CLI_T]),
]

# ── 12a-R3-5n ① — 재시도 예산은 실패의 종류마다 따로 ──
KINDS_T = "tests/application/test_lead.py::test_재시도_예산은_실패의_종류마다_따로다"
SCHEMA_OFF_T = "tests/application/test_lead.py::test_스키마를_건_답이_깨지면_재시도는_스키마_없이_묻는다"
CASES += [
 ("연결 재시도가 한 번뿐이다", LD, "CONNECTION_RETRIES = 2", "CONNECTION_RETRIES = 1", [KINDS_T]),
 ("둘째 연결 재시도가 더 쉬지 않는다", LD, "    return RETRY_BACKOFF_S * (3 if kind == \"connection\" and connection_left == 0 else 1)", "    return RETRY_BACKOFF_S", [KINDS_T]),
 ("형식 실패가 짧게의 예산을 쓴다", LD, "                    kind = \"length\" if reply.finish_reason == \"length\" else \"format\"", "                    kind = \"length\"", [KINDS_T, SCHEMA_OFF_T]),
 ("빈 긴 답 뒤에 짧게로 안 바꾼다", LD, "                if kind == \"length\":\n                    briefed = True", "                if kind == \"length\":\n                    briefed = False", [EMPTY_RETRY_T]),
 ("잘린 긴 답 뒤에 짧게로 안 바꾼다", LD, "                    if kind == \"length\":\n                        briefed = True", "                    if False:\n                        briefed = True", [CUT_RETRY_T, KINDS_T]),
]

# ── 12a-R3-5o ① — 빈 긴 답은 길이 상한의 실패, 짧게 두 번 ──
CASES += [
 ("짧게 재질문이 한 번뿐이다", LD, "BRIEF_RETRIES = 2", "BRIEF_RETRIES = 1", [BRIEF_ONCE_T]),
 ("빈 긴 답을 빈 응답의 예산으로 센다", LD, "                kind = \"length\" if reply.finish_reason == \"length\" else \"empty\"", "                kind = \"empty\"", [BRIEF_ONCE_T, EMPTY_RETRY_T]),
 ("빈 긴 답에 사유 재질문을 보낸다", LD, "            if kind in (\"connection\", \"empty\") or (kind == \"length\" and not text):", "            if kind in (\"connection\", \"empty\"):", [BRIEF_ONCE_T]),
]

# ── 12a-R3-5p ①-a — `kafka.offsets`: 토픽의 보존 범위만 ──
PORT_OFFSETS_T = "tests/domain/test_ports.py::test_토픽의_보존_범위만_읽을_수_있다"
ACT_OFFSETS_T = "tests/domain/test_actions.py::test_포인터_메시지_읽기가_등재돼_있고_본문은_증거에_안_싣는다"
CATALOG_WALK_T = "tests/application/test_briefing.py::test_걷기의_포인터_읽기는_리드_목록에_없다"
KI_OFFSETS_T = "tests/infrastructure/test_kafka_inspector.py::test_offsets는_파티션마다_보존_범위만_읽고_메시지는_안_가져온다"
CASES += [
 ("포트에 범위 읽기가 없다", PTS, "    async def offsets(self, topic: str) -> ProbeResult:\n        \"\"\"토픽의 보존 범위 — 파티션마다", "    async def _offsets(self, topic: str) -> ProbeResult:\n        \"\"\"토픽의 보존 범위 — 파티션마다", [PORT_OFFSETS_T]),
 ("범위 읽기가 등재 목록에 없다", AC, "    \"kafka.offsets\":       (\"kafka\", \"offsets\",       (\"topic\",),              ()),", "", [ACT_OFFSETS_T]),
 ("범위 읽기를 리드 목록에 보인다", B, "_WALK_READS = {\"kafka.message_at\", \"kafka.offsets\"}", "_WALK_READS = {\"kafka.message_at\"}", [CATALOG_WALK_T]),
 ("스텁 범위가 보존 시작을 안 본다", ST, "        first, last = self._begins[topic], self._ends[topic]\n", "        first, last = 0, self._ends[topic] - self._begins[topic]\n", [STUB_MSG_T]),
 ("실어댑터 범위가 남은 수를 끝 오프셋으로 센다", KI, "            return ProbeResult.succeeded({\"topic\": actual, \"partitions\": rows, \"messages\": sum(r[\"end\"] - r[\"begin\"] for r in rows)},", "            return ProbeResult.succeeded({\"topic\": actual, \"partitions\": rows, \"messages\": sum(r[\"end\"] for r in rows)},", [KI_OFFSETS_T]),
 ("실어댑터 범위가 파티션 없음을 넘긴다", KI, "            if not partitions:\n                return ProbeResult.failed(f\"토픽이 없거나 파티션을 못 찾았다 — {actual}\", source=source, clock=self._clock, error_code=\"failed\")\n            tps = [TopicPartition(actual, p) for p in partitions]", "            tps = [TopicPartition(actual, p) for p in partitions]", [KI_OFFSETS_T]),
]

# ── 12a-R3-5p ①-b·c — 없는 키의 쓰는 클래스·구독 토픽·범위 홉 ──
FL = ROOT / "src/knowledge/flow.py"
CONSUMING_T = "tests/knowledge/test_flow.py::test_consuming_map은_서비스마다_config로_구독을_선언한_토픽들이다"
WRITERS_IN_T = "tests/application/test_walk.py::test_writers_in은_code_uses_글의_쓰기_줄에서_인덱스_클래스와_서비스를_읽는다"
KEYED_T = "tests/application/test_walk.py::test_키가_없으면_인덱스의_쓰는_클래스와_그_클래스_코드의_구독_토픽과_토픽의_보존_범위를_홉으로_적는다"
BOARD_KEYED_T = "tests/test_board_walk.py::test_원천_키가_없으면_인덱스의_쓰는_클래스와_구독_토픽의_보존_범위가_홉으로_실리고_토픽이_비었으면_거기서_멈춘다"
# R3-5r ②가 쓴다 — 선언 수만 적는 보드(쓰는 클래스의 코드에 토픽이 없는 모양). 앞 블록의 '엔진이 구독 지도를 걷기에 안 넘긴다'도 이것으로.
BOARD_PALETTE_T = "tests/test_board_walk.py::test_공용_키가_없고_쓰는_클래스_코드에_구독_토픽이_없으면_서비스_선언을_읽지_않고_그_수만_적는다"
CASES += [
 ("구독 지도가 코드 추정 consumes도 센다", FL, "        if e.get(\"relation\") == \"consumes\" and e.get(\"origin\") == \"config\" and src.get(\"label\") in out and dst.get(\"type\") == \"topic\" and dst.get(\"label\"):", "        if e.get(\"relation\") == \"consumes\" and src.get(\"label\") in out and dst.get(\"type\") == \"topic\" and dst.get(\"label\"):", [CONSUMING_T]),
 ("엔진이 구독 지도를 걷기에 안 넘긴다", ND, "                                  topic_producers=deps.topic_producers, subscriptions=deps.subscriptions, lookup=deps.filter_lines,", "                                  topic_producers=deps.topic_producers, lookup=deps.filter_lines,", [BOARD_PALETTE_T]),
 ("쓰기 줄을 읽기 줄처럼 센다", WK, "            writing = head.startswith(\"쓰기\")", "            writing = True", [WRITERS_IN_T]),
 ("쓰는 클래스를 선언한 서비스로 안 거른다", WK, "        picked = [(c, s) for c, s in found if s in declared] or found", "        picked = found", [KEYED_T]),
 ("쓰는 클래스가 여럿이어도 첫 것을 채운다", WK, "        if len(writers) != 1:\n            remember(", "        if not writers:\n            remember(", [KEYED_T]),
 ("없는 키의 쓴 쪽을 안 찾는다", WK, "                keyed = (await keyed_writer(name, label)) if (got.status == \"ok\" and raw is None and not w and kind == \"rediskey\") else None", "                keyed = None", [KEYED_T, BOARD_KEYED_T]),
 ("쓰는 클래스로 더 걷는다", WK, "                    w, shown, cands, params_k, uses_ev, origin, source = keyed\n                    next_branches = []", "                    w, shown, cands, params_k, uses_ev, origin, source = keyed\n                    next_branches, _, _ = branches(w, name)", [KEYED_T]),
 ("빈 토픽을 나쁨으로 안 본다", WK, "    return (f\"비었다 — {text}\" if not left else f\"정상 — {text}\"), not left, f\"범위 {rng}, 남은 메시지 {left}\"", "    return (f\"비었다 — {text}\" if not left else f\"정상 — {text}\"), False, f\"범위 {rng}, 남은 메시지 {left}\"", [KEYED_T, BOARD_KEYED_T]),
 ("구독 토픽이 비어도 멈춤이 키가 없다다", WK, "        if stop_hop.kind == \"topic\" and ev in topics_at:", "        if False:", [KEYED_T, BOARD_KEYED_T]),
]

# ── 12a-R3-5p ② — 판정 블록의 걷기 표 뜻 줄 + `llm ab --legend` ──
WALK_LEGEND_T = "tests/application/test_walk.py::test_판정용_lines는_실제_걷기가_쓴_병합_주_두_꼴만_빼고_레포를_가른_주와_홉_표는_그대로_둔다"
AB_LEGEND_T = "tests/application/test_conclude_ab.py::test_legend는_지난_트레이스의_걷기_머리_아래에_뜻_줄을_끼운_판이_B다"
AB_LEGEND_CLI_T = "tests/test_cli.py::test_llm_ab는_legend로_걷기_머리_아래에_뜻_줄을_끼운_판을_B로_묻는다"
CASES += [
 ("lines가 뜻 줄을 안 둔다", CS, "        return (head + ([WALK_LEGEND] if legend else []) + [\"  키 | 쓴 쪽 | 상태 | 증거\"] + [h.line() for h in self.hops] + [f\"  주: {note}\" for note in notes]", "        return (head + [\"  키 | 쓴 쪽 | 상태 | 증거\"] + [h.line() for h in self.hops] + [f\"  주: {note}\" for note in notes]", [WALK_LEGEND_T, BRIEF_JOIN_T]),
 ("lines가 뜻 줄을 늘 둔다", CS, "        return (head + ([WALK_LEGEND] if legend else []) + [\"  키 | 쓴 쪽 | 상태 | 증거\"] + [h.line() for h in self.hops] + [f\"  주: {note}\" for note in notes]", "        return (head + [WALK_LEGEND] + [\"  키 | 쓴 쪽 | 상태 | 증거\"] + [h.line() for h in self.hops] + [f\"  주: {note}\" for note in notes]", [WALK_LEGEND_T, BRIEF_JOIN_T]),
 ("판정 블록이 뜻 줄을 켠다", B, "    return {\"case\": case_block(state, site_config=site_config, target=target, join_notes=False),", "    return {\"case\": case_block(state, site_config=site_config, target=target, join_notes=False, legend=True),", [BRIEF_JOIN_T]),
 ("뜻 줄을 걷기 머리 앞에 끼운다", ABM, "    return \"\\n\".join([*lines[:head + 1], WALK_LEGEND, *lines[head + 1:]])", "    return \"\\n\".join([*lines[:head], WALK_LEGEND, *lines[head:]])", [AB_LEGEND_T]),
 ("legend 비교가 B판에 뜻 줄을 안 끼운다", ABM, "        with_notes, without = prompt, add_legend(prompt) or prompt", "        with_notes, without = prompt, prompt", [AB_LEGEND_T]),
 ("legend 요약 라벨이 병합 주의 것이다", MN, "        for line in summary(rows, labels=(\"지금\", \"뜻 줄\")):", "        for line in summary(rows):", [AB_LEGEND_CLI_T]),
]

# ── 12a-R3-5q ① — 공유 레포 쓰기 줄·쓴 쪽 0의 주 줄 ──
CASES += [
 ("공유 레포의 쓰기 줄을 안 받는다", WK, "_USES_ENTRY = re.compile(r\"^\\s*(?P<qual>[\\w.]+) \\([^)]*\\) \\[(?P<repo>[^\\]·]+?)(?: · (?P<service>[^\\]]+))?\\]\")", "_USES_ENTRY = re.compile(r\"^\\s*(?P<qual>[\\w.]+) \\([^)]*\\) \\[(?P<repo>[^\\]·]+) · (?P<service>[^\\]]+)\\]\")", [WRITERS_IN_T, KEYED_T]),
 ("code.uses 실패를 조용히 넘긴다", WK, "            remember(f\"{template}: code.uses 실패 — {(got.error or '증거 없음').splitlines()[0][:120]}\")\n            return None", "            return None", [KEYED_T]),
 ("쓰기 0줄을 조용히 넘긴다", WK, "        if not found:\n            lines = writes_in(text)", "        if not found:\n            return None\n            lines = writes_in(text)", [KEYED_T]),
 ("쓰기 줄 수를 안 센다", WK, "            return int(m.group(1))", "            return 0", [KEYED_T]),
]

# ── 12a-R3-5r ① — 동사 없는 자원 줄의 방향은 조립한 값이 처음 닿는 호출의 동사로 ──
HANDOFF_T = "tests/knowledge/test_index.py::test_동사_없는_자원_줄의_방향은_조립한_값이_처음_닿는_호출의_동사로_정하고_부르는_쪽까지_따라간다"
HANDOFF_SHOW_T = "tests/knowledge/test_index.py::test_넘긴_동사는_resources와_uses_줄에_보인다"
OLD6_T = "tests/knowledge/test_index.py::test_옛_번들의_여섯_칸_자원_튜플도_그대로_읽힌다"
CASES += [
 ("넘긴 호출의 동사를 안 본다", IDX, "                    handed = _handoff(fn, starts_for(fn, name, line, via), resolve, callers, is_ctor)\n", "                    handed = None\n", [HANDOFF_T]),
 ("같은 줄 동사가 있어도 넘긴 호출을 본다", IDX, "                if d is None:\n                    handed = _handoff(", "                if True:\n                    handed = _handoff(", [HANDOFF_T]),
 ("쓰기 동사를 넘긴 호출에서 안 본다", IDX, "    if verb in WRITE_VERBS:\n        return \"writes\", verb\n", "    if verb in WRITE_VERBS:\n        return None\n", [HANDOFF_T]),
 ("return으로 나간 값을 부르는 쪽에서 안 잇는다", IDX, "    if depth >= _FLOW_DEPTH or fn.sid in seen or callers is None:\n        return None\n", "    if True:\n        return None\n", [HANDOFF_T]),
 ("부르는 쪽이 갈려도 쓰기로 본다", IDX, "    if len({d for d, _ in found}) != 1:\n        return None\n    return sorted(found)[0]\n", "    if not found:\n        return None\n    return sorted(found)[-1]\n", [HANDOFF_T]),
 ("config 조회를 넘긴 호출로 본다", IDX, "    return len(chain) >= 2 and chain[-1] == \"get\" and any(_CONFIG_WORD.search(part) for part in chain[:-1])\n", "    return False\n", [HANDOFF_T]),
 ("동사 없는 호출에서 멈춘다", IDX, "        if got is not None:\n            return got\n    if any(", "        return got\n    if any(", [HANDOFF_T]),
 ("받는 함수를 깊이 상한 없이 따라간다", IDX, "    if callee is None or depth >= _FLOW_DEPTH:\n        return None\n", "    if callee is None:\n        return None\n", [HANDOFF_T]),
 ("옛 번들의 여섯째 칸을 동사표로 거르지 않는다", IDX, "handoff=(r[5] if len(r) > 5 and r[5] in _VERBS else \"\")", "handoff=(r[5] if len(r) > 5 else \"\")", [OLD6_T]),
 ('자원 줄에 넘긴 동사를 안 적는다', QRY, '    if not verb:\n        return ""\n', '    if True:\n        return ""\n', [HANDOFF_SHOW_T]),
 ("uses 줄에 넘긴 동사를 안 적는다", QRY, "{entry_brief(index, graph, u.sid)}{handoff_note(u.handoff, kind)}\"", "{entry_brief(index, graph, u.sid)}\"", [HANDOFF_SHOW_T]),
]

# ── 12a-R3-5r ② — 없는 키를 쓰는 클래스의 구독 토픽은 그 클래스 코드에서 ──
CASES += [
 ("쓰는 클래스의 토픽을 서비스 선언에서 읽는다", WK, "                            listed = sorted({n for n, k in inputs_in(rtext) if k == \"topic\"})\n", "                            listed = sorted({t for s in cands for t in subscribed.get(s, ())})\n", [KEYED_T, BOARD_KEYED_T]),
 ("구독 토픽 0을 조용히 넘긴다", WK, "                                remember(f\"{w}: 클래스 코드에 구독 토픽이 없다(code.resources 읽기에 [topic] 0줄) — 서비스 선언 {declared_n}개는 그 클래스의 것인지 몰라 안 읽는다\")\n", "                                pass\n", [KEYED_T, BOARD_PALETTE_T]),
 ("code.resources 실패를 조용히 넘긴다", WK, "                            remember(f\"{w}: code.resources 실패 — {(rgot.error or '증거 없음').splitlines()[0][:120]} — 구독 토픽을 모른다\")\n", "                            pass\n", [KEYED_T]),
 ("멈춤 꼬리에 서비스 선언 수를 안 적는다", WK, "                                tail_note = f\"구독 토픽 없음(클래스 코드 · 서비스 선언 {declared_n}개)\"\n", "                                tail_note = \"구독 토픽 없음\"\n", [KEYED_T, BOARD_PALETTE_T]),
 ("첫 칸이 클래스 본문이 아니다", WK, "        if body_ is None or not rev_:\n            return [Rung(action=\"code.resources\"", "        if True:\n            return [Rung(action=\"code.resources\"", [KEYED_T, BOARD_KEYED_T]),
 ("토픽 홉의 근거가 클래스의 자원 증거를 안 댄다", WK, "                    topic_basis = topic_basis or f\"{w}가 읽는 토픽(code.resources {rev})\"\n", "                    topic_basis = topic_basis or f\"{w}가 읽는 토픽\"\n", [KEYED_T]),
 ("빈 토픽 멈춤의 둘째 칸이 본문이 아니다", WK, "            rungs += [Rung(action=\"kafka.tail\", params={\"topic\": stop_hop.key, \"limit\": 5}, evidence=ev), *body_rungs(key_ev)]\n", "            rungs += [Rung(action=\"kafka.tail\", params={\"topic\": stop_hop.key, \"limit\": 5}, evidence=ev), Rung(action=\"code.resources\", params={\"name\": w_, **params_}, evidence=key_ev)]\n", [KEYED_T, BOARD_KEYED_T]),
]

# ── 12a-R3-5r ③ — 멈춘 홉의 입력을 못 읽었으면 확신 low ──
UNREAD_T = "tests/application/test_verdict.py::test_멈춘_홉의_입력을_못_읽었으면_확신_상한_low와_고정_caveat이고_유형은_그대로다"
CASES += [
 ("못 읽은 상류를 verify가 안 본다", ND, "            capped = cap_not_a_defect(cap_unread_upstream(cap_unseen_stop(\n                cap_unlinked_key(capped, target=state.target or TargetPick(), evidence=state.evidence, walk=state.walk), walk=state.walk), walk=state.walk))\n", "            capped = cap_not_a_defect(cap_unseen_stop(\n                cap_unlinked_key(capped, target=state.target or TargetPick(), evidence=state.evidence, walk=state.walk), walk=state.walk))\n", [UNREAD_T]),
 ("다른 가지의 읽기 실패도 상류로 본다", ND, "    unread = list(dict.fromkeys(h.key for h in walk.hops if h.parent == walk.stop_at and h.status.startswith(\"읽기 실패\")))\n", "    unread = list(dict.fromkeys(h.key for h in walk.hops if h.status.startswith(\"읽기 실패\")))\n", [UNREAD_T]),
 ("입력을 다 못 봤다 멈춤을 안 본다", ND, "    if not unread and not walk.stopped.startswith(\"입력을 다 못 봤다 — \"):\n        return verdict\n", "    if not unread:\n        return verdict\n", [UNREAD_T]),
 ("못 읽은 상류의 상한이 medium이다", ND, "    return verdict.model_copy(update={\"confidence\": \"low\",\n                                      \"caveats\": verdict.caveats + [f\"상류를 못 읽었다 — {what}; 읽은 범위 안의 판정이라 확신 상한 low\"]})\n", "    return verdict.model_copy(update={\"confidence\": \"medium\",\n                                      \"caveats\": verdict.caveats + [f\"상류를 못 읽었다 — {what}; 읽은 범위 안의 판정이라 확신 상한 low\"]})\n", [UNREAD_T]),
 ("못 읽은 상류가 유형을 inconclusive로 바꾼다", ND, "    return verdict.model_copy(update={\"confidence\": \"low\",\n                                      \"caveats\": verdict.caveats + [f\"상류를 못 읽었다 — {what}; 읽은 범위 안의 판정이라 확신 상한 low\"]})\n", "    return verdict.model_copy(update={\"confidence\": \"low\", \"verdict_type\": \"inconclusive\",\n                                      \"caveats\": verdict.caveats + [f\"상류를 못 읽었다 — {what}; 읽은 범위 안의 판정이라 확신 상한 low\"]})\n", [UNREAD_T]),
]

# ── 12a-R3-5r ④ — 실패한 태스크는 인용 불가 ──
BRIEF_FAIL_T = "tests/application/test_briefing.py::test_실패한_태스크는_오류가_적힌다"
FAIL_CITE_T = "tests/application/test_verdict.py::test_실패한_태스크_id를_인용하면_증거가_없어_인용_불가라고_되묻는다"
CASES += [
 ("실패한 태스크 줄에 인용 불가를 안 적는다", B, "NOT_CITABLE = \" · 증거 없음(인용 불가)\"\n", "NOT_CITABLE = \"\"\n", [BRIEF_FAIL_T]),
 ("열린 질문의 실패한 읽기 줄이 인용 불가를 안 적는다", B, "        lines.append(f\"- 실패한 읽기 {len(failed)}건(증거 없음 — 인용 불가): \" + \"; \".join(", "        lines.append(f\"- 실패한 읽기 {len(failed)}건: \" + \"; \".join(", [BRIEF_FAIL_T]),
 ("실패한 태스크 id 인용을 없는 id로만 말한다", ND, "    if evidence_id in failed:\n        return f\"실패한 태스크 id {evidence_id} 인용 ({where}) — 증거가 없다(인용 불가)\"\n", "    if False:\n        return f\"실패한 태스크 id {evidence_id} 인용 ({where}) — 증거가 없다(인용 불가)\"\n", [FAIL_CITE_T]),
 ("verify가 실패한 태스크 목록을 안 넘긴다", ND, "                                  failed=frozenset(t.id for t in state.plan_tasks if t.status == \"error\"))\n", "                                  failed=frozenset())\n", [FAIL_CITE_T]),
]

# ── 사내 적용 반영(10-30) — 사이트 config의 redis·mongodb 운영 주소 `_url`(접속엔 안 씀) ──
SS = ROOT / "src/config/schema_site.py"
SITE_REDIS_URL_T = "tests/config/test_schema_site.py::test_redis의_운영_주소_url은_dev_url로_읽히고_없으면_None이며_스킴과_미지_키는_여전히_거른다"
SITE_MONGO_URL_T = "tests/config/test_schema_site.py::test_mongodb의_운영_주소_url은_dev_url로_읽히고_없으면_None이며_스킴과_미지_키는_여전히_거른다"
CASES += [
 ("redis가 운영 주소 _url을 안 받는다", SS, "    dev_url: str | None = Field(default=None, alias=\"_url\")\n    # 예비 주소(R3-5z ㉕)", "    dev_url: str | None = Field(default=None, alias=\"_prod_url\")\n    # 예비 주소(R3-5z ㉕)", [SITE_REDIS_URL_T]),
 ("redis 운영 주소의 스킴을 안 본다", SS, "    @field_validator(\"url\", \"dev_url\", \"proxy_url\")\n    @classmethod\n    def _scheme(cls, v: str | None) -> str | None:\n        if v is not None and not v.startswith((\"redis://\", \"rediss://\")):", "    @field_validator(\"url\", \"proxy_url\")\n    @classmethod\n    def _scheme(cls, v: str | None) -> str | None:\n        if v is not None and not v.startswith((\"redis://\", \"rediss://\")):", [SITE_REDIS_URL_T]),
 ("mongodb가 운영 주소 _url을 안 받는다", SS, "    dev_url: str | None = Field(default=None, alias=\"_url\")\n    proxy_url: str | None = None           # 예비 주소", "    dev_url: str | None = Field(default=None, alias=\"_prod_url\")\n    proxy_url: str | None = None           # 예비 주소", [SITE_MONGO_URL_T]),
 ("mongodb 운영 주소의 스킴을 안 본다", SS, "    @field_validator(\"url\", \"dev_url\", \"proxy_url\")\n    @classmethod\n    def _scheme(cls, v: str | None) -> str | None:\n        if v is not None and not v.startswith((\"mongodb://\", \"mongodb+srv://\")):", "    @field_validator(\"url\", \"proxy_url\")\n    @classmethod\n    def _scheme(cls, v: str | None) -> str | None:\n        if v is not None and not v.startswith((\"mongodb://\", \"mongodb+srv://\")):", [SITE_MONGO_URL_T]),
]

# ── 12a-R3-5s ① — 결과를 품는 것은 생성자뿐, 상태 설정은 같은 수신자의 뒤 호출 ──
HANDOFF2_T = "tests/knowledge/test_index.py::test_결과를_품는_것은_생성자뿐이고_상태_설정은_같은_수신자의_뒤_호출이_방향을_정한다"
CASES += [
 ("함수 결과가 키를 품고 간다", IDX, "        if _is_config_call(node) or is_ctor(fn, node) or _string_method(node):\n            return any(_carries(fn, a, tainted, is_ctor) for a in _args_of(node))\n        return isinstance(node.func, ast.Attribute) and _carries(fn, node.func.value, tainted, is_ctor)\n", "        return any(_carries(fn, a, tainted, is_ctor) for a in _args_of(node)) or (isinstance(node.func, ast.Attribute) and _carries(fn, node.func.value, tainted, is_ctor))\n", [HANDOFF2_T]),
 ("생성자 결과가 키를 안 품는다", IDX, "        if _is_config_call(node) or is_ctor(fn, node) or _string_method(node):\n            return any(", "        if _is_config_call(node) or _string_method(node):\n            return any(", [HANDOFF2_T]),
 ("같은 수신자의 뒤 호출을 안 본다", IDX, "    if not chain or len(chain) < 2 or chain[-1] == \"()\":\n        return None\n    receiver, fluent", "    if True:\n        return None\n    receiver, fluent", [HANDOFF2_T]),
 ("뒤 호출의 수신자를 안 맞춘다", IDX, "        if head and (head == receiver or head == fluent):\n", "        if head:\n", [HANDOFF2_T]),
 ("인덱스 밖 대문자 이름을 생성자로 안 본다", IDX, "            got, _ = self.resolve_prefix(fn.mod, chain)\n            return got is None\n", "            got, _ = self.resolve_prefix(fn.mod, chain)\n            return False\n", [HANDOFF2_T]),
 ("리터럴 문자열 메서드의 결과가 키를 안 품는다", IDX, "    return isinstance(call.func, ast.Attribute) and isinstance(call.func.value, (ast.Constant, ast.JoinedStr))\n", "    return False\n", [HANDOFF2_T]),
 ("올라가기에서 받는 쪽 결과를 품는다", IDX, "                        up = None                                       # 받는 쪽 결과는 값을 품지 않는다 — 이 출발은 여기까지\n                        break\n", "                        pass\n", [HANDOFF2_T]),
 ("collect를 읽기 동사로 안 센다", FL, "\"fetch\", \"select\", \"read\", \"collect\")", "\"fetch\", \"select\", \"read\")", [HANDOFF2_T]),
]

# ── 12a-R3-5s ② — 재정의·프로퍼티 읽기의 부르는 쪽 잇기 ──
OVERRIDE_T = "tests/knowledge/test_index.py::test_하위_클래스가_재정의한_프로퍼티나_메서드의_부르는_쪽은_그것을_읽는_부모_메서드다"
CASES += [
 ("재정의한 베이스를 부르는 쪽을 안 잇는다", IDX, "            base, hops = self.override_of.get(fn.sid), 0\n", "            base, hops = None, 0\n", [OVERRIDE_T]),
 ("프로퍼티를 읽는 가족 메서드를 부르는 쪽으로 안 본다", IDX, "            if fn.class_sid is not None and any(ast.unparse(d).endswith(\"property\") for d in getattr(node, \"decorator_list\", [])):\n                name = node.name\n", "            if False:\n                name = node.name\n", [OVERRIDE_T]),
 ("그 이름을 다시 정의한 후손도 읽는 쪽으로 센다", IDX, "                family += [d for d in self.descendants(fn.class_sid) if d in self.classes and name not in self.classes[d].methods]\n", "                family += [d for d in self.descendants(fn.class_sid) if d in self.classes]\n", [OVERRIDE_T]),
]

# ── 12a-R3-5s ③ — config 경로 호출은 토픽 읽기 자원, 사이트 행이 key_path → 값 ──
TOPIC_PATH_T = "tests/knowledge/test_index.py::test_config_경로_호출은_그_클래스의_토픽_읽기_자원이고_GBM_이름에_없으면_경로가_이름이다"
SITE_RENAMES_T = "tests/knowledge/test_flow.py::test_덮은_값_행은_인덱스의_자원_이름을_바꿀_표도_준다"
CASES += [
 ("config 경로 호출을 토픽 읽기로 안 적는다", IDX, "            for call, key_path, line, way in _topic_path_calls(node):\n", "            for call, key_path, line, way in []:\n", [TOPIC_PATH_T, BOARD_KEYED_T]),
 ('구독·발행 아닌 토픽 경로도 받는다', IDX, 'parts[-3:-1] not in (["consumer", "topic"], ["producer", "topic"]):', 'parts[-2] != "topic":', [TOPIC_PATH_T]),
 ("GBM 이름에 있는 경로도 key_path를 이름으로 적는다", IDX, "                name = known.value if known is not None else key_path\n", "                name = key_path\n", [TOPIC_PATH_T]),
 ("사이트 행이 토픽 key_path를 안 바꾼다", FL, "    for key_path, values in by_path.items():\n        if len(values) == 1:\n            out[(\"topic\", key_path)] = next(iter(values))\n", "    for key_path, values in by_path.items():\n        if False:\n            out[(\"topic\", key_path)] = next(iter(values))\n", [SITE_RENAMES_T, BOARD_KEYED_T]),
 ("서비스마다 값이 다른 key_path도 바꾼다", FL, "        if len(values) == 1:\n            out[(\"topic\", key_path)] = next(iter(values))\n", "        if values:\n            out[(\"topic\", key_path)] = sorted(values)[0]\n", [SITE_RENAMES_T]),
 ("못 푼 토픽 경로를 토픽으로 읽는다", WK, "                            topics = [n for n in listed if \".topic.\" not in n]\n", "                            topics = list(listed)\n", [KEYED_T]),
]

# ── 12a-R3-5s ④ — 줄 동사 검사에서 상태 설정 호출 이름을 뺀다 ──
CASES += [
 ("set_ 호출을 줄 동사로 센다", IDX, "                d, verb = direction(_without_setters(text)), \"\"\n", "                d, verb = direction(text), \"\"\n", [HANDOFF2_T]),
 ("맨 set 호출까지 지운다", IDX, "_SETTER_CALL = re.compile(r\"\\bset(?:_\\w+|[A-Z]\\w*)\\s*\\(\")\n", "_SETTER_CALL = re.compile(r\"\\bset\\w*\\s*\\(\")\n", [HANDOFF2_T]),
]

# ── 12a-R3-5s ⑤ — config 조회의 인자가 품는 값은 그 결과가 품는다(리터럴 인자 → 매개변수 → config 조회 → 동사) ──
HANDOFF3_T = "tests/knowledge/test_index.py::test_리터럴_인자는_받는_함수의_매개변수로_들어가_config_조회를_거쳐_그_뒤_동사가_방향이다"
CASES += [
 ("config 조회 결과가 인자의 값을 품지 않는다", IDX, "        if _is_config_call(node) or is_ctor(fn, node) or _string_method(node):\n", "        if is_ctor(fn, node) or _string_method(node):\n", [HANDOFF3_T, BOARD_KEYED_T]),
 ("인자와 무관한 config 조회 결과도 품는다", IDX, "        if _is_config_call(node) or is_ctor(fn, node) or _string_method(node):\n", "        if _is_config_call(node):\n            return True\n        if is_ctor(fn, node) or _string_method(node):\n", [HANDOFF3_T]),
]

# ── 12a-R3-5s ⑥ — 걸은 클래스의 구독 토픽 입력은 보존 범위·발행 선언으로 ──
WALK_TOPIC_T = "tests/application/test_walk.py::test_걸은_클래스의_구독_토픽_입력은_보존_범위로_읽고_쓴_쪽은_발행_선언이며_비었으면_거기서_멈춘다"
BOARD_QUIET_T = "tests/test_board_walk.py::test_걸은_클래스가_구독하는_토픽은_보존_범위와_발행_선언으로_읽고_비었으면_거기서_멈춘다"
LOCAL_SOURCE_T = "tests/test_local_case.py::test_source_missing은_원천_키가_없고_source_blank은_빈_배열이며_둘_다_요약_키의_data는_빈_배열이다"
CASES += [
 ("토픽 입력을 kafka.tail로 읽어 값의 쓴 쪽을 찾는다", WK, "        for name, kind in found_inputs:\n            if kind == \"topic\":\n", "        for name, kind in found_inputs:\n            if kind == \"topic\" and False:\n", [WALK_TOPIC_T, BOARD_QUIET_T]),
 ("토픽 홉의 쓴 쪽 칸에 발행 선언을 안 적는다", WK, "                shown, svcs = published(name)\n                # 섞인 토픽", "                shown, svcs = \"\", ()\n                # 섞인 토픽", [WALK_TOPIC_T, BOARD_QUIET_T]),
 ("빈 토픽 입력에서 값의 쓴 쪽을 찾는다", WK, "        elif stop_hop.kind == \"topic\" and ev in subscribed_at:\n", "        elif False:\n", [WALK_TOPIC_T, BOARD_QUIET_T]),
 ("범위 읽기 실패한 토픽 입력을 본 것으로 센다", WK, "                elif isinstance(tdata, dict):\n                    real += 1\n                else:\n                    missed.append(f\"읽기 실패 {name}\")\n", "                else:\n                    real += 1\n                if False:\n                    missed.append(f\"읽기 실패 {name}\")\n", [WALK_TOPIC_T]),
 ("못 푼 토픽 경로를 걸은 클래스의 토픽으로 읽는다", WK, "                if \".topic.\" in name:\n                    remember(f\"{writer}: 토픽 경로 {name}의 값을 모른다(사이트 선언에서 못 바꿨다) — 읽지 않는다\")\n                    missed.append(f\"토픽 경로 {name} 값 모름\")\n", "                if False:\n                    remember(f\"{writer}: 토픽 경로 {name}의 값을 모른다(사이트 선언에서 못 바꿨다) — 읽지 않는다\")\n                    missed.append(f\"토픽 경로 {name} 값 모름\")\n", [WALK_TOPIC_T]),
 ("source-quiet의 원천 토픽이 비지 않았다", LC, "                             else [] if variant in (\"source-missing-quiet\", \"source-quiet\")\n", "                             else [] if variant == \"source-missing-quiet\"\n", [LOCAL_SOURCE_T, BOARD_QUIET_T]),
]

# ── 12a-R3-5t ① — 구독 토픽 행의 쓴 쪽 칸은 발행 선언 하나로, 구독 클래스는 상태 꼬리 ──
CASES += [
 ("없는 키의 토픽 행이 쓴 쪽 칸에 구독 클래스를 적는다", WK, "                        pub, pub_svcs = published(topic)\n", "                        pub, pub_svcs = f\"{w} [{shown}] 구독\", cands\n", [KEYED_T, BOARD_KEYED_T]),
 ("없는 키의 토픽 행 상태에 구독 클래스가 없다", WK, "status=f\"{tstatus} · 구독 {w} [{shown}]\",\n", "status=tstatus,\n", [KEYED_T, BOARD_KEYED_T]),
 ("빈 구독 토픽의 멈춤에 발행 선언이 없다", WK, "            stopped = f\"구독 토픽이 비었다 — {stop_hop.key}({w_} [{shown_}] · {stop_hop.service})\"\n", "            stopped = f\"구독 토픽이 비었다 — {stop_hop.key}({w_} [{shown_}])\"\n", [KEYED_T, BOARD_KEYED_T]),
 ('걸은 클래스의 토픽 행 상태에 구독 클래스가 없다', WK, 'status=f"{tstatus} · 구독 {who_}", bad=tbad, evidence_id=tev,\n', 'status=tstatus, bad=tbad, evidence_id=tev,\n', [WALK_TOPIC_T, BOARD_QUIET_T]),
]

# ── 12a-R3-5t ③ — 비지 않은 토픽 행은 `정상 — …` ──
CASES += [
 ("비지 않은 토픽 행에 판정 낱말이 없다", WK, "    return (f\"비었다 — {text}\" if not left else f\"정상 — {text}\"), not left, f\"범위 {rng}, 남은 메시지 {left}\"\n", "    return (f\"비었다 — {text}\" if not left else text), not left, f\"범위 {rng}, 남은 메시지 {left}\"\n", [KEYED_T, WALK_TOPIC_T, BOARD_KEYED_T]),
]

# ── 12a-R3-5t ② — 인덱스가 모르는 쓴 쪽은 같은 GBM 다른 사이트의 같은 키 값에서 ──
PEER_T = "tests/application/test_walk.py::test_인덱스에_쓰는_클래스가_없으면_다른_사이트의_같은_키_값이_대는_클래스를_쓴_쪽으로_채우고_출처를_칸에_적는다"
PEER_CLI_T = "tests/test_cli_case_walk.py::test_peer_reader는_같은_GBM의_다른_사이트에_같은_키를_그_사이트의_이름으로_묻고_없으면_같은_템플릿의_첫_키를_읽고_안_닿는_사이트는_다시_안_묻는다"
BOARD_PEER_T = "tests/test_board_walk.py::test_인덱스에_쓰는_클래스가_없는_키는_다른_사이트의_같은_키_값이_대는_클래스로_쓴_쪽을_채우고_그_구독_토픽까지_걷는다"
LOCAL_PALETTE_T = "tests/test_local_case.py::test_palette_empty는_공용_팔레트_키가_빈_배열이고_그_쓴_쪽_클래스는_서비스_디렉터리_밖과_다른_레포에_같은_이름으로_있다"
CASES += [
 ("쓰기 줄 0이어도 다른 사이트 값을 안 본다", WK, "            elsewhere = await peer_writer(template, key)\n", "            elsewhere = \"다른 사이트에도 없다\"\n", [PEER_T, BOARD_PEER_T]),
 ("다른 사이트 값의 출처를 쓴 쪽 칸에 안 적는다", WK, "            return (w, f\"{shown} · {fct} 값의 {at}\", cands, params, uev, f\"쓴 쪽은 {fct}의 같은 키 값({at})에서 — 인덱스 쓰기 줄 0({uev})\",\n", "            return (w, shown, cands, params, uev, f\"쓴 쪽은 {fct}의 같은 키 값({at})에서 — 인덱스 쓰기 줄 0({uev})\",\n", [PEER_T, BOARD_PEER_T]),
 ("다른 사이트 값이 인덱스 클래스를 안 대도 쓴 쪽으로 쓴다", WK, "        if not w:\n            return f\"{fct}의 같은 키 {read_key} 값이 대는 이름은 인덱스 클래스가 아니다\"\n", "        if not w:\n            w = \"refresh-job\"\n", [PEER_T]),
 ("peer 리더가 다른 GBM의 사이트도 묻는다", MN, "    others = [e for e in load_registry(config_root).active() if e.gbm == gbm and e.fct != fct]\n", "    others = [e for e in load_registry(config_root).active() if e.fct != fct]\n", [PEER_CLI_T]),
 ("peer 리더가 비활성 사이트도 묻는다", MN, "    others = [e for e in load_registry(config_root).active() if e.gbm == gbm and e.fct != fct]\n", "    others = [e for e in load_registry(config_root).sites if e.gbm == gbm and e.fct != fct]\n", [PEER_CLI_T]),
 ("안 닿은 사이트를 다시 묻는다", MN, "                if got is not None and got.status != \"ok\":\n                    dead.add(entry.fct)\n                    continue\n", "                if got is not None and got.status != \"ok\":\n                    continue\n", [PEER_CLI_T]),
 ("같은 키가 없을 때 같은 템플릿의 키를 안 본다", MN, "                for sibling in keys[:1]:\n", "                for sibling in keys[:0]:\n", [PEER_CLI_T]),
 ("palette-source-missing에 원천 색 키가 있다", LC, "            **({} if variant in _PALETTE_SOURCE_GONE else\n", "            **({} if False else\n", [LOCAL_PALETTE_T, BOARD_PEER_T]),
]

# ── 12a-R3-5t ④ — 다른 사이트에 물을 키는 그 사이트의 이름 목록으로 ──
CASES += [
 ("다른 사이트 키를 이 사이트 이름 그대로 묻는다", MN, "                named = await renamed(entry, key, template)\n", "                named = (key, template)\n", [PEER_CLI_T, BOARD_PEER_T]),
 ("scan 패턴을 이 사이트 템플릿의 머리로 만든다", MN, "                scanned = await got_reader.scan(f\"{key_head(their_template)}*\")\n", "                scanned = await got_reader.scan(f\"{key_head(template)}*\")\n", [PEER_CLI_T]),
 ("그 사이트가 선언하지 않은 키도 글자 그대로 묻는다", MN, "                if named is None:\n                    continue                                       # 그 사이트는 그 키를 선언하지 않는다 — 읽지 않는다(묻는 수에도 안 센다)\n", "                if named is None:\n                    named = (key, template)\n", [PEER_CLI_T]),
 ("CLI가 peer 리더에 이름 목록을 안 준다", MN, "        peer, close_peers = _peer_reader(args.config_root, gbm, fct, env=env, clock=clock, seeds=seeds, names_for=code.names_for if code else None,\n                                         bundle=_graph_dir(args, env, gbm))\n        try:\n            # 조사(", "        peer, close_peers = _peer_reader(args.config_root, gbm, fct, env=env, clock=clock, seeds=seeds)\n        try:\n            # 조사(", [BOARD_PEER_T]),
 ("palette-source-missing의 sevt 키에 접두어가 없다", LC, "        **({\"peers\": {\"sevt\": {\"redis\": {\"sevt:palette:source\": json.dumps(", "        **({\"peers\": {\"sevt\": {\"redis\": {\"palette:source\": json.dumps(", [BOARD_PEER_T, LOCAL_PALETTE_T]),
 ("sevt 층에 키 접두어가 없다", LC, "        \"infra\": {\"kafka\": {\"consumer\": {\"group_id\": \"sevt-mx-core\", \"topic\": {\"topic2\": \"sevt.alarm.main\"}}}},\n        \"redis_key\": {\"prefix\": \"sevt\"},\n", "        \"infra\": {\"kafka\": {\"consumer\": {\"group_id\": \"sevt-mx-core\", \"topic\": {\"topic2\": \"sevt.alarm.main\"}}}},\n", [BOARD_PEER_T, LOCAL_PALETTE_T]),
]

# ── 12a-R3-5u ① — 채운 쓴 쪽의 코드에 구독 토픽이 없으면 다른 사이트 값의 source.topic을 이 사이트 이름으로 ──
PEER_TOPIC_T = "tests/application/test_walk.py::test_채운_쓴_쪽의_코드에_구독_토픽이_없으면_다른_사이트_값의_source_topic을_이_사이트_이름으로_바꿔_입력_토픽_홉으로_잇는다"
CASES += [
 ("채운 쓴 쪽의 토픽을 값의 source.topic으로 안 잇는다", WK, "                    if not topics and not stopped and src_here:\n                        topics = [src_here]\n", "                    if False:\n                        topics = [src_here]\n", [PEER_TOPIC_T, BOARD_PEER_T]),
 ("코드에 구독 토픽이 있어도 값의 source.topic으로 바꾼다", WK, "                    if not topics and not stopped and src_here:\n", "                    if not stopped and src_here:\n", [PEER_TOPIC_T]),
 ("값의 source.topic을 이 사이트 이름으로 안 바꾼다", MN, "        return {their: mine[\"topic\"][path] for path, their in theirs[\"topic\"].items() if path in mine[\"topic\"]}\n", "        return {}\n", [PEER_CLI_T, BOARD_PEER_T]),
 ("다른 사이트를 안 물은 까닭을 주에 안 적는다", WK, "            return \"다른 사이트 값은 안 물었다(읽기·시간 상한)\"\n", "            return \"다른 사이트에도 없다\"\n", [PEER_TOPIC_T]),
 ("palette-source-missing의 sevt 값에 source가 없다", LC, "                                                                                    \"source\": {\"topic\": \"sevt.alarm.main\", \"partition\": 0, \"offset\": 3}},\n", "                                                                                    },\n", [BOARD_PEER_T, LOCAL_PALETTE_T]),
 ("sevt 층이 topic2를 사이트 이름으로 안 덮는다", LC, "        \"infra\": {\"kafka\": {\"consumer\": {\"group_id\": \"sevt-mx-core\", \"topic\": {\"topic2\": \"sevt.alarm.main\"}}}},\n", "        \"infra\": {\"kafka\": {\"consumer\": {\"group_id\": \"sevt-mx-core\"}}},\n", [BOARD_PEER_T, LOCAL_PALETTE_T]),
]

# ── 12a-R3-5u ② — 발행 선언 없는 구독 토픽에서 멈췄으면 그 토픽 이름이 바깥 쪽의 원인 자리 ──
OUTSIDE_T = "tests/application/test_verdict.py::test_걷기가_발행_선언_없는_구독_토픽에서_멈췄으면_그_토픽_이름이_바깥_쪽의_자리다"
OUTSIDE_VERIFY_T = "tests/application/test_verdict.py::test_verify는_바깥_토픽_이름을_component로_받고_되묻기_줄에_그_자리를_댄다"
OUTSIDE_BRIEF_T = "tests/application/test_briefing.py::test_판정_재료의_component_후보는_걷기가_멈춘_발행_선언_없는_구독_토픽을_바깥_쪽의_자리로_댄다"
OUTSIDE_PROMPT_T = "tests/application/test_verdict.py::test_판정_프롬프트는_component가_데이터를_만드는_서비스라고_말한다"
CASES += [
 ("바깥 토픽 자리가 멈춤을 안 본다", CS, "        if not self.stopped.startswith((\"구독 토픽이 비었다\", \"구독 토픽에 그 유형이 없다\")):\n            return \"\"\n", "        if False:\n            return \"\"\n", [OUTSIDE_T]),
 ("발행 선언 있는 토픽도 바깥 자리로 준다", CS, "        if stop is None or stop.kind != \"topic\" or not stop.service.startswith(\"발행 선언 없음\"):\n", "        if stop is None or stop.kind != \"topic\":\n", [OUTSIDE_T, OUTSIDE_VERIFY_T, OUTSIDE_BRIEF_T]),
 ("판정 재료가 바깥 자리를 안 준다", B, "            \"components\": components_line(tuple(services), outside=state.walk.outside_topic() if state.walk else \"\"),\n", "            \"components\": components_line(tuple(services)),\n", [OUTSIDE_BRIEF_T]),
 ("바깥 토픽 이름을 component로 안 받는다", ND, "        if outside and component == outside:\n            return None\n", "        if False:\n            return None\n", [OUTSIDE_VERIFY_T]),
 ("되묻기 줄이 바깥 자리를 안 댄다", ND, "    slot = f\" — 발행 선언 없는 구독 토픽은 그 이름 그대로 external로: {outside}\" if outside else \"\"\n", "    slot = \"\"\n", [OUTSIDE_VERIFY_T]),
 ("판정 프롬프트가 바깥 자리를 안 말한다", ICP, "  걷기가 발행 선언이 없는 구독 토픽(우리 밖)에서 멈췄으면 그 토픽 이름이 위 목록에 바깥 쪽의 자리로 적혀 있다 — 바깥 쪽이 원인이면 발행자 이름을\n  지어내지 말고 그 토픽 이름을 component에 그대로 적어라.\n", "", [OUTSIDE_PROMPT_T]),
]

# ── 12a-R3-5u ③·③-b — 없는 경로엔 인덱스의 같은 이름 파일 · 리드 스키마의 params는 자유형(③의 세 속성이 측정 #31에서 회귀) ──
ELSEWHERE_T = "tests/infrastructure/test_deployed_code.py::test_code_read에_다른_서비스의_경로를_주면_그_경로가_어느_서비스에_있는지_안내한다"
SCHEMA_T = "tests/application/test_lead.py::test_답_스키마는_턴마다_모양이_다르고_판정만_닫힌다"
CASES += [
 ('없는 경로에 같은 이름 파일을 안 댄다', D, '        return f" — {\' · \'.join(parts)}{f\' 외 {left}\' if left else \'\'} — 그 path로 다시 내라"\n', '        return ""\n', [ELSEWHERE_T]),
 ("인덱스가 아는 경로에도 같은 이름 파일을 댄다", D, "        if any(s.file == path and s.repo == repo for s in modules):\n            return \"\"\n", "        if False:\n            return \"\"\n", [ELSEWHERE_T]),
 ('같은 이름 파일을 서비스 없이 댄다', D, '(f"service={svc!r}" if svc else "")', '("")', [ELSEWHERE_T]),
 ("리드 스키마의 params에 속성을 적는다", LD, "    \"id\": _ID, \"goal\": {\"type\": \"string\"}, \"action\": {\"type\": \"string\"}, \"params\": {\"type\": \"object\"},\n", "    \"id\": _ID, \"goal\": {\"type\": \"string\"}, \"action\": {\"type\": \"string\"}, \"params\": {\"type\": \"object\", \"properties\": {\"line\": {\"type\": \"integer\", \"minimum\": 1}}},\n", [SCHEMA_T]),
]

# ── 12a-R3-5v ① — 재생 스냅샷(스냅샷 밖 읽기는 실패, Kafka 띄엄 오프셋, 뜬 시각 고정) + 입구의 scan 실패 ──
KAFKA_SPARSE_T = "tests/infrastructure/test_stubs.py::test_kafka_시드가_begin_end와_띄엄_오프셋을_주면_그대로_답하고_안_뜬_오프셋과_꼬리는_실패다"
REPLAY_T = "tests/infrastructure/test_factory.py::test_재생_스냅샷이면_스냅샷_밖_읽기는_없음이_아니라_실패이고_관측_시각은_뜬_시각이다"
REPLAY_REST_T = "tests/infrastructure/test_factory.py::test_재생_REST는_인자별로_뜬_응답만_답하고_인자_없는_응답은_재생에서_안_쓴다"
REPLAY_CLOCK_T = "tests/test_cli_case_walk.py::test_재생_스냅샷이면_CLI의_지금은_뜬_시각이고_LLM과_걷기_예산만_실시계다"
REPLAY_WALK_T = "tests/test_cli_case_walk.py::test_case_walk은_재생_스냅샷의_인자별_REST_캡처로_입구를_읽고_인자_없는_응답은_안_쓴다"
REPLAY_PEER_T = "tests/test_cli_case_walk.py::test_재생에서_다른_사이트_리더는_안_뜬_키를_없음으로_보지_않고_그_사이트를_못_읽은_것으로_넘긴다"
INTAKE_SCAN_T = "tests/application/test_intake_map.py::test_템플릿_scan이_실패해_후보가_없으면_선언_키를_모른다가_아니라_scan_실패를_적는다"
CASES += [
 ("재생이 안 뜬 Redis 키를 없음으로 답한다", ST, "            if self._outside:\n                return ProbeResult.failed(f\"스냅샷 밖 — 키 {key}는 안 떴다\", source=source, clock=self._clock, error_code=\"not_recorded\")\n            return ProbeResult.succeeded(None, source=source, clock=self._clock)\n", "            return ProbeResult.succeeded(None, source=source, clock=self._clock)\n", [REPLAY_T]),
 ("재생의 관측 시각이 지금이다", ST, "    at = snapshot.captured_at\n    return lambda: at\n", "    return clock\n", [REPLAY_T]),
 ("있는 키의 TTL을 재생에서도 만료 없음으로 답한다", ST, "            if self._snapshot is not None:\n", "            if False:\n", [REPLAY_T]),
 ("Kafka 띄엄 오프셋의 빈 자리를 보존 범위 밖으로 답한다", ST, "        if caught is None:\n            return ProbeResult.failed(f\"스냅샷 밖 — {topic}[0]@{int(offset)}는 안 떴다(뜬 오프셋 {len(self._caught[topic])}개)\",\n                                      source=source, clock=self._clock, error_code=\"not_recorded\")\n", "        if caught is None:\n            return ProbeResult.succeeded({**head, \"found\": False, \"message\": None, \"bytes\": 0, \"note\": \"보존 범위 밖\"}, source=source, clock=self._clock)\n", [KAFKA_SPARSE_T]),
 ("Kafka 재생 꼴의 end를 안 본다", ST, "            if isinstance(seed, dict) and \"end\" in seed:\n", "            if False:\n", [KAFKA_SPARSE_T, REPLAY_T]),
 ("꼬리의 안 뜬 오프셋을 건너뛴다", ST, "        missing = [o for o in want if o not in caught]\n", "        missing, want = [], [o for o in want if o in caught]\n", [KAFKA_SPARSE_T]),
 ("재생 Mongo가 안 뜬 컬렉션을 빈 결과로 답한다", ST, "        if self._outside and collection not in self._collections:\n", "        if False:\n", [REPLAY_T]),
 ("재생 Kafka가 안 뜬 토픽의 꼬리를 빈 목록으로 답한다", ST, "            if self._outside:\n                return ProbeResult.failed(f\"스냅샷 밖 — 토픽 {topic}은 안 떴다\", source=source, clock=self._clock, error_code=\"not_recorded\")\n", "", [REPLAY_T]),
 ("REST 캡처의 인자를 안 본다", ST, "                if json.dumps(theirs, sort_keys=True, ensure_ascii=False, default=str) == asked:\n", "                if True:\n", [REPLAY_REST_T]),
 ("재생 REST가 인자 없는 응답을 쓴다", ST, "        elif self._outside:\n", "        elif False:\n", [REPLAY_REST_T, REPLAY_WALK_T]),
 ("조립이 재생 머리를 스텁에 안 넘긴다", ROOT / "src/infrastructure/factory.py", "        snapshot = snapshot_of(seeds)\n", "        snapshot = None\n", [REPLAY_T]),
 ("CLI의 지금이 재생에서도 실시계다", MN, "            made = lambda: at                                      # noqa: E731\n", "            made = _wall_clock(args, env)\n", [REPLAY_CLOCK_T, REPLAY_WALK_T]),
 ("재생 머리 오류를 사람 말로 안 바꾼다", MN, "    except ValidationError as exc:\n        first = exc.errors()[0]\n", "    except KeyError as exc:\n        first = exc.errors()[0]\n", [REPLAY_CLOCK_T]),
 ("다른 사이트 리더가 재생 머리를 안 받는다", MN, "clock=clock, snapshot=snapshot_of(seeds)) if peer_seeds else None\n", "clock=clock) if peer_seeds else None\n", [REPLAY_PEER_T]),
 ("입구가 scan 실패를 버린다", IM, "        if scanned.status != \"ok\":\n            unscanned.append(", "        if False:\n            unscanned.append(", [INTAKE_SCAN_T]),
]

# ── 12a-R3-5v ② — 다른 사이트 값이 댄 쓴 쪽은 이 사이트에서 그 파이프라인이 돌 때만(병합 config의 켜짐, GBM 층만이면 배포 커밋의 정의) ──
PIPE_T = "tests/infrastructure/test_deployed_code.py::test_pipeline_here는_이_사이트_병합_config의_켜짐을_보고_GBM_층에서만_켜졌으면_배포_커밋의_클래스_정의를_본다"
PIPE_WALK_T = "tests/application/test_walk.py::test_다른_사이트_값이_대는_쓴_쪽은_이_사이트에서_그_파이프라인이_돌_때만_채우고_아니면_그_사실을_주에_적는다"
BOARD_ELSEWHERE_T = "tests/test_board_walk.py::test_다른_사이트_값이_대는_쓴_쪽이_이_사이트에서_꺼진_파이프라인이면_채우지_않고_그_사실을_주에_적는다"
LOCAL_TOPO_PIPE_T = "tests/test_local_case.py::test_batch는_요약_키를_직접_쓰지_않고_명령에_실어_보낸다"
CASES += [
 ("파이프라인 선언이 없어도 이 사이트에서 돈다고 본다", D, "        if spec is None:\n            return \"이 사이트에서 도는지 확인할 선언이 없다(토폴로지 pipelines)\"\n", "        if spec is None:\n            return \"\"\n", [PIPE_T]),
 ("꺼진 파이프라인을 켜졌다고 본다", D, "        on = [f for f in found if _truthy(f[2])]\n", "        on = found\n", [PIPE_T, BOARD_ELSEWHERE_T]),
 ("config에 없는 클래스도 돈다고 본다", D, "            return f\"이 사이트 config에 {class_name} 파이프라인이 없다\"\n", "            return \"\"\n", [PIPE_T]),
 ("GBM 층에서만 켜져도 배포 커밋을 안 본다", D, "        return await self._defined_at_pin(class_name, on[0][0])\n", "        return \"\"\n", [PIPE_T]),
 ("사이트 층이 켠 것도 배포 커밋을 본다", D, "        if any(by_site for *_, by_site in on):\n            return \"\"\n", "", [PIPE_T]),
 ("배포 커밋에서 클래스 정의가 아니라 파일만 본다", D, "        if not any(isinstance(node, ast.ClassDef) and node.name == class_name for node in ast.walk(tree)):\n", "        if False:\n", [PIPE_T]),
 ("켜짐을 사이트 층이 적었는지 안 본다", D, "                by_site = any(_has_path(value, [*where, spec.enabled_key]) for value in site_values)\n", "                by_site = True\n", [PIPE_T]),
 ("다른 사이트 값이 대는 쓴 쪽을 이 사이트 확인 없이 쓴다", WK, "            if off:\n                return f\"{fct}의 같은 키 {read_key} 값이 대는 {w} — {off}\"\n", "", [PIPE_WALK_T, BOARD_ELSEWHERE_T]),
 ("이 사이트 확인이 던지면 채운다", WK, "                off = f\"이 사이트에서 도는지 확인하지 못했다({type(exc).__name__})\"\n", "                off = \"\"\n", [PIPE_WALK_T]),
 ("걷기 노드가 이 사이트 확인을 안 넘긴다", ND, "peer=deps.peer, pipeline_here=deps.pipeline_here, routed=deps.routed,", "peer=deps.peer, routed=deps.routed,", [BOARD_ELSEWHERE_T]),
 ('코드 묶음이 이 사이트 확인을 안 넘긴다', MN, '    return {"pipeline_here": getattr(code, "pipeline_here", None), "routed":', '    return {"pipeline_here": None, "routed":', [BOARD_ELSEWHERE_T, "tests/test_cli_case_walk.py::test_case_walk와_case_investigate는_코드_자리에서_같은_묶음을_받는다"]),
 ("측정판이 sevt에서만 켜진 쓴 쪽을 안 심는다", LC, "\"event_type\": \"PaletteImporter\" if variant == \"palette-seeder-elsewhere\"\n", "\"event_type\": \"PaletteSeeder\" if variant == \"palette-seeder-elsewhere\"\n", [BOARD_ELSEWHERE_T, LOCAL_PALETTE_T]),
 ("측정판 GBM 층이 PaletteImporter를 켠다", LC, "\"palette_import\": {\"enabled\": False, \"module\": \"common.palette\", \"class\": \"PaletteImporter\"}}},\n", "\"palette_import\": {\"enabled\": True, \"module\": \"common.palette\", \"class\": \"PaletteImporter\"}}},\n", [BOARD_ELSEWHERE_T, LOCAL_PALETTE_T]),
 ("측정판 토폴로지에 파이프라인 선언이 없다", LC, "    return {**topo, \"services\": dict(BOARD_SERVICES),\n            \"pipelines\": {\"class_key\": \"class\", \"enabled_key\": \"enabled\", \"router\": {\"type_enum\": \"FeedKind\", \"pipeline_enum\": \"Pipeline\", \"type_field\": \"feed\"}},\n", "    return {**topo, \"services\": dict(BOARD_SERVICES),\n", [LOCAL_TOPO_PIPE_T]),
]

# ── 12a-R3-5v ③ — 이름 목록이 레포 전체 스냅샷을 받지 않는다(받아 둔 것은 쓰고, 없으면 층 파일만 경로마다 한 번) ──
NAMES_FAST_T = "tests/infrastructure/test_deployed_code.py::test_이름_목록은_스냅샷이_없으면_레포_전체를_받지_않고_층_파일만_경로마다_한_번_읽는다"
NAMES_SNAP_T = "tests/infrastructure/test_deployed_code.py::test_사이트_층_읽기는_스냅샷_뒤로는_git을_안_띄운다"
GRAPH_BUNDLE_T = "tests/knowledge/test_cli_code.py::test_code_graph는_GBM_하나에_번들을_만들고_사이트는_덮은_값만_적는다"
CASES += [
 ("이름 목록이 레포 전체 스냅샷을 받는다", D, "        taken = self._snapshots.get((known.repo, self.pinned()[known.repo]))\n        snap = taken[0] if taken is not None else None\n", "        snap = await self.snapshot_for(known.repo)\n", [NAMES_FAST_T]),
 ("층 파일을 물을 때마다 다시 읽는다", D, "        if key not in self._layer_texts:\n", "        if True:\n", [NAMES_FAST_T]),
 ("받아 둔 스냅샷을 이름 목록이 안 쓴다", D, "            if snap is not None:\n                text = snap.get(path)\n", "            if False:\n                text = snap.get(path)\n", [NAMES_SNAP_T]),
 ("code graph가 스냅샷을 먼저 안 받는다", MN, "        for repo in code.pinned():\n            await code.snapshot_for(repo)\n", "", [GRAPH_BUNDLE_T]),
]

# ── 12a-R3-5v ④ — 정체 감지(R4에서 당김): 새 증거 0인 라운드는 사유를 주고, 연달아 둘째면 판정; 열린 가설 0 + 새 작업 없음도 판정 ──
STALL_T = "tests/application/test_nodes.py::test_라운드의_새_증거가_0이면_사유를_주고_연달아_둘째면_리드가_계속이어도_판정한다"
SETTLED_T = "tests/application/test_nodes.py::test_열린_가설이_없고_새_작업이_없으면_리드가_계속이어도_판정한다"
CASES += [
 ("정체를 안 센다", ND, "        stalls = state.stalls + 1 if state.progress_mark is not None and progress <= state.progress_mark else 0\n", "        stalls = 0\n", [STALL_T]),
 ("표시 전 State도 정체로 센다", ND, "state.progress_mark is not None and progress <= state.progress_mark", "progress <= (state.progress_mark or 0)", [STALL_T]),
 ("정체 사유를 안 준다", ND, "        if stalls:\n            tail = ", "        if False:\n            tail = ", [STALL_T]),
 ("정체 둘째에도 판정 안 한다", ND, "        if stalls >= 2:\n            return {**patch, \"decision\": \"conclude\", \"stopped_by\": \"stalled\"}\n", "", [STALL_T]),
 ("frame이 라운드 시작의 진척을 안 적는다", ND, "                \"progress_mark\": _progress(state),\n                \"round\": 1}", "                \"round\": 1}", [STALL_T]),
 ("끝난 읽기를 진척으로 안 센다", ND, "    return len(state.evidence) + sum(1 for t in state.plan_tasks if t.status == \"ok\")\n", "    return len(state.evidence)\n", [STALL_T]),
 ("가설이 다 닫혀도 계속한다", ND, "        if not fresh and settled and not any(h.status == \"open\" for h in settled):\n", "        if False:\n", [SETTLED_T]),
 ("새 작업이 있어도 가설이 닫히면 판정한다", ND, "        if not fresh and settled and not any(", "        if settled and not any(", [SETTLED_T]),
 ("정체로 끝난 이유를 판정 재료가 말로 안 옮긴다", B, "          \"stalled\": \"두 라운드 연달아 새 증거가 없었다(낸 읽기가 전부 반려·중복·실패)\",\n", "", [STALL_T]),
]

# ── 12a-R3-5v ⑤ — 예시가 걷기의 아직 안 낸 칸을 셋까지 한 라운드에 묶는다 ──
RUNGS_T = "tests/application/test_briefing.py::test_예시는_걷기의_아직_안_낸_칸을_셋까지_한_라운드에_묶는다"
PINS_T = "tests/application/test_nodes.py::test_한_라운드에_묶어_낸_걷기_칸은_전부_pinned다"
CASES += [
 ("예시가 걷기 칸을 하나만 낸다", B, "    return left[:WALK_RUNGS_PER_ROUND]\n", "    return left[:1]\n", [RUNGS_T]),
 ("예시가 이미 낸 걷기 칸도 다시 낸다", B, "for r in walk.rungs if not _issued(tasks, r.action, **r.params)]", "for r in walk.rungs]", [RUNGS_T]),
 ("frame 예시가 걷기 칸을 안 묶는다", B, "        if rungs:\n            # 걷기의 칸을 묶는다(R3-5v ⑤) — 홉 한 칸 대신 아직 안 낸 칸 셋까지.\n            shapes.extend((a, p) for a, p, _ in rungs)\n        elif hop:", "        if hop:", [RUNGS_T]),
 ("integrate 예시가 걷기 칸을 안 묶는다", B, "        if rungs:\n            # 걷기의 아직 안 낸 칸을 한 라운드에 묶는다", "        if False:\n            # 걷기의 아직 안 낸 칸을 한 라운드에 묶는다", [RUNGS_T]),
 ("frame 재료가 걷기 칸을 안 넘긴다", B, "hop=next_hop(target, code_index=code_index, walk=state.walk),\n                                     rungs=pending_rungs(state.walk, state.plan_tasks, code_index=code_index)),", "hop=next_hop(target, code_index=code_index, walk=state.walk),\n                                     rungs=()),", [RUNGS_T]),
 ("integrate 재료가 걷기 칸을 안 넘긴다", B, "target=target, walk=state.walk,\n                                     rungs=pending_rungs(state.walk, state.plan_tasks, code_index=code_index)),", "target=target, walk=state.walk,\n                                     rungs=()),", [RUNGS_T]),
 ("묶음의 둘째 칸부터 pinned를 안 단다", ND, "        return rungs[:WALK_RUNGS_PER_ROUND]\n", "        return rungs[:1]\n", [PINS_T]),
 ("받을 때 묶음 pins를 안 본다", ND, "    pins = pins or ([hop] if hop is not None else [])\n", "    pins = [hop] if hop is not None else []\n", [PINS_T]),
 ('frame이 묶음 pins를 안 넘긴다', ND, '            hop=_hop(state, deps), pins=_pins(state, deps), not_topics=', '            hop=_hop(state, deps), not_topics=', [PINS_T]),
 ('integrate가 묶음 pins를 안 넘긴다', ND, '                hop=_hop(base, deps), pins=_pins(base, deps), not_topics=', '                hop=_hop(base, deps), not_topics=', [PINS_T]),
 ("받을 때의 pins가 걷기를 안 본다", ND, "    hop = next_hop(state.target, code_index=deps.code_index, walk=state.walk)\n    return [hop]", "    hop = next_hop(state.target, code_index=deps.code_index)\n    return [hop]", [WHOP_T]),
]

# ── 12a-R3-5v ⑦ — 네이티브 함수 호출 옵션(response_format "tools"): 강제한 함수의 인자가 답, 액션 턴은 액션마다 required까지 묶은 스키마 ──
TOOLS_T = "tests/infrastructure/test_llm_adapters.py::test_response_format이_tools면_스키마를_강제한_함수_호출로_보내고_그_인자를_답으로_읽는다"
ASK_PER_ACTION_T = "tests/application/test_lead.py::test_어댑터가_네이티브_함수_호출이면_ask_json이_액션마다_묶인_스키마를_보낸다"
SCHEMA_PER_ACTION_T = "tests/application/test_lead.py::test_네이티브_함수_호출이면_액션_턴의_태스크_스키마가_액션마다_required까지_묶인다"
CASES += [
 ("tools 모드에서도 response_format으로 보낸다", LFM, "    if mode == \"tools\":\n        if schema is None:\n", "    if False:\n        if schema is None:\n", [TOOLS_T]),
 ("tools 모드가 함수를 강제하지 않는다", LFM, ",\n                \"tool_choice\": {\"type\": \"function\", \"function\": {\"name\": name}}}", "}", [TOOLS_T]),
 ("http 어댑터가 함수 인자를 안 읽는다", LH, "            if calls:\n                text = calls[0][\"function\"][\"arguments\"]\n", "", [TOOLS_T]),
 ("chat_model 스트림이 함수 인자 조각을 안 모은다", LCM, "                text = \"\".join(tool_parts) or \"\".join(parts)\n", "                text = \"\".join(parts)\n", [TOOLS_T]),
 ("chat_model이 함수 인자를 안 읽는다", LCM, "                text = _tool_arguments(message) or str(getattr(message, \"content\", message) or \"\")\n", "                text = str(getattr(message, \"content\", message) or \"\")\n", [TOOLS_T]),
 ("http 어댑터가 액션마다 묶은 스키마를 안 청한다", LH, "        return self._cfg.response_format == \"tools\"\n", "        return False\n", [TOOLS_T]),
 ("ask_json이 어댑터의 함수 호출을 안 본다", LD, "per_action=bool(getattr(llm, \"per_action\", False))", "per_action=False", [ASK_PER_ACTION_T]),
 ("액션마다 스키마의 인자를 닫지 않는다", LD, "                       \"required\": list(required), \"additionalProperties\": False},\n", "                       \"required\": list(required)},\n", [SCHEMA_PER_ACTION_T]),
 ("액션마다 스키마에 필수 인자가 없다", LD, "                       \"required\": list(required), \"additionalProperties\": False},\n", "                       \"required\": [], \"additionalProperties\": False},\n", [SCHEMA_PER_ACTION_T]),
]
# ── 12a-R3-5w ① — 다른 사이트 이름 목록은 번들에서, 걷기 시계 밖에서 ──
GNAMES_T = "tests/knowledge/test_graph_build.py::test_번들은_사이트마다_그_사이트의_이름_목록_전부도_든다"
GNAMES_CLI_T = "tests/knowledge/test_cli_code.py::test_code_graph는_GBM_하나에_번들을_만들고_사이트는_덮은_값만_적는다"
PEER_BUNDLE_T = "tests/test_cli_case_walk.py::test_peer_reader는_번들의_사이트별_이름_목록을_만들_때_읽고_번들에_없는_사이트만_층에서_찾는다"
WALK_WIRE_T = "tests/test_cli_case_walk.py::test_case_walk은_target으로_입구를_돌리고_케이스_블록만_찍으며_아무것도_남기지_않는다"
INV_WIRE_T = "tests/application/test_lead.py::test_CLI가_실제로_돈다"
CASES += [
 ("번들에 사이트 이름 목록을 안 쓴다", MN, "        gb.write_site_names(out_dir, one, _run(code.names_for(one))[0])\n", "", [GNAMES_CLI_T]),
 ("번들 이름 목록을 안 읽는다", MN, "    if bundle is not None:\n        from src.knowledge import graph_build as gb\n", "    if False:\n        from src.knowledge import graph_build as gb\n", [PEER_BUNDLE_T]),
 ("번들에 없는 사이트도 층에서 안 찾는다", MN, "            if names_for is not None:\n                try:\n                    found, _ = await names_for(site)", "            if names_for is not None and bundle is None:\n                try:\n                    found, _ = await names_for(site)", [PEER_BUNDLE_T]),
 ("없는 이름 목록 파일을 빈 목록으로 읽는다", GBD, "        rows = json.loads(site_names_file(bundle, fct).read_text(encoding=\"utf-8\"))\n    except (OSError, ValueError):\n        return None", "        rows = json.loads(site_names_file(bundle, fct).read_text(encoding=\"utf-8\"))\n    except (OSError, ValueError):\n        return []", [GNAMES_T]),
 ("case walk가 번들 자리를 안 넘긴다", MN, "tools.services, tools.flow_graph\n        peer, close_peers = _peer_reader(args.config_root, gbm, fct, env=env, clock=clock, seeds=seeds, names_for=code.names_for if code else None,\n                                         bundle=_graph_dir(args, env, gbm))", "tools.services, tools.flow_graph\n        peer, close_peers = _peer_reader(args.config_root, gbm, fct, env=env, clock=clock, seeds=seeds, names_for=code.names_for if code else None)", [WALK_WIRE_T]),
 ("조사가 번들 자리를 안 넘긴다", MN, "        built[\"graph\"] = tools.graph_note\n        peer, close_peers = _peer_reader(args.config_root, gbm, fct, env=env, clock=clock, seeds=seeds, names_for=code.names_for if code else None,\n                                         bundle=_graph_dir(args, env, gbm))", "        built[\"graph\"] = tools.graph_note\n        peer, close_peers = _peer_reader(args.config_root, gbm, fct, env=env, clock=clock, seeds=seeds, names_for=code.names_for if code else None)", [INV_WIRE_T]),
]
# ── 12a-R3-5w ② — 라우터가 유형별로 나눠 보내는 토픽은 정상이 아니라 모름 ──
ROUTED_T = "tests/infrastructure/test_deployed_code.py::test_routed_types는_클래스가_라우터_유형표를_거쳐_받으면_섞인_유형_수와_그_클래스의_유형을_적는다"
MIXED_T = "tests/application/test_walk.py::test_라우터가_유형별로_나눠_보내는_토픽은_남은_메시지가_있어도_정상이_아니라_모름이다"
BOARD_MIXED_T = "tests/test_board_walk.py::test_인덱스에_쓰는_클래스가_없는_키는_다른_사이트의_같은_키_값이_대는_클래스로_쓴_쪽을_채우고_그_구독_토픽까지_걷는다"
CASES += [
 ("라우터 선언이 있어도 유형표를 안 본다", DCP, "        if router is None:\n            return None\n        wanted: set[str] = set()", "        if True:\n            return None\n        wanted: set[str] = set()", [ROUTED_T]),
 ("유형 하나뿐인 짝도 섞였다고 한다", DCP, "        if hit and len(kinds) > 1:", "        if hit:", [ROUTED_T]),
 ("파이프라인 열거 멤버를 값으로 안 맞춘다", DCP, "if m in wanted or v in wanted}", "if m in wanted}", [ROUTED_T]),
 ("짝의 둘째 파이프라인부터 안 본다", DCP, "            flows = [_enum_ref(e, pipeline_enum) for e in node.elts[1:]]", "            flows = [_enum_ref(e, pipeline_enum) for e in node.elts[1:2]]", [ROUTED_T]),
 ("유형표 확인 실패를 빈 문자열로 삼킨다", DCP, "                self._routed[class_name] = f\"라우터 유형표를 확인하지 못했다({type(exc).__name__})\"", "                self._routed[class_name] = \"\"", [ROUTED_T]),
 ("섞인 토픽도 정상이라 한다", WK, "    if left and mixed:\n", "    if False:\n", [MIXED_T]),
 ("빈 섞인 토픽도 모름이라 한다", WK, "    if left and mixed:\n", "    if mixed:\n", [MIXED_T]),
 ("걸은 클래스의 토픽에 라우터를 안 묻는다", WK, "_topic_status(tdata, tgot.error or \"증거 없음\", await mixed_of(writer))", "_topic_status(tdata, tgot.error or \"증거 없음\")", [MIXED_T]),
 ("쓴 쪽의 토픽에 라우터를 안 묻는다", WK, "_topic_status(tdata, tgot.error or \"증거 없음\", await mixed_of(w))", "_topic_status(tdata, tgot.error or \"증거 없음\")", [MIXED_T]),
 ("섞인 토픽을 본 입력으로 센다", WK, "                unsure = isinstance(tdata, dict) and tstatus.startswith(\"모름 — \")", "                unsure = False", [MIXED_T]),
 ("라우터 확인이 던지면 정상이라 한다", WK, "            return f\"라우터 유형표를 확인하지 못했다({type(exc).__name__})\"\n", "            return \"\"\n", [MIXED_T]),
 ("걷기 노드가 라우터 확인을 안 넘긴다", ND, "pipeline_here=deps.pipeline_here, routed=deps.routed, message_keys", "pipeline_here=deps.pipeline_here, message_keys", [BOARD_MIXED_T]),
 ('코드 묶음이 라우터 확인을 안 넘긴다', MN, '"routed": getattr(code, "routed_types", None),', '"routed": None,', [BOARD_MIXED_T]),
 ("측정판 토폴로지에 라우터 선언이 없다", ROOT / "tools/local_case.py", ", \"router\": {\"type_enum\": \"FeedKind\", \"pipeline_enum\": \"Pipeline\", \"type_field\": \"feed\"}},\n            # 값의 상태 자리", "},\n            # 값의 상태 자리", [LOCAL_TOPO_PIPE_T]),
]
# ── 12a-R3-5x ① — 선언이 비어 꺼진 기능은 기동을 막지 않는 주의로 ──
BOOTF = ROOT / "src/boot.py"
NOTICE_T = "tests/knowledge/test_cli_code.py::test_토폴로지에_pipelines가_없으면_boot과_code_status가_기동을_막지_않는_주의로_말한다"
CASES += [
 ("pipelines 선언 없음을 말하지 않는다", BOOTF, "    if topology.pipelines is None:\n        return \"토폴로지 pipelines 선언 없음", "    if False:\n        return \"토폴로지 pipelines 선언 없음", [NOTICE_T]),
 ("router 선언 없음을 말하지 않는다", BOOTF, "    if topology.pipelines.router is None:", "    if False:", [NOTICE_T]),
 ("boot이 주의를 안 찍는다", MN, "        print(f\"  {switch_line(env)}\")\n        for notice in notices:\n            print(f\"  ⚠ {notice}\")\n", "        print(f\"  {switch_line(env)}\")\n", [NOTICE_T]),
 ("주의가 기동을 막는다", MN, "            print(f\"  ⚠ {notice}\")\n        return 0\n", "            print(f\"  ⚠ {notice}\")\n        return 1 if notices else 0\n", [NOTICE_T]),
 ("code status가 선언 없음을 안 찍는다", MN, "    if (notice := pipeline_notice(topology)):", "    if False and (notice := pipeline_notice(topology)):", [NOTICE_T]),
]
# ── 12a-R3-5x ② — 옛 번들(사이트 이름 목록 없음)을 code status가 말한다 ──
UNLISTED_T = "tests/knowledge/test_cli_code.py::test_code_status와_flow는_그_사이트의_값으로_말한다"
CASES += [
 ("옛 번들 사이트를 말하지 않는다", MN, "    if unlisted:\n        print(f\"       ⚠ 번들에 사이트 이름 목록 없음", "    if False:\n        print(f\"       ⚠ 번들에 사이트 이름 목록 없음", [UNLISTED_T]),
 ("다른 사이트의 이름 목록은 안 본다", MN, "    asked = [fct] + [e.fct for e in load_registry(args.config_root).active() if e.gbm == gbm and e.fct != fct]", "    asked = [fct]", [UNLISTED_T]),
 ("있는 이름 목록도 없다고 한다", MN, "    unlisted = [one for one in asked if gb.read_site_names(out_dir, one) is None]", "    unlisted = [one for one in asked if gb.read_site_names(out_dir, one) is not None]", [UNLISTED_T]),
]
# ── 12a-R3-5x ③ — 유형표는 (레포, 커밋)마다 한 번 ──
CASES += [
 ("유형표를 클래스마다 다시 푼다", DCP, "        if key not in self._router_tables:", "        if True:", [ROUTED_T]),
]
# ── 12a-R3-5x ④ — L1(정체 감지)·L2(사다리 칸 묶기) 카운터를 트레이스에 ──
COUNTERS_T = "tests/application/test_lead.py::test_액션_턴마다_정체_사유와_묶은_칸_수가_트레이스로_간다"
TRACER_COUNT_T = "tests/application/test_lead.py::test_트레이서가_액션_턴의_카운터를_파일_머리에_한_줄로_남기고_case_trace가_모은다"
DIGEST_COUNT_T = "tests/application/test_trace_digest.py::test_요약_끝에_L1_L2_카운터의_케이스_합계가_붙는다"
CASES += [
 ("트레이서에 카운터를 안 넘긴다", LD, "            node, state.round, prompt, text, error, latency_s, waited_s, wait_source, note, stats, counters)", "            node, state.round, prompt, text, error, latency_s, waited_s, wait_source, note, stats, None)", [COUNTERS_T]),
 ("정체 사유를 안 센다", LD, "        counters = ({\"stalled\": 1 if state.stalls else 0,", "        counters = ({\"stalled\": 0,", [COUNTERS_T]),
 ("묶은 칸을 안 센다", LD, "                     \"rungs\": len(briefing.pending_rungs(state.walk, state.plan_tasks, code_index=code_index))}", "                     \"rungs\": 0}", [COUNTERS_T]),
 ("판정 턴에도 카운터를 단다", LD, "                    if node in (\"frame\", \"integrate\") else None)", "                    if node else None)", [COUNTERS_T]),
 ("트레이스 파일에 카운터 줄이 없다", MN, "        if counters is not None:\n            took += f\"카운터:", "        if False:\n            took += f\"카운터:", [TRACER_COUNT_T]),
 ("case trace가 카운터를 안 모은다", ROOT / "src/application/trace_digest.py", "        if found:\n            counted[(round_no, node)] = (int(found.group(1)), int(found.group(2)))", "        if False:\n            counted[(round_no, node)] = (int(found.group(1)), int(found.group(2)))", [DIGEST_COUNT_T, TRACER_COUNT_T]),
 ("재시도도 따로 센다", ROOT / "src/application/trace_digest.py", "            counted[(round_no, node)] = (int(found.group(1)), int(found.group(2)))", "            counted[(round_no, node, name)] = (int(found.group(1)), int(found.group(2)))", [DIGEST_COUNT_T]),
 ("묶은 칸이 0인 라운드도 센다", ROOT / "src/application/trace_digest.py", "        bundled = [rungs for _, rungs in counted.values() if rungs]", "        bundled = [rungs for _, rungs in counted.values()]", [DIGEST_COUNT_T]),
]
# ── 12a-R3-5y ① — 검증 사실 한 줄(최상위 인용의 잘림 · 다른 레포 코드) ──
FACTS_T = "tests/application/test_verdict.py::test_검증은_최상위_인용의_잘림과_다른_레포_코드를_사실_한_줄로_남기고_판정_블록이_찍는다"
FACTS_CLI_T = "tests/application/test_lead.py::test_CLI가_실제로_돈다"
CASES += [
 ("검증 사실에 잘림을 안 센다", ND, "최상위 인용 잘림 {sum(1 for e in ids if e in cut)}/{len(ids)}", "최상위 인용 잘림 {0}/{len(ids)}", [FACTS_T]),
 ("검증 사실에 다른 레포 코드를 안 센다", ND, "다른 레포 코드 {sum(1 for r in repos if r != service_repos[root.component])}/{len(repos)}", "다른 레포 코드 {0}/{len(repos)}", [FACTS_T]),
 ("서비스 아닌 component도 레포를 센다", ND, "    if root.component not in service_repos:\n        return f\"{head} · 다른 레포 코드 해당 없음", "    if False:\n        return f\"{head} · 다른 레포 코드 해당 없음", [FACTS_T]),
 ("verify가 검증 사실을 안 남긴다", ND, "            return {\"verify_problems\": [], \"verify_facts\": facts(capped), **(", "            return {\"verify_problems\": [], **(", [FACTS_T]),
 ("판정 블록이 검증 사실을 안 찍는다", ROOT / "src/application/diagnose.py", "    if state.verify_facts:\n", "    if False:\n", [FACTS_T, FACTS_CLI_T]),
]
# ── 12a-R3-5y ② — KafkaInspectorPort.count_type: 섞인 토픽에서 한 유형만 센다 ──
COUNT_KI_T = "tests/infrastructure/test_kafka_inspector.py::test_count_type은_파티션마다_끝에서_N건을_세고_유형_칸의_값을_문자열로_견주며_그룹에_안_들어간다"
COUNT_STOP_T = "tests/infrastructure/test_kafka_inspector.py::test_count_type은_시간_상한이나_빈_응답에서_멈추면_그_까닭을_적고_봉투는_잘린_것이다"
COUNT_STUB_T = "tests/infrastructure/test_stubs.py::test_스텁_count_type은_시드_메시지에서_세고_재생_꼴은_인자별_녹화_결과만_돌려준다"
CASES += [
 ("유형 값을 문자열로 안 견준다", KI, "        if str(kind) in self._wanted:", "        if kind in self._wanted:", [COUNT_KI_T]),
 ("유형 칸이 없는 메시지도 유형 칸 든 수에 센다", KI, "        if not ok or isinstance(kind, (dict, list)) or kind is None:\n            return\n        row[\"with_field\"] += 1", "        if False:\n            return\n        row[\"with_field\"] += 1", [COUNT_KI_T]),
 ('창을 끝에서 N건이 아니라 처음부터 센다', KI, '        return max(begin, end - max(self.head["max_messages"], 0))', '        return begin', [COUNT_STUB_T]),
 ("가장 최근 맞은 메시지를 안 고른다", KI, "            if self._latest is None or key > self._latest:", "            if self._latest is None:", [COUNT_KI_T, "tests/infrastructure/test_kafka_inspector.py::test_count_type은_끝에서_조각씩_뒤로_읽어_멈춰도_가장_최근_쪽을_덮고_센_범위를_조각_그대로_적는다"]),
 ('유형 세기가 시간 상한을 안 본다', KI, '                if _mono() >= deadline:\n                    stopped = f"시간 상한', '                if False:\n                    stopped = f"시간 상한', [COUNT_STOP_T]),
 ("빈 응답에서 멈춘 까닭을 안 적는다", KI, "                        stopped = f\"빈 응답 {EMPTY_POLLS}번\"", "                        stopped = \"\"", [COUNT_STOP_T]),
 ('다 못 센 유형 세기도 봉투가 온전하다', KI, '                                         truncated_reason=(f"{cut}에서 멈췄다 — 다 못 셌다" if cut else None))', '                                         truncated_reason=None)', [COUNT_STOP_T]),
 ('유형 세기가 오프셋을 커밋한다', KI, 'enable_auto_commit=False,   # ← 커밋도 안 한다\n                                        auto_offset_reset="earliest",\n                                        max_partition_fetch_bytes=COUNT_FETCH_BYTES)\n            await self._started(consumer)\n            tps = [TopicPartition(actual, p) for p in partitions]\n            consumer.assign(tps)                                    # ← subscribe가 아니다\n            ends = await consumer.end_offsets(tps)\n            begins = await consumer.beginning_offsets(tps)\n            called', 'enable_auto_commit=True,\n                                        auto_offset_reset="earliest",\n                                        max_partition_fetch_bytes=COUNT_FETCH_BYTES)\n            await self._started(consumer)\n            tps = [TopicPartition(actual, p) for p in partitions]\n            consumer.assign(tps)                                    # ← subscribe가 아니다\n            ends = await consumer.end_offsets(tps)\n            begins = await consumer.beginning_offsets(tps)\n            called', [COUNT_KI_T]),
 ("재생 꼴 토픽도 시드 메시지에서 센다", ST, "        if topic in self._replayed or (topic not in self._ends and self._outside):", "        if topic not in self._ends and self._outside:", [COUNT_STUB_T]),
 ('녹화 인자를 안 맞춰 본다', ST, 'if isinstance(c.get("params"), dict) and recorded_args(c["params"]) == args), None)', 'if isinstance(c.get("params"), dict) and True), None)', [COUNT_STUB_T]),
]
# ── 12a-R3-5y ③ — 유형 세기의 인자(코드가 유형표에서) · `kafka.count_type {topic, class}` · 결과 문장 ──
TCSPEC_T = "tests/infrastructure/test_deployed_code.py::test_type_count_spec은_클래스와_짝인_유형_열거_멤버의_값과_선언한_유형_칸을_준다"
TCRUN_T = "tests/application/test_runner_probe.py::test_kafka_count_type은_클래스에서_유형_값을_풀어_config의_상한으로_세고_그_문장을_증거_머리로_싣는다"
TCSENT_T = "tests/application/test_walk.py::test_유형_세기_문장은_0건_전부_0건_일부_k건_멈춤_유형_칸_없음을_가르고_센_창의_오프셋과_시각을_붙인다"
CASES += [
 ('유형 열거 정의 파일을 안 읽는다', DCP, ', f"class {router.type_enum}", f"{router.type_enum}."]', ', f"{router.type_enum}."]', [TCSPEC_T]),
 ('셀 값 대신 멤버 이름을 준다', DCP, 'return router.type_field, [kinds_of[name] for name in hit], hit', 'return router.type_field, list(hit), hit', [TCSPEC_T]),
 ('리터럴 아닌 멤버 값을 그대로 센다', DCP, '            if unknown:\n                return f"유형 열거 멤버', '            if False:\n                return f"유형 열거 멤버', [TCSPEC_T]),
 ('유형 칸 선언 없이도 센다', DCP, '            if router is None or not router.type_field:', '            if router is None:', [TCSPEC_T]),
 ('정수 유형 값을 리터럴로 안 본다', DCP, 'isinstance(literal, (str, int)) and not isinstance(literal, bool)', 'isinstance(literal, str)', [TCSPEC_T]),
 ('라우터를 안 거치는 클래스의 까닭을 안 적는다', DCP, '            if found is None:\n                return f"{class_name}은 라우터 유형표를', '            if False:\n                return f"{class_name}은 라우터 유형표를', [TCSPEC_T]),
 ('셀 값을 파이프라인 열거에서 푼다', DCP, 'kinds_of.update(_enum_members(tree, router.type_enum))', 'kinds_of.update(_enum_members(tree, router.pipeline_enum))', [TCSPEC_T]),
 ('유형 칸 선언을 못 받는다', ROOT / "src/knowledge/schema.py", '    type_field: str | None = Field(default=None, min_length=1)\n', '', [TCSPEC_T]),
 ('유형 세기 액션이 등재되지 않았다', AC, '    "kafka.count_type":    ("kafka", "count_type",    ("topic", "class"),      ()),\n', '', [TCRUN_T]),
 ('유형 세기 액션이 클래스를 안 받는다', AC, '("kafka", "count_type",    ("topic", "class"),', '("kafka", "count_type",    ("topic",),', [TCRUN_T]),
 ('유형 세기 실행기 분기가 없다', RP, '        elif task.action == "kafka.count_type":\n            result = await self._count_type(task.params, source)\n', '', [TCRUN_T]),
 ('리드가 댄 유형 값을 받는다', RP, '        problem = action_problem("kafka.count_type", params)\n        if problem is not None:', '        problem = None\n        if problem is not None:', [TCRUN_T]),
 ('유형 세기가 config 상한을 안 쓴다', RP, 'max_messages=self._type_count[0], max_seconds=self._type_count[1], sample_ages=self._type_samples[0],', 'max_messages=20000, max_seconds=self._type_count[1], sample_ages=self._type_samples[0],', [TCRUN_T]),
 ('유형 세기 결과에 멤버 이름을 안 얹는다', RP, '{**got.data, "types": list(names)}', '{**got.data}', [TCRUN_T]),
 ('유형 세기 증거 머리가 문장이 아니다', RP, '            head = type_count_status(result.data, "")[0]', '            head = _summarize(result.data)', [TCRUN_T]),
 ('코드가 푼 못 세는 까닭을 버린다', RP, '        if isinstance(spec, str):\n            return ProbeResult.failed(spec,', '        if isinstance(spec, str):\n            return ProbeResult.failed("셀 수 없다",', [TCRUN_T]),
 ('0건이 보존 범위 전부여도 일부라고 쓴다', RP, '    if data.get("whole"):\n        ranges', '    if False:\n        ranges', [TCSENT_T]),
 ('유형 칸이 없는 창을 0건 나쁨으로 쓴다', RP, '    if counted and not data.get("with_field"):', '    if False:', [TCSENT_T]),
 ('멈춘 세기를 비었다로 쓴다', RP, '    if data.get("stopped"):\n        return (f"모름 — {names} 세다 멈춤', '    if False:\n        return (f"모름 — {names} 세다 멈춤', [TCSENT_T]),
 ('센 창의 시각을 안 붙인다', RP, '    when = f"{data[\'first_at\']}~{data[\'last_at\']}" if data.get("first_at") and data.get("last_at") else ""', '    when = ""', [TCSENT_T]),
 ('0건 일부를 나쁨으로 안 친다', RP, '그 앞은 안 셌다{sampled}", True,', '그 앞은 안 셌다{sampled}", False,', [TCSENT_T]),
 ('0건 전부를 나쁨으로 안 친다', RP, 'True,\n                f"{names} 0건(보존 범위 전부 {counted}건)"', 'False,\n                f"{names} 0건(보존 범위 전부 {counted}건)"', [TCSENT_T]),
 ('여러 파티션의 센 범위를 첫 파티션만 적는다', RP, '    elif len(rows) == 1:\n        where = f"오프셋 {pieces[0]}"', '    elif True:\n        where = f"오프셋 {pieces[0]}"', [TCSENT_T]),
 ('가장 최근 그 유형 메시지의 파티션을 안 적는다', RP, '        at_ = f"오프셋 {latest.get(\'offset\')}" if len(rows) == 1 else', '        at_ = f"오프셋 {latest.get(\'offset\')}" if True else', [TCSENT_T]),
 ('유형을 멤버 이름이 아니라 값으로 말한다', RP, 'names = "·".join(data.get("types") or data.get("values") or [])', 'names = "·".join(data.get("values") or [])', [TCSENT_T, TCRUN_T]),
 ('맞은 건이 있어도 비었다로 쓴다', RP, '    if matched:\n        latest = data.get("latest") or {}', '    if False:\n        latest = data.get("latest") or {}', [TCSENT_T]),
]
# ── 12a-R3-5y ④ — 걷기의 유형 세기: 섞인 토픽 행에서만 · 0건이면 그 유형이 없다로 멈춤 · tail 칸 비움·바꿈 · 남은 예산 < T면 안 센다 · 머리줄의 센 초 ──
TCWALK_T = "tests/application/test_walk.py::test_걸은_클래스의_섞인_구독_토픽은_그_클래스의_유형만_세고_0건이면_그_유형이_없다로_멈추며_tail_칸이_없다"
TCBUDGET_T = "tests/application/test_walk.py::test_걷기는_섞인_행을_걷기가_끝난_뒤_멈출_자리에서만_세고_읽기_수와_시간_상한_밖이며_센_초는_머리줄에_따로_적는다"
TCKEYED_T = "tests/application/test_walk.py::test_없는_키를_쓰는_클래스의_섞인_구독_토픽도_세고_셌으면_tail_칸을_비우며_안_셌으면_tail_대신_세기_칸이다"
TCCLI_T = "tests/test_cli_case_walk.py::test_걷기의_유형_세기는_토폴로지가_유형_칸을_선언했을_때만_켠다"
CASES += [
 ('걷기가 걸은 클래스의 섞인 토픽에서 안 센다', WK, '                if unsure and count_types:\n                    mixed_rows.append(', '                if False:\n                    mixed_rows.append(', [TCWALK_T]),
 ('걷기가 없는 키의 쓴 쪽의 섞인 토픽에서 안 센다', WK, '                        if count_types and isinstance(tdata, dict) and tstatus.startswith("모름 — "):\n                            mixed_rows.append(', '                        if False:\n                            mixed_rows.append(', [TCKEYED_T, BOARD_PEER_T]),
 ('세기가 꺼져도 센다', WK, '                if unsure and count_types:\n                    mixed_rows.append(', '                if unsure:\n                    mixed_rows.append(', [TCWALK_T]),
 ('세기를 걷기 읽기 수에 센다', WK, '        nonlocal count_spent, count_runs\n        before = elapsed()\n        task = _task(f"t-{start + counter + number}"', '        nonlocal count_spent, count_runs, counter\n        counter += 1\n        before = elapsed()\n        task = _task(f"t-{start + counter - 1 + number}"', [TCBUDGET_T]),
 ('멈출 자리 밖의 섞인 행도 센다', WK, '        mine = [row for row in mixed_rows if hops[row["at"]].parent == at_stop]', '        mine = list(mixed_rows)', [TCBUDGET_T]),
 ('센 초를 안 잰다', WK, '        count_spent += elapsed() - before\n', '', [TCBUDGET_T]),
 ('센 횟수를 안 센다', WK, '        count_runs += 1\n', '', [TCWALK_T, TCBUDGET_T]),
 ('세기 인자에 클래스를 안 싣는다', WK, '{"topic": topic, "class": cls}).model_copy', '{"topic": topic}).model_copy', [TCWALK_T]),
 ('센 행의 증거가 보존 범위 읽기다', WK, '            hev = cev or old.evidence_id\n            counted_at[hev] = piece', '            hev = old.evidence_id\n            counted_at[hev] = piece', [TCWALK_T]),
 ('센 행이 정상이어도 입력을 못 봤다고 쓴다', WK, '                if status.startswith("모름 — "):\n                    walked_at[row["walked"]] = info._replace(missed=', '                if True:\n                    walked_at[row["walked"]] = info._replace(missed=', [TCWALK_T]),
 ('세다 멈춘 사실을 못 본 입력에 안 적는다', WK, 'missed=tuple(f"{row[\'topic\']} {piece}" if m == lack else m for m in info.missed))', 'missed=info.missed)', [TCWALK_T]),
 ('그 유형 0건도 구독 토픽이 비었다로 멈춘다(걸은 클래스)', WK, '            if ev in counted_at:\n                # 섞인 토픽에서 그 클래스의 유형이 0건(R3-5y ④) — 셌으니 tail 칸은 없다.', '            if False:\n                # 섞인 토픽에서 그 클래스의 유형이 0건(R3-5y ④) — 셌으니 tail 칸은 없다.', [TCWALK_T]),
 ('그 유형 0건도 구독 토픽이 비었다로 멈춘다(없는 키의 쓴 쪽)', WK, '            if ev in counted_at:\n                # 섞인 토픽에서 그 클래스의 유형이 0건(R3-5y ④) — 토픽은 비지 않았다.', '            if False:\n                # 섞인 토픽에서 그 클래스의 유형이 0건(R3-5y ④) — 토픽은 비지 않았다.', [TCKEYED_T, BOARD_PEER_T]),
 ('셌어도 그 토픽의 tail 칸을 둔다', WK, 'for t, _, tev in ranges_ if tev and tev not in counted_at]', 'for t, _, tev in ranges_ if tev]', [TCKEYED_T]),
 ('상한으로 못 셌어도 세기 칸이 아니라 tail이다', WK, 'evidence=tev) if tev in uncounted\n', 'evidence=tev) if False\n', [TCKEYED_T]),
 ('세기 수 상한으로 안 센 행에 세기 칸을 안 단다', WK, '        uncounted.update(hops[row["at"]].evidence_id for row in mine[MAX_COUNTS:])', '        uncounted.update(())', [TCKEYED_T]),
 ('머리줄에 센 횟수·초를 안 적는다', CS, '        counted = f"(유형 세기 {self.counts}번 {self.count_seconds:.1f}초)" if self.counts else ""', '        counted = ""', [TCWALK_T, TCBUDGET_T]),
 ('센 횟수·초를 걷기에 안 싣는다', WK, 'counts=count_runs, count_seconds=count_spent, ', '', [TCWALK_T, TCBUDGET_T]),
 ('그 유형 0건 멈춤의 바깥 토픽을 바깥 자리로 안 본다', CS, 'startswith(("구독 토픽이 비었다", "구독 토픽에 그 유형이 없다"))', 'startswith(("구독 토픽이 비었다",))', [OUTSIDE_T]),
 ('걷기 노드가 세기 켜짐을 안 넘긴다', ND, '\n                                  count_types=deps.count_types, value_status=', '\n                                  value_status=', [BOARD_PEER_T]),
 ('코드 묶음이 세기 켜짐을 안 넘긴다', MN, '"count_types": _counts_types(code),', '"count_types": False,', [BOARD_PEER_T]),
 ('유형 칸 선언이 없어도 세기를 켠다', MN, '    return bool(callable(field) and field())', '    return True', [TCCLI_T]),
 ('코드가 유형 칸 선언을 안 알린다', DCP, '        return spec.router.type_field if spec is not None and spec.router is not None else None', '        return None', [BOARD_PEER_T]),
 ('측정판 메인 토픽에 팔레트 유형이 온다', ROOT / "tools/local_case.py", '"feed": ("alarm", "audit")[i % 2]}', '"feed": "palette"}', [BOARD_PEER_T]),
]
# ── 12a-R3-5y ⑤ — B-전부 상한: 최상위가 인용한 코드가 전부 component 레포 밖이면 high → medium ──
CAPF_T = "tests/application/test_verdict.py::test_최상위가_인용한_코드가_전부_다른_레포면_확신_상한_medium이고_하나라도_제_레포면_그대로다"
CASES += [
 ('B-전부 상한이 verify에 없다', ND, '            capped = cap_foreign_code(verdict, plan_tasks=state.plan_tasks, service_repos=deps.service_repos or {})\n', '            capped = verdict\n', [CAPF_T]),
 ('제 레포 코드가 하나라도 있어도 깎는다', ND, '    if not repos or home in repos:', '    if not repos:', [CAPF_T]),
 ('인용 코드가 0건이어도 깎는다', ND, '    if not repos or home in repos:', '    if home in repos:', [CAPF_T]),
 ('external도 깎는다', ND, 'if root is None or verdict.confidence != "high" or verdict.verdict_type == "external" or root.component not in service_repos:', 'if root is None or verdict.confidence != "high" or root.component not in service_repos:', [CAPF_T]),
 ('이미 medium이어도 다시 깎는다', ND, 'if root is None or verdict.confidence != "high" or verdict.verdict_type == "external" or root.component not in service_repos:', 'if root is None or verdict.verdict_type == "external" or root.component not in service_repos:', [CAPF_T]),
 ('서비스 아닌 component도 레포를 견준다', ND, 'if root is None or verdict.confidence != "high" or verdict.verdict_type == "external" or root.component not in service_repos:', 'if root is None or verdict.confidence != "high" or verdict.verdict_type == "external":', [CAPF_T]),
 ('B-전부 상한의 caveat을 안 적는다', ND, '— 확신 상한 medium"\n    return verdict.model_copy(update={"confidence": "medium", "caveats": verdict.caveats + [note]})', '— 확신 상한 medium"\n    return verdict.model_copy(update={"confidence": "medium"})', [CAPF_T]),
 ('B-전부 상한이 확신을 안 깎는다', ND, '— 확신 상한 medium"\n    return verdict.model_copy(update={"confidence": "medium", "caveats": verdict.caveats + [note]})', '— 확신 상한 medium"\n    return verdict.model_copy(update={"caveats": verdict.caveats + [note]})', [CAPF_T]),
]
# ── 12a-R3-5z ① — 유형 세기 끝 창: 끝에서 조각씩 뒤로 · 모든 갈래에 창 · 끝 n건·얼마나 전 · fetch 상한 · 바이트·초 ──
TZTAIL_T = "tests/infrastructure/test_kafka_inspector.py::test_count_type은_끝에서_조각씩_뒤로_읽어_멈춰도_가장_최근_쪽을_덮고_센_범위를_조각_그대로_적는다"
TZRUN_T = "tests/application/test_runner_probe.py::test_kafka_count_type은_클래스에서_유형_값을_풀어_config의_상한으로_세고_그_문장을_증거_머리로_싣는다"
CASES += [
 ('첫 조각이 끝에서 N건 전부다', KI, 'COUNT_FIRST_CHUNK = 5\n', 'COUNT_FIRST_CHUNK = 10 ** 9\n', [TZTAIL_T]),
 ('조각을 두 배로 안 늘린다', KI, '                size = min(size * 2, left)', '                size = min(size, left)', [TZTAIL_T]),
 ('끝에서 N건 상한을 안 본다', KI, '                begin, left = tally.rows[partition]["begin"], limit - tally.covered(partition)', '                begin, left = tally.rows[partition]["begin"], 10 ** 9', [COUNT_KI_T]),
 ('멈춘 조각을 센 범위에 안 적는다', KI, '                tally.cover(p, lo, upto)                            # 멈춘 조각은 읽은 데까지 따로', '                pass', [TZTAIL_T]),
 ('다 센 파티션을 안 멈춘다', KI, '                    del reading[partition]\n                    consumer.pause(by_partition[partition])', '                    del reading[partition]', [TZTAIL_T]),
 ('조각 끝 압축 구멍에서 다음 조각으로 안 간다', KI, '                    if record.offset >= hi:                         # 조각 끝이 압축 구멍이었다 — 다 읽은 것이다\n                        step(p)\n                        moved.add(p)\n                        continue', '                    if record.offset >= hi:                         # 조각 끝이 압축 구멍이었다 — 다 읽은 것이다\n                        continue', [TZTAIL_T]),
 ('같은 배치의 옛 자리 레코드로 새 조각을 끝낸다', KI, '                    if p in moved or p not in reading:', '                    if p not in reading:', [TZTAIL_T]),
 ('세기에서 fetch 상한을 안 올린다', KI, 'auto_offset_reset="earliest",\n                                        max_partition_fetch_bytes=COUNT_FETCH_BYTES)', 'auto_offset_reset="earliest")', [TZTAIL_T]),
 ('읽은 바이트를 안 센다', KI, '        self.bytes += max(int(size), 0)', '        self.bytes += 0', [TZTAIL_T, COUNT_STUB_T]),
 ('유형 세기가 부른 시각을 안 남긴다', KI, '                              tz=called.tzinfo, called_at=called.isoformat(), sample_ages=sample_ages,', '                              tz=called.tzinfo, called_at=None, sample_ages=sample_ages,', [TZTAIL_T]),
 ('유형 세기가 센 초를 안 남긴다', KI, 'tally.result(stopped, seconds=_mono() - started)', 'tally.result(stopped)', [TZTAIL_T]),
 ('부른 시각보다 얼마나 전을 안 붙인다', RP, '            when += f", 마지막 메시지는 부른 시각보다 {_ago(gap)} 전"', '            pass', [TCSENT_T]),
 ('보존 범위 전부와 끝 n건을 안 가른다', RP, '    scope = f"보존 범위 전부 {counted}건" if data.get("whole") else f"끝 {counted}건"', '    scope = f"끝 {counted}건"', [TCSENT_T]),
 ('멈춘 문장에 창이 없다', RP, "(끝 {counted}건까지 0건 — {window} · {data['stopped']})", "(끝 {counted}건까지 0건, {data['stopped']})", [TCSENT_T]),
 ('이전 녹화의 센 범위를 못 읽는다', RP, '    return [[row["from"], row["to"]]] if "from" in row and "to" in row and row["to"] > row["from"] else []', '    return []', [TCSENT_T]),
 ('한 시간 안을 분으로 안 쓴다', RP, '    if s < 3600:\n        return f"{s // 60}분"', '    if False:\n        return f"{s // 60}분"', [TCSENT_T]),
 ('이틀 넘으면 일로 안 쓴다', RP, '    if s < 2 * 86400:\n        return f"{s // 3600}시간"', '    if True:\n        return f"{s // 3600}시간"', [TCSENT_T]),
 ('센 메시지가 없어도 오프셋을 적는다', RP, '    if not any(pieces):\n        where = "센 메시지 없음"', '    if False:\n        where = "센 메시지 없음"', [TCSENT_T]),
 ('증거 본문에 바이트·초를 안 적는다', RP, 'f"읽은 바이트 {result.data.get(\'bytes\', 0)} · {result.data.get(\'seconds\', 0)}초 · 부른 시각 {result.data.get(\'called_at\') or \'모름\'}"], False', '""], False', [TZRUN_T]),
]
# ── 12a-R3-5z ② — 유형 세기 시각 표본: 상대 초 시점마다 파티션당 m건 · 표본 상한 · 비었다(표본) · 마지막으로 본 창 ──
TZSAMP_T = "tests/infrastructure/test_kafka_inspector.py::test_count_type은_끝_창이_0건이면_부른_시각_기준_상대_시점마다_파티션당_m건을_세고_시각은_결과에만_담는다"
TZSSENT_T = "tests/application/test_walk.py::test_유형_세기_문장은_끝_창과_표본이_전부_0건이면_비었다_표본이고_표본에서_보면_마지막으로_본_창을_적는다"
TZSTUB_T = "tests/infrastructure/test_stubs.py::test_스텁_count_type은_시드_메시지에서_세고_재생_꼴은_인자별_녹화_결과만_돌려준다"
TZBOARD_T = "tests/test_board_walk.py::test_인덱스에_쓰는_클래스가_없는_키는_다른_사이트의_같은_키_값이_대는_클래스로_쓴_쪽을_채우고_그_구독_토픽까지_걷는다"
CASES += [
 ('끝 창이 0건이어도 표본을 안 센다', KI, 'if not result["matched"] and not result["whole"] and sample_ages and sample_messages > 0 and sample_seconds > 0:\n                result.update(', 'if False:\n                result.update(', [TZSAMP_T]),
 ('끝 창에서 봐도 표본을 센다', KI, 'if not result["matched"] and not result["whole"] and sample_ages and sample_messages > 0 and sample_seconds > 0:\n                result.update(', 'if not result["whole"] and sample_ages and sample_messages > 0 and sample_seconds > 0:\n                result.update(', [TZSAMP_T]),
 ('시점을 부른 시각에서 안 뺀다', KI, 'found = await consumer.offsets_for_times({tp: called_ms - age * 1000 for tp in tps})', 'found = await consumer.offsets_for_times({tp: called_ms for tp in tps})', [TZSAMP_T]),
 ('끝 창 안의 시점을 안 건너뛴다', KI, '                if off is None or off >= hi:', '                if off is None:', [TZSAMP_T]),
 ('보존 처음보다 앞선 시점을 안 건너뛴다', KI, '                elif age is not None and off <= begins[tp]:', '                elif False:', [TZSAMP_T]),
 ('앞 시점과 같은 자리를 또 센다', KI, '                elif (p, off) in used:', '                elif False:', [TZSAMP_T]),
 ('창 사이에서 표본 상한을 안 본다', KI, '            if _mono() >= deadline:\n                stopped = f"표본 시간 상한 {seconds:g}초"\n                break\n            if age is None:', '            if False:\n                stopped = f"표본 시간 상한 {seconds:g}초"\n                break\n            if age is None:', [TZSAMP_T]),
 ('창을 읽다 표본 상한을 안 본다', KI, '                if _mono() >= deadline:\n                    stopped = f"표본 시간 상한 {seconds:g}초"', '                if False:\n                    stopped = f"표본 시간 상한 {seconds:g}초"', [TZSAMP_T]),
 ('본 창에서 안 멈춘다', KI, '            if stopped or windows[-1]["matched"]:', '            if stopped:', [TZSAMP_T]),
 ('표본 창의 바이트를 안 센다', KI, '"sample_bytes": sum(w["bytes"] for w in windows)', '"sample_bytes": 0', [TZSAMP_T]),
 ('표본 창 시각을 결과에 안 담는다', KI, '            at = datetime.fromtimestamp((called_ms - age * 1000) / 1000, tz=called.tzinfo).isoformat() if age is not None else None', '            at = None', [TZSAMP_T]),
 ('스텁이 표본을 안 셌다고 안 적는다', ST, '            result["sample_note"] = "스텁은 시각으로 seek하지 않는다"\n', '            pass\n', [TZSTUB_T, TZBOARD_T]),
 ('스텁이 표본 인자를 녹화 인자로 안 본다', ST, '"max_seconds": float(max_seconds),\n                "sample_ages": [int(a) for a in sample_ages], "sample_messages": int(sample_messages), "sample_seconds": float(sample_seconds)}', '"max_seconds": float(max_seconds)}', [TZSTUB_T]),
 ('비었다(표본)을 나쁨으로 안 친다', RP, 'return f"비었다(표본) — {names} 0건: {scope}({window}){sampled}", True, sample_piece', 'return f"비었다(표본) — {names} 0건: {scope}({window}){sampled}", False, sample_piece', [TZSSENT_T]),
 ('표본이 멈춰도 전부라 한다', RP, '    if data.get("samples") and empty is None and not data.get("sample_note"):', '    if False:', [TZSSENT_T]),
 ('마지막으로 본 창을 안 적는다', RP, '    hit = next((w for w in samples if w.get("matched")), None)', '    hit = None', [TZSSENT_T]),
 ('표본 창마다 시각·건수를 안 적는다', RP, '    listed = " · ".join(_sample_text(w) for w in samples)', '    listed = ""', [TZSSENT_T]),
 ('표본 시점을 일로 안 쓴다', RP, '    for unit, name in ((86400, "일"), (3600, "시간"), (60, "분")):', '    for unit, name in ((3600, "시간"), (60, "분")):', [TZSSENT_T]),
 ('실행기가 표본 인자를 안 넘긴다', RP, 'sample_ages=self._type_samples[0],\n', 'sample_ages=(),\n', [TCRUN_T]),
 ('case walk가 표본 인자를 안 넘긴다', MN, 'type_count=(app.investigation.type_count_max, app.investigation.type_count_seconds),\n                                                 type_samples=_type_samples(app)),', 'type_count=(app.investigation.type_count_max, app.investigation.type_count_seconds)),', [TZBOARD_T]),
 ('표본 시점 기본값이 비었다', SAP, '    type_count_sample_ages: list[int] = Field(default_factory=lambda: [3600, 21600, 86400, 259200, 604800, 1209600, 1814400])', '    type_count_sample_ages: list[int] = Field(default_factory=lambda: [])', [TZBOARD_T]),
]
# ── 12a-R3-5z ③ — 유형 세기 자리: 걷기가 끝난 뒤 멈출 자리의 섞인 행만, 많아야 둘, 읽기 수·시간 상한 밖 ──
CASES += [
 ('걷기가 세는 읽기에 walked를 안 단다', WK, '{"topic": topic, "class": cls}).model_copy(update={"walked": True})', '{"topic": topic, "class": cls})', [TCWALK_T]),
 ('멈출 자리에서 세기 수 상한을 안 본다', WK, '        for number, row in enumerate(mine[:MAX_COUNTS]):', '        for number, row in enumerate(mine):', [TCKEYED_T]),
 ('센 0건 행을 나쁨으로 안 바꾼다', WK, '"bad": bad_, "evidence_id": hev,', '"bad": old.bad, "evidence_id": hev,', [TCWALK_T]),
 ('센 행의 근거를 안 바꾼다', WK, '"evidence_id": hev, "basis": row["basis"]})', '"evidence_id": hev, "basis": old.basis})', [TCWALK_T]),
 ('걸은 클래스의 구독 토픽 기록을 센 증거로 안 옮긴다', WK, '                    subscribed_at[hev] = subscribed_at.pop(old.evidence_id)', '                    pass', [TCWALK_T]),
 ('없는 키 쪽 토픽 기록을 센 증거로 안 옮긴다', WK, '                topics_at[hev] = topics_at.pop(old.evidence_id)', '                pass', [TCKEYED_T]),
 ('멈춤 꼬리 토막을 센 결과로 안 바꾼다', WK, 'piece if tev_ == old.evidence_id else p_', 'p_', [TCKEYED_T]),
 ('센 행이 알려 준 입력을 센 수에 안 넣는다', WK, 'info._replace(inputs=info.inputs + 1, missed=', 'info._replace(inputs=info.inputs, missed=', [TCBUDGET_T]),
]
# ── 12a-R3-5z ④ — 리드 쪽: 유형 이름은 토픽이 아니다 · kafka.* topic이 유형 이름이면 반려 · 코드 묶음 하나 ──
CASES += [
 ('섞인 행이 유형은 토픽이 아니라고 안 말한다', DCP, '                    "(유형 이름은 토픽이 아니다 — 그 유형만 세는 읽기는 kafka.count_type {topic, class})")', '                    "")', ['tests/infrastructure/test_deployed_code.py::test_routed_types는_클래스가_라우터_유형표를_거쳐_받으면_섞인_유형_수와_그_클래스의_유형을_적는다', 'tests/infrastructure/test_deployed_code.py::test_type_count_spec은_클래스와_짝인_유형_열거_멤버의_값과_선언한_유형_칸을_준다']),
 ('유형표의 유형 이름을 안 모은다', DCP, '        return frozenset(name for _, kinds_of, _ in self._router_tables.values() for name in kinds_of)', '        return frozenset()', ['tests/infrastructure/test_deployed_code.py::test_type_count_spec은_클래스와_짝인_유형_열거_멤버의_값과_선언한_유형_칸을_준다']),
 ('유형 이름 토픽을 받는다', ND, '    if task.action.startswith("kafka.") and isinstance(topic, str) and topic in not_topics:', '    if False:', ['tests/application/test_nodes.py::test_kafka_읽기의_topic이_라우터_유형_이름이면_받을_때_거부하고_kafka_count_type을_알려_준다']),
 ('frame이 유형 이름을 안 넘긴다', ND, '            hop=_hop(state, deps), pins=_pins(state, deps), not_topics=deps.router_types() if deps.router_types else frozenset(),', '            hop=_hop(state, deps), pins=_pins(state, deps),', ['tests/application/test_nodes.py::test_frame은_코드가_아는_라우터_유형_이름을_받기_검사에_넘긴다']),
 ('integrate가 유형 이름을 안 넘긴다', ND, '                hop=_hop(base, deps), pins=_pins(base, deps), not_topics=deps.router_types() if deps.router_types else frozenset(),', '                hop=_hop(base, deps), pins=_pins(base, deps),', ['tests/application/test_nodes.py::test_integrate도_코드가_아는_라우터_유형_이름을_받기_검사에_넘긴다']),
 ('받기가 유형 이름 목록을 검사에 안 넘긴다', ND, '        problem = _accept_problem(task, not_topics)', '        problem = _accept_problem(task)', ['tests/application/test_nodes.py::test_kafka_읽기의_topic이_라우터_유형_이름이면_받을_때_거부하고_kafka_count_type을_알려_준다']),
 ('코드 묶음이 유형 이름을 안 넘긴다', MN, '"router_types": getattr(code, "type_names", None),\n', '"router_types": None,\n', ['tests/test_cli_case_walk.py::test_case_walk와_case_investigate는_코드_자리에서_같은_묶음을_받는다']),
]
# ── 12a-R3-5z ⑤ — 성공으로 비워 썼다: 상태 자리 선언 · 거기서 멈춤 · 결함 아님 (a) · 0 확인 주의 ──
CASES += [
 ('성공으로 비워 쓴 키를 안 가린다', WK, '                if bad and raw is not None and w != writer and (mark := succeeded(_unwrap(raw))):', '                if False:', ['tests/application/test_walk.py::test_입력_키가_비었고_상태_자리가_성공_값이면_성공으로_비워_썼다로_멈추고_쓴_쪽으로_안_올라간다', 'tests/test_board_walk.py::test_공용_팔레트_키가_쓴_쪽의_성공으로_비워_쓴_값이면_걷기가_거기서_멈추고_쓴_쪽으로_안_올라간다']),
 ('성공 값이 아니어도 성공으로 본다', WK, '        return f"{field}={got!r}" if found and not isinstance(got, (dict, list)) and str(got) in ok_values else ""', '        return f"{field}={got!r}" if found else ""', ['tests/application/test_walk.py::test_입력_키가_비었고_상태_자리가_성공_값이면_성공으로_비워_썼다로_멈추고_쓴_쪽으로_안_올라간다']),
 ('성공으로 비워 썼어도 쓴 쪽으로 올라간다', WK, '                        next_branches = []                                          # 성공으로 비워 썼다 — 올라가지 않는다', '                        pass', ['tests/application/test_walk.py::test_입력_키가_비었고_상태_자리가_성공_값이면_성공으로_비워_썼다로_멈추고_쓴_쪽으로_안_올라간다', 'tests/test_board_walk.py::test_공용_팔레트_키가_쓴_쪽의_성공으로_비워_쓴_값이면_걷기가_거기서_멈추고_쓴_쪽으로_안_올라간다']),
 ('성공으로 비워 쓴 멈춤이 없다', WK, '        elif ev in emptied:\n', '        elif False:\n', ['tests/application/test_walk.py::test_입력_키가_비었고_상태_자리가_성공_값이면_성공으로_비워_썼다로_멈추고_쓴_쪽으로_안_올라간다', 'tests/test_board_walk.py::test_공용_팔레트_키가_쓴_쪽의_성공으로_비워_쓴_값이면_걷기가_거기서_멈추고_쓴_쪽으로_안_올라간다']),
 ('성공으로 비워 쓴 멈춤의 칸이 그 쓴 쪽이 아니다', WK, '                rungs.append(Rung(action="code.resources", params={"name": known[0], **known[1]}, evidence=ev))', '                pass', ['tests/application/test_walk.py::test_입력_키가_비었고_상태_자리가_성공_값이면_성공으로_비워_썼다로_멈추고_쓴_쪽으로_안_올라간다']),
 ('성공으로 비워 쓴 멈춤이 결함 아님 (a)를 못 채운다', ND, '    if not (walk.stopped.startswith("입력이 다 정상") or emptied):', '    if not walk.stopped.startswith("입력이 다 정상"):', ['tests/application/test_verdict.py::test_성공으로_비워_썼다에서_멈춘_걷기도_결함_아님을_고를_수_있고_고르면_사람이_0을_확인하라는_주의가_붙는다']),
 ('성공으로 비워 쓴 멈춤에서 비워 쓴 값 인용을 안 본다', ND, '        if walk.stop_at not in cited:', '        if False:', ['tests/application/test_verdict.py::test_성공으로_비워_썼다에서_멈춘_걷기도_결함_아님을_고를_수_있고_고르면_사람이_0을_확인하라는_주의가_붙는다']),
 ('성공으로 비워 쓴 멈춤에서 읽는 클래스 코드를 안 본다', ND, '        writer = reader.writer if reader is not None else ""', '        writer = ""', ['tests/application/test_verdict.py::test_성공으로_비워_썼다에서_멈춘_걷기도_결함_아님을_고를_수_있고_고르면_사람이_0을_확인하라는_주의가_붙는다']),
 ('결함 아님에 0을 사람이 확인하라는 주의가 없다', ND, '            capped = caveat_emptied(capped, walk=state.walk)\n', '', ['tests/application/test_verdict.py::test_성공으로_비워_썼다에서_멈춘_걷기도_결함_아님을_고를_수_있고_고르면_사람이_0을_확인하라는_주의가_붙는다']),
 ('다른 판정에도 0 확인 주의를 붙인다', ND, '    if walk is None or verdict.verdict_type != "not_a_defect" or not walk.stopped.startswith(EMPTIED_STOP):', '    if walk is None or not walk.stopped.startswith(EMPTIED_STOP):', ['tests/application/test_verdict.py::test_성공으로_비워_썼다에서_멈춘_걷기도_결함_아님을_고를_수_있고_고르면_사람이_0을_확인하라는_주의가_붙는다']),
 ('걷기 노드가 상태 자리를 안 넘긴다', ND, 'value_status=deps.value_status, clock=deps.clock)', 'clock=deps.clock)', ['tests/test_board_walk.py::test_공용_팔레트_키가_쓴_쪽의_성공으로_비워_쓴_값이면_걷기가_거기서_멈추고_쓴_쪽으로_안_올라간다']),
 ('코드 묶음이 상태 자리를 안 넘긴다', MN, '            "value_status": code.value_status() if callable(getattr(code, "value_status", None)) else None}', '            "value_status": None}', ['tests/test_board_walk.py::test_공용_팔레트_키가_쓴_쪽의_성공으로_비워_쓴_값이면_걷기가_거기서_멈추고_쓴_쪽으로_안_올라간다', 'tests/test_cli_case_walk.py::test_case_walk와_case_investigate는_코드_자리에서_같은_묶음을_받는다']),
 ('코드가 상태 자리 선언을 안 알린다', DCP, '        return (spec.field, frozenset(spec.success)) if spec is not None else None', '        return None', ['tests/test_board_walk.py::test_공용_팔레트_키가_쓴_쪽의_성공으로_비워_쓴_값이면_걷기가_거기서_멈추고_쓴_쪽으로_안_올라간다']),
 ('측정판 팔레트 값에 성공 상태가 없다', LC, '**({"state": "done"} if variant == "palette-empty-done" else {})', '**{}', ['tests/test_board_walk.py::test_공용_팔레트_키가_쓴_쪽의_성공으로_비워_쓴_값이면_걷기가_거기서_멈추고_쓴_쪽으로_안_올라간다']),
]
# ── 12a-R3-5z ⑥ — 없는 키의 쓰기 경로: 코드 쓰기 줄 토픽 → config 구독 선언 · 이 키를 선언 → 키 ──
CASES += [
 ('쓰기 줄에 읽기 구간도 든다', WK, '    return _OUTPUT.findall(text[m.start():]) if m else []', '    return _OUTPUT.findall(text or "")', ['tests/application/test_walk.py::test_outputs_in은_code_resources_글의_쓰기_구간에서_자원과_쓰기_줄_자리를_읽는다', 'tests/application/test_walk.py::test_없는_키를_쓰는_클래스가_토픽에_쓰면_그_토픽을_구독하고_그_키를_선언한_서비스까지의_쓰기_경로를_행과_멈춤에_적는다']),
 ('눕힌 글의 쓰기 줄을 못 읽는다', WK, '_OUTPUT = re.compile(r"(?:\\\\n|\\n) {4}(\\S+)', '_OUTPUT = re.compile(r"(?:\\n) {4}(\\S+)', ['tests/application/test_walk.py::test_outputs_in은_code_resources_글의_쓰기_구간에서_자원과_쓰기_줄_자리를_읽는다']),
 ('쓰기 줄 자리를 첫 자리로 안 고른다', WK, ' — [^\\n]*?\\(([^()\\s]+:L\\d+)\\)")', ' — [^\\n]*\\(([^()\\s]+:L\\d+)\\)")', ['tests/application/test_walk.py::test_outputs_in은_code_resources_글의_쓰기_구간에서_자원과_쓰기_줄_자리를_읽는다']),
 ('키를 선언 안 한 구독 서비스도 잇는다', WK, '            loaders = [s for s in readers if s in declared]', '            loaders = readers', ['tests/application/test_walk.py::test_없는_키를_쓰는_클래스가_토픽에_쓰면_그_토픽을_구독하고_그_키를_선언한_서비스까지의_쓰기_경로를_행과_멈춤에_적는다']),
 ('구독 선언을 안 보고 서비스 전부를 구독으로 센다', WK, '            readers = sorted(s for s, ts in subscribed.items() if topic in ts)', '            readers = sorted(subscribed)', ['tests/application/test_walk.py::test_없는_키를_쓰는_클래스가_토픽에_쓰면_그_토픽을_구독하고_그_키를_선언한_서비스까지의_쓰기_경로를_행과_멈춤에_적는다']),
 ('이어진 길이 있어도 끊긴 길을 같이 적는다', WK, '        paths = joined or cut', '        paths = joined + cut', ['tests/application/test_walk.py::test_없는_키를_쓰는_클래스가_토픽에_쓰면_그_토픽을_구독하고_그_키를_선언한_서비스까지의_쓰기_경로를_행과_멈춤에_적는다']),
 ('토픽 아닌 쓰기도 경로로 본다', WK, '        for topic, _, at in (o for o in outputs_in(rtext) if o[1] == "topic"):', '        for topic, _, at in (o for o in outputs_in(rtext)):', ['tests/application/test_walk.py::test_없는_키를_쓰는_클래스가_토픽에_쓰면_그_토픽을_구독하고_그_키를_선언한_서비스까지의_쓰기_경로를_행과_멈춤에_적는다']),
 ('안 풀린 토픽 경로도 경로로 본다', WK, '            if ".topic." in topic:\n', '            if False:\n', ['tests/application/test_walk.py::test_없는_키를_쓰는_클래스가_토픽에_쓰면_그_토픽을_구독하고_그_키를_선언한_서비스까지의_쓰기_경로를_행과_멈춤에_적는다']),
 ('경로에 쓰기 줄 자리가 없다', WK, '            step = f"→ {topic}(코드의 쓰기 줄 {at})"', '            step = f"→ {topic}"', ['tests/application/test_walk.py::test_없는_키를_쓰는_클래스가_토픽에_쓰면_그_토픽을_구독하고_그_키를_선언한_서비스까지의_쓰기_경로를_행과_멈춤에_적는다']),
 ('이어진 서비스를 하나만 적는다', WK, '                joined.append(f"{step} → {\', \'.join(loaders)}(config 구독 선언 · 이 키를 선언) → {key}")', '                joined.append(f"{step} → {loaders[0]}(config 구독 선언 · 이 키를 선언) → {key}")', ['tests/application/test_walk.py::test_없는_키를_쓰는_클래스가_토픽에_쓰면_그_토픽을_구독하고_그_키를_선언한_서비스까지의_쓰기_경로를_행과_멈춤에_적는다']),
 ('이어진 길 끝에 키가 없다', WK, '(config 구독 선언 · 이 키를 선언) → {key}")', '(config 구독 선언 · 이 키를 선언)")', ['tests/application/test_walk.py::test_없는_키를_쓰는_클래스가_토픽에_쓰면_그_토픽을_구독하고_그_키를_선언한_서비스까지의_쓰기_경로를_행과_멈춤에_적는다']),
 ('구독 선언이 없는 것과 선언 안 한 것을 안 가른다', WK, '            if not readers:\n                cut.append(f"{step} → 구독 선언 없음")\n                continue\n', '', ['tests/application/test_walk.py::test_없는_키를_쓰는_클래스가_토픽에_쓰면_그_토픽을_구독하고_그_키를_선언한_서비스까지의_쓰기_경로를_행과_멈춤에_적는다']),
 ('없는 키 행에 쓰기 경로를 안 싣는다', WK, '            hops[row_] = hops[row_].model_copy(update={"write_path": path})', '            pass', ['tests/application/test_walk.py::test_없는_키를_쓰는_클래스가_토픽에_쓰면_그_토픽을_구독하고_그_키를_선언한_서비스까지의_쓰기_경로를_행과_멈춤에_적는다']),
 ('쓰기 경로를 엉뚱한 행에 싣는다', WK, '                    row = len(hops) - 1                                                     # 방금 적은 없는 키 행', '                    row = 0                                                                 # 방금 적은 없는 키 행', ['tests/application/test_walk.py::test_없는_키를_쓰는_클래스가_토픽에_쓰면_그_토픽을_구독하고_그_키를_선언한_서비스까지의_쓰기_경로를_행과_멈춤에_적는다']),
 ('멈춤에 쓰기 경로가 없다', WK, '            path = paths_at.get(ev, "")', '            path = ""', ['tests/application/test_walk.py::test_없는_키를_쓰는_클래스가_토픽에_쓰면_그_토픽을_구독하고_그_키를_선언한_서비스까지의_쓰기_경로를_행과_멈춤에_적는다']),
 ('행 글에 쓰기 경로가 없다', CS, '        who += f" {self.write_path}" if self.write_path else ""\n', '', ['tests/application/test_walk.py::test_없는_키를_쓰는_클래스가_토픽에_쓰면_그_토픽을_구독하고_그_키를_선언한_서비스까지의_쓰기_경로를_행과_멈춤에_적는다']),
]
# ── 12a-R3-5z ⑦ — B: 단일값 비교식 자리의 입력을 그대로 견준 통과 n/m · 빈 행 · 멈춘 클래스 입력의 그 필드 빈 행 — 걷기 주와 검증 사실 줄 ──
CASES += [
 ('비교식 입력을 견준 수를 안 남긴다', WK, '                    compared = (hit, sum(1 for r in rows if r.get(hit.field) != hit.value), len(rows),', '                    compared = None and (hit, sum(1 for r in rows if r.get(hit.field) != hit.value), len(rows),', ['tests/application/test_walk.py::test_단일값이_든_비교식이_있으면_그_입력을_그대로_견준_통과_수와_빈_행_수와_멈춘_클래스_입력의_그_필드_빈_행을_걷기_주에_적는다', 'tests/test_board_walk.py::test_c2형_단일값_사슬은_비교식_줄을_사실로_적고_원천_클래스의_입력이_다_정상이면_멈추며_뒤_칸은_나쁜_필드가_든_컴포넌트가_먼저다']),
 ('통과 수를 거꾸로 센다', WK, 'sum(1 for r in rows if r.get(hit.field) != hit.value), len(rows),', 'sum(1 for r in rows if r.get(hit.field) == hit.value), len(rows),', ['tests/application/test_walk.py::test_단일값이_든_비교식이_있으면_그_입력을_그대로_견준_통과_수와_빈_행_수와_멈춘_클래스_입력의_그_필드_빈_행을_걷기_주에_적는다']),
 ('통과 분모가 입력 행 수가 아니다', WK, 'hit.value), len(rows), sum(1 for r in rows if _blank(r.get(hit.field))), ev)', 'hit.value), 3, sum(1 for r in rows if _blank(r.get(hit.field))), ev)', ['tests/application/test_walk.py::test_단일값이_든_비교식이_있으면_그_입력을_그대로_견준_통과_수와_빈_행_수와_멈춘_클래스_입력의_그_필드_빈_행을_걷기_주에_적는다']),
 ('비교식 입력의 빈 행을 안 센다', WK, 'len(rows), sum(1 for r in rows if _blank(r.get(hit.field))), ev)', 'len(rows), len(rows), ev)', ['tests/application/test_walk.py::test_단일값이_든_비교식이_있으면_그_입력을_그대로_견준_통과_수와_빈_행_수와_멈춘_클래스_입력의_그_필드_빈_행을_걷기_주에_적는다']),
 ('공백뿐인 값을 빈 값으로 안 본다', WK, '    return value is None or (isinstance(value, str) and not value.strip())', '    return value is None or value == ""', ['tests/application/test_walk.py::test_단일값이_든_비교식이_있으면_그_입력을_그대로_견준_통과_수와_빈_행_수와_멈춘_클래스_입력의_그_필드_빈_행을_걷기_주에_적는다']),
 ('없는 필드를 빈 값으로 안 본다', WK, '    return value is None or (isinstance(value, str) and not value.strip())', '    return isinstance(value, str) and not value.strip()', ['tests/application/test_walk.py::test_단일값이_든_비교식이_있으면_그_입력을_그대로_견준_통과_수와_빈_행_수와_멈춘_클래스_입력의_그_필드_빈_행을_걷기_주에_적는다']),
 ('견준 수가 판정 함수 밖으로 안 나간다', WK, '        nonlocal literal, compared\n', '        nonlocal literal\n', ['tests/application/test_walk.py::test_단일값이_든_비교식이_있으면_그_입력을_그대로_견준_통과_수와_빈_행_수와_멈춘_클래스_입력의_그_필드_빈_행을_걷기_주에_적는다']),
 ('이어진 단일값 홉에서 멈추면 멈춘 클래스 입력을 안 본다', WK, '        if (ev == at_ev or carried.get(ev) == (hit.field, hit.value)) and up is not None and inputs_at.get(ev):', '        if ev == at_ev and up is not None and inputs_at.get(ev):', ['tests/application/test_walk.py::test_단일값이_든_비교식이_있으면_그_입력을_그대로_견준_통과_수와_빈_행_수와_멈춘_클래스_입력의_그_필드_빈_행을_걷기_주에_적는다', 'tests/test_board_walk.py::test_c2형_단일값_사슬은_비교식_줄을_사실로_적고_원천_클래스의_입력이_다_정상이면_멈추며_뒤_칸은_나쁜_필드가_든_컴포넌트가_먼저다']),
 ('이어진 단일값 홉을 안 적어 둔다', WK, '            carried[ev] = watch\n', '', ['tests/application/test_walk.py::test_단일값이_든_비교식이_있으면_그_입력을_그대로_견준_통과_수와_빈_행_수와_멈춘_클래스_입력의_그_필드_빈_행을_걷기_주에_적는다', 'tests/test_board_walk.py::test_c2형_단일값_사슬은_비교식_줄을_사실로_적고_원천_클래스의_입력이_다_정상이면_멈추며_뒤_칸은_나쁜_필드가_든_컴포넌트가_먼저다']),
 ('멈춘 클래스를 비교식 입력의 쓴 쪽으로 본다', WK, '        up = walked_at.get(ev)\n', '        up = walked_at.get(at_ev)\n', ['tests/application/test_walk.py::test_단일값이_든_비교식이_있으면_그_입력을_그대로_견준_통과_수와_빈_행_수와_멈춘_클래스_입력의_그_필드_빈_행을_걷기_주에_적는다']),
 ('그 필드가 없는 입력도 빈 행으로 센다', WK, '                     for lab, _, rows_ in inputs_at[ev] if any(hit.field in r for r in rows_)]', '                     for lab, _, rows_ in inputs_at[ev]]', ['tests/application/test_walk.py::test_단일값이_든_비교식이_있으면_그_입력을_그대로_견준_통과_수와_빈_행_수와_멈춘_클래스_입력의_그_필드_빈_행을_걷기_주에_적는다']),
 ('멈춘 클래스 입력의 빈 행을 안 센다', WK, '{sum(1 for r in rows_ if _blank(r.get(hit.field)))}/{len(rows_)}', '{len(rows_)}/{len(rows_)}', ['tests/application/test_walk.py::test_단일값이_든_비교식이_있으면_그_입력을_그대로_견준_통과_수와_빈_행_수와_멈춘_클래스_입력의_그_필드_빈_행을_걷기_주에_적는다']),
 ('멈춘 클래스 입력에 그 필드가 없다는 사실이 없다', WK, 'if parts else f" · 멈춘 {up.writer}의 입력에 {hit.field} 필드가 없다"', 'if parts else ""', ['tests/application/test_walk.py::test_단일값이_든_비교식이_있으면_그_입력을_그대로_견준_통과_수와_빈_행_수와_멈춘_클래스_입력의_그_필드_빈_행을_걷기_주에_적는다', 'tests/test_board_walk.py::test_c2형_단일값_사슬은_비교식_줄을_사실로_적고_원천_클래스의_입력이_다_정상이면_멈추며_뒤_칸은_나쁜_필드가_든_컴포넌트가_먼저다']),
 ('클래스가 읽은 입력을 안 남긴다', WK, '        inputs_at[came_from] = [(e[0], e[1], e[2]) for e in read_inputs]\n', '', ['tests/application/test_walk.py::test_단일값이_든_비교식이_있으면_그_입력을_그대로_견준_통과_수와_빈_행_수와_멈춘_클래스_입력의_그_필드_빈_행을_걷기_주에_적는다', 'tests/test_board_walk.py::test_c2형_단일값_사슬은_비교식_줄을_사실로_적고_원천_클래스의_입력이_다_정상이면_멈추며_뒤_칸은_나쁜_필드가_든_컴포넌트가_먼저다']),
 ('걷기가 사실 줄을 안 싣는다', WK, '                         notes=notes, facts=facts, fill=fill)}', '                         notes=notes, fill=fill)}', ['tests/application/test_walk.py::test_단일값이_든_비교식이_있으면_그_입력을_그대로_견준_통과_수와_빈_행_수와_멈춘_클래스_입력의_그_필드_빈_행을_걷기_주에_적는다', 'tests/test_board_walk.py::test_c2형_단일값_사슬은_비교식_줄을_사실로_적고_원천_클래스의_입력이_다_정상이면_멈추며_뒤_칸은_나쁜_필드가_든_컴포넌트가_먼저다']),
 ('걷기 표가 사실 줄을 안 찍는다', CS, '                + [f"  주: {fact}" for fact in self.facts])', '                )', ['tests/application/test_walk.py::test_단일값이_든_비교식이_있으면_그_입력을_그대로_견준_통과_수와_빈_행_수와_멈춘_클래스_입력의_그_필드_빈_행을_걷기_주에_적는다', 'tests/test_board_walk.py::test_c2형_단일값_사슬은_비교식_줄을_사실로_적고_원천_클래스의_입력이_다_정상이면_멈추며_뒤_칸은_나쁜_필드가_든_컴포넌트가_먼저다']),
 ('검증 사실 줄에 걷기 사실이 없다', ND, '    told = f" · 걷기 사실: {\' / \'.join(walk.facts)}" if walk is not None and walk.facts else ""', '    told = ""', ['tests/application/test_verdict.py::test_검증_사실_줄은_걷기_사실을_꼬리에_싣는다']),
 ('걷기 사실끼리 가르는 표가 다르다', ND, "{' / '.join(walk.facts)}", "{' · '.join(walk.facts)}", ['tests/application/test_verdict.py::test_검증_사실_줄은_걷기_사실을_꼬리에_싣는다']),
 ('검증 노드가 걷기를 안 넘긴다', ND, 'service_repos=deps.service_repos or {}, walk=state.walk)', 'service_repos=deps.service_repos or {})', ['tests/application/test_verdict.py::test_검증_사실_줄은_걷기_사실을_꼬리에_싣는다']),
 ('원인 없는 판정의 검증 사실에 걷기 사실이 없다', ND, '        return "최상위 원인 없음" + told', '        return "최상위 원인 없음"', ['tests/application/test_verdict.py::test_검증_사실_줄은_걷기_사실을_꼬리에_싣는다']),
 ('서비스 아닌 원인의 검증 사실에 걷기 사실이 없다', ND, '(component가 서비스가 아니다)" + told', '(component가 서비스가 아니다)"', ['tests/application/test_verdict.py::test_검증_사실_줄은_걷기_사실을_꼬리에_싣는다']),
 ('서비스 원인의 검증 사실에 걷기 사실이 없다', ND, '/{len(repos)}" + told', '/{len(repos)}"', ['tests/application/test_verdict.py::test_검증_사실_줄은_걷기_사실을_꼬리에_싣는다']),
]
# ── 12a-R3-5z ⑧ — C: 멈춘 클래스 입력의 날짜 꼴 필드 중 코드가 읽는 필드의 가장 늦은 값과 부른 날의 차(못 풀면 전부) ──
CASES += [
 ('날짜 아닌 값이 섞인 필드도 날짜 칸으로 본다', WK, '        if seen and all(d is not None for _, d in seen):', '        if seen and any(d is not None for _, d in seen):', ['tests/application/test_walk.py::test_latest_dates는_비지_않은_값이_전부_날짜_꼴인_필드마다_가장_늦은_값을_준다']),
 ('날짜 칸에서 빈 값을 안 건너뛴다', WK, '        seen = [(v, _date_of(v)) for v in (r.get(f) for r in rows) if not _blank(v)]', '        seen = [(v, _date_of(v)) for v in (r.get(f) for r in rows)]', ['tests/application/test_walk.py::test_latest_dates는_비지_않은_값이_전부_날짜_꼴인_필드마다_가장_늦은_값을_준다']),
 ('가장 늦은 값이 아니라 가장 이른 값을 고른다', WK, '            out[f] = max(seen, key=lambda p: p[1])', '            out[f] = min(seen, key=lambda p: p[1])', ['tests/application/test_walk.py::test_latest_dates는_비지_않은_값이_전부_날짜_꼴인_필드마다_가장_늦은_값을_준다', 'tests/application/test_walk.py::test_멈춘_클래스의_입력에_날짜_꼴_필드가_있으면_코드가_읽는_필드의_가장_늦은_값과_부른_날의_차를_걷기_주에_적는다']),
 ('시각이 붙은 ISO 날짜를 날짜로 안 본다', WK, '(\\d{2})(?:[T ][\\d:.+\\-Z]*)?$|', '(\\d{2})$|', ['tests/application/test_walk.py::test_latest_dates는_비지_않은_값이_전부_날짜_꼴인_필드마다_가장_늦은_값을_준다', 'tests/application/test_walk.py::test_멈춘_클래스의_입력에_날짜_꼴_필드가_있으면_코드가_읽는_필드의_가장_늦은_값과_부른_날의_차를_걷기_주에_적는다']),
 ('여덟 자리 날짜를 날짜로 안 본다', WK, '?$|^(\\d{4})(\\d{2})(\\d{2})$")', '?$")', ['tests/application/test_walk.py::test_latest_dates는_비지_않은_값이_전부_날짜_꼴인_필드마다_가장_늦은_값을_준다']),
 ('날짜로 안 서는 값도 날짜로 본다', WK, '    except ValueError:\n        return None\n\n\ndef latest_dates', '    except ValueError:\n        return date(2000, 1, 1)\n\n\ndef latest_dates', ['tests/application/test_walk.py::test_latest_dates는_비지_않은_값이_전부_날짜_꼴인_필드마다_가장_늦은_값을_준다']),
 ('코드가 안 읽는 날짜 필드도 적는다', WK, '                if read is not None and f not in read:\n', '                if False:\n', ['tests/application/test_walk.py::test_멈춘_클래스의_입력에_날짜_꼴_필드가_있으면_코드가_읽는_필드의_가장_늦은_값과_부른_날의_차를_걷기_주에_적는다']),
 ('못 이은 컴포넌트가 있어도 읽는 필드를 푼 것으로 본다', WK, '            if not scan.problem and not scan.unlinked:', '            if not scan.problem:', ['tests/application/test_walk.py::test_멈춘_클래스의_입력에_날짜_꼴_필드가_있으면_코드가_읽는_필드의_가장_늦은_값과_부른_날의_차를_걷기_주에_적는다']),
 ('조회가 실패해도 읽는 필드를 푼 것으로 본다', WK, '            if not scan.problem and not scan.unlinked:', '            if not scan.unlinked:', ['tests/application/test_walk.py::test_멈춘_클래스의_입력에_날짜_꼴_필드가_있으면_코드가_읽는_필드의_가장_늦은_값과_부른_날의_차를_걷기_주에_적는다']),
 ('날짜 줄이 고른 근거를 거꾸로 적는다', WK, '        how = "코드가 읽는 필드" if read is not None else', '        how = "코드가 읽는 필드" if read is None else', ['tests/application/test_walk.py::test_멈춘_클래스의_입력에_날짜_꼴_필드가_있으면_코드가_읽는_필드의_가장_늦은_값과_부른_날의_차를_걷기_주에_적는다']),
 ('부른 날과의 차를 거꾸로 센다', WK, '                gap = (as_of.date() - day).days if as_of is not None else None', '                gap = (day - as_of.date()).days if as_of is not None else None', ['tests/application/test_walk.py::test_멈춘_클래스의_입력에_날짜_꼴_필드가_있으면_코드가_읽는_필드의_가장_늦은_값과_부른_날의_차를_걷기_주에_적는다']),
 ('같은 날을 따로 안 적는다', WK, '와 같은 날" if gap == 0', '와 같은 날" if gap == 99', ['tests/application/test_walk.py::test_멈춘_클래스의_입력에_날짜_꼴_필드가_있으면_코드가_읽는_필드의_가장_늦은_값과_부른_날의_차를_걷기_주에_적는다']),
 ('부른 날을 그 입력 증거의 시각에서 안 읽는다', WK, '            as_of = next((e.as_of for e in evidence if e.id == iev), None)', '            as_of = None', ['tests/application/test_walk.py::test_멈춘_클래스의_입력에_날짜_꼴_필드가_있으면_코드가_읽는_필드의_가장_늦은_값과_부른_날의_차를_걷기_주에_적는다']),
 ('날짜 조회가 가지의 인자를 안 넘긴다', WK, '        params_at[came_from] = dict(branch.params)\n', '', ['tests/application/test_walk.py::test_멈춘_클래스의_입력에_날짜_꼴_필드가_있으면_코드가_읽는_필드의_가장_늦은_값과_부른_날의_차를_걷기_주에_적는다']),
 ('걸은 클래스에서 멈춘 것을 안 적어 둔다', WK, '            info = dated = walked_at[ev]\n', '            info = walked_at[ev]\n', ['tests/application/test_walk.py::test_멈춘_클래스의_입력에_날짜_꼴_필드가_있으면_코드가_읽는_필드의_가장_늦은_값과_부른_날의_차를_걷기_주에_적는다']),
 ('날짜 줄을 사실에 안 싣는다', WK, '    if dated is not None and inputs_at.get(ev) and (line := await date_line(dated, ev)):', '    if False:', ['tests/application/test_walk.py::test_멈춘_클래스의_입력에_날짜_꼴_필드가_있으면_코드가_읽는_필드의_가장_늦은_값과_부른_날의_차를_걷기_주에_적는다']),
 ('코드가 읽는 필드를 범위 파일에서 안 찾는다', DCP, '        read = [f for f in fields if any(q + f + q in snap.get(path, "") for path in files for q in ("\'", \'"\'))]', '        read = list(fields)', ['tests/infrastructure/test_deployed_code.py::test_filter_lines는_이_사이트의_등록이_가리키는_클래스_파일을_범위로_비교식을_먼저_뽑아_단일값_전부와_맞춘다']),
]
# ── 12a-R3-5z ⑨ — 없는 경로의 후보(경로 끝 이름과 맞는 클래스를 정의한 파일, 합쳐 다섯) · 실패한 읽기를 또 내면 중복 반려에 앞 읽기의 실패 사유 ──
CASES += [
 ('경로 끝 이름을 밑줄·대소문자 떼고 클래스 이름과 안 맞춘다', DCP, 's.name.replace("_", "").lower() == stem})', 's.name == stem})', ['tests/infrastructure/test_deployed_code.py::test_code_read가_없는_경로면_경로_끝_이름과_맞는_클래스를_정의한_파일을_후보로_댄다']),
 ('같은 파일 이름이 없으면 클래스 후보도 안 본다', DCP, '        if not same and not defined:\n', '        if not same:\n', ['tests/infrastructure/test_deployed_code.py::test_code_read가_없는_경로면_경로_끝_이름과_맞는_클래스를_정의한_파일을_후보로_댄다']),
 ('클래스 후보를 합쳐 다섯으로 안 자른다', DCP, '        classed = [shown(r, f, c) for r, f, c in defined][:5 - len(named)]', '        classed = [shown(r, f, c) for r, f, c in defined]', ['tests/infrastructure/test_deployed_code.py::test_code_read가_없는_경로면_경로_끝_이름과_맞는_클래스를_정의한_파일을_후보로_댄다']),
 ('자른 후보 수를 안 적는다', DCP, '        left = len(same) + len(defined) - len(named) - len(classed)', '        left = 0', ['tests/infrastructure/test_deployed_code.py::test_code_read가_없는_경로면_경로_끝_이름과_맞는_클래스를_정의한_파일을_후보로_댄다']),
 ('두 갈래 후보를 가르지 않는다', DCP, '        return f" — {\' · \'.join(parts)}', '        return f" — {\', \'.join(parts)}', ['tests/infrastructure/test_deployed_code.py::test_code_read가_없는_경로면_경로_끝_이름과_맞는_클래스를_정의한_파일을_후보로_댄다']),
 ('클래스 후보에 클래스 이름이 없다', DCP, '(f"class {cls}" if cls else "")', '("")', ['tests/infrastructure/test_deployed_code.py::test_code_read가_없는_경로면_경로_끝_이름과_맞는_클래스를_정의한_파일을_후보로_댄다']),
 ('성공한 읽기도 실패로 센다', ND, 'for t in state.plan_tasks if t.action and t.status == "error"}', 'for t in state.plan_tasks if t.action}', ['tests/application/test_nodes.py::test_실패한_읽기를_또_내면_중복_반려에_앞_읽기의_id와_실패_사유를_적는다']),
 ('실패 사유를 한 줄로 안 눕힌다', ND, '(t.id, " ".join((t.error or "사유 없음").split())[:400])', '(t.id, (t.error or "사유 없음")[:400])', ['tests/application/test_nodes.py::test_실패한_읽기를_또_내면_중복_반려에_앞_읽기의_id와_실패_사유를_적는다']),
 ('실패 사유를 안 자른다', ND, '" ".join((t.error or "사유 없음").split())[:400])', '" ".join((t.error or "사유 없음").split()))', ['tests/application/test_nodes.py::test_실패한_읽기를_또_내면_중복_반려에_앞_읽기의_id와_실패_사유를_적는다']),
 ('결과가 있는 중복에도 앞 읽기 실패를 붙인다', ND, '            failed = (failed_of or {}).get(query) if not where else None', '            failed = (failed_of or {}).get(query)', ['tests/application/test_nodes.py::test_실패한_읽기를_또_내면_중복_반려에_앞_읽기의_id와_실패_사유를_적는다']),
 ('중복 반려에 앞 읽기의 실패 사유가 없다', ND, '(f" — 앞 읽기 {failed[0]}가 실패했다: {failed[1]}" if failed else "")', '""', ['tests/application/test_nodes.py::test_실패한_읽기를_또_내면_중복_반려에_앞_읽기의_id와_실패_사유를_적는다', 'tests/application/test_nodes.py::test_frame과_integrate는_실패한_읽기의_사유를_중복_반려에_넘긴다']),
 ('frame이 실패한 읽기를 안 넘긴다', ND, '            pending=_pending(state), waiting=_waiting(state), evidence_of=_evidence_of(state), failed_of=_failed_of(state),\n', '            pending=_pending(state), waiting=_waiting(state), evidence_of=_evidence_of(state),\n', ['tests/application/test_nodes.py::test_frame과_integrate는_실패한_읽기의_사유를_중복_반려에_넘긴다']),
 ('integrate가 실패한 읽기를 안 넘긴다', ND, '                waiting=_waiting(base), evidence_of=_evidence_of(base), failed_of=_failed_of(base),\n', '                waiting=_waiting(base), evidence_of=_evidence_of(base),\n', ['tests/application/test_nodes.py::test_frame과_integrate는_실패한_읽기의_사유를_중복_반려에_넘긴다']),
]
# ── 12a-R3-5z ⑩ — `## 짧게` 재시도에만 얹는 추가 본문(brief_extra_body) — 첫 시도 그대로, 뼈대 키 못 덮음, 트레이스에 얹은 키 ──
CASES += [
 ('추가 본문이 요청의 뼈대 키를 덮어도 받는다', SL, '        if clash:\n            raise ValueError(f"brief_extra_body는', '        if False:\n            raise ValueError(f"brief_extra_body는', ['tests/config/test_schema_llm.py::test_brief_extra_body는_기본이_비었고_요청의_뼈대_키는_덮지_못한다']),
 ('chat_model이 첫 시도에도 추가 본문을 얹는다', LCM, '        added = dict(self._cfg.brief_extra_body) if brief else {}', '        added = dict(self._cfg.brief_extra_body)', ['tests/infrastructure/test_llm_adapters.py::test_brief면_설정의_추가_본문을_요청_본문_맨_위에_얹고_아니면_안_얹는다']),
 ('http가 첫 시도에도 추가 본문을 얹는다', LHT, '        added = dict(self._cfg.brief_extra_body) if brief else {}', '        added = dict(self._cfg.brief_extra_body)', ['tests/infrastructure/test_llm_adapters.py::test_brief면_설정의_추가_본문을_요청_본문_맨_위에_얹고_아니면_안_얹는다']),
 ('chat_model이 추가 본문을 요청에 안 싣는다', LCM, '            extra["extra_body"] = dict(added)\n', '            pass\n', ['tests/infrastructure/test_llm_adapters.py::test_brief면_설정의_추가_본문을_요청_본문_맨_위에_얹고_아니면_안_얹는다']),
 ('http가 추가 본문을 요청에 안 싣는다', LHT, '        body.update(added or {})', '        body.update({})', ['tests/infrastructure/test_llm_adapters.py::test_brief면_설정의_추가_본문을_요청_본문_맨_위에_얹고_아니면_안_얹는다']),
 ('chat_model이 추가 본문을 한 번 묻기에 안 넘긴다', LCM, '            reply, quota = await self._once(prompt, schema, added)', '            reply, quota = await self._once(prompt, schema)', ['tests/infrastructure/test_llm_adapters.py::test_brief면_설정의_추가_본문을_요청_본문_맨_위에_얹고_아니면_안_얹는다']),
 ('http가 추가 본문을 한 번 묻기에 안 넘긴다', LHT, '            reply, quota = await self._once(prompt, schema, added)', '            reply, quota = await self._once(prompt, schema)', ['tests/infrastructure/test_llm_adapters.py::test_brief면_설정의_추가_본문을_요청_본문_맨_위에_얹고_아니면_안_얹는다']),
 ('chat_model이 얹은 키를 답에 안 적는다', LCM, '"rate_source": source, "extra_body": sorted(added)})', '"rate_source": source, "extra_body": []})', ['tests/infrastructure/test_llm_adapters.py::test_brief면_설정의_추가_본문을_요청_본문_맨_위에_얹고_아니면_안_얹는다']),
 ('http가 얹은 키를 답에 안 적는다', LHT, '"rate_source": source, "extra_body": sorted(added)})', '"rate_source": source, "extra_body": []})', ['tests/infrastructure/test_llm_adapters.py::test_brief면_설정의_추가_본문을_요청_본문_맨_위에_얹고_아니면_안_얹는다']),
 ('짧게 재시도에도 brief를 안 넘긴다', LD, '            reply = await (llm.ask(asked, schema=use_schema, brief=True) if briefed else llm.ask(asked, schema=use_schema))', '            reply = await llm.ask(asked, schema=use_schema)', ['tests/application/test_lead.py::test_길이_상한_뒤의_짧게_재시도에만_brief를_넘기고_첫_시도와_다른_재시도는_그대로다']),
 ('첫 시도에도 brief를 넘긴다', LD, '            reply = await (llm.ask(asked, schema=use_schema, brief=True) if briefed else llm.ask(asked, schema=use_schema))', '            reply = await llm.ask(asked, schema=use_schema, brief=True)', ['tests/application/test_lead.py::test_길이_상한_뒤의_짧게_재시도에만_brief를_넘기고_첫_시도와_다른_재시도는_그대로다']),
 ('턴 통계에 얹은 키가 없다', LD, '"schema": schema_label(use_schema), **({"extra_body": list(reply.extra_body)} if reply.extra_body else {})}', '"schema": schema_label(use_schema)}', ['tests/application/test_lead.py::test_길이_상한_뒤의_짧게_재시도에만_brief를_넘기고_첫_시도와_다른_재시도는_그대로다']),
 ('얹은 것이 없어도 턴 통계에 추가 본문 칸을 둔다', LD, '**({"extra_body": list(reply.extra_body)} if reply.extra_body else {})}', '"extra_body": list(reply.extra_body)}', ['tests/application/test_lead.py::test_길이_상한_뒤의_짧게_재시도에만_brief를_넘기고_첫_시도와_다른_재시도는_그대로다', 'tests/application/test_lead.py::test_트레이스가_시도마다_날것을_건넨다']),
 ('트레이스 턴 줄에 얹은 키가 없다', MN, '            schema += f" · 추가 본문 {\', \'.join(stats[\'extra_body\'])}" if stats.get("extra_body") else ""\n', '', ['tests/test_cli.py::test_트레이스_턴_줄_끝에_얹은_추가_본문의_키를_적는다']),
 ('대본 어댑터가 brief를 안 적는다', LFK, '        self.briefs.append(brief)\n', '', ['tests/application/test_lead.py::test_길이_상한_뒤의_짧게_재시도에만_brief를_넘기고_첫_시도와_다른_재시도는_그대로다']),
]
# ── 12a-R3-5z ⑪ — 다음 태스크 id: frame·integrate 케이스 칸 끝 줄 · 이미 있는 id 반려에 다음 빈 id ──
CASES += [
 ('frame 케이스 칸에 다음 태스크 id가 없다', B, '    return {"case": case_block(state, site_config=site_config, target=target, code_index=code_index) + "\\n" + next_id_line(state),\n            "actions": action_catalog(site_config, services=services, roles=roles,\n                                      hide=_hidden(flow_graph, code_index)),\n            "example": example_block(site_config, phase="frame",', '    return {"case": case_block(state, site_config=site_config, target=target, code_index=code_index),\n            "actions": action_catalog(site_config, services=services, roles=roles,\n                                      hide=_hidden(flow_graph, code_index)),\n            "example": example_block(site_config, phase="frame",', ['tests/application/test_briefing.py::test_frame과_integrate의_케이스_칸_끝에_다음_빈_태스크_id를_적고_판정에는_안_적는다']),
 ('integrate 케이스 칸에 다음 태스크 id가 없다', B, '    return {"case": case_block(state, site_config=site_config, target=target, code_index=code_index) + "\\n" + next_id_line(state),\n            "actions": action_catalog(site_config, services=services, roles=roles,\n                                      hide=_hidden(flow_graph, code_index)),\n            "flow": flow_block(', '    return {"case": case_block(state, site_config=site_config, target=target, code_index=code_index),\n            "actions": action_catalog(site_config, services=services, roles=roles,\n                                      hide=_hidden(flow_graph, code_index)),\n            "flow": flow_block(', ['tests/application/test_briefing.py::test_frame과_integrate의_케이스_칸_끝에_다음_빈_태스크_id를_적고_판정에는_안_적는다']),
 ('다음 태스크 id 줄이 이미 있는 범위를 안 적는다', B, '    return f"다음 태스크 id: t-{n}부터" + (f" — 이미 있는 id(t-1~t-{n - 1})는 다시 내면 받지 않는다" if n > 1 else "")', '    return f"다음 태스크 id: t-{n}부터"', ['tests/application/test_briefing.py::test_frame과_integrate의_케이스_칸_끝에_다음_빈_태스크_id를_적고_판정에는_안_적는다']),
 ('아직 없을 때도 이미 있는 범위를 적는다', B, '는 다시 내면 받지 않는다" if n > 1 else "")', '는 다시 내면 받지 않는다" if n > 0 else "")', ['tests/application/test_briefing.py::test_frame과_integrate의_케이스_칸_끝에_다음_빈_태스크_id를_적고_판정에는_안_적는다']),
 ('이미 있는 id 반려에 다음 빈 id가 없다', ND, '            reused.append(f"{task.id}: 이미 있는 태스크 id를 다시 냈다 — 받지 않는다 — 다음 빈 id는 t-{free}")', '            reused.append(f"{task.id}: 이미 있는 태스크 id를 다시 냈다 — 받지 않는다")', ['tests/application/test_nodes.py::test_이미_있는_태스크_id를_다시_내면_반려에_다음_빈_id를_적는다']),
 ('다음 빈 id가 받은 id 다음이 아니다', ND, '            free = max((int(m.group(1)) for u in used if (m := re.match(r"t-(\\d+)$", u))), default=0) + 1', '            free = max((int(m.group(1)) for u in used if (m := re.match(r"t-(\\d+)$", u))), default=0)', ['tests/application/test_nodes.py::test_이미_있는_태스크_id를_다시_내면_반려에_다음_빈_id를_적는다']),
]
# ── 12a-R3-5z ⑫ — 발행 경로 호출은 토픽 쓰기(넘긴 동사는 흐름으로) · 토픽 넘김 표시 · 못 바꾼 발행 경로도 쓰기 경로에 · 사이트 이름 바꾸기를 레포마다 ──
CASES += [
 ('발행 경로 호출을 토픽 자원으로 안 본다', IX, 'parts[-3:-1] not in (["consumer", "topic"], ["producer", "topic"]):', 'parts[-3:-1] != ["consumer", "topic"]:', ['tests/knowledge/test_index.py::test_발행_경로_호출은_그_함수의_토픽_쓰기이고_넘긴_동사는_흐름으로_찾는다', 'tests/knowledge/test_index.py::test_config_경로_호출은_그_클래스의_토픽_읽기_자원이고_GBM_이름에_없으면_경로가_이름이다', 'tests/test_board_walk.py::test_발행_경로를_명령_DTO에_실어_save로_내는_클래스는_그_레포의_사이트_값으로_토픽_쓰기다']),
 ('발행 경로를 읽기로 본다', IX, 'call.lineno, "reads" if parts[-3] == "consumer" else "writes"))', 'call.lineno, "reads"))', ['tests/knowledge/test_index.py::test_발행_경로_호출은_그_함수의_토픽_쓰기이고_넘긴_동사는_흐름으로_찾는다', 'tests/knowledge/test_index.py::test_config_경로_호출은_그_클래스의_토픽_읽기_자원이고_GBM_이름에_없으면_경로가_이름이다', 'tests/test_board_walk.py::test_발행_경로를_명령_DTO에_실어_save로_내는_클래스는_그_레포의_사이트_값으로_토픽_쓰기다']),
 ('구독 경로를 쓰기로 본다', IX, '                if way == "reads":\n', '                if False:\n', ['tests/knowledge/test_index.py::test_config_경로_호출은_그_클래스의_토픽_읽기_자원이고_GBM_이름에_없으면_경로가_이름이다']),
 ('발행 경로에 넘긴 동사를 안 적는다', IX, '"path", handed[1] if handed is not None and handed[0] == "writes" else ""))', '"path", ""))', ['tests/knowledge/test_index.py::test_발행_경로_호출은_그_함수의_토픽_쓰기이고_넘긴_동사는_흐름으로_찾는다', 'tests/test_board_walk.py::test_발행_경로를_명령_DTO에_실어_save로_내는_클래스는_그_레포의_사이트_값으로_토픽_쓰기다']),
 ('발행 경로를 읽기로 선 GBM 이름을 그대로 둔다', IX, '                if same is not None:\n                    found.remove(same)\n', '                if False:\n                    found.remove(same)\n', ['tests/knowledge/test_index.py::test_발행_경로_호출은_그_함수의_토픽_쓰기이고_넘긴_동사는_흐름으로_찾는다']),
 ('쓰기로 선 GBM 이름을 발행 경로로 덮는다', IX, '                if same is not None and same.direction == "writes":\n                    continue\n', '', ['tests/knowledge/test_index.py::test_발행_경로_호출은_그_함수의_토픽_쓰기이고_넘긴_동사는_흐름으로_찾는다']),
 ('토픽 넘김 표시를 키처럼 적는다', QY, 'return f" · 토픽을 실어 {verb}()로 넘긴다" if kind == "topic" else', 'return f" · 토픽을 실어 {verb}()로 넘긴다" if False else', ['tests/knowledge/test_index.py::test_발행_경로_호출은_그_함수의_토픽_쓰기이고_넘긴_동사는_흐름으로_찾는다', 'tests/test_board_walk.py::test_발행_경로를_명령_DTO에_실어_save로_내는_클래스는_그_레포의_사이트_값으로_토픽_쓰기다']),
 ('자원 줄이 넘김 표시에 종류를 안 넘긴다', QY, '{handoff_note(verb, kind)}', '{handoff_note(verb)}', ['tests/knowledge/test_index.py::test_발행_경로_호출은_그_함수의_토픽_쓰기이고_넘긴_동사는_흐름으로_찾는다', 'tests/test_board_walk.py::test_발행_경로를_명령_DTO에_실어_save로_내는_클래스는_그_레포의_사이트_값으로_토픽_쓰기다']),
 ('쓰는 함수 줄이 넘김 표시에 종류를 안 넘긴다', QY, '{handoff_note(u.handoff, kind)}', '{handoff_note(u.handoff)}', ['tests/knowledge/test_index.py::test_발행_경로_호출은_그_함수의_토픽_쓰기이고_넘긴_동사는_흐름으로_찾는다']),
 ('못 바꾼 발행 경로를 쓰기 경로에서 뺀다', WK, '                cut.append(f"→ 토픽 경로 {topic}(코드의 쓰기 줄 {at}) → 값을 모름(사이트 선언에서 못 바꿨다)")\n                continue\n', '                continue\n', ['tests/application/test_walk.py::test_없는_키를_쓰는_클래스가_토픽에_쓰면_그_토픽을_구독하고_그_키를_선언한_서비스까지의_쓰기_경로를_행과_멈춤에_적는다']),
 ('레포 안에서 갈린 값도 바꾼다', FLW, '    for (repo, key_path), values in sorted(by.items()):\n        if len(values) == 1:\n', '    for (repo, key_path), values in sorted(by.items()):\n        if True:\n', ['tests/knowledge/test_flow.py::test_토픽_key_path가_레포마다_다른_값이면_레포마다_바꿀_표를_준다']),
 ('레포를 모르는 서비스도 센다', FLW, '            repo = service_repos.get(str(svc))\n            if repo:\n', '            repo = service_repos.get(str(svc))\n            if True:\n', ['tests/knowledge/test_flow.py::test_토픽_key_path가_레포마다_다른_값이면_레포마다_바꿀_표를_준다']),
 ('레포마다 표에 토픽 아닌 행도 넣는다', FLW, '        if str(row.get("kind", "")) != "topic" or not row.get("key_path") or not row.get("value"):\n            continue\n        for svc in row.get("services") or ():', '        if not row.get("key_path") or not row.get("value"):\n            continue\n        for svc in row.get("services") or ():', ['tests/knowledge/test_flow.py::test_토픽_key_path가_레포마다_다른_값이면_레포마다_바꿀_표를_준다']),
 ('이름 바꾸기가 레포마다 표를 안 쓴다', IX, '            local = by_repo.get(s.repo, {})\n', '            local = {}\n', ['tests/knowledge/test_index.py::test_이름_바꾸기는_레포마다_표를_따로_받는다', 'tests/test_board_walk.py::test_발행_경로를_명령_DTO에_실어_save로_내는_클래스는_그_레포의_사이트_값으로_토픽_쓰기다']),
 ('레포마다 표만 있는 심볼을 안 바꾼다', IX, '            if any((r.kind, r.name) in table or (r.kind, r.name) in local for r in s.resources):', '            if any((r.kind, r.name) in table for r in s.resources):', ['tests/knowledge/test_index.py::test_이름_바꾸기는_레포마다_표를_따로_받는다']),
 ('레포마다 표만 받으면 안 바꾼다', IX, '        if not table and not by_repo:\n            return self\n', '        if not table:\n            return self\n', ['tests/knowledge/test_index.py::test_이름_바꾸기는_레포마다_표를_따로_받는다']),
 ('조사 조립이 레포마다 이름을 안 바꾼다', TK, 'index = index.renamed(flowmod.site_renames(rows), by_repo=flowmod.site_renames_by_repo(rows, code.service_repos()))', 'index = index.renamed(flowmod.site_renames(rows))', ['tests/test_board_walk.py::test_발행_경로를_명령_DTO에_실어_save로_내는_클래스는_그_레포의_사이트_값으로_토픽_쓰기다']),
 ('code 질의가 레포마다 이름을 안 바꾼다', MN, 'index = index.renamed(flow.site_renames(rows), by_repo=flow.site_renames_by_repo(rows, code.service_repos()))', 'index = index.renamed(flow.site_renames(rows))', ['tests/test_board_walk.py::test_발행_경로를_명령_DTO에_실어_save로_내는_클래스는_그_레포의_사이트_값으로_토픽_쓰기다']),
 ('측정판에 사내 발행 모양이 없다', LC, 'FeedCommand(topic=self.cfg.get("infra", "kafka", "producer", "topic", "topic2"), line=line)', 'FeedCommand(topic=self.cfg.get("infra", "kafka", "topic2"), line=line)', ['tests/test_board_walk.py::test_발행_경로를_명령_DTO에_실어_save로_내는_클래스는_그_레포의_사이트_값으로_토픽_쓰기다', 'tests/test_local_case.py::test_source_missing은_원천_키가_없고_source_blank은_빈_배열이며_둘_다_요약_키의_data는_빈_배열이다']),
]
# ── 12a-R3-5z ⑭ — 그래프 빌드 비용: 받는 쪽 표를 한 번 · 발행 경로의 넘긴 동사는 그 함수 안에서만 ──
CASES += [
 ('부르는 쪽을 엣지 전체 훑기로 찾는다', IX, 'sorted(calls_to.get(sid, ()), key=lambda e: (e.src, e.line))', 'sorted((e for e in self.index.edges_to(sid, "calls") if e.certainty == "exact"), key=lambda e: (e.src, e.line))', ['tests/knowledge/test_index.py::test_자원_단계는_부르는_쪽을_엣지_전체_훑기로_찾지_않는다']),
 ('받는 쪽 표에 후보 호출도 넣는다', IX, '            if e.type == "calls" and e.certainty == "exact":\n                calls_to.setdefault(e.dst, []).append(e)', '            if e.type == "calls":\n                calls_to.setdefault(e.dst, []).append(e)', ['tests/knowledge/test_index.py::test_넘긴_동사는_후보_호출의_부르는_쪽에서는_안_찾는다']),
 ('발행 경로의 넘긴 동사를 부르는 쪽까지 찾는다', IX, '올라가 찾을 값이 없다.\n                handed = _handoff(fn, [call], None, None, is_ctor)\n', '올라가 찾을 값이 없다.\n                handed = _handoff(fn, [call], resolve, callers, is_ctor)\n', ['tests/knowledge/test_index.py::test_발행_경로의_넘긴_동사는_그_함수_안에서만_찾는다']),
]
# ── 12a-R3-5z ⑬ — 메시지 필드로 잇기: 받는 쪽이 키 이름을 메시지 필드에서 받아 쓰고 쓴 쪽 명령이 그 필드를 채우면 쓰기 경로를 잇는다 · 끊긴 문장은 구독 서비스 이름 ──
CASES += [
 ('키워드 key를 안 본다', D, '            arg = next((k.value for k in call.keywords if k.arg == "key"), None)', '            arg = None', ['tests/infrastructure/test_deployed_code.py::test_message_key_lines는_쓰기_동사의_키_인자가_메시지_필드인_줄을_읽는다', 'tests/infrastructure/test_deployed_code.py::test_message_keys는_구독_서비스가_키_이름을_메시지_필드에서_받아_쓰는_줄과_쓴_쪽_명령이_그_필드를_채우는_자리를_준다']),
 ('토픽 동사의 key도 저장소 키로 본다', D, 'if verb not in flowgraph.WRITE_VERBS or verb in _TOPIC_VERBS:', 'if verb not in flowgraph.WRITE_VERBS:', ['tests/infrastructure/test_deployed_code.py::test_message_key_lines는_쓰기_동사의_키_인자가_메시지_필드인_줄을_읽는다']),
 ('컬렉션 동사의 첫 인자도 키로 본다', D, 'if arg is None and verb in _KEY_FIRST and call.args:', 'if arg is None and call.args:', ['tests/infrastructure/test_deployed_code.py::test_message_key_lines는_쓰기_동사의_키_인자가_메시지_필드인_줄을_읽는다']),
 ('한 번 받은 변수를 안 푼다', D, '            if isinstance(arg, ast.Name) and len(given.get(arg.id, ())) == 1:\n', '            if False:\n', ['tests/infrastructure/test_deployed_code.py::test_message_key_lines는_쓰기_동사의_키_인자가_메시지_필드인_줄을_읽는다']),
 ('두 번 받은 변수도 푼다', D, 'if isinstance(arg, ast.Name) and len(given.get(arg.id, ())) == 1:', 'if isinstance(arg, ast.Name) and given.get(arg.id):', ['tests/infrastructure/test_deployed_code.py::test_message_key_lines는_쓰기_동사의_키_인자가_메시지_필드인_줄을_읽는다']),
 ('self 자리도 메시지로 본다', D, '    if root in ("self", "cls") or root in outside', '    if root in outside', ['tests/infrastructure/test_deployed_code.py::test_message_key_lines는_쓰기_동사의_키_인자가_메시지_필드인_줄을_읽는다']),
 ('import한 이름도 메시지로 본다', D, ' or root in outside or root[:1].isupper()', ' or root[:1].isupper()', ['tests/infrastructure/test_deployed_code.py::test_message_key_lines는_쓰기_동사의_키_인자가_메시지_필드인_줄을_읽는다']),
 ('대문자 이름도 메시지로 본다', D, ' or root[:1].isupper() or any(_SETTING_WORD', ' or any(_SETTING_WORD', ['tests/infrastructure/test_deployed_code.py::test_message_key_lines는_쓰기_동사의_키_인자가_메시지_필드인_줄을_읽는다']),
 ('설정 꼴도 메시지로 본다', D, ' or any(_SETTING_WORD.search(p) for p in (root, *parts)):', ':', ['tests/infrastructure/test_deployed_code.py::test_message_key_lines는_쓰기_동사의_키_인자가_메시지_필드인_줄을_읽는다']),
 ('상수 자리도 메시지로 본다', D, '        if name.isupper():\n            return None\n', '', ['tests/infrastructure/test_deployed_code.py::test_message_key_lines는_쓰기_동사의_키_인자가_메시지_필드인_줄을_읽는다']),
 ('대괄호 필드를 안 본다', D, '    elif isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Constant) and isinstance(node.slice.value, str):', '    elif False:', ['tests/infrastructure/test_deployed_code.py::test_message_key_lines는_쓰기_동사의_키_인자가_메시지_필드인_줄을_읽는다']),
 ('get 필드를 안 본다', D, 'node.func.attr == "get" and node.args\n          and isinstance(node.args[0], ast.Constant)', 'node.func.attr == "nope" and node.args\n          and isinstance(node.args[0], ast.Constant)', ['tests/infrastructure/test_deployed_code.py::test_message_key_lines는_쓰기_동사의_키_인자가_메시지_필드인_줄을_읽는다']),
 ('소문자 호출도 명령으로 본다', D, '        if not _callee(call.func)[:1].isupper():\n            continue\n', '', ['tests/infrastructure/test_deployed_code.py::test_filled_fields는_생성자_호출이_키워드로_채우는_필드의_자리와_값의_끝_줄을_준다']),
 ('인자 값의 끝 줄을 안 준다', D, 'out.append((k.lineno, k.value.end_lineno or k.lineno, body))', 'out.append((k.lineno, k.lineno, body))', ['tests/infrastructure/test_deployed_code.py::test_filled_fields는_생성자_호출이_키워드로_채우는_필드의_자리와_값의_끝_줄을_준다']),
 ('그 토픽을 읽는 클래스 범위를 안 본다', D, '            found = [(path, line, field, body, False) for path in files for', '            found = [(path, line, field, body, False) for path in [] for', ['tests/infrastructure/test_deployed_code.py::test_message_keys는_구독_서비스가_키_이름을_메시지_필드에서_받아_쓰는_줄과_쓴_쪽_명령이_그_필드를_채우는_자리를_준다']),
 ('서비스 코드 전체로 넓히지 않는다', D, '            if not found and not readers:\n                # 그 토픽을', '            if False:\n                # 그 토픽을', ['tests/infrastructure/test_deployed_code.py::test_message_keys는_구독_서비스가_키_이름을_메시지_필드에서_받아_쓰는_줄과_쓴_쪽_명령이_그_필드를_채우는_자리를_준다']),
 ('쓴 쪽이 채우는 필드를 먼저 고르지 않는다', D, 'next((f for f in found if filled(f[2])), found[0])', 'found[0]', ['tests/infrastructure/test_deployed_code.py::test_message_keys는_구독_서비스가_키_이름을_메시지_필드에서_받아_쓰는_줄과_쓴_쪽_명령이_그_필드를_채우는_자리를_준다']),
 ('이 키 쓰기 줄이 인자 안에 드는지 안 본다', D, 'carries=bool(carried)))', 'carries=bool(spots)))', ['tests/infrastructure/test_deployed_code.py::test_message_keys는_구독_서비스가_키_이름을_메시지_필드에서_받아_쓰는_줄과_쓴_쪽_명령이_그_필드를_채우는_자리를_준다']),
 ('쓴 쪽 범위를 못 봐도 말하지 않는다', D, 'writer_problem=writer_problem if hits else "",', 'writer_problem="",', ['tests/infrastructure/test_deployed_code.py::test_message_keys는_구독_서비스가_키_이름을_메시지_필드에서_받아_쓰는_줄과_쓴_쪽_명령이_그_필드를_채우는_자리를_준다']),
 ('받는 쪽을 못 읽은 것을 못 찾음으로 둔다', D, '        problem = "; ".join(unread[:2]) if unread and not hits else ""', '        problem = ""', ['tests/infrastructure/test_deployed_code.py::test_message_keys는_구독_서비스가_키_이름을_메시지_필드에서_받아_쓰는_줄과_쓴_쪽_명령이_그_필드를_채우는_자리를_준다']),
 ('메시지 필드 조회가 던진다', D, '            return MessageKeys(problem=f"메시지 필드를 확인하지 못했다({type(exc).__name__})")', '            raise', ['tests/infrastructure/test_deployed_code.py::test_message_keys는_구독_서비스가_키_이름을_메시지_필드에서_받아_쓰는_줄과_쓴_쪽_명령이_그_필드를_채우는_자리를_준다']),
 ('메시지 필드로 잇지 않는다', WK, '            got = await keys_of(topic, readers, writer, at_key, params)', '            got = None', ['tests/application/test_walk.py::test_구독_서비스가_키를_선언하지_않아도_메시지_필드에서_키_이름을_받아_쓰면_쓰기_경로를_잇고_못_이으면_구독_서비스_이름을_적는다']),
 ('쓴 쪽의 이 키 쓰기 줄을 안 넘긴다', WK, 'at=tuple(at), service=params.get("service", "")', 'at=(), service=params.get("service", "")', ['tests/application/test_walk.py::test_구독_서비스가_키를_선언하지_않아도_메시지_필드에서_키_이름을_받아_쓰면_쓰기_경로를_잇고_못_이으면_구독_서비스_이름을_적는다']),
 ('쓴 쪽이 안 채운 받는 쪽도 잇는다', WK, '                if h.filled_path:\n', '                if True:\n', ['tests/application/test_walk.py::test_구독_서비스가_키를_선언하지_않아도_메시지_필드에서_키_이름을_받아_쓰면_쓰기_경로를_잇고_못_이으면_구독_서비스_이름을_적는다']),
 ('이 키를 싣는지 안 가른다', WK, "{'에 이 키' if h.carries else ''}", "{''}", ['tests/application/test_walk.py::test_구독_서비스가_키를_선언하지_않아도_메시지_필드에서_키_이름을_받아_쓰면_쓰기_경로를_잇고_못_이으면_구독_서비스_이름을_적는다']),
 ('그 토픽을 읽는 클래스 밖을 안 적는다', WK, '(" · 그 토픽을 읽는 클래스 밖" if h.broad else "")', '""', ['tests/application/test_walk.py::test_구독_서비스가_키를_선언하지_않아도_메시지_필드에서_키_이름을_받아_쓰면_쓰기_경로를_잇고_못_이으면_구독_서비스_이름을_적는다']),
 ('쓴 쪽을 못 본 것과 못 찾은 것을 안 가른다', WK, '(f"쓴 쪽 명령은 못 봤다({got.writer_problem})" if got.writer_problem\n', '(f"쓴 쪽 명령은 못 봤다({got.writer_problem})" if False\n', ['tests/application/test_walk.py::test_구독_서비스가_키를_선언하지_않아도_메시지_필드에서_키_이름을_받아_쓰면_쓰기_경로를_잇고_못_이으면_구독_서비스_이름을_적는다']),
 ('끊긴 문장에 구독 서비스 이름이 없다', WK, "→ 구독 {', '.join(readers)}(이 키를 선언 안 함", '→ 구독 선언 {len(readers)}곳(이 키를 선언 안 함', ['tests/application/test_walk.py::test_구독_서비스가_키를_선언하지_않아도_메시지_필드에서_키_이름을_받아_쓰면_쓰기_경로를_잇고_못_이으면_구독_서비스_이름을_적는다', 'tests/application/test_walk.py::test_없는_키를_쓰는_클래스가_토픽에_쓰면_그_토픽을_구독하고_그_키를_선언한_서비스까지의_쓰기_경로를_행과_멈춤에_적는다']),
 ('못 찾음과 못 봄을 안 가른다', WK, 'if got.problem else " · 메시지 필드에서', 'if False else " · 메시지 필드에서', ['tests/application/test_walk.py::test_구독_서비스가_키를_선언하지_않아도_메시지_필드에서_키_이름을_받아_쓰면_쓰기_경로를_잇고_못_이으면_구독_서비스_이름을_적는다']),
 ('메시지 필드 조회가 던지면 걷기가 죽는다', WK, '            return MessageKeys(problem=f"{type(exc).__name__}: {exc}")', '            raise', ['tests/application/test_walk.py::test_구독_서비스가_키를_선언하지_않아도_메시지_필드에서_키_이름을_받아_쓰면_쓰기_경로를_잇고_못_이으면_구독_서비스_이름을_적는다']),
 ('선언으로 이어져도 메시지 필드를 묻는다', WK, '(config 구독 선언 · 이 키를 선언) → {key}")\n                continue\n', '(config 구독 선언 · 이 키를 선언) → {key}")\n', ['tests/application/test_walk.py::test_구독_서비스가_키를_선언하지_않아도_메시지_필드에서_키_이름을_받아_쓰면_쓰기_경로를_잇고_못_이으면_구독_서비스_이름을_적는다']),
 ('걷기에 메시지 필드 조회를 안 넘긴다', ND, ' message_keys=deps.message_keys,\n', '\n', ['tests/application/test_nodes.py::test_걷기_노드는_어댑터의_메시지_필드_조회를_걷기에_넘긴다']),
 ('코드 묶음에 메시지 필드 조회가 없다', MN, '            "message_keys": getattr(code, "message_keys", None),\n', '', ['tests/test_cli_case_walk.py::test_case_walk와_case_investigate는_코드_자리에서_같은_묶음을_받는다']),
]
# ── 12a-R3-5z ⑮ — 경로의 한 칸이 self.<속성>이면 가족의 클래스 속성 문자열로 풀어 토픽 자원(attr:<속성>:<클래스>) · 그 속성은 이름표로 안 붙인다 · 받는 쪽 범위는 그 문자열을 정의한 클래스 ──
CASES += [
 ('경로의 self 속성 칸을 안 푼다', IX, '                for call, parts, attr, line in _topic_attr_calls(node):\n', '                for call, parts, attr, line in []:\n', ['tests/knowledge/test_index.py::test_경로의_한_칸이_self_속성이면_가족의_클래스_속성_문자열로_풀어_토픽_경로면_그_클래스의_토픽_자원이다', 'tests/infrastructure/test_deployed_code.py::test_message_keys의_받는_쪽_범위는_부모가_self_속성으로_구독해도_그_토픽_문자열을_정의한_하위_클래스다']),
 ('속성 칸을 가족 리터럴로 안 바꾼다', IX, '                        full = [literal if p is None else p for p in parts]\n', '                        full = [p or "" for p in parts]\n', ['tests/knowledge/test_index.py::test_경로의_한_칸이_self_속성이면_가족의_클래스_속성_문자열로_풀어_토픽_경로면_그_클래스의_토픽_자원이다']),
 ('토픽 경로 아닌 속성 경로도 자원으로 본다', IX, '                        if full[-3:-1] not in (["consumer", "topic"], ["producer", "topic"]):\n                            continue\n                        pathed.add(attr)\n', '                        pathed.add(attr)\n', ['tests/knowledge/test_index.py::test_경로의_한_칸이_self_속성이면_가족의_클래스_속성_문자열로_풀어_토픽_경로면_그_클래스의_토픽_자원이다']),
 ('속성 경로 이름을 GBM 값으로 안 바꾼다', IX, 'known.value if known is not None else key_path, way, line,', 'key_path, way, line,', ['tests/knowledge/test_index.py::test_경로의_한_칸이_self_속성이면_가족의_클래스_속성_문자열로_풀어_토픽_경로면_그_클래스의_토픽_자원이다']),
 ('속성 발행 경로를 읽기로 본다', IX, '                        way, verb = ("reads", "") if full[-3] == "consumer" else ("writes", "")\n', '                        way, verb = ("reads", "")\n', ['tests/knowledge/test_index.py::test_경로의_한_칸이_self_속성이면_가족의_클래스_속성_문자열로_풀어_토픽_경로면_그_클래스의_토픽_자원이다']),
 ('속성 발행 경로에 넘긴 동사를 안 적는다', IX, 'verb = handed[1] if handed is not None and handed[0] == "writes" else ""\n                        r = Resource(', 'verb = ""\n                        r = Resource(', ['tests/knowledge/test_index.py::test_경로의_한_칸이_self_속성이면_가족의_클래스_속성_문자열로_풀어_토픽_경로면_그_클래스의_토픽_자원이다']),
 ('속성 경로 자원에 클래스를 안 붙인다', IX, 'f"attr:{attr}:{self.index.symbols[csid].qualname}", verb)', '"path", verb)', ['tests/knowledge/test_index.py::test_경로의_한_칸이_self_속성이면_가족의_클래스_속성_문자열로_풀어_토픽_경로면_그_클래스의_토픽_자원이다']),
 ('토픽 경로로 푼 속성을 이름표로 또 붙인다', IX, '                    if attr in pathed:\n                        continue\n', '', ['tests/knowledge/test_index.py::test_경로의_한_칸이_self_속성이면_가족의_클래스_속성_문자열로_풀어_토픽_경로면_그_클래스의_토픽_자원이다']),
 ('받는 클래스를 속성 문자열의 클래스로 안 고른다', D, '        if resource.via.startswith("attr:"):\n            return self._index.lookup(sym.repo, resource.via.split(":", 2)[2])\n', '', ['tests/infrastructure/test_deployed_code.py::test_message_keys의_받는_쪽_범위는_부모가_self_속성으로_구독해도_그_토픽_문자열을_정의한_하위_클래스다']),
]
# ── 12a-R3-5z ⑯ — 쓴 쪽 명령의 ** 펼침: self.<메서드>()·<클래스>(…).<메서드>()가 돌려주는 딕셔너리 리터럴의 키로 채운다 · 못 따라가면 그 자리 ──
CASES += [
 ('펼침을 안 본다', D, '                if k.arg is not None:\n                    continue\n                expr = k.value\n', '                if True:\n                    continue\n                expr = k.value\n', ['tests/infrastructure/test_deployed_code.py::test_unpacked_calls는_생성자의_펼침이_가리키는_메서드를_읽고_못_따라가면_빈_칸이다', 'tests/infrastructure/test_deployed_code.py::test_message_keys는_쓴_쪽_명령의_펼침이_가리키는_메서드의_반환_딕셔너리에서_필드를_찾고_못_따라가면_그_자리를_준다']),
 ('소문자 호출의 펼침도 명령으로 본다', D, '            if not _callee(call.func)[:1].isupper():\n                continue\n            for k in call.keywords:\n                if k.arg is not None:', '            for k in call.keywords:\n                if k.arg is not None:', ['tests/infrastructure/test_deployed_code.py::test_unpacked_calls는_생성자의_펼침이_가리키는_메서드를_읽고_못_따라가면_빈_칸이다']),
 ('한 번 받은 변수의 펼침을 안 푼다', D, '                if isinstance(expr, ast.Name) and len(given.get(expr.id, ())) == 1:\n', '                if False:\n', ['tests/infrastructure/test_deployed_code.py::test_unpacked_calls는_생성자의_펼침이_가리키는_메서드를_읽고_못_따라가면_빈_칸이다', 'tests/infrastructure/test_deployed_code.py::test_message_keys는_쓴_쪽_명령의_펼침이_가리키는_메서드의_반환_딕셔너리에서_필드를_찾고_못_따라가면_그_자리를_준다']),
 ('self 프로퍼티 펼침을 못 따라간다', D, '    if isinstance(expr, ast.Attribute) and isinstance(expr.value, ast.Name) and expr.value.id == "self":\n        return ("self", expr.attr)\n', '', ['tests/infrastructure/test_deployed_code.py::test_unpacked_calls는_생성자의_펼침이_가리키는_메서드를_읽고_못_따라가면_빈_칸이다', 'tests/infrastructure/test_deployed_code.py::test_message_keys는_쓴_쪽_명령의_펼침이_가리키는_메서드의_반환_딕셔너리에서_필드를_찾고_못_따라가면_그_자리를_준다']),
 ('클래스 생성자의 메서드 펼침을 못 따라간다', D, '            if isinstance(f.value, ast.Call) and _callee(f.value.func)[:1].isupper():\n                return ("class", _callee(f.value.func), f.attr)\n', '', ['tests/infrastructure/test_deployed_code.py::test_unpacked_calls는_생성자의_펼침이_가리키는_메서드를_읽고_못_따라가면_빈_칸이다', 'tests/infrastructure/test_deployed_code.py::test_message_keys는_쓴_쪽_명령의_펼침이_가리키는_메서드의_반환_딕셔너리에서_필드를_찾고_못_따라가면_그_자리를_준다']),
 ('다른 객체의 메서드도 self로 본다', D, '            if isinstance(f.value, ast.Name) and f.value.id == "self":\n                return ("self", f.attr)\n', '            if isinstance(f.value, (ast.Name, ast.Attribute)):\n                return ("self", f.attr)\n', ['tests/infrastructure/test_deployed_code.py::test_unpacked_calls는_생성자의_펼침이_가리키는_메서드를_읽고_못_따라가면_빈_칸이다']),
 ('반환 딕셔너리를 줄 차례로 안 둔다', D, 'key=lambda r: r.lineno)', 'key=lambda r: 0)', ['tests/infrastructure/test_deployed_code.py::test_returned_dicts는_함수가_돌려주는_딕셔너리_리터럴의_키_자리를_준다']),
 ('데코레이터 줄로 함수를 못 찾는다', D, ' or any(d.lineno == line for d in n.decorator_list)', '', ['tests/infrastructure/test_deployed_code.py::test_returned_dicts는_함수가_돌려주는_딕셔너리_리터럴의_키_자리를_준다']),
 ('딕셔너리 리터럴이 아닌 반환도 따라간 것으로 본다', D, 'out.append((path, line, msid if dicts else None, dicts or None))', 'out.append((path, line, msid, dicts))', ['tests/infrastructure/test_deployed_code.py::test_message_keys는_쓴_쪽_명령의_펼침이_가리키는_메서드의_반환_딕셔너리에서_필드를_찾고_못_따라가면_그_자리를_준다']),
 ('펼침이 가리킨 메서드를 MRO로 안 찾는다', D, '        for c in [csid, *qy.ancestors(self._index, csid)]:\n            sid = self._methods.get(c, {}).get(name)\n', '        for c in [csid]:\n            sid = self._methods.get(c, {}).get(name)\n', ['tests/infrastructure/test_deployed_code.py::test_message_keys는_쓴_쪽_명령의_펼침이_가리키는_메서드의_반환_딕셔너리에서_필드를_찾고_못_따라가면_그_자리를_준다']),
 ('펼침이 채우는 자리를 안 본다', D, '                                + [(self._index.symbols[m].file, *d[field], self._index.symbols[m].qualname)\n                                   for _, _, m, dicts in spreads if dicts for d in dicts if field in d])', '                                + [])', ['tests/infrastructure/test_deployed_code.py::test_message_keys는_쓴_쪽_명령의_펼침이_가리키는_메서드의_반환_딕셔너리에서_필드를_찾고_못_따라가면_그_자리를_준다']),
 ('못 따라간 펼침을 안 적는다', D, 'unfollowed=unfollowed[0] if unfollowed and not spots else ""', 'unfollowed=""', ['tests/infrastructure/test_deployed_code.py::test_message_keys는_쓴_쪽_명령의_펼침이_가리키는_메서드의_반환_딕셔너리에서_필드를_찾고_못_따라가면_그_자리를_준다']),
 ('펼침 메서드를 안 적는다', D, 'filled_via=spot[3],', 'filled_via="",', ['tests/infrastructure/test_deployed_code.py::test_message_keys는_쓴_쪽_명령의_펼침이_가리키는_메서드의_반환_딕셔너리에서_필드를_찾고_못_따라가면_그_자리를_준다']),
 ('펼침으로 채운 자리를 키워드 인자로 적는다', WK, 'what = f"** 펼침 — {h.filled_via}() 반환 딕셔너리의 \\"{h.field}\\" 키" if h.filled_via else f"{h.field}= 인자"', 'what = f"{h.field}= 인자"', ['tests/application/test_walk.py::test_쓴_쪽_명령이_펼침으로_필드를_채우면_그_메서드의_반환_딕셔너리를_적고_못_따라가면_그렇게_적는다']),
 ('못 따라감을 못 찾음으로 적는다', WK, 'else f"쓴 쪽 명령이 ** 펼침이라 못 따라감 {h.unfollowed}" if h.unfollowed else f"쓴 쪽 코드에', 'else f"쓴 쪽 코드에', ['tests/application/test_walk.py::test_쓴_쪽_명령이_펼침으로_필드를_채우면_그_메서드의_반환_딕셔너리를_적고_못_따라가면_그렇게_적는다']),
]
# ── 12a-R3-5z ⑰ — 쓰기 경로 비용: message_keys 결과·파일별 파싱·레포별 받는 클래스 표를 기억하고 인덱스를 붙이면 비운다 · 쓰기 경로는 걷기 뒤 상한 밖에서 ──
CASES += [
 ('같은 질의를 다시 한다', D, '        if key in self._mk_done:\n            return self._mk_done[key]\n', '', ['tests/infrastructure/test_deployed_code.py::test_message_keys는_같은_질의를_다시_안_하고_파일마다_한_번만_파싱하며_인덱스를_붙이면_비운다']),
 ('질의 결과를 안 기억한다', D, '        self._mk_done[key] = got\n', '', ['tests/infrastructure/test_deployed_code.py::test_message_keys는_같은_질의를_다시_안_하고_파일마다_한_번만_파싱하며_인덱스를_붙이면_비운다']),
 ('서비스 차례가 다르면 다른 질의로 본다', D, 'key = (topic, tuple(sorted(set(services))), writer,', 'key = (topic, tuple(services), writer,', ['tests/infrastructure/test_deployed_code.py::test_message_keys는_같은_질의를_다시_안_하고_파일마다_한_번만_파싱하며_인덱스를_붙이면_비운다']),
 ('파일마다 파싱을 안 기억한다', D, '        if (repo, path) not in self._parsed:\n            self._parsed[(repo, path)] = message_key_lines(snap.get(path, ""))\n        return self._parsed[(repo, path)]\n', '        return message_key_lines(snap.get(path, ""))\n', ['tests/infrastructure/test_deployed_code.py::test_message_keys는_같은_질의를_다시_안_하고_파일마다_한_번만_파싱하며_인덱스를_붙이면_비운다']),
 ('인덱스를 붙여도 기억을 안 비운다', D, '        self._mk_done, self._readers, self._members, self._parsed, self._owned, self._fills = {}, {}, {}, {}, {}, {}\n', '', ['tests/infrastructure/test_deployed_code.py::test_message_keys는_같은_질의를_다시_안_하고_파일마다_한_번만_파싱하며_인덱스를_붙이면_비운다']),
 ('쓰기 경로를 걷기 안에서 본다', WK, '                            later.append((ev, row, rtext, name, label, w, dict(params_k)))\n', '                            paths_at[ev] = await write_path(rtext, name, label, w, params_k)\n', ['tests/application/test_walk.py::test_쓰기_경로는_걷기가_끝난_뒤_시간_상한_밖에서_보고_행과_멈춤은_같다']),
]
# ── 12a-R3-5z ⑱ — 병합 뒤 채움값이 이어 온 나쁜 값과 같으면 병합 키 ← 입력 필드(같은 범위의 "<열>": <식>.get("<필드>")) · 입력에서 단일값이면 멈춤 줄에 ──
CASES += [
 ('딕셔너리 리터럴의 입력 필드 열을 안 본다', D, '        if isinstance(node, ast.Dict):\n            for k, v in zip(node.keys, node.values):', '        if False:\n            for k, v in zip(node.keys, node.values):', ['tests/infrastructure/test_deployed_code.py::test_key_sources는_딕셔너리_리터럴과_대괄호_대입에서_입력_필드로_만든_열을_읽는다', 'tests/infrastructure/test_deployed_code.py::test_filter_lines의_병합식에는_같은_범위에서_그_키를_입력_필드로_만든_자리가_붙는다']),
 ('대괄호 대입의 입력 필드 열을 안 본다', D, '        elif isinstance(node, ast.Assign) and len(node.targets) == 1:\n            t, f = node.targets[0], field_of(node.value)', '        elif False:\n            t, f = node.targets[0], field_of(node.value)', ['tests/infrastructure/test_deployed_code.py::test_key_sources는_딕셔너리_리터럴과_대괄호_대입에서_입력_필드로_만든_열을_읽는다']),
 ('변수 키도 열로 본다', D, '                if isinstance(k, ast.Constant) and isinstance(k.value, str) and f is not None:\n', '                if f is not None:\n', ['tests/infrastructure/test_deployed_code.py::test_key_sources는_딕셔너리_리터럴과_대괄호_대입에서_입력_필드로_만든_열을_읽는다']),
 ('get 필드를 입력 필드로 안 본다', D, '        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "get" and node.args\n                and isinstance(node.args[0], ast.Constant)', '        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "nope" and node.args\n                and isinstance(node.args[0], ast.Constant)', ['tests/infrastructure/test_deployed_code.py::test_key_sources는_딕셔너리_리터럴과_대괄호_대입에서_입력_필드로_만든_열을_읽는다', 'tests/infrastructure/test_deployed_code.py::test_filter_lines의_병합식에는_같은_범위에서_그_키를_입력_필드로_만든_자리가_붙는다']),
 ('병합식에 키 출처를 안 싣는다', D, '        merges = [m.model_copy(update={"sources": [s for s in made if s[0] in m.left or s[0] in m.right]}) for m in merges]\n', '', ['tests/infrastructure/test_deployed_code.py::test_filter_lines의_병합식에는_같은_범위에서_그_키를_입력_필드로_만든_자리가_붙는다']),
 ('병합 키 아닌 열도 출처로 싣는다', D, '[s for s in made if s[0] in m.left or s[0] in m.right]', 'made', ['tests/infrastructure/test_deployed_code.py::test_filter_lines의_병합식에는_같은_범위에서_그_키를_입력_필드로_만든_자리가_붙는다']),
 ('채움값이 나쁜 값과 같은지 안 본다', WK, '        if not m.chained or m.chained[1] != value:\n            continue\n', '        if not m.chained:\n            continue\n', ['tests/application/test_walk.py::test_병합_뒤_채움값이_이어_온_나쁜_단일값과_같으면_그_병합_키를_입력_필드까지_잇고_입력에서_단일값이면_멈춤_줄에_적는다']),
 ('입력 필드가 단일값인지 안 본다', WK, 'if rows and len(vals) == len(rows) and len({json.dumps(v, sort_keys=True, default=str) for v in vals}) == 1:', 'if rows and vals:', ['tests/application/test_walk.py::test_병합_뒤_채움값이_이어_온_나쁜_단일값과_같으면_그_병합_키를_입력_필드까지_잇고_입력에서_단일값이면_멈춤_줄에_적는다']),
 ('입력 필드가 없는 행이 있어도 단일값으로 본다', WK, 'if rows and len(vals) == len(rows) and len(', 'if rows and vals and len(', ['tests/application/test_walk.py::test_병합_뒤_채움값이_이어_온_나쁜_단일값과_같으면_그_병합_키를_입력_필드까지_잇고_입력에서_단일값이면_멈춤_줄에_적는다']),
 ('이어 온 단일값이 없어도 잇는다', WK, '    if watch is None:\n        return ""\n    field, value = watch\n', '    field, value = watch or ("", "-")\n', ['tests/application/test_walk.py::test_병합_뒤_채움값이_이어_온_나쁜_단일값과_같으면_그_병합_키를_입력_필드까지_잇고_입력에서_단일값이면_멈춤_줄에_적는다']),
 ('멈춤 줄에 병합 키 사실을 안 싣는다', WK, '                stopped += f" · {source}"\n', '                pass\n', ['tests/application/test_walk.py::test_병합_뒤_채움값이_이어_온_나쁜_단일값과_같으면_그_병합_키를_입력_필드까지_잇고_입력에서_단일값이면_멈춤_줄에_적는다']),
 ('이어 온 단일값을 가지마다 안 적는다', WK, '        watched_at[came_from] = watch\n', '', ['tests/application/test_walk.py::test_병합_뒤_채움값이_이어_온_나쁜_단일값과_같으면_그_병합_키를_입력_필드까지_잇고_입력에서_단일값이면_멈춤_줄에_적는다']),
 ('가지의 병합식을 안 적는다', WK, '        merges_at[came_from] = merges\n', '', ['tests/application/test_walk.py::test_병합_뒤_채움값이_이어_온_나쁜_단일값과_같으면_그_병합_키를_입력_필드까지_잇고_입력에서_단일값이면_멈춤_줄에_적는다']),
]
# ── 12a-R3-5z ⑲ — graphify 작업 수는 코어 ÷ 동시 레포 수(GRAPHIFY_MAX_WORKERS) · 캐시를 worktree 밖(graphify-cache/<레포>)에 두었다가 되돌린다 ──
CASES += [
 ('graphify 작업 수를 안 넘긴다', GBD, '    env = {**os.environ, "GRAPHIFY_MAX_WORKERS": str(workers)} if workers else None\n', '    env = None\n', ['tests/knowledge/test_graph_build.py::test_graphify는_작업_수를_넘기고_캐시를_worktree_밖에_두었다가_다음_자리에_되돌린다']),
 ('작업 수를 코어 수로 둔다', GBD, '    return max(1, (os.cpu_count() or 1) // max(1, width))\n', '    return max(1, os.cpu_count() or 1)\n', ['tests/knowledge/test_graph_build.py::test_graphify는_작업_수를_넘기고_캐시를_worktree_밖에_두었다가_다음_자리에_되돌린다', 'tests/knowledge/test_graph_build.py::test_graphify는_레포를_병렬로_돌리고_결과는_레포_순서다']),
 ('graphify에 환경을 안 실어 보낸다', GBD, '                                  timeout=GRAPHIFY_TIMEOUT_S, env=env)\n', '                                  timeout=GRAPHIFY_TIMEOUT_S)\n', ['tests/knowledge/test_graph_build.py::test_graphify는_작업_수를_넘기고_캐시를_worktree_밖에_두었다가_다음_자리에_되돌린다']),
 ('캐시를 다음 자리에 안 되돌린다', GBD, '            shutil.copytree(cache, held, dirs_exist_ok=True)\n', '            pass\n', ['tests/knowledge/test_graph_build.py::test_graphify는_작업_수를_넘기고_캐시를_worktree_밖에_두었다가_다음_자리에_되돌린다']),
 ('캐시를 worktree 밖으로 안 옮긴다', GBD, '            shutil.rmtree(cache, ignore_errors=True)\n            shutil.copytree(held, cache)\n', '            pass\n', ['tests/knowledge/test_graph_build.py::test_graphify는_작업_수를_넘기고_캐시를_worktree_밖에_두었다가_다음_자리에_되돌린다']),
 ('worktree에서 돈 graphify에 작업 수·캐시를 안 넘긴다', GBD, '        status, detail, path = run_graphify(scratch, binary, progress=progress, workers=workers, cache=cache)\n', '        status, detail, path = run_graphify(scratch, binary, progress=progress)\n', ['tests/knowledge/test_graph_build.py::test_graphify는_작업_수를_넘기고_캐시를_worktree_밖에_두었다가_다음_자리에_되돌린다']),
 ('레포마다 작업 수·캐시 자리를 안 넘긴다', GBD, '                               workers=workers, cache=(cache_root / name) if cache_root is not None else None)\n', '                               workers=None, cache=None)\n', ['tests/knowledge/test_graph_build.py::test_graphify는_레포를_병렬로_돌리고_결과는_레포_순서다']),
 ('code graph가 캐시 자리를 안 준다', MN, '                                         cache_root=out_dir / "graphify-cache")))\n', '                                         cache_root=None)))\n', ['tests/knowledge/test_cli_code.py::test_code_graph는_graphify를_레포_병렬_길로_돌리고_config_순서로_합친다']),
]
# ── 12a-R3-5z ⑳ — 컬럼 이름 변환: 범위의 <x>.columns = [F(v) for v in <x>.columns]에서 F(같은 파일·import 대상)가 re.sub·lower로만이면 그 단계로 입력 행의 키를 바꿔 병합 키를 잇는다 ──
CASES += [
 ('컬럼 이름 변환을 안 찾는다', D, '            for name, line in column_renames(text):\n', '            for name, line in []:\n', ['tests/infrastructure/test_deployed_code.py::test_filter_lines의_병합식에는_범위의_컬럼_이름_변환_단계가_붙고_변환_함수는_import_대상에서도_찾는다']),
 ('다른 프레임의 컬럼으로 바꿔도 변환으로 본다', D, ' and ast.dump(gen.iter.value) == ast.dump(node.targets[0].value)', '', ['tests/infrastructure/test_deployed_code.py::test_column_renames와_rename_steps는_컬럼_이름_변환과_그_함수가_re_sub와_lower로만_이뤄졌는지_읽는다']),
 ('거르는 컴프리헨션도 변환으로 본다', D, 'and isinstance(gen.target, ast.Name) and not gen.ifs and', 'and isinstance(gen.target, ast.Name) and', ['tests/infrastructure/test_deployed_code.py::test_column_renames와_rename_steps는_컬럼_이름_변환과_그_함수가_re_sub와_lower로만_이뤄졌는지_읽는다']),
 ('모듈 속성 변환 함수를 안 본다', D, '        elif isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name):\n            out.append((f"{f.value.id}.{f.attr}", node.lineno))\n', '', ['tests/infrastructure/test_deployed_code.py::test_column_renames와_rename_steps는_컬럼_이름_변환과_그_함수가_re_sub와_lower로만_이뤄졌는지_읽는다']),
 ('strip도 이름 변환 단계로 본다', D, 'if f.attr == "lower" and not e.args and not e.keywords:', 'if f.attr in ("lower", "strip", "upper") and not e.args and not e.keywords:', ['tests/infrastructure/test_deployed_code.py::test_column_renames와_rename_steps는_컬럼_이름_변환과_그_함수가_re_sub와_lower로만_이뤄졌는지_읽는다', 'tests/infrastructure/test_deployed_code.py::test_filter_lines의_병합식에는_범위의_컬럼_이름_변환_단계가_붙고_변환_함수는_import_대상에서도_찾는다']),
 ('단계 없는 함수도 이름 변환으로 본다', D, '            if not steps:\n                return None\n            try:', '            if steps is None:\n                return None\n            try:', ['tests/infrastructure/test_deployed_code.py::test_column_renames와_rename_steps는_컬럼_이름_변환과_그_함수가_re_sub와_lower로만_이뤄졌는지_읽는다']),
 ('안 읽히는 정규식도 쓴다', D, '            except re.error:\n                return None\n            return steps\n', '            except re.error:\n                pass\n            return steps\n', ['tests/infrastructure/test_deployed_code.py::test_column_renames와_rename_steps는_컬럼_이름_변환과_그_함수가_re_sub와_lower로만_이뤄졌는지_읽는다']),
 ('대입·return 밖 문장도 받는다', D, '        else:\n            return None\n    return None\n\n\ndef _import_of', '        else:\n            continue\n    return None\n\n\ndef _import_of', ['tests/infrastructure/test_deployed_code.py::test_column_renames와_rename_steps는_컬럼_이름_변환과_그_함수가_re_sub와_lower로만_이뤄졌는지_읽는다']),
 ('import한 변환 함수를 안 찾는다', D, '                    target = _import_of(text, path, name)\n', '                    target = None\n', ['tests/infrastructure/test_deployed_code.py::test_filter_lines의_병합식에는_범위의_컬럼_이름_변환_단계가_붙고_변환_함수는_import_대상에서도_찾는다']),
 ('변환 단계를 병합식에 안 싣는다', D, '                merges = [m.model_copy(update={"rename": steps, "rename_at": at}) if m.sources else m for m in merges]\n', '                pass\n', ['tests/infrastructure/test_deployed_code.py::test_filter_lines의_병합식에는_범위의_컬럼_이름_변환_단계가_붙고_변환_함수는_import_대상에서도_찾는다']),
 ('입력 행 키를 변환을 거쳐 안 찾는다', WK, '                if rows and not any(isinstance(r, dict) and src in r for r in rows) and m.rename:\n', '                if False:\n', ['tests/application/test_walk.py::test_병합_키를_만든_필드가_입력_행에_없으면_컬럼_이름_변환을_거친_이름으로_잇고_사실_끝에_원이름을_적는다']),
 ('변환한 원이름을 사실에 안 적는다', WK, 'renamed = f" — 입력 필드 {key}가 {m.rename_at} 뒤 {src}" if key != src else ""', 'renamed = ""', ['tests/application/test_walk.py::test_병합_키를_만든_필드가_입력_행에_없으면_컬럼_이름_변환을_거친_이름으로_잇고_사실_끝에_원이름을_적는다']),
 ('변환 단계를 거꾸로 거친다', WK, '        for step in steps:\n            name = re.sub(', '        for step in reversed(steps):\n            name = re.sub(', ['tests/application/test_walk.py::test_병합_키를_만든_필드가_입력_행에_없으면_컬럼_이름_변환을_거친_이름으로_잇고_사실_끝에_원이름을_적는다']),
]
# ── 12a-R3-5z ㉑ — 키를 싣는 명령의 토픽 줄: 키 줄부터 오염을 퍼뜨려 topic= 이름에 앞서 대입한 줄 · 그 줄에 없는 토픽 출력은 건너뛴다 · 받는 쪽 폴백은 읽는 클래스를 모를 때만 ──
CASES += [
 ('for 대상으로 오염을 안 퍼뜨린다', D, '                if isinstance(n, (ast.For, ast.AsyncFor, ast.comprehension)) and hot(n.iter):\n', '                if False:\n', ['tests/infrastructure/test_deployed_code.py::test_key_topic_lines는_키_줄부터_오염을_퍼뜨려_그_키를_싣는_명령의_topic_인자에_마지막으로_대입한_줄을_준다', 'tests/infrastructure/test_deployed_code.py::test_message_keys는_그_키를_싣는_명령의_토픽_줄을_주고_읽는_클래스를_알면_서비스_전체로_안_넓힌다']),
 ('대입으로 오염을 안 퍼뜨린다', D, '                elif isinstance(n, ast.Assign) and hot(n.value):\n                    got = set().union(*(names(t) for t in n.targets))\n', '                elif False:\n                    got = set()\n', ['tests/infrastructure/test_deployed_code.py::test_key_topic_lines는_키_줄부터_오염을_퍼뜨려_그_키를_싣는_명령의_topic_인자에_마지막으로_대입한_줄을_준다']),
 ('싣는 호출의 topic이 이름이 아니어도 고른다', D, '            if not isinstance(topic, ast.Name):\n                return None\n', '            if not isinstance(topic, ast.Name):\n                continue\n', ['tests/infrastructure/test_deployed_code.py::test_key_topic_lines는_키_줄부터_오염을_퍼뜨려_그_키를_싣는_명령의_topic_인자에_마지막으로_대입한_줄을_준다']),
 ('갈래 안 대입도 모르는 척 넘어간다', D, '                        if any(isinstance(n, ast.Name) and n.id == name and isinstance(n.ctx, ast.Store) for n in ast.walk(prev)):\n                            return None\n', '', ['tests/infrastructure/test_deployed_code.py::test_key_topic_lines는_키_줄부터_오염을_퍼뜨려_그_키를_싣는_명령의_topic_인자에_마지막으로_대입한_줄을_준다']),
 ('바깥 문장 목록으로 안 올라간다', D, '                    break\n        stmt = parent\n    return None\n', '                    return None\n        stmt = parent\n    return None\n', ['tests/infrastructure/test_deployed_code.py::test_key_topic_lines는_키_줄부터_오염을_퍼뜨려_그_키를_싣는_명령의_topic_인자에_마지막으로_대입한_줄을_준다']),
 ('싣는 호출이 없어도 토픽 줄을 준다', D, '    return sorted(out) if carried else None\n', '    return sorted(out)\n', ['tests/infrastructure/test_deployed_code.py::test_key_topic_lines는_키_줄부터_오염을_퍼뜨려_그_키를_싣는_명령의_topic_인자에_마지막으로_대입한_줄을_준다']),
 ('토픽 줄을 조회 결과에 안 싣는다', D, 'topic_lines=lines or None)', 'topic_lines=None)', ['tests/infrastructure/test_deployed_code.py::test_message_keys는_그_키를_싣는_명령의_토픽_줄을_주고_읽는_클래스를_알면_서비스_전체로_안_넓힌다']),
 ('읽는 클래스를 알아도 서비스 전체로 넓힌다', D, '            if not found and not readers:\n', '            if not found:\n', ['tests/infrastructure/test_deployed_code.py::test_message_keys는_그_키를_싣는_명령의_토픽_줄을_주고_읽는_클래스를_알면_서비스_전체로_안_넓힌다']),
 ('토픽 줄에 없는 토픽 출력도 잇는다', WK, '            if got is not None and got.topic_lines is not None and at not in got.topic_lines:\n                # 그 키를', '            if False:\n                # 그 키를', ['tests/application/test_walk.py::test_받는_쪽이_키를_선언하지_않으면_쓰기_경로는_그_키를_싣는_명령의_토픽_줄에_없는_토픽_출력을_건너뛴다']),
 ('토픽 줄을 모르면 토픽 출력을 다 건너뛴다', WK, 'got.topic_lines is not None and at not in got.topic_lines:', 'at not in (got.topic_lines or ()):', ['tests/application/test_walk.py::test_받는_쪽이_키를_선언하지_않으면_쓰기_경로는_그_키를_싣는_명령의_토픽_줄에_없는_토픽_출력을_건너뛴다']),
]
# ── 12a-R3-5z ㉒ — graphify worktree 루트는 OS temp의 dt-graphify-<gbm>-*(TMPDIR) · 끝나면 지운다 · add 전에 git worktree prune ──
CASES += [
 ('worktree 루트를 출력 폴더에 둔다', MN, '    scratch = gb.scratch_root(gbm)\n', '    scratch = out_dir / "worktrees"\n', ['tests/knowledge/test_cli_code.py::test_code_graph는_graphify_worktree를_OS_temp에_두고_끝나면_지우며_그_자리와_TMPDIR를_알린다']),
 ('끝나면 worktree 루트를 안 지운다', MN, '    finally:\n        shutil.rmtree(scratch, ignore_errors=True)\n', '    finally:\n        pass\n', ['tests/knowledge/test_cli_code.py::test_code_graph는_graphify_worktree를_OS_temp에_두고_끝나면_지우며_그_자리와_TMPDIR를_알린다']),
 ('worktree 자리와 TMPDIR을 안 알린다', MN, '        progress(f"graphify worktree 자리: {scratch} — OS temp(TMPDIR로 바꾼다), 끝나면 지운다")\n', '        pass\n', ['tests/knowledge/test_cli_code.py::test_code_graph는_graphify_worktree를_OS_temp에_두고_끝나면_지우며_그_자리와_TMPDIR를_알린다']),
 ('add 전에 남은 worktree 기록을 안 치운다', GBD, '        subprocess.run(["git", "-C", str(repo_dir), "worktree", "prune"], capture_output=True, text=True,\n', '        subprocess.run(["git", "-C", str(repo_dir), "status"], capture_output=True, text=True,\n', ['tests/knowledge/test_graph_build.py::test_scratch_root는_OS_temp에_dt_graphify_폴더를_만들고_run_graphify_at은_add_전에_남은_worktree_기록을_치운다', 'tests/knowledge/test_cli_code.py::test_code_graph는_graphify_worktree를_OS_temp에_두고_끝나면_지우며_그_자리와_TMPDIR를_알린다']),
 ('worktree 루트 이름에 접두를 안 붙인다', GBD, '    return Path(tempfile.mkdtemp(prefix=f"dt-graphify-{gbm}-"))\n', '    return Path(tempfile.mkdtemp(prefix="graphify-"))\n', ['tests/knowledge/test_graph_build.py::test_scratch_root는_OS_temp에_dt_graphify_폴더를_만들고_run_graphify_at은_add_전에_남은_worktree_기록을_치운다', 'tests/knowledge/test_cli_code.py::test_code_graph는_graphify_worktree를_OS_temp에_두고_끝나면_지우며_그_자리와_TMPDIR를_알린다']),
]
# ── 12a-R3-5z ⑳b — 이름 변환 조회 범위: 이은 컴포넌트 클래스마다 진입에서 닿는 멤버 파일을 더한다(비교 범위는 그대로) ──
CASES += [
 ('이은 컴포넌트의 부모 멤버 파일에서 이름 변환을 안 찾는다', D, '            extra = [p for cid in linked_ids for p in self._member_files(cid) if p in snap]\n', '            extra = [self._index.symbols[cid].file for cid in linked_ids]\n', ['tests/infrastructure/test_deployed_code.py::test_filter_lines의_이름_변환은_이은_컴포넌트_클래스가_진입에서_닿는_부모_멤버_파일에서도_찾고_비교_범위는_안_넓힌다']),
 ('이은 컴포넌트 클래스를 안 모은다', D, '                if csym.id not in linked_ids:\n                    linked_ids.append(csym.id)\n', '', ['tests/infrastructure/test_deployed_code.py::test_filter_lines의_이름_변환은_이은_컴포넌트_클래스가_진입에서_닿는_부모_멤버_파일에서도_찾고_비교_범위는_안_넓힌다']),
 ('이름 변환 조회 범위로 비교 범위를 넓힌다', D, '            steps, at = self._column_rename(snap, list(dict.fromkeys([*files, *extra])))\n', '            files += [p for p in extra if p not in files]\n            steps, at = self._column_rename(snap, files)\n', ['tests/infrastructure/test_deployed_code.py::test_filter_lines의_이름_변환은_이은_컴포넌트_클래스가_진입에서_닿는_부모_멤버_파일에서도_찾고_비교_범위는_안_넓힌다']),
]
# ── 12a-R3-5z ㉑b — 키 자리: 쓰기 구간에 그 키가 없으면 code.resources 글 전체(읽기 구간 포함)에서 같은 키 이름의 자리로 토픽 줄을 묻는다 ──
CASES += [
 ('쓰기 구간에 키가 없으면 키 자리를 안 채운다', WK, '            at_key = [at for name, _, at in _OUTPUT.findall(rtext or "") if name == template]\n', '            pass\n', ['tests/application/test_walk.py::test_쓰기_구간에_그_키가_없으면_쓰기_경로는_읽기_구간의_같은_키_자리로_그_키를_싣는_명령의_토픽_줄을_묻는다']),
 ('쓰기 구간에 키가 있어도 글 전체의 자리를 쓴다', WK, '        if not at_key:\n            # 인덱스가 그 키를 읽기로만', '        if True:\n            # 인덱스가 그 키를 읽기로만', ['tests/application/test_walk.py::test_쓰기_구간에_그_키가_없으면_쓰기_경로는_읽기_구간의_같은_키_자리로_그_키를_싣는_명령의_토픽_줄을_묻는다']),
 ('읽기 구간의 다른 키 자리도 쓴다', WK, '            at_key = [at for name, _, at in _OUTPUT.findall(rtext or "") if name == template]\n', '            at_key = [at for name, kind, at in _OUTPUT.findall(rtext or "") if kind == "rediskey"]\n', ['tests/application/test_walk.py::test_쓰기_구간에_그_키가_없으면_쓰기_경로는_읽기_구간의_같은_키_자리로_그_키를_싣는_명령의_토픽_줄을_묻는다']),
]
# ── 12a-R3-5z ㉓ — 읽는 쪽 탓 다시 묻기: 우리 안 토픽이 비었거나 그 유형이 없는 멈춤에서 최상위 서비스가 발행 선언에 없으면 verify 문제 ──
CASES += [
 ('읽는 쪽 탓을 안 묻는다', ND, '            problems += topic_reader_problems(verdict, walk=state.walk, components=deps.components)\n', '', ['tests/application/test_verdict.py::test_verify는_읽는_쪽_탓이면_한_번_되묻고_고친_답은_지나고_두_번째도_같으면_low로_강등한다']),
 ('다른 멈춤에서도 읽는 쪽 탓을 묻는다', ND, '    if not walk.stopped.startswith(_TOPIC_STOPS):\n        return []\n    stop = next(', '    stop = next(', ['tests/application/test_verdict.py::test_우리_안_토픽이_비었거나_그_유형이_없는_멈춤에서_최상위가_그_토픽을_읽는_서비스면_문제_하나']),
 ('빈 토픽 멈춤은 안 묻는다', ND, '_TOPIC_STOPS = ("구독 토픽이 비었다", "구독 토픽에 그 유형이 없다")', '_TOPIC_STOPS = ("구독 토픽에 그 유형이 없다",)', ['tests/application/test_verdict.py::test_우리_안_토픽이_비었거나_그_유형이_없는_멈춤에서_최상위가_그_토픽을_읽는_서비스면_문제_하나']),
 ('우리 밖 토픽에서도 읽는 쪽 탓을 묻는다', ND, 'if stop is None or stop.kind != "topic" or not stop.candidates:\n        return []\n    component = verdict.root_cause.component', 'if stop is None or stop.kind != "topic":\n        return []\n    component = verdict.root_cause.component', ['tests/application/test_verdict.py::test_우리_안_토픽이_비었거나_그_유형이_없는_멈춤에서_최상위가_그_토픽을_읽는_서비스면_문제_하나']),
 ('토픽 홉이 아닌 멈춤에서도 읽는 쪽 탓을 묻는다', ND, 'if stop is None or stop.kind != "topic" or not stop.candidates:\n        return []\n    component = verdict.root_cause.component', 'if stop is None or not stop.candidates:\n        return []\n    component = verdict.root_cause.component', ['tests/application/test_verdict.py::test_우리_안_토픽이_비었거나_그_유형이_없는_멈춤에서_최상위가_그_토픽을_읽는_서비스면_문제_하나']),
 ('external도 읽는 쪽 탓을 묻는다', ND, 'verdict.verdict_type in ("external", "not_a_defect", "inconclusive", "degraded"):\n        return []\n    if not walk.stopped.startswith(_TOPIC_STOPS)', 'verdict.verdict_type in ("not_a_defect", "inconclusive", "degraded"):\n        return []\n    if not walk.stopped.startswith(_TOPIC_STOPS)', ['tests/application/test_verdict.py::test_우리_안_토픽이_비었거나_그_유형이_없는_멈춤에서_최상위가_그_토픽을_읽는_서비스면_문제_하나']),
 ('inconclusive도 읽는 쪽 탓을 묻는다', ND, 'verdict.verdict_type in ("external", "not_a_defect", "inconclusive", "degraded"):\n        return []\n    if not walk.stopped.startswith(_TOPIC_STOPS)', 'verdict.verdict_type in ("external", "not_a_defect", "degraded"):\n        return []\n    if not walk.stopped.startswith(_TOPIC_STOPS)', ['tests/application/test_verdict.py::test_우리_안_토픽이_비었거나_그_유형이_없는_멈춤에서_최상위가_그_토픽을_읽는_서비스면_문제_하나']),
 ('degraded도 읽는 쪽 탓을 묻는다', ND, 'verdict.verdict_type in ("external", "not_a_defect", "inconclusive", "degraded"):\n        return []\n    if not walk.stopped.startswith(_TOPIC_STOPS)', 'verdict.verdict_type in ("external", "not_a_defect", "inconclusive"):\n        return []\n    if not walk.stopped.startswith(_TOPIC_STOPS)', ['tests/application/test_verdict.py::test_우리_안_토픽이_비었거나_그_유형이_없는_멈춤에서_최상위가_그_토픽을_읽는_서비스면_문제_하나']),
 ('서비스 아닌 최상위도 읽는 쪽 탓으로 묻는다', ND, '    if component not in components or component in stop.candidates:\n        return []\n    return [f"최상위', '    if component in stop.candidates:\n        return []\n    return [f"최상위', ['tests/application/test_verdict.py::test_우리_안_토픽이_비었거나_그_유형이_없는_멈춤에서_최상위가_그_토픽을_읽는_서비스면_문제_하나']),
 ('발행 쪽 최상위도 읽는 쪽 탓으로 묻는다', ND, '    if component not in components or component in stop.candidates:\n        return []\n    return [f"최상위', '    if component not in components:\n        return []\n    return [f"최상위', ['tests/application/test_verdict.py::test_우리_안_토픽이_비었거나_그_유형이_없는_멈춤에서_최상위가_그_토픽을_읽는_서비스면_문제_하나', 'tests/application/test_verdict.py::test_verify는_읽는_쪽_탓이면_한_번_되묻고_고친_답은_지나고_두_번째도_같으면_low로_강등한다']),
 ('읽는 쪽 탓 문제에 발행 선언을 하나만 적는다', ND, "의 발행 쪽({', '.join(stop.candidates)})이 아니다", '의 발행 쪽({stop.candidates[0]})이 아니다', ['tests/application/test_verdict.py::test_우리_안_토픽이_비었거나_그_유형이_없는_멈춤에서_최상위가_그_토픽을_읽는_서비스면_문제_하나']),
]
# ── 12a-R3-5z ㉔ — 프록시 예비 접속 1: 스위치(AGENT_PROXY_FALLBACK)·(사이트, 자원) 고정·원 → 프록시 시도·기동 줄 ──
FB = ROOT / "src/infrastructure/fallback.py"
CASES += [
 ('스위치를 끄는 값을 안 본다', FB, '    return str(env.get(SWITCH, "")).strip().lower() not in _OFF\n', '    return True\n', ['tests/infrastructure/test_fallback.py::test_스위치는_기본_켬이고_0_false_off_no면_끈다']),
 ('스위치 값의 대소문자를 가린다', FB, '    return str(env.get(SWITCH, "")).strip().lower() not in _OFF\n', '    return str(env.get(SWITCH, "")).strip() not in _OFF\n', ['tests/infrastructure/test_fallback.py::test_스위치는_기본_켬이고_0_false_off_no면_끈다']),
 ('접속 단계가 아닌 실패도 프록시로 대체한다', FB, '            if not self.armed or not (dead or (silent and not self.answered)):\n', '            if not self.armed:\n', ['tests/infrastructure/test_fallback.py::test_둘_다_실패하면_두_오류를_다_든_실패이고_답한_실패는_대체하지_않는다']),
 ('스위치가 꺼져도 프록시로 대체한다', FB, '        return bool(self.proxy) and self.enabled\n', '        return bool(self.proxy)\n', ['tests/infrastructure/test_fallback.py::test_프록시가_없거나_빈_값이거나_스위치가_꺼지면_지금과_같다']),
 ('원이 접속 단계에서 실패해도 프록시로 고정하지 않는다', FB, '            self._pinned.add((self.site, self.resource))\n', '', ['tests/infrastructure/test_fallback.py::test_원이_되면_원이고_원이_접속_단계에서_실패하면_그_사이트_자원을_고정하고_프록시로', 'tests/infrastructure/test_fallback.py::test_고정되면_다음_시도는_원을_다시_안_치고_같은_사이트_자원의_새_경로도_그렇다']),
 ('고정을 사이트 없이 자원으로만 본다', FB, '        return self.armed and (self.site, self.resource) in self._pinned\n', '        return self.armed and any(r == self.resource for _, r in self._pinned)\n', ['tests/infrastructure/test_fallback.py::test_고정되면_다음_시도는_원을_다시_안_치고_같은_사이트_자원의_새_경로도_그렇다']),
 ('둘 다 실패하면 프록시 오류만 남긴다', FB, '                raise ProxyAlsoFailed(exc, again) from again\n', '                raise\n', ['tests/infrastructure/test_fallback.py::test_둘_다_실패하면_두_오류를_다_든_실패이고_답한_실패는_대체하지_않는다']),
 ('경로 표시를 대체가 없는 접속에도 붙인다', FB, '        if not self.armed:\n            return ""\n        return " · 경로=프록시"', '        return " · 경로=프록시"', ['tests/infrastructure/test_fallback.py::test_프록시가_없거나_빈_값이거나_스위치가_꺼지면_지금과_같다']),
 ('boot가 프록시 예비 접속 스위치 줄을 안 찍는다', MN, '        print(f"✅ 기동 검증 통과 — {args.config_root}")\n        print(f"  {switch_line(env)}")\n', '        print(f"✅ 기동 검증 통과 — {args.config_root}")\n', ['tests/test_cli.py::test_boot와_schedule은_프록시_예비_접속_스위치를_한_줄_찍는다']),
 ('schedule이 프록시 예비 접속 스위치 줄을 안 찍는다', MN, '    from src.infrastructure.fallback import switch_line\n    print(f"  {switch_line(env)}")\n', '', ['tests/test_cli.py::test_boot와_schedule은_프록시_예비_접속_스위치를_한_줄_찍는다']),
]
# ── 12a-R3-5z ㉕ — 프록시 예비 접속 2: Redis·Mongo의 proxy_url(빈 값은 없음), 원 접속 3초(redis 재시도 0), 접속 단계 실패만 대체·고정, source의 경로, factory의 사이트·스위치 ──
MGR = ROOT / "src/infrastructure/mongo_reader.py"
FCT = ROOT / "src/infrastructure/factory.py"
CASES += [
 ('redis 원 접속을 짧게 안 한다', RR, '            self._client = self._open(self._cfg.url, short=self._route.armed)\n', '            self._client = self._open(self._cfg.url, short=False)\n', ['tests/infrastructure/test_redis_reader.py::test_redis_원이_되면_원으로_읽고_원_접속은_짧은_타임아웃에_재시도_없음이고_source에_경로가_남는다']),
 ('redis 원 접속에 재시도를 남긴다', RR, '            kwargs["retry"] = Retry(NoBackoff(), 0)\n', '            pass\n', ['tests/infrastructure/test_redis_reader.py::test_redis_원이_되면_원으로_읽고_원_접속은_짧은_타임아웃에_재시도_없음이고_source에_경로가_남는다']),
 ('redis 인증 실패도 프록시로 대체한다', RR, '    if isinstance(exc, (rx.AuthenticationError, getattr(rx, "AuthorizationError", rx.AuthenticationError))):\n        return False\n', '', ['tests/infrastructure/test_redis_reader.py::test_redis_둘_다_실패하면_두_오류를_다_든_실패이고_대상이_답한_실패는_대체하지_않는다']),
 ('redis 읽기 타임아웃도 프록시로 대체한다', RR, ' and "connecting to" in str(exc)', '', ['tests/infrastructure/test_redis_reader.py::test_redis_둘_다_실패하면_두_오류를_다_든_실패이고_대상이_답한_실패는_대체하지_않는다', 'tests/infrastructure/test_redis_reader.py::test_redis_원이_한_번_답한_뒤의_읽기_시간_초과는_대체하지_않는다']),
 ('redis 프록시 클라이언트를 원 주소로 연다', RR, '                self._proxy_client = self._open(self._cfg.proxy_url, short=False)\n', '                self._proxy_client = self._open(self._cfg.url, short=False)\n', ['tests/infrastructure/test_redis_reader.py::test_redis_원이_접속_단계에서_실패하면_프록시로_읽고_고정해_다음엔_원을_다시_안_친다']),
 ('redis 읽은 경로를 source에 안 남긴다', RR, '        return got, source + self._route.mark(proxy)\n', '        return got, source\n', ['tests/infrastructure/test_redis_reader.py::test_redis_원이_되면_원으로_읽고_원_접속은_짧은_타임아웃에_재시도_없음이고_source에_경로가_남는다', 'tests/infrastructure/test_redis_reader.py::test_redis_원이_접속_단계에서_실패하면_프록시로_읽고_고정해_다음엔_원을_다시_안_친다']),
 ('redis 실패한 경로를 source에 안 남긴다', RR, 'source=source + self._route.mark(self._route.on_proxy), clock=self._clock,', 'source=source, clock=self._clock,', ['tests/infrastructure/test_redis_reader.py::test_redis_둘_다_실패하면_두_오류를_다_든_실패이고_대상이_답한_실패는_대체하지_않는다']),
 ('mongo 원 접속을 짧게 안 한다', MGR, '            if not proxy and self._route.armed:\n', '            if False:\n', ['tests/infrastructure/test_mongo_reader.py::test_mongo_원이_되면_원으로_읽고_원_접속은_짧은_타임아웃이고_source에_경로가_남는다']),
 ('mongo 프록시에도 짧은 접속을 쓴다', MGR, '            if not proxy and self._route.armed:\n', '            if self._route.armed:\n', ['tests/infrastructure/test_mongo_reader.py::test_mongo_원이_서버를_못_고르면_프록시로_읽고_고정해_다음엔_원을_다시_안_친다']),
 ('mongo 서버 선택 밖의 실패도 프록시로 대체한다', MGR, '    return isinstance(exc, ServerSelectionTimeoutError)\n', '    return isinstance(exc, Exception)\n', ['tests/infrastructure/test_mongo_reader.py::test_mongo_둘_다_실패하면_두_오류를_다_든_실패이고_대상이_답한_실패는_대체하지_않는다']),
 ('mongo 프록시 클라이언트를 원 주소로 연다', MGR, 'self._client_factory(self._cfg.proxy_url if proxy else self._cfg.url, **kwargs)', 'self._client_factory(self._cfg.url, **kwargs)', ['tests/infrastructure/test_mongo_reader.py::test_mongo_원이_서버를_못_고르면_프록시로_읽고_고정해_다음엔_원을_다시_안_친다']),
 ('mongo 읽은 경로를 source에 안 남긴다', MGR, '        return got, self._route.mark(proxy)\n', '        return got, ""\n', ['tests/infrastructure/test_mongo_reader.py::test_mongo_원이_되면_원으로_읽고_원_접속은_짧은_타임아웃이고_source에_경로가_남는다', 'tests/infrastructure/test_mongo_reader.py::test_mongo_원이_서버를_못_고르면_프록시로_읽고_고정해_다음엔_원을_다시_안_친다']),
 ('mongo 실패한 경로를 source에 안 남긴다', MGR, 'source=source + self._route.mark(self._route.on_proxy), clock=self._clock,', 'source=source, clock=self._clock,', ['tests/infrastructure/test_mongo_reader.py::test_mongo_둘_다_실패하면_두_오류를_다_든_실패이고_대상이_답한_실패는_대체하지_않는다']),
 ('빈 예비 주소를 형식 검사에 넣는다', SS, '    return None if isinstance(v, str) and not v.strip() else v\n', '    return v\n', ['tests/config/test_schema_site.py::test_redis와_mongodb의_proxy_url은_선택이고_빈_값은_프록시_없음이며_형식은_값이_있을_때만_본다']),
 ('redis 예비 주소의 형식을 안 본다', SS, '    @field_validator("url", "dev_url", "proxy_url")\n    @classmethod\n    def _scheme(cls, v: str | None) -> str | None:\n        if v is not None and not v.startswith(("redis://"', '    @field_validator("url", "dev_url")\n    @classmethod\n    def _scheme(cls, v: str | None) -> str | None:\n        if v is not None and not v.startswith(("redis://"', ['tests/config/test_schema_site.py::test_redis와_mongodb의_proxy_url은_선택이고_빈_값은_프록시_없음이며_형식은_값이_있을_때만_본다']),
 ('factory가 어댑터에 사이트를 안 넘긴다', FCT, '    where, on = str(site.site), (fallback_on() if fallback is None else fallback)\n', '    where, on = "", (fallback_on() if fallback is None else fallback)\n', ['tests/infrastructure/test_factory.py::test_실구현에는_사이트와_프록시_예비_접속_스위치가_넘어가고_스위치는_인자가_없으면_env에서_읽는다']),
 ('factory가 env 스위치를 안 읽는다', FCT, '    where, on = str(site.site), (fallback_on() if fallback is None else fallback)\n', '    where, on = str(site.site), (True if fallback is None else fallback)\n', ['tests/infrastructure/test_factory.py::test_실구현에는_사이트와_프록시_예비_접속_스위치가_넘어가고_스위치는_인자가_없으면_env에서_읽는다']),
 ('factory가 mongo에 스위치를 안 넘긴다', FCT, 'mongo=RealMongoReader(infra.mongodb, clock=clock, site=where, fallback=on, limits=limits)', 'mongo=RealMongoReader(infra.mongodb, clock=clock, site=where, fallback=True, limits=limits)', ['tests/infrastructure/test_factory.py::test_실구현에는_사이트와_프록시_예비_접속_스위치가_넘어가고_스위치는_인자가_없으면_env에서_읽는다']),
]
# ── 12a-R3-5z ㉖ — 프록시 예비 접속 3: REST의 proxy_base_url(경로 접두어, 끝 / 뗌), 원 접속 3초(읽기는 그대로), ConnectError·ConnectTimeout만 대체, 4xx·5xx는 그대로 ──
CASES += [
 ('rest 원 접속을 짧게 안 한다', RPB, 'if self._route.armed and not proxy else self._cfg.timeout_s)', 'if False else self._cfg.timeout_s)', ['tests/infrastructure/test_rest_prober.py::test_rest_원이_되면_원으로_부르고_원_접속은_짧은_타임아웃이고_source에_경로가_남는다']),
 ('rest 프록시에도 짧은 접속을 쓴다', RPB, 'if self._route.armed and not proxy else self._cfg.timeout_s)', 'if self._route.armed else self._cfg.timeout_s)', ['tests/infrastructure/test_rest_prober.py::test_rest_원이_접속_단계에서_실패하면_프록시_접두어로_부르고_고정해_다음엔_원을_다시_안_친다']),
 ('rest 원의 읽기 타임아웃도 짧게 한다', RPB, 'httpx.Timeout(self._cfg.timeout_s, connect=min(ORIGIN_CONNECT_S, self._cfg.timeout_s))', 'httpx.Timeout(ORIGIN_CONNECT_S)', ['tests/infrastructure/test_rest_prober.py::test_rest_원이_되면_원으로_부르고_원_접속은_짧은_타임아웃이고_source에_경로가_남는다']),
 ('rest 프록시 접두어 대신 원 주소로 다시 부른다', RPB, '                base = self._cfg.proxy_base_url if proxy else self._cfg.base_url\n', '                base = self._cfg.base_url\n', ['tests/infrastructure/test_rest_prober.py::test_rest_원이_접속_단계에서_실패하면_프록시_접두어로_부르고_고정해_다음엔_원을_다시_안_친다']),
 ('rest 읽기 타임아웃도 프록시로 대체한다', RPB, '    return isinstance(exc, (httpx.ConnectError, httpx.ConnectTimeout))\n', '    return isinstance(exc, (httpx.ConnectError, httpx.ConnectTimeout, httpx.ReadTimeout))\n', ['tests/infrastructure/test_rest_prober.py::test_rest_둘_다_실패하면_두_오류를_다_든_실패이고_대상이_답한_실패는_대체하지_않는다', 'tests/infrastructure/test_rest_prober.py::test_rest_원이_한_번_답한_뒤의_읽기_타임아웃은_대체하지_않고_접속_단계_실패는_대체한다']),
 ('rest 접속 타임아웃은 프록시로 대체 안 한다', RPB, '    return isinstance(exc, (httpx.ConnectError, httpx.ConnectTimeout))\n', '    return isinstance(exc, httpx.ConnectError)\n', ['tests/infrastructure/test_rest_prober.py::test_rest_원이_접속_단계에서_실패하면_프록시_접두어로_부르고_고정해_다음엔_원을_다시_안_친다', 'tests/infrastructure/test_rest_prober.py::test_rest_원이_한_번_답한_뒤의_읽기_타임아웃은_대체하지_않고_접속_단계_실패는_대체한다']),
 ('rest 읽은 경로를 source에 안 남긴다', RPB, '            marked = source + self._route.mark(proxy)\n', '            marked = source\n', ['tests/infrastructure/test_rest_prober.py::test_rest_원이_되면_원으로_부르고_원_접속은_짧은_타임아웃이고_source에_경로가_남는다', 'tests/infrastructure/test_rest_prober.py::test_rest_원이_접속_단계에서_실패하면_프록시_접두어로_부르고_고정해_다음엔_원을_다시_안_친다']),
 ('rest 실패한 경로를 source에 안 남긴다', RPB, 'source=source + self._route.mark(self._route.on_proxy), clock=self._clock,', 'source=source, clock=self._clock,', ['tests/infrastructure/test_rest_prober.py::test_rest_둘_다_실패하면_두_오류를_다_든_실패이고_대상이_답한_실패는_대체하지_않는다']),
 ('rest 예비 주소의 형식을 안 본다', SS, '    @field_validator("base_url", "proxy_base_url")\n', '    @field_validator("base_url")\n', ['tests/config/test_schema_site.py::test_rest의_proxy_base_url은_선택이고_빈_값은_프록시_없음이며_경로_접두어를_품고_끝_슬래시를_뗀다']),
 ('rest 주소 형식 오류에 어느 칸인지 안 적는다', SS, 'raise ValueError(f"{info.field_name}은 http:// 또는 https://로 시작해야 한다 — {v}")', 'raise ValueError(f"주소는 http:// 또는 https://로 시작해야 한다 — {v}")', ['tests/config/test_schema_site.py::test_rest의_proxy_base_url은_선택이고_빈_값은_프록시_없음이며_경로_접두어를_품고_끝_슬래시를_뗀다']),
 ('factory가 rest에 사이트·스위치를 안 넘긴다', FCT, 'rest=RealRestProber(infra.rest, clock=clock, site=where, fallback=on)', 'rest=RealRestProber(infra.rest, clock=clock)', ['tests/infrastructure/test_factory.py::test_REST_실구현에도_사이트와_스위치가_넘어간다']),
]
# ── 12a-R3-5z ㉗ — 프록시 예비 접속 4: Kafka의 proxy_bootstrap_server, 원 부트스트랩 TCP 시험(3초·동시) → 프록시, 프록시 경로 실패면 브로커가 알려 준 주소 ──
CASES += [
 ('kafka 원 부트스트랩 TCP 시험을 안 한다', KI, '                if not proxy:\n                    await self._check_origin()\n', '', ['tests/infrastructure/test_kafka_inspector.py::test_kafka_원_부트스트랩에_TCP로_못_붙으면_프록시로_읽고_고정해_다음엔_원을_다시_안_친다']),
 ('kafka 원 부트스트랩 TCP 시험을 읽기마다 다시 한다', KI, '        if self._origin_ok:\n            return\n\n        async def one', '        async def one', ['tests/infrastructure/test_kafka_inspector.py::test_kafka_원_부트스트랩에_TCP로_붙으면_원으로_읽고_시험은_어댑터마다_한_번이며_source에_경로가_남는다']),
 ('kafka TCP 시험 실패를 접속 단계 실패로 안 본다', KI, 'connect_failure=lambda exc: isinstance(exc, OriginUnreachable))', 'connect_failure=lambda exc: False)', ['tests/infrastructure/test_kafka_inspector.py::test_kafka_원_부트스트랩에_TCP로_못_붙으면_프록시로_읽고_고정해_다음엔_원을_다시_안_친다']),
 ('kafka 프록시 경로에서도 원 부트스트랩으로 붙는다', KI, '        return list(self._cfg.proxy_bootstrap_server if self._route.on_proxy else self._cfg.bootstrap_server)\n', '        return list(self._cfg.bootstrap_server)\n', ['tests/infrastructure/test_kafka_inspector.py::test_kafka_원_부트스트랩에_TCP로_못_붙으면_프록시로_읽고_고정해_다음엔_원을_다시_안_친다', 'tests/infrastructure/test_kafka_inspector.py::test_kafka_포트의_읽기는_전부_지금_경로의_브로커로_간다']),
 ('kafka 대체가 없는 접속도 TCP 시험을 한다', KI, '        if not self._route.armed:\n            return await read()\n        token', '        token', ['tests/infrastructure/test_kafka_inspector.py::test_kafka_예비_주소가_없거나_비었거나_스위치가_꺼지면_지금과_같고_TCP_시험도_없다']),
 ('kafka 브로커가 알려 준 주소를 오류에 안 적는다', KI, '{result.error}{self._advertised_note(_STARTED.get())}"', '{result.error}"', ['tests/infrastructure/test_kafka_inspector.py::test_kafka_둘_다_실패하면_원과_프록시_오류를_다_들고_브로커가_알려_준_주소를_적는다']),
 ('kafka 프록시 경로 실패에 원의 실패를 안 적는다', KI, 'update["error"] = f"원 {origin} → 프록시 {result.error}', 'update["error"] = f"{result.error}', ['tests/infrastructure/test_kafka_inspector.py::test_kafka_둘_다_실패하면_원과_프록시_오류를_다_들고_브로커가_알려_준_주소를_적는다']),
 ('kafka 프록시 주소인 브로커도 알려 준 주소로 적는다', KI, '        outside = [a for a in _advertised(clients) if a not in self._cfg.proxy_bootstrap_server]\n', '        outside = _advertised(clients)\n', ['tests/infrastructure/test_kafka_inspector.py::test_kafka_둘_다_실패하면_원과_프록시_오류를_다_들고_브로커가_알려_준_주소를_적는다']),
 ('kafka 시작한 클라이언트를 안 적어 둔다', KI, '            made.append(client)                     # 시작이 실패해도', '            pass                     # 시작이 실패해도', ['tests/infrastructure/test_kafka_inspector.py::test_kafka_둘_다_실패하면_원과_프록시_오류를_다_들고_브로커가_알려_준_주소를_적는다']),
 ('kafka 읽은 경로를 source에 안 남긴다', KI, '            update = {"source": result.source + self._route.mark(proxy)}\n', '            update = {"source": result.source}\n', ['tests/infrastructure/test_kafka_inspector.py::test_kafka_원_부트스트랩에_TCP로_붙으면_원으로_읽고_시험은_어댑터마다_한_번이며_source에_경로가_남는다', 'tests/infrastructure/test_kafka_inspector.py::test_kafka_원_부트스트랩에_TCP로_못_붙으면_프록시로_읽고_고정해_다음엔_원을_다시_안_친다']),
 ('kafka group_offsets가 경로를 안 탄다', KI, '        return await self._go(lambda: self._group_offsets(group))\n', '        return await self._group_offsets(group)\n', ['tests/infrastructure/test_kafka_inspector.py::test_kafka_포트의_읽기는_전부_지금_경로의_브로커로_간다']),
 ('kafka list_topics가 경로를 안 탄다', KI, '        return await self._go(self._list_topics)\n', '        return await self._list_topics()\n', ['tests/infrastructure/test_kafka_inspector.py::test_kafka_포트의_읽기는_전부_지금_경로의_브로커로_간다']),
 ('kafka tail이 경로를 안 탄다', KI, '            return self._go(lambda: self._tail(topic, limit=limit))\n', '            return self._tail(topic, limit=limit)\n', ['tests/infrastructure/test_kafka_inspector.py::test_kafka_포트의_읽기는_전부_지금_경로의_브로커로_간다']),
 ('kafka message_at이 경로를 안 탄다', KI, '        return await self._go(lambda: self._message_at(topic, partition, offset))\n', '        return await self._message_at(topic, partition, offset)\n', ['tests/infrastructure/test_kafka_inspector.py::test_kafka_포트의_읽기는_전부_지금_경로의_브로커로_간다']),
 ('kafka count_type이 경로를 안 탄다', KI, '        return await self._go(lambda: self._count_type(topic, field=field, values=values, max_messages=max_messages, max_seconds=max_seconds,\n                                                       sample_ages=sample_ages, sample_messages=sample_messages, sample_seconds=sample_seconds))\n', '        return await self._count_type(topic, field=field, values=values, max_messages=max_messages, max_seconds=max_seconds,\n                                      sample_ages=sample_ages, sample_messages=sample_messages, sample_seconds=sample_seconds)\n', ['tests/infrastructure/test_kafka_inspector.py::test_kafka_포트의_읽기는_전부_지금_경로의_브로커로_간다']),
 ('kafka offsets가 경로를 안 탄다', KI, '        return await self._go(lambda: self._offsets(topic))\n', '        return await self._offsets(topic)\n', ['tests/infrastructure/test_kafka_inspector.py::test_kafka_포트의_읽기는_전부_지금_경로의_브로커로_간다']),
 ('kafka 예비 부트스트랩의 빈 문자열을 남긴다', SS, '        kept = [entry for entry in v if not (isinstance(entry, str) and not entry.strip())]\n', '        kept = list(v)\n', ['tests/config/test_schema_site.py::test_kafka의_proxy_bootstrap_server는_선택이고_빈_리스트는_프록시_없음이며_항목은_host_port다']),
 ('kafka 예비 부트스트랩의 형식을 안 본다', SS, '            if isinstance(entry, str) and ":" not in entry:\n                raise ValueError(f"proxy_bootstrap_server는', '            if False:\n                raise ValueError(f"proxy_bootstrap_server는', ['tests/config/test_schema_site.py::test_kafka의_proxy_bootstrap_server는_선택이고_빈_리스트는_프록시_없음이며_항목은_host_port다']),
 ('factory가 kafka에 사이트·스위치를 안 넘긴다', FCT, 'kafka=RealKafkaInspector(infra.kafka.consumer, clock=clock, site=where, fallback=on, limits=limits)', 'kafka=RealKafkaInspector(infra.kafka.consumer, clock=clock, limits=limits)', ['tests/infrastructure/test_factory.py::test_Kafka_실구현에도_사이트와_스위치가_넘어간다']),
]
# ── 12a-R3-5z ㉙ — 채움값 입력 탓 다시 묻기: Walk.fill(멈춘 클래스의 채움 사실), 최상위가 멈춘 홉 후보(그 클래스의 서비스)면 verify 문제 ──
CASES += [
 ('걷기가 채움 사실을 따로 안 담는다', WK, '                fill = source\n', '', ['tests/application/test_walk.py::test_병합_뒤_채움값이_이어_온_나쁜_단일값과_같으면_그_병합_키를_입력_필드까지_잇고_입력에서_단일값이면_멈춤_줄에_적는다']),
 ('걷기가 채움 사실을 Walk에 안 넘긴다', WK, 'notes=notes, facts=facts, fill=fill)}', 'notes=notes, facts=facts)}', ['tests/application/test_walk.py::test_병합_뒤_채움값이_이어_온_나쁜_단일값과_같으면_그_병합_키를_입력_필드까지_잇고_입력에서_단일값이면_멈춤_줄에_적는다']),
 ('채움값의 서비스 탓을 안 묻는다', ND, '            problems += fill_blame_problems(verdict, walk=state.walk, components=deps.components)\n', '', ['tests/application/test_verdict.py::test_verify는_채움값의_서비스_탓이면_한_번_되묻고_입력_쪽으로_고친_답은_지나고_두_번째도_같으면_low로_강등한다']),
 ('채움 사실이 없어도 서비스 탓을 묻는다', ND, '    if walk is None or not walk.fill or verdict.root_cause is None', '    if walk is None or verdict.root_cause is None', ['tests/application/test_verdict.py::test_채움_사실이_선_걷기에서_최상위가_멈춘_클래스의_서비스면_문제_하나']),
 ('external도 채움값 서비스 탓으로 묻는다', ND, '("external", "not_a_defect", "inconclusive", "degraded"):\n        return []\n    stop = next(', '("not_a_defect", "inconclusive", "degraded"):\n        return []\n    stop = next(', ['tests/application/test_verdict.py::test_채움_사실이_선_걷기에서_최상위가_멈춘_클래스의_서비스면_문제_하나']),
 ('inconclusive도 채움값 서비스 탓으로 묻는다', ND, '("external", "not_a_defect", "inconclusive", "degraded"):\n        return []\n    stop = next(', '("external", "not_a_defect", "degraded"):\n        return []\n    stop = next(', ['tests/application/test_verdict.py::test_채움_사실이_선_걷기에서_최상위가_멈춘_클래스의_서비스면_문제_하나']),
 ('degraded도 채움값 서비스 탓으로 묻는다', ND, '("external", "not_a_defect", "inconclusive", "degraded"):\n        return []\n    stop = next(', '("external", "not_a_defect", "inconclusive"):\n        return []\n    stop = next(', ['tests/application/test_verdict.py::test_채움_사실이_선_걷기에서_최상위가_멈춘_클래스의_서비스면_문제_하나']),
 ('입력을 낸 쪽 서비스도 채움값 탓으로 묻는다', ND, '    if component not in components or component not in stop.candidates:\n', '    if component not in components:\n', ['tests/application/test_verdict.py::test_채움_사실이_선_걷기에서_최상위가_멈춘_클래스의_서비스면_문제_하나']),
 ('채움값 문제에 채움 사실 대신 멈춤 글을 적는다', ND, '그 클래스의 채움값은 입력 필드에서 왔다: {walk.fill}.', '그 클래스의 채움값은 입력 필드에서 왔다: {walk.stopped}.', ['tests/application/test_verdict.py::test_채움_사실이_선_걷기에서_최상위가_멈춘_클래스의_서비스면_문제_하나']),
 ('채움값 문제에 멈춘 클래스 대신 키를 적는다', ND, '걷기가 멈춘 클래스 {stop.writer or stop.key}의 서비스다', '걷기가 멈춘 클래스 {stop.key}의 서비스다', ['tests/application/test_verdict.py::test_채움_사실이_선_걷기에서_최상위가_멈춘_클래스의_서비스면_문제_하나']),
]
# ── 메일 ① — 본문 한도 config(기본 300000), 넘으면 마지막 </tr> 직후에서 자르고 열린 태그를 닫고 보이는 안내 행; 리포트 WRAP은 바깥 표에 한 번, 칸 위 정렬은 행의 valign ──
MAG = ROOT / "src/infrastructure/mail_agent.py"
RHT = ROOT / "src/presentation/report_html.py"
SMAIL = ROOT / "src/config/schema_mail.py"
CASES += [
 ('메일 본문 한도를 config에서 안 읽는다', MAG, 'cut_body(as_html(_CONTROL.sub("", body)), cfg.max_body_chars)', 'cut_body(as_html(_CONTROL.sub("", body)), 100_000)', ['tests/infrastructure/test_mail_agent.py::test_한도_안의_리포트_본문은_안_잘린다', 'tests/infrastructure/test_mail_agent.py::test_한도를_넘은_리포트_본문은_마지막_행_끝에서_잘리고_열린_태그를_닫고_안내가_보이는_행으로_붙는다']),
 ('메일 본문을 행 끝이 아니라 글자 자리에서 자른다', MAG, '    ends = [m.end() for m in _ROW_END.finditer(body, 0, max(0, limit - _RESERVE))]\n', '    ends = []\n', ['tests/infrastructure/test_mail_agent.py::test_한도를_넘은_리포트_본문은_마지막_행_끝에서_잘리고_열린_태그를_닫고_안내가_보이는_행으로_붙는다']),
 ('잘린 메일 본문의 열린 태그를 안 닫는다', MAG, '        out = kept + note + "".join(f"</{name}>" for name, _ in reversed(stack))\n', '        out = kept + note\n', ['tests/infrastructure/test_mail_agent.py::test_한도를_넘은_리포트_본문은_마지막_행_끝에서_잘리고_열린_태그를_닫고_안내가_보이는_행으로_붙는다']),
 ('메일 잘림 안내를 보이는 행 대신 주석으로 붙인다', MAG, '            note = _CUT_ROW.format(cols=cols, text=text)\n', '            note = f"<!-- {text} -->"\n', ['tests/infrastructure/test_mail_agent.py::test_한도를_넘은_리포트_본문은_마지막_행_끝에서_잘리고_열린_태그를_닫고_안내가_보이는_행으로_붙는다']),
 ('메일 잘림 안내 행의 칸 수를 안 맞춘다', MAG, '            cols = next((s[1] for s in reversed(stack) if s[0] == "table"), 0) or 1\n', '            cols = 1\n', ['tests/infrastructure/test_mail_agent.py::test_한도를_넘은_리포트_본문은_마지막_행_끝에서_잘리고_열린_태그를_닫고_안내가_보이는_행으로_붙는다']),
 ('메일 본문 표의 칸 수를 안 센다', MAG, '                row[1] += 1\n', '                pass\n', ['tests/infrastructure/test_mail_agent.py::test_한도를_넘은_리포트_본문은_마지막_행_끝에서_잘리고_열린_태그를_닫고_안내가_보이는_행으로_붙는다']),
 ('표 행이 없는 메일 본문은 안 자른다', MAG, '    return _PARTIAL.sub("", body[:limit]) + "\\n\\n…(본문이 너무 길어 잘렸다)"\n', '    return body\n', ['tests/infrastructure/test_mail_agent.py::test_표_행이_없는_본문은_전처럼_글자_자리에서_잘린다']),
 ('메일 본문 한도 기본값이 옛 100000자다', SMAIL, '    max_body_chars: int = 300_000\n', '    max_body_chars: int = 100_000\n', ['tests/infrastructure/test_mail_agent.py::test_본문_한도는_config에_있고_기본_300000자다', 'tests/infrastructure/test_mail_agent.py::test_한도_안의_리포트_본문은_안_잘린다']),
 ('메일 본문 한도가 0이어도 받는다', SMAIL, '        if v <= 0:\n            raise ValueError(f"max_body_chars는 양수다', '        if False:\n            raise ValueError(f"max_body_chars는 양수다', ['tests/infrastructure/test_mail_agent.py::test_본문_한도는_config에_있고_기본_300000자다']),
 ('리포트 칸마다 줄바꿈 규칙을 다시 붙인다', RHT, '            f\'color:{color};{weight}">{inner}{hint}</td>\')', '            f\'color:{color};{weight}{WRAP}">{inner}{hint}</td>\')', ['tests/presentation/test_report_html.py::test_줄바꿈_규칙은_바깥_720px_표에_한_번만_붙는다']),
 ('리포트 바깥 표에 줄바꿈 규칙을 안 둔다', RHT, 'font-family:{FONT};color:{INK};background:{PAGE};{WRAP}">\'', 'font-family:{FONT};color:{INK};background:{PAGE};">\'', ['tests/presentation/test_report_html.py::test_칸에_한국어_줄바꿈_규칙이_붙는다', 'tests/presentation/test_report_html.py::test_줄바꿈_규칙은_바깥_720px_표에_한_번만_붙는다']),
 ('리포트 칸에 vertical-align:top을 다시 붙인다', RHT, '            f\'color:{color};{weight}">{inner}{hint}</td>\')', '            f\'color:{color};{weight}vertical-align:top;">{inner}{hint}</td>\')', ['tests/presentation/test_report_html.py::test_칸의_위_정렬은_행의_valign으로_주고_칸의_padding_border_color는_그대로다']),
 ('리포트 표 행에 valign을 안 준다', RHT, '        body.append(\'<tr valign="top">\' + "".join(', '        body.append(\'<tr>\' + "".join(', ['tests/presentation/test_report_html.py::test_칸의_위_정렬은_행의_valign으로_주고_칸의_padding_border_color는_그대로다']),
 ('리포트 타일 줄에 valign을 안 준다', RHT, '"".join(f\'<tr valign="top">{row}</tr>\' for row in rows)', '"".join(f\'<tr>{row}</tr>\' for row in rows)', ['tests/presentation/test_report_html.py::test_칸의_위_정렬은_행의_valign으로_주고_칸의_padding_border_color는_그대로다']),
 ('리포트 칸 안 목록 줄에 valign을 안 준다', RHT, '            f\'<tr valign="top"><td width="11" \'', '            f\'<tr><td width="11" \'', ['tests/presentation/test_report_html.py::test_칸의_위_정렬은_행의_valign으로_주고_칸의_padding_border_color는_그대로다']),
 ('리포트 글머리 줄에 valign을 안 준다', RHT, '        f\'<tr valign="top"><td width="12" style=', '        f\'<tr><td width="12" style=', ['tests/presentation/test_report_html.py::test_칸의_위_정렬은_행의_valign으로_주고_칸의_padding_border_color는_그대로다']),
 ('리포트 칸의 padding을 뺀다', RHT, 'return (f\'<td align="{cell.align}" style="padding:9px 10px;{border}\'', 'return (f\'<td align="{cell.align}" style="{border}\'', ['tests/presentation/test_report_html.py::test_칸의_위_정렬은_행의_valign으로_주고_칸의_padding_border_color는_그대로다']),
]
# ── 12a-R3-5z ㉚ — 프록시 예비 접속 5: 원이 아직 답한 적 없을 때의 무응답(읽기 시간 초과·연결 닫힘)도 원 실패, 한 번 답한 뒤는 그대로, 대상의 답은 그대로 ──
CASES += [
 ('원이 답한 적 없는 무응답을 대체하지 않는다', FB, '            if not self.armed or not (dead or (silent and not self.answered)):\n', '            if not self.armed or not dead:\n', ['tests/infrastructure/test_fallback.py::test_원이_아직_답한_적이_없으면_무응답도_원_실패로_보고_고정해_프록시로_한_번_더', 'tests/infrastructure/test_redis_reader.py::test_redis_원이_붙고_첫_명령에_답이_없으면_프록시로_읽고_고정한다', 'tests/infrastructure/test_mongo_reader.py::test_mongo_고른_서버가_첫_질의에_답이_없으면_프록시로_읽고_고정한다', 'tests/infrastructure/test_rest_prober.py::test_rest_원이_첫_요청에_답이_없으면_프록시_접두어로_부르고_고정한다']),
 ('원이 답한 뒤의 무응답도 대체한다', FB, '(dead or (silent and not self.answered))', '(dead or silent)', ['tests/infrastructure/test_fallback.py::test_원이_한_번_답한_뒤의_무응답은_대체하지_않고_오류로_답한_것도_답이다', 'tests/infrastructure/test_redis_reader.py::test_redis_원이_한_번_답한_뒤의_읽기_시간_초과는_대체하지_않는다', 'tests/infrastructure/test_mongo_reader.py::test_mongo_원이_한_번_답한_뒤의_시간_초과는_대체하지_않는다', 'tests/infrastructure/test_rest_prober.py::test_rest_원이_한_번_답한_뒤의_읽기_타임아웃은_대체하지_않고_접속_단계_실패는_대체한다']),
 ('원이 읽기에 성공해도 답했다고 기억하지 않는다', FB, '        self.answered = True\n        return got, False\n', '        return got, False\n', ['tests/infrastructure/test_fallback.py::test_원이_한_번_답한_뒤의_무응답은_대체하지_않고_오류로_답한_것도_답이다', 'tests/infrastructure/test_redis_reader.py::test_redis_원이_한_번_답한_뒤의_읽기_시간_초과는_대체하지_않는다', 'tests/infrastructure/test_mongo_reader.py::test_mongo_원이_한_번_답한_뒤의_시간_초과는_대체하지_않는다', 'tests/infrastructure/test_rest_prober.py::test_rest_원이_한_번_답한_뒤의_읽기_타임아웃은_대체하지_않고_접속_단계_실패는_대체한다']),
 ('오류로 답한 것은 답으로 안 친다', FB, '                self.answered = True                    # 오류로라도 대상이 답했다(인증·권한·4xx 같은 것)\n', '                pass\n', ['tests/infrastructure/test_fallback.py::test_원이_한_번_답한_뒤의_무응답은_대체하지_않고_오류로_답한_것도_답이다']),
 ('무응답 판정 없이 모든 실패를 무응답으로 본다', FB, '            silent = no_answer is not None and no_answer(exc)\n', '            silent = True\n', ['tests/infrastructure/test_fallback.py::test_둘_다_실패하면_두_오류를_다_든_실패이고_답한_실패는_대체하지_않는다', 'tests/infrastructure/test_fallback.py::test_무응답도_프록시가_없거나_스위치가_꺼지면_지금과_같고_판정을_안_주면_접속_단계만_본다']),
 ('redis 무응답 판정을 경로에 안 넘긴다', RR, 'no_answer=no_answer)', 'no_answer=None)', ['tests/infrastructure/test_redis_reader.py::test_redis_원이_붙고_첫_명령에_답이_없으면_프록시로_읽고_고정한다']),
 ('redis 인증 실패를 무응답으로 본다', RR, '    if isinstance(exc, (rx.AuthenticationError, getattr(rx, "AuthorizationError", rx.AuthenticationError), rx.BusyLoadingError)):\n        return False\n    if isinstance(exc, rx.ConnectionError) and "max', '    if isinstance(exc, rx.ConnectionError) and "max', ['tests/infrastructure/test_redis_reader.py::test_redis_무응답_판정은_붙은_뒤_답이_없는_것까지이고_대상의_답은_아니다', 'tests/infrastructure/test_redis_reader.py::test_redis_둘_다_실패하면_두_오류를_다_든_실패이고_대상이_답한_실패는_대체하지_않는다']),
 ('redis 연결 수 초과를 무응답으로 본다', RR, '    if isinstance(exc, rx.ConnectionError) and "max number of clients" in str(exc):\n        return False\n', '', ['tests/infrastructure/test_redis_reader.py::test_redis_무응답_판정은_붙은_뒤_답이_없는_것까지이고_대상의_답은_아니다', 'tests/infrastructure/test_redis_reader.py::test_redis_둘_다_실패하면_두_오류를_다_든_실패이고_대상이_답한_실패는_대체하지_않는다']),
 ('redis 읽기 시간 초과를 무응답으로 안 본다', RR, '    return isinstance(exc, (rx.ConnectionError, rx.TimeoutError))\n', '    return isinstance(exc, rx.ConnectionError)\n', ['tests/infrastructure/test_redis_reader.py::test_redis_무응답_판정은_붙은_뒤_답이_없는_것까지이고_대상의_답은_아니다', 'tests/infrastructure/test_redis_reader.py::test_redis_원이_붙고_첫_명령에_답이_없으면_프록시로_읽고_고정한다']),
 ('redis 연결 닫힘을 무응답으로 안 본다', RR, '    return isinstance(exc, (rx.ConnectionError, rx.TimeoutError))\n', '    return isinstance(exc, rx.TimeoutError)\n', ['tests/infrastructure/test_redis_reader.py::test_redis_무응답_판정은_붙은_뒤_답이_없는_것까지이고_대상의_답은_아니다', 'tests/infrastructure/test_redis_reader.py::test_redis_원이_붙고_첫_명령에_답이_없으면_프록시로_읽고_고정한다']),
 ('mongo 무응답 판정을 경로에 안 넘긴다', MGR, 'connect_failure=connect_failure, no_answer=no_answer)', 'connect_failure=connect_failure)', ['tests/infrastructure/test_mongo_reader.py::test_mongo_고른_서버가_첫_질의에_답이_없으면_프록시로_읽고_고정한다']),
 ('mongo 주 서버 아님을 무응답으로 본다', MGR, '    return isinstance(exc, AutoReconnect) and not isinstance(exc, NotPrimaryError)\n', '    return isinstance(exc, AutoReconnect)\n', ['tests/infrastructure/test_mongo_reader.py::test_mongo_무응답_판정은_답이_없는_것까지이고_대상의_답은_아니다']),
 ('mongo 연결 풀 시간 초과도 무응답으로 본다', MGR, '    return isinstance(exc, AutoReconnect) and not isinstance(exc, NotPrimaryError)\n', '    return isinstance(exc, __import__("pymongo").errors.ConnectionFailure) and not isinstance(exc, NotPrimaryError)\n', ['tests/infrastructure/test_mongo_reader.py::test_mongo_무응답_판정은_답이_없는_것까지이고_대상의_답은_아니다']),
 ('rest 무응답 판정을 경로에 안 넘긴다', RPB, 'connect_failure=connect_failure, no_answer=no_answer)', 'connect_failure=connect_failure)', ['tests/infrastructure/test_rest_prober.py::test_rest_원이_첫_요청에_답이_없으면_프록시_접두어로_부르고_고정한다']),
 ('rest 응답이 깨진 것도 무응답으로 본다', RPB, '        return "without sending a response" in str(exc)\n', '        return True\n', ['tests/infrastructure/test_rest_prober.py::test_rest_무응답_판정은_답이_없는_것까지이고_대상이_무언가_보낸_것은_아니다', 'tests/infrastructure/test_rest_prober.py::test_rest_둘_다_실패하면_두_오류를_다_든_실패이고_대상이_답한_실패는_대체하지_않는다']),
 ('rest 읽기 타임아웃을 무응답으로 안 본다', RPB, 'httpx.ConnectTimeout, httpx.ReadTimeout, httpx.WriteTimeout,', 'httpx.ConnectTimeout, httpx.WriteTimeout,', ['tests/infrastructure/test_rest_prober.py::test_rest_무응답_판정은_답이_없는_것까지이고_대상이_무언가_보낸_것은_아니다', 'tests/infrastructure/test_rest_prober.py::test_rest_원이_첫_요청에_답이_없으면_프록시_접두어로_부르고_고정한다']),
 ('rest 프록시 오류도 무응답으로 본다', RPB, '    return isinstance(exc, (httpx.ConnectError, httpx.ConnectTimeout, httpx.ReadTimeout, httpx.WriteTimeout, httpx.ReadError, httpx.WriteError))\n', '    return isinstance(exc, httpx.TransportError)\n', ['tests/infrastructure/test_rest_prober.py::test_rest_무응답_판정은_답이_없는_것까지이고_대상이_무언가_보낸_것은_아니다']),
]
# ── 12a-R3-5z ㉛ — 프록시 예비 접속 6: Kafka 원 부트스트랩이 TCP는 받는데 메타데이터에 답이 없으면(3초 상한, 주소마다 동시에) 원 실패, 주소마다 멈춘 단계 ──
CASES += [
 ('kafka TCP가 열린 원 주소에 메타데이터를 안 묻는다', KI, '                await asyncio.wait_for(self._asker(host, int(port)), ORIGIN_CONNECT_S)\n', '                pass\n', ['tests/infrastructure/test_kafka_inspector.py::test_kafka_원이_TCP는_받는데_메타데이터에_답하지_않으면_짧게_재고_프록시로_읽고_고정한다', 'tests/infrastructure/test_kafka_inspector.py::test_kafka_원이_답하지_않고_프록시도_실패하면_주소마다_멈춘_단계를_적는다']),
 ('kafka 원 메타데이터 시험에 상한을 안 건다', KI, 'await asyncio.wait_for(self._asker(host, int(port)), ORIGIN_CONNECT_S)', 'await self._asker(host, int(port))', ['tests/infrastructure/test_kafka_inspector.py::test_kafka_원이_TCP는_받는데_메타데이터에_답하지_않으면_짧게_재고_프록시로_읽고_고정한다']),
 ('kafka 메타데이터에 답이 없어도 원으로 본다', KI, '                return "meta", f"{entry} TCP는', '                return "", f"{entry} TCP는', ['tests/infrastructure/test_kafka_inspector.py::test_kafka_원이_TCP는_받는데_메타데이터에_답하지_않으면_짧게_재고_프록시로_읽고_고정한다', 'tests/infrastructure/test_kafka_inspector.py::test_kafka_원이_답하지_않고_프록시도_실패하면_주소마다_멈춘_단계를_적는다']),
 ('kafka 원 실패 글에 멈춘 단계를 안 가른다', KI, '"부트스트랩 주소에 TCP로 못 붙는다" if all(stage == "tcp" for stage, _ in checked) else "부트스트랩 주소가 답하지 않는다"', '"부트스트랩 주소에 TCP로 못 붙는다"', ['tests/infrastructure/test_kafka_inspector.py::test_kafka_원이_답하지_않고_프록시도_실패하면_주소마다_멈춘_단계를_적는다']),
 ('kafka TCP가 막힌 원 주소에도 메타데이터를 묻는다', KI, '                return "tcp", f"{entry} {type(exc).__name__}" + (f": {exc}" if str(exc) else "")\n', '                pass\n', ['tests/infrastructure/test_kafka_inspector.py::test_kafka_원_메타데이터_시험은_TCP가_열린_주소마다_동시에이고_하나라도_답하면_원이며_어댑터마다_한_번이다']),
 ('kafka 원 주소 전부가 답해야 원으로 본다', KI, '        if any(stage == "" for stage, _ in checked):\n', '        if all(stage == "" for stage, _ in checked):\n', ['tests/infrastructure/test_kafka_inspector.py::test_kafka_원_메타데이터_시험은_TCP가_열린_주소마다_동시에이고_하나라도_답하면_원이며_어댑터마다_한_번이다']),
 ('kafka 메타데이터 시험의 요청 타임아웃을 기본값으로 둔다', KI, '    client = AIOKafkaClient(bootstrap_servers=[f"{host}:{port}"], request_timeout_ms=int(ORIGIN_CONNECT_S * 1000))\n', '    client = AIOKafkaClient(bootstrap_servers=[f"{host}:{port}"])\n', ['tests/infrastructure/test_kafka_inspector.py::test_kafka_원_메타데이터_시험은_그_주소_하나로_짧은_요청_타임아웃이고_실패해도_닫는다']),
 ('kafka 메타데이터 시험이 실패하면 클라이언트를 안 닫는다', KI, '    try:\n        await client.bootstrap()\n    finally:\n        await client.close()\n', '    await client.bootstrap()\n    await client.close()\n', ['tests/infrastructure/test_kafka_inspector.py::test_kafka_원_메타데이터_시험은_그_주소_하나로_짧은_요청_타임아웃이고_실패해도_닫는다']),
]
# ── 메일 ② — 제목 날짜는 기준일 다음 평일인 발송일(시나리오 exclude_weekdays, 시계 아님); 파일 이름·장부 키는 기준일 그대로 ──
RWIN = ROOT / "src/report/window.py"
RPUB = ROOT / "src/report/publish.py"
CASES += [
 ('제목에 기준일을 넣는다', RPUB, '    sent = next_business_day(day, excluded=scenario.window.excluded())\n', '    sent = day\n', ['tests/report/test_publish.py::test_제목의_날짜는_기준일이_아니라_그_다음_평일인_발송일이다', 'tests/report/test_publish.py::test_발송일은_기준일_다음_평일이다_화는_수_금은_월', 'tests/test_cli.py::test_report_run의_제목에_발송일이_들어가고_파일_이름은_기준일이다', 'tests/presentation/api/test_notify.py::test_실패하면_notify_to에게만_한_통']),
 ('발송일이 시나리오가 빼는 요일을 안 본다', RPUB, 'excluded=scenario.window.excluded())', 'excluded=frozenset({5, 6}))', ['tests/report/test_publish.py::test_발송일은_시나리오가_빼는_요일을_건너뛰고_돌린_날로_세지_않는다']),
 ('발송일을 하루 뒤로만 센다', RWIN, '            return cursor\n        cursor += _DAY\n', '            return day + _DAY\n        cursor += _DAY\n', ['tests/report/test_window.py::test_다음_평일', 'tests/report/test_publish.py::test_발송일은_기준일_다음_평일이다_화는_수_금은_월']),
 ('다음 평일이 그 날 자신을 센다', RWIN, '    cursor = day + _DAY\n    for _ in range(7):', '    cursor = day\n    for _ in range(7):', ['tests/report/test_window.py::test_다음_평일', 'tests/report/test_window.py::test_다음_평일은_빼는_요일을_따른다']),
 ('파일 이름에 발송일을 넣는다', RPUB, '    return report_path(directory, scenario_name, window.yesterday)\n', '    return report_path(directory, scenario_name, next_business_day(window.yesterday, excluded={5, 6}))\n', ['tests/report/test_publish.py::test_발행은_제목에_발송일_파일_이름에_기준일', 'tests/test_cli.py::test_report_run의_제목에_발송일이_들어가고_파일_이름은_기준일이다']),
]
# ── 12a-R3-5z ㉜ — 걷기 시간 상한은 안전장치(120초 = 읽기 15 × 8초): 걷기는 깊이·읽기 수(4·15)로 멈추고, 넘으면 지금처럼 N초 상한을 사실로 (실접속 판 #41 2-a) ──
CASES += [
 ('걷기 시간 상한을 30초로 둔다', WK, 'MAX_SECONDS = 120.0\n', 'MAX_SECONDS = 30.0\n', ['tests/application/test_walk.py::test_걷기는_깊이와_읽기_수로_멈추고_시간_상한은_읽기_15건_x_8초의_안전장치다']),
 ('걷기 시간 상한을 읽기 15 × 8초보다 짧게 둔다', WK, 'MAX_SECONDS = 120.0\n', 'MAX_SECONDS = 119.0\n', ['tests/application/test_walk.py::test_걷기는_깊이와_읽기_수로_멈추고_시간_상한은_읽기_15건_x_8초의_안전장치다']),
 ('시간 상한의 멈춤 글에 상한 초를 안 적는다', WK, '            return f"{MAX_SECONDS:.0f}초 상한 — {writer}의 {label}부터는 리드가"\n', '            return f"시간 상한 — {writer}의 {label}부터는 리드가"\n', ['tests/application/test_walk.py::test_걷기는_깊이와_읽기_수로_멈추고_시간_상한은_읽기_15건_x_8초의_안전장치다', 'tests/application/test_walk.py::test_걷기의_상한은_깊이_읽기_시간이고_상한에서_멈추면_다음_홉은_그_자리의_resources다', 'tests/application/test_walk.py::test_시간_상한은_메시지_읽기에_쓴_시간을_빼고_잰다']),
]
# ── 메일 ③ — 발송 API를 A2A로: 무엇이 나가는가(세미콜론·JSON·HTML·헤더 자리), 마지막 상태로만 판정, 안 나간 것과 모르는 것을 가른다, 다시 안 보낸다 ──
RDIAG = ROOT / "src/presentation/api/routes_diag.py"
CASES += [
 ('메일 수신자를 쉼표로 잇는다', MAG, '";".join(cfg.recipients)', '",".join(cfg.recipients)', ['tests/infrastructure/test_mail_agent.py::test_text는_JSON_한_덩어리이고_수신자는_공백_없는_세미콜론이다', 'tests/infrastructure/test_mail_agent.py::test_특수문자_본문이_글자_그대로_닿는다']),
 ('메일 수신자 사이에 공백을 넣는다', MAG, '";".join(cfg.recipients)', '"; ".join(cfg.recipients)', ['tests/infrastructure/test_mail_agent.py::test_text는_JSON_한_덩어리이고_수신자는_공백_없는_세미콜론이다']),
 ('메일 text를 ASCII로 이스케이프하지 않는다', MAG, 'cfg.max_body_chars)})\n', 'cfg.max_body_chars)}, ensure_ascii=False)\n', ['tests/infrastructure/test_mail_agent.py::test_text는_ASCII뿐이다']),
 ('메일 제목을 한 줄로 안 편다', MAG, '"subject": " ".join(subject.split())', '"subject": subject', ['tests/infrastructure/test_mail_agent.py::test_제목은_한_줄이고_콜론은_그대로다']),
 ('평문 메일 본문을 escape하지 않는다', MAG, '_NEWLINE.sub("<br>", escape(body))', '_NEWLINE.sub("<br>", body)', ['tests/infrastructure/test_mail_agent.py::test_평문_본문은_escape하고_줄바꿈을_br로_바꾼다']),
 ('평문 메일 본문의 줄바꿈을 그대로 둔다', MAG, '_NEWLINE.sub("<br>", escape(body))', 'escape(body)', ['tests/infrastructure/test_mail_agent.py::test_평문_본문은_escape하고_줄바꿈을_br로_바꾼다']),
 ('HTML 메일 본문까지 escape한다', MAG, '    if body.lstrip().startswith("<"):\n', '    if False:\n', ['tests/infrastructure/test_mail_agent.py::test_HTML_본문은_그대로_나간다']),
 ('앞에 공백이 있는 HTML 본문을 평문으로 본다', MAG, 'body.lstrip().startswith("<")', 'body.startswith("<")', ['tests/infrastructure/test_mail_agent.py::test_HTML_본문은_그대로_나간다']),
 ('메일 본문의 제어문자를 안 뺀다', MAG, 'as_html(_CONTROL.sub("", body))', 'as_html(body)', ['tests/infrastructure/test_mail_agent.py::test_제어문자를_뺀다']),
 ('글자 자리에서 자른 메일 본문이 태그 중간에서 끝난다', MAG, '_PARTIAL.sub("", body[:limit])', 'body[:limit]', ['tests/infrastructure/test_mail_agent.py::test_글자_자리에서_자를_때_태그나_엔티티_중간이면_그_앞에서_자른다']),
 ('메일 요청이 옛 A2A 메서드 이름을 쓴다', MAG, '"method": "SendStreamingMessage",\n            "params"', '"method": "message/stream",\n            "params"', ['tests/infrastructure/test_mail_agent.py::test_요청은_A2A_SendStreamingMessage다']),
 ('메일 요청에 A2A-Version을 안 싣는다', MAG, '"A2A-Version": "1.0", **cfg', '**cfg', ['tests/infrastructure/test_mail_agent.py::test_요청은_A2A_SendStreamingMessage다']),
 ('메일 요청의 uuid가 늘 같다', MAG, 'context_id=str(uuid4()), message_id=str(uuid4())', 'context_id="c", message_id="m"', ['tests/infrastructure/test_mail_agent.py::test_contextId와_messageId는_보낼_때마다_새_uuid다']),
 ('메일 요청의 contextId와 messageId가 같다', MAG, 'context_id=str(uuid4()), message_id=str(uuid4())', 'context_id=(one := str(uuid4())), message_id=one', ['tests/infrastructure/test_mail_agent.py::test_contextId와_messageId는_보낼_때마다_새_uuid다']),
 ('메일을 한 번 더 보낸다', MAG, '                await self._talk(subject, body, trip)\n', '                await self._talk(subject, body, trip)\n                await self._talk(subject, body, trip)\n', ['tests/infrastructure/test_mail_agent.py::test_contextId와_messageId는_보낼_때마다_새_uuid다', 'tests/infrastructure/test_mail_agent.py::test_504는_나갔을_수_있다고_한다']),
 ('메일이 env 프록시 방침을 안 따른다', MAG, 'trust_env=self._cfg.trust_env_proxy', 'trust_env=True', ['tests/infrastructure/test_mail_agent.py::test_trust_env_proxy가_이_커넥션의_프록시를_정한다']),
 ('메일 상한을 읽기 한 번마다로 잰다', MAG, 'asyncio.timeout(self._cfg.timeout_s)', 'asyncio.timeout(None)', ['tests/infrastructure/test_mail_agent.py::test_timeout_s는_전체_상한이다']),
 ('메일 답의 줄을 U+2028에서도 가른다', MAG, '(tail + chunk).split(b"\\n")', '(tail + chunk).replace(b"\\xe2\\x80\\xa8", b"\\n").split(b"\\n")', ['tests/infrastructure/test_mail_agent.py::test_줄이_조각나_오고_주석과_CRLF가_섞여도_읽는다']),
 ('메일 답의 조각난 줄을 안 잇는다', MAG, '(tail + chunk).split(b"\\n")', 'chunk.split(b"\\n")', ['tests/infrastructure/test_mail_agent.py::test_줄이_조각나_오고_주석과_CRLF가_섞여도_읽는다']),
 ('메일이 답을 하나라도 받으면 보낸 것으로 친다', MAG, '        if self.state == _COMPLETED:\n', '        if self.accepted:\n', ['tests/infrastructure/test_mail_agent.py::test_FAILED는_사유를_담고_나갔을_수_있다고_안_한다', 'tests/infrastructure/test_mail_agent.py::test_접수_뒤에_끊기면_나갔을_수_있다고_한다', 'tests/infrastructure/test_mail_agent.py::test_최종_상태_없이_끝나면_나갔을_수_있다고_한다']),
 ('완료를 본 뒤에 끊긴 메일을 실패로 본다', MAG, '        if self.state == _COMPLETED:\n', '        if self.state == _COMPLETED and not broke:\n', ['tests/infrastructure/test_mail_agent.py::test_완료를_본_뒤에_끊기면_sent다']),
 ('메일의 첫 상태를 마지막 상태로 친다', MAG, '        if _dig(status, "state"):\n', '        if _dig(status, "state") and self.state != _COMPLETED:\n', ['tests/infrastructure/test_mail_agent.py::test_마지막_상태가_완료가_아니면_sent가_아니다']),
 ('FAILED인 메일도 나갔을 수 있다고 한다', MAG, 'frozenset({"TASK_STATE_FAILED", "TASK_STATE_REJECTED"})', 'frozenset({"TASK_STATE_REJECTED"})', ['tests/infrastructure/test_mail_agent.py::test_FAILED는_사유를_담고_나갔을_수_있다고_안_한다']),
 ('REJECTED인 메일도 나갔을 수 있다고 한다', MAG, 'frozenset({"TASK_STATE_FAILED", "TASK_STATE_REJECTED"})', 'frozenset({"TASK_STATE_FAILED"})', ['tests/infrastructure/test_mail_agent.py::test_REJECTED도_안_나간_것이다']),
 ('취소된 메일을 안 나간 것으로 단정한다', MAG, 'frozenset({"TASK_STATE_FAILED", "TASK_STATE_REJECTED"})', 'frozenset({"TASK_STATE_FAILED", "TASK_STATE_REJECTED", "TASK_STATE_CANCELED"})', ['tests/infrastructure/test_mail_agent.py::test_최종_상태_없이_끝나면_나갔을_수_있다고_한다']),
 ('FAILED의 사유를 안 담는다', MAG, "(self.said or self.answer or '사유를 안 줬다')", "('사유를 안 줬다')", ['tests/infrastructure/test_mail_agent.py::test_FAILED는_사유를_담고_나갔을_수_있다고_안_한다', 'tests/infrastructure/test_mail_agent.py::test_FAILED의_사유가_답에_실려_와도_담는다']),
 ('메일 실패 사유가 여러 줄로 나온다', MAG, 'error=" ".join(problem.split()) if problem else None', 'error=problem', ['tests/infrastructure/test_mail_agent.py::test_사유는_한_줄이다']),
 ('연결 실패인 메일도 나갔을 수 있다고 한다', MAG, '        self.asked = False ', '        self.asked = True ', ['tests/infrastructure/test_mail_agent.py::test_연결_실패는_나갔을_수_있다고_안_한다', 'tests/infrastructure/test_mail_agent.py::test_TLS_악수에서_시간이_다_가면_안_나간_것이다', 'tests/infrastructure/test_mail_agent.py::test_trust_env_proxy가_이_커넥션의_프록시를_정한다']),
 ('응답 전에 끊긴 메일을 안 나간 것으로 단정한다', MAG, '    trip.asked = True\n', '', ['tests/infrastructure/test_mail_agent.py::test_응답_전에_끊겨도_나갔을_수_있다고_한다', 'tests/infrastructure/test_mail_agent.py::test_접수_뒤에_끊기면_나갔을_수_있다고_한다']),
 ('메일의 HTTP 4xx도 나갔을 수 있다고 한다', MAG, 'return (reason, False) if 300 <= self.http < 500 else _maybe(reason)', 'return _maybe(reason)', ['tests/infrastructure/test_mail_agent.py::test_401은_error이고_키를_안_담는다', 'tests/infrastructure/test_mail_agent.py::test_429는_다음_시각을_UTC로_담고_다시_안_보낸다']),
 ('메일의 HTTP 5xx를 안 나간 것으로 단정한다', MAG, '300 <= self.http < 500', '300 <= self.http < 600', ['tests/infrastructure/test_mail_agent.py::test_504는_나갔을_수_있다고_한다']),
 ('200이 아닌 2xx 메일을 안 나간 것으로 단정한다', MAG, '300 <= self.http < 500', '200 <= self.http < 500', ['tests/infrastructure/test_mail_agent.py::test_200이_아닌_2xx도_sent가_아니다']),
 ('메일의 HTTP 상태를 본문을 다 읽은 뒤에 적는다', MAG, '                trip.http = response.status_code\n', '', ['tests/infrastructure/test_mail_agent.py::test_4xx의_본문이_안_끝나도_상태_코드로_판정한다']),
 ('메일 429의 다음 시각을 안 담는다', MAG, 'when and f"다음 가능 시각 {when}"', 'None', ['tests/infrastructure/test_mail_agent.py::test_429는_다음_시각을_UTC로_담고_다시_안_보낸다', 'tests/infrastructure/test_mail_agent.py::test_429의_시각에_시간대가_없으면_UTC로_읽는다']),
 ('접수 전 JSON-RPC 오류도 나갔을 수 있다고 한다', MAG, 'return _maybe(reason) if self.accepted else (reason, False)', 'return _maybe(reason)', ['tests/infrastructure/test_mail_agent.py::test_접수_전_JSON_RPC_오류는_안_나간_것이다']),
 ('접수 뒤의 JSON-RPC 오류를 안 나간 것으로 단정한다', MAG, 'return _maybe(reason) if self.accepted else (reason, False)', 'return reason, False', ['tests/infrastructure/test_mail_agent.py::test_접수_뒤의_JSON_RPC_오류는_나갔을_수_있다고_한다']),
 ('SSE로 안 온 JSON-RPC 오류를 못 읽는다', MAG, '            self.take(_loads(self.rest)) ', '            pass ', ['tests/infrastructure/test_mail_agent.py::test_접수_전_JSON_RPC_오류는_안_나간_것이다']),
 ('긴 사유가 알림의 한 줄에서 붙임말을 밀어낸다', MAG, '_MAYBE_REASON_MAX = 240\n', '_MAYBE_REASON_MAX = 4000\n', ['tests/infrastructure/test_mail_agent.py::test_사유가_길어도_나갔을_수_있다가_알림의_한_줄_안에_남는다']),
 ('메일 답의 글을 결과에 안 남긴다', MAG, '"state": self.state, "answer": answer}', '"state": self.state}', ['tests/infrastructure/test_mail_agent.py::test_완료면_sent이고_답과_작업_번호를_남긴다']),
 ('메일 답의 뒤 조각이 앞 조각을 덮는다', MAG, '        self.answer += _text_of(', '        self.answer = _text_of(', ['tests/infrastructure/test_mail_agent.py::test_답이_여러_조각이면_이어_붙이고_길면_자른다', 'tests/infrastructure/test_mail_agent.py::test_완료면_sent이고_답과_작업_번호를_남긴다']),
 ('메일 미리보기에 pass_key가 보인다', MAG, '"x-generative-ai-client": "***", "x-openapi-token": "***"}', '"x-generative-ai-client": "***"}', ['tests/infrastructure/test_mail_agent.py::test_preview는_나갈_요청이고_키가_안_담긴다', 'tests/report/test_publish.py::test_dry_run_미리보기에_키가_없다']),
 ('메일 키 둘이 서로의 헤더로 간다(LLM 설정처럼)', SMAIL, '        return {"x-generative-ai-client": client,\n', '        client, token = token, client\n        return {"x-generative-ai-client": client,\n', ['tests/infrastructure/test_mail_agent.py::test_요청은_A2A_SendStreamingMessage다']),
 ('pass_key에 Bearer를 두 번 붙인다', SMAIL, 'token if token.startswith("Bearer ") else f"Bearer {token}"', 'f"Bearer {token}"', ['tests/infrastructure/test_mail_agent.py::test_pass_key에_Bearer가_이미_있으면_다시_안_붙인다', 'tests/config/test_schema_mail.py::test_Bearer가_든_pass_key는_받는다']),
 ('메일을 켰는데 키·발신자 주소가 비어도 받는다', SMAIL, '"agent_id", "client_key", "pass_key", "user_email")', '"agent_id")', ['tests/config/test_schema_mail.py::test_켰는데_반쯤_비면_거부한다']),
 ('헤더에 못 싣는 메일 키를 받는다', SMAIL, '        if not (value.isascii() and', '        if False and not (value.isascii() and', ['tests/config/test_schema_mail.py::test_헤더에_못_싣는_값은_기동에서_거부하고_값을_안_말한다']),
 ('net 진단이 메일의 프록시 방침을 안 말한다', RDIAG, 'app.mail.tls, app.mail.trust_env_proxy))', 'app.mail.tls, None))', ['tests/presentation/api/test_diag.py::test_net은_메일의_프록시_방침도_말한다']),
 ('mail send --dry-run이 이스케이프된 글을 그대로 찍는다', MN, '_out(_preview_shown(sender.preview(subject, body)))', '_out(sender.preview(subject, body))', ['tests/test_cli_mail.py::test_dry_run은_제목과_본문을_한글로_보여준다']),
 ('본문이 없는 미리보기에서 죽는다', MN, '    except (KeyError, IndexError, TypeError, ValueError):\n        return preview\n    if not isinstance(mail, dict):', '    except ValueError:\n        return preview\n    if not isinstance(mail, dict):', ['tests/test_cli_mail.py::test_미리보기_머리는_본문이_없거나_모양이_달라도_안_죽는다']),
 ('report run 미리보기가 본문을 통째로 찍는다', MN, '    return _preview_shown(preview, lambda mail: {**mail, ', '    return _preview_shown(preview, lambda mail: {**mail} or {', ['tests/test_cli_mail.py::test_미리보기_머리는_본문만_길이로_바꾼다', 'tests/test_cli.py::test_report_run_dry_run은_나갈_요청을_보여준다']),
 ('mail send의 실패 사유가 stderr에 안 나온다', MN, '    print(f"  ❌ 메일 실패 — {result.error}", file=sys.stderr)\n', '', ['tests/test_cli_mail.py::test_나갔을_수_있는_실패는_결과와_stderr와_종료_코드로_드러난다']),
 ('report run의 발송 실패 사유가 실패 알림에 안 실린다', MN, '        print(f"  ❌ 메일 실패 — {published.mail.error}", file=sys.stderr)\n', '        pass\n', ['tests/test_cli_report_ledger.py::test_발송_실패의_사유가_실패_알림에_실리는_stderr_끝에_나온다']),
 ('nextAccessTime이 빈 날짜면 메일 발송이 던진다', PC, '    except OverflowError: ', '    except ZeroDivisionError: ', ['tests/infrastructure/test_llm_pacing.py::test_nextAccessTime을_사람이_읽을_UTC로_말한다']),
 ('모르는 모양의 nextAccessTime을 버린다', PC, 'UTC" if when else str(raw)\n', 'UTC" if when else None\n', ['tests/infrastructure/test_llm_pacing.py::test_nextAccessTime을_사람이_읽을_UTC로_말한다']),
]
# ── 메일 ④ — 빈 리포트를 안 보내고, 장부를 보내기 직전에 잡아 결과대로 적고, 끝나지 않은 날을 5분마다 찾는다 ──
M4_LGR = ROOT / "src/report/ledger.py"
M4_DOM = ROOT / "src/domain/mail.py"
M4_PUB = ROOT / "src/report/publish.py"
M4_MAIN = ROOT / "src/__main__.py"
M4_SNT = ROOT / "src/presentation/api/sent.py"
M4_OPSR = ROOT / "src/presentation/api/routes_ops.py"
M4_NTF = ROOT / "src/presentation/api/notify.py"
M4_SCH = ROOT / "src/presentation/api/scheduler.py"
M4_WAT = ROOT / "src/presentation/api/watch.py"
CASES += [
 ('state가 없는 옛 장부를 sent로 안 읽는다', M4_LGR, 'state: Literal["claimed", "sent", "unknown"] = "sent"', 'state: Literal["claimed", "sent", "unknown"] = "claimed"', ['tests/report/test_ledger.py::test_state가_없는_옛_장부는_sent로_읽는다']),
 ('보내는 중인 장부를 이미 보냈다고 한다', M4_LGR, '    if record.state == "claimed":\n        return (f"보내는', '    if False:\n        return (f"보내는', ['tests/report/test_ledger.py::test_장부가_왜_막는지_상태마다_다르게_말한다']),
 ('나갔는지 모르는 장부를 이미 보냈다고 한다', M4_LGR, '    if record.state == "unknown":\n', '    if False:\n', ['tests/report/test_ledger.py::test_장부가_왜_막는지_상태마다_다르게_말한다']),
 ('잡을 때 이미 있는 장부를 덮는다', M4_LGR, 'open(path, "xb")', 'open(path, "wb")', ['tests/report/test_ledger.py::test_이미_있으면_못_잡고_장부는_그대로다']),
 ('잡은 장부가 claimed가 아니다', M4_LGR, 'record = record.model_copy(update={"state": "claimed"})', 'record = record.model_copy()', ['tests/report/test_ledger.py::test_잡으면_claimed로_적힌다']),
 ('폴더를 못 만든 것을 이미 보냄으로 읽는다', M4_LGR, '섞이면 아무도 안 보내고 아무도 모른다.\n        return Refused(f"{type(exc).__name__}: {exc}")', '섞이면 아무도 안 보내고 아무도 모른다.\n        return Refused()', ['tests/report/test_ledger.py::test_못_쓰면_이미_있음이_아니라_이유다']),
 ('장부를 쓰다 실패하면 빈 장부가 남는다', M4_LGR, '        path.unlink(missing_ok=True)                # 닫은', '        pass                # 닫은', ['tests/report/test_ledger.py::test_쓰다_실패하면_빈_장부를_안_남긴다']),
 ('force가 덮은 원래 장부를 잊는다', M4_LGR, 'before = path.read_bytes()', 'before = None', ['tests/report/test_ledger.py::test_force로_잡았다_안_나갔으면_원래_장부로_되돌린다']),
 ('장부가 없으면 force가 못 잡는다', M4_LGR, 'if force and path.is_file():', 'if force:', ['tests/report/test_ledger.py::test_덮을_장부가_없으면_force도_새로_잡는다']),
 ('남이 넘겨받은 장부를 지우거나 바꾼다', M4_LGR, 'if outcome != "sent" and current not in (None, claim.written):', 'if False:', ['tests/report/test_ledger.py::test_그_사이_force로_넘겨받은_장부는_안_건드린다']),
 ('넘겨받은 장부 위에는 나갔다고도 안 적는다', M4_LGR, 'if outcome != "sent" and current not in (None, claim.written):', 'if current not in (None, claim.written):', ['tests/report/test_ledger.py::test_나갔으면_넘겨받은_장부_위에도_적는다']),
 ('안 나갔는데 원래 장부로 안 되돌린다', M4_LGR, 'elif claim.before is not None:', 'elif False:', ['tests/report/test_ledger.py::test_force로_잡았다_안_나갔으면_원래_장부로_되돌린다']),
 ('안 나갔는데 장부를 안 지운다', M4_LGR, '        else:\n            path.unlink(missing_ok=True)', '        else:\n            pass', ['tests/report/test_ledger.py::test_확실히_안_나갔으면_장부를_지운다']),
 ('장부에 보낸 시각이 아니라 잡은 시각이 남는다', M4_LGR, 'update={"state": outcome, "sent_at": at}', 'update={"state": outcome}', ['tests/report/test_ledger.py::test_보낸_뒤의_상태와_시각을_적는다']),
 ('알리는 사이 적힌 결과를 모름으로 덮는다', M4_LGR, 'if current != seen:', 'if False:', ['tests/report/test_ledger.py::test_알리는_사이에_결과가_적혔으면_그대로_둔다']),
 ('보냈다면서 나갔을 수 있다고 해도 받는다', M4_DOM, 'if self.maybe_sent and self.status != "error":', 'if False:', ['tests/infrastructure/test_mail_agent.py::test_나갔을_수_있다는_실패에만_붙는다']),
 ('나갔을 수 있다를 글로만 넘긴다', MAG, 'maybe_sent=maybe_sent', 'maybe_sent=False', ['tests/infrastructure/test_mail_agent.py::test_접수_뒤의_JSON_RPC_오류는_나갔을_수_있다고_한다']),
 ('꺼진 메일에도 수신자가 있다고 한다', MAG, 'return list(self._cfg.recipients) if self._cfg.enabled else []', 'return list(self._cfg.recipients)', ['tests/infrastructure/test_mail_agent.py::test_수신자는_켜져_있을_때만_있다']),
 ('메일이 꺼져 있어도 장부를 잡는다', M4_PUB, ' and not dry_run and bool(mail.recipients)', ' and not dry_run', ['tests/report/test_publish.py::test_메일이_꺼져_있으면_장부를_안_잡는다']),
 ('남이 잡은 날을 장부 고장으로 읽는다', M4_PUB, '            if claim.problem is None:\n', '            if False:\n', ['tests/report/test_publish.py::test_둘이_같이_발행해도_하나만_보내고_진_쪽은_HTML도_안_쓴다']),
 ('장부를 못 써도 보낸다', M4_PUB, 'if mail is None or ledger_error:', 'if mail is None:', ['tests/report/test_publish.py::test_장부를_못_쓰면_안_보내고_파일은_남긴다']),
 ('장부를 못 쓴 것이 실패가 아니다', M4_PUB, 'return bool(self.write_error or self.ledger_error)', 'return bool(self.write_error)', ['tests/report/test_publish.py::test_장부를_못_쓰면_안_보내고_파일은_남긴다']),
 ('발송 중 예외를 안 나간 것으로 단정한다', M4_PUB, 'status="error", maybe_sent=True,', 'status="error", maybe_sent=False,', ['tests/report/test_publish.py::test_발송_중_예외는_나갔는지_모르는_것이다']),
 ('나갔는지 모르는데 장부를 지운다', M4_PUB, '"unknown" if result.maybe_sent else "not_sent"', '"not_sent"', ['tests/report/test_publish.py::test_나갔는지_모르면_unknown이고_다음_발행은_안_보낸다']),
 ('확실히 안 나갔는데 장부를 남긴다', M4_PUB, '"unknown" if result.maybe_sent else "not_sent"', '"unknown"', ['tests/report/test_publish.py::test_확실히_안_나갔으면_장부가_없고_다음_발행이_보낸다']),
 ('발행이 force를 장부에 안 넘긴다', M4_PUB, 'job_id=job_id), force=force)', 'job_id=job_id))', ['tests/report/test_publish.py::test_장부가_있어도_보내는_실행은_그_이름에_쓴다']),
 ('장부에 누가 잡았는지가 없다', M4_PUB, 'trigger=trigger, job_id=job_id)', 'trigger="manual")', ['tests/report/test_publish.py::test_보내는_순간_장부는_이미_claimed다']),
 ('보낸 결과를 못 적은 것을 숨긴다', M4_PUB, 'if problem else None\n    return Published(path=path, subject=subject, write_error=write_error, mail=result', 'if False else None\n    return Published(path=path, subject=subject, write_error=write_error, mail=result', ['tests/report/test_publish.py::test_보냈는데_결과를_못_적으면_실패로_말하고_claimed로_남는다']),
 ('딱 절반을 못 읽어도 보낸다', M4_PUB, 'unread * 2 < read + unread', 'unread * 2 <= read + unread', ['tests/report/test_publish.py::test_읽은_법인이_없거나_절반_이상_못_읽었으면_안_보낸다']),
 ('한 곳도 못 읽어야 안 보낸다', M4_PUB, 'if read and unread * 2 < read + unread:', 'if read:', ['tests/report/test_publish.py::test_읽은_법인이_없거나_절반_이상_못_읽었으면_안_보낸다']),
 ('설정으로 뺀 법인을 못 읽은 법인으로 센다', M4_PUB, 'sum(site.status == "error" for site in facts.sites)', 'sum(site.status != "ok" for site in facts.sites)', ['tests/report/test_publish.py::test_읽은_법인이_없거나_절반_이상_못_읽었으면_안_보낸다']),
 ('report run이 빈 리포트를 보낸다', M4_MAIN, 'if sending and mail.recipients and (why := why_not_send(facts)):', 'if False:', ['tests/test_cli_report_ledger.py::test_전_법인을_못_읽으면_파일도_메일도_장부도_없이_실패다', 'tests/test_report_once.py::test_전_법인을_못_읽으면_한_통도_안_나간다']),
 ('메일이 꺼진 설정에서 빈 리포트 파일을 안 만든다', M4_MAIN, 'if sending and mail.recipients and (why := why_not_send(facts)):', 'if sending and (why := why_not_send(facts)):', ['tests/test_cli_report_ledger.py::test_보내지_않는_실행은_다_못_읽어도_파일을_만든다']),
 ('집계하는 사이 남이 잡은 것을 성공으로 끝낸다', M4_MAIN, '    if published.already:\n', '    if False:\n', ['tests/test_cli_report_ledger.py::test_집계하는_사이_남이_잡았으면_안_보내고_이미_보냄이다']),
 ('장부를 못 쓴 이유를 stderr에 안 남긴다', M4_MAIN, '    if published.ledger_error:\n        print(', '    if published.ledger_error:\n        str(', ['tests/test_cli_report_ledger.py::test_장부를_못_쓰면_안_보내고_실패다']),
 ('report run이 force를 발행에 안 넘긴다', M4_MAIN, 'force=args.force, trigger=args.trigger', 'trigger=args.trigger', ['tests/test_cli_report_ledger.py::test_force가_확실히_실패하면_보낸_장부가_남는다']),
 ('schedule 명령이 빈 리포트를 보낸다', M4_MAIN, '        if sending and (why := why_not_send(facts)):', '        if False:', ['tests/test_cli_report_ledger.py::test_schedule_명령도_빈_리포트를_안_보낸다']),
 ('schedule 명령이 이미 보낸 날을 먼저 안 본다', M4_MAIN, '        if sending and ledger.exists(out_dir, name, day):', '        if False:', ['tests/test_cli_report_ledger.py::test_schedule_명령도_장부를_잡고_이미_보낸_날은_안_보낸다']),
 ('schedule 명령의 장부가 사람이 보낸 것으로 적힌다', M4_MAIN, 'dry_run=args.dry_run, trigger="schedule")', 'dry_run=args.dry_run)', ['tests/test_cli_report_ledger.py::test_schedule_명령도_장부를_잡고_이미_보낸_날은_안_보낸다']),
 ('mail send가 발송 중 예외에 추적만 찍고 죽는다', M4_MAIN, '_run(deliver(sender, subject, body, clock=_clock(args, env)))', '_run(sender.send(subject, body))', ['tests/test_cli_mail.py::test_발송이_던져도_나갔을_수_있다고_stderr에_남긴다']),
 ('시간 초과로 죽인 resend를 안 나간 것으로 읽는다', M4_SNT, 'killed = job.status == "timeout" or ', 'killed = ', ['tests/presentation/api/test_sent.py::test_시간_초과는_종료_코드와_상관없이_모르는_것이다']),
 ('밖에서 죽은 resend를 안 나간 것으로 읽는다', M4_SNT, 'job.exit_code < 0', 'False', ['tests/presentation/api/test_sent.py::test_resend가_나갔는지_모르면_unknown']),
 ('stderr의 나갔을 수 있다를 안 본다', M4_SNT, 'if killed or MAYBE_SENT in job.stderr', 'if killed', ['tests/presentation/api/test_sent.py::test_resend가_나갔는지_모르면_unknown']),
 ('안 나간 resend도 모름으로 적는다', M4_SNT, '"unknown" if killed or MAYBE_SENT in job.stderr else "not_sent"', '"unknown"', ['tests/presentation/api/test_sent.py::test_resend_force가_확실히_실패하면_원래_장부로_돌아온다']),
 ('409가 상태와 상관없이 이미 보냈다고 한다', M4_SNT, 'f"{ledger.explain(record)}. 그래도', 'f"이미 보냈다. 그래도', ['tests/presentation/api/test_sent.py::test_409는_장부의_상태를_말한다']),
 ('나갔는지 모르는 날을 보냄으로 보인다', M4_SNT, 'record.get("state", "sent") == "sent"', 'True', ['tests/presentation/api/test_sent.py::test_나갔는지_모르는_장부는_보냄도_missed도_아니다']),
 ('못 띄운 resend가 장부를 잡은 채로 둔다', M4_OPSR, '            ledger.settle(claim, "not_sent", at=ctx.clock())\n', '            pass\n', ['tests/presentation/api/test_sent.py::test_resend가_자리가_없어_못_띄우면_장부를_놓는다']),
 ('resend가 장부를 못 써도 이미 보냄이라 한다', M4_OPSR, '            if claim.problem is None:\n', '            if True:\n', ['tests/presentation/api/test_sent.py::test_resend는_장부를_못_쓰면_안_보낸다']),
 ('resend가 force를 장부에 안 넘긴다', M4_OPSR, 'job_id=job_id), force=req.force)', 'job_id=job_id))', ['tests/presentation/api/test_sent.py::test_resend_force가_확실히_실패하면_원래_장부로_돌아온다']),
 ('나갔는지 모르는 날의 실패 알림이 다시 보내라부터 말한다', M4_NTF, '    elif state is not None:\n', '    elif False:\n', ['tests/presentation/api/test_notify.py::test_나갔는지_모르면_받은_편지함을_먼저_보라고_한다']),
 ('장부가 남은 날에 force 없이 다시 보내라고 한다', M4_NTF, '_resend(day, force=state is not None)', '_resend(day, force=False)', ['tests/presentation/api/test_notify.py::test_나갔는지_모르면_받은_편지함을_먼저_보라고_한다']),
 ('나간 메일을 다시 보내라고 알린다', M4_NTF, '    if state == "sent":\n', '    if False:\n', ['tests/presentation/api/test_notify.py::test_메일은_나갔는데_실패한_실행이면_다시_보내라고_하지_않는다']),
 ('앱이 슬롯 뒤에 떴다는 말을 안 한다', M4_NTF, '    if started_at > slot:\n', '    if False:\n', ['tests/presentation/api/test_watch.py::test_앱이_슬롯_뒤에_떴으면_장부가_사라졌을_수_있다고_말한다']),
 ('앱이 줄곧 떠 있었어도 재시작을 의심한다', M4_NTF, '    if started_at > slot:\n', '    if True:\n', ['tests/presentation/api/test_watch.py::test_슬롯_뒤_40분이_지나도_장부가_없으면_한_번_알린다']),
 ('일시정지 중이라는 말을 안 한다', M4_NTF, '    if paused:\n', '    if False:\n', ['tests/presentation/api/test_watch.py::test_일시정지_중이어도_알리고_그렇다고_말한다']),
 ('깨진 장부를 없는 장부로 알린다', M4_SCH, 'record.state if record else "깨짐" if problem else None', 'record.state if record else None', ['tests/presentation/api/test_notify.py::test_깨진_장부도_나갔는지_모르는_날이다']),
 ('알린 뒤에도 claimed로 남는다(실패 알림)', M4_SCH, '                    ledger.mark_unknown(output_dir, record)\n', '                    pass\n', ['tests/presentation/api/test_notify.py::test_보내다_죽은_예약_실행을_알리면_장부는_unknown이_된다']),
 ('남이 보내는 중인 장부를 모름으로 바꾼다', M4_SCH, ' and record.job_id == failed.id:', ':', ['tests/presentation/api/test_notify.py::test_다른_실행이_잡은_장부는_안_바꾼다']),
 ('알림이 못 나갔는데 알린 것으로 친다', M4_SCH, '            if told["status"] == "sent":\n                self._told.add((name, day))', '            if True:\n                self._told.add((name, day))', ['tests/presentation/api/test_notify.py::test_알림이_못_나갔으면_claimed로_둔다', 'tests/presentation/api/test_watch.py::test_실패_알림이_못_나간_날은_알린다']),
 ('실패 알림이 간 날을 또 알린다', M4_SCH, '                self._told.add((name, day))\n', '                pass\n', ['tests/presentation/api/test_watch.py::test_실패_알림이_간_날은_다시_안_알린다']),
 ('작업이 도는 중에도 본다', M4_SCH, '        if self._runner.running() is not None:\n            return\n', '', ['tests/presentation/api/test_watch.py::test_작업이_돌고_있으면_이번에는_넘긴다']),
 ('발사하는 중인 시나리오도 알린다', M4_SCH, ' or trouble.name in self._firing', '', ['tests/presentation/api/test_watch.py::test_발사하는_중이면_실패_알림에_맡긴다']),
 ('알리기에 실패하면 5분마다 또 시도한다', M4_SCH, ' or self._tried.get(key) == now.date()', '', ['tests/presentation/api/test_watch.py::test_claimed_알림이_실패하면_그날은_끝이고_다음_날_다시_알린다']),
 ('한 번 시도한 날은 다음 날에도 안 알린다', M4_SCH, 'self._tried.get(key) == now.date()', 'key in self._tried', ['tests/presentation/api/test_watch.py::test_claimed_알림이_실패하면_그날은_끝이고_다음_날_다시_알린다']),
 ('알린 claimed를 unknown으로 안 바꾼다', M4_SCH, '                    ledger.mark_unknown(output_dir, trouble.record)\n', '                    pass\n', ['tests/presentation/api/test_watch.py::test_15분_넘은_claimed를_알리고_unknown으로_바꾼다']),
 ('늦은 슬롯을 자정 뒤에 또 알린다', M4_SCH, '                    self._told.add(key)\n', '                    pass\n', ['tests/presentation/api/test_watch.py::test_늦은_슬롯을_알린_뒤_날이_바뀌어도_다시_안_알린다']),
 ('한 번 던지면 더는 안 본다', M4_SCH, '                self._watch_error = f"{type(exc).__name__}: {exc}"\n', '                raise\n', ['tests/presentation/api/test_watch.py::test_보다가_던져도_다음_번에_또_본다']),
 ('꺼진 시나리오의 슬롯도 본다', M4_SCH, 'watch.find(output_dir, self._wanted(), now)', 'watch.find(output_dir, self._scenarios, now)', ['tests/presentation/api/test_watch.py::test_슬롯이_없는_날과_꺼진_시나리오는_안_본다']),
 ('5분마다 안 본다', M4_WAT, 'EVERY_S = 300.0', 'EVERY_S = 3600.0', ['tests/presentation/api/test_watch.py::test_5분마다_본다']),
 ('보내는 중인 장부를 너무 일찍 의심한다', M4_WAT, 'STUCK_AFTER = timedelta(minutes=15)', 'STUCK_AFTER = timedelta(minutes=10)', ['tests/presentation/api/test_watch.py::test_15분_넘은_claimed를_알리고_unknown으로_바꾼다']),
 ('보내다 죽은 장부를 늦게 안다', M4_WAT, 'STUCK_AFTER = timedelta(minutes=15)', 'STUCK_AFTER = timedelta(minutes=30)', ['tests/presentation/api/test_watch.py::test_15분_넘은_claimed를_알리고_unknown으로_바꾼다']),
 ('끝난 장부도 멈춘 것으로 본다', M4_WAT, 'if record.state == "claimed" and now', 'if now', ['tests/presentation/api/test_watch.py::test_끝난_장부는_알리지_않는다']),
 ('시간대가 없는 장부 시각에 넘어진다', M4_WAT, 'now - _aware(record.sent_at, now)', 'now - record.sent_at', ['tests/presentation/api/test_watch.py::test_시간대가_없는_장부의_시각도_읽는다']),
 ('슬롯 직후부터 장부가 없다고 한다', M4_WAT, 'MISSING_AFTER = timedelta(minutes=40)', 'MISSING_AFTER = timedelta(minutes=35)', ['tests/presentation/api/test_watch.py::test_슬롯_뒤_40분이_지나도_장부가_없으면_한_번_알린다']),
 ('40분이 지나도 장부가 없다고 안 한다', M4_WAT, 'MISSING_AFTER = timedelta(minutes=40)', 'MISSING_AFTER = timedelta(minutes=45)', ['tests/presentation/api/test_watch.py::test_슬롯_뒤_40분이_지나도_장부가_없으면_한_번_알린다']),
 ('자정 직전 슬롯을 영영 못 본다', M4_WAT, 'today_slot(scenario.schedule, then)', 'today_slot(scenario.schedule, now)', ['tests/presentation/api/test_watch.py::test_자정_직전_슬롯은_날이_바뀐_뒤에_그날_것으로_본다']),
 ('장부가 있는 날도 없다고 한다', M4_WAT, 'if not ledger.exists(output_dir, name, day):', 'if True:', ['tests/presentation/api/test_watch.py::test_장부가_있으면_없는_날이_아니다']),
]

# ── 요청 B — Mongo limit는 1~200000 정수만(limit+1이 0이 되면 무제한이다), 이미지에 비밀을 안 담는다 ──
RB_MGR = ROOT / "src/infrastructure/mongo_reader.py"
RB_STB = ROOT / "src/infrastructure/stubs.py"
RB_SRP = ROOT / "src/config/schema_report.py"
RB_DKI = ROOT / ".dockerignore"
CASES += [
 ('범위를 벗어난 limit가 DB에 나간다', RB_MGR, 'problems = filter_problems(filter) + limit_problems(limit)', 'problems = filter_problems(filter)', ['tests/infrastructure/test_mongo_reader.py::test_범위를_벗어난_limit는_DB에_안_나가고_실패다']),
 ('limit 0이 조용히 기본값이 된다', RB_MGR, '    if limit is not None:\n        return limit\n    return default if', '    if limit:\n        return limit\n    return default if', ['tests/infrastructure/test_mongo_reader.py::test_범위를_벗어난_limit는_DB에_안_나가고_실패다']),
 ('True를 1건으로 받는다', RB_MGR, ' and not isinstance(limit, bool)', '', ['tests/infrastructure/test_mongo_reader.py::test_범위를_벗어난_limit는_DB에_안_나가고_실패다']),
 ('limit 0을 받는다', RB_MGR, '1 <= limit <= MAX_FIND_LIMIT', '0 <= limit <= MAX_FIND_LIMIT', ['tests/infrastructure/test_mongo_reader.py::test_범위를_벗어난_limit는_DB에_안_나가고_실패다']),
 ('limit에 상한이 없다', RB_MGR, '1 <= limit <= MAX_FIND_LIMIT', '1 <= limit', ['tests/infrastructure/test_mongo_reader.py::test_범위를_벗어난_limit는_DB에_안_나가고_실패다']),
 ('딱 상한을 거부한다', RB_MGR, '1 <= limit <= MAX_FIND_LIMIT', '1 <= limit < MAX_FIND_LIMIT', ['tests/infrastructure/test_mongo_reader.py::test_범위_안의_limit는_하나_더_읽는다']),
 ('가짜 Mongo가 limit를 안 본다', RB_STB, 'problems = filter_problems(filter) + limit_problems(limit)', 'problems = filter_problems(filter)', ['tests/infrastructure/test_mongo_reader.py::test_가짜도_같은_limit를_같은_말로_거부한다']),
 ('리포트 config가 어댑터가 거부할 표본 상한을 받는다', RB_SRP, 'ge=1, le=MAX_FIND_LIMIT)', 'ge=1)', ['tests/config/test_schema_report.py::test_표본_상한은_어댑터가_받는_만큼까지다']),
 ('.dockerignore에서 비밀이 빠진다', RB_DKI, '\n.env\n', '\n', ['tests/test_dockerignore.py::test_비밀과_산출물은_이미지에_안_들어간다']),
]

# ── 요청 C — /health·/ready만 빼고 전부 HTTP Basic, 값이 없으면 503, 남의 페이지의 쓰기는 403 ──
RC_AUT = ROOT / "src/presentation/api/auth.py"
RC_ASM = ROOT / "src/presentation/api/assembly.py"
RC_RRT = ROOT / "src/presentation/api/routes_root.py"
RC_DEN = ROOT / "src/presentation/api/diag_env.py"
CASES += [
 ('미들웨어를 안 단다', RC_ASM, '    app.add_middleware(BasicAuth, env=env)\n', '', ['tests/presentation/api/test_auth.py::test_등록된_모든_경로가_인증_없이는_401이고_두_경로만_200']),
 ('/version도 열어 둔다', RC_AUT, 'frozenset({"/health", "/ready"})', 'frozenset({"/health", "/ready", "/version"})', ['tests/presentation/api/test_auth.py::test_등록된_모든_경로가_인증_없이는_401이고_두_경로만_200']),
 ('문서를 열어 둔다', RC_AUT, 'frozenset({"/health", "/ready"})', 'frozenset({"/health", "/ready", "/docs"})', ['tests/presentation/api/test_auth.py::test_등록된_모든_경로가_인증_없이는_401이고_두_경로만_200']),
 ('/ready를 막는다', RC_AUT, 'frozenset({"/health", "/ready"})', 'frozenset({"/health"})', ['tests/presentation/api/test_auth.py::test_등록된_모든_경로가_인증_없이는_401이고_두_경로만_200']),
 ('/health로 시작하면 다 연다', RC_AUT, 'scope["path"] in OPEN_PATHS', 'scope["path"].startswith(tuple(OPEN_PATHS))', ['tests/presentation/api/test_auth.py::test_등록_안_된_경로도_401이다']),
 ('env가 비면 인증을 건너뛴다', RC_AUT, '        if self._blocked:\n            return JSONResponse(', '        if self._blocked:\n            return None\n            return JSONResponse(', ['tests/presentation/api/test_auth.py::test_env가_비면_503이고_ready가_빠진_이름을_말한다']),
 ('env가 비어도 빈 값으로 견준다', RC_AUT, 'bool(missing_auth_env(env))', 'False', ['tests/presentation/api/test_auth.py::test_env가_비면_503이고_ready가_빠진_이름을_말한다']),
 ('하나만 비면 안 막는다', RC_AUT, 'bool(missing_auth_env(env))', 'len(missing_auth_env(env)) == 2', ['tests/presentation/api/test_auth.py::test_env가_비면_503이고_ready가_빠진_이름을_말한다']),
 ('공백뿐인 값을 있는 것으로 친다', RC_AUT, '(env.get(name) or "").strip()', '(env.get(name) or "")', ['tests/presentation/api/test_auth.py::test_env가_비면_503이고_ready가_빠진_이름을_말한다']),
 ('ready가 인증 값을 안 본다', RC_RRT, '_secrets(ctx), _api_auth(ctx), ', '_secrets(ctx), ', ['tests/presentation/api/test_auth.py::test_env가_비면_503이고_ready가_빠진_이름을_말한다']),
 ('ready가 빠진 이름을 안 말한다', RC_RRT, 'f"env가 비어 있다 — {\', \'.join(missing)}. 그동안', 'f"env가 비어 있다. 그동안', ['tests/presentation/api/test_auth.py::test_env가_비면_503이고_ready가_빠진_이름을_말한다']),
 ('401에 WWW-Authenticate가 없다', RC_AUT, 'status_code=401,\n                                headers={"WWW-Authenticate": \'Basic realm="ops-agent", charset="UTF-8"\'})', 'status_code=401)', ['tests/presentation/api/test_auth.py::test_등록된_모든_경로가_인증_없이는_401이고_두_경로만_200']),
 ('==로 견준다', RC_AUT, 'secrets.compare_digest(given, self._expected)', 'given == self._expected', ['tests/presentation/api/test_auth.py::test_비교는_compare_digest로_한다']),
 ('비밀번호만 맞으면 연다', RC_AUT, 'secrets.compare_digest(given, self._expected)', 'secrets.compare_digest(given.split(b":")[-1], self._expected.split(b":")[-1])', ['tests/presentation/api/test_auth.py::test_틀린_값은_모양이_어떻든_401이다']),
 ('스킴을 안 본다', RC_AUT, 'if scheme.lower() != "basic":', 'if False:', ['tests/presentation/api/test_auth.py::test_틀린_값은_모양이_어떻든_401이다']),
 ('base64가 깨지면 던진다', RC_AUT, 'except ValueError:', 'except KeyError:', ['tests/presentation/api/test_auth.py::test_틀린_값은_모양이_어떻든_401이다']),
 ('스킴의 대소문자를 가린다', RC_AUT, 'if scheme.lower() != "basic":', 'if scheme != "Basic":', ['tests/presentation/api/test_auth.py::test_스킴의_대소문자와_한글_값도_된다']),
 ('Origin을 안 본다', RC_AUT, 'if scope["method"] not in _READS and _from_elsewhere(headers):', 'if False:', ['tests/presentation/api/test_auth.py::test_남의_Origin으로_온_쓰기는_인증이_맞아도_403이다']),
 ('POST의 Origin만 본다', RC_AUT, 'scope["method"] not in _READS', 'scope["method"] == "POST"', ['tests/presentation/api/test_auth.py::test_남의_Origin으로_온_쓰기는_인증이_맞아도_403이다']),
 ('읽기의 Origin도 막는다', RC_AUT, 'scope["method"] not in _READS and ', '', ['tests/presentation/api/test_auth.py::test_읽기는_Origin을_안_본다']),
 ('HEAD를 쓰기로 친다', RC_AUT, '_READS = frozenset({"GET", "HEAD"})', '_READS = frozenset({"GET"})', ['tests/presentation/api/test_auth.py::test_읽기는_Origin을_안_본다']),
 ('Origin이 없어도 막는다', RC_AUT, '    if origin is None:\n        return False\n', '    if origin is None:\n        return True\n', ['tests/presentation/api/test_auth.py::test_같은_곳에서_온_쓰기는_지나간다']),
 ('null Origin을 통과시킨다', RC_AUT, 'return not host or host', 'return bool(host) and host', ['tests/presentation/api/test_auth.py::test_남의_Origin으로_온_쓰기는_인증이_맞아도_403이다']),
 ('X-Forwarded-Host를 안 본다', RC_AUT, ', *headers.get("x-forwarded-host", "").split(",")]', ']', ['tests/presentation/api/test_auth.py::test_같은_곳에서_온_쓰기는_지나간다']),
 ('X-Forwarded-Host의 첫 이름만이 아니라 통째로 본다', RC_AUT, '*headers.get("x-forwarded-host", "").split(",")]', 'headers.get("x-forwarded-host", "")]', ['tests/presentation/api/test_auth.py::test_같은_곳에서_온_쓰기는_지나간다']),
 ('기본 포트를 다른 곳으로 본다', RC_AUT, 'port = _DEFAULT_PORT.get(scheme, "")', 'port = ""', ['tests/presentation/api/test_auth.py::test_같은_곳에서_온_쓰기는_지나간다']),
 ('앞이 같으면 같은 곳으로 본다', RC_AUT, 'not in {name.strip().lower().removesuffix(port) for name in ours}', 'and not any(n.strip() and host.startswith(n.strip().lower()) for n in ours)', ['tests/presentation/api/test_auth.py::test_남의_Origin으로_온_쓰기는_인증이_맞아도_403이다']),
 ('인증을 Origin보다 먼저 본다', RC_AUT, 'if scope["method"] not in _READS and _from_elsewhere(headers):', 'if self._matches(headers.get("authorization", "")) and scope["method"] not in _READS and _from_elsewhere(headers):', ['tests/presentation/api/test_auth.py::test_남의_Origin은_인증이_없어도_403이고_로그인_창을_안_띄운다']),
 ('웹소켓을 그냥 넘긴다', RC_AUT, 'if scope["type"] == "lifespan" or', 'if scope["type"] != "http" or', ['tests/presentation/api/test_auth.py::test_웹소켓은_인증_없이_앱에_안_닿는다']),
 ('env 진단이 API 비밀번호를 보인다', RC_DEN, 'return {"vars": rows, ', 'return {"env": env, "vars": rows, ', ['tests/presentation/api/test_diag.py::test_진단_응답에_API_비밀번호가_없다']),
]

# ── 1-1 — 조립을 한 곳으로, 재료와 쓰는 쪽은 서로 import하지 않는다 ──
_TA, _TL = "tests/toolkit/test_assemble.py::", "tests/domain/test_layering.py::"
_TL_FILE = ROOT / "tests/domain/test_layering.py"
_TL_REAL = _TL + "test_재료와_쓰는_쪽은_적어_둔_예외_말고는_서로_import하지_않는다"
_TL_SHAPES = _TL + "test_검사기가_어떤_꼴의_import도_잡는다"
_OPEN = "tools = open_site(site, knowledge_root=_knowledge_root(args), graph_dir=_graph_dir(args, env, gbm), clock=clock, seeds=seeds)\n        code, services, flow_graph = tools.code, tools.services, tools.flow_graph\n"
CASES += [
 ("연 코드를 읽기에 안 넘긴다", TK, "seeds=seeds, code=code, limits=limits), code=code,", "seeds=seeds, limits=limits), code=code,", [_TA + "test_코드와_어댑터를_한_번에_연다"]),
 ("가짜 데이터를 어댑터에 안 넘긴다", TK, "clock=clock, seeds=seeds, code=code, limits=limits)", "clock=clock, seeds={}, code=code, limits=limits)", [_TA + "test_가짜_데이터는_어댑터까지_간다"]),
 ("번들 자리를 코드 조립에 안 넘긴다", TK, "clock=clock, graph_dir=graph_dir)", "clock=clock)", [_TA + "test_코드와_어댑터를_한_번에_연다"]),
 ("열린 사이트의 서비스 이름을 버린다", TK, "services=services, flow_graph", "services=(), flow_graph", [_TA + "test_코드와_어댑터를_한_번에_연다"]),
 ("열린 사이트의 흐름 그래프를 버린다", TK, "flow_graph=flow_graph, graph_note", "flow_graph=None, graph_note", ["tests/test_board_walk.py"]),
 ("가짜 코드를 걷기에 준다", TK, """return SiteTools(site=site, adapters=build_adapters(site, clock=clock, seeds=seeds, code=code, limits=limits), code=code,""",
  """a = build_adapters(site, clock=clock, seeds=seeds, code=code, limits=limits)
    return SiteTools(site=site, adapters=a, code=a.code,""", [_TA + "test_코드를_못_읽는_사이트도_열린다"]),
 ("닫아도 어댑터가 열려 있다", TK, "        await self.adapters.close()", "        pass", [_TA + "test_닫으면_어댑터를_닫는다"]),
 ("case walk가 어댑터를 따로 닫는다", MN, "tools.graph_note\n        finally:\n            await tools.close()", "tools.graph_note\n        finally:\n            await tools.adapters.close()",
  [_TA + "test_case_walk와_case_investigate는_스스로_조립하지_않고_같은_인자로_연다"]),
 ("조사가 어댑터를 스스로 조립한다", MN, _OPEN + "        built", _OPEN + "        build_adapters(site, clock=clock, seeds=seeds, code=code)\n        built",
  [_TA + "test_case_walk와_case_investigate는_스스로_조립하지_않고_같은_인자로_연다"]),
 ("case walk가 번들 없이 연다", MN, _OPEN + "        peer", _OPEN.replace("graph_dir=_graph_dir(args, env, gbm)", "graph_dir=None") + "        peer", ["tests/test_board_walk.py"]),
 ("case walk가 가짜 데이터 없이 연다", MN, _OPEN + "        peer", _OPEN.replace("seeds=seeds", "seeds={}") + "        peer", ["tests/test_cli_case_walk.py::test_case_walk은_target으로_입구를_돌리고_케이스_블록만_찍으며_아무것도_남기지_않는다"]),
 ("조사가 번들 없이 연다", MN, _OPEN + "        built", _OPEN.replace("graph_dir=_graph_dir(args, env, gbm)", "graph_dir=None") + "        built",
  [_TA + "test_case_walk와_case_investigate는_스스로_조립하지_않고_같은_인자로_연다"]),
 ("재료가 리포트를 import한다", TK, "import json\n", "import json\nfrom src.report import exit_codes\n", [_TL_REAL]),
 ("리포트가 함수 안에서 재료를 import한다", RWIN, "\ndef ", "\ndef _reach():\n    from src.knowledge import flow\n    return flow\n\n\ndef ", [_TL_REAL]),
 ("재료가 boot를 import한다", TK, "import json\n", "import json\nfrom src import boot\n", [_TL_REAL]),
 ("이미 고친 예외가 목록에 남는다", ROOT / "src/report/collect.py", "from src.infrastructure.factory import", "from src.domain.ports import", [_TL_REAL]),
 ("검사기가 함수 안을 안 본다", _TL_FILE, "    found = []\n    for node in ast.walk(tree):", "    found = []\n    for node in tree.body:", [_TL_SHAPES]),
 ("검사기가 from src import boot를 src로 본다", _TL_FILE, 'f"{name}.{alias.name}" if _is_module(root, f"{name}.{alias.name}") else name', "name", [_TL_SHAPES]),
 ("검사기가 상대 import를 지나친다", _TL_FILE, "            if node.level:\n", "            if False:\n", [_TL_SHAPES]),
 ("검사기가 상대 import의 자리를 한 칸 틀린다", _TL_FILE, "len(package) - node.level + 1]", "len(package) - node.level]", [_TL_SHAPES]),
 ("쓰는 쪽이 boot를 import해도 된다", _TL_FILE, '"knowledge", "__main__", "boot") for layer in USERS', '"knowledge") for layer in USERS', [_TL_SHAPES]),
 ("재료가 boot를 import해도 된다", _TL_FILE, '(*USERS, "__main__", "boot") for layer in MATERIAL', "USERS for layer in MATERIAL", [_TL_SHAPES]),
 ("boot가 __main__을 import해도 된다", _TL_FILE, '             "boot": ("__main__",)}', "             }", [_TL_SHAPES]),
 ("없어진 예외를 안 말한다", _TL_FILE, "for file, module in sorted(known - set(found))]", "for file, module in ()]", [_TL + "test_목록에_없는_import도_이제_없는_예외도_실패다"]),
 ("목록에 없는 import를 안 말한다", _TL_FILE, "if (file, module) not in known]", "if False]", [_TL + "test_목록에_없는_import도_이제_없는_예외도_실패다"]),
 ("예외 하나가 목록에서 빠진다", _TL_FILE, '    ("src/report/collect.py", "src.infrastructure.factory"),\n', "", [_TL_REAL]),
 ("새 폴더가 어느 쪽인지 안 정한다", _TL_FILE, 'USERS = ("application", "patrol", "report", "schedule", "presentation")', 'USERS = ("application", "patrol", "report", "presentation")', [_TL + "test_src의_폴더는_전부_어느_한쪽이다"]),
]

# ── 1-2 — 도구로 읽을 때의 상한과 오류 코드 ──
_LM, _EC, _EV = "tests/infrastructure/test_tool_limits.py::", "tests/infrastructure/test_error_code.py::", "tests/domain/test_envelope.py::"
_LIM_T, _LIM_F = "tests/config/test_schema_tools.py::", "tests/infrastructure/test_factory.py::"
L_RD, L_MG, L_KF, L_RS = (ROOT / f"src/infrastructure/{n}.py" for n in ("redis_reader", "mongo_reader", "kafka_inspector", "rest_prober"))
L_ST, L_EC, L_EV, L_TL = ROOT / "src/infrastructure/stubs.py", ROOT / "src/infrastructure/error_code.py", ROOT / "src/domain/envelope.py", ROOT / "src/config/schema_tools.py"
_EC_ALL = _EC + "test_예외_이름과_부모_이름으로_코드가_정해진다"
_RD_CAP, _RD_USE = _LM + "test_redis_상한보다_1바이트_큰_값은_GET이_안_나가고_거절되고_딱_상한은_통과한다", _LM + "test_redis_문자열이_아닌_값은_MEMORY_USAGE로_재고_넘으면_안_읽는다"
_RD_PLAIN, _RD_ROUND = _LM + "test_redis_상한을_안_주면_크기를_안_묻고_scan도_전과_같다", _LM + "test_redis_scan은_횟수_상한에서_멈추고_받은_것까지_주며_다_못_봤다고_말한다"
_RD_200 = _LM + "test_redis_scan은_상한이_있어도_200개에서_끊고_겹쳐_온_키는_한_번만_센다"
_MG_MS, _MG_ROWS = _LM + "test_mongo_상한을_주면_시간_제한을_보내고_안_주면_안_보낸다", _LM + "test_mongo_줄_수_상한을_넘게_달라면_DB에_안_나가고_거절되고_안_적으면_작은_쪽이다"
_KF_BYTES, _KF_N = _LM + "test_kafka_tail은_받은_바이트가_상한을_넘으면_하나도_안_주고_거절한다", _LM + "test_kafka_tail은_건수_상한을_넘게_달라면_안_나가고_거절한다"
_KF_SEC, _KF_PLAIN = _LM + "test_kafka_tail은_시간_상한을_넘으면_시간_초과이고_컨슈머를_닫는다", _LM + "test_kafka_상한을_안_주면_전과_같다"
_ST_CAP, _LM_CODE = _LM + "test_가짜도_크기와_건수_상한을_같은_말로_거절한다", _LM + "test_어댑터의_예외가_코드로_남는다"
_SNAP_T = _LIM_F + "test_재생_스냅샷이면_스냅샷_밖_읽기는_없음이_아니라_실패이고_관측_시각은_뜬_시각이다"
CASES += [
 ("딱 상한인 값도 거절한다", L_RD, "size <= limits.redis_value_bytes", "size < limits.redis_value_bytes", [_RD_CAP]),
 ("값을 받고 나서 크기를 잰다", L_RD, "            if self._limits is not None and kind in _READABLE:\n", "            if self._limits is not None and kind in _READABLE:\n                await self._read_by_type(client, key, kind)\n", [_RD_CAP]),
 ("큰 값을 거절하지 않는다", L_RD, "                if over:\n                    return _TooBig(over)\n", "", [_RD_CAP]),
 ("문자열도 MEMORY USAGE로 잰다", L_RD, 'client.strlen(key) if kind == "string" else client.memory_usage(key)', "client.memory_usage(key)", [_RD_CAP]),
 ("해시도 STRLEN으로 잰다", L_RD, 'client.strlen(key) if kind == "string" else client.memory_usage(key)', "client.strlen(key)", [_RD_USE]),
 ("재는 사이 사라진 키에서 던진다", L_RD, "value_over(size or 0,", "value_over(size,", [_RD_USE]),
 ("안 읽는 타입의 크기를 잰다", L_RD, "self._limits is not None and kind in _READABLE", "self._limits is not None", [_RD_USE]),
 ("상한이 없어도 크기를 묻는다", L_RD, "self._limits is not None and kind in _READABLE", "kind in _READABLE", [_RD_PLAIN]),
 ("큰 값의 거절에 다른 코드를 단다", L_RD, 'clock=self._clock, error_code="rejected_limit")', 'clock=self._clock, error_code="failed")', [_RD_CAP]),
 ("상한이 있어도 SCAN을 끝까지 돈다", L_RD, "            if self._limits is not None:\n                return await self._scan_capped", "            if False:\n                return await self._scan_capped", [_RD_ROUND]),
 ("SCAN을 상한보다 한 번 더 돈다", L_RD, "range(1, limits.redis_scan_rounds + 1)", "range(1, limits.redis_scan_rounds + 2)", [_RD_ROUND]),
 ("횟수 상한에서 멈추고 다 봤다고 한다", L_RD, 'stopped = f"SCAN {limits.redis_scan_rounds}번 상한에서 멈춤 — 다 못 훑었다"', "pass", [_RD_ROUND]),
 ("딱 그 횟수에 끝난 SCAN을 덜 봤다고 한다", L_RD, "            if stopped or not cursor:\n                break\n", "            if stopped:\n                break\n            if not cursor:\n                cursor = 0\n                continue\n", [_RD_ROUND]),
 ("SCAN 한 번에 100자리만 훑는다", L_RD, "SCAN_COUNT = 1000", "SCAN_COUNT = 100", [_RD_ROUND]),
 ("SCAN의 초 상한을 안 본다", L_RD, "elif cursor and _mono() - started >= limits.redis_scan_seconds:", "elif False:", [_LM + "test_redis_scan은_초_상한에서도_멈춘다"]),
 ("SCAN이 준 겹친 키를 두 번 센다", L_RD, "            keys.update(dict.fromkeys(batch))", "            keys.update({f\"{k}\" if k not in keys else f\"{k} \": None for k in batch})", [_RD_200]),
 ("200개를 채우고 남은 커서를 끝으로 본다", L_RD, "if len(keys) > self._max_rows or (cursor and len(keys) == self._max_rows):", "if len(keys) > self._max_rows:", [_RD_200]),
 ("딱 200개로 끝난 SCAN을 잘렸다고 한다", L_RD, "if len(keys) > self._max_rows or (cursor and len(keys) == self._max_rows):", "if len(keys) >= self._max_rows:", [_RD_200]),
 ("SCAN이 200개를 넘겨 준다", L_RD, "sorted(list(keys)[:self._max_rows])", "sorted(keys)", [_RD_200]),
 ("없는 경로에 코드가 없다", L_RD, 'ProbeResult.failed(picked, source=source, clock=self._clock, error_code="bad_request")', "ProbeResult.failed(picked, source=source, clock=self._clock)", [_LM + "test_없는_경로는_틀린_요청이고_성공에는_코드가_없다"]),
 ("redis 예외에 코드가 없다", L_RD, "                                  error_code=error_code(exc))", "                                  )", [_LM_CODE]),
 ("mongo find에 시간 제한을 안 보낸다", L_MG, "                cursor = cursor.max_time_ms(self._max_ms)", "                pass", [_MG_MS]),
 ("mongo count에 시간 제한을 안 보낸다", L_MG, "count_documents(filter, **capped)", "count_documents(filter)", [_MG_MS]),
 ("상한이 없어도 시간 제한을 보낸다", L_MG, "self._max_ms = None if limits is None else max(1, int(limits.mongo_seconds * 1000))", "self._max_ms = 10000 if limits is None else max(1, int(limits.mongo_seconds * 1000))", [_MG_MS]),
 ("시간 제한을 초로 보낸다", L_MG, "int(limits.mongo_seconds * 1000)", "int(limits.mongo_seconds)", [_MG_MS]),
 ("짧은 초가 0밀리초(무제한)가 된다", L_MG, "max(1, int(limits.mongo_seconds * 1000))", "int(limits.mongo_seconds * 1000)", [_LM + "test_mongo_아주_짧은_초도_0밀리초가_되지_않는다"]),
 ("mongo 줄 수 상한을 안 본다", L_MG, "if limits is None or limit <= limits.mongo_rows:", "if True:", [_MG_ROWS]),
 ("딱 상한인 줄 수도 거절한다", L_MG, "limit <= limits.mongo_rows", "limit < limits.mongo_rows", [_MG_ROWS]),
 ("limit를 안 주면 상한보다 많이 읽는다", L_MG, "min(default, limits.mongo_rows)", "default", [_MG_ROWS]),
 ("limit를 안 주면 상한까지 읽는다", L_MG, "min(default, limits.mongo_rows)", "limits.mongo_rows", [_MG_ROWS]),
 ("mongo의 틀린 요청에 코드가 없다", L_MG, 'ProbeResult.failed("; ".join(problems), source=source, clock=self._clock, error_code="bad_request")', 'ProbeResult.failed("; ".join(problems), source=source, clock=self._clock)', [_MG_ROWS]),
 ("mongo 예외에 코드가 없다", L_MG, "                                  error_code=error_code(exc))", "                                  )", [_LM_CODE]),
 ("kafka에 fetch_max_bytes를 안 준다", L_KF, 'auto_offset_reset="earliest", **capped)', 'auto_offset_reset="earliest")', [_KF_BYTES]),
 ("상한이 없어도 fetch_max_bytes를 준다", L_KF, 'capped = {} if self._limits is None else {"fetch_max_bytes": self._limits.kafka_bytes}', 'capped = {"fetch_max_bytes": 5_000_000 if self._limits is None else self._limits.kafka_bytes}', [_KF_PLAIN]),
 ("받은 바이트가 넘으면 받은 데까지 준다", L_KF, '                    return ProbeResult.failed(over, source=source, clock=self._clock, error_code="rejected_limit")', "                    break", [_KF_BYTES]),
 ("딱 상한인 바이트도 거절한다", L_KF, "received <= limits.kafka_bytes", "received < limits.kafka_bytes", [_KF_BYTES]),
 ("바이트를 다 받고 나서 본다", L_KF, "                if over:\n", "                if over and len(records) >= wanted:\n", [_LM + "test_kafka_tail은_넘는_순간_그만_받는다"]),
 ("메시지 키를 바이트에 안 센다", L_KF, 'len(record.key or b"") + len(record.value or b"")', 'len(record.value or b"")', [_LM + "test_kafka_키도_받은_바이트다"]),
 ("kafka 건수 상한을 안 본다", L_KF, "not isinstance(limit, (int, float)) or limit <= limits.kafka_messages", "True", [_KF_N]),
 ("딱 상한인 건수도 거절한다", L_KF, "limit <= limits.kafka_messages", "limit < limits.kafka_messages", [_KF_N]),
 ("숫자가 아닌 limit에 던진다", L_KF, "not isinstance(limit, (int, float)) or limit <= limits.kafka_messages", "limit <= limits.kafka_messages", [_KF_N]),
 ("kafka의 시간 상한을 안 건다", L_KF, "return await asyncio.wait_for(read(), seconds)", "return await read()", [_KF_SEC]),
 ("관리 클라이언트를 try 밖에서 시작한다", L_KF, "        try:\n            await self._started(admin)          # `try` 안에서 — 붙는 중에 도구의 시간 상한이 끊을 수 있다\n", "        await self._started(admin)\n        try:\n", [_LM + "test_kafka_시간_초과로_끊겨도_관리_클라이언트를_닫는다"]),
 ("kafka 예외에 코드가 없다", L_KF, "source=source, clock=self._clock, error_code=error_code(exc))\n\n    async def _started", "source=source, clock=self._clock)\n\n    async def _started", [_LM_CODE]),
 ("rest 예외에 코드가 없다", L_RS, "                                      error_code=error_code(exc))", "                                      )", [_LM + "test_rest의_실패도_코드가_있다"]),
 ("HTTP 5xx를 대상의 거절로 본다", L_RS, '"site_refused" if status < 500 else "failed"', '"site_refused"', [_LM + "test_rest의_실패도_코드가_있다"]),
 ("가짜 redis가 크기 상한을 안 본다", L_ST, 'over = value_over(_size(found), self._limits) if self._limits is not None else ""', 'over = ""', [_ST_CAP]),
 ("가짜 mongo가 줄 수 상한을 안 본다", L_ST, "        if self._limits is not None:\n            limit = rows_wanted", "        if False:\n            limit = rows_wanted", [_ST_CAP]),
 ("가짜 kafka가 건수 상한을 안 본다", L_ST, "over = messages_over(limit, self._limits)", 'over = ""', [_ST_CAP]),
 ("가짜 kafka가 바이트 상한을 안 본다", L_ST, 'over = "" if self._limits is None else bytes_over(', 'over = "" if True else bytes_over(', [_ST_CAP]),
 ("스냅샷 밖 키에 코드가 없다", L_ST, '안 떴다", source=source, clock=self._clock, error_code="not_recorded")', '안 떴다", source=source, clock=self._clock)', [_SNAP_T]),
 ("스냅샷에 없는 TTL에 다른 코드를 단다", L_ST, 'TTL이 없다 — 값만 떴다", source=source, clock=self._clock, error_code="not_recorded")', 'TTL이 없다 — 값만 떴다", source=source, clock=self._clock, error_code="failed")', [_SNAP_T]),
 ("부모 이름을 안 본다", L_EC, "for cls in type(exc).__mro__ if", "for cls in type(exc).__mro__[:1] if", [_EC_ALL]),
 ("접속의 시간 초과를 느린 것으로 본다", L_EC, 'return "site_unreachable" if code == "site_timeout" and "connecting to" in str(exc) else code', "return code", [_EC_ALL]),
 ("인증 실패를 못 붙은 것으로 본다", L_EC, '"site_refused": ("AuthenticationError", "AuthorizationError", ', '"site_refused": (', [_EC_ALL]),
 ("서버가 시간 초과로 끊은 것을 거절로 본다", L_EC, '"NetworkTimeout", "ExecutionTimeout", ', '"NetworkTimeout", ', [_EC_ALL]),
 ("우리 연결 풀이 찬 것을 대상 탓으로 본다", L_EC, '"failed": ("WaitQueueTimeoutError", "MaxConnectionsError", "PoolTimeout"),', '"failed": (),', [_EC_ALL]),
 ("못 푼 바이트를 틀린 요청으로 본다", L_EC, '"decode_failed": ("UnicodeDecodeError", ', '"decode_failed": (', [_EC_ALL]),
 ("둘 다 실패하면 원의 코드를 준다", L_EC, "return error_code(exc.proxy)", "return error_code(exc.origin)", [_EC + "test_둘_다_실패하면_마지막에_부른_프록시의_코드다"]),
 ("둘 다 실패하면 모른다고 한다", L_EC, "    if isinstance(exc, ProxyAlsoFailed):\n        return error_code(exc.proxy) ", "    if False:\n        return error_code(exc.proxy) ", [_EC + "test_둘_다_실패하면_마지막에_부른_프록시의_코드다"]),
 ("성공에 코드가 실린다", L_EV, '        if self.status == "ok" and self.error_code:', "        if False:", [_EV + "test_실패는_코드를_실을_수_있고_성공은_못_싣는다"]),
 ("코드가 아무 글자나 된다", L_EV, "    error_code: ErrorCode | None = None\n\n", "    error_code: str | None = None\n\n", [_EV + "test_실패는_코드를_실을_수_있고_성공은_못_싣는다"]),
 ("상한에 0을 적을 수 있다", L_TL, "mongo_seconds: float = Field(default=10, gt=0)", "mongo_seconds: float = Field(default=10, ge=0)", [_LIM_T + "test_0이나_음수는_기동에서_거부된다"]),
 ("도구 상한의 기본값이 바뀐다", L_TL, "redis_scan_rounds: int = Field(default=100", "redis_scan_rounds: int = Field(default=1000", [_LIM_T + "test_app_설정에_안_적으면_기본값이고_적은_칸만_바뀐다"]),
 ("상한이 redis에 안 간다", FCT, "RealRedisReader(infra.redis, clock=clock, site=where, fallback=on, limits=limits)", "RealRedisReader(infra.redis, clock=clock, site=where, fallback=on)", [_LIM_F + "test_도구_상한은_읽는_셋에_가고_안_주면_없다"]),
 ("상한이 mongo에 안 간다", FCT, "RealMongoReader(infra.mongodb, clock=clock, site=where, fallback=on, limits=limits)", "RealMongoReader(infra.mongodb, clock=clock, site=where, fallback=on)", [_LIM_F + "test_도구_상한은_읽는_셋에_가고_안_주면_없다"]),
 ("상한이 kafka에 안 간다", FCT, "site=where, fallback=on, limits=limits) if infra.kafka", "site=where, fallback=on) if infra.kafka", [_LIM_F + "test_도구_상한은_읽는_셋에_가고_안_주면_없다"]),
 ("상한이 가짜 mongo에 안 간다", FCT, 'seeds.get("mongo"), clock=clock, snapshot=snapshot, limits=limits)', 'seeds.get("mongo"), clock=clock, snapshot=snapshot)', [_LIM_F + "test_도구_상한은_읽는_셋에_가고_안_주면_없다"]),
 ("연 사이트에 상한이 안 간다", TK, "code=code, limits=limits), code=code,", "code=code), code=code,", ["tests/toolkit/test_assemble.py::test_상한은_준_것이_어댑터까지_가고_안_주면_없다"]),
 ("리포트가 상한을 준다", ROOT / "src/report/collect.py", "build_adapters(config, clock=clock, seeds=seeds)", "build_adapters(config, clock=clock, seeds=seeds, limits=None)", ["tests/toolkit/test_assemble.py::test_상한은_도구_쪽만_준다"]),
 ("읽기 시작한 칸이 허용 목록에 남는다", L_MG, "limits.mongo_seconds", "limits.dev_url", ["tests/config/test_dead_settings.py::test_허용_목록의_칸은_아직_안_읽힌다"]),
 ("실수로 적은 건수가 상한을 비켜 간다", L_KF, "not isinstance(limit, (int, float))", "not isinstance(limit, int)", [_KF_N]),
 ("안 먹는 mongo 줄 수를 받아들인다", L_TL, "Field(default=200, ge=1, le=MAX_FIND_LIMIT)", "Field(default=200, ge=1)", [_LIM_T + "test_mongo_줄_수는_읽기_자체의_최대치를_못_넘는다"]),
]

# ── 1-3 — 도구의 문 ──
_DT, _DR, _DC = "tests/toolkit/test_door.py::", "tests/domain/test_tool_result.py::", "tests/test_cli_tool.py::"
D_, D_TR, D_GIT, D_MAIN = ROOT / "src/toolkit/door.py", ROOT / "src/domain/tool_result.py", ROOT / "src/infrastructure/git_reader.py", ROOT / "src/__main__.py"
_D_LIMIT, _D_FILL = _DT + "test_limit가_1_이상의_정수가_아니면_틀린_요청이고_나가지_않는다", _DT + "test_limit를_안_주면_상한값이_들어가고_준_값은_그대로_간다"
_D_SIX, _D_KAFKA, _D_CODE = _DT + "test_동시에_여섯을_불러도_사이트당_둘이고_다른_사이트는_따로다", _DT + "test_kafka는_사이트당_하나이고_사이트_자리_안에서다", _DT + "test_code는_사이트와_상관없이_프로세스에_둘이고_사이트_자리를_안_쓴다"
_D_BUSY, _D_TIME, _D_WAIT = _DT + "test_차례가_안_오면_busy이고_읽지_않는다", _DT + "test_읽다가_끝나면_시간_초과이고_읽기를_취소하고_자리를_비운다", _DT + "test_전체_시간에_기다린_시간이_든다"
_D_KSEC, _D_CLEAN, _D_QUIT = _DT + "test_kafka_읽기는_따로_짧고_차례를_기다린_시간은_안_든다", _DT + "test_정리가_긴_읽기는_답을_안_늦추고_자리는_정말_끝나야_빈다", _DT + "test_부른_쪽이_그만두면_읽기도_그만두고_감사는_남는다"
_D_BYTES, _D_OK = _DT + "test_결과의_JSON이_상한을_넘으면_거절하고_딱_상한은_통과한다", _DT + "test_성공은_데이터와_관측_시각과_잘림을_싣고_source에_주소가_없다"
_D_NAME, _D_ADDR, _D_NONE = _DT + "test_못_붙음과_시간_초과의_글에는_예외_이름만_남는다", _DT + "test_다른_실패의_글에서도_주소_꼴은_가린다", _DT + "test_코드가_없는_실패는_failed이고_파일과_줄은_안_가린다"
_D_SAFE, _D_AUD, _D_MASK = _DT + "test_던지지_않는다", _DT + "test_감사는_부를_때마다_한_번이고_거절도_남고_데이터는_안_남는다", _DT + "test_감사는_비밀_이름의_인자를_가리고_문자열을_200자에서_자른다"
_D_BROKEN, _D_ARGS, _D_OPEN = _DT + "test_감사가_실패해도_결과는_돌려주고_stderr에_한_줄이다", _DT + "test_모르는_인자와_모자란_인자와_객체가_아닌_것은_틀린_요청이다", _DT + "test_안_연_것은_나가지_않고_틀린_요청이다"
_D_OVER = _DT + "test_상한을_넘은_limit는_줄이라고_하고_나가지_않는다"
_D_17, _D_ALLK, _D_ROWS = _DT + "test_여는_것은_정확히_열일곱이고_전부_등재된_읽기다", _DT + "test_연_kafka_읽기는_전부_차례와_시간과_크기를_지킨다", _DT + "test_감사의_rows는_읽은_건수다"
_DR_PAIR = _DR + "test_앞뒤가_안_맞는_답은_만들_수_없다"
CASES += [
 ("등재된 읽기를 전부 연다", D_, "if not isinstance(action, str) or action not in OPEN:", "if not isinstance(action, str) or action not in ACTIONS:", [_D_OPEN]),
 ("여는 목록에 rest가 슬쩍 든다", D_, '"kafka.offsets",\n', '"kafka.offsets", "rest.query",\n', [_D_17, _D_OPEN]),
 ("code.read가 열린다", D_, '"code.services", "code.flow",', '"code.services", "code.read", "code.flow",', [_D_17, _D_OPEN]),
 ("code.config가 열린다", D_, '"code.services", "code.flow",', '"code.services", "code.config", "code.flow",', [_D_17, _D_OPEN]),
 ("code.grep이 열린다", D_, '"code.services", "code.flow",', '"code.services", "code.grep", "code.flow",', [_D_17, _D_OPEN]),
 ("kafka.message_at이 닫힌다", D_, '"kafka.tail", "kafka.message_at",', '"kafka.tail",', [_D_17]),
 ("등재 표의 새 줄을 아무도 안 정한다", ROOT / "src/domain/actions.py", '    "kafka.count_type":    (', '    "kafka.lag": ("kafka", "lag", (), ()),\n    "kafka.count_type":    (', [_DT + "test_등재된_읽기는_열었거나_닫았다"]),
 ("tail 말고는 kafka 차례를 안 센다", D_, 'return (kafka, seat) if action.startswith("kafka.") else', 'return (kafka, seat) if action == "kafka.tail" else', [_D_ALLK]),
 ("tail 말고는 kafka의 시간을 안 건다", D_, 'if action.startswith("kafka.") and self._limits', 'if action == "kafka.tail" and self._limits', [_D_ALLK]),
 ("흐름의 답에 설정 줄의 원문이 실린다", ROOT / "src/knowledge/flow.py", "             f\"{e.get('source_file', '?')}:{e.get('source_location', '?')}\"\n             for e in ranked[:limit]]", "             f\"{e.get('source_file', '?')}:{e.get('source_location', '?')} {e.get('text', '')}\"\n             for e in ranked[:limit]]", [_DT + "test_연_코드_읽기는_설정과_코드의_줄을_안_내보낸다"]),
 ("글자가 아닌 action에 던진다", D_, "if not isinstance(action, str) or action not in OPEN:", "if action not in OPEN:", [_D_OPEN]),
 ("객체가 아닌 params를 그대로 쓴다", D_, "        if not isinstance(params, dict):\n            return \"bad_request\"", "        if False:\n            return \"bad_request\"", [_D_ARGS]),
 ("모르는 인자를 그냥 넘긴다", D_, "        if problem is not None:\n", "        if False:\n", [_D_ARGS]),
 ("없는 시스템을 안 가른다", D_, "if getattr(site_tools.adapters, system) is None:", "if False:", [_DT + "test_그_사이트에_없는_시스템은_틀린_요청이다"]),
 ("limit가 참·거짓이어도 통과한다", D_, "isinstance(limit, bool) or not isinstance(limit, int) or limit < 1", "not isinstance(limit, int) or limit < 1", [_D_LIMIT]),
 ("limit 0이 통과한다", D_, "not isinstance(limit, int) or limit < 1", "not isinstance(limit, int) or limit < 0", [_D_LIMIT]),
 ("틀린 limit를 줄이라고 한다", D_, 'return "bad_request", f"limit는 1 이상의', 'return "rejected_limit", f"limit는 1 이상의', [_D_LIMIT]),
 ("상한을 넘은 limit를 틀린 요청이라고 한다", D_, 'return "rejected_limit", f"limit={limit}은 상한', 'return "bad_request", f"limit={limit}은 상한', [_D_OVER]),
 ("틀린 limit를 보낸 그대로 안 보인다", D_, "{_text(json.dumps(limit, ensure_ascii=False, default=str))}", "{_text(limit)}", [_D_LIMIT]),
 ("상한을 넘은 소수를 줄이라고 한다", D_, "isinstance(limit, bool) or not isinstance(limit, int) or limit < 1", "isinstance(limit, bool) or not isinstance(limit, (int, float)) or limit < 1", [_D_LIMIT]),
 ("문이 상한 넘는 limit를 안 막는다", D_, "if most is not None and limit > most:", "if False:", [_D_OVER]),
 ("딱 상한인 limit도 막는다", D_, "if most is not None and limit > most:", "if most is not None and limit >= most:", [_D_FILL]),
 ("limit를 안 준 것을 그대로 넘긴다", D_, '{**params, "limit": most}', "params", [_D_FILL]),
 ("준 limit를 상한값으로 덮는다", D_, 'return params if most is None or "limit" in params else', "return params if most is None else", [_D_FILL]),
 ("부른 쪽의 params를 고친다", D_, 'return params if most is None or "limit" in params else {**params, "limit": most}', 'params.update({"limit": most} if most is not None and "limit" not in params else {})\n        return params', [_D_FILL]),
 ("사이트 자리를 안 센다", D_, 'return (kafka, seat) if action.startswith("kafka.") else (seat,)', 'return (kafka,) if action.startswith("kafka.") else ()', [_D_SIX]),
 ("사이트들이 자리를 나눠 쓴다", D_, "        if site not in self._seats:\n", "        site = \"\"\n        if site not in self._seats:\n", [_D_SIX]),
 ("kafka 차례를 안 센다", D_, 'return (kafka, seat) if action.startswith("kafka.") else (seat,)', "return (seat,)", [_D_KAFKA]),
 ("사이트 자리를 먼저 잡는다", D_, "return (kafka, seat) if", "return (seat, kafka) if", [_D_KAFKA]),
 ("kafka가 사이트 자리를 안 쓴다", D_, "return (kafka, seat) if", "return (kafka,) if", [_D_KAFKA]),
 ("코드 읽기가 사이트 자리를 쓴다", D_, '        if action.startswith("code."):\n            return (self._code,)', '        if False:\n            return (self._code,)', [_D_CODE]),
 ("코드 읽기를 안 센다", D_, "            return (self._code,)", "            return ()", [_D_CODE]),
 ("차례가 안 온 것을 시간 초과라고 한다", D_, 'self._error("busy", ', 'self._error("site_timeout", ', [_D_BUSY]),
 ("차례를 끝없이 기다린다", D_, "timeout=seconds, return_when=asyncio.FIRST_COMPLETED", "timeout=seconds + 2, return_when=asyncio.FIRST_COMPLETED", [_D_WAIT, _DT + "test_정리가_긴_읽기는_답을_안_늦추고_자리는_정말_끝나야_빈다"]),
 ("기다린 시간을 전체에 안 넣는다", D_, "left = max(0.0, deadline - loop.time())", "left = seconds", [_D_WAIT]),
 ("시간이 지난 읽기를 취소하지 않는다", D_, "            task.cancel()                                          # 끝났으면 아무 일도 없다", "            pass", [_D_TIME]),
 ("kafka 읽기를 따로 안 끊는다", D_, 'if action.startswith("kafka.") and self._limits.kafka_seconds < left:', "if False:", [_D_KSEC]),
 ("모든 읽기에 kafka의 시간을 건다", D_, 'if action.startswith("kafka.") and self._limits.kafka_seconds < left:', "if self._limits.kafka_seconds < left:", [_D_KSEC]),
 ("취소한 읽기의 정리를 기다려 답한다", D_, "            await asyncio.wait({task}, timeout=left)\n", "            try:\n                await asyncio.wait_for(task, left)\n            except asyncio.TimeoutError:\n                return self._error(\"site_timeout\", f\"{seconds:g}초({which})\", site=site, source=source)\n", [_D_CLEAN]),
 ("정리가 안 끝났는데 자리를 비운다", D_, "            turn.set_result(None)\n            return await run_action(site_tools.adapters, action, params, clock=self._clock)", "            turn.set_result(None)\n        return await run_action(site_tools.adapters, action, params, clock=self._clock)", [_D_CLEAN]),
 ("안에서 취소된 읽기를 그대로 올린다", D_, "            if task.cancelled():  ", "            if False:  ", [_D_SAFE]),
 ("그만둔 부름의 감사가 없다", D_, "            self._record(caller=caller, action=action, site=site, params=params, result=result,", "            result is None or self._record(caller=caller, action=action, site=site, params=params, result=result,", [_D_QUIT]),
 ("결과 크기를 글자로 잰다", D_, "size, most = len(raw),", 'size, most = len(raw.decode("utf-8")),', [_D_BYTES]),
 ("못 적는 글자를 그대로 싣는다", D_, 'default=str).encode("utf-8", "replace")', 'default=str).encode("utf-8", "surrogatepass")', [_D_OK]),
 ("데이터의 모양이 다르면 감사가 빠진다", D_, "    if isinstance(data, dict) and field in data and isinstance(data[field], (list, dict, type(None))):\n", "    if field:\n", [_D_ROWS]),
 ("파티션 수를 하나로 센다", D_, '"kafka.group_offsets": "partitions", "kafka.offsets": "partitions", ', "", [_D_ROWS]),
 ("없는 메시지를 한 건으로 센다", D_, ', "kafka.message_at": "message"}', "}", [_D_ROWS]),
 ("딱 상한인 결과도 거절한다", D_, "        if size > most:\n", "        if size >= most:\n", [_D_BYTES]),
 ("큰 결과를 그대로 준다", D_, "        if size > most:\n", "        if False:\n", [_D_BYTES]),
 ("어댑터의 source를 내보낸다", D_, 'return ToolResult(status="ok", site=site, source=source,', 'return ToolResult(status="ok", site=site, source=got.source,', [_D_OK]),
 ("실패에 어댑터의 source를 싣는다", D_, "self._error(code, _public(got.error, code, action), site=site, source=source,", "self._error(code, _public(got.error, code, action), site=site, source=got.source,", [_D_NAME]),
 ("잘린 답을 다 봤다고 한다", D_, "complete=seen.complete, truncated_reason=seen.truncated_reason,", "complete=True,", [_D_OK]),
 ("잘린 답에 다음 할 일을 안 적는다", D_, "next_step=None if seen.complete else _PARTIAL_OF.get(action, _PARTIAL)", "next_step=None", [_D_OK]),
 ("관측 시각을 지금으로 적는다", D_, "source=source, observed_at=seen.observed_at, complete=", "source=source, observed_at=self._clock(), complete=", [_D_OK]),
 ("잰 글이 아닌 원본을 싣는다", D_, "data=json.loads(raw, parse_constant=str)", "data=got.data", [_D_OK]),
 ("NaN을 그대로 싣는다", D_, "json.loads(raw, parse_constant=str)", "json.loads(raw)", [_D_SAFE]),
 ("못 붙은 글을 그대로 내보낸다", D_, "    if code in _NO_ADDRESS:\n", "    if False:\n", [_D_NAME]),
 ("시간 초과의 글을 그대로 내보낸다", D_, ', "site_timeout": "제때 안 끝났다"}', "}", [_D_NAME]),
 ("프록시 쪽 예외 이름을 안 남긴다", D_, 'r"(?:^|원 |프록시 )([A-Za-z_]', 'r"(?:^|원 )([A-Za-z_]', [_D_NAME]),
 ("다른 실패의 글에서 주소를 안 가린다", D_, '_ADDRESS.sub("<주소>", error) ', "error ", [_D_ADDR]),
 ("괄호에 든 호스트를 안 가린다", D_, r"""\('[^']*', ?\d+[^)]*\)|""", "", [_D_ADDR]),
 ("코드 읽기의 파일·줄을 주소로 가린다", D_, 'return error if action.startswith("code.") else', "return", [_D_NONE]),
 ("코드 없는 실패에서 던진다", D_, 'code = got.error_code or "failed"', "code = got.error_code", [_D_NONE]),
 ("던진 예외의 글을 내보낸다", D_, 'f"도구가 던졌다 — {type(exc).__name__}", site=site, source=_text(action))', 'f"도구가 던졌다 — {exc!r}", site=site, source=None)', [_D_SAFE]),
 ("거절은 감사에 안 남긴다", D_, "            self._record(caller=caller, action=action, site=site, params=params, result=result,", "            result.error_code == \"bad_request\" or self._record(caller=caller, action=action, site=site, params=params, result=result,", [_D_AUD]),
 ("감사에 데이터를 넣는다", D_, '"rows": _rows(action, result.data) if', '"rows": result.data if', [_D_AUD]),
 ("kafka의 건수를 하나로 센다", D_, '        data = data[field]\n', "        pass\n", [_D_AUD, _D_ROWS]),
 ("실패를 0건으로 적는다", D_, 'result.status == "ok" else None, "ms": ms})', 'result.status == "ok" else 0, "ms": ms})', [_D_AUD]),
 ("감사에 넣은 상한값을 안 적는다", D_, "                params = self._with_limit(action, params)\n                result = await self._read(site_tools, action, params, site=site)", "                result = await self._read(site_tools, action, self._with_limit(action, params), site=site)", [_D_AUD]),
 ("비밀 이름을 대소문자대로만 본다", D_, 'r"pass|secret|token|credential|pwd", re.IGNORECASE', 'r"pass|secret|token|credential|pwd"', [_D_MASK]),
 ("pwd를 비밀로 안 본다", D_, "|credential|pwd", "|credential", [_D_MASK]),
 ("인자의 안쪽은 안 가린다", D_, "_masked(v, depth + 1) for k, v in value.items()", "v for k, v in value.items()", [_D_MASK]),
 ("목록 안의 비밀을 안 가린다", D_, "        return [_masked(v, depth + 1) for v in value]", "        return list(value)", [_D_MASK]),
 ("긴 글을 다 적는다", D_, "return str(value)[:_MAX_TEXT]", "return str(value)", [_D_MASK]),
 ("깊은 인자를 끝까지 따라간다", D_, "and depth >= _MAX_DEPTH", "and False", [_D_MASK]),
 ("객체가 아닌 params의 내용을 적는다", D_, '_masked(params) if isinstance(params, dict) else "(객체가 아니다)"', "_masked(params)", [_D_MASK]),
 ("감사가 막히면 결과를 못 받는다", D_, "        except Exception as exc:                                   # noqa: BLE001 — 감사가 막혀도", "        except ValueError as exc:                                  # noqa: BLE001 — 감사가 막혀도", [_D_BROKEN]),
 ("감사 실패를 말하지 않는다", D_, "                print(f\"감사 기록 실패", "                str(f\"감사 기록 실패", [_D_BROKEN]),
 ("busy에 다음 할 일이 없다", D_, '    "busy": "읽지 못했다 — 잠시 뒤 같은 인자로 다시 부른다",\n', "", [_DT + "test_다음에_할_일이_코드마다_있다"]),
 ("busy가 코드에 없다", L_EV, '    "busy",   ', "    # ", [_DR + "test_맞는_답"]),
 ("실패에 코드가 없어도 된다", D_TR, "not (self.error and self.error_code)", "not self.error", [_DR_PAIR]),
 ("실패를 다 봤다고 적는다", D_TR, 'if self.status == "error" and self.complete:', "if False:", [_DR_PAIR]),
 ("성공에 오류 글이 실린다", D_TR, 'if self.status == "ok" and (self.error or self.error_code):', "if False:", [_DR_PAIR]),
 ("잘렸는데 까닭이 없어도 된다", D_TR, 'if self.status == "ok" and self.complete == bool(self.truncated_reason):', "if False:", [_DR_PAIR]),
 ("그만 기다려도 git이 돈다", D_GIT, "                    proc.kill()\n", "                    pass\n", ["tests/infrastructure/test_git_reader.py::test_그만_기다리면_git도_죽는다"]),
 ("CLI가 상한을 어댑터에 안 준다", D_MAIN, "seeds=seeds,\n                          limits=limits)", "seeds=seeds)", [_DC + "test_app의_상한이_어댑터와_문에_다_간다"]),
 ("CLI가 app의 상한을 안 읽는다", D_MAIN, "    limits = load_app_config(args.config_root, env=env).tools\n", "    from src.config.schema_tools import ToolLimits\n    limits = ToolLimits()\n", [_DC + "test_app의_상한이_어댑터와_문에_다_간다", "tests/config/test_dead_settings.py::test_읽는_곳이_없는_설정_항목은_없다"]),
 ("CLI의 감사가 stdout에 섞인다", D_MAIN, "print(json.dumps(record, ensure_ascii=False), file=sys.stderr)", "print(json.dumps(record, ensure_ascii=False))", [_DC + "test_읽은_것은_stdout에_감사는_stderr에_나온다"]),
 ("CLI가 실패에도 0으로 끝난다", D_MAIN, 'return 0 if result.status == "ok" else 1', "return 0", [_DC + "test_거절도_JSON이고_종료_코드가_1이고_감사가_남는다"]),
 ("CLI가 JSON이 아닌 인자에 죽는다", D_MAIN, "    except (ValueError, RecursionError):\n        params = args.params", "    except KeyError:\n        params = args.params", [_DC + "test_거절도_JSON이고_종료_코드가_1이고_감사가_남는다"]),
 ("CLI의 감사가 재생 시각을 적는다", D_MAIN, "door = ToolDoor(limits, _wall_clock(args, env),", "door = ToolDoor(limits, _clock(args, env),", [_DC + "test_재생의_관측_시각은_뜬_시각이고_감사는_지금이다"]),
 ("다른 명령이 상한을 준다", D_MAIN, "clock=clock, seeds=seeds)\n        code, services, flow_graph = tools.code", "clock=clock, seeds=seeds, limits=None)\n        code, services, flow_graph = tools.code", ["tests/toolkit/test_assemble.py::test_상한은_도구_쪽만_준다"]),
]

# ── 1-3b — 잘린 답의 다음 할 일, `tail`의 거짓 "다 봤다" ──
_D_CUT = _DT + "test_잘린_답의_다음_할_일은_읽기마다_다르다"
_KT = "tests/infrastructure/test_kafka_inspector.py::"
_K_STUB = _KT + "test_가짜_tail도_진짜와_같은_자리에서_잘렸다고_한다"
_K_LEFT, _K_OLD = _KT + "test_tail은_나눠_읽어_limit에_못_미쳐도_남은_것이_있으면_그렇다고_적는다", _KT + "test_tail이_전부터_적던_까닭은_그대로다"
CASES += [
 ("잘린 답에 다 같은 말을 한다", D_, "_PARTIAL_OF.get(action, _PARTIAL)", "_PARTIAL", [_D_CUT]),
 ("잘린 tail에 범위를 좁히라고 한다", D_, '    "kafka.tail": "끝에서 일부만', '    "kafka.tail_": "끝에서 일부만', [_D_CUT]),
 ("잘린 scan에 범위를 좁히라고만 한다", D_, '    "redis.scan": "전부가 아니다', '    "redis.scan_": "전부가 아니다', [_D_CUT]),
 ("다 본 답에도 다음 할 일을 적는다", D_, "next_step=None if seen.complete else _PARTIAL_OF.get(action, _PARTIAL)", "next_step=_PARTIAL_OF.get(action, _PARTIAL)", [_D_CUT]),
 ("나눠 읽고 남은 것이 있어도 다 읽었다고 한다", KI, "            left = any(ends[tp] - begins[tp] > per_partition for tp in tps)\n", "            left = False\n", [_K_LEFT]),
 ("모든 파티션에 남아야 남았다고 한다", KI, "left = any(ends[tp] - begins[tp] > per_partition", "left = all(ends[tp] - begins[tp] > per_partition", [_K_LEFT]),
 ("몫만큼 딱 읽은 파티션을 남았다고 한다", KI, "left = any(ends[tp] - begins[tp] > per_partition", "left = any(ends[tp] - begins[tp] >= per_partition", [_K_LEFT]),
 ("지워진 앞쪽을 남은 것으로 센다", KI, "left = any(ends[tp] - begins[tp] > per_partition", "left = any(ends[tp] > per_partition", [_K_LEFT]),
 ("남은 까닭에 파티션당 건수 대신 limit를 적는다", KI, 'f"파티션마다 끝에서 {per_partition}건까지만"', 'f"파티션마다 끝에서 {limit}건까지만"', [_K_LEFT]),
 ("limit를 채운 tail의 글이 바뀐다", KI, """                                  else f"끝에서 {limit}건만" if len(messages) >= limit
                                  else f"파티션마다 끝에서 {per_partition}건까지만" if left else None))""", """                                  else f"파티션마다 끝에서 {per_partition}건까지만" if left
                                  else f"끝에서 {limit}건만" if len(messages) >= limit else None))""", [_K_OLD]),
 ("가짜 tail이 잘려도 다 봤다고 한다", L_ST, 'truncated_reason=f"끝에서 {limit}건만" if len(want) >= limit else None)', "truncated_reason=None)", [_K_STUB]),
 ("가짜 tail은 딱 limit건이면 다 봤다고 한다", L_ST, 'f"끝에서 {limit}건만" if len(want) >= limit else', 'f"끝에서 {limit}건만" if len(want) > limit else', [_K_STUB]),
 ("가짜 tail이 늘 잘렸다고 한다", L_ST, 'f"끝에서 {limit}건만" if len(want) >= limit else None', 'f"끝에서 {limit}건만"', [_K_STUB]),
 ("덜 온 tail의 글이 바뀐다", KI, '더 있을 수 있다" if short\n', '더 있을 수 있다" if short and not left\n', [_K_OLD]),
]

assert len(CASES) >= 2149, f"케이스가 {len(CASES)}개뿐이다 — 붙이려던 것이 안 붙었나"

bad = []
for label, path, old, new, tests in CASES:
    src = path.read_text(encoding="utf-8")
    if old not in src:
        bad.append(f"{label}: 자리 못 찾음"); print(f"???  {label}"); continue
    _ORIGINAL[path] = src
    path.write_text(src.replace(old, new, 1), encoding="utf-8")
    # 앞 케이스가 되돌린 원본을 **다른** 케이스의 테스트가 같은 초에 컴파일해 뒀을 수 있다 — 길이까지 같은 변이는 그 캐시로 돌아 초록이 된다.
    _drop_pyc(path)
    try:
        done = subprocess.run([".venv/bin/python", "-m", "pytest", "-q", *tests],
                              cwd=ROOT, capture_output=True, text=True)
    finally:
        path.write_text(src, encoding="utf-8")
        _drop_pyc(path)
        _ORIGINAL.pop(path, None)
    tail = done.stdout.strip().splitlines()[-1] if done.stdout.strip() else "(출력 없음)"
    # RED는 "테스트가 실패했다"(1)뿐이다. 4(잘못된 테스트 id)·5(수집 0건)도 0이 아니라서,
    # 이름이 바뀐 테스트를 가리키는 케이스가 조용히 RED로 통과한 적이 있다.
    ok = done.returncode == 1
    print(f"{'RED ' if ok else '초록!'} {label} — {tail}")
    if not ok: bad.append(f"{label}: 지웠는데 통과")
print()
print(f"총 {len(CASES)}가지 — " + ("모두 RED" if not bad else "문제:\n  " + "\n  ".join(bad)))

# **되돌리기가 실제로 됐는지 확인한다.** 스윕이 소스를 건드리므로, 여기서
# 안 보면 망가진 채로 커밋될 수 있다 — 그건 스윕이 막으려던 것보다 나쁘다.
dirty = subprocess.run(["git", "status", "--porcelain", "src", "tests", "config", "tools"], cwd=ROOT,
                       capture_output=True, text=True, encoding="utf-8",
                       errors="replace").stdout.strip()
if dirty:
    print("\n⚠ 작업 트리가 깨끗하지 않다 — 스윕이 되돌리지 못했거나 원래 수정이 있었다:")
    print("  " + dirty.replace("\n", "\n  "))
sys.exit(1 if bad else 0)
