"""Typed shape of a multi-day meal plan.

Shape rules (day range, one meal per day and slot, every slot filled) are
enforced at construction; rules that need the recipes live in ``checks``.
"""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, model_validator

from meal_prep.recipes import MealSlot

MAX_PLAN_DAYS = 7


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class PlannedMeal(_Model):
    """One meal of a plan: which recipe is eaten on which day and slot.

    ``frozen`` marks a portion frozen on the cooking day (day 0) and thawed for this meal.
    """

    day: Annotated[int, Field(ge=1)]
    slot: MealSlot
    recipe_slug: str
    frozen: bool = False


class MealPlan(_Model):
    """A plan of ``days`` days with exactly one meal per day and slot."""

    days: Annotated[int, Field(ge=1, le=MAX_PLAN_DAYS)]
    meals: list[PlannedMeal]

    @model_validator(mode="after")
    def _check_shape(self) -> "MealPlan":
        problems: list[str] = []
        seen: set[tuple[int, MealSlot]] = set()
        for meal in self.meals:
            if meal.day > self.days:
                problems.append(f"day {meal.day} {meal.slot}: day is beyond the plan's {self.days}")
            key = (meal.day, meal.slot)
            if key in seen:
                problems.append(f"day {meal.day} {meal.slot}: more than one meal planned")
            seen.add(key)
        problems.extend(
            f"day {day} {slot}: no meal planned"
            for day in range(1, self.days + 1)
            for slot in MealSlot
            if (day, slot) not in seen
        )
        if problems:
            raise ValueError("; ".join(problems))
        return self
