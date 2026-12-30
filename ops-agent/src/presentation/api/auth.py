"""API 인증 — 미들웨어 하나가 모든 경로 앞에 선다. 열려 있는 것은 `/health`·`/ready`뿐이다.

## 왜 라우터의 의존성이 아니라 미들웨어인가

`/docs`·`/redoc`·`/openapi.json`은 FastAPI가 만드는 경로라 라우터에 건 의존성이 안 닿는다. 그리고 라우터마다 걸면 새 라우터를 붙이는
사람이 그것을 기억해야 한다. 여기서는 **적지 않은 것이 막힌다** — 등록 안 된 경로도 404가 아니라 401이다.

## 값이 없으면 열지 않고 닫는다

env가 비었을 때 인증을 건너뛰면, 배포에서 이름 하나를 빠뜨린 날 메일 발송이 아무에게나 열린다. 그래서 503이고, 무엇이 빠졌는지는
`/ready`가 말한다. 스케줄러는 같은 프로세스의 태스크라 HTTP를 안 거친다 — 막혀 있어도 리포트는 나간다.

## Origin을 왜 따로 보는가

브라우저는 한 번 로그인한 Basic 인증을 **남의 페이지가 보낸 요청에도** 싣는다. 로그인한 사람이 그 페이지를 여는 것만으로 메일이 나갈 수
있다. 브라우저가 쓰기 요청에 붙이는 Origin은 페이지가 못 바꾸므로 그것으로 가른다. curl·스크립트에는 Origin이 없다.
인증보다 먼저 본다 — 남의 페이지에 401을 주면 브라우저가 그 자리에서 로그인 창을 띄운다.
"""
import base64
import secrets

from starlette.datastructures import Headers
from starlette.responses import JSONResponse

# 값은 env에만 있다. config가 참조하지 않는 이름이라 `/diag/env`에도 안 나온다.
AUTH_ENV = ("OPS_API_USER", "OPS_API_PASSWORD")
OPEN_PATHS = frozenset({"/health", "/ready"})
_READS = frozenset({"GET", "HEAD"})
_DEFAULT_PORT = {"http": ":80", "https": ":443"}


def missing_auth_env(env: dict[str, str]) -> list[str]:
    return [name for name in AUTH_ENV if not (env.get(name) or "").strip()]


class BasicAuth:
    def __init__(self, app, *, env: dict[str, str]):
        self._app = app
        self._blocked = bool(missing_auth_env(env))
        self._expected = ":".join(env.get(name) or "" for name in AUTH_ENV).encode("utf-8")

    async def __call__(self, scope, receive, send):
        if scope["type"] == "lifespan" or scope["path"] in OPEN_PATHS:
            await self._app(scope, receive, send)
        elif scope["type"] != "http":
            await send({"type": "websocket.close", "code": 1008})         # 웹소켓 경로는 없다 — 생겨도 인증 없이 안 열리게
        else:
            await (self._refusal(scope) or self._app)(scope, receive, send)

    def _refusal(self, scope) -> JSONResponse | None:
        if self._blocked:
            return JSONResponse({"detail": "API 인증 값이 없어 막아 두었다 — 빠진 env 이름은 /ready에 있다"}, status_code=503)
        headers = Headers(scope=scope)
        if scope["method"] not in _READS and _from_elsewhere(headers):
            return JSONResponse({"detail": "다른 곳의 페이지에서 온 요청이다 — Origin이 Host·X-Forwarded-Host와 다르다"}, status_code=403)
        if not self._matches(headers.get("authorization", "")):
            return JSONResponse({"detail": "아이디와 비밀번호가 필요하다"}, status_code=401,
                                headers={"WWW-Authenticate": 'Basic realm="ops-agent", charset="UTF-8"'})
        return None

    def _matches(self, header: str) -> bool:
        scheme, _, token = header.partition(" ")
        if scheme.lower() != "basic":
            return False
        try:
            given = base64.b64decode(token.strip(), validate=True)
        except ValueError:
            return False
        # 아이디와 비밀번호를 한 덩어리로 한 번에 — 따로 보면 어느 쪽이 틀렸는지가 걸린 시간에 드러난다.
        return secrets.compare_digest(given, self._expected)


def _from_elsewhere(headers: Headers) -> bool:
    origin = headers.get("origin")
    if origin is None:
        return False
    scheme, _, host = origin.strip().lower().partition("://")
    # 프록시 뒤에서는 Host가 안쪽 이름이고 바깥 이름은 X-Forwarded-Host에 있다(프록시를 여럿 거치면 쉼표로 늘어선다).
    # 남의 페이지는 이 헤더를 못 싣는다 — 실으려면 먼저 OPTIONS로 물어야 하고 그 요청이 여기서 막힌다.
    ours = [headers.get("host", ""), *headers.get("x-forwarded-host", "").split(",")]
    port = _DEFAULT_PORT.get(scheme, "")
    return not host or host.removesuffix(port) not in {name.strip().lower().removesuffix(port) for name in ours}
