"""Measure plan generation: pass rate, repairs, latency, tokens and estimated cost per N."""

import statistics
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass

from meal_prep.agent.graph import DEFAULT_MAX_REPAIRS, GenerationResult, generate_plan
from meal_prep.agent.llm import LLMUsage, PlanLLM
from meal_prep.agent.sources import RecipeSource
from meal_prep.plans import MAX_PLAN_DAYS


@dataclass(frozen=True)
class Price:
    """USD per million tokens. ``cache_write`` is the 5-minute cache write rate (1.25x input)."""

    input: float
    output: float
    cache_read: float
    cache_write: float


# APPROXIMATE prices, USD per million tokens, from the Claude model catalog as of Dec 2026.
# They are for rough eval estimates only: check the Anthropic pricing page before relying on
# them. A model missing here (e.g. a refusal-fallback model) makes the estimate unknown.
PRICES: dict[str, Price] = {
    "claude-opus-5-5": Price(input=4.00, output=20.00, cache_read=0.20, cache_write=5.00),
    "claude-sonnet-5-5": Price(input=2.00, output=10.00, cache_read=0.10, cache_write=2.50),
    "claude-fable-5-2": Price(input=8.00, output=40.00, cache_read=0.20, cache_write=10.00),
}


def estimate_cost(usage: Iterable[LLMUsage]) -> float | None:
    """Approximate USD cost of ``usage``; None when any call ran on a model without a price."""
    total = 0.0
    for u in usage:
        price = PRICES.get(u.model)
        if price is None:
            return None
        total += (
            u.input_tokens * price.input
            + u.output_tokens * price.output
            + u.cache_read_tokens * price.cache_read
            + u.cache_write_tokens * price.cache_write
        ) / 1_000_000
    return total


@dataclass(frozen=True)
class DaysStats:
    """Results of ``runs`` generations of a ``days``-day plan.

    ``mean_repairs`` counts repair rounds (model calls after the first draft);
    ``input_tokens`` excludes cache reads and writes, which are counted separately.
    """

    days: int
    runs: int
    passed: int
    pass_rate: float
    mean_repairs: float
    p50_seconds: float
    max_seconds: float
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    cache_write_tokens: int
    cost_usd: float | None
    cost_per_run_usd: float | None
    problems: list[str]


def summarize(days: int, results: Sequence[GenerationResult]) -> DaysStats:
    usage = [u for result in results for u in result.usage]
    seconds = [result.seconds for result in results]
    passed = sum(result.plan is not None for result in results)
    cost = estimate_cost(usage)
    return DaysStats(
        days=days,
        runs=len(results),
        passed=passed,
        pass_rate=passed / len(results),
        mean_repairs=statistics.mean(max(result.attempts - 1, 0) for result in results),
        p50_seconds=statistics.median(seconds),
        max_seconds=max(seconds),
        input_tokens=sum(u.input_tokens for u in usage),
        output_tokens=sum(u.output_tokens for u in usage),
        cache_read_tokens=sum(u.cache_read_tokens for u in usage),
        cache_write_tokens=sum(u.cache_write_tokens for u in usage),
        cost_usd=cost,
        cost_per_run_usd=None if cost is None else cost / len(results),
        problems=[p for result in results if result.plan is None for p in result.problems],
    )


def run_eval(
    days: Sequence[int],
    runs: int,
    source: RecipeSource,
    make_llm: Callable[[], PlanLLM],
    max_repairs: int = DEFAULT_MAX_REPAIRS,
    on_result: Callable[[int, int, GenerationResult], None] | None = None,
) -> list[DaysStats]:
    """Run ``runs`` generations for each N in ``days``; ``on_result(n, run, result)`` per run."""
    stats: list[DaysStats] = []
    for n in days:
        results: list[GenerationResult] = []
        for run in range(1, runs + 1):
            result = generate_plan(n, source, make_llm(), max_repairs=max_repairs)
            results.append(result)
            if on_result is not None:
                on_result(n, run, result)
        stats.append(summarize(n, results))
    return stats


def parse_days(spec: str) -> list[int]:
    """``"1-7"``, ``"3"`` or ``"1,3,7"`` → sorted distinct day counts within 1–MAX_PLAN_DAYS."""
    days: set[int] = set()
    try:
        for part in spec.split(","):
            low, _, high = part.strip().partition("-")
            first, last = int(low), int(high or low)
            days.update(range(first, last + 1))
    except ValueError:
        raise ValueError(f"invalid days '{spec}': use N, A-B or a comma list") from None
    if not days or min(days) < 1 or max(days) > MAX_PLAN_DAYS:
        raise ValueError(f"invalid days '{spec}': each N must be 1–{MAX_PLAN_DAYS}")
    return sorted(days)
