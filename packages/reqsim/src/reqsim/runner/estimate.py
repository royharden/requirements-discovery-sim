"""Pure worst-case arithmetic. An estimate grants no dispatch or budget authority."""

from dataclasses import dataclass
from decimal import Context, Decimal, Inexact, MAX_EMAX, MIN_EMIN, ROUND_HALF_EVEN, Rounded, localcontext
from typing import Mapping


@dataclass(frozen=True)
class Price:
    input_per_million: Decimal
    output_per_million: Decimal
    dated_snapshot: str

    def __post_init__(self) -> None:
        for value in (self.input_per_million, self.output_per_million):
            if not isinstance(value, Decimal) or not value.is_finite() or value < 0:
                raise ValueError("price must be a finite nonnegative Decimal")
        if not self.dated_snapshot:
            raise ValueError("dated price snapshot required")


def estimate(
    *, episodes_by_model: Mapping[str, int], prices: Mapping[str, Price],
    max_input_tokens: int, max_output_tokens: int, steps: int = 30,
    nondispatch_retries: int = 1,
) -> dict:
    """Reserve at most one future proven-nondispatch retry per step in arithmetic.

    max_input_tokens is the full growing transcript envelope PER step, not just
    the initial ticket length. No token estimator or price lookup is performed.
    """
    for value in (max_input_tokens, max_output_tokens, steps):
        if type(value) is not int or value <= 0:
            raise ValueError("token envelopes and steps must be positive integers")
    if steps > 30 or type(nondispatch_retries) is not int or nondispatch_retries not in (0, 1):
        raise ValueError("protocol bounds exceeded")
    if not episodes_by_model:
        raise ValueError("empty model grid")
    rows = []
    total = Decimal(0)
    for model, episodes in sorted(episodes_by_model.items()):
        if not model or type(episodes) is not int or episodes <= 0:
            raise ValueError("positive episode count and model pin required")
        if model not in prices:
            raise ValueError(f"unknown price for {model}; estimate refused")
        price = prices[model]
        records = episodes * steps * (1 + nondispatch_retries)
        # A caller's ambient precision/traps must never round a budget estimate.
        # Size an exact private context for both price scales and integer products.
        digits = len(str(records)) + max(len(str(max_input_tokens)), len(str(max_output_tokens)))
        prices_pair = (price.input_per_million, price.output_per_million)
        scale = min(value.as_tuple().exponent for value in prices_pair)
        precision = digits + max(len(value.as_tuple().digits) + value.as_tuple().exponent - scale
                                 for value in prices_pair) + 3
        context = Context(prec=max(34, precision), rounding=ROUND_HALF_EVEN,
                          Emin=MIN_EMIN, Emax=MAX_EMAX, traps=[Inexact, Rounded])
        with localcontext(context):
            amount = Decimal(records) * (
                Decimal(max_input_tokens) * price.input_per_million
                + Decimal(max_output_tokens) * price.output_per_million
            ) / Decimal(1_000_000)
        rows.append({"model": model, "episodes": episodes, "planned_steps": episodes * steps,
                     "max_dispatch_records": records, "worst_case_usd": str(amount),
                     "price_snapshot": price.dated_snapshot})
        # Totals also align every input scale exactly, including multiple models.
        total_scale = min(total.as_tuple().exponent, amount.as_tuple().exponent)
        total_precision = max(len(value.as_tuple().digits) + value.as_tuple().exponent - total_scale
                              for value in (total, amount)) + 1
        with localcontext(Context(prec=max(34, total_precision), rounding=ROUND_HALF_EVEN,
                                  Emin=MIN_EMIN, Emax=MAX_EMAX, traps=[Inexact, Rounded])):
            total += amount
    return {"status": "ESTIMATE_ONLY_NOT_AUTHORIZATION", "models": rows,
            "worst_case_usd": str(total), "live_dispatch_enabled": False}
