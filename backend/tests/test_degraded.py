"""Model outages (free-tier quota, overload) degrade a run; they never crash it."""

from __future__ import annotations

from app.agents.base import (
    AuditOutput,
    ClaimExtractionOutput,
    EditRequest,
    RemediationOutput,
    ReportDraft,
    RevisionOutput,
    ScopeOutput,
    VerdictItem,
    Verification,
)
from app.agents.mock_agents import MockAgents
from app.config import DepthProfile
from app.graph.nodes.auditor import auditor_node
from app.llm.gemini import LLMUnavailableError
from app.schemas.domain import (
    AtomicClaim,
    Charged,
    ClaimAudit,
    EvidenceChunk,
    Sentence,
    SubQuestion,
    WorkerResult,
)
from app.schemas.events import ErrorEvent, FinalReportEvent, Notice

from .conftest import Runner, chunk, make_context, make_state, mock_settings, runtime_for

NORWAY = "Norway's heat pump sales rose 12% in 2023, driven by electricity price support."
JAPAN = "Japan installed 1.2 million residential heat pumps in 2022, a national record."


def _down(role: str) -> LLMUnavailableError:
    return LLMUnavailableError(f"all models failed for {role}: 429 quota exhausted")


class _NoModels(MockAgents):
    """Search works, every language model is out of quota."""

    async def plan_scope(
        self, *, query: str, profile: DepthProfile, today: str
    ) -> Charged[ScopeOutput]:
        raise _down("scope")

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
        raise _down("synthesizer")

    async def extract_claims(self, *, sentences: list[Sentence]) -> Charged[ClaimExtractionOutput]:
        raise _down("claim_extractor")

    async def verify_claims(
        self, *, claims: list[AtomicClaim], registry: list[EvidenceChunk]
    ) -> Charged[Verification]:
        raise _down("auditor")


class _AuditorDown(MockAgents):
    async def verify_claims(
        self, *, claims: list[AtomicClaim], registry: list[EvidenceChunk]
    ) -> Charged[Verification]:
        raise _down("auditor")


class _HalfAudited(MockAgents):
    """One batch answered, the other ran out of quota."""

    async def verify_claims(
        self, *, claims: list[AtomicClaim], registry: list[EvidenceChunk]
    ) -> Charged[Verification]:
        first, *rest = claims
        verdict = VerdictItem(
            claim_id=first.claim_id,
            verdict="supported",
            supporting_source_id=first.cited_source_ids[0],
            supporting_quote=NORWAY[:40],
            suggested_source_id="",
            reasoning="States it.",
        )
        return Charged(
            value=Verification(
                output=AuditOutput(verdicts=[verdict]),
                unchecked_claim_ids=tuple(c.claim_id for c in rest),
            )
        )


class _ReviserDown(MockAgents):
    async def plan_remediation(
        self, *, query: str, failures: list[ClaimAudit], registry: list[EvidenceChunk]
    ) -> Charged[RemediationOutput]:
        raise _down("supervisor")

    async def revise(
        self, *, query: str, draft: str, edits: list[EditRequest], registry: list[EvidenceChunk]
    ) -> Charged[RevisionOutput]:
        raise _down("synthesizer")


DRAFT = (
    "# Heat pumps\n\n"
    "Norway's heat pump sales rose 12% in 2023 [S1]. "
    "Japan installed 1.2 million residential heat pumps in 2022 [S2].\n"
)


async def test_unavailable_auditor_marks_claims_not_checked_and_finalizes() -> None:
    settings = mock_settings()
    state = make_state(
        evidence=[chunk("S1", NORWAY), chunk("S2", JAPAN)], draft_markdown=DRAFT, draft_revision=1
    )
    update = await auditor_node(state, runtime_for(make_context(settings, _AuditorDown(settings))))
    assert {a.verdict for a in update["claim_audits"]} == {"not_checked"}
    assert all(a.status == "needs_check" for a in update["claim_audits"])
    assert update["audit_decision"] == "finalize"
    assert update["halt_reason"] == "models_unavailable"


async def test_partially_answered_audit_keeps_answers_and_marks_the_rest() -> None:
    settings = mock_settings()
    state = make_state(
        evidence=[chunk("S1", NORWAY), chunk("S2", JAPAN)], draft_markdown=DRAFT, draft_revision=1
    )
    update = await auditor_node(state, runtime_for(make_context(settings, _HalfAudited(settings))))
    verdicts = [a.verdict for a in update["claim_audits"]]
    assert verdicts == ["supported", "not_checked"]
    assert update["halt_reason"] == "models_unavailable"


async def test_run_with_no_models_files_the_evidence_digest(run_graph: Runner) -> None:
    settings = mock_settings()
    result = await run_graph(ctx=make_context(settings, _NoModels(settings)), depth="quick")
    assert not result.of_type(ErrorEvent)
    (final,) = result.of_type(FinalReportEvent)
    report = final.report
    assert report.metrics.halt_reason == "models_unavailable"
    assert not report.metrics.audited
    assert "[S1]" in report.markdown and "not been synthesised or audited" in report.markdown
    assert report.notice is not None and "capacity" in report.notice
    codes = [n.code for n in result.of_type(Notice)]
    assert codes.count("degraded") >= 2  # scope fallback + digest


async def test_reviser_outage_keeps_the_audited_draft_and_its_flags(run_graph: Runner) -> None:
    settings = mock_settings()
    result = await run_graph(ctx=make_context(settings, _ReviserDown(settings)), depth="quick")
    assert not result.of_type(ErrorEvent)
    (final,) = result.of_type(FinalReportEvent)
    metrics = final.report.metrics
    assert metrics.halt_reason == "models_unavailable"
    assert metrics.audited
    # The mock synthesizer plants one misattribution; it stays visibly flagged.
    assert metrics.needs_check + metrics.conflicting >= 1
    assert not final.report.revisions
