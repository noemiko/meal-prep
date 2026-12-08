# Recipe Knowledge Base Implementation Plan

## Overview

Build roadmap foundation F-01: a reviewed set of ~30 quick recipes stored in PostgreSQL + pgvector, searchable by structured filters (meal slot, active time, keeping days, freezability, vegetables) and by semantic similarity. Every recipe records active and total cooking time; how long a cooked meal keeps and whether it can be frozen come from a category rule table. This gives S-01 (generate-multi-day-plan) grounded recipe facts instead of invented ones, and gives F-02 (plan-quality checks) data it can check mechanically.

## Current State Analysis

- The project is a bare `uv init` scaffold: `pyproject.toml` declares only `fastapi` and `uvicorn`; `src/meal_prep/__init__.py` holds a hello-world `main()` wired to the `meal-prep` script entry (`pyproject.toml:[project.scripts]`).
- No database, Docker files, migrations, tests, pytest, type checker or linter exist (`context/foundation/bootstrap-verification.md` — "Deviations to note").
- `context/foundation/tech-stack.md` fixes the direction: Python-only, PostgreSQL with vector search for recipe RAG, Pydantic at boundaries, Docker, GitHub Actions running tests and LLM evals; the agent core must stay UI-agnostic (Streamlit is a thin shell added later).
- PRD Business Logic: N = 1–7 days, breakfast + lunch + dinner, each recipe ≤ 30 minutes, meals include vegetables, a meal covers only as many days as it stays fresh, freezing allowed when it would not otherwise keep.
- Downstream consumers: S-01 (searches candidate recipes), F-02 (checks time ≤ 30, vegetables present, coverage ≤ keeping days), S-02 (sums ingredient quantities; open unknown about merging "1 onion" vs "150 g onion"), S-03 (batch session needs steps and passive times).

## Desired End State

- `docker compose up -d db` starts Postgres with pgvector; `uv run alembic upgrade head` creates the recipe schema.
- `data/recipes/` holds three reviewed YAML files — ingredient vocabulary, keeping rule table, ~30 recipes — that are the single source of truth.
- `uv run meal-prep recipes validate` checks the files against all rules; `uv run meal-prep recipes seed` syncs them into the database idempotently (inserts, updates, removes recipes no longer in the file, re-embeds only changed content).
- `meal_prep.recipes.search_recipes(...)` returns recipes with resolved `fridge_days`, `freezable`, `has_vegetables`, filtered structurally and optionally ranked by semantic similarity to a free-text query. `uv run meal-prep recipes search "warm vegetable soup" --slot lunch` shows the same from the terminal.
- Unit tests (no DB) and integration tests (compose Postgres) pass; mypy and ruff are clean.

### Key Discoveries:

- `pyproject.toml:[project.scripts]` — `meal-prep = "meal_prep:main"` is the only entry point; it is repointed to a real CLI in Phase 1.
- `pyproject.toml` `requires-python = ">=3.13"` — every new dependency (notably `fastembed` / `onnxruntime`) must ship 3.13 wheels.
- `context/foundation/roadmap.md` F-01 Risk — "only enough recipes to cover 3 meals × 7 days with variety"; corpus stays at ~30.
- `context/foundation/tech-stack.md` — the agent core is UI-agnostic; the recipes package must not import Streamlit or FastAPI.

## What We're NOT Doing

- No in-app LLM call for drafting recipes — drafting happens in any external chat/assistant against an exported JSON Schema; the AI-provider decision stays with S-01.
- No per-recipe override of keeping days or freezability — the category rule table is the only source (user decision).
- No freezer storage duration — `freezable` is a yes/no; every plan is ≤ 7 days, well inside any freezer life.
- No public recipe dataset import, no licensing work.
- No UI (Streamlit) or HTTP API (FastAPI) for recipes.
- No plan generation, shopping-list summing or batch-session logic — S-01, S-02, S-03 own those. F-01 only provides the data and units that make them mechanical.
- No CI workflow — F-02 wires these test commands into GitHub Actions.
- No nutrition data, diets, allergies or preferences (PRD Non-Goals).
- No multilingual recipes — recipes and vocabulary are in English.

## Implementation Approach

Data-first: model and validate the recipe facts in pure Python before any infrastructure, so rules are unit-testable without a database. Then add Postgres storage with structured search, then embeddings layered onto the same search function, and finally author the real corpus once validation and search exist to check it.

The YAML files are the source of truth; the database is a derived, rebuildable index. Seeding is a full sync keyed by slug inside one transaction.

Defined terms (these become tests):

- **Active time** — hands-on minutes. Guardrail: `active_minutes ≤ 30`. `total_minutes ≥ active_minutes` includes passive soaking/simmering/baking (overnight oats: active 5, total 480 — valid).
- **fridge_days** — number of days *after the cooking day* (day 0) on which the cooked meal may still be eaten from the fridge. `0` = eat on the cooking day only.
- **has_vegetables** — true when at least one ingredient line references a vocabulary entry with category `vegetable`.
- **Unit compatibility** — a recipe ingredient line's unit must equal the vocabulary entry's `base_unit`, or be `piece` when the entry defines `grams_per_piece`.

## Critical Implementation Details

- **Embedding invalidation** — re-embed a recipe when either its content hash or the configured embedding model name differs from what is stored; otherwise a model change silently mixes vector spaces.
- **Seed ordering** — within the seed transaction write keeping rules, then ingredients, then recipes and their ingredient lines, then delete orphans (recipes first, then unreferenced ingredients and rules), so foreign keys never fail mid-sync.

## Phase 1: Recipe domain model and validation

### Overview

Pure-Python recipe model, vocabulary and keeping rule table loaded from YAML and cross-validated, with a CLI to validate and to export JSON Schema. Tooling (pytest, mypy, ruff) is added here. No database.

### Changes Required:

#### 1. Dependencies and tooling

**File**: `pyproject.toml`

**Intent**: Add the runtime and dev dependencies this change needs and configure pytest, mypy and ruff so later phases have a test and type-check harness.

**Contract**: Runtime deps `pydantic`, `pydantic-settings`, `pyyaml`; dev group `pytest`, `mypy`, `ruff`, `types-PyYAML`. `[tool.pytest.ini_options]` registers marker `integration` and defaults to excluding nothing. `[tool.mypy]` strict on `src/`. Script entry `meal-prep` repointed to `meal_prep.cli:main`.

#### 2. Domain models

**File**: `src/meal_prep/recipes/models.py`

**Intent**: Typed Pydantic models for every fact in the knowledge base, with field-level rules enforced at construction.

**Contract**:
- Enums: `MealSlot` (breakfast, lunch, dinner); `Unit` (g, ml, piece, tsp); `IngredientCategory` (vegetable, fruit, legume, grain, starch, dairy, egg, meat, poultry, fish, nut_seed, oil_fat, spice_herb, condiment, other); `RecipeCategory` (the keys of the keeping rule table — see Phase 1 item 4).
- `Ingredient`: `slug`, `name`, `category: IngredientCategory`, `base_unit: Unit`, `grams_per_piece: float | None`, `pantry_staple: bool = False`.
- `KeepingRule`: `category: RecipeCategory`, `fridge_days: int (0–7)`, `freezable: bool`.
- `RecipeIngredient`: `ingredient: str` (vocabulary slug), `quantity: float > 0`, `unit: Unit`, `note: str | None`.
- `Recipe`: `slug` (kebab-case), `name`, `description`, `meal_slots: list[MealSlot]` (non-empty, unique), `category: RecipeCategory`, `servings: int ≥ 1`, `active_minutes: int (1–30)`, `total_minutes: int ≥ active_minutes`, `ingredients` (non-empty), `steps: list[str]` (non-empty), `tags: list[str]`.
- `ResolvedRecipe`: a `Recipe` plus `fridge_days`, `freezable`, `has_vegetables` — the shape every consumer receives.

#### 3. Catalog loader and cross-validation

**File**: `src/meal_prep/recipes/catalog.py`

**Intent**: Load the three YAML files from a directory, validate each record, then cross-validate references and return resolved recipes; collect *all* errors with file and recipe slug instead of stopping at the first.

**Contract**: `load_catalog(data_dir: Path) -> Catalog`; `Catalog` exposes `ingredients`, `keeping_rules`, `recipes: list[ResolvedRecipe]`. Raises `CatalogError(errors: list[str])`. Cross-checks: unique slugs (recipes, ingredients); every recipe ingredient slug exists in the vocabulary; unit compatibility rule; every recipe category has a keeping rule; `has_vegetables` derived per definition. Default data dir `data/recipes/`.

#### 4. Keeping rule table and seed data skeleton

**File**: `data/recipes/keeping_rules.yaml`, `data/recipes/ingredients.yaml`, `data/recipes/recipes.yaml`

**Intent**: Create the rule table with conservative starting values (reviewed by the user — not authoritative food-safety advice) and start the vocabulary and recipe files with the entries needed by the fixtures.

**Contract**: Initial rule table (category → fridge_days, freezable):
`poultry_dish 3 yes · meat_dish 3 yes · fish_dish 2 no · vegetarian_cooked 4 yes · soup_stew 4 yes · grain_salad 3 no · leafy_salad 0 no · egg_dish 3 yes · overnight_breakfast 3 no · baked_breakfast 4 yes · no_cook_assembly 0 no`.

#### 5. Test fixtures

**File**: `tests/fixtures/recipes/` (own copies of the three YAML files)

**Intent**: Three small recipes that exercise the edge cases independently of the real corpus: overnight oats (active 5, total 480, `overnight_breakfast`), a lentil soup (`soup_stew`, vegetables present), a breakfast with no vegetable ingredient (`no_cook_assembly`, `has_vegetables = false`), including one ingredient used in `piece` units with `grams_per_piece`.

#### 6. CLI

**File**: `src/meal_prep/cli.py`, `src/meal_prep/__init__.py`

**Intent**: argparse CLI with a `recipes` group; Phase 1 adds `validate [--data-dir]` (prints all errors, exit 1 on failure; prints counts on success) and `schema` (prints JSON Schema of the recipe file for LLM drafting). Remove the hello-world `main()`.

**Contract**: `meal-prep recipes validate`, `meal-prep recipes schema > docs/recipes/recipe.schema.json`.

#### 7. Unit tests

**File**: `tests/recipes/test_models.py`, `tests/recipes/test_catalog.py`

**Intent**: Prove each rule with a named test.

**Contract**: Tests at least: `test_active_minutes_over_30_rejected`, `test_total_less_than_active_rejected`, `test_overnight_oats_valid_long_total`, `test_unknown_ingredient_reported`, `test_incompatible_unit_reported`, `test_piece_allowed_with_grams_per_piece`, `test_missing_keeping_rule_reported`, `test_keeping_resolved_from_category`, `test_has_vegetables_derived`, `test_all_errors_collected`, `test_fixture_catalog_loads`.

### Success Criteria:

#### Automated Verification:

- Unit tests pass: `uv run pytest -m "not integration"`
- Type checking passes: `uv run mypy src`
- Linting passes: `uv run ruff check`
- Fixture catalog validates: `uv run meal-prep recipes validate --data-dir tests/fixtures/recipes`
- JSON Schema exports: `uv run meal-prep recipes schema` prints valid JSON

#### Manual Verification:

- Keeping rule table values in `data/recipes/keeping_rules.yaml` reviewed and accepted (or adjusted) by the user
- A deliberately broken recipe (active 45 min, unknown ingredient) produces readable, complete error output

**Implementation Note**: After completing this phase and all automated verification passes, pause here for manual confirmation from the human that the manual testing was successful before proceeding to the next phase.

---

## Phase 2: Postgres storage and structured search

### Overview

Run Postgres with pgvector locally, create the schema via Alembic, sync the catalog into it idempotently, and expose `search_recipes` with structured filters.

### Changes Required:

#### 1. Local database

**File**: `docker-compose.yml`, `.env.example`

**Intent**: One `db` service on the `pgvector/pgvector` image (Postgres 17) with a named volume and healthcheck; `.env.example` documents `DATABASE_URL`.

**Contract**: `DATABASE_URL=postgresql+psycopg://mealpilot:mealpilot@localhost:5432/mealpilot`.

#### 2. Settings

**File**: `src/meal_prep/config.py`

**Intent**: pydantic-settings `Settings` reading `DATABASE_URL` and `EMBEDDING_MODEL` (used in Phase 3) from env / `.env`.

#### 3. Schema and migration

**File**: `src/meal_prep/recipes/db.py`, `alembic.ini`, `migrations/`

**Intent**: SQLAlchemy 2 table definitions and the first Alembic migration, which also runs `CREATE EXTENSION IF NOT EXISTS vector`.

**Contract**: Tables `keeping_rules(category PK, fridge_days, freezable)`, `ingredients(slug PK, name, category, base_unit, grams_per_piece, pantry_staple)`, `recipes(slug PK, name, description, meal_slots text[], category FK→keeping_rules, servings, active_minutes, total_minutes, steps jsonb, tags text[], has_vegetables, content_hash)`, `recipe_ingredients(recipe_slug FK on delete cascade, position, ingredient_slug FK, quantity numeric, unit, note; PK(recipe_slug, position))`. Check constraint `active_minutes <= 30`. Dependencies added: `sqlalchemy`, `psycopg[binary]`, `alembic`, `pgvector`.

#### 4. Seed sync

**File**: `src/meal_prep/recipes/repository.py`

**Intent**: Sync a loaded `Catalog` into the database in one transaction: upsert by slug, replace ingredient lines of changed recipes, delete recipes/ingredients/rules absent from the files; return counts (inserted, updated, deleted, unchanged).

**Contract**: `sync_catalog(session, catalog) -> SyncReport`. Change detection uses `content_hash` (SHA-256 of the canonical JSON of the recipe). CLI: `meal-prep recipes seed [--data-dir]`.

#### 5. Structured search

**File**: `src/meal_prep/recipes/repository.py`, `src/meal_prep/recipes/__init__.py`

**Intent**: The public retrieval API S-01 will call; filters are SQL `WHERE` clauses joined to `keeping_rules`; results ordered by name in this phase.

**Contract**:
```python
def search_recipes(
    session: Session,
    query: str | None = None,          # ignored until Phase 3
    *,
    meal_slot: MealSlot | None = None,
    max_active_minutes: int = 30,
    min_fridge_days: int | None = None,
    freezable: bool | None = None,
    require_vegetables: bool = False,
    exclude_slugs: Sequence[str] = (),
    limit: int = 10,
) -> list[RecipeHit]   # RecipeHit(recipe: ResolvedRecipe, score: float | None)
```
`get_recipe(session, slug) -> ResolvedRecipe | None`. CLI: `meal-prep recipes search [QUERY] [--slot] [--min-fridge-days] [--freezable] [--veg] [--limit]`.

#### 6. Integration tests

**File**: `tests/recipes/test_repository.py`, `tests/conftest.py`

**Intent**: Tests marked `integration` run against `DATABASE_URL` (compose db) in a per-test schema/transaction that is rolled back; seeded from the fixture catalog.

**Contract**: Tests at least: `test_seed_is_idempotent` (second run reports all unchanged), `test_seed_updates_changed_recipe`, `test_seed_removes_deleted_recipe`, `test_filter_by_slot`, `test_filter_min_fridge_days_uses_rule_table`, `test_filter_freezable`, `test_require_vegetables`, `test_exclude_slugs`, `test_db_rejects_active_over_30`.

### Success Criteria:

#### Automated Verification:

- Database starts: `docker compose up -d db`
- Migration applies cleanly: `uv run alembic upgrade head`
- Migration downgrades cleanly: `uv run alembic downgrade base && uv run alembic upgrade head`
- Integration tests pass: `uv run pytest -m integration`
- Unit tests, mypy and ruff still pass: `uv run pytest -m "not integration" && uv run mypy src && uv run ruff check`

#### Manual Verification:

- `uv run meal-prep recipes seed --data-dir tests/fixtures/recipes` run twice: second run reports 0 inserted / 0 updated
- `uv run meal-prep recipes search --slot breakfast --min-fridge-days 2` returns only the overnight oats fixture

**Implementation Note**: After completing this phase and all automated verification passes, pause here for manual confirmation from the human that the manual testing was successful before proceeding to the next phase.

---

## Phase 3: Embeddings and semantic search

### Overview

Embed each recipe with a local fastembed model, store vectors in pgvector, and rank `search_recipes` by cosine similarity when a query is given — combined with the Phase 2 filters.

### Changes Required:

#### 1. Embedder

**File**: `src/meal_prep/recipes/embeddings.py`

**Intent**: An `Embedder` protocol plus a fastembed-backed implementation (default `BAAI/bge-small-en-v1.5`, 384 dims) and a deterministic fake for unit tests; the recipe's embedding text is built from name, description, meal slots, tags and ingredient names.

**Contract**: `class Embedder(Protocol): model_name: str; dimensions: int; def embed(self, texts: Sequence[str]) -> list[list[float]]`; `recipe_embedding_text(recipe: ResolvedRecipe) -> str`. Dependency added: `fastembed`. The model is loaded lazily once per process.

#### 2. Schema

**File**: `migrations/` (second revision), `src/meal_prep/recipes/db.py`

**Intent**: Add `embedding vector(384)` and `embedding_model text` to `recipes`. No ANN index — ~30 rows are scanned exactly.

#### 3. Seed and search

**File**: `src/meal_prep/recipes/repository.py`

**Intent**: `sync_catalog` takes an `Embedder` and (re)embeds recipes whose content hash or `embedding_model` changed, in one batch call; `search_recipes` with a non-empty `query` embeds it and orders by cosine distance, returning `score = 1 - distance`; without a query, behaviour is unchanged.

**Contract**: `sync_catalog(session, catalog, embedder) -> SyncReport` (adds `embedded` count). `search_recipes(..., embedder: Embedder | None = None)` — a query without an embedder raises `ValueError`.

#### 4. Tests

**File**: `tests/recipes/test_embeddings.py`, `tests/recipes/test_repository.py`

**Contract**: Unit: `test_embedding_text_contains_ingredients`. Integration (fake embedder): `test_reembed_only_changed_recipes`, `test_model_change_reembeds_all`, `test_query_combined_with_filters`, `test_query_without_embedder_raises`. Integration (real fastembed): `test_semantic_query_ranks_soup_first` — query "warm soup" ranks the lentil soup fixture first.

### Success Criteria:

#### Automated Verification:

- Migration applies cleanly: `uv run alembic upgrade head`
- Unit tests pass: `uv run pytest -m "not integration"`
- Integration tests pass (including real-model test): `uv run pytest -m integration`
- Type checking and lint pass: `uv run mypy src && uv run ruff check`

#### Manual Verification:

- `uv run meal-prep recipes search "something sweet for breakfast"` on fixtures returns sensible ranking with scores
- Re-running seed after editing one fixture description reports exactly 1 embedded

**Implementation Note**: After completing this phase and all automated verification passes, pause here for manual confirmation from the human that the manual testing was successful before proceeding to the next phase.

---

## Phase 4: Seed corpus of ~30 reviewed recipes

### Overview

Draft ~30 recipes with an LLM against the exported schema, review them by hand, grow the vocabulary accordingly, and prove the corpus covers a 7-day plan.

### Changes Required:

#### 1. Drafting guide

**File**: `docs/recipes/drafting-prompt.md`, `docs/recipes/recipe.schema.json`

**Intent**: A reusable prompt that states the rules (active ≤ 30 min, English, metric units from the vocabulary, category from the rule table, vegetables in lunch/dinner, batch-friendly dishes) and points to the exported schema and current vocabulary, plus a review checklist (realistic times, quantities for the stated servings, category honest about how it keeps).

#### 2. Corpus

**File**: `data/recipes/recipes.yaml`, `data/recipes/ingredients.yaml`

**Intent**: ~30 reviewed recipes — about 10 tagged breakfast and 20 tagged lunch and/or dinner — spread across categories so that keeping days of 0, 2, 3 and 4 and both freezable values are represented; vocabulary extended with every ingredient they use.

#### 3. Coverage test

**File**: `tests/recipes/test_corpus.py`

**Intent**: Guard the real corpus against regressions in later edits.

**Contract**: (no DB) `test_corpus_validates`, `test_corpus_size_in_range` (25–40), `test_each_slot_has_min_recipes` (breakfast ≥ 8, lunch ≥ 10, dinner ≥ 10), `test_lunch_dinner_mostly_have_vegetables` (≥ 90 % of lunch/dinner recipes `has_vegetables`), `test_corpus_has_multi_day_and_freezable_options` (per slot at least one recipe with `fridge_days ≥ 3` and at least one freezable lunch/dinner).

### Success Criteria:

#### Automated Verification:

- Corpus validates: `uv run meal-prep recipes validate`
- Corpus tests pass: `uv run pytest tests/recipes/test_corpus.py`
- Corpus seeds: `uv run meal-prep recipes seed` reports ~30 inserted and 0 errors
- Full suite passes: `uv run pytest && uv run mypy src && uv run ruff check`

#### Manual Verification:

- User has reviewed every recipe (times realistic, quantities plausible, category honest) and would actually cook them
- Smoke queries return sensible results: `search "quick vegetable dinner" --slot dinner --min-fridge-days 3`, `search --slot breakfast --freezable`, `search "chicken" --veg`
- `recipe.schema.json` and the drafting prompt are committed and usable for adding a recipe later

**Implementation Note**: After completing this phase and all automated verification passes, pause here for manual confirmation from the human that the manual testing was successful.

---

## Testing Strategy

### Unit Tests:

- Every field rule and cross-file rule (Phase 1 named tests), using `tests/fixtures/recipes/`.
- Embedding text construction with a fake embedder.
- Corpus coverage on the real data (Phase 4).

### Integration Tests:

- Marked `integration`, require `DATABASE_URL` pointing at compose Postgres; each test isolated by rollback.
- Seed idempotency, update, deletion, re-embedding rules; each structured filter; query + filter combination; one real-fastembed ranking test.

### Manual Testing Steps:

1. `docker compose up -d db && uv run alembic upgrade head && uv run meal-prep recipes seed`.
2. Run the Phase 4 smoke queries and check the results make sense.
3. Edit one recipe description, re-seed, confirm exactly one update and one re-embed.
4. Delete one recipe from the YAML, re-seed, confirm it is gone from `search`.

## Performance Considerations

~30 rows: exact vector scan is effectively free, no ANN index. The fastembed model loads once per process (a few seconds on first use, ~100 MB download cached locally); S-01's ~30 s budget is unaffected because embedding a single query is milliseconds after load.

## Migration Notes

Greenfield — no existing data. The database is rebuildable from `data/recipes/` at any time (`alembic downgrade base && alembic upgrade head && meal-prep recipes seed`).

## References

- Roadmap item: `context/foundation/roadmap.md` — F-01 recipe-knowledge-base
- PRD: `context/foundation/prd.md` — Business Logic, Success Criteria/Guardrails
- Tech stack: `context/foundation/tech-stack.md`
- Bootstrap log: `context/foundation/bootstrap-verification.md`

## Progress

> Convention: `- [ ]` pending, `- [x]` done. Append ` — <commit sha>` when a step lands. Do not rename step titles. See `references/progress-format.md`.

### Phase 1: Recipe domain model and validation

#### Automated

- [x] 1.1 Unit tests pass: `uv run pytest -m "not integration"` — a556ece
- [x] 1.2 Type checking passes: `uv run mypy src` — a556ece
- [x] 1.3 Linting passes: `uv run ruff check` — a556ece
- [x] 1.4 Fixture catalog validates: `uv run meal-prep recipes validate --data-dir tests/fixtures/recipes` — a556ece
- [x] 1.5 JSON Schema exports: `uv run meal-prep recipes schema` prints valid JSON — a556ece

#### Manual

- [x] 1.6 Keeping rule table values in `data/recipes/keeping_rules.yaml` reviewed and accepted (or adjusted) by the user — a556ece
- [x] 1.7 A deliberately broken recipe (active 45 min, unknown ingredient) produces readable, complete error output — a556ece

### Phase 2: Postgres storage and structured search

#### Automated

- [x] 2.1 Database starts: `docker compose up -d db` — 9ac1769
- [x] 2.2 Migration applies cleanly: `uv run alembic upgrade head` — 9ac1769
- [x] 2.3 Migration downgrades cleanly: `uv run alembic downgrade base && uv run alembic upgrade head` — 9ac1769
- [x] 2.4 Integration tests pass: `uv run pytest -m integration` — 9ac1769
- [x] 2.5 Unit tests, mypy and ruff still pass: `uv run pytest -m "not integration" && uv run mypy src && uv run ruff check` — 9ac1769

#### Manual

- [x] 2.6 `uv run meal-prep recipes seed --data-dir tests/fixtures/recipes` run twice: second run reports 0 inserted / 0 updated — 9ac1769
- [x] 2.7 `uv run meal-prep recipes search --slot breakfast --min-fridge-days 2` returns only the overnight oats fixture — 9ac1769

### Phase 3: Embeddings and semantic search

#### Automated

- [x] 3.1 Migration applies cleanly: `uv run alembic upgrade head` — dddda93
- [x] 3.2 Unit tests pass: `uv run pytest -m "not integration"` — dddda93
- [x] 3.3 Integration tests pass (including real-model test): `uv run pytest -m integration` — dddda93
- [x] 3.4 Type checking and lint pass: `uv run mypy src && uv run ruff check` — dddda93

#### Manual

- [x] 3.5 `uv run meal-prep recipes search "something sweet for breakfast"` on fixtures returns sensible ranking with scores — dddda93
- [x] 3.6 Re-running seed after editing one fixture description reports exactly 1 embedded — dddda93

### Phase 4: Seed corpus of ~30 reviewed recipes

#### Automated

- [x] 4.1 Corpus validates: `uv run meal-prep recipes validate` — 46b8aee
- [x] 4.2 Corpus tests pass: `uv run pytest tests/recipes/test_corpus.py` — 46b8aee
- [x] 4.3 Corpus seeds: `uv run meal-prep recipes seed` reports ~30 inserted and 0 errors — 46b8aee
- [x] 4.4 Full suite passes: `uv run pytest && uv run mypy src && uv run ruff check` — 46b8aee

#### Manual

- [x] 4.5 User has reviewed every recipe (times realistic, quantities plausible, category honest) and would actually cook them — 46b8aee
- [x] 4.6 Smoke queries return sensible results: `search "quick vegetable dinner" --slot dinner --min-fridge-days 3`, `search --slot breakfast --freezable`, `search "chicken" --veg` — 46b8aee
- [x] 4.7 `recipe.schema.json` and the drafting prompt are committed and usable for adding a recipe later — 46b8aee
