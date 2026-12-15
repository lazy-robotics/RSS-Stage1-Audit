"""Verify bilingual Markdown and vector PDF reporting for multi-sample panels and listwise rankings."""

from pathlib import Path

import pytest
from pypdf import PdfReader

from rss_stage1_audit.protocol import ExecutionMode
from rss_stage1_audit.reporting.markdown import render_markdown
from rss_stage1_audit.reporting.pdf import render_pdf
from rss_stage1_audit.review.verdict import compute_stage1_verdict, resolve_stage1_verdict
from rss_stage1_audit.schema import (
    AxisComparisonStats,
    AxisReview,
    AxisVoteSummary,
    CharterItem,
    ComparisonSummary,
    ContributionProfile,
    ContributionType,
    HypothesisCard,
    ListwiseAxisSummary,
    ListwiseSummary,
    PairwiseAxisOutcome,
    PairwisePeerResult,
    PanelSummary,
    ProtocolAudit,
    RoleReview,
    ScientificRisk,
    Stage1Review,
)

BANNED_STRINGS = ("P(Accept)", "实验充分度", "Clarity", "experiments")


def _axis(axis_name: str, score: int, justification: str) -> AxisReview:
    return AxisReview.model_validate(
        {
            "status": "SCORED",
            "score": score,
            "justification": justification,
            "evidence_quotes": ["force-synchronized visuomotor rollout"],
            "counterarguments": ["Held-out object geometry needs Stage 2 verification."],
            "why_not_higher": "" if score == 4 else "One transfer regime remains open.",
        },
        context={"axis": axis_name},
    )


def _build_v2_review(
    *,
    panel_summary: PanelSummary | None = None,
    listwise: ListwiseSummary | None = None,
) -> Stage1Review:
    models = ["model-alpha", "model-beta"]
    adv_hyp = AxisVoteSummary(
        scores=[4, 4, 4, 3, 4, 4],
        median=4.0,
        mean=3.8333,
        min_score=3,
        max_score=4,
        agreement_ratio=0.8333,
    )
    adv_feas = AxisVoteSummary(
        scores=[3, 4, 3, 3, 3, 4],
        median=3.0,
        mean=3.3333,
        min_score=3,
        max_score=4,
        agreement_ratio=0.6667,
    )
    sk_hyp = AxisVoteSummary(
        scores=[2, 3, 2, 2, 3, 2],
        median=2.0,
        mean=2.3333,
        min_score=2,
        max_score=3,
        agreement_ratio=0.6667,
    )
    sk_feas = AxisVoteSummary(
        scores=[3, 2, 3, 3, 2, 3],
        median=3.0,
        mean=2.6667,
        min_score=2,
        max_score=3,
        agreement_ratio=0.6667,
    )
    ch_hyp = AxisVoteSummary(
        scores=[4, 3, 4, 3, 4, 3],
        median=3.5,
        mean=3.5,
        min_score=3,
        max_score=4,
        agreement_ratio=0.5,
    )
    ch_feas = AxisVoteSummary(
        scores=[3, 3, 3, 4, 3, 3],
        median=3.0,
        mean=3.1667,
        min_score=3,
        max_score=4,
        agreement_ratio=0.8333,
    )
    default_panel = PanelSummary(
        runs_per_model=3,
        panel_models=models,
        advocate_hypothesis=adv_hyp,
        advocate_feasibility=adv_feas,
        skeptic_hypothesis=sk_hyp,
        skeptic_feasibility=sk_feas,
        chair_hypothesis=ch_hyp,
        chair_feasibility=ch_feas,
    )

    candidate_id = "cand-rss-01"
    default_listwise = ListwiseSummary(
        view="extractive",
        cohort_tier="full_cohort",
        n_papers=6,
        hypothesis=ListwiseAxisSummary(
            axis="value_of_hypothesis",
            permutations=3,
            valid_permutations=3,
            candidate_ranks=[1, 2, 2],
            mean_rank=1.6667,
            rank_std=0.4714,
            rank_percentile=0.8667,
            top_quartile_rate=1.0,
            mean_kendall_tau=0.8667,
            pl_theta_candidate=0.72,
            pl_margin=0.62,
            pl_margin_ci90=(0.21, 1.03),
            borda_order=[candidate_id, "peer-01", "peer-02", "peer-03", "peer-04", "peer-05"],
            peer_order_by_pl=["peer-01", "peer-02", "peer-03", "peer-04", "peer-05"],
            per_paper_mean_rank={
                candidate_id: 1.6667,
                "peer-01": 2.0,
                "peer-02": 3.0,
                "peer-03": 4.0,
                "peer-04": 4.6667,
                "peer-05": 5.6667,
            },
            per_paper_theta={
                candidate_id: 0.72,
                "peer-01": 0.45,
                "peer-02": 0.12,
                "peer-03": -0.21,
                "peer-04": -0.44,
                "peer-05": -0.64,
            },
        ),
        feasibility=ListwiseAxisSummary(
            axis="feasibility_of_conclusion",
            permutations=3,
            valid_permutations=3,
            candidate_ranks=[2, 2, 3],
            mean_rank=2.3333,
            rank_std=0.4714,
            rank_percentile=0.7333,
            top_quartile_rate=0.6667,
            mean_kendall_tau=0.7333,
            pl_theta_candidate=0.24,
            pl_margin=-0.14,
            pl_margin_ci90=(-0.42, 0.18),
            borda_order=["peer-01", candidate_id, "peer-02", "peer-04", "peer-03", "peer-05"],
            peer_order_by_pl=["peer-01", "peer-02", "peer-04", "peer-03", "peer-05"],
            per_paper_mean_rank={
                "peer-01": 1.3333,
                candidate_id: 2.3333,
                "peer-02": 2.6667,
                "peer-04": 4.0,
                "peer-03": 4.6667,
                "peer-05": 6.0,
            },
            per_paper_theta={
                "peer-01": 0.68,
                candidate_id: 0.24,
                "peer-02": 0.15,
                "peer-04": -0.18,
                "peer-03": -0.35,
                "peer-05": -0.54,
            },
        ),
    )

    comparison = ComparisonSummary(
        view="extractive",
        cohort_tier="full_cohort",
        k_peers=5,
        hypothesis_stats=AxisComparisonStats(
            wins=4, losses=1, ties=0, unstable_or_insufficient=0, incomparable=0,
        ),
        feasibility_stats=AxisComparisonStats(
            wins=2, losses=1, ties=2, unstable_or_insufficient=0, incomparable=0,
        ),
        swap_flip_rate=0.1,
        selected_anchors=["peer-01", "peer-02"],
        peer_results=[
            PairwisePeerResult(
                peer_id="peer-01",
                peer_title="Contact-rich diffusion baseline",
                peer_track="learned_policy",
                hypothesis_outcome=PairwiseAxisOutcome.A_STRONGER,
                feasibility_outcome=PairwiseAxisOutcome.EQUIVALENT,
                hypothesis_swap_consistent=True,
                feasibility_swap_consistent=True,
                summary="Candidate isolates contact contribution cleanly under matched capacity.",
            ),
            PairwisePeerResult(
                peer_id="peer-02",
                peer_title="Visuomotor impedance control",
                peer_track="learned_policy",
                hypothesis_outcome=PairwiseAxisOutcome.A_STRONGER,
                feasibility_outcome=PairwiseAxisOutcome.A_STRONGER,
                hypothesis_swap_consistent=True,
                feasibility_swap_consistent=True,
                summary="Candidate defines a sharper falsification criterion for 7-week validation.",
            ),
        ],
    )

    blocking_risk = ScientificRisk(
        category="temporal_leakage",
        severity="high",
        stage="stage1_blocking",
        title="Sensor clock offset",
        detail="Verify force packets precede action timestamps in logged rollouts.",
        evidence_quote="force-synchronized visuomotor rollout",
    )
    routine_risk = ScientificRisk(
        category="statistical_validity",
        severity="medium",
        stage="stage2_routine",
        title="Multi-seed rollout audit",
        detail="Complete five training seeds across held-out objects during Stage 2.",
        evidence_quote="force-synchronized visuomotor rollout",
    )

    role_reviews = [
        RoleReview(
            role_name="Advocate",
            model=models[0],
            value_of_hypothesis=_axis("value_of_hypothesis", 4, "Broad robotics reuse regardless of outcome."),
            feasibility_of_conclusion=_axis("feasibility_of_conclusion", 3, "Decisive protocol within 7 weeks."),
            scientific_risks=[],
            key_strengths=["Sharp negative-result falsification margin"],
            notes="Strong conceptual isolation of tactile sensing.",
        ),
        RoleReview(
            role_name="Skeptic",
            model=models[1],
            value_of_hypothesis=_axis("value_of_hypothesis", 2, "Scope could be broadened across tasks."),
            feasibility_of_conclusion=_axis("feasibility_of_conclusion", 3, "Clock audit required first."),
            scientific_risks=[blocking_risk, routine_risk],
            key_strengths=["Concrete equivalence bound"],
            notes="Check timestamp synchronization before scaling trials.",
        ),
        RoleReview(
            role_name="Area Chair",
            model=models[0],
            value_of_hypothesis=_axis("value_of_hypothesis", 3, "Adjudicated on panel median across runs."),
            feasibility_of_conclusion=_axis("feasibility_of_conclusion", 3, "Tractable within the 7-week window."),
            scientific_risks=[],
            key_strengths=["Clear hypothesis framing"],
            notes="Multi-sample panel agrees on feasibility; hypothesis value sits between 3 and 4.",
        ),
    ]

    charter = [
        CharterItem(
            hypothesis_link="Tactile contact does not reduce manipulation drift on held-out objects.",
            scientific_risk="Sensor clock offset",
            required_action="Audit hardware timestamp alignment",
            motivation="Eliminate temporal leakage between tactile and proprioceptive streams.",
            controlled_variables=["sensor frequency", "policy checkpoint"],
            measurement="Max inter-stream skew in milliseconds",
            positive_interpretation="Skew remains below 1 ms across all trials.",
            negative_interpretation="Skew exceeds 5 ms and invalidates prior signal.",
            inconclusive_condition="Intermittent USB drops obscure alignment.",
            estimated_days=10,
            fallback_plan="Replay hardware-triggered sync pulse logs.",
        ),
        CharterItem(
            hypothesis_link="Tactile contact does not reduce manipulation drift on held-out objects.",
            scientific_risk="Multi-seed rollout audit",
            required_action="Run capacity-matched multi-seed evaluation",
            motivation="Separate tactile signal gain from model parameter count.",
            controlled_variables=["parameter budget", "object split", "random seed"],
            measurement="95% confidence interval for drift delta (mm)",
            positive_interpretation="Interval lies strictly inside the 2 mm equivalence margin.",
            negative_interpretation="Contact reduces drift by more than 2 mm.",
            inconclusive_condition="Interval straddles the 2 mm boundary.",
            estimated_days=21,
            fallback_plan="Increase rollout budget on the two highest-variance objects.",
        ),
        CharterItem(
            hypothesis_link="Tactile contact does not reduce manipulation drift on held-out objects.",
            scientific_risk="Multi-seed rollout audit",
            required_action="Release falsification dossier and replay traces",
            motivation="Enable independent verification by the robotics community.",
            controlled_variables=["evaluation harness", "hardware calibration"],
            measurement="Reproducibility delta on held-out replay suite",
            positive_interpretation="Independent replay reproduces drift within 0.3 mm.",
            negative_interpretation="Replay diverges due to unlogged calibration shift.",
            inconclusive_condition="Missing calibration logs for one object subset.",
            estimated_days=14,
            fallback_plan="Publish raw sensor bags alongside summary scripts.",
        ),
    ]

    return Stage1Review(
        candidate_id=candidate_id,
        candidate_title="Contact Sensing Under Capacity-Matched Visuomotor Policies",
        contribution_profile=ContributionProfile(
            primary_type=ContributionType.LEARNED_POLICY,
            embodiment="7-DoF tabletop manipulator",
            validation_paradigm="Controlled real-robot equivalence study",
            keywords=["tactile", "visuomotor", "imitation"],
        ),
        hypothesis_card=HypothesisCard(
            core_hypothesis="Tactile contact does not reduce manipulation drift on held-out objects.",
            falsification_criterion="Contact reduces mean drift by more than 2 mm on held-out objects.",
            negative_result_value="Prevents unnecessary tactile instrumentation for quasi-static tasks.",
            impact_scope="broad_robotics_community",
            adoption_potential_summary="Directly informs hardware budgets for visuomotor imitation stacks.",
        ),
        value_of_hypothesis=_axis(
            "value_of_hypothesis", 3,
            "Value of Hypothesis — Advocate [4, 4, 4, 3, 4, 4] vs Skeptic [2, 3, 2, 2, 3, 2] → Area Chair [4, 3, 4, 3, 4, 3].",
        ),
        feasibility_of_conclusion=_axis(
            "feasibility_of_conclusion", 3,
            "Feasibility of Conclusion — Panel reaches strong consensus at 3/4 within 7 weeks.",
        ),
        role_reviews=role_reviews,
        panel_summary=default_panel if panel_summary is None else panel_summary,
        model_disagreements=[
            "Value of Hypothesis — Advocate [4, 4, 4, 3, 4, 4] vs Skeptic [2, 3, 2, 2, 3, 2] → Area Chair [4, 3, 4, 3, 4, 3] (adjudicated 3)."
        ],
        scientific_risks=[blocking_risk, routine_risk],
        deterministic_checks=["Checked 17/20 = 85.0% against reported table summary."],
        comparison=comparison,
        stress_test_comparison=None,
        listwise=default_listwise if listwise is None else listwise,
        extension_charter=charter,
        audit=ProtocolAudit(
            execution_mode=ExecutionMode.LOCAL_OFFLINE,
            blinding_passed=True,
            extraction_valid=True,
            candidate_page_count=5,
            page_budget_warning=None,
            cohort_audited=True,
            cohort_mean_similarity=0.7825,
            models_used=models,
            images_delivered_by_model={m: True for m in models},
            warnings=[],
            notes=["Multi-sample panel (2 models × 3 runs) and 3-permutation listwise cohort audit."],
        ),
    )


def _extract_pdf_text(pdf_path: Path) -> tuple[int, str]:
    with pdf_path.open("rb") as fh:
        reader = PdfReader(fh)
        pages = list(reader.pages)
        return len(pages), "\n".join(page.extract_text() or "" for page in pages)


@pytest.mark.parametrize("lang", ["zh", "en"])
def test_markdown_and_pdf_render_panel_and_listwise_v2(tmp_path: Path, lang: str) -> None:
    review = _build_v2_review()
    record = review.model_dump_json()
    assert Stage1Review.model_validate_json(record) == review

    md = render_markdown(review, lang=lang)
    for blob in (record, md):
        for banned in BANNED_STRINGS:
            assert banned not in blob

    if lang == "zh":
        assert "2 个模型 × 3 轮" in md
        assert "## 多样本评审投票分布" in md
        assert "支持方" in md and "质疑方" in md and "领域主席" in md
        assert "平均位次 1.67 / 6（同赛道百分位 86.7% · Δ_PL +0.62）· 逐轮 [1, 2, 2] · Kendall τ = 0.87" in md
        assert "平均位次 2.33 / 6（同赛道百分位 73.3% · Δ_PL -0.14）· 逐轮 [2, 2, 3] · Kendall τ = 0.73" in md
        assert "## 同赛道双轴多轮排序" in md
        assert "同赛道百分位" in md
        assert "Plackett-Luce 优势 Δ_PL" in md
        assert "PL θ (假设 / 可行)" in md
        assert "**cand-rss-01** (本稿)" in md
        assert "Stage C 锚点数: 2" in md
        assert "Plackett-Luce" in md
    else:
        assert "2 models × 3 runs" in md
        assert "## Multi-sample panel vote distribution" in md
        assert "Advocate" in md and "Skeptic" in md and "Area Chair" in md
        assert "Mean rank 1.67 / 6 (Peer pct 86.7% · Δ_PL +0.62) · Perms [1, 2, 2] · Kendall τ = 0.87" in md
        assert "Mean rank 2.33 / 6 (Peer pct 73.3% · Δ_PL -0.14) · Perms [2, 2, 3] · Kendall τ = 0.73" in md
        assert "## Same-track dual-axis listwise ranking" in md
        assert "Peer percentile" in md
        assert "PL margin Δ_PL" in md
        assert "PL θ (Hyp / Feas)" in md
        assert "**cand-rss-01** (Candidate)" in md
        assert "Stage C anchors: 2" in md
        assert "Plackett-Luce" in md

    # Common multi-sample & listwise numeric evidence checks
    assert "[4, 4, 4, 3, 4, 4]" in md
    assert "83.3%" in md
    assert "3–4" in md
    assert "n_papers = 6" in md
    assert "full_cohort" in md
    assert "extractive" in md
    assert "1.67 ± 0.47" in md
    assert "86.7%" in md and "73.3%" in md
    assert "[+0.21, +1.03]" in md and "[-0.42, +0.18]" in md
    assert "90% CI" in md
    assert "+0.72 / +0.24" in md
    assert "+0.45 / +0.68" in md
    assert "100.0%" in md
    assert "66.7%" in md
    assert "peer-01" in md and "peer-05" in md

    pdf_a = render_pdf(review, tmp_path / f"report_{lang}_a.pdf", lang=lang)
    pdf_b = render_pdf(review, tmp_path / f"report_{lang}_b.pdf", lang=lang)
    assert pdf_a.stat().st_size > 10_000
    assert pdf_a.read_bytes() == pdf_b.read_bytes()

    page_count, pdf_text = _extract_pdf_text(pdf_a)
    assert page_count >= 2
    for banned in BANNED_STRINGS:
        assert banned not in pdf_text

    if lang == "zh":
        assert "多样本评审投票分布" in pdf_text
        assert "同赛道双轴多轮排序" in pdf_text
        assert "同赛道百分位 86.7%" in pdf_text
        assert "同赛道百分位 73.3%" in pdf_text
        assert "Stage C 锚点数: 2" in pdf_text
        assert "七周扩展计划" in pdf_text
    else:
        assert "Multi-sample panel vote distribution" in pdf_text
        assert "Same-track dual-axis listwise ranking" in pdf_text
        assert "Peer pct 86.7%" in pdf_text
        assert "Peer pct 73.3%" in pdf_text
        assert "Stage C anchors: 2" in pdf_text
        assert "7-week Extension Charter" in pdf_text

    assert "[4, 4, 4, 3, 4, 4]" in pdf_text
    assert "1.67" in pdf_text
    assert "2.33" in pdf_text
    assert "Kendall" in pdf_text and "0.87" in pdf_text and "0.73" in pdf_text
    assert "Δ_PL +0.62" in pdf_text and "[+0.21, +1.03]" in pdf_text
    assert "Δ_PL -0.14" in pdf_text and "[-0.42, +0.18]" in pdf_text
    assert "100.0%" in pdf_text and "66.7%" in pdf_text


@pytest.mark.parametrize("lang", ["zh", "en"])
def test_single_sample_panel_does_not_emit_multi_sample_block(tmp_path: Path, lang: str) -> None:
    single = AxisVoteSummary(
        scores=[3], median=3.0, mean=3.0, min_score=3, max_score=3, agreement_ratio=1.0,
    )
    single_panel = PanelSummary(
        runs_per_model=1,
        panel_models=["model-alpha"],
        advocate_hypothesis=single,
        advocate_feasibility=single,
        skeptic_hypothesis=single,
        skeptic_feasibility=single,
        chair_hypothesis=single,
        chair_feasibility=single,
    )
    review = _build_v2_review(panel_summary=single_panel)
    review = review.model_copy(update={"listwise": None})

    md = render_markdown(review, lang=lang)
    assert "## 多样本评审投票分布" not in md
    assert "## Multi-sample panel vote distribution" not in md
    assert "## 同赛道双轴多轮排序" not in md
    assert "## Same-track dual-axis listwise ranking" not in md

    pdf_path = render_pdf(review, tmp_path / f"single_{lang}.pdf", lang=lang)
    assert pdf_path.stat().st_size > 10_000
    _, pdf_text = _extract_pdf_text(pdf_path)
    assert "多样本评审投票分布" not in pdf_text
    assert "Multi-sample panel vote distribution" not in pdf_text


@pytest.mark.parametrize("lang", ["zh", "en"])
def test_empty_listwise_permutations_render_gracefully(tmp_path: Path, lang: str) -> None:
    empty_lw = ListwiseSummary(
        view="full",
        cohort_tier="small_cohort",
        n_papers=4,
        hypothesis=ListwiseAxisSummary(
            axis="value_of_hypothesis", permutations=3, valid_permutations=0,
        ),
        feasibility=ListwiseAxisSummary(
            axis="feasibility_of_conclusion", permutations=3, valid_permutations=0,
        ),
    )
    review = _build_v2_review(listwise=empty_lw)

    md = render_markdown(review, lang=lang)
    for banned in BANNED_STRINGS:
        assert banned not in md
    assert "0 / 3" in md
    assert "0/3" in md

    pdf_path = render_pdf(review, tmp_path / f"empty_lw_{lang}.pdf", lang=lang)
    assert pdf_path.stat().st_size > 10_000
    page_count, pdf_text = _extract_pdf_text(pdf_path)
    assert page_count >= 2
    for banned in BANNED_STRINGS:
        assert banned not in pdf_text
    assert "0 / 3" in pdf_text


@pytest.mark.parametrize("lang", ["zh", "en"])
def test_listwise_without_pl_fields_omits_theta_column_and_anchors(tmp_path: Path, lang: str) -> None:
    base = _build_v2_review()
    assert base.listwise is not None and base.comparison is not None
    legacy_lw = base.listwise.model_copy(
        update={
            "hypothesis": base.listwise.hypothesis.model_copy(
                update={
                    "rank_percentile": None,
                    "pl_theta_candidate": None,
                    "pl_margin": None,
                    "pl_margin_ci90": None,
                    "peer_order_by_pl": [],
                    "per_paper_theta": {},
                }
            ),
            "feasibility": base.listwise.feasibility.model_copy(
                update={
                    "rank_percentile": None,
                    "pl_theta_candidate": None,
                    "pl_margin": None,
                    "pl_margin_ci90": None,
                    "peer_order_by_pl": [],
                    "per_paper_theta": {},
                }
            ),
        }
    )
    legacy_comp = base.comparison.model_copy(update={"selected_anchors": []})
    review = base.model_copy(update={"listwise": legacy_lw, "comparison": legacy_comp})

    md = render_markdown(review, lang=lang)
    for banned in BANNED_STRINGS:
        assert banned not in md
    assert "PL θ" not in md
    assert "Stage C 锚点数" not in md and "Stage C anchors" not in md
    if lang == "zh":
        assert "平均位次 1.67 / 6 · 逐轮 [1, 2, 2] · Kendall τ = 0.87" in md
    else:
        assert "Mean rank 1.67 / 6 · Perms [1, 2, 2] · Kendall τ = 0.87" in md

    pdf_path = render_pdf(review, tmp_path / f"legacy_{lang}.pdf", lang=lang)
    assert pdf_path.stat().st_size > 10_000
    _, pdf_text = _extract_pdf_text(pdf_path)
    for banned in BANNED_STRINGS:
        assert banned not in pdf_text
    assert "Δ_PL" not in pdf_text
    assert "Stage C 锚点数" not in pdf_text and "Stage C anchors" not in pdf_text


def test_deterministic_stage1_verdict_tiers_with_and_without_cohort() -> None:
    base = _build_v2_review()
    assert base.listwise is not None

    # 1. STRONG_PASS: 4/4 hyp + 3/4 feas + upper-tier dual-axis peer standing.
    lw_strong = base.listwise.model_copy(
        update={
            "hypothesis": base.listwise.hypothesis.model_copy(
                update={"rank_percentile": 0.9, "pl_margin": 4.2, "pl_margin_ci90": (2.1, 6.3)}
            ),
            "feasibility": base.listwise.feasibility.model_copy(
                update={"rank_percentile": 0.8, "pl_margin": 2.5, "pl_margin_ci90": (1.0, 4.0)}
            ),
        }
    )
    v_strong = compute_stage1_verdict(
        _axis("value_of_hypothesis", 4, "Strong."),
        _axis("feasibility_of_conclusion", 3, "Good."),
        listwise=lw_strong,
    )
    assert v_strong.tier == "STRONG_PASS" and v_strong.label_zh == "强通过" and v_strong.label_en == "Strong Pass"

    # 2. PASS: 4/4 hyp + 3/4 feas, but weak Feasibility cohort standing caps Strong Pass -> Pass.
    lw_feas_weak = lw_strong.model_copy(
        update={
            "feasibility": base.listwise.feasibility.model_copy(
                update={"rank_percentile": 0.3, "pl_margin": -2.4, "pl_margin_ci90": (-3.4, -1.5)}
            )
        }
    )
    v_pass = compute_stage1_verdict(
        _axis("value_of_hypothesis", 4, "Strong."),
        _axis("feasibility_of_conclusion", 3, "Good."),
        listwise=lw_feas_weak,
    )
    assert v_pass.tier == "PASS" and v_pass.label_zh == "通过" and v_pass.label_en == "Pass"

    # 3. BORDERLINE: mid-pack 3/3 without top-tier cohort override.
    lw_mid = base.listwise.model_copy(
        update={
            "hypothesis": base.listwise.hypothesis.model_copy(update={"rank_percentile": 0.55, "pl_margin": 0.2}),
            "feasibility": base.listwise.feasibility.model_copy(update={"rank_percentile": 0.50, "pl_margin": -0.1}),
        }
    )
    v_border = compute_stage1_verdict(
        _axis("value_of_hypothesis", 3, "Solid."),
        _axis("feasibility_of_conclusion", 3, "Good."),
        listwise=lw_mid,
    )
    assert v_border.tier == "BORDERLINE" and v_border.label_zh == "边缘" and v_border.label_en == "Borderline"

    # 4. REJECT: 1 on either axis or <=2 on both.
    v_reject = compute_stage1_verdict(
        _axis("value_of_hypothesis", 1, "Weak."),
        _axis("feasibility_of_conclusion", 2, "Limited."),
    )
    assert v_reject.tier == "REJECT" and v_reject.label_zh == "拒稿" and v_reject.label_en == "Reject"

    # 5. UNSCORED when an axis is invalid.
    invalid_axis = AxisReview.model_validate(
        {"status": "INVALID", "score": None, "justification": "Parse failed."},
        context={"axis": "value_of_hypothesis"},
    )
    v_unscored = compute_stage1_verdict(invalid_axis, _axis("feasibility_of_conclusion", 3, "Good."))
    assert v_unscored.tier == "UNSCORED" and v_unscored.label_zh == "未定档"


@pytest.mark.parametrize("lang", ["zh", "en"])
def test_stage1_verdict_renders_in_markdown_and_pdf_for_legacy_json(tmp_path: Path, lang: str) -> None:
    review = _build_v2_review().model_copy(update={"stage1_verdict": None})
    verdict = resolve_stage1_verdict(review)
    assert verdict.tier == "PASS"

    md = render_markdown(review, lang=lang)
    pdf_path = render_pdf(review, tmp_path / f"verdict_{lang}.pdf", lang=lang)
    _, pdf_text = _extract_pdf_text(pdf_path)
    for content in (md, pdf_text):
        for banned in BANNED_STRINGS:
            assert banned not in content
        assert (verdict.label_zh if lang == "zh" else verdict.label_en) in content


def test_english_pdf_ignores_zh_only_verdict_fields_for_cjk_font_check(tmp_path: Path) -> None:
    from rss_stage1_audit.reporting.pdf import _needs_cjk_font

    review = _build_v2_review()
    verdict = resolve_stage1_verdict(review)
    review = review.model_copy(update={"stage1_verdict": verdict})
    assert _needs_cjk_font(review, is_zh=False) is False
    assert _needs_cjk_font(review, is_zh=True) is True
    out = render_pdf(review, tmp_path / "en_no_cjk.pdf", lang="en")
    assert out.is_file() and out.stat().st_size > 10_000


def _make_high_risks(count: int, *, stage: str = "stage1_blocking") -> list[ScientificRisk]:
    return [
        ScientificRisk(
            category="temporal_leakage",
            severity="high",
            stage=stage,
            title=f"Blocking flaw {idx}",
            detail=f"Substantive methodological issue #{idx}.",
            evidence_quote="force-synchronized visuomotor rollout",
        )
        for idx in range(1, count + 1)
    ]


def _make_listwise(
    base: ListwiseSummary,
    *,
    hyp_pct: float | None = 0.50,
    hyp_pl: float | None = 0.0,
    hyp_ci: tuple[float, float] | None = (-0.5, 0.5),
    feas_pct: float | None = 0.50,
    feas_pl: float | None = 0.0,
) -> ListwiseSummary:
    return base.model_copy(
        update={
            "hypothesis": base.hypothesis.model_copy(
                update={
                    "rank_percentile": hyp_pct,
                    "pl_margin": hyp_pl,
                    "pl_margin_ci90": hyp_ci,
                }
            ),
            "feasibility": base.feasibility.model_copy(
                update={
                    "rank_percentile": feas_pct,
                    "pl_margin": feas_pl,
                }
            ),
        }
    )


def _make_comparison(base: ComparisonSummary, *, hyp_wins: int, hyp_losses: int, hyp_ties: int = 0) -> ComparisonSummary:
    return base.model_copy(
        update={
            "hypothesis_stats": AxisComparisonStats(
                wins=hyp_wins,
                losses=hyp_losses,
                ties=hyp_ties,
                unstable_or_insufficient=0,
                incomparable=0,
            )
        }
    )


def test_calibrated_reject_triggers_and_transparent_basis() -> None:
    base = _build_v2_review()
    assert base.listwise is not None and base.comparison is not None

    # 2/3 + 2 high-severity Stage 1 blockers -> REJECT.
    v = compute_stage1_verdict(
        _axis("value_of_hypothesis", 2, "Derivative."),
        _axis("feasibility_of_conclusion", 3, "Good."),
        scientific_risks=_make_high_risks(2),
    )
    assert v.tier == "REJECT"
    assert any("Reject trigger:" in item and "2 high-severity" in item for item in v.basis)

    # 2/3 + trailing hypothesis cohort percentile (< 0.35) -> REJECT.
    v = compute_stage1_verdict(
        _axis("value_of_hypothesis", 2, "Derivative."),
        _axis("feasibility_of_conclusion", 3, "Good."),
        listwise=_make_listwise(base.listwise, hyp_pct=0.20, hyp_pl=-1.8, hyp_ci=(-3.2, 0.1)),
    )
    assert v.tier == "REJECT"
    assert any("20.0% < 35%" in item for item in v.basis)

    # 2/3 + upper bound of 90% PL CI strictly below 0 -> REJECT.
    v = compute_stage1_verdict(
        _axis("value_of_hypothesis", 2, "Derivative."),
        _axis("feasibility_of_conclusion", 3, "Good."),
        listwise=_make_listwise(base.listwise, hyp_pct=0.40, hyp_pl=-1.7, hyp_ci=(-3.0, -0.4)),
    )
    assert v.tier == "REJECT"
    assert any("90% CI upper -0.40 < 0" in item for item in v.basis)

    # 2/3 + 0W/2L Stage C anchors -> REJECT.
    v = compute_stage1_verdict(
        _axis("value_of_hypothesis", 2, "Derivative."),
        _axis("feasibility_of_conclusion", 3, "Good."),
        listwise=_make_listwise(base.listwise, hyp_pct=0.45, hyp_pl=-0.2, hyp_ci=(-0.5, 0.8)),
        comparison=_make_comparison(base.comparison, hyp_wins=0, hyp_losses=2),
    )
    assert v.tier == "REJECT"
    assert any("0W/2L" in item and "Reject trigger:" in item for item in v.basis)

    # 3/2 standalone + 2 high blockers -> REJECT.
    v = compute_stage1_verdict(
        _axis("value_of_hypothesis", 3, "Interesting."),
        _axis("feasibility_of_conclusion", 2, "Limited."),
        scientific_risks=_make_high_risks(2),
    )
    assert v.tier == "REJECT"
    assert any("2/4 feasibility with 2 high-severity" in item for item in v.basis)

    # 3/2 + bottom-quartile feasibility cohort (< 0.25) -> REJECT.
    v = compute_stage1_verdict(
        _axis("value_of_hypothesis", 3, "Interesting."),
        _axis("feasibility_of_conclusion", 2, "Limited."),
        listwise=_make_listwise(base.listwise, hyp_pct=0.50, feas_pct=0.20, feas_pl=-2.1),
    )
    assert v.tier == "REJECT"
    assert any("20.0% < 25%" in item for item in v.basis)

    # 3/3 + bottom-20% hypothesis cohort collapse paired with weak feasibility (< 0.30) -> REJECT.
    v = compute_stage1_verdict(
        _axis("value_of_hypothesis", 3, "Hedged 3."),
        _axis("feasibility_of_conclusion", 3, "Hedged 3."),
        listwise=_make_listwise(base.listwise, hyp_pct=0.15, hyp_pl=-2.5, feas_pct=0.25, feas_pl=-1.8),
    )
    assert v.tier == "REJECT"
    assert any("bottom-20% hypothesis cohort collapse" in item for item in v.basis)

    # 3/3 + bottom-20% hypothesis cohort collapse paired with >= 2 high blockers -> REJECT.
    v = compute_stage1_verdict(
        _axis("value_of_hypothesis", 3, "Hedged 3."),
        _axis("feasibility_of_conclusion", 3, "Hedged 3."),
        listwise=_make_listwise(base.listwise, hyp_pct=0.18, hyp_pl=-2.1, feas_pct=0.55, feas_pl=0.2),
        scientific_risks=_make_high_risks(2),
    )
    assert v.tier == "REJECT"
    assert any("bottom-20% hypothesis cohort collapse" in item for item in v.basis)

    # 3/3 standalone + 3 high-severity Stage 1 blockers -> REJECT.
    v = compute_stage1_verdict(
        _axis("value_of_hypothesis", 3, "Hedged 3."),
        _axis("feasibility_of_conclusion", 3, "Hedged 3."),
        scientific_risks=_make_high_risks(3),
    )
    assert v.tier == "REJECT"
    assert any("standalone audit accumulated 3 high-severity" in item for item in v.basis)

    # 4/2 standalone + 3 high blockers -> REJECT; also with feas_pct < 0.25 -> REJECT.
    v_42_standalone = compute_stage1_verdict(
        _axis("value_of_hypothesis", 4, "Ambitious."),
        _axis("feasibility_of_conclusion", 2, "Unworkable."),
        scientific_risks=_make_high_risks(3),
    )
    assert v_42_standalone.tier == "REJECT"
    assert any("overwhelmed by 3 high-severity" in item for item in v_42_standalone.basis)

    v_42_cohort = compute_stage1_verdict(
        _axis("value_of_hypothesis", 4, "Ambitious."),
        _axis("feasibility_of_conclusion", 2, "Unworkable."),
        listwise=_make_listwise(base.listwise, hyp_pct=0.75, feas_pct=0.20, feas_pl=-2.5),
        scientific_risks=_make_high_risks(3),
    )
    assert v_42_cohort.tier == "REJECT"


def test_calibrated_borderline_guardrails_do_not_over_reject() -> None:
    base = _build_v2_review()
    assert base.listwise is not None

    # Muninn-like guardrail: 3/3 with hyp_pct=0.40, feas_pct=0.233, high_blockers=4 stays BORDERLINE.
    v_muninn = compute_stage1_verdict(
        _axis("value_of_hypothesis", 3, "Solid."),
        _axis("feasibility_of_conclusion", 3, "Good."),
        listwise=_make_listwise(base.listwise, hyp_pct=0.40, hyp_pl=-0.4, feas_pct=0.233, feas_pl=-1.5),
        scientific_risks=_make_high_risks(4),
    )
    assert v_muninn.tier == "BORDERLINE"

    # CRAFT-like guardrail: 3/3 with hyp_pct=0.333, feas_pct=0.30 stays BORDERLINE.
    v_craft = compute_stage1_verdict(
        _axis("value_of_hypothesis", 3, "Solid."),
        _axis("feasibility_of_conclusion", 3, "Good."),
        listwise=_make_listwise(base.listwise, hyp_pct=0.333, hyp_pl=-0.6, feas_pct=0.30, feas_pl=-0.8),
    )
    assert v_craft.tier == "BORDERLINE"

    # 3/3 bottom-20% hypothesis alone without weak feasibility or >= 2 high blockers stays BORDERLINE.
    v_33_isolated = compute_stage1_verdict(
        _axis("value_of_hypothesis", 3, "Solid."),
        _axis("feasibility_of_conclusion", 3, "Good."),
        listwise=_make_listwise(base.listwise, hyp_pct=0.18, hyp_pl=-1.8, feas_pct=0.50, feas_pl=0.1),
        scientific_risks=_make_high_risks(1),
    )
    assert v_33_isolated.tier == "BORDERLINE"

    # 3/3 standalone with high-severity Stage 2 routine risks (not Stage 1 blocking) stays BORDERLINE.
    v_routine_only = compute_stage1_verdict(
        _axis("value_of_hypothesis", 3, "Solid."),
        _axis("feasibility_of_conclusion", 3, "Good."),
        scientific_risks=_make_high_risks(3, stage="stage2_routine"),
    )
    assert v_routine_only.tier == "BORDERLINE"

    # 2/3 standalone with 0 high blockers stays BORDERLINE.
    v_23_standalone = compute_stage1_verdict(
        _axis("value_of_hypothesis", 2, "Narrow."),
        _axis("feasibility_of_conclusion", 3, "Good."),
    )
    assert v_23_standalone.tier == "BORDERLINE"

    # 2/3 with mid cohort standing (hyp_pct=0.45, CI crossing 0) and 0 blockers stays BORDERLINE.
    v_23_mid = compute_stage1_verdict(
        _axis("value_of_hypothesis", 2, "Narrow."),
        _axis("feasibility_of_conclusion", 3, "Good."),
        listwise=_make_listwise(base.listwise, hyp_pct=0.45, hyp_pl=-0.2, hyp_ci=(-0.5, 0.8)),
    )
    assert v_23_mid.tier == "BORDERLINE"

    # 4/2 with 3 high blockers but non-bottom-quartile feasibility stays BORDERLINE.
    v_42_feasible = compute_stage1_verdict(
        _axis("value_of_hypothesis", 4, "Ambitious."),
        _axis("feasibility_of_conclusion", 2, "Tight."),
        listwise=_make_listwise(base.listwise, hyp_pct=0.80, feas_pct=0.40, feas_pl=-0.3),
        scientific_risks=_make_high_risks(3),
    )
    assert v_42_feasible.tier == "BORDERLINE"


def test_skeptic_and_area_chair_prompts_enforce_low_end_score_prose_consistency() -> None:
    from rss_stage1_audit.review.roles import _ADVOCATE, _AREA_CHAIR, _SKEPTIC

    for prompt in (_ADVOCATE, _SKEPTIC, _AREA_CHAIR):
        assert prompt.isascii()

    assert "1/4 (Limited Interest)" in _SKEPTIC and "2/4 (Possibly Interesting)" in _SKEPTIC
    assert "1/4 (Weak)" in _SKEPTIC and "2/4 (Limited)" in _SKEPTIC
    assert "never soften" in _SKEPTIC and "never hedge" in _SKEPTIC and "polite 3/4" in _SKEPTIC
    assert 'stage="stage2_routine"' in _SKEPTIC
    assert _AREA_CHAIR.count("inflating to a") >= 2
    assert "bottom-third peer" in _AREA_CHAIR and "stage2_routine" in _AREA_CHAIR


def test_advocate_prompt_enforces_anti_sycophancy_discipline() -> None:
    from rss_stage1_audit.review.roles import _ADVOCATE

    assert _ADVOCATE.isascii()
    assert "4/4 cross-robotics value" in _ADVOCATE
    assert "NOT a cheerleader or sycophant" in _ADVOCATE
    assert "NEVER invent unstated ablations" in _ADVOCATE
    assert "blatantly confounded or unfair baselines" in _ADVOCATE
    assert "abandons or bypasses its claimed core math/mechanism at runtime" in _ADVOCATE
    assert "privileged oracle simulator state" in _ADVOCATE
    assert "physically impossible hardware/compute" in _ADVOCATE
    assert "brittle hardcoded heuristic" in _ADVOCATE
    assert "score 1/4 or 2/4 honestly" in _ADVOCATE
    assert "do NOT\n    inflate a fatally flawed manuscript to 3/4 or 4/4" in _ADVOCATE


def test_skeptic_prompt_enforces_dual_axis_one_of_four_triggers_and_stage2_protection() -> None:
    from rss_stage1_audit.review.roles import _SKEPTIC

    assert _SKEPTIC.isascii()
    # Value of Hypothesis 1/4 mandatory triggers + 2/4 vs 3/4 contrast
    assert "1/4 (Limited Interest) -- MANDATORY" in _SKEPTIC
    assert "blatantly confounded or unfair baselines" in _SKEPTIC
    assert "mathematically trivial, decorative" in _SKEPTIC
    assert "abandoned/bypassed in actual implementation" in _SKEPTIC
    assert "purely incremental dataset/model scaling" in _SKEPTIC
    assert "brittle hardcoded heuristics" in _SKEPTIC
    assert "vacuous, tautological, or unfalsifiable core claim" in _SKEPTIC
    assert "2/4 (Possibly Interesting)" in _SKEPTIC
    assert "3/4 (Interesting)" in _SKEPTIC

    # Feasibility of Conclusion 1/4 mandatory triggers + 2/4 vs 3/4 contrast
    assert "1/4 (Weak) -- MANDATORY" in _SKEPTIC
    assert "impossible by orders of" in _SKEPTIC
    assert "privileged oracle simulator" in _SKEPTIC
    assert "zero viable empirical signal or experimental design" in _SKEPTIC
    assert "unfalsifiable claims where no 7-week test" in _SKEPTIC
    assert "2/4 (Limited)" in _SKEPTIC
    assert "3/4 (Good)" in _SKEPTIC

    # Prose-score consistency and Stage 2 routine anti-nitpick safeguards
    assert "MUST assign 1/4" in _SKEPTIC
    assert 'missing literal "Hypothesis:" headings' in _SKEPTIC
    assert "single-benchmark Stage 1" in _SKEPTIC
    assert 'stage="stage2_routine"' in _SKEPTIC


def test_area_chair_prompt_enforces_fatal_flaw_veto_and_non_fatal_stage2_protection() -> None:
    from rss_stage1_audit.review.roles import _AREA_CHAIR

    assert _AREA_CHAIR.isascii()
    assert "BOTH Peer-Anchored and Standalone modes" in _AREA_CHAIR
    assert "Fatal-Flaw Veto (Anti-Splitting Rule)" in _AREA_CHAIR
    assert "DO NOT split the difference" in _AREA_CHAIR
    assert "Advocate 4 + Skeptic 1 != 3" in _AREA_CHAIR
    assert "Advocate 3 + Skeptic 1 != 2" in _AREA_CHAIR
    assert "Side decisively with 1/4!" in _AREA_CHAIR
    assert "your score MUST be 1/4 -- NEVER soften it into 2/4 or 3/4" in _AREA_CHAIR
    assert "bottom-quartile/bottom-10% collapse alongside" in _AREA_CHAIR

    # Non-fatal Stage 2 protection remains intact
    assert "Non-Fatal Stage 2 Protection" in _AREA_CHAIR
    assert "do NOT mechanically take min(Advocate, Skeptic)" in _AREA_CHAIR
    assert "stage2_routine" in _AREA_CHAIR


@pytest.mark.parametrize("scores", [(1, 4), (4, 1), (1, 3), (3, 1), (1, 1)])
def test_verdict_unconditionally_rejects_any_one_of_four_axis(scores: tuple[int, int]) -> None:
    base = _build_v2_review()
    assert base.listwise is not None and base.comparison is not None
    hyp_score, feas_score = scores

    # Standalone with zero extra blockers and strong sibling axis still rejects.
    v_standalone = compute_stage1_verdict(
        _axis("value_of_hypothesis", hyp_score, "Evaluated hypothesis."),
        _axis("feasibility_of_conclusion", feas_score, "Evaluated feasibility."),
        scientific_risks=[],
    )
    assert v_standalone.tier == "REJECT"

    # Even optimistic peer-anchored cohort / anchor signals cannot override a 1/4 axis floor.
    v_cohort = compute_stage1_verdict(
        _axis("value_of_hypothesis", hyp_score, "Evaluated hypothesis."),
        _axis("feasibility_of_conclusion", feas_score, "Evaluated feasibility."),
        listwise=_make_listwise(
            base.listwise,
            hyp_pct=0.95,
            hyp_pl=3.0,
            hyp_ci=(1.5, 4.5),
            feas_pct=0.95,
            feas_pl=3.0,
        ),
        comparison=_make_comparison(base.comparison, hyp_wins=3, hyp_losses=0),
        scientific_risks=[],
    )
    assert v_cohort.tier == "REJECT"
