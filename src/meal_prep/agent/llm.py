"""The model behind a small interface: draft requests in, plan drafts out.

``PlanDraft`` is what the model fills in. It deliberately has no validators, so a
draft with the wrong shape still parses and its problems can be fed back for repair.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Protocol

from pydantic import BaseModel, ConfigDict

from meal_prep.plans.checks import VEGETABLE_SLOTS
from meal_prep.recipes import MealSlot, ResolvedRecipe
from meal_prep.recipes.models import MAX_ACTIVE_MINUTES


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class DraftMeal(_Model):
    day: int
    slot: MealSlot
    recipe_slug: str
    frozen: bool


class PlanDraft(_Model):
    meals: list[DraftMeal]


class LLMUsage(_Model):
    """Tokens of one model call; ``input_tokens`` excludes cache reads and cache writes."""

    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    model: str
    cache_write_tokens: int = 0


@dataclass(frozen=True)
class DraftRequest:
    """A first draft (``previous`` None) or a repair of ``previous`` fixing ``problems``."""

    days: int
    candidates: Mapping[MealSlot, Sequence[ResolvedRecipe]]
    previous: PlanDraft | None = None
    problems: list[str] = field(default_factory=list)


class PlanLLMError(Exception):
    """The model gave no usable draft (refusal, cut off, API error).

    The graph turns it into a failed generation whose problem is ``str(error)``;
    ``usage`` carries the tokens the failed call still consumed, when known.
    """

    def __init__(self, message: str, usage: LLMUsage | None = None) -> None:
        super().__init__(message)
        self.usage = usage


class PlanLLM(Protocol):
    def draft(self, request: DraftRequest) -> tuple[PlanDraft, LLMUsage]:
        """Return a draft for ``request``; raise ``PlanLLMError`` when there is none."""
        ...


FAKE_USAGE = LLMUsage(input_tokens=0, output_tokens=0, cache_read_tokens=0, model="fake")


class FakePlanLLM:
    """Returns the scripted drafts in order and records every request."""

    def __init__(self, script: Sequence[PlanDraft]) -> None:
        self.script = list(script)
        self.requests: list[DraftRequest] = []

    def draft(self, request: DraftRequest) -> tuple[PlanDraft, LLMUsage]:
        if len(self.requests) >= len(self.script):
            raise RuntimeError(f"FakePlanLLM script exhausted after {len(self.script)} draft(s)")
        self.requests.append(request)
        return self.script[len(self.requests) - 1], FAKE_USAGE


def canned_draft(days: int, candidates: Mapping[MealSlot, Sequence[ResolvedRecipe]]) -> PlanDraft:
    """A valid ``days``-day draft built deterministically from ``candidates``.

    Each slot eats one recipe every day: one that keeps for the whole plan
    (longest fridge life first), freezing the portions past its fridge days.
    Lunch and dinner get different recipes when the candidates allow it.
    Raises ValueError when a slot has no usable recipe.
    """
    chosen: dict[MealSlot, ResolvedRecipe] = {}
    for slot in MealSlot:
        usable = [
            r
            for r in candidates.get(slot, [])
            if slot in r.meal_slots
            and r.active_minutes <= MAX_ACTIVE_MINUTES
            and (r.has_vegetables or slot not in VEGETABLE_SLOTS)
            and (r.freezable or r.fridge_days >= days)
        ]
        if not usable:
            raise ValueError(f"no {slot} recipe keeps for {days} day(s)")
        used = {r.slug for r in chosen.values()}
        chosen[slot] = min(
            usable,
            key=lambda r: (r.slug in used, -min(r.fridge_days, days), not r.freezable, r.slug),
        )
    return PlanDraft(
        meals=[
            DraftMeal(day=day, slot=slot, recipe_slug=recipe.slug, frozen=day > recipe.fridge_days)
            for day in range(1, days + 1)
            for slot, recipe in chosen.items()
        ]
    )
