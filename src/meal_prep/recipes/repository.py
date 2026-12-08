"""Sync the YAML catalog into Postgres and search it.

The database is a derived index of the catalog. :func:`sync_catalog` makes it
equal to a loaded :class:`Catalog`; :func:`search_recipes` and :func:`get_recipe`
return :class:`ResolvedRecipe` objects whose ``fridge_days`` and ``freezable``
come from the ``keeping_rules`` table. Recipes are embedded with an
:class:`Embedder` on sync, and a free-text query ranks search results by cosine
similarity.
"""

import hashlib
import json
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any

from sqlalchemy import Row, Select, delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from meal_prep.recipes.catalog import Catalog
from meal_prep.recipes.db import ingredients, keeping_rules, recipe_ingredients, recipes
from meal_prep.recipes.embeddings import EMBEDDING_DIMENSIONS, Embedder, recipe_embedding_text
from meal_prep.recipes.models import MAX_ACTIVE_MINUTES, MealSlot, RecipeHit, ResolvedRecipe


@dataclass(frozen=True)
class SyncReport:
    """Recipe counts of one :func:`sync_catalog` run."""

    inserted: int = 0
    updated: int = 0
    deleted: int = 0
    unchanged: int = 0
    embedded: int = 0


def content_hash(recipe: ResolvedRecipe) -> str:
    """SHA-256 of the canonical JSON (sorted keys) of the resolved recipe.

    The resolved recipe includes the facts derived from the keeping rules and the
    ingredient vocabulary (``fridge_days``, ``freezable``, ``has_vegetables``), so a
    change there marks the recipe as updated too.
    """
    canonical = json.dumps(
        recipe.model_dump(mode="json"), sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def sync_catalog(session: Session, catalog: Catalog, embedder: Embedder) -> SyncReport:
    """Make the database equal to ``catalog``; return recipe counts.

    A recipe is (re)embedded when its content hash or the stored embedding model
    differs from ``embedder.model_name`` (including rows never embedded), so a model
    change never mixes vector spaces. All of them are embedded in one batch call.

    Everything runs in the caller's transaction (``with session.begin(): ...``),
    so a failure leaves the database untouched. Order keeps foreign keys valid:
    keeping rules, ingredients, recipes and their lines, then orphans are deleted
    — recipes first, then ingredients and keeping rules absent from the catalog.
    """
    _check_dimensions(embedder)
    _upsert_keeping_rules(session, catalog)
    _upsert_ingredients(session, catalog)

    stored: dict[str, tuple[str, str | None]] = {
        row.slug: (row.content_hash, row.embedding_model)
        for row in session.execute(
            select(recipes.c.slug, recipes.c.content_hash, recipes.c.embedding_model)
        )
    }
    digests = {recipe.slug: content_hash(recipe) for recipe in catalog.recipes}
    to_embed = [
        recipe
        for recipe in catalog.recipes
        if stored.get(recipe.slug) != (digests[recipe.slug], embedder.model_name)
    ]
    vectors = embedder.embed([recipe_embedding_text(r) for r in to_embed]) if to_embed else []
    embeddings = {
        recipe.slug: {"embedding": vector, "embedding_model": embedder.model_name}
        for recipe, vector in zip(to_embed, vectors, strict=True)
    }

    inserted = updated = unchanged = 0
    for recipe in catalog.recipes:
        digest = digests[recipe.slug]
        previous = stored.get(recipe.slug)
        if previous is not None and previous[0] == digest:
            unchanged += 1
            if recipe.slug in embeddings:
                session.execute(
                    recipes.update()
                    .where(recipes.c.slug == recipe.slug)
                    .values(embeddings[recipe.slug])
                )
            continue
        row = {**_recipe_row(recipe, digest), **embeddings[recipe.slug]}
        if previous is None:
            session.execute(insert(recipes).values(row))
            inserted += 1
        else:
            session.execute(recipes.update().where(recipes.c.slug == recipe.slug).values(row))
            session.execute(
                delete(recipe_ingredients).where(recipe_ingredients.c.recipe_slug == recipe.slug)
            )
            updated += 1
        session.execute(insert(recipe_ingredients), _line_rows(recipe))

    catalog_slugs = [r.slug for r in catalog.recipes]
    deleted = len(
        session.execute(
            delete(recipes).where(recipes.c.slug.notin_(catalog_slugs)).returning(recipes.c.slug)
        ).all()
    )
    session.execute(delete(ingredients).where(ingredients.c.slug.notin_(list(catalog.ingredients))))
    session.execute(
        delete(keeping_rules).where(
            keeping_rules.c.category.notin_([str(c) for c in catalog.keeping_rules])
        )
    )
    session.flush()
    return SyncReport(
        inserted=inserted,
        updated=updated,
        deleted=deleted,
        unchanged=unchanged,
        embedded=len(to_embed),
    )


def search_recipes(
    session: Session,
    query: str | None = None,
    *,
    meal_slot: MealSlot | None = None,
    max_active_minutes: int = MAX_ACTIVE_MINUTES,
    min_fridge_days: int | None = None,
    freezable: bool | None = None,
    require_vegetables: bool = False,
    exclude_slugs: Sequence[str] = (),
    limit: int = 10,
    embedder: Embedder | None = None,
) -> list[RecipeHit]:
    """Return recipes matching every given filter.

    With a non-empty ``query`` the query is embedded with ``embedder`` and results
    are ordered by cosine distance, best first, with ``score = 1 - distance``.
    Only recipes embedded with ``embedder.model_name`` take part: rows with no
    embedding (or one from another model, i.e. not re-seeded yet) are excluded
    rather than ranked against an incomparable vector. Without a query (None or
    blank) results are ordered by name and ``score`` is None.

    Raises ValueError when a query is given without an embedder.
    """
    if query is not None and query.strip() and embedder is None:
        raise ValueError("a free-text query needs an embedder")

    stmt = _resolved_select().where(recipes.c.active_minutes <= max_active_minutes)
    if meal_slot is not None:
        stmt = stmt.where(recipes.c.meal_slots.contains([str(meal_slot)]))
    if min_fridge_days is not None:
        stmt = stmt.where(keeping_rules.c.fridge_days >= min_fridge_days)
    if freezable is not None:
        stmt = stmt.where(keeping_rules.c.freezable.is_(freezable))
    if require_vegetables:
        stmt = stmt.where(recipes.c.has_vegetables.is_(True))
    if exclude_slugs:
        stmt = stmt.where(recipes.c.slug.notin_(list(exclude_slugs)))

    if query is None or not query.strip() or embedder is None:
        stmt = stmt.order_by(recipes.c.name, recipes.c.slug).limit(limit)
        rows = session.execute(stmt).all()
        return [RecipeHit(recipe=recipe, score=None) for recipe in _resolve_rows(session, rows)]

    _check_dimensions(embedder)
    [query_vector] = embedder.embed([query])
    distance = recipes.c.embedding.cosine_distance(query_vector).label("distance")
    stmt = (
        stmt.add_columns(distance)
        .where(recipes.c.embedding.is_not(None))
        .where(recipes.c.embedding_model == embedder.model_name)
        .order_by(distance, recipes.c.name, recipes.c.slug)
        .limit(limit)
    )
    rows = session.execute(stmt).all()
    return [
        RecipeHit(recipe=recipe, score=1.0 - float(row.distance))
        for recipe, row in zip(_resolve_rows(session, rows), rows, strict=True)
    ]


def get_recipe(session: Session, slug: str) -> ResolvedRecipe | None:
    rows = session.execute(_resolved_select().where(recipes.c.slug == slug)).all()
    resolved = _resolve_rows(session, rows)
    return resolved[0] if resolved else None


def _check_dimensions(embedder: Embedder) -> None:
    if embedder.dimensions != EMBEDDING_DIMENSIONS:
        raise ValueError(
            f"embedder {embedder.model_name!r} produces {embedder.dimensions}-dimensional "
            f"vectors; the recipes.embedding column holds {EMBEDDING_DIMENSIONS}"
        )


def _upsert_keeping_rules(session: Session, catalog: Catalog) -> None:
    rows = [rule.model_dump(mode="json") for rule in catalog.keeping_rules.values()]
    if not rows:
        return
    stmt = insert(keeping_rules).values(rows)
    session.execute(
        stmt.on_conflict_do_update(
            index_elements=[keeping_rules.c.category],
            set_={"fridge_days": stmt.excluded.fridge_days, "freezable": stmt.excluded.freezable},
        )
    )


def _upsert_ingredients(session: Session, catalog: Catalog) -> None:
    rows = [ingredient.model_dump(mode="json") for ingredient in catalog.ingredients.values()]
    if not rows:
        return
    stmt = insert(ingredients).values(rows)
    columns = ("name", "category", "base_unit", "grams_per_piece", "pantry_staple")
    session.execute(
        stmt.on_conflict_do_update(
            index_elements=[ingredients.c.slug],
            set_={column: stmt.excluded[column] for column in columns},
        )
    )


def _recipe_row(recipe: ResolvedRecipe, digest: str) -> dict[str, Any]:
    data = recipe.model_dump(mode="json")
    return {
        "slug": data["slug"],
        "name": data["name"],
        "description": data["description"],
        "meal_slots": data["meal_slots"],
        "category": data["category"],
        "servings": data["servings"],
        "active_minutes": data["active_minutes"],
        "total_minutes": data["total_minutes"],
        "steps": data["steps"],
        "tags": data["tags"],
        "has_vegetables": data["has_vegetables"],
        "content_hash": digest,
    }


def _line_rows(recipe: ResolvedRecipe) -> list[dict[str, Any]]:
    return [
        {
            "recipe_slug": recipe.slug,
            "position": position,
            "ingredient_slug": line.ingredient,
            "quantity": line.quantity,
            "unit": str(line.unit),
            "note": line.note,
        }
        for position, line in enumerate(recipe.ingredients)
    ]


def _resolved_select() -> Select[Any]:
    return select(
        recipes.c.slug,
        recipes.c.name,
        recipes.c.description,
        recipes.c.meal_slots,
        recipes.c.category,
        recipes.c.servings,
        recipes.c.active_minutes,
        recipes.c.total_minutes,
        recipes.c.steps,
        recipes.c.tags,
        recipes.c.has_vegetables,
        keeping_rules.c.fridge_days,
        keeping_rules.c.freezable,
    ).join(keeping_rules, recipes.c.category == keeping_rules.c.category)


def _resolve_rows(session: Session, rows: Iterable[Row[Any]]) -> list[ResolvedRecipe]:
    rows = list(rows)
    if not rows:
        return []
    lines: dict[str, list[dict[str, Any]]] = defaultdict(list)
    line_rows = session.execute(
        select(recipe_ingredients)
        .where(recipe_ingredients.c.recipe_slug.in_([row.slug for row in rows]))
        .order_by(recipe_ingredients.c.recipe_slug, recipe_ingredients.c.position)
    )
    for line in line_rows:
        lines[line.recipe_slug].append(
            {
                "ingredient": line.ingredient_slug,
                "quantity": float(line.quantity),
                "unit": line.unit,
                "note": line.note,
            }
        )
    columns = _resolved_select().selected_columns.keys()
    return [
        ResolvedRecipe.model_validate(
            {**{c: row._mapping[c] for c in columns}, "ingredients": lines[row.slug]}
        )
        for row in rows
    ]
