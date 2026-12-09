"""FastAPI app: POST /api/research/stream (SSE), GET /health, GET /api/config."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterable
from typing import Annotated

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.sse import EventSourceResponse, ServerSentEvent
from pydantic import BaseModel, Field

from app.config import DEPTH_PROFILES, Depth, get_settings
from app.runtime import build_context
from app.streaming import ResearchRequest, stream_research

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

settings = get_settings()
app = FastAPI(title="VeriSearch", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.cors_origins.split(",") if o.strip()],
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


class ResearchBody(BaseModel):
    query: Annotated[str, Field(min_length=3, max_length=500)]
    depth: Depth = "standard"
    budget_usd: Annotated[float | None, Field(ge=0.0, le=10.0)] = None
    max_audit_loops: Annotated[int | None, Field(ge=0, le=3)] = None
    enable_auditor: bool = True


class Health(BaseModel):
    status: str
    mock_mode: bool
    models: dict[str, str]


class DepthInfo(BaseModel):
    sub_questions: int
    queries_per_sub_question: int
    results_per_query: int
    target_words: int


class PublicConfig(BaseModel):
    mock_mode: bool
    models: dict[str, str]
    default_budget_usd: float
    min_budget_usd: float
    max_budget_usd: float
    max_audit_loops: int
    depths: dict[str, DepthInfo]


@app.get("/health")
async def health() -> Health:
    return Health(status="ok", mock_mode=settings.mock_mode, models=settings.primary_models())


@app.get("/api/config")
async def public_config() -> PublicConfig:
    return PublicConfig(
        mock_mode=settings.mock_mode,
        models=settings.primary_models(),
        default_budget_usd=settings.default_budget_usd,
        min_budget_usd=settings.min_budget_usd,
        max_budget_usd=settings.max_budget_usd,
        max_audit_loops=settings.max_audit_loops,
        depths={
            name: DepthInfo(
                sub_questions=p.sub_questions,
                queries_per_sub_question=p.queries_per_sub_question,
                results_per_query=p.results_per_query,
                target_words=p.target_words,
            )
            for name, p in DEPTH_PROFILES.items()
        },
    )


@app.post("/api/research/stream", response_class=EventSourceResponse)
async def research_stream(body: ResearchBody) -> AsyncIterable[ServerSentEvent]:
    request = ResearchRequest(
        query=body.query.strip(),
        depth=body.depth,
        budget_usd=body.budget_usd,
        max_audit_loops=body.max_audit_loops,
        enable_auditor=body.enable_auditor,
    )
    async for event in stream_research(request, build_context(settings)):
        yield ServerSentEvent(
            data=event.model_dump(mode="json"), event=event.type, id=str(event.seq)
        )
