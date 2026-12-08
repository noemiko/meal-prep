"""Recipe schema: keeping rules, ingredients, recipes and their ingredient lines.

Revision ID: 0001
Revises:
Create Date: 2026-12-08

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    op.create_table(
        "keeping_rules",
        sa.Column("category", sa.Text(), primary_key=True),
        sa.Column("fridge_days", sa.Integer(), nullable=False),
        sa.Column("freezable", sa.Boolean(), nullable=False),
    )
    op.create_table(
        "ingredients",
        sa.Column("slug", sa.Text(), primary_key=True),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("category", sa.Text(), nullable=False),
        sa.Column("base_unit", sa.Text(), nullable=False),
        sa.Column("grams_per_piece", sa.Float(), nullable=True),
        sa.Column("pantry_staple", sa.Boolean(), nullable=False),
    )
    op.create_table(
        "recipes",
        sa.Column("slug", sa.Text(), primary_key=True),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("meal_slots", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column(
            "category",
            sa.Text(),
            sa.ForeignKey("keeping_rules.category"),
            nullable=False,
        ),
        sa.Column("servings", sa.Integer(), nullable=False),
        sa.Column("active_minutes", sa.Integer(), nullable=False),
        sa.Column("total_minutes", sa.Integer(), nullable=False),
        sa.Column("steps", postgresql.JSONB(), nullable=False),
        sa.Column("tags", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("has_vegetables", sa.Boolean(), nullable=False),
        sa.Column("content_hash", sa.Text(), nullable=False),
        sa.CheckConstraint("active_minutes <= 30", name="ck_recipes_active_minutes_max"),
    )
    op.create_table(
        "recipe_ingredients",
        sa.Column(
            "recipe_slug",
            sa.Text(),
            sa.ForeignKey("recipes.slug", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("position", sa.Integer(), primary_key=True),
        sa.Column(
            "ingredient_slug",
            sa.Text(),
            sa.ForeignKey("ingredients.slug"),
            nullable=False,
        ),
        sa.Column("quantity", sa.Numeric(), nullable=False),
        sa.Column("unit", sa.Text(), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("recipe_ingredients")
    op.drop_table("recipes")
    op.drop_table("ingredients")
    op.drop_table("keeping_rules")
    op.execute("DROP EXTENSION IF EXISTS vector")
