"""Generate bilingual README showcase figures for RSS-Stage1-Audit (EN + ZH)."""

from __future__ import annotations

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
    fig = Figure(figsize=(15.2, 4.9), dpi=220, facecolor=BG)
    ax = fig.add_axes([0, 0, 1, 1], facecolor=BG)
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")

    # Top header bar
    ax.text(0.024, 0.915, t("RSS-Stage1-Audit v0.3：RSS 2027 Stage 1 核心特性一览",
                            "RSS-Stage1-Audit v0.3: RSS 2027 Stage 1 At-a-Glance"),
            fontsize=18, fontweight="bold", color=INK, family=font, va="center")
    ax.text(0.976, 0.915, t("全盲同赛道 Plackett-Luce · 3× 多样本委员会 · 零未校准 P(Accept)",
                            "Blind Same-Track Plackett-Luce  ·  3x Multi-Sample Panel  ·  No Uncalibrated P(Accept)"),
            fontsize=10.5, color=MUTED, family=font, ha="right", va="center")

    # Three cards
    cards = [(0.024, 0.06, 0.305, 0.78), (0.348, 0.06, 0.305, 0.78), (0.672, 0.06, 0.304, 0.78)]
    for cx, cy, cw, ch in cards:
        _card(ax, cx, cy, cw, ch)

    # ---------------- CARD 1: Why Single-Paper Absolute Scoring Collapses (Illustrative) ----------------
    x0, y0, w0, h0 = cards[0]
    ax.text(x0 + 0.018, y0 + h0 - 0.065, t("1. 单篇裸打 1–4 分易塌缩", "1. Naive Isolated Scoring"),
            fontsize=11.8, fontweight="bold", color=INK, family=font, va="center", zorder=4)
    _pill(ax, x0 + w0 - 0.105, y0 + h0 - 0.095, 0.088, 0.058,
          t("区分度塌缩", "Low Spread"), CORAL_SOFT, CORAL, font, 8.8)
    ax.text(x0 + 0.018, y0 + h0 - 0.135,
            t("示意：脱离同行参照系时，不同梯度论文易扎堆中间分 3/4",
              "Illustrative: isolated rubric scoring clusters valid papers at 3/4"),
            fontsize=8.5, color=MUTED, family=font, va="center", zorder=4)

    items1 = [
        (t("弱对照", "Weak\nDraft"), 1, SLATE),
        (t("增量法", "Incr.\nWork"), 3, "#8AB4E8"),
        (t("细分件", "Niche\nTool"), 3, "#8AB4E8"),
        (t("样例 B", "Demo\nB"), 3, "#8AB4E8"),
        (t("样例 A", "Demo\nA"), 3, "#8AB4E8"),
        (t("强范式", "Broad\nIdea"), 3, "#8AB4E8"),
    ]
    base_y = y0 + 0.21
    max_bh = 0.37
    bar_w = 0.032
    xs = [x0 + 0.026 + i * 0.0445 for i in range(6)]
    line_y = base_y + (3 / 4) * max_bh
    ax.plot([x0 + 0.018, x0 + w0 - 0.018], [line_y, line_y], ls="--", lw=1.0, color=CORAL,
            alpha=0.65, transform=ax.transAxes, zorder=3)
    for (lbl, val, col), bx in zip(items1, xs):
        bh = (val / 4) * max_bh
        ax.add_patch(FancyBboxPatch(
            (bx, base_y), bar_w, bh, boxstyle="round,pad=0.002,rounding_size=0.008",
            facecolor=col, edgecolor=INK if val == 3 else MUTED, linewidth=0.7,
            transform=ax.transAxes, zorder=4,
        ))
        ax.text(bx + bar_w / 2, base_y + bh + 0.025, f"{val}/4", ha="center", va="bottom",
                fontsize=8.8, fontweight="bold", color=INK if val == 3 else MUTED, family=font, zorder=5)
        ax.text(bx + bar_w / 2, base_y - 0.028, lbl, ha="center", va="top",
                fontsize=7.8, color=INK, family=font, zorder=5)
    ax.text(x0 + 0.018, y0 + 0.045,
            t("单篇绝对分只能剔除明显弱稿，难辨真实同行相对站位",
              "Isolated scores filter weak drafts (1/4) but blur real peer standing"),
            fontsize=8.2, color=MUTED, family=font, va="center", zorder=4)

    # ---------------- CARD 2: Peer-Anchored Plackett-Luce (Synthetic Example Metrics) ----------------
    x1, y1, w1, h1 = cards[1]
    ax.text(x1 + 0.018, y1 + h1 - 0.065, t("2. 同赛道盲排量化相对优势", "2. Peer-Anchored Ranking"),
            fontsize=11.8, fontweight="bold", color=INK, family=font, va="center", zorder=4)
    _pill(ax, x1 + w1 - 0.108, y1 + h1 - 0.095, 0.091, 0.058,
          "τ = 0.78–0.84", TEAL_SOFT, TEAL, font, 8.6)
    ax.text(x1 + 0.018, y1 + h1 - 0.135,
            t("合成示例（examples/）：双轴 Plackett-Luce 潜强度与百分位",
              "Synthetic demo (examples/): dual-axis Plackett-Luce θ & peer pct"),
            fontsize=8.5, color=MUTED, family=font, va="center", zorder=4)

    # Numbers match examples/sample_stage1_review.json strictly (100% synthetic!)
    groups = [
        (t("假设价值（Δ_PL & 同赛道百分位）", "Value of Hypothesis (Δ_PL & Peer Pct)"),
         y1 + 0.44,
         [(t("合成示例稿", "Demo"), 1.07, "88.9% (#1.7/7)", TEAL),
          (t("中位对照稿", "Peer"), -0.18, "50.0% (#4.0/7)", BLUE)]),
        (t("7 周结论可行性（Δ_PL & 同赛道百分位）", "7-Week Feasibility (Δ_PL & Peer Pct)"),
         y1 + 0.18,
         [(t("合成示例稿", "Demo"), 0.68, "77.8% (#2.3/7)", TEAL),
          (t("中位对照稿", "Peer"), -0.35, "44.4% (#5.0/7)", CORAL)]),
    ]
    zero_x = x1 + 0.108
    scale = 0.058  # maps [-0.6, +1.3] cleanly inside card width
    for gtitle, gy, rows in groups:
        ax.text(x1 + 0.018, gy + 0.125, gtitle, fontsize=9.0, fontweight="bold", color=INK, family=font, zorder=4)
        ax.plot([zero_x, zero_x], [gy - 0.015, gy + 0.105], ls=":", lw=1.0, color=SLATE,
                transform=ax.transAxes, zorder=3)
        for idx, (rname, delta, stat_txt, col) in enumerate(rows):
            ry = gy + (0.058 if idx == 0 else 0.002)
            ax.text(x1 + 0.018, ry + 0.020, rname, fontsize=8.4, color=INK, family=font, va="center", zorder=4)
            bw = abs(delta) * scale
            bx = zero_x if delta >= 0 else zero_x - bw
            ax.add_patch(FancyBboxPatch(
                (bx, ry), max(bw, 0.008), 0.038, boxstyle="round,pad=0.001,rounding_size=0.008",
                facecolor=col, edgecolor="none", alpha=0.92, transform=ax.transAxes, zorder=4,
            ))
            sign_txt = f"{delta:+.2f}"
            if delta >= 0:
                ax.text(bx + bw + 0.008, ry + 0.019, f"{sign_txt} · {stat_txt}",
                        fontsize=7.8, fontweight="bold", color=col, family=font, va="center", zorder=5)
            else:
                ax.text(zero_x + 0.008, ry + 0.019, f"{sign_txt} · {stat_txt}",
                        fontsize=7.8, fontweight="bold", color=col, family=font, va="center", zorder=5)
    ax.text(x1 + 0.018, y1 + 0.045,
            t("含 Bootstrap 90% CI 与动态 3 锚点双向对决，反向锚定 AC 定分",
              "Pairs Bootstrap 90% CI & 3-anchor duels to ground Area Chair [1-4]"),
            fontsize=8.2, color=MUTED, family=font, va="center", zorder=4)

    # ---------------- CARD 3: 3x Multi-Sample Stability & Actionable Risks ----------------
    x2, y2, w2, h2 = cards[2]
    ax.text(x2 + 0.018, y2 + h2 - 0.065, t("3. 3× 多样本稳健 + 风险分层", "3. 3× Panel & Risk Split"),
            fontsize=11.8, fontweight="bold", color=INK, family=font, va="center", zorder=4)
    _pill(ax, x2 + w2 - 0.106, y2 + h2 - 0.095, 0.089, 0.058,
          t("默认 3× 采样", "3× Default"), BLUE_SOFT, BLUE, font, 8.6)
    ax.text(x2 + 0.018, y2 + h2 - 0.135,
            t("支持方 / 质疑方 / 标杆 AC / 7 周规划全 3× 并行采样",
              "3× parallel sampling across Advocate, Skeptic, AC & Charter"),
            fontsize=8.6, color=MUTED, family=font, va="center", zorder=4)

    kpis = [
        (y2 + 0.455, TEAL_SOFT, TEAL, "3× Panel",
         t("多样本投票分布 & 跨模型混审", "Multi-Sample & Cross-Model Panel"),
         t("支持 --runs 3 与 --panel-models 消偏", "Supports --runs 3 & --panel-models")),
        (y2 + 0.285, CORAL_SOFT, CORAL, "2-Tier",
         t("Stage 1 硬伤 vs Stage 2 常规验证", "Stage 1 Blockers vs Stage 2 Routine"),
         t("常规对照不扣 Stage 1 分，直入 7 周计划", "Routine Stage 2 controls never penalize Stage 1")),
        (y2 + 0.115, AMBER_SOFT, AMBER, "49 Days",
         t("3 份 7 周扩展计划择优覆盖", "Best-of-3 7-Week Extension Charter"),
         t("内置支持 / 否证 / 无法判定三态量化门槛", "Prespecified +/-/inconclusive margins & fallbacks")),
    ]
    for ky, kbg, kfg, kbig, ktitle, ksub in kpis:
        ax.add_patch(FancyBboxPatch(
            (x2 + 0.018, ky), w2 - 0.036, 0.135, boxstyle="round,pad=0.002,rounding_size=0.014",
            facecolor=kbg, edgecolor="none", transform=ax.transAxes, zorder=3,
        ))
        ax.text(x2 + 0.030, ky + 0.068, kbig, fontsize=11.5, fontweight="bold", color=kfg,
                family=font, va="center", zorder=4)
        ax.text(x2 + 0.128, ky + 0.090, ktitle, fontsize=8.8, fontweight="bold", color=INK,
                family=font, va="center", zorder=4)
        ax.text(x2 + 0.128, ky + 0.040, ksub, fontsize=7.6, color=MUTED,
                family=font, va="center", zorder=4)

    ax.text(x2 + 0.018, y2 + 0.045,
            t("87 项离线单元测试全通过 · 纯 MIT/BSD/Apache-2.0 依赖",
              "87 offline tests passing  ·  100% MIT / BSD / Apache-2.0 stack"),
            fontsize=8.3, color=MUTED, family=font, va="center", zorder=4)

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
    ax.text(c1, 0.135, t("过滤异赛道 · 算术体检\npypdfium2 渲染前 6 页", "Strict same-track filter\nArithmetic + 6p PNGs"),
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
