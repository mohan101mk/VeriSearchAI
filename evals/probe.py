"""Catch-rate probe: plant known-bad citations in a finished report and audit it.

Two kinds of planted error, mirroring how cited reports go wrong:

* misattribution: a sentence's only citation is swapped for a source from the
  same register that does not state it (the backend's planted-citation test,
  run on real reports);
* fabricated number: a figure in a cited sentence is changed to one its cited
  source does not contain.

The planted report goes through the real auditor node once (no remediation).
A plant counts as caught when any claim the auditor extracts from that sentence
is not marked verified. Planting into the audited run's final report means the
unplanted sentences were already verified once, so flags on them estimate the
auditor's false-alarm rate.

Baseline and no-auditor runs have no checker, so every planted error in them
would pass through: their catch rate is 0 by construction and is not probed.
"""

from __future__ import annotations

import random
import re
import time
from dataclasses import dataclass

from langgraph.runtime import Runtime

from app.graph.nodes.auditor import auditor_node
from app.graph.utils.text import replace_citation, segment_markdown, strip_citations, token_coverage
from app.llm.gemini import LLMUnavailableError
from app.runtime import RunContext
from app.schemas.domain import EvidenceChunk, Sentence
from app.schemas.state import initial_state

from .outcome import Plant, PlantKind, ProbeResult, RunOutcome, Source

PER_KIND = 2
KINDS: tuple[PlantKind, ...] = ("fabricated_number", "misattribution")
DECOY_MAX_COVERAGE = 0.25

_NUMBER_RE = re.compile(r"(?<![\w.,])(\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?(?![\w]|[.,]\d)")


@dataclass(frozen=True, slots=True)
class PlantSpec:
    kind: PlantKind
    original: str
    planted: str
    detail: str


def _is_year(value: float, text: str) -> bool:
    return value.is_integer() and 1800 <= value <= 2100 and "," not in text


def mutate_number(sentence: str, cited_texts: list[str]) -> tuple[str, str] | None:
    """Change one non-year figure to a value none of the cited sources contains."""
    for match in _NUMBER_RE.finditer(sentence):
        whole, decimals = match.group(1), match.group(2) or ""
        token = whole + decimals
        value = float(token.replace(",", ""))
        if _is_year(value, token) or value == 0:
            continue
        if decimals:
            places = len(decimals) - 1
            new_value = round(value * 1.8 + 0.1, places)
            new_token = f"{new_value:.{places}f}"
        else:
            new_int = int(value) + max(7, round(value * 0.6))
            new_token = f"{new_int:,}" if "," in whole else str(new_int)
        if any(new_token in text for text in cited_texts):
            continue
        planted = sentence[: match.start()] + new_token + sentence[match.end() :]
        return planted, f"{token} → {new_token}"
    return None


def misattribute(sentence: Sentence, sources: dict[str, Source]) -> tuple[str, str] | None:
    """Swap a single-citation sentence's source for one that does not state it."""
    if len(sentence.cited_source_ids) != 1:
        return None
    (cited,) = sentence.cited_source_ids
    body = strip_citations(sentence.text)
    decoys = sorted(
        (token_coverage(body, s.text), sid)
        for sid, s in sources.items()
        if sid != cited and token_coverage(body, s.text) < DECOY_MAX_COVERAGE
    )
    if cited not in sources or not decoys:
        return None
    decoy = decoys[0][1]
    return replace_citation(sentence.text, cited, decoy), f"{cited} → {decoy}"


def plant_errors(
    markdown: str, sources: list[Source], *, seed: str, per_kind: int = PER_KIND
) -> tuple[str, list[PlantSpec]]:
    """Return the planted markdown and what was planted (deterministic for a seed)."""
    by_id = {s.source_id: s for s in sources}
    sentences = [s for s in segment_markdown(markdown) if s.cited_source_ids]
    order = list(sentences)
    random.Random(seed).shuffle(order)

    specs: list[PlantSpec] = []
    used: set[str] = set()
    counts: dict[PlantKind, int] = {"misattribution": 0, "fabricated_number": 0}
    for sentence in order:
        if sentence.text in used or markdown.count(sentence.text) != 1:
            continue
        for kind in KINDS:
            if counts[kind] >= per_kind:
                continue
            if kind == "misattribution":
                result = misattribute(sentence, by_id)
            else:
                texts = [by_id[c].text for c in sentence.cited_source_ids if c in by_id]
                result = mutate_number(sentence.text, texts)
            if result is None:
                continue
            planted, detail = result
            specs.append(PlantSpec(kind, sentence.text, planted, detail))
            counts[kind] += 1
            used.add(sentence.text)
            break
        if all(n >= per_kind for n in counts.values()):
            break

    planted_md = markdown
    for spec in specs:
        planted_md = planted_md.replace(spec.original, spec.planted, 1)
    return planted_md, specs


def _registry(sources: list[Source]) -> list[EvidenceChunk]:
    return [
        EvidenceChunk(
            source_id=s.source_id,
            url=s.url,
            title=s.title,
            verbatim_snippet=s.text,
            sub_question_id="Q1",
            sub_question=s.sub_question or "probe",
            query="probe",
            task_id="probe",
            loop=0,
        )
        for s in sources
    ]


def _overlaps(anchor: str, span: tuple[int, int], markdown: str) -> bool:
    start = markdown.find(anchor)
    return start != -1 and start < span[1] and start + len(anchor) > span[0]


async def run_probe(outcome: RunOutcome, ctx: RunContext) -> ProbeResult:
    planted_md, specs = plant_errors(outcome.markdown, outcome.sources, seed=outcome.query_id)
    result = ProbeResult()
    if not specs:
        result.error = "no plantable sentences"
        return result

    state = initial_state(
        run_id=f"probe-{outcome.query_id}",
        query=outcome.query,
        depth="quick",
        max_budget_usd=1.0,
        max_audit_loops=0,
        started_at=time.time(),
        enable_auditor=True,
    )
    state["evidence"] = _registry(outcome.sources)
    state["draft_markdown"] = planted_md
    state["draft_revision"] = 1
    try:
        update = await auditor_node(state, Runtime(context=ctx))
    except LLMUnavailableError as err:
        result.error = f"auditor unavailable: {err}"
        return result

    audits = update["claim_audits"]
    result.cost_usd = sum(u.cost_usd for u in update["usage"])
    if any(a.verdict == "not_checked" for a in audits):
        result.error = "auditor ran out of model capacity during the probe"

    spans: list[tuple[int, int]] = []
    for spec in specs:
        start = planted_md.find(spec.planted)
        span = (start, start + len(spec.planted))
        spans.append(span)
        mine = [a for a in audits if _overlaps(a.anchor, span, planted_md)]
        result.plants.append(
            Plant(
                kind=spec.kind,
                original=spec.original,
                planted=spec.planted,
                detail=spec.detail,
                caught=any(a.status != "verified" for a in mine),
                verdicts=[a.verdict for a in mine],
            )
        )
    others = [a for a in audits if not any(_overlaps(a.anchor, s, planted_md) for s in spans)]
    result.unplanted_claims = len(others)
    result.unplanted_flagged = sum(1 for a in others if a.status != "verified")
    return result
