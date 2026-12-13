"""Select source spans without rewriting, ellipses or synthetic evidence."""

import hashlib
import re
from collections.abc import Iterator

from ..schema import EvidenceCategory, EvidencePack, EvidenceSnippet, View
from .blind import BlindedDocument

_BUDGETS: dict[EvidenceCategory, int] = {
    "problem": 1800, "hypothesis": 2400, "mechanism": 3600, "delta": 1800,
    "preliminary_evidence": 3200, "limitations_and_plan": 2000,
}
_CUES: dict[EvidenceCategory, re.Pattern[str]] = {
    "limitations_and_plan": re.compile(
        r"\b(limitations?|future work|failure modes?|we (?:will|plan)|next steps|stage 2|"
        r"extension plan|open questions?)\b", re.I),
    "hypothesis": re.compile(
        r"\b(hypothes\w*|we (?:claim|predict|posit|expect|conjecture|argue|ask)|falsifi\w*|"
        r"(?:research|core|central) question|(?:key|core|central) insight|central thesis)\b", re.I),
    "delta": re.compile(
        r"\b(delta|unlike|in contrast|compared (?:to|with)|prior (?:work|art)|related work|"
        r"existing (?:approaches|methods)|novelty|contributions?)\b", re.I),
    "preliminary_evidence": re.compile(
        r"\b(preliminary|pilot|results?|experiments?|evaluation|trials?|success rate|"
        r"we (?:observed?|found|achieved?))\b|\d\s*%", re.I),
    "mechanism": re.compile(
        r"\b(methods?|methodology|approach|mechanisms?|architecture|design|framework|"
        r"algorithm|we (?:propose|introduce|develop|use|present))\b", re.I),
    "problem": re.compile(
        r"\b(abstract|introduction|motivation|background|problems?|challenges?|"
        r"remains? difficult|we (?:address|study|investigate))\b", re.I),
}
_HEADING = re.compile(
    r"^[ \t]*(?:(?:#{1,6}[ \t]+|(?:[IVX]+|\d+(?:\.\d+)*)\.?[ \t]+)[^\n.!?]{1,80}|"
    r"abstract|introduction|motivation|problem(?: statement)?|hypothesis|methods?|"
    r"mechanism|approach|related work|delta|preliminary (?:results|evidence)|"
    r"experiments?|results|limitations(?: and (?:plan|future work))?|future work|appendix)"
    r"[: \t]*$", re.I | re.M,
)
_BOUNDARY = re.compile(r"\n[ \t]*\n+|(?<=[.!?])\s+(?=[A-Z])|\Z")


def _category(chunk: str) -> EvidenceCategory | None:
    return next((key for key, cue in _CUES.items() if cue.search(chunk)), None)


def _spans(text: str) -> Iterator[tuple[int, int, EvidenceCategory]]:
    """Explicit sentence cues take precedence over a section's default category."""
    start = 0
    section = None
    for heading in _HEADING.finditer(text):
        yield from _paragraphs(text, start, heading.start(), section)
        section = _category(heading[0])
        start = heading.end()
    yield from _paragraphs(text, start, len(text), section)


def _paragraphs(
    text: str, start: int, end: int, section: EvidenceCategory | None
) -> Iterator[tuple[int, int, EvidenceCategory]]:
    for boundary in _BOUNDARY.finditer(text, start, end):
        chunk = text[start:boundary.start()].strip()
        category = _category(chunk) or section
        if chunk and category:
            offset = text.index(chunk, start, boundary.start())
            yield offset, offset + len(chunk), category
        start = boundary.end()


def _snippet(
    text: str, start: int, end: int, category: EvidenceCategory, index: int
) -> EvidenceSnippet:
    excerpt = text[start:end]
    return EvidenceSnippet(
        evidence_id=f"E{index:03d}", category=category, text=excerpt, char_span=(start, end),
        content_sha256=hashlib.sha256(excerpt.encode("utf-8")).hexdigest(),
    )


def build_evidence_pack(doc: BlindedDocument, view: View = "extractive") -> EvidencePack:
    if view not in ("full", "extractive"):
        raise ValueError(f"Unknown evidence view: {view}")
    text = doc.blind_text
    snippets: list[EvidenceSnippet] = []
    remaining = _BUDGETS.copy()
    seen: set[EvidenceCategory] = set()
    for start, end, category in _spans(text):
        if remaining[category] == 0:
            continue
        seen.add(category)
        if view == "extractive":
            end = min(end, start + remaining[category])
            snippets.append(_snippet(text, start, end, category, len(snippets) + 1))
            remaining[category] -= end - start

    if view == "full" and text:
        # One contiguous source record. Its category is only an index into the pack.
        first = next((key for key in _BUDGETS if key in seen), "problem")
        snippets.append(_snippet(text, 0, len(text), first, 1))
    kept = sum(len(s.text) for s in snippets)
    return EvidencePack(
        paper_id=doc.doc_id, view=view, snippets=snippets, raw_char_count=len(text),
        kept_char_count=kept, compression_ratio=kept / len(text) if text else 0.0,
        missing_categories=[category for category in _BUDGETS if category not in seen],
    )
