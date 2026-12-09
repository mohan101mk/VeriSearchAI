"""finalize_node: attach claim badges, downgrade unverified claims, compute metrics."""

from __future__ import annotations

import time
from collections import Counter
from typing import TypedDict

from app.graph.emit import emit
from app.graph.utils.budget import over_budget
from app.graph.utils.text import first_heading, parse_citations
from app.schemas.domain import ClaimAudit, ClaimStatus, EvidenceChunk, HaltReason
from app.schemas.events import FinalReportEvent, PhaseChange
from app.schemas.report import FinalReport, ReportMetrics, SourceEntry
from app.schemas.state import ResearchState

_SEVERITY: dict[ClaimStatus, int] = {"verified": 0, "needs_check": 1, "conflicting": 2}
_MARKERS: dict[ClaimStatus, str] = {
    "verified": "",
    "needs_check": " *[⚠ unverified]*",
    "conflicting": " *[⚠ conflicting evidence]*",
}


class FinalizeUpdate(TypedDict):
    final_report: FinalReport
    budget_exceeded: bool
    halt_reason: HaltReason


def resolve_halt_reason(state: ResearchState) -> HaltReason:
    if state["halt_reason"] is not None:
        return state["halt_reason"]
    if over_budget(state):
        return "budget"
    if not state["enable_auditor"]:
        return "auditor_disabled"
    return "passed"


def sentence_status(audits: list[ClaimAudit]) -> dict[str, ClaimStatus]:
    """Worst status per anchor sentence."""
    worst: dict[str, ClaimStatus] = {}
    for audit in audits:
        current = worst.get(audit.anchor, "verified")
        if _SEVERITY[audit.status] >= _SEVERITY[current]:
            worst[audit.anchor] = audit.status
    return worst


def annotate(markdown: str, audits: list[ClaimAudit], sources: list[SourceEntry]) -> str:
    """The export version: flagged sentences carry an inline marker, plus an audit appendix."""
    annotated = markdown
    for anchor, status in sentence_status(audits).items():
        marker = _MARKERS[status]
        if marker and anchor in annotated:
            annotated = annotated.replace(anchor, anchor + marker, 1)
    lines = [annotated.rstrip(), "", "---", "", "## Citation audit", ""]
    if audits:
        counts = Counter(a.status for a in audits)
        lines.append(
            f"{len(audits)} atomic claims checked against verbatim source snippets: "
            f"{counts['verified']} verified, {counts['needs_check']} need checking, "
            f"{counts['conflicting']} conflicting."
        )
        lines.append("")
        for a in audits:
            if a.status != "verified":
                cites = "".join(f"[{s}]" for s in a.cited_source_ids) or "(uncited)"
                lines.append(
                    f"- **{a.claim_id}** ({a.verdict.replace('_', ' ')}) {a.text} {cites}: {a.reasoning}"
                )
    else:
        lines.append("This report was not audited.")
    lines += ["", "## Sources", ""]
    for s in sources:
        if s.cited:
            lines.append(f"- **[{s.source_id}]** [{s.title}]({s.url}): “{s.verbatim_snippet}”")
    return "\n".join(lines).rstrip() + "\n"


def build_sources(registry: list[EvidenceChunk], markdown: str) -> list[SourceEntry]:
    counts = Counter(sid for line in markdown.splitlines() for sid in parse_citations(line))
    return [
        SourceEntry(
            source_id=c.source_id,
            url=c.url,
            title=c.title,
            verbatim_snippet=c.verbatim_snippet,
            sub_question=c.sub_question,
            published_date=c.published_date,
            quote_verified=c.quote_verified,
            cited=counts[c.source_id] > 0,
            citation_count=counts[c.source_id],
        )
        for c in registry
    ]


def notice_for(halt: HaltReason, state: ResearchState, flagged: int) -> str | None:
    match halt:
        case "budget":
            return f"Stopped at the ${state['max_budget_usd']:.2f} budget cap. " + (
                f"{flagged} claim(s) remain flagged."
                if state["draft_markdown"]
                else "The cap was reached before a report could be written."
            )
        case "loop_cap":
            return (
                f"Audit loop limit reached; {flagged} claim(s) remain flagged for manual checking."
            )
        case "auditor_disabled":
            return "The citation auditor was disabled for this run; claims are unverified."
        case "models_unavailable":
            return (
                "The language models ran out of capacity (rate limit, quota or overload) "
                "during this run. "
                + (
                    f"{flagged} claim(s) could not be fully checked and are marked."
                    if flagged
                    else "What could be produced is shown, unaudited."
                )
            )
        case "no_claims" | "passed":
            return None


def finalize_node(state: ResearchState) -> FinalizeUpdate:
    emit(
        PhaseChange(
            phase="finalize",
            loop=state["audit_loop_count"],
            message="Attaching verification badges",
        )
    )
    halt = resolve_halt_reason(state)
    audits = state["claim_audits"] if state["enable_auditor"] else []
    markdown = state["draft_markdown"] or (
        f"# {state['query'].strip().rstrip('?')}\n\nNo report was written before the run stopped.\n"
    )
    sources = build_sources(state["evidence"], markdown)
    counts = Counter(a.status for a in audits)
    flagged = counts["needs_check"] + counts["conflicting"]
    models_used: dict[str, str] = {}
    for entry in state["usage"]:
        if entry.kind == "llm":
            models_used[entry.role] = entry.model

    metrics = ReportMetrics(
        faithfulness_score=round(counts["verified"] / len(audits), 4) if audits else 0.0,
        total_claims=len(audits),
        verified=counts["verified"],
        needs_check=counts["needs_check"],
        conflicting=counts["conflicting"],
        revised_claims=sum(1 for a in audits if a.revised),
        audit_loops=state["audit_loop_count"],
        sources_found=len(sources),
        sources_cited=sum(1 for s in sources if s.cited),
        spent_usd=round(state["spent_usd"], 6),
        budget_usd=state["max_budget_usd"],
        total_tokens=state["total_tokens"],
        elapsed_s=round(time.time() - state["started_at"], 2),
        budget_exceeded=halt == "budget" or state["budget_exceeded"],
        audited=bool(state["enable_auditor"] and state["audit_rounds"]),
        halt_reason=halt,
    )
    report = FinalReport(
        run_id=state["run_id"],
        query=state["query"],
        depth=state["depth"],
        title=first_heading(markdown) or state["query"],
        markdown=markdown,
        annotated_markdown=annotate(markdown, audits, sources),
        claims=tuple(audits),
        sources=tuple(sources),
        audit_rounds=tuple(state["audit_rounds"]),
        revisions=tuple(state["revisions"]),
        metrics=metrics,
        models_used=models_used,
        notice=notice_for(halt, state, flagged),
    )
    emit(FinalReportEvent(report=report))
    return FinalizeUpdate(
        final_report=report, budget_exceeded=metrics.budget_exceeded, halt_reason=halt
    )
