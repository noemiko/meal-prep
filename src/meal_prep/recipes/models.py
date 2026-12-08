"""Typed domain models for the recipe knowledge base.

Field-level rules are enforced at construction; rules that need more than one
record (references, unit compatibility, keeping rules) live in ``catalog``.
"""

from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

MAX_ACTIVE_MINUTES = 30
MAX_FRIDGE_DAYS = 7

KEBAB_CASE = r"^[a-z0-9]+(-[a-z0-9]+)*$"

Slug = Annotated[str, StringConstraints(pattern=KEBAB_CASE)]
NonEmptyStr = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class MealSlot(StrEnum):
    BREAKFAST = "breakfast"
    LUNCH = "lunch"
    DINNER = "dinner"


class Unit(StrEnum):
    G = "g"
    ML = "ml"
    PIECE = "piece"
    TSP = "tsp"


class IngredientCategory(StrEnum):
    VEGETABLE = "vegetable"
    FRUIT = "fruit"
    LEGUME = "legume"
    GRAIN = "grain"
    STARCH = "starch"
    DAIRY = "dairy"
    EGG = "egg"
    MEAT = "meat"
    POULTRY = "poultry"
    FISH = "fish"
    NUT_SEED = "nut_seed"
    OIL_FAT = "oil_fat"
    SPICE_HERB = "spice_herb"
    CONDIMENT = "condiment"
    OTHER = "other"


class RecipeCategory(StrEnum):
    """Keys of the keeping rule table (``data/recipes/keeping_rules.yaml``)."""

    POULTRY_DISH = "poultry_dish"
    MEAT_DISH = "meat_dish"
    FISH_DISH = "fish_dish"
    VEGETARIAN_COOKED = "vegetarian_cooked"
    SOUP_STEW = "soup_stew"
    GRAIN_SALAD = "grain_salad"
    LEAFY_SALAD = "leafy_salad"
    EGG_DISH = "egg_dish"
    OVERNIGHT_BREAKFAST = "overnight_breakfast"
    BAKED_BREAKFAST = "baked_breakfast"
    NO_COOK_ASSEMBLY = "no_cook_assembly"


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Ingredient(_Model):
    """A vocabulary entry every recipe ingredient line refers to by slug."""

    slug: Slug
    name: NonEmptyStr
    category: IngredientCategory
    base_unit: Unit
    grams_per_piece: Annotated[float, Field(gt=0)] | None = None
    pantry_staple: bool = False


class KeepingRule(_Model):
    """How long a cooked dish of a category keeps, and whether it freezes.

    ``fridge_days`` counts days *after* the cooking day (day 0) on which the
    meal may still be eaten from the fridge; ``0`` means cooking day only.
    """

    category: RecipeCategory
    fridge_days: Annotated[int, Field(ge=0, le=MAX_FRIDGE_DAYS)]
    freezable: bool


class RecipeIngredient(_Model):
    ingredient: Slug
    quantity: Annotated[float, Field(gt=0)]
    unit: Unit
    note: str | None = None


class Recipe(_Model):
    slug: Slug
    name: NonEmptyStr
    description: NonEmptyStr
    meal_slots: Annotated[list[MealSlot], Field(min_length=1)]
    category: RecipeCategory
    servings: Annotated[int, Field(ge=1)]
    active_minutes: Annotated[
        int,
        Field(ge=1, le=MAX_ACTIVE_MINUTES, description="Hands-on minutes."),
    ]
    total_minutes: Annotated[
        int,
        Field(ge=1, description="Active plus passive minutes (soaking, simmering, baking)."),
    ]
    ingredients: Annotated[list[RecipeIngredient], Field(min_length=1)]
    steps: Annotated[list[NonEmptyStr], Field(min_length=1)]
    tags: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check_slots_and_times(self) -> "Recipe":
        if len(set(self.meal_slots)) != len(self.meal_slots):
            raise ValueError("meal_slots must not contain duplicates")
        if self.total_minutes < self.active_minutes:
            raise ValueError(
                f"total_minutes ({self.total_minutes}) must be >= "
                f"active_minutes ({self.active_minutes})"
            )
        return self


class ResolvedRecipe(Recipe):
    """A recipe with the facts derived from the catalog — what consumers receive."""

    fridge_days: Annotated[int, Field(ge=0, le=MAX_FRIDGE_DAYS)]
    freezable: bool
    has_vegetables: bool


class RecipeFile(_Model):
    """Root shape of ``recipes.yaml``; its JSON Schema is exported for drafting."""

    recipes: list[Recipe]


class RecipeHit(_Model):
    """One search result; ``score`` is the semantic similarity (None without a query)."""

    recipe: ResolvedRecipe
    score: float | None = None
