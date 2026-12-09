"""The Adversarial Citation Auditor: planted misattribution, guards and routing."""

from __future__ import annotations

from app.agents.base import AuditOutput, VerdictItem, Verification
from app.agents.mock_agents import MockAgents
from app.graph.nodes.auditor import auditor_node, decide, route_after_audit
from app.schemas.domain import AtomicClaim, Charged, ClaimAudit, EvidenceChunk
from app.schemas.events import AuditVerdict, RemediationPlanned, WorkerStarted

from .conftest import Runner, chunk, make_context, make_state, mock_settings, runtime_for

NORWAY = "Norway's heat pump sales rose 12% in 2023, driven by electricity price support."
JAPAN = "Japan installed 1.2 million residential heat pumps in 2022, a national record."


async def test_planted_misattributed_citation_is_caught_and_triggers_remediation() -> None:
    # The Japan figure is cited to the Norway source: a classic misattribution.
    draft = (
        "# Heat pumps\n\n"
        "Norway's heat pump sales rose 12% in 2023 [S1]. "
        "Japan installed 1.2 million residential heat pumps in 2022 [S1].\n"
    )
    state = make_state(
        evidence=[chunk("S1", NORWAY), chunk("S2", JAPAN)],
        draft_markdown=draft,
        draft_revision=1,
    )
    update = await auditor_node(state, runtime_for(make_context()))

    by_text = {a.text: a for a in update["claim_audits"]}
    japan = by_text["Japan installed 1.2 million residential heat pumps in 2022."]
    norway = by_text["Norway's heat pump sales rose 12% in 2023."]
    assert norway.verdict == "supported" and norway.status == "verified"
    assert japan.verdict == "misattributed"
    assert japan.status == "needs_check"
    assert japan.suggested_source_id == "S2"
    assert update["audit_decision"] == "remediate"
    assert update["audit_loop_count"] == 1
    assert route_after_audit({**state, **update}) == "supervisor"  # type: ignore[typeddict-item]


async def test_full_graph_remediates_planted_misattribution(run_graph: Runner) -> None:
    result = await run_graph()

    first_pass = [e for e in result.of_type(AuditVerdict) if e.loop == 0]
    planted = [e for e in first_pass if e.verdict == "misattributed"]
    assert len(planted) == 1, "the mock synthesizer plants exactly one misattribution"

    # The loop re-researched only the failing claim...
    plans = result.of_type(RemediationPlanned)
    assert [t.claim_id for t in plans[0].targets] == [planted[0].claim_id]
    remediation_workers = [e for e in result.of_type(WorkerStarted) if e.kind == "remediation"]
    assert [w.target_claim_ids for w in remediation_workers] == [[planted[0].claim_id]]

    # ...and the final report is fully verified, with the citation fixed.
    report = result.state["final_report"]
    assert report is not None
    assert report.metrics.faithfulness_score == 1.0
    assert report.metrics.audit_loops == 1
    assert report.metrics.revised_claims == 1
    assert planted[0].suggested_source_id is not None
    fixed = f"[{planted[0].suggested_source_id}]"
    revised = [c for c in report.claims if c.revised]
    assert revised and fixed in revised[0].anchor

    # Nothing disappears: the original wrong citation is kept in the revision trail.
    (revision,) = report.revisions
    assert revision.loop == 1
    assert revision.claim_ids == (planted[0].claim_id,)
    assert planted[0].anchor == revision.before
    assert fixed in revision.after and revision.after == revised[0].anchor


async def test_unchanged_sentences_reuse_verdicts_on_re_audit(run_graph: Runner) -> None:
    result = await run_graph()
    second = [e for e in result.of_type(AuditVerdict) if e.loop == 1]
    assert second, "a second audit pass ran"
    assert sum(1 for e in second if not e.reused) == 1  # only the rewritten sentence
    assert all(e.status == "verified" for e in second)


async def test_fabricated_and_uncited_claims_are_flagged_without_a_model() -> None:
    draft = (
        "# Heat pumps\n\n"
        "Japan installed 1.2 million residential heat pumps in 2022 [S9].\n\n"
        "Heat pump prices fell 30% between 2019 and 2024.\n"
    )
    state = make_state(evidence=[chunk("S1", NORWAY)], draft_markdown=draft, draft_revision=1)
    update = await auditor_node(state, runtime_for(make_context()))
    verdicts = {a.verdict for a in update["claim_audits"]}
    assert verdicts == {"fabricated_citation", "uncited"}
    assert all(a.status == "needs_check" for a in update["claim_audits"])


class _OverconfidentAuditor(MockAgents):
    """Claims everything is supported, quoting text that is not in the snippet."""

    async def verify_claims(
        self, *, claims: list[AtomicClaim], registry: list[EvidenceChunk]
    ) -> Charged[Verification]:
        return Charged(
            value=Verification(
                output=AuditOutput(
                    verdicts=[
                        VerdictItem(
                            claim_id=c.claim_id,
                            verdict="supported",
                            supporting_source_id=c.cited_source_ids[0],
                            supporting_quote="Sales tripled across all of Europe last year.",
                            suggested_source_id="",
                            reasoning="Looks right.",
                        )
                        for c in claims
                    ]
                )
            )
        )


async def test_supported_verdict_without_verbatim_quote_is_downgraded() -> None:
    settings = mock_settings()
    draft = "# Heat pumps\n\nNorway's heat pump sales rose 12% in 2023 [S1].\n"
    state = make_state(evidence=[chunk("S1", NORWAY)], draft_markdown=draft, draft_revision=1)
    ctx = make_context(settings, _OverconfidentAuditor(settings))
    update = await auditor_node(state, runtime_for(ctx))
    (audit,) = update["claim_audits"]
    assert audit.verdict == "partially_supported"
    assert audit.status == "needs_check"
    assert "Guard" in audit.reasoning


class _AlwaysUnsupported(MockAgents):
    async def verify_claims(
        self, *, claims: list[AtomicClaim], registry: list[EvidenceChunk]
    ) -> Charged[Verification]:
        return Charged(
            value=Verification(
                output=AuditOutput(
                    verdicts=[
                        VerdictItem(
                            claim_id=c.claim_id,
                            verdict="unsupported",
                            supporting_source_id="",
                            supporting_quote="",
                            suggested_source_id="",
                            reasoning="Not stated.",
                        )
                        for c in claims
                    ]
                )
            )
        )


async def test_audit_loop_cap_stops_remediation(run_graph: Runner) -> None:
    settings = mock_settings(mock_plant_misattribution=False)
    ctx = make_context(settings, _AlwaysUnsupported(settings))
    result = await run_graph(ctx=ctx, max_loops=2, budget=1.0)
    rounds = result.state["audit_rounds"]
    assert [r.loop for r in rounds] == [0, 1, 2]
    assert [r.decision for r in rounds] == ["remediate", "remediate", "finalize"]
    report = result.state["final_report"]
    assert report is not None
    assert report.metrics.halt_reason == "loop_cap"
    assert report.notice is not None and "loop limit" in report.notice


async def test_zero_loops_never_remediates(run_graph: Runner) -> None:
    result = await run_graph(max_loops=0)
    assert not result.of_type(RemediationPlanned)
    report = result.state["final_report"]
    assert report is not None
    assert report.metrics.halt_reason == "loop_cap"
    assert report.metrics.needs_check == 1  # the planted error stays flagged, visibly


def test_decide_thresholds() -> None:
    ok = ClaimAudit(
        claim_id="C1",
        text="x",
        anchor="x",
        cited_source_ids=("S1",),
        verdict="supported",
        status="verified",
        reasoning="",
    )
    bad = ok.model_copy(update={"verdict": "unsupported", "status": "needs_check"})
    common = {"max_loops": 2, "threshold": 0, "budget_usd": 1.0}
    assert decide([ok], loop=0, spent_usd=0.1, **common)[0] == "finalize"
    assert decide([ok, bad], loop=0, spent_usd=0.1, **common)[0] == "remediate"
    assert decide([ok, bad], loop=2, spent_usd=0.1, **common)[1] == "loop_cap"
    assert decide([ok, bad], loop=0, spent_usd=1.0, **common)[1] == "budget"
    assert decide([], loop=0, spent_usd=0.0, **common)[1] == "no_claims"
