from pathlib import Path

import pytest

from meal_prep.agent import (
    CatalogSource,
    DraftMeal,
    DraftRequest,
    FakePlanLLM,
    LLMUsage,
    PlanDraft,
    PlanLLMError,
    ProgressEvent,
    candidates_by_slot,
    canned_draft,
    generate_plan,
)
from meal_prep.agent.llm import FAKE_USAGE
from meal_prep.plans import MAX_PLAN_DAYS, check_plan
from meal_prep.recipes import MealSlot

TESTS_DIR = Path(__file__).parent.parent
FIXTURE_RECIPES = TESTS_DIR / "fixtures" / "recipes"
CORPUS = TESTS_DIR.parent / "data" / "recipes"

# Fixture catalog: overnight-oats (breakfast, fridge 3), red-lentil-soup (lunch/dinner,
# fridge 4, freezable), yogurt-honey-walnut-bowl (breakfast, fridge 0).
DAYS = 3


@pytest.fixture(scope="module")
def source() -> CatalogSource:
    return CatalogSource(FIXTURE_RECIPES)


def _draft(
    breakfast: str = "overnight-oats", *, drop: tuple[int, MealSlot] | None = None
) -> PlanDraft:
    """The valid 3-day fixture draft, with day 1 breakfast replaced or one meal dropped."""
    meals = [
        DraftMeal(
            day=day,
            slot=slot,
            recipe_slug=breakfast if (day, slot) == (1, MealSlot.BREAKFAST) else slug,
            frozen=False,
        )
        for day in range(1, DAYS + 1)
        for slot, slug in (
            (MealSlot.BREAKFAST, "overnight-oats"),
            (MealSlot.LUNCH, "red-lentil-soup"),
            (MealSlot.DINNER, "red-lentil-soup"),
        )
        if (day, slot) != drop
    ]
    return PlanDraft(meals=meals)


VALID = _draft()
# yogurt bowl on day 1 only: not_fresh (keeps 0 days) and single_day.
VIOLATING = _draft("yogurt-honey-walnut-bowl")
MISSING_MEAL = _draft(drop=(2, MealSlot.LUNCH))


def test_valid_first_draft_one_call(source: CatalogSource) -> None:
    llm = FakePlanLLM([VALID])
    result = generate_plan(DAYS, source, llm)
    assert result.plan is not None
    assert result.plan.days == DAYS and len(result.plan.meals) == 9
    assert result.problems == []
    assert result.attempts == 1 and len(llm.requests) == 1
    assert len(result.usage) == 1
    assert result.seconds >= 0
    first = llm.requests[0]
    assert first.days == DAYS and first.previous is None and first.problems == []
    assert [r.slug for r in first.candidates[MealSlot.LUNCH]] == ["red-lentil-soup"]


def test_repair_fixes_violation_two_calls(source: CatalogSource) -> None:
    llm = FakePlanLLM([VIOLATING, VALID])
    result = generate_plan(DAYS, source, llm)
    assert result.plan is not None
    assert result.attempts == 2 and len(llm.requests) == 2
    assert len(result.usage) == 2


def test_shape_error_is_repaired(source: CatalogSource) -> None:
    llm = FakePlanLLM([MISSING_MEAL, VALID])
    result = generate_plan(DAYS, source, llm)
    assert result.plan is not None
    assert llm.requests[1].problems == ["day 2 lunch: no meal planned"]


def test_gives_up_after_max_repairs(source: CatalogSource) -> None:
    llm = FakePlanLLM([VIOLATING, MISSING_MEAL, VIOLATING])
    result = generate_plan(DAYS, source, llm)
    assert result.plan is None
    assert result.attempts == 3 and len(llm.requests) == 3
    assert result.problems
    assert any("yogurt-honey-walnut-bowl" in p for p in result.problems)


def test_repair_request_contains_violation_messages(source: CatalogSource) -> None:
    llm = FakePlanLLM([VIOLATING, VALID])
    generate_plan(DAYS, source, llm)
    repair = llm.requests[1]
    assert repair.previous == VIOLATING
    assert repair.problems == [
        "day 1 breakfast: yogurt-honey-walnut-bowl keeps 0 day(s) after cooking; "
        "eaten on day 1 — pick a recipe that keeps",
        "day 1 breakfast: yogurt-honey-walnut-bowl is eaten on day 1 only; a batch-cooked "
        "recipe must cover at least 2 days — serve it on another day too or replace it",
    ]


def test_progress_events_in_order(source: CatalogSource) -> None:
    events: list[ProgressEvent] = []
    generate_plan(DAYS, source, FakePlanLLM([VIOLATING, VALID]), on_progress=events.append)
    assert events == [
        ProgressEvent("finding_recipes", 0, 0),
        ProgressEvent("drafting", 0, 0),
        ProgressEvent("checking", 0, 0),
        ProgressEvent("repairing", 1, 2),
        ProgressEvent("checking", 1, 0),
        ProgressEvent("done", 1, 0),
    ]

    failed: list[ProgressEvent] = []
    generate_plan(DAYS, source, FakePlanLLM([VIOLATING]), max_repairs=0, on_progress=failed.append)
    assert [e.step for e in failed] == ["finding_recipes", "drafting", "checking", "failed"]
    assert failed[-1] == ProgressEvent("failed", 0, 2)


@pytest.mark.parametrize("days", range(1, MAX_PLAN_DAYS + 1))
def test_canned_draft_valid_for_corpus(days: int) -> None:
    corpus = CatalogSource(CORPUS)
    result = generate_plan(
        days, corpus, FakePlanLLM([canned_draft(days, candidates_by_slot(corpus))])
    )
    assert result.problems == []
    assert result.plan is not None
    assert check_plan(result.plan, {r.slug: r for r in corpus.recipes}) == []


class _FailingLLM:
    """Raises ``PlanLLMError`` on the call numbered ``fail_on`` (1-based), else drafts VIOLATING."""

    def __init__(self, fail_on: int) -> None:
        self.fail_on = fail_on
        self.calls = 0

    def draft(self, request: DraftRequest) -> tuple[PlanDraft, LLMUsage]:
        self.calls += 1
        if self.calls == self.fail_on:
            raise PlanLLMError("Claude declined to draft the plan", usage=FAKE_USAGE)
        return VIOLATING, FAKE_USAGE


@pytest.mark.parametrize("fail_on", [1, 2])
def test_llm_error_fails_generation(source: CatalogSource, fail_on: int) -> None:
    events: list[ProgressEvent] = []
    llm = _FailingLLM(fail_on)
    result = generate_plan(DAYS, source, llm, on_progress=events.append)
    assert result.plan is None
    assert result.problems == ["model error: Claude declined to draft the plan"]
    assert result.attempts == fail_on and llm.calls == fail_on
    assert len(result.usage) == fail_on
    assert events[-1] == ProgressEvent("failed", fail_on - 1, 1)
