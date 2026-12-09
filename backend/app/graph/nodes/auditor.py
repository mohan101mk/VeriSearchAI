"""auditor_node: the Adversarial Citation Auditor.

1. Segment the draft into sentences (deterministic, exact substrings).
2. Re-use verdicts for sentences unchanged since the previous audit pass.
3. Extract atomic claims from new/changed sentences (fast model).
4. Deterministic pre-checks: uncited factual sentences, citations to ids that
   are not in the Evidence Registry.
5. Verify the rest strictly against the cited verbatim snippets (strong model).
6. Deterministic post-guard: a "supported" verdict must quote the cited
   snippet; otherwise it is downgraded.
7. Decide: finalize, or route the failing claims back to the supervisor for
   targeted remediation (bounded by loop and budget caps).
"""

from __future__ import annotations

import re
from typing import Literal

from langgraph.runtime import Runtime

from app.agents.base import AuditOutput, ClaimExtractionOutput
from app.graph.emit import emit, emit_usage
from app.graph.utils.budget import AccountingUpdate, accounting
from app.graph.utils.text import locate_verbatim, segment_markdown, strip_citations, token_coverage
from app.llm.gemini import LLMUnavailableError
from app.runtime import RunContext
from app.schemas.domain import (
    AtomicClaim,
    AuditDecision,
    AuditRound,
    ClaimAudit,
    EvidenceChunk,
    HaltReason,
    Sentence,
    UsageEntry,
    Verdict,
    status_for,
)
from app.schemas.events import AuditSummary, AuditVerdict, ClaimsExtracted, Notice, PhaseChange
from app.schemas.state import ResearchState

QUOTE_DRIFT_TOLERANCE = 0.9


class AuditorUpdate(AccountingUpdate):
    claim_audits: list[ClaimAudit]
    audit_rounds: list[AuditRound]
    audit_decision: AuditDecision
    audit_loop_count: int
    halt_reason: HaltReason | None
    budget_exceeded: bool


def _claim_number(claim_id: str) -> int:
    match = re.search(r"\d+", claim_id)
    return int(match.group()) if match else 0


def claims_from_extraction(
    output: ClaimExtractionOutput, sentences: list[Sentence], *, first_number: int
) -> list[AtomicClaim]:
    """Validate the extractor's output and guarantee every cited sentence is audited."""
    by_id = {s.sentence_id: s for s in sentences}
    order = {s.sentence_id: i for i, s in enumerate(sentences)}
    drafts: list[tuple[int, str, Sentence, tuple[str, ...]]] = []
    covered: set[int] = set()
    for item in output.claims:
        sentence = by_id.get(item.sentence_id)
        text = strip_citations(item.claim).strip()
        if sentence is None or not text:
            continue
        requested = [c.strip().upper().strip("[]") for c in item.cited_source_ids]
        cited = tuple(dict.fromkeys(c for c in requested if c in sentence.cited_source_ids))
        drafts.append(
            (order[sentence.sentence_id], text, sentence, cited or sentence.cited_source_ids)
        )
        covered.add(sentence.sentence_id)
    for sentence in sentences:
        if sentence.cited_source_ids and sentence.sentence_id not in covered:
            # The extractor skipped a cited sentence: audit it whole rather than let it escape.
            drafts.append(
                (order[sentence.sentence_id], strip_citations(sentence.text), sentence,
                 sentence.cited_source_ids)
            )  # fmt: skip
    drafts.sort(key=lambda d: d[0])
    return [
        AtomicClaim(
            claim_id=f"C{first_number + i}", text=text, anchor=s.text, cited_source_ids=cited
        )
        for i, (_, text, s, cited) in enumerate(drafts)
    ]


def precheck(
    claims: list[AtomicClaim], registry: dict[str, EvidenceChunk], *, loop: int
) -> tuple[list[ClaimAudit], list[AtomicClaim]]:
    """Deterministic verdicts that need no model. Returns (decided, still_to_verify)."""
    decided: list[ClaimAudit] = []
    to_verify: list[AtomicClaim] = []
    for claim in claims:
        verdict: Verdict | None = None
        reasoning = ""
        known = tuple(s for s in claim.cited_source_ids if s in registry)
        if not claim.cited_source_ids:
            verdict = "uncited"
            reasoning = "This factual statement carries no citation, so it cannot be checked against any source."
        elif not known:
            verdict = "fabricated_citation"
            reasoning = f"Cites {', '.join(claim.cited_source_ids)}, which do not exist in the Evidence Registry."
        if verdict is not None:
            decided.append(
                ClaimAudit(
                    claim_id=claim.claim_id,
                    text=claim.text,
                    anchor=claim.anchor,
                    cited_source_ids=claim.cited_source_ids,
                    verdict=verdict,
                    status=status_for(verdict),
                    reasoning=reasoning,
                    audit_loop=loop,
                    revised=loop > 0,
                )
            )
        else:
            to_verify.append(
                claim if known == claim.cited_source_ids
                else claim.model_copy(update={"cited_source_ids": known})
            )  # fmt: skip
    return decided, to_verify


def _locate_support(
    quote: str, preferred: str | None, cited: tuple[str, ...], registry: dict[str, EvidenceChunk]
) -> tuple[str, str] | None:
    if not quote:
        return None
    ordered = sorted(cited, key=lambda s: s != preferred)
    for sid in ordered:
        exact = locate_verbatim(quote, registry[sid].verbatim_snippet)
        if exact:
            return sid, exact
    scored = [(sid, token_coverage(quote, registry[sid].verbatim_snippet)) for sid in ordered]
    best = max(scored, key=lambda pair: pair[1], default=None)
    if best is not None and best[1] >= QUOTE_DRIFT_TOLERANCE:
        return best[0], quote
    return None


def apply_verdicts(
    claims: list[AtomicClaim],
    output: AuditOutput,
    registry: dict[str, EvidenceChunk],
    *,
    loop: int,
) -> list[ClaimAudit]:
    verdict_for = {v.claim_id.strip(): v for v in output.verdicts}
    audits: list[ClaimAudit] = []
    for claim in claims:
        item = verdict_for.get(claim.claim_id)
        if item is None:
            audits.append(
                ClaimAudit(
                    claim_id=claim.claim_id,
                    text=claim.text,
                    anchor=claim.anchor,
                    cited_source_ids=claim.cited_source_ids,
                    verdict="unsupported",
                    status="needs_check",
                    reasoning="The auditor returned no verdict for this claim; treated as unverified.",
                    audit_loop=loop,
                    revised=loop > 0,
                )
            )
            continue
        verdict: Verdict = item.verdict
        reasoning = item.reasoning.strip()
        quote = item.supporting_quote.strip()
        supporting = item.supporting_source_id.strip().upper().strip("[]") or None
        suggested = item.suggested_source_id.strip().upper().strip("[]") or None
        if suggested is not None and (
            suggested not in registry or suggested in claim.cited_source_ids
        ):
            suggested = None
        if verdict == "misattributed" and suggested is None:
            verdict = "unsupported"
        if supporting is not None and supporting not in claim.cited_source_ids:
            supporting = None

        if verdict == "supported":
            located = _locate_support(quote, supporting, claim.cited_source_ids, registry)
            if located is None:
                verdict = "partially_supported"
                reasoning = (
                    f"{reasoning} [Guard: the auditor's supporting quote was not found in any "
                    "cited snippet, so the verdict was downgraded.]"
                ).strip()
                supporting = None
            else:
                supporting, quote = located
        elif verdict == "contradicted" and quote and supporting is None:
            located = _locate_support(quote, None, claim.cited_source_ids, registry)
            supporting = located[0] if located else None

        audits.append(
            ClaimAudit(
                claim_id=claim.claim_id,
                text=claim.text,
                anchor=claim.anchor,
                cited_source_ids=claim.cited_source_ids,
                verdict=verdict,
                status=status_for(verdict),
                reasoning=reasoning or "No reasoning returned.",
                supporting_quote=quote if supporting else "",
                supporting_source_id=supporting,
                suggested_source_id=suggested,
                audit_loop=loop,
                revised=loop > 0,
            )
        )
    return audits


def unchecked_audits(claims: list[AtomicClaim], *, loop: int) -> list[ClaimAudit]:
    """Claims no auditor model could check: marked, never silently passed."""
    return [
        ClaimAudit(
            claim_id=claim.claim_id,
            text=claim.text,
            anchor=claim.anchor,
            cited_source_ids=claim.cited_source_ids,
            verdict="not_checked",
            status="needs_check",
            reasoning=(
                "Not checked: every auditor model was unavailable (rate limit, quota or "
                "overload), so this claim is unverified."
            ),
            audit_loop=loop,
            revised=loop > 0,
        )
        for claim in claims
    ]


def decide(
    audits: list[ClaimAudit],
    *,
    loop: int,
    max_loops: int,
    threshold: int,
    spent_usd: float,
    budget_usd: float,
) -> tuple[AuditDecision, HaltReason | None, str]:
    failed = sum(1 for a in audits if a.status != "verified")
    unchecked = sum(1 for a in audits if a.verdict == "not_checked")
    if not audits:
        return "finalize", "no_claims", "The draft contains no checkable claims."
    if failed <= threshold:
        return "finalize", "passed", f"All {len(audits)} claims passed the audit."
    if unchecked:
        # Re-research cannot help when the models that would verify the fix are down.
        return (
            "finalize",
            "models_unavailable",
            f"{unchecked} claim(s) could not be checked because the auditor models were "
            "unavailable; they are marked as needing a check.",
        )
    if loop >= max_loops:
        return (
            "finalize",
            "loop_cap",
            f"{failed} claim(s) still flagged after {loop} remediation loop(s); loop cap reached.",
        )
    if spent_usd >= budget_usd:
        return (
            "finalize",
            "budget",
            f"{failed} claim(s) flagged but the ${budget_usd:.2f} budget is spent.",
        )
    return "remediate", None, f"{failed} of {len(audits)} claims flagged; re-researching them."


async def auditor_node(state: ResearchState, runtime: Runtime[RunContext]) -> AuditorUpdate:
    ctx = runtime.context
    settings = ctx.settings
    loop = state["audit_loop_count"]
    registry = {c.source_id: c for c in state["evidence"]}
    emit(
        PhaseChange(
            phase="audit",
            loop=loop,
            message="Extracting atomic claims and checking each citation against its verbatim snippet",
        )
    )

    sentences = segment_markdown(state["draft_markdown"])
    previous: dict[str, list[ClaimAudit]] = {}
    for audit in state["claim_audits"]:
        previous.setdefault(audit.anchor, []).append(audit)
    carried = [a for s in sentences for a in previous.get(s.text, [])]
    fresh = [s for s in sentences if s.text not in previous]
    first_number = 1 + max((_claim_number(a.claim_id) for a in state["claim_audits"]), default=0)

    usage: list[UsageEntry] = []
    new_claims: list[AtomicClaim] = []
    if fresh:
        try:
            extraction = await ctx.agents.extract_claims(sentences=fresh)
            usage.extend(extraction.usage)
            emit_usage(extraction.usage)
            extracted = extraction.value
        except LLMUnavailableError:
            # Every cited sentence is still audited, whole, by claims_from_extraction.
            emit(
                Notice(
                    level="warning",
                    code="degraded",
                    message="Claim extractor unavailable; auditing each cited sentence whole.",
                )
            )
            extracted = ClaimExtractionOutput(claims=[])
        new_claims = claims_from_extraction(extracted, fresh, first_number=first_number)
    emit(ClaimsExtracted(loop=loop, total=len(carried) + len(new_claims), reused=len(carried)))

    decided, to_verify = precheck(new_claims, registry, loop=loop)
    verified: list[ClaimAudit] = []
    if to_verify:
        try:
            verification = await ctx.agents.verify_claims(
                claims=to_verify, registry=state["evidence"]
            )
        except LLMUnavailableError:
            verified = unchecked_audits(to_verify, loop=loop)
        else:
            usage.extend(verification.usage)
            emit_usage(verification.usage)
            skipped = set(verification.value.unchecked_claim_ids)
            checked = [c for c in to_verify if c.claim_id not in skipped]
            verified = apply_verdicts(
                checked, verification.value.output, registry, loop=loop
            ) + unchecked_audits([c for c in to_verify if c.claim_id in skipped], loop=loop)

    position = {s.text: i for i, s in enumerate(sentences)}
    audits = sorted(
        [*carried, *decided, *verified],
        key=lambda a: (position.get(a.anchor, len(position)), _claim_number(a.claim_id)),
    )
    reused_ids = {a.claim_id for a in carried}
    for audit in audits:
        emit(
            AuditVerdict(
                loop=loop,
                claim_id=audit.claim_id,
                claim_text=audit.text,
                anchor=audit.anchor,
                cited_source_ids=list(audit.cited_source_ids),
                verdict=audit.verdict,
                status=audit.status,
                reasoning=audit.reasoning,
                supporting_quote=audit.supporting_quote,
                supporting_source_id=audit.supporting_source_id,
                suggested_source_id=audit.suggested_source_id,
                reused=audit.claim_id in reused_ids,
            )
        )

    spent = state["spent_usd"] + sum(u.cost_usd for u in usage)
    decision, halt, reason = decide(
        audits,
        loop=loop,
        max_loops=state["max_audit_loops"],
        threshold=settings.audit_failure_threshold,
        spent_usd=spent,
        budget_usd=state["max_budget_usd"],
    )
    counts = {
        status: sum(1 for a in audits if a.status == status)
        for status in ("verified", "needs_check", "conflicting")
    }
    audit_round = AuditRound(
        loop=loop,
        total=len(audits),
        verified=counts["verified"],
        needs_check=counts["needs_check"],
        conflicting=counts["conflicting"],
        failed_claim_ids=tuple(a.claim_id for a in audits if a.status != "verified"),
        decision=decision,
        reason=reason,
    )
    emit(
        AuditSummary(
            loop=loop,
            total=audit_round.total,
            verified=audit_round.verified,
            needs_check=audit_round.needs_check,
            conflicting=audit_round.conflicting,
            decision=decision,
            reason=reason,
        )
    )
    if halt in ("loop_cap", "budget", "models_unavailable"):
        emit(
            Notice(
                level="warning",
                code=(
                    "loop_cap"
                    if halt == "loop_cap"
                    else "budget_cap"
                    if halt == "budget"
                    else "degraded"
                ),
                message=reason,
            )
        )
    return AuditorUpdate(
        claim_audits=audits,
        audit_rounds=[audit_round],
        audit_decision=decision,
        audit_loop_count=loop + 1 if decision == "remediate" else loop,
        halt_reason=halt,
        budget_exceeded=halt == "budget",
        **accounting(usage),
    )


def route_after_audit(state: ResearchState) -> Literal["supervisor", "finalize"]:
    return "supervisor" if state["audit_decision"] == "remediate" else "finalize"
