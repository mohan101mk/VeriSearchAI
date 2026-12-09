"""StateGraph wiring.

    START -> scope -> supervisor --Send()--> researcher_worker (xN, parallel)
                         ^   \\                    |
                         |    \\-> finalize         v
                         |                 evidence_registry -> synthesizer -> auditor
                         |                         \\               \\            |
                         +------- remediate --------\\---------------\\-----------+
                                                    \\-> finalize <---\\----------/

Every conditional edge enforces the budget cap; the auditor's edge also
enforces the remediation-loop cap.
"""

from __future__ import annotations

from functools import lru_cache

import httpx
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import RetryPolicy

from app.graph.nodes.auditor import auditor_node, route_after_audit
from app.graph.nodes.finalize import finalize_node
from app.graph.nodes.registry import evidence_registry_node, route_after_registry
from app.graph.nodes.scope import scope_node
from app.graph.nodes.supervisor import route_from_supervisor, supervisor_node
from app.graph.nodes.synthesizer import route_after_synthesis, synthesizer_node
from app.graph.nodes.worker import researcher_worker
from app.llm.gemini import TransientLLMError
from app.runtime import RunContext
from app.schemas.state import ResearchState, WorkerState


def is_transient(error: Exception) -> bool:
    """Node-level retries are for transport hiccups only; model-chain exhaustion is final."""
    return isinstance(error, TransientLLMError | httpx.TransportError | TimeoutError)


LLM_RETRY = RetryPolicy(max_attempts=3, initial_interval=1.0, retry_on=is_transient)
WORKER_RETRY = RetryPolicy(max_attempts=2, initial_interval=1.0, retry_on=is_transient)

type ResearchGraph = CompiledStateGraph[ResearchState, RunContext, ResearchState, ResearchState]


def build_graph() -> ResearchGraph:
    builder = StateGraph(ResearchState, context_schema=RunContext)
    builder.add_node("scope", scope_node, retry_policy=LLM_RETRY)
    builder.add_node("supervisor", supervisor_node, retry_policy=LLM_RETRY)
    builder.add_node(
        "researcher_worker", researcher_worker, input_schema=WorkerState, retry_policy=WORKER_RETRY
    )
    builder.add_node("evidence_registry", evidence_registry_node)
    builder.add_node("synthesizer", synthesizer_node, retry_policy=LLM_RETRY)
    builder.add_node("auditor", auditor_node, retry_policy=LLM_RETRY)
    builder.add_node("finalize", finalize_node)

    builder.add_edge(START, "scope")
    builder.add_edge("scope", "supervisor")
    builder.add_conditional_edges(
        "supervisor", route_from_supervisor, ["researcher_worker", "finalize"]
    )
    builder.add_edge("researcher_worker", "evidence_registry")
    builder.add_conditional_edges(
        "evidence_registry", route_after_registry, ["synthesizer", "finalize"]
    )
    builder.add_conditional_edges("synthesizer", route_after_synthesis, ["auditor", "finalize"])
    builder.add_conditional_edges("auditor", route_after_audit, ["supervisor", "finalize"])
    builder.add_edge("finalize", END)
    return builder.compile()


@lru_cache(maxsize=1)
def get_graph() -> ResearchGraph:
    return build_graph()
