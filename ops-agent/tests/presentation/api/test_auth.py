"""API 인증 — `/health`·`/ready`만 열려 있고 나머지는 전부 HTTP Basic.

경로를 손으로 적지 않고 **앱에 등록된 것을 돈다** — 새 경로가 인증 없이 열리면 여기서 걸린다.
"""
import base64
import re
import secrets
from datetime import datetime

import pytest

from src.presentation.api.assembly import OPS

from tests.presentation.api.conftest import (AUTH, KST, FakeTime, ScriptedRunner, make_app, serve, until)

OPEN = {"/health", "/ready"}
PAUSE = f"{OPS}/schedule/pause"


def registered(app) -> list[tuple[str, str]]:
    """(메서드, 부를 수 있는 경로) 전부. 문서 경로(`/docs`…)는 OpenAPI에 안 나와 `app.routes`에서 줍는다 — 라우터로 묶인
    것이 거기서 어떤 모양인지는 FastAPI 버전마다 달라, 그쪽은 OpenAPI로 센다."""
    found = {(method.upper(), path) for path, item in app.openapi()["paths"].items() for method in item}
    for route in app.routes:
        found |= {(method, route.path) for method in getattr(route, "methods", None) or ()}
    return sorted((method, re.sub(r"\{[^}]+\}", "x", path)) for method, path in found)


def basic(raw: str) -> str:
    return "Basic " + base64.b64encode(raw.encode("utf-8")).decode("ascii")


# ── 무엇이 막히는가 ──────────────────────────────────────────────────

async def test_등록된_모든_경로가_인증_없이는_401이고_두_경로만_200(app):
    routes = registered(app)
    assert {"/docs", "/redoc", "/openapi.json", f"{OPS}/output", f"{OPS}/output/x", f"{OPS}/mail/send", PAUSE} <= {
        path for _, path in routes}
    async with serve(app, auth=None) as c:
        for method, path in routes:
            response = await c.request(method, path)
            assert response.status_code == (200 if path in OPEN else 401), (method, path)
            if path not in OPEN:
                assert response.headers["www-authenticate"].startswith("Basic"), path
        ctx = app.state.ctx
        assert ctx.runner.recent() == [] and ctx.scheduler.paused is False          # 거절된 것은 아무 일도 안 했다


@pytest.mark.parametrize("path", ["/nope", "/health/", "/ready/x", "//health", "/HEALTH", "/internal/v1/ops/nope", "/"])
async def test_등록_안_된_경로도_401이다(app, path):
    """404를 주면 인증 없이도 무엇이 있는지 알 수 있다. `/health`와 비슷한 모양도 열리지 않는다."""
    async with serve(app, auth=None) as c:
        assert (await c.get(f"http://api{path}")).status_code == 401


async def test_맞는_값이면_지나간다(client):
    for path in ("/docs", "/openapi.json", "/version", f"{OPS}/output", f"{OPS}/schedule"):
        assert (await client.get(path)).status_code == 200, path
    assert (await client.get("/nope")).status_code == 404


@pytest.mark.parametrize("header", [
    basic(f"{AUTH[0]}:wrong"), basic(f"wrong:{AUTH[1]}"), basic(f"{AUTH[1]}:{AUTH[0]}"), basic(AUTH[0]), basic(":"), basic(""),
    basic(f"{AUTH[0]}:{AUTH[1][:-1]}"), basic(f"{AUTH[0]}:{AUTH[1]} "), basic(f"{AUTH[0]}:비밀"),
    basic(f"{AUTH[0]}:{AUTH[1]}").replace("Basic", "Bearer"), "Basic", "Basic !!!", "Basic \u00e9", f"Basic {AUTH[0]}:{AUTH[1]}", ""])
async def test_틀린_값은_모양이_어떻든_401이다(app, header):
    async with serve(app, auth=None) as c:
        response = await c.get("/version", headers={"Authorization": header.encode("latin-1")})
    assert response.status_code == 401 and response.headers["www-authenticate"].startswith("Basic")


async def test_스킴의_대소문자와_한글_값도_된다(cli_root):
    """RFC 7617 — 스킴은 대소문자를 안 가린다. 브라우저는 `charset="UTF-8"`을 보고 UTF-8로 싣는다."""
    app = make_app(cli_root, env={"OPS_API_USER": "가짜-사용자", "OPS_API_PASSWORD": "가짜:값"})
    async with serve(app, auth=None, lifespan=False) as c:
        header = basic("가짜-사용자:가짜:값").replace("Basic", "basic")
        assert (await c.get("/version", headers={"Authorization": header})).status_code == 200


async def test_비교는_compare_digest로_한다(app, monkeypatch):
    """`==`는 앞에서부터 맞은 글자 수만큼 오래 걸린다."""
    seen = []
    real = secrets.compare_digest

    def spy(a, b):
        seen.append((a, b))
        return real(a, b)
    monkeypatch.setattr("src.presentation.api.auth.secrets.compare_digest", spy)
    async with serve(app, auth=(AUTH[0], "wrong"), lifespan=False) as c:
        assert (await c.get("/version")).status_code == 401
    assert len(seen) == 1 and f"{AUTH[0]}:wrong".encode() in seen[0]


# ── env가 비면 ───────────────────────────────────────────────────────

@pytest.mark.parametrize("env,missing", [
    ({"OPS_API_USER": "", "OPS_API_PASSWORD": ""}, {"OPS_API_USER", "OPS_API_PASSWORD"}),
    ({"OPS_API_USER": ""}, {"OPS_API_USER"}), ({"OPS_API_PASSWORD": ""}, {"OPS_API_PASSWORD"}),
    ({"OPS_API_PASSWORD": "  "}, {"OPS_API_PASSWORD"})])
async def test_env가_비면_503이고_ready가_빠진_이름을_말한다(cli_root, env, missing):
    from tests.presentation.api.conftest import ENV
    app = make_app(cli_root, env={**ENV, **env})
    filled = {**{"OPS_API_USER": AUTH[0], "OPS_API_PASSWORD": AUTH[1]}, **env}
    async with serve(app, auth=(filled["OPS_API_USER"], filled["OPS_API_PASSWORD"])) as c:       # 빈 값으로 인증해도 안 열린다
        for method, path in registered(app):
            if path not in OPEN:
                assert (await c.request(method, path)).status_code == 503, (method, path)
        assert (await c.get("/health")).status_code == 200
        ready = await c.get("/ready")
    assert ready.status_code == 503
    checks = {check["name"]: check for check in ready.json()["checks"]}
    assert [name for name, check in checks.items() if not check["ok"]] == ["api_auth"]
    assert {name for name in ("OPS_API_USER", "OPS_API_PASSWORD") if name in checks["api_auth"]["detail"]} == missing
    assert AUTH[0] not in ready.text and AUTH[1] not in ready.text


async def test_env가_비어도_스케줄_발송은_계속된다(cli_root):
    fake = FakeTime(datetime(2026, 10, 30, 7, 0, tzinfo=KST))
    runner = ScriptedRunner(cli_root, fake.clock)
    app = make_app(cli_root, env={"OPS_API_USER": "", "OPS_API_PASSWORD": ""}, clock=fake.clock, sleeper=fake.sleeper, runner=runner)
    async with serve(app, auth=None):
        await until(lambda: len(fake.asked) == 1)
        fake.wake()
        await until(lambda: len(fake.asked) == 2)
    assert [job.argv[:2] for job in runner.recent()][-1] == ["report", "run"]


# ── 남의 페이지에서 온 쓰기 ──────────────────────────────────────────

@pytest.mark.parametrize("headers", [
    {"Origin": "http://evil.example"}, {"Origin": "null"}, {"Origin": ""}, {"Origin": "http://api:9999"}, {"Origin": "api"},
    {"Origin": "http://api.evil.example"}, {"Origin": "http://evil.example", "X-Forwarded-Host": "ops.example.com"}])
async def test_남의_Origin으로_온_쓰기는_인증이_맞아도_403이다(app, headers):
    """브라우저는 저장해 둔 Basic 인증을 남의 페이지가 보낸 요청에도 싣는다 — 인증만으로는 못 막는다."""
    async with serve(app) as c:
        for method in ("POST", "PUT", "PATCH", "DELETE", "OPTIONS"):
            assert (await c.request(method, PAUSE, headers=headers)).status_code == 403, method
        assert app.state.ctx.scheduler.paused is False


async def test_남의_Origin은_인증이_없어도_403이고_로그인_창을_안_띄운다(app):
    async with serve(app, auth=None) as c:
        response = await c.post(PAUSE, headers={"Origin": "http://evil.example"})
    assert response.status_code == 403 and "www-authenticate" not in response.headers


@pytest.mark.parametrize("headers", [
    {}, {"Origin": "http://api"}, {"Origin": "HTTP://API"}, {"Origin": "http://api", "Host": "api:80"},
    {"Origin": "https://ops.example.com", "X-Forwarded-Host": "ops.example.com"},
    {"Origin": "https://ops.example.com", "X-Forwarded-Host": "ops.example.com:443"},
    {"Origin": "https://ops.example.com", "X-Forwarded-Host": "ops.example.com, inner.example"},
    {"Origin": "http://api:9510", "Host": "api:9510"}])
async def test_같은_곳에서_온_쓰기는_지나간다(app, headers):
    """Origin이 없으면 브라우저가 아니다(curl). 프록시 뒤에서는 바깥 이름이 X-Forwarded-Host에 있다."""
    async with serve(app) as c:
        assert (await c.post(PAUSE, headers=headers)).status_code == 200


async def test_읽기는_Origin을_안_본다(app):
    async with serve(app) as c:
        assert (await c.get("/version", headers={"Origin": "http://evil.example"})).status_code == 200
        assert (await c.head("/docs", headers={"Origin": "http://evil.example"})).status_code == 200


# ── 웹소켓 ───────────────────────────────────────────────────────────

async def test_웹소켓은_인증_없이_앱에_안_닿는다():
    """지금은 웹소켓 경로가 없다 — 누가 하나 붙여도 저절로 열리지 않게."""
    from src.presentation.api.auth import BasicAuth
    reached, sent = [], []

    async def inner(scope, receive, send):
        reached.append(scope["type"])

    async def send(message):
        sent.append(message)
    await BasicAuth(inner, env=dict(zip(("OPS_API_USER", "OPS_API_PASSWORD"), AUTH)))(
        {"type": "websocket", "path": "/x", "headers": []}, None, send)
    assert reached == [] and [m["type"] for m in sent] == ["websocket.close"]
