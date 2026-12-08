"""SQLAlchemy table definitions and engine/session helpers for the recipe index.

The database is a derived, rebuildable index of the YAML catalog; the schema is
created by Alembic (``migrations/``), whose revisions mirror these tables.
"""

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    Engine,
    Float,
    ForeignKey,
    Integer,
    MetaData,
    Numeric,
    Table,
    Text,
    create_engine,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Session, sessionmaker

from meal_prep.config import get_settings
from meal_prep.recipes.embeddings import EMBEDDING_DIMENSIONS
from meal_prep.recipes.models import MAX_ACTIVE_MINUTES

metadata = MetaData()

keeping_rules = Table(
    "keeping_rules",
    metadata,
    Column("category", Text, primary_key=True),
    Column("fridge_days", Integer, nullable=False),
    Column("freezable", Boolean, nullable=False),
)

ingredients = Table(
    "ingredients",
    metadata,
    Column("slug", Text, primary_key=True),
    Column("name", Text, nullable=False),
    Column("category", Text, nullable=False),
    Column("base_unit", Text, nullable=False),
    Column("grams_per_piece", Float, nullable=True),
    Column("pantry_staple", Boolean, nullable=False),
)

recipes = Table(
    "recipes",
    metadata,
    Column("slug", Text, primary_key=True),
    Column("name", Text, nullable=False),
    Column("description", Text, nullable=False),
    Column("meal_slots", ARRAY(Text), nullable=False),
    Column("category", Text, ForeignKey("keeping_rules.category"), nullable=False),
    Column("servings", Integer, nullable=False),
    Column("active_minutes", Integer, nullable=False),
    Column("total_minutes", Integer, nullable=False),
    Column("steps", JSONB, nullable=False),
    Column("tags", ARRAY(Text), nullable=False),
    Column("has_vegetables", Boolean, nullable=False),
    Column("content_hash", Text, nullable=False),
    # Set together by sync_catalog; NULL until the recipe is embedded.
    Column("embedding", Vector(EMBEDDING_DIMENSIONS), nullable=True),
    Column("embedding_model", Text, nullable=True),
    CheckConstraint(
        f"active_minutes <= {MAX_ACTIVE_MINUTES}", name="ck_recipes_active_minutes_max"
    ),
)

recipe_ingredients = Table(
    "recipe_ingredients",
    metadata,
    Column(
        "recipe_slug",
        Text,
        ForeignKey("recipes.slug", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column("position", Integer, primary_key=True),
    Column("ingredient_slug", Text, ForeignKey("ingredients.slug"), nullable=False),
    Column("quantity", Numeric, nullable=False),
    Column("unit", Text, nullable=False),
    Column("note", Text, nullable=True),
)


def make_engine(url: str | None = None) -> Engine:
    """Create an engine for ``url`` (default: ``Settings.DATABASE_URL``)."""
    return create_engine(url or get_settings().DATABASE_URL, connect_args={"connect_timeout": 5})


def make_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(engine)
