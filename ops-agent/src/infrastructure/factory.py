"""스텁 ↔ 실구현 전환의 **유일한 지점**.

여기 하나뿐이어야 하는 이유는 규율 8과 같다 — 조립을 여러 곳이 각자 베끼면
언젠가 한 경로만 다른 어댑터를 쓴다. "CLI로는 되는데 순찰에서는 안 된다"는
증상으로 나타나고, 원인은 조립이 두 벌이라는 사실이다.

`seeds`가 주어지면 스텁, 없으면 실구현이다. **가짜 데이터가 config가 아니라
인자인 이유**: 실제 대상에 붙일 때는 인자를 빼면 되고, 빼는 것을 잊을 수 없다.
config에 남는 설정이면 "실전환 전에 지워라"를 체크리스트에 적어야 하고,
그건 사람의 기억에 기대는 안전이다.
"""
from typing import Any

from src.config.schema_site import SiteConfig
from src.config.schema_tools import ToolLimits
from src.domain.base import Clock


class Adapters:
    """사이트 하나에 붙는 어댑터 묶음. 없는 시스템은 None이다."""

    def __init__(self, *, redis=None, mongo=None, kafka=None, rest=None, code=None):
        self.redis = redis
        self.mongo = mongo
        self.kafka = kafka
        self.rest = rest
        # 대상 **코드**는 다른 넷과 성질이 다르다: 네트워크를 안 타고, config가
        # 아니라 knowledge(토폴로지·배포)가 있어야 만들어진다. 그래서 여기서
        # 조립하지 않고 **만들어진 것을 받는다** — 순찰은 코드를 안 읽으므로
        # 그쪽 경로가 knowledge를 요구하게 되면 안 된다.
        self.code = code

    def available(self) -> list[str]:
        return [name for name in ("redis", "mongo", "kafka", "rest", "code")
                if getattr(self, name) is not None]

    async def close(self) -> None:
        for adapter in (self.redis, self.mongo):
            if adapter is not None and hasattr(adapter, "close"):
                try:
                    await adapter.close()
                except Exception:                                  # noqa: BLE001
                    pass


def build_adapters(site: SiteConfig, *, clock: Clock,
                   seeds: dict[str, Any] | None = None, code=None, fallback: bool | None = None,
                   limits: ToolLimits | None = None) -> Adapters:
    """`fallback`은 프록시 예비 접속 스위치(R3-5z ㉕) — None이면 env(`AGENT_PROXY_FALLBACK`)를 **여기서** 한 번 읽는다. 어댑터가 env를 몰래 읽으면 무엇이 그
    동작을 정하는지 config와 인자만 봐서는 안 보인다. `limits`는 도구로 읽을 때의 상한(1-2) — None이면 redis·mongo·kafka가 상한 없이 읽는다."""
    infra = site.infra
    if seeds is not None:
        from src.infrastructure.stubs import (StubDeployedCode, StubKafkaInspector, StubMongoReader,
                                              StubRedisReader, StubRestProber, snapshot_of)
        if code is None and "code" in seeds:
            # 대본이 `code` 절을 적었을 때만 — 달라고 하지 않은 실행에 코드 자리가 생기면 안 된다.
            code = StubDeployedCode(seeds["code"], clock=clock)
        # 재생(R3-5v ①) — 시드에 `snapshot` 절이 있으면 스텁이 스냅샷 밖 읽기를 실패로, 관측 시각을 뜬 시각으로 답한다.
        snapshot = snapshot_of(seeds)
        return Adapters(
            redis=StubRedisReader(seeds.get("redis"), clock=clock, snapshot=snapshot, limits=limits) if infra.redis else None,
            mongo=StubMongoReader(seeds.get("mongo"), clock=clock, snapshot=snapshot, limits=limits) if infra.mongodb else None,
            kafka=StubKafkaInspector(seeds.get("kafka"), seeds.get("lags"),
                                     clock=clock, snapshot=snapshot, limits=limits) if infra.kafka else None,
            rest=StubRestProber(infra.rest, seeds.get("rest"),
                                clock=clock, snapshot=snapshot) if infra.rest else None,
            code=code)

    # 지연 import — 스텁만 쓰는 환경에서 redis/pymongo/aiokafka를 요구하지 않는다.
    from src.infrastructure.kafka_inspector import RealKafkaInspector
    from src.infrastructure.mongo_reader import RealMongoReader
    from src.infrastructure.redis_reader import RealRedisReader
    from src.infrastructure.rest_prober import RealRestProber
    from src.infrastructure.fallback import fallback_on
    # (사이트, 자원)이 프록시 고정의 열쇠다 — 어댑터는 하위 config만 받아 사이트를 모른다.
    where, on = str(site.site), (fallback_on() if fallback is None else fallback)
    return Adapters(
        redis=RealRedisReader(infra.redis, clock=clock, site=where, fallback=on, limits=limits) if infra.redis else None,
        mongo=RealMongoReader(infra.mongodb, clock=clock, site=where, fallback=on, limits=limits) if infra.mongodb else None,
        kafka=RealKafkaInspector(infra.kafka.consumer, clock=clock, site=where, fallback=on, limits=limits) if infra.kafka else None,
        rest=RealRestProber(infra.rest, clock=clock, site=where, fallback=on) if infra.rest else None,
        code=code)
