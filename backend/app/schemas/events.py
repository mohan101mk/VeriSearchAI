"""Typed SSE events.

Nodes emit these through LangGraph's custom stream writer; the API layer stamps
``seq`` and ``elapsed_ms`` and serialises them. The frontend mirrors this union
exactly (``frontend/src/types/events.ts``), discriminated on ``type``.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from app.config import Depth
from app.schemas.domain import AuditDecision, ClaimStatus, Phase, Revision, Verdict, WorkerKind
from app.schemas.report import FinalReport


class _Event(BaseModel):
    model_config = ConfigDict(frozen=True)

    seq: int = 0
    elapsed_ms: int = 0


class RunStarted(_Event):
    type: Literal["run_started"] = "run_started"
    run_id: str
    query: str
    depth: Depth
    budget_usd: float
    max_audit_loops: int
    mock_mode: bool
    models: dict[str, str]  # role -> preferred model


class PhaseChange(_Event):
    type: Literal["phase_change"] = "phase_change"
    phase: Phase
    loop: int
    message: str


class SubQuestionView(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    question: str
    rationale: str
    search_queries: list[str]


class ScopePlanned(_Event):
    type: Literal["scope_planned"] = "scope_planned"
    sub_questions: list[SubQuestionView]


class WorkerStarted(_Event):
    type: Literal["worker_started"] = "worker_started"
    worker_id: str
    kind: WorkerKind
    loop: int
    sub_question_id: str
    question: str
    queries: list[str]
    target_claim_ids: list[str]


class SourceFound(_Event):
    type: Literal["source_found"] = "source_found"
    worker_id: str
    query: str
    url: str
    title: str
    preview: str


class WorkerCompleted(_Event):
    type: Literal["worker_completed"] = "worker_completed"
    worker_id: str
    status: Literal["ok", "failed"]
    findings: int
    hits_seen: int
    notes: str
    error: str | None = None


class RegisteredSource(BaseModel):
    model_config = ConfigDict(frozen=True)

    source_id: str
    url: str
    title: str
    worker_id: str
    sub_question_id: str
    snippet: str
    published_date: str | None
    quote_verified: bool


class EvidenceRegistered(_Event):
    type: Literal["evidence_registered"] = "evidence_registered"
    total: int
    added: list[RegisteredSource]


class DraftReady(_Event):
    type: Literal["draft_ready"] = "draft_ready"
    revision: int
    markdown: str
    word_count: int
    edits_applied: int
    revisions: list[Revision]


class ClaimsExtracted(_Event):
    type: Literal["claims_extracted"] = "claims_extracted"
    loop: int
    total: int
    reused: int  # verdicts carried over from an earlier pass (sentence unchanged)


class AuditVerdict(_Event):
    type: Literal["audit_verdict"] = "audit_verdict"
    loop: int
    claim_id: str
    claim_text: str
    anchor: str  # exact sentence in the current draft markdown
    cited_source_ids: list[str]
    verdict: Verdict
    status: ClaimStatus
    reasoning: str
    supporting_quote: str
    supporting_source_id: str | None
    suggested_source_id: str | None
    reused: bool


class AuditSummary(_Event):
    type: Literal["audit_summary"] = "audit_summary"
    loop: int
    total: int
    verified: int
    needs_check: int
    conflicting: int
    decision: AuditDecision
    reason: str


class RemediationTarget(BaseModel):
    model_config = ConfigDict(frozen=True)

    claim_id: str
    claim_text: str
    verdict: Verdict
    search_query: str


class RemediationPlanned(_Event):
    type: Literal["remediation_planned"] = "remediation_planned"
    loop: int
    targets: list[RemediationTarget]


class BudgetUpdate(_Event):
    type: Literal["budget_update"] = "budget_update"
    spent_usd: float
    budget_usd: float
    total_tokens: int
    input_tokens: int
    output_tokens: int
    last_node: str
    last_model: str
    last_cost_usd: float
    fallback: bool


class Notice(_Event):
    type: Literal["notice"] = "notice"
    level: Literal["info", "warning"]
    code: Literal[
        "budget_cap", "loop_cap", "model_fallback", "worker_failed", "mock_mode", "degraded"
    ]
    message: str


class FinalReportEvent(_Event):
    type: Literal["final_report"] = "final_report"
    report: FinalReport


class ErrorEvent(_Event):
    type: Literal["error"] = "error"
    message: str
    recoverable: bool = False


# Emitted by nodes, never sent to clients: the stream adapter folds it into
# a cumulative ``budget_update``.
class UsageRecorded(BaseModel):
    model_config = ConfigDict(frozen=True)

    type: Literal["usage_recorded"] = "usage_recorded"
    node: str
    role: str
    model: str
    input_tokens: int
    output_tokens: int
    thinking_tokens: int
    cost_usd: float
    fallback: bool


ResearchEvent = Annotated[
    RunStarted
    | PhaseChange
    | ScopePlanned
    | WorkerStarted
    | SourceFound
    | WorkerCompleted
    | EvidenceRegistered
    | DraftReady
    | ClaimsExtracted
    | AuditVerdict
    | AuditSummary
    | RemediationPlanned
    | BudgetUpdate
    | Notice
    | FinalReportEvent
    | ErrorEvent,
    Field(discriminator="type"),
]

ResearchEventAdapter: TypeAdapter[ResearchEvent] = TypeAdapter(ResearchEvent)

NodeEmission = ResearchEvent | UsageRecorded
