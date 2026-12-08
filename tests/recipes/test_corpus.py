"""Coverage guards for the real recipe corpus in ``data/recipes/`` (no database)."""

from pathlib import Path

import pytest

from meal_prep.recipes import Catalog, MealSlot, load_catalog
from meal_prep.recipes.models import ResolvedRecipe

CORPUS_DIR = Path(__file__).parents[2] / "data" / "recipes"

MIN_PER_SLOT = {MealSlot.BREAKFAST: 8, MealSlot.LUNCH: 10, MealSlot.DINNER: 10}
MAIN_SLOTS = {MealSlot.LUNCH, MealSlot.DINNER}


@pytest.fixture(scope="module")
def corpus() -> Catalog:
    return load_catalog(CORPUS_DIR)


def _in_slot(corpus: Catalog, slot: MealSlot) -> list[ResolvedRecipe]:
    return [r for r in corpus.recipes if slot in r.meal_slots]


def _lunch_or_dinner(corpus: Catalog) -> list[ResolvedRecipe]:
    return [r for r in corpus.recipes if MAIN_SLOTS & set(r.meal_slots)]


def test_corpus_validates(corpus: Catalog) -> None:
    assert corpus.recipes


def test_corpus_size_in_range(corpus: Catalog) -> None:
    assert 25 <= len(corpus.recipes) <= 40


@pytest.mark.parametrize(("slot", "minimum"), MIN_PER_SLOT.items())
def test_each_slot_has_min_recipes(corpus: Catalog, slot: MealSlot, minimum: int) -> None:
    assert len(_in_slot(corpus, slot)) >= minimum


def test_lunch_dinner_mostly_have_vegetables(corpus: Catalog) -> None:
    mains = _lunch_or_dinner(corpus)
    with_veg = [r for r in mains if r.has_vegetables]
    assert len(with_veg) >= 0.9 * len(mains), [r.slug for r in mains if not r.has_vegetables]


def test_corpus_has_multi_day_and_freezable_options(corpus: Catalog) -> None:
    for slot in MealSlot:
        assert any(r.fridge_days >= 3 for r in _in_slot(corpus, slot)), slot
    assert any(r.freezable for r in _lunch_or_dinner(corpus))
