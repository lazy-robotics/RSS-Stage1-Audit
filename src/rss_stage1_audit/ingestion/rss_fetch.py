"""Automatic same-track RSS proceedings PDF fetching with offline caching."""

from collections import defaultdict
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from difflib import SequenceMatcher
import logging
import os
from pathlib import Path
import re
import threading
import time
import unicodedata
from urllib.parse import urlencode
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET

from ..cohorts.similarity import compute_topical_similarities
from ..cohorts.taxonomy import classify_contribution
from ..schema import ContributionProfile, ContributionType
from .program_index import ProgramPaper, fetch_program_index, load_manifest, save_manifest

logger = logging.getLogger(__name__)

RSS_VOLUME: dict[int, str] = {2025: "rss21", 2026: "rss22"}
_USER_AGENT = "RSS-Stage1-Audit/0.6 (+https://github.com/lazy-robotics/RSS-Stage1-Audit)"
_MIN_PDF_BYTES = 1024
_PDF_MAGIC = b"%PDF"
_ARXIV_API_URL = "https://export.arxiv.org/api/query"
_ATOM_NS = "{http://www.w3.org/2005/Atom}"
_ARXIV_LOCK = threading.Lock()
_LAST_ARXIV_REQUEST_TS: float = 0.0
_ARXIV_FALLBACK_STOPWORDS = frozenset({
    "the",
    "and",
    "for",
    "with",
    "from",
    "via",
    "into",
    "onto",
    "that",
    "this",
    "using",
    "towards",
    "toward",
    "over",
    "under",
    "through",
    "between",
})


def _normalize_paper_id(paper_id: str) -> str:
    match = re.fullmatch(r"p?(\d+)", paper_id.strip().casefold())
    if not match:
        raise ValueError(f"Unsupported RSS paper_id: {paper_id!r}")
    return f"p{int(match.group(1)):03d}"


def rss_pdf_url(year: int, paper_id: str) -> str:
    volume = RSS_VOLUME.get(year)
    if volume is None:
        supported = ", ".join(str(y) for y in sorted(RSS_VOLUME))
        raise ValueError(f"Unsupported RSS year {year}; expected one of: {supported}")
    norm_id = _normalize_paper_id(paper_id)
    return f"https://www.roboticsproceedings.org/{volume}/{norm_id}.pdf"


def _track_bonus(
    candidate_profile: ContributionProfile,
    paper_profile: ContributionProfile,
    strict_same_track: bool,
) -> float:
    cand_primary = candidate_profile.primary_type
    peer_primary = paper_profile.primary_type
    if ContributionType.UNKNOWN in (cand_primary, peer_primary):
        return 0.0
    if not strict_same_track:
        return 0.0
    if peer_primary == cand_primary:
        return 0.10
    if (
        cand_primary in paper_profile.secondary_types
        or peer_primary in candidate_profile.secondary_types
    ):
        return 0.05
    return -0.25


def prefilter_program_papers(
    candidate_title: str,
    candidate_text: str,
    candidate_profile: ContributionProfile,
    papers: Sequence[ProgramPaper],
    *,
    top_n: int = 25,
    strict_same_track: bool = True,
) -> list[ProgramPaper]:
    if top_n < 0:
        raise ValueError("top_n must be nonnegative")
    if not papers or top_n == 0:
        return []

    query = f"{candidate_title}\n{candidate_title}\n{candidate_text[:1400]}"
    similarities = compute_topical_similarities(
        query,
        [paper.title for paper in papers],
        domain_weight=0.20,
    )

    scored: list[tuple[float, ProgramPaper]] = []
    for paper, sim in zip(papers, similarities, strict=True):
        paper_profile = classify_contribution(paper.title, "")
        bonus = _track_bonus(candidate_profile, paper_profile, strict_same_track)
        clamped_sim = min(1.0, max(0.0, float(sim)))
        scored.append((clamped_sim + bonus, paper))

    scored.sort(
        key=lambda item: (-item[0], item[1].paper_id, item[1].title, item[1].url)
    )
    return [paper for _, paper in scored[:top_n]]


def _normalize_title(title: str) -> str:
    normalized = unicodedata.normalize("NFKC", title).lower()
    cleaned = "".join(ch if ch.isalnum() else " " for ch in normalized)
    return " ".join(cleaned.split())


def _title_similarity(a: str, b: str) -> float:
    norm_a = _normalize_title(a)
    norm_b = _normalize_title(b)
    if not norm_a or not norm_b:
        return 0.0
    if norm_a == norm_b:
        return 1.0
    tokens_a = set(norm_a.split())
    tokens_b = set(norm_b.split())
    jaccard = len(tokens_a & tokens_b) / len(tokens_a | tokens_b)
    first, second = (norm_a, norm_b) if norm_a <= norm_b else (norm_b, norm_a)
    seq_ratio = SequenceMatcher(None, first, second, autojunk=False).ratio()
    return 0.5 * jaccard + 0.5 * seq_ratio


def _arxiv_throttle(min_interval: float) -> None:
    global _LAST_ARXIV_REQUEST_TS
    if min_interval <= 0:
        return
    with _ARXIV_LOCK:
        now = time.monotonic()
        if _LAST_ARXIV_REQUEST_TS > 0.0:
            wait = min_interval - (now - _LAST_ARXIV_REQUEST_TS)
            if wait > 0:
                time.sleep(wait)
        _LAST_ARXIV_REQUEST_TS = time.monotonic()


def _fetch_bytes(
    url: str,
    timeout: float,
    *,
    throttle_interval: float | None = None,
) -> bytes | None:
    if throttle_interval is not None:
        _arxiv_throttle(throttle_interval)
    request = Request(url, headers={"User-Agent": _USER_AGENT})
    try:
        with urlopen(request, timeout=timeout) as response:
            status = getattr(response, "status", None)
            if status is not None and not (200 <= int(status) < 300):
                logger.warning("HTTP %s while fetching %s", status, url)
                return None
            return response.read()
    except Exception as exc:
        logger.warning("Failed to download %s: %s", url, exc)
        return None


def _extract_arxiv_pdf_url(entry: ET.Element) -> str | None:
    pdf_href: str | None = None
    fallback_href: str | None = None
    for link in entry.findall(f"{_ATOM_NS}link"):
        href = (link.attrib.get("href") or "").strip()
        if not href:
            continue
        if (link.attrib.get("title") or "").strip().lower() == "pdf":
            pdf_href = href
            break
        if (link.attrib.get("type") or "").strip().lower() == "application/pdf":
            fallback_href = href

    chosen = pdf_href or fallback_href
    if chosen:
        if chosen.startswith("http://"):
            chosen = "https://" + chosen[len("http://"):]
        if chosen.startswith("https://"):
            return chosen
        return None

    id_el = entry.find(f"{_ATOM_NS}id")
    if id_el is not None and id_el.text:
        raw_id = id_el.text.strip()
        match = re.match(r"^https?://[^/]+/abs/(.+?)/?$", raw_id)
        if match:
            arxiv_id = match.group(1).removesuffix(".pdf")
            if arxiv_id:
                return f"https://arxiv.org/pdf/{arxiv_id}.pdf"
    return None


def _query_arxiv_entries(
    search_query: str,
    timeout: float,
    min_interval: float,
) -> list[ET.Element] | None:
    params = urlencode({"search_query": search_query, "max_results": 5}, safe=":")
    url = f"{_ARXIV_API_URL}?{params}"
    data = _fetch_bytes(url, timeout=timeout, throttle_interval=min_interval)
    if data is None:
        return None
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        logger.warning("Failed to parse arXiv Atom XML for %r: %s", search_query, exc)
        return None
    return root.findall(f"{_ATOM_NS}entry")


def _fallback_query_tokens(title: str, max_tokens: int = 8) -> list[str]:
    tokens = _normalize_title(title).split()
    if not tokens:
        return []
    informative = [
        tok for tok in tokens if len(tok) >= 3 and tok not in _ARXIV_FALLBACK_STOPWORDS
    ]
    selected = informative if informative else tokens
    return selected[:max_tokens]


def search_arxiv_pdf_url(
    title: str,
    timeout: float = 20.0,
    *,
    min_interval: float = 1.0,
    min_similarity: float = 0.85,
) -> str | None:
    clean_title = " ".join(title.replace('"', " ").split())
    if not clean_title:
        return None

    entries = _query_arxiv_entries(f'ti:"{clean_title}"', timeout, min_interval)
    if entries is None:
        return None

    if not entries:
        tokens = _fallback_query_tokens(title)
        if tokens:
            fallback_entries = _query_arxiv_entries(
                f"all:{' '.join(tokens)}",
                timeout,
                min_interval,
            )
            if fallback_entries:
                entries = fallback_entries

    effective_min_similarity = (
        max(min_similarity, 0.92)
        if len(_normalize_title(title).split()) <= 4
        else min_similarity
    )

    best_sim = -1.0
    best_url: str | None = None
    for entry in entries:
        title_el = entry.find(f"{_ATOM_NS}title")
        if title_el is None:
            continue
        entry_title = " ".join("".join(title_el.itertext()).split())
        if not entry_title:
            continue
        sim = _title_similarity(title, entry_title)
        if sim >= effective_min_similarity and sim > best_sim:
            pdf_url = _extract_arxiv_pdf_url(entry)
            if pdf_url is not None:
                best_sim = sim
                best_url = pdf_url

    return best_url


def _is_cached_pdf(path: Path) -> bool:
    if not path.is_file():
        return False
    try:
        with path.open("rb") as handle:
            return handle.read(len(_PDF_MAGIC)) == _PDF_MAGIC
    except OSError:
        return False


def _is_valid_pdf_bytes(data: bytes | None) -> bool:
    return (
        data is not None
        and data[: len(_PDF_MAGIC)] == _PDF_MAGIC
        and len(data) >= _MIN_PDF_BYTES
    )


def _write_atomic(dest: Path, data: bytes) -> Path | None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(f"{dest.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        with tmp.open("wb") as handle:
            handle.write(data)
        os.replace(tmp, dest)
    except OSError as exc:
        logger.warning("Failed to persist %s: %s", dest, exc)
        return None
    finally:
        tmp.unlink(missing_ok=True)
    return dest


def _download_pdf(
    url: str,
    dest: Path,
    timeout: float = 25.0,
    *,
    fallback_title: str | None = None,
    arxiv_fallback: bool = True,
    arxiv_min_interval: float = 1.0,
) -> Path | None:
    data = _fetch_bytes(url, timeout=timeout)
    if _is_valid_pdf_bytes(data):
        assert data is not None
        return _write_atomic(dest, data)
    if data is not None:
        logger.warning("Skipping invalid PDF from %s (%d bytes)", url, len(data))

    if arxiv_fallback and fallback_title:
        arxiv_pdf_url = search_arxiv_pdf_url(
            fallback_title,
            timeout=timeout,
            min_interval=arxiv_min_interval,
        )
        if arxiv_pdf_url:
            arxiv_data = _fetch_bytes(
                arxiv_pdf_url,
                timeout=timeout,
                throttle_interval=arxiv_min_interval,
            )
            if _is_valid_pdf_bytes(arxiv_data):
                assert arxiv_data is not None
                logger.info(
                    "Fetched arXiv fallback PDF for %r from %s",
                    fallback_title,
                    arxiv_pdf_url,
                )
                return _write_atomic(dest, arxiv_data)
            if arxiv_data is not None:
                logger.warning(
                    "Skipping invalid arXiv PDF from %s (%d bytes)",
                    arxiv_pdf_url,
                    len(arxiv_data),
                )

    return None


def _fetch_peer_pdf(
    year: int,
    paper: ProgramPaper,
    cache_root: Path,
    timeout: float,
    *,
    arxiv_fallback: bool,
    arxiv_min_interval: float,
) -> Path | None:
    try:
        norm_id = _normalize_paper_id(paper.paper_id)
        url = rss_pdf_url(year, norm_id)
    except ValueError as exc:
        logger.warning("Skipping RSS %s paper %r: %s", year, paper.paper_id, exc)
        return None

    dest = cache_root / f"rss_{year}_pdfs" / f"{norm_id}.pdf"
    if _is_cached_pdf(dest):
        return dest

    return _download_pdf(
        url,
        dest,
        timeout=timeout,
        fallback_title=paper.title,
        arxiv_fallback=arxiv_fallback,
        arxiv_min_interval=arxiv_min_interval,
    )


def fetch_rss_peers(
    candidate_title: str,
    candidate_text: str,
    candidate_profile: ContributionProfile,
    *,
    years: Sequence[int] = (2026,),
    cache_dir: str | Path,
    k: int = 10,
    strict_same_track: bool = True,
    max_downloads: int | None = None,
    workers: int = 6,
    timeout: float = 30.0,
    arxiv_fallback: bool = True,
    arxiv_min_interval: float = 1.0,
) -> list[Path]:
    if k < 0:
        raise ValueError("k must be nonnegative")
    if max_downloads is not None and max_downloads < 0:
        raise ValueError("max_downloads must be nonnegative")
    if workers < 1:
        raise ValueError("workers must be at least 1")
    if arxiv_min_interval < 0:
        raise ValueError("arxiv_min_interval must be nonnegative")

    unique_years = list(dict.fromkeys(years))
    for year in unique_years:
        if year not in RSS_VOLUME:
            supported = ", ".join(str(y) for y in sorted(RSS_VOLUME))
            raise ValueError(
                f"Unsupported RSS year {year}; expected one of: {supported}"
            )

    cache_root = Path(cache_dir)
    all_papers: list[ProgramPaper] = []
    by_obj_id: dict[int, int] = {}
    by_paper: dict[ProgramPaper, list[int]] = defaultdict(list)

    for year in unique_years:
        manifest_path = cache_root / f"rss_{year}_index.json"
        if manifest_path.is_file():
            papers = load_manifest(manifest_path)
        else:
            papers = fetch_program_index(year, timeout=timeout)
            save_manifest(papers, year, manifest_path)
        for paper in papers:
            all_papers.append(paper)
            by_obj_id[id(paper)] = year
            by_paper[paper].append(year)

    limit = max(30, 3 * k + 5) if max_downloads is None else max_downloads
    selected = prefilter_program_papers(
        candidate_title,
        candidate_text,
        candidate_profile,
        all_papers,
        top_n=limit,
        strict_same_track=strict_same_track,
    )

    targets: list[tuple[int, ProgramPaper]] = []
    seen_keys: set[tuple[int, str]] = set()
    for paper in selected:
        year = by_obj_id[id(paper)] if id(paper) in by_obj_id else by_paper[paper].pop(0)
        try:
            key = (year, _normalize_paper_id(paper.paper_id))
        except ValueError:
            key = (year, paper.paper_id)
        if key not in seen_keys:
            seen_keys.add(key)
            targets.append((year, paper))

    if not targets:
        return []

    valid_paths: set[Path] = set()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [
            pool.submit(
                _fetch_peer_pdf,
                year,
                paper,
                cache_root,
                timeout,
                arxiv_fallback=arxiv_fallback,
                arxiv_min_interval=arxiv_min_interval,
            )
            for year, paper in targets
        ]
        for future in futures:
            path = future.result()
            if path is not None:
                valid_paths.add(path)

    return sorted(valid_paths)


def load_cached_rss_titles(
    cache_dir: str | Path, years: Sequence[int]
) -> dict[Path, str]:
    """Map resolved cached RSS peer PDF paths to their official author-free manifest titles."""
    cache_root = Path(cache_dir)
    titles: dict[Path, str] = {}
    for year in dict.fromkeys(years):
        manifest_path = cache_root / f"rss_{year}_index.json"
        if not manifest_path.is_file():
            continue
        try:
            papers = load_manifest(manifest_path)
        except (OSError, ValueError) as exc:
            logger.warning("Skipping unreadable RSS manifest %s: %s", manifest_path, exc)
            continue
        pdf_dir = cache_root / f"rss_{year}_pdfs"
        for paper in papers:
            try:
                norm_id = _normalize_paper_id(paper.paper_id)
            except ValueError:
                continue
            title = paper.title.strip()
            if title:
                titles[(pdf_dir / f"{norm_id}.pdf").resolve()] = title
    return titles
