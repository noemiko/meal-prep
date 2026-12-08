from pathlib import Path
from typing import Any

import pytest

from meal_prep.plans import MealPlan, PlannedMeal, Violation, ViolationCode, check_plan
from meal_prep.plans.checks import freshness_violation
from meal_prep.recipes import MealSlot, ResolvedRecipe, load_catalog

TESTS_DIR = Path(__file__).parent.parent
REPO_ROOT = TESTS_DIR.parent
FIXTURE_RECIPES = TESTS_DIR / "fixtures" / "recipes"
FIXTURE_PLANS = TESTS_DIR / "fixtures" / "plans"

# Fixture catalog:
#   overnight-oats            breakfast       fridge 3, not freezable, no vegetables
#   red-lentil-soup           lunch, dinner   fridge 4, freezable,     vegetables
#   yogurt-honey-walnut-bowl  breakfast       fridge 0, not freezable, no vegetables


@pytest.fixture(scope="module")
def recipes() -> dict[str, ResolvedRecipe]:
    return {r.slug: r for r in load_catalog(FIXTURE_RECIPES).recipes}


def _load_plan(path: Path) -> MealPlan:
    return MealPlan.model_validate_json(path.read_bytes())


def _valid_plan(days: int = 3) -> dict[str, Any]:
    return {
        "days": days,
        "meals": [
            {"day": day, "slot": slot, "recipe_slug": slug}
            for day in range(1, days + 1)
            for slot, slug in (
                ("breakfast", "overnight-oats"),
                ("lunch", "red-lentil-soup"),
                ("dinner", "red-lentil-soup"),
            )
        ],
    }


def _plan_with(day: int, slot: str, slug: str, *, frozen: bool = False, days: int = 3) -> MealPlan:
    """The valid plan of ``days`` days with one meal replaced."""
    raw = _valid_plan(days)
    for meal in raw["meals"]:
        if (meal["day"], meal["slot"]) == (day, slot):
            meal.update(recipe_slug=slug, frozen=frozen)
    return MealPlan.model_validate(raw)


def _custom(base: ResolvedRecipe, **overrides: Any) -> ResolvedRecipe:
    """A recipe bypassing validation, e.g. one too slow for the catalog's own rules."""
    return ResolvedRecipe.model_construct(**{**dict(base), **overrides})


def _codes(violations: list[Violation]) -> list[tuple[int, MealSlot, ViolationCode]]:
    return [(v.day, v.slot, v.code) for v in violations]


def _meal(day: int, *, frozen: bool = False) -> PlannedMeal:
    return PlannedMeal(day=day, slot=MealSlot.DINNER, recipe_slug="test", frozen=frozen)


def test_valid_plan_has_no_violations(recipes: dict[str, ResolvedRecipe]) -> None:
    assert check_plan(_load_plan(FIXTURE_PLANS / "valid_3_days.json"), recipes) == []


def test_example_week_still_valid() -> None:
    corpus = {r.slug: r for r in load_catalog(REPO_ROOT / "data" / "recipes").recipes}
    plan = _load_plan(REPO_ROOT / "examples" / "plans" / "valid_week.json")
    assert plan.days == 7
    assert check_plan(plan, corpus) == []


def test_unknown_recipe_reported(recipes: dict[str, ResolvedRecipe]) -> None:
    violations = check_plan(_plan_with(2, "lunch", "dragon-stew"), recipes)
    assert _codes(violations) == [(2, MealSlot.LUNCH, ViolationCode.UNKNOWN_RECIPE)]
    assert violations[0].recipe_slug == "dragon-stew"
    assert "dragon-stew" in violations[0].message


def test_unknown_recipe_reported_alone(recipes: dict[str, ResolvedRecipe]) -> None:
    # Day 3 frozen dinner of an unknown recipe: no other rule can be applied.
    plan = _plan_with(3, "dinner", "dragon-stew", frozen=True)
    assert _codes(check_plan(plan, recipes)) == [(3, MealSlot.DINNER, ViolationCode.UNKNOWN_RECIPE)]


def test_wrong_slot_reported(recipes: dict[str, ResolvedRecipe]) -> None:
    violations = check_plan(_plan_with(1, "breakfast", "red-lentil-soup"), recipes)
    assert _codes(violations) == [(1, MealSlot.BREAKFAST, ViolationCode.WRONG_SLOT)]
    assert "day 1 breakfast: red-lentil-soup" in violations[0].message


def test_too_slow_reported(recipes: dict[str, ResolvedRecipe]) -> None:
    slow = _custom(recipes["red-lentil-soup"], slug="slow-stew", active_minutes=45)
    # One-day plan: single_day is off, so only the rule under test fires.
    plan = _plan_with(1, "dinner", "slow-stew", days=1)
    violations = check_plan(plan, {**recipes, "slow-stew": slow})
    assert _codes(violations) == [(1, MealSlot.DINNER, ViolationCode.TOO_SLOW)]
    assert "45" in violations[0].message


def test_breakfast_without_vegetables_allowed(recipes: dict[str, ResolvedRecipe]) -> None:
    assert recipes["overnight-oats"].has_vegetables is False
    assert check_plan(_plan_with(1, "breakfast", "overnight-oats"), recipes) == []


def test_lunch_without_vegetables_reported(recipes: dict[str, ResolvedRecipe]) -> None:
    lunch_oats = _custom(
        recipes["overnight-oats"],
        slug="oat-lunch",
        meal_slots=[MealSlot.BREAKFAST, MealSlot.LUNCH],
    )
    violations = check_plan(
        _plan_with(1, "lunch", "oat-lunch", days=1), {**recipes, "oat-lunch": lunch_oats}
    )
    assert _codes(violations) == [(1, MealSlot.LUNCH, ViolationCode.NO_VEGETABLES)]


def test_last_fresh_day_allowed(recipes: dict[str, ResolvedRecipe]) -> None:
    oats = recipes["overnight-oats"]
    assert oats.fridge_days == 3
    assert freshness_violation(_meal(3), oats) is None


def test_day_after_fridge_days_not_fresh(recipes: dict[str, ResolvedRecipe]) -> None:
    oats = recipes["overnight-oats"]
    assert freshness_violation(_meal(4), oats) is ViolationCode.NOT_FRESH
    violations = check_plan(_plan_with(4, "breakfast", "overnight-oats", days=4), recipes)
    assert _codes(violations) == [(4, MealSlot.BREAKFAST, ViolationCode.NOT_FRESH)]
    assert "keeps 3 day(s)" in violations[0].message
    assert "eaten on day 4" in violations[0].message


def test_zero_fridge_days_never_fresh(recipes: dict[str, ResolvedRecipe]) -> None:
    bowl = recipes["yogurt-honey-walnut-bowl"]
    assert bowl.fridge_days == 0
    assert freshness_violation(_meal(1), bowl) is ViolationCode.NOT_FRESH


def test_frozen_freezable_allowed_any_day(recipes: dict[str, ResolvedRecipe]) -> None:
    soup = recipes["red-lentil-soup"]
    assert soup.freezable is True
    for day in range(1, 8):
        assert freshness_violation(_meal(day, frozen=True), soup) is None
    assert freshness_violation(_meal(5), soup) is ViolationCode.NOT_FRESH


def test_frozen_not_freezable_reported(recipes: dict[str, ResolvedRecipe]) -> None:
    oats = recipes["overnight-oats"]
    # Not freezable regardless of day, even within the fridge window.
    assert freshness_violation(_meal(1, frozen=True), oats) is ViolationCode.NOT_FREEZABLE
    assert freshness_violation(_meal(6, frozen=True), oats) is ViolationCode.NOT_FREEZABLE
    violations = check_plan(_plan_with(2, "breakfast", "overnight-oats", frozen=True), recipes)
    assert _codes(violations) == [(2, MealSlot.BREAKFAST, ViolationCode.NOT_FREEZABLE)]


def test_all_violations_collected(recipes: dict[str, ResolvedRecipe]) -> None:
    violations = check_plan(_load_plan(FIXTURE_PLANS / "invalid_mixed.json"), recipes)
    assert _codes(violations) == [
        (2, MealSlot.BREAKFAST, ViolationCode.NOT_FREEZABLE),
        (2, MealSlot.LUNCH, ViolationCode.WRONG_SLOT),
        (2, MealSlot.LUNCH, ViolationCode.NO_VEGETABLES),
        (3, MealSlot.BREAKFAST, ViolationCode.NOT_FRESH),
        (3, MealSlot.BREAKFAST, ViolationCode.SINGLE_DAY),
        (3, MealSlot.DINNER, ViolationCode.UNKNOWN_RECIPE),
        (4, MealSlot.BREAKFAST, ViolationCode.NOT_FRESH),
        (5, MealSlot.BREAKFAST, ViolationCode.WRONG_SLOT),
        (5, MealSlot.LUNCH, ViolationCode.NOT_FRESH),
    ]
    assert all(v.message.startswith(f"day {v.day} {v.slot}: ") for v in violations)


def test_violations_ordered_by_day_and_slot(recipes: dict[str, ResolvedRecipe]) -> None:
    raw = _valid_plan(2)
    for meal in raw["meals"]:
        meal["recipe_slug"] = "dragon-stew"
    raw["meals"].reverse()
    violations = check_plan(MealPlan.model_validate(raw), recipes)
    assert [(v.day, v.slot) for v in violations] == [
        (1, MealSlot.BREAKFAST),
        (1, MealSlot.LUNCH),
        (1, MealSlot.DINNER),
        (2, MealSlot.BREAKFAST),
        (2, MealSlot.LUNCH),
        (2, MealSlot.DINNER),
    ]


def test_recipe_on_one_day_reported(recipes: dict[str, ResolvedRecipe]) -> None:
    stew = _custom(recipes["red-lentil-soup"], slug="one-day-stew")
    plan = _plan_with(2, "dinner", "one-day-stew")
    violations = check_plan(plan, {**recipes, "one-day-stew": stew})
    assert _codes(violations) == [(2, MealSlot.DINNER, ViolationCode.SINGLE_DAY)]
    assert violations[0].recipe_slug == "one-day-stew"
    assert "day 2 dinner: one-day-stew is eaten on day 2 only" in violations[0].message


def test_same_day_two_slots_counts_once(recipes: dict[str, ResolvedRecipe]) -> None:
    raw = _valid_plan(3)
    for meal in raw["meals"]:
        if meal["day"] == 1 and meal["slot"] in ("lunch", "dinner"):
            meal["recipe_slug"] = "one-day-stew"
    stew = _custom(recipes["red-lentil-soup"], slug="one-day-stew")
    violations = check_plan(MealPlan.model_validate(raw), {**recipes, "one-day-stew": stew})
    # Reported once, at the recipe's first (day, slot).
    assert _codes(violations) == [(1, MealSlot.LUNCH, ViolationCode.SINGLE_DAY)]


def test_single_day_off_for_one_day_plan(recipes: dict[str, ResolvedRecipe]) -> None:
    # Every recipe of a one-day plan is eaten on one day only.
    assert check_plan(MealPlan.model_validate(_valid_plan(1)), recipes) == []


def test_single_day_not_reported_for_unknown_recipe(recipes: dict[str, ResolvedRecipe]) -> None:
    violations = check_plan(_plan_with(2, "dinner", "dragon-stew"), recipes)
    assert _codes(violations) == [(2, MealSlot.DINNER, ViolationCode.UNKNOWN_RECIPE)]
