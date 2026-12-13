"""Blind manuscript text while keeping all in-body appendices."""

import re
from dataclasses import dataclass, field

from ..ingestion.pdf import LoadedDocument
from ..schema import ExtractionStatus


@dataclass
class BlindedDocument:
    doc_id: str
    title: str
    blind_text: str
    extraction_valid: bool
    blinding_passed: bool
    audit_findings: list[str] = field(default_factory=list)
    char_count: int = field(init=False)

    def __post_init__(self) -> None:
        self.char_count = len(self.blind_text)


_ABSTRACT = re.compile(r"(?im)^[ \t#*_]*(?:abstract|a b s t r a c t)\b|\babstract(?=\s*[:—–])")
_INTRODUCTION = re.compile(r"(?im)^[ \t#*_]*(?:[1I]\.?[ \t]+)?introduction\b")
_REFERENCES = re.compile(
    r"(?im)^[ \t#*_]*(?:[IVX\d]+\.?[ \t]+)?(?:references|bibliography)"
    r"[ \t:*_#]*(?=\r?$|\[\d+\])"
)
_REDACTIONS = {
    "email": r"(?:\{[^{}\n]+\}|[\w.+%-]+)\s*@\s*[\w.-]+\.\w+",
    "URL": (r"(?:https?://|www\.)[^\s<>]+|"
            r"\b(?:github\.com|gitlab\.com|[\w-]+\.github\.io|roboticsproceedings\.org|"
            r"roboticsconference\.org|doi\.org)\b[^\s<>]*"),
    "DOI": r"\b(?:doi\s*:\s*)?10\.\d{4,9}/[^\s<>]+",
    "venue": (r"\brobotics\s*:\s*science\s+and\s+systems\b|"
              r"\b(?:RSS|ICRA|IROS|CoRL)(?:[ \t'’\-]*(?:20)?\d{2})?\b|"
              r"\b(?:IEEE(?:/RSJ)?\s+)?international conference on "
              r"(?:robotics and automation|intelligent robots and systems)\b|"
              r"\bconference on robot learning\b"),
}
_PATTERNS = {name: re.compile(pattern, re.I) for name, pattern in _REDACTIONS.items()}
# Match residual email-like handles (e.g. truncated OCR "alice@stanford") without flagging
# engineering notation such as "@10 mm", "@100 Hz", "Recall@5", or matrix "@".
_RESIDUAL_EMAIL = re.compile(r"(?:[\w.%+-]+|\{[^{}\n]+\})@[A-Za-z][A-Za-z0-9.-]{2,}")


def blind_document(doc: LoadedDocument) -> BlindedDocument:
    text = doc.raw_text
    findings = []
    start = _ABSTRACT.search(text) or _INTRODUCTION.search(text)
    if start and start.start():
        text = text[start.start():]
        findings.append("Removed pre-body header")
    refs = _REFERENCES.search(text)
    if refs:
        text = text[:refs.start()]
        findings.append("Removed trailing references")

    for name, pattern in _PATTERNS.items():
        text, count = pattern.subn("", text)
        if count:
            findings.append(f"Removed {count} {name} match(es)")
    text = text.strip()
    residuals = [name for name, pattern in _PATTERNS.items() if pattern.search(text)]
    if _RESIDUAL_EMAIL.search(text):
        residuals.append("possible email")
    if residuals:
        findings.append("Residual identifiers: " + ", ".join(residuals))

    valid = doc.extraction_status == ExtractionStatus.NATIVE_OK
    if not valid:
        findings.append(doc.extraction_error or "Native extraction failed")
    if sum(not char.isspace() for char in text) < 300:
        findings.append("Body has fewer than 300 non-whitespace characters")
        valid = False
    return BlindedDocument(
        doc_id=doc.doc_id, title=doc.title, blind_text=text, extraction_valid=valid,
        blinding_passed=bool(text) and not residuals, audit_findings=findings,
    )
