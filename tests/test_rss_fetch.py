"""Offline tests for same-track RSS proceedings PDF fetching."""

from io import BytesIO
import threading
from urllib.error import URLError
from urllib.request import Request

import pytest

from rss_stage1_audit.cohorts.taxonomy import classify_contribution
from rss_stage1_audit.ingestion import rss_fetch
from rss_stage1_audit.ingestion.program_index import ProgramPaper, load_manifest, save_manifest
from rss_stage1_audit.ingestion.rss_fetch import (
    RSS_VOLUME,
    _download_pdf,
    _normalize_title,
    _title_similarity,
    fetch_rss_peers,
    load_cached_rss_titles,
    prefilter_program_papers,
    rss_pdf_url,
    search_arxiv_pdf_url,
)
from rss_stage1_audit.schema import ContributionProfile, ContributionType


def _paper(year: int, paper_id: str, title: str) -> ProgramPaper:
    return ProgramPaper(
        paper_id=paper_id,
        title=title,
        url=f"https://roboticsconference.org/{year}/program/papers/{paper_id}/",
    )


def _valid_pdf(tag: bytes = b"peer") -> bytes:
    body = b"%PDF-1.4\n% " + tag + b"\n"
    return body + b"0" * max(0, 1500 - len(body))


def test_rss_pdf_url_normalization_and_validation():
    assert RSS_VOLUME == {2025: "rss21", 2026: "rss22"}
    assert rss_pdf_url(2025, "7") == "https://www.roboticsproceedings.org/rss21/p007.pdf"
    assert rss_pdf_url(2026, "42") == "https://www.roboticsproceedings.org/rss22/p042.pdf"
    assert rss_pdf_url(2026, "p42") == "https://www.roboticsproceedings.org/rss22/p042.pdf"
    assert rss_pdf_url(2026, "p042") == "https://www.roboticsproceedings.org/rss22/p042.pdf"
    assert rss_pdf_url(2025, "P123") == "https://www.roboticsproceedings.org/rss21/p123.pdf"

    for bad_year in (2024, 2027, 0):
        with pytest.raises(ValueError, match="Unsupported RSS year"):
            rss_pdf_url(bad_year, "42")

    for bad_id in ("", "abc", "../p001", "p042.pdf"):
        with pytest.raises(ValueError, match="Unsupported RSS paper_id"):
            rss_pdf_url(2026, bad_id)


def test_prefilter_prefers_same_track_policy_over_sensor_and_hardware():
    cand_title = "Visuomotor Diffusion Policy for Tactile Manipulation"
    cand_text = (
        "We train a visuomotor diffusion policy via imitation learning for "
        "contact-rich manipulation with fingertip tactile feedback."
    )
    cand_profile = classify_contribution(cand_title, cand_text)
    assert cand_profile.primary_type == ContributionType.LEARNED_POLICY

    papers = [
        _paper(2026, "10", "LightTact: Optical Tactile Fingertip Sensor for Manipulation"),
        _paper(2026, "11", "Tendon-Driven Dexterous Hand Mechanism for Tactile Manipulation"),
        _paper(2026, "12", "Force-Grounded Diffusion Policy for Bimanual Manipulation"),
        _paper(2026, "13", "Visuomotor Policy Learning with Action Chunking"),
        _paper(2026, "14", "SLAM, 3D Reconstruction, and Pose Estimation with Learned Policy"),
        _paper(2026, "15", "Flow Matching for Robot Imitation Learning"),
    ]

    top3 = prefilter_program_papers(
        cand_title, cand_text, cand_profile, papers, top_n=3, strict_same_track=True
    )
    assert {p.paper_id for p in top3} == {"12", "13", "15"}

    ranked_strict = prefilter_program_papers(
        cand_title, cand_text, cand_profile, papers, top_n=10, strict_same_track=True
    )
    ranked_reversed = prefilter_program_papers(
        cand_title, cand_text, cand_profile, list(reversed(papers)), top_n=10, strict_same_track=True
    )
    assert ranked_strict == ranked_reversed

    # All same-track policy papers outrank optical sensor and hardware papers.
    ids_strict = [p.paper_id for p in ranked_strict]
    assert set(ids_strict[:3]) == {"12", "13", "15"}
    # Secondary match outranks strictly penalized different-track sensor/hardware papers.
    assert ids_strict.index("14") < ids_strict.index("10")
    assert ids_strict.index("14") < ids_strict.index("11")

    # With strict_same_track=True, a different known track receives -0.15 penalty,
    # dropping a low-overlap sensor paper below an unknown-track title; relaxed mode removes it.
    sparse_papers = [
        _paper(2026, "20", "Flexible Pressure Sensor Array Design Calibration Fabrication Feedback"),
        _paper(2026, "21", "Abstract Conceptual Overview"),
    ]
    strict_order = [
        p.paper_id
        for p in prefilter_program_papers(
            cand_title, cand_text, cand_profile, sparse_papers, strict_same_track=True
        )
    ]
    relaxed_order = [
        p.paper_id
        for p in prefilter_program_papers(
            cand_title, cand_text, cand_profile, sparse_papers, strict_same_track=False
        )
    ]
    assert strict_order == ["21", "20"]
    assert relaxed_order == ["20", "21"]


def test_prefilter_handles_empty_vocabulary_and_edge_cases():
    profile = ContributionProfile(primary_type=ContributionType.UNKNOWN)
    stopword_papers = [
        _paper(2026, "2", "The Of"),
        _paper(2026, "1", "In To"),
    ]
    result = prefilter_program_papers("the and of", "with for on", profile, stopword_papers)
    assert [p.paper_id for p in result] == ["1", "2"]
    assert prefilter_program_papers("Title", "Text", profile, []) == []
    assert prefilter_program_papers("Title", "Text", profile, stopword_papers, top_n=0) == []
    with pytest.raises(ValueError, match="top_n"):
        prefilter_program_papers("Title", "Text", profile, stopword_papers, top_n=-1)


def test_fetch_rss_peers_caches_manifest_and_pdfs_and_skips_invalid(tmp_path, monkeypatch):
    cand_title = "Visuomotor Diffusion Policy for Manipulation"
    cand_text = "Imitation learning and action chunking for tactile robotic manipulation."
    cand_profile = classify_contribution(cand_title, cand_text)

    papers_2026 = [
        _paper(2026, "1", "Visuomotor Diffusion Policy for Tactile Manipulation"),
        _paper(2026, "p02", "Imitation Learning Policy for Bimanual Manipulation"),
        _paper(2026, "3", "Flow Matching Action Chunking Policy"),
        _paper(2026, "4", "Force Conditioned Learned Policy"),
        _paper(2026, "5", "Robot Policy Learning in Contact"),
    ]

    index_calls: list[int] = []
    lock = threading.Lock()
    requested_urls: list[str] = []
    seen_user_agents: list[str] = []

    def fake_fetch_index(year: int, timeout: float = 30.0) -> list[ProgramPaper]:
        index_calls.append(year)
        assert year == 2026
        return papers_2026

    responses: dict[str, bytes | Exception] = {
        rss_pdf_url(2026, "1"): _valid_pdf(b"p001"),
        rss_pdf_url(2026, "p02"): _valid_pdf(b"p002"),
        rss_pdf_url(2026, "3"): b"<html><body>404 Not Found</body></html>" * 60,
        rss_pdf_url(2026, "4"): b"%PDF-1.4\ntoo-short",
        rss_pdf_url(2026, "5"): URLError("offline simulated failure"),
    }

    def fake_urlopen(req: Request, timeout: float = 30.0) -> BytesIO:
        assert isinstance(req, Request)
        url = req.full_url
        ua = req.get_header("User-agent") or ""
        with lock:
            requested_urls.append(url)
            seen_user_agents.append(ua)
        outcome = responses[url]
        if isinstance(outcome, Exception):
            raise outcome
        return BytesIO(outcome)

    monkeypatch.setattr(rss_fetch, "fetch_program_index", fake_fetch_index)
    monkeypatch.setattr(rss_fetch, "urlopen", fake_urlopen)

    paths_run1 = fetch_rss_peers(
        cand_title,
        cand_text,
        cand_profile,
        years=(2026,),
        cache_dir=tmp_path,
        k=2,
        max_downloads=5,
        workers=3,
        arxiv_fallback=False,
    )

    manifest_path = tmp_path / "rss_2026_index.json"
    assert manifest_path.is_file()
    assert load_manifest(manifest_path) == papers_2026
    assert index_calls == [2026]
    assert len(requested_urls) == 5
    assert all(
        ua == "RSS-Stage1-Audit/0.6 (+https://github.com/lazy-robotics/RSS-Stage1-Audit)"
        for ua in seen_user_agents
    )

    pdf_dir = tmp_path / "rss_2026_pdfs"
    expected_paths = [pdf_dir / "p001.pdf", pdf_dir / "p002.pdf"]
    assert paths_run1 == expected_paths
    assert all(p.read_bytes().startswith(b"%PDF") for p in paths_run1)
    assert not (pdf_dir / "p003.pdf").exists()
    assert not (pdf_dir / "p004.pdf").exists()
    assert not (pdf_dir / "p005.pdf").exists()
    assert list(pdf_dir.glob("*.tmp")) == []

    # Second run: manifest must come from cache and valid cached PDFs must NOT be re-downloaded.
    requested_urls.clear()
    monkeypatch.setattr(
        rss_fetch,
        "fetch_program_index",
        lambda year, timeout=30.0: (_ for _ in ()).throw(AssertionError("manifest not cached")),
    )

    paths_run2 = fetch_rss_peers(
        cand_title,
        cand_text,
        cand_profile,
        years=(2026,),
        cache_dir=tmp_path,
        k=2,
        max_downloads=2,
        workers=3,
        arxiv_fallback=False,
    )
    assert paths_run2 == expected_paths
    assert requested_urls == []

    # Corrupt cached file (not starting with %PDF) is replaced when a valid PDF becomes available.
    bad_cached = pdf_dir / "p003.pdf"
    bad_cached.write_bytes(b"<html>corrupt cache</html>")
    responses[rss_pdf_url(2026, "3")] = _valid_pdf(b"p003")

    paths_run3 = fetch_rss_peers(
        cand_title,
        cand_text,
        cand_profile,
        years=(2026,),
        cache_dir=tmp_path,
        k=2,
        max_downloads=5,
        workers=3,
        arxiv_fallback=False,
    )
    assert paths_run3 == [pdf_dir / "p001.pdf", pdf_dir / "p002.pdf", pdf_dir / "p003.pdf"]
    assert rss_pdf_url(2026, "1") not in requested_urls
    assert rss_pdf_url(2026, "p02") not in requested_urls
    assert rss_pdf_url(2026, "3") in requested_urls
    assert bad_cached.read_bytes().startswith(b"%PDF")
    assert list(pdf_dir.glob("*.tmp")) == []


def test_fetch_rss_peers_multi_year_and_argument_validation(tmp_path, monkeypatch):
    cand_title = "Visuomotor Diffusion Policy"
    cand_text = "Diffusion policy learning for manipulation."
    cand_profile = classify_contribution(cand_title, cand_text)

    by_year = {
        2025: [_paper(2025, "7", "Diffusion Policy for Contact Manipulation")],
        2026: [_paper(2026, "p003", "Visuomotor Policy Learning with Tactile Sensing")],
    }
    monkeypatch.setattr(rss_fetch, "fetch_program_index", lambda year, timeout=30.0: by_year[year])
    monkeypatch.setattr(
        rss_fetch,
        "urlopen",
        lambda req, timeout=30.0: BytesIO(_valid_pdf(req.full_url.encode("ascii"))),
    )

    paths = fetch_rss_peers(
        cand_title,
        cand_text,
        cand_profile,
        years=(2026, 2025, 2026),
        cache_dir=tmp_path,
        k=2,
        max_downloads=4,
    )
    assert paths == sorted([
        tmp_path / "rss_2025_pdfs" / "p007.pdf",
        tmp_path / "rss_2026_pdfs" / "p003.pdf",
    ])
    assert (tmp_path / "rss_2025_index.json").is_file()
    assert (tmp_path / "rss_2026_index.json").is_file()

    with pytest.raises(ValueError, match="Unsupported RSS year"):
        fetch_rss_peers(cand_title, cand_text, cand_profile, years=(2024,), cache_dir=tmp_path)
    with pytest.raises(ValueError, match="k must be nonnegative"):
        fetch_rss_peers(cand_title, cand_text, cand_profile, cache_dir=tmp_path, k=-1)
    with pytest.raises(ValueError, match="max_downloads"):
        fetch_rss_peers(cand_title, cand_text, cand_profile, cache_dir=tmp_path, max_downloads=-1)
    with pytest.raises(ValueError, match="workers"):
        fetch_rss_peers(cand_title, cand_text, cand_profile, cache_dir=tmp_path, workers=0)
    with pytest.raises(ValueError, match="arxiv_min_interval"):
        fetch_rss_peers(
            cand_title, cand_text, cand_profile, cache_dir=tmp_path, arxiv_min_interval=-0.1
        )


def _atom_feed(entries: list[tuple[str, str, str | None]]) -> bytes:
    """Build an arXiv Atom feed from (title, entry_id, optional_pdf_href) tuples."""
    chunks = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<feed xmlns="http://www.w3.org/2005/Atom">',
    ]
    for title, entry_id, pdf_href in entries:
        chunks.append("  <entry>")
        chunks.append(f"    <id>{entry_id}</id>")
        chunks.append(f"    <title>{title}</title>")
        if pdf_href is not None:
            chunks.append(
                f'    <link title="pdf" href="{pdf_href}" rel="related" type="application/pdf"/>'
            )
        chunks.append("  </entry>")
    chunks.append("</feed>")
    return "\n".join(chunks).encode("utf-8")


def _js_reload_html(size: int = 7200) -> bytes:
    prefix = b"<html><head><script>window.location.reload();</script></head><body>"
    suffix = b"</body></html>"
    padding = b"<!-- js anti-bot challenge -->" * (size // 30 + 1)
    return prefix + padding[: max(0, size - len(prefix) - len(suffix))] + suffix


def test_normalize_title_and_title_similarity():
    assert (
        _normalize_title("  Force-Grounded: Diffusion_Policy (RSS'26)! \n")
        == "force grounded diffusion policy rss 26"
    )
    assert _normalize_title("   ---   ") == ""
    assert _normalize_title("") == ""

    exact_a = "Diffusion Policy: Visuomotor Policy Learning via Action Diffusion"
    exact_b = "diffusion policy - visuomotor policy learning\n  via action diffusion!"
    assert _title_similarity(exact_a, exact_b) == pytest.approx(1.0)
    assert _title_similarity(exact_a, exact_b) >= 0.85

    near_match = "Diffusion Policy: Visuomotor Policy Learning via Robotic Action Diffusion"
    assert _title_similarity(exact_a, near_match) >= 0.85
    assert _title_similarity(exact_a, near_match) == pytest.approx(
        _title_similarity(near_match, exact_a)
    )

    # Distinct papers in the same subfield must be rejected (< 0.85).
    dp3 = (
        "3D Diffusion Policy: Generalizable Visuomotor Policy Learning "
        "via Simple 3D Representations"
    )
    assert _title_similarity(exact_a, dp3) < 0.85
    assert (
        _title_similarity(
            "Visuomotor Diffusion Policy for Tactile Manipulation",
            "Force-Grounded Diffusion Policy for Bimanual Manipulation",
        )
        < 0.85
    )

    # Unrelated robotics papers must score strictly below 0.5.
    assert (
        _title_similarity(
            "Visuomotor Diffusion Policy for Tactile Manipulation",
            "Tendon-Driven Dexterous Hand Mechanism for In-Hand Grasping",
        )
        < 0.5
    )
    assert (
        _title_similarity(
            "RT-2: Vision-Language-Action Models Transfer Web Knowledge to Robotic Control",
            "Quadruped Whole-Body MPC over Slippery Terrain with Foot Slip Estimation",
        )
        < 0.5
    )
    assert _title_similarity("", exact_a) == 0.0
    assert _title_similarity("???", exact_a) == 0.0


def test_arxiv_fallback_on_proceedings_js_reload_html(tmp_path, monkeypatch):
    paper_title = "Visuomotor Diffusion Policy for Tactile Manipulation"
    paper = _paper(2026, "42", paper_title)
    cand_profile = classify_contribution(paper_title, "Imitation learning manipulation policy.")

    proceedings_url = rss_pdf_url(2026, "42")
    arxiv_pdf_http = "http://arxiv.org/pdf/2601.12345v1"
    arxiv_pdf_https = "https://arxiv.org/pdf/2601.12345v1"
    expected_pdf = _valid_pdf(b"arxiv-p042")

    atom_xml = _atom_feed([
        (
            "Unrelated Quadruped Locomotion Controller",
            "http://arxiv.org/abs/2601.00001v1",
            "http://arxiv.org/pdf/2601.00001v1",
        ),
        (
            "Visuomotor Diffusion Policy\n  for Tactile Manipulation!",
            "http://arxiv.org/abs/2601.12345v1",
            arxiv_pdf_http,
        ),
    ])

    requested_urls: list[str] = []
    seen_uas: list[str] = []

    def fake_urlopen(req: Request, timeout: float = 30.0) -> BytesIO:
        requested_urls.append(req.full_url)
        seen_uas.append(req.get_header("User-agent") or "")
        if req.full_url == proceedings_url:
            return BytesIO(_js_reload_html(7200))
        if req.full_url.startswith("https://export.arxiv.org/api/query?"):
            assert "search_query=ti:" in req.full_url
            assert "max_results=5" in req.full_url
            return BytesIO(atom_xml)
        if req.full_url == arxiv_pdf_https:
            return BytesIO(expected_pdf)
        raise AssertionError(f"Unexpected URL requested: {req.full_url}")

    monkeypatch.setattr(rss_fetch, "fetch_program_index", lambda year, timeout=30.0: [paper])
    monkeypatch.setattr(rss_fetch, "urlopen", fake_urlopen)

    paths = fetch_rss_peers(
        paper_title,
        "Imitation learning manipulation policy.",
        cand_profile,
        years=(2026,),
        cache_dir=tmp_path,
        k=1,
        max_downloads=1,
        workers=1,
        arxiv_fallback=True,
        arxiv_min_interval=0.0,
    )

    dest = tmp_path / "rss_2026_pdfs" / "p042.pdf"
    assert paths == [dest]
    assert dest.is_file()
    assert dest.read_bytes() == expected_pdf
    assert list(dest.parent.glob("*.tmp")) == []
    assert requested_urls[0] == proceedings_url
    assert requested_urls[1].startswith("https://export.arxiv.org/api/query?")
    assert requested_urls[2] == arxiv_pdf_https
    assert all(
        ua == "RSS-Stage1-Audit/0.6 (+https://github.com/lazy-robotics/RSS-Stage1-Audit)"
        for ua in seen_uas
    )

    # Subsequent run must hit local cache without touching proceedings or arXiv.
    requested_urls.clear()
    paths_cached = fetch_rss_peers(
        paper_title,
        "Imitation learning manipulation policy.",
        cand_profile,
        years=(2026,),
        cache_dir=tmp_path,
        k=1,
        max_downloads=1,
        workers=1,
        arxiv_fallback=True,
        arxiv_min_interval=0.0,
    )
    assert paths_cached == [dest]
    assert requested_urls == []


def test_arxiv_fallback_rejects_low_similarity_paper(tmp_path, monkeypatch):
    paper_title = "Visuomotor Diffusion Policy for Tactile Manipulation"
    proceedings_url = rss_pdf_url(2026, "12")
    wrong_pdf_url = "https://arxiv.org/pdf/2601.99999v1"
    atom_xml = _atom_feed([
        (
            "Force-Grounded Diffusion Policy for Bimanual Manipulation",
            "http://arxiv.org/abs/2601.99998v1",
            "http://arxiv.org/pdf/2601.99998v1",
        ),
        (
            "Tendon-Driven Dexterous Hand Mechanism for In-Hand Grasping",
            "http://arxiv.org/abs/2601.99999v1",
            "http://arxiv.org/pdf/2601.99999v1",
        ),
    ])

    requested_urls: list[str] = []

    def fake_urlopen(req: Request, timeout: float = 30.0) -> BytesIO:
        requested_urls.append(req.full_url)
        if req.full_url == proceedings_url:
            return BytesIO(_js_reload_html())
        if req.full_url.startswith("https://export.arxiv.org/api/query?"):
            return BytesIO(atom_xml)
        raise AssertionError(f"Should not download mismatched PDF: {req.full_url}")

    monkeypatch.setattr(rss_fetch, "urlopen", fake_urlopen)

    dest = tmp_path / "rss_2026_pdfs" / "p012.pdf"
    result = _download_pdf(
        proceedings_url,
        dest,
        fallback_title=paper_title,
        arxiv_fallback=True,
        arxiv_min_interval=0.0,
    )
    assert result is None
    assert not dest.exists()
    assert list(dest.parent.glob("*.tmp")) == []
    assert wrong_pdf_url not in requested_urls


def test_arxiv_fallback_disabled_does_not_query_arxiv(tmp_path, monkeypatch):
    proceedings_url = rss_pdf_url(2026, "19")
    requested_urls: list[str] = []

    def fake_urlopen(req: Request, timeout: float = 30.0) -> BytesIO:
        requested_urls.append(req.full_url)
        if req.full_url == proceedings_url:
            return BytesIO(_js_reload_html())
        raise AssertionError(f"arXiv must not be queried when disabled: {req.full_url}")

    monkeypatch.setattr(rss_fetch, "urlopen", fake_urlopen)

    dest = tmp_path / "rss_2026_pdfs" / "p019.pdf"
    result = _download_pdf(
        proceedings_url,
        dest,
        fallback_title="Visuomotor Diffusion Policy for Tactile Manipulation",
        arxiv_fallback=False,
        arxiv_min_interval=0.0,
    )
    assert result is None
    assert not dest.exists()
    assert requested_urls == [proceedings_url]


def test_arxiv_fallback_when_both_proceedings_and_arxiv_fail(tmp_path, monkeypatch):
    proceedings_url = rss_pdf_url(2026, "25")
    title = "Visuomotor Diffusion Policy for Tactile Manipulation"

    # Case 1: Both proceedings and arXiv API raise network errors.
    monkeypatch.setattr(
        rss_fetch,
        "urlopen",
        lambda req, timeout=30.0: (_ for _ in ()).throw(URLError("network unreachable")),
    )
    dest1 = tmp_path / "rss_2026_pdfs" / "p025.pdf"
    assert (
        _download_pdf(
            proceedings_url,
            dest1,
            fallback_title=title,
            arxiv_fallback=True,
            arxiv_min_interval=0.0,
        )
        is None
    )
    assert not dest1.exists()

    # Case 2: Proceedings returns JS HTML and arXiv API returns malformed XML.
    def fake_bad_xml(req: Request, timeout: float = 30.0) -> BytesIO:
        if req.full_url == proceedings_url:
            return BytesIO(_js_reload_html())
        return BytesIO(b"<feed><broken")

    monkeypatch.setattr(rss_fetch, "urlopen", fake_bad_xml)
    assert (
        _download_pdf(
            proceedings_url,
            dest1,
            fallback_title=title,
            arxiv_fallback=True,
            arxiv_min_interval=0.0,
        )
        is None
    )
    assert not dest1.exists()

    # Case 3: arXiv API matches, but arXiv PDF download returns non-PDF HTML.
    atom_xml = _atom_feed([
        (title, "http://arxiv.org/abs/2601.77777v1", "http://arxiv.org/pdf/2601.77777v1"),
    ])

    def fake_bad_arxiv_pdf(req: Request, timeout: float = 30.0) -> BytesIO:
        if req.full_url == proceedings_url:
            return BytesIO(_js_reload_html())
        if req.full_url.startswith("https://export.arxiv.org/api/query?"):
            return BytesIO(atom_xml)
        return BytesIO(b"<html>503 Service Unavailable</html>" * 50)

    monkeypatch.setattr(rss_fetch, "urlopen", fake_bad_arxiv_pdf)
    assert (
        _download_pdf(
            proceedings_url,
            dest1,
            fallback_title=title,
            arxiv_fallback=True,
            arxiv_min_interval=0.0,
        )
        is None
    )
    assert not dest1.exists()
    assert list(dest1.parent.glob("*.tmp")) == []


def test_search_arxiv_pdf_url_id_conversion_secondary_query_and_rate_limit(monkeypatch):
    title = 'Act3D: 3D Feature Field "Transformers" for Robotic Manipulation'
    queries: list[str] = []

    empty_feed = _atom_feed([])
    id_only_match = _atom_feed([
        (
            "Act3D: 3D Feature Field Transformers for Robotic Manipulation",
            "http://arxiv.org/abs/2602.54321v2",
            None,
        ),
    ])

    def fake_urlopen(req: Request, timeout: float = 20.0) -> BytesIO:
        queries.append(req.full_url)
        if "search_query=ti:" in req.full_url:
            return BytesIO(empty_feed)
        assert "search_query=all:" in req.full_url
        return BytesIO(id_only_match)

    monkeypatch.setattr(rss_fetch, "urlopen", fake_urlopen)
    pdf_url = search_arxiv_pdf_url(title, min_interval=0.0)
    assert pdf_url == "https://arxiv.org/pdf/2602.54321v2.pdf"
    assert len(queries) == 2
    assert "search_query=ti:" in queries[0]
    assert "search_query=all:" in queries[1]

    # Empty title returns None without hitting network.
    queries.clear()
    assert search_arxiv_pdf_url('   ""   ', min_interval=0.0) is None
    assert queries == []

    # Polite rate limiting via _ARXIV_LOCK and _LAST_ARXIV_REQUEST_TS.
    sleeps: list[float] = []
    clock = [100.0]

    def fake_monotonic() -> float:
        return clock[0]

    def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)
        clock[0] += seconds

    monkeypatch.setattr(rss_fetch, "_LAST_ARXIV_REQUEST_TS", 0.0)
    monkeypatch.setattr(rss_fetch.time, "monotonic", fake_monotonic)
    monkeypatch.setattr(rss_fetch.time, "sleep", fake_sleep)
    monkeypatch.setattr(rss_fetch, "urlopen", lambda req, timeout=20.0: BytesIO(id_only_match))

    assert search_arxiv_pdf_url(title, min_interval=1.0) == "https://arxiv.org/pdf/2602.54321v2.pdf"
    assert sleeps == []
    clock[0] += 0.25
    assert search_arxiv_pdf_url(title, min_interval=1.0) == "https://arxiv.org/pdf/2602.54321v2.pdf"
    assert sleeps == [pytest.approx(0.75)]


def test_prefilter_allow_cross_track_ignores_same_track_bonus():
    cand_title = "Reinforcement Learning Policy for Modular Climbing Morphology"
    cand_text = (
        "We train a reinforcement learning policy for modular climbing robot morphology "
        "and topology reconfiguration across stair obstacles."
    )
    cand_profile = classify_contribution(cand_title, cand_text)
    assert cand_profile.primary_type == "learned_policy"

    close_cross = _paper(2026, "10", "Modular Climbing Robot Morphology Actuator Mechanism Design")
    far_same = _paper(2026, "11", "Diffusion Policy for Kitchen Laundry Folding")

    strict_top = prefilter_program_papers(
        cand_title, cand_text, cand_profile, [close_cross, far_same], top_n=1, strict_same_track=True,
    )
    assert [p.paper_id for p in strict_top] == ["11"]

    cross_top = prefilter_program_papers(
        cand_title, cand_text, cand_profile, [close_cross, far_same], top_n=1, strict_same_track=False,
    )
    assert [p.paper_id for p in cross_top] == ["10"]


def test_prefilter_ranks_embodiment_topics_above_boilerplate_policy_titles():
    # 1. Quadrotor racing candidate: true aerial/quadrotor paper must beat generic policy titles.
    quad_title = "Agile Vision-Based Quadrotor Racing via Residual Policy Learning"
    quad_text = (
        "We train a reinforcement learning controller for autonomous quadrotor drone racing "
        "combining agile flight dynamics and real-world aerodynamic drag adaptation."
    )
    quad_profile = classify_contribution(quad_title, quad_text)
    quad_pool = [
        _paper(2026, "1", "A Novel Generalizable Robot Policy Learning Framework for Diverse Tasks"),
        _paper(2026, "2", "Scalable End-to-End Robot Policy Learning with Robust Experimental Results"),
        _paper(2026, "3", "Learning Agile Quadrotor Flight in the Real World"),
        _paper(2026, "4", "Diffusion Policy for Kitchen Cloth Folding"),
    ]
    assert prefilter_program_papers(
        quad_title, quad_text, quad_profile, quad_pool, top_n=1, strict_same_track=True
    )[0].paper_id == "3"
    assert prefilter_program_papers(
        quad_title, quad_text, quad_profile, quad_pool, top_n=1, strict_same_track=False
    )[0].paper_id == "3"

    # 2. Quadruped parkour candidate: quadruped locomotion beats generic tabletop policy titles.
    dog_title = "Perceptive Quadruped Parkour over Extreme Obstacles via Reinforcement Learning"
    dog_text = (
        "We train a legged locomotion policy for agile quadruped parkour and foothold tracking "
        "across high gaps using depth sensing and sim-to-real transfer."
    )
    dog_profile = classify_contribution(dog_title, dog_text)
    dog_pool = [
        _paper(2026, "10", "Generalist Robot Policy Learning Framework for Complex Tasks"),
        _paper(2026, "11", "Toward Reliable Sim-to-Real Predictability for Robust Quadrupedal Locomotion"),
        _paper(2026, "12", "Perceptive Legged Parkour and Foothold Tracking Policy"),
        _paper(2026, "13", "Diffusion Policy for Tabletop Mug Pouring"),
    ]
    strict_dog = [
        p.paper_id
        for p in prefilter_program_papers(
            dog_title, dog_text, dog_profile, dog_pool, top_n=2, strict_same_track=True
        )
    ]
    assert strict_dog[0] == "12"
    relaxed_dog = [
        p.paper_id
        for p in prefilter_program_papers(
            dog_title, dog_text, dog_profile, dog_pool, top_n=2, strict_same_track=False
        )
    ]
    assert set(relaxed_dog) == {"11", "12"}

    # 3. Physics simulator candidate: simulator titles beat boilerplate policy titles.
    sim_title = "Differentiable GPU Physics Simulator for Robot Learning"
    sim_text = (
        "We present an open-source GPU-accelerated physics simulator and simulation benchmark "
        "suite for differentiable multiphysics and sim-to-real robot learning."
    )
    sim_profile = classify_contribution(sim_title, sim_text)
    sim_pool = [
        _paper(2026, "20", "A Novel Generalizable Robot Framework for Diverse Tasks"),
        _paper(2026, "21", "High-Throughput Photorealistic Physics Simulator for Robot Learning"),
        _paper(2026, "22", "Diffusion Policy for Bimanual Laundry Folding"),
    ]
    assert prefilter_program_papers(
        sim_title, sim_text, sim_profile, sim_pool, top_n=1, strict_same_track=True
    )[0].paper_id == "21"
    assert prefilter_program_papers(
        sim_title, sim_text, sim_profile, sim_pool, top_n=1, strict_same_track=False
    )[0].paper_id == "21"


def test_search_arxiv_pdf_url_tightens_threshold_for_short_titles(monkeypatch):
    short_title = "Autonomous Quadrotor Flight Control"
    assert len(_normalize_title(short_title).split()) == 4

    loose_candidate = "Autonomous Quadrotor Flight Control II"
    loose_sim = _title_similarity(short_title, loose_candidate)
    assert 0.85 <= loose_sim < 0.92

    loose_feed = _atom_feed([
        (
            loose_candidate,
            "http://arxiv.org/abs/2601.11111v1",
            "http://arxiv.org/pdf/2601.11111v1",
        ),
    ])
    monkeypatch.setattr(rss_fetch, "urlopen", lambda req, timeout=20.0: BytesIO(loose_feed))
    # Short title (<= 4 tokens) requires >= 0.92, rejecting loose ~0.88 match.
    assert search_arxiv_pdf_url(short_title, min_interval=0.0, min_similarity=0.85) is None

    exact_feed = _atom_feed([
        (
            "Autonomous Quadrotor Flight Control!",
            "http://arxiv.org/abs/2601.22222v1",
            "http://arxiv.org/pdf/2601.22222v1",
        ),
    ])
    monkeypatch.setattr(rss_fetch, "urlopen", lambda req, timeout=20.0: BytesIO(exact_feed))
    assert (
        search_arxiv_pdf_url(short_title, min_interval=0.0, min_similarity=0.85)
        == "https://arxiv.org/pdf/2601.22222v1"
    )


def test_load_cached_rss_titles_resolves_manifest_paths_and_skips_corrupt(tmp_path):
    papers_2025 = [
        _paper(2025, "7", "Learning Agile Quadrotor Flight in the Real World"),
        _paper(2025, "p019", "Visuotactile Dexterous In-Hand Manipulation"),
    ]
    papers_2026 = [
        _paper(2026, "42", "GS-Playground: Photorealistic Physics Simulator"),
    ]
    save_manifest(papers_2025, 2025, tmp_path / "rss_2025_index.json")
    save_manifest(papers_2026, 2026, tmp_path / "rss_2026_index.json")

    titles = load_cached_rss_titles(tmp_path, (2025, 2026, 2025))
    assert titles == {
        (tmp_path / "rss_2025_pdfs" / "p007.pdf").resolve(): "Learning Agile Quadrotor Flight in the Real World",
        (tmp_path / "rss_2025_pdfs" / "p019.pdf").resolve(): "Visuotactile Dexterous In-Hand Manipulation",
        (tmp_path / "rss_2026_pdfs" / "p042.pdf").resolve(): "GS-Playground: Photorealistic Physics Simulator",
    }

    # Missing manifest or corrupt manifest degrades gracefully without raising.
    bad_dir = tmp_path / "bad_cache"
    bad_dir.mkdir()
    (bad_dir / "rss_2026_index.json").write_text("{corrupt json", encoding="utf-8")
    assert load_cached_rss_titles(bad_dir, (2025, 2026)) == {}


def test_cli_fetch_rss_defaults_to_2025_2026_and_uses_retrieval_title(tmp_path, monkeypatch):
    from rss_stage1_audit import cli

    parsed = cli._parser().parse_args(["fetch-rss", "draft.md", "--out", str(tmp_path)])
    assert parsed.years == [2025, 2026]

    draft = tmp_path / "draft_v2.md"
    draft.write_text(
        "# Agile Quadrotor Racing via Residual Policy Learning\n"
        "Alice Smith, MIT CSAIL\n"
        "## Abstract\n"
        "We train a reinforcement learning policy for agile quadrotor flight and drone racing "
        "in cluttered indoor tracks with onboard vision. " * 6,
        encoding="utf-8",
    )

    captured: list[tuple[str, tuple[int, ...], str]] = []

    def fake_fetch(title, text, profile, *, years, cache_dir, k, strict_same_track, workers):
        captured.append((title, tuple(years), str(profile.primary_type)))
        return []

    monkeypatch.setattr(cli, "fetch_rss_peers", fake_fetch)
    assert cli.main(["fetch-rss", str(draft), "--out", str(tmp_path / "rss_cache")]) == 0
    assert len(captured) == 1
    seen_title, seen_years, seen_track = captured[0]
    assert seen_title == "Agile Quadrotor Racing via Residual Policy Learning"
    assert "Alice" not in seen_title and "MIT" not in seen_title
    assert seen_years == (2025, 2026)
    assert seen_track == "learned_policy"


def test_pipeline_auto_fetch_propagates_manifest_titles_to_cached_rss_peers(tmp_path, monkeypatch):
    import json
    from matplotlib.backends.backend_pdf import PdfPages
    from matplotlib.figure import Figure
    from rss_stage1_audit import pipeline
    from rss_stage1_audit.protocol import ExecutionMode
    from rss_stage1_audit.providers import BaseProvider, ProviderResponse

    class _StubProvider(BaseProvider):
        execution_mode = ExecutionMode.LOCAL_OFFLINE
        model = "stub"

        def complete(self, prompt, image_paths=()):
            if "Role: Charter Planner" in prompt:
                return ProviderResponse(json.dumps({"extension_charter": []}), self.model, self.execution_mode, False)
            if "Bidirectional pairwise" in prompt:
                return ProviderResponse(
                    json.dumps({
                        "hypothesis_outcome": "EQUIVALENT",
                        "feasibility_outcome": "EQUIVALENT",
                        "summary": "Comparable visuotactile policies.",
                    }),
                    self.model, self.execution_mode, False,
                )
            rating = {
                "status": "SCORED", "score": 3, "justification": "Grounded.",
                "why_not_higher": "Limited.", "counterarguments": ["Scope."],
                "evidence_quotes": ["visuotactile"],
            }
            payload = {
                "value_of_hypothesis": rating,
                "feasibility_of_conclusion": rating,
                "scientific_risks": [],
                "key_strengths": ["Clear hypothesis"],
                "notes": "Consistent.",
            }
            if "Role: Advocate" in prompt:
                payload["hypothesis_card"] = {
                    "core_hypothesis": "Contact grounding improves dexterous policy stability.",
                    "falsification_criterion": "No slip reduction.",
                    "negative_result_value": "Bounds tactile grounding gain.",
                    "impact_scope": "limited_subfield",
                    "adoption_potential_summary": "Dexterous manipulation.",
                }
            return ProviderResponse(json.dumps(payload), self.model, self.execution_mode, False)

    rss_cache = tmp_path / "rss_cache"
    pdf_dir = rss_cache / "rss_2026_pdfs"
    pdf_dir.mkdir(parents=True)
    peer_pdf = pdf_dir / "p005.pdf"
    official_title = "Contact-Grounded Policy: Dexterous Visuotactile Policy with Generative Contact Grounding"
    save_manifest([_paper(2026, "5", official_title)], 2026, rss_cache / "rss_2026_index.json")

    fig = Figure(figsize=(8, 5))
    fig.text(
        0.05,
        0.5,
        "## Abstract\n"
        + "We train a visuotactile diffusion policy via imitation learning for dexterous contact-rich manipulation. "
        * 8,
        fontsize=9,
        va="center",
    )
    with PdfPages(peer_pdf) as pdf:
        pdf.savefig(fig)
    fig.clear()

    draft = tmp_path / "draft_v2.md"
    draft.write_text(
        "# Dexterous Visuotactile Diffusion Policy for In-Hand Manipulation\n"
        "Alice Smith, Stanford University\n"
        "## Abstract\n"
        + "We train a visuotactile diffusion policy via imitation learning with tactile feedback "
        "for dexterous in-hand manipulation across varied objects. " * 6,
        encoding="utf-8",
    )

    seen_fetch_titles: list[str] = []

    def fake_fetch(title, text, profile, *, years, cache_dir, k, strict_same_track, workers):
        seen_fetch_titles.append(title)
        return [peer_pdf]

    monkeypatch.setattr(pipeline, "fetch_rss_peers", fake_fetch)
    review = pipeline.run_stage1_audit(
        draft,
        _StubProvider(),
        auto_fetch_rss=(2026,),
        rss_cache_dir=rss_cache,
        k=3,
        listwise_perms=0,
        workers=1,
    )
    assert seen_fetch_titles == ["Dexterous Visuotactile Diffusion Policy for In-Hand Manipulation"]
    assert review.candidate_title == "draft_v2"
    assert review.comparison is not None
    assert review.comparison.k_peers == 1
    assert review.comparison.peer_results[0].peer_id == "p005.pdf"
    assert review.comparison.peer_results[0].peer_title == official_title



