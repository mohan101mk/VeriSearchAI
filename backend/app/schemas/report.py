"""The final, audited report and its summary metrics."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict

from app.config import Depth
from app.schemas.domain import AuditRound, ClaimAudit, HaltReason, Revision


class SourceEntry(BaseModel):
    model_config = ConfigDict(frozen=True)

    source_id: str
    url: str
    title: str
    verbatim_snippet: str
    sub_question: str
    published_date: str | None
    quote_verified: bool
    cited: bool
    citation_count: int


class ReportMetrics(BaseModel):
    model_config = ConfigDict(frozen=True)

    faithfulness_score: float  # verified claims / total claims (0..1)
    total_claims: int
    verified: int
    needs_check: int
    conflicting: int
    revised_claims: int
    audit_loops: int
    sources_found: int
    sources_cited: int
    spent_usd: float
    budget_usd: float
    total_tokens: int
    elapsed_s: float
    budget_exceeded: bool
    audited: bool
    halt_reason: HaltReason


class FinalReport(BaseModel):
    model_config = ConfigDict(frozen=True)

    run_id: str
    query: str
    depth: Depth
    title: str
    markdown: str  # clean report with [S#] citations
    annotated_markdown: str  # export version: unverified claims downgraded inline + audit appendix
    claims: tuple[ClaimAudit, ...]
    sources: tuple[SourceEntry, ...]
    audit_rounds: tuple[AuditRound, ...]
    revisions: tuple[Revision, ...]
    metrics: ReportMetrics
    models_used: dict[str, str]  # role -> model that actually answered (last call)
    notice: str | None = None
