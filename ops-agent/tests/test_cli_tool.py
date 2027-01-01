"""`python -m src tool` — 결과는 stdout에 JSON 하나, 감사 줄은 stderr, 실패면 종료 코드 1."""
import json

import pytest

from src.__main__ import main


@pytest.fixture
def run(tmp_path, capsys):
    root = tmp_path / "config"
    (root / "fct" / "gumi").mkdir(parents=True)
    (root / "registry.json").write_text(json.dumps({"sites": [{"gbm": "mx", "fct": "gumi"}]}), encoding="utf-8")
    (root / "fct" / "gumi" / "mx.json").write_text(json.dumps({"infra": {"redis": {"url": "redis://127.0.0.1:1"}}}), encoding="utf-8")

    def go(*argv, seeds=None, tools=None):
        (root / "app.json").write_text(json.dumps({"timezone": "Asia/Seoul", "output_dir": str(tmp_path / "out"), "tools": tools or {}}), encoding="utf-8")
        if seeds is not None:
            (tmp_path / "seeds.json").write_text(json.dumps(seeds), encoding="utf-8")
            argv = (*argv, "--stub-seeds", str(tmp_path / "seeds.json"))
        code = main(["--config-root", str(root), "--env-file", "/dev/null", "tool", *argv])
        out, err = capsys.readouterr()
        return code, json.loads(out), [json.loads(line) for line in err.splitlines()]
    return go


def test_읽은_것은_stdout에_감사는_stderr에_나온다(run):
    code, got, audit = run("redis.get", "--params", '{"key": "k"}', seeds={"redis": {"k": "값"}})
    assert code == 0 and got["status"] == "ok" and "값" in json.dumps(got["data"], ensure_ascii=False) and got["source"] == "redis.get key='k'"
    assert [(a["caller"], a["tool"], a["site"], a["params"], a["code"]) for a in audit] == [("cli", "redis.get", "mx/gumi", {"key": "k"}, None)]
    code, got, _ = run("redis.get", "--params", '{"key": "없는키"}', "--gbm", "mx", "--fct", "gumi", seeds={"redis": {}})
    assert (code, got["status"], got["data"]) == (0, "ok", None)


@pytest.mark.parametrize("argv,error_code", [
    (("redis.get",), "bad_request"), (("redis.get", "--params", "{키"), "bad_request"), (("redis.get", "--params", "[" * 100_000), "bad_request"),
    (("rest.query", "--params", "{}"), "bad_request"), (("mongo.list_collections",), "bad_request")])
def test_거절도_JSON이고_종료_코드가_1이고_감사가_남는다(run, argv, error_code):
    code, got, audit = run(*argv, seeds={"redis": {}})
    assert (code, got["error_code"], [a["code"] for a in audit]) == (1, error_code, [error_code])


def test_app의_상한이_어댑터와_문에_다_간다(run):
    seeds = {"redis": {"k": "x" * 50}}
    for tools, word in (({"redis_value_bytes": 10}, "redis_value_bytes"), ({"result_bytes": 10}, "result_bytes")):
        code, got, _ = run("redis.get", "--params", '{"key": "k"}', seeds=seeds, tools=tools)
        assert code == 1 and got["error_code"] == "rejected_limit" and word in got["error"]


def test_죽은_주소를_불러도_주소가_안_나온다(run):
    code, got, audit = run("redis.get", "--params", '{"key": "k"}')
    assert code == 1 and got["error_code"] == "site_unreachable" and "127.0.0.1" not in json.dumps([got, audit])


def test_재생의_관측_시각은_뜬_시각이고_감사는_지금이다(run):
    seeds = {"snapshot": {"id": "s", "captured_at": "2020-01-02T09:00:00+09:00"}, "redis": {"k": "v"}}
    _, got, audit = run("redis.get", "--params", '{"key": "k"}', seeds=seeds)
    assert got["observed_at"].startswith("2020-01-02") and not audit[0]["at"].startswith("2020")
    _, got, _ = run("redis.get", "--params", '{"key": "x"}', seeds=seeds)
    assert got["error_code"] == "not_recorded"
