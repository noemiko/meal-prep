# Recipe Knowledge Base — Plan Brief

> Full plan: `context/changes/recipe-knowledge-base/plan.md`

## What & Why

Roadmap foundation F-01: a searchable set of ~30 simple recipes, each with cooking time and how long the cooked meal keeps, for plan generation to draw from. S-01 (the north-star multi-day plan) needs trustworthy recipe facts — not invented cooking or keeping times — and F-02's guardrail checks (≤ 30 min, vegetables present, a meal never covers more days than it keeps) need data they can check mechanically.

## Starting Point

A bare `uv init` scaffold: `fastapi` + `uvicorn` declared, a hello-world `src/meal_prep/__init__.py`, no database, Docker, tests or tooling. The tech stack fixes PostgreSQL with vector search, Pydantic at boundaries and a UI-agnostic Python core.

## Desired End State

Three reviewed YAML files in `data/recipes/` (ingredient vocabulary, keeping rule table, ~30 recipes) are the source of truth. One command validates them, one seeds them idempotently into Postgres + pgvector, and `search_recipes(...)` returns recipes with resolved keeping days, freezability and a vegetables flag — filtered by meal slot, active time, keeping days, freezability, vegetables, and optionally ranked by semantic similarity to a free-text query.

## Key Decisions Made

| Decision | Choice | Why (1 sentence) | Source |
| --- | --- | --- | --- |
| Recipe source | LLM-drafted, user-reviewed, committed as YAML | No licensing risk and every field matches the schema; review keeps facts honest. | Plan |
| Keeping data | Category rule table (fridge_days, freezable); no per-recipe values | Food-safety facts live in one reviewed place. | Plan |
| "≤ 30 minutes" | Applies to **active** time; total time stored separately | Matches "little time for cooking" and keeps overnight oats/stews available. | Plan |
| Storage & search | Postgres + pgvector; structured filters + semantic search | Delivers the RAG retrieval the stack and learning goal name. | Plan |
| Embeddings | Local fastembed (`bge-small-en-v1.5`, 384 dims) | No API key or cost, works in CI, doesn't pre-empt S-01's provider choice. | Plan |
| Corpus size | ~30 (≈10 breakfast, ≈20 lunch/dinner) | Enough for a 7-day plan with swaps, still reviewable. | Plan |
| Ingredients | Controlled vocabulary with base units and grams-per-piece | Makes S-02 summing and the vegetables check mechanical. | Plan |
| fridge_days meaning | Days after the cooking day (day 0) still edible | Follows the common "eat within N days of cooking" convention. | Plan (derived) |
| Drafting | External chat against exported JSON Schema; no in-app LLM | Keeps the AI-provider decision in S-01. | Plan (derived) |

## Scope

**In scope:** Pydantic models and cross-file validation; keeping rule table; ingredient vocabulary; docker-compose Postgres + pgvector; Alembic migrations; idempotent seed sync; `search_recipes` API and `meal-prep recipes validate|schema|seed|search` CLI; fastembed embeddings; ~30 reviewed recipes; pytest/mypy/ruff setup.

**Out of scope:** per-recipe keeping overrides; freezer durations; dataset import; UI or HTTP API; plan generation, shopping-list summing, batch sessions; CI workflow (F-02); nutrition, diets, allergies; non-English recipes.

## Architecture / Approach

`data/recipes/*.yaml` → `load_catalog()` (Pydantic + cross-validation, resolves keeping from category and `has_vegetables` from ingredient categories) → `sync_catalog()` (one transaction, upsert by slug, delete orphans, re-embed on content-hash or model change) → Postgres tables `keeping_rules`, `ingredients`, `recipes` (+ `vector(384)`), `recipe_ingredients` → `search_recipes()` (SQL filters + optional cosine ranking) used by S-01 and the CLI. The database is a rebuildable index; the YAML is the truth.

## Phases at a Glance

| Phase | What it delivers | Key risk |
| --- | --- | --- |
| 1. Domain model & validation | Models, vocabulary, rule table, `validate`/`schema`, unit tests, tooling | Rule-table values are conservative guesses until reviewed |
| 2. Postgres & structured search | Compose db, migrations, idempotent seed, filtered `search_recipes` | First Docker/Alembic setup friction |
| 3. Embeddings & semantic search | fastembed vectors, similarity ranking combined with filters | `fastembed`/`onnxruntime` wheels for Python 3.13; ~100 MB model |
| 4. Seed corpus | ~30 reviewed recipes, drafting prompt, coverage tests | Review effort; LLM-optimistic active times |

**Prerequisites:** Docker running locally; uv; Python 3.13. No API keys.
**Estimated effort:** ~4–6 after-hours sessions (Phase 4 review is the largest human chunk).

## Open Risks & Assumptions

- Rule-table values (e.g. fish 2 days not freezable, leafy salad 0 days) are starting points, not authoritative food-safety advice — user reviews them in Phase 1.
- A category-level rule is coarse: two dishes in one category keep identically, by decision.
- If `fastembed` lacks Python 3.13 wheels at implementation time, fall back to `sentence-transformers` behind the same `Embedder` protocol.
- Integration tests need a running Postgres; F-02 must add a Postgres service to CI.

## Success Criteria (Summary)

- `meal-prep recipes validate` and `seed` succeed on ~30 reviewed recipes the user would actually cook.
- `search_recipes` returns correct results for slot, active-time, keeping-day, freezable and vegetable filters, with sensible semantic ranking.
- Full test suite, mypy and ruff pass.
