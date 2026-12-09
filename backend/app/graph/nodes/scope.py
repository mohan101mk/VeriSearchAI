"""scope_node: decompose the query into non-overlapping sub-questions."""

from __future__ import annotations

from langgraph.runtime import Runtime

from app.agents.base import ScopeOutput
from app.config import DEPTH_PROFILES, DepthProfile
from app.graph.emit import emit, emit_usage
from app.graph.utils.budget import AccountingUpdate, accounting
from app.graph.utils.text import normalise
from app.llm.gemini import LLMUnavailableError
from app.runtime import RunContext
from app.schemas.domain import SubQuestion, UsageEntry
from app.schemas.events import Notice, PhaseChange, ScopePlanned, SubQuestionView
from app.schemas.state import ResearchState


class ScopeUpdate(AccountingUpdate):
    sub_questions: list[SubQuestion]


def normalise_plan(plan: ScopeOutput, profile: DepthProfile, query: str) -> list[SubQuestion]:
    """Enforce the plan's shape regardless of what the model returned.

    Drops duplicate questions, caps counts at the depth profile, and guarantees
    every sub-question has at least one search query.
    """
    seen: set[str] = set()
    out: list[SubQuestion] = []
    for planned in plan.sub_questions:
        question = planned.question.strip()
        key = normalise(question)
        if not question or key in seen:
            continue
        seen.add(key)
        queries = [q.strip() for q in planned.search_queries if q.strip()]
        queries = list(dict.fromkeys(queries))[: profile.queries_per_sub_question] or [question]
        out.append(
            SubQuestion(
                id=f"Q{len(out) + 1}",
                question=question,
                rationale=planned.rationale.strip(),
                search_queries=tuple(queries),
            )
        )
        if len(out) == profile.sub_questions:
            break
    if not out:
        out.append(
            SubQuestion(id="Q1", question=query, rationale="Fallback: the original question.",
                        search_queries=(query,))
        )  # fmt: skip
    return out


async def scope_node(state: ResearchState, runtime: Runtime[RunContext]) -> ScopeUpdate:
    ctx = runtime.context
    profile = DEPTH_PROFILES[state["depth"]]
    emit(PhaseChange(phase="scope", loop=0, message="Decomposing the question into sub-questions"))

    usage: tuple[UsageEntry, ...] = ()
    try:
        result = await ctx.agents.plan_scope(query=state["query"], profile=profile, today=ctx.today)
    except LLMUnavailableError:
        emit(
            Notice(
                level="warning",
                code="degraded",
                message="Scope model unavailable; researching the question as one sub-question.",
            )
        )
        plan = ScopeOutput(sub_questions=[])
    else:
        usage = result.usage
        emit_usage(usage)
        plan = result.value
    sub_questions = normalise_plan(plan, profile, state["query"])

    emit(
        ScopePlanned(
            sub_questions=[
                SubQuestionView(
                    id=q.id,
                    question=q.question,
                    rationale=q.rationale,
                    search_queries=list(q.search_queries),
                )
                for q in sub_questions
            ]
        )
    )
    return ScopeUpdate(sub_questions=sub_questions, **accounting(usage))
