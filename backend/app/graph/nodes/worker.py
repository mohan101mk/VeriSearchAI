"""researcher_worker: search -> de-duplicate -> compress into verbatim findings.

Runs in an isolated context (``WorkerState``) and returns only what the
supervisor needs, through additive reducers.
"""

from __future__ import annotations

import asyncio

from langgraph.runtime import Runtime

from app.agents.base import CompressionOutput
from app.config import DEPTH_PROFILES
from app.graph.emit import emit, emit_usage
from app.graph.utils.budget import AccountingUpdate, accounting, search_usage
from app.graph.utils.text import locate_verbatim, truncate_at_sentence
from app.llm.gemini import LLMUnavailableError
from app.runtime import RunContext
from app.schemas.domain import RawFinding, SearchHit, UsageEntry, WorkerResult
from app.schemas.events import Notice, SourceFound, WorkerCompleted, WorkerStarted
from app.schemas.state import WorkerState
from app.tools.search import SearchError, canonical_url, dedupe_hits

MAX_SNIPPET_CHARS = 900
FALLBACK_SNIPPET_CHARS = 700


class WorkerUpdate(AccountingUpdate):
    worker_results: list[WorkerResult]


def build_findings(
    compression: CompressionOutput, hits: list[SearchHit], max_findings: int
) -> list[RawFinding]:
    """Turn the compressor's quotes into findings, verifying each is verbatim.

    A quote that cannot be located in the page text (or the provider extract)
    is replaced by the provider's own extract, flagged ``quote_verified=False``.
    """
    findings: list[RawFinding] = []
    seen: set[tuple[str, str]] = set()
    for passage in compression.passages:
        index = passage.result_number - 1
        if not 0 <= index < len(hits):
            continue
        hit = hits[index]
        exact = None
        for text in (hit.raw_content, hit.content):
            if text:
                exact = locate_verbatim(passage.verbatim_quote, text)
                if exact:
                    break
        snippet = (
            truncate_at_sentence(exact, MAX_SNIPPET_CHARS)
            if exact
            else truncate_at_sentence(hit.content, FALLBACK_SNIPPET_CHARS)
        )
        key = (canonical_url(hit.url), snippet)
        if not snippet or key in seen:
            continue
        seen.add(key)
        findings.append(
            RawFinding(
                url=hit.url,
                title=hit.title,
                verbatim_snippet=snippet,
                query=hit.query,
                published_date=hit.published_date,
                quote_verified=exact is not None,
            )
        )
        if len(findings) == max_findings:
            break
    return findings


def fallback_findings(hits: list[SearchHit], max_findings: int) -> list[RawFinding]:
    """Used when no compression model is available: the provider extracts, verbatim."""
    return [
        RawFinding(
            url=h.url,
            title=h.title,
            verbatim_snippet=truncate_at_sentence(h.content, FALLBACK_SNIPPET_CHARS),
            query=h.query,
            published_date=h.published_date,
            quote_verified=True,
        )
        for h in hits[:max_findings]
    ]


async def researcher_worker(state: WorkerState, runtime: Runtime[RunContext]) -> WorkerUpdate:
    ctx = runtime.context
    task = state["task"]
    profile = DEPTH_PROFILES[state["depth"]]
    search_depth = ctx.search.depth_for(state["depth"])
    emit(
        WorkerStarted(
            worker_id=task.task_id,
            kind=task.kind,
            loop=task.loop,
            sub_question_id=task.sub_question_id,
            question=task.question,
            queries=list(task.queries),
            target_claim_ids=list(task.target_claim_ids),
        )
    )

    usage: list[UsageEntry] = []
    errors: list[str] = []
    responses = await asyncio.gather(
        *(
            ctx.search.search(q, max_results=profile.results_per_query, search_depth=search_depth)
            for q in task.queries
        ),
        return_exceptions=True,
    )
    hits: list[SearchHit] = []
    for query, response in zip(task.queries, responses, strict=True):
        if isinstance(response, BaseException):
            if not isinstance(response, Exception):  # cancellation etc. must propagate
                raise response
            reason = str(response) if isinstance(response, SearchError) else repr(response)
            errors.append(f"{query!r}: {reason}")
            continue
        entry = search_usage(
            node="researcher_worker",
            provider=ctx.search.name,
            search_depth=search_depth,
            settings=ctx.settings,
        )
        usage.append(entry)
        emit_usage([entry])
        hits.extend(response)

    unique = dedupe_hits(hits, {canonical_url(u) for u in state["known_urls"]})
    for hit in unique:
        emit(
            SourceFound(
                worker_id=task.task_id,
                query=hit.query,
                url=hit.url,
                title=hit.title,
                preview=truncate_at_sentence(hit.content, 220),
            )
        )

    notes = ""
    findings: list[RawFinding] = []
    if unique:
        try:
            compression = await ctx.agents.compress(
                task=task, hits=unique, max_passages=profile.findings_per_worker
            )
            usage.extend(compression.usage)
            emit_usage(compression.usage)
            findings = build_findings(compression.value, unique, profile.findings_per_worker)
            notes = compression.value.notes.strip()
        except LLMUnavailableError as err:
            errors.append(f"compression unavailable: {err}")
            findings = fallback_findings(unique, profile.findings_per_worker)
            notes = "Compression model unavailable; kept the search provider's extracts verbatim."
            emit(Notice(level="warning", code="model_fallback", message=notes))

    failed = not findings and bool(errors)
    result = WorkerResult(
        task_id=task.task_id,
        kind=task.kind,
        loop=task.loop,
        sub_question_id=task.sub_question_id,
        question=task.question,
        queries=task.queries,
        notes=notes,
        findings=tuple(findings),
        hits_seen=len(unique),
        status="failed" if failed else "ok",
        error="; ".join(errors) or None,
    )
    if failed:
        emit(
            Notice(
                level="warning",
                code="worker_failed",
                message=f"Worker {task.task_id} found nothing usable ({errors[0][:120]}).",
            )
        )
    emit(
        WorkerCompleted(
            worker_id=task.task_id,
            status=result.status,
            findings=len(findings),
            hits_seen=len(unique),
            notes=notes,
            error=result.error,
        )
    )
    return WorkerUpdate(worker_results=[result], **accounting(usage))
