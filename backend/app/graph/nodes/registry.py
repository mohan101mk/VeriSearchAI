"""evidence_registry: the fan-in point after parallel workers.

Normalises every new verbatim finding into an ``EvidenceChunk`` with a stable,
sequential ``S#`` id. Ids assigned in earlier loops never change, duplicates
(same canonical URL + same snippet) are dropped, and the order is
deterministic regardless of which worker finished first.
"""

from __future__ import annotations

import re
from typing import Literal, TypedDict

from app.graph.emit import emit
from app.graph.utils.budget import over_budget
from app.graph.utils.text import normalise
from app.schemas.domain import EvidenceChunk, WorkerResult
from app.schemas.events import EvidenceRegistered, RegisteredSource
from app.schemas.state import ResearchState
from app.tools.search import canonical_url


class RegistryUpdate(TypedDict):
    evidence: list[EvidenceChunk]


def _task_order(result: WorkerResult) -> tuple[int, int, int, str]:
    number = re.search(r"\d+", result.sub_question_id)
    return (
        result.loop,
        0 if result.kind == "initial" else 1,
        int(number.group()) if number else 0,
        result.task_id,
    )


def merge_registry(
    existing: list[EvidenceChunk], results: list[WorkerResult]
) -> tuple[list[EvidenceChunk], list[EvidenceChunk]]:
    """Return (full registry, newly added chunks)."""
    merged_tasks = {c.task_id for c in existing}
    seen = {(canonical_url(c.url), normalise(c.verbatim_snippet)) for c in existing}
    registry = list(existing)
    added: list[EvidenceChunk] = []
    for result in sorted(results, key=_task_order):
        if result.task_id in merged_tasks:
            continue
        for finding in result.findings:
            key = (canonical_url(finding.url), normalise(finding.verbatim_snippet))
            if key in seen:
                continue
            seen.add(key)
            chunk = EvidenceChunk(
                source_id=f"S{len(registry) + 1}",
                url=finding.url,
                title=finding.title,
                verbatim_snippet=finding.verbatim_snippet,
                sub_question_id=result.sub_question_id,
                sub_question=result.question,
                query=finding.query,
                task_id=result.task_id,
                loop=result.loop,
                published_date=finding.published_date,
                quote_verified=finding.quote_verified,
            )
            registry.append(chunk)
            added.append(chunk)
    return registry, added


async def evidence_registry_node(state: ResearchState) -> RegistryUpdate:
    registry, added = merge_registry(state["evidence"], state["worker_results"])
    emit(
        EvidenceRegistered(
            total=len(registry),
            added=[
                RegisteredSource(
                    source_id=c.source_id,
                    url=c.url,
                    title=c.title,
                    worker_id=c.task_id,
                    sub_question_id=c.sub_question_id,
                    snippet=c.verbatim_snippet,
                    published_date=c.published_date,
                    quote_verified=c.quote_verified,
                )
                for c in added
            ],
        )
    )
    return RegistryUpdate(evidence=registry)


def route_after_registry(state: ResearchState) -> Literal["synthesizer", "finalize"]:
    return "finalize" if over_budget(state) else "synthesizer"
