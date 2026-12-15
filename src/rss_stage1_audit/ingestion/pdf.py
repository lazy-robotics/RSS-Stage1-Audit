"""Native extraction only. Failed documents retain diagnostics for the audit."""

import hashlib
import re
from collections.abc import Sequence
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


_TITLE_BODY_START = re.compile(
    r"(?im)^[ \t\xa0#*_]*(?:(?:abstract|a b s t r a c t)\b|(?:[1I]\.?[ \t\xa0]+)?introduction\b)"
    r"|\babstract(?=\s*[:—–])"
)
_TITLE_BANNER_LINE = re.compile(
    r"(?i)^(?:"
    r"arxiv\s*:\s*\S+.*"
    r"|proceedings\s+of\b.*"
    r"|published\s+(?:at|as|in)\b.*"
    r"|accepted\s+(?:at|to|in)\b.*"
    r"|submitted\s+to\b.*"
    r"|under\s+review\b.*"
    r"|preprint\b.*"
    r"|manuscript\b.*"
    r"|robotics\s*:\s*science\s+and\s+systems\b.*"
    r"|(?:rss|icra|iros|corl)(?:[\s'’\-]*(?:20)?\d{2})?"
    r"(?:[\s:–—\-]+(?:preprint|submission|proceedings|workshop|stage\s*1.*|"
    r"extended\s+abstract.*|anonymous.*|under\s+review.*|camera\s+ready.*))?"
    r"|stage\s*1\s+extended\s+abstract\b.*"
    r"|extended\s+abstract\b.*"
    r"|copyright\b.*"
    r"|©.*"
    r"|page\s+\d+\b.*"
    r"|\d+"
    r")$"
)
_TITLE_AUTHOR_OR_AFFIL_CUE = re.compile(
    r"(?i)"
    r"@"
    r"|https?://|\bwww\.|\bgithub\.com\b|\bgithub\.io\b|\bgitlab\.com\b|\bdoi\.org\b"
    r"|\b(?:university|institute|laboratory|lab|department|college|school|research|"
    r"google|nvidia|meta|mit|stanford|eth|cmu|berkeley|anonymous|authors?|"
    r"corresponding|equal\s+contribution|affiliations?)\b"
    r"|[†‡§¶∗⋆✉¹²³⁴⁵⁶⁷⁸⁹⁰]"
    r"|\b\d+\s*,\s*\d+\b"
)
_TITLE_FOOTNOTE_CUE = re.compile(r"(?:^\s*\*|[a-z]\s*\*|\*\s*,|^\s*[1-9]\s+[A-Z])")
_TITLE_SUPERSCRIPT_AUTHOR = re.compile(r"[A-Za-z][a-z]+\d+(?:\s*,|\s*$|\s+[A-Z])")
_TITLE_AUTHOR_INITIAL = re.compile(r"(?:^|[\s,])[A-Z]\.\s+[A-Z][a-z]+")
_TITLE_BODY_PROSE_START = re.compile(
    r"(?i)^(?:we\s+(?:propose|present|introduce|study|develop|demonstrate|evaluate|investigate)\b|"
    r"in\s+this\s+(?:paper|work|study|article)\b|this\s+(?:paper|work|study)\b)"
)
_TITLE_VENUE_RESIDUAL = re.compile(
    r"(?i)\brobotics\s*:\s*science\s+and\s+systems\b|"
    r"\b(?:RSS|ICRA|IROS|CoRL)(?:[ \t'’\-]*(?:20)?\d{2})?\b"
)
_TITLE_NAME_TOKEN = re.compile(r"^(?:[A-Z]\.?|[A-Z][a-z'\-]+(?:-[A-Z][a-z'\-]+)?)$")
_TITLE_LOWER_CONNECTOR = re.compile(
    r"\b(?:for|via|with|from|using|into|onto|that|can|of|in|on|to|a|an|the|under|over|through)\b"
)
_TITLE_TRAILING_CONNECTOR = re.compile(
    r"(?i)(?:\b(?:for|via|with|from|using|into|onto|of|in|on|to|a|an|the|and|or|by|under|over|through|toward|towards)|[:\-–—/])$"
)
_TITLE_TECH_WORDS: frozenset[str] = frozenset({
    "learning", "control", "planning", "manipulation", "locomotion", "navigation",
    "estimation", "sensing", "perception", "simulation", "simulator", "policy", "policies",
    "grasping", "dynamics", "kinematics", "optimization", "tracking", "reconstruction",
    "localization", "generation", "synthesis", "transfer", "adaptation", "representation",
    "representations", "reasoning", "interaction", "teleoperation", "retargeting",
    "benchmark", "framework", "system", "systems", "model", "models", "network", "networks",
    "robot", "robots", "robotic", "robotics", "hand", "hands", "gripper", "grippers",
    "sensor", "sensors", "actuator", "actuators", "mechanism", "mechanisms", "flight",
    "parkour", "folding", "suturing", "objects", "tasks", "skills", "scenes", "environments",
    "feedback", "grounding", "alignment", "distillation", "chunking", "matching", "fields",
    "tubes", "functions", "certificates", "guarantees", "design", "analysis", "evaluation",
    "deployment", "integration", "inference", "fusion", "mapping", "odometry", "avoidance",
    "exploration", "reconfiguration", "morphology", "compliance", "stability", "safety",
    "uncertainty", "world", "real", "visual", "tactile", "force", "contact", "dexterous",
    "bimanual", "humanoid", "quadruped", "quadrotor", "aerial", "legged", "soft",
    "deformable", "surgical", "modular", "autonomous", "embodied", "mobile", "agile",
    "perceptive", "reactive", "adaptive", "robust", "general", "scalable", "neural",
    "differentiable", "physics", "visuomotor", "visuotactile", "multimodal", "diffusion",
    "reinforcement", "imitation", "motion", "trajectory", "path", "grasp", "pose",
    "state", "depth", "optical", "magnetic", "acoustic", "thermal", "wearable", "continuum",
    "tendon", "cable", "compliant", "underactuated", "whole", "body", "dual", "arm",
    "multi", "agent", "swarm", "cooperative", "distributed", "hierarchical", "symbolic",
    "temporal", "logic", "language", "vision", "action", "foundation", "generative",
    "residual", "predictive", "optimal", "nonlinear", "certifiable", "safe", "closed", "loop",
})


def _is_person_name_chunk(chunk: str) -> bool:
    cleaned = re.sub(r"^(?:and|&)\s+", "", chunk.strip())
    tokens = cleaned.split()
    if not (1 <= len(tokens) <= 4):
        return False
    return all(_TITLE_NAME_TOKEN.fullmatch(tok) for tok in tokens)


def _is_standalone_person_name_line(line: str) -> bool:
    if ":" in line or "," in line or any(ch.isdigit() for ch in line):
        return False
    tokens = line.split()
    if not (2 <= len(tokens) <= 3):
        return False
    if not all(_TITLE_NAME_TOKEN.fullmatch(tok) for tok in tokens):
        return False
    return not any(tok.casefold().strip(".-'") in _TITLE_TECH_WORDS for tok in tokens)


def _is_author_or_affiliation_line(line: str) -> bool:
    if (
        _TITLE_AUTHOR_OR_AFFIL_CUE.search(line)
        or _TITLE_FOOTNOTE_CUE.search(line)
        or _TITLE_SUPERSCRIPT_AUTHOR.search(line)
        or _TITLE_AUTHOR_INITIAL.search(line)
    ):
        return True
    if ":" in line:
        return False
    if line.count(",") >= 2:
        chunks = [part.strip() for part in line.split(",") if part.strip()]
        if chunks and all(_is_person_name_chunk(c) for c in chunks) and any(
            len(re.sub(r"^(?:and|&)\s+", "", c).split()) >= 2 for c in chunks
        ):
            return True
        if (
            len(line) <= 120
            and not _TITLE_LOWER_CONNECTOR.search(line)
            and sum(_is_person_name_chunk(c) for c in chunks) >= 2
        ):
            return True
    elif line.count(",") == 1:
        left, right = (part.strip() for part in line.split(",", 1))
        right_clean = re.sub(r"^(?:and|&)\s+", "", right)
        if (
            _is_person_name_chunk(left)
            and _is_person_name_chunk(right)
            and len(left.split()) >= 2
            and len(right_clean.split()) >= 2
        ):
            return True
    if re.search(r"\s+(?:and|&)\s+", line):
        parts = [part.strip() for part in re.split(r"\s+(?:and|&)\s+", line) if part.strip()]
        if len(parts) == 2 and all(
            _is_person_name_chunk(p) and len(p.split()) >= 2 for p in parts
        ):
            return True
    return False


def extract_retrieval_title(raw_text: str, fallback: str = "") -> str:
    """Safely extract ONLY the paper title from pre-Abstract/Introduction header for retrieval.

    Stops immediately before any author, affiliation, email, URL, or footnote cue so no
    author identity leaks into taxonomy classification or peer retrieval queries.
    """
    if not raw_text or not raw_text.strip():
        return fallback

    body_match = _TITLE_BODY_START.search(raw_text)
    has_body_heading = body_match is not None
    header = raw_text[: body_match.start()] if body_match is not None else raw_text[:600]
    header = header[:600]
    if not header.strip():
        return fallback

    raw_lines = header.splitlines()[:12]
    collected: list[str] = []
    from_markdown_heading = False
    for idx, raw_line in enumerate(raw_lines):
        line = raw_line.strip()
        if not line:
            if collected:
                break
            continue

        md_match = re.match(r"^(#{1,6})\s+(.*)$", line)
        if md_match:
            level = len(md_match.group(1))
            if collected and level >= 2:
                break
            line = md_match.group(2).strip()
            from_markdown_heading = True
            if not line:
                continue
        elif not has_body_heading and not from_markdown_heading:
            if (
                _TITLE_BODY_PROSE_START.search(line)
                or len(line) > 180
                or re.search(r"[.!?]\s+[A-Z]", line)
                or line.endswith(".")
            ):
                break

        # Strip optional markdown bold/italic wrappers.
        line = re.sub(r"^(?:\*\*|__)(.+?)(?:\*\*|__)$", r"\1", line).strip()

        if _TITLE_BANNER_LINE.fullmatch(line):
            if collected:
                break
            continue
        if _is_author_or_affiliation_line(line):
            break
        if (
            collected
            and not _TITLE_TRAILING_CONNECTOR.search(collected[-1])
            and _is_standalone_person_name_line(line)
        ):
            next_non_empty = next((ln.strip() for ln in raw_lines[idx + 1 :] if ln.strip()), "")
            if (
                not next_non_empty
                or _is_author_or_affiliation_line(next_non_empty)
                or _is_standalone_person_name_line(next_non_empty)
            ):
                break

        collected.append(line)
        if len(collected) >= 3 or from_markdown_heading:
            break

    if not collected:
        return fallback

    candidate = " ".join(collected)
    candidate = _TITLE_VENUE_RESIDUAL.sub("", candidate)
    candidate = " ".join(candidate.split()).strip(" \t-:–—|,;")
    if len(candidate) > 200:
        candidate = candidate[:200].rstrip(" \t-:–—|,;")

    if (
        len(re.findall(r"[A-Za-z]{2,}", candidate)) < 2
        or _is_author_or_affiliation_line(candidate)
    ):
        return fallback
    return candidate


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
_BACKMATTER_HEADING = re.compile(
    r"(?im)^[ \t\xa0#*_]*(?:[IVX\dA-Z]+\.?[ \t\xa0]+)?(?:"
    r"r[ \t]?eferences|bibliography|acknowledg(?:e)?ments?|appendix|appendices|supplementary(?:[ \t]+material)?"
    r")[ \t\xa0:*_#]*(?=\r?$|\f|\[\d+\]|[:—–-])"
)
_EXPERIMENTS_HEADING = re.compile(
    r"(?im)^[ \t\xa0#*_]*(?:[IVX\d]+\.?[ \t\xa0]+)?"
    r"(?:(?:experimental|empirical|hardware|real[- \t]?world|physical|simulation|robot|quantitative)[ \t]+)?"
    r"(?:experiments?|evaluation|validation|results?)"
    r"[ \t\xa0:*_#]*(?=\r?$|\f|[:—–-])"
)
_VISUAL_CUE = re.compile(
    r"\b(?:fig(?:ure)?\.?\s*\d+|table\s*[IVX\d]+|algorithm\s*\d+|eq(?:uation)?\.?\s*\(?\d+)\b",
    re.I,
)
_REF_PAGE_START_NON_WS_LIMIT = 120


def _find_heading_match(
    text: str, pattern: re.Pattern[str]
) -> tuple[int, bool] | None:
    """Return ``(start_idx, is_page_start)`` for the first heading match, or ``None``."""
    match = pattern.search(text)
    if not match:
        return None
    prefix_non_ws = sum(not ch.isspace() for ch in text[:match.start()])
    return match.start(), prefix_non_ws <= _REF_PAGE_START_NON_WS_LIMIT


def _find_references_heading(text: str) -> tuple[int, bool] | None:
    """Return ``(start_idx, is_page_start)`` for a References/Bibliography heading, or ``None``."""
    return _find_heading_match(text, _REFERENCES_HEADING)


def strip_peer_backmatter(doc: LoadedDocument) -> LoadedDocument:
    """Deterministically drop trailing References/Appendix sections on peer PDFs without capping main-body pages."""
    if (
        not doc.page_texts
        or doc.extraction_status != ExtractionStatus.NATIVE_OK
        or Path(doc.source_path).suffix.lower() != ".pdf"
    ):
        return doc

    kept: list[str] = []
    for idx, page in enumerate(doc.page_texts):
        hit = _find_heading_match(page, _BACKMATTER_HEADING)
        if hit is not None:
            start_idx, starts_page = hit
            if starts_page and idx > 0:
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


def select_representative_content_pages(
    page_texts: Sequence[str], *, max_pages: int = 5
) -> list[int]:
    """Select up to ``max_pages`` representative body page indices (Teaser + Method + Experiments).

    Stops before trailing References/Appendix pages so every paper—whether a 5-page Stage 1 draft
    or an 11-page full RSS paper whose Experiments begin on Page 6–8—receives a symmetric visual budget
    without amputating experimental evidence.
    """
    if max_pages < 1 or not page_texts:
        return []

    body_indices: list[int] = []
    for idx, page in enumerate(page_texts):
        hit = _find_heading_match(page, _BACKMATTER_HEADING)
        if hit is not None:
            _, starts_page = hit
            if idx > 0 and (starts_page or len(body_indices) >= max_pages):
                break
            body_indices.append(idx)
            break
        body_indices.append(idx)

    if not body_indices:
        return [0]
    if len(body_indices) <= max_pages:
        return body_indices
    if max_pages == 1:
        return [body_indices[0]]

    chosen: set[int] = {body_indices[0]}

    # Locate the first Experiments/Evaluation page in the main body (excluding Page 1).
    exp_rank: int | None = None
    for rank, idx in enumerate(body_indices):
        if rank == 0:
            continue
        if _EXPERIMENTS_HEADING.search(page_texts[idx]):
            exp_rank = rank
            break
    if exp_rank is None:
        exp_rank = max(1, len(body_indices) - 2)

    # Reserve up to 2 Experiment pages (preserving main tables/plots even on Pages 6–8).
    exp_quota = min(2, max_pages - len(chosen))
    for offset in range(exp_quota):
        r = exp_rank + offset
        if r < len(body_indices):
            chosen.add(body_indices[r])
    if len(chosen) < 1 + exp_quota and exp_rank - 1 > 0:
        chosen.add(body_indices[exp_rank - 1])

    # Fill remaining slots from Method/middle pages before Experiments by visual/figure richness.
    remaining_slots = max_pages - len(chosen)
    if remaining_slots > 0:
        pre_exp = [body_indices[r] for r in range(1, exp_rank) if body_indices[r] not in chosen]
        post_exp = [idx for idx in body_indices if idx not in chosen and idx not in pre_exp]
        pool = pre_exp if len(pre_exp) >= remaining_slots else pre_exp + post_exp

        def richness(idx: int) -> tuple[int, int]:
            cues = len(_VISUAL_CUE.findall(page_texts[idx]))
            # Tie-break toward earlier method pages deterministically.
            return (cues, -idx)

        top_middle = sorted(pool, key=richness, reverse=True)[:remaining_slots]
        chosen.update(top_middle)

    return sorted(chosen)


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
