"""The naive baseline: one search, one model call, a cited summary.

No decomposition, no parallel workers, no verbatim evidence filtering and no
audit. It uses the same writer model chain and the same search provider as
VeriSearch so the comparison isolates the pipeline, not the model.
"""

from __future__ import annotations

import time

from pydantic import BaseModel, Field

from app.config import ModelRole
from app.graph.utils.budget import search_usage
from app.graph.utils.text import truncate_at_sentence
from app.llm.base import LLMUnavailableError
from app.llm.client import LLMClient
from app.runtime import RunContext
from app.schemas.domain import SearchHit, UsageEntry

from .outcome import Query, RunOutcome, Source

BASELINE_SYSTEM = (
    "You are a research assistant. Answer the user's question with a concise report in "
    "Markdown: a title, then a few short sections. Base it on the search results provided "
    "and cite the results you use inline as [S1], [S2] and so on."
)

MAX_RESULTS = 8
PAGE_CHARS = 2500


class BaselineReport(BaseModel):
    markdown: str = Field(description="The report in Markdown with inline [S#] citations.")


def evidence_text(hit: SearchHit) -> str:
    """What the baseline reads for one result: the provider's extract plus the page opening."""
    parts = [hit.content.strip()]
    if hit.raw_content:
        parts.append(truncate_at_sentence(hit.raw_content.strip(), PAGE_CHARS))
    return "\n\n".join(p for p in parts if p)


def baseline_prompt(query: str, sources: list[Source]) -> str:
    blocks = [f"[{s.source_id}] {s.title} ({s.url})\n{s.text}" for s in sources]
    return f"Question: {query}\n\nSearch results:\n\n" + "\n\n".join(blocks)


def mock_report(query: str, sources: list[Source]) -> str:
    """Deterministic stand-in for the model in mock mode (plumbing checks only).

    Like a careless writer, it cites one sentence to the neighbouring result.
    """
    lines = [f"# {query.rstrip('?')}", ""]
    for i, source in enumerate(sources):
        first = source.text.split(". ")[0].rstrip(".") + "."
        cite = sources[(i + 1) % len(sources)].source_id if i == 1 else source.source_id
        lines.append(f"{first} [{cite}]")
    return "\n".join(lines) + "\n"


async def run_baseline(
    query: Query, ctx: RunContext, llm: LLMClient | None, *, depth: str
) -> RunOutcome:
    started = time.monotonic()
    usage: list[UsageEntry] = []
    outcome = RunOutcome(
        config="baseline", query_id=query.id, category=query.category, query=query.query
    )
    search_depth = ctx.search.depth_for(depth)
    try:
        hits = await ctx.search.search(
            query.query, max_results=MAX_RESULTS, search_depth=search_depth
        )
    except Exception as err:  # the search provider's own errors
        outcome.error = f"search failed: {err}"
        outcome.latency_s = time.monotonic() - started
        return outcome
    usage.append(
        search_usage(
            node="baseline",
            provider=ctx.search.name,
            search_depth=search_depth,
            settings=ctx.settings,
        )
    )
    outcome.sources = [
        Source(source_id=f"S{i}", title=hit.title, url=hit.url, text=evidence_text(hit))
        for i, hit in enumerate(hits, start=1)
    ]
    if not outcome.sources:
        outcome.error = "search returned no results"
    elif llm is None:
        outcome.markdown = mock_report(query.query, outcome.sources)
        outcome.models = {"writer": "mock"}
    else:
        try:
            call = await llm.structured(
                role=ModelRole.SYNTHESIZER,
                node="baseline",
                system=BASELINE_SYSTEM,
                prompt=baseline_prompt(query.query, outcome.sources),
                schema=BaselineReport,
            )
        except LLMUnavailableError as err:
            outcome.error = f"writer unavailable: {err}"
        else:
            usage.extend(call.usage)
            outcome.markdown = call.parsed.markdown.strip() + "\n"
            outcome.models = {"writer": call.usage[-1].model}
    outcome.cost_usd = sum(u.cost_usd for u in usage)
    outcome.latency_s = time.monotonic() - started
    return outcome
