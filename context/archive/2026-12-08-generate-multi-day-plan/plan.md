# Generate a Multi-Day Plan Implementation Plan

## Overview

Build roadmap slice S-01, the north star: a user picks a number of days N (1–7), clicks Generate, watches live progress, and sees a breakfast/lunch/dinner plan in which each cooked recipe covers several days — only as many as it stays fresh, with frozen portions marked. A LangGraph agent drafts the plan with Claude Opus 5.5 from catalog recipes, `check_plan` validates it, and a bounded repair loop fixes violations; an invalid plan is never shown.

## Current State Analysis

- F-01 (archived) provides ~30 recipes as `ResolvedRecipe` (slots, active minutes, `fridge_days`, `freezable`, `has_vegetables`) from YAML (`load_catalog`, `src/meal_prep/recipes/catalog.py`) or Postgres (`search_recipes` / `get_recipe`, `src/meal_prep/recipes/repository.py:133`, `:194`).
- F-02 (archived) provides `MealPlan` / `PlannedMeal` (`src/meal_prep/plans/models.py`) with shape validation, and `check_plan(plan, recipes) -> list[Violation]` (`src/meal_prep/plans/checks.py:44`) with six codes; cooking day is day 0; breakfast is exempt from vegetables.
- CI (`.github/workflows/ci.yml`) runs a required `checks` job on every PR; `main` is protected (PR + green `checks`, admins included). Work happens on a branch per change.
- No LLM SDK, LangGraph or Streamlit is installed; no UI exists. `context/foundation/tech-stack.md` fixes LangGraph for the agent core, a UI-agnostic core package, and Streamlit as a thin shell.
- PRD NFR #1: continuous visible progress and the full plan within ~30 s.

## Desired End State

- `meal_prep.agent` exposes `generate_plan(days, source, llm, ...) -> GenerationResult` built on a LangGraph graph `load_candidates → draft → check → (repair → check)×≤2 → done | failed`, emitting one progress event per node.
- `check_plan` has a seventh rule, `single_day`.
- `AnthropicPlanLLM` calls `claude-opus-5-5` (configurable) with structured output; `FakePlanLLM` scripts drafts for tests.
- `uv run meal-prep plans generate --days 7 [--fake]` prints progress and the plan; `uv run meal-prep plans eval` measures pass rate, repairs, latency and cost on the real model; `.github/workflows/eval.yml` runs the eval on demand.
- `uv run streamlit run src/meal_prep/ui/app.py` shows the page with N input, Generate, live status, plan grid with ❄ for frozen portions, cooking summary, and a retry state when no valid plan could be built.
- The required `checks` job stays free of API calls and passes.

### Key Discoveries:

- `src/meal_prep/plans/checks.py:44` — `check_plan` is the single validity judge; the graph's `check` node calls it unchanged (plus the new rule).
- `src/meal_prep/plans/models.py` — `MealPlan` raises on shape errors (missing/duplicate slot, day > N); these errors must be caught and fed into repair like violations.
- `src/meal_prep/recipes/repository.py:133` — `search_recipes(session, meal_slot=…, limit=…)` gives per-slot candidates from Postgres; the catalog path gives the same `ResolvedRecipe`s without a DB.
- Claude API (Opus 5.5): forced `tool_choice` returns 400 → use structured outputs (`output_config.format` / `client.messages.parse`); thinking cannot be disabled, depth is controlled with `output_config.effort` (default `medium`, we set `low`); the server-side refusal fallback (`betas=["server-side-fallback-2026-07-01"]`, `fallbacks="default"`) is enabled by default for this model.

## What We're NOT Doing

- No login, no saving plans, no history — S-05 / S-06.
- No shopping list or quantity scaling — S-02. The summary only shows portions per recipe.
- No batch-cooking steps — S-03. No single-meal swap — S-04.
- No usage cap or deploy — S-07.
- No dietary preferences, exclusions or user input beyond N.
- No tool-calling agent (the LLM does not run its own searches) and no deterministic solver/patcher (user decisions).
- No showing a plan that still has violations (user decision: error + retry).
- No real-LLM eval in the required `checks` job (user decision: fake in CI, real eval on demand).
- No token-by-token streaming of model output in the UI.

## Implementation Approach

Build and test the graph entirely against a fake LLM first, so the control flow (repair rounds, failure path, progress events) is proven for free; then plug in Claude and measure it with a real eval; then put the Streamlit shell on top. The core package never imports Streamlit.

Defined terms (these become tests):

- **Covers several days** (`single_day`) — for N ≥ 2, every recipe used in a plan appears on at least 2 distinct plan days, counted across slots (a recipe at breakfast and lunch on day 1 only is 1 day → violation). For N = 1 the rule is off. Reported once per recipe, at its first (day, slot) occurrence.
- **Valid plan** — `MealPlan` constructs without shape errors and `check_plan` returns no violations.
- **Repair round** — one LLM call that receives the previous draft and the full list of shape errors and violation messages. At most `PLAN_MAX_REPAIRS = 2` rounds, so at most 3 LLM calls per generation.
- **Failed generation** — still invalid after the last repair round; the result carries no plan, and the remaining violations for logging/eval.
- **Portions** — the number of planned meals that use a recipe (one person); frozen portions are those meals marked `frozen`.

## Critical Implementation Details

- **Structured output + fallback on the same call** — the refusal fallback lives on the beta Messages surface; confirm in the installed `anthropic` SDK whether `client.beta.messages.parse(...)` accepts `output_format`/`output_config.format` together with `betas` + `fallbacks`. If it does not, call `client.beta.messages.create(..., output_config={"format": …})` and validate the JSON text with `PlanDraft.model_validate_json`. Always check `stop_reason` (`refusal`, `max_tokens`) before parsing.
- **LLM-facing schema** — structured outputs support a subset of JSON Schema; give the model a plain `PlanDraft` (list of `{day, slot, recipe_slug, frozen}`) without custom validators, then build `MealPlan` from it so shape errors surface as repairable messages instead of a schema rejection.
- **Prompt caching** — put the rules and the candidate recipe table (sorted by slug, deterministic formatting) in the system prompt with `cache_control`; the per-request part (N, previous draft, violations) goes in messages, so repair rounds reuse the cached prefix.

## Phase 1: Generation core with a fake LLM

### Overview

The `single_day` rule, recipe sources, the LLM protocol and fake, the LangGraph graph with bounded repair and progress events, and a CLI to run it — no network calls.

### Changes Required:

#### 1. Coverage rule

**File**: `src/meal_prep/plans/checks.py`, `tests/plans/test_checks.py`, `tests/fixtures/plans/*.json`

**Intent**: Add `ViolationCode.SINGLE_DAY` per the defined term; update fixtures so `valid_3_days.json` stays valid and `invalid_mixed.json` also triggers it; README violation table gains the row.

**Contract**: Tests `test_recipe_on_one_day_reported`, `test_same_day_two_slots_counts_once`, `test_single_day_off_for_one_day_plan`, `test_example_week_still_valid`.

#### 2. Recipe sources

**File**: `src/meal_prep/agent/sources.py`

**Intent**: One interface for "candidate recipes per slot" with a catalog-backed and a DB-backed implementation.

**Contract**: `class RecipeSource(Protocol): def candidates(self, slot: MealSlot) -> list[ResolvedRecipe]`; `CatalogSource(data_dir)` (YAML via `load_catalog`) and `DbSource(session, limit=30)` (via `search_recipes(meal_slot=…)`, no query). Candidates are filtered to recipes usable in an N ≥ 2 plan only by the checker, not pre-filtered here.

#### 3. LLM protocol, draft schema and fake

**File**: `src/meal_prep/agent/llm.py`

**Intent**: Isolate the model behind a small interface so the graph is testable without the API.

**Contract**:
- `PlanDraft` (Pydantic, no validators): `meals: list[DraftMeal{day:int, slot:MealSlot, recipe_slug:str, frozen:bool}]`.
- `LLMUsage`: `input_tokens`, `output_tokens`, `cache_read_tokens`, `model`.
- `class PlanLLM(Protocol): def draft(self, request: DraftRequest) -> tuple[PlanDraft, LLMUsage]` where `DraftRequest` carries `days`, `candidates` (per slot), and for repairs `previous: PlanDraft | None`, `problems: list[str]`.
- `FakePlanLLM(script: list[PlanDraft])` returns scripted drafts in order and records requests.

#### 4. Graph and result

**File**: `src/meal_prep/agent/graph.py`, `src/meal_prep/agent/__init__.py`

**Intent**: LangGraph `StateGraph` implementing load_candidates → draft → check → repair loop → done/failed, and a `generate_plan` entry point that runs it and yields progress.

**Contract**:
- `GenerationResult`: `plan: MealPlan | None`, `problems: list[str]`, `attempts: int`, `usage: list[LLMUsage]`, `seconds: float`.
- `generate_plan(days: int, source: RecipeSource, llm: PlanLLM, max_repairs: int = 2, on_progress: Callable[[ProgressEvent], None] | None = None) -> GenerationResult`.
- `ProgressEvent`: `step` in `{"finding_recipes", "drafting", "checking", "repairing", "done", "failed"}`, `round: int`, `problem_count: int`.
- Shape errors from `MealPlan(...)` become problem strings (one per error) and are treated like violations.
- Dependency added: `langgraph`.

#### 5. CLI

**File**: `src/meal_prep/cli.py`

**Intent**: `meal-prep plans generate --days N [--data-dir] [--fake]` prints progress lines and the plan table, exit 0; on failure prints the remaining problems, exit 1. In Phase 1 only `--fake` is wired (a canned valid draft built from the catalog); without `--fake` it errors with "real model not configured yet".

#### 6. Tests

**File**: `tests/agent/test_graph.py`, `tests/agent/test_sources.py`, `tests/test_cli.py`

**Contract**: `test_valid_first_draft_one_call`, `test_repair_fixes_violation_two_calls`, `test_shape_error_is_repaired`, `test_gives_up_after_max_repairs` (3 calls, `plan is None`, problems non-empty), `test_repair_request_contains_violation_messages`, `test_progress_events_in_order`, `test_catalog_source_filters_by_slot`, `test_plans_generate_fake_exits_0`.

### Success Criteria:

#### Automated Verification:

- Unit tests pass: `uv run pytest -m "not integration"`
- Type checking passes: `uv run mypy src`
- Lint and format pass: `uv run ruff check && uv run ruff format --check`
- Example week still valid with the new rule: `uv run meal-prep plans check examples/plans/valid_week.json`
- Fake generation runs end to end: `uv run meal-prep plans generate --days 7 --fake`

#### Manual Verification:

- Work is on branch `generate-multi-day-plan` (not `main`)
- Progress lines from `plans generate --fake` read as a sensible sequence of steps

**Implementation Note**: After completing this phase and all automated verification passes, pause here for manual confirmation from the human that the manual testing was successful before proceeding to the next phase.

---

## Phase 2: Claude integration and eval

### Overview

The real `AnthropicPlanLLM`, settings, the real eval command and an on-demand eval workflow; first measurements of quality, latency and cost.

### Changes Required:

#### 1. Settings

**File**: `src/meal_prep/config.py`, `.env.example`

**Intent**: `PLAN_MODEL` (default `claude-opus-5-5`), `PLAN_EFFORT` (default `low`), `PLAN_MAX_REPAIRS` (default 2). Credentials come from the SDK's normal resolution (`ant auth login` or `ANTHROPIC_API_KEY`); no key in settings.

#### 2. Anthropic implementation

**File**: `src/meal_prep/agent/anthropic_llm.py`

**Intent**: `AnthropicPlanLLM(PlanLLM)` using the official `anthropic` SDK: system prompt with the rules (defined terms from F-02 and this plan, in plain language) and the candidate table, cached; structured output into `PlanDraft`; `output_config.effort` from settings; refusal fallback enabled; repair requests include the previous draft and the problem list. Maps `refusal` / `max_tokens` stop reasons and typed SDK errors to a `PlanLLMError` the graph turns into a failed generation with a readable problem.

**Contract**: dependency `anthropic`; see "Critical Implementation Details" for the structured-output/fallback combination and caching.

#### 3. CLI and eval

**File**: `src/meal_prep/cli.py`, `src/meal_prep/agent/evaluate.py`

**Intent**: `plans generate` without `--fake` uses `AnthropicPlanLLM` with `DbSource` (or `CatalogSource` with `--data-dir`). `meal-prep plans eval [--days 1-7] [--runs 3] [--json PATH]` runs real generations from the catalog and reports per N: pass rate, mean repairs, p50/max seconds, total tokens and estimated cost (prices as constants keyed by model id, documented as approximate).

#### 4. Eval workflow

**File**: `.github/workflows/eval.yml`

**Intent**: `workflow_dispatch` only (inputs: `runs`, `days`), uses secret `ANTHROPIC_API_KEY`, runs `meal-prep plans eval --json eval.json` and uploads the JSON as an artifact. Not a required check.

#### 5. Tests

**File**: `tests/agent/test_anthropic_llm.py`

**Intent**: Unit tests with the SDK client mocked (no network): request carries model, effort, structured-output schema, cached system block and fallback options; repair request includes problems; `refusal` and `max_tokens` become `PlanLLMError`. One `@pytest.mark.llm` test hits the real API and is excluded from CI.

**Contract**: register marker `llm`; the `checks` job runs `pytest -m "not llm"`.

### Success Criteria:

#### Automated Verification:

- Unit tests pass: `uv run pytest -m "not integration and not llm"`
- Full non-LLM suite passes: `uv run pytest -m "not llm" && uv run mypy src && uv run ruff check && uv run ruff format --check`
- CI workflow excludes LLM tests: `grep -q 'not llm' .github/workflows/ci.yml`
- Eval workflow is manual-only: `uv run python -c "import yaml,sys; d=yaml.safe_load(open('.github/workflows/eval.yml')); sys.exit(0 if list(d[True].keys())==['workflow_dispatch'] else 1)"`

#### Manual Verification:

- `uv run meal-prep plans generate --days 7` returns a valid plan in ≤ ~30 s with real credentials
- `uv run meal-prep plans eval --runs 3` results recorded in the PR description (pass rate, repairs, p50/max seconds, cost per plan); pass rate after repairs ≥ 90 % across N = 1–7
- `ANTHROPIC_API_KEY` repo secret added and the eval workflow run once from the Actions tab

**Implementation Note**: After completing this phase and all automated verification passes, pause here for manual confirmation from the human that the manual testing was successful before proceeding to the next phase.

---

## Phase 3: Streamlit page

### Overview

The thin UI shell over `generate_plan`: input, live status per graph step, plan grid, cooking summary, retry.

### Changes Required:

#### 1. App

**File**: `src/meal_prep/ui/app.py`, `src/meal_prep/ui/__init__.py`

**Intent**: Streamlit page: number input 1–7 (default 7) and Generate button; `st.status` updated from `ProgressEvent`s with labels "Finding recipes", "Drafting plan", "Checking rules", "Fixing N issues (round k)"; on success a day × breakfast/lunch/dinner table with recipe names and ❄ for frozen portions, and a cooking summary (recipe, portions, of which frozen); on failure "Couldn't build a valid plan" with a Try again button. LLM and source are built in one factory so tests can inject the fake (`MEALPILOT_FAKE_LLM=1`).

**Contract**: dependency `streamlit`; `meal_prep.agent` stays free of Streamlit imports.

#### 2. Smoke test

**File**: `tests/ui/test_app.py`

**Intent**: Streamlit `AppTest` with the fake LLM: generate shows 7 rows and the summary; a never-valid fake script shows the error and Try again.

**Contract**: `test_generate_shows_plan`, `test_failed_generation_shows_retry`.

#### 3. Documentation

**File**: `README.md`

**Intent**: "Run the app" section (`ant auth login` or `ANTHROPIC_API_KEY`, `docker compose up -d db`, seed, `streamlit run …`), the `plans generate` / `plans eval` commands, and the `llm` test marker.

### Success Criteria:

#### Automated Verification:

- UI smoke tests pass: `uv run pytest tests/ui`
- Full non-LLM suite passes: `uv run pytest -m "not llm" && uv run mypy src && uv run ruff check && uv run ruff format --check`
- Core stays UI-agnostic: `! grep -rn "streamlit" src/meal_prep/agent src/meal_prep/plans src/meal_prep/recipes`
- `checks` job is green on the PR: `gh pr checks` reports `checks` pass

#### Manual Verification:

- In the browser: Generate for N = 7 shows the status steps live and a plan within ~30 s
- Plan grid and summary are readable; frozen portions are clearly marked
- With `MEALPILOT_FAKE_LLM=1` and a failing script, the error and Try again work
- N = 1 and N = 3 produce sensible plans

**Implementation Note**: After completing this phase and all automated verification passes, pause here for manual confirmation from the human that the manual testing was successful.

---

## Testing Strategy

### Unit Tests:

- `single_day` rule and its boundaries (one day, same day two slots, N = 1).
- Graph control flow with `FakePlanLLM`: first-draft success, one repair, shape-error repair, give-up after max repairs, problems passed to repair, progress order.
- `AnthropicPlanLLM` request construction and stop-reason handling with a mocked client.
- Streamlit AppTest smoke tests with the fake LLM.

### Integration Tests:

- `DbSource` against the compose Postgres (existing `integration` marker).
- `llm`-marked real-API tests and `plans eval`, run on demand only.

### Manual Testing Steps:

1. `uv run meal-prep plans generate --days 7` and time it.
2. `uv run meal-prep plans eval --runs 3` and copy the table into the PR.
3. Open the Streamlit page, generate for N = 1, 3, 7; watch the status steps.

## Performance Considerations

At most 3 LLM calls per generation. Latency budget ~30 s: `effort: low`, a compact candidate table, and a cached system prompt so repair rounds pay only for new tokens. The eval reports p50/max per N; if the 7-day p50 exceeds ~30 s, `PLAN_MODEL` can be switched without code changes (decision left to the user with the eval numbers).

## Migration Notes

No data migration. The `checks` job switches from `pytest` to `pytest -m "not llm"`. A new repo secret `ANTHROPIC_API_KEY` is needed only for the eval workflow.

## References

- Roadmap item: `context/foundation/roadmap.md` — S-01 generate-multi-day-plan
- PRD: `context/foundation/prd.md` — US-01, FR-002, FR-003, NFR #1, Business Logic
- Tech stack: `context/foundation/tech-stack.md`
- Plan model and checker: `src/meal_prep/plans/models.py`, `src/meal_prep/plans/checks.py`; archived plan `context/archive/2026-12-08-ci-plan-quality-checks/plan.md`
- Recipes: `src/meal_prep/recipes/repository.py`, `src/meal_prep/recipes/catalog.py`; archived plan `context/archive/2026-12-08-recipe-knowledge-base/plan.md`

## Progress

> Convention: `- [ ]` pending, `- [x]` done. Append ` — <commit sha>` when a step lands. Do not rename step titles. See `references/progress-format.md`.

### Phase 1: Generation core with a fake LLM

#### Automated

- [x] 1.1 Unit tests pass: `uv run pytest -m "not integration"` — c606a9d
- [x] 1.2 Type checking passes: `uv run mypy src` — c606a9d
- [x] 1.3 Lint and format pass: `uv run ruff check && uv run ruff format --check` — c606a9d
- [x] 1.4 Example week still valid with the new rule: `uv run meal-prep plans check examples/plans/valid_week.json` — c606a9d
- [x] 1.5 Fake generation runs end to end: `uv run meal-prep plans generate --days 7 --fake` — c606a9d

#### Manual

- [x] 1.6 Work is on branch `generate-multi-day-plan` (not `main`) — c606a9d
- [x] 1.7 Progress lines from `plans generate --fake` read as a sensible sequence of steps — c606a9d

### Phase 2: Claude integration and eval

#### Automated

- [x] 2.1 Unit tests pass: `uv run pytest -m "not integration and not llm"` — 8a3a9f6
- [x] 2.2 Full non-LLM suite passes: `uv run pytest -m "not llm" && uv run mypy src && uv run ruff check && uv run ruff format --check` — 8a3a9f6
- [x] 2.3 CI workflow excludes LLM tests: `grep -q 'not llm' .github/workflows/ci.yml` — 8a3a9f6
- [x] 2.4 Eval workflow is manual-only: `uv run python -c "import yaml,sys; d=yaml.safe_load(open('.github/workflows/eval.yml')); sys.exit(0 if list(d[True].keys())==['workflow_dispatch'] else 1)"` — 8a3a9f6

#### Manual

- [x] 2.5 `uv run meal-prep plans generate --days 7` returns a valid plan in ≤ ~30 s with real credentials — 8a3a9f6
- [x] 2.6 `uv run meal-prep plans eval --runs 3` results recorded in the PR description (pass rate, repairs, p50/max seconds, cost per plan); pass rate after repairs ≥ 90 % across N = 1–7 — 8a3a9f6
- [ ] 2.7 `ANTHROPIC_API_KEY` repo secret added and the eval workflow run once from the Actions tab

### Phase 3: Streamlit page

#### Automated

- [x] 3.1 UI smoke tests pass: `uv run pytest tests/ui` — 0050adb
- [x] 3.2 Full non-LLM suite passes: `uv run pytest -m "not llm" && uv run mypy src && uv run ruff check && uv run ruff format --check` — 0050adb
- [x] 3.3 Core stays UI-agnostic: `! grep -rn "streamlit" src/meal_prep/agent src/meal_prep/plans src/meal_prep/recipes` — 0050adb
- [x] 3.4 `checks` job is green on the PR: `gh pr checks` reports `checks` pass — 0050adb

#### Manual

- [x] 3.5 In the browser: Generate for N = 7 shows the status steps live and a plan within ~30 s — 0050adb
- [x] 3.6 Plan grid and summary are readable; frozen portions are clearly marked
- [x] 3.7 With `MEALPILOT_FAKE_LLM=1` and a failing script, the error and Try again work — 0050adb
- [x] 3.8 N = 1 and N = 3 produce sensible plans — 0050adb
