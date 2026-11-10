from decimal import Decimal

import pytest

from parlo.config import ModelPrice
from parlo.llm.base import LLMError, Usage
from parlo.llm.pricing import estimate_cost

PRICES = {
    "m": ModelPrice(
        input=Decimal("3"),
        output=Decimal("15"),
        cache_read=Decimal("0.3"),
        cache_write=Decimal("3.75"),
    )
}


def test_estimate_cost() -> None:
    usage = Usage("m", 1_000_000, 500_000, 200_000)
    assert estimate_cost(usage, PRICES) == Decimal("10.56")


def test_estimate_cost_includes_cache_writes() -> None:
    usage = Usage("m", 1_000_000, 500_000, 200_000, cache_write_tokens=400_000)
    assert estimate_cost(usage, PRICES) == Decimal("12.06")


def test_estimate_cost_unknown_model_raises() -> None:
    with pytest.raises(LLMError):
        estimate_cost(Usage("other", 1, 1), PRICES)
