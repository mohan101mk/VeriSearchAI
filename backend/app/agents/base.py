"""The task-level interface every node talks to.

Nodes never build prompts or parse model output themselves; they call one of
these methods. Two implementations exist: ``GeminiAgents`` (real models) and
``MockAgents`` (deterministic, no network). Deterministic guards that must hold
regardless of the model (verbatim checks, citation validation) live in the
nodes, not here.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Protocol

from pydantic import BaseModel

from app.config import DepthProfile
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

# --------------------------------------------------------------------------- model-facing schemas
# Kept flat and simple (str / int / list / Literal) so they translate cleanly
# into Gemini's response_schema.


class PlannedSubQuestion(BaseModel):
    question: str
    rationale: str
    search_queries: list[str]


class ScopeOutput(BaseModel):
    sub_questions: list[PlannedSubQuestion]


class SelectedPassage(BaseModel):
    result_number: int
    verbatim_quote: str


class CompressionOutput(BaseModel):
    passages: list[SelectedPassage]
    notes: str


class ReportDraft(BaseModel):
    title: str
    markdown: str


class ClaimItem(BaseModel):
    sentence_id: int
    claim: str
    cited_source_ids: list[str]


class ClaimExtractionOutput(BaseModel):
    claims: list[ClaimItem]


ModelVerdict = Literal[
    "supported", "partially_supported", "unsupported", "contradicted", "misattributed"
]


class VerdictItem(BaseModel):
    claim_id: str
    verdict: ModelVerdict
    supporting_source_id: str
    supporting_quote: str
    suggested_source_id: str
    reasoning: str


class AuditOutput(BaseModel):
    verdicts: list[VerdictItem]


class RemediationQuery(BaseModel):
    claim_id: str
    search_query: str


class RemediationOutput(BaseModel):
    queries: list[RemediationQuery]


class SentenceRewrite(BaseModel):
    edit_id: str
    replacement: str


class RevisionOutput(BaseModel):
    rewrites: list[SentenceRewrite]


# --------------------------------------------------------------------------- inputs


@dataclass(frozen=True, slots=True)
class EditRequest:
    """One failing sentence the reviser must fix (or delete)."""

    edit_id: str  # "E1"
    sentence: str  # exact text in the draft
    problems: tuple[ClaimAudit, ...]


@dataclass(frozen=True, slots=True)
class Verification:
    """The auditor's verdicts, plus the claims no model could check."""

    output: AuditOutput
    # Claims whose batch failed on every model in the chain (quota, overload).
    unchecked_claim_ids: tuple[str, ...] = ()


class ResearchAgents(Protocol):
    """Every model-backed step of the pipeline."""

    async def plan_scope(
        self, *, query: str, profile: DepthProfile, today: str
    ) -> Charged[ScopeOutput]: ...

    async def compress(
        self, *, task: WorkerTask, hits: list[SearchHit], max_passages: int
    ) -> Charged[CompressionOutput]: ...

    async def synthesize(
        self,
        *,
        query: str,
        sub_questions: list[SubQuestion],
        results: list[WorkerResult],
        registry: list[EvidenceChunk],
        profile: DepthProfile,
        today: str,
    ) -> Charged[ReportDraft]: ...

    async def extract_claims(
        self, *, sentences: list[Sentence]
    ) -> Charged[ClaimExtractionOutput]: ...

    async def verify_claims(
        self, *, claims: list[AtomicClaim], registry: list[EvidenceChunk]
    ) -> Charged[Verification]: ...

    async def plan_remediation(
        self, *, query: str, failures: list[ClaimAudit], registry: list[EvidenceChunk]
    ) -> Charged[RemediationOutput]: ...

    async def revise(
        self,
        *,
        query: str,
        draft: str,
        edits: list[EditRequest],
        registry: list[EvidenceChunk],
    ) -> Charged[RevisionOutput]: ...
