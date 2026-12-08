from pathlib import Path

from meal_prep.recipes import load_catalog
from meal_prep.recipes.repository import content_hash


def test_content_hash_is_stable_across_loads(fixture_dir: Path) -> None:
    first = {r.slug: content_hash(r) for r in load_catalog(fixture_dir).recipes}
    second = {r.slug: content_hash(r) for r in load_catalog(fixture_dir).recipes}
    assert first == second
    assert all(len(digest) == 64 for digest in first.values())


def test_content_hash_changes_with_content_and_derived_facts(fixture_dir: Path) -> None:
    soup = next(r for r in load_catalog(fixture_dir).recipes if r.slug == "red-lentil-soup")
    original = content_hash(soup)
    assert content_hash(soup.model_copy(update={"description": "Different."})) != original
    assert content_hash(soup.model_copy(update={"fridge_days": 1})) != original
    assert content_hash(soup.model_copy(update={"has_vegetables": False})) != original
