---
project: "MealPilot AI"
version: 1
status: draft
created: 2026-12-08
context_type: greenfield
product_type: web-app
target_scale:
  users: small
  qps: "# TODO: qps — see Open Questions"
  data_volume: "# TODO: data_volume — see Open Questions"
timeline_budget:
  mvp_weeks: 3
  hard_deadline: null
  after_hours_only: true
---

# MealPilot AI — Product Requirements

## Vision & Problem Statement

I have little time for cooking and struggle every week to plan meals for myself: deciding what to cook, finding recipes simple enough to make, and turning them into a list of what to buy. Because of that friction I end up spending money on ready meals instead of healthy food with vegetables.

Insight: existing meal-planning apps don't fix this for me because their recipes are too time-consuming for my week, and their plans don't adapt when the week changes — once the plan breaks, I fall back to ready meals.

## User & Persona

**Primary persona — me (single named user).** Someone with little time for cooking, cooking for themselves. Reaches for the product once a week when deciding what to cook and what to buy. Wants simple recipes and a shopping list; wants to eat more healthily (vegetables) and spend less on ready meals.

## Success Criteria

### Primary
- I log in, click generate, and receive a multi-day meal plan, a shopping list, and cooking steps that I actually use to cook for a week instead of buying ready meals.

### Secondary
- The plan covers the week with fewer cooking sessions (~2–3) rather than cooking every day.

### Guardrails
- Recipes stay simple and quick — no recipe exceeds 30 minutes.
- Meals include vegetables.
- The shopping list matches the recipes — no missing or phantom ingredients.

## User Stories

### US-01: Generate a week of meals I'll actually cook

- **Given** a logged-in user
- **When** they enter how many days to cover and click "Generate"
- **Then** they see a plan where each meal covers several days, a shopping list for it, and batch-session cooking steps

#### Acceptance Criteria
- Each meal covers no more days than it stays fresh.
- Each ingredient appears once on the shopping list with its total quantity.
- Replacing a single meal updates the shopping list and cooking steps to match.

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

## Non-Functional Requirements

- After clicking generate, the user sees continuous visible progress and receives the full plan within ~30 s.
- The shopping list is readable and usable on a mobile phone screen while in a shop.
- A public visitor cannot run up unbounded AI usage cost; usage per user is capped.

## Business Logic

Given N days, the app picks meals for whole days with simple ideas to eat and easy to prepare, so the user is able to just go buy groceries once a week and be ready for the whole N days.

Inputs: the number of days N (1–7). The plan covers breakfast, lunch and dinner for each of the N days. Each recipe is simple and takes no more than 30 minutes; meals include vegetables.

Output: a plan in which cooked meals cover several days, one shopping list (each ingredient once, quantities summed) bought in a single trip, and one batch cooking session that prepares the meals. Because everything is bought and cooked up front, each meal must still be good on the day it is eaten: a meal covers only as many days as it stays fresh, and a cooked meal may be marked for freezing when it would not otherwise keep until its day.

The user encounters the rule when they enter N and click generate, and again when they swap a single meal — the shopping list and batch-session steps are recalculated to stay consistent with the plan.

## Access Control

- Login required (method — email / OAuth / passwordless — not yet decided; see Open Questions).
- Flat user model: every user is equal; no admin role in MVP.
- Each user sees only their own data (meal plans, shopping lists, cooking steps).
- Rationale: primary persona is me, but the app is meant to be publicly accessible as a demo, so visitors need their own separated data.
- # TODO: what an unauthenticated visitor sees — see Open Questions

## Non-Goals

- No preferences, diets or allergies — the plan does not account for dislikes, diets or allergies in the MVP (generation takes only N).
- No pantry / fridge inventory — the app does not track what the user already has at home.
- No native mobile app — mobile-friendly web only.
- No persistent user preferences in MVP — deferred to a later layer (MVP scoped down to the core flow).
- No adaptive meal replanning when the week changes in MVP — deferred to a later layer; in MVP the user swaps single meals (FR-004) or regenerates.
- No external nutritional database integration in MVP — deferred to a later layer.
- No grocery optimization in MVP — deferred to a later layer.

## Open Questions

1. **Which login method?** (email+password / OAuth / passwordless) — Owner: user. Resolve during tech-stack selection.
2. **What does an unauthenticated visitor see?** (landing page only / read-only demo) — Owner: user.
3. **Expected request rate (`target_scale.qps`) and data volume (`target_scale.data_volume`)?** Not captured during shaping; only `users: small` is known. — Owner: user. Block: no.
4. **Does the MVP address the "plans don't adapt when the week changes" insight?** The Vision names it as a reason existing apps fail, but adaptive replanning is deferred to a later layer; in MVP only single-meal swap (FR-004) covers it. Confirm this is acceptable for the first version or narrow the insight. — Owner: user. Block: no.
