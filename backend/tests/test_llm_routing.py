"""Model routing across providers, and the Groq backend against a mocked API."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from typing import Any

import httpx
import pytest
from pydantic import BaseModel

from app.config import ModelRole, Settings, ThinkingLevel
from app.llm.base import MODEL_HEALTH, LLMUnavailableError
from app.llm.client import LLMClient
from app.llm.groq import GroqBackend, classify_error, inline_refs, reset_pacing
from app.schemas.domain import UsageEntry

GPT_OSS = "groq:openai/gpt-oss-120b"
QWEN = "groq:qwen/qwen3.8-27b"


class Point(BaseModel):
    label: str
    score: float


class Answer(BaseModel):
    summary: str
    points: list[Point]


ANSWER = Answer(summary="ok", points=[Point(label="a", score=0.5)])


@pytest.fixture(autouse=True)
def _clean_state() -> Iterator[None]:
    MODEL_HEALTH.reset()
    reset_pacing()
    yield
    MODEL_HEALTH.reset()
    reset_pacing()


def _settings(**overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "google_api_key": None,
        "tavily_api_key": None,
        "groq_api_key": "test-key",
        "groq_min_interval_s": 0.0,
        "llm_max_attempts": 3,
        "model_judge_chain": f"{GPT_OSS},{QWEN}",
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


def _completion(
    content: str, *, prompt: int = 120, completion: int = 80, reasoning: int = 30
) -> dict[str, Any]:
    return {
        "choices": [{"message": {"content": content}, "finish_reason": "stop"}],
        "usage": {
            "prompt_tokens": prompt,
            "completion_tokens": completion,
            "completion_tokens_details": {"reasoning_tokens": reasoning},
        },
    }


Handler = Callable[[dict[str, Any]], httpx.Response]


def _groq(settings: Settings, handler: Handler) -> tuple[GroqBackend, list[dict[str, Any]]]:
    sent: list[dict[str, Any]] = []

    def respond(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/chat/completions")
        assert request.headers["authorization"] == "Bearer test-key"
        body = json.loads(request.content)
        sent.append(body)
        return handler(body)

    return GroqBackend(settings, transport=httpx.MockTransport(respond)), sent


class FakeGemini:
    """Stands in for the Gemini backend: answers every call, records the models asked."""

    def __init__(self) -> None:
        self.models: list[str] = []

    async def attempt[T: BaseModel](
        self,
        *,
        model: str,
        role: ModelRole,
        node: str,
        system: str,
        prompt: str,
        schema: type[T],
        thinking: ThinkingLevel,
        fallback: bool,
        failures: list[str],
        spent: list[UsageEntry],
    ) -> T | None:
        self.models.append(model)
        spent.append(
            UsageEntry(
                node=node,
                role=role.value,
                kind="llm",
                model=model,
                input_tokens=10,
                output_tokens=5,
                thinking_tokens=0,
                cost_usd=0.0,
                fallback=fallback,
            )
        )
        return schema.model_validate(ANSWER.model_dump())


async def _judge(client: LLMClient, prompt: str = "Is the claim supported?") -> Answer:
    result = await client.structured(
        role=ModelRole.JUDGE, node="judge", system="You judge claims.", prompt=prompt, schema=Answer
    )
    return result.parsed


def test_classify_error_maps_groq_failures() -> None:
    assert classify_error(413, "Request Entity Too Large") == "too_large"
    assert (
        classify_error(429, "Request too large for model on tokens per minute (TPM): Limit 8000")
        == "too_large"
    )
    assert classify_error(429, "Rate limit reached on requests per day (RPD): Limit 100") == "daily"
    assert (
        classify_error(429, "Rate limit reached on tokens per day (TPD): Limit 200000") == "daily"
    )
    assert classify_error(429, "Rate limit reached on requests per minute (RPM)") == "rate"
    assert classify_error(401, "Invalid API Key") == "unavailable"
    assert classify_error(404, "model not found") == "unavailable"
    assert classify_error(400, "Generated JSON does not match the expected schema") == "parse"
    assert classify_error(400, "json_validate_failed") == "parse"
    assert classify_error(400, "response_format json_schema is not supported") == "json_object"
    assert (
        classify_error(400, "reasoning_format is not supported with this model") == "no_reasoning"
    )
    assert classify_error(503, "over capacity") == "retry"
    assert classify_error(422, "unprocessable") == "fatal"


def test_inline_refs_resolves_nested_models() -> None:
    schema = Answer.model_json_schema()
    assert "$defs" in schema
    flat = inline_refs(schema)
    text = json.dumps(flat)
    assert "$ref" not in text and "$defs" not in text
    assert flat["properties"]["points"]["items"]["properties"]["score"]["type"] == "number"


async def test_groq_call_parses_output_meters_reasoning_and_shapes_the_request() -> None:
    settings = _settings()
    groq, sent = _groq(
        settings, lambda body: httpx.Response(200, json=_completion(ANSWER.model_dump_json()))
    )
    client = LLMClient(settings, groq=groq)
    result = await client.structured(
        role=ModelRole.JUDGE, node="judge", system="sys", prompt="p", schema=Answer
    )
    assert result.parsed == ANSWER
    (usage,) = result.usage
    assert usage.model == GPT_OSS and not usage.fallback
    assert (usage.input_tokens, usage.output_tokens, usage.thinking_tokens) == (120, 50, 30)
    assert usage.cost_usd > 0

    body = sent[0]
    assert body["model"] == "openai/gpt-oss-120b"
    assert body["response_format"]["type"] == "json_schema"
    assert body["response_format"]["json_schema"]["name"] == "Answer"
    assert "$ref" not in json.dumps(body["response_format"])
    assert body["reasoning_effort"] == "low" and body["include_reasoning"] is False
    assert body["max_completion_tokens"] == settings.groq_max_completion_tokens


async def test_completion_cap_shrinks_to_fit_the_token_minute() -> None:
    settings = _settings()
    groq, sent = _groq(
        settings, lambda body: httpx.Response(200, json=_completion(ANSWER.model_dump_json()))
    )
    await _judge(LLMClient(settings, groq=groq), prompt="x" * 15_000)
    assert 512 <= sent[0]["max_completion_tokens"] < settings.groq_max_completion_tokens


async def test_prompt_too_large_for_groq_is_skipped_without_a_request_or_benching() -> None:
    settings = _settings(model_judge_chain=f"{GPT_OSS},gemini-3.6-flash")
    groq, sent = _groq(settings, lambda body: httpx.Response(500))
    gemini = FakeGemini()
    answer = await _judge(LLMClient(settings, gemini=gemini, groq=groq), prompt="x" * 40_000)
    assert answer == ANSWER
    assert sent == []
    assert gemini.models == ["gemini-3.6-flash"]
    assert MODEL_HEALTH.available(GPT_OSS)


async def test_daily_limit_benches_the_groq_model_and_the_chain_moves_on() -> None:
    settings = _settings()

    def handler(body: dict[str, Any]) -> httpx.Response:
        if body["model"] == "openai/gpt-oss-120b":
            return httpx.Response(
                429,
                json={
                    "error": {"message": "Rate limit reached on requests per day (RPD): Limit 100"}
                },
                headers={"retry-after": "120"},
            )
        return httpx.Response(200, json=_completion(ANSWER.model_dump_json()))

    groq, sent = _groq(settings, handler)
    client = LLMClient(settings, groq=groq)
    result = await client.structured(
        role=ModelRole.JUDGE, node="judge", system="s", prompt="p", schema=Answer
    )
    assert result.usage[-1].model == QWEN and result.usage[-1].fallback
    assert not MODEL_HEALTH.available(GPT_OSS)
    assert MODEL_HEALTH.seconds_until_available(GPT_OSS) > 3000
    # Qwen takes reasoning_format, not gpt-oss's reasoning_effort.
    assert sent[-1]["reasoning_format"] == "hidden" and "reasoning_effort" not in sent[-1]

    sent.clear()
    await _judge(client)
    assert [b["model"] for b in sent] == ["qwen/qwen3.8-27b"]


async def test_short_rate_limit_waits_and_retries_the_same_model() -> None:
    settings = _settings()
    replies = iter(
        [
            httpx.Response(
                429,
                json={"error": {"message": "Rate limit reached on requests per minute (RPM)"}},
                headers={"retry-after": "0.01"},
            ),
            httpx.Response(200, json=_completion(ANSWER.model_dump_json())),
        ]
    )
    groq, sent = _groq(settings, lambda body: next(replies))
    assert await _judge(LLMClient(settings, groq=groq)) == ANSWER
    assert [b["model"] for b in sent] == ["openai/gpt-oss-120b"] * 2
    assert MODEL_HEALTH.available(GPT_OSS)


async def test_rejected_json_schema_falls_back_to_json_object_mode() -> None:
    settings = _settings()

    def handler(body: dict[str, Any]) -> httpx.Response:
        if body["response_format"]["type"] == "json_schema":
            return httpx.Response(
                400, json={"error": {"message": "response_format json_schema is not supported"}}
            )
        return httpx.Response(200, json=_completion(ANSWER.model_dump_json()))

    groq, sent = _groq(settings, handler)
    assert await _judge(LLMClient(settings, groq=groq)) == ANSWER
    assert [b["response_format"]["type"] for b in sent] == ["json_schema", "json_object"]
    assert "JSON Schema" in sent[1]["messages"][0]["content"]


async def test_invalid_output_is_retried_once_then_the_chain_moves_on() -> None:
    settings = _settings(model_judge_chain=f"{GPT_OSS},gemini-3.6-flash")
    groq, sent = _groq(settings, lambda body: httpx.Response(200, json=_completion("not json")))
    gemini = FakeGemini()
    result = await LLMClient(settings, gemini=gemini, groq=groq).structured(
        role=ModelRole.JUDGE, node="judge", system="s", prompt="p", schema=Answer
    )
    assert len(sent) == 2
    assert gemini.models == ["gemini-3.6-flash"]
    # Both failed Groq attempts were billed and stay on the meter.
    assert [u.model for u in result.usage] == [GPT_OSS, GPT_OSS, "gemini-3.6-flash"]


async def test_groq_models_are_skipped_without_a_groq_key() -> None:
    settings = _settings(groq_api_key=None, model_judge_chain=f"{GPT_OSS},gemini-3.6-flash")
    gemini = FakeGemini()
    assert await _judge(LLMClient(settings, gemini=gemini)) == ANSWER
    assert gemini.models == ["gemini-3.6-flash"]


async def test_chain_of_only_unkeyed_models_reports_why() -> None:
    settings = _settings(groq_api_key=None)
    with pytest.raises(LLMUnavailableError, match="no groq key"):
        await _judge(LLMClient(settings, gemini=FakeGemini()))


async def test_fallback_flag_and_preferred_model_ignore_unkeyed_providers() -> None:
    chain = f"{GPT_OSS},gemini-3.6-flash"
    settings = _settings(groq_api_key=None, model_judge_chain=chain)
    result = await LLMClient(settings, gemini=FakeGemini()).structured(
        role=ModelRole.JUDGE, node="judge", system="s", prompt="p", schema=Answer
    )
    # Gemini answered first among the models this configuration can call.
    assert [(u.model, u.fallback) for u in result.usage] == [("gemini-3.6-flash", False)]

    gemini_only = _settings(google_api_key="g", groq_api_key=None, model_judge_chain=chain)
    assert gemini_only.chain_for_role_name("judge") == "gemini-3.6-flash"
    assert gemini_only.primary_models()["judge"] == "gemini-3.6-flash"
    both = _settings(google_api_key="g", model_judge_chain=chain)
    assert both.chain_for_role_name("judge") == GPT_OSS
