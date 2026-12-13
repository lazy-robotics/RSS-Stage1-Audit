"""Native extraction only. Failed documents retain diagnostics for the audit."""

import hashlib
import re
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path

from pypdf import PdfReader

from ..protocol import load_rss2027_protocol
from ..schema import ExtractionStatus


@dataclass
class LoadedDocument:
    doc_id: str
    title: str
    source_path: Path
    raw_text: str
    page_count: int | None
    extraction_status: ExtractionStatus
    extraction_error: str | None
    content_sha256: str
    page_texts: list[str]


def _quality_error(text: str) -> str | None:
    count = sum(not c.isspace() for c in text)
    if count < 400:
        return f"Only {count} non-whitespace characters extracted (minimum 400)"
    printable = sum(c.isprintable() or c in "\n\r\t" for c in text) / len(text)
    if printable < 0.7:
        return f"Printable character ratio {printable:.3f} below 0.7"
    return None


def load_document(
    path: str | Path, doc_id: str | None = None, title: str | None = None
) -> LoadedDocument:
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix not in {".pdf", ".txt", ".md"}:
        raise ValueError(f"Unsupported file type: {suffix}")
    data = path.read_bytes()
    pages: list[str] = []
    page_count = None
    error = None
    if suffix == ".pdf":
        try:
            reader = PdfReader(BytesIO(data))
            page_count = len(reader.pages)
            for page in reader.pages:
                raw_page = page.extract_text() or ""
                # Strip lone UTF-16 surrogates emitted by malformed PDF CMap tables.
                pages.append(raw_page.encode("utf-8", errors="replace").decode("utf-8"))
        except Exception as exc:
            # pypdf can raise multiple parser/decoder errors on damaged PDFs.
            error = f"{type(exc).__name__}: {exc}"
    else:
        try:
            pages.append(data.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n"))
        except UnicodeDecodeError as exc:
            error = str(exc)
    text = "\n\n".join(pages)
    error = error or _quality_error(text)
    return LoadedDocument(
        doc_id=doc_id or path.stem, title=title or path.stem, source_path=path,
        raw_text=text, page_count=page_count, page_texts=pages,
        extraction_status=ExtractionStatus.EXTRACTION_FAILED if error else ExtractionStatus.NATIVE_OK,
        extraction_error=error, content_sha256=hashlib.sha256(data).hexdigest(),
    )


_REFERENCES_HEADING = re.compile(
    r"(?im)^[ \t\xa0#*_]*(?:[IVX\d]+\.?[ \t\xa0]+)?(?:r[ \t]?eferences|bibliography)"
    r"[ \t\xa0:*_#]*(?=\r?$|\f|\[\d+\])"
)
_REF_PAGE_START_NON_WS_LIMIT = 120


def _find_references_heading(text: str) -> tuple[int, bool] | None:
    """Return ``(start_idx, is_page_start)`` for a References/Bibliography heading, or ``None``."""
    match = _REFERENCES_HEADING.search(text)
    if not match:
        return None
    prefix_non_ws = sum(not ch.isspace() for ch in text[:match.start()])
    return match.start(), prefix_non_ws <= _REF_PAGE_START_NON_WS_LIMIT


def truncate_to_stage1_content_pages(
    doc: LoadedDocument, *, max_content_pages: int = 5
) -> LoadedDocument:
    """Deterministically cap a PDF to Stage 1 content pages, excluding References."""
    if (
        max_content_pages < 1
        or not doc.page_texts
        or doc.extraction_status != ExtractionStatus.NATIVE_OK
        or Path(doc.source_path).suffix.lower() != ".pdf"
    ):
        return doc

    kept: list[str] = []
    for page in doc.page_texts[:max_content_pages]:
        ref_hit = _find_references_heading(page)
        if ref_hit is not None:
            start_idx, starts_with_refs = ref_hit
            if starts_with_refs:
                break
            before = page[:start_idx].rstrip()
            if before:
                kept.append(before)
            break
        kept.append(page)

    if not kept or kept == doc.page_texts:
        return doc

    new_raw_text = "\n\n".join(kept)
    error = _quality_error(new_raw_text)
    return LoadedDocument(
        doc_id=doc.doc_id,
        title=doc.title,
        source_path=doc.source_path,
        raw_text=new_raw_text,
        page_count=doc.page_count,
        page_texts=kept,
        extraction_status=(
            ExtractionStatus.EXTRACTION_FAILED if error else ExtractionStatus.NATIVE_OK
        ),
        extraction_error=error,
        content_sha256=doc.content_sha256,
    )


def check_stage1_page_budget(doc: LoadedDocument) -> str | None:
    if Path(doc.source_path).suffix.lower() != ".pdf" or doc.page_count is None:
        return None
    budget = load_rss2027_protocol()["rubric"]["page_budget"]
    content, refs = budget["content_pages_max"], budget["references_pages_max"]
    if doc.page_count > content + refs:
        return (f"PDF has {doc.page_count} pages, exceeding the Stage 1 limit of "
                f"{content + refs} ({content} content + {refs} references).")
    return None


_FRACTION_PERCENT = re.compile(
    r"(?<![\d./])(\d+)\s*/\s*(\d+)\s*(?:\(|\[|=|,|:)?\s*(\d+(?:\.\d+)?)\s*%"
)


def run_deterministic_arithmetic_checks(text: str) -> list[str]:
    warnings = []
    for match in _FRACTION_PERCENT.finditer(text):
        num, den, stated = match.groups()
        if int(den) == 0:
            warnings.append(f"Undefined fraction {num}/{den} reported as {stated}%")
            continue
        expected = 100 * int(num) / int(den)
        tolerance = 0.5 * 10 ** -len(stated.partition(".")[2])
        if abs(expected - float(stated)) > tolerance + 1e-9:
            warnings.append(f"{num}/{den} implies {expected:.4g}%, reported {stated}%")
    return warnings
