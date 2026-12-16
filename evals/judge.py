"""LLM-as-a-judge for claim faithfulness and citation quality, with a figure guard.

The spec allows DeepEval's FaithfulnessMetric or an LLM-as-a-judge fallback when
no DeepEval judge key is set. DeepEval's default judge needs an OpenAI key, which
this project does not use, so this is the fallback: a Gemini judge with its own
prompt, written independently of the pipeline's auditor prompt.

Three questions per sentence:

* faithfulness: is the sentence stated by *any* evidence the run had? (DeepEval's
  definition: consistency with the retrieval context.)
* citation support: do the sources the sentence cites, read together, state it?
  (ALCE's citation recall.)
* citation precision: does each cited source state at least part of it?
  (ALCE's citation precision.)

A small model grading its own family's writing is lenient: in the first smoke
run it credited sources for figures they do not contain. So a deterministic
figure guard runs after the model: every figure in a sentence (numbers other
than those in the question) must appear in the evidence credited for it, or the
verdict is lowered. Unit conversions ("1.2 TW" vs "1,200 GW") can trip it; that
errs strict, which is the safe side for a faithfulness score.

Mock mode swaps in a lexical-overlap heuristic so the harness can be exercised
without keys. Heuristic scores check the plumbing; they are not results.
"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field

from app.config import ModelRole
from app.graph.utils.text import content_tokens, segment_markdown, strip_citations, token_coverage
from app.llm.base import LLMUnavailableError
from app.llm.client import LLMClient
from app.schemas.domain import Sentence

from .outcome import CitationLabel, Judgement, JudgeVerdict, RunOutcome, SentenceScore, Source

JUDGE_SYSTEM = """You are an exacting fact-checker. You score a research report sentence by sentence against the evidence its author had, and nothing else. Be strict: when in doubt, the lower verdict is correct.

For every numbered sentence return:
- is_claim: true if the sentence asserts something checkable about the world (a fact, figure, date, finding, comparison or cause). False for signposting, questions, and sentences that only describe the report itself.
- verdict, judged against the WHOLE evidence list:
  - supported: the evidence states every part of the sentence, including each number, date, scope and the strength of its wording.
  - partially_supported: the core is in the evidence but some detail is not (a figure, a broader scope, a stronger word, a dropped qualifier).
  - unsupported: the evidence does not state it, or contradicts it.
- cited_together: the same scale, judged against ONLY the sources the sentence cites, read together. "unsupported" when it cites nothing.
- citations: one entry per source id the sentence cites, labelled
  - states: that source alone states the whole sentence;
  - partial: it states some specific part the sentence uses (a figure, a finding, a named entity's role);
  - irrelevant: it states none of the sentence's specifics. Being on the same topic is irrelevant.
- note: under 20 words; for anything below supported, say what is missing.

Every figure, date and percentage must appear in the evidence you credit for it: a source that does not contain a figure does not state it. Use only the evidence text; a sentence that is true in the world but absent from the evidence is unsupported. Return one entry for every sentence number."""

BATCH = 40
SUPPORTED_COVERAGE = 0.75
PARTIAL_COVERAGE = 0.5
RELEVANT_COVERAGE = 0.3

Verdict3 = Literal["supported", "partially_supported", "unsupported"]


class CitationVerdict(BaseModel):
    source_id: str
    label: Literal["states", "partial", "irrelevant"]


class SentenceVerdict(BaseModel):
    sentence_id: int
    is_claim: bool
    verdict: Verdict3
    cited_together: Verdict3
    citations: list[CitationVerdict] = Field(default_factory=list)
    note: str = ""


class JudgeOutput(BaseModel):
    judgements: list[SentenceVerdict]


# --------------------------------------------------------------------------- figure guard

_FIGURE_RE = re.compile(r"(?<![\w.])\.\d+|\d+(?:[.,]\d+)*")
# "2023-24" names two years; the second must match "2024" in a source.
_YEAR_RANGE_RE = re.compile(r"\b(1[89]|20)(\d{2})\s*[-\u2013]\s*(\d{2})\b")


def figures(text: str) -> set[str]:
    """Numbers in ``text``, normalised so the same figure matches however it is written.

    "7,000" and "7000", ".22" and "0.22", "5.0" and "5", "2.5." and "2.5" are each
    one figure; "2023-24" is 2023 and 2024.
    """
    body = _YEAR_RANGE_RE.sub(r"\1\2 \1\3", strip_citations(text))
    found: set[str] = set()
    for token in _FIGURE_RE.findall(body):
        if re.fullmatch(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?", token):
            token = token.replace(",", "")
        token = token.strip(",").rstrip(".")
        if token.startswith("."):
            token = "0" + token
        if "." in token:
            token = token.rstrip("0").rstrip(".")
        if token and "," not in token:
            found.add(token)
    return found


def _lower(verdict: JudgeVerdict) -> JudgeVerdict:
    return "partially_supported" if verdict == "supported" else verdict


def apply_figure_guard(
    score: SentenceScore, source_figures: dict[str, set[str]], ignore: set[str]
) -> SentenceScore:
    claimed = figures(score.text) - ignore
    if not claimed:
        return score
    notes: list[str] = []
    register = set().union(*source_figures.values()) if source_figures else set()
    missing = sorted(claimed - register)
    if score.verdict == "supported" and missing:
        score.verdict = _lower(score.verdict)
        notes.append(f"figures not in any source: {', '.join(missing)}")
    cited = (
        set().union(*(source_figures.get(c, set()) for c in score.cited)) if score.cited else set()
    )
    missing_cited = sorted(claimed - cited)
    if score.cited_together == "supported" and missing_cited:
        score.cited_together = _lower(score.cited_together)
        notes.append(f"figures not in the cited sources: {', '.join(missing_cited)}")
    for sid, label in list(score.citation_labels.items()):
        own = source_figures.get(sid, set())
        if label == "states" and not claimed <= own:
            score.citation_labels[sid] = "partial"
            notes.append(f"{sid} lacks {', '.join(sorted(claimed - own))}")
    score.guard = "; ".join(notes)
    return score


# --------------------------------------------------------------------------- judging


def judge_prompt(query: str, sources: list[Source], sentences: list[Sentence]) -> str:
    evidence = "\n\n".join(f"[{s.source_id}] {s.title}\n{s.text}" for s in sources)
    lines = []
    for s in sentences:
        cites = ", ".join(s.cited_source_ids) or "nothing"
        lines.append(f"{s.sentence_id}. (cites {cites}) {strip_citations(s.text)}")
    return (
        f"Research question: {query}\n\n"
        f"EVIDENCE ({len(sources)} sources)\n\n{evidence}\n\n"
        f"REPORT SENTENCES ({len(sentences)})\n\n" + "\n".join(lines)
    )


def _score(sentence: Sentence, verdict: SentenceVerdict) -> SentenceScore:
    cited = list(sentence.cited_source_ids)
    given = {c.source_id: c.label for c in verdict.citations}
    labels: dict[str, CitationLabel] = {sid: given.get(sid, "irrelevant") for sid in cited}
    return SentenceScore(
        sentence_id=sentence.sentence_id,
        text=sentence.text,
        cited=cited,
        is_claim=verdict.is_claim,
        verdict=verdict.verdict,
        cited_together=verdict.cited_together if cited else "unsupported",
        citation_labels=labels,
        note=verdict.note,
    )


def _grade(coverage: float) -> Verdict3:
    if coverage >= SUPPORTED_COVERAGE:
        return "supported"
    return "partially_supported" if coverage >= PARTIAL_COVERAGE else "unsupported"


def heuristic_verdict(sentence: Sentence, sources: dict[str, str]) -> SentenceVerdict:
    body = strip_citations(sentence.text)
    coverage = {sid: token_coverage(body, text) for sid, text in sources.items()}
    cited_text = " ".join(sources.get(c, "") for c in sentence.cited_source_ids)
    labels = [
        CitationVerdict(
            source_id=c,
            label="states"
            if coverage.get(c, 0.0) >= SUPPORTED_COVERAGE
            else "partial"
            if coverage.get(c, 0.0) >= RELEVANT_COVERAGE
            else "irrelevant",
        )
        for c in sentence.cited_source_ids
    ]
    return SentenceVerdict(
        sentence_id=sentence.sentence_id,
        is_claim=len(content_tokens(body)) >= 4,
        verdict=_grade(max(coverage.values(), default=0.0)),
        cited_together=_grade(token_coverage(body, cited_text) if cited_text else 0.0),
        citations=labels,
        note="lexical coverage",
    )


async def judge_run(outcome: RunOutcome, llm: LLMClient | None) -> Judgement:
    sentences = segment_markdown(outcome.markdown)
    texts = {s.source_id: s.text for s in outcome.sources}
    source_figures = {sid: figures(text) for sid, text in texts.items()}
    ignore = figures(outcome.query)

    def guarded(sentence: Sentence, verdict: SentenceVerdict) -> SentenceScore:
        return apply_figure_guard(_score(sentence, verdict), source_figures, ignore)

    if llm is None:
        return Judgement(
            kind="heuristic",
            sentences=[guarded(s, heuristic_verdict(s, texts)) for s in sentences],
        )

    judgement = Judgement(kind="llm")
    by_id = {s.sentence_id: s for s in sentences}
    seen: set[int] = set()
    for start in range(0, len(sentences), BATCH):
        batch = sentences[start : start + BATCH]
        try:
            call = await llm.structured(
                role=ModelRole.JUDGE,
                node="judge",
                system=JUDGE_SYSTEM,
                prompt=judge_prompt(outcome.query, outcome.sources, batch),
                schema=JudgeOutput,
            )
        except LLMUnavailableError as err:
            judgement.error = f"judge unavailable: {err}"
            break
        judgement.cost_usd += sum(u.cost_usd for u in call.usage)
        for model in (u.model for u in call.usage):
            if model not in judgement.models:
                judgement.models.append(model)
        allowed = {s.sentence_id for s in batch}
        for verdict in call.parsed.judgements:
            if verdict.sentence_id in allowed and verdict.sentence_id not in seen:
                seen.add(verdict.sentence_id)
                judgement.sentences.append(guarded(by_id[verdict.sentence_id], verdict))
    judgement.sentences.sort(key=lambda s: s.sentence_id)
    judgement.unjudged_sentences = len(sentences) - len(seen)
    return judgement
