"""Streamlit page: pick N days, generate a plan, watch the steps, see the plan or retry.

Run with ``uv run streamlit run src/meal_prep/ui/app.py``. The model and the recipe
source come from :func:`plan_inputs`, driven by environment variables:

- ``MEALPILOT_FAKE_LLM=1`` — no API calls: a canned valid draft from the YAML catalog;
- ``MEALPILOT_FAKE_LLM=fail`` — no API calls: drafts that never pass, to see the retry state;
- otherwise Claude (``PLAN_MODEL`` / ``PLAN_EFFORT`` from settings) drafts from the
  database recipes, or from the YAML catalog in ``MEALPILOT_DATA_DIR`` when it is set.

Fake modes read the catalog in ``MEALPILOT_DATA_DIR`` (default ``data/recipes``).
Streamlit runs this file as ``__main__``, so the page is rendered at import.
"""

import os
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import streamlit as st
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from meal_prep.agent import (
    CatalogSource,
    DbSource,
    FakePlanLLM,
    GenerationResult,
    PlanDraft,
    PlanLLM,
    ProgressEvent,
    RecipeSource,
    candidates_by_slot,
    canned_draft,
    generate_plan,
)
from meal_prep.agent.anthropic_llm import from_settings
from meal_prep.config import get_settings
from meal_prep.plans import MAX_PLAN_DAYS, MealPlan
from meal_prep.recipes import DEFAULT_DATA_DIR, CatalogError, MealSlot
from meal_prep.recipes.db import make_engine

FAKE_LLM_ENV = "MEALPILOT_FAKE_LLM"
DATA_DIR_ENV = "MEALPILOT_DATA_DIR"
FROZEN_MARK = "❄"


@dataclass(frozen=True)
class Outcome:
    """A finished generation and the recipe names needed to show it."""

    days: int
    result: GenerationResult
    names: dict[str, str]


@contextmanager
def plan_inputs(days: int) -> Iterator[tuple[RecipeSource, PlanLLM]]:
    """The recipe source and model for one generation (see the module docstring).

    Raises ``CatalogError``, ``OperationalError`` or ``ValueError`` when they cannot be built.
    """
    settings = get_settings()
    fake = os.environ.get(FAKE_LLM_ENV, "")
    data_dir = os.environ.get(DATA_DIR_ENV)
    if fake:
        source = CatalogSource(Path(data_dir) if data_dir else DEFAULT_DATA_DIR)
        if fake == "fail":
            # An empty draft has every meal missing: never valid, every round.
            script = [PlanDraft(meals=[])] * (settings.PLAN_MAX_REPAIRS + 1)
        else:
            script = [canned_draft(days, candidates_by_slot(source))]
        yield source, FakePlanLLM(script)
    elif data_dir:
        yield CatalogSource(Path(data_dir)), from_settings(settings)
    else:
        with Session(make_engine()) as session:
            yield DbSource(session), from_settings(settings)


def progress_label(event: ProgressEvent) -> str:
    match event.step:
        case "finding_recipes":
            return "Finding recipes"
        case "drafting":
            return "Drafting plan"
        case "checking":
            return "Checking rules"
        case "repairing":
            issues = "issue" if event.problem_count == 1 else "issues"
            return f"Fixing {event.problem_count} {issues} (round {event.round})"
        case "done":
            return "Plan ready"
        case "failed":
            return "Couldn't build a valid plan"


def plan_rows(plan: MealPlan, names: dict[str, str]) -> list[dict[str, str]]:
    """One row per day, a column per meal slot; frozen portions marked with ❄."""
    cells = {
        (meal.day, meal.slot): names.get(meal.recipe_slug, meal.recipe_slug)
        + (f" {FROZEN_MARK}" if meal.frozen else "")
        for meal in plan.meals
    }
    return [
        {"Day": str(day), **{slot.capitalize(): cells[day, slot] for slot in MealSlot}}
        for day in range(1, plan.days + 1)
    ]


def summary_rows(plan: MealPlan, names: dict[str, str]) -> list[dict[str, str | int]]:
    """Per recipe, in order of first use: portions to cook and how many of them to freeze."""
    counts: dict[str, dict[str, int]] = {}
    slot_order = list(MealSlot)
    # dicts keep insertion order: walking meals by (day, slot) gives first-use order.
    for meal in sorted(plan.meals, key=lambda m: (m.day, slot_order.index(m.slot))):
        counts.setdefault(meal.recipe_slug, {"cook": 0, "freeze": 0})
        counts[meal.recipe_slug]["cook"] += 1
        if meal.frozen:
            counts[meal.recipe_slug]["freeze"] += 1
    return [
        {
            "Recipe": names.get(slug, slug),
            "Cook portions": data["cook"],
            "Freeze portions": data["freeze"],
        }
        for slug, data in counts.items()
    ]


def _generate(days: int) -> Outcome | None:
    """Run one generation inside a live status box; None when it could not start."""
    with st.status("Generating plan…", expanded=True) as status:

        def on_progress(event: ProgressEvent) -> None:
            label = progress_label(event)
            status.update(label=label)
            if event.step not in ("done", "failed"):
                st.write(label)

        try:
            with plan_inputs(days) as (source, llm):
                result = generate_plan(
                    days,
                    source,
                    llm,
                    max_repairs=get_settings().PLAN_MAX_REPAIRS,
                    on_progress=on_progress,
                )
                names = {
                    r.slug: r.name for slot in candidates_by_slot(source).values() for r in slot
                }
        except CatalogError as exc:
            status.update(label="Recipe catalog is invalid", state="error")
            st.error("\n".join(exc.errors))
            return None
        except OperationalError as exc:
            status.update(label="Database unreachable", state="error")
            st.error(f"{exc.orig or exc}\n\nIs the database running? `docker compose up -d db`")
            return None
        except ValueError as exc:
            status.update(label="Cannot build a plan", state="error")
            st.error(str(exc))
            return None
        ok = result.plan is not None
        status.update(
            label=f"{progress_label(ProgressEvent('done' if ok else 'failed'))} "
            f"({result.seconds:.1f} s)",
            state="complete" if ok else "error",
            expanded=not ok,
        )
    return Outcome(days, result, names)


def _request_retry() -> None:
    st.session_state["retry"] = True


def _show(outcome: Outcome) -> None:
    plan = outcome.result.plan
    if plan is None:
        st.error("Couldn't build a valid plan")
        with st.expander("What was still wrong"):
            for problem in outcome.result.problems:
                st.markdown(f"- {problem}")
        st.button("Try again", on_click=_request_retry)
        return
    st.subheader(f"Your {plan.days}-day plan")
    st.table(plan_rows(plan, outcome.names))
    st.caption(f"{FROZEN_MARK} = frozen portion: freeze it on cooking day, thaw it for this meal.")
    st.subheader("Cooking summary")
    st.table(summary_rows(plan, outcome.names))


def main() -> None:
    st.set_page_config(page_title="MealPilot", page_icon="🥗")
    st.title("MealPilot")
    st.write("Plan several days of breakfasts, lunches and dinners from one cooking session.")
    days = int(
        st.number_input("Days", min_value=1, max_value=MAX_PLAN_DAYS, value=MAX_PLAN_DAYS, step=1)
    )
    generate = st.button("Generate", type="primary")
    retry = st.session_state.pop("retry", False)
    if generate or retry:
        st.session_state["outcome"] = _generate(days)
    # Not isinstance: every rerun re-executes this file and redefines ``Outcome``.
    outcome = st.session_state.get("outcome")
    if outcome is not None:
        _show(outcome)


main()
