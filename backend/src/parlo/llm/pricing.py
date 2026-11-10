from decimal import Decimal

from parlo.config import ModelPrice
from parlo.llm.base import LLMError, Usage

_MILLION = Decimal(1_000_000)


def estimate_cost(usage: Usage, prices: dict[str, ModelPrice]) -> Decimal:
    price = prices.get(usage.model)
    if price is None:
        raise LLMError(f"No price configured for model {usage.model!r}")
    total = (
        usage.input_tokens * price.input
        + usage.output_tokens * price.output
        + usage.cache_read_tokens * price.cache_read
        + usage.cache_write_tokens * price.cache_write
    )
    return total / _MILLION
