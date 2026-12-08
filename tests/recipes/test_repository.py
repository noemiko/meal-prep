import math
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import func, insert, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from meal_prep.recipes import (
    Embedder,
    FastEmbedEmbedder,
    HashingEmbedder,
    MealSlot,
    SyncReport,
    get_recipe,
    load_catalog,
    search_recipes,
    sync_catalog,
)
from meal_prep.recipes.db import ingredients, recipes

from ..conftest import skip_or_fail
from .conftest import Edit

pytestmark = pytest.mark.integration


def _recipe(content: dict[str, Any], slug: str) -> dict[str, Any]:
    recipe: dict[str, Any] = next(r for r in content["recipes"] if r["slug"] == slug)
    return recipe


def _seed(session: Session, data_dir: Path, embedder: Embedder | None = None) -> SyncReport:
    return sync_catalog(session, load_catalog(data_dir), embedder or HashingEmbedder())


def _slugs(session: Session, **filters: Any) -> list[str]:
    return [hit.recipe.slug for hit in search_recipes(session, **filters)]


def test_seed_inserts_fixture_catalog(db_session: Session, fixture_dir: Path) -> None:
    assert _seed(db_session, fixture_dir) == SyncReport(inserted=3, embedded=3)


def test_seed_is_idempotent(db_session: Session, fixture_dir: Path) -> None:
    _seed(db_session, fixture_dir)
    assert _seed(db_session, fixture_dir) == SyncReport(unchanged=3)


def test_get_recipe_round_trips(db_session: Session, fixture_dir: Path) -> None:
    catalog = load_catalog(fixture_dir)
    sync_catalog(db_session, catalog, HashingEmbedder())
    for recipe in catalog.recipes:
        assert get_recipe(db_session, recipe.slug) == recipe
    assert get_recipe(db_session, "no-such-recipe") is None


def test_seed_updates_changed_recipe(db_session: Session, data_dir: Path, edit: Edit) -> None:
    _seed(db_session, data_dir)
    edit(
        "recipes.yaml",
        lambda c: _recipe(c, "red-lentil-soup").update(description="Now with extra cumin."),
    )
    assert _seed(db_session, data_dir) == SyncReport(updated=1, unchanged=2, embedded=1)
    soup = get_recipe(db_session, "red-lentil-soup")
    assert soup is not None and soup.description == "Now with extra cumin."


def test_seed_syncs_keeping_rule_and_vocabulary_changes(
    db_session: Session, data_dir: Path, edit: Edit
) -> None:
    _seed(db_session, data_dir)

    def no_longer_vegetables(content: dict[str, Any]) -> None:
        for ingredient in content["ingredients"]:
            if ingredient["category"] == "vegetable":
                ingredient["category"] = "other"

    edit("ingredients.yaml", no_longer_vegetables)
    edit(
        "keeping_rules.yaml",
        lambda c: next(r for r in c["keeping_rules"] if r["category"] == "soup_stew").update(
            fridge_days=1
        ),
    )
    assert _seed(db_session, data_dir) == SyncReport(updated=1, unchanged=2, embedded=1)
    soup = get_recipe(db_session, "red-lentil-soup")
    assert soup is not None
    assert (soup.fridge_days, soup.has_vegetables) == (1, False)


def test_seed_removes_deleted_recipe(db_session: Session, data_dir: Path, edit: Edit) -> None:
    _seed(db_session, data_dir)
    edit(
        "recipes.yaml",
        lambda c: c.update(
            recipes=[r for r in c["recipes"] if r["slug"] != "yogurt-honey-walnut-bowl"]
        ),
    )
    edit(
        "ingredients.yaml",
        lambda c: c.update(ingredients=[i for i in c["ingredients"] if i["slug"] != "walnuts"]),
    )
    assert _seed(db_session, data_dir) == SyncReport(deleted=1, unchanged=2)
    assert get_recipe(db_session, "yogurt-honey-walnut-bowl") is None
    assert db_session.scalar(select(func.count()).where(ingredients.c.slug == "walnuts")) == 0


def test_filter_by_slot(db_session: Session, fixture_dir: Path) -> None:
    _seed(db_session, fixture_dir)
    assert _slugs(db_session, meal_slot=MealSlot.BREAKFAST) == [
        "overnight-oats",
        "yogurt-honey-walnut-bowl",
    ]
    assert _slugs(db_session, meal_slot=MealSlot.DINNER) == ["red-lentil-soup"]


def test_results_ordered_by_name_and_limited(db_session: Session, fixture_dir: Path) -> None:
    _seed(db_session, fixture_dir)
    assert _slugs(db_session) == ["overnight-oats", "red-lentil-soup", "yogurt-honey-walnut-bowl"]
    assert _slugs(db_session, limit=1) == ["overnight-oats"]


def test_filter_max_active_minutes(db_session: Session, fixture_dir: Path) -> None:
    _seed(db_session, fixture_dir)
    assert _slugs(db_session, max_active_minutes=5) == [
        "overnight-oats",
        "yogurt-honey-walnut-bowl",
    ]


def test_filter_min_fridge_days_uses_rule_table(
    db_session: Session, data_dir: Path, edit: Edit
) -> None:
    _seed(db_session, data_dir)
    breakfast_2_days = {"meal_slot": MealSlot.BREAKFAST, "min_fridge_days": 2}
    assert _slugs(db_session, **breakfast_2_days) == ["overnight-oats"]

    edit(
        "keeping_rules.yaml",
        lambda c: next(
            r for r in c["keeping_rules"] if r["category"] == "overnight_breakfast"
        ).update(fridge_days=1),
    )
    _seed(db_session, data_dir)
    assert _slugs(db_session, **breakfast_2_days) == []


def test_filter_freezable(db_session: Session, fixture_dir: Path) -> None:
    _seed(db_session, fixture_dir)
    assert _slugs(db_session, freezable=True) == ["red-lentil-soup"]
    assert _slugs(db_session, freezable=False) == ["overnight-oats", "yogurt-honey-walnut-bowl"]


def test_require_vegetables(db_session: Session, fixture_dir: Path) -> None:
    _seed(db_session, fixture_dir)
    assert _slugs(db_session, require_vegetables=True) == ["red-lentil-soup"]


def test_exclude_slugs(db_session: Session, fixture_dir: Path) -> None:
    _seed(db_session, fixture_dir)
    assert _slugs(db_session, exclude_slugs=["overnight-oats", "red-lentil-soup"]) == [
        "yogurt-honey-walnut-bowl"
    ]


def test_reembed_only_changed_recipes(db_session: Session, data_dir: Path, edit: Edit) -> None:
    embedder = HashingEmbedder()
    _seed(db_session, data_dir, embedder)
    assert _seed(db_session, data_dir, embedder) == SyncReport(unchanged=3)
    edit(
        "recipes.yaml",
        lambda c: _recipe(c, "overnight-oats").update(description="Oats with extra banana."),
    )
    assert _seed(db_session, data_dir, embedder) == SyncReport(updated=1, unchanged=2, embedded=1)
    assert len(embedder.calls) == 2  # one batch per sync that had work; none when unchanged
    assert len(embedder.calls[-1]) == 1 and "extra banana" in embedder.calls[-1][0]


def test_model_change_reembeds_all(db_session: Session, fixture_dir: Path) -> None:
    _seed(db_session, fixture_dir, HashingEmbedder("test/model-a"))
    model_b = HashingEmbedder("test/model-b")
    assert _seed(db_session, fixture_dir, model_b) == SyncReport(unchanged=3, embedded=3)
    assert len(model_b.calls) == 1 and len(model_b.calls[0]) == 3
    models = db_session.scalars(select(recipes.c.embedding_model).distinct()).all()
    assert models == ["test/model-b"]


def test_missing_embedding_is_backfilled(db_session: Session, fixture_dir: Path) -> None:
    _seed(db_session, fixture_dir)
    db_session.execute(
        update(recipes)
        .where(recipes.c.slug == "red-lentil-soup")
        .values(embedding=None, embedding_model=None)
    )
    assert _seed(db_session, fixture_dir) == SyncReport(unchanged=3, embedded=1)


def test_sync_rejects_embedder_with_wrong_dimensions(
    db_session: Session, fixture_dir: Path
) -> None:
    with pytest.raises(ValueError, match="384"):
        _seed(db_session, fixture_dir, HashingEmbedder(dimensions=8))


def test_query_combined_with_filters(db_session: Session, fixture_dir: Path) -> None:
    embedder = HashingEmbedder()
    _seed(db_session, fixture_dir, embedder)
    hits = search_recipes(
        db_session, "banana oats", meal_slot=MealSlot.BREAKFAST, embedder=embedder
    )
    assert [h.recipe.slug for h in hits] == ["overnight-oats", "yogurt-honey-walnut-bowl"]
    scores = [h.score if h.score is not None else math.nan for h in hits]
    assert scores == sorted(scores, reverse=True)  # NaN (missing score) would break equality

    hits = search_recipes(db_session, "banana oats", require_vegetables=True, embedder=embedder)
    assert [h.recipe.slug for h in hits] == ["red-lentil-soup"]
    assert search_recipes(db_session, "banana oats", embedder=embedder, limit=1)[0].recipe.slug == (
        "overnight-oats"
    )


def test_query_skips_recipes_without_embedding(db_session: Session, fixture_dir: Path) -> None:
    embedder = HashingEmbedder()
    _seed(db_session, fixture_dir, embedder)
    db_session.execute(
        update(recipes)
        .where(recipes.c.slug == "overnight-oats")
        .values(embedding=None, embedding_model=None)
    )
    slugs = [h.recipe.slug for h in search_recipes(db_session, "oats", embedder=embedder)]
    assert "overnight-oats" not in slugs and len(slugs) == 2
    assert "overnight-oats" in _slugs(db_session)  # still found without a query


def test_query_without_embedder_raises(db_session: Session, fixture_dir: Path) -> None:
    _seed(db_session, fixture_dir)
    with pytest.raises(ValueError, match="embedder"):
        search_recipes(db_session, "warm soup")


def test_blank_query_keeps_name_order(db_session: Session, fixture_dir: Path) -> None:
    _seed(db_session, fixture_dir)
    hits = search_recipes(db_session, "  ")
    assert [(h.recipe.slug, h.score) for h in hits] == [
        ("overnight-oats", None),
        ("red-lentil-soup", None),
        ("yogurt-honey-walnut-bowl", None),
    ]


@pytest.fixture(scope="module")
def fastembed_embedder() -> FastEmbedEmbedder:
    embedder = FastEmbedEmbedder()
    try:
        embedder.embed(["warm soup"])  # downloads the model on first use
    except Exception as exc:  # network/cache failures surface as many exception types
        skip_or_fail(f"fastembed model {embedder.model_name!r} unavailable: {exc}")
    return embedder


def test_semantic_query_ranks_soup_first(
    db_session: Session, fixture_dir: Path, fastembed_embedder: FastEmbedEmbedder
) -> None:
    _seed(db_session, fixture_dir, fastembed_embedder)
    hits = search_recipes(db_session, "warm soup", embedder=fastembed_embedder)
    assert hits[0].recipe.slug == "red-lentil-soup"
    scores = [h.score if h.score is not None else math.nan for h in hits]
    assert scores[0] > scores[-1]


def test_db_rejects_active_over_30(db_session: Session, fixture_dir: Path) -> None:
    _seed(db_session, fixture_dir)
    row = {
        "slug": "too-slow",
        "name": "Too slow",
        "description": "Takes too long.",
        "meal_slots": ["dinner"],
        "category": "soup_stew",
        "servings": 2,
        "active_minutes": 45,
        "total_minutes": 60,
        "steps": ["Cook slowly."],
        "tags": [],
        "has_vegetables": False,
        "content_hash": "x",
    }
    with (
        pytest.raises(IntegrityError, match="ck_recipes_active_minutes_max"),
        db_session.begin_nested(),
    ):
        db_session.execute(insert(recipes).values(row))
