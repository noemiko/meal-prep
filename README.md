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

## Development

```bash
uv run pytest -m "not integration"   # unit tests (no database needed)
uv run pytest -m integration         # integration tests (need external services)
uv run mypy src                      # type checking (strict)
uv run ruff check                    # lint
uv run ruff format                   # format
```
