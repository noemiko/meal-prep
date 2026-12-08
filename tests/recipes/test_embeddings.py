import math

import pytest

from meal_prep.recipes import (
    EMBEDDING_DIMENSIONS,
    FastEmbedEmbedder,
    HashingEmbedder,
    load_catalog,
    recipe_embedding_text,
)

from .conftest import FIXTURE_DIR


def test_embedding_text_contains_ingredients() -> None:
    catalog = load_catalog(FIXTURE_DIR)
    soup = next(r for r in catalog.recipes if r.slug == "red-lentil-soup")
    text = recipe_embedding_text(soup)
    for expected in ("Red lentil soup", soup.description, "lunch", "dinner", "batch-friendly"):
        assert expected in text
    for ingredient in ("red lentils", "carrot", "onion", "ground cumin", "vegetable stock"):
        assert ingredient in text


def test_hashing_embedder_is_deterministic_and_normalised() -> None:
    first, second = HashingEmbedder(), HashingEmbedder()
    [a] = first.embed(["warm lentil soup"])
    [b] = second.embed(["warm lentil soup"])
    assert a == b
    assert len(a) == EMBEDDING_DIMENSIONS
    assert math.isclose(math.sqrt(sum(x * x for x in a)), 1.0)
    assert first.calls == [["warm lentil soup"]]


def test_fastembed_rejects_model_with_other_dimensions() -> None:
    with pytest.raises(ValueError, match="768-dimensional"):
        FastEmbedEmbedder("BAAI/bge-base-en-v1.5")  # 768 dims; nothing is downloaded


def test_fastembed_rejects_unknown_model() -> None:
    with pytest.raises(ValueError, match="not supported"):
        FastEmbedEmbedder("no-such/model")
