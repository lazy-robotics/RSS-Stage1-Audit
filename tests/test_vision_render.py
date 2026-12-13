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

from rss_stage1_audit.ingestion.render import render_pdf_pages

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
