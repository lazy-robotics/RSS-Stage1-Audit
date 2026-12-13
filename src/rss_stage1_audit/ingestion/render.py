"""Apache-2.0 PDF page and blinded contact-sheet rendering via pypdfium2."""

from __future__ import annotations

import hashlib
import math
import os
import re
import threading
from pathlib import Path
from types import ModuleType
from typing import Literal

from .pdf import _find_references_heading, select_representative_content_pages

_REDACT_SLATE = (232, 237, 241)
_BANNER_BG = (16, 43, 64)
_BANNER_FG = (245, 248, 251)
_CANVAS_BG = (224, 230, 236)
_TILE_BORDER = (188, 198, 208)
_EMPTY_TILE_BG = (242, 245, 248)
_PANEL_SUBTEXT = (45, 62, 78)
_PANEL_RULE = (176, 188, 198)
_PAGE1_BODY_START = re.compile(
    r"(?i)^[\s#*_]*(?:"
    r"abstract\b|a\s*b\s*s\s*t\s*r\s*a\s*c\s*t\b|"
    r"fig\.(?:\s*\d|\s*$)|figure\s+\d|"
    r"(?:i|1)\.?\s+introduction\b"
    r")"
)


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


def _sanitize_label(label: str | None) -> str:
    if not label or not label.strip():
        return "base"
    raw = label.strip()
    cleaned = re.sub(r"[^A-Za-z0-9_-]+", "_", raw).strip("_")
    if not cleaned:
        digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:8]
        return f"label_{digest}"
    if cleaned != raw or len(cleaned) > 48:
        digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:6]
        return f"{cleaned[:40]}_{digest}"
    return cleaned


def _load_font(size: int, *, bold: bool = False):
    from PIL import ImageFont

    candidates = (
        ("DejaVuSans-Bold.ttf", "arialbd.ttf", "Helvetica.ttc")
        if bold
        else ("DejaVuSans.ttf", "arial.ttf", "Helvetica.ttc")
    )
    for name in candidates:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def _fit_font(
    draw, text: str, max_width: int, start_size: int, min_size: int = 10, *, bold: bool = False
):
    size = max(min_size, start_size)
    while size > min_size:
        font = _load_font(size, bold=bold)
        bbox = draw.textbbox((0, 0), text, font=font)
        if bbox[2] - bbox[0] <= max_width:
            return font
        size = max(min_size, size - 2)
    return _load_font(min_size, bold=bold)


def _detect_page1_header_cut(page, tp) -> float:
    """Compute Page 1 top-header redaction fraction, clamped cleanly to [0.14, 0.28]."""
    x0, y0, x1, y1 = page.get_bbox()
    page_w = x1 - x0
    page_h = y1 - y0
    if page_w <= 0 or page_h <= 0:
        return 0.22

    n_rects = tp.count_rects()
    if n_rects <= 0:
        return 0.22

    rects: list[tuple[float, float, float, str]] = []
    for idx in range(n_rects):
        left, bottom, right, top = tp.get_rect(idx)
        top_frac = (y1 - top) / page_h
        bot_frac = (y1 - bottom) / page_h
        right_frac = (right - x0) / page_w
        if top_frac > 0.34 or bot_frac <= 0.0:
            continue
        # Ignore vertical left-margin watermarks (covered separately by the 4.2% left strip).
        if right_frac <= 0.055:
            continue
        text = tp.get_text_bounded(left, bottom, right, top).strip()
        if not text:
            continue
        rects.append((max(0.0, top_frac), min(1.0, bot_frac), (left - x0) / page_w, text))

    if not rects:
        return 0.22

    body_start_frac: float | None = None
    for top_frac, _bot_frac, _left_frac, text in rects:
        if top_frac >= 0.11 and _PAGE1_BODY_START.match(text):
            if body_start_frac is None or top_frac < body_start_frac:
                body_start_frac = top_frac

    sorted_rects = sorted(rects, key=lambda item: (round(item[0] / 0.008), item[2]))
    for idx in range(len(sorted_rects) - 1):
        t1, _, l1, txt1 = sorted_rects[idx]
        t2, _, l2, txt2 = sorted_rects[idx + 1]
        if t1 >= 0.11 and abs(t1 - t2) <= 0.008 and 0.0 <= l2 - l1 <= 0.25:
            if _PAGE1_BODY_START.match(f"{txt1} {txt2}"):
                cand = min(t1, t2)
                if body_start_frac is None or cand < body_start_frac:
                    body_start_frac = cand

    if body_start_frac is not None:
        header_bots = [bot for top, bot, _l, _txt in rects if top < body_start_frac - 0.004]
        if header_bots:
            max_bot = max(header_bots)
            cut = min(max_bot + 0.012, body_start_frac - 0.004)
            cut = max(cut, max_bot + 0.004)
        else:
            cut = body_start_frac - 0.005
    else:
        cut = max(bot for _top, bot, _l, _txt in rects) + 0.012

    return min(0.28, max(0.14, cut))


_PAGE1_FOOTNOTE = re.compile(
    r"(?:equal contribution|correspondence|corresponding author|preprint|arxiv|github\.io|@[\w.-]+\.\w+)",
    re.I,
)


def _detect_page1_footnote_cut(page, tp) -> float:
    """Return Page 1 bottom redaction start fraction, masking email/affiliation footnotes cleanly."""
    _x0, y0, _x1, y1 = page.get_bbox()
    page_h = y1 - y0
    if page_h <= 0:
        return 0.945
    cut = 0.945
    n_rects = tp.count_rects()
    for idx in range(n_rects):
        left, bottom, right, top = tp.get_rect(idx)
        top_frac = (y1 - top) / page_h
        if top_frac < 0.84:
            continue
        txt = tp.get_text_bounded(left, bottom, right, top).strip()
        if txt and _PAGE1_FOOTNOTE.search(txt):
            cut = min(cut, max(0.84, top_frac - 0.008))
    return cut


def _redact_page_tile(
    tile, *, is_first_page: bool, page1_cut: float, page1_foot_cut: float = 0.945
) -> None:
    from PIL import ImageDraw

    tile_w, tile_h = tile.size
    draw = ImageDraw.Draw(tile)
    if is_first_page:
        draw.rectangle([0, 0, tile_w, int(tile_h * page1_cut)], fill=_REDACT_SLATE)
        draw.rectangle([0, int(tile_h * page1_foot_cut), tile_w, tile_h], fill=_REDACT_SLATE)
        draw.rectangle([0, 0, int(tile_w * 0.056), tile_h], fill=_REDACT_SLATE)
    else:
        draw.rectangle([0, 0, tile_w, int(tile_h * 0.055)], fill=_REDACT_SLATE)
        draw.rectangle([0, int(tile_h * 0.950), tile_w, tile_h], fill=_REDACT_SLATE)


def _draw_blind_info_panel(
    draw,
    x: int,
    y: int,
    tile_w: int,
    tile_h: int,
    *,
    panel_label: str,
    max_content_pages: int,
    dpi: int,
    page_selection: Literal["representative", "leading"] = "representative",
) -> None:
    draw.rectangle([x, y, x + tile_w - 1, y + tile_h - 1], fill=_REDACT_SLATE)
    accent_h = max(6, int(10 * dpi / 95))
    draw.rectangle([x, y, x + tile_w - 1, y + accent_h], fill=_BANNER_BG)

    inner_pad = max(16, int(36 * dpi / 95))
    max_text_w = max(40, tile_w - inner_pad * 2)
    title_font = _fit_font(
        draw, panel_label, max_text_w, start_size=max(16, int(34 * dpi / 95)), bold=True
    )
    if page_selection == "representative":
        sub_text = f"Stage 1 Symmetric View\n<= {max_content_pages} Key Pages\nHeaders & Page Nos. Redacted"
    else:
        sub_text = f"Stage 1 Symmetric View\n<= {max_content_pages} Content Pages\nHeaders & Refs Redacted"
    sub_lines = sub_text.splitlines()
    longest_line = max(sub_lines, key=len)
    sub_font = _fit_font(
        draw, longest_line, max_text_w, start_size=max(12, int(22 * dpi / 95)), bold=False
    )

    title_bbox = draw.textbbox((0, 0), panel_label, font=title_font)
    title_w = title_bbox[2] - title_bbox[0]
    title_h = title_bbox[3] - title_bbox[1]
    spacing = max(6, int(12 * dpi / 95))
    sub_bbox = draw.multiline_textbbox((0, 0), sub_text, font=sub_font, align="center", spacing=spacing)
    sub_w = sub_bbox[2] - sub_bbox[0]
    sub_h = sub_bbox[3] - sub_bbox[1]
    rule_gap = max(12, int(24 * dpi / 95))
    total_h = title_h + rule_gap * 2 + sub_h

    cx = x + tile_w // 2
    top_y = y + max(accent_h + 12, (tile_h - total_h) // 2)
    draw.text(
        (cx - title_w // 2 - title_bbox[0], top_y - title_bbox[1]),
        panel_label,
        fill=_BANNER_BG,
        font=title_font,
    )

    rule_y = top_y + title_h + rule_gap
    rule_half = min(max_text_w // 2, max(32, int(110 * dpi / 95)))
    draw.line([(cx - rule_half, rule_y), (cx + rule_half, rule_y)], fill=_PANEL_RULE, width=2)

    sub_y = rule_y + rule_gap
    draw.multiline_text(
        (cx - sub_w // 2 - sub_bbox[0], sub_y - sub_bbox[1]),
        sub_text,
        fill=_PANEL_SUBTEXT,
        font=sub_font,
        align="center",
        spacing=spacing,
    )


def render_blind_contact_sheet(
    source_path: str | Path,
    out_dir: str | Path,
    *,
    max_content_pages: int = 5,
    label: str | None = None,
    dpi: int = 95,
    page_selection: Literal["representative", "leading"] = "representative",
) -> Path | None:
    """Render a blinded symmetric Stage 1 contact sheet JPEG via pypdfium2 + Pillow.

    When ``page_selection == "representative"`` (default), selects up to ``max_content_pages``
    representative body pages (Page 1 teaser + richest method pages + main experiments pages,
    stopping before References/Appendix) so full archival papers retain their Experiments without
    length bias. When ``page_selection == "leading"``, renders only leading non-reference pages.
    """
    source = Path(source_path)
    if source.suffix.lower() != ".pdf" or max_content_pages < 1:
        return None
    if dpi < 1:
        raise ValueError("dpi must be positive")
    if page_selection not in ("representative", "leading"):
        raise ValueError(f"Unsupported page_selection: {page_selection}")

    pdfium = _import_pdfium()
    from PIL import Image, ImageDraw

    data = source.read_bytes()
    sha12 = hashlib.sha256(data).hexdigest()[:12]
    clean_label = label.strip() if label and label.strip() else None
    safe_label = _sanitize_label(clean_label)
    sel_tag = "rep" if page_selection == "representative" else "lead"

    target_dir = Path(out_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    out_path = target_dir / f"{sha12}_sheet_{sel_tag}_p{max_content_pages}_d{dpi}_{safe_label}.jpg"
    if out_path.is_file() and out_path.stat().st_size > 0:
        return out_path

    tile_w = max(1, int(620 * dpi / 95))
    tile_h = max(1, int(802 * dpi / 95))
    banner_h = max(32, int(52 * dpi / 95))
    pad = max(8, int(18 * dpi / 95))
    gap = max(6, int(14 * dpi / 95))
    if max_content_pages == 5:
        cols, rows = 3, 2
    else:
        cols = min(3, max_content_pages)
        rows = math.ceil(max_content_pages / cols)
    total_slots = cols * rows
    show_info_panel = total_slots > max_content_pages

    scale = dpi / 72.0
    tiles: list[Image.Image] = []
    pdf = pdfium.PdfDocument(data)
    try:
        total_pages = len(pdf)
        if total_pages == 0:
            return None

        if page_selection == "representative":
            page_texts: list[str] = []
            for idx in range(total_pages):
                page = pdf[idx]
                tp = None
                try:
                    tp = page.get_textpage()
                    page_texts.append(tp.get_text_range())
                finally:
                    if tp is not None:
                        tp.close()
                    page.close()
            selected_indices = select_representative_content_pages(
                page_texts, max_pages=max_content_pages
            )
        else:
            selected_indices = []
            for idx in range(min(total_pages, max_content_pages)):
                page = pdf[idx]
                tp = None
                stop_after = False
                try:
                    tp = page.get_textpage()
                    ref_hit = _find_references_heading(tp.get_text_range())
                    if ref_hit is not None:
                        _, starts_with_refs = ref_hit
                        if starts_with_refs and idx > 0:
                            break
                        stop_after = True
                    selected_indices.append(idx)
                finally:
                    if tp is not None:
                        tp.close()
                    page.close()
                if stop_after:
                    break

        for idx in selected_indices:
            page = pdf[idx]
            tp = None
            bitmap = None
            raw_img = None
            rgb_img = None
            try:
                if idx == 0:
                    tp = page.get_textpage()
                    page1_cut = _detect_page1_header_cut(page, tp)
                    page1_foot_cut = _detect_page1_footnote_cut(page, tp)
                else:
                    page1_cut = 0.0
                    page1_foot_cut = 0.945
                bitmap = page.render(scale=scale)
                raw_img = bitmap.to_pil()
                rgb_img = raw_img.convert("RGB")
                tile = rgb_img.resize((tile_w, tile_h), Image.Resampling.LANCZOS)
                _redact_page_tile(
                    tile, is_first_page=(idx == 0), page1_cut=page1_cut, page1_foot_cut=page1_foot_cut
                )
                tiles.append(tile)
            finally:
                if rgb_img is not None and rgb_img is not raw_img:
                    rgb_img.close()
                if raw_img is not None:
                    raw_img.close()
                if bitmap is not None:
                    bitmap.close()
                if tp is not None:
                    tp.close()
                page.close()
    except BaseException:
        for tile in tiles:
            tile.close()
        raise
    finally:
        pdf.close()

    if not tiles:
        return None

    canvas_w = pad * 2 + cols * tile_w + (cols - 1) * gap
    canvas_h = banner_h + pad * 2 + rows * tile_h + (rows - 1) * gap
    canvas = Image.new("RGB", (canvas_w, canvas_h), _CANVAS_BG)
    tmp_path = target_dir / f".{out_path.name}.{os.getpid()}.{threading.get_ident()}.tmp"
    try:
        draw = ImageDraw.Draw(canvas)
        draw.rectangle([0, 0, canvas_w - 1, banner_h - 1], fill=_BANNER_BG)
        kind_txt = "Key Pages" if page_selection == "representative" else "Content Pages"
        banner_text = (
            f"{clean_label}  |  Blinded Stage 1 Contact Sheet (<= {max_content_pages} {kind_txt})"
            if clean_label
            else f"Blinded Stage 1 Contact Sheet (<= {max_content_pages} {kind_txt})"
        )
        banner_font = _fit_font(
            draw,
            banner_text,
            max_width=max(40, canvas_w - pad * 2),
            start_size=max(12, int(22 * dpi / 95)),
            bold=True,
        )
        b_box = draw.textbbox((0, 0), banner_text, font=banner_font)
        b_h = b_box[3] - b_box[1]
        draw.text(
            (pad - b_box[0], (banner_h - b_h) // 2 - b_box[1]),
            banner_text,
            fill=_BANNER_FG,
            font=banner_font,
        )

        panel_label = clean_label or "Blinded Paper"
        for slot_idx in range(total_slots):
            row, col = divmod(slot_idx, cols)
            x = pad + col * (tile_w + gap)
            y = banner_h + pad + row * (tile_h + gap)
            draw.rectangle([x - 1, y - 1, x + tile_w, y + tile_h], outline=_TILE_BORDER)
            if show_info_panel and slot_idx == total_slots - 1:
                _draw_blind_info_panel(
                    draw,
                    x,
                    y,
                    tile_w,
                    tile_h,
                    panel_label=panel_label,
                    max_content_pages=max_content_pages,
                    dpi=dpi,
                    page_selection=page_selection,
                )
            elif slot_idx < len(tiles):
                canvas.paste(tiles[slot_idx], (x, y))
            else:
                draw.rectangle([x, y, x + tile_w - 1, y + tile_h - 1], fill=_EMPTY_TILE_BG)

        with tmp_path.open("wb") as fp:
            canvas.save(fp, format="JPEG", quality=84, optimize=True)
        tmp_path.replace(out_path)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise
    finally:
        for tile in tiles:
            tile.close()
        canvas.close()

    return out_path
