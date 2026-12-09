"""LLM-as-a-judge for claim-level faithfulness and citation precision.

The spec allows DeepEval's FaithfulnessMetric or an LLM-as-a-judge fallback when
no DeepEval judge key is set. DeepEval's default judge needs an OpenAI key, which
this project does not use, so this is the fallback: a Gemini judge with its own
prompt, written independently of the pipeline's auditor prompt.

Two separate questions per sentence:

* faithfulness: is the sentence stated by *any* evidence the run had? (DeepEval's
  definition: consistency with the retrieval context.)
* citation precision: of the sources the sentence cites, which actually state it?

Mock mode swaps in a lexical-overlap heuristic so the harness can be exercised
without keys. Heuristic scores check the plumbing; they are not results.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from app.config import ModelRole
from app.graph.utils.text import content_tokens, segment_markdown, strip_citations, token_coverage
from app.llm.gemini import GeminiClient, LLMUnavailableError
from app.schemas.domain import Sentence

from .outcome import Judgement, RunOutcome, SentenceScore, Source

JUDGE_SYSTEM = """You are an exacting fact-checker. You score a research report sentence by sentence against the evidence its author had, and nothing else.

For every numbered sentence return:
- is_claim: true if the sentence asserts something checkable about the world (a fact, figure, date, finding, comparison or cause). False for signposting, questions, and sentences that only describe the report itself.
- verdict, judged against the WHOLE evidence list, not only the sources the sentence cites:
  - supported: the evidence states every part of the sentence, including its numbers, dates, scope and strength of wording.
  - partially_supported: the core is in the evidence but some detail is not (an added figure, a broader scope, a stronger word, a dropped qualifier).
  - unsupported: the evidence does not state it, or contradicts it.
- supporting_citations: of the source ids the sentence itself cites, those whose text fully states the sentence. Empty when it cites none, or none of its cited sources states it.
- note: under 20 words; for anything not supported, say what is missing.

Use only the evidence text. A sentence that is true in the world but not stated in the evidence is unsupported. Paraphrase is fine; added specifics are not. Return one entry for every sentence number."""

BATCH = 40
SUPPORTED_COVERAGE = 0.75
PARTIAL_COVERAGE = 0.5


class SentenceVerdict(BaseModel):
    sentence_id: int
    is_claim: bool
    verdict: Literal["supported", "partially_supported", "unsupported"]
    supporting_citations: list[str] = Field(default_factory=list)
    note: str = ""


class JudgeOutput(BaseModel):
    judgements: list[SentenceVerdict]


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
    return SentenceScore(
        sentence_id=sentence.sentence_id,
        text=sentence.text,
        cited=cited,
        is_claim=verdict.is_claim,
        verdict=verdict.verdict,
        supporting_citations=[c for c in verdict.supporting_citations if c in cited],
        note=verdict.note,
    )


def heuristic_verdict(sentence: Sentence, sources: dict[str, str]) -> SentenceVerdict:
    body = strip_citations(sentence.text)
    coverage = {sid: token_coverage(body, text) for sid, text in sources.items()}
    best = max(coverage.values(), default=0.0)
    verdict: Literal["supported", "partially_supported", "unsupported"] = (
        "supported"
        if best >= SUPPORTED_COVERAGE
        else "partially_supported"
        if best >= PARTIAL_COVERAGE
        else "unsupported"
    )
    return SentenceVerdict(
        sentence_id=sentence.sentence_id,
        is_claim=len(content_tokens(body)) >= 4,
        verdict=verdict,
        supporting_citations=[
            c for c in sentence.cited_source_ids if coverage.get(c, 0.0) >= SUPPORTED_COVERAGE
        ],
        note=f"best lexical coverage {best:.2f}",
    )


async def judge_run(outcome: RunOutcome, llm: GeminiClient | None) -> Judgement:
    sentences = segment_markdown(outcome.markdown)
    if llm is None:
        texts = {s.source_id: s.text for s in outcome.sources}
        return Judgement(
            kind="heuristic",
            sentences=[_score(s, heuristic_verdict(s, texts)) for s in sentences],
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
                judgement.sentences.append(_score(by_id[verdict.sentence_id], verdict))
    judgement.sentences.sort(key=lambda s: s.sentence_id)
    judgement.unjudged_sentences = len(sentences) - len(seen)
    return judgement
