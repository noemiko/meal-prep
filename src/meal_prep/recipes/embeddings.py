"""Text embeddings for semantic recipe search.

:class:`Embedder` is what :func:`~meal_prep.recipes.repository.sync_catalog` and
:func:`~meal_prep.recipes.repository.search_recipes` depend on.
:class:`FastEmbedEmbedder` runs a local fastembed (ONNX) model; the model is
downloaded on first use (~100 MB, cached by fastembed) and loaded lazily, once
per process. :class:`HashingEmbedder` is a deterministic, dependency-free fake
for tests.
"""

import hashlib
import math
import re
from collections.abc import Sequence
from functools import cache
from typing import Protocol

from fastembed import TextEmbedding

from meal_prep.config import get_settings
from meal_prep.recipes.models import ResolvedRecipe

EMBEDDING_DIMENSIONS = 384
"""Size of the ``recipes.embedding`` vector column; every embedder must match it."""


class Embedder(Protocol):
    model_name: str
    dimensions: int

    def embed(self, texts: Sequence[str]) -> list[list[float]]: ...


def recipe_embedding_text(recipe: ResolvedRecipe) -> str:
    """The text a recipe is embedded from: name, description, meal slots, tags, ingredients.

    Ingredient names are derived from their slugs (``red-lentils`` -> ``red lentils``),
    so the text depends only on the resolved recipe.
    """
    lines = [
        f"{recipe.name}. {recipe.description}",
        f"Meal: {', '.join(recipe.meal_slots)}.",
    ]
    if recipe.tags:
        lines.append(f"Tags: {', '.join(recipe.tags)}.")
    ingredient_names = ", ".join(line.ingredient.replace("-", " ") for line in recipe.ingredients)
    lines.append(f"Ingredients: {ingredient_names}.")
    return "\n".join(lines)


class FastEmbedEmbedder:
    """Embeds texts with a local fastembed model (default: ``Settings.EMBEDDING_MODEL``)."""

    def __init__(self, model_name: str | None = None) -> None:
        self.model_name = model_name or get_settings().EMBEDDING_MODEL
        self.dimensions = _model_dimensions(self.model_name)
        if self.dimensions != EMBEDDING_DIMENSIONS:
            raise ValueError(
                f"embedding model {self.model_name!r} produces {self.dimensions}-dimensional "
                f"vectors, but the recipes.embedding column holds {EMBEDDING_DIMENSIONS}; "
                f"choose a {EMBEDDING_DIMENSIONS}-dimensional model"
            )

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        if not texts:
            return []
        model = _load_model(self.model_name)
        return [vector.tolist() for vector in model.embed(list(texts))]


def _model_dimensions(model_name: str) -> int:
    for description in TextEmbedding.list_supported_models():
        if description["model"].lower() == model_name.lower():
            dim: int = description["dim"]
            return dim
    raise ValueError(f"embedding model {model_name!r} is not supported by fastembed")


@cache
def _load_model(model_name: str) -> TextEmbedding:
    return TextEmbedding(model_name=model_name)


class HashingEmbedder:
    """Deterministic fake embedder for tests: a normalised bag of hashed words.

    Texts sharing words get a positive cosine similarity, so ranking by word
    overlap is predictable without downloading a model.
    """

    def __init__(
        self, model_name: str = "test/hashing", dimensions: int = EMBEDDING_DIMENSIONS
    ) -> None:
        self.model_name = model_name
        self.dimensions = dimensions
        self.calls: list[list[str]] = []

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        self.calls.append(list(texts))
        return [self._embed_one(text) for text in texts]

    def _embed_one(self, text: str) -> list[float]:
        vector = [0.0] * self.dimensions
        for word in re.findall(r"[a-z0-9]+", text.lower()):
            digest = hashlib.sha256(word.encode("utf-8")).digest()
            vector[int.from_bytes(digest[:4], "big") % self.dimensions] += 1.0
        norm = math.sqrt(sum(x * x for x in vector))
        if norm == 0:
            vector[0] = 1.0  # cosine distance is undefined for the zero vector
            return vector
        return [x / norm for x in vector]
