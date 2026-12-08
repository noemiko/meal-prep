# MealPilot AI (meal-prep)

[![CI](https://github.com/noemiko/meal-prep/actions/workflows/ci.yml/badge.svg)](https://github.com/noemiko/meal-prep/actions/workflows/ci.yml)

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

## Plans

A meal plan is a JSON file: `days` (1–7) and one meal per day and slot (`day`, `slot`, `recipe_slug`, optional
`frozen`). Every recipe is batch-cooked on day 0, so a meal on day `d` is `d` days old. See
[`examples/plans/valid_week.json`](examples/plans/valid_week.json).

```bash
uv run meal-prep plans check examples/plans/valid_week.json                          # check against data/recipes/
uv run meal-prep plans check my_plan.json --data-dir tests/fixtures/recipes          # check against another catalog
```

`check` prints `OK` and exits 0, or lists every violation (`[code] day N slot: message — how to fix`) and exits 1.
A file with the wrong shape (missing or duplicate meals, day beyond `days`) is reported before any guardrail runs.

| Code             | Meaning                                                                    |
| ---------------- | -------------------------------------------------------------------------- |
| `unknown_recipe` | the recipe slug is not in the catalog (no other check runs for that meal) |
| `wrong_slot`     | the recipe is not meant for this meal slot                                 |
| `too_slow`       | the recipe needs more than 30 active (hands-on) minutes                    |
| `no_vegetables`  | a lunch or dinner recipe has no vegetables (breakfast is exempt)           |
| `not_fresh`      | an unfrozen meal is eaten later than the recipe keeps in the fridge        |
| `not_freezable`  | the meal is marked `frozen`, but the recipe does not freeze                |
| `single_day`     | a recipe is eaten on only one plan day (plans of 2+ days; off for 1 day)   |

### Generating a plan

```bash
uv run meal-prep plans generate --days 7 --fake      # canned draft through the generation graph, no API calls
uv run meal-prep plans generate --days 3 --fake --data-dir tests/fixtures/recipes
```

`generate` runs the agent graph (find recipes → draft → check → up to 2 repair rounds) and prints one progress line
per step, then the plan as a day × breakfast/lunch/dinner table with frozen portions marked; it exits 1 and lists the
remaining problems when no valid plan could be built. For now only `--fake` is wired: it drafts deterministically
from the catalog (one long-keeping recipe per slot, frozen past its fridge days); the real model comes next.

## Development

```bash
uv run pytest -m "not integration"   # unit tests (no database needed)
uv run pytest -m integration         # integration tests (need `docker compose up -d db`; skipped if unreachable)
uv run mypy src                      # type checking (strict)
uv run ruff check                    # lint
uv run ruff format                   # format
```

## CI

GitHub Actions ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)) runs one job, `checks`, on every pull
request and on pushes to `main`, against a `pgvector/pgvector:pg17` service: `uv sync --locked`, `ruff check`,
`ruff format --check`, `mypy src`, `meal-prep recipes validate`, `meal-prep plans check
examples/plans/valid_week.json`, `alembic upgrade head` and the full `pytest` suite. The fastembed model is cached
between runs.

The job sets `CI_STRICT=1`: tests that need the database or the fastembed model then fail instead of being skipped,
so CI cannot go green on skipped tests. Locally (without `CI_STRICT`) they stay skips.

`main` is protected: changes land through a pull request whose `checks` job is green; direct pushes are rejected.
