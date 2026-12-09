"""Gemini client with per-role fallback chains, quota circuit-breaking and exact metering.

Each role (see ``ModelRole``) has a chain of models. A call walks the chain:

* 429 with a daily / zero quota -> the model is disabled for a while, try the next one;
* 429 with a short ``retryDelay`` or 5xx / timeouts -> back off and retry the same model;
* 404 / 403 -> model unavailable for this key, disable it and move on;
* unparseable structured output -> retry once, then move on.

Every successful call returns the exact token counts the API reported
(prompt, candidates and thinking tokens), priced from ``config.PRICING``.
"""

from __future__ import annotations

import asyncio
import logging
import random
import re
import time
from dataclasses import dataclass
from typing import Final

import httpx
from google import genai
from google.genai import errors as genai_errors
from google.genai import types
from pydantic import BaseModel, ValidationError

from app.config import ModelRole, Settings, ThinkingLevel
from app.graph.utils.budget import llm_usage
from app.schemas.domain import UsageEntry

log = logging.getLogger("verisearch.llm")


class LLMUnavailableError(RuntimeError):
    """Every model in a role's chain failed. Not retried by node RetryPolicies."""


class TransientLLMError(RuntimeError):
    """A transient failure worth a node-level retry."""


@dataclass(frozen=True, slots=True)
class LLMCall[T: BaseModel]:
    parsed: T
    # Every billed attempt, including ones whose output failed validation.
    usage: tuple[UsageEntry, ...]


_THINKING: Final[dict[ThinkingLevel, types.ThinkingLevel | None]] = {
    "none": None,
    "minimal": types.ThinkingLevel.MINIMAL,
    "low": types.ThinkingLevel.LOW,
    "medium": types.ThinkingLevel.MEDIUM,
    "high": types.ThinkingLevel.HIGH,
}

OVERLOAD_COOLDOWN_S = 60.0

_RETRY_DELAY_RE = re.compile(r"retryDelay'?\"?\s*[:=]\s*'?\"?(\d+(?:\.\d+)?)s")


class _ModelHealth:
    """Process-wide memory of models that are out of quota or unavailable."""

    def __init__(self) -> None:
        self._disabled_until: dict[str, float] = {}

    def available(self, model: str) -> bool:
        until = self._disabled_until.get(model)
        return until is None or until <= time.monotonic()

    def disable(self, model: str, seconds: float, why: str) -> None:
        log.warning("disabling %s for %.0fs: %s", model, seconds, why)
        self._disabled_until[model] = time.monotonic() + seconds

    def seconds_until_available(self, model: str) -> float:
        until = self._disabled_until.get(model)
        return 0.0 if until is None else max(0.0, until - time.monotonic())

    def reset(self) -> None:
        self._disabled_until.clear()


MODEL_HEALTH = _ModelHealth()

# When every model in a chain is benched but one only briefly (an overload
# cooldown, not a daily quota), waiting for it beats failing the step.
LAST_RESORT_WAIT_S = 75.0

_semaphores: dict[int, asyncio.Semaphore] = {}


def _semaphore(limit: int) -> asyncio.Semaphore:
    """One concurrency gate per event loop (free-tier RPM is shared by all calls)."""
    loop_id = id(asyncio.get_running_loop())
    sem = _semaphores.get(loop_id)
    if sem is None:
        sem = asyncio.Semaphore(limit)
        _semaphores[loop_id] = sem
    return sem


def _classify_client_error(err: genai_errors.APIError) -> tuple[str, float]:
    """Return (action, delay_s) where action is 'retry', 'skip' or 'fatal'."""
    message = str(err)
    code = err.code
    if code == 429:
        if "limit: 0" in message or "PerDay" in message or "per day" in message.lower():
            return "skip_long", 0.0
        match = _RETRY_DELAY_RE.search(message)
        return "retry", float(match.group(1)) if match else 0.0
    if code in (404, 403):
        return "skip_long", 0.0
    if code == 400 and "thinking" in message.lower():
        return "no_thinking", 0.0
    if code in (408, 409, 500, 502, 503, 504):
        return "retry", 0.0
    return "fatal", 0.0


class GeminiClient:
    def __init__(self, settings: Settings) -> None:
        if settings.google_api_key is None:
            raise ValueError("GOOGLE_API_KEY is not set")
        self._settings = settings
        self._client = genai.Client(
            api_key=settings.google_api_key.get_secret_value(),
            http_options=types.HttpOptions(
                api_version="v1beta", timeout=int(settings.llm_timeout_s * 1000)
            ),
        )

    async def structured[T: BaseModel](
        self,
        *,
        role: ModelRole,
        node: str,
        system: str,
        prompt: str,
        schema: type[T],
    ) -> LLMCall[T]:
        chain = self._settings.chain_for(role)
        thinking = self._settings.thinking_for(role)
        failures: list[str] = []
        spent: list[UsageEntry] = []
        for position, model in enumerate(chain):
            if not MODEL_HEALTH.available(model):
                failures.append(f"{model}: disabled")
                continue
            result = await self._try_model(
                model=model,
                role=role,
                node=node,
                system=system,
                prompt=prompt,
                schema=schema,
                thinking=thinking,
                fallback=position > 0,
                failures=failures,
                spent=spent,
            )
            if result is not None:
                return LLMCall(parsed=result, usage=tuple(spent))

        # Last resort: wait out the shortest overload cooldown, then try that model once more.
        waits = [(MODEL_HEALTH.seconds_until_available(m), i, m) for i, m in enumerate(chain)]
        wait, position, model = min(waits)
        if wait <= LAST_RESORT_WAIT_S:
            log.warning("%s: every model benched; waiting %.0fs for %s", role.value, wait, model)
            await asyncio.sleep(wait)
            result = await self._try_model(
                model=model,
                role=role,
                node=node,
                system=system,
                prompt=prompt,
                schema=schema,
                thinking=thinking,
                fallback=position > 0,
                failures=failures,
                spent=spent,
            )
            if result is not None:
                return LLMCall(parsed=result, usage=tuple(spent))
        raise LLMUnavailableError(f"all models failed for {role.value}: " + "; ".join(failures))

    async def _try_model[T: BaseModel](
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
        use_thinking = thinking
        parse_failures = 0
        overloaded = 0
        for attempt in range(settings.llm_max_attempts):
            config = types.GenerateContentConfig(
                system_instruction=system,
                response_mime_type="application/json",
                response_schema=schema,
                thinking_config=(
                    types.ThinkingConfig(thinking_level=_THINKING[use_thinking])
                    if _THINKING[use_thinking] is not None
                    else None
                ),
            )
            try:
                async with _semaphore(settings.llm_max_concurrency):
                    response = await self._client.aio.models.generate_content(
                        model=model, contents=prompt, config=config
                    )
            except genai_errors.APIError as err:
                action, delay = _classify_client_error(err)
                summary = f"{model}: {err.code} {str(err)[:140]}"
                if action == "skip_long":
                    MODEL_HEALTH.disable(model, 3600, summary)
                    failures.append(summary)
                    return None
                if action == "no_thinking" and use_thinking != "none":
                    use_thinking = "none"
                    continue
                if action == "fatal":
                    failures.append(summary)
                    return None
                if delay > settings.llm_max_retry_delay_s:
                    MODEL_HEALTH.disable(model, delay, summary)
                    failures.append(summary)
                    return None
                if err.code == 503:
                    # "Model is experiencing high demand": fail over fast instead of
                    # queueing behind an overloaded model, and park it briefly.
                    overloaded += 1
                    if overloaded >= 2:
                        MODEL_HEALTH.disable(model, OVERLOAD_COOLDOWN_S, summary)
                        failures.append(summary)
                        return None
                wait = max(delay, min(2**attempt, 20)) + random.uniform(0, 0.5)
                log.info("retrying %s in %.1fs (%s)", model, wait, summary)
                await asyncio.sleep(wait)
                continue
            except (TimeoutError, OSError, httpx.TransportError) as err:
                failures.append(f"{model}: {type(err).__name__}")
                if isinstance(err, TimeoutError | httpx.TimeoutException):
                    # A model that times out once will likely do so again: move on.
                    MODEL_HEALTH.disable(model, OVERLOAD_COOLDOWN_S, "timeout")
                    return None
                await asyncio.sleep(min(2**attempt, 20))
                continue

            meta = response.usage_metadata
            input_tokens = (meta.prompt_token_count or 0) if meta else 0
            output_tokens = (meta.candidates_token_count or 0) if meta else 0
            thinking_tokens = (meta.thoughts_token_count or 0) if meta else 0
            usage = llm_usage(
                node=node,
                role=role.value,
                model=model,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                thinking_tokens=thinking_tokens,
                fallback=fallback,
            )
            spent.append(usage)
            text = response.text or ""
            try:
                parsed = schema.model_validate_json(text)
            except ValidationError as err:
                parse_failures += 1
                failures.append(f"{model}: invalid JSON ({err.error_count()} errors)")
                if parse_failures >= 2:
                    return None
                continue
            return parsed
        failures.append(f"{model}: attempts exhausted")
        return None
