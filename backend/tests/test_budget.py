"""Hard cost ceiling: accounting maths and clean halts."""

from __future__ import annotations

import pytest

from app.config import price_for
from app.graph.nodes.supervisor import fit_to_budget
from app.graph.utils.budget import accounting, llm_cost_usd, llm_usage
from app.runtime import build_context
from app.schemas.domain import WorkerTask
from app.schemas.events import ErrorEvent, FinalReportEvent, Notice, WorkerStarted
from app.streaming import ResearchRequest, stream_research

from .conftest import Runner, mock_settings


def test_llm_cost_bills_thinking_at_output_rate() -> None:
    price = price_for("gemini-3.1-pro-preview")
    cost = llm_cost_usd("gemini-3.1-pro-preview", 1_000_000, 500_000, 500_000)
    assert cost == pytest.approx(price.input_per_m + price.output_per_m)


def test_unknown_model_is_never_free() -> None:
    assert llm_cost_usd("some-future-model", 1000, 1000, 0) > 0


def test_accounting_sums_through_reducers() -> None:
    entries = [
        llm_usage(
            node="scope",
            role="scope",
            model="gemini-3.6-flash",
            input_tokens=100,
            output_tokens=50,
            thinking_tokens=10,
            fallback=False,
        ),
        llm_usage(
            node="auditor",
            role="auditor",
            model="gemini-3.5-flash-lite",
            input_tokens=200,
            output_tokens=20,
            thinking_tokens=0,
            fallback=True,
        ),
    ]
    update = accounting(entries)
    assert update["total_tokens"] == 380
    assert update["spent_usd"] == pytest.approx(sum(e.cost_usd for e in entries))


def test_fit_to_budget_keeps_whole_tasks_only() -> None:
    tasks = [
        WorkerTask(
            task_id=f"T{i}",
            kind="initial",
            loop=0,
            sub_question_id=f"Q{i}",
            question="q",
            queries=("a", "b"),
        )
        for i in range(4)
    ]
    kept = fit_to_budget(tasks, available_usd=0.05, cost_per_query=0.008)
    assert [t.task_id for t in kept] == ["T0", "T1", "T2"]  # 3 x 0.016 = 0.048
    assert fit_to_budget(tasks, available_usd=0.0, cost_per_query=0.008) == []


async def test_one_cent_budget_halts_cleanly(run_graph: Runner) -> None:
    result = await run_graph(budget=0.01)

    report = result.state["final_report"]
    assert report is not None, "the run still produces a final report"
    assert report.metrics.budget_exceeded is True
    assert report.metrics.halt_reason == "budget"
    assert report.notice is not None and "$0.01" in report.notice
    # It stopped before dispatching any paid search, so it never overshot the cap.
    assert not result.of_type(WorkerStarted)
    assert result.state["spent_usd"] <= 0.01
    assert any(n.code == "budget_cap" for n in result.of_type(Notice))


async def test_one_cent_budget_over_the_api_stream_ends_with_final_report() -> None:
    ctx = build_context(mock_settings())
    events = [
        e
        async for e in stream_research(
            ResearchRequest(query="Is nuclear power getting cheaper?", budget_usd=0.01), ctx
        )
    ]
    assert not any(isinstance(e, ErrorEvent) for e in events)
    final = events[-1]
    assert isinstance(final, FinalReportEvent)
    assert final.report.metrics.budget_exceeded


async def test_tight_budget_never_starts_remediation_it_cannot_afford(run_graph: Runner) -> None:
    result = await run_graph(budget=0.06, depth="quick")
    report = result.state["final_report"]
    assert report is not None
    spent = result.state["spent_usd"]
    remediation = [w for w in result.of_type(WorkerStarted) if w.kind == "remediation"]
    if report.metrics.budget_exceeded:
        assert report.metrics.halt_reason == "budget"
    # The supervisor only dispatches searches that fit what was left; overshoot is
    # bounded by the single LLM step that crossed the line.
    assert spent < 0.06 * 1.6
    assert len(remediation) <= 2
