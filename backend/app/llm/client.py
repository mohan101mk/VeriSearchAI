"""Model client: per-role fallback chains across providers.

Each role (see ``ModelRole``) has a chain of models; a model id with a
``groq:`` prefix is served by Groq, anything else by Gemini. A call walks the
chain, skipping models that are benched in ``MODEL_HEALTH`` or whose provider
has no key, until one returns valid structured output. Pooling two free tiers
this way means a run carries on when one provider's daily quota runs out.
"""

from __future__ import annotations

import asyncio

from pydantic import BaseModel

from app.config import ModelRole, Settings
from app.llm.base import (
    LAST_RESORT_WAIT_S,
    MODEL_HEALTH,
    LLMCall,
    LLMUnavailableError,
    ProviderBackend,
    log,
)
from app.llm.groq import is_groq_model
from app.schemas.domain import UsageEntry


class LLMClient:
    def __init__(
        self,
        settings: Settings,
        *,
        gemini: ProviderBackend | None = None,
        groq: ProviderBackend | None = None,
    ) -> None:
        self._settings = settings
        if gemini is None and settings.google_api_key is not None:
            from app.llm.gemini import GeminiBackend

            gemini = GeminiBackend(settings)
        if groq is None and settings.groq_api_key is not None:
            from app.llm.groq import GroqBackend

            groq = GroqBackend(settings)
        self._gemini = gemini
        self._groq = groq

    def _backend_for(self, model: str) -> tuple[str, ProviderBackend | None]:
        if is_groq_model(model):
            return "groq", self._groq
        return "gemini", self._gemini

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
        usable: list[tuple[int, str, ProviderBackend]] = []
        for model in chain:
            provider, backend = self._backend_for(model)
            if backend is None:
                failures.append(f"{model}: no {provider} key")
                continue
            # Positions count only models this configuration can call, so a
            # keyless Groq entry at the head of a chain doesn't make every
            # answer look like a fallback.
            position = len(usable)
            usable.append((position, model, backend))
            if not MODEL_HEALTH.available(model):
                failures.append(f"{model}: disabled")
                continue
            result = await backend.attempt(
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
        if usable:
            wait, position, model, backend = min(
                ((MODEL_HEALTH.seconds_until_available(m), i, m, b) for i, m, b in usable),
                key=lambda option: (option[0], option[1]),
            )
            if wait <= LAST_RESORT_WAIT_S:
                log.warning(
                    "%s: every model benched; waiting %.0fs for %s", role.value, wait, model
                )
                await asyncio.sleep(wait)
                result = await backend.attempt(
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
