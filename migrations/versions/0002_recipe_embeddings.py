"""Recipe embeddings: vector column and the model that produced it.

No ANN index: the catalog is ~30 rows, scanned exactly.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-08

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector

revision: str = "0002"
down_revision: str | Sequence[str] | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("recipes", sa.Column("embedding", Vector(384), nullable=True))
    op.add_column("recipes", sa.Column("embedding_model", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("recipes", "embedding_model")
    op.drop_column("recipes", "embedding")
