# CI with Plan-Quality Checks Implementation Plan

## Overview

Build roadmap foundation F-02: a typed `MealPlan` model with a checker for the three PRD guardrails (recipe ≤ 30 min, vegetables present, meals not covering more days than they keep), and a GitHub Actions gate that every pull request to `main` must pass, enforced by branch protection. S-01 will generate plans in this shape and run the same checker on LLM output, so regressions in plan quality fail CI instead of slipping through silently.

## Current State Analysis

- F-01 (archived at `context/archive/2026-12-08-recipe-knowledge-base/`) delivered `ResolvedRecipe` with `active_minutes`, `meal_slots`, `fridge_days`, `freezable` and `has_vegetables` (`src/meal_prep/recipes/models.py`), loadable without a database via `load_catalog(data_dir) -> Catalog` (`src/meal_prep/recipes/catalog.py:44`) or from Postgres via `get_recipe` / `search_recipes`.
- Recipe-level rules already hold: `active_minutes ≤ 30` is a model rule and a DB check constraint; `test_corpus.py` guards the corpus (every lunch/dinner has vegetables, multi-day and freezable options exist).
- No plan concept exists — S-01 (plan generation) is not built. The checker needs a plan shape to check.
- No CI: there is no `.github/` folder. The repo `noemiko/meal-prep` is public on GitHub with default branch `main`; so far every commit was made directly on `main`, and local `main` is ahead of `origin/main`.
- Tests that need services skip instead of failing: `tests/conftest.py:42` skips integration tests when `DATABASE_URL` is unreachable, and the real-model fixture (`tests/recipes/test_repository.py:258`) skips when fastembed cannot load the model. Locally this is convenient; in CI it would let a broken service setup pass green.
- The fastembed model (~100 MB) is downloaded on first use (`src/meal_prep/recipes/embeddings.py:80`) into fastembed's default cache directory.

## Desired End State

- `meal_prep.plans` exposes `MealPlan`, `PlannedMeal`, `Violation`, `ViolationCode` and `check_plan(plan, recipes) -> list[Violation]`.
- `uv run meal-prep plans check <plan.json> [--data-dir]` prints every violation and exits 1, or prints `OK` and exits 0.
- `.github/workflows/ci.yml` runs one job, `checks`, on every pull request and on pushes to `main`: lockfile-exact install, ruff lint + format check, mypy, recipe validation, the fixture-plan check, and the full pytest suite against a pgvector Postgres service — with skipped service tests counted as failures.
- `main` on GitHub is protected: changes land only through a PR whose `checks` job is green, admins included.

### Key Discoveries:

- `src/meal_prep/recipes/catalog.py:44` — `Catalog.recipes` is a `list[ResolvedRecipe]`; the checker takes a slug → `ResolvedRecipe` mapping so it works equally with the YAML catalog (CLI, tests) and DB lookups (S-01).
- `tests/conftest.py:42` — the DB skip that CI must turn into a failure; `tests/recipes/test_repository.py:258` — the same for the real-model test.
- `src/meal_prep/recipes/catalog.py` collects all errors before reporting — `check_plan` follows the same "report everything" convention.
- `context/foundation/tech-stack.md` — GitHub Actions is the chosen CI; uv is the package manager; Python 3.13 (`.python-version`).

## What We're NOT Doing

- No plan generation, LLM calls or LangGraph agent — S-01 owns them and adopts this model.
- No LLM evals or eval datasets — the roadmap's F-02 risk says start with the three guardrail checks and grow per slice.
- No shopping-list or swap consistency checks — S-02 and S-04 extend the checker.
- No configurable cooking day — batch cooking is always on day 0 (user decision).
- No vegetable requirement for breakfast (user decision).
- No freezer storage duration — a frozen portion is valid for any day of a ≤ 7-day plan.
- No deploy, Docker image build or Fly.io workflow — S-07.
- No admin bypass of branch protection (user decision).
- No coverage thresholds, matrix builds or multiple Python versions.

## Implementation Approach

Checker first, pure Python and runnable locally, then CI that runs it alongside everything F-01 built, then the protection that makes CI a merge gate.

Defined terms (these become tests):

- **Cooking day** — all recipes in a plan are batch-cooked once, on day 0 (the day before plan day 1). A meal eaten on plan day `d` is `d` days old.
- **Fresh** — a planned meal on day `d` is fresh when it is not frozen and `d ≤ fridge_days` of its recipe. Boundary: a recipe with `fridge_days = 3` may be eaten unfrozen on days 1–3; day 4 is `not_fresh`. A recipe with `fridge_days = 0` can never be eaten unfrozen in a plan (its only fresh day is day 0, which is not a plan day).
- **Frozen** — a planned meal marked `frozen` is valid on any day when its recipe is `freezable`; when the recipe is not freezable it is `not_freezable` (regardless of day).
- **Vegetables present** — every lunch and every dinner in the plan uses a recipe with `has_vegetables = true`. Breakfast is exempt.
- **Too slow** — a recipe with `active_minutes > 30` (redundant with F-01's model rule for catalog recipes, kept because S-01 may pass recipes from other sources).
- **Slot fit** — the planned slot must be one of the recipe's `meal_slots`.

## Critical Implementation Details

- **Order of the first PR and branch protection** — GitHub only offers a status check as "required" after it has run at least once. So: push local `main` first, implement on a branch, open the PR, let `checks` go green, enable protection, then merge the PR through the protected flow.
- **CI must not pass on skipped tests** — strict mode is keyed on an env var (`CI_STRICT=1`) set only in the workflow; locally, skips remain skips.

## Phase 1: Plan model and guardrail checker

### Overview

Pure-Python plan model and checker with a CLI and fixture plans; no CI and no database.

### Changes Required:

#### 1. Plan models

**File**: `src/meal_prep/plans/__init__.py`, `src/meal_prep/plans/models.py`

**Intent**: Typed shape of a multi-day plan that S-01 will produce; shape rules are enforced at construction so the checker only deals with recipe-dependent rules.

**Contract**:
- `PlannedMeal`: `day: int ≥ 1`, `slot: MealSlot` (reuse from `meal_prep.recipes`), `recipe_slug: str`, `frozen: bool = False`.
- `MealPlan`: `days: int (1–7)`, `meals: list[PlannedMeal]`. Model validator: every `meal.day ≤ days`; each `(day, slot)` appears exactly once; all `days × 3` slots are filled. Errors name the offending day/slot.
- `extra="forbid"`, consistent with the recipe models.
- `PlanFile` root for JSON I/O and `schema` export is optional; the CLI reads a JSON object matching `MealPlan`.

#### 2. Checker

**File**: `src/meal_prep/plans/checks.py`

**Intent**: Apply the defined terms to a plan and return every violation, ordered by day then slot (breakfast, lunch, dinner).

**Contract**:
- `ViolationCode` (StrEnum): `unknown_recipe`, `wrong_slot`, `too_slow`, `no_vegetables`, `not_fresh`, `not_freezable`.
- `Violation`: `code`, `day`, `slot`, `recipe_slug`, `message` (human-readable, e.g. "day 4 dinner: chicken-vegetable-stir-fry keeps 3 days after cooking; eaten on day 4 — freeze it or pick another recipe").
- `check_plan(plan: MealPlan, recipes: Mapping[str, ResolvedRecipe]) -> list[Violation]`. An `unknown_recipe` meal produces only that violation (other rules need the recipe).
- Export from `meal_prep.plans`.

#### 3. CLI

**File**: `src/meal_prep/cli.py`

**Intent**: `meal-prep plans check PLAN_JSON [--data-dir]` loads the catalog (default `data/recipes/`), parses the plan, prints all violations and exits 1, or prints `OK — <days> days, <meals> meals` and exits 0. A malformed plan (shape errors) prints the validation errors and exits 1; a catalog error behaves as in `recipes validate`.

#### 4. Fixture plans

**File**: `tests/fixtures/plans/valid_3_days.json`, `tests/fixtures/plans/invalid_mixed.json`, and `examples/plans/valid_week.json`

**Intent**: Fixture plans against the F-01 fixture catalog (`tests/fixtures/recipes/`) for unit tests; one realistic 7-day example against the real corpus (`data/recipes/`) that CI checks, proving the corpus can produce a fully valid week (including frozen portions for days 5–7).

**Contract**: `invalid_mixed.json` triggers each of the six violation codes at least once.

#### 5. Unit tests

**File**: `tests/plans/test_models.py`, `tests/plans/test_checks.py`, `tests/test_cli.py`

**Contract**: Tests at least:
- Models: `test_day_beyond_plan_rejected`, `test_duplicate_slot_rejected`, `test_missing_slot_rejected`, `test_days_out_of_range_rejected`.
- Checks: `test_valid_plan_has_no_violations`, `test_unknown_recipe_reported`, `test_wrong_slot_reported`, `test_too_slow_reported`, `test_breakfast_without_vegetables_allowed`, `test_lunch_without_vegetables_reported`, `test_last_fresh_day_allowed` (fridge_days 3, day 3), `test_day_after_fridge_days_not_fresh` (fridge_days 3, day 4), `test_zero_fridge_days_never_fresh`, `test_frozen_freezable_allowed_any_day`, `test_frozen_not_freezable_reported`, `test_all_violations_collected`, `test_violations_ordered_by_day_and_slot`.
- CLI: `test_plans_check_valid_exits_0`, `test_plans_check_invalid_exits_1_and_lists_all`.
- `too_slow` needs a recipe with `active_minutes > 30`; since `Recipe` rejects that, build the `ResolvedRecipe` via `model_construct` in the test.

### Success Criteria:

#### Automated Verification:

- Unit tests pass: `uv run pytest -m "not integration"`
- Type checking passes: `uv run mypy src`
- Lint and format pass: `uv run ruff check && uv run ruff format --check`
- Example week is valid: `uv run meal-prep plans check examples/plans/valid_week.json`
- Invalid fixture fails with every code: `uv run meal-prep plans check tests/fixtures/plans/invalid_mixed.json --data-dir tests/fixtures/recipes` exits 1 and lists all six codes

#### Manual Verification:

- Local `main` pushed to `origin` and this change committed on branch `ci-plan-quality-checks`, not on `main`
- Violation messages for `invalid_mixed.json` are readable and say what to change
- `examples/plans/valid_week.json` reads as a week you would actually eat (2–3 different recipes per slot across the week, frozen portions only where needed)

**Implementation Note**: After completing this phase and all automated verification passes, pause here for manual confirmation from the human that the manual testing was successful before proceeding to the next phase.

---

## Phase 2: CI workflow and merge gate

### Overview

GitHub Actions runs every check from F-01 and Phase 1 on each PR with a real Postgres; skipped service tests fail in CI; branch protection makes the green `checks` job a merge requirement.

### Changes Required:

#### 1. Strict mode for service-dependent tests

**File**: `tests/conftest.py`, `tests/recipes/test_repository.py`

**Intent**: When `CI_STRICT=1`, an unreachable database or an unloadable fastembed model fails the test session instead of skipping; without it, behaviour is unchanged.

**Contract**: A small shared helper (e.g. `skip_or_fail(reason)` in `tests/conftest.py`) used by both skip sites; reason text unchanged.

#### 2. Workflow

**File**: `.github/workflows/ci.yml`

**Intent**: One job named `checks` on `pull_request` (any branch) and `push` to `main`, on `ubuntu-latest`.

**Contract**:
- `services.db`: `pgvector/pgvector:pg17` with user/password/db `mealpilot`, port 5432, `pg_isready` health options.
- Env: `DATABASE_URL=postgresql+psycopg://mealpilot:mealpilot@localhost:5432/mealpilot`, `CI_STRICT=1`, `FASTEMBED_CACHE_PATH` pointing to a workspace-relative cache dir.
- Steps: checkout → `astral-sh/setup-uv` (with cache) → `uv sync --locked` → `uv run ruff check` → `uv run ruff format --check` → `uv run mypy src` → `uv run meal-prep recipes validate` → `uv run meal-prep plans check examples/plans/valid_week.json` → `actions/cache` for the fastembed cache dir (key on `EMBEDDING_MODEL`) → `uv run alembic upgrade head` → `uv run pytest`.
- Verify fastembed honours `FASTEMBED_CACHE_PATH`; if it does not, pass the directory explicitly via a new optional `EMBEDDING_CACHE_DIR` setting in `src/meal_prep/config.py` used by `_load_model`.
- `concurrency` group per ref with `cancel-in-progress: true`.

#### 3. Documentation

**File**: `README.md`

**Intent**: Add a "Plans" section (`plans check` usage and what each violation code means) and a "CI" section (what runs, `CI_STRICT`, PR-only merges to `main`). Add a CI status badge.

#### 4. Branch protection (manual, GitHub settings)

**Intent**: Require a PR with a green `checks` status to merge into `main`, applied to admins; done with `gh api` once the job has run on the PR.

**Contract**:
```bash
gh api -X PUT repos/noemiko/meal-prep/branches/main/protection \
  -H "Accept: application/vnd.github+json" \
  --input - <<'EOF'
{
  "required_status_checks": {"strict": true, "contexts": ["checks"]},
  "enforce_admins": true,
  "required_pull_request_reviews": null,
  "restrictions": null
}
EOF
```
`required_pull_request_reviews: null` — no approval is required (solo project), but direct pushes are rejected because the required check can only pass on a PR head.

### Success Criteria:

#### Automated Verification:

- Strict mode fails without a database: `CI_STRICT=1 DATABASE_URL=postgresql+psycopg://x:x@localhost:1/x uv run pytest -m integration` exits non-zero (and without `CI_STRICT` the same command skips and exits 0)
- Full suite still passes locally: `uv run pytest && uv run mypy src && uv run ruff check && uv run ruff format --check`
- Workflow file is valid YAML with a job named `checks`: `uv run python -c "import yaml,sys; d=yaml.safe_load(open('.github/workflows/ci.yml')); sys.exit(0 if 'checks' in d['jobs'] else 1)"`
- The `checks` job is green on this change's PR: `gh pr checks --required` (after protection) or `gh pr checks` reports `checks` pass
- Protection is active: `gh api repos/noemiko/meal-prep/branches/main/protection --jq '.required_status_checks.contexts, .enforce_admins.enabled'` prints `["checks"]` and `true`

#### Manual Verification:

- CI log shows integration tests and `test_semantic_query_ranks_soup_first` actually ran (not skipped), and a second run hits the fastembed cache
- A throwaway PR that breaks a guardrail (e.g. edits `examples/plans/valid_week.json` so a dinner is eaten on day 5 unfrozen) shows `checks` red and GitHub blocks the merge; PR closed afterwards
- A direct `git push` to `main` is rejected

**Implementation Note**: After completing this phase and all automated verification passes, pause here for manual confirmation from the human that the manual testing was successful.

---

## Testing Strategy

### Unit Tests:

- Each plan shape rule and each violation code, with the boundary cases from the defined terms (last fresh day, day after, `fridge_days = 0`, frozen freezable vs not, breakfast exempt from vegetables).
- Violation ordering and "all violations collected".
- CLI exit codes and output for valid and invalid plans.

### Integration Tests:

- No new integration tests; the existing F-01 integration suite runs in CI against the service container, and strict mode guarantees it actually runs.

### Manual Testing Steps:

1. `uv run meal-prep plans check tests/fixtures/plans/invalid_mixed.json --data-dir tests/fixtures/recipes` — read every message.
2. Open this change's PR and watch `checks` go green; re-run once to see the fastembed cache hit.
3. Open a throwaway PR with a broken plan and confirm the merge button is blocked.

## Performance Considerations

The checker is linear in the number of meals (≤ 21). CI time is dominated by `uv sync` and the first fastembed download; both are cached (setup-uv cache, `actions/cache`).

## Migration Notes

Workflow change: after Phase 2, every change reaches `main` through a branch and PR. `/10x-implement` commits per phase on the change branch; merging the PR is the final step.

## References

- Roadmap item: `context/foundation/roadmap.md` — F-02 ci-plan-quality-checks
- PRD: `context/foundation/prd.md` — Success Criteria/Guardrails, Business Logic
- Tech stack: `context/foundation/tech-stack.md`
- Recipe model and catalog: `src/meal_prep/recipes/models.py`, `src/meal_prep/recipes/catalog.py`
- Previous change: `context/archive/2026-12-08-recipe-knowledge-base/plan.md`

## Progress

> Convention: `- [ ]` pending, `- [x]` done. Append ` — <commit sha>` when a step lands. Do not rename step titles. See `references/progress-format.md`.

### Phase 1: Plan model and guardrail checker

#### Automated

- [x] 1.1 Unit tests pass: `uv run pytest -m "not integration"` — 1188eda
- [x] 1.2 Type checking passes: `uv run mypy src` — 1188eda
- [x] 1.3 Lint and format pass: `uv run ruff check && uv run ruff format --check` — 1188eda
- [x] 1.4 Example week is valid: `uv run meal-prep plans check examples/plans/valid_week.json` — 1188eda
- [x] 1.5 Invalid fixture fails with every code: `uv run meal-prep plans check tests/fixtures/plans/invalid_mixed.json --data-dir tests/fixtures/recipes` exits 1 and lists all six codes — 1188eda

#### Manual

- [x] 1.6 Local `main` pushed to `origin` and this change committed on branch `ci-plan-quality-checks`, not on `main` — 1188eda
- [x] 1.7 Violation messages for `invalid_mixed.json` are readable and say what to change — 1188eda
- [x] 1.8 `examples/plans/valid_week.json` reads as a week you would actually eat (2–3 different recipes per slot across the week, frozen portions only where needed) — 1188eda

### Phase 2: CI workflow and merge gate

#### Automated

- [x] 2.1 Strict mode fails without a database: `CI_STRICT=1 DATABASE_URL=postgresql+psycopg://x:x@localhost:1/x uv run pytest -m integration` exits non-zero (and without `CI_STRICT` the same command skips and exits 0) — 0b35e11
- [x] 2.2 Full suite still passes locally: `uv run pytest && uv run mypy src && uv run ruff check && uv run ruff format --check` — 0b35e11
- [x] 2.3 Workflow file is valid YAML with a job named `checks`: `uv run python -c "import yaml,sys; d=yaml.safe_load(open('.github/workflows/ci.yml')); sys.exit(0 if 'checks' in d['jobs'] else 1)"` — 0b35e11
- [x] 2.4 The `checks` job is green on this change's PR: `gh pr checks --required` (after protection) or `gh pr checks` reports `checks` pass — 0b35e11
- [x] 2.5 Protection is active: `gh api repos/noemiko/meal-prep/branches/main/protection --jq '.required_status_checks.contexts, .enforce_admins.enabled'` prints `["checks"]` and `true` — 0b35e11

#### Manual

- [x] 2.6 CI log shows integration tests and `test_semantic_query_ranks_soup_first` actually ran (not skipped), and a second run hits the fastembed cache — 0b35e11
- [x] 2.7 A throwaway PR that breaks a guardrail (e.g. edits `examples/plans/valid_week.json` so a dinner is eaten on day 5 unfrozen) shows `checks` red and GitHub blocks the merge; PR closed afterwards — 0b35e11
- [x] 2.8 A direct `git push` to `main` is rejected — 0b35e11
