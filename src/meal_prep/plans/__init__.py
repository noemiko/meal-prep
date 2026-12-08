"""Meal plans: the multi-day plan model and the guardrail checker."""

from meal_prep.plans.checks import Violation, ViolationCode, check_plan
from meal_prep.plans.models import MAX_PLAN_DAYS, MealPlan, PlannedMeal

__all__ = [
    "MAX_PLAN_DAYS",
    "MealPlan",
    "PlannedMeal",
    "Violation",
    "ViolationCode",
    "check_plan",
]
