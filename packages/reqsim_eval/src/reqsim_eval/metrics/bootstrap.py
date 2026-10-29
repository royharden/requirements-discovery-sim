"""Seeded percentile interval over equally weighted scenarios, stratified by family."""

from __future__ import annotations

from math import isfinite
from random import Random
from typing import Mapping, Sequence


def stratified_interval(families: Mapping[str, Sequence[float]], *, seed: int) -> list[float]:
    """Exactly 10,000 draws; fixed family sizes, replacement within each family."""
    if type(seed) is not int or seed < 0:
        raise ValueError("bootstrap seed must be a nonnegative integer")
    if not families or any(not values for values in families.values()):
        raise ValueError("bootstrap requires nonempty families")
    if any(not isfinite(value) for values in families.values() for value in values):
        raise ValueError("bootstrap values must be finite")
    count = sum(len(values) for values in families.values())
    rng = Random(seed)
    samples: list[float] = []
    for _ in range(10000):
        total = 0.0
        for _, values in sorted(families.items()):
            total += sum(rng.choice(values) for _ in values)
        samples.append(total / count)
    samples.sort()

    def percentile(fraction: float) -> float:
        position = (len(samples) - 1) * fraction
        low = int(position)
        high = min(low + 1, len(samples) - 1)
        return samples[low] + (samples[high] - samples[low]) * (position - low)

    return [percentile(0.025), percentile(0.975)]
