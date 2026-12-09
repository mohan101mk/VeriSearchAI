"""Domain objects shared by the graph, the API and the evals. All immutable."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel, ConfigDict


class Frozen(BaseModel):
    model_config = ConfigDict(frozen=True)


# --------------------------------------------------------------------------- research


class SubQuestion(Frozen):
    id: str  # "Q1"
    question: str
    rationale: str
    search_queries: tuple[str, ...]


WorkerKind = Literal["initial", "remediation"]


class WorkerTask(Frozen):
    task_id: str  # "L0-Q1" / "L1-R2"
    kind: WorkerKind
    loop: int
    sub_question_id: str
    question: str
    queries: tuple[str, ...]
    target_claim_ids: tuple[str, ...] = ()


class SearchHit(Frozen):
    url: str
    title: str
    content: str  # the provider's own extract
    raw_content: str | None = None  # full page text when available
    score: float = 0.0
    published_date: str | None = None
    query: str


class RawFinding(Frozen):
    """A verbatim passage a worker selected, before it gets an S# id."""

    url: str
    title: str
    verbatim_snippet: str
    query: str
    published_date: str | None = None
    quote_verified: bool  # True when the quote was found verbatim in the page text


class WorkerResult(Frozen):
    task_id: str
    kind: WorkerKind
    loop: int
    sub_question_id: str
    question: str
    queries: tuple[str, ...]
    notes: str
    findings: tuple[RawFinding, ...]
    hits_seen: int
    status: Literal["ok", "failed"]
    error: str | None = None


class EvidenceChunk(Frozen):
    """A registry entry. The synthesizer may only cite ids that exist here."""

    source_id: str  # "S1"
    url: str
    title: str
    verbatim_snippet: str
    sub_question_id: str
    sub_question: str
    query: str
    task_id: str
    loop: int
    published_date: str | None = None
    quote_verified: bool = True


# --------------------------------------------------------------------------- audit

# What the auditor concluded about a claim versus its cited snippets.
Verdict = Literal[
    "supported",
    "partially_supported",
    "unsupported",
    "contradicted",
    "misattributed",
    "uncited",
    "fabricated_citation",
    "not_checked",  # the auditor model was unavailable (quota/overload)
]
# What the reader sees.
ClaimStatus = Literal["verified", "needs_check", "conflicting"]


def status_for(verdict: Verdict) -> ClaimStatus:
    match verdict:
        case "supported":
            return "verified"
        case "contradicted":
            return "conflicting"
        case (
            "partially_supported"
            | "unsupported"
            | "misattributed"
            | "uncited"
            | "fabricated_citation"
            | "not_checked"
        ):
            return "needs_check"


class Sentence(Frozen):
    """A citation-bearing unit of the draft. ``text`` is an exact substring of the markdown."""

    sentence_id: int
    text: str
    cited_source_ids: tuple[str, ...]


class AtomicClaim(Frozen):
    claim_id: str  # "C1"
    text: str
    anchor: str  # exact substring of the report markdown (a sentence)
    cited_source_ids: tuple[str, ...]


class ClaimAudit(Frozen):
    claim_id: str
    text: str
    anchor: str
    cited_source_ids: tuple[str, ...]
    verdict: Verdict
    status: ClaimStatus
    reasoning: str
    supporting_quote: str = ""
    supporting_source_id: str | None = None
    suggested_source_id: str | None = None
    audit_loop: int = 0  # the audit pass in which this verdict was produced
    revised: bool = False  # the claim's sentence was rewritten by remediation


class Revision(Frozen):
    """A sentence the remediation pass rewrote. Nothing disappears: the original is kept."""

    loop: int
    edit_id: str
    before: str
    after: str  # "" when the sentence was deleted
    claim_ids: tuple[str, ...]


AuditDecision = Literal["remediate", "finalize"]
HaltReason = Literal[
    "passed", "loop_cap", "budget", "auditor_disabled", "no_claims", "models_unavailable"
]


class AuditRound(Frozen):
    loop: int
    total: int
    verified: int
    needs_check: int
    conflicting: int
    failed_claim_ids: tuple[str, ...]
    decision: AuditDecision
    reason: str


# --------------------------------------------------------------------------- accounting


class UsageEntry(Frozen):
    node: str
    role: str
    kind: Literal["llm", "search"]
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    thinking_tokens: int = 0
    cost_usd: float = 0.0
    fallback: bool = False  # served by a model later in the role's chain

    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens + self.thinking_tokens


Phase = Literal["scope", "research", "synthesis", "audit", "remediation", "finalize"]


@dataclass(frozen=True, slots=True)
class Charged[T]:
    """A value plus the usage it cost to produce."""

    value: T
    usage: tuple[UsageEntry, ...] = field(default_factory=tuple)

    @property
    def cost_usd(self) -> float:
        return sum(u.cost_usd for u in self.usage)

    @property
    def tokens(self) -> int:
        return sum(u.total_tokens for u in self.usage)
