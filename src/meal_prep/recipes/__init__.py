"""Recipe knowledge base: domain models, catalog loading, database sync and search."""

from meal_prep.recipes.catalog import (
    DEFAULT_DATA_DIR,
    Catalog,
    CatalogError,
    load_catalog,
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
    "Catalog",
    "CatalogError",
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
    "search_recipes",
    "sync_catalog",
]
