"""Generate bilingual README showcase figures for RSS-Stage1-Audit (EN + ZH)."""

from __future__ import annotations

import json
from pathlib import Path
import matplotlib as mpl
from matplotlib.figure import Figure
from matplotlib.font_manager import fontManager
from matplotlib.patches import Circle, FancyArrowPatch, FancyBboxPatch, Polygon, Rectangle
from PIL import Image, ImageDraw, ImageFilter
import pypdfium2 as pdfium

ROOT = Path(__file__).resolve().parent.parent
FIG_DIR = ROOT / "figures"
EX_DIR = ROOT / "examples"

BG = "#F3F6F8"
CARD = "#FFFFFF"
BORDER = "#DCE5EA"
INK = "#102B40"
MUTED = "#556E7E"
TEAL = "#007568"
TEAL_SOFT = "#E2F2F0"
BLUE = "#2563EB"
BLUE_SOFT = "#E8F0FE"
CORAL = "#C45943"
CORAL_SOFT = "#FBEAE6"
AMBER = "#D9822B"
AMBER_SOFT = "#FDF3E7"
SLATE = "#94A7B5"


def _font(zh: bool) -> str:
    if not zh:
        return "DejaVu Sans"
    available = {f.name for f in fontManager.ttflist}
    for name in ("Microsoft YaHei", "SimHei", "Noto Sans CJK SC", "Noto Sans SC", "PingFang SC"):
        if name in available:
            return name
    return "DejaVu Sans"


def _pill(ax, x, y, w, h, text, bg, fg, font, size=9.5):
    ax.add_patch(FancyBboxPatch(
        (x, y), w, h, boxstyle="round,pad=0.004,rounding_size=0.014",
        facecolor=bg, edgecolor="none", transform=ax.transAxes, zorder=4,
    ))
    ax.text(x + w / 2, y + h / 2, text, ha="center", va="center",
            fontsize=size, fontweight="bold", color=fg, family=font, transform=ax.transAxes, zorder=5)


def _card(ax, x, y, w, h):
    # Subtle drop shadow
    ax.add_patch(FancyBboxPatch(
        (x + 0.003, y - 0.012), w, h, boxstyle="round,pad=0.005,rounding_size=0.022",
        facecolor="#D9E2E8", edgecolor="none", alpha=0.45, transform=ax.transAxes, zorder=1,
    ))
    ax.add_patch(FancyBboxPatch(
        (x, y), w, h, boxstyle="round,pad=0.005,rounding_size=0.022",
        facecolor=CARD, edgecolor=BORDER, linewidth=1.1, transform=ax.transAxes, zorder=2,
    ))


def build_hero_summary(zh: bool) -> Path:
    font = _font(zh)
    t = (lambda a, b: a) if zh else (lambda a, b: b)
    bench = json.loads((ROOT / "benchmarks" / "rss2026_public_benchmark.json").read_text(encoding="utf-8"))
    per_tier = bench["summary"]["per_tier"]
    papers = {p["id"]: p for p in bench["papers"]}

    fig = Figure(figsize=(15.4, 5.1), dpi=220, facecolor=BG)
    ax = fig.add_axes([0, 0, 1, 1], facecolor=BG)
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")

    # Top header bar
    ax.text(0.024, 0.92, t("RSS-Stage1-Audit v0.6：RSS 2026 公开实测基准与核心架构",
                           "RSS-Stage1-Audit v0.6: Public RSS 2026 Benchmark & Core Stack"),
            fontsize=17.2, fontweight="bold", color=INK, family=font, va="center")
    ax.text(0.976, 0.92, t("100% 公开可复现 · 4 档 Verdict · arXiv 官方回退 · 5 大模型后端",
                           "100% Public Benchmark  ·  4-Tier Verdict  ·  Auto arXiv Fallback  ·  5 Backends"),
            fontsize=10.0, color=MUTED, family=font, ha="right", va="center")

    # Three cards
    cards = [(0.024, 0.055, 0.305, 0.795), (0.348, 0.055, 0.305, 0.795), (0.672, 0.055, 0.304, 0.795)]
    for cx, cy, cw, ch in cards:
        _card(ax, cx, cy, cw, ch)

    # ---------------- CARD 1: Real 3x3x3 Public RSS 2026 Tier Separation ----------------
    x0, y0, w0, h0 = cards[0]
    ax.text(x0 + 0.018, y0 + h0 - 0.062, t("1. RSS 2026 公开三档实测", "1. Public RSS'26 Tiers"),
            fontsize=11.4, fontweight="bold", color=INK, family=font, va="center", zorder=4)
    _pill(ax, x0 + w0 - 0.106, y0 + h0 - 0.092, 0.089, 0.056,
          "AUC = 1.000", TEAL_SOFT, TEAL, font, 8.5)
    ax.text(x0 + 0.018, y0 + h0 - 0.130,
            t("3 Award vs 3 Regular vs 3 Weak（同赛道配平 k=10，未挑拣）",
              "3 Award vs 3 Regular vs 3 Weak (track-matched k=10, uncherry-picked)"),
            fontsize=8.0, color=MUTED, family=font, va="center", zorder=4)

    tiers_data = [
        (t("RSS'26 获奖\n(n=3)", "RSS'26 Award\n(n=3)"),
         per_tier["award"]["mean_hypothesis_pl_margin"],
         t("72.2% · 2强过/1边缘", "72.2% · 2 SP / 1 BL"), TEAL),
        (t("RSS'26 普通\n(n=3)", "RSS'26 Regular\n(n=3)"),
         per_tier["regular"]["mean_hypothesis_pl_margin"],
         t("66.7% · 1强/1过/1边", "66.7% · 1 SP/1 P/1 BL"), BLUE),
        (t("弱稿对照\n(n=3)", "Weak Controls\n(n=3)"),
         per_tier["weak"]["mean_hypothesis_pl_margin"],
         t("0.0% · 3/3 拒稿", "0.0% · 3/3 Reject"), CORAL),
    ]
    zero_x0 = x0 + 0.188
    pos_scale0 = 0.0135
    neg_scale0 = 0.0085
    row_ys = [y0 + 0.455, y0 + 0.305, y0 + 0.155]
    ax.plot([zero_x0, zero_x0], [y0 + 0.13, y0 + 0.56], ls=":", lw=1.1, color=SLATE,
            transform=ax.transAxes, zorder=3)
    ax.text(zero_x0, y0 + 0.575, "ΔPL = 0", ha="center", va="bottom",
            fontsize=7.6, color=MUTED, family=font, zorder=4)
    for (lbl, val, sub, col), ry in zip(tiers_data, row_ys):
        ax.text(x0 + 0.016, ry + 0.038, lbl, fontsize=8.3, fontweight="bold", color=INK,
                family=font, va="center", zorder=4)
        bw = abs(val) * (pos_scale0 if val >= 0 else neg_scale0)
        bx = zero_x0 if val >= 0 else zero_x0 - bw
        ax.add_patch(FancyBboxPatch(
            (bx, ry + 0.018), max(bw, 0.010), 0.046, boxstyle="round,pad=0.001,rounding_size=0.009",
            facecolor=col, edgecolor="none", alpha=0.92, transform=ax.transAxes, zorder=4,
        ))
        if val >= 0:
            ax.text(bx + bw + 0.007, ry + 0.041, f"{val:+.2f}", fontsize=8.5, fontweight="bold",
                    color=col, family=font, va="center", zorder=5)
            ax.text(zero_x0 + 0.005, ry - 0.006, sub, fontsize=7.2, color=MUTED,
                    family=font, va="center", zorder=5)
        else:
            ax.text(zero_x0 + 0.007, ry + 0.041, f"{val:+.2f}", fontsize=8.5, fontweight="bold",
                    color=col, family=font, va="center", zorder=5)
            ax.text(zero_x0 + 0.007, ry - 0.006, sub, fontsize=7.2, color=CORAL,
                    family=font, va="center", zorder=5)

    ax.text(x0 + 0.018, y0 + 0.045,
            t("真录用 vs 弱稿 ROC-AUC = 1.000 · 弱稿翻盘率 0.000（零误放）",
              "Real RSS vs. Weak ROC-AUC = 1.000 · Weak swap-flip = 0.000"),
            fontsize=8.0, color=MUTED, family=font, va="center", zorder=4)

    # ---------------- CARD 2: Breaking Discrete [1-4] Ties via Continuous ΔPL ----------------
    x1, y1, w1, h1 = cards[1]
    ax.text(x1 + 0.018, y1 + h1 - 0.062, t("2. 打破 [1–4] 撞分排序", "2. Breaking [1–4] Ties"),
            fontsize=11.4, fontweight="bold", color=INK, family=font, va="center", zorder=4)
    _pill(ax, x1 + w1 - 0.108, y1 + h1 - 0.092, 0.091, 0.056,
          "Mean τ = 0.80", BLUE_SOFT, BLUE, font, 8.3)
    ax.text(x1 + 0.018, y1 + h1 - 0.130,
            t("4 篇 RSS'26 论文离散同为 4/4，Plackett-Luce 拉出 7.6 单位梯度",
              "4 real RSS'26 papers tie at 4/4; Plackett-Luce spans 7.6 log-units"),
            fontsize=8.0, color=MUTED, family=font, va="center", zorder=4)

    paper_rows = [
        ("NeuralActuator*", papers["rss26_award_neuralactuator"]["hypothesis_score"],
         papers["rss26_award_neuralactuator"]["hypothesis_pl_margin"], TEAL, "SP"),
        ("CAP (p141)", papers["rss26_reg_p141_cap"]["hypothesis_score"],
         papers["rss26_reg_p141_cap"]["hypothesis_pl_margin"], TEAL, "SP"),
        ("FlashSAC*", papers["rss26_award_flashsac"]["hypothesis_score"],
         papers["rss26_award_flashsac"]["hypothesis_pl_margin"], TEAL, "SP"),
        ("SimToolReal", papers["rss26_reg_p151_simtoolreal"]["hypothesis_score"],
         papers["rss26_reg_p151_simtoolreal"]["hypothesis_pl_margin"], BLUE, "P"),
        ("CRAFT (p192)", papers["rss26_reg_p192_craft"]["hypothesis_score"],
         papers["rss26_reg_p192_craft"]["hypothesis_pl_margin"], AMBER, "BL"),
        ("Muninn*", papers["rss26_award_muninn"]["hypothesis_score"],
         papers["rss26_award_muninn"]["hypothesis_pl_margin"], AMBER, "BL"),
        (t("弱对照 ×3 均值", "Weak ×3 Avg"), 2,
         per_tier["weak"]["mean_hypothesis_pl_margin"], CORAL, "REJ"),
    ]
    zero_x1 = x1 + 0.187
    pos_scale1 = 0.0110
    neg_scale1 = 0.0064
    ax.plot([zero_x1, zero_x1], [y1 + 0.095, y1 + 0.595], ls=":", lw=1.0, color=SLATE,
            transform=ax.transAxes, zorder=3)
    for idx, (pname, hscore, plv, col, vtag) in enumerate(paper_rows):
        ry = y1 + 0.545 - idx * 0.070
        ax.text(x1 + 0.015, ry + 0.017, f"{pname}", fontsize=7.9,
                fontweight="bold" if "*" in pname or idx == 6 else "normal",
                color=INK, family=font, va="center", zorder=4)
        # Small discrete [1-4] badge
        ax.text(x1 + 0.104, ry + 0.017, f"{hscore}/4", fontsize=7.3, fontweight="bold",
                color=MUTED, family=font, va="center", ha="center", zorder=4)
        bw = abs(plv) * (pos_scale1 if plv >= 0 else neg_scale1)
        bx = zero_x1 if plv >= 0 else zero_x1 - bw
        ax.add_patch(FancyBboxPatch(
            (bx, ry + 0.003), max(bw, 0.006), 0.028, boxstyle="round,pad=0.001,rounding_size=0.006",
            facecolor=col, edgecolor="none", alpha=0.92, transform=ax.transAxes, zorder=4,
        ))
        txt_x = (bx + bw + 0.005) if plv >= 0 else (zero_x1 + 0.005)
        ax.text(txt_x, ry + 0.017, f"{plv:+.2f} {vtag}", fontsize=7.1, fontweight="bold",
                color=col, family=font, va="center", zorder=5)

    ax.text(x1 + 0.018, y1 + 0.045,
            t("* RSS 2026 官方获奖论文 · 详见 benchmarks/rss2026_public_benchmark.json",
              "* RSS 2026 official award winner · see benchmarks/rss2026_public_benchmark.json"),
            fontsize=7.6, color=MUTED, family=font, va="center", zorder=4)

    # ---------------- CARD 3: v0.6 Production Stack ----------------
    x2, y2, w2, h2 = cards[2]
    ax.text(x2 + 0.018, y2 + h2 - 0.062, t("3. v0.6 开箱即用工程底座", "3. v0.6 Production Stack"),
            fontsize=11.4, fontweight="bold", color=INK, family=font, va="center", zorder=4)
    _pill(ax, x2 + w2 - 0.112, y2 + h2 - 0.092, 0.095, 0.056,
          t("113 单测+CI", "113 Tests+CI"), BLUE_SOFT, BLUE, font, 8.4)
    ax.text(x2 + 0.018, y2 + h2 - 0.130,
            t("多 CLI 混审 · 官方 arXiv 回退 · 盲审看图 · 49 天三态计划",
              "Multi-CLI panels · Auto arXiv fallback · Cohort vision · 49d Charter"),
            fontsize=8.0, color=MUTED, family=font, va="center", zorder=4)

    kpis = [
        (y2 + 0.455, TEAL_SOFT, TEAL, "5 CLIs",
         t("Codex · Claude · Gemini · OpenAI · Ollama", "Codex · Claude · Gemini · OpenAI · Ollama"),
         t("原生支持 --panel-models 跨模型盲审消偏", "Native headless CLI & cross-model panels")),
        (y2 + 0.285, BLUE_SOFT, BLUE, "arXiv",
         t("官方 API 标题匹配自动回退 (19/20 命中)", "Compliant Official arXiv Fallback (19/20)"),
         t("遇拦截页自动切 export.arxiv.org，零反爬绕过", "Auto-fallback on bot walls, strict >=0.85 match")),
        (y2 + 0.115, AMBER_SOFT, AMBER, "4-Tier",
         t("强通过 / 通过 / 边缘 / 拒稿 + 5 关键页看图", "4-Tier Verdict + 5-Key-Page Cohort Vision"),
         t("双轴评分+同行站位+硬伤确定性映射，不造假概率", "Deterministic readiness tier, zero fake P(Accept)")),
    ]
    for ky, kbg, kfg, kbig, ktitle, ksub in kpis:
        ax.add_patch(FancyBboxPatch(
            (x2 + 0.018, ky), w2 - 0.036, 0.135, boxstyle="round,pad=0.002,rounding_size=0.014",
            facecolor=kbg, edgecolor="none", transform=ax.transAxes, zorder=3,
        ))
        ax.text(x2 + 0.028, ky + 0.068, kbig, fontsize=11.0, fontweight="bold", color=kfg,
                family=font, va="center", zorder=4)
        ax.text(x2 + 0.104, ky + 0.090, ktitle, fontsize=8.1, fontweight="bold", color=INK,
                family=font, va="center", zorder=4)
        ax.text(x2 + 0.104, ky + 0.040, ksub, fontsize=7.3, color=MUTED,
                family=font, va="center", zorder=4)

    ax.text(x2 + 0.018, y2 + 0.045,
            t("GitHub Actions Python 3.11/3.12 CI · 纯 MIT/BSD/Apache-2.0",
              "GitHub Actions Py 3.11/3.12 CI  ·  100% MIT / BSD / Apache-2.0"),
            fontsize=7.9, color=MUTED, family=font, va="center", zorder=4)

    out = FIG_DIR / ("hero_summary_zh.png" if zh else "hero_summary.png")
    fig.savefig(out, dpi=220, facecolor=BG)
    return out


def build_workflow_overview(zh: bool) -> Path:
    font = _font(zh)
    t = (lambda a, b: a) if zh else (lambda a, b: b)
    fig = Figure(figsize=(14.6, 5.0), dpi=220, facecolor="#FFFFFF")
    ax = fig.add_axes([0, 0, 1, 1], facecolor="#FFFFFF")
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")

    # Section top headers: LOCAL / ONLINE vs STRICTLY BLIND OFFLINE
    split_x = 0.235
    ax.plot([split_x, split_x], [0.07, 0.94], ls="--", lw=1.6, color="#CBD6DD",
            transform=ax.transAxes, zorder=1)
    ax.text(split_x / 2, 0.91, t("本地准备 / 拉取同赛道", "COHORT & VISION"),
            ha="center", va="center", fontsize=13.5, fontweight="bold", color=BLUE, family=font)
    ax.text(split_x + (1 - split_x) / 2, 0.91, t("严格离线盲审 · 同赛道标杆锚定闭环", "STRICTLY BLIND OFFLINE  ·  PEER-ANCHORED LOOP"),
            ha="center", va="center", fontsize=13.5, fontweight="bold", color=INK, family=font)

    centers = [0.118, 0.365, 0.625, 0.875]

    # Arrows between steps
    for a_x, b_x in ((0.205, 0.275), (0.455, 0.525), (0.725, 0.785)):
        ax.add_patch(FancyArrowPatch(
            (a_x, 0.54), (b_x, 0.54), arrowstyle="-|>,head_length=7,head_width=4.5",
            lw=2.2, color=INK, transform=ax.transAxes, zorder=5,
        ))

    # --- STEP 1: Same-Track Cohort & Vision ---
    c1 = centers[0]
    ax.add_patch(FancyBboxPatch((c1 - 0.075, 0.42), 0.068, 0.23, boxstyle="round,pad=0.004,rounding_size=0.015",
                                facecolor="#EFF6FF", edgecolor=BLUE, lw=2.0, transform=ax.transAxes, zorder=3))
    ax.text(c1 - 0.041, 0.555, t("5+1 页\nStage 1", "5+1p\nDraft"), ha="center", va="center",
            fontsize=9.5, fontweight="bold", color=BLUE, family=font, zorder=4)
    ax.text(c1 - 0.041, 0.46, "PDF/MD", ha="center", va="center", fontsize=7.5, color=MUTED, family=font, zorder=4)
    for k in range(3):
        off = k * 0.008
        ax.add_patch(FancyBboxPatch((c1 + 0.008 + off, 0.44 - off), 0.056, 0.20,
                                    boxstyle="round,pad=0.003,rounding_size=0.012",
                                    facecolor="#F8FAFC", edgecolor=SLATE, lw=1.4, transform=ax.transAxes, zorder=3 + k))
    ax.text(c1 + 0.052, 0.53, "RSS\nk=10", ha="center", va="center", fontsize=8.8, fontweight="bold",
            color=INK, family=font, zorder=7)
    ax.text(c1, 0.26, t("1. 同赛道池 & 视觉", "1. Same-Track\n& PDF Vision"), ha="center", va="top",
            fontsize=12.5, fontweight="bold", color=INK, family=font)
    ax.text(c1, 0.135, t("去附录语义对称 · 零重写\n精选 5 关键页去码拼图", "Backmatter strip · No rewrite\n5-key-page redacted sheets"),
            ha="center", va="top", fontsize=8.5, color=MUTED, family=font)

    # --- STEP 2: 3x First-Principles Advocate & Skeptic ---
    c2 = centers[1]
    ax.add_patch(FancyBboxPatch((c2 - 0.078, 0.57), 0.156, 0.125, boxstyle="round,pad=0.004,rounding_size=0.015",
                                facecolor=TEAL_SOFT, edgecolor=TEAL, lw=1.8, transform=ax.transAxes, zorder=3))
    ax.text(c2, 0.632, t("Advocate × 3（支持方）", "Advocate × 3"), ha="center", va="center",
            fontsize=9.6, fontweight="bold", color=TEAL, family=font, zorder=4)
    ax.add_patch(FancyBboxPatch((c2 - 0.078, 0.40), 0.156, 0.125, boxstyle="round,pad=0.004,rounding_size=0.015",
                                facecolor=CORAL_SOFT, edgecolor=CORAL, lw=1.8, transform=ax.transAxes, zorder=3))
    ax.text(c2, 0.462, t("Skeptic × 3（第一性原理）", "Skeptic × 3"), ha="center", va="center",
            fontsize=9.6, fontweight="bold", color=CORAL, family=font, zorder=4)
    ax.text(c2, 0.345, t("100% 完整盲稿 · 硬伤/常规拆分", "100% full blind draft · Blocker split"),
            ha="center", va="center", fontsize=8.0, fontweight="bold", color=MUTED, family=font)
    ax.text(c2, 0.26, t("2. 单篇深度正反辩", "2. 3× First-Principles\nAdvocate & Skeptic"), ha="center", va="top",
            fontsize=12.5, fontweight="bold", color=INK, family=font)
    ax.text(c2, 0.135, t("支持多模型异构面板\n不拿 Stage 2 对照扣分", "Heterogeneous panel ready\nSeparates Stage 1 vs 2"),
            ha="center", va="top", fontsize=8.5, color=MUTED, family=font)

    # --- STEP 3: Stage B Plackett-Luce & Stage C 3 Anchors ---
    c3 = centers[2]
    # Top sub-box: Blind P1..P11 Listwise
    ax.add_patch(FancyBboxPatch((c3 - 0.088, 0.565), 0.176, 0.14, boxstyle="round,pad=0.004,rounding_size=0.015",
                                facecolor="#F8FAFC", edgecolor=INK, lw=1.6, transform=ax.transAxes, zorder=3))
    slots = ["P1", "P2", "P3", "…", "P11"]
    for i, s in enumerate(slots):
        sx = c3 - 0.078 + i * 0.0325
        hl = (s == "P2")
        ax.add_patch(FancyBboxPatch((sx, 0.62), 0.027, 0.06, boxstyle="round,pad=0.001,rounding_size=0.007",
                                    facecolor=TEAL if hl else "#E2E8F0", edgecolor="none", transform=ax.transAxes, zorder=4))
        ax.text(sx + 0.0135, 0.65, s, ha="center", va="center", fontsize=7.5, fontweight="bold",
                color="white" if hl else INK, family=font, zorder=5)
    ax.text(c3, 0.59, t("Stage B：双轴 P=3 盲排 → Δ_PL & 百分位", "Stage B: Dual-axis P=3 → Δ_PL & Pct"),
            ha="center", va="center", fontsize=7.6, fontweight="bold", color=TEAL, family=font, zorder=5)
    # Bottom sub-box: Dynamic 3-Anchor Bidirectional A <-> B
    ax.add_patch(FancyBboxPatch((c3 - 0.088, 0.39), 0.176, 0.135, boxstyle="round,pad=0.004,rounding_size=0.015",
                                facecolor="#F8FAFC", edgecolor=INK, lw=1.6, transform=ax.transAxes, zorder=3))
    ax.text(c3, 0.478, "A / B  vs  B / A  (×3 Anchors)", ha="center", va="center",
            fontsize=10.5, fontweight="bold", color=INK, family=font, zorder=4)
    ax.text(c3, 0.42, t("Stage C：动态近邻/分层锚点双向对决", "Stage C: Dynamic boundary + stratified duels"),
            ha="center", va="center", fontsize=7.5, color=MUTED, family=font, zorder=4)
    ax.text(c3, 0.26, t("3. 盲排锚定与对决", "3. Plackett-Luce\n& Anchor Duels"), ha="center", va="top",
            fontsize=12.5, fontweight="bold", color=INK, family=font)
    ax.text(c3, 0.135, t("Hunter MM 潜强度 + 90% CI\n零顺序偏置 · 客观同行标尺", "Hunter MM θ + 90% CI\nZero position bias"),
            ha="center", va="top", fontsize=8.5, color=MUTED, family=font)

    # --- STEP 4: Peer-Anchored AC & 49-Day Charter ---
    c4 = centers[3]
    # Score cards
    ax.add_patch(FancyBboxPatch((c4 - 0.085, 0.555), 0.080, 0.145, boxstyle="round,pad=0.003,rounding_size=0.014",
                                facecolor=TEAL_SOFT, edgecolor=TEAL, lw=1.8, transform=ax.transAxes, zorder=3))
    ax.text(c4 - 0.045, 0.655, t("假设价值", "Hypothesis"), ha="center", va="center", fontsize=8.0, color=INK, family=font, zorder=4)
    ax.text(c4 - 0.045, 0.598, "4/4", ha="center", va="center", fontsize=14.5, fontweight="bold", color=TEAL, family=font, zorder=4)

    ax.add_patch(FancyBboxPatch((c4 + 0.005, 0.555), 0.080, 0.145, boxstyle="round,pad=0.003,rounding_size=0.014",
                                facecolor=BLUE_SOFT, edgecolor=BLUE, lw=1.8, transform=ax.transAxes, zorder=3))
    ax.text(c4 + 0.045, 0.655, t("结论可行", "Feasibility"), ha="center", va="center", fontsize=8.0, color=INK, family=font, zorder=4)
    ax.text(c4 + 0.045, 0.598, "3/4", ha="center", va="center", fontsize=14.5, fontweight="bold", color=BLUE, family=font, zorder=4)

    # Mini 7-week Gantt bar
    ax.add_patch(FancyBboxPatch((c4 - 0.085, 0.40), 0.170, 0.11, boxstyle="round,pad=0.003,rounding_size=0.014",
                                facecolor="#F8FAFC", edgecolor=BORDER, lw=1.4, transform=ax.transAxes, zorder=3))
    seg_x = c4 - 0.075
    for sw, sc, sn in ((0.042, TEAL, "W1-2"), (0.062, INK, "W3-5"), (0.042, AMBER, "W6-7")):
        ax.add_patch(FancyBboxPatch((seg_x, 0.43), sw, 0.052, boxstyle="round,pad=0.001,rounding_size=0.006",
                                    facecolor=sc, edgecolor="none", transform=ax.transAxes, zorder=4))
        ax.text(seg_x + sw / 2, 0.456, sn, ha="center", va="center", fontsize=7.0, fontweight="bold",
                color="white", family=font, zorder=5)
        seg_x += sw + 0.003
    ax.text(c4, 0.26, t("4. 标杆仲裁与 7 周计划", "4. Peer-Anchored AC\n& 49-Day Charter"), ha="center", va="top",
            fontsize=12.5, fontweight="bold", color=INK, family=font)
    ax.text(c4, 0.135, t("AC×3 结合盲排定 [1-4] 分\nCharter×3 择优 · 离线双语 PDF", "3× AC anchored to peers\n3× Charter · Bilingual PDF"),
            ha="center", va="top", fontsize=8.5, color=MUTED, family=font)

    out = FIG_DIR / ("workflow_overview_zh.png" if zh else "workflow_overview.png")
    fig.savefig(out, dpi=220, facecolor="#FFFFFF")
    return out


def build_report_preview(zh: bool) -> Path:
    pdf_path = EX_DIR / ("sample_stage1_review_zh.pdf" if zh else "sample_stage1_review_en.pdf")
    doc = pdfium.PdfDocument(str(pdf_path))
    pages: list[Image.Image] = []
    try:
        # Show Page 1 (Scores + Panel Votes), Page 2 (Plackett-Luce + Pairwise), Page 3 (7-Week Gantt)
        indices = [i for i in (0, 1, 2) if i < len(doc)]
        for idx in indices:
            page = doc[idx]
            bm = page.render(scale=1.65)
            try:
                pages.append(bm.to_pil().convert("RGB"))
            finally:
                bm.close()
                page.close()
    finally:
        doc.close()

    pw, ph = pages[0].size
    pad = 58
    gap = 46
    canvas_w = pad * 2 + pw * len(pages) + gap * (len(pages) - 1)
    canvas_h = pad * 2 + ph
    canvas = Image.new("RGBA", (canvas_w, canvas_h), (239, 236, 230, 255))

    for i, img in enumerate(pages):
        x = pad + i * (pw + gap)
        y = pad
        shadow = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
        draw = ImageDraw.Draw(shadow)
        draw.rectangle([x + 4, y + 10, x + pw + 4, y + ph + 10], fill=(16, 43, 64, 52))
        shadow = shadow.filter(ImageFilter.GaussianBlur(radius=18))
        canvas = Image.alpha_composite(canvas, shadow)
        canvas.paste(img.convert("RGBA"), (x, y))
        border_draw = ImageDraw.Draw(canvas)
        border_draw.rectangle([x, y, x + pw - 1, y + ph - 1], outline=(210, 218, 224, 255), width=2)

    out = FIG_DIR / ("report_pdf_preview_zh.png" if zh else "report_pdf_preview.png")
    canvas.convert("RGB").save(out, format="PNG", optimize=True)
    return out


def main() -> None:
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    for zh in (False, True):
        print("Built:", build_hero_summary(zh))
        print("Built:", build_workflow_overview(zh))
        print("Built:", build_report_preview(zh))


if __name__ == "__main__":
    main()
