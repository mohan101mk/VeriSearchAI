"""Text utilities: citation parsing, markdown sentence segmentation and verbatim matching.

Everything here is deterministic. Sentence ``text`` values returned by
:func:`segment_markdown` are exact substrings of the markdown, which is what lets
claims be anchored back into the rendered report and lets remediation replace
only failing sentences.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterator

from app.schemas.domain import Sentence

CITATION_GROUP_RE = re.compile(r"\[\s*(S\d+(?:\s*[,;]\s*S\d+)*)\s*\]")
SOURCE_ID_RE = re.compile(r"S\d+")

_ABBREVIATIONS = frozenset(
    {
        "e.g", "i.e", "vs", "etc", "dr", "mr", "mrs", "ms", "prof", "u.s", "u.k", "no",
        "fig", "al", "approx", "inc", "ltd", "co", "st", "jr", "sr", "jan", "feb", "mar",
        "apr", "jun", "jul", "aug", "sep", "sept", "oct", "nov", "dec", "est", "ca",
    }
)  # fmt: skip

_STOPWORDS = frozenset(
    [
        "a",
        "an",
        "the",
        "and",
        "or",
        "but",
        "if",
        "of",
        "to",
        "in",
        "on",
        "at",
        "by",
        "for",
        "with",
        "from",
        "as",
        "is",
        "are",
        "was",
        "were",
        "be",
        "been",
        "being",
        "that",
        "this",
        "these",
        "those",
        "it",
        "its",
        "which",
        "who",
        "whom",
        "whose",
        "what",
        "when",
        "where",
        "why",
        "how",
        "than",
        "then",
        "there",
        "their",
        "they",
        "them",
        "he",
        "she",
        "his",
        "her",
        "we",
        "our",
        "you",
        "your",
        "i",
        "not",
        "no",
        "nor",
        "so",
        "such",
        "into",
        "over",
        "under",
        "about",
        "after",
        "before",
        "during",
        "between",
        "through",
        "per",
        "via",
        "also",
        "has",
        "have",
        "had",
        "do",
        "does",
        "did",
        "can",
        "could",
        "will",
        "would",
        "should",
        "may",
        "might",
        "must",
        "more",
        "most",
        "less",
        "least",
        "very",
        "just",
        "only",
        "both",
        "each",
        "other",
        "some",
        "any",
        "all",
        "s",
    ]
)


# --------------------------------------------------------------------------- citations


def parse_citations(text: str) -> tuple[str, ...]:
    """Source ids cited in ``text``, in first-appearance order, de-duplicated."""
    seen: dict[str, None] = {}
    for group in CITATION_GROUP_RE.finditer(text):
        for sid in SOURCE_ID_RE.findall(group.group(1)):
            seen.setdefault(sid, None)
    return tuple(seen)


def strip_citations(text: str) -> str:
    without = re.sub(r"\s+", " ", CITATION_GROUP_RE.sub("", text))
    return re.sub(r"\s+([.,;:!?])", r"\1", without).strip()


def replace_citation(text: str, old: str, new: str) -> str:
    """Swap one source id for another inside citation brackets only."""

    def fix(match: re.Match[str]) -> str:
        ids = [new if sid == old else sid for sid in SOURCE_ID_RE.findall(match.group(0))]
        return "".join(f"[{sid}]" for sid in dict.fromkeys(ids))

    # Treat a run of adjacent groups ("[S1][S2]") as one so duplicates collapse.
    return _CITATION_RUN_RE.sub(fix, text)


_CITATION_RUN_RE = re.compile(
    rf"(?:{CITATION_GROUP_RE.pattern})(?:\s*{CITATION_GROUP_RE.pattern})*"
)


# --------------------------------------------------------------------------- normalisation

_CHAR_MAP = {
    "‘": "'", "’": "'", "‚": "'", "‛": "'", "′": "'",
    "“": '"', "”": '"', "„": '"', "″": '"',
    "–": "-", "—": "-", "‒": "-", "−": "-", "‐": "-", "‑": "-",
    " ": " ", " ": " ", " ": " ", "…": "...",
}  # fmt: skip


def _normalise_with_map(text: str) -> tuple[str, list[int]]:
    """Normalised text plus, for each normalised char, its index in the original."""
    out: list[str] = []
    index: list[int] = []
    prev_space = True
    for i, ch in enumerate(text):
        mapped = _CHAR_MAP.get(ch)
        if mapped is None:
            mapped = unicodedata.normalize("NFKC", ch)
        for m in mapped:
            if m.isspace() or m in "*_`#":
                if prev_space:
                    continue
                out.append(" ")
                index.append(i)
                prev_space = True
            else:
                low = m.lower()
                out.append(low if len(low) == 1 else m)
                index.append(i)
                prev_space = False
    while out and out[-1] == " ":
        out.pop()
        index.pop()
    return "".join(out), index


def normalise(text: str) -> str:
    return _normalise_with_map(text)[0]


def locate_verbatim(quote: str, source: str) -> str | None:
    """Return the exact substring of ``source`` that ``quote`` reproduces.

    Matching ignores case, whitespace runs, markdown emphasis characters and
    typographic quote/dash variants, but nothing else: a paraphrase returns None.
    """
    q = normalise(quote).strip(" .\"'")
    if len(q) < 12:
        return None
    norm, index = _normalise_with_map(source)
    pos = norm.find(q)
    if pos < 0:
        return None
    start = index[pos]
    end = index[pos + len(q) - 1] + 1
    # Extend to include a trailing sentence terminator if the quote dropped it.
    if end < len(source) and source[end] in ".!?":
        end += 1
    return source[start:end].strip()


def content_tokens(text: str) -> list[str]:
    words = re.findall(r"[a-z0-9]+(?:\.[0-9]+)?", normalise(strip_citations(text)))
    return [w for w in words if w not in _STOPWORDS and (len(w) > 1 or w.isdigit())]


def token_coverage(claim: str, evidence: str) -> float:
    """Fraction of the claim's content tokens that appear in ``evidence`` (0..1)."""
    claim_tokens = content_tokens(claim)
    if not claim_tokens:
        return 0.0
    evidence_tokens = set(content_tokens(evidence))
    hits = sum(1 for t in claim_tokens if t in evidence_tokens)
    return hits / len(claim_tokens)


def numbers_in(text: str) -> set[str]:
    return set(re.findall(r"\d+(?:[.,]\d+)?", strip_citations(text)))


# --------------------------------------------------------------------------- segmentation


def _split_units(markdown: str) -> Iterator[tuple[int, str]]:
    """Yield (offset, text) for each inline unit: paragraph line, list item, table cell."""
    in_fence = False
    offset = 0
    for line in markdown.splitlines(keepends=True):
        line_start = offset
        offset += len(line)
        body = line.rstrip("\r\n")
        stripped = body.strip()
        if stripped.startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence or not stripped or stripped.startswith("#"):
            continue
        if re.fullmatch(r"\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?", stripped):
            continue  # table separator
        if stripped.startswith("|"):
            # table row: each cell is a unit
            cell_start = body.index("|") + 1
            for cell in body[cell_start:].split("|"):
                text = cell.strip()
                if text:
                    yield line_start + body.index(text, cell_start), text
                cell_start += len(cell) + 1
            continue
        prefix = re.match(r"\s*(?:>\s*)*(?:[-*+]\s+|\d+[.)]\s+)?", body)
        start = prefix.end() if prefix else 0
        text = body[start:].rstrip()
        if text:
            yield line_start + start, text


_TRAILING_CITATION_RE = re.compile(r"\s*" + CITATION_GROUP_RE.pattern)
_CLOSERS = "\"')”’*"


def _is_abbreviation(before: str) -> bool:
    word = re.search(r"([A-Za-z.]+)$", before)
    if word is None:
        return False
    token = word.group(1)
    if len(token) == 1 and token.isupper():  # an initial: "John F. Kennedy"
        return True
    return token.lower().strip(".") in _ABBREVIATIONS


def _sentence_spans(text: str) -> Iterator[tuple[int, int]]:
    start = 0
    i = 0
    n = len(text)
    while i < n:
        if text[i] in ".!?" and not _is_abbreviation(text[start:i]):
            end = i + 1
            while end < n and text[end] in _CLOSERS:
                end += 1
            # A citation placed after the full stop belongs to this sentence:
            # "fact. [S1][S2] Next sentence".
            while (m := _TRAILING_CITATION_RE.match(text, end)) is not None:
                end = m.end()
            if end < n and re.match(r"\s+[A-Z0-9\"'(“*]", text[end:]):
                yield start, end
                start = end
                while start < n and text[start].isspace():
                    start += 1
                i = start
                continue
        i += 1
    if start < n and text[start:].strip():
        yield start, n


def segment_markdown(markdown: str) -> list[Sentence]:
    """Split a report into sentences, each an exact substring of ``markdown``.

    Headings and code blocks are skipped; table cells and list items count as
    their own units. Sentences shorter than four words are dropped.
    """
    sentences: list[Sentence] = []
    for _, unit in _split_units(markdown):
        for s, e in _sentence_spans(unit):
            text = unit[s:e].strip()
            if len(re.findall(r"\w+", strip_citations(text))) < 4:
                continue
            sentences.append(
                Sentence(
                    sentence_id=len(sentences) + 1,
                    text=text,
                    cited_source_ids=parse_citations(text),
                )
            )
    return sentences


def word_count(markdown: str) -> int:
    return len(re.findall(r"\b\w+\b", strip_citations(markdown)))


def first_heading(markdown: str) -> str | None:
    m = re.search(r"^#\s+(.+)$", markdown, flags=re.MULTILINE)
    return m.group(1).strip() if m else None


def truncate_at_sentence(text: str, limit: int) -> str:
    """Trim to at most ``limit`` chars, preferring a sentence boundary."""
    clean = text.strip()
    if len(clean) <= limit:
        return clean
    cut = clean[:limit]
    boundary = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "))
    if boundary > limit * 0.5:
        return cut[: boundary + 1]
    space = cut.rfind(" ")
    return (cut[:space] if space > 0 else cut).rstrip(",;: ") + "…"
