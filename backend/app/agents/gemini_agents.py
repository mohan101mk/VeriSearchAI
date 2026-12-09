"""Model-backed implementation of ``ResearchAgents`` on top of ``GeminiClient``."""

from __future__ import annotations

import asyncio

from pydantic import BaseModel

from app.agents import prompts
from app.agents.base import (
    AuditOutput,
    ClaimExtractionOutput,
    CompressionOutput,
    EditRequest,
    RemediationOutput,
    ReportDraft,
    RevisionOutput,
    ScopeOutput,
)
from app.config import DepthProfile, ModelRole, Settings
from app.llm.gemini import GeminiClient
from app.schemas.domain import (
    AtomicClaim,
    Charged,
    ClaimAudit,
    EvidenceChunk,
    SearchHit,
    Sentence,
    SubQuestion,
    WorkerResult,
    WorkerTask,
)


class GeminiAgents:
    def __init__(self, settings: Settings, client: GeminiClient | None = None) -> None:
        self._settings = settings
        self._llm = client or GeminiClient(settings)

    async def _call[T: BaseModel](
        self, role: ModelRole, node: str, prompt: prompts.Prompt, schema: type[T]
    ) -> Charged[T]:
        system, user = prompt
        result = await self._llm.structured(
            role=role, node=node, system=system, prompt=user, schema=schema
        )
        return Charged(value=result.parsed, usage=result.usage)

    async def plan_scope(
        self, *, query: str, profile: DepthProfile, today: str
    ) -> Charged[ScopeOutput]:
        return await self._call(
            ModelRole.SCOPE, "scope", prompts.scope_prompt(query, profile, today), ScopeOutput
        )

    async def compress(
        self, *, task: WorkerTask, hits: list[SearchHit], max_passages: int
    ) -> Charged[CompressionOutput]:
        return await self._call(
            ModelRole.COMPRESSOR,
            "researcher_worker",
            prompts.compress_prompt(task, hits, max_passages),
            CompressionOutput,
        )

    async def synthesize(
        self,
        *,
        query: str,
        sub_questions: list[SubQuestion],
        results: list[WorkerResult],
        registry: list[EvidenceChunk],
        profile: DepthProfile,
        today: str,
    ) -> Charged[ReportDraft]:
        return await self._call(
            ModelRole.SYNTHESIZER,
            "synthesizer",
            prompts.synth_prompt(query, sub_questions, results, registry, profile, today),
            ReportDraft,
        )

    async def extract_claims(self, *, sentences: list[Sentence]) -> Charged[ClaimExtractionOutput]:
        return await self._call(
            ModelRole.CLAIM_EXTRACTOR,
            "auditor",
            prompts.extract_prompt(sentences),
            ClaimExtractionOutput,
        )

    async def verify_claims(
        self, *, claims: list[AtomicClaim], registry: list[EvidenceChunk]
    ) -> Charged[AuditOutput]:
        size = self._settings.audit_batch_size
        batches = [claims[i : i + size] for i in range(0, len(claims), size)]
        results = await asyncio.gather(
            *(
                self._call(
                    ModelRole.AUDITOR, "auditor", prompts.audit_prompt(batch, registry), AuditOutput
                )
                for batch in batches
            )
        )
        verdicts = [v for r in results for v in r.value.verdicts]
        usage = tuple(u for r in results for u in r.usage)
        return Charged(value=AuditOutput(verdicts=verdicts), usage=usage)

    async def plan_remediation(
        self, *, query: str, failures: list[ClaimAudit], registry: list[EvidenceChunk]
    ) -> Charged[RemediationOutput]:
        return await self._call(
            ModelRole.SUPERVISOR,
            "supervisor",
            prompts.remediation_prompt(query, failures),
            RemediationOutput,
        )

    async def revise(
        self,
        *,
        query: str,
        draft: str,
        edits: list[EditRequest],
        registry: list[EvidenceChunk],
    ) -> Charged[RevisionOutput]:
        return await self._call(
            ModelRole.SYNTHESIZER,
            "synthesizer",
            prompts.revise_prompt(query, draft, edits, registry),
            RevisionOutput,
        )
