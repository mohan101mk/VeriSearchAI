"""Groq backend: OpenAI-compatible chat completions with JSON-schema output.

Model ids in a chain carry a ``groq:`` prefix (``groq:openai/gpt-oss-120b``)
so the client can route them; the prefix is stripped before the request.

Groq's free tier is small per model (about 10 requests a minute, 100 a day and
8,000 tokens a minute, Dec 2026), so this backend:

* paces requests per model (``GROQ_MIN_INTERVAL_S``) instead of bursting into 429s;
* skips a call locally when its prompt cannot fit the per-minute token limit,
  without benching the model (a smaller prompt from another role still fits);
* caps ``max_completion_tokens`` to what is left of that limit, since the
  request is counted against it up front;
* on 429 waits for ``retry-after`` when it is short, or benches the model for
  an hour when a daily limit is spent;
* asks for best-effort ``json_schema`` output and validates it with pydantic,
  falling back to JSON-object mode (schema in the prompt) if a model rejects it.
"""

from __future__ import annotations

import asyncio
import json
import random
import time
from typing import Any, Final

import httpx
from pydantic import BaseModel, ValidationError

from app.config import ModelRole, Settings, ThinkingLevel
from app.graph.utils.budget import llm_usage
from app.llm.base import MODEL_HEALTH, OVERLOAD_COOLDOWN_S, QUOTA_COOLDOWN_S, log, semaphore
from app.schemas.domain import UsageEntry

GROQ_PREFIX: Final = "groq:"

# gpt-oss takes reasoning_effort low | medium | high; it cannot switch reasoning off.
_REASONING_EFFORT: Final[dict[ThinkingLevel, str]] = {
    "none": "low",
    "minimal": "low",
    "low": "low",
    "medium": "medium",
    "high": "high",
}

# Rough chars-per-token for sizing a request before sending it; deliberately
# low so the estimate errs on the large side.
_CHARS_PER_TOKEN: Final = 3.0
_MIN_COMPLETION_TOKENS: Final = 512

# Models that rejected json_schema output in this process; they get JSON-object mode.
_JSON_OBJECT_MODELS: set[str] = set()
# Next free request slot per model (monotonic seconds).
_next_slot: dict[str, float] = {}


def is_groq_model(model: str) -> bool:
    return model.startswith(GROQ_PREFIX)


def api_model_id(model: str) -> str:
    return model.removeprefix(GROQ_PREFIX)


def _reserve_slot(model: str, interval_s: float) -> float:
    """Claim the model's next request slot; return how long to wait for it.

    Runs without awaiting, so concurrent callers in one event loop get
    distinct slots.
    """
    now = time.monotonic()
    slot = max(now, _next_slot.get(model, 0.0))
    _next_slot[model] = slot + interval_s
    return slot - now


def reset_pacing() -> None:
    _next_slot.clear()
    _JSON_OBJECT_MODELS.clear()


def inline_refs(schema: dict[str, Any]) -> dict[str, Any]:
    """Resolve local ``#/$defs/...`` references so the schema is one self-contained tree."""
    defs: dict[str, Any] = schema.get("$defs", {})

    def resolve(node: object, depth: int) -> object:
        if depth > 32:
            raise ValueError("schema nests too deeply (recursive $ref?)")
        if isinstance(node, dict):
            ref = node.get("$ref")
            if isinstance(ref, str) and ref.startswith("#/$defs/"):
                target = defs[ref.removeprefix("#/$defs/")]
                merged = {**target, **{k: v for k, v in node.items() if k != "$ref"}}
                return resolve(merged, depth + 1)
            return {k: resolve(v, depth + 1) for k, v in node.items() if k != "$defs"}
        if isinstance(node, list):
            return [resolve(item, depth + 1) for item in node]
        return node

    resolved = resolve(schema, 0)
    assert isinstance(resolved, dict)
    return resolved


def _error_message(response: httpx.Response) -> str:
    try:
        body = response.json()
    except ValueError:
        return response.text[:300]
    if isinstance(body, dict):
        error = body.get("error")
        if isinstance(error, dict):
            return str(error.get("message", ""))[:300]
    return str(body)[:300]


def _retry_after(response: httpx.Response) -> float:
    try:
        return float(response.headers.get("retry-after", "0"))
    except ValueError:
        return 0.0


def classify_error(status: int, message: str) -> str:
    """Map a Groq error to an action.

    'too_large'   - the request exceeds a per-request or per-minute token cap: skip, don't bench
    'daily'       - a per-day limit is spent: bench the model
    'rate'        - a per-minute limit: wait for retry-after, then retry
    'unavailable' - bad key, no access or unknown model: bench the model
    'parse'       - the model's output failed Groq's own schema validation
    'json_object' - the model rejected json_schema output: switch to JSON-object mode
    'no_reasoning'- the model rejected a reasoning parameter: drop it
    'retry'       - transient server error
    'fatal'       - anything else
    """
    lower = message.lower()
    if status == 413 or "request too large" in lower:
        return "too_large"
    if status == 429:
        if "per day" in lower or "(rpd)" in lower or "(tpd)" in lower:
            return "daily"
        return "rate"
    if status in (401, 403, 404):
        return "unavailable"
    if status == 400:
        if "json_validate_failed" in lower or "does not match" in lower:
            return "parse"
        if "reasoning" in lower:
            return "no_reasoning"
        if "response_format" in lower or "json_schema" in lower or "schema" in lower:
            return "json_object"
    if status in (408, 409, 500, 502, 503, 504):
        return "retry"
    return "fatal"


class GroqBackend:
    def __init__(
        self, settings: Settings, *, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        if settings.groq_api_key is None:
            raise ValueError("GROQ_API_KEY is not set")
        self._settings = settings
        self._key = settings.groq_api_key
        self._transport = transport

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=self._settings.groq_base_url,
            headers={"Authorization": f"Bearer {self._key.get_secret_value()}"},
            timeout=self._settings.llm_timeout_s,
            transport=self._transport,
        )

    def _body(
        self,
        *,
        model: str,
        system: str,
        prompt: str,
        schema: type[BaseModel],
        thinking: ThinkingLevel,
        reasoning: bool,
        max_completion: int,
    ) -> dict[str, Any]:
        api_model = api_model_id(model)
        json_schema = inline_refs(schema.model_json_schema())
        if model in _JSON_OBJECT_MODELS:
            system = (
                f"{system}\n\nReply with one JSON object that conforms to this JSON Schema:\n"
                f"{json.dumps(json_schema, separators=(',', ':'))}"
            )
            response_format: dict[str, Any] = {"type": "json_object"}
        else:
            response_format = {
                "type": "json_schema",
                "json_schema": {"name": schema.__name__, "schema": json_schema},
            }
        body: dict[str, Any] = {
            "model": api_model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
            "response_format": response_format,
            "max_completion_tokens": max_completion,
        }
        if reasoning:
            if api_model.startswith("openai/gpt-oss"):
                body["reasoning_effort"] = _REASONING_EFFORT[thinking]
                body["include_reasoning"] = False
            else:
                body["reasoning_format"] = "hidden"
        return body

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
        settings = self._settings
        schema_chars = len(json.dumps(schema.model_json_schema()))
        estimate = int((len(system) + len(prompt) + schema_chars) / _CHARS_PER_TOKEN) + 64
        room = settings.groq_tpm_limit - estimate
        if room < _MIN_COMPLETION_TOKENS:
            # Groq would refuse it anyway; don't spend a request finding out.
            failures.append(f"{model}: prompt too large (~{estimate} tokens)")
            return None
        max_completion = min(settings.groq_max_completion_tokens, room)

        reasoning = True
        parse_failures = 0
        overloaded = 0
        for attempt in range(settings.llm_max_attempts):
            body = self._body(
                model=model,
                system=system,
                prompt=prompt,
                schema=schema,
                thinking=thinking,
                reasoning=reasoning,
                max_completion=max_completion,
            )
            wait = _reserve_slot(model, settings.groq_min_interval_s)
            if wait > settings.llm_max_retry_delay_s:
                failures.append(f"{model}: request queue full ({wait:.0f}s)")
                return None
            if wait > 0:
                await asyncio.sleep(wait)
            try:
                async with semaphore("groq", settings.groq_max_concurrency), self._client() as http:
                    response = await http.post("/chat/completions", json=body)
            except (TimeoutError, OSError, httpx.TransportError) as err:
                failures.append(f"{model}: {type(err).__name__}")
                if isinstance(err, TimeoutError | httpx.TimeoutException):
                    MODEL_HEALTH.disable(model, OVERLOAD_COOLDOWN_S, "timeout")
                    return None
                await asyncio.sleep(min(2**attempt, 20))
                continue

            if response.status_code != 200:
                message = _error_message(response)
                summary = f"{model}: {response.status_code} {message[:140]}"
                action = classify_error(response.status_code, message)
                if action == "too_large":
                    failures.append(summary)
                    return None
                if action in ("daily", "unavailable"):
                    MODEL_HEALTH.disable(
                        model, max(QUOTA_COOLDOWN_S, _retry_after(response)), summary
                    )
                    failures.append(summary)
                    return None
                if action == "parse":
                    parse_failures += 1
                    failures.append(summary)
                    if parse_failures >= 2:
                        return None
                    continue
                if action == "json_object" and model not in _JSON_OBJECT_MODELS:
                    log.info("%s rejected json_schema output; using JSON-object mode", model)
                    _JSON_OBJECT_MODELS.add(model)
                    continue
                if action == "no_reasoning" and reasoning:
                    reasoning = False
                    continue
                if action == "rate":
                    delay = _retry_after(response) or 2.0
                    if delay > settings.llm_max_retry_delay_s:
                        MODEL_HEALTH.disable(model, delay, summary)
                        failures.append(summary)
                        return None
                    log.info("rate-limited on %s; retrying in %.1fs", model, delay)
                    await asyncio.sleep(delay + random.uniform(0, 0.5))
                    continue
                if action == "retry":
                    if response.status_code == 503:
                        overloaded += 1
                        if overloaded >= 2:
                            MODEL_HEALTH.disable(model, OVERLOAD_COOLDOWN_S, summary)
                            failures.append(summary)
                            return None
                    await asyncio.sleep(min(2**attempt, 20) + random.uniform(0, 0.5))
                    continue
                failures.append(summary)
                return None

            data = response.json()
            usage = data.get("usage") or {}
            completion_tokens = int(usage.get("completion_tokens") or 0)
            details = usage.get("completion_tokens_details") or {}
            reasoning_tokens = int(details.get("reasoning_tokens") or 0)
            spent.append(
                llm_usage(
                    node=node,
                    role=role.value,
                    model=model,
                    input_tokens=int(usage.get("prompt_tokens") or 0),
                    output_tokens=max(0, completion_tokens - reasoning_tokens),
                    thinking_tokens=reasoning_tokens,
                    fallback=fallback,
                )
            )
            choice = (data.get("choices") or [{}])[0]
            text = (choice.get("message") or {}).get("content") or ""
            try:
                return schema.model_validate_json(text)
            except ValidationError as err:
                parse_failures += 1
                cut = (
                    " (cut off at the token cap)" if choice.get("finish_reason") == "length" else ""
                )
                failures.append(f"{model}: invalid JSON ({err.error_count()} errors){cut}")
                if parse_failures >= 2:
                    return None
                continue
        failures.append(f"{model}: attempts exhausted")
        return None
