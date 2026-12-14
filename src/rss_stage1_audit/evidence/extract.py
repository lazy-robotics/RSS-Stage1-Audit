"""Select source spans without rewriting, ellipses or synthetic evidence."""

import hashlib
import re
from collections.abc import Iterator

from ..schema import EvidenceCategory, EvidencePack, EvidenceSnippet, View
from .blind import BlindedDocument

_BUDGETS: dict[EvidenceCategory, int] = {
    "problem": 1800, "hypothesis": 2400, "mechanism": 4400, "delta": 1800,
    "preliminary_evidence": 4000, "limitations_and_plan": 2000,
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
_EVIDENCE_DENSITY = re.compile(
    r"%|±|\bfig\.|\b(?:table\s+\d+|\d+(?:\.\d+)?x|ablations?|baselines?|outperform\w*|trials?)\b|"
    r"(?:\b|\d)(?:hz|ms|cm)\b",
    re.I,
)
_MECHANISM_SPECIFICITY = re.compile(
    r"=|\b(?:algorithms?|theorems?|lemmas?|equations?|loss(?:es)?|objectives?|dynamics|"
    r"controllers?|kinematics)\b",
    re.I,
)
_HYPOTHESIS_CUES = re.compile(
    r"\b(?:hypothes\w*|falsifi\w*|we (?:claim|predict|posit|conjecture)|central thesis|"
    r"core (?:claim|hypothesis))\b",
    re.I,
)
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


def _priority(
    chunk: str, category: EvidenceCategory, section: EvidenceCategory | None
) -> float:
    score = 3.0 if section == category else 0.0
    if category == "preliminary_evidence" and _EVIDENCE_DENSITY.search(chunk):
        score += 1.5
    elif category == "mechanism" and _MECHANISM_SPECIFICITY.search(chunk):
        score += 1.0
    elif category == "hypothesis" and _HYPOTHESIS_CUES.search(chunk):
        score += 0.5
    return score


def _spans(text: str) -> Iterator[tuple[int, int, EvidenceCategory, EvidenceCategory | None]]:
    """Explicit sentence cues take precedence over a section's default category."""
    start = 0
    section: EvidenceCategory | None = None
    for heading in _HEADING.finditer(text):
        yield from _paragraphs(text, start, heading.start(), section)
        section = _category(heading[0])
        start = heading.end()
    yield from _paragraphs(text, start, len(text), section)


def _paragraphs(
    text: str, start: int, end: int, section: EvidenceCategory | None
) -> Iterator[tuple[int, int, EvidenceCategory, EvidenceCategory | None]]:
    for boundary in _BOUNDARY.finditer(text, start, end):
        chunk = text[start:boundary.start()].strip()
        category = _category(chunk) or section
        if chunk and category:
            offset = text.index(chunk, start, boundary.start())
            yield offset, offset + len(chunk), category, section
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
    seen: set[EvidenceCategory] = set()
    by_category: dict[EvidenceCategory, list[tuple[float, int, int]]] = {
        cat: [] for cat in _BUDGETS
    }
    for start, end, category, section in _spans(text):
        seen.add(category)
        if view == "extractive":
            by_category[category].append(
                (_priority(text[start:end], category, section), start, end)
            )

    if view == "extractive":
        selected: list[tuple[int, int, EvidenceCategory]] = []
        for category, items in by_category.items():
            if not items:
                continue
            remaining = _BUDGETS[category]
            for _, start, end in sorted(items, key=lambda item: (-item[0], item[1])):
                if remaining <= 0:
                    break
                clipped_end = min(end, start + remaining)
                if clipped_end > start:
                    selected.append((start, clipped_end, category))
                    remaining -= clipped_end - start
        selected.sort(key=lambda item: item[0])
        snippets = [
            _snippet(text, start, end, category, index)
            for index, (start, end, category) in enumerate(selected, start=1)
        ]
    elif text:
        # One contiguous source record. Its category is only an index into the pack.
        first = next((key for key in _BUDGETS if key in seen), "problem")
        snippets.append(_snippet(text, 0, len(text), first, 1))
    kept = sum(len(s.text) for s in snippets)
    return EvidencePack(
        paper_id=doc.doc_id, view=view, snippets=snippets, raw_char_count=len(text),
        kept_char_count=kept, compression_ratio=kept / len(text) if text else 0.0,
        missing_categories=[category for category in _BUDGETS if category not in seen],
    )
