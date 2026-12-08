"""``PlanLLM`` backed by Claude through the official ``anthropic`` SDK.

One call per draft or repair, on the beta Messages surface so the server-side refusal
fallback can be enabled next to structured output:

- ``system``: the planning rules and the candidate recipe table (sorted by slug, fixed
  formatting), marked ``cache_control`` so repair rounds reuse the cached prefix;
- ``messages``: the per-request part — N, and for a repair the previous draft and its
  problems;
- ``output_config``: ``effort`` from settings and a JSON-schema ``format`` built from
  ``PlanDraft``;
- ``betas`` + ``fallbacks="default"``: a request declined by a safety classifier is
  re-run server-side on Anthropic's recommended fallback model.

The response is validated with ``PlanDraft.model_validate_json`` only after its
``stop_reason`` has been checked (``client.beta.messages.parse`` would validate inside
the SDK first, so a cut-off reply would surface as a bare validation error).
Refusals, cut-off replies, unparseable output and SDK errors raise ``PlanLLMError``.
"""

from collections.abc import Mapping, Sequence

import anthropic
from anthropic.types.beta import BetaMessage, BetaTextBlockParam
from pydantic import ValidationError

from meal_prep.agent.llm import DraftRequest, LLMUsage, PlanDraft, PlanLLMError
from meal_prep.config import DEFAULT_PLAN_MODEL, Effort, Settings
from meal_prep.plans import MAX_PLAN_DAYS
from meal_prep.recipes import MealSlot, ResolvedRecipe
from meal_prep.recipes.models import MAX_ACTIVE_MINUTES

FALLBACK_BETA = "server-side-fallback-2026-07-01"
# A 7-day draft is ~21 short objects; the rest of the budget is room for thinking.
MAX_TOKENS = 16_000
DRAFT_SCHEMA = anthropic.transform_schema(PlanDraft)

RULES = f"""\
You plan batch-cooked meals for one person. Every recipe in a plan is cooked once, on
day 0 (the cooking day before the plan starts), and then eaten over the plan's days.

Rules a plan must follow:
1. A plan of N days (1-{MAX_PLAN_DAYS}) covers days 1 to N. Every day has exactly one
   breakfast, one lunch and one dinner, so it has exactly 3 x N meals. No other days.
2. Use only recipe slugs from the table below, and put a recipe only in a meal slot the
   table lists for it.
3. Every recipe takes at most {MAX_ACTIVE_MINUTES} active (hands-on) minutes.
4. Lunch and dinner recipes must contain vegetables (veg = yes). Breakfast is exempt.
5. Freshness: a meal eaten on day d is d days old. An unfrozen portion may be eaten only
   on a day d that is at most the recipe's fridge days.
6. Freezing: a portion may be marked frozen only if the recipe is freezable. A frozen
   portion keeps for the whole plan. Mark a portion frozen when it is eaten after the
   recipe's fridge days.
7. Batch cooking: in a plan of 2 or more days, every recipe used must be eaten on at
   least 2 different days (two slots on the same day count as one day). In a 1-day plan
   this rule does not apply.

Prefer few recipes (less cooking) with some variety; lunch and dinner may share a recipe.
Answer with the plan only: a list of meals, each with day, slot (breakfast, lunch or
dinner), recipe_slug and frozen (true or false).
"""


class AnthropicPlanLLM:
    """Drafts plans with Claude; ``client`` is injectable for tests."""

    def __init__(
        self,
        model: str = DEFAULT_PLAN_MODEL,
        effort: Effort = "low",
        client: anthropic.Anthropic | None = None,
    ) -> None:
        self.model = model
        self.effort: Effort = effort
        self._client = client

    def draft(self, request: DraftRequest) -> tuple[PlanDraft, LLMUsage]:
        system: list[BetaTextBlockParam] = [
            {
                "type": "text",
                "text": system_prompt(request.candidates),
                "cache_control": {"type": "ephemeral"},
            }
        ]
        try:
            client = self._client or anthropic.Anthropic()
            self._client = client
            response = client.beta.messages.create(
                model=self.model,
                max_tokens=MAX_TOKENS,
                system=system,
                messages=[{"role": "user", "content": user_message(request)}],
                output_config={
                    "effort": self.effort,
                    "format": {"type": "json_schema", "schema": DRAFT_SCHEMA},
                },
                betas=[FALLBACK_BETA],
                fallbacks="default",
            )
        except anthropic.APIStatusError as exc:
            raise PlanLLMError(f"Claude API error {exc.status_code}: {exc.message}") from exc
        except anthropic.APIConnectionError as exc:
            raise PlanLLMError(f"cannot reach the Claude API: {exc}") from exc
        except anthropic.AnthropicError as exc:
            # Includes missing credentials: run `ant auth login` or set ANTHROPIC_API_KEY.
            raise PlanLLMError(f"Claude client error: {exc}") from exc

        usage = _usage(response)
        match response.stop_reason:
            case "end_turn":
                pass
            case "refusal":
                category = response.stop_details.category if response.stop_details else None
                detail = f" (category: {category})" if category else ""
                raise PlanLLMError(f"Claude declined to draft the plan{detail}", usage)
            case "max_tokens":
                raise PlanLLMError(
                    f"Claude's reply was cut off at {MAX_TOKENS} output tokens", usage
                )
            case other:
                raise PlanLLMError(f"Claude stopped unexpectedly (stop_reason: {other})", usage)
        try:
            draft = PlanDraft.model_validate_json(_final_text(response))
        except ValidationError as exc:
            raise PlanLLMError(
                f"Claude's reply does not match the plan schema ({exc.error_count()} error(s))",
                usage,
            ) from exc
        return draft, usage


def from_settings(settings: Settings) -> AnthropicPlanLLM:
    """The Claude-backed model configured by ``settings`` (shared by the CLI and the UI).

    The SDK never reads ``.env``, so an ``ANTHROPIC_API_KEY`` found there by ``Settings``
    is passed to the client explicitly; without one the SDK resolves credentials itself
    (an ``ant auth login`` profile, or the environment).
    """
    key = settings.ANTHROPIC_API_KEY
    client = anthropic.Anthropic(api_key=key.get_secret_value()) if key else None
    return AnthropicPlanLLM(model=settings.PLAN_MODEL, effort=settings.PLAN_EFFORT, client=client)


def system_prompt(candidates: Mapping[MealSlot, Sequence[ResolvedRecipe]]) -> str:
    """The rules and the candidate table; identical bytes for identical candidates."""
    recipes = {r.slug: r for slot_recipes in candidates.values() for r in slot_recipes}
    rows = [
        " | ".join(
            (
                r.slug,
                r.name,
                ", ".join(slot for slot in MealSlot if slot in r.meal_slots),
                str(r.active_minutes),
                str(r.fridge_days),
                "yes" if r.freezable else "no",
                "yes" if r.has_vegetables else "no",
            )
        )
        for r in sorted(recipes.values(), key=lambda r: r.slug)
    ]
    header = "slug | name | slots | active minutes | fridge days | freezable | veg"
    return f"{RULES}\nCandidate recipes:\n{header}\n" + "\n".join(rows) + "\n"


def user_message(request: DraftRequest) -> str:
    days = request.days
    ask = (
        f"Plan {days} day(s): days 1 to {days}, with breakfast, lunch and dinner each day "
        f"({3 * days} meals)."
    )
    if request.previous is None:
        return ask
    problems = "\n".join(f"- {problem}" for problem in request.problems)
    return (
        f"{ask}\n\nYour previous draft:\n{request.previous.model_dump_json()}\n\n"
        f"It breaks the rules:\n{problems}\n\n"
        "Return the full corrected plan, fixing every problem without breaking other rules."
    )


def _final_text(response: BetaMessage) -> str:
    """Text written by the model that finished the turn (after the last fallback switch)."""
    start = 0
    for index, block in enumerate(response.content):
        if block.type == "fallback":
            start = index + 1
    return "".join(block.text for block in response.content[start:] if block.type == "text")


def _usage(response: BetaMessage) -> LLMUsage:
    usage = response.usage
    return LLMUsage(
        input_tokens=usage.input_tokens,
        output_tokens=usage.output_tokens,
        cache_read_tokens=usage.cache_read_input_tokens or 0,
        cache_write_tokens=usage.cache_creation_input_tokens or 0,
        model=response.model,
    )
