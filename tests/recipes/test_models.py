from typing import Any

import pytest
from pydantic import ValidationError

from meal_prep.recipes import Ingredient, KeepingRule, Recipe


def test_valid_recipe_accepted(valid_recipe: dict[str, Any]) -> None:
    recipe = Recipe.model_validate(valid_recipe)
    assert recipe.active_minutes == 20
    assert recipe.tags == []


def test_active_minutes_over_30_rejected(valid_recipe: dict[str, Any]) -> None:
    valid_recipe |= {"active_minutes": 31, "total_minutes": 40}
    with pytest.raises(ValidationError, match="active_minutes"):
        Recipe.model_validate(valid_recipe)


def test_active_minutes_of_30_accepted(valid_recipe: dict[str, Any]) -> None:
    valid_recipe |= {"active_minutes": 30, "total_minutes": 30}
    assert Recipe.model_validate(valid_recipe).active_minutes == 30


def test_total_less_than_active_rejected(valid_recipe: dict[str, Any]) -> None:
    valid_recipe |= {"active_minutes": 20, "total_minutes": 10}
    with pytest.raises(ValidationError, match="total_minutes"):
        Recipe.model_validate(valid_recipe)


def test_overnight_oats_valid_long_total(valid_recipe: dict[str, Any]) -> None:
    valid_recipe |= {
        "slug": "overnight-oats",
        "category": "overnight_breakfast",
        "meal_slots": ["breakfast"],
        "active_minutes": 5,
        "total_minutes": 480,
    }
    recipe = Recipe.model_validate(valid_recipe)
    assert (recipe.active_minutes, recipe.total_minutes) == (5, 480)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("slug", "Not Kebab"),
        ("meal_slots", []),
        ("meal_slots", ["lunch", "lunch"]),
        ("meal_slots", ["brunch"]),
        ("category", "unknown_category"),
        ("servings", 0),
        ("ingredients", []),
        ("steps", []),
    ],
)
def test_invalid_recipe_fields_rejected(
    valid_recipe: dict[str, Any], field: str, value: object
) -> None:
    valid_recipe[field] = value
    with pytest.raises(ValidationError):
        Recipe.model_validate(valid_recipe)


def test_non_positive_quantity_rejected(valid_recipe: dict[str, Any]) -> None:
    valid_recipe["ingredients"] = [{"ingredient": "onion", "quantity": 0, "unit": "g"}]
    with pytest.raises(ValidationError, match="quantity"):
        Recipe.model_validate(valid_recipe)


def test_unknown_field_rejected(valid_recipe: dict[str, Any]) -> None:
    valid_recipe["fridge_days"] = 3
    with pytest.raises(ValidationError, match="fridge_days"):
        Recipe.model_validate(valid_recipe)


@pytest.mark.parametrize("fridge_days", [-1, 8])
def test_fridge_days_out_of_range_rejected(fridge_days: int) -> None:
    with pytest.raises(ValidationError, match="fridge_days"):
        KeepingRule.model_validate(
            {"category": "soup_stew", "fridge_days": fridge_days, "freezable": True}
        )


def test_grams_per_piece_must_be_positive() -> None:
    with pytest.raises(ValidationError, match="grams_per_piece"):
        Ingredient.model_validate(
            {
                "slug": "onion",
                "name": "onion",
                "category": "vegetable",
                "base_unit": "g",
                "grams_per_piece": 0,
            }
        )
