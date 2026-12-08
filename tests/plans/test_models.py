from typing import Any

import pytest
from pydantic import ValidationError

from meal_prep.plans import MealPlan, PlannedMeal

SLOTS = ("breakfast", "lunch", "dinner")


def _meals(days: int) -> list[dict[str, Any]]:
    return [
        {"day": day, "slot": slot, "recipe_slug": "red-lentil-soup"}
        for day in range(1, days + 1)
        for slot in SLOTS
    ]


def _error(days: int, meals: list[dict[str, Any]]) -> str:
    with pytest.raises(ValidationError) as exc_info:
        MealPlan.model_validate({"days": days, "meals": meals})
    return str(exc_info.value)


def test_full_plan_accepted() -> None:
    plan = MealPlan.model_validate({"days": 2, "meals": _meals(2)})
    assert len(plan.meals) == 6
    assert plan.meals[0].frozen is False


def test_day_beyond_plan_rejected() -> None:
    meals = _meals(2)
    meals[-1]["day"] = 3
    error = _error(2, meals)
    assert "day 3 dinner: day is beyond the plan's 2" in error
    assert "day 2 dinner: no meal planned" in error


def test_duplicate_slot_rejected() -> None:
    meals = [*_meals(1), {"day": 1, "slot": "lunch", "recipe_slug": "overnight-oats"}]
    assert "day 1 lunch: more than one meal planned" in _error(1, meals)


def test_missing_slot_rejected() -> None:
    meals = [m for m in _meals(2) if (m["day"], m["slot"]) != (2, "breakfast")]
    error = _error(2, meals)
    assert "day 2 breakfast: no meal planned" in error
    assert "day 1" not in error


@pytest.mark.parametrize("days", [0, 8])
def test_days_out_of_range_rejected(days: int) -> None:
    with pytest.raises(ValidationError) as exc_info:
        MealPlan.model_validate({"days": days, "meals": []})
    assert exc_info.value.errors()[0]["loc"] == ("days",)


def test_day_zero_rejected() -> None:
    with pytest.raises(ValidationError):
        PlannedMeal.model_validate({"day": 0, "slot": "lunch", "recipe_slug": "x"})


def test_unknown_field_rejected() -> None:
    with pytest.raises(ValidationError):
        PlannedMeal.model_validate({"day": 1, "slot": "lunch", "recipe_slug": "x", "portions": 2})
