"""Check a meal plan against the guardrails that need its recipes.

Defined terms: every recipe is batch-cooked on day 0, so a meal on plan day
``d`` is ``d`` days old. It is fresh when not frozen and ``d <= fridge_days``;
a frozen portion is valid on any day when the recipe is freezable. Lunch and
dinner need vegetables (breakfast is exempt); a recipe may take at most
``MAX_ACTIVE_MINUTES`` hands-on; the slot must be one of the recipe's slots.
In a plan of 2 or more days every recipe covers several days: it is eaten on at
least 2 distinct plan days (two slots on the same day count once).

Like the catalog loader, the checker reports every violation, not the first.
"""

from collections.abc import Mapping
from enum import StrEnum

from pydantic import BaseModel, ConfigDict

from meal_prep.plans.models import MealPlan, PlannedMeal
from meal_prep.recipes import MealSlot, ResolvedRecipe
from meal_prep.recipes.models import MAX_ACTIVE_MINUTES

SLOT_ORDER = {slot: index for index, slot in enumerate(MealSlot)}
VEGETABLE_SLOTS = frozenset({MealSlot.LUNCH, MealSlot.DINNER})


class ViolationCode(StrEnum):
    UNKNOWN_RECIPE = "unknown_recipe"
    WRONG_SLOT = "wrong_slot"
    TOO_SLOW = "too_slow"
    NO_VEGETABLES = "no_vegetables"
    NOT_FRESH = "not_fresh"
    NOT_FREEZABLE = "not_freezable"
    SINGLE_DAY = "single_day"


class Violation(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    code: ViolationCode
    day: int
    slot: MealSlot
    recipe_slug: str
    message: str


def check_plan(plan: MealPlan, recipes: Mapping[str, ResolvedRecipe]) -> list[Violation]:
    """Return every violation in ``plan``, ordered by day then slot (breakfast, lunch, dinner).

    A meal whose recipe is not in ``recipes`` yields only ``unknown_recipe``.
    """
    violations: list[Violation] = []
    for meal in _in_order(plan.meals):
        recipe = recipes.get(meal.recipe_slug)
        if recipe is None:
            violations.append(
                _violation(meal, ViolationCode.UNKNOWN_RECIPE, _unknown_message(meal))
            )
            continue
        for code in _recipe_violations(meal, recipe):
            violations.append(_violation(meal, code, _message(code, meal, recipe)))
    violations.extend(_single_day_violations(plan, recipes))
    # Stable sort: a meal's single_day follows its other violations.
    return sorted(violations, key=lambda v: (v.day, SLOT_ORDER[v.slot]))


def freshness_violation(meal: PlannedMeal, recipe: ResolvedRecipe) -> ViolationCode | None:
    """Return ``NOT_FRESH``, ``NOT_FREEZABLE`` or None for ``meal`` (cooked on day 0)."""
    if meal.frozen:
        # A frozen portion keeps for the whole (≤ 7-day) plan, but only if the dish freezes.
        return None if recipe.freezable else ViolationCode.NOT_FREEZABLE
    # Cooked on day 0, so a meal on day d is d days old.
    if meal.day <= recipe.fridge_days:
        return None
    return ViolationCode.NOT_FRESH


def _single_day_violations(
    plan: MealPlan, recipes: Mapping[str, ResolvedRecipe]
) -> list[Violation]:
    """One ``single_day`` per known recipe eaten on only one plan day (off for 1-day plans)."""
    if plan.days <= 1:
        return []
    days: dict[str, set[int]] = {}
    for meal in plan.meals:
        if meal.recipe_slug in recipes:
            days.setdefault(meal.recipe_slug, set()).add(meal.day)
    violations: list[Violation] = []
    for meal in _in_order(plan.meals):
        if len(days.get(meal.recipe_slug, ())) == 1:
            days.pop(meal.recipe_slug)  # report once, at the first (day, slot)
            code = ViolationCode.SINGLE_DAY
            detail = _message(code, meal, recipes[meal.recipe_slug])
            violations.append(_violation(meal, code, detail))
    return violations


def _in_order(meals: list[PlannedMeal]) -> list[PlannedMeal]:
    return sorted(meals, key=lambda m: (m.day, SLOT_ORDER[m.slot]))


def _recipe_violations(meal: PlannedMeal, recipe: ResolvedRecipe) -> list[ViolationCode]:
    codes: list[ViolationCode] = []
    if meal.slot not in recipe.meal_slots:
        codes.append(ViolationCode.WRONG_SLOT)
    if recipe.active_minutes > MAX_ACTIVE_MINUTES:
        codes.append(ViolationCode.TOO_SLOW)
    if meal.slot in VEGETABLE_SLOTS and not recipe.has_vegetables:
        codes.append(ViolationCode.NO_VEGETABLES)
    if (freshness := freshness_violation(meal, recipe)) is not None:
        codes.append(freshness)
    return codes


def _message(code: ViolationCode, meal: PlannedMeal, recipe: ResolvedRecipe) -> str:
    slug = recipe.slug
    match code:
        case ViolationCode.WRONG_SLOT:
            slots = ", ".join(recipe.meal_slots)
            return f"{slug} is for {slots}, not {meal.slot} — move it or pick a {meal.slot} recipe"
        case ViolationCode.TOO_SLOW:
            return (
                f"{slug} takes {recipe.active_minutes} active minutes "
                f"(limit {MAX_ACTIVE_MINUTES}) — pick a quicker recipe"
            )
        case ViolationCode.NO_VEGETABLES:
            return f"{slug} has no vegetables — pick a {meal.slot} recipe with vegetables"
        case ViolationCode.NOT_FRESH:
            if recipe.freezable:
                fix = "freeze it or pick another recipe"
            elif recipe.fridge_days > 0:
                fix = f"move it to day {recipe.fridge_days} or earlier, or pick another recipe"
            else:
                fix = "pick a recipe that keeps"
            return (
                f"{slug} keeps {recipe.fridge_days} day(s) after cooking; "
                f"eaten on day {meal.day} — {fix}"
            )
        case ViolationCode.NOT_FREEZABLE:
            return (
                f"{slug} is marked frozen but does not freeze — unmark it "
                f"(keeps {recipe.fridge_days} day(s)) or pick a freezable recipe"
            )
        case ViolationCode.SINGLE_DAY:
            return (
                f"{slug} is eaten on day {meal.day} only; a batch-cooked recipe must cover "
                f"at least 2 days — serve it on another day too or replace it"
            )
        case ViolationCode.UNKNOWN_RECIPE:
            return _unknown_message(meal)


def _unknown_message(meal: PlannedMeal) -> str:
    return f"unknown recipe '{meal.recipe_slug}' — pick a recipe from the catalog"


def _violation(meal: PlannedMeal, code: ViolationCode, detail: str) -> Violation:
    return Violation(
        code=code,
        day=meal.day,
        slot=meal.slot,
        recipe_slug=meal.recipe_slug,
        message=f"day {meal.day} {meal.slot}: {detail}",
    )
