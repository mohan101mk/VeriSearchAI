"""Evidence registry ids, URL de-duplication and verbatim finding extraction."""

from __future__ import annotations

from app.agents.base import CompressionOutput, SelectedPassage
from app.graph.nodes.registry import merge_registry
from app.graph.nodes.worker import build_findings
from app.schemas.domain import RawFinding, SearchHit, WorkerResult
from app.tools.search import canonical_url, dedupe_hits, mock_page


def _result(task_id: str, sq: str, urls: list[str], loop: int = 0) -> WorkerResult:
    return WorkerResult(
        task_id=task_id,
        kind="initial" if loop == 0 else "remediation",
        loop=loop,
        sub_question_id=sq,
        question=f"question {sq}",
        queries=("q",),
        notes="",
        findings=tuple(
            RawFinding(
                url=u,
                title=u,
                verbatim_snippet=f"Snippet from {u}.",
                query="q",
                quote_verified=True,
            )
            for u in urls
        ),
        hits_seen=len(urls),
        status="ok",
    )


def test_registry_ids_are_sequential_deterministic_and_stable() -> None:
    a = _result("L0-Q2", "Q2", ["https://b.org/1", "https://b.org/2"])
    b = _result("L0-Q1", "Q1", ["https://a.org/1"])
    reg1, added1 = merge_registry([], [a, b])
    reg2, _ = merge_registry([], [b, a])  # finish order must not matter
    assert [c.source_id for c in reg1] == ["S1", "S2", "S3"]
    assert [c.url for c in reg1] == [c.url for c in reg2]
    assert reg1[0].sub_question_id == "Q1"
    assert added1 == reg1

    # A later loop appends without renumbering, and re-merging is idempotent.
    c = _result("L1-R1", "Q1", ["https://a.org/1", "https://c.org/9"], loop=1)
    reg3, added3 = merge_registry(reg1, [a, b, c])
    assert [x.source_id for x in reg3[:3]] == ["S1", "S2", "S3"]
    assert [x.source_id for x in added3] == ["S4"]  # same url+snippet as S1 was dropped
    assert merge_registry(reg3, [a, b, c])[1] == []


def test_canonical_url_dedupes_tracking_and_www() -> None:
    assert canonical_url("http://www.Example.com/a/?utm_source=x#frag") == canonical_url(
        "https://example.com/a"
    )
    hits = [
        SearchHit(
            url="https://example.com/a?utm_medium=y", title="t", content="c", query="q", score=0.5
        ),
        SearchHit(url="https://www.example.com/a", title="t", content="c", query="q", score=0.9),
        SearchHit(url="https://example.com/b", title="t", content="c", query="q", score=0.1),
    ]
    unique = dedupe_hits(hits, known_urls={canonical_url("https://example.com/b")})
    assert [h.score for h in unique] == [0.9]


def test_mock_search_is_deterministic() -> None:
    assert mock_page("heat pumps", 0) == mock_page("heat pumps", 0)
    assert mock_page("heat pumps", 0) != mock_page("heat pumps", 1)


def test_build_findings_keeps_only_verbatim_quotes() -> None:
    page = "Intro text.  The agency reported that  sales rose 12%\nin 2023. Unrelated footer."
    hit = SearchHit(
        url="https://x.org",
        title="X",
        content="Sales rose 12% in 2023.",
        raw_content=page,
        query="q",
    )
    output = CompressionOutput(
        passages=[
            SelectedPassage(
                result_number=1, verbatim_quote="The agency reported that sales rose 12% in 2023."
            ),
            SelectedPassage(
                result_number=1, verbatim_quote="Sales jumped by a dozen percent last year."
            ),
            SelectedPassage(result_number=7, verbatim_quote="out of range"),
        ],
        notes="",
    )
    findings = build_findings(output, [hit], max_findings=5)
    assert len(findings) == 2
    verified, fallback = findings
    assert verified.quote_verified and verified.verbatim_snippet in page
    # A paraphrase is replaced by the provider's own extract and flagged.
    assert not fallback.quote_verified
    assert fallback.verbatim_snippet == "Sales rose 12% in 2023."
