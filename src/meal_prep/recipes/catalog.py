"""Load the recipe YAML files, validate every record and cross-validate them.

The loader never stops at the first problem: it collects every error (each
naming its file and, where known, the recipe or ingredient slug) and raises a
single :class:`CatalogError` at the end.
"""

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ValidationError

from meal_prep.recipes.models import (
    Ingredient,
    IngredientCategory,
    KeepingRule,
    Recipe,
    RecipeCategory,
    RecipeIngredient,
    ResolvedRecipe,
    Unit,
)

DEFAULT_DATA_DIR = Path("data/recipes")

INGREDIENTS_FILE = "ingredients.yaml"
KEEPING_RULES_FILE = "keeping_rules.yaml"
RECIPES_FILE = "recipes.yaml"


class CatalogError(Exception):
    """Raised when the catalog has one or more problems; ``errors`` lists all of them."""

    def __init__(self, errors: list[str]) -> None:
        self.errors = errors
        super().__init__(f"{len(errors)} catalog error(s):\n" + "\n".join(errors))


@dataclass(frozen=True)
class Catalog:
    ingredients: Mapping[str, Ingredient]
    keeping_rules: Mapping[RecipeCategory, KeepingRule]
    recipes: list[ResolvedRecipe]


def load_catalog(data_dir: Path = DEFAULT_DATA_DIR) -> Catalog:
    errors: list[str] = []

    ingredients, _ = _load_records(
        data_dir / INGREDIENTS_FILE, "ingredients", Ingredient, "ingredient", "slug", errors
    )
    rules, _ = _load_records(
        data_dir / KEEPING_RULES_FILE,
        "keeping_rules",
        KeepingRule,
        "keeping rule",
        "category",
        errors,
    )
    recipes, invalid_recipes = _load_records(
        data_dir / RECIPES_FILE, "recipes", Recipe, "recipe", "slug", errors
    )

    _report_duplicates(INGREDIENTS_FILE, "ingredient", [i.slug for i in ingredients], errors)
    _report_duplicates(KEEPING_RULES_FILE, "keeping rule", [str(r.category) for r in rules], errors)
    _report_duplicates(RECIPES_FILE, "recipe", [r.slug for r in recipes], errors)

    vocabulary = {i.slug: i for i in ingredients}
    rule_table = {r.category: r for r in rules}

    resolved = [
        r
        for recipe in recipes
        if (r := _resolve(recipe, vocabulary, rule_table, errors)) is not None
    ]
    # A recipe that failed field validation still gets its ingredient lines
    # cross-checked, so one run reports every problem with it.
    for raw in invalid_recipes:
        _check_raw_lines(raw, vocabulary, errors)

    if errors:
        raise CatalogError(errors)
    return Catalog(ingredients=vocabulary, keeping_rules=rule_table, recipes=resolved)


def unit_error(line: RecipeIngredient, ingredient: Ingredient) -> str | None:
    """Return why ``line``'s unit is incompatible with its vocabulary entry, or None if it is fine.

    Rule: the line's unit must equal the entry's ``base_unit``, or be ``piece``
    when the entry defines ``grams_per_piece``.
    """
    if line.unit == ingredient.base_unit:
        return None
    if line.unit == Unit.PIECE and ingredient.grams_per_piece is not None:
        return None
    allowed = f"'{ingredient.base_unit}'"
    if ingredient.grams_per_piece is not None:
        allowed += " or 'piece'"
    return f"unit '{line.unit}' incompatible with vocabulary entry (allowed: {allowed})"


def _resolve(
    recipe: Recipe,
    vocabulary: Mapping[str, Ingredient],
    rule_table: Mapping[RecipeCategory, KeepingRule],
    errors: list[str],
) -> ResolvedRecipe | None:
    where = f"{RECIPES_FILE}: recipe '{recipe.slug}'"
    ok, has_vegetables = _check_lines(where, recipe.ingredients, vocabulary, errors)

    rule = rule_table.get(recipe.category)
    if rule is None:
        errors.append(
            f"{where}: no keeping rule for category '{recipe.category}' "
            f"(add it to {KEEPING_RULES_FILE})"
        )
        ok = False

    if not ok or rule is None:
        return None
    return ResolvedRecipe.model_validate(
        {
            **recipe.model_dump(),
            "fridge_days": rule.fridge_days,
            "freezable": rule.freezable,
            "has_vegetables": has_vegetables,
        }
    )


def _check_lines(
    where: str,
    lines: list[RecipeIngredient],
    vocabulary: Mapping[str, Ingredient],
    errors: list[str],
) -> tuple[bool, bool]:
    """Check references and units of ingredient lines; return ``(ok, has_vegetables)``."""
    ok = True
    has_vegetables = False
    for line in lines:
        ingredient = vocabulary.get(line.ingredient)
        if ingredient is None:
            errors.append(
                f"{where}: unknown ingredient '{line.ingredient}' (not in {INGREDIENTS_FILE})"
            )
            ok = False
            continue
        if (problem := unit_error(line, ingredient)) is not None:
            errors.append(f"{where}: ingredient '{line.ingredient}': {problem}")
            ok = False
        if ingredient.category is IngredientCategory.VEGETABLE:
            has_vegetables = True
    return ok, has_vegetables


def _check_raw_lines(raw: object, vocabulary: Mapping[str, Ingredient], errors: list[str]) -> None:
    """Cross-check the well-formed ingredient lines of a recipe that failed validation."""
    if not isinstance(raw, dict) or not isinstance(raw.get("ingredients"), list):
        return
    lines = []
    for item in raw["ingredients"]:
        try:
            lines.append(RecipeIngredient.model_validate(item))
        except ValidationError:
            continue  # already reported by the recipe's own validation
    slug = raw.get("slug")
    where = f"{RECIPES_FILE}: recipe " + (f"'{slug}'" if isinstance(slug, str) else "(no slug)")
    _check_lines(where, lines, vocabulary, errors)


def _load_records[M: BaseModel](
    path: Path,
    key: str,
    model: type[M],
    kind: str,
    id_field: str,
    errors: list[str],
) -> tuple[list[M], list[Any]]:
    """Validate each item under ``key`` in ``path`` independently, collecting errors.

    Returns the valid records and the raw items that failed validation.
    """
    raw = _read_yaml(path, errors)
    if raw is None:
        return [], []
    if not isinstance(raw, dict) or not isinstance(raw.get(key), list):
        errors.append(f"{path.name}: expected a mapping with a '{key}' list at the top level")
        return [], []

    records: list[M] = []
    invalid: list[Any] = []
    for index, item in enumerate(raw[key]):
        label = _label(item, id_field, index)
        try:
            records.append(model.model_validate(item))
        except ValidationError as exc:
            errors.extend(f"{path.name}: {kind} {label}: {msg}" for msg in _format(exc))
            invalid.append(item)
    return records, invalid


def _read_yaml(path: Path, errors: list[str]) -> Any:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        errors.append(f"{path.name}: cannot read {path}: {exc.strerror or exc}")
        return None
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        errors.append(f"{path.name}: invalid YAML: {exc}")
        return None
    if data is None:
        errors.append(f"{path.name}: file is empty")
    return data


def _label(item: object, id_field: str, index: int) -> str:
    if isinstance(item, dict) and isinstance(item.get(id_field), str):
        return f"'{item[id_field]}'"
    return f"#{index + 1}"


def _format(exc: ValidationError) -> list[str]:
    messages = []
    for err in exc.errors():
        loc = ".".join(str(part) for part in err["loc"])
        messages.append(f"{loc}: {err['msg']}" if loc else err["msg"])
    return messages


def _report_duplicates(file: str, kind: str, keys: list[str], errors: list[str]) -> None:
    errors.extend(
        f"{file}: duplicate {kind} '{key}'" for key, count in Counter(keys).items() if count > 1
    )
