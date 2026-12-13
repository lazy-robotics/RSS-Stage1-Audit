"""Offline tests for same-track RSS proceedings PDF fetching."""

from io import BytesIO
import threading
from urllib.error import URLError
from urllib.request import Request

import pytest

from rss_stage1_audit.cohorts.taxonomy import classify_contribution
from rss_stage1_audit.ingestion import rss_fetch
from rss_stage1_audit.ingestion.program_index import ProgramPaper, load_manifest
from rss_stage1_audit.ingestion.rss_fetch import (
    RSS_VOLUME,
    fetch_rss_peers,
    prefilter_program_papers,
    rss_pdf_url,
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
    )

    manifest_path = tmp_path / "rss_2026_index.json"
    assert manifest_path.is_file()
    assert load_manifest(manifest_path) == papers_2026
    assert index_calls == [2026]
    assert len(requested_urls) == 5
    assert all(ua.startswith("RSS-Stage1-Audit/") for ua in seen_user_agents)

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
