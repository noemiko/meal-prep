from pathlib import Path

import pytest

from meal_prep.agent import CatalogSource, FakePlanLLM, LLMUsage, candidates_by_slot, canned_draft
from meal_prep.agent.evaluate import estimate_cost, parse_days, run_eval

FIXTURE_RECIPES = Path(__file__).parent.parent / "fixtures" / "recipes"


def test_parse_days() -> None:
    assert parse_days("1-7") == [1, 2, 3, 4, 5, 6, 7]
    assert parse_days("3") == [3]
    assert parse_days("7,1, 3") == [1, 3, 7]
    for bad in ("0-3", "8", "x", "5-3", ""):
        with pytest.raises(ValueError, match="invalid days"):
            parse_days(bad)


def test_estimate_cost_uses_per_model_prices() -> None:
    usage = LLMUsage(
        input_tokens=1_000_000,
        output_tokens=1_000_000,
        cache_read_tokens=1_000_000,
        cache_write_tokens=1_000_000,
        model="claude-opus-5-5",
    )
    assert estimate_cost([usage]) == pytest.approx(4.00 + 20.00 + 0.20 + 5.00)
    assert estimate_cost([]) == 0.0
    assert estimate_cost([usage, usage.model_copy(update={"model": "unknown"})]) is None


def test_run_eval_summarizes_per_days() -> None:
    source = CatalogSource(FIXTURE_RECIPES)
    valid = canned_draft(3, candidates_by_slot(source))
    seen: list[tuple[int, int]] = []
    (stats,) = run_eval(
        [3],
        2,
        source,
        lambda: FakePlanLLM([valid]),
        on_result=lambda n, run, result: seen.append((n, run)),
    )
    assert seen == [(3, 1), (3, 2)]
    assert (stats.days, stats.runs, stats.passed, stats.pass_rate) == (3, 2, 2, 1.0)
    assert stats.mean_repairs == 0
    assert 0 <= stats.p50_seconds <= stats.max_seconds
    assert stats.cost_usd is None  # the fake model has no price
    assert stats.problems == []
