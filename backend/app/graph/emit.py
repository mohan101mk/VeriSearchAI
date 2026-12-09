"""Emit typed events from inside nodes via LangGraph's custom stream."""

from __future__ import annotations

from collections.abc import Iterable

from langgraph.config import get_stream_writer

from app.schemas.domain import UsageEntry
from app.schemas.events import NodeEmission, UsageRecorded


def emit(event: NodeEmission) -> None:
    """Send ``event`` to the stream. A no-op when a node is called outside a graph run (tests)."""
    try:
        writer = get_stream_writer()
    except RuntimeError:
        return
    writer(event)


def emit_usage(entries: Iterable[UsageEntry]) -> None:
    for entry in entries:
        emit(
            UsageRecorded(
                node=entry.node,
                role=entry.role,
                model=entry.model,
                input_tokens=entry.input_tokens,
                output_tokens=entry.output_tokens,
                thinking_tokens=entry.thinking_tokens,
                cost_usd=entry.cost_usd,
                fallback=entry.fallback,
            )
        )
