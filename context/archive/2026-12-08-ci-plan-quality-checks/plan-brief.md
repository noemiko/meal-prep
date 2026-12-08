# CI with Plan-Quality Checks — Plan Brief

> Full plan: `context/changes/ci-plan-quality-checks/plan.md`

## What & Why

Roadmap foundation F-02: a typed meal-plan model with a checker for the PRD's three guardrails — recipes take ≤ 30 minutes, meals include vegetables, a meal never covers more days than it keeps — plus a GitHub Actions gate that every change must pass before it can merge into `main`. It comes before S-01 (plan generation) because AI output can regress silently; with the checker in place, S-01's LLM plans are verified from day one.

## Starting Point

F-01 delivered ~30 recipes with `active_minutes`, `meal_slots`, `fridge_days`, `freezable` and `has_vegetables`, loadable from YAML or Postgres, with unit and integration tests. There is no plan model yet, no `.github/` folder, and every commit has gone straight to `main`. Integration tests skip when the database or embedding model is unavailable, which would make CI pass without running them.

## Desired End State

`meal-prep plans check plan.json` lists every guardrail violation in a plan, or prints OK. Every pull request runs one `checks` job — lint, format, types, recipe validation, an example 7-day plan check and the full test suite against a real Postgres — and a skipped service test fails the job. `main` is protected: changes land only through a PR with `checks` green, admins included.

## Key Decisions Made

| Decision | Choice | Why (1 sentence) |
| --- | --- | --- |
| What the checks run against | Minimal typed `MealPlan` model defined now | S-01 gets a fixed, already-checked target shape instead of untyped JSON or no coverage check at all. |
| Merge enforcement | Branch protection: PR + green `checks`, admins included | Makes "before it can merge" a guarantee; fits the 10x PR tooling. |
| Vegetables rule | Every lunch and every dinner; breakfast exempt | Matches the F-01 corpus test and keeps half the breakfasts usable. |
| Cooking day | Batch cooking on day 0; a meal on day d is d days old | Conservative and realistic for "cooked up front"; a 3-day recipe is fine on day 3, not on day 4 unless frozen. |
| Frozen portions | Valid on any day if the recipe is freezable, else a violation | Plans are ≤ 7 days, well inside freezer life. |
| Unknown recipe | Reported alone, no further rules on that meal | Other rules need the recipe's data. |
| Skipped tests in CI | `CI_STRICT=1` turns DB/model skips into failures | Prevents a green build that ran no integration tests. |
| Plan shape errors | Rejected by the model (missing/duplicate slot, day beyond N) | The checker can then assume a complete grid. |

## Scope

**In scope:**
- `meal_prep.plans`: `MealPlan`, `PlannedMeal`, `check_plan`, six violation codes (`unknown_recipe`, `wrong_slot`, `too_slow`, `no_vegetables`, `not_fresh`, `not_freezable`)
- `meal-prep plans check` CLI, fixture plans, an example valid week from the real corpus
- `.github/workflows/ci.yml` with a pgvector service and fastembed cache; strict mode for service tests
- Branch protection on `main` via `gh api`; README sections and CI badge

**Out of scope:**
- Plan generation, LLM calls, LLM evals (S-01 and later)
- Shopping-list and swap consistency checks (S-02, S-04)
- Deploy workflow (S-07); configurable cooking day; breakfast vegetables; admin bypass

## Architecture / Approach

`check_plan(plan, recipes)` takes a slug → `ResolvedRecipe` mapping, so the same function works with the YAML catalog (CLI, tests, CI) and with database lookups (S-01). The model validates the plan's shape; the checker applies the recipe-dependent rules and returns all violations ordered by day and slot. CI is one job so it can be a single required status check.

## Phases at a Glance

| Phase | What it delivers | Key risk |
| --- | --- | --- |
| 1. Plan model and guardrail checker | `meal_prep.plans`, CLI, fixtures, valid example week, unit tests | The real corpus may not fill a valid 7-day week without many frozen portions |
| 2. CI workflow and merge gate | `ci.yml`, strict mode, README, branch protection | First CI run surfaces environment gaps (fastembed cache path, service health timing) |

**Prerequisites:** push local `main` to `origin` and work on branch `ci-plan-quality-checks`; `gh` authenticated with admin rights on `noemiko/meal-prep`.
**Estimated effort:** ~2 sessions across 2 phases.

## Open Risks & Assumptions

- Assumes fastembed honours `FASTEMBED_CACHE_PATH`; if not, an `EMBEDDING_CACHE_DIR` setting is added (planned fallback).
- The required status check can only be selected after `checks` has run once, so the first PR merges after protection is enabled.
- After this change, direct pushes to `main` stop working for everyone, including you.

## Success Criteria (Summary)

- A plan with a 3-day recipe eaten unfrozen on day 4, or a lunch without vegetables, is reported with a clear message.
- A PR that breaks a guardrail or a test shows `checks` red and cannot be merged.
- CI runs the integration and real-model tests rather than skipping them.
