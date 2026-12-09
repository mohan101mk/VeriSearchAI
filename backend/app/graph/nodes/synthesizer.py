"""synthesizer_node: write the cited draft, or surgically revise flagged sentences.

First pass: full synthesis from the Evidence Registry.
Remediation passes: only sentences whose claims failed the audit are sent to
the model; every other sentence of the report is left byte-for-byte unchanged.
"""

from __future__ import annotations

import re
from typing import Literal

from langgraph.runtime import Runtime

from app.agents.base import EditRequest, ReportDraft, RevisionOutput
from app.config import DEPTH_PROFILES
from app.graph.emit import emit, emit_usage
from app.graph.utils.budget import AccountingUpdate, accounting, over_budget
from app.graph.utils.text import CITATION_GROUP_RE, SOURCE_ID_RE, word_count
from app.llm.gemini import LLMUnavailableError
from app.runtime import RunContext
from app.schemas.domain import (
    ClaimAudit,
    EvidenceChunk,
    HaltReason,
    Revision,
    SubQuestion,
    UsageEntry,
)
from app.schemas.events import DraftReady, Notice, PhaseChange
from app.schemas.state import ResearchState

_REFERENCE_HEADING_RE = re.compile(
    r"^#{1,3}\s*(references|sources|bibliography|works cited|citations)\b.*?(?=^#{1,2}\s|\Z)",
    flags=re.IGNORECASE | re.MULTILINE | re.DOTALL,
)


class SynthesizerUpdate(AccountingUpdate):
    draft_markdown: str
    draft_revision: int
    revisions: list[Revision]
    halt_reason: HaltReason | None


def normalise_citations(markdown: str) -> str:
    """Rewrite "[S1, S2]" / "[S1; S2]" as "[S1][S2]" so every citation is one pill."""

    def split(match: re.Match[str]) -> str:
        ids = list(dict.fromkeys(SOURCE_ID_RE.findall(match.group(1))))
        return "".join(f"[{sid}]" for sid in ids)

    return CITATION_GROUP_RE.sub(split, markdown)


def clean_draft(draft: ReportDraft) -> str:
    markdown = draft.markdown.strip()
    if not markdown.startswith("# "):
        markdown = f"# {draft.title.strip() or 'Research report'}\n\n{markdown}"
    markdown = _REFERENCE_HEADING_RE.sub("", markdown).strip()
    # Tidy once up front so later surgical edits leave untouched sentences byte-identical.
    return _tidy(normalise_citations(markdown))


def no_evidence_report(query: str) -> str:
    return (
        f"# {query.strip().rstrip('?')}\n\n"
        "No usable evidence was gathered for this question, so no claims can be made. "
        "Try rephrasing the question or raising the research depth.\n"
    )


DIGEST_SNIPPET_CHARS = 420


def evidence_digest(
    query: str, sub_questions: list[SubQuestion], registry: list[EvidenceChunk]
) -> str:
    """The honest fallback when no model can write the report: the filed evidence itself."""
    lines = [
        f"# {query.strip().rstrip('?')}",
        "",
        "No language model was available to write this report (rate limit, quota or "
        "overload), so below is the evidence the research workers filed, quoted verbatim "
        "and grouped by sub-question. It has not been synthesised or audited.",
    ]
    by_question: dict[str, list[EvidenceChunk]] = {}
    for chunk in registry:
        by_question.setdefault(chunk.sub_question_id, []).append(chunk)
    titles = {q.id: q.question for q in sub_questions}
    for qid, chunks in by_question.items():
        lines += ["", f"## {titles.get(qid, chunks[0].sub_question)}", ""]
        for c in chunks:
            text = " ".join(c.verbatim_snippet.split())
            if len(text) > DIGEST_SNIPPET_CHARS:
                text = text[:DIGEST_SNIPPET_CHARS].rsplit(" ", 1)[0] + " …"
            lines.append(f"- {c.title}: “{text}” [{c.source_id}]")
    return "\n".join(lines) + "\n"


def build_edit_requests(audits: list[ClaimAudit], markdown: str) -> list[EditRequest]:
    """Group failing claims by the sentence they live in (only sentences still in the draft)."""
    by_anchor: dict[str, list[ClaimAudit]] = {}
    for audit in audits:
        if audit.status != "verified" and audit.anchor in markdown:
            by_anchor.setdefault(audit.anchor, []).append(audit)
    return [
        EditRequest(edit_id=f"E{i}", sentence=anchor, problems=tuple(problems))
        for i, (anchor, problems) in enumerate(by_anchor.items(), start=1)
    ]


def _tidy(markdown: str) -> str:
    lines = [ln for ln in markdown.splitlines() if not re.fullmatch(r"\s*(?:[-*+]|\d+[.)])\s*", ln)]
    text = "\n".join(lines)
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r"(?<=\S)  +(?=\S)", " ", text)
    return text.strip() + "\n"


def apply_rewrites(
    markdown: str, edits: list[EditRequest], revision: RevisionOutput, *, loop: int
) -> tuple[str, list[Revision]]:
    """Replace each failing sentence with its rewrite (empty rewrite deletes it).

    Returns the new markdown and a record of every change: the original sentence
    is kept in the record so nothing silently disappears from the audit trail.
    """
    replacement_for = {r.edit_id: r.replacement.strip() for r in revision.rewrites}
    applied: list[Revision] = []
    for edit in edits:
        replacement = replacement_for.get(edit.edit_id)
        if replacement is None or edit.sentence not in markdown:
            continue
        replacement = normalise_citations(replacement)
        if replacement == edit.sentence:
            continue
        markdown = markdown.replace(edit.sentence, replacement, 1)
        applied.append(
            Revision(
                loop=loop,
                edit_id=edit.edit_id,
                before=edit.sentence,
                after=replacement,
                claim_ids=tuple(p.claim_id for p in edit.problems),
            )
        )
    return _tidy(markdown), applied


async def synthesizer_node(state: ResearchState, runtime: Runtime[RunContext]) -> SynthesizerUpdate:
    ctx = runtime.context
    registry = state["evidence"]
    usage: list[UsageEntry] = []
    applied: list[Revision] = []
    halt: HaltReason | None = None

    if state["draft_revision"] == 0:
        emit(
            PhaseChange(
                phase="synthesis",
                loop=0,
                message=f"Writing the cited report from {len(registry)} registered sources",
            )
        )
        if not registry:
            markdown = no_evidence_report(state["query"])
        else:
            try:
                result = await ctx.agents.synthesize(
                    query=state["query"],
                    sub_questions=state["sub_questions"],
                    results=state["worker_results"],
                    registry=registry,
                    profile=DEPTH_PROFILES[state["depth"]],
                    today=ctx.today,
                )
            except LLMUnavailableError:
                emit(
                    Notice(
                        level="warning",
                        code="degraded",
                        message="No synthesis model available; filing the evidence digest instead.",
                    )
                )
                markdown = evidence_digest(state["query"], state["sub_questions"], registry)
                halt = "models_unavailable"
            else:
                usage.extend(result.usage)
                emit_usage(result.usage)
                markdown = clean_draft(result.value)
    else:
        markdown = state["draft_markdown"]
        edits = build_edit_requests(state["claim_audits"], markdown)
        emit(
            PhaseChange(
                phase="synthesis",
                loop=state["audit_loop_count"],
                message=f"Revising {len(edits)} flagged sentence(s); the rest stays untouched",
            )
        )
        if edits:
            try:
                revision_result = await ctx.agents.revise(
                    query=state["query"], draft=markdown, edits=edits, registry=registry
                )
            except LLMUnavailableError:
                emit(
                    Notice(
                        level="warning",
                        code="degraded",
                        message="Revision model unavailable; keeping the audited draft as it is.",
                    )
                )
                halt = "models_unavailable"
            else:
                usage.extend(revision_result.usage)
                emit_usage(revision_result.usage)
                markdown, applied = apply_rewrites(
                    markdown, edits, revision_result.value, loop=state["audit_loop_count"]
                )

    revision = state["draft_revision"] + 1
    emit(
        DraftReady(
            revision=revision,
            markdown=markdown,
            word_count=word_count(markdown),
            edits_applied=len(applied),
            revisions=applied,
        )
    )
    return SynthesizerUpdate(
        draft_markdown=markdown,
        draft_revision=revision,
        revisions=applied,
        halt_reason=halt,
        **accounting(usage),
    )


def route_after_synthesis(state: ResearchState) -> Literal["auditor", "finalize"]:
    if (
        not state["enable_auditor"]
        or over_budget(state)
        or state["halt_reason"] == "models_unavailable"
    ):
        return "finalize"
    return "auditor"
