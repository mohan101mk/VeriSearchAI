"""Deterministic, network-free implementation of ``ResearchAgents``.

It exists so the whole pipeline (SSE streaming, UI, tests, evals plumbing) can
run without API keys. Its behaviour is simple but honest:

* the synthesizer copies sentences from registry snippets and cites them;
* when ``mock_plant_misattribution`` is on, the first draft deliberately cites
  one sentence to the wrong source so the audit/remediation loop is exercised;
* the auditor checks claims against cited snippets lexically (all numbers must
  match and >= 75% of content words must be present).

Token usage is estimated as chars/4 of the real prompts and priced against each
role's preferred model, so the cost meter and budget caps behave realistically.
"""

from __future__ import annotations

import asyncio
import math
import re

from app.agents import prompts
from app.agents.base import (
    AuditOutput,
    ClaimExtractionOutput,
    ClaimItem,
    CompressionOutput,
    EditRequest,
    PlannedSubQuestion,
    RemediationOutput,
    RemediationQuery,
    ReportDraft,
    RevisionOutput,
    ScopeOutput,
    SelectedPassage,
    SentenceRewrite,
    VerdictItem,
    Verification,
)
from app.config import DepthProfile, ModelRole, Settings
from app.graph.utils.budget import llm_usage
from app.graph.utils.text import (
    content_tokens,
    numbers_in,
    replace_citation,
    strip_citations,
    token_coverage,
)
from app.schemas.domain import (
    AtomicClaim,
    Charged,
    ClaimAudit,
    EvidenceChunk,
    SearchHit,
    Sentence,
    SubQuestion,
    UsageEntry,
    WorkerResult,
    WorkerTask,
)
from app.tools.search import topic_phrase

_FACETS: tuple[tuple[str, str, str], ...] = (
    (
        "What is the current state of {t}, and what are the most recent headline figures?",
        "Establishes the baseline facts everything else builds on.",
        "latest statistics",
    ),
    (
        "What quantitative evidence exists on the growth or measurable impact of {t}?",
        "Separates measured effects from anecdote.",
        "growth data study",
    ),
    (
        "What are the main drivers and constraints shaping {t}?",
        "Explains the mechanisms behind the numbers.",
        "drivers constraints survey",
    ),
    (
        "What risks, limitations or expert disagreements surround {t}?",
        "Surfaces conflicting evidence the report must reconcile.",
        "risks criticism analysis",
    ),
    (
        "What developments are projected for {t} over the next five years?",
        "Covers the outlook so the answer is not purely historical.",
        "forecast outlook",
    ),
)

_SUPPORT_COVERAGE = 0.75


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9])", text.strip()) if s.strip()]


def supports(claim: str, snippet: str) -> bool:
    """Lexical stand-in for entailment: numbers must match and most content words appear."""
    if not numbers_in(claim) <= numbers_in(snippet):
        return False
    return token_coverage(claim, snippet) >= _SUPPORT_COVERAGE


def _best_sentence(claim: str, snippet: str) -> str:
    candidates = _sentences(snippet) or [snippet]
    return max(candidates, key=lambda s: token_coverage(claim, s))


class MockAgents:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._latency = settings.mock_latency_scale

    # ------------------------------------------------------------------ helpers

    def _usage(
        self, role: ModelRole, node: str, prompt: prompts.Prompt, output: str
    ) -> tuple[UsageEntry, ...]:
        model = self._settings.chain_for(role)[0]
        in_tokens = math.ceil(sum(len(p) for p in prompt) / 4)
        out_tokens = math.ceil(len(output) / 4)
        strong = role in (
            ModelRole.SCOPE,
            ModelRole.SUPERVISOR,
            ModelRole.SYNTHESIZER,
            ModelRole.AUDITOR,
        )
        return (
            llm_usage(
                node=node,
                role=role.value,
                model=model,
                input_tokens=in_tokens,
                output_tokens=out_tokens,
                thinking_tokens=out_tokens // 2 if strong else 0,
                fallback=False,
            ),
        )

    async def _pause(self, seconds: float) -> None:
        if self._latency:
            await asyncio.sleep(seconds * self._latency)

    # ------------------------------------------------------------------ ResearchAgents

    async def plan_scope(
        self, *, query: str, profile: DepthProfile, today: str
    ) -> Charged[ScopeOutput]:
        await self._pause(0.9)
        topic = topic_phrase(query)
        short = topic
        planned = [
            PlannedSubQuestion(
                question=question.format(t=topic),
                rationale=rationale,
                search_queries=[
                    f"{short} {keyword}" if i == 0 else f"{short} {keyword} {2026 - i}"
                    for i in range(profile.queries_per_sub_question)
                ],
            )
            for question, rationale, keyword in _FACETS[: profile.sub_questions]
        ]
        out = ScopeOutput(sub_questions=planned)
        return Charged(
            value=out,
            usage=self._usage(
                ModelRole.SCOPE,
                "scope",
                prompts.scope_prompt(query, profile, today),
                out.model_dump_json(),
            ),
        )

    async def compress(
        self, *, task: WorkerTask, hits: list[SearchHit], max_passages: int
    ) -> Charged[CompressionOutput]:
        await self._pause(0.6)
        passages: list[SelectedPassage] = []
        notes: list[str] = []
        for i, hit in enumerate(hits[:max_passages], start=1):
            sentences = _sentences(hit.content)
            quote = " ".join(sentences[:2]) if sentences else hit.content
            passages.append(SelectedPassage(result_number=i, verbatim_quote=quote))
            if sentences:
                notes.append(f"- {sentences[0]} [R{i}]")
        out = CompressionOutput(passages=passages, notes="\n".join(notes))
        return Charged(
            value=out,
            usage=self._usage(
                ModelRole.COMPRESSOR,
                "researcher_worker",
                prompts.compress_prompt(task, hits, max_passages),
                out.model_dump_json(),
            ),
        )

    async def synthesize(
        self,
        *,
        query: str,
        sub_questions: list[SubQuestion],
        results: list[WorkerResult],
        registry: list[EvidenceChunk],
        profile: DepthProfile,
        today: str,
    ) -> Charged[ReportDraft]:
        await self._pause(1.6)
        title = query.strip().rstrip("?").strip() or "Research report"
        cited: list[tuple[str, EvidenceChunk]] = []  # (sentence, chunk)
        sections: list[str] = []
        for sq in sub_questions:
            chunks = [c for c in registry if c.sub_question_id == sq.id][:2]
            if not chunks:
                continue
            lines = []
            for chunk in chunks:
                first = (_sentences(chunk.verbatim_snippet) or [chunk.verbatim_snippet])[0]
                sentence = f"{first.rstrip('.')} [{chunk.source_id}]."
                cited.append((sentence, chunk))
                lines.append(sentence)
            heading = sq.question.rstrip("?")
            sections.append(f"## {heading}\n\n" + " ".join(lines))

        if self._settings.mock_plant_misattribution and len(cited) >= 2:
            # Deliberately cite the second sentence to a source that does not support it.
            sentence, true_chunk = cited[1]
            decoy = next(
                (
                    c
                    for c in registry
                    if c.source_id != true_chunk.source_id
                    and not supports(strip_citations(sentence), c.verbatim_snippet)
                ),
                None,
            )
            if decoy is not None:
                planted = replace_citation(sentence, true_chunk.source_id, decoy.source_id)
                sections = [s.replace(sentence, planted, 1) for s in sections]

        summary = (
            "This report synthesises the registered sources gathered by parallel research "
            "workers, organised by sub-question."
        )
        limitations = (
            "## Limitations and open questions\n\n"
            "This run used the offline mock providers, so its sources are synthetic and its "
            "findings must not be relied on."
        )
        markdown = "\n\n".join([f"# {title}", summary, *sections, limitations]) + "\n"
        out = ReportDraft(title=title, markdown=markdown)
        return Charged(
            value=out,
            usage=self._usage(
                ModelRole.SYNTHESIZER,
                "synthesizer",
                prompts.synth_prompt(query, sub_questions, results, registry, profile, today),
                out.model_dump_json(),
            ),
        )

    async def extract_claims(self, *, sentences: list[Sentence]) -> Charged[ClaimExtractionOutput]:
        await self._pause(0.5)
        claims = [
            ClaimItem(
                sentence_id=s.sentence_id,
                claim=strip_citations(s.text),
                cited_source_ids=list(s.cited_source_ids),
            )
            for s in sentences
            if s.cited_source_ids or numbers_in(s.text)
        ]
        out = ClaimExtractionOutput(claims=claims)
        return Charged(
            value=out,
            usage=self._usage(
                ModelRole.CLAIM_EXTRACTOR,
                "auditor",
                prompts.extract_prompt(sentences),
                out.model_dump_json(),
            ),
        )

    async def verify_claims(
        self, *, claims: list[AtomicClaim], registry: list[EvidenceChunk]
    ) -> Charged[Verification]:
        await self._pause(1.2)
        by_id = {c.source_id: c for c in registry}
        verdicts: list[VerdictItem] = []
        for claim in claims:
            cited = [by_id[s] for s in claim.cited_source_ids if s in by_id]
            backing = next((c for c in cited if supports(claim.text, c.verbatim_snippet)), None)
            if backing is not None:
                verdicts.append(
                    VerdictItem(
                        claim_id=claim.claim_id,
                        verdict="supported",
                        supporting_source_id=backing.source_id,
                        supporting_quote=_best_sentence(claim.text, backing.verbatim_snippet),
                        suggested_source_id="",
                        reasoning=f"{backing.source_id} states the claim, including its figures.",
                    )
                )
                continue
            elsewhere = next(
                (
                    c
                    for c in registry
                    if c.source_id not in claim.cited_source_ids
                    and supports(claim.text, c.verbatim_snippet)
                ),
                None,
            )
            cited_ids = ", ".join(claim.cited_source_ids) or "the cited source"
            if elsewhere is not None:
                verdicts.append(
                    VerdictItem(
                        claim_id=claim.claim_id,
                        verdict="misattributed",
                        supporting_source_id="",
                        supporting_quote="",
                        suggested_source_id=elsewhere.source_id,
                        reasoning=(
                            f"{cited_ids} does not state this; the figures match "
                            f"{elsewhere.source_id} instead."
                        ),
                    )
                )
            else:
                verdicts.append(
                    VerdictItem(
                        claim_id=claim.claim_id,
                        verdict="unsupported",
                        supporting_source_id="",
                        supporting_quote="",
                        suggested_source_id="",
                        reasoning=f"No registry snippet states this claim; {cited_ids} does not.",
                    )
                )
        out = AuditOutput(verdicts=verdicts)
        return Charged(
            value=Verification(output=out),
            usage=self._usage(
                ModelRole.AUDITOR,
                "auditor",
                prompts.audit_prompt(claims, registry),
                out.model_dump_json(),
            ),
        )

    async def plan_remediation(
        self, *, query: str, failures: list[ClaimAudit], registry: list[EvidenceChunk]
    ) -> Charged[RemediationOutput]:
        await self._pause(0.5)
        queries = [
            RemediationQuery(
                claim_id=f.claim_id, search_query=" ".join(content_tokens(f.text)[:10]) or f.text
            )
            for f in failures
        ]
        out = RemediationOutput(queries=queries)
        return Charged(
            value=out,
            usage=self._usage(
                ModelRole.SUPERVISOR,
                "supervisor",
                prompts.remediation_prompt(query, failures),
                out.model_dump_json(),
            ),
        )

    async def revise(
        self,
        *,
        query: str,
        draft: str,
        edits: list[EditRequest],
        registry: list[EvidenceChunk],
    ) -> Charged[RevisionOutput]:
        await self._pause(0.9)
        latest_loop = max((c.loop for c in registry), default=0)
        fresh = [c for c in registry if c.loop == latest_loop and latest_loop > 0]
        rewrites: list[SentenceRewrite] = []
        for edit in edits:
            replacement = edit.sentence
            fixed = False
            for problem in edit.problems:
                if problem.verdict == "misattributed" and problem.suggested_source_id:
                    for old in problem.cited_source_ids:
                        replacement = replace_citation(
                            replacement, old, problem.suggested_source_id
                        )
                    fixed = True
            if not fixed:
                # Use evidence that this claim's own remediation worker found, if any.
                targeted = [
                    c for c in fresh if any(c.sub_question == p.text for p in edit.problems)
                ]
                if targeted:
                    chunk = targeted[0]
                    first = (_sentences(chunk.verbatim_snippet) or [chunk.verbatim_snippet])[0]
                    replacement = f"{first.rstrip('.')} [{chunk.source_id}]."
                else:
                    replacement = ""
            rewrites.append(SentenceRewrite(edit_id=edit.edit_id, replacement=replacement))
        out = RevisionOutput(rewrites=rewrites)
        return Charged(
            value=out,
            usage=self._usage(
                ModelRole.SYNTHESIZER,
                "synthesizer",
                prompts.revise_prompt(query, draft, edits, registry),
                out.model_dump_json(),
            ),
        )
