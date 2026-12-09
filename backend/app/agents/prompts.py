"""Prompt builders. Pure functions: data in, (system, user) strings out."""

from __future__ import annotations

import json

from app.agents.base import EditRequest
from app.config import DepthProfile
from app.schemas.domain import (
    AtomicClaim,
    ClaimAudit,
    EvidenceChunk,
    SearchHit,
    Sentence,
    SubQuestion,
    WorkerResult,
    WorkerTask,
)

Prompt = tuple[str, str]


def render_registry(registry: list[EvidenceChunk], *, snippet_chars: int = 900) -> str:
    blocks = []
    for chunk in registry:
        snippet = chunk.verbatim_snippet[:snippet_chars]
        date = f" ({chunk.published_date})" if chunk.published_date else ""
        blocks.append(
            f'[{chunk.source_id}] {chunk.title}{date}\nURL: {chunk.url}\nSNIPPET: "{snippet}"'
        )
    return "\n\n".join(blocks)


# --------------------------------------------------------------------------- scope

SCOPE_SYSTEM = """You are the scoping agent of a deep-research system.
Decompose the user's research question into NON-OVERLAPPING sub-questions that together answer it completely.

Rules:
- Each sub-question covers a distinct facet (e.g. definitions/current state, quantitative evidence, causes or mechanisms, disagreements and risks, recent developments or outlook). No two may be answerable by the same search.
- Make each specific and independently searchable: name entities, places, metrics and time ranges explicitly; never rely on pronouns that refer to other sub-questions.
- For each, write web search queries in keyword style (3-12 words), the way an expert would type them into a search engine. Prefer queries that surface primary sources (official statistics, papers, filings, agencies).
- If the question is time-sensitive, anchor queries to recent years relative to today's date.
- The rationale is one short sentence on why this facet is needed."""


def scope_prompt(query: str, profile: DepthProfile, today: str) -> Prompt:
    user = (
        f"Today's date: {today}\n"
        f"Research question: {query}\n\n"
        f"Produce exactly {profile.sub_questions} sub-questions, each with exactly "
        f"{profile.queries_per_sub_question} search quer"
        f"{'y' if profile.queries_per_sub_question == 1 else 'ies'}."
    )
    return SCOPE_SYSTEM, user


# --------------------------------------------------------------------------- compression

COMPRESS_SYSTEM = """You are a research worker with an isolated context. You receive one sub-question and raw web search results.
Your job is to select the passages that best answer the sub-question and copy them VERBATIM.

Rules for verbatim_quote:
- Copy 1-3 consecutive sentences exactly as they appear in that result's text: same words, same numbers, same order. Do not paraphrase, summarise, translate, fix typos, or join text from different places.
- Prefer passages that state concrete facts: figures, dates, named entities, findings. Skip navigation text, ads, cookie banners, and opinion without evidence.
- Each quote must be self-contained enough to support a claim on its own (40-600 characters).
- Prefer different results over several quotes from the same result, unless one source is clearly the primary authority.
- If no result is relevant, return no passages.

notes: 2-5 bullet lines (max 120 words total) stating what the selected passages establish, each ending with the result reference like [R2]. Mention conflicts between results explicitly."""


def compress_prompt(task: WorkerTask, hits: list[SearchHit], max_passages: int) -> Prompt:
    parts = [f"Sub-question: {task.question}", f"Select at most {max_passages} passages.", ""]
    for i, hit in enumerate(hits, start=1):
        text = hit.raw_content or hit.content
        date = f"\nPublished: {hit.published_date}" if hit.published_date else ""
        parts.append(
            f"=== Result R{i} ===\nTitle: {hit.title}\nURL: {hit.url}{date}\n"
            f"Search extract: {hit.content}\nPage text:\n{text}\n"
        )
    return COMPRESS_SYSTEM, "\n".join(parts)


# --------------------------------------------------------------------------- synthesis

SYNTH_SYSTEM = """You are the synthesis agent of a deep-research system. Write a rigorous, well-structured research report in GitHub-flavoured Markdown.

Citation rules (the report is audited claim-by-claim against the snippets, so follow them exactly):
- Every sentence that states a fact ends with one or more citations like [S3] or [S3][S7], placed before the final full stop: "... in 2024 [S3]."
- Cite ONLY ids listed in the Evidence Registry. Never invent ids. Never cite a source for something its SNIPPET does not explicitly say: the snippet is all the auditor will see.
- Do not add facts, numbers, or dates from your own knowledge. If the evidence is thin, say so plainly instead of filling the gap.
- Keep numbers, units, dates and qualifiers exactly as the snippet states them. Do not round, extrapolate or generalise ("some" is not "most"; one trial is not "clinical trials").
- Do not add intensifiers or rankings the snippet does not use ("rapid", "primary", "significant", "most important").
- Opening and summary sentences state facts too: cite the sources of the sentences they summarise.
- If sources disagree, say so in one sentence and cite each side.
- Each sentence should make one or two checkable claims; avoid long compound sentences.

Structure:
- Start with "# " and a precise title.
- A 2-3 sentence direct answer under the title (cited).
- "## " sections organised by theme, not by source. Use a short table only if it genuinely helps compare figures (every cell with a fact gets a citation).
- End with "## Limitations and open questions": what the evidence does not settle (may be uncited if it makes no factual claim).
- Do NOT include a references or sources section; the application renders sources from the registry."""


def synth_prompt(
    query: str,
    sub_questions: list[SubQuestion],
    results: list[WorkerResult],
    registry: list[EvidenceChunk],
    profile: DepthProfile,
    today: str,
) -> Prompt:
    sq = "\n".join(f"- {q.id}: {q.question}" for q in sub_questions)
    notes = "\n\n".join(
        f"[{r.sub_question_id} / {r.task_id}] {r.question}\n{r.notes}" for r in results if r.notes
    )
    user = (
        f"Today's date: {today}\n"
        f"Research question: {query}\n"
        f"Target length: about {profile.target_words} words.\n\n"
        f"Sub-questions researched:\n{sq}\n\n"
        f"Worker notes (orientation only; [R#] refer to worker-local results, never cite them):\n{notes}\n\n"
        f"EVIDENCE REGISTRY (the only citable sources):\n\n{render_registry(registry)}"
    )
    return SYNTH_SYSTEM, user


# --------------------------------------------------------------------------- claim extraction

EXTRACT_SYSTEM = """You extract atomic factual claims from a research report for a citation audit.

For each numbered sentence:
- Split it into atomic claims: each a single checkable assertion. Most sentences yield 1 claim; compound sentences 2-3.
- Make each claim self-contained: replace pronouns and vague references with the entity they refer to, using the sentence itself. Keep every number, unit, date, and qualifier exactly as written.
- cited_source_ids: the [S#] ids from that sentence that are meant to support this claim (usually all of the sentence's ids). Use [] if the sentence has none.
- Skip sentences that make no factual claim (transitions, statements about the report itself, pure questions, statements that evidence is lacking)."""


def extract_prompt(sentences: list[Sentence]) -> Prompt:
    lines = [f"{s.sentence_id}. {s.text}" for s in sentences]
    return EXTRACT_SYSTEM, "Sentences:\n" + "\n".join(lines)


# --------------------------------------------------------------------------- audit

AUDIT_SYSTEM = """You are an ADVERSARIAL citation auditor. Your job is to catch citation errors, not to be agreeable.
Judge each claim STRICTLY against the verbatim SNIPPETS of the sources it cites. Ignore your own world knowledge entirely: a true claim whose cited snippet does not state it is NOT supported.

Verdicts:
- supported: the cited snippet(s) explicitly state everything in the claim, including every number, date, unit, scope and qualifier.
- partially_supported: the core is stated but a detail is missing, different, or overstated (a number, a date, "most" vs "some", a broader scope than the snippet).
- unsupported: the cited snippets do not state the claim, and no other registry snippet does either.
- contradicted: a cited snippet states something incompatible with the claim.
- misattributed: the cited snippets do not support the claim but ANOTHER registry source's snippet does; put that id in suggested_source_id.

Fields:
- supporting_source_id / supporting_quote: the cited source and the exact span copied character-for-character from its snippet that supports (or contradicts) the claim. Empty strings if none.
- suggested_source_id: only for misattributed, else "".
- reasoning: 1-2 specific sentences naming what matches or what is missing (e.g. "Snippet gives 12%, claim says 15%.").

Be strict about numbers and qualifiers. When in doubt between supported and partially_supported, choose partially_supported."""


def audit_prompt(claims: list[AtomicClaim], registry: list[EvidenceChunk]) -> Prompt:
    rendered = "\n".join(
        json.dumps({"claim_id": c.claim_id, "claim": c.text, "cited": list(c.cited_source_ids)})
        for c in claims
    )
    user = (
        f"EVIDENCE REGISTRY:\n\n{render_registry(registry, snippet_chars=1200)}\n\n"
        f"CLAIMS TO AUDIT (one verdict per claim_id):\n{rendered}"
    )
    return AUDIT_SYSTEM, user


# --------------------------------------------------------------------------- remediation

REMEDIATION_SYSTEM = """You are the research supervisor. Some claims in a report failed a citation audit.
For each failing claim, write ONE targeted web search query that would surface a primary source explicitly confirming, correcting or refuting that exact claim.
Keep the specific entities, metrics and years. Keyword style, 4-14 words. Do not repeat the claim verbatim; target where the fact would be published (agency, dataset, paper, filing)."""


def remediation_prompt(query: str, failures: list[ClaimAudit]) -> Prompt:
    rows = "\n".join(
        json.dumps(
            {"claim_id": f.claim_id, "claim": f.text, "verdict": f.verdict, "auditor": f.reasoning}
        )
        for f in failures
    )
    return REMEDIATION_SYSTEM, f"Original research question: {query}\n\nFailing claims:\n{rows}"


REVISE_SYSTEM = """You revise a research report after a strict citation audit. You receive failing sentences, the audit findings for each, and the Evidence Registry (which now includes newly found sources).

For each edit_id return a replacement sentence that will pass the audit:
- Every fact in it must be explicitly stated by the snippet of a source you cite. Use only registry ids.
- Sources marked NEW were found specifically to check these claims. When one of them states the fact, keep the sentence's substance and cite it rather than weakening the sentence.
- Otherwise fix the citation if another source states the fact (misattributed); correct numbers, dates and qualifiers to match the snippet; narrow over-broad scope; or state the disagreement and cite both sides if sources conflict.
- If no snippet supports any useful part of the sentence, return an empty string to delete it.
- Keep the report's tone; write one sentence (two at most); keep citations before the final full stop.
Return exactly one rewrite per edit_id. Do not touch anything else."""


def revise_prompt(
    query: str, draft: str, edits: list[EditRequest], registry: list[EvidenceChunk]
) -> Prompt:
    rows = []
    for e in edits:
        findings = "; ".join(f"{p.verdict}: {p.reasoning}" for p in e.problems)
        rows.append(json.dumps({"edit_id": e.edit_id, "sentence": e.sentence, "audit": findings}))
    latest_loop = max((c.loop for c in registry), default=0)
    new_ids = [c.source_id for c in registry if latest_loop > 0 and c.loop == latest_loop]
    new_line = f"NEW sources from targeted re-research: {', '.join(new_ids)}\n\n" if new_ids else ""
    user = (
        f"Research question: {query}\n\nFAILING SENTENCES:\n"
        + "\n".join(rows)
        + "\n\n"
        + new_line
        + f"EVIDENCE REGISTRY:\n\n{render_registry(registry, snippet_chars=1200)}\n\n"
        f"FULL DRAFT (context only):\n{draft}"
    )
    return REVISE_SYSTEM, user
