"""도구 하나의 답 — 실패면 코드가 반드시 있고, 다 못 본 것을 다 봤다고 하지 않는다."""
import pytest
from pydantic import ValidationError

from src.domain.tool_result import ToolResult
from tests.conftest import T0

OK = {"status": "ok", "site": "mx/gumi", "source": "redis.get key='k'", "observed_at": T0, "complete": True}
BAD = {**OK, "status": "error", "complete": False, "error_code": "busy", "error": "x"}


def test_칸은_열_개이고_모르는_칸은_거부한다():
    assert list(ToolResult(**OK).model_dump()) == ["status", "error_code", "error", "site", "source", "observed_at", "complete", "truncated_reason",
                                                   "next_step", "data"]
    with pytest.raises(ValidationError):
        ToolResult(**OK, rows=1)


@pytest.mark.parametrize("body", [
    {**BAD, "error_code": None}, {**BAD, "error": None}, {**BAD, "error_code": "느림"},
    {**BAD, "complete": True},                                     # 실패를 "다 봤다"로 적으면 "없다"로 읽힌다
    {**OK, "error": "x"}, {**OK, "error_code": "failed"},
    {**OK, "complete": False}])                                    # 잘렸는데 까닭이 없다
def test_앞뒤가_안_맞는_답은_만들_수_없다(body):
    with pytest.raises(ValidationError):
        ToolResult(**body)


def test_맞는_답():
    assert ToolResult(**BAD).error_code == "busy"
    assert ToolResult(**{**OK, "complete": False, "truncated_reason": "200개에서 끊음"}).data is None
