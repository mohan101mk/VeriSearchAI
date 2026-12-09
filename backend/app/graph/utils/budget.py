"""Token and USD accounting helpers.

Costs are computed from the official per-token price table in ``config.py``
(thinking tokens billed at the output rate) plus Tavily credits. On a free-tier
key the real bill is $0; the meter still charges list prices so the budget cap
means the same thing everywhere.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Literal, TypedDict

from app.config import Settings, price_for
from app.schemas.domain import UsageEntry
from app.schemas.state import ResearchState


def llm_cost_usd(model: str, input_tokens: int, output_tokens: int, thinking_tokens: int) -> float:
    price = price_for(model)
    return (
        input_tokens * price.input_per_m + (output_tokens + thinking_tokens) * price.output_per_m
    ) / 1_000_000


def llm_usage(
    *,
    node: str,
    role: str,
    model: str,
    input_tokens: int,
    output_tokens: int,
    thinking_tokens: int,
    fallback: bool,
) -> UsageEntry:
    return UsageEntry(
        node=node,
        role=role,
        kind="llm",
        model=model,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        thinking_tokens=thinking_tokens,
        cost_usd=llm_cost_usd(model, input_tokens, output_tokens, thinking_tokens),
        fallback=fallback,
    )


def search_usage(
    *,
    node: str,
    provider: str,
    search_depth: Literal["basic", "advanced"],
    settings: Settings,
) -> UsageEntry:
    return UsageEntry(
        node=node,
        role="search",
        kind="search",
        model=f"{provider}:{search_depth}",
        cost_usd=settings.search_cost_usd(search_depth),
    )


class AccountingUpdate(TypedDict):
    usage: list[UsageEntry]
    spent_usd: float
    total_tokens: int


def accounting(entries: Iterable[UsageEntry]) -> AccountingUpdate:
    """The partial state update that records ``entries`` through the additive reducers."""
    items = list(entries)
    return AccountingUpdate(
        usage=items,
        spent_usd=sum(e.cost_usd for e in items),
        total_tokens=sum(e.total_tokens for e in items),
    )


def remaining_budget(state: ResearchState) -> float:
    return state["max_budget_usd"] - state["spent_usd"]


def over_budget(state: ResearchState) -> bool:
    return state["spent_usd"] >= state["max_budget_usd"]
