"""supervisor_node: dispatch researcher workers (initial fan-out or targeted remediation).

The supervisor is budget-aware: it only dispatches as many searches as fit in
what is left of the budget after reserving room for synthesis and auditing. If
nothing fits, it halts the run cleanly with ``budget_exceeded``.
"""

from __future__ import annotations

from typing import Literal

from langgraph.runtime import Runtime
from langgraph.types import Send

from app.config import DEPTH_PROFILES
from app.graph.emit import emit, emit_usage
from app.graph.utils.budget import AccountingUpdate, accounting, remaining_budget
from app.graph.utils.text import content_tokens
from app.llm.gemini import LLMUnavailableError
from app.runtime import RunContext
from app.schemas.domain import ClaimAudit, HaltReason, UsageEntry, Verdict, WorkerTask
from app.schemas.events import Notice, PhaseChange, RemediationPlanned, RemediationTarget
from app.schemas.state import ResearchState, WorkerState

# Share of the total budget held back for synthesis + audit on the initial fan-out.
DOWNSTREAM_RESERVE = 0.4

_PRIORITY: dict[Verdict, int] = {
    "contradicted": 0,
    "fabricated_citation": 1,
    "unsupported": 2,
    "misattributed": 3,
    "partially_supported": 4,
    "uncited": 5,
    "supported": 9,
}


class SupervisorUpdate(AccountingUpdate):
    pending_tasks: list[WorkerTask]
    budget_exceeded: bool
    halt_reason: HaltReason | None


def failing_claims(audits: list[ClaimAudit]) -> list[ClaimAudit]:
    """Claims that need remediation, most severe first."""
    failing = [a for a in audits if a.status != "verified"]
    return sorted(failing, key=lambda a: (_PRIORITY[a.verdict], a.claim_id))


def fit_to_budget(
    tasks: list[WorkerTask], *, available_usd: float, cost_per_query: float
) -> list[WorkerTask]:
    kept: list[WorkerTask] = []
    spent = 0.0
    for task in tasks:
        cost = cost_per_query * len(task.queries)
        if spent + cost > available_usd:
            break
        kept.append(task)
        spent += cost
    return kept


async def supervisor_node(state: ResearchState, runtime: Runtime[RunContext]) -> SupervisorUpdate:
    ctx = runtime.context
    settings = ctx.settings
    profile = DEPTH_PROFILES[state["depth"]]
    search_depth = ctx.search.depth_for(state["depth"])
    cost_per_query = settings.search_cost_usd(search_depth)
    usage: list[UsageEntry] = []
    remediation = state["audit_decision"] == "remediate"
    loop = state["audit_loop_count"]

    if not remediation:
        emit(
            PhaseChange(
                phase="research",
                loop=0,
                message=f"Fanning out {len(state['sub_questions'])} parallel researcher workers",
            )
        )
        tasks = [
            WorkerTask(
                task_id=f"L0-{q.id}",
                kind="initial",
                loop=0,
                sub_question_id=q.id,
                question=q.question,
                queries=q.search_queries,
            )
            for q in state["sub_questions"]
        ]
        available = remaining_budget(state) - DOWNSTREAM_RESERVE * state["max_budget_usd"]
    else:
        flagged = failing_claims(state["claim_audits"])
        failures = flagged[: profile.max_remediation_tasks]
        if len(flagged) > len(failures):
            message = (
                f"Re-researching the {len(failures)} highest-priority of {len(flagged)} flagged "
                "claims; the rest are revised from the existing register"
            )
        else:
            message = f"Re-researching {len(failures)} flagged claim(s) only"
        emit(
            PhaseChange(
                phase="remediation",
                loop=loop,
                message=message,
            )
        )
        query_for: dict[str, str] = {}
        try:
            plan = await ctx.agents.plan_remediation(
                query=state["query"], failures=failures, registry=state["evidence"]
            )
        except LLMUnavailableError:
            emit(
                Notice(
                    level="warning",
                    code="degraded",
                    message="Remediation planner unavailable; searching each claim's key terms.",
                )
            )
        else:
            usage.extend(plan.usage)
            emit_usage(plan.usage)
            query_for = {q.claim_id: q.search_query.strip() for q in plan.value.queries}
        sub_question_for = {e.source_id: e.sub_question_id for e in state["evidence"]}
        tasks = []
        targets: list[RemediationTarget] = []
        for i, failure in enumerate(failures, start=1):
            search_query = query_for.get(failure.claim_id) or " ".join(
                content_tokens(failure.text)[:12]
            )
            if not search_query:
                continue
            origin = next(
                (sub_question_for[s] for s in failure.cited_source_ids if s in sub_question_for),
                "R",
            )
            tasks.append(
                WorkerTask(
                    task_id=f"L{loop}-R{i}",
                    kind="remediation",
                    loop=loop,
                    sub_question_id=origin,
                    question=failure.text,
                    queries=(search_query,),
                    target_claim_ids=(failure.claim_id,),
                )
            )
            targets.append(
                RemediationTarget(
                    claim_id=failure.claim_id,
                    claim_text=failure.text,
                    verdict=failure.verdict,
                    search_query=search_query,
                )
            )
        emit(RemediationPlanned(loop=loop, targets=targets))
        available = remaining_budget(state) - sum(u.cost_usd for u in usage)

    kept = fit_to_budget(tasks, available_usd=available, cost_per_query=cost_per_query)
    if not kept:
        emit(
            Notice(
                level="warning",
                code="budget_cap",
                message=(
                    f"Budget cap of ${state['max_budget_usd']:.2f} leaves no room for "
                    f"{'remediation' if remediation else 'research'} searches; finishing early."
                ),
            )
        )
        return SupervisorUpdate(
            pending_tasks=[], budget_exceeded=True, halt_reason="budget", **accounting(usage)
        )
    if len(kept) < len(tasks):
        emit(
            Notice(
                level="warning",
                code="budget_cap",
                message=f"Budget allows {len(kept)} of {len(tasks)} planned workers.",
            )
        )
    return SupervisorUpdate(
        pending_tasks=kept, budget_exceeded=False, halt_reason=None, **accounting(usage)
    )


def route_from_supervisor(state: ResearchState) -> list[Send] | Literal["finalize"]:
    tasks = state["pending_tasks"]
    if not tasks:
        return "finalize"
    known = sorted(
        {e.url for e in state["evidence"]}
        | {f.url for r in state["worker_results"] for f in r.findings}
    )
    return [
        Send(
            "researcher_worker",
            WorkerState(run_id=state["run_id"], task=task, depth=state["depth"], known_urls=known),
        )
        for task in tasks
    ]
