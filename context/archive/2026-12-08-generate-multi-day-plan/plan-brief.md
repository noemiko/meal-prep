# Generate a Multi-Day Plan — Plan Brief

> Full plan: `context/changes/generate-multi-day-plan/plan.md`

## What & Why

Roadmap slice S-01, the north star: the user picks how many days to cover (1–7), clicks Generate, watches live progress and gets a breakfast/lunch/dinner plan where each cooked recipe covers several days — only as long as it stays fresh, with frozen portions marked. It proves the core product idea and is the first real AI work in the project (LangGraph agent + Claude + evals).

## Starting Point

F-01 gives ~30 recipes with cooking time, how long they keep and vegetable flags (YAML catalog and Postgres search). F-02 gives a typed `MealPlan`, `check_plan` with six guardrail codes, and a protected `main` with a required `checks` CI job. There is no LLM integration, no LangGraph, no UI yet.

## Desired End State

A Streamlit page where Generate shows live steps (finding recipes → drafting → checking → fixing issues) and then a day × meal grid with ❄ on frozen portions and a cooking summary — within ~30 s, and never an invalid plan. The same agent runs from the CLI (`plans generate`), and a real-model eval (`plans eval`) reports pass rate, repairs, latency and cost on demand.

## Key Decisions Made

| Decision | Choice | Why (1 sentence) |
| --- | --- | --- |
| Model | `claude-opus-5-5`, `effort: low`, refusal fallback on; configurable via `PLAN_MODEL` | Most capable current model means fewer repair rounds; low effort keeps latency down; switchable after eval numbers. |
| Agent shape | LangGraph: load candidates → LLM draft (structured output) → `check_plan` → repair ≤ 2 rounds | Bounded calls fit 30 s, each node is a progress step, and the checker stays the single judge. |
| "Covers several days" | New `single_day` rule: for N ≥ 2 every recipe appears on ≥ 2 distinct days | Turns the PRD phrase into a checkable guardrail the repair loop can fix. |
| Repair still failing | Show an error with Try again; never show an invalid plan | Guardrails stay strict; the eval measures how often it happens. |
| LLM testing | Scripted fake LLM in the required `checks` job; real eval via CLI and a manual `workflow_dispatch` | PRs stay free and deterministic while real quality and latency are still measured. |
| UI | Streamlit page with `st.status` steps, plan grid, summary, retry; no login or saving | Delivers "click generate and see" plus NFR #1's visible progress. |
| Recipe source | `RecipeSource` protocol: DB (`search_recipes`) for the app, YAML catalog for tests/eval/CI | Same agent code path everywhere; CI and eval need no database or embeddings. |
| SDK | Official `anthropic` SDK called from LangGraph nodes, structured output into a validator-free `PlanDraft` | Forced tool use is rejected on Opus 5.5; shape errors become repairable messages. |

## Scope

**In scope:**
- `single_day` rule in `check_plan`; `meal_prep.agent` (sources, LLM protocol + fake + Anthropic, graph, result, progress events)
- CLI `plans generate` and `plans eval`; `eval.yml` manual workflow; `llm` test marker
- Streamlit page with AppTest smoke tests; README "Run the app"

**Out of scope:**
- Login, saving, history (S-05/S-06); shopping list and quantity scaling (S-02); cooking steps (S-03); swap (S-04); usage cap and deploy (S-07)
- Preferences, tool-calling agent, deterministic patching, showing invalid plans, token streaming

## Architecture / Approach

`generate_plan(days, source, llm)` runs a LangGraph `StateGraph`. `load_candidates` asks the `RecipeSource` for recipes per slot; `draft` asks the `PlanLLM` for a `PlanDraft`; `check` builds `MealPlan` (shape errors) and runs `check_plan` (violations); problems route to `repair` (previous draft + exact messages) up to twice, then `done` or `failed`. Each node emits a `ProgressEvent` the CLI prints and Streamlit shows in `st.status`. The system prompt (rules + candidate table) is cached so repair rounds are cheap.

## Phases at a Glance

| Phase | What it delivers | Key risk |
| --- | --- | --- |
| 1. Generation core with a fake LLM | `single_day` rule, sources, LLM protocol + fake, graph, `plans generate --fake`, tests | LangGraph learning curve; repair/give-up logic subtle |
| 2. Claude integration and eval | `AnthropicPlanLLM`, settings, `plans eval`, `eval.yml` | 7-day plans exceeding ~30 s or needing many repairs |
| 3. Streamlit page | Page with live status, grid, summary, retry; AppTest smoke tests | Streamlit rerun model vs. long-running generation |

**Prerequisites:** F-01 and F-02 merged (done); branch `generate-multi-day-plan`; Claude credentials (`ant auth login` or `ANTHROPIC_API_KEY`) from Phase 2; repo secret `ANTHROPIC_API_KEY` for the eval workflow.
**Estimated effort:** ~3 sessions across 3 phases.

## Open Risks & Assumptions

- Latency of Opus 5.5 at low effort for a 21-meal structured output is unmeasured; the eval decides whether to switch `PLAN_MODEL`.
- The `single_day` rule removes 0-day recipes (e.g. the yogurt bowl) from plans with N ≥ 2; the corpus still has enough multi-day breakfasts (verified against the example week).
- Combining structured output with the beta refusal fallback depends on the installed SDK; the plan names a fallback path (create + validate JSON).
- Real-model regressions are only caught when someone runs the eval.

## Success Criteria (Summary)

- For N = 7 the page shows live steps and a valid plan within ~30 s.
- Eval pass rate after repairs ≥ 90 % across N = 1–7, with cost per plan known.
- `checks` stays green and free of API calls; no shown plan ever breaks a guardrail.
