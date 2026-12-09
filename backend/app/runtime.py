"""Per-run dependencies injected into every node through LangGraph's runtime context."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

from app.agents.base import ResearchAgents
from app.config import Settings, get_settings
from app.tools.search import MockSearch, SearchProvider, TavilySearch


@dataclass(frozen=True, slots=True)
class RunContext:
    settings: Settings
    agents: ResearchAgents
    search: SearchProvider
    today: str  # ISO date, so prompts can anchor time-sensitive questions

    @property
    def mock_mode(self) -> bool:
        return self.search.name == "mock"


_PROVIDERS: dict[int, tuple[Settings, ResearchAgents, SearchProvider]] = {}


def _providers(settings: Settings) -> tuple[ResearchAgents, SearchProvider]:
    """Build providers once per Settings object (clients hold connection pools)."""
    cached = _PROVIDERS.get(id(settings))
    if cached is not None and cached[0] is settings:
        return cached[1], cached[2]
    agents: ResearchAgents
    search: SearchProvider
    if settings.mock_mode:
        from app.agents.mock_agents import MockAgents

        agents, search = MockAgents(settings), MockSearch(settings.mock_latency_scale)
    else:
        from app.agents.gemini_agents import GeminiAgents

        agents, search = GeminiAgents(settings), TavilySearch(settings)
    _PROVIDERS[id(settings)] = (settings, agents, search)
    return agents, search


def build_context(settings: Settings | None = None) -> RunContext:
    resolved = settings or get_settings()
    agents, search = _providers(resolved)
    return RunContext(
        settings=resolved,
        agents=agents,
        search=search,
        today=dt.date.today().isoformat(),
    )
