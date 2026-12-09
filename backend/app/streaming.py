"""Turn a LangGraph run into the public, typed SSE event sequence.

Nodes emit domain events and ``UsageRecorded`` through the custom stream; this
adapter stamps ``seq``/``elapsed_ms``, folds usage into cumulative
``budget_update`` events, announces model fallbacks once per role, and converts
any failure into a terminal ``error`` event.
"""

from __future__ import annotations

import logging
import time
import uuid
from collections.abc import AsyncIterator

from pydantic import BaseModel

from app.config import Depth
from app.graph.builder import ResearchGraph, get_graph
from app.runtime import RunContext
from app.schemas.events import (
    BudgetUpdate,
    ErrorEvent,
    FinalReportEvent,
    Notice,
    ResearchEvent,
    ResearchEventAdapter,
    RunStarted,
    UsageRecorded,
)
from app.schemas.state import initial_state

log = logging.getLogger("verisearch.stream")


class ResearchRequest(BaseModel):
    query: str
    depth: Depth = "standard"
    budget_usd: float | None = None
    max_audit_loops: int | None = None
    enable_auditor: bool = True


class _Clock:
    def __init__(self) -> None:
        self._t0 = time.monotonic()
        self._seq = 0

    def stamp(self, event: ResearchEvent) -> ResearchEvent:
        self._seq += 1
        elapsed = int((time.monotonic() - self._t0) * 1000)
        return event.model_copy(update={"seq": self._seq, "elapsed_ms": elapsed})


class _Meter:
    def __init__(self, budget: float) -> None:
        self.budget = budget
        self.spent = 0.0
        self.input_tokens = 0
        self.output_tokens = 0
        self.fallback_roles: set[str] = set()

    def record(self, usage: UsageRecorded) -> BudgetUpdate:
        self.spent += usage.cost_usd
        self.input_tokens += usage.input_tokens
        self.output_tokens += usage.output_tokens + usage.thinking_tokens
        return BudgetUpdate(
            spent_usd=round(self.spent, 6),
            budget_usd=self.budget,
            total_tokens=self.input_tokens + self.output_tokens,
            input_tokens=self.input_tokens,
            output_tokens=self.output_tokens,
            last_node=usage.node,
            last_model=usage.model,
            last_cost_usd=round(usage.cost_usd, 6),
            fallback=usage.fallback,
        )


async def stream_research(
    request: ResearchRequest,
    ctx: RunContext,
    graph: ResearchGraph | None = None,
) -> AsyncIterator[ResearchEvent]:
    settings = ctx.settings
    compiled = graph or get_graph()
    clock = _Clock()
    budget = settings.clamp_budget(request.budget_usd)
    loops = settings.max_audit_loops if request.max_audit_loops is None else request.max_audit_loops
    loops = max(0, min(loops, 3))
    run_id = uuid.uuid4().hex[:12]
    meter = _Meter(budget)

    yield clock.stamp(
        RunStarted(
            run_id=run_id,
            query=request.query,
            depth=request.depth,
            budget_usd=budget,
            max_audit_loops=loops,
            mock_mode=ctx.mock_mode,
            models=settings.primary_models(),
        )
    )
    if ctx.mock_mode:
        yield clock.stamp(
            Notice(
                level="info",
                code="mock_mode",
                message="Running on deterministic mock providers (no API keys configured).",
            )
        )

    state = initial_state(
        run_id=run_id,
        query=request.query,
        depth=request.depth,
        max_budget_usd=budget,
        max_audit_loops=loops,
        started_at=time.time(),
        enable_auditor=request.enable_auditor,
    )
    try:
        async for chunk in compiled.astream(state, context=ctx, stream_mode="custom"):
            if isinstance(chunk, UsageRecorded):
                yield clock.stamp(meter.record(chunk))
                if chunk.fallback and chunk.role not in meter.fallback_roles:
                    meter.fallback_roles.add(chunk.role)
                    preferred = settings.chain_for_role_name(chunk.role)
                    yield clock.stamp(
                        Notice(
                            level="info",
                            code="model_fallback",
                            message=(
                                f"{chunk.role.replace('_', ' ').capitalize()} answered by "
                                f"{chunk.model} ({preferred} unavailable on this key)."
                            ),
                        )
                    )
                continue
            event = ResearchEventAdapter.validate_python(chunk)
            if isinstance(event, FinalReportEvent):
                # Keep the meter and the report in exact agreement.
                meter.spent = event.report.metrics.spent_usd
            yield clock.stamp(event)
    except Exception as err:  # surfaced to the client as a typed terminal event
        log.exception("research run %s failed", run_id)
        yield clock.stamp(ErrorEvent(message=f"{type(err).__name__}: {err}"[:500]))
