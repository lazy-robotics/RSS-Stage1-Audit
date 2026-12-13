"""Apache-2.0 PDF page rendering via pypdfium2 with content-addressed PNG caching."""

from __future__ import annotations

import hashlib
import os
import threading
from pathlib import Path
from types import ModuleType


def _import_pdfium() -> ModuleType:
    try:
        import pypdfium2 as pdfium
    except ImportError as exc:
        raise RuntimeError(
            "pypdfium2 is required to render PDF pages. Install it with: pip install pypdfium2 pillow"
        ) from exc
    try:
        import PIL.Image  # noqa: F401
    except ImportError as exc:
        raise RuntimeError(
            "Pillow is required to save rendered PDF pages. Install it with: pip install pillow"
        ) from exc
    return pdfium


def render_pdf_pages(
    source_path: str | Path,
    out_dir: str | Path,
    *,
    max_pages: int = 6,
    dpi: int = 150,
) -> list[Path]:
    """Render up to ``max_pages`` pages of a PDF to content-addressed PNG files.

    Non-PDF inputs and ``max_pages < 1`` return ``[]`` without importing ``pypdfium2``.
    Cached non-empty PNGs matching the PDF content hash, page index, and DPI are reused.
    """
    source = Path(source_path)
    if source.suffix.lower() != ".pdf" or max_pages < 1:
        return []
    if dpi < 1:
        raise ValueError("dpi must be positive")

    pdfium = _import_pdfium()
    data = source.read_bytes()
    sha12 = hashlib.sha256(data).hexdigest()[:12]
    target_dir = Path(out_dir)
    target_dir.mkdir(parents=True, exist_ok=True)

    rendered: list[Path] = []
    scale = dpi / 72.0
    pdf = pdfium.PdfDocument(data)
    try:
        page_count = min(len(pdf), max_pages)
        for idx in range(1, page_count + 1):
            out_path = target_dir / f"{sha12}_p{idx:02d}_d{dpi}.png"
            if out_path.is_file() and out_path.stat().st_size > 0:
                rendered.append(out_path)
                continue

            page = pdf[idx - 1]
            bitmap = None
            image = None
            tmp_path = target_dir / f".{out_path.name}.{os.getpid()}.{threading.get_ident()}.tmp"
            try:
                bitmap = page.render(scale=scale)
                image = bitmap.to_pil()
                with tmp_path.open("wb") as fp:
                    image.save(fp, format="PNG")
                tmp_path.replace(out_path)
            except BaseException:
                tmp_path.unlink(missing_ok=True)
                raise
            finally:
                if image is not None:
                    image.close()
                if bitmap is not None:
                    bitmap.close()
                page.close()
            rendered.append(out_path)
    finally:
        pdf.close()

    return rendered
