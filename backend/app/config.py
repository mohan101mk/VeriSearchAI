"""Runtime settings, two-tier model routing, pricing table and depth profiles.

Everything tunable lives here so the graph code never hard-codes a model name,
a price, or a cap.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]

Depth = Literal["quick", "standard", "deep"]
ThinkingLevel = Literal["none", "minimal", "low", "medium", "high"]


class ModelRole(StrEnum):
    """Every LLM call in the system is made on behalf of exactly one role."""

    SCOPE = "scope"
    SUPERVISOR = "supervisor"
    COMPRESSOR = "compressor"
    SYNTHESIZER = "synthesizer"
    CLAIM_EXTRACTOR = "claim_extractor"
    AUDITOR = "auditor"
    JUDGE = "judge"


@dataclass(frozen=True, slots=True)
class ModelPrice:
    """USD per 1M tokens. Thinking tokens are billed at the output rate."""

    input_per_m: float
    output_per_m: float


# Official Gemini Developer API paid-tier prices (Standard, <=200k prompt),
# read from https://aistudio.google.com/docs/pricing on 2026-12-15.
PRICING: dict[str, ModelPrice] = {
    "gemini-3.1-pro-preview": ModelPrice(2.00, 12.00),
    "gemini-3.8-flash": ModelPrice(0.75, 3.75),
    "gemini-3.6-flash": ModelPrice(0.75, 3.75),
    "gemini-3.5-flash-lite": ModelPrice(0.30, 2.50),
}
# Unknown models are metered conservatively at Pro rates rather than at $0.
FALLBACK_PRICE = ModelPrice(2.00, 12.00)


def price_for(model: str) -> ModelPrice:
    return PRICING.get(model, FALLBACK_PRICE)


@dataclass(frozen=True, slots=True)
class DepthProfile:
    name: Depth
    sub_questions: int
    queries_per_sub_question: int
    results_per_query: int
    findings_per_worker: int
    target_words: int
    max_remediation_tasks: int


DEPTH_PROFILES: dict[Depth, DepthProfile] = {
    "quick": DepthProfile("quick", 3, 1, 4, 3, 350, 2),
    "standard": DepthProfile("standard", 4, 1, 5, 4, 600, 3),
    "deep": DepthProfile("deep", 5, 2, 5, 4, 900, 4),
}


def _csv(value: str) -> tuple[str, ...]:
    return tuple(part.strip() for part in value.split(",") if part.strip())


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(REPO_ROOT / ".env", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    google_api_key: SecretStr | None = None
    tavily_api_key: SecretStr | None = None

    # When true (or when a key is missing) every LLM and search call is served
    # by the deterministic mock providers.
    use_mock_providers: bool = False
    mock_latency_scale: float = Field(default=1.0, ge=0.0)
    mock_plant_misattribution: bool = True

    # Two-tier model routing. Each value is a comma-separated fallback chain:
    # the first model that is available and within quota answers.
    # gemini-3.8-flash sits behind 3.6-flash: in testing (Dec 2026) it returned
    # frequent 503 "high demand" errors and very slow responses.
    model_strong_chain: str = (
        "gemini-3.1-pro-preview,gemini-3.6-flash,gemini-3.8-flash,gemini-3.5-flash-lite"
    )
    model_auditor_chain: str = (
        "gemini-3.1-pro-preview,gemini-3.6-flash,gemini-3.8-flash,gemini-3.5-flash-lite"
    )
    model_fast_chain: str = "gemini-3.6-flash,gemini-3.5-flash-lite"
    model_cheap_chain: str = "gemini-3.5-flash-lite,gemini-3.6-flash"
    model_judge_chain: str = "gemini-3.6-flash,gemini-3.5-flash-lite"

    thinking_scope: ThinkingLevel = "low"
    thinking_supervisor: ThinkingLevel = "low"
    thinking_synthesizer: ThinkingLevel = "low"
    thinking_auditor: ThinkingLevel = "medium"
    thinking_claim_extractor: ThinkingLevel = "minimal"
    thinking_compressor: ThinkingLevel = "minimal"
    thinking_judge: ThinkingLevel = "low"

    llm_max_concurrency: int = Field(default=4, ge=1)
    llm_max_attempts: int = Field(default=4, ge=1)
    llm_timeout_s: float = Field(default=90.0, gt=0)
    llm_max_retry_delay_s: float = Field(default=45.0, ge=0)

    # Search
    tavily_cost_per_credit_usd: float = 0.008
    search_raw_content_chars: int = 8000

    # Guardrails
    default_budget_usd: float = 0.30
    min_budget_usd: float = 0.01
    max_budget_usd: float = 1.00
    max_audit_loops: int = 2
    # Remediation triggers when the number of failed claims exceeds this.
    audit_failure_threshold: int = 0
    audit_batch_size: int = 12

    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:8080"

    @field_validator("google_api_key", "tavily_api_key", mode="before")
    @classmethod
    def _blank_key_is_missing(cls, value: object) -> object:
        # "GOOGLE_API_KEY=" copied from .env.example means "no key", not an empty key.
        return None if isinstance(value, str) and not value.strip() else value

    @property
    def mock_mode(self) -> bool:
        return self.use_mock_providers or self.google_api_key is None or self.tavily_api_key is None

    def chain_for(self, role: ModelRole) -> tuple[str, ...]:
        match role:
            case ModelRole.SCOPE | ModelRole.SUPERVISOR | ModelRole.SYNTHESIZER:
                return _csv(self.model_strong_chain)
            case ModelRole.AUDITOR:
                return _csv(self.model_auditor_chain)
            case ModelRole.CLAIM_EXTRACTOR:
                return _csv(self.model_fast_chain)
            case ModelRole.COMPRESSOR:
                return _csv(self.model_cheap_chain)
            case ModelRole.JUDGE:
                return _csv(self.model_judge_chain)

    def thinking_for(self, role: ModelRole) -> ThinkingLevel:
        match role:
            case ModelRole.SCOPE:
                return self.thinking_scope
            case ModelRole.SUPERVISOR:
                return self.thinking_supervisor
            case ModelRole.SYNTHESIZER:
                return self.thinking_synthesizer
            case ModelRole.AUDITOR:
                return self.thinking_auditor
            case ModelRole.CLAIM_EXTRACTOR:
                return self.thinking_claim_extractor
            case ModelRole.COMPRESSOR:
                return self.thinking_compressor
            case ModelRole.JUDGE:
                return self.thinking_judge

    def chain_for_role_name(self, role: str) -> str:
        """Preferred model for a role given by name ('' if the role is unknown)."""
        try:
            chain = self.chain_for(ModelRole(role))
        except ValueError:
            return ""
        return chain[0] if chain else ""

    def primary_models(self) -> dict[str, str]:
        out: dict[str, str] = {}
        for role in ModelRole:
            chain = self.chain_for(role)
            out[role.value] = chain[0] if chain else "unset"
        return out

    def search_cost_usd(self, search_depth: Literal["basic", "advanced"]) -> float:
        credits = 1 if search_depth == "basic" else 2
        return credits * self.tavily_cost_per_credit_usd

    def clamp_budget(self, budget: float | None) -> float:
        value = self.default_budget_usd if budget is None else budget
        return min(max(value, self.min_budget_usd), self.max_budget_usd)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
