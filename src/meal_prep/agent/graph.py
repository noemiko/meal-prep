"""The plan generation graph: find recipes, draft, check, repair a bounded number of times.

``load_candidates → draft → check → (repair → check)×≤max_repairs → done | failed``.
A draft is valid when it builds a ``MealPlan`` (shape) and ``check_plan`` finds no
violations; shape errors and violations are both fed back to the model as problems.
A model call that raises ``PlanLLMError`` ends the run as failed, with the error as
its problem. Every node emits one :class:`ProgressEvent` when it starts.
"""

import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from pydantic import ValidationError

from meal_prep.agent.llm import DraftRequest, LLMUsage, PlanDraft, PlanLLM, PlanLLMError
from meal_prep.agent.sources import RecipeSource, candidates_by_slot
from meal_prep.plans import MealPlan, check_plan
from meal_prep.recipes import MealSlot, ResolvedRecipe

DEFAULT_MAX_REPAIRS = 2

ProgressStep = Literal["finding_recipes", "drafting", "checking", "repairing", "done", "failed"]


@dataclass(frozen=True)
class ProgressEvent:
    """One graph step starting.

    ``round`` is the repair round (0 for the first draft); ``problem_count`` the open problems.
    """

    step: ProgressStep
    round: int = 0
    problem_count: int = 0


@dataclass(frozen=True)
class GenerationResult:
    """``plan`` is None for a failed generation; ``problems`` then lists what is still wrong."""

    plan: MealPlan | None
    problems: list[str]
    attempts: int
    usage: list[LLMUsage] = field(default_factory=list)
    seconds: float = 0.0


class _State(TypedDict, total=False):
    days: int
    candidates: dict[MealSlot, list[ResolvedRecipe]]
    draft: PlanDraft
    plan: MealPlan | None
    problems: list[str]
    attempts: int
    usage: list[LLMUsage]
    llm_failed: bool


def generate_plan(
    days: int,
    source: RecipeSource,
    llm: PlanLLM,
    max_repairs: int = DEFAULT_MAX_REPAIRS,
    on_progress: Callable[[ProgressEvent], None] | None = None,
) -> GenerationResult:
    """Generate a valid ``days``-day plan with at most ``1 + max_repairs`` model calls."""
    started = time.perf_counter()
    graph = _build_graph(source, llm, max_repairs, on_progress or (lambda _: None))
    # Each repair round runs two nodes; leave headroom over LangGraph's step limit.
    final = graph.invoke(
        {"days": days, "attempts": 0, "usage": [], "problems": []},
        {"recursion_limit": 10 + 2 * max_repairs},
    )
    return GenerationResult(
        plan=final.get("plan"),
        problems=final["problems"],
        attempts=final["attempts"],
        usage=final["usage"],
        seconds=time.perf_counter() - started,
    )


def check_draft(
    days: int, draft: PlanDraft, recipes: Mapping[str, ResolvedRecipe]
) -> tuple[MealPlan | None, list[str]]:
    """Return ``(plan, [])`` for a valid draft, else ``(None, problems)``.

    Problems are every shape error and guardrail violation, one message each.
    """
    try:
        plan = MealPlan.model_validate({"days": days, "meals": draft.model_dump()["meals"]})
    except ValidationError as exc:
        return None, _shape_problems(exc)
    problems = [v.message for v in check_plan(plan, recipes)]
    return (None, problems) if problems else (plan, [])


def _shape_problems(exc: ValidationError) -> list[str]:
    problems: list[str] = []
    for err in exc.errors():
        if err["type"] == "value_error" and not err["loc"]:
            # MealPlan's shape validator joins its problems with "; ".
            problems.extend(str(err["ctx"]["error"]).split("; "))
        else:
            loc = ".".join(str(part) for part in err["loc"])
            problems.append(f"{loc}: {err['msg']}" if loc else err["msg"])
    return problems


def _build_graph(
    source: RecipeSource,
    llm: PlanLLM,
    max_repairs: int,
    emit: Callable[[ProgressEvent], None],
) -> "CompiledStateGraph[_State, None, _State, _State]":
    def load_candidates(state: _State) -> _State:
        emit(ProgressEvent("finding_recipes"))
        return {"candidates": candidates_by_slot(source)}

    def draft(state: _State) -> _State:
        emit(ProgressEvent("drafting"))
        return _call(state, DraftRequest(days=state["days"], candidates=state["candidates"]))

    def check(state: _State) -> _State:
        emit(ProgressEvent("checking", round=state["attempts"] - 1))
        recipes = {r.slug: r for slot in state["candidates"].values() for r in slot}
        plan, problems = check_draft(state["days"], state["draft"], recipes)
        return {"plan": plan, "problems": problems}

    def repair(state: _State) -> _State:
        emit(ProgressEvent("repairing", state["attempts"], len(state["problems"])))
        request = DraftRequest(
            days=state["days"],
            candidates=state["candidates"],
            previous=state["draft"],
            problems=state["problems"],
        )
        return _call(state, request)

    def done(state: _State) -> _State:
        emit(ProgressEvent("done", state["attempts"] - 1))
        return {}

    def failed(state: _State) -> _State:
        emit(ProgressEvent("failed", state["attempts"] - 1, len(state["problems"])))
        return {}

    def _call(state: _State, request: DraftRequest) -> _State:
        attempts = state["attempts"] + 1
        try:
            result, usage = llm.draft(request)
        except PlanLLMError as exc:
            spent = [exc.usage] if exc.usage is not None else []
            return {
                "plan": None,
                "problems": [f"model error: {exc}"],
                "attempts": attempts,
                "usage": [*state["usage"], *spent],
                "llm_failed": True,
            }
        return {"draft": result, "attempts": attempts, "usage": [*state["usage"], usage]}

    def after_call(state: _State) -> Literal["check", "failed"]:
        return "failed" if state.get("llm_failed") else "check"

    def route(state: _State) -> Literal["done", "repair", "failed"]:
        if not state["problems"]:
            return "done"
        if state["attempts"] - 1 < max_repairs:
            return "repair"
        return "failed"

    graph = StateGraph(_State)
    graph.add_node("load_candidates", load_candidates)
    graph.add_node("draft", draft)
    graph.add_node("check", check)
    graph.add_node("repair", repair)
    graph.add_node("done", done)
    graph.add_node("failed", failed)
    graph.add_edge(START, "load_candidates")
    graph.add_edge("load_candidates", "draft")
    graph.add_conditional_edges("draft", after_call)
    graph.add_conditional_edges("check", route)
    graph.add_conditional_edges("repair", after_call)
    graph.add_edge("done", END)
    graph.add_edge("failed", END)
    return graph.compile()
