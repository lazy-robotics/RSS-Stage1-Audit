"""Offline unit tests for dual-axis multi-permutation listwise ranking and multi-sample panels."""

import json
import math
from pathlib import Path

import pytest

import rss_stage1_audit.comparison.listwise as listwise_mod
import rss_stage1_audit.comparison.pairwise as pairwise_mod
from rss_stage1_audit.comparison.listwise import (
    fit_plackett_luce, run_dual_axis_listwise, select_stage_c_anchors,
)
from rss_stage1_audit.comparison.pairwise import run_bidirectional_pairwise
from rss_stage1_audit.evidence.blind import BlindedDocument
from rss_stage1_audit.evidence.extract import build_evidence_pack
from rss_stage1_audit.protocol import ExecutionMode
from rss_stage1_audit.providers import BaseProvider, ProviderResponse
from rss_stage1_audit.review.roles import synthesize_panel_reviews
from rss_stage1_audit.schema import (
    AxisReview, ListwiseAxisSummary, ListwiseSummary, RoleReview, ScientificRisk,
)


def _doc(pid: str, tag: str) -> BlindedDocument:
    body = f"We hypothesize {tag} improves contact manipulation. " * 20
    return BlindedDocument(pid, f"Title {pid}", body, extraction_valid=True, blinding_passed=True)


class _DeterministicRanker(BaseProvider):
    execution_mode = ExecutionMode.LOCAL_OFFLINE
    model = "rank-mock"

    def __init__(self, fail_first: bool = False):
        self.fail_first = fail_first
        self.calls = 0
        self.prompts: list[str] = []
        self.image_calls: list[tuple[Path, ...]] = []

    def complete(self, prompt: str, image_paths=()):
        self.calls += 1
        self.prompts.append(prompt)
        self.image_calls.append(tuple(image_paths))
        if self.fail_first and self.calls == 1:
            return ProviderResponse('{"ranking": ["Paper_01"], "rationale": "short"}', self.model, self.execution_mode, bool(image_paths))
        # Extract blind label -> tag strength from the body so ranking is order-invariant.
        sections = prompt.split("=== Paper_")[1:]
        scored = []
        for sec in sections:
            num = sec[:2]
            label = f"Paper_{num}"
            if "ALPHA_BEST" in sec:
                strength = 1
            elif "CANDIDATE_SECOND" in sec:
                strength = 2
            elif "GAMMA_THIRD" in sec:
                strength = 3
            else:
                strength = 4
            scored.append((strength, label))
        scored.sort()
        ranking = [lbl for _, lbl in scored]
        return ProviderResponse(
            json.dumps({"ranking": ranking, "rationale": "Ranked by scientific value."}),
            self.model, self.execution_mode, bool(image_paths),
        )


def test_dual_axis_listwise_is_order_invariant_and_validates_permutations():
    cand = build_evidence_pack(_doc("cand", "CANDIDATE_SECOND"), "extractive")
    peers = [
        (build_evidence_pack(_doc("p1", "ALPHA_BEST"), "extractive"), "Alpha", "learned_policy"),
        (build_evidence_pack(_doc("p2", "GAMMA_THIRD"), "extractive"), "Gamma", "learned_policy"),
        (build_evidence_pack(_doc("p3", "DELTA_FOURTH"), "extractive"), "Delta", "learned_policy"),
    ]
    provider = _DeterministicRanker(fail_first=True)
    summary = run_dual_axis_listwise(
        cand, peers, provider, cohort_tier="pairwise_only", permutations=3, workers=1,
    )
    assert summary.n_papers == 4
    assert summary.hypothesis.valid_permutations == 3
    assert summary.feasibility.valid_permutations == 3
    assert summary.hypothesis.candidate_ranks == [2, 2, 2]
    assert summary.hypothesis.mean_rank == 2.0 and summary.hypothesis.rank_std == 0.0
    assert summary.hypothesis.mean_kendall_tau == 1.0
    assert summary.hypothesis.borda_order == ["p1", "cand", "p2", "p3"]
    assert provider.calls == 7  # 6 valid + 1 retry after invalid short permutation


def _role(name: str, model: str, h: int, f: int, risks=()) -> RoleReview:
    return RoleReview(
        role_name=name, model=model,
        value_of_hypothesis=AxisReview(status="SCORED", score=h, justification=f"{name} h={h}"),
        feasibility_of_conclusion=AxisReview(status="SCORED", score=f, justification=f"{name} f={f}"),
        scientific_risks=list(risks), key_strengths=[], notes="",
    )


def test_multi_sample_panel_synthesis_computes_votes_and_preserves_splits():
    r_block = ScientificRisk(category="modeling_assumption", severity="high", stage="stage1_blocking",
                             title="Fragile assumption", detail="Test", evidence_quote="q")
    r_routine = ScientificRisk(category="statistical_validity", severity="medium", stage="stage2_routine",
                               title="More seeds", detail="Test", evidence_quote="q")
    advs = [_role("Advocate", "m1", 4, 4), _role("Advocate", "m2", 4, 3), _role("Advocate", "m1", 3, 4)]
    skeps = [_role("Skeptic", "m1", 3, 4, [r_block]), _role("Skeptic", "m2", 3, 3, [r_routine]),
             _role("Skeptic", "m1", 4, 4)]
    chairs = [_role("Area Chair", "m1", 4, 4), _role("Area Chair", "m2", 4, 4), _role("Area Chair", "m1", 3, 4)]
    val, feas, panel, diffs, risks = synthesize_panel_reviews(
        advs, skeps, chairs, runs_per_model=2, panel_models=["m1", "m2"],
    )
    assert val.score == 4 and feas.score == 4
    assert panel.runs_per_model == 2 and panel.panel_models == ["m1", "m2"]
    assert panel.advocate_hypothesis.scores == [4, 4, 3]
    assert panel.skeptic_hypothesis.scores == [3, 3, 4]
    assert panel.chair_hypothesis.scores == [4, 4, 3]
    assert panel.chair_hypothesis.median == 4.0
    assert panel.chair_feasibility.agreement_ratio == 1.0
    assert any("Advocate [4, 4, 3] vs Skeptic [3, 3, 4]" in d for d in diffs)
    assert [r.stage for r in risks] == ["stage1_blocking", "stage2_routine"]
    with pytest.raises(ValueError):
        synthesize_panel_reviews([], skeps)


def test_fit_plackett_luce_monotonicity_zero_center_and_edge_cases():
    theta = fit_plackett_luce([[0, 1, 2]] * 4, 3)
    assert len(theta) == 3
    assert all(math.isfinite(val) for val in theta)
    assert theta[0] > theta[1] > theta[2]
    assert abs(sum(theta)) < 1e-6

    noisy = fit_plackett_luce([[0, 1, 2], [0, 2, 1], [1, 0, 2]], 3)
    assert all(math.isfinite(val) for val in noisy)
    assert noisy[0] > noisy[1] > noisy[2]
    assert abs(sum(noisy)) < 1e-6

    tied = fit_plackett_luce([[0, 1, 2], [1, 2, 0], [2, 0, 1]], 3)
    assert all(abs(val) < 1e-6 for val in tied)

    assert fit_plackett_luce([], 4) == [0.0, 0.0, 0.0, 0.0]
    assert fit_plackett_luce([[0]], 1) == [0.0]
    assert fit_plackett_luce([], 0) == []


class _NoisyRanker(BaseProvider):
    execution_mode = ExecutionMode.LOCAL_OFFLINE
    model = "noisy-rank-mock"

    def __init__(self) -> None:
        self.calls = 0

    def complete(self, prompt: str, image_paths=()):
        self.calls += 1
        sections = prompt.split("=== Paper_")[1:]
        tag_to_label: dict[str, str] = {}
        for sec in sections:
            label = f"Paper_{sec[:2]}"
            for tag in ("ALPHA_BEST", "CANDIDATE_SECOND", "GAMMA_THIRD", "DELTA_FOURTH"):
                if tag in sec:
                    tag_to_label[tag] = label
        # Alternate minor swap on permutation 2 to exercise non-degenerate bootstrap CI.
        if "permutation 2/" in prompt:
            order = ["ALPHA_BEST", "GAMMA_THIRD", "CANDIDATE_SECOND", "DELTA_FOURTH"]
        else:
            order = ["ALPHA_BEST", "CANDIDATE_SECOND", "GAMMA_THIRD", "DELTA_FOURTH"]
        ranking = [tag_to_label[tag] for tag in order]
        return ProviderResponse(
            json.dumps({"ranking": ranking, "rationale": "Order with slight permutation noise."}),
            self.model, self.execution_mode, False,
        )


def test_dual_axis_listwise_populates_plackett_luce_percentile_and_bootstrap_ci():
    cand = build_evidence_pack(_doc("cand", "CANDIDATE_SECOND"), "extractive")
    peers = [
        (build_evidence_pack(_doc("p1", "ALPHA_BEST"), "extractive"), "Alpha", "learned_policy"),
        (build_evidence_pack(_doc("p2", "GAMMA_THIRD"), "extractive"), "Gamma", "learned_policy"),
        (build_evidence_pack(_doc("p3", "DELTA_FOURTH"), "extractive"), "Delta", "learned_policy"),
    ]
    summary = run_dual_axis_listwise(
        cand, peers, _NoisyRanker(), cohort_tier="pairwise_only", permutations=3, workers=1,
    )
    for axis_summary in (summary.hypothesis, summary.feasibility):
        assert axis_summary.valid_permutations == 3
        assert axis_summary.mean_rank is not None
        expected_pct = round(1.0 - (axis_summary.mean_rank - 1.0) / 3.0, 4)
        assert axis_summary.rank_percentile == expected_pct
        assert 0.0 <= axis_summary.rank_percentile <= 1.0
        assert axis_summary.pl_theta_candidate is not None
        assert math.isfinite(axis_summary.pl_theta_candidate)
        assert axis_summary.pl_margin is not None
        assert math.isfinite(axis_summary.pl_margin)
        assert axis_summary.pl_margin_ci90 is not None
        lo, hi = axis_summary.pl_margin_ci90
        assert math.isfinite(lo) and math.isfinite(hi)
        assert lo <= axis_summary.pl_margin <= hi
        assert lo < hi  # non-degenerate bootstrap CI under permutation disagreement
        assert set(axis_summary.per_paper_theta) == {"cand", "p1", "p2", "p3"}
        assert axis_summary.per_paper_theta["cand"] == axis_summary.pl_theta_candidate
        assert abs(sum(axis_summary.per_paper_theta.values())) < 1e-3
        assert "cand" not in axis_summary.peer_order_by_pl
        assert axis_summary.peer_order_by_pl == ["p1", "p2", "p3"]
        thetas = [axis_summary.per_paper_theta[pid] for pid in axis_summary.peer_order_by_pl]
        assert thetas == sorted(thetas, reverse=True)

    # Single permutation collapses CI to a point interval and seed=None uses SystemRandom.
    single = run_dual_axis_listwise(
        cand, peers, _DeterministicRanker(), cohort_tier="pairwise_only",
        permutations=1, workers=1, seed=None,
    )
    assert single.hypothesis.rank_percentile == round(1.0 - (2.0 - 1.0) / 3.0, 4)
    assert single.hypothesis.pl_margin_ci90 == (
        single.hypothesis.pl_margin, single.hypothesis.pl_margin,
    )
    assert single.hypothesis.peer_order_by_pl == ["p1", "p2", "p3"]


def _make_listwise(
    peers: list[str], mean_rank: float | None, *, borda_order: list[str] | None = None,
) -> ListwiseSummary:
    hyp = ListwiseAxisSummary(
        axis="value_of_hypothesis",
        permutations=3,
        valid_permutations=3 if peers else 0,
        mean_rank=mean_rank,
        peer_order_by_pl=peers,
        borda_order=borda_order or [],
    )
    feas = ListwiseAxisSummary(
        axis="feasibility_of_conclusion",
        permutations=3,
        valid_permutations=3 if peers else 0,
    )
    return ListwiseSummary(
        view="extractive", cohort_tier="full_cohort", n_papers=len(peers) + 1,
        hypothesis=hyp, feasibility=feas,
    )


def test_select_stage_c_anchors_boundary_neighbors_stratified_and_edges():
    peers = [f"p{i:02d}" for i in range(1, 11)]  # p01 strongest .. p10 weakest

    # Mid-ranked candidate (rank 5 of 11): boundary neighbors p04 & p05 + top stratified p01.
    mid_lw = _make_listwise(peers, mean_rank=5.0)
    mid_anchors = select_stage_c_anchors(mid_lw, "cand", n_anchors=3)
    assert len(mid_anchors) == 3
    assert len(set(mid_anchors)) == 3
    assert "cand" not in mid_anchors
    assert set(mid_anchors) <= set(peers)
    assert {"p04", "p05"} <= set(mid_anchors)  # boundary neighbors around rank 5
    assert "p01" in mid_anchors  # top stratified anchor

    # Top-ranked candidate (rank 1): immediate neighbor p01 + median p06 + lower p10.
    top_anchors = select_stage_c_anchors(_make_listwise(peers, mean_rank=1.0), "cand", n_anchors=3)
    assert top_anchors == ["p01", "p06", "p10"]

    # Bottom-ranked candidate (rank 11): immediate neighbor p10 + top p01 + median p06.
    bot_anchors = select_stage_c_anchors(_make_listwise(peers, mean_rank=11.0), "cand", n_anchors=3)
    assert bot_anchors == ["p01", "p06", "p10"]

    # Larger anchor budget combines both boundary neighbors and full top/median/lower strata.
    five_anchors = select_stage_c_anchors(mid_lw, "cand", n_anchors=5)
    assert five_anchors == ["p01", "p04", "p05", "p06", "p10"]

    # Edge cases: n_anchors >= len(peers) or n_anchors <= 0 return all peers in PL order.
    assert select_stage_c_anchors(mid_lw, "cand", n_anchors=10) == peers
    assert select_stage_c_anchors(mid_lw, "cand", n_anchors=15) == peers
    assert select_stage_c_anchors(mid_lw, "cand", n_anchors=0) == peers

    # Empty peer_order_by_pl falls back to borda_order excluding candidate.
    fb_lw = _make_listwise([], mean_rank=None, borda_order=["p01", "cand", "p02", "p03", "p04"])
    assert select_stage_c_anchors(fb_lw, "cand", n_anchors=3) == ["p01", "p02", "p03"]

    # Zero valid permutations (both peer_order_by_pl and borda_order empty).
    empty_lw = _make_listwise([], mean_rank=None, borda_order=[])
    assert select_stage_c_anchors(empty_lw, "cand", n_anchors=3) == []


def test_dual_axis_listwise_contact_sheets_alignment_and_symmetry_guard(tmp_path, monkeypatch):
    cand = build_evidence_pack(_doc("cand", "CANDIDATE_SECOND"), "extractive")
    peers = [
        (build_evidence_pack(_doc("p1", "ALPHA_BEST"), "extractive"), "Alpha", "learned_policy"),
        (build_evidence_pack(_doc("p2", "GAMMA_THIRD"), "extractive"), "Gamma", "learned_policy"),
        (build_evidence_pack(_doc("p3", "DELTA_FOURTH"), "extractive"), "Delta", "learned_policy"),
    ]
    recorded: list[tuple[str, int, str | None]] = []

    def fake_sheet(source_path, out_dir, *, max_content_pages=5, label=None, dpi=95, page_selection="representative"):
        src = Path(source_path)
        recorded.append((src.name, max_content_pages, label))
        if src.suffix.lower() != ".pdf":
            return None
        out = Path(out_dir) / f"{src.stem}_{label}.png"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(f"sheet:{src.stem}:{label}".encode("utf-8"))
        return out

    monkeypatch.setattr(listwise_mod, "render_blind_contact_sheet", fake_sheet)
    sources = {pid: tmp_path / f"{pid}.pdf" for pid in ("cand", "p1", "p2", "p3")}
    provider = _DeterministicRanker()
    summary = run_dual_axis_listwise(
        cand, peers, provider, cohort_tier="pairwise_only", permutations=2, workers=2,
        paper_sources=sources, vision_sheet_dir=tmp_path / "sheets", max_content_pages=5,
    )
    assert summary.hypothesis.valid_permutations == 2
    assert len(provider.image_calls) == 4
    tag_to_pid = {
        "ALPHA_BEST": "p1",
        "CANDIDATE_SECOND": "cand",
        "GAMMA_THIRD": "p2",
        "DELTA_FOURTH": "p3",
    }
    for prompt, imgs in zip(provider.prompts, provider.image_calls, strict=True):
        assert "Stage-1-vs-Full-Paper Symmetry Guard" in prompt
        assert "semantic-slot extractive budgets" in prompt
        assert "Paper_01..Paper_04" in prompt
        assert len(imgs) == 4
        sections = prompt.split("=== Paper_")[1:]
        expected_names = []
        for idx, sec in enumerate(sections, start=1):
            pid = next(v for tag, v in tag_to_pid.items() if tag in sec)
            expected_names.append(f"{pid}_Paper_{idx:02d}.png")
        assert [p.name for p in imgs] == expected_names
    assert all(pages == 5 for _, pages, _ in recorded)

    # Mixed PDF + Markdown cohort skips None sheets and labels only attached images.
    mixed_sources = dict(sources, p3=tmp_path / "p3.md")
    mixed_provider = _DeterministicRanker()
    run_dual_axis_listwise(
        cand, peers, mixed_provider, cohort_tier="pairwise_only", permutations=1, workers=1,
        paper_sources=mixed_sources, vision_sheet_dir=tmp_path / "sheets_mixed", max_content_pages=5,
    )
    assert all(len(imgs) == 3 for imgs in mixed_provider.image_calls)
    assert all("Paper_01..Paper_04" not in prompt for prompt in mixed_provider.prompts)


class _SwapRecorder(BaseProvider):
    execution_mode = ExecutionMode.LOCAL_OFFLINE
    model = "swap-judge"

    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple[Path, ...]]] = []

    def complete(self, prompt: str, image_paths=()):
        self.calls.append((prompt, tuple(image_paths)))
        order_a_cand = prompt.index("CANDIDATE_SECOND") < prompt.index("ALPHA_BEST")
        verdict = "A_STRONGER" if order_a_cand else "B_STRONGER"
        return ProviderResponse(
            json.dumps({
                "hypothesis_outcome": verdict,
                "feasibility_outcome": "EQUIVALENT",
                "summary": "Compared symmetrically across text and contact sheets.",
            }),
            self.model, self.execution_mode, bool(image_paths),
        )


def test_pairwise_symmetry_guard_and_swapped_contact_sheets(tmp_path, monkeypatch):
    cand = build_evidence_pack(_doc("cand", "CANDIDATE_SECOND"), "extractive")
    peer = (build_evidence_pack(_doc("p1", "ALPHA_BEST"), "extractive"), "Alpha", "learned_policy")
    sheet_calls: list[tuple[str, int, str | None]] = []

    def fake_sheet(source_path, out_dir, *, max_content_pages=5, label=None, dpi=95, page_selection="representative"):
        src = Path(source_path)
        sheet_calls.append((src.name, max_content_pages, label))
        safe_label = (label or "unlabeled").replace(" ", "_")
        out = Path(out_dir) / f"{src.stem}_{safe_label}.png"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(f"sheet:{src.stem}:{label}".encode("utf-8"))
        return out

    monkeypatch.setattr(pairwise_mod, "render_blind_contact_sheet", fake_sheet)
    judge = _SwapRecorder()
    summary = run_bidirectional_pairwise(
        cand, [peer], judge, cohort_tier="pairwise_only", workers=1,
        paper_sources={"cand": tmp_path / "cand.pdf", "p1": tmp_path / "p1.pdf"},
        vision_sheet_dir=tmp_path / "duel_sheets", max_content_pages=5,
    )
    assert summary.hypothesis_stats.wins == 1 and summary.swap_flip_rate == 0.0
    assert len(judge.calls) == 2
    (ab_prompt, ab_imgs), (ba_prompt, ba_imgs) = judge.calls
    assert "Stage-1-vs-Full-Paper Symmetry Guard" in ab_prompt
    assert "Paper A (first image) and Paper B (second image)" in ab_prompt
    assert "Paper A (first image) and Paper B (second image)" in ba_prompt
    assert [p.name for p in ab_imgs] == ["cand_Paper_A.png", "p1_Paper_B.png"]
    assert [p.name for p in ba_imgs] == ["p1_Paper_A.png", "cand_Paper_B.png"]
    assert sheet_calls == [
        ("cand.pdf", 5, "Paper A"),
        ("p1.pdf", 5, "Paper B"),
        ("p1.pdf", 5, "Paper A"),
        ("cand.pdf", 5, "Paper B"),
    ]
