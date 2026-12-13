"""Automatic same-track RSS proceedings PDF fetching with offline caching."""

from collections import defaultdict
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
import logging
import os
from pathlib import Path
import re
import threading
from urllib.request import Request, urlopen

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from ..cohorts.taxonomy import classify_contribution
from ..schema import ContributionProfile, ContributionType
from .program_index import ProgramPaper, fetch_program_index, load_manifest, save_manifest

logger = logging.getLogger(__name__)

RSS_VOLUME: dict[int, str] = {2025: "rss21", 2026: "rss22"}
_USER_AGENT = "RSS-Stage1-Audit/0.2 (+https://roboticsconference.org/)"
_MIN_PDF_BYTES = 1024
_PDF_MAGIC = b"%PDF"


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
    if peer_primary == cand_primary:
        return 0.35
    if (
        cand_primary in paper_profile.secondary_types
        or peer_primary in candidate_profile.secondary_types
    ):
        return 0.15
    return -0.15 if strict_same_track else 0.0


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

    query = f"{candidate_title}\n{candidate_text[:3000]}"
    documents = [query, *(paper.title for paper in papers)]
    vectorizer = TfidfVectorizer(sublinear_tf=True, stop_words="english")
    try:
        matrix = vectorizer.fit_transform(documents)
        similarities = cosine_similarity(matrix[:1], matrix[1:])[0].tolist()
    except ValueError as exc:
        if "empty vocabulary" not in str(exc):
            raise
        similarities = [0.0] * len(papers)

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


def _is_cached_pdf(path: Path) -> bool:
    if not path.is_file():
        return False
    try:
        with path.open("rb") as handle:
            return handle.read(len(_PDF_MAGIC)) == _PDF_MAGIC
    except OSError:
        return False


def _download_pdf(
    year: int, paper: ProgramPaper, cache_root: Path, timeout: float
) -> Path | None:
    try:
        norm_id = _normalize_paper_id(paper.paper_id)
        url = rss_pdf_url(year, norm_id)
    except ValueError as exc:
        logger.warning("Skipping RSS %s paper %r: %s", year, paper.paper_id, exc)
        return None

    pdf_dir = cache_root / f"rss_{year}_pdfs"
    pdf_dir.mkdir(parents=True, exist_ok=True)
    dest = pdf_dir / f"{norm_id}.pdf"
    if _is_cached_pdf(dest):
        return dest

    request = Request(url, headers={"User-Agent": _USER_AGENT})
    try:
        with urlopen(request, timeout=timeout) as response:
            data = response.read()
    except Exception as exc:
        logger.warning("Failed to download %s: %s", url, exc)
        return None

    if not data.startswith(_PDF_MAGIC) or len(data) < _MIN_PDF_BYTES:
        logger.warning("Skipping invalid PDF from %s (%d bytes)", url, len(data))
        return None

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
) -> list[Path]:
    if k < 0:
        raise ValueError("k must be nonnegative")
    if max_downloads is not None and max_downloads < 0:
        raise ValueError("max_downloads must be nonnegative")
    if workers < 1:
        raise ValueError("workers must be at least 1")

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

    limit = max(20, 2 * k + 5) if max_downloads is None else max_downloads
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
            pool.submit(_download_pdf, year, paper, cache_root, timeout)
            for year, paper in targets
        ]
        for future in futures:
            path = future.result()
            if path is not None:
                valid_paths.add(path)

    return sorted(valid_paths)
