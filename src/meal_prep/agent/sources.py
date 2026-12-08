"""Where the agent gets candidate recipes for each meal slot.

Sources return every recipe usable in a slot; whether it fits a plan (freshness,
covering several days, ...) is decided by the checker, not filtered here.
"""

from pathlib import Path
from typing import Protocol

from sqlalchemy.orm import Session

from meal_prep.recipes import (
    DEFAULT_DATA_DIR,
    MealSlot,
    ResolvedRecipe,
    load_catalog,
    search_recipes,
)


class RecipeSource(Protocol):
    def candidates(self, slot: MealSlot) -> list[ResolvedRecipe]:
        """Return the recipes that may be planned in ``slot``."""
        ...


class CatalogSource:
    """Candidates from the YAML catalog; raises ``CatalogError`` when the catalog is invalid."""

    def __init__(self, data_dir: Path = DEFAULT_DATA_DIR) -> None:
        self.recipes = load_catalog(data_dir).recipes

    def candidates(self, slot: MealSlot) -> list[ResolvedRecipe]:
        return sorted((r for r in self.recipes if slot in r.meal_slots), key=lambda r: r.slug)


class DbSource:
    """Candidates from Postgres: up to ``limit`` recipes per slot, ordered by name."""

    def __init__(self, session: Session, limit: int = 30) -> None:
        self.session = session
        self.limit = limit

    def candidates(self, slot: MealSlot) -> list[ResolvedRecipe]:
        hits = search_recipes(self.session, meal_slot=slot, limit=self.limit)
        return [hit.recipe for hit in hits]


def candidates_by_slot(source: RecipeSource) -> dict[MealSlot, list[ResolvedRecipe]]:
    return {slot: source.candidates(slot) for slot in MealSlot}
