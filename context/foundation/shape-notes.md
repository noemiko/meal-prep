---
project: "MealPilot AI"
context_type: greenfield
created: 2026-12-08
updated: 2026-12-08
product_type: web-app
target_scale:
  users: small
timeline_budget:
  mvp_weeks: 3
  hard_deadline: null
  after_hours_only: true
checkpoint:
  current_phase: 8
  phases_completed: [1, 2, 3, 4, 5, 6, 7]
  gray_areas_resolved:
    - topic: "pain category"
      decision: "decision paralysis + workflow friction + missing capability"
    - topic: "insight"
      decision: "existing apps' recipes are too time-consuming; plans don't adapt when the week changes"
    - topic: "primary persona scope"
      decision: "just me — single named user"
    - topic: "access model"
      decision: "login; flat user model; per-user data separation"
    - topic: "MVP scope"
      decision: "scope down — MVP is the 5-step flow only, ~3 weeks; advanced CV features are later layers"
    - topic: "preferences in MVP"
      decision: "none — generation takes no user preferences"
    - topic: "meals per day"
      decision: "breakfast + lunch + dinner"
    - topic: "range of N"
      decision: "1–7 days"
    - topic: "freshness handling"
      decision: "freezing allowed when a cooked meal won't keep until its day"
    - topic: "simple/quick ceiling"
      decision: "≤ 30 min per recipe"
    - topic: "product framing"
      decision: "web app; just me or a handful of users; no hard deadline; after-hours"
  frs_drafted: 8
  quality_check_status: accepted
---

# Shape notes — MealPilot AI

## Seed idea (verbatim)

> I want to create app to learn and show in CV than I understand how to create modern app with AI. I see a lot of RAG, LangChain requirments that is why I want to learn all of it and create something usefull.
>
> **MealPilot AI — Agentic Meal Planning & Grocery Optimization Platform**
>
> *Python, LangChain, LangGraph, LangChain, RAG, FastAPI, Next.js, PostgreSQL, OR-Tools, Docker*
>
> - Developed a publicly accessible agentic AI platform for personalized meal planning and grocery optimization.
> - Designed stateful multi-agent workflows using LangGraph with conditional routing, parallel execution, persistence and human-in-the-loop interactions.
> - Implemented RAG pipelines integrating recipe knowledge and external nutritional databases.
> - Developed adaptive meal replanning and persistent user preferences.
> - Implemented automated LLM evaluations, observability, testing and CI/CD pipelines.
>
> **Live Demo | GitHub | Architecture Documentation**

## Vision & Problem Statement

I have little time for cooking and struggle every week to plan meals for myself: deciding what to cook, finding recipes simple enough to make, and turning them into a list of what to buy. Because of that friction I end up spending money on ready meals instead of healthy food with vegetables.

Insight: existing meal-planning apps don't fix this for me because their recipes are too time-consuming for my week, and their plans don't adapt when the week changes — once the plan breaks, I fall back to ready meals.

## User & Persona

**Primary persona — me (single named user).** Someone with little time for cooking, cooking for themselves. Reaches for the product once a week when deciding what to cook and what to buy. Wants simple recipes and a shopping list; wants to eat more healthily (vegetables) and spend less on ready meals.

## MVP flow

1. Log in.
2. Click "Generate meals for a week".
3. Get a plan where meals cover several days — I don't need to cook every day.
4. Get a shopping list.
5. Get cooking steps — either one session that prepares meals for the entire week, or simple steps for each day on which meals are cooked.

No user preferences are collected in the MVP.

## Success Criteria

### Primary
- I log in, click generate, and receive a multi-day meal plan, a shopping list, and cooking steps that I actually use to cook for a week instead of buying ready meals.

### Secondary
- The plan covers the week with fewer cooking sessions (~2–3) rather than cooking every day.

### Guardrails
- Recipes stay simple and quick — no recipe exceeds 30 minutes.
- Meals include vegetables.
- The shopping list matches the recipes — no missing or phantom ingredients.

## Functional Requirements

### Access
- FR-001: User can log in. Priority: must-have
  > Socrates: Counter-argument considered: "building auth eats days of a 3-week MVP." Resolution: kept; auth should not be custom-built (forwarded to tech-stack step).

### Plan generation
- FR-002: User can generate a meal plan by entering the number of days to cover and clicking generate. Priority: must-have
  > Socrates: Counter-argument considered: "one click with zero input can't know how many days to cover." Resolution: revised; user enters number of days to cover before generating.
- FR-003: User can see a plan in which each cooked meal covers several days — but only as many days as the meal stays fresh. Priority: must-have
  > Socrates: Counter-argument considered: "some dishes don't keep 4–5 days in the fridge." Resolution: revised; multi-day coverage is bounded by how long a meal keeps.
- FR-004: User can replace a single meal in the plan; the shopping list and cooking steps update to match. Priority: must-have
  > Socrates: Counter-argument considered: "swapping one meal leaves the shopping list and steps out of sync, violating the guardrail." Resolution: revised; swap updates list and steps.

### Shopping & cooking
- FR-005: User can see a shopping list for the plan in which each ingredient appears once with its total quantity summed across recipes. Priority: must-have
  > Socrates: Counter-argument considered: "the same ingredient in 3 recipes listed 3 times makes the list useless in the shop." Resolution: revised; quantities summed per ingredient.
- FR-006: User can see cooking steps as one batch session that prepares meals for the whole plan. Priority: must-have
  > Socrates: Counter-argument considered: "supporting two step modes is double work in a 3-week MVP." Resolution: split; batch session is must-have, per-day steps demoted to FR-008 nice-to-have.
- FR-008: User can switch cooking steps to simple per-cooking-day steps. Priority: nice-to-have
  > Socrates: Split out of FR-006 during challenge round (see FR-006).

### History
- FR-007: User can see a history of recipes from past plans. Priority: must-have
  > Socrates: Counter-arguments offered ("not in the 5-step flow", "history should feed the plan"). Resolution: stands as written — view-only history, must-have.

## User Stories

### US-01: Generate a week of meals I'll actually cook

- **Given** a logged-in user
- **When** they enter how many days to cover and click "Generate"
- **Then** they see a plan where each meal covers several days, a shopping list for it, and batch-session cooking steps

#### Acceptance Criteria
- Each meal covers no more days than it stays fresh.
- Each ingredient appears once on the shopping list with its total quantity.
- Replacing a single meal updates the shopping list and cooking steps to match.

## Business Logic

Given N days, the app picks meals for whole days with simple ideas to eat and easy to prepare, so the user is able to just go buy groceries once a week and be ready for the whole N days.

Inputs: the number of days N (1–7). The plan covers breakfast, lunch and dinner for each of the N days. Each recipe is simple and takes no more than 30 minutes; meals include vegetables.

Output: a plan in which cooked meals cover several days, one shopping list (each ingredient once, quantities summed) bought in a single trip, and one batch cooking session that prepares the meals. Because everything is bought and cooked up front, each meal must still be good on the day it is eaten: a meal covers only as many days as it stays fresh, and a cooked meal may be marked for freezing when it would not otherwise keep until its day.

The user encounters the rule when they enter N and click generate, and again when they swap a single meal — the shopping list and batch-session steps are recalculated to stay consistent with the plan.

## Non-Functional Requirements

- After clicking generate, the user sees continuous visible progress and receives the full plan within ~30 s.
- The shopping list is readable and usable on a mobile phone screen while in a shop.
- A public visitor cannot run up unbounded AI usage cost; usage per user is capped.

## Access Control

- Login required (method — email / OAuth / passwordless — not yet decided; see Open Questions).
- Flat user model: every user is equal; no admin role in MVP.
- Each user sees only their own data (meal plans, shopping lists, cooking steps).
- Rationale: primary persona is me, but the app is meant to be publicly accessible as a demo, so visitors need their own separated data.

## Non-Goals

- No preferences, diets or allergies — the plan does not account for dislikes, diets or allergies in the MVP (generation takes only N).
- No pantry / fridge inventory — the app does not track what the user already has at home.
- No native mobile app — mobile-friendly web only.

## Open Questions

1. **Which login method?** (email+password / OAuth / passwordless) — Owner: user. Resolve during tech-stack selection.
2. **What does an unauthenticated visitor see?** (landing page only / read-only demo) — Owner: user.

## Quality cross-check

Run 2026-12-08 — all elements present (Access Control, Business Logic, project artifacts, timeline-cost ack, Non-Goals; preserved behavior n/a for greenfield). Status: accepted.

## Later layers (post-MVP, from CV draft)

Captured so they're not lost; explicitly out of MVP scope.
- Persistent user preferences.
- Adaptive meal replanning when the week changes.
- External nutritional database integration.
- Grocery optimization.

## Forward: tech-stack

Informational — not part of the PRD. Picked up by the tech-stack selection step.

- User-stated learning targets / preferred stack: Python, LangChain, LangGraph, RAG, FastAPI, Next.js, PostgreSQL, OR-Tools, Docker.
- Auth should not be custom-built — use an existing auth provider/library (from FR-001 challenge).
- Motivation: portfolio / CV project demonstrating modern AI app engineering (agents, RAG, evals, observability, CI/CD).

## Forward: technical-roadmap

Informational — not part of the PRD.

- User wants: automated LLM evaluations, observability, testing, CI/CD pipelines; public live demo + GitHub + architecture docs.
