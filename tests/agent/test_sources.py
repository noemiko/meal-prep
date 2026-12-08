from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from meal_prep.agent import CatalogSource, DbSource
from meal_prep.recipes import HashingEmbedder, MealSlot, load_catalog, sync_catalog

FIXTURE_RECIPES = Path(__file__).parent.parent / "fixtures" / "recipes"


def _slugs(source: CatalogSource | DbSource, slot: MealSlot) -> list[str]:
    return [r.slug for r in source.candidates(slot)]


def test_catalog_source_filters_by_slot() -> None:
    source = CatalogSource(FIXTURE_RECIPES)
    assert _slugs(source, MealSlot.BREAKFAST) == ["overnight-oats", "yogurt-honey-walnut-bowl"]
    assert _slugs(source, MealSlot.LUNCH) == ["red-lentil-soup"]
    assert _slugs(source, MealSlot.DINNER) == ["red-lentil-soup"]


@pytest.mark.integration
def test_db_source_filters_by_slot_and_limit(db_session: Session) -> None:
    sync_catalog(db_session, load_catalog(FIXTURE_RECIPES), HashingEmbedder())
    source = DbSource(db_session)
    assert sorted(_slugs(source, MealSlot.BREAKFAST)) == [
        "overnight-oats",
        "yogurt-honey-walnut-bowl",
    ]
    assert _slugs(source, MealSlot.DINNER) == ["red-lentil-soup"]
    assert len(_slugs(DbSource(db_session, limit=1), MealSlot.BREAKFAST)) == 1
