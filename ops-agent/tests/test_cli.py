"""CLI 경계 — 어느 사이트를 볼 것인가를 어떻게 정하는가.

여기서 틀리면 **다른 법인의 Redis를 들여다본다.** 그건 에러가 아니라 조용히
잘못된 답이라서, 사람이 알아채기까지 오래 걸린다.
"""
import json

import pytest

from src.__main__ import _resolve_site, parse_args

ENV = {"REDIS_PASSWORD": "hunter2"}


@pytest.fixture
def config_root(tmp_path):
    root = tmp_path / "config"
    (root / "gbm").mkdir(parents=True)
    (root / "fct" / "gumi").mkdir(parents=True)
    (root / "fct" / "sevt").mkdir(parents=True)
    (root / "app.json").write_text('{"timezone": "Asia/Seoul"}', encoding="utf-8")
    (root / "registry.json").write_text(json.dumps({"sites": [
        {"gbm": "mx", "fct": "gumi"}, {"gbm": "mx", "fct": "sevt"}]}), encoding="utf-8")
    (root / "gbm" / "common.json").write_text(
        json.dumps({"infra": {"redis": {"db": 0, "password": "${REDIS_PASSWORD}"}}}),
        encoding="utf-8")
    for fct in ("gumi", "sevt"):
        (root / "fct" / fct / "mx.json").write_text(
            json.dumps({"infra": {"redis": {"url": f"redis://{fct}:6379"}}}), encoding="utf-8")
    return root


def _parse(*argv):
    """프로덕션과 **같은 입구**를 쓴다 — build_parser를 직접 부르면 병합 단계를
    건너뛰어, 실제로 깨지는 조합이 테스트에서는 통과한다."""
    return parse_args(list(argv))


# ── --gbm/--fct의 위치 ────────────────────────────────────────────────

def test_하위_명령_앞에_써도_된다(config_root):
    args = _parse("--gbm", "mx", "--fct", "sevt", "peek", "redis", "--key", "k")
    site, _ = _resolve_site(config_root, args, ENV)
    assert str(site.site) == "mx/sevt"


def test_하위_명령_뒤에_써도_된다(config_root):
    """argparse의 전역 옵션은 원래 앞에만 온다. 사람은 뒤에 쓰는 쪽이 자연스럽다."""
    args = _parse("peek", "redis", "--key", "k", "--gbm", "mx", "--fct", "sevt")
    site, _ = _resolve_site(config_root, args, ENV)
    assert str(site.site) == "mx/sevt"


def test_뒤에_안_쓰면_앞의_값이_살아_있다(config_root):
    # 같은 dest를 양쪽에 달면 하위 파서의 "안 줬음"이 전역 값을 덮어쓰는 파이썬
    # 버전이 있다 — Linux는 통과하고 Windows에서 깨졌던 지점이다.
    args = _parse("--gbm", "mx", "--fct", "gumi", "peek", "redis", "--key", "k")
    assert (args.gbm, args.fct) == ("mx", "gumi")


def test_양쪽에_다_쓰면_뒤가_이긴다(config_root):
    args = _parse("--fct", "gumi", "peek", "redis", "--key", "k", "--fct", "sevt")
    assert args.fct == "sevt"
    site, _ = _resolve_site(config_root, args, ENV)
    assert str(site.site) == "mx/sevt"


def test_어느_위치든_같은_결과다(config_root):
    """argparse 내부 동작에 기대지 않는다는 것을 양쪽으로 확인한다."""
    before, _ = _resolve_site(config_root,
                              _parse("--fct", "sevt", "peek", "redis", "--key", "k"), ENV)
    after, _ = _resolve_site(config_root,
                             _parse("peek", "redis", "--key", "k", "--fct", "sevt"), ENV)
    assert str(before.site) == str(after.site) == "mx/sevt"


def test_doctor와_config_show에도_붙는다(config_root):
    for argv in (("doctor", "--fct", "sevt"), ("config", "show", "--fct", "sevt")):
        site, _ = _resolve_site(config_root, _parse(*argv), ENV)
        assert str(site.site) == "mx/sevt"


# ── 좁히기 ───────────────────────────────────────────────────────────

def test_한쪽만_줘도_유일하면_통한다(config_root):
    # 사업부가 mx뿐이면 --fct만으로 충분하다.
    site, _ = _resolve_site(config_root, _parse("peek", "redis", "--fct", "sevt"), ENV)
    assert str(site.site) == "mx/sevt"


def test_활성_사이트가_하나면_생략해도_된다(tmp_path, config_root):
    (config_root / "registry.json").write_text(
        json.dumps({"sites": [{"gbm": "mx", "fct": "gumi"},
                              {"gbm": "mx", "fct": "sevt", "enabled": False}]}),
        encoding="utf-8")
    site, _ = _resolve_site(config_root, _parse("peek", "redis"), ENV)
    assert str(site.site) == "mx/gumi"


def test_좁혀지지_않으면_임의로_고르지_않고_묻는다(config_root):
    with pytest.raises(SystemExit) as caught:
        _resolve_site(config_root, _parse("peek", "redis"), ENV)
    message = str(caught.value)
    assert "mx/gumi, mx/sevt" in message
    assert "--gbm mx --fct gumi" in message, "따라 칠 수 있는 예가 있어야 한다"


def test_없는_사이트는_등록된_것을_알려준다(config_root):
    with pytest.raises(SystemExit) as caught:
        _resolve_site(config_root, _parse("peek", "redis", "--fct", "없는법인"), ENV)
    assert "registry에 없는 사이트" in str(caught.value)
    assert "mx/gumi" in str(caught.value)


def test_고른_사이트의_설정이_실제로_다르다(config_root):
    gumi, _ = _resolve_site(config_root, _parse("peek", "redis", "--fct", "gumi"), ENV)
    sevt, _ = _resolve_site(config_root, _parse("peek", "redis", "--fct", "sevt"), ENV)
    assert gumi.infra.redis.url != sevt.infra.redis.url
    assert gumi.infra.redis.db == sevt.infra.redis.db == 0   # 공통 층은 같다


# ── 구조 불변식: argparse 내부 동작에 기대지 않는다 ─────────────────────

def _subparser_actions():
    from src.__main__ import build_parser
    parser = build_parser()
    choices = {}
    for action in parser._actions:                              # noqa: SLF001
        if hasattr(action, "choices") and isinstance(action.choices, dict):
            choices.update(action.choices)
    return choices


def test_하위_명령의_사이트_옵션은_전역과_dest를_공유하지_않는다():
    """dest를 공유하면 값을 합치는 일이 **argparse 내부 동작**에 달린다.

    하위 파서의 결과를 부모 namespace에 합치는 방식이 파이썬 버전 사이에서
    바뀌었고, 그래서 같은 dest를 쓰면 어떤 버전에서는 하위 파서의 "안 줬음"이
    전역에서 받은 값을 덮어쓴다. 실제로 Linux는 통과하고 Windows(다른 파이썬)에서
    다섯 개가 깨졌다.

    "나중에 누가 단순화하려고 dest를 합치는 것"을 막기 위해 구조로 못 박는다.
    """
    offenders = []
    for name, sub in _subparser_actions().items():
        for action in sub._actions:                              # noqa: SLF001
            if action.dest in ("gbm", "fct"):
                offenders.append(f"{name}.{action.dest}")
    assert not offenders, (
        f"하위 명령이 전역과 같은 dest를 쓴다 — {offenders}. "
        "gbm_sub/fct_sub로 분리하고 _merge_site_options가 합쳐야 한다")


def test_사이트_옵션은_앞뒤_양쪽에서_받아들여진다():
    """파싱만 본다 — config가 없어도 도는 테스트라 원인 구분에 쓸 수 있다."""
    assert _parse("--fct", "gumi", "doctor").fct == "gumi"
    assert _parse("doctor", "--fct", "gumi").fct == "gumi"
    assert _parse("--gbm", "mx", "peek", "redis", "--key", "k").gbm == "mx"
    assert _parse("peek", "redis", "--key", "k", "--gbm", "mx").gbm == "mx"


# ── 명령이 실제로 돌아가는가 (import 누락류를 잡는다) ────────────────────

@pytest.fixture
def echo_config(tmp_path):
    """네트워크를 안 타는 llm 설정 — 명령 배선만 본다."""
    root = tmp_path / "config"
    (root / "gbm").mkdir(parents=True)
    (root / "fct" / "gumi").mkdir(parents=True)
    (root / "app.json").write_text(json.dumps({
        "timezone": "Asia/Seoul",
        "llm": {"adapter": "echo", "model": "dev"}}), encoding="utf-8")
    (root / "registry.json").write_text(
        json.dumps({"sites": [{"gbm": "mx", "fct": "gumi"}]}), encoding="utf-8")
    (root / "fct" / "gumi" / "mx.json").write_text(
        json.dumps({"infra": {"redis": {"url": "redis://h:6379"}}}), encoding="utf-8")
    (root / "scenarios").mkdir()
    (root / "scenarios" / "daily-alarm.json").write_text(json.dumps({
        "kind": "alarm_daily", "title": "일일 알람 리포트",
        "source": {"collection": "alarm", "date_field": "occ_date"},
        "scope": {"gbms": ["mx"], "sites": ["mx/gumi"]}}), encoding="utf-8")
    return root


@pytest.mark.parametrize("argv", [
    ["boot"], ["sites"], ["config", "show"], ["config", "show", "--no-provenance"],
    ["llm", "describe"], ["llm", "ask", "안녕"], ["llm", "check"],
    ["mail", "describe"], ["mail", "send", "--subject", "테스트", "--dry-run"],
    ["mail", "send", "--subject", "테스트"],
    ["peek", "rest", "--list"],
    ["report", "scenarios"], ["report", "window"],
    ["report", "window", "--today", "2026-09-07"],
    ["report", "aggregate", "--today", "2026-09-07"],
])
def test_명령이_끝까지_돌아간다(echo_config, argv, capsys):
    """`llm describe`가 import 누락으로 죽은 적이 있다 — 스키마 테스트로는 안 잡힌다.

    `peek rest --list`는 rest 설정이 없으므로 SystemExit이 정상이다. 그 경우에도
    **NameError나 AttributeError가 아니어야** 한다.
    """
    from src.__main__ import main

    try:
        code = main(["--config-root", str(echo_config), "--env-file", "/dev/null", *argv])
        # 3은 경고 — 이 설정엔 mongodb가 없어 `report aggregate`의 법인이 못 읽힘으로 남는다(`src/report/exit_codes.py`).
        assert code in (0, 1, 3)
    except SystemExit as exit_:
        assert isinstance(exit_.code, (int, str)), f"예상 밖 종료 — {exit_.code!r}"
    out = capsys.readouterr().out
    assert out or argv[0] in ("peek",)


def test_llm_check가_echo로도_결과를_낸다(echo_config, capsys):
    from src.__main__ import main

    main(["--config-root", str(echo_config), "--env-file", "/dev/null", "llm", "check"])
    out = capsys.readouterr().out
    assert "붙는가" in out and "JSON" in out


def test_report_render가_파일을_쓴다(echo_config, tmp_path, capsys):
    """`--out`이 없는 디렉터리를 가리켜도 만들어져야 한다 — 첫 실행이 그 상황이다."""
    from src.__main__ import main

    out = tmp_path / "없던" / "디렉터리" / "report.html"
    code = main(["--config-root", str(echo_config), "--env-file", "/dev/null",
                 "report", "render", "--today", "2026-09-07", "--out", str(out)])
    assert code in (0, 1)
    assert out.exists(), "파일이 안 만들어졌다"
    html = out.read_text(encoding="utf-8")
    assert html.startswith("<!DOCTYPE html>") and html.rstrip().endswith("</html>")
    assert "일일 알람 리포트" in html
    assert "블록" in capsys.readouterr().out


def _set_scenario(config_root, **fields):
    """시나리오 JSON에 항목을 얹는다. 픽스처가 만든 것을 그대로 쓰되 일부만 바꾼다."""
    path = config_root / "scenarios" / "daily-alarm.json"
    body = json.loads(path.read_text(encoding="utf-8"))
    body.update(fields)
    path.write_text(json.dumps(body), encoding="utf-8")


@pytest.fixture
def seeded_config(echo_config, tmp_path):
    """대상에 **안 붙고** 끝까지 도는 설정.

    `echo_config`만으로는 mongodb 설정이 없어 법인이 `skipped`가 되고, 그러면
    종료 코드가 항상 1이라 "실패를 종료 코드로 말한다"를 시험할 수 없다. 여기서는
    mongodb 설정을 주고 **가짜 데이터**(seeds)로 읽게 한다 — factory가 유일한
    전환점이므로 실접속은 일어나지 않는다.
    """
    (echo_config / "fct" / "gumi" / "mx.json").write_text(json.dumps({
        "infra": {"redis": {"url": "redis://h:6379"},
                  "mongodb": {"url": "mongodb://h:27017", "database": "twin"}}}),
        encoding="utf-8")
    seeds = tmp_path / "seeds.json"
    seeds.write_text(json.dumps({"mx/gumi": {"mongo": {"alarm": [
        {"occ_date": f"2026-09-0{day} 09:00:00", "gbm": "mx", "plant": "gumi",
         "part_code": "PN100", "line_code": "P222", "line_name": "조립2라인",
         "scen_id": "S01", "scen_name": "재고 불일치", "status": 0}
        for day in (1, 2, 3, 4)]}}}), encoding="utf-8")
    return echo_config, str(seeds)


def test_report_run이_파일을_쓰고_메일은_꺼져_있어서_건너뛴다(echo_config, tmp_path,
                                                         capsys):
    """스케줄에 걸리는 명령이라 **혼자 끝까지 가야 한다.**

    `echo_config`에는 mail 설정이 없으므로 `mail.enabled=false`다 — 그때도 파일은
    나와야 한다. 메일이 꺼졌다고 리포트가 안 만들어지면 사람이 손으로 확인할
    방법이 없다.
    """
    from src.__main__ import main

    out_dir = tmp_path / "없던" / "디렉터리"
    code = main(["--config-root", str(echo_config), "--env-file", "/dev/null",
                 "report", "run", "--today", "2026-09-07", "--out-dir", str(out_dir)])
    captured = capsys.readouterr()
    # mongodb 설정이 없어 법인을 못 읽었다 — 파일은 나왔으니 실패가 아니라 경고다.
    assert code == 3, captured.err

    written = list(out_dir.glob("*.html"))
    assert written, f"파일이 안 만들어졌다\n{captured.out}\n{captured.err}"
    # 기준일(어제)이 이름에 들어간다 — 매일 덮어쓰면 어제 것을 다시 못 본다.
    assert written[0].name == "daily-alarm-2026-09-04.html", written[0].name
    assert "일일 알람 리포트" in written[0].read_text(encoding="utf-8")
    assert "건너뜀" in captured.out, captured.out


def test_report_run의_제목에_발송일이_들어가고_파일_이름은_기준일이다(echo_config, tmp_path, capsys):
    """받는 쪽 메일함에서 어제 것과 구분돼야 하고, 날짜로 검색이 돼야 한다 — 받는 사람은 메일이 온 날로 찾으므로 제목은 기준일(09-04 금) 다음 평일인
    발송일(09-07 월)이다(메일 ②). 파일 이름은 기준일 그대로다."""
    from src.__main__ import main

    main(["--config-root", str(echo_config), "--env-file", "/dev/null",
          "report", "run", "--today", "2026-09-07",
          "--out-dir", str(tmp_path / "out")])
    out = capsys.readouterr().out

    title = out.split("제목:")[1].splitlines()[0]
    assert "2026-09-07(월)" in title, out
    assert "2026-09-04" not in title, "기준일이 제목에 들어갔다"
    assert "daily-alarm-2026-09-04.html" in out, out


def test_report_run_dry_run은_나갈_요청을_보여준다(seeded_config, tmp_path, capsys):
    """보내기 **전에** 수신자를 눈으로 확인할 수 있어야 한다."""
    from src.__main__ import main

    echo_config, seeds = seeded_config
    app = json.loads((echo_config / "app.json").read_text(encoding="utf-8"))
    app["mail"] = {"enabled": True, "recipients": ["ops@example.com"],
                   "api_base": "https://agent.example.net/api",
                   "agent_id": "a1", "client_key": "hunter1-secret", "pass_key": "hunter2-secret",
                   "user_email": "sender@example.com"}
    (echo_config / "app.json").write_text(json.dumps(app), encoding="utf-8")

    out_dir = tmp_path / "out"
    code = main(["--config-root", str(echo_config), "--env-file", "/dev/null",
                 "report", "run", "--today", "2026-09-07", "--stub-seeds", seeds,
                 "--out-dir", str(out_dir), "--dry-run"])
    captured = capsys.readouterr()

    assert code == 0, captured.err
    assert "보내지 않았다(dry-run)" in captured.out
    assert "ops@example.com" in captured.out
    assert "-secret" not in captured.out, "미리보기에 키가 찍혔다"
    assert "일일 알람 리포트" in captured.out.split("보내지 않았다(dry-run)")[1], "나갈 요청의 제목을 사람이 못 읽는다"
    # 나갈 **요청**을 보여준다 — 어느 Agent로 가는지가 여기서 드러난다.
    assert "agent.example.net/api/a1" in captured.out
    # 본문(HTML 수만 자)까지 쏟으면 정작 봐야 할 수신자가 화면 밖으로 밀린다.
    assert len(captured.out) < 4000, f"미리보기가 본문을 통째로 찍었다({len(captured.out)}자)"
    # dry-run에서도 파일은 쓴다 — 보낼 본문을 열어 봐야 하기 때문이다.
    assert list(out_dir.glob("*.html"))


def test_report_run_no_mail은_메일을_조립하지_않는다(seeded_config, tmp_path, capsys):
    """mail 설정이 깨져 있어도 파일은 나와야 한다 — `--no-mail`이 그 경로다."""
    from src.__main__ import main

    echo_config, seeds = seeded_config
    out_dir = tmp_path / "out"
    code = main(["--config-root", str(echo_config), "--env-file", "/dev/null",
                 "report", "run", "--today", "2026-09-07", "--stub-seeds", seeds,
                 "--out-dir", str(out_dir), "--no-mail"])
    captured = capsys.readouterr()

    assert code == 0, captured.err
    assert list(out_dir.glob("*.html"))
    # 메일에 대한 어떤 결말도 찍히지 않는다 — 조립조차 안 했기 때문이다.
    # (경로 문자열에 "메일"이 들어갈 수 있으므로 결말 문구로 본다)
    for phrase in ("메일 발송", "메일 건너뜀", "메일 실패", "dry-run"):
        assert phrase not in captured.out, f"{phrase!r}가 찍혔다\n{captured.out}"


def test_report_run이_실패를_종료_코드로_말한다(seeded_config, tmp_path, capsys):
    """스케줄러가 조용한 실패를 알아챌 유일한 신호다.

    파일을 쓸 수 없는 자리(디렉터리 자리에 파일이 있다)를 주면 1이어야 한다.
    0을 돌려주면 cron이 "잘 돌았다"고 보고, 리포트가 몇 주 안 나가도 모른다.
    """
    from src.__main__ import main

    echo_config, seeds = seeded_config
    blocked = tmp_path / "out"
    blocked.write_text("이 자리는 파일이다", encoding="utf-8")
    code = main(["--config-root", str(echo_config), "--env-file", "/dev/null",
                 "report", "run", "--today", "2026-09-07", "--stub-seeds", seeds,
                 "--out-dir", str(blocked), "--no-mail"])
    captured = capsys.readouterr()

    assert code == 1, f"파일을 못 썼는데 0을 돌려줬다\n{captured.out}"
    assert "파일을 쓰지 못했다" in captured.out


def test_schedule_list가_다음_발사_시각을_찍는다(seeded_config, capsys):
    """cron 식은 사람이 자주 틀린다. **돌리기 전에** 언제 도는지 볼 수 있어야 한다."""
    from src.__main__ import main

    echo_config, _ = seeded_config
    _set_scenario(echo_config, schedule={"enabled": True, "kind": "cron",
                                         "cron": "0 8 * * 1-5"})

    code = main(["--config-root", str(echo_config), "--env-file", "/dev/null",
                 "schedule", "--list", "--list-count", "3"])
    out = capsys.readouterr().out

    assert code == 0, capsys.readouterr().err
    assert "cron 0 8 * * 1-5" in out
    assert out.count("08:00") == 3, out
    for weekend in ("Sat", "Sun"):
        assert weekend not in out, f"평일만인데 주말이 찍혔다\n{out}"


def test_schedule이_시나리오의_설정을_실제로_쓴다(seeded_config, tmp_path, capsys):
    """config에 적은 주기가 배선까지 닿는지 본다. 끊겨 있어도 프로세스는 멀쩡히
    떠 있고, 리포트만 안 나온다 — 제일 알아채기 어려운 고장이다."""
    from src.__main__ import main

    echo_config, seeds = seeded_config
    _set_scenario(echo_config, schedule={"enabled": True, "kind": "interval",
                                         "interval_seconds": 1, "run_on_start": True})

    code = main(["--config-root", str(echo_config), "--env-file", "/dev/null",
                 "schedule", "--stub-seeds", seeds, "--out-dir", str(tmp_path / "out"),
                 "--no-mail", "--max-runs", "1"])
    out = capsys.readouterr().out

    assert code == 0, out
    assert "1초마다" in out, out
    assert list((tmp_path / "out").glob("*.html")), f"리포트가 안 나왔다\n{out}"
    assert "발사 1회, 실패 0회" in out


def test_schedule이_꺼져_있으면_말하고_끝낸다(seeded_config, capsys):
    """조용히 0을 돌려주면 "떠 있는데 아무것도 안 하는" 프로세스가 된다."""
    from src.__main__ import main

    echo_config, _ = seeded_config
    _set_scenario(echo_config, schedule={"enabled": False})

    code = main(["--config-root", str(echo_config), "--env-file", "/dev/null",
                 "schedule"])
    captured = capsys.readouterr()

    assert code == 1, capsys.readouterr().err
    assert "돌릴 것이 없다" in captured.err


def test_schedule은_config_시간대로_돈다(seeded_config, capsys):
    """`0 8 * * *`이 **어느 8시**인가. 기계의 TZ를 따르면 UTC 파드에서 오후 5시다."""
    from src.__main__ import main

    echo_config, _ = seeded_config
    app = json.loads((echo_config / "app.json").read_text(encoding="utf-8"))
    app["timezone"] = "Asia/Seoul"
    (echo_config / "app.json").write_text(json.dumps(app), encoding="utf-8")
    _set_scenario(echo_config, schedule={"enabled": True, "cron": "0 8 * * *"})

    main(["--config-root", str(echo_config), "--env-file", "/dev/null",
          "schedule", "--list", "--list-count", "1"])
    out = capsys.readouterr().out

    assert "KST" in out, f"시계가 config 시간대가 아니다\n{out}"
    assert "(Asia/Seoul)" in out


def test_app의_output_dir이_실제로_쓰인다(seeded_config, tmp_path, capsys):
    """`--out-dir` 없이 돌리면 **config가 정한 곳**에 쓴다.

    코드에 "output"을 박아 두면 `app.json`의 `output_dir`이 선언만 되고 아무도 안
    읽는 칸이 된다 — 사람이 적어도 아무 일이 안 일어나는데 그 실패는 조용하다.
    `timezone`이 실제로 그랬다.
    """
    from src.__main__ import main

    echo_config, seeds = seeded_config
    declared = tmp_path / "선언한곳"
    app = json.loads((echo_config / "app.json").read_text(encoding="utf-8"))
    app["output_dir"] = str(declared)
    (echo_config / "app.json").write_text(json.dumps(app), encoding="utf-8")

    code = main(["--config-root", str(echo_config), "--env-file", "/dev/null",
                 "report", "run", "--today", "2026-09-07", "--stub-seeds", seeds,
                 "--no-mail"])
    captured = capsys.readouterr()

    assert code == 0, captured.err
    assert (declared / "daily-alarm-2026-09-04.html").exists(), captured.out


def test_report_prompt이_실제로_나갈_프롬프트를_찍는다(echo_config, capsys):
    """검토 도구가 실제와 다른 글을 보여 주면 검토가 무의미하다 — `{max_chars}`가
    그대로 찍히면 치환 누락을 이 도구가 숨긴다."""
    from src.__main__ import main

    (echo_config / "prompts").mkdir()
    (echo_config / "prompts" / "p.txt").write_text(
        "{max_chars}자 이내\n{facts}\n{gbm}", encoding="utf-8")
    body = json.loads(
        (echo_config / "scenarios" / "daily-alarm.json").read_text(encoding="utf-8"))
    body["comment"] = {"enabled": True, "prompt_file": "prompts/p.txt",
                       "max_chars": 333}
    (echo_config / "scenarios" / "daily-alarm.json").write_text(
        json.dumps(body), encoding="utf-8")

    code = main(["--config-root", str(echo_config), "--env-file", "/dev/null",
                 "report", "prompt", "--today", "2026-09-07"])
    captured = capsys.readouterr()
    assert code in (0, 1), captured.err

    # 실패했을 때 **무엇이 찍혔는지** 보여 준다. "치환되지 않았다"만 말하면 다음에
    # 할 수 있는 일이 추측뿐이다 — 사내에서 이 테스트가 깨졌을 때 실제로 그랬다.
    def report(reason: str) -> str:
        return (f"{reason}\n"
                f"--- stdout ({len(captured.out)}자) ---\n{captured.out}\n"
                f"--- stderr ---\n{captured.err}")

    leftovers = [line for line in captured.out.splitlines() if "{" in line and "}" in line]
    assert not leftovers, report(f"치환되지 않은 자리가 찍혔다 — {leftovers}")
    assert "333자 이내" in captured.out, report("상한이 프롬프트에 안 들어갔다")
    assert "허용 숫자" in captured.out, report("허용 목록을 함께 보여야 한다")


def test_트레이스_폴더는_실행마다_비운다(tmp_path):
    """**사내에서 실제로 났다.** 번호가 1부터 다시 시작하므로 짧은 실행 뒤에 긴 실행의
    꼬리(`06-r4-…`)가 남았고, `case trace`가 지난 r4를 이번 r4 앞에 그대로 찍었다."""
    from src.__main__ import _make_tracer

    folder = tmp_path / "c-1"
    folder.mkdir()
    (folder / "06-r4-integrate.md").write_text("지난 실행", encoding="utf-8")
    trace, written = _make_tracer("c-1", folder=folder)
    trace("frame", 0, "물음", "답", None)
    assert not (folder / "06-r4-integrate.md").exists()
    assert [path.name for path in written] == ["01-r0-frame.md"]
    assert "응답:" not in (folder / "01-r0-frame.md").read_text(encoding="utf-8")   # 모르면 안 적는다
    trace("integrate", 1, "물음", None, "APITimeoutError: timed out", latency_s=61.2)
    assert "응답: 61.2초" in (folder / "02-r1-integrate.md").read_text(encoding="utf-8")


def test_case_trace에_brief가_있다():
    from src.__main__ import build_parser

    args = build_parser().parse_args(["case", "trace", "c-1", "--brief"])
    assert args.brief is True


def test_콘솔이_cp949여도_한글과_대시가_안_죽는다(monkeypatch):
    """사내 `code graph … | tee`가 마지막 줄의 `—`에서 UnicodeEncodeError로 죽었다 — 파이프로
    넘기면 Windows는 로케일 인코딩을 탄다. CLI 경계가 UTF-8로 바꿔야 한다."""
    import io
    import sys
    from src.__main__ import main

    raw = io.BytesIO()
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(raw, encoding="cp949"))
    with pytest.raises(SystemExit):
        main(["--help"])
    print("코드 엣지 — 레포 단위다")
    sys.stdout.flush()
    assert "코드 엣지 — 레포 단위다".encode("utf-8") in raw.getvalue()


def test_code_flow_파서():
    from src.__main__ import build_parser

    args = build_parser().parse_args(["code", "flow", "processor", "--to", "sink", "--depth", "2"])
    assert (args.name, args.to, args.depth) == ("processor", "sink", 2)
    assert build_parser().parse_args(["code", "graph"]).run.__name__ == "cmd_code_graph"



def test_llm_describe는_역할별_실효값을_찍고_ask는_역할을_고른다(tmp_path, capsys):
    from src.__main__ import main

    root = tmp_path / "config"
    (root / "gbm").mkdir(parents=True)
    (root / "app.json").write_text(json.dumps({
        "timezone": "Asia/Seoul",
        "llm": {"adapter": "echo", "model": "fast"},
        "llm_roles": {"conclude": {"model": "think", "max_tokens": 4000}}}), encoding="utf-8")
    (root / "registry.json").write_text(json.dumps({"sites": []}), encoding="utf-8")
    assert main(["--config-root", str(root), "--env-file", "/dev/null", "llm", "describe"]) == 0
    out = capsys.readouterr().out
    assert "fast" in out and "conclude" in out and "think" in out and "토큰 4000" in out
    assert "lead" not in out                                           # 기본과 같은 역할은 따로 안 찍는다
    assert main(["--config-root", str(root), "--env-file", "/dev/null", "llm", "ask", "--role", "conclude", "안녕"]) == 0
    assert json.loads(capsys.readouterr().out)["model"] == "think"


# ── R2-2c — Windows 종료 소음(7-2) ──

def test_asyncio_run은_한_곳에서만_부른다():
    """모든 명령이 `_run`을 지난다 — 종료 소음 거름망은 거기 하나뿐이고, 새 명령이 `asyncio.run`을 직접 부르면 그 명령만
    Windows에서 트레이스백을 낸다."""
    from pathlib import Path
    source = Path(__file__).resolve().parents[1].joinpath("src", "__main__.py").read_text(encoding="utf-8")
    assert source.count("asyncio.run(") == 1


def test_run은_루프에_종료_소음_처리기를_단다():
    import asyncio

    from src.__main__ import _run, _shutdown_noise_handler

    async def probe():
        return asyncio.get_running_loop().get_exception_handler()

    assert _run(probe()) is _shutdown_noise_handler


def test_종료_소음_처리기는_transport의_끊김만_거른다():
    from src.__main__ import _shutdown_noise_handler

    calls = []

    class Loop:
        def default_exception_handler(self, context):
            calls.append(context)

    loop = Loop()
    _shutdown_noise_handler(loop, {"message": "Fatal error on transport", "transport": object(),
                                   "exception": ConnectionResetError(10054, "원격 호스트에 의해 강제로 끊겼습니다")})
    _shutdown_noise_handler(loop, {"message": "Fatal error on transport", "transport": object(),
                                   "exception": RuntimeError("Event loop is closed")})
    assert calls == []
    # 태스크의 예외와 다른 종류의 예외는 그대로 — 거름망이 진짜 오류를 삼키면 안 된다.
    _shutdown_noise_handler(loop, {"message": "Task exception was never retrieved", "task": object(),
                                   "exception": ConnectionResetError(10054, "x")})
    _shutdown_noise_handler(loop, {"message": "Fatal error on transport", "transport": object(),
                                   "exception": ValueError("x")})
    assert len(calls) == 2


def test_unraisable_거름망은_proactor_transport의_닫힌_루프만_삼킨다():
    from src.__main__ import _quiet_unraisable

    seen = []
    hook = _quiet_unraisable(seen.append)

    class Unraisable:
        def __init__(self, exc, obj):
            self.exc_type, self.exc_value, self.object = type(exc), exc, obj

    def proactor_del():
        pass
    proactor_del.__qualname__ = "_ProactorBasePipeTransport.__del__"
    hook(Unraisable(RuntimeError("Event loop is closed"), proactor_del))
    hook(Unraisable(ConnectionResetError(10054, "x"), proactor_del))
    assert seen == []
    hook(Unraisable(RuntimeError("Event loop is closed"), object()))     # 다른 객체의 같은 메시지는 그대로
    hook(Unraisable(ValueError("x"), proactor_del))
    assert len(seen) == 2


def test_llm_check는_끝에서_한_번만_닫는다(echo_config, capsys, monkeypatch):
    """R2-2c 회귀(사내 10-08): 질문마다 닫아서 둘째 질문부터 Connection error — 모든 모델이 고장난 것처럼 보였다."""
    from src.__main__ import main
    from src.infrastructure import llm_factory

    real = llm_factory.build_llm

    class Counting:
        def __init__(self, inner):
            self.inner, self.closed, self.asked = inner, 0, 0

        async def ask(self, prompt, **kw):
            self.asked += 1
            return await self.inner.ask(prompt, **kw)

        def describe(self):
            return self.inner.describe()

        async def close(self):
            self.closed += 1

    made = []

    def fake_build(cfg, *, clock, **kw):
        made.append(Counting(real(cfg, clock=clock)))
        return made[-1]

    monkeypatch.setattr("src.infrastructure.llm_factory.build_llm", fake_build)
    main(["--config-root", str(echo_config), "--env-file", "/dev/null", "llm", "check"])
    out = capsys.readouterr().out
    assert len(made) == 1 and made[0].asked == 3 and made[0].closed == 1, (made[0].asked, made[0].closed)
    assert "❌" not in out


def test_트레이스가_429_대기_초를_적는다(tmp_path):
    """브리프가 "429 횟수와 대기 초"를 받는다 — 트레이스 파일 머리에 `대기: N초(429)`로 남는다. 안 기다렸으면 안 적는다."""
    from src.__main__ import _make_tracer

    folder = tmp_path / "c-1"
    trace, written = _make_tracer("c-1", folder=folder)
    trace("integrate", 1, "물음", "답", None, 12.5, 48.0)
    text = written[0].read_text(encoding="utf-8")
    assert "응답: 12.5초" in text and "대기: 48.0초(429)" in text
    trace("integrate", 2, "물음", "답", None, 3.0, 0.0)
    assert "대기:" not in written[1].read_text(encoding="utf-8")


def test_종료_소음_처리기는_proactor의_connection_lost_콜백_실패도_거른다():
    """사내 측정 #3(10-08): 10054 트레이스백이 R2-2c 뒤에도 찍혔다. 이 실패는 transport 이벤트가 아니라 **콜백 실패**로 온다 —
    asyncio `Handle._run`은 context에 `message`·`exception`·`handle`만 싣고 `transport` 키가 없다. 실제 Handle로 그 모양을 만든다."""
    import asyncio

    from src.__main__ import _shutdown_noise_handler

    class _ProactorBasePipeTransport:                                    # CPython의 그 이름 — 콜백의 qualname이 이것이 된다
        def _call_connection_lost(self, exc):
            pass

    class Other:
        def _call_connection_lost(self, exc):
            pass

    calls = []

    class Loop:
        def default_exception_handler(self, context):
            calls.append(context)

    real = asyncio.new_event_loop()
    try:
        lost = asyncio.Handle(_ProactorBasePipeTransport()._call_connection_lost, (None,), real)
        other = asyncio.Handle(Other()._call_connection_lost, (None,), real)
        reset = ConnectionResetError(10054, "현재 연결은 원격 호스트에 의해 강제로 끊겼습니다")
        _shutdown_noise_handler(Loop(), {"message": f"Exception in callback {lost!r}", "exception": reset, "handle": lost})
        assert calls == []
        # 같은 예외라도 다른 콜백, 같은 콜백이라도 다른 예외는 그대로 — 거름망이 진짜 오류를 삼키면 안 된다.
        _shutdown_noise_handler(Loop(), {"message": "Exception in callback", "exception": reset, "handle": other})
        _shutdown_noise_handler(Loop(), {"message": "Exception in callback", "exception": ValueError("x"), "handle": lost})
        assert len(calls) == 2
    finally:
        real.close()


def test_트레이스_대기_줄에_근거가_붙는다(tmp_path):
    from src.__main__ import _make_tracer

    trace, written = _make_tracer("c-1", folder=tmp_path / "c-1")
    trace("integrate", 1, "물음", "답", None, 12.5, 30.0, "nextAccessTime")
    assert "대기: 30.0초(429·nextAccessTime)" in written[0].read_text(encoding="utf-8")


def test_트레이스가_스트림_끊김을_적는다(tmp_path):
    """사내 측정 #4의 멈춤 — 받은 글로 읽었는지가 트레이스 머리에 남아야 측정 #5에서 센다."""
    from src.__main__ import _make_tracer

    trace, written = _make_tracer("c-1", folder=tmp_path / "c-1")
    trace("integrate", 1, "물음", '{"tasks": []}', None, 30.4, None, None, "끝 표시 없이 끊김 — 받은 글 13자로 읽었다")
    text = written[0].read_text(encoding="utf-8")
    assert "결과: 읽었다" in text and "스트림: 끝 표시 없이 끊김 — 받은 글 13자로 읽었다" in text
    trace("integrate", 2, "물음", "답", None, 3.0)
    assert "스트림:" not in written[1].read_text(encoding="utf-8")


def test_트레이스가_턴의_조각_수_종료_사유_토큰을_적는다(tmp_path):
    """R3-5d ②(측정 #13 추가분 1): 성공한 턴도 조각 수·종료 사유·usage를 머리에 — 토큰을 모르면(끊긴 스트림) 그렇다고. 셋 다 모르면 줄이 없다."""
    from src.__main__ import _make_tracer

    trace, written = _make_tracer("c-1", folder=tmp_path / "c-1")
    trace("conclude", 3, "물음", "", None, 274.0, None, None, None, {"chunks": 5124, "finish_reason": "length", "input_tokens": 14712, "output_tokens": 5120})
    assert "턴: 조각 5,124 · 종료 length · 토큰 입력 14,712 · 출력 5,120" in written[0].read_text(encoding="utf-8")
    trace("conclude", 3, "물음", None, "StreamChunkTimeoutError: x", 120.0, None, None, None, {"chunks": 664, "finish_reason": "", "input_tokens": 0, "output_tokens": 0})
    assert "턴: 조각 664 · 종료 모름 · 토큰 모름" in written[1].read_text(encoding="utf-8")
    trace("frame", 0, "물음", "답", None, 3.0, None, None, None, {"chunks": 0, "finish_reason": "", "input_tokens": 0, "output_tokens": 0})
    assert "턴:" not in written[2].read_text(encoding="utf-8")


def test_스트림_유휴_경고_줄만_거른다(caplog):
    """사내 측정 #4: stderr에 `langchain_openai.stream_chunk_timeout fired`가 찍혔다 — 그 사실은 트레이스가 이미 적는다. 같은
    로거의 다른 경고는 그대로 둔다."""
    import asyncio
    import logging

    from src.__main__ import _not_stream_stall, _run

    log = logging.getLogger("langchain_openai.chat_models._client_utils")
    log.removeFilter(_not_stream_stall)                       # 앞 테스트가 단 것을 걷는다 — 모든 명령이 지나는 `_run`이 다는지 본다
    _run(asyncio.sleep(0))
    with caplog.at_level(logging.WARNING):
        log.warning("langchain_openai.stream_chunk_timeout fired", extra={"source": "stream_chunk_timeout"})
        log.warning("다른 경고")
    assert [r.getMessage() for r in caplog.records] == ["다른 경고"]



def test_트레이스_턴_줄_끝에_그_턴의_스키마를_적는다(tmp_path):
    """R3-5k ②(측정 #21): `## 짧게` 턴에 스키마가 갔는지 트레이스로 못 봤다 — 턴 통계의 `schema`를 `턴:` 줄 끝에(`case trace`가 그 줄을 그대로 옮긴다).
    통계가 비어도 스키마가 있으면 줄이 선다. 스키마 칸이 없는 옛 통계는 전과 같다."""
    from src.__main__ import _make_tracer

    trace, written = _make_tracer("c-1", folder=tmp_path / "c-1")
    trace("conclude", 4, "물음", "답", None, 9.0, None, None, None,
          {"chunks": 3, "finish_reason": "stop", "input_tokens": 0, "output_tokens": 0, "schema": "concludereply(증거 id 12)"})
    assert "턴: 조각 3 · 종료 stop · 토큰 모름 · 스키마 concludereply(증거 id 12)" in written[0].read_text(encoding="utf-8")
    trace("frame", 0, "물음", "답", None, 3.0, None, None, None, {"chunks": 0, "finish_reason": "", "input_tokens": 0, "output_tokens": 0, "schema": "없음"})
    assert "턴: 조각 0 · 종료 모름 · 토큰 모름 · 스키마 없음" in written[1].read_text(encoding="utf-8")



def test_llm_ab는_판정_트레이스_파일의_병합_주_줄을_넣은_판과_뺀_판으로_묻는다(echo_config, tmp_path, capsys):
    """R3-5k ④(측정 #21 요청): 사내 모델로 사람이 돌리는 측정 명령. `--dry-run`은 뺄 줄만, 병합 주가 없으면 묻지 않고 1. 대역(echo)은 JSON을 못 내니 줄마다
    `못 읽음`이고 요약까지 찍힌다 — 배선만 본다."""
    from src.__main__ import _make_tracer, main

    trace, written = _make_tracer("c-1", folder=tmp_path / "c-1")
    note = "  주: W0: 병합식 w0.py:L9의 키 필드(code ↔ zz)를 가진 행이 한 입력 ref:L1에만 있다(오른쪽 zz 값 전부 None) — 겹침을 못 센다"
    trace("conclude", 3, f"## 사건\n{note}\n## 모은 증거\n- t-1.e1 | x | y", "{}", None, 9.0)
    trace("conclude", 4, "## 사건\n## 모은 증거\n- t-1.e1 | x | y", "{}", None, 9.0)
    base = ["--config-root", str(echo_config), "--env-file", "/dev/null", "llm", "ab"]
    assert main([*base, str(written[0]), "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "뺀 병합 주 1줄" in out and note.strip() in out and "A1" not in out
    assert main([*base, str(written[1])]) == 1 and "병합 주 줄이 없다" in capsys.readouterr().out
    assert main([*base, str(written[0]), "--runs", "1"]) == 0
    out = capsys.readouterr().out
    assert "A1 못 읽음 — " in out and "B1 못 읽음 — " in out and "A(주 있음): 못 읽음 1" in out
    assert "[echo]" not in out and "t-1.e1 | x | y" not in out                                    # 답(여기선 프롬프트 메아리)의 발췌를 안 찍는다


def test_llm_ab는_notes_from으로_frame_턴의_병합_주를_판정_프롬프트의_걷기_표_아래에_끼운_판을_A로_묻는다(echo_config, tmp_path, capsys):
    """R3-5m ③: R3-5l ① 뒤 판정 턴 파일엔 병합 주가 없다 — 같은 케이스 frame 턴 파일의 주를 끼운 판이 A, 그대로가 B. `--dry-run`은 끼울 줄만. frame 턴에도
    주가 없거나 판정 프롬프트에 걷기 표가 없으면 묻지 않고 1."""
    from src.__main__ import _make_tracer, main
    from src.domain.case import Hop, Walk

    table = "\n".join(Walk(hops=[Hop(key="alarm:stats:L1", writer="W0", service="a", status="빈 배열 (record[0].data)", bad=True, evidence_id="t-1.e1")],
                            stopped="입력이 다 정상 — W0").lines())
    note = "  주: W0: 병합식 w0.py:L9의 키 필드(code ↔ zz)를 가진 행이 한 입력 ref:L1에만 있다(오른쪽 zz 값 전부 None) — 겹침을 못 센다"
    trace, written = _make_tracer("c-1", folder=tmp_path / "c-1")
    trace("frame", 1, f"## 사건\n{table}\n{note}\n## 예시", "{}", None, 1.0)
    trace("conclude", 3, f"## 사건\n{table}\n## 모은 증거\n- t-1.e1 | x | y", "{}", None, 9.0)
    trace("frame", 2, "## 사건\n## 예시", "{}", None, 1.0)
    trace("conclude", 4, "## 사건\n## 모은 증거\n- t-1.e1 | x | y", "{}", None, 9.0)
    base = ["--config-root", str(echo_config), "--env-file", "/dev/null", "llm", "ab"]
    assert main([*base, str(written[1]), "--notes-from", str(written[0]), "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "끼운 병합 주 1줄" in out and note.strip() in out and "A1" not in out
    assert main([*base, str(written[1])]) == 1 and "--notes-from" in capsys.readouterr().out                 # 뺄 줄도 없고 끼울 줄도 없다 — 길을 알려 준다
    assert main([*base, str(written[1]), "--notes-from", str(written[2])]) == 1 and "frame 턴에도 없다" in capsys.readouterr().out
    assert main([*base, str(written[3]), "--notes-from", str(written[0])]) == 1 and "끼울 자리가 없다" in capsys.readouterr().out
    assert main([*base, str(written[1]), "--notes-from", str(written[0]), "--runs", "1"]) == 0
    out = capsys.readouterr().out
    assert "A1 못 읽음 — " in out and "B1 못 읽음 — " in out and "A(주 있음): 못 읽음 1" in out and "[echo]" not in out


def test_llm_ab는_legend로_걷기_머리_아래에_뜻_줄을_끼운_판을_B로_묻는다(echo_config, tmp_path, capsys):
    """R3-5p ②: 바뀐 문구(뜻 줄) 판과 지금 판을 지난 트레이스로 비교한다 — A(지금)·B(뜻 줄). `--dry-run`은 끼울 줄만, 걷기 표가 없으면 1."""
    from src.__main__ import _make_tracer, main
    from src.domain.case import WALK_LEGEND, Hop, Walk

    table = "\n".join(Walk(hops=[Hop(key="alarm:stats:L1", writer="W0", service="a", status="빈 배열 (record[0].data)", bad=True, evidence_id="t-1.e1")],
                            stopped="입력이 다 정상 — W0").lines())
    trace, written = _make_tracer("c-1", folder=tmp_path / "c-1")
    trace("conclude", 3, f"## 사건\n{table}\n## 모은 증거\n- t-1.e1 | x | y", "{}", None, 9.0)
    trace("conclude", 4, "## 사건\n## 모은 증거\n- t-1.e1 | x | y", "{}", None, 9.0)
    base = ["--config-root", str(echo_config), "--env-file", "/dev/null", "llm", "ab"]
    assert main([*base, str(written[0]), "--legend", "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "끼운 뜻 줄 1줄" in out and WALK_LEGEND.strip() in out and "A1" not in out
    assert main([*base, str(written[1]), "--legend"]) == 1 and "끼울 자리가 없다" in capsys.readouterr().out
    assert main([*base, str(written[0]), "--legend", "--runs", "1"]) == 0
    out = capsys.readouterr().out
    assert "A1 못 읽음 — " in out and "B1 못 읽음 — " in out and "A(지금): 못 읽음 1" in out and "B(뜻 줄): 못 읽음 1" in out



def test_트레이스_턴_줄_끝에_얹은_추가_본문의_키를_적는다(tmp_path):
    """R3-5z ⑩: `## 짧게` 재시도에 config의 추가 본문을 얹었는지 트레이스로 본다 — 턴 통계의 `extra_body`(키 이름들)를 `턴:` 줄 끝에. 없으면 전과 같다."""
    from src.__main__ import _make_tracer

    trace, written = _make_tracer("c-1", folder=tmp_path / "c-1")
    trace("conclude", 4, "물음", "답", None, 9.0, None, None, None,
          {"chunks": 3, "finish_reason": "stop", "input_tokens": 0, "output_tokens": 0, "schema": "concludereply(증거 id 12)", "extra_body": ["chat_template_kwargs"]})
    assert "턴: 조각 3 · 종료 stop · 토큰 모름 · 스키마 concludereply(증거 id 12) · 추가 본문 chat_template_kwargs" in written[0].read_text(encoding="utf-8")
    trace("conclude", 4, "물음", "답", None, 9.0, None, None, None, {"chunks": 3, "finish_reason": "stop", "input_tokens": 0, "output_tokens": 0})
    assert "추가 본문" not in written[1].read_text(encoding="utf-8")


def test_boot와_schedule은_프록시_예비_접속_스위치를_한_줄_찍는다(seeded_config, capsys, monkeypatch):
    """R3-5z ㉔ — 레포 밖 재생 도구가 옛 녹화를 돌릴 때 끈다. 켜졌는지 꺼졌는지는 기동 출력 한 줄로 보인다."""
    from src.__main__ import main

    echo_config, _ = seeded_config
    _set_scenario(echo_config, schedule={"enabled": True, "kind": "cron", "cron": "0 8 * * 1-5"})
    monkeypatch.delenv("AGENT_PROXY_FALLBACK", raising=False)
    main(["--config-root", str(echo_config), "--env-file", "/dev/null", "boot"])
    assert "프록시 예비 접속: 켬 (AGENT_PROXY_FALLBACK" in capsys.readouterr().out
    monkeypatch.setenv("AGENT_PROXY_FALLBACK", "0")
    main(["--config-root", str(echo_config), "--env-file", "/dev/null", "boot"])
    assert "프록시 예비 접속: 끔 (AGENT_PROXY_FALLBACK" in capsys.readouterr().out
    assert main(["--config-root", str(echo_config), "--env-file", "/dev/null", "schedule", "--list", "--list-count", "1"]) == 0
    assert "  프록시 예비 접속: 끔 (AGENT_PROXY_FALLBACK" in capsys.readouterr().out
