"""도구로 읽을 때의 상한 — 안 적으면 기본값이고, 0이나 음수로 상한이 꺼지지 않는다."""
import pytest
from pydantic import ValidationError

from src.config.schema_app import AppConfig
from src.config.schema_tools import ToolLimits
from src.domain.ports import MAX_FIND_LIMIT

DEFAULTS = {"call_seconds": 50, "result_bytes": 1_000_000, "per_site": 2, "kafka_per_site": 1, "code_parallel": 2, "redis_value_bytes": 1_000_000,
            "redis_scan_rounds": 100, "redis_scan_seconds": 5, "mongo_rows": 200, "mongo_seconds": 10, "kafka_messages": 50, "kafka_bytes": 5_000_000,
            "kafka_seconds": 20}


def test_app_설정에_안_적으면_기본값이고_적은_칸만_바뀐다():
    assert AppConfig().tools.model_dump() == ToolLimits().model_dump() == DEFAULTS
    assert AppConfig.model_validate({"tools": {"mongo_rows": 20}}).tools.model_dump() == {**DEFAULTS, "mongo_rows": 20}


@pytest.mark.parametrize("name", sorted(DEFAULTS))
def test_0이나_음수는_기동에서_거부된다(name):
    """Mongo의 시간 제한 0은 무제한이다 — "끈다"는 뜻으로 적은 0이 상한을 없애면 안 된다."""
    for bad in (0, -1):
        with pytest.raises(ValidationError):
            ToolLimits.model_validate({name: bad})


def test_mongo_줄_수는_읽기_자체의_최대치를_못_넘는다():
    """넘겨 적으면 그 줄 수까지는 상한이 허락하는데 읽기가 "틀린 요청"으로 거절한다 — 적은 값이 안 먹는 설정이다."""
    assert ToolLimits(mongo_rows=MAX_FIND_LIMIT).mongo_rows == MAX_FIND_LIMIT
    with pytest.raises(ValidationError):
        ToolLimits(mongo_rows=MAX_FIND_LIMIT + 1)


def test_모르는_칸은_거부된다():
    with pytest.raises(ValidationError):
        AppConfig.model_validate({"tools": {"mongo_row": 20}})
