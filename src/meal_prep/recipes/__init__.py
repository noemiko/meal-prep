"""Recipe knowledge base: domain models, catalog loading, embeddings, database sync and search."""

from meal_prep.recipes.catalog import (
    DEFAULT_DATA_DIR,
    Catalog,
    CatalogError,
    load_catalog,
)
from meal_prep.recipes.embeddings import (
    EMBEDDING_DIMENSIONS,
    Embedder,
    FastEmbedEmbedder,
    HashingEmbedder,
    recipe_embedding_text,
)
from meal_prep.recipes.models import (
    Ingredient,
    IngredientCategory,
    KeepingRule,
    MealSlot,
    Recipe,
    RecipeCategory,
    RecipeFile,
    RecipeHit,
    RecipeIngredient,
    ResolvedRecipe,
    Unit,
)
from meal_prep.recipes.repository import (
    SyncReport,
    get_recipe,
    search_recipes,
    sync_catalog,
)

__all__ = [
    "DEFAULT_DATA_DIR",
    "EMBEDDING_DIMENSIONS",
    "Catalog",
    "CatalogError",
    "Embedder",
    "FastEmbedEmbedder",
    "HashingEmbedder",
    "Ingredient",
    "IngredientCategory",
    "KeepingRule",
    "MealSlot",
    "Recipe",
    "RecipeCategory",
    "RecipeFile",
    "RecipeHit",
    "RecipeIngredient",
    "ResolvedRecipe",
    "SyncReport",
    "Unit",
    "get_recipe",
    "load_catalog",
    "recipe_embedding_text",
    "search_recipes",
    "sync_catalog",
]
