"""Deterministic, auditable 4-tier RSS 2027 Stage 1 verdict (Strong Pass / Pass / Borderline / Reject).

Replaces uncalibrated acceptance probabilities with a transparent rubric- and peer-anchored
readiness recommendation grounded solely in the two official Stage 1 axes, optional same-track
Plackett-Luce cohort standing, and Stage 1 blocking risk diagnostics.
"""

from __future__ import annotations

from collections.abc import Sequence

from ..schema import (
    AxisReview,
    ComparisonSummary,
    ListwiseSummary,
    ScientificRisk,
    Stage1Review,
    Stage1Verdict,
    Stage1VerdictTier,
)

_TIER_LABELS: dict[Stage1VerdictTier, tuple[str, str]] = {
    "STRONG_PASS": ("Strong Pass", "强通过"),
    "PASS": ("Pass", "通过"),
    "BORDERLINE": ("Borderline", "边缘"),
    "REJECT": ("Reject", "拒稿"),
    "UNSCORED": ("Unscored", "未定档"),
}


def compute_stage1_verdict(
    value: AxisReview,
    feasibility: AxisReview,
    *,
    listwise: ListwiseSummary | None = None,
    comparison: ComparisonSummary | None = None,
    scientific_risks: Sequence[ScientificRisk] = (),
) -> Stage1Verdict:
    """Derive a deterministic Stage 1 readiness verdict without uncalibrated probabilities."""
    hyp = value.score
    feas = feasibility.score
    high_blockers = sum(
        r.severity == "high" and r.stage == "stage1_blocking" for r in scientific_risks
    )
    total_blockers = sum(r.stage == "stage1_blocking" for r in scientific_risks)

    hyp_pct = listwise.hypothesis.rank_percentile if listwise is not None else None
    feas_pct = listwise.feasibility.rank_percentile if listwise is not None else None
    hyp_pl = listwise.hypothesis.pl_margin if listwise is not None else None
    feas_pl = listwise.feasibility.pl_margin if listwise is not None else None
    hyp_ci = listwise.hypothesis.pl_margin_ci90 if listwise is not None else None
    hyp_wins = comparison.hypothesis_stats.wins if comparison is not None else 0
    hyp_losses = comparison.hypothesis_stats.losses if comparison is not None else 0

    basis: list[str] = []
    if hyp is not None:
        basis.append(f"Value of Hypothesis: {hyp}/4 ({value.label})")
    else:
        basis.append(f"Value of Hypothesis: {value.status}")
    if feas is not None:
        basis.append(f"Feasibility of Conclusion: {feas}/4 ({feasibility.label})")
    else:
        basis.append(f"Feasibility of Conclusion: {feasibility.status}")
    if hyp_pct is not None and hyp_pl is not None:
        basis.append(f"Stage B Hypothesis: {hyp_pct:.1%} (Δ_PL {hyp_pl:+.2f})")
    if feas_pct is not None and feas_pl is not None:
        basis.append(f"Stage B Feasibility: {feas_pct:.1%} (Δ_PL {feas_pl:+.2f})")
    if comparison is not None and comparison.hypothesis_stats.advantage_ratio is not None:
        basis.append(
            f"Stage C Anchors: Hyp {comparison.hypothesis_stats.wins}W/"
            f"{comparison.hypothesis_stats.losses}L/{comparison.hypothesis_stats.ties}T"
        )
    if total_blockers:
        basis.append(f"Stage 1 blocking risks: {total_blockers} ({high_blockers} high)")

    if hyp is None or feas is None:
        return _make_verdict(
            "UNSCORED",
            "One or both official Stage 1 axes failed validation; resolve extraction or model errors first.",
            "官方双轴存在无效评分，请先排查提取或模型输出异常后再定档。",
            basis,
        )

    # 1. REJECT: clear failure on either official axis, weak on both, cohort/anchor collapse, or severe blocking flaws.
    axis_floor_reject = hyp == 1 or feas == 1 or (hyp <= 2 and feas <= 2)
    reject_triggers: list[str] = []

    if hyp == 2 and feas >= 3:
        if high_blockers >= 2:
            reject_triggers.append(f"2/4 hypothesis with {high_blockers} high-severity Stage 1 blockers")
        if hyp_pct is not None and hyp_pct < 0.35:
            reject_triggers.append(f"2/4 hypothesis trailing cohort ({hyp_pct:.1%} < 35%)")
        if hyp_ci is not None and hyp_ci[1] < 0.0:
            reject_triggers.append(
                f"2/4 hypothesis significantly below cohort (90% CI upper {hyp_ci[1]:+.2f} < 0)"
            )
        if hyp_wins == 0 and hyp_losses >= 2:
            reject_triggers.append(f"2/4 hypothesis lost Stage C anchors ({hyp_wins}W/{hyp_losses}L)")
    elif hyp == 3 and feas == 2:
        if high_blockers >= 2:
            reject_triggers.append(f"2/4 feasibility with {high_blockers} high-severity Stage 1 blockers")
        if hyp_pct is not None and hyp_pct < 0.40:
            reject_triggers.append(f"2/4 feasibility with weak hypothesis standing ({hyp_pct:.1%} < 40%)")
        if feas_pct is not None and feas_pct < 0.25:
            reject_triggers.append(
                f"2/4 feasibility bottom-quartile cohort standing ({feas_pct:.1%} < 25%)"
            )
    elif hyp == 3 and feas == 3:
        if (
            hyp_pct is not None
            and hyp_pct < 0.20
            and ((feas_pct is not None and feas_pct < 0.30) or high_blockers >= 2)
        ):
            collapse_factors: list[str] = []
            if feas_pct is not None and feas_pct < 0.30:
                collapse_factors.append(f"feasibility {feas_pct:.1%} < 30%")
            if high_blockers >= 2:
                collapse_factors.append(f"{high_blockers} high-severity Stage 1 blockers")
            reject_triggers.append(
                f"bottom-20% hypothesis cohort collapse ({hyp_pct:.1%}) with {' and '.join(collapse_factors)}"
            )
    elif hyp == 4 and feas == 2:
        if high_blockers >= 3 and (feas_pct is None or feas_pct < 0.25):
            cohort_note = (
                f" and bottom-quartile feasibility ({feas_pct:.1%} < 25%)"
                if feas_pct is not None
                else ""
            )
            reject_triggers.append(
                f"2/4 feasibility overwhelmed by {high_blockers} high-severity Stage 1 blockers{cohort_note}"
            )

    if (
        not axis_floor_reject
        and not reject_triggers
        and hyp <= 3
        and feas <= 3
        and hyp_pct is None
        and high_blockers >= 3
    ):
        reject_triggers.append(
            f"standalone audit accumulated {high_blockers} high-severity Stage 1 blockers"
        )

    if axis_floor_reject or reject_triggers:
        if reject_triggers:
            basis.append(f"Reject trigger: {'; '.join(reject_triggers)}")
        return _make_verdict(
            "REJECT",
            "Core hypothesis impact or 7-week conclusion feasibility falls below the Stage 1 bar; major rework needed.",
            "核心假设价值或 7 周结论可行性低于 Stage 1 门槛，建议大改后再投。",
            basis,
        )

    # 2. STRONG_PASS: top-tier primary hypothesis + solid feasibility + supportive peer standing (when audited).
    if hyp == 4 and feas >= 3:
        if hyp_pct is not None:
            strong_hyp_cohort = hyp_pct >= 0.70 or (hyp_ci is not None and hyp_ci[0] > 0.0)
            solid_feas_cohort = (
                feas_pct is None
                or feas_pct >= 0.50
                or (feas_pl is not None and feas_pl >= 0.0)
            )
            if strong_hyp_cohort and solid_feas_cohort:
                return _make_verdict(
                    "STRONG_PASS",
                    "Top-tier 4/4 hypothesis with solid 7-week feasibility and strong same-track standing; Stage 2 ready.",
                    "主轴 4/4 且同赛道盲排领先、7 周可行性稳健，具备稳进 Stage 2 的第一梯队实力。",
                    basis,
                )
            return _make_verdict(
                "PASS",
                "Strong 4/4 hypothesis merits Stage 2, but below-median feasibility standing warrants closing key blockers.",
                "主轴 4/4 足够过线，但可行性同行站位偏弱，建议优先修补 Stage 1 硬伤以稳住 Stage 2。",
                basis,
            )
        if feas == 4 or high_blockers <= 1:
            return _make_verdict(
                "STRONG_PASS",
                "Top-tier 4/4 hypothesis with clear 7-week testability and minimal blocking flaws; Stage 2 ready.",
                "主轴 4/4 且 7 周验证路径清晰、阻断性硬伤极少，具备强通过水准。",
                basis,
            )
        return _make_verdict(
            "PASS",
            "Strong 4/4 hypothesis merits Stage 2, but multiple high-severity blockers should be tightened first.",
            "主轴 4/4 具备通过实力，但存在多项高风险 Stage 1 硬伤，建议投稿前先收紧。",
            basis,
        )

    # 3. PASS: solid 3/4 hypothesis backed by very strong 4/4 feasibility, or 3/3 lifted by top-tier dual-axis peer standing.
    if hyp == 3 and feas == 4 and (hyp_pct is None or hyp_pct >= 0.50):
        return _make_verdict(
            "PASS",
            "Solid hypothesis paired with very strong 7-week execution readiness; competitive for Stage 2 invitation.",
            "假设扎实且 7 周结论可行性极强，整体达到 Stage 1 通过水准。",
            basis,
        )
    if (
        hyp == 3
        and feas == 3
        and hyp_pct is not None
        and feas_pct is not None
        and hyp_pct >= 0.70
        and feas_pct >= 0.60
    ):
        return _make_verdict(
            "PASS",
            "Consistent 3/4 ratings reinforced by upper-tier dual-axis same-track peer standing; competitive for Stage 2.",
            "双轴 3/4 且同赛道盲排双双位居前列，具备进入 Stage 2 的竞争力。",
            basis,
        )

    # 4. BORDERLINE: mid-pack 3/3 without top cohort separation, 4/2 high-upside/high-risk, 2/3-4 narrow-scope, or 3/2.
    if hyp == 4 and feas == 2:
        return _make_verdict(
            "BORDERLINE",
            "Compelling 4/4 hypothesis held back by limited 7-week feasibility; resolve blocking flaws before submission.",
            "主轴 4/4 很有吸引力，但 7 周可行性仅 2/4 拖后腿，务必先补齐关键硬伤。",
            basis,
        )
    if hyp == 2 and feas >= 3:
        return _make_verdict(
            "BORDERLINE",
            "Feasible 7-week plan, but the core hypothesis needs sharper originality and broader community motivation.",
            "7 周可行性尚可，但核心假设吸引力不足（2/4），建议强化科学增量与动机。",
            basis,
        )
    return _make_verdict(
        "BORDERLINE",
        "Mid-pack Stage 1 standing with notable blocking risks or peer-anchor gaps; sharpen differentiation before submission.",
        "处于过线边缘档位，存在明显硬伤或同赛道区分度不足，建议先堵硬伤再投。",
        basis,
    )


def resolve_stage1_verdict(review: Stage1Review) -> Stage1Verdict:
    """Return the stored verdict or compute it deterministically for legacy saved JSON reviews."""
    if review.stage1_verdict is not None:
        return review.stage1_verdict
    return compute_stage1_verdict(
        review.value_of_hypothesis,
        review.feasibility_of_conclusion,
        listwise=review.listwise,
        comparison=review.comparison,
        scientific_risks=review.scientific_risks,
    )


def _make_verdict(
    tier: Stage1VerdictTier, summary_en: str, summary_zh: str, basis: list[str]
) -> Stage1Verdict:
    label_en, label_zh = _TIER_LABELS[tier]
    return Stage1Verdict(
        tier=tier,
        label_en=label_en,
        label_zh=label_zh,
        summary_en=summary_en,
        summary_zh=summary_zh,
        basis=basis,
    )
