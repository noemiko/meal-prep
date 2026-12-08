# MealPilot AI (meal-prep)

Plans several days of quick meals, a summed shopping list and one batch cooking session.

## Requirements

- Python 3.13+
- [uv](https://docs.astral.sh/uv/)

## Setup

```bash
uv sync                # create .venv and install runtime + dev dependencies
```

## Recipe knowledge base

Recipes live in YAML under `data/recipes/` and are the single source of truth:

| File                  | Contents                                                         |
| --------------------- | ---------------------------------------------------------------- |
| `ingredients.yaml`    | ingredient vocabulary (category, base unit, grams per piece)     |
| `keeping_rules.yaml`  | recipe category → days a cooked meal keeps in the fridge, freezable |
| `recipes.yaml`        | recipes (meal slots, active/total minutes, ingredients, steps)   |

```bash
uv run meal-prep recipes validate                                  # validate data/recipes/
uv run meal-prep recipes validate --data-dir tests/fixtures/recipes  # validate another directory
uv run meal-prep recipes schema                                    # print JSON Schema of recipes.yaml
```

`validate` prints every error it finds (file, recipe, ingredient) and exits with code 1, or prints counts on success.

To add recipes, follow [`docs/recipes/drafting-prompt.md`](docs/recipes/drafting-prompt.md): a reusable LLM drafting
prompt (built on the exported schema `docs/recipes/recipe.schema.json` and the current vocabulary) and the review
checklist every recipe passes before it is added. `tests/recipes/test_corpus.py` guards the corpus size and coverage.

## Database

Recipes are synced into PostgreSQL + pgvector, a derived index rebuildable from `data/recipes/` at any time.
Settings come from the environment or `.env` (see `.env.example`: `DATABASE_URL`, `EMBEDDING_MODEL`).

```bash
cp .env.example .env                       # optional: defaults already match docker-compose.yml
docker compose up -d db                    # start Postgres 17 + pgvector on localhost:5432
uv run alembic upgrade head                # create the schema
uv run meal-prep recipes seed              # sync data/recipes/ into the database (idempotent)
uv run meal-prep recipes seed --data-dir tests/fixtures/recipes   # sync another directory
uv run meal-prep recipes search --slot breakfast --min-fridge-days 2
uv run meal-prep recipes search --slot lunch --veg --freezable --limit 5
uv run meal-prep recipes search "warm soup" --slot lunch   # semantic ranking, combined with filters
```

`seed` inserts, updates and deletes recipes so the database matches the files, embeds each recipe for semantic
search and prints the counts. Only recipes whose content or `EMBEDDING_MODEL` changed are (re)embedded.
`search` filters by meal slot, days a meal keeps in the fridge, freezability (`--freezable` / `--no-freezable`)
and vegetables. Without a `QUERY` results are ordered by name; with one they are ranked by semantic similarity
(cosine, shown as a score in brackets) and recipes not yet embedded with the configured model are left out —
re-run `seed` after changing `EMBEDDING_MODEL`.

Embeddings are computed locally with [fastembed](https://github.com/qdrant/fastembed) (default
`BAAI/bge-small-en-v1.5`, 384 dimensions; other models must also produce 384-dimensional vectors).
The first `seed` or query search downloads the model (~100 MB) into fastembed's local cache; later runs reuse it.
Rebuild from scratch: `uv run alembic downgrade base && uv run alembic upgrade head && uv run meal-prep recipes seed`.

## Development

```bash
uv run pytest -m "not integration"   # unit tests (no database needed)
uv run pytest -m integration         # integration tests (need `docker compose up -d db`; skipped if unreachable)
uv run mypy src                      # type checking (strict)
uv run ruff check                    # lint
uv run ruff format                   # format
```
