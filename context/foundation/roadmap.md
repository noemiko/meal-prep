---
project: "MealPilot AI"
version: 1
status: draft
created: 2026-12-08
updated: 2026-12-08
prd_version: 1
main_goal: learn
top_blocker: skills
milestone_id: first-usable-weekly-plan
milestone_seq: 1
milestone_status: open
---

# Roadmap: MealPilot AI

> Derived from `context/foundation/prd.md` (v1) + auto-researched codebase baseline.
> Edit-in-place; archive when superseded.
> Slices below are listed in dependency order. The "At a glance" table is the index.
> "NFR #n" refers to the n-th bullet of the PRD's Non-Functional Requirements: #1 visible progress and full plan within ~30 s, #2 shopping list usable on a phone, #3 per-user usage cap.

## Milestone

**M-1: First usable weekly plan** — Status: open

- **Intent:** A logged-in user enters a number of days and gets a multi-day plan, a summed shopping list and one batch cooking session they can actually use — available as a public demo with capped AI usage.
- **Source materials:** `context/foundation/prd.md` (v1)
- **Done when:** every F-NN and S-NN below is `done`.
- **Scope anchors:** FR-001 – FR-007 (all must-have FRs), US-01; FR-008 (nice-to-have) is parked.

## Vision recap

I have little time for cooking and struggle every week to decide what to cook, find recipes simple enough to make, and turn them into a list of what to buy — so I spend money on ready meals instead of healthy food with vegetables. Existing meal-planning apps don't fix this because their recipes take too long and their plans don't adapt when the week changes.

## North star

**S-01: User enters N days and sees a multi-day plan** — the "north star" is the smallest end-to-end slice whose successful delivery proves the core product idea; it is placed as early as its prerequisites allow because everything else only matters if this works. It exercises the AI plan generation and the domain rule (3 meals a day, ≤ 30-minute recipes, meals covering several days only as long as they stay fresh) first, which also serves the `learn` goal.

## At a glance

| ID   | Change ID                   | Outcome (user can …)                                                        | Prerequisites | PRD refs                                    | Status   |
| ---- | --------------------------- | --------------------------------------------------------------------------- | ------------- | ------------------------------------------- | -------- |
| F-01 | recipe-knowledge-base       | (foundation) a searchable set of simple recipes with cooking time and keeping time is available to plan generation | —             | Business Logic, Success Criteria/Guardrails | done |
| F-02 | ci-plan-quality-checks      | (foundation) every change runs automated tests and plan-quality checks before merge | —             | Success Criteria/Guardrails                 | done |
| S-01 | generate-multi-day-plan     | enter N days and see a plan where meals cover several days                  | F-01, F-02    | US-01, FR-002, FR-003, NFR #1               | done |
| S-02 | summed-shopping-list        | see one shopping list with each ingredient once and quantities summed        | S-01          | US-01, FR-005, NFR #2                       | proposed |
| S-03 | batch-cooking-session       | see one batch cooking session that prepares all meals in the plan           | S-01          | US-01, FR-006                               | proposed |
| S-04 | swap-single-meal            | replace one meal and see the shopping list and cooking steps update         | S-02, S-03    | US-01, FR-004                               | proposed |
| S-05 | login-and-own-plans         | log in and see only their own saved plans                                   | S-01          | FR-001, Access Control                      | proposed |
| S-06 | recipe-history              | see a history of recipes from past plans                                    | S-05          | FR-007                                      | proposed |
| S-07 | public-demo-usage-cap       | open the live demo, log in and generate plans within a capped allowance     | S-05, F-02    | FR-001, FR-002, NFR #3, Access Control      | proposed |

## Streams

Navigation aid — groups items that share a Prerequisites chain. Canonical ordering still lives in the dependency graph below; this table is the proposed reading order across parallel tracks.

| Stream | Theme                 | Chain                                        | Note                                                                 |
| ------ | --------------------- | -------------------------------------------- | -------------------------------------------------------------------- |
| A      | Plan core             | `F-01` → `S-01` → `S-02` / `S-03` → `S-04`   | The AI and domain-rule work you most want to learn; S-02 and S-03 run in parallel. |
| B      | Accounts & history    | `S-05` → `S-06`                              | Joins Stream A at `S-01`; first point where persistence is needed.   |
| C      | Quality & public demo | `F-02` → `S-07`                              | F-02 also gates `S-01`; S-07 joins Stream B at `S-05`.               |

## Baseline

What's already in place in the codebase as of `2026-12-08` (auto-researched + user-confirmed).
Foundations below assume these are present and do NOT re-scaffold them.

- **Frontend:** absent — per tech-stack.md: Streamlit UI; not yet installed.
- **Backend / API:** partial — FastAPI + uvicorn dependencies in `pyproject.toml`; no app code (`src/meal_prep/__init__.py` is a stub).
- **Data:** absent — no database driver, schema or migrations (per tech-stack.md: PostgreSQL).
- **Auth:** absent — no login integration (per tech-stack.md: Streamlit built-in login).
- **Deploy / infra:** absent — no Dockerfile, deploy config or CI workflows (per tech-stack.md: Fly.io + GitHub Actions).
- **Observability:** absent — no logging, tracing or error tracking.

## Foundations

### F-01: Recipe knowledge base

- **Outcome:** (foundation) a searchable set of simple recipes, each with cooking time and how long the cooked meal keeps, is available for plan generation to draw from.
- **Change ID:** recipe-knowledge-base
- **PRD refs:** Business Logic, Success Criteria/Guardrails
- **Unlocks:** S-01 (plans need grounded recipe facts rather than invented cooking/keeping times); reduces the unknown "where do recipes and freshness data come from?"
- **Prerequisites:** —
- **Parallel with:** F-02
- **Blockers:** —
- **Unknowns:**
  - Recipe source — curated public dataset, LLM-generated, or a mix; and its licensing for a public demo. — Owner: user. Block: no.
  - Source of "how long a cooked meal keeps" and "can it be frozen" — dataset field, curated rule table, or model judgement checked by rules. — Owner: user. Block: no.
- **Risk:** Sequenced first because S-01's guardrails are only checkable against trustworthy recipe facts; risk is over-building the corpus — only enough recipes to cover 3 meals × 7 days with variety are needed for this milestone.
- **Status:** done

### F-02: CI with plan-quality checks

- **Outcome:** (foundation) every change runs automated tests and a minimal set of plan-quality checks (recipe time ≤ 30 min, vegetables present, meals not covering more days than they keep) before it can merge.
- **Change ID:** ci-plan-quality-checks
- **PRD refs:** Success Criteria/Guardrails
- **Unlocks:** verification path for S-01's guardrails (later extended by S-02 "list matches recipes" and S-04 "swap keeps list and steps in sync"); S-07 (auto-deploy on merge needs a CI gate).
- **Prerequisites:** —
- **Parallel with:** F-01
- **Blockers:** —
- **Unknowns:** —
- **Risk:** Sequenced before S-01 because AI output can regress silently; risk is building a large eval suite up front — start with the three guardrail checks and grow per slice.
- **Status:** done

## Slices

### S-01: Generate a multi-day plan

- **Outcome:** user can enter the number of days N (1–7), click generate, and see a plan covering breakfast, lunch and dinner where each cooked meal covers several days — only as many as it stays fresh, marked for freezing when needed.
- **Change ID:** generate-multi-day-plan
- **PRD refs:** US-01, FR-002, FR-003, NFR #1
- **Prerequisites:** F-01, F-02
- **Parallel with:** —
- **Blockers:** —
- **Unknowns:**
  - Which AI model provider to use (cost, speed toward the ~30 s target) — Owner: user. Block: no.
- **Risk:** North star placed first; risk is the generation exceeding ~30 s or breaking the freshness rule — F-02 checks catch rule breaks, progress feedback covers the wait.
- **Status:** done

### S-02: Summed shopping list

- **Outcome:** user can see one shopping list for the plan in which each ingredient appears once with its total quantity, readable on a phone in a shop.
- **Change ID:** summed-shopping-list
- **PRD refs:** US-01, FR-005, NFR #2
- **Prerequisites:** S-01
- **Parallel with:** S-03, S-05
- **Blockers:** —
- **Unknowns:**
  - How to merge the same ingredient expressed in different units (e.g. "1 onion" vs "150 g onion") — Owner: user. Block: no.
- **Risk:** Sequenced right after the plan because the list is what makes "shop once" real; risk is unit mismatches producing a list that doesn't match recipes (guardrail).
- **Status:** proposed

### S-03: Batch cooking session

- **Outcome:** user can see one batch cooking session with steps that prepare all meals in the plan.
- **Change ID:** batch-cooking-session
- **PRD refs:** US-01, FR-006
- **Prerequisites:** S-01
- **Parallel with:** S-02, S-05
- **Blockers:** —
- **Unknowns:** —
- **Risk:** Interleaving several recipes into one session is the hardest generation task; sequenced parallel to S-02 so neither blocks the other.
- **Status:** proposed

### S-04: Swap a single meal

- **Outcome:** user can replace one meal in the plan and see the shopping list and batch cooking steps update to match.
- **Change ID:** swap-single-meal
- **PRD refs:** US-01, FR-004
- **Prerequisites:** S-02, S-03
- **Parallel with:** S-05, S-06
- **Blockers:** —
- **Unknowns:** —
- **Risk:** Depends on both list and steps existing; risk is partial updates leaving them out of sync — extend F-02's checks to cover this.
- **Status:** proposed

### S-05: Log in and see own plans

- **Outcome:** user can log in and see only their own saved plans; another user never sees them.
- **Change ID:** login-and-own-plans
- **PRD refs:** FR-001, Access Control
- **Prerequisites:** S-01
- **Parallel with:** S-02, S-03, S-04
- **Blockers:** —
- **Unknowns:**
  - Which login provider(s) to offer (PRD Open Question 1). — Owner: user. Block: no.
  - What an unauthenticated visitor sees (PRD Open Question 2). — Owner: user. Block: no.
- **Risk:** Deferred behind the north star so AI learning starts first; this is where persistence first appears — risk is per-user data separation gaps.
- **Status:** proposed

### S-06: Recipe history

- **Outcome:** user can see a history of recipes from their past plans.
- **Change ID:** recipe-history
- **PRD refs:** FR-007
- **Prerequisites:** S-05
- **Parallel with:** S-04, S-07
- **Blockers:** —
- **Unknowns:** —
- **Risk:** Needs per-user saved plans from S-05; low risk, view-only.
- **Status:** proposed

### S-07: Public demo with usage cap

- **Outcome:** user can open the live demo, log in, and generate plans within a capped allowance so a public visitor cannot run up unbounded AI cost.
- **Change ID:** public-demo-usage-cap
- **PRD refs:** FR-001, FR-002, NFR #3, Access Control
- **Prerequisites:** S-05, F-02
- **Parallel with:** S-06
- **Blockers:** —
- **Unknowns:**
  - What the per-user cap is and what the user sees when they reach it. — Owner: user. Block: no.
- **Risk:** Sequenced after login because the cap is per user; risk is first-time deployment friction (skills blocker) — keep the deploy to one service plus database.
- **Status:** proposed

## Backlog Handoff

| Roadmap ID | Change ID               | Suggested issue title                                         | Ready for `/10x-plan` | Notes                                      |
| ---------- | ----------------------- | ------------------------------------------------------------- | --------------------- | ------------------------------------------ |
| F-01       | recipe-knowledge-base   | Recipe knowledge base with cooking and keeping times          | yes                   | Run `/10x-plan recipe-knowledge-base`      |
| F-02       | ci-plan-quality-checks  | CI pipeline with plan-quality checks                          | yes                   | Run `/10x-plan ci-plan-quality-checks`     |
| S-01       | generate-multi-day-plan | Generate an N-day plan with multi-day meals (north star)      | no                    | After F-01, F-02                           |
| S-02       | summed-shopping-list    | Shopping list with summed quantities, mobile-readable         | no                    | After S-01                                 |
| S-03       | batch-cooking-session   | One batch cooking session for the whole plan                  | no                    | After S-01                                 |
| S-04       | swap-single-meal        | Swap one meal; list and steps update                          | no                    | After S-02, S-03                           |
| S-05       | login-and-own-plans     | Login with per-user saved plans                               | no                    | After S-01                                 |
| S-06       | recipe-history          | Recipe history from past plans                                | no                    | After S-05                                 |
| S-07       | public-demo-usage-cap   | Public demo deploy with per-user usage cap                    | no                    | After S-05, F-02                           |

## Open Roadmap Questions

1. **Which login method?** (email+password / OAuth / passwordless) — Owner: user. Block: S-05 (not blocking planning).
2. **What does an unauthenticated visitor see?** (landing page only / read-only demo) — Owner: user. Block: S-05, S-07 (not blocking planning).
3. **Expected request rate and data volume?** Only "users: small" is known. — Owner: user. Block: roadmap-wide (not blocking planning).
4. **Does the MVP address the "plans don't adapt when the week changes" insight?** Only single-meal swap (S-04) covers it in this milestone. — Owner: user. Block: roadmap-wide (not blocking planning).
5. **Where does tracing of AI generation runs (observability) land** — inside S-01 or extended into F-02? Lifted from shape-notes' technical-roadmap notes ("observability"). — Owner: user. Block: none.

## Parked

- **Per-cooking-day steps (FR-008)** — Why parked: nice-to-have, split out of FR-006 during shaping.
- **Preferences, diets, allergies** — Why parked: PRD §Non-Goals.
- **Pantry / fridge inventory** — Why parked: PRD §Non-Goals.
- **Native mobile app** — Why parked: PRD §Non-Goals (mobile-friendly web only).
- **Persistent user preferences** — Why parked: PRD §Non-Goals, deferred to a later layer.
- **Adaptive meal replanning** — Why parked: PRD §Non-Goals, deferred to a later layer.
- **External nutritional database** — Why parked: PRD §Non-Goals, deferred to a later layer.
- **Grocery optimization** — Why parked: PRD §Non-Goals, deferred to a later layer.

## Milestone History

## Done

- **F-01: (foundation) a searchable set of simple recipes, each with cooking time and how long the cooked meal keeps, is available for plan generation to draw from.** — Archived 2026-12-08 → `context/archive/2026-12-08-recipe-knowledge-base/`. Lesson: —.
- **F-02: (foundation) every change runs automated tests and a minimal set of plan-quality checks (recipe time ≤ 30 min, vegetables present, meals not covering more days than they keep) before it can merge.** — Archived 2026-12-08 → `context/archive/2026-12-08-ci-plan-quality-checks/`. Lesson: —.
- **S-01: user can enter the number of days N (1–7), click generate, and see a plan covering breakfast, lunch and dinner where each cooked meal covers several days — only as many as it stays fresh, marked for freezing when needed.** — Archived 2026-12-08 → `context/archive/2026-12-08-generate-multi-day-plan/`. Lesson: —.
