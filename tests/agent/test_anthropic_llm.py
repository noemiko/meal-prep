"""``AnthropicPlanLLM`` against a mocked SDK client (no network), plus one real-API test."""

import os
from pathlib import Path
from typing import Any

import anthropic
import httpx2
import pytest
from anthropic.lib.credentials import default_credentials
from anthropic.types.beta import BetaMessage

from meal_prep.agent import (
    CatalogSource,
    DraftMeal,
    DraftRequest,
    PlanDraft,
    PlanLLMError,
    candidates_by_slot,
    generate_plan,
)
from meal_prep.agent.anthropic_llm import (
    DRAFT_SCHEMA,
    FALLBACK_BETA,
    AnthropicPlanLLM,
    system_prompt,
)
from meal_prep.recipes import MealSlot

from ..conftest import skip_or_fail

FIXTURE_RECIPES = Path(__file__).parent.parent / "fixtures" / "recipes"

DRAFT = PlanDraft(
    meals=[
        DraftMeal(day=1, slot=MealSlot.BREAKFAST, recipe_slug="overnight-oats", frozen=False),
        DraftMeal(day=1, slot=MealSlot.LUNCH, recipe_slug="red-lentil-soup", frozen=False),
        DraftMeal(day=1, slot=MealSlot.DINNER, recipe_slug="red-lentil-soup", frozen=False),
    ]
)


def _message(
    *,
    stop_reason: str = "end_turn",
    content: list[dict[str, Any]] | None = None,
    model: str = "claude-opus-5-5",
    **extra: Any,
) -> BetaMessage:
    if content is None:
        content = [
            {"type": "thinking", "thinking": "", "signature": "sig"},
            {"type": "text", "text": DRAFT.model_dump_json()},
        ]
    return BetaMessage.model_validate(
        {
            "id": "msg_test",
            "type": "message",
            "role": "assistant",
            "model": model,
            "content": content,
            "stop_reason": stop_reason,
            "stop_sequence": None,
            "usage": {
                "input_tokens": 50,
                "output_tokens": 400,
                "cache_read_input_tokens": 1200,
                "cache_creation_input_tokens": 0,
            },
            **extra,
        }
    )


class _Messages:
    def __init__(self, outcome: BetaMessage | Exception) -> None:
        self.outcome = outcome
        self.calls: list[dict[str, Any]] = []

    def create(self, **kwargs: Any) -> BetaMessage:
        self.calls.append(kwargs)
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome


class _Beta:
    def __init__(self, messages: _Messages) -> None:
        self.messages = messages


class FakeClient:
    """Stands in for ``anthropic.Anthropic``: only ``beta.messages.create`` is used."""

    def __init__(self, outcome: BetaMessage | Exception) -> None:
        self.beta = _Beta(_Messages(outcome))

    @property
    def calls(self) -> list[dict[str, Any]]:
        return self.beta.messages.calls


def _llm(outcome: BetaMessage | Exception, **kwargs: Any) -> tuple[AnthropicPlanLLM, FakeClient]:
    client = FakeClient(outcome)
    return AnthropicPlanLLM(client=client, **kwargs), client  # type: ignore[arg-type]


@pytest.fixture(scope="module")
def request_1day() -> DraftRequest:
    return DraftRequest(days=1, candidates=candidates_by_slot(CatalogSource(FIXTURE_RECIPES)))


def test_request_carries_model_effort_schema_cache_and_fallback(
    request_1day: DraftRequest,
) -> None:
    llm, client = _llm(_message(), model="claude-sonnet-5-5", effort="medium")
    draft, usage = llm.draft(request_1day)

    assert draft == DRAFT
    assert usage.model == "claude-opus-5-5"  # whatever model served the reply
    assert (usage.input_tokens, usage.output_tokens, usage.cache_read_tokens) == (50, 400, 1200)

    (call,) = client.calls
    assert call["model"] == "claude-sonnet-5-5"
    assert call["output_config"] == {
        "effort": "medium",
        "format": {"type": "json_schema", "schema": DRAFT_SCHEMA},
    }
    assert DRAFT_SCHEMA["properties"]["meals"]["type"] == "array"
    assert call["betas"] == [FALLBACK_BETA]
    assert call["fallbacks"] == "default"
    assert "thinking" not in call and "tool_choice" not in call
    (system,) = call["system"]
    assert system["cache_control"] == {"type": "ephemeral"}
    assert system["text"] == system_prompt(request_1day.candidates)
    assert "overnight-oats" in system["text"] and "red-lentil-soup" in system["text"]
    (message,) = call["messages"]
    assert message["role"] == "user"
    assert "Plan 1 day(s)" in message["content"]
    assert "previous draft" not in message["content"]


def test_defaults_come_from_settings_defaults(request_1day: DraftRequest) -> None:
    llm, client = _llm(_message())
    llm.draft(request_1day)
    assert client.calls[0]["model"] == "claude-opus-5-5"
    assert client.calls[0]["output_config"]["effort"] == "low"


def test_system_prompt_is_deterministic(request_1day: DraftRequest) -> None:
    reversed_candidates = {
        slot: list(reversed(recipes)) for slot, recipes in reversed(request_1day.candidates.items())
    }
    assert system_prompt(reversed_candidates) == system_prompt(request_1day.candidates)


def test_repair_request_includes_previous_draft_and_problems(request_1day: DraftRequest) -> None:
    llm, client = _llm(_message())
    repair = DraftRequest(
        days=1,
        candidates=request_1day.candidates,
        previous=DRAFT,
        problems=["day 1 lunch: problem one", "day 1 dinner: problem two"],
    )
    llm.draft(repair)
    content = client.calls[0]["messages"][0]["content"]
    assert DRAFT.model_dump_json() in content
    assert "- day 1 lunch: problem one\n- day 1 dinner: problem two" in content
    # The cached prefix is the same for the first draft and its repairs.
    assert client.calls[0]["system"][0]["text"] == system_prompt(request_1day.candidates)


def test_refusal_becomes_plan_llm_error(request_1day: DraftRequest) -> None:
    refusal = _message(
        stop_reason="refusal",
        content=[],
        stop_details={"type": "refusal", "category": "bio", "explanation": None},
    )
    llm, _ = _llm(refusal)
    with pytest.raises(PlanLLMError, match="declined.*bio") as info:
        llm.draft(request_1day)
    assert info.value.usage is not None and info.value.usage.input_tokens == 50


def test_max_tokens_becomes_plan_llm_error(request_1day: DraftRequest) -> None:
    cut_off = _message(stop_reason="max_tokens", content=[{"type": "text", "text": '{"meals": ['}])
    llm, _ = _llm(cut_off)
    with pytest.raises(PlanLLMError, match="cut off"):
        llm.draft(request_1day)


def test_unparseable_reply_becomes_plan_llm_error(request_1day: DraftRequest) -> None:
    llm, _ = _llm(_message(content=[{"type": "text", "text": '{"meals": "nope"}'}]))
    with pytest.raises(PlanLLMError, match="does not match the plan schema"):
        llm.draft(request_1day)


def test_sdk_errors_become_plan_llm_error(request_1day: DraftRequest) -> None:
    http_request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    rate_limited = anthropic.RateLimitError(
        "rate limited", response=httpx2.Response(429, request=http_request), body=None
    )
    llm, _ = _llm(rate_limited)
    with pytest.raises(PlanLLMError, match="Claude API error 429"):
        llm.draft(request_1day)

    llm, _ = _llm(anthropic.APIConnectionError(request=http_request))
    with pytest.raises(PlanLLMError, match="cannot reach the Claude API"):
        llm.draft(request_1day)


def test_text_after_fallback_switch_is_used(request_1day: DraftRequest) -> None:
    content = [
        {"type": "text", "text": '{"meals": [{"day": 1,'},
        {
            "type": "fallback",
            "from": {"model": "claude-opus-5-5"},
            "to": {"model": "claude-opus-5"},
            "trigger": {"type": "refusal", "category": "cyber"},
        },
        {"type": "text", "text": DRAFT.model_dump_json()},
    ]
    llm, _ = _llm(_message(content=content, model="claude-opus-5"))
    draft, usage = llm.draft(request_1day)
    assert draft == DRAFT
    assert usage.model == "claude-opus-5"


def test_plan_llm_error_fails_the_generation() -> None:
    source = CatalogSource(FIXTURE_RECIPES)
    llm, _ = _llm(_message(stop_reason="refusal", content=[]))
    result = generate_plan(1, source, llm)
    assert result.plan is None
    assert result.attempts == 1
    assert result.problems == ["model error: Claude declined to draft the plan"]
    assert len(result.usage) == 1


def _has_credentials() -> bool:
    if os.environ.get("ANTHROPIC_API_KEY"):
        return True
    try:
        return default_credentials() is not None
    except anthropic.AnthropicError:
        return False


@pytest.mark.llm
def test_real_model_drafts_a_valid_plan() -> None:
    """Hits the real API (costs money); excluded from CI's ``checks`` job."""
    if not _has_credentials():
        skip_or_fail("no Claude credentials: run `ant auth login` or set ANTHROPIC_API_KEY")
    result = generate_plan(3, CatalogSource(FIXTURE_RECIPES), AnthropicPlanLLM())
    assert result.problems == []
    assert result.plan is not None and result.plan.days == 3
