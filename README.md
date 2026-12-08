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
```

`seed` inserts, updates and deletes recipes so the database matches the files, and prints the counts.
`search` filters by meal slot, days a meal keeps in the fridge, freezability (`--freezable` / `--no-freezable`)
and vegetables, ordered by name; the free-text `QUERY` argument is accepted but not used for ranking yet.
Rebuild from scratch: `uv run alembic downgrade base && uv run alembic upgrade head && uv run meal-prep recipes seed`.

## Development

```bash
uv run pytest -m "not integration"   # unit tests (no database needed)
uv run pytest -m integration         # integration tests (need `docker compose up -d db`; skipped if unreachable)
uv run mypy src                      # type checking (strict)
uv run ruff check                    # lint
uv run ruff format                   # format
```
