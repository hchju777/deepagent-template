"""API 테스트의 재료 — 가짜 리포 루트와 그 위의 앱.

## 왜 가짜 CLI를 진짜 하위 프로세스로 띄우는가

작업 실행기가 지키는 것(셸 없음·`-u`·cwd·`PYTHONIOENCODING`·시간 초과에 죽이고 그때까지의 출력 남기기)은
전부 **프로세스 경계에서만** 일어난다. 실행 함수를 가짜로 바꾸면 그 성질이 하나도 시험되지 않는다. 그래서
`<tmp>/src/__main__.py`를 진짜로 두고 `python -u -m src`가 그것을 찾게 한다 — 모양이 실물과 같다.

가짜 CLI는 받은 argv를 JSON으로 그대로 찍는다. 경로 테스트는 그 줄로 "어떤 명령이 나갔는가"를 본다.

예외는 스케줄러 테스트다(`ScriptedRunner`) — 거기서 보는 것은 발사 시각과 자리 다툼이지 프로세스 경계가 아니고, 진짜
프로세스를 벽시계로 기다리면 바쁜 기계에서 깨진다.
"""
import asyncio
import contextlib
import json
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import pytest

from src.presentation.api.jobs import JobRunner, status_for

FAKE_MAIN = '''\
import json, os, sys, time
argv = sys.argv[1:]
if argv[:1] == ["sleep"]:
    # flush 없이 찍는다 — `-u`가 없으면 죽일 때 버퍼째 사라진다.
    print("시작")
    print("에러 줄", file=sys.stderr)
    time.sleep(float(argv[1]))
    print("끝")
    sys.exit(0)
if argv[:1] == ["exit"]:
    print("나가는 중", file=sys.stderr)
    sys.exit(int(argv[1]))
if argv[:1] == ["hangul"]:
    print("한글 — 출력")
    sys.exit(0)
if argv[:1] == ["grandchild"]:
    # Windows venv의 python.exe 모양 — 진짜 일을 하는 프로세스가 **손자**이고 파이프를 물려받는다.
    import subprocess
    code = ("import pathlib, sys, time; print('손자 시작', flush=True); time.sleep(float(sys.argv[1])); "
            "pathlib.Path(sys.argv[2]).write_text('살아남았다', encoding='utf-8'); print('손자 끝', flush=True)")
    subprocess.Popen([sys.executable, "-c", code, argv[1], argv[2]])
    time.sleep(float(argv[1]) + 1)
    sys.exit(0)
if argv[:1] == ["escaped"]:
    # 스스로 새 세션으로 빠져나간 손자(POSIX) — 트리째 죽이기로도 못 죽는다. 파이프는 쥐고 있다.
    import subprocess
    subprocess.Popen([sys.executable, "-c", "import time; time.sleep(%s)" % argv[1]], start_new_session=True)
    time.sleep(float(argv[1]))
    sys.exit(0)
if argv[:1] == ["big"]:
    sys.stdout.write("x" * int(argv[1]))
    sys.exit(0)
print(json.dumps({"argv": argv, "cwd": os.getcwd(),
                  "io": os.environ.get("PYTHONIOENCODING")}, ensure_ascii=False))
'''

KST = ZoneInfo("Asia/Seoul")
# 금요일 09:00 KST — 다음 평일 08:00은 월요일이다.
NOW = datetime(2026, 10, 30, 9, 0, 0, tzinfo=KST)

ENV = {"LLM_BASE_URL": "https://gw-user:gw-secret@gw.example.com/v1",
       "LLM_PASS_KEY": "pass-secret-1",
       "LLM_CLIENT_KEY": "client-secret-2",
       "MAIL_AGENT_ID": "agent-7",
       "MAIL_CLIENT_KEY": "mail-secret-3",
       "MAIL_PASS_KEY": "mail-secret-5",
       "MAIL_USER_EMAIL": "sender@example.com",
       "REDIS_PASSWORD": "redis-secret-4"}
# API 인증(`auth.py`)의 가짜 값. 비운 채 도는 시험은 `make_app(env={"OPS_API_USER": "", …})`로 덮는다.
AUTH_ENV = {"OPS_API_USER": "fake-api-user", "OPS_API_PASSWORD": "fake-api-secret-9"}
AUTH = (AUTH_ENV["OPS_API_USER"], AUTH_ENV["OPS_API_PASSWORD"])

APP_JSON = {
    "timezone": "Asia/Seoul",
    "output_dir": "output",
    "llm": {"adapter": "http", "provider": "openai_compatible", "model": "m", "model_id": "339",
            "base_url": "${LLM_BASE_URL}", "pass_key": "${LLM_PASS_KEY}",
            "client_key": "${LLM_CLIENT_KEY}"},
    "mail": {"enabled": True, "recipients": ["ops@example.com", "lead@example.com"],
             "api_base": "https://agent.example.net/api/v1/run",
             "agent_id": "${MAIL_AGENT_ID}", "client_key": "${MAIL_CLIENT_KEY}",
             "pass_key": "${MAIL_PASS_KEY}", "user_email": "${MAIL_USER_EMAIL}"},
}

SCENARIO = {
    "kind": "alarm_daily", "title": "일일 알람 리포트",
    "source": {"collection": "alarm", "date_field": "occ_date"},
    "scope": {"gbms": ["mx"], "sites": ["mx/gumi", "mx/sevt"]},
    "schedule": {"enabled": True, "kind": "cron", "cron": "0 8 * * 1-5"},
}


def write_config(root: Path, *, app: dict | None = None) -> Path:
    config = root / "config"
    (config / "gbm").mkdir(parents=True, exist_ok=True)
    (config / "scenarios").mkdir(parents=True, exist_ok=True)
    (config / "app.json").write_text(json.dumps(app or APP_JSON, ensure_ascii=False), encoding="utf-8")
    (config / "registry.json").write_text(json.dumps({"sites": [
        {"gbm": "mx", "fct": "gumi"}, {"gbm": "mx", "fct": "sevt"},
        {"gbm": "nw", "fct": "sevt"}, {"gbm": "mx", "fct": "off", "enabled": False}]}), encoding="utf-8")
    (config / "gbm" / "common.json").write_text(json.dumps({"infra": {"redis": {
        "db": 0, "password": "${REDIS_PASSWORD}"}}}), encoding="utf-8")
    for gbm, fct in (("mx", "gumi"), ("mx", "sevt"), ("nw", "sevt"), ("mx", "off")):
        (config / "fct" / fct).mkdir(parents=True, exist_ok=True)
        (config / "fct" / fct / f"{gbm}.json").write_text(json.dumps({"infra": {
            "redis": {"url": f"redis://{fct}-{gbm}.example:6379"},
            "mongodb": {"url": f"mongodb://{fct}-{gbm}.example:27017", "database": "ops"}}}),
            encoding="utf-8")
    (config / "scenarios" / "daily-alarm.json").write_text(
        json.dumps(SCENARIO, ensure_ascii=False), encoding="utf-8")
    return config


@pytest.fixture
def cli_root(tmp_path) -> Path:
    """`src/`와 `config/`가 나란히 있는 가짜 리포 루트 — 컨테이너의 `/`와 같은 모양."""
    root = tmp_path / "repo"
    (root / "src").mkdir(parents=True)
    (root / "src" / "__init__.py").write_text("", encoding="utf-8")
    (root / "src" / "__main__.py").write_text(FAKE_MAIN, encoding="utf-8")
    (root / "output").mkdir()
    write_config(root)
    return root


@pytest.fixture
def fixed_clock():
    return lambda: NOW


def make_app(root: Path, *, env: dict | None = None, clock=None, **kwargs):
    from src.presentation.api.assembly import create_app
    return create_app(root=root, env={**AUTH_ENV, **(ENV if env is None else env)}, clock=clock or (lambda: NOW),
                      build=kwargs.pop("build", {"commit": "abc1234", "built_at": "2026-10-30T08:00:00+09:00"}),
                      **kwargs)


@pytest.fixture
def app(cli_root):
    return make_app(cli_root)


@contextlib.asynccontextmanager
async def serve(app, *, lifespan: bool = True, auth=AUTH):
    """uvicorn이 하는 것처럼 lifespan(스케줄러)을 띄우고, 같은 이벤트 루프에서 요청한다 — 작업 실행기·스케줄러의 태스크가
    요청 사이에 살아 있어야 한다. `ASGITransport`는 lifespan을 안 돌리므로 여기서 직접 연다."""
    async with contextlib.AsyncExitStack() as stack:
        if lifespan:
            await stack.enter_async_context(app.router.lifespan_context(app))
        client = await stack.enter_async_context(
            httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://api", auth=auth))
        yield client


@pytest.fixture
async def client(app):
    async with serve(app) as c:
        yield c


class FakeTime:
    """가짜 시계와 잠 — 스케줄러에 `clock`·`sleeper`로 넣는다.

    잠은 `wake()`를 받을 때까지(또는 멈춤 신호까지) **진짜로** 잔다 — 바로 돌려주면 루프가 가짜 시간 속에서 쉬지 않고
    발사한다. 깨면 시계를 그 잠의 목표 시각으로(또는 `wake(to=)`의 시각으로) 옮긴다. `asked`는 루프가 자려고 한 목표 시각들.
    """

    def __init__(self, now: datetime):
        self.now = now
        self.asked: list[datetime] = []
        self._wakes = asyncio.Semaphore(0)
        self._jumps: list[datetime | None] = []

    def clock(self) -> datetime:
        return self.now

    def wake(self, to: datetime | None = None) -> None:
        self._jumps.append(to)
        self._wakes.release()

    async def sleeper(self, seconds: float, stop: asyncio.Event) -> bool:
        target = self.now + timedelta(seconds=seconds)
        self.asked.append(target)
        waker = asyncio.ensure_future(self._wakes.acquire())
        stopper = asyncio.ensure_future(stop.wait())
        done, pending = await asyncio.wait({waker, stopper}, return_when=asyncio.FIRST_COMPLETED)
        for task in pending:
            task.cancel()
        if waker not in done:
            return True
        self.now = self._jumps.pop(0) or target
        return stop.is_set()


class ScriptedRunner(JobRunner):
    """하위 프로세스를 띄우지 않는 작업 실행기 — 스케줄러 테스트용. 자리(409)·`on_done`·종료 코드→상태 표는 진짜
    `JobRunner`의 것이고, OS 프로세스만 없다. 프로세스를 띄우는 것 자체는 `test_jobs.py`가 진짜로 본다.

    바쁜 사내 PC에서 파이썬 기동이 수 초씩 걸려, 발사 → 작업 끝을 벽시계 상한(`until` 10초)으로 기다리던 테스트가
    가끔 깨졌다(4단계 사내 검증). 여기서는 작업이 이벤트 루프 몇 바퀴 안에 끝난다 — 끝나는 때를 테스트가 정할 수도 있다(`hold`).
    """

    def __init__(self, root: Path, clock, *, exit_code=0, stderr="", timed_out=False):
        """각 값은 argv를 받는 함수여도 된다 — 리포트는 실패하고 알림 메일은 나가는 식으로 명령마다 다르게."""
        super().__init__(root=root, clock=clock)
        self._exit_code, self._stderr, self._timed_out = exit_code, stderr, timed_out
        self._held: dict[str, asyncio.Event] = {}

    def hold(self, job_id: str) -> None:
        """그 id의 작업은 `release`까지 '돌고 있다' — 수동 작업이 자리를 쥔 동안을 벽시계 없이 만든다."""
        self._held[job_id] = asyncio.Event()

    def release(self, job_id: str) -> None:
        self._held[job_id].set()

    async def _spawn_and_wait(self, job) -> None:
        if job.id in self._held:
            await self._held[job.id].wait()

        def pick(value):
            return value(job.argv) if callable(value) else value
        timed_out = pick(self._timed_out)
        job.exit_code = -9 if timed_out else pick(self._exit_code)          # 죽인 자식의 종료 코드(POSIX SIGKILL)
        job.stdout = json.dumps({"argv": job.argv}, ensure_ascii=False)
        job.stderr = pick(self._stderr)
        job.status = status_for(job.exit_code, timed_out=timed_out)


def real_parse(argv: list[str]):
    """진짜 CLI 파서(`src.__main__.parse_args`)로 읽는다. 거부하면(SystemExit) **argparse가 찍은 이유와 실제로 import된 파일**을
    들고 실패한다 — 사내에서 이 자리가 `SystemExit: 2`로만 깨졌고, 같은 커밋인데 여기서는 재현이 안 됐다(11-02)."""
    import contextlib
    import io

    import src.__main__ as cli
    said = io.StringIO()
    try:
        with contextlib.redirect_stderr(said):
            return cli.parse_args(argv)
    except SystemExit as exc:
        pytest.fail(f"진짜 CLI 파서가 거부했다(종료 {exc.code}) — {said.getvalue().strip()!r} · "
                    f"파서 파일: {cli.__file__} · argv: {argv}")


async def until(condition, *, timeout: float = 10.0) -> None:
    """조건이 설 때까지 이벤트 루프를 돌린다. 안 서면 그 자리에서 실패한다 — 테스트가 영원히 걸리지 않게."""
    deadline = asyncio.get_running_loop().time() + timeout
    while not condition():
        if asyncio.get_running_loop().time() > deadline:
            raise AssertionError("기다린 조건이 안 섰다")
        await asyncio.sleep(0.02)
