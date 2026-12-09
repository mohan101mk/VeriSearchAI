"""LangGraph state.

Fields written by parallel ``researcher_worker`` branches (and accounting fields
written by every node) use ``operator.add`` reducers so concurrent ``Send``
branches append instead of overwriting each other. Everything else has exactly
one writer node.
"""

from __future__ import annotations

import operator
from typing import Annotated, TypedDict

from app.config import Depth
from app.schemas.domain import (
    AuditDecision,
    AuditRound,
    ClaimAudit,
    EvidenceChunk,
    HaltReason,
    Revision,
    SubQuestion,
    UsageEntry,
    WorkerResult,
    WorkerTask,
)
from app.schemas.report import FinalReport


class ResearchState(TypedDict):
    run_id: str
    query: str
    depth: Depth
    max_budget_usd: float
    max_audit_loops: int
    enable_auditor: bool
    started_at: float  # epoch seconds

    sub_questions: list[SubQuestion]
    pending_tasks: list[WorkerTask]  # supervisor's latest dispatch

    # Appended concurrently by parallel workers / every node.
    worker_results: Annotated[list[WorkerResult], operator.add]
    usage: Annotated[list[UsageEntry], operator.add]
    total_tokens: Annotated[int, operator.add]
    spent_usd: Annotated[float, operator.add]
    audit_rounds: Annotated[list[AuditRound], operator.add]
    revisions: Annotated[list[Revision], operator.add]

    # Single writer each.
    evidence: list[EvidenceChunk]  # the Evidence Registry (synthesizer)
    draft_markdown: str  # synthesizer
    draft_revision: int  # synthesizer
    claim_audits: list[ClaimAudit]  # auditor
    audit_loop_count: int  # auditor: remediation loops triggered so far
    audit_decision: AuditDecision | None  # auditor
    budget_exceeded: bool  # any router-adjacent node
    halt_reason: HaltReason | None
    final_report: FinalReport | None  # finalize


class WorkerState(TypedDict):
    """The isolated context handed to one researcher worker through ``Send``."""

    run_id: str
    task: WorkerTask
    depth: Depth
    known_urls: list[str]


def initial_state(
    *,
    run_id: str,
    query: str,
    depth: Depth,
    max_budget_usd: float,
    max_audit_loops: int,
    started_at: float,
    enable_auditor: bool = True,
) -> ResearchState:
    return ResearchState(
        run_id=run_id,
        query=query,
        depth=depth,
        max_budget_usd=max_budget_usd,
        max_audit_loops=max_audit_loops,
        enable_auditor=enable_auditor,
        started_at=started_at,
        sub_questions=[],
        pending_tasks=[],
        worker_results=[],
        usage=[],
        total_tokens=0,
        spent_usd=0.0,
        audit_rounds=[],
        revisions=[],
        evidence=[],
        draft_markdown="",
        draft_revision=0,
        claim_audits=[],
        audit_loop_count=0,
        audit_decision=None,
        budget_exceeded=False,
        halt_reason=None,
        final_report=None,
    )
