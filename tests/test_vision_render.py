"""Offline tests for pypdfium2 PDF rendering and the bundled RSS-Stage1-Audit agent skill."""

from __future__ import annotations

import hashlib
import shutil
import subprocess
import sys
import time
from pathlib import Path

import matplotlib
import pytest
import yaml
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.figure import Figure
from PIL import Image

from rss_stage1_audit.ingestion.pdf import (
    LoadedDocument,
    load_document,
    select_representative_content_pages,
    strip_peer_backmatter,
    truncate_to_stage1_content_pages,
)
from rss_stage1_audit.ingestion.render import render_blind_contact_sheet, render_pdf_pages
from rss_stage1_audit.schema import ExtractionStatus

matplotlib.use("Agg")

REPO_ROOT = Path(__file__).resolve().parents[1]


def _make_multipage_pdf(path: Path, num_pages: int = 7) -> Path:
    with PdfPages(path) as pdf:
        for page_num in range(1, num_pages + 1):
            fig = Figure(figsize=(4, 3))
            ax = fig.add_subplot(111)
            ax.plot([0, 1, 2], [0, page_num, page_num * 0.5])
            ax.set_title(f"Stage 1 Page {page_num}")
            pdf.savefig(fig)
            fig.clear()
    return path


def test_non_pdf_and_zero_max_pages_return_empty(tmp_path: Path) -> None:
    md_path = tmp_path / "draft.md"
    md_path.write_text("# Draft\nSome text.", encoding="utf-8")
    out_dir = tmp_path / "renders"

    assert render_pdf_pages(md_path, out_dir) == []
    assert not out_dir.exists()

    pdf_path = _make_multipage_pdf(tmp_path / "draft.pdf", num_pages=2)
    assert render_pdf_pages(pdf_path, out_dir, max_pages=0) == []
    assert not out_dir.exists()

    with pytest.raises(ValueError, match="dpi"):
        render_pdf_pages(pdf_path, out_dir, dpi=0)


def test_render_pdf_pages_caps_at_max_pages_and_caches(tmp_path: Path) -> None:
    work_dir = tmp_path / "work"
    work_dir.mkdir()
    pdf_path = _make_multipage_pdf(work_dir / "stage1_7pages.pdf", num_pages=7)
    out_dir = work_dir / "png_cache"
    sha12 = hashlib.sha256(pdf_path.read_bytes()).hexdigest()[:12]

    first = render_pdf_pages(pdf_path, out_dir, max_pages=6, dpi=150)
    assert len(first) == 6
    assert [p.name for p in first] == [f"{sha12}_p{idx:02d}_d150.png" for idx in range(1, 7)]

    for png_path in first:
        assert png_path.is_file() and png_path.stat().st_size > 0
        with Image.open(png_path) as img:
            img.load()
            assert img.format == "PNG"
            assert img.width > 0 and img.height > 0

    mtimes_before = [p.stat().st_mtime_ns for p in first]
    time.sleep(0.05)

    second = render_pdf_pages(pdf_path, out_dir, max_pages=6, dpi=150)
    assert second == first
    mtimes_after = [p.stat().st_mtime_ns for p in second]
    assert mtimes_after == mtimes_before

    # Verify Windows releases all PDF and PNG handles immediately so cleanup succeeds.
    shutil.rmtree(work_dir)
    assert not work_dir.exists()


def test_missing_pypdfium2_raises_only_for_pdf(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    md_path = tmp_path / "draft.md"
    md_path.write_text("# Draft", encoding="utf-8")
    pdf_path = tmp_path / "draft.pdf"
    pdf_path.write_bytes(b"%PDF-1.4\n")

    monkeypatch.setitem(sys.modules, "pypdfium2", None)

    assert render_pdf_pages(md_path, tmp_path / "out") == []
    assert render_pdf_pages(pdf_path, tmp_path / "out", max_pages=0) == []
    with pytest.raises(RuntimeError, match="pypdfium2"):
        render_pdf_pages(pdf_path, tmp_path / "out")


def test_bundled_agent_skill_frontmatter_and_rules() -> None:
    skill_path = REPO_ROOT / ".agents" / "skills" / "rss-stage1-audit" / "SKILL.md"
    assert skill_path.is_file()
    raw = skill_path.read_text(encoding="utf-8")
    assert raw.startswith("---\n")
    parts = raw.split("---", 2)
    assert len(parts) == 3

    frontmatter = yaml.safe_load(parts[1])
    assert isinstance(frontmatter, dict)
    assert frontmatter.get("name") == "rss-stage1-audit"
    description = frontmatter.get("description", "")
    assert isinstance(description, str) and len(description.strip()) > 20

    body = parts[2]
    for token in (
        "rss-stage1-audit inspect",
        "rss-stage1-audit fetch-rss",
        "rss-stage1-audit run",
        "rss-stage1-audit replay",
        "--runs 3",
        "--panel-models",
        "--auto-fetch-rss 2026",
        "--k 10",
        "--listwise-perms 3",
        "--pairwise-anchors 3",
        "--vision",
        "--lang zh",
        "--lang en",
        "P(Accept)",
        "experiments",
        "clarity",
        "stage1_blocking",
        "stage2_routine",
    ):
        assert token in body, f"Missing expected content in SKILL.md: {token}"


def test_skill_install_scripts_exist_and_run_on_windows(tmp_path: Path) -> None:
    sh_script = REPO_ROOT / "scripts" / "install_skill.sh"
    ps1_script = REPO_ROOT / "scripts" / "install_skill.ps1"
    assert sh_script.is_file()
    assert ps1_script.is_file()
    assert b"\r\n" not in sh_script.read_bytes(), "install_skill.sh must use LF line endings"

    if sys.platform == "win32":
        dest = tmp_path / "installed_skill"
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ps1_script), "--dest", str(dest)],
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, proc.stderr or proc.stdout
        installed_skill = dest / "SKILL.md"
        assert installed_skill.is_file()
        assert "name: rss-stage1-audit" in installed_skill.read_text(encoding="utf-8")


def _rgb_triples(img: Image.Image) -> list[tuple[int, int, int]]:
    raw = img.convert("RGB").tobytes()
    return [(raw[i], raw[i + 1], raw[i + 2]) for i in range(0, len(raw), 3)]


def _make_synthetic_paper_pdf(
    path: Path,
    *,
    num_pages: int = 6,
    ref_page_num: int | None = 6,
    page6_experiment_color: str | None = None,
) -> Path:
    with PdfPages(path) as pdf:
        for page_num in range(1, num_pages + 1):
            fig = Figure(figsize=(8.5, 11))
            if page_num == 1:
                fig.text(0.5, 0.93, "Synthetic Robotics Paper Title", ha="center", fontsize=16, color="red")
                fig.text(0.5, 0.88, "Author One, Author Two", ha="center", fontsize=11, color="red")
                fig.text(
                    0.5,
                    0.83,
                    "Synthetic Robotics Lab https://example.org/project",
                    ha="center",
                    fontsize=10,
                    color="red",
                )
                fig.text(
                    0.08,
                    0.75,
                    "Abstract: We study a synthetic closed-loop manipulation benchmark.",
                    fontsize=12,
                    color="blue",
                )
                fig.text(0.08, 0.67, "I. Introduction", fontsize=11, color="black")
                fig.text(
                    0.08,
                    0.58,
                    "Synthetic body paragraph detailing robot control, sensing, and evaluation "
                    "across manipulation tasks with repeatable baseline metrics.",
                    fontsize=10,
                    color="black",
                )
                fig.text(0.08, 0.025, "author@example.edu | Conference 2026", fontsize=8, color="red")
                fig.text(0.015, 0.5, "arXiv:2601.00001v1", rotation=90, va="center", fontsize=10, color="red")
            elif ref_page_num is not None and page_num >= ref_page_num:
                fig.text(0.1, 0.90, "References", fontsize=14, color="magenta")
                fig.text(
                    0.1,
                    0.84,
                    "[1] Synthetic Author. Robotic Control Baseline, 2025.\n"
                    "[2] Another Author. Tactile Manipulation Study, 2024.",
                    fontsize=11,
                    color="magenta",
                )
            else:
                fig.text(
                    0.5,
                    0.97,
                    f"Running Venue Header Page {page_num}",
                    ha="center",
                    fontsize=9,
                    color="red",
                )
                body_color = (
                    page6_experiment_color if (page_num == 6 and page6_experiment_color) else "black"
                )
                fig.text(
                    0.1,
                    0.80,
                    f"Section {page_num}: Synthetic Technical Content",
                    fontsize=12,
                    color=body_color,
                )
                fig.text(
                    0.1,
                    0.70,
                    f"Page {page_num} provides synthetic kinematics, control derivations, and "
                    "quantitative ablation metrics for deterministic testing.",
                    fontsize=10,
                    color=body_color,
                )
                fig.text(0.5, 0.02, f"Conference Footer {page_num}", ha="center", fontsize=8, color="red")
            pdf.savefig(fig)
            fig.clear()
    return path


def _make_loaded_doc(
    source_path: Path,
    page_texts: list[str],
    *,
    page_count: int | None = None,
    status: ExtractionStatus = ExtractionStatus.NATIVE_OK,
) -> LoadedDocument:
    raw_text = "\n\n".join(page_texts)
    return LoadedDocument(
        doc_id=source_path.stem,
        title="Synthetic Document",
        source_path=source_path,
        raw_text=raw_text,
        page_count=len(page_texts) if page_count is None else page_count,
        extraction_status=status,
        extraction_error=None if status == ExtractionStatus.NATIVE_OK else "Synthetic failure",
        content_sha256="a" * 64,
        page_texts=page_texts,
    )


def test_truncate_to_stage1_content_pages_caps_long_pdf_and_drops_references(tmp_path: Path) -> None:
    filler = "Synthetic robotics content describing policy architecture and evaluation metrics. " * 3

    # 1) 9-page full PDF is capped deterministically to 5 content pages, preserving page_count=9.
    pages_9 = [f"Page {i} content. {filler}" for i in range(1, 9)] + [
        "References\n[1] Author A. Robot Learning, 2025."
    ]
    doc_9 = _make_loaded_doc(tmp_path / "full_paper.pdf", pages_9)
    trunc_9 = truncate_to_stage1_content_pages(doc_9, max_content_pages=5)

    assert len(trunc_9.page_texts) == 5
    assert trunc_9.page_count == 9
    assert trunc_9.content_sha256 == doc_9.content_sha256
    assert trunc_9.extraction_status == ExtractionStatus.NATIVE_OK
    assert trunc_9.extraction_error is None
    assert "Page 5 content." in trunc_9.raw_text
    assert "Page 6 content." not in trunc_9.raw_text
    assert "References" not in trunc_9.raw_text

    # 2) Early References page on Page 5 (even after a short running header) is dropped cleanly.
    pages_early_ref = [f"Page {i} content. {filler}" for i in range(1, 5)] + [
        "Running Header 5\nReferences\n[1] Author A. Manipulation, 2025.",
        "[2] Author B. Control, 2024.",
    ]
    doc_early = _make_loaded_doc(tmp_path / "early_ref.pdf", pages_early_ref)
    trunc_early = truncate_to_stage1_content_pages(doc_early, max_content_pages=5)

    assert len(trunc_early.page_texts) == 4
    assert trunc_early.page_count == 6
    assert trunc_early.extraction_status == ExtractionStatus.NATIVE_OK
    assert "References" not in trunc_early.raw_text
    assert "Author A" not in trunc_early.raw_text

    # 3) Mid-page References heading keeps text before the heading and stops.
    pages_mid_ref = [f"Page {i} content. {filler}" for i in range(1, 5)] + [
        f"Page 5 discussion and conclusion. {filler}\n\nBibliography\n[1] Author C. Planning, 2025.",
        "[2] Author D. Sensing, 2024.",
    ]
    doc_mid = _make_loaded_doc(tmp_path / "mid_ref.pdf", pages_mid_ref)
    trunc_mid = truncate_to_stage1_content_pages(doc_mid, max_content_pages=5)

    assert len(trunc_mid.page_texts) == 5
    assert "Page 5 discussion and conclusion." in trunc_mid.raw_text
    assert "Bibliography" not in trunc_mid.raw_text
    assert "Author C" not in trunc_mid.raw_text

    # 4) Non-PDF Markdown/TXT documents and guard conditions are returned untouched.
    md_doc = _make_loaded_doc(
        tmp_path / "peer.md",
        [f"# Synthetic Peer\n{filler}\n\nReferences\n[1] Kept for blind_document."],
        page_count=None,
    )
    assert truncate_to_stage1_content_pages(md_doc, max_content_pages=5) is md_doc
    assert truncate_to_stage1_content_pages(doc_9, max_content_pages=0) is doc_9

    failed_doc = _make_loaded_doc(
        tmp_path / "failed.pdf", pages_9, status=ExtractionStatus.EXTRACTION_FAILED
    )
    assert truncate_to_stage1_content_pages(failed_doc, max_content_pages=5) is failed_doc

    # Degenerate PDF starting with References on page 1 falls back to original doc.
    ref_first_doc = _make_loaded_doc(
        tmp_path / "ref_first.pdf",
        ["References\n[1] Only refs. " + filler],
    )
    assert truncate_to_stage1_content_pages(ref_first_doc, max_content_pages=5) is ref_first_doc

    # 5) End-to-end real PDF load + truncation roundtrip.
    real_pdf = _make_synthetic_paper_pdf(tmp_path / "real_7p.pdf", num_pages=7, ref_page_num=7)
    loaded_real = load_document(real_pdf)
    assert loaded_real.extraction_status == ExtractionStatus.NATIVE_OK
    assert loaded_real.page_count == 7
    trunc_real = truncate_to_stage1_content_pages(loaded_real, max_content_pages=5)
    assert len(trunc_real.page_texts) == 5
    assert trunc_real.page_count == 7
    assert "Section 5" in trunc_real.raw_text
    assert "Section 6" not in trunc_real.raw_text


def test_render_blind_contact_sheet_guards_and_missing_pdfium(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    md_path = tmp_path / "draft.md"
    md_path.write_text("# Draft\nSynthetic content.", encoding="utf-8")
    out_dir = tmp_path / "sheets"

    assert render_blind_contact_sheet(md_path, out_dir) is None
    assert not out_dir.exists()

    pdf_path = _make_multipage_pdf(tmp_path / "draft.pdf", num_pages=2)
    assert render_blind_contact_sheet(pdf_path, out_dir, max_content_pages=0) is None
    assert not out_dir.exists()

    with pytest.raises(ValueError, match="dpi"):
        render_blind_contact_sheet(pdf_path, out_dir, dpi=0)

    monkeypatch.setitem(sys.modules, "pypdfium2", None)
    assert render_blind_contact_sheet(md_path, out_dir) is None
    assert render_blind_contact_sheet(pdf_path, out_dir, max_content_pages=0) is None
    with pytest.raises(RuntimeError, match="pypdfium2"):
        render_blind_contact_sheet(pdf_path, out_dir)


def test_render_blind_contact_sheet_caches_labels_and_redacts_page1_header(
    tmp_path: Path,
) -> None:
    work_dir = tmp_path / "work_blind"
    work_dir.mkdir()
    pdf_path = _make_synthetic_paper_pdf(work_dir / "stage1_6p.pdf", num_pages=6, ref_page_num=6)
    out_dir = work_dir / "sheet_cache"
    sha12 = hashlib.sha256(pdf_path.read_bytes()).hexdigest()[:12]

    sheet1 = render_blind_contact_sheet(pdf_path, out_dir, label="Paper_01")
    assert sheet1 is not None
    assert sheet1.is_file() and sheet1.stat().st_size > 0
    assert sheet1.suffix == ".jpg"
    assert sha12 in sheet1.name and "Paper_01" in sheet1.name

    mtime_before = sheet1.stat().st_mtime_ns
    time.sleep(0.05)
    sheet1_cached = render_blind_contact_sheet(pdf_path, out_dir, label="Paper_01")
    assert sheet1_cached == sheet1
    assert sheet1_cached.stat().st_mtime_ns == mtime_before

    sheet2 = render_blind_contact_sheet(pdf_path, out_dir, label="Paper_02")
    assert sheet2 is not None and sheet2 != sheet1
    assert "Paper_02" in sheet2.name and sheet2.is_file()

    sheet_base = render_blind_contact_sheet(pdf_path, out_dir, label=None)
    assert sheet_base is not None and sheet_base not in {sheet1, sheet2}
    assert "base" in sheet_base.name

    with Image.open(sheet1) as img:
        img.load()
        assert img.format == "JPEG"
        assert img.size == (1924, 1706)

        # Tile 0 (Page 1) sits at (x=18, y=70) with size 620x802; top redacted strip >= 14% (112px).
        for sample_xy in ((18 + 310, 70 + 40), (18 + 160, 70 + 75), (18 + 470, 70 + 95)):
            px = img.getpixel(sample_xy)
            assert all(abs(a - b) <= 2 for a, b in zip(px, (232, 237, 241))), f"{sample_xy}: {px}"

        # Page 1 red title/authors/URL, bottom footer, and left arXiv watermark must all be redacted,
        # while the blue Abstract text below the header stays visible.
        tile0 = img.crop((18, 70, 18 + 620, 70 + 802))
        try:
            tile0_pixels = _rgb_triples(tile0)
            leaked_red = sum(1 for r, g, b in tile0_pixels if r > 180 and g < 80 and b < 80)
            preserved_blue = sum(1 for r, g, b in tile0_pixels if b > 150 and r < 80 and g < 80)
            assert leaked_red == 0
            assert preserved_blue > 50
        finally:
            tile0.close()

        # Page 2 (Tile 1 at x=652, y=70) masks top 5.5% header and bottom 4.5% footer.
        for sample_xy in ((652 + 310, 70 + 20), (652 + 310, 70 + 785)):
            px = img.getpixel(sample_xy)
            assert all(abs(a - b) <= 2 for a, b in zip(px, (232, 237, 241))), f"{sample_xy}: {px}"

    shutil.rmtree(work_dir)
    assert not work_dir.exists()


def test_render_blind_contact_sheet_symmetric_tile6_and_early_ref_exclusion(
    tmp_path: Path,
) -> None:
    work_dir = tmp_path / "work_sym"
    work_dir.mkdir()
    out_dir = work_dir / "sheets"

    # Compare a 5+1 Stage 1 PDF (Page 6 = References) vs a 9-page PDF (Page 6 = green Experiments).
    pdf_6p = _make_synthetic_paper_pdf(work_dir / "stage1_5plus1.pdf", num_pages=6, ref_page_num=6)
    pdf_9p = _make_synthetic_paper_pdf(
        work_dir / "full_9p.pdf", num_pages=9, ref_page_num=9, page6_experiment_color="green"
    )

    sheet_6p = render_blind_contact_sheet(pdf_6p, out_dir, label="Paper_01")
    sheet_9p = render_blind_contact_sheet(pdf_9p, out_dir, label="Paper_01")
    assert sheet_6p is not None and sheet_9p is not None

    # Tile 5 (6th slot, bottom-right: x=1286, y=886, size 620x802) must be identical neutral panel.
    tile5_box = (18 + 2 * (620 + 14), 52 + 18 + (802 + 14), 18 + 2 * (620 + 14) + 620, 52 + 18 + (802 + 14) + 802)
    with Image.open(sheet_6p) as im6, Image.open(sheet_9p) as im9:
        im6.load()
        im9.load()
        assert im6.size == im9.size == (1924, 1706)
        t5_6 = im6.crop(tile5_box)
        t5_9 = im9.crop(tile5_box)
        try:
            assert t5_6.tobytes() == t5_9.tobytes()
            t5_pixels = _rgb_triples(t5_6)
            assert sum(1 for r, g, b in t5_pixels if r > 170 and b > 170 and g < 80) == 0
            assert sum(1 for r, g, b in t5_pixels if g > 140 and r < 80 and b < 80) == 0
        finally:
            t5_6.close()
            t5_9.close()

    # Early References on Page 5 must never leak onto Tile 4 (bottom-middle: x=652, y=886).
    pdf_early_ref = _make_synthetic_paper_pdf(
        work_dir / "early_ref_6p.pdf", num_pages=6, ref_page_num=5
    )
    sheet_early = render_blind_contact_sheet(pdf_early_ref, out_dir, label="Paper_03")
    assert sheet_early is not None
    tile4_box = (18 + (620 + 14), 52 + 18 + (802 + 14), 18 + (620 + 14) + 620, 52 + 18 + (802 + 14) + 802)
    with Image.open(sheet_early) as im_early:
        im_early.load()
        t4 = im_early.crop(tile4_box)
        try:
            t4_pixels = _rgb_triples(t4)
            leaked_magenta = sum(1 for r, g, b in t4_pixels if r > 170 and b > 170 and g < 80)
            assert leaked_magenta == 0
            center_px = t4.getpixel((310, 400))
            assert all(abs(a - b) <= 2 for a, b in zip(center_px, (242, 245, 248)))
        finally:
            t4.close()

    shutil.rmtree(work_dir)
    assert not work_dir.exists()


def test_strip_peer_backmatter_preserves_late_experiments(tmp_path: Path) -> None:
    filler = "Synthetic dexterous manipulation method and control analysis. " * 4
    pages = [
        f"Page 1 Abstract and Introduction. {filler}",
        f"Page 2 Related Work. {filler}",
        f"Page 3 Method architecture Fig. 1. {filler}",
        f"Page 4 Method equations Eq. (1). {filler}",
        f"Page 5 Hardware design Fig. 2. {filler}",
        f"Page 6 IV. HARDWARE EVALUATION\nTable I shows 92% real-world success. {filler}",
        f"Page 7 Fig. 5 ablation plots and failure modes. {filler}",
        "Acknowledgements\nWe thank funding grants.\nReferences\n[1] Author A, 2025.",
        "Appendix A\nExtra supplementary proof tables and CAD drawings.",
    ]
    doc = _make_loaded_doc(tmp_path / "full_archival.pdf", pages)
    stripped = strip_peer_backmatter(doc)
    assert len(stripped.page_texts) == 7
    assert "Table I shows 92% real-world success." in stripped.raw_text
    assert "Acknowledgements" not in stripped.raw_text
    assert "Appendix A" not in stripped.raw_text
    assert stripped.page_count == 9


def test_select_representative_content_pages_keeps_late_experiments_and_skips_backmatter() -> None:
    pages = [
        "Abstract\nIntro teaser Fig. 1.",
        "II. Related Work prose only.",
        "III. Method\nFig. 2 architecture, Fig. 3 kinematics, Eq. (1), Eq. (2).",
        "III-B. Control\nTable I summary, Fig. 4 control loop.",
        "III-C. Implementation details text.",
        "IV. HARDWARE EVALUATION\nTable II benchmark results, Fig. 5 curves.",
        "IV-B. Real-World Ablations\nFig. 6 rollouts.",
        "V. Discussion and Limitations.",
        "Conclusion.\nAcknowledgements\nWe thank X.\nReferences\n[1] Ref.",
        "Appendix A\nExtra plots.",
    ]
    selected = select_representative_content_pages(pages, max_pages=5)
    assert len(selected) == 5
    assert selected[0] == 0
    assert 5 in selected and 6 in selected
    assert 8 not in selected and 9 not in selected
    assert selected == sorted(selected)

    short_pages = [f"Content page {i}" for i in range(1, 6)] + ["References\n[1] Ref."]
    assert select_representative_content_pages(short_pages, max_pages=5) == [0, 1, 2, 3, 4]
