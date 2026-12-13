"""Paginated, vector Stage 1 briefing. All layout coordinates are PDF points."""

import math
import re
from collections import Counter
from functools import lru_cache
from pathlib import Path

import matplotlib as mpl
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.figure import Figure
from matplotlib.font_manager import FontProperties, fontManager
from matplotlib.patches import Ellipse, Polygon, Rectangle
from matplotlib.textpath import TextToPath

from ..review.verdict import resolve_stage1_verdict
from ..schema import AxisVoteSummary, ComparisonSummary, ListwiseSummary, PanelSummary, Stage1Review
from ._labels import Labels

_INK, _MUTED, _TEAL, _LIGHT = "#102B40", "#465F71", "#007568", "#EDF4F5"
_CARD_BG = "#F5F9FA"
_COLORS = (_TEAL, "#C45943", "#4478AA", "#E4AF44", "#B9C8D1")
_SCORE_COLORS = {4: _TEAL, 3: "#4478AA", 2: "#E4AF44", 1: "#C45943"}
_VERDICT_STYLES = {
    "STRONG_PASS": ("#E2F2F0", "#007568"),
    "PASS": ("#E8F0FE", "#2563EB"),
    "BORDERLINE": ("#FDF3E7", "#C87018"),
    "REJECT": ("#FBEAE6", "#C45943"),
    "UNSCORED": ("#EDF4F5", "#465F71"),
}
_W, _H, _LEFT, _WIDTH = 595, 842, 38, 519
_MEASURE = TextToPath()


def _has_multi_sample_panel(panel: PanelSummary | None) -> bool:
    if panel is None:
        return False
    votes = (
        panel.advocate_hypothesis, panel.advocate_feasibility,
        panel.skeptic_hypothesis, panel.skeptic_feasibility,
        panel.chair_hypothesis, panel.chair_feasibility,
    )
    return (
        panel.runs_per_model > 1
        or len(panel.panel_models) > 1
        or any(len(v.scores) > 1 for v in votes)
    )


def _view_label(t: Labels, view: str) -> str:
    return t("全文压力测试", "Full paper stress test") if view == "full" else t("摘录证据", "Extractive evidence")


def _sampling_label(t: Labels, panel: PanelSummary) -> str:
    n_models = len(panel.panel_models)
    if t.zh:
        return f"{n_models} 个模型 × {panel.runs_per_model} 轮" if n_models else f"{panel.runs_per_model} 轮"
    runs_txt = f"{panel.runs_per_model} {'run' if panel.runs_per_model == 1 else 'runs'}"
    if not n_models:
        return runs_txt
    return f"{n_models} {'model' if n_models == 1 else 'models'} × {runs_txt}"


def _font(needs_cjk: bool) -> str:
    if not needs_cjk:
        return "DejaVu Sans"
    available = {f.name for f in fontManager.ttflist}
    for name in ("Microsoft YaHei", "SimHei", "Noto Sans CJK SC", "Noto Sans SC",
                 "Source Han Sans SC", "PingFang SC", "WenQuanYi Zen Hei", "SimSun"):
        if name in available:
            return name
    raise RuntimeError("Chinese text requires an installed CJK font such as Microsoft YaHei or Noto Sans SC")


_GLYPH_MAP = str.maketrans({
    "ᵀ": "^T", "⁺": "+", "⁻": "-",
    "⁰": "^0", "¹": "^1", "²": "^2", "³": "^3", "⁴": "^4",
    "⁵": "^5", "⁶": "^6", "⁷": "^7", "⁸": "^8", "⁹": "^9",
    "₀": "_0", "₁": "_1", "₂": "_2", "₃": "_3", "₄": "_4",
    "₅": "_5", "₆": "_6", "₇": "_7", "₈": "_8", "₉": "_9",
    "ₐ": "_a", "ₑ": "_e", "ₒ": "_o", "ₓ": "_x",
    "ₕ": "_h", "ₖ": "_k", "ₗ": "_l", "ₘ": "_m",
    "ₙ": "_n", "ₚ": "_p", "ₛ": "_s", "ₜ": "_t",
    "⟨": "<", "⟩": ">",
})


def _safe(text: str) -> str:
    return text.translate(_GLYPH_MAP)


def _signed(value: float) -> str:
    cleaned = 0.0 if abs(value) < 5e-3 else value
    return f"{cleaned:+.2f}"


@lru_cache(maxsize=4096)
def _width(word: str, font: str, size: float, bold: bool) -> float:
    prop = FontProperties(family=font, size=size, weight="bold" if bold else "normal")
    return _MEASURE.get_text_width_height_descent(_safe(word), prop, ismath=False)[0]


class _Book:
    def __init__(self, pdf: PdfPages, font: str, labels: Labels):
        self.pdf, self.font, self.t = pdf, font, labels
        self.number = 0

    def rect(self, x: float, y: float, w: float, h: float, color: str) -> None:
        self.fig.add_artist(Rectangle((x/_W, 1-(y+h)/_H), w/_W, h/_H,
                                      transform=self.fig.transFigure, color=color, linewidth=0))

    def text(self, x: float, y: float, value: str, size: float = 10,
             color: str = _INK, bold: bool = False, ha: str = "left") -> None:
        self.fig.text(x/_W, 1-y/_H, _safe(value), fontsize=size, family=self.font, color=color,
                      weight="bold" if bold else "normal", va="top", ha=ha, parse_math=False)

    def dot(self, cx: float, cy: float, radius: float, color: str,
            edge: str = "white", lw: float = 0.8) -> None:
        self.fig.add_artist(Ellipse(
            (cx / _W, 1 - cy / _H), 2 * radius / _W, 2 * radius / _H,
            transform=self.fig.transFigure, facecolor=color, edgecolor=edge, linewidth=lw, zorder=4,
        ))

    def diamond(self, cx: float, cy: float, rx: float, ry: float, color: str,
                edge: str = "white", lw: float = 0.9) -> None:
        pts = [
            (cx / _W, 1 - (cy - ry) / _H),
            ((cx + rx) / _W, 1 - cy / _H),
            (cx / _W, 1 - (cy + ry) / _H),
            ((cx - rx) / _W, 1 - cy / _H),
        ]
        self.fig.add_artist(Polygon(
            pts, closed=True, transform=self.fig.transFigure,
            facecolor=color, edgecolor=edge, linewidth=lw, zorder=5,
        ))

    def _fit(self, text: str, max_w: float, size: float, bold: bool = False) -> str:
        if _width(text, self.font, size, bold) <= max_w:
            return text
        ellipsis = "…"
        lo, hi = 0, len(text)
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if _width(text[:mid] + ellipsis, self.font, size, bold) <= max_w:
                lo = mid
            else:
                hi = mid - 1
        return text[:lo].rstrip() + ellipsis

    def page(self, title: str) -> None:
        if self.number:
            self.pdf.savefig(self.fig)
        self.number += 1
        self.title = title
        self.fig = Figure(figsize=(_W/72, _H/72), facecolor="white")
        self.rect(0, 0, _W, 6, _TEAL)
        self.text(_LEFT, 27, "RSS-STAGE1-AUDIT     /     RSS 2027     /     STAGE 1", 9, _TEAL, True)
        self.text(_LEFT, 49, title, 21, _INK, True)
        self.rect(_LEFT, 798, _WIDTH, 1, "#CFDDE1")
        self.text(_LEFT, 808, self.t("作者自查报告", "Author diagnostic"), 9, _MUTED)
        self.text(532, 808, f"{self.number:02}", 9, _MUTED, True)
        self.y = 88.0

    def space(self, height: float) -> None:
        if self.y + height > 782:
            self.page(self.title)

    def wrap(self, text: str, width: float, size: float, bold: bool) -> list[str]:
        line, length, lines = "", 0.0, []
        for token in re.findall(r"[!-~]+|\s+|[^\x00-\x7f]", " ".join(text.split())):
            pieces = [token] if _width(token, self.font, size, bold) <= width else list(token)
            for part in pieces:
                n = _width(part, self.font, size, bold)
                if line and length + n > width:
                    lines.append(line.rstrip())
                    line, length = "", 0.0
                if line or not part.isspace():
                    line += part
                    length += n
        return lines + [line]

    def paragraph(self, text: str, size: float = 10, color: str = _INK, bold: bool = False,
                  label: str = "") -> None:
        indent = 146 if label else 0
        lines = self.wrap(text, _WIDTH - indent - 4, size, bold)
        step = size * 1.52
        self.space(min(len(lines), 3) * step)
        if label:
            self.text(_LEFT, self.y, label, 9, _MUTED, True)
        for line in lines:
            self.space(step)
            self.text(_LEFT + indent, self.y, line, size, color, bold)
            self.y += step
        self.y += 5

    def heading(self, text: str) -> None:
        self.space(54)
        self.y += 7
        self.paragraph(text, 12, _TEAL, True)

    def panel_votes(self, panel: PanelSummary) -> None:
        t = self.t
        self.space(220)
        self.heading(t("多样本评审投票分布", "Multi-sample panel vote distribution"))
        meta = _sampling_label(t, panel)
        if panel.panel_models:
            meta += "  ·  " + ", ".join(panel.panel_models)
        legend_label = t("分档：", "Score:")
        legend_items = [(str(sc), _SCORE_COLORS[sc]) for sc in (4, 3, 2, 1)]
        legend_w = (
            _width(legend_label, self.font, 8.5, False) + 6
            + sum(10 + _width(lbl, self.font, 8.5, False) + 10 for lbl, _ in legend_items) - 10
        )
        lx = _LEFT + _WIDTH - legend_w
        self.text(_LEFT, self.y, self._fit(meta, max(80.0, lx - _LEFT - 14), 8.5), 8.5, _MUTED)
        self.text(lx, self.y, legend_label, 8.5, _MUTED)
        lx += _width(legend_label, self.font, 8.5, False) + 6
        for lbl, color in legend_items:
            self.rect(lx, self.y + 1.5, 7, 7, color)
            self.text(lx + 10, self.y, lbl, 8.5, _MUTED)
            lx += 10 + _width(lbl, self.font, 8.5, False) + 10
        self.y += 18

        card_y, card_h, card_w = self.y, 156.0, 253.0
        axis_cards: tuple[tuple[float, str, tuple[tuple[str, AxisVoteSummary], ...]], ...] = (
            (_LEFT, t.axes[0], (
                (t("支持方", "Advocate"), panel.advocate_hypothesis),
                (t("质疑方", "Skeptic"), panel.skeptic_hypothesis),
                (t("领域主席", "Area Chair"), panel.chair_hypothesis),
            )),
            (304.0, t.axes[1], (
                (t("支持方", "Advocate"), panel.advocate_feasibility),
                (t("质疑方", "Skeptic"), panel.skeptic_feasibility),
                (t("领域主席", "Area Chair"), panel.chair_feasibility),
            )),
        )
        for x, axis_name, role_rows in axis_cards:
            self.rect(x, card_y, card_w, card_h, _CARD_BG)
            self.rect(x, card_y, card_w, 2.5, _TEAL)
            self.text(x + 11, card_y + 9, axis_name, 9.5, _INK, True)
            bar_x, bar_w, bar_h = x + 11, card_w - 22, 10.0
            for idx, (role_label, vote) in enumerate(role_rows):
                ry = card_y + 29 + idx * 41
                self.text(x + 11, ry, role_label, 8.5, _INK, True)
                if vote.scores:
                    med = f"{vote.median:.1f}" if vote.median is not None else "N/A"
                    avg = f"{vote.mean:.2f}" if vote.mean is not None else "N/A"
                    agr = f"{vote.agreement_ratio:.0%}" if vote.agreement_ratio is not None else "N/A"
                    stat = f"{t('中位', 'Med')} {med} · {t('均', 'Avg')} {avg} · {agr}"
                else:
                    stat = t("无评分", "No scores")
                self.text(x + card_w - 11, ry, stat, 7.8, _MUTED, ha="right")
                self.rect(bar_x, ry + 12.5, bar_w, bar_h, "#DCE6EA")
                if vote.scores:
                    counts = Counter(vote.scores)
                    total = len(vote.scores)
                    active = [(sc, counts[sc]) for sc in (4, 3, 2, 1) if counts.get(sc, 0)]
                    cx = bar_x
                    for seg_idx, (sc, cnt) in enumerate(active):
                        seg_w = bar_w * cnt / total
                        draw_w = max(1.0, seg_w - (0.8 if seg_idx < len(active) - 1 else 0.0))
                        self.rect(cx, ry + 12.5, draw_w, bar_h, _SCORE_COLORS[sc])
                        if seg_w >= 22:
                            self.text(cx + draw_w / 2, ry + 13.7, f"{sc}×{cnt}", 7.0,
                                      "white", True, ha="center")
                        cx += seg_w
                votes_str = (
                    f"{t('投票', 'Votes')}: {vote.scores}" if vote.scores
                    else f"{t('投票', 'Votes')}: {t('无', 'None')}"
                )
                self.text(bar_x, ry + 25.5, self._fit(votes_str, bar_w, 7.5), 7.5, _MUTED)
        self.y = card_y + card_h + 10

    def listwise(self, lw: ListwiseSummary) -> None:
        t = self.t
        self.space(244)
        self.heading(t("同赛道双轴多轮排序", "Same-track dual-axis listwise ranking"))
        lbl_mean = t("平均位次", "Mean rank")
        lbl_perm = t("单轮位次", "Perm rank")
        lbl_topq = t("前25%区间", "Top quartile")
        legend_w = (
            12 + _width(lbl_mean, self.font, 8.0, False) + 12
            + 10 + _width(lbl_perm, self.font, 8.0, False) + 12
            + 12 + _width(lbl_topq, self.font, 8.0, False)
        )
        lx = _LEFT + _WIDTH - legend_w
        meta = f"{_view_label(t, lw.view)}  ·  {lw.cohort_tier}  ·  n = {lw.n_papers}"
        self.text(_LEFT, self.y, self._fit(meta, max(80.0, lx - _LEFT - 14), 8.5), 8.5, _MUTED)
        self.diamond(lx + 4, self.y + 4.5, 3.6, 4.0, _TEAL, edge="white", lw=0.6)
        self.text(lx + 12, self.y, lbl_mean, 8.0, _MUTED)
        lx += 12 + _width(lbl_mean, self.font, 8.0, False) + 12
        self.dot(lx + 3.5, self.y + 4.5, 2.8, "#4478AA", edge="white", lw=0.6)
        self.text(lx + 10, self.y, lbl_perm, 8.0, _MUTED)
        lx += 10 + _width(lbl_perm, self.font, 8.0, False) + 12
        self.rect(lx, self.y + 1.5, 9, 7, "#CBE8E2")
        self.text(lx + 12, self.y, lbl_topq, 8.0, _MUTED)
        self.y += 18

        n = max(1, lw.n_papers)
        denom = max(1, n - 1)
        track_x0, track_x1 = _LEFT + 22.0, _LEFT + _WIDTH - 22.0
        track_w = track_x1 - track_x0
        card_h = 86.0
        top_q = max(1, math.ceil(n / 4))
        tick_step = 1 if n <= 16 else max(2, math.ceil(n / 12))

        def rx(rank_val: float) -> float:
            return track_x0 + (rank_val - 1.0) / denom * track_w if n > 1 else track_x0 + track_w / 2

        for axis_name, ax in zip(t.axes, (lw.hypothesis, lw.feasibility)):
            cy = self.y
            self.rect(_LEFT, cy, _WIDTH, card_h, _CARD_BG)
            self.rect(_LEFT, cy, 3, card_h, _TEAL)
            self.text(_LEFT + 12, cy + 8, axis_name, 9.5, _INK, True)
            pl_str = ""
            if ax.valid_permutations > 0 and ax.mean_rank is not None:
                std_s = f" ± {ax.rank_std:.2f}" if ax.rank_std is not None else ""
                tq_s = f"{ax.top_quartile_rate:.1%}" if ax.top_quartile_rate is not None else "N/A"
                tau_s = f"{ax.mean_kendall_tau:.2f}" if ax.mean_kendall_tau is not None else "N/A"
                stat_str = (
                    f"{t('平均位次', 'Mean')} {ax.mean_rank:.2f}{std_s} / {lw.n_papers}  ·  "
                    f"{t('前25%', 'Top-quartile')} {tq_s}  ·  Kendall τ = {tau_s}"
                )
                perm_str = (
                    f"{t('逐轮位次：', 'Permutation ranks: ')}{ax.candidate_ranks}  "
                    f"({t('有效', 'valid')} {ax.valid_permutations}/{ax.permutations})"
                )
                pl_parts: list[str] = []
                if ax.rank_percentile is not None:
                    pl_parts.append(f"{t('同赛道百分位', 'Peer pct')} {ax.rank_percentile:.1%}")
                if ax.pl_margin is not None:
                    pl_txt = f"Δ_PL {_signed(ax.pl_margin)}"
                    if ax.pl_margin_ci90 is not None:
                        lo, hi = ax.pl_margin_ci90
                        pl_txt += f" [{_signed(lo)}, {_signed(hi)}] (90% CI)"
                    pl_parts.append(pl_txt)
                elif ax.pl_margin_ci90 is not None:
                    lo, hi = ax.pl_margin_ci90
                    pl_parts.append(f"Δ_PL 90% CI [{_signed(lo)}, {_signed(hi)}]")
                pl_str = "  ·  ".join(pl_parts)
            else:
                stat_str = f"{t('有效轮次', 'Valid permutations')} 0 / {ax.permutations}"
                perm_str = t("无有效排序结果", "No valid ranking permutations")
            max_stat_w = max(120.0, _WIDTH - 24 - _width(axis_name, self.font, 9.5, True) - 12)
            self.text(_LEFT + _WIDTH - 12, cy + 8, self._fit(stat_str, max_stat_w, 8.5), 8.5, _INK, ha="right")
            if pl_str:
                fitted_pl = self._fit(pl_str, 290.0, 8.0)
                pl_w = _width(fitted_pl, self.font, 8.0, False)
                max_perm_w = max(80.0, _WIDTH - 24 - pl_w - 12)
                self.text(_LEFT + 12, cy + 22.5, self._fit(perm_str, max_perm_w, 8.0), 8.0, _MUTED)
                self.text(_LEFT + _WIDTH - 12, cy + 22.5, fitted_pl, 8.0, _TEAL, ha="right")
            else:
                self.text(_LEFT + 12, cy + 22.5, self._fit(perm_str, _WIDTH - 24, 8.0), 8.0, _MUTED)

            track_y = cy + 57.0
            q_right = max(track_x0 + 14.0, min(track_x1 + 6.0, rx(top_q) + 6.0))
            self.rect(track_x0 - 6.0, track_y - 9.0, q_right - (track_x0 - 6.0), 18.0, "#D6ECE7")
            self.rect(track_x0, track_y - 1.0, track_w, 2.0, "#B7CBD3")
            for r in range(1, n + 1):
                tx = rx(r)
                self.rect(tx - 0.5, track_y - 4.0, 1.0, 8.0, "#8FA6B2")
                if r == 1 or r == n or (r - 1) % tick_step == 0:
                    lbl = f"#{r}" if r in (1, n) else str(r)
                    self.text(tx, track_y + 11.0, lbl, 7.5, _MUTED, ha="center")

            if ax.valid_permutations > 0 and ax.mean_rank is not None:
                if ax.rank_std is not None and ax.rank_std > 0 and n > 1:
                    lo = rx(max(1.0, ax.mean_rank - ax.rank_std))
                    hi = rx(min(float(n), ax.mean_rank + ax.rank_std))
                    if hi > lo:
                        self.rect(lo, track_y - 1.5, hi - lo, 3.0, _TEAL)
                by_rank = Counter(ax.candidate_ranks)
                seen: dict[int, int] = {}
                for r in ax.candidate_ranks:
                    k = by_rank[r]
                    pos = seen.get(r, 0)
                    seen[r] = pos + 1
                    step = min(5.5, 11.0 / max(1, k - 1)) if k > 1 else 0.0
                    dy = (pos - (k - 1) / 2.0) * step
                    self.dot(rx(max(1, min(n, r))), track_y + dy, 2.8, "#4478AA", edge="white", lw=0.7)
                mx = rx(max(1.0, min(float(n), ax.mean_rank)))
                self.diamond(mx, track_y, 5.0, 5.5, _TEAL, edge="white", lw=0.9)
                lbl_x = max(track_x0 + 12.0, min(track_x1 - 12.0, mx))
                self.text(lbl_x, track_y - 19.0, f"{ax.mean_rank:.2f}", 7.8, _TEAL, True, ha="center")
            else:
                self.text(track_x0 + track_w / 2, track_y - 18.0,
                          t("无有效排序", "No valid ranking"), 8.0, _MUTED, ha="center")
            self.y += card_h + 10

    def comparison(self, review: Stage1Review, summary: ComparisonSummary) -> None:
        t = self.t
        self.space(126)
        anchor_suffix = (
            f"  ·  {t('Stage C 锚点数', 'Stage C anchors')}: {len(summary.selected_anchors)}"
            if summary.selected_anchors else ""
        )
        self.heading(f"{t.cohort(review, summary)}  /  {t.view(summary)}  ·  n = {summary.k_peers}{anchor_suffix}")
        names = t("胜/负/平/不稳定或不足/不可比", "Win/Loss/Tie/Unstable or insufficient/Incomparable")
        x = _LEFT
        for name, color in zip(names.split("/"), _COLORS):
            self.rect(x, self.y+2, 7, 7, color)
            self.text(x+10, self.y, name, 9, _MUTED)
            x += 22 + _width(name, self.font, 9, False)
        self.text(435, self.y, f"{t('换序翻转率', 'Swap-flip')}  {summary.swap_flip_rate:.1%}", 9, _MUTED)
        self.y += 19
        for name, stats in zip(t.axes, (summary.hypothesis_stats, summary.feasibility_stats)):
            counts = [stats.wins, stats.losses, stats.ties, stats.unstable_or_insufficient, stats.incomparable]
            self.text(_LEFT, self.y, name, 10, _INK, True)
            self.text(226, self.y, "  /  ".join(map(str, counts)), 10)
            self.text(435, self.y, f"{t('覆盖率', 'Coverage')}  {stats.coverage:.1%}", 9, _MUTED)
            x = _LEFT
            for count, color in zip(counts, _COLORS):
                width = _WIDTH * count / max(1, sum(counts))
                if width:
                    self.rect(x, self.y+15, width, 8, color)
                    x += width
            self.y += 31

    def overview(self, review: Stage1Review) -> None:
        t = self.t
        self.page(t("假设与结论", "Hypothesis and conclusion"))
        self.paragraph(review.candidate_title, 14, _INK, True)
        self.paragraph(t.disclaimer, 9, _MUTED)
        self.paragraph(f"{t('贡献赛道', 'Contribution track')}  /  {review.contribution_profile.primary_type}", 10, _TEAL)
        self.space(102)
        card_h = 88.0
        for x, name, axis in zip((_LEFT, 211), t.axes, (review.value_of_hypothesis, review.feasibility_of_conclusion)):
            self.rect(x, self.y, 165, card_h, _LIGHT)
            self.rect(x, self.y, 165, 2.5, _TEAL)
            self.text(x + 11, self.y + 11, f"{name}  [1-4]", 10, _INK, True)
            if axis.score is not None:
                self.text(x + 11, self.y + 31, f"{axis.score}/4", 20, _TEAL, True)
                self.text(x + 11, self.y + 62, self._fit(axis.label, 143, 9.5), 9.5, _MUTED)
            else:
                self.text(x + 11, self.y + 38, axis.status, 11, _MUTED)
        verdict = resolve_stage1_verdict(review)
        v_bg, v_fg = _VERDICT_STYLES.get(verdict.tier, ("#EDF4F5", _MUTED))
        vx, vw = 384.0, 173.0
        self.rect(vx, self.y, vw, card_h, v_bg)
        self.rect(vx, self.y, vw, 3.0, v_fg)
        self.text(vx + 11, self.y + 11, t("Stage 1 综合评价", "Stage 1 Verdict"), 10, _INK, True)
        v_main = verdict.label_zh if t.zh else verdict.label_en
        v_sub = verdict.label_en if t.zh else ""
        self.text(vx + 11, self.y + 30, v_main, 17.5, v_fg, True)
        if v_sub:
            sub_x = vx + 11 + _width(v_main, self.font, 17.5, True) + 7
            if sub_x + _width(v_sub, self.font, 8.2, True) <= vx + vw - 10:
                self.text(sub_x, self.y + 37, v_sub, 8.2, _MUTED, True)
        summary_text = verdict.summary_zh if t.zh else verdict.summary_en
        all_lines = self.wrap(summary_text, vw - 22, 7.3, False)
        if len(all_lines) > 2:
            shown = [all_lines[0], self._fit(" ".join(all_lines[1:]), vw - 22, 7.3)]
        else:
            shown = all_lines
        for idx_line, line_txt in enumerate(shown):
            self.text(vx + 11, self.y + 56 + idx_line * 11.2, line_txt, 7.3, _MUTED)
        self.y += card_h + 12
        if _has_multi_sample_panel(review.panel_summary):
            assert review.panel_summary is not None
            self.panel_votes(review.panel_summary)
        card = review.hypothesis_card
        self.heading(t("核心假设", "Core hypothesis"))
        self.paragraph(card.core_hypothesis, 11)
        self.paragraph(card.falsification_criterion, label=t("否证标准", "Falsification criterion"))
        self.paragraph(card.negative_result_value, label=t("负结果价值", "Negative-result value"))
        self.paragraph(card.adoption_potential_summary, label=t("推广潜力", "Adoption potential"))
        if review.listwise is not None:
            self.listwise(review.listwise)
        for summary in (review.comparison, review.stress_test_comparison):
            if summary:
                self.comparison(review, summary)

        self.heading(t("角色分歧", "Role disagreements"))
        for note in review.model_disagreements or [t("无", "None")]:
            self.paragraph(note)
        self.heading(t("主要科学风险", "Top scientific risks"))
        if not review.scientific_risks:
            self.paragraph(t("未列出风险", "No risks listed"))
        for risk in review.scientific_risks[:6]:
            level = {"high": t("高", "High"), "medium": t("中", "Medium"), "low": t("低", "Low")}[risk.severity]
            scope = (t("Stage 1 硬伤", "Stage 1 blocker") if risk.stage == "stage1_blocking"
                     else t("Stage 2 常规", "Stage 2 routine"))
            self.space(42)
            self.paragraph(f"[{scope}]  {level}  /  {risk.title}", 10, _INK, True)
            self.paragraph(risk.detail, 10, _MUTED)
        if review.deterministic_checks:
            self.heading(t("算术核查", "Arithmetic checks"))
            for flag in review.deterministic_checks:
                self.paragraph(flag)
        for warning in [review.audit.page_budget_warning, *review.audit.warnings]:
            if warning:
                self.paragraph(warning, 9, "#994329")

    def charter(self, review: Stage1Review) -> None:
        t = self.t
        self.page(t("七周扩展计划", "7-week Extension Charter"))
        if not review.extension_charter:
            self.paragraph(t("无有效计划", "No valid charter available"))
            return
        for week in range(7):
            x = _LEFT + week * _WIDTH / 7
            self.text(x, self.y, f"{t('周', 'Week')} {week+1}", 9, _MUTED)
            self.rect(x, self.y+17, _WIDTH/7-1, 18, _LIGHT)
        day = 0
        for n, item in enumerate(review.extension_charter, 1):
            start = _LEFT + day * _WIDTH / 49
            width = item.estimated_days * _WIDTH / 49
            self.rect(start, self.y+17, width-1, 18, _TEAL if n % 2 else _INK)
            self.text(start + (width-6)/2, self.y+20, str(n), 9, "white", True)
            day += item.estimated_days
        self.y += 50
        day = 0
        for n, item in enumerate(review.extension_charter, 1):
            end = day + item.estimated_days
            heading = f"{n}  /  {t('第', 'Days')} {day+1}-{end} {t('天', '')}  ·  {item.required_action}"
            fields = t.charter(item)
            height = 12 + len(self.wrap(heading, _WIDTH-4, 12, True)) * 18.24
            height += sum(5 + len(self.wrap(value, _WIDTH-150, 9.5, False)) * 14.44 for _, value in fields)
            self.space(min(height, 680))
            self.heading(heading)
            for label, value in fields:
                self.paragraph(value, 9.5, label=label)
            self.y += 6
            day = end


def _needs_cjk_font(review: Stage1Review, is_zh: bool) -> bool:
    if is_zh:
        return True
    # Exclude zh-only verdict strings that are never rendered in English PDFs.
    scan = review
    if review.stage1_verdict is not None:
        scan = review.model_copy(
            update={
                "stage1_verdict": review.stage1_verdict.model_copy(
                    update={"label_zh": "", "summary_zh": ""},
                ),
            },
        )
    return bool(re.search(r"[\u3400-\u9fff]", scan.model_dump_json()))


def render_pdf(review: Stage1Review, out_path: str | Path, lang: str = "zh") -> Path:
    t = Labels(lang)
    path = Path(out_path)
    font = _font(_needs_cjk_font(review, t.zh))
    path.parent.mkdir(parents=True, exist_ok=True)
    with mpl.rc_context({"pdf.fonttype": 42, "text.usetex": False}), PdfPages(
        path, metadata={"CreationDate": None, "Title": "RSS-Stage1-Audit | RSS 2027 Stage 1"},
    ) as pdf:
        book = _Book(pdf, font, t)
        book.overview(review)
        book.charter(review)
        pdf.savefig(book.fig)
    return path
