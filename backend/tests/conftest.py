"""Test fixtures. Every test runs on the deterministic mock providers with zero latency."""

from __future__ import annotations

import os

# Must be set before any app module reads settings (app.main builds them at import).
os.environ["USE_MOCK_PROVIDERS"] = "true"
os.environ["MOCK_LATENCY_SCALE"] = "0"

import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

import pytest
from langgraph.runtime import Runtime
from pydantic import BaseModel

from app.agents.base import ResearchAgents
from app.agents.mock_agents import MockAgents
from app.config import Depth, Settings
from app.graph.builder import ResearchGraph, build_graph
from app.runtime import RunContext
from app.schemas.domain import EvidenceChunk
from app.schemas.events import (
    NodeEmission,
    ResearchEvent,
    ResearchEventAdapter,
    UsageRecorded,
)
from app.schemas.state import ResearchState, initial_state
from app.tools.search import MockSearch


def mock_settings(**overrides: object) -> Settings:
    base: dict[str, object] = {
        "use_mock_providers": True,
        "mock_latency_scale": 0.0,
        "mock_plant_misattribution": True,
    }
    base.update(overrides)
    return Settings.model_validate(base)


def make_context(
    settings: Settings | None = None, agents: ResearchAgents | None = None
) -> RunContext:
    resolved = settings or mock_settings()
    return RunContext(
        settings=resolved,
        agents=agents or MockAgents(resolved),
        search=MockSearch(0.0),
        today="2026-12-15",
    )


def runtime_for(ctx: RunContext) -> Runtime[RunContext]:
    return Runtime(context=ctx)


def chunk(
    source_id: str,
    snippet: str,
    *,
    url: str | None = None,
    sub_question_id: str = "Q1",
    loop: int = 0,
) -> EvidenceChunk:
    return EvidenceChunk(
        source_id=source_id,
        url=url or f"https://example.org/{source_id.lower()}",
        title=f"Source {source_id}",
        verbatim_snippet=snippet,
        sub_question_id=sub_question_id,
        sub_question="test sub-question",
        query="test query",
        task_id=f"L{loop}-{sub_question_id}",
        loop=loop,
    )


def make_state(**overrides: object) -> ResearchState:
    state = initial_state(
        run_id="test",
        query="How fast is global heat pump adoption growing?",
        depth="standard",
        max_budget_usd=0.30,
        max_audit_loops=2,
        started_at=time.time(),
    )
    for key, value in overrides.items():
        state[key] = value  # type: ignore[literal-required]
    return state


@dataclass
class RunResult:
    events: list[ResearchEvent]
    usage_events: list[UsageRecorded]
    state: ResearchState

    def of_type[E: BaseModel](self, kind: type[E]) -> list[E]:
        return [e for e in self.events if isinstance(e, kind)]


Runner = Callable[..., Awaitable[RunResult]]


@pytest.fixture
def graph() -> ResearchGraph:
    return build_graph()


@pytest.fixture
def run_graph(graph: ResearchGraph) -> Runner:
    """Run the compiled graph and return (custom events, final state)."""

    async def _run(
        *,
        ctx: RunContext | None = None,
        query: str = "How fast is global heat pump adoption growing?",
        depth: Depth = "standard",
        budget: float = 0.30,
        max_loops: int = 2,
        enable_auditor: bool = True,
    ) -> RunResult:
        context = ctx or make_context()
        state = initial_state(
            run_id="test",
            query=query,
            depth=depth,
            max_budget_usd=budget,
            max_audit_loops=max_loops,
            started_at=time.time(),
            enable_auditor=enable_auditor,
        )
        events: list[ResearchEvent] = []
        usage: list[UsageRecorded] = []
        final: ResearchState | None = None
        async for mode, payload in graph.astream(
            state, context=context, stream_mode=["custom", "values"]
        ):
            if mode == "custom":
                emission: NodeEmission = payload
                if isinstance(emission, UsageRecorded):
                    usage.append(emission)
                else:
                    events.append(ResearchEventAdapter.validate_python(emission))
            else:
                final = payload
        assert final is not None
        return RunResult(events=events, usage_events=usage, state=final)

    return _run
