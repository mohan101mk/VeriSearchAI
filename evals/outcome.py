"""Records shared by the benchmark: queries, one run's outcome, its judgement and probe."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

ConfigName = Literal["baseline", "no_auditor", "audited"]
CONFIGS: tuple[ConfigName, ...] = ("baseline", "no_auditor", "audited")
CONFIG_LABEL: dict[ConfigName, str] = {
    "baseline": "Baseline (single search + summarise)",
    "no_auditor": "VeriSearch, no auditor",
    "audited": "VeriSearch, audited",
}

Category = Literal["multi_hop", "temporal", "conflicting"]

DATASET_PATH = Path(__file__).resolve().parent / "dataset.json"


class Query(BaseModel):
    id: str
    category: Category
    query: str
    note: str = ""
    smoke: bool = False


def load_dataset(path: Path = DATASET_PATH) -> list[Query]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    return [Query.model_validate(item) for item in raw["queries"]]


class Source(BaseModel):
    """One entry of the evidence a run had, as the judge and the probe see it."""

    source_id: str
    title: str
    url: str
    text: str
    sub_question: str = ""


# --------------------------------------------------------------------------- judging

JudgeVerdict = Literal["supported", "partially_supported", "unsupported"]
CitationLabel = Literal["states", "partial", "irrelevant"]


class SentenceScore(BaseModel):
    sentence_id: int
    text: str
    cited: list[str]
    is_claim: bool
    # Against every source the run had (faithfulness).
    verdict: JudgeVerdict
    # Against only the sources the sentence cites, read together (citation support).
    cited_together: JudgeVerdict = "unsupported"
    # Per cited source: does it state the sentence, part of it, or none of it?
    citation_labels: dict[str, CitationLabel] = Field(default_factory=dict)
    note: str = ""
    # What the deterministic figure guard changed, if anything.
    guard: str = ""


class Judgement(BaseModel):
    kind: Literal["llm", "heuristic"]
    models: list[str] = Field(default_factory=list)
    sentences: list[SentenceScore] = Field(default_factory=list)
    unjudged_sentences: int = 0
    cost_usd: float = 0.0
    error: str | None = None

    @property
    def claims(self) -> list[SentenceScore]:
        return [s for s in self.sentences if s.is_claim]

    @property
    def supported(self) -> int:
        return sum(1 for s in self.claims if s.verdict == "supported")

    @property
    def partial(self) -> int:
        return sum(1 for s in self.claims if s.verdict == "partially_supported")

    @property
    def faithfulness(self) -> float | None:
        """Share of claims the run's own evidence fully states (DeepEval's notion)."""
        claims = self.claims
        return self.supported / len(claims) if claims else None

    @property
    def cited_support(self) -> int:
        return sum(1 for s in self.claims if s.cited and s.cited_together == "supported")

    @property
    def citation_support(self) -> float | None:
        """Share of claims whose own citations, read together, fully state them (ALCE recall)."""
        claims = self.claims
        return self.cited_support / len(claims) if claims else None

    @property
    def citations(self) -> int:
        return sum(len(set(s.cited)) for s in self.claims)

    @property
    def relevant_citations(self) -> int:
        return sum(
            1
            for s in self.claims
            for sid in set(s.cited)
            if s.citation_labels.get(sid, "irrelevant") != "irrelevant"
        )

    @property
    def citation_precision(self) -> float | None:
        """Share of [S#] citations that state at least part of their claim (ALCE precision)."""
        total = self.citations
        return self.relevant_citations / total if total else None

    @property
    def cited_claim_rate(self) -> float | None:
        claims = self.claims
        return sum(1 for s in claims if s.cited) / len(claims) if claims else None

    @property
    def guarded(self) -> int:
        return sum(1 for s in self.claims if s.guard)


# --------------------------------------------------------------------------- probe

PlantKind = Literal["misattribution", "fabricated_number"]


class Plant(BaseModel):
    kind: PlantKind
    original: str
    planted: str
    detail: str
    caught: bool = False
    verdicts: list[str] = Field(default_factory=list)


class ProbeResult(BaseModel):
    """Planted errors fed to the auditor, and whether it flagged each one."""

    plants: list[Plant] = Field(default_factory=list)
    unplanted_claims: int = 0
    unplanted_flagged: int = 0
    cost_usd: float = 0.0
    error: str | None = None

    @property
    def caught(self) -> int:
        return sum(1 for p in self.plants if p.caught)


# --------------------------------------------------------------------------- one run


class RunOutcome(BaseModel):
    config: ConfigName
    query_id: str
    category: Category
    query: str
    markdown: str = ""
    sources: list[Source] = Field(default_factory=list)
    latency_s: float = 0.0
    cost_usd: float = 0.0
    models: dict[str, str] = Field(default_factory=dict)
    halt_reason: str | None = None
    error: str | None = None
    # The pipeline's own audit numbers (audited runs), for comparison with the judge.
    pipeline_faithfulness: float | None = None
    pipeline_claims: int | None = None
    revised_claims: int | None = None
    audit_loops: int | None = None
    judgement: Judgement | None = None
    probe: ProbeResult | None = None

    @property
    def degraded(self) -> bool:
        return self.halt_reason == "models_unavailable"

    @property
    def complete(self) -> bool:
        """Finished normally with a report the judge scored."""
        return (
            self.error is None
            and not self.degraded
            and bool(self.markdown.strip())
            and self.judgement is not None
            and self.judgement.error is None
        )
