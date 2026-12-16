"""Shared pieces of the model layer: errors, call results, model health and gates.

Provider backends (``gemini.py``, ``groq.py``) make single-model attempts;
``client.py`` walks a role's fallback chain across them.
"""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass
from typing import Protocol

from pydantic import BaseModel

from app.config import ModelRole, ThinkingLevel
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


OVERLOAD_COOLDOWN_S = 60.0
# A model out of its daily quota (or unavailable to this key) sits out an hour.
QUOTA_COOLDOWN_S = 3600.0

# When every model in a chain is benched but one only briefly (an overload
# cooldown, not a daily quota), waiting for it beats failing the step.
LAST_RESORT_WAIT_S = 75.0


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

_semaphores: dict[tuple[str, int], asyncio.Semaphore] = {}


def semaphore(provider: str, limit: int) -> asyncio.Semaphore:
    """One concurrency gate per provider and event loop (free-tier RPM is shared by all calls)."""
    key = (provider, id(asyncio.get_running_loop()))
    sem = _semaphores.get(key)
    if sem is None:
        sem = asyncio.Semaphore(limit)
        _semaphores[key] = sem
    return sem


class ProviderBackend(Protocol):
    """Makes one model's attempts at a structured call.

    Returns the parsed output, or None after recording why in ``failures``
    (and benching the model in ``MODEL_HEALTH`` when it should sit out).
    Every billed attempt is appended to ``spent``.
    """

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
    ) -> T | None: ...
