"""FastAPI SSE endpoint, event ordering and error handling."""

from __future__ import annotations

import json

import httpx

from app.agents.base import ScopeOutput
from app.agents.mock_agents import MockAgents
from app.config import DepthProfile
from app.main import app
from app.schemas.domain import Charged
from app.schemas.events import (
    ErrorEvent,
    FinalReportEvent,
    ResearchEvent,
    ResearchEventAdapter,
    RunStarted,
)
from app.streaming import ResearchRequest, stream_research

from .conftest import make_context, mock_settings


def parse_sse(body: str) -> list[ResearchEvent]:
    events: list[ResearchEvent] = []
    for block in body.split("\n\n"):
        data = [line[5:].strip() for line in block.splitlines() if line.startswith("data:")]
        if data:
            events.append(ResearchEventAdapter.validate_python(json.loads("\n".join(data))))
    return events


async def _post(payload: dict[str, object]) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        return await client.post("/api/research/stream", json=payload, timeout=60)


async def test_health_reports_mock_mode() -> None:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        health = (await client.get("/health")).json()
        config = (await client.get("/api/config")).json()
    assert health["status"] == "ok" and health["mock_mode"] is True
    assert set(config["depths"]) == {"quick", "standard", "deep"}


async def test_stream_endpoint_emits_typed_events_in_order() -> None:
    response = await _post(
        {
            "query": "How fast is global heat pump adoption growing?",
            "depth": "quick",
            "budget_usd": 0.3,
        }
    )
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    events = parse_sse(response.text)

    assert isinstance(events[0], RunStarted)
    assert isinstance(events[-1], FinalReportEvent)
    seqs = [e.seq for e in events]
    assert seqs == sorted(seqs) and len(set(seqs)) == len(seqs)
    types = {e.type for e in events}
    for required in (
        "phase_change",
        "worker_started",
        "source_found",
        "audit_verdict",
        "budget_update",
        "final_report",
    ):
        assert required in types, required

    # The cost meter is cumulative and agrees with the final report.
    budgets = [e for e in events if e.type == "budget_update"]
    spent = [b.spent_usd for b in budgets]
    assert spent == sorted(spent)
    final = events[-1]
    assert (
        final.report.metrics.spent_usd == spent[-1]
        or abs(final.report.metrics.spent_usd - spent[-1]) < 1e-6
    )


async def test_stream_endpoint_validates_input() -> None:
    assert (await _post({"query": "hi"})).status_code == 422
    assert (await _post({"query": "valid question", "depth": "extreme"})).status_code == 422


class _BrokenScope(MockAgents):
    async def plan_scope(
        self, *, query: str, profile: DepthProfile, today: str
    ) -> Charged[ScopeOutput]:
        raise RuntimeError("model exploded")


async def test_node_failure_becomes_terminal_error_event() -> None:
    settings = mock_settings()
    ctx = make_context(settings, _BrokenScope(settings))
    events = [e async for e in stream_research(ResearchRequest(query="anything at all"), ctx)]
    assert isinstance(events[-1], ErrorEvent)
    assert "model exploded" in events[-1].message


async def test_no_auditor_configuration_skips_audit() -> None:
    ctx = make_context()
    events = [
        e
        async for e in stream_research(
            ResearchRequest(
                query="Is solar power getting cheaper?", depth="quick", enable_auditor=False
            ),
            ctx,
        )
    ]
    assert not any(e.type == "audit_verdict" for e in events)
    final = events[-1]
    assert isinstance(final, FinalReportEvent)
    assert final.report.metrics.audited is False
    assert final.report.metrics.halt_reason == "auditor_disabled"
