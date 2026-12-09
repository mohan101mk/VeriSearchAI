"""Web search: Tavily wrapper with URL de-duplication, plus a deterministic mock provider."""

from __future__ import annotations

import asyncio
import hashlib
import logging
import re
from typing import Any, Literal, Protocol
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from app.config import Settings
from app.schemas.domain import SearchHit

log = logging.getLogger("verisearch.search")

SearchDepth = Literal["basic", "advanced"]

_TRACKING_PARAMS = re.compile(r"^(utm_|fbclid|gclid|mc_|ref$|ref_|amp$)")


def canonical_url(url: str) -> str:
    """Normalise a URL for de-duplication: scheme/host case, www, tracking params, fragments."""
    parts = urlsplit(url.strip())
    host = parts.netloc.lower().removeprefix("www.")
    path = re.sub(r"/(amp/?)?$", "", parts.path) or "/"
    query = urlencode(
        sorted((k, v) for k, v in parse_qsl(parts.query) if not _TRACKING_PARAMS.match(k))
    )
    return urlunsplit(("https", host, path, query, ""))


def dedupe_hits(hits: list[SearchHit], known_urls: set[str] | None = None) -> list[SearchHit]:
    """Drop hits whose canonical URL was already seen (in this list or in ``known_urls``)."""
    seen = set(known_urls or ())
    out: list[SearchHit] = []
    for hit in sorted(hits, key=lambda h: -h.score):
        key = canonical_url(hit.url)
        if key in seen:
            continue
        seen.add(key)
        out.append(hit)
    return out


class SearchError(RuntimeError):
    pass


class SearchProvider(Protocol):
    name: str

    def depth_for(self, research_depth: str) -> SearchDepth: ...

    async def search(
        self, query: str, *, max_results: int, search_depth: SearchDepth
    ) -> list[SearchHit]: ...


# --------------------------------------------------------------------------- Tavily


def _as_str(value: object) -> str:
    return value if isinstance(value, str) else ""


class TavilySearch:
    name = "tavily"

    def __init__(self, settings: Settings) -> None:
        from tavily import AsyncTavilyClient

        if settings.tavily_api_key is None:
            raise ValueError("TAVILY_API_KEY is not set")
        self._client = AsyncTavilyClient(api_key=settings.tavily_api_key.get_secret_value())
        self._raw_chars = settings.search_raw_content_chars

    def depth_for(self, research_depth: str) -> SearchDepth:
        # Basic search (1 credit) + raw page text gives the compressor real pages
        # to quote from; advanced (2 credits) only pays off for deep runs.
        return "advanced" if research_depth == "deep" else "basic"

    async def search(
        self, query: str, *, max_results: int, search_depth: SearchDepth
    ) -> list[SearchHit]:
        last_error: Exception | None = None
        for attempt in range(3):
            try:
                response: dict[str, Any] = await self._client.search(
                    query,
                    max_results=max_results,
                    search_depth=search_depth,
                    include_raw_content="text",
                )
                break
            except Exception as err:  # tavily raises its own + httpx errors
                last_error = err
                log.warning("tavily attempt %d failed: %s", attempt + 1, err)
                await asyncio.sleep(1.5 * (attempt + 1))
        else:
            raise SearchError(f"Tavily search failed: {last_error}")

        hits: list[SearchHit] = []
        results = response.get("results", [])
        for item in results if isinstance(results, list) else []:
            if not isinstance(item, dict):
                continue
            url = _as_str(item.get("url"))
            content = _as_str(item.get("content")).strip()
            if not url or not content:
                continue
            raw = _as_str(item.get("raw_content")).strip() or None
            score = item.get("score")
            hits.append(
                SearchHit(
                    url=url,
                    title=_as_str(item.get("title")).strip() or url,
                    content=content,
                    raw_content=raw[: self._raw_chars] if raw else None,
                    score=float(score) if isinstance(score, int | float) else 0.0,
                    published_date=_as_str(item.get("published_date")) or None,
                    query=query,
                )
            )
        return hits


# --------------------------------------------------------------------------- mock

_PUBLISHERS = (
    ("example.org", "Example Research Institute"),
    ("example.com", "Example Data Journal"),
    ("example.net", "Example Policy Review"),
    ("example.edu", "Example University Lab"),
    ("example.io", "Example Industry Monitor"),
)

_FACETS = (
    "annual review",
    "field survey",
    "technical brief",
    "market analysis",
    "longitudinal study",
    "policy memo",
)

_SENTENCE_TEMPLATES = (
    "The {facet} reports that {topic} grew by {pct}% between {y0} and {y1}, reaching {n} documented cases.",
    "According to the {facet}, adoption of {topic} remained concentrated in {k} countries as of {y1}.",
    "Analysts in the {facet} estimate that costs associated with {topic} fell {pct2}% over {span} years.",
    "The {facet} notes that {k} of the {n2} organisations surveyed cited regulation as the main constraint on {topic}.",
    "A {facet} published in {y1} found that {pct}% of respondents expected {topic} to expand further by {y2}.",
)


def _seed(*parts: str) -> int:
    return int.from_bytes(hashlib.sha256("|".join(parts).encode()).digest()[:8], "big")


def topic_phrase(query: str) -> str:
    """The query's subject in a few words: "How fast is heat pump adoption growing?" -> "heat pump adoption"."""
    words = re.findall(r"[A-Za-z0-9][A-Za-z0-9\-']*", query)
    stop = {"what", "how", "why", "which", "who", "is", "are", "the", "a", "an", "of", "in",
            "on", "for", "and", "to", "does", "do", "did", "was", "were", "has", "have", "been",
            "between", "versus", "vs", "compare", "current", "state", "key", "main", "drivers",
            "evidence", "risks", "limitations", "disagreements", "about", "changed", "over",
            "time", "experts", "project", "next", "will", "would", "it", "its", "their", "fast",
            "growing", "much", "many", "really", "today", "now", "should", "can", "could"}  # fmt: skip
    kept = [w for w in words if w.lower() not in stop]
    return " ".join(kept[:5]).lower() or "the topic"


def mock_page(query: str, index: int) -> SearchHit:
    """A deterministic fake page for ``query``. Pure function of its inputs."""
    seed = _seed(query, str(index))
    topic = topic_phrase(query)
    domain, publisher = _PUBLISHERS[seed % len(_PUBLISHERS)]
    facet = _FACETS[(seed >> 8) % len(_FACETS)]
    y1 = 2021 + (seed >> 12) % 5
    values = {
        "facet": facet,
        "topic": topic,
        "pct": str(8 + (seed >> 16) % 40),
        "pct2": str(5 + (seed >> 20) % 30),
        "y0": str(y1 - 3),
        "y1": str(y1),
        "y2": str(y1 + 4),
        "n": f"{(1 + (seed >> 24) % 9) * 1_000:,}",
        "k": str(3 + (seed >> 28) % 9),
        "n2": str(20 + (seed >> 32) % 80),
        "span": str(2 + (seed >> 36) % 6),
    }
    order = [(seed >> (40 + 3 * i)) % len(_SENTENCE_TEMPLATES) for i in range(3)]
    picked = list(dict.fromkeys(order)) or [0]
    sentences = [_SENTENCE_TEMPLATES[i].format(**values) for i in picked]
    body = " ".join(s[0].upper() + s[1:] for s in sentences)
    slug = re.sub(r"[^a-z0-9]+", "-", f"{topic} {facet}").strip("-")
    return SearchHit(
        url=f"https://{domain}/mock/{slug}-{seed % 10_000}",
        title=f"{topic.title()}: {facet} ({publisher})",
        content=body,
        raw_content=f"{publisher} — {facet}.\n\n{body}\n\nThis page is synthetic mock data.",
        score=round(0.95 - index * 0.07, 3),
        published_date=f"{y1}-0{1 + seed % 9}-1{seed % 9}",
        query=query,
    )


class MockSearch:
    """Deterministic search results so the whole pipeline runs without API keys."""

    name = "mock"

    def __init__(self, latency_scale: float = 1.0) -> None:
        self._latency = latency_scale

    def depth_for(self, research_depth: str) -> SearchDepth:
        return "advanced" if research_depth == "deep" else "basic"

    async def search(
        self, query: str, *, max_results: int, search_depth: SearchDepth
    ) -> list[SearchHit]:
        if self._latency:
            await asyncio.sleep(self._latency * (0.35 + (_seed(query) % 40) / 100))
        return [mock_page(query, i) for i in range(max_results)]
