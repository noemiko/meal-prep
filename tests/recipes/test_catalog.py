from pathlib import Path
from typing import Any

import pytest

from meal_prep.recipes import CatalogError, RecipeCategory, load_catalog
from meal_prep.recipes.catalog import unit_error
from meal_prep.recipes.models import Ingredient, RecipeIngredient

from .conftest import Edit


def _recipe(content: dict[str, Any], slug: str) -> dict[str, Any]:
    recipe: dict[str, Any] = next(r for r in content["recipes"] if r["slug"] == slug)
    return recipe


def _load_errors(data_dir: Path) -> list[str]:
    with pytest.raises(CatalogError) as exc_info:
        load_catalog(data_dir)
    return exc_info.value.errors


def test_fixture_catalog_loads(fixture_dir: Path) -> None:
    catalog = load_catalog(fixture_dir)
    assert {r.slug for r in catalog.recipes} == {
        "overnight-oats",
        "red-lentil-soup",
        "yogurt-honey-walnut-bowl",
    }
    assert len(catalog.keeping_rules) == len(RecipeCategory)
    assert "banana" in catalog.ingredients


def test_default_data_dir_loads() -> None:
    repo_data = Path(__file__).parents[2] / "data" / "recipes"
    assert load_catalog(repo_data).recipes


def test_keeping_resolved_from_category(fixture_dir: Path) -> None:
    by_slug = {r.slug: r for r in load_catalog(fixture_dir).recipes}
    soup = by_slug["red-lentil-soup"]
    assert (soup.fridge_days, soup.freezable) == (4, True)
    oats = by_slug["overnight-oats"]
    assert (oats.fridge_days, oats.freezable) == (3, False)
    bowl = by_slug["yogurt-honey-walnut-bowl"]
    assert (bowl.fridge_days, bowl.freezable) == (0, False)


def test_has_vegetables_derived(fixture_dir: Path) -> None:
    by_slug = {r.slug: r for r in load_catalog(fixture_dir).recipes}
    assert by_slug["red-lentil-soup"].has_vegetables is True
    assert by_slug["yogurt-honey-walnut-bowl"].has_vegetables is False
    assert by_slug["overnight-oats"].has_vegetables is False


def test_unknown_ingredient_reported(data_dir: Path, edit: Edit) -> None:
    edit(
        "recipes.yaml",
        lambda c: _recipe(c, "red-lentil-soup")["ingredients"].append(
            {"ingredient": "dragon-fruit", "quantity": 1, "unit": "piece"}
        ),
    )
    errors = _load_errors(data_dir)
    assert len(errors) == 1
    assert "recipes.yaml" in errors[0]
    assert "red-lentil-soup" in errors[0]
    assert "dragon-fruit" in errors[0]


def test_incompatible_unit_reported(data_dir: Path, edit: Edit) -> None:
    # milk's base unit is ml and it has no grams_per_piece.
    edit(
        "recipes.yaml",
        lambda c: _recipe(c, "overnight-oats")["ingredients"].append(
            {"ingredient": "milk", "quantity": 100, "unit": "g"}
        ),
    )
    errors = _load_errors(data_dir)
    assert len(errors) == 1
    assert "overnight-oats" in errors[0]
    assert "milk" in errors[0]


def test_piece_rejected_without_grams_per_piece(data_dir: Path, edit: Edit) -> None:
    edit(
        "recipes.yaml",
        lambda c: _recipe(c, "red-lentil-soup")["ingredients"].append(
            {"ingredient": "red-lentils", "quantity": 1, "unit": "piece"}
        ),
    )
    errors = _load_errors(data_dir)
    assert len(errors) == 1
    assert "red-lentils" in errors[0]


def test_piece_allowed_with_grams_per_piece() -> None:
    banana = Ingredient.model_validate(
        {
            "slug": "banana",
            "name": "banana",
            "category": "fruit",
            "base_unit": "g",
            "grams_per_piece": 120,
        }
    )
    piece = RecipeIngredient.model_validate(
        {"ingredient": "banana", "quantity": 1, "unit": "piece"}
    )
    grams = RecipeIngredient.model_validate({"ingredient": "banana", "quantity": 100, "unit": "g"})
    millilitres = RecipeIngredient.model_validate(
        {"ingredient": "banana", "quantity": 100, "unit": "ml"}
    )
    assert unit_error(piece, banana) is None
    assert unit_error(grams, banana) is None
    assert unit_error(millilitres, banana) is not None


def test_missing_keeping_rule_reported(data_dir: Path, edit: Edit) -> None:
    edit(
        "keeping_rules.yaml",
        lambda c: c.update(
            keeping_rules=[r for r in c["keeping_rules"] if r["category"] != "soup_stew"]
        ),
    )
    errors = _load_errors(data_dir)
    assert len(errors) == 1
    assert "red-lentil-soup" in errors[0]
    assert "soup_stew" in errors[0]


def test_duplicate_slugs_reported(data_dir: Path, edit: Edit) -> None:
    edit("recipes.yaml", lambda c: c["recipes"].append(dict(c["recipes"][0])))
    edit("ingredients.yaml", lambda c: c["ingredients"].append(dict(c["ingredients"][0])))
    errors = _load_errors(data_dir)
    assert any("duplicate recipe 'overnight-oats'" in e for e in errors)
    assert any("duplicate ingredient 'rolled-oats'" in e for e in errors)


def test_all_errors_collected(data_dir: Path, edit: Edit) -> None:
    def break_recipes(content: dict[str, Any]) -> None:
        soup = _recipe(content, "red-lentil-soup")
        soup["active_minutes"] = 45
        soup["total_minutes"] = 60
        soup["ingredients"].append({"ingredient": "sea-salt", "quantity": 1, "unit": "tsp"})
        oats = _recipe(content, "overnight-oats")
        oats["ingredients"].append({"ingredient": "dragon-fruit", "quantity": 1, "unit": "g"})
        bowl = _recipe(content, "yogurt-honey-walnut-bowl")
        bowl["ingredients"].append({"ingredient": "milk", "quantity": 1, "unit": "g"})

    edit("recipes.yaml", break_recipes)
    edit(
        "ingredients.yaml",
        lambda c: c["ingredients"].append(
            {"slug": "bad", "name": "bad", "category": "mineral", "base_unit": "g"}
        ),
    )

    errors = _load_errors(data_dir)
    assert len(errors) == 5
    joined = "\n".join(errors)
    assert "recipes.yaml: recipe 'red-lentil-soup': active_minutes" in joined
    # A recipe failing field validation still has its ingredient lines cross-checked.
    assert "recipe 'red-lentil-soup': unknown ingredient 'sea-salt'" in joined
    assert "overnight-oats" in joined and "dragon-fruit" in joined
    assert "yogurt-honey-walnut-bowl" in joined and "milk" in joined
    assert "ingredients.yaml: ingredient 'bad': category" in joined


def test_missing_file_reported(data_dir: Path) -> None:
    (data_dir / "ingredients.yaml").unlink()
    errors = _load_errors(data_dir)
    assert any(e.startswith("ingredients.yaml: cannot read") for e in errors)
