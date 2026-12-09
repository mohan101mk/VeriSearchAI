"""Deterministic text utilities: segmentation, citations, verbatim matching."""

from __future__ import annotations

from app.graph.utils.text import (
    locate_verbatim,
    parse_citations,
    replace_citation,
    segment_markdown,
    strip_citations,
    token_coverage,
    truncate_at_sentence,
)

REPORT = """# Heat pumps in Europe

Sales rose 12% in 2023 [S1]. Japan installed 1.2 million units in 2022 [S2][S3]. Prices fell. [S4] Analysts e.g. at the IEA disagree on the outlook [S5].

## Table

| Country | Figure |
| --- | --- |
| Norway | Sales rose 12% in 2023 among households [S1] |

- First bullet claim with a number 42 [S6].
- **Bold lead:** the market was worth $5.4 billion in 2024 [S7].

```
code block with S1 [S1] should be ignored entirely here.
```
"""


def test_segmented_sentences_are_exact_substrings() -> None:
    sentences = segment_markdown(REPORT)
    assert sentences, "found sentences"
    for s in sentences:
        assert s.text in REPORT


def test_segmentation_attaches_citations_and_skips_headings_and_code() -> None:
    texts = [s.text for s in segment_markdown(REPORT)]
    assert "Sales rose 12% in 2023 [S1]." in texts
    assert "Japan installed 1.2 million units in 2022 [S2][S3]." in texts
    # A citation placed after the full stop belongs to the preceding sentence.
    assert not any(t.startswith("[S4]") for t in texts)
    # "e.g." does not end a sentence.
    assert "Analysts e.g. at the IEA disagree on the outlook [S5]." in texts
    assert "Sales rose 12% in 2023 among households [S1]" in texts  # table cell
    assert "**Bold lead:** the market was worth $5.4 billion in 2024 [S7]." in texts
    assert not any("code block" in t for t in texts)
    assert not any(t.startswith("#") for t in texts)


def test_parse_and_replace_citations() -> None:
    assert parse_citations("a [S2] b [S1, S2] c [S10]") == ("S2", "S1", "S10")
    assert replace_citation("fact [S1][S2].", "S1", "S2") == "fact [S2]."
    assert replace_citation("x [S1, S3]", "S1", "S4") == "x [S4][S3]"
    assert strip_citations("Sales rose 12% [S1].") == "Sales rose 12%."


def test_locate_verbatim_tolerates_whitespace_case_and_typography_only() -> None:
    source = "The report said:  “Heat pump sales\nrose 12% in 2023.” Other text follows."
    found = locate_verbatim("heat pump sales rose 12% in 2023", source)
    assert found is not None and found in source
    assert found.startswith("Heat pump sales")
    # A paraphrase is not verbatim.
    assert locate_verbatim("heat pump sales increased by 12% in 2023", source) is None
    assert locate_verbatim("short", source) is None


def test_token_coverage_ignores_citations_and_stopwords() -> None:
    assert token_coverage("Sales rose 12% in 2023 [S1].", "In 2023, sales rose by 12%.") == 1.0
    assert token_coverage("Sales fell 40%", "Sales rose 12%") < 0.75


def test_truncate_prefers_sentence_boundary() -> None:
    text = "First sentence is here. Second sentence is much longer and goes on and on."
    assert truncate_at_sentence(text, 40) == "First sentence is here."
    assert truncate_at_sentence("short", 40) == "short"
