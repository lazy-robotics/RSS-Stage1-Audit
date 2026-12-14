"""Exercise the public pipeline and both renderers without live inference."""

import json
import socket
from pathlib import Path
from unittest.mock import patch

import pytest
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.figure import Figure
from pypdf import PdfReader

from rss_stage1_audit import cli
import rss_stage1_audit.comparison.pairwise as pairwise_mod
from rss_stage1_audit.comparison.pairwise import run_bidirectional_pairwise
from rss_stage1_audit.evidence.blind import BlindedDocument
from rss_stage1_audit.evidence.extract import build_evidence_pack
from rss_stage1_audit.pipeline import run_stage1_audit
from rss_stage1_audit.protocol import ExecutionMode
from rss_stage1_audit.providers import BaseProvider, ProviderResponse
from rss_stage1_audit.providers.cache import ContentAddressedCache
from rss_stage1_audit.reporting.markdown import render_markdown
from rss_stage1_audit.reporting.pdf import render_pdf
from rss_stage1_audit.review.roles import run_advocate_review, synthesize_role_reviews
from rss_stage1_audit.schema import ContributionType, Stage1Review

BODY = """## Abstract
We study tactile feedback for imitation learning with a visuomotor policy.
We hypothesize that adding contact does not reduce drift on held-out objects.
Unlike prior work, we isolate contact from action chunking.
We propose a diffusion policy with synchronized force and pose inputs.
Preliminary results show no improvement in drift across object sizes.
Limitations include the small number of objects and hand configurations.
We will test the negative result under matched capacity and held-out object splits.
"""
CARD = dict(core_hypothesis="Contact does not reduce drift.",
            falsification_criterion="Drift drops by more than 2 mm.",
            negative_result_value="Bounds the benefits of extra sensing.",
            impact_scope="broad_robotics_community",
            adoption_potential_summary="Reusable control for policy training.")
RISK = dict(category="temporal_leakage", severity="high", stage="stage1_blocking",
            title="Clock mismatch", detail="Check whether a frame arrives after the action.",
            evidence_quote="synchronized force")
ROUTINE_RISK = dict(category="statistical_validity", severity="medium", stage="stage2_routine",
                    title="Add extra seeds", detail="Run 3 training seeds during Stage 2.",
                    evidence_quote="Preliminary results")
ACTIONS = ["Align sensor clocks", "Match baseline capacity", "Repeat on held-out objects"]


def charter():
    return [dict(
        hypothesis_link=CARD["core_hypothesis"], scientific_risk=RISK["title"],
        required_action=action, motivation="Isolate the effect of feedback.",
        controlled_variables=["seed", "objects"], measurement="95% interval for change in drift (mm)",
        positive_interpretation="The interval is within the 2 mm equivalence margin.",
        negative_interpretation="An improvement above 2 mm falsifies the claim.",
        inconclusive_condition="The interval crosses the margin.", estimated_days=14,
        fallback_plan="Replay timestamped logs.",
    ) for action in ACTIONS]


def rating(score, why="Scope supports reuse."):
    return dict(status="SCORED", score=score, justification=why,
                why_not_higher="" if score == 4 else "Limited tasks.",
                counterarguments=["Transfer is uncertain."],
                evidence_quotes=["held-out objects"])


def vote(h, f=None):
    return json.dumps(dict(hypothesis_outcome=h, feasibility_outcome=f or h,
                           summary="A and B differ in transfer scope."))


class MockProvider(BaseProvider):
    execution_mode = ExecutionMode.LOCAL_OFFLINE

    def __init__(self, model="mock", *, responses=None, images=False, score=4, chair_score=3):
        self.model, self.images, self.score, self.chair_score = model, images, score, chair_score
        self.responses = iter(responses) if responses is not None else None
        self.prompts = []
        self.image_calls = []

    def complete(self, prompt, image_paths=()):
        self.prompts.append(prompt)
        self.image_calls.append(tuple(image_paths))
        if self.responses is not None:
            raw = next(self.responses)
        elif "Blind multi-paper listwise ranking" in prompt:
            labels = [f"Paper_{sec[:2]}" for sec in prompt.split("=== Paper_")[1:]]
            raw = json.dumps({"ranking": labels, "rationale": "Consistent order."})
        elif "Role: Charter Planner" in prompt:
            raw = json.dumps({"extension_charter": charter()})
        elif "Bidirectional pairwise" in prompt:
            raw = vote("A_STRONGER" if prompt.index("Candidate marker") < prompt.index("Peer marker")
                       else "B_STRONGER", "EQUIVALENT")
        elif "Role: Area Chair" in prompt:
            raw = json.dumps(dict(
                value_of_hypothesis=rating(self.chair_score, "Adjudicated on first principles."),
                feasibility_of_conclusion=rating(3, "Tractable within 7 weeks."),
                scientific_risks=[], key_strengths=["Clear core hypothesis"],
                notes="Skeptic's extra-seed note belongs in Stage 2.",
            ))
        else:
            advocate = "Role: Advocate" in prompt
            risks = [dict(RISK, severity="low")] if advocate else [RISK, ROUTINE_RISK]
            result = dict(
                value_of_hypothesis=rating(self.score) if advocate else rating(2, "Scope is narrow."),
                feasibility_of_conclusion=rating(3), scientific_risks=risks,
                key_strengths=["Specified margin"], notes="Verify clock alignment.",
            )
            if advocate:
                result["hypothesis_card"] = CARD
            raw = json.dumps(result)
        return ProviderResponse(raw, self.model, self.execution_mode, self.images or bool(image_paths))


@pytest.fixture
def draft(tmp_path):
    path = tmp_path / "Policy study.md"
    path.write_text(BODY + "\nPreliminary results: 17/20 (90%). Candidate marker.", encoding="utf-8")
    return path


@pytest.fixture
def refs(tmp_path):
    folder = tmp_path / "peers"
    folder.mkdir()
    (folder / "diffusion policy.md").write_text(BODY + "\nWe propose Peer marker.", encoding="utf-8")
    (folder / "optical tactile sensor.md").write_text(
        "Sensor fabrication and calibration of a tactile sensor array. " * 12, encoding="utf-8")
    (folder / "bad.pdf").write_bytes(b"%PDF-1.3\n%%EOF")
    return folder


def doc(name):
    return BlindedDocument(name, name, BODY, True, True)


def compare(responses):
    provider = MockProvider(responses=responses)
    result = run_bidirectional_pairwise(
        build_evidence_pack(doc("one")), [(build_evidence_pack(doc("two")), "Peer", "learned_policy")],
        provider, cohort_tier="audit_only",
    )
    return result, provider


@pytest.mark.parametrize("bad", ["", "{", "{}", vote("INVALID"), vote("A_STRONGER", "WIN")])
def test_empty_pairwise_response_is_invalid(bad):
    result, provider = compare([bad, bad, vote("A_STRONGER")])
    assert len(provider.prompts) == 3
    peer = result.peer_results[0]
    assert peer.hypothesis_outcome == peer.feasibility_outcome == "INVALID"
    assert not peer.hypothesis_swap_consistent
    assert result.hypothesis_stats.losses == result.hypothesis_stats.wins == 0
    assert result.hypothesis_stats.unstable_or_insufficient == 1
    assert result.hypothesis_stats.advantage_ratio is None
    assert result.swap_flip_rate == 0


def test_order_flip_is_not_a_stable_loss():
    result, _ = compare([vote("B_STRONGER", "EQUIVALENT")] * 2)
    stats = result.hypothesis_stats
    assert not result.peer_results[0].hypothesis_swap_consistent
    assert result.peer_results[0].feasibility_swap_consistent
    assert stats.unstable_or_insufficient == 1 and result.swap_flip_rate == 1.0
    assert stats.wins == stats.losses == stats.ties == stats.coverage == 0
    assert result.feasibility_stats.ties == 1


def test_bidirectional_rates_and_untruncated_text():
    pack = build_evidence_pack(BlindedDocument("local-id", "", "X"*65000 + "Tail evidence", True, True), "full")
    peers = [(build_evidence_pack(doc(str(i)), "full"), str(i), "learned_policy") for i in range(5)]
    outputs = ["bad", vote("A_STRONGER"), vote("B_STRONGER"), vote("B_STRONGER"), vote("A_STRONGER")]
    for outcome in ("EQUIVALENT", "INCOMPARABLE", "INSUFFICIENT_EVIDENCE"):
        outputs.extend([vote(outcome)] * 2)
    provider = MockProvider(responses=outputs)
    result = run_bidirectional_pairwise(pack, peers, provider, workers=1, cohort_tier="pairwise_only")
    assert all(pack.snippets[0].text in p and BODY in p and "local-id" not in p for p in provider.prompts)
    stats = result.feasibility_stats
    assert stats.wins == stats.losses == stats.ties == stats.incomparable == stats.unstable_or_insufficient == 1
    assert stats.advantage_ratio == 0.5 and stats.coverage == 0.6
    assert result.swap_flip_rate == 0


def test_negative_result_is_not_automatically_penalized(draft):
    provider = MockProvider()
    review = run_stage1_audit(draft, provider)
    assert review.role_reviews[0].value_of_hypothesis.score == 4
    assert review.hypothesis_card.negative_result_value == CARD["negative_result_value"]
    advocate = review.role_reviews[0]
    aligned = advocate.model_copy(update={"role_name": "Skeptic"})
    assert synthesize_role_reviews(advocate, aligned)[0].score == 4
    for prompt in provider.prompts[:2]:
        assert "negative results" in prompt and "equal value" in prompt
        assert "ACT" in prompt and "Diffusion Policy" in prompt and "conceptual originality" in prompt
        assert "7 weeks" in prompt and "adoption" in prompt


@pytest.mark.parametrize("bad", [5, 0, True, "3", 2.0])
def test_invalid_axis_is_retried_never_clamped(bad):
    provider = MockProvider(score=bad)
    paper = doc("draft")
    _, role = run_advocate_review(paper, build_evidence_pack(paper), provider)
    assert len(provider.prompts) == 2
    assert role.value_of_hypothesis.status == "INVALID" and role.value_of_hypothesis.score is None
    assert role.feasibility_of_conclusion.label == "Good"
    assert synthesize_role_reviews(role, role)[0].status == "INVALID"


def test_invalid_response_recovery_and_unsupported_ratings():
    paper = doc("draft")
    valid = MockProvider().complete("Role: Advocate").raw_text
    bad = json.loads(valid)
    bad["value_of_hypothesis"]["justification"] = "Clarity: 4/5"
    invalid = json.dumps(bad)
    provider = MockProvider(responses=[invalid, valid])
    _, role = run_advocate_review(paper, build_evidence_pack(paper), provider)
    assert len(provider.prompts) == 2 and role.value_of_hypothesis.score == 4
    provider = MockProvider(responses=[invalid, invalid])
    _, role = run_advocate_review(paper, build_evidence_pack(paper), provider)
    assert role.value_of_hypothesis.status == "INVALID"
    assert "Clarity" not in role.model_dump_json()


def test_charter_supports_falsification(draft):
    provider = MockProvider()
    review = run_stage1_audit(draft, provider, constraints_note="One robot only")
    assert "One robot only" in provider.prompts[-1]
    assert len(review.extension_charter) == 3 and sum(x.estimated_days for x in review.extension_charter) <= 49
    for item in review.extension_charter:
        assert "falsifies" in item.negative_interpretation
        assert item.controlled_variables and item.inconclusive_condition and item.fallback_plan
    bad = charter()
    bad[0]["estimated_days"] = 30
    invalid = MockProvider(responses=[json.dumps({"extension_charter": bad})] * 2)
    rejected = run_stage1_audit(draft, provider, charter_provider=invalid)
    assert rejected.extension_charter == [] and any("charter" in x for x in rejected.audit.warnings)


def test_standalone_audit_works_without_cohort(draft):
    primary, skeptic, planner = MockProvider(), MockProvider("critical", images=True), MockProvider("planning")
    skeptic.execution_mode = ExecutionMode.REMOTE_NO_TOOLS
    review = run_stage1_audit(draft, primary, skeptic_provider=skeptic, charter_provider=planner,
                              pairwise_provider=MockProvider("unused"))
    assert review.comparison is review.stress_test_comparison is None
    assert not review.audit.cohort_audited and review.audit.cohort_mean_similarity is None
    assert review.audit.execution_mode == ExecutionMode.REMOTE_NO_TOOLS
    assert review.audit.images_delivered_by_model == {"mock": False, "critical": True, "planning": False}
    assert "85%" in review.deterministic_checks[0] and review.deterministic_checks[0] in skeptic.prompts[0]
    assert draft.stem not in primary.prompts[0]


def test_role_disagreement_is_preserved_not_hidden(draft):
    review = run_stage1_audit(draft, MockProvider(chair_score=4))
    assert len(review.role_reviews) == 3 and review.role_reviews[2].role_name == "Area Chair"
    assert "4 vs Skeptic 2 → Area Chair adjudicated 4" in review.model_disagreements[0]
    axis = review.value_of_hypothesis
    # Area Chair is not mechanically trapped by min(Advocate, Skeptic).
    assert axis.score == 4 and "4 vs Skeptic 2 → Area Chair adjudicated 4" in axis.justification
    assert any("4 vs Skeptic 2" in x for x in axis.counterarguments)
    assert [(r.stage, r.severity) for r in review.scientific_risks] == [
        ("stage1_blocking", "high"), ("stage2_routine", "medium"),
    ]
    a, b, _ = review.role_reviews
    # Direct 2-role fallback still preserves disagreement and retains conservative score.
    fallback_axis, _, fallback_diffs, _ = synthesize_role_reviews(a, b)
    assert fallback_axis.score == 2 and "4 vs Skeptic 2" in fallback_diffs[0]
    b_same = b.model_copy(deep=True)
    b_same.value_of_hypothesis.score = 4
    assert "Scope is narrow" in synthesize_role_reviews(a, b_same)[2][0]


def test_role_reviews_always_receive_full_manuscript_without_missing_category_bait(draft):
    provider = MockProvider()
    review = run_stage1_audit(draft, provider, views=("extractive",))
    # Advocate, Skeptic, Area Chair, Charter Planner all inspect the full blinded Stage 1 draft.
    assert len(provider.prompts) == 4
    for prompt in provider.prompts:
        assert "View: full" in prompt
        assert "Candidate marker." in prompt
        assert "Missing categories:" not in prompt
    assert not any("Missing evidence categories" in w for w in review.audit.warnings)


def test_invalid_area_chair_falls_back_conservatively(draft):
    review = run_stage1_audit(draft, MockProvider(), chair_provider=MockProvider(responses=["bad", "bad"]))
    assert review.value_of_hypothesis.score == 2
    assert any("Area Chair" in w for w in review.audit.warnings)


@pytest.mark.parametrize("views", [("extractive",), ("full",), ("extractive", "full")])
def test_cohort_selection_views_and_cache(draft, refs, tmp_path, views):
    cache = ContentAddressedCache(tmp_path / "cache")
    provider = MockProvider()
    review = run_stage1_audit(draft, provider, refs_dir=refs, views=views, cache=cache)
    assert review.audit.cohort_audited and review.audit.cohort_mean_similarity is not None
    assert len(provider.prompts) == 4 + 2 * len(views)
    for key, result in (("extractive", review.comparison), ("full", review.stress_test_comparison)):
        if key in views:
            assert result.k_peers == result.hypothesis_stats.wins == result.feasibility_stats.ties == 1
            assert result.view == key
        else:
            assert result is None
    cached = run_stage1_audit(draft, MockProvider(responses=[]), refs_dir=refs, views=views, cache=cache)
    assert cached.audit.execution_mode == ExecutionMode.REPLAY and cached.comparison == review.comparison


def test_pdf_candidate_page_budget_and_mixed_peer_formats(tmp_path, refs):
    def write_pdf(path, marker, pages):
        figure = Figure(figsize=(10, 6))
        figure.text(0.03, 0.55, BODY + "\nWe propose " + marker, fontsize=9, va="center")
        with PdfPages(path) as pdf:
            for _ in range(pages):
                pdf.savefig(figure)

    path = tmp_path / "candidate.pdf"
    write_pdf(path, "Candidate marker.", 7)
    write_pdf(refs / "policy.pdf", "Peer marker with a separate data split.", 1)
    judge = MockProvider("judge")
    review = run_stage1_audit(path, MockProvider(), refs_dir=refs, pairwise_provider=judge)
    assert review.audit.candidate_page_count == 7 and review.audit.page_budget_warning
    assert review.audit.models_used == ["mock", "judge"]
    assert review.comparison.k_peers == 2 and len(judge.prompts) == 4
    assert review.comparison.hypothesis_stats.wins == 2


@pytest.mark.parametrize("lang", ["zh", "en"])
def test_json_markdown_pdf_consistency_and_no_uncalibrated_p_accept(draft, refs, tmp_path, lang):
    review = run_stage1_audit(draft, MockProvider(), refs_dir=refs, views=("extractive", "full"))
    record = review.model_dump_json()
    replay = Stage1Review.model_validate_json(record)
    assert replay == review
    markdown = render_markdown(replay, lang)
    for text in (record, markdown):
        for banned in ("P(Accept)", "实验充分度", "Clarity", "experiments"):
            assert banned not in text
        assert "Interesting" in text and "Good" in text
        assert "Align sensor clocks" in text
    assert ("领域主席仲裁" if lang == "zh" else "Area Chair") in markdown
    assert "full_paper_stress_test" in markdown and "4 vs Skeptic 2 → Area Chair adjudicated 3" in markdown
    pdf = render_pdf(replay, tmp_path / f"{lang}.pdf", lang)
    assert pdf.stat().st_size > 10_000
    pages = PdfReader(pdf).pages
    assert len(pages) >= 2
    text = "".join(p.extract_text() for p in pages)
    assert "3/4" in text
    assert ("七周扩展计划" if lang == "zh" else "Extension Charter") in text


def test_cli_inspect_and_replay_zero_network(draft, tmp_path, monkeypatch, capsys):
    review = run_stage1_audit(draft, MockProvider())
    path = tmp_path / "saved.json"
    original = review.model_dump_json()
    path.write_text(original, encoding="utf-8")
    monkeypatch.setattr(socket.socket, "connect", lambda *a: pytest.fail("network"))
    monkeypatch.setattr(cli, "create_provider", lambda *a: pytest.fail("provider"))
    assert cli.main(["inspect", str(draft), "--json"]) == 0
    check = json.loads(capsys.readouterr().out)
    assert check["blinding_passed"] and check["deterministic_checks"] == review.deterministic_checks
    for name in ("one", "two"):
        assert cli.main(["replay", str(path), "--lang", "en", "--out", str(tmp_path / name)]) == 0
        assert (tmp_path / f"{name}.md").read_text(encoding="utf-8") == render_markdown(review, "en")
    assert (tmp_path / "one.pdf").read_bytes() == (tmp_path / "two.pdf").read_bytes()
    assert path.read_text(encoding="utf-8") == original


def test_cli_audit_index_and_input_preservation(draft, tmp_path):
    prefix = tmp_path / "out" / "review"
    run_prefix = tmp_path / "out" / "review_run"
    with patch.object(cli, "create_provider", return_value=MockProvider()):
        assert cli.main(["audit", str(draft), "--out", str(prefix), "--lang", "en"]) == 0
        assert all(prefix.with_suffix(ext).is_file() for ext in (".json", ".md", ".pdf"))
        assert cli.main(["run", str(draft), "--out", str(run_prefix), "--lang", "en"]) == 0
        assert all(run_prefix.with_suffix(ext).is_file() for ext in (".json", ".md", ".pdf"))
        with pytest.raises(SystemExit):
            cli.main(["audit", str(draft), "--out", str(draft)])
    with patch.object(cli, "fetch_program_index", return_value=[]) as fetch:
        manifest = tmp_path / "annual.json"
        assert cli.main(["index", "--year", "2026", "--out", str(manifest)]) == 0
        fetch.assert_called_once_with(2026)
        assert json.loads(manifest.read_text(encoding="utf-8"))["year"] == 2026


def test_panel_listwise_vision_and_auto_fetch_end_to_end(tmp_path, refs):
    def write_pdf(path, marker):
        figure = Figure(figsize=(8, 5))
        figure.text(0.05, 0.5, BODY + "\nWe propose " + marker, fontsize=9, va="center")
        with PdfPages(path) as pdf:
            pdf.savefig(figure)

    pdf_draft = tmp_path / "cand.pdf"
    write_pdf(pdf_draft, "Candidate marker.")
    peer_pdf = refs / "auto_peer.pdf"
    write_pdf(peer_pdf, "Peer marker from RSS.")
    m1, m2 = MockProvider("model-a", score=4), MockProvider("model-b", score=3)
    cache = ContentAddressedCache(tmp_path / "cache")
    with patch("rss_stage1_audit.pipeline.fetch_rss_peers", return_value=[peer_pdf]) as auto_fetch:
        review = run_stage1_audit(
            pdf_draft, m1, panel_providers=[m1, m2], runs=2, chair_runs=2,
            listwise_perms=2, auto_fetch_rss=(2026,), send_images=True, cache=cache, workers=2,
        )
        auto_fetch.assert_called_once()
    assert review.panel_summary is not None
    assert review.panel_summary.runs_per_model == 2
    assert review.panel_summary.panel_models == ["model-a", "model-b"]
    assert len(review.panel_summary.advocate_hypothesis.scores) == 4
    assert len(review.panel_summary.chair_hypothesis.scores) == 2
    assert review.listwise is not None and review.listwise.n_papers == 2
    assert review.listwise.hypothesis.valid_permutations == 2
    assert review.audit.images_delivered_by_model["model-a"] is True
    assert review.audit.images_delivered_by_model["model-b"] is True
    md = render_markdown(review, "zh")
    assert "多样本评审投票分布" in md and "同赛道双轴多轮排序" in md
    out_pdf = render_pdf(review, tmp_path / "full_dashboard.pdf", "zh")
    assert out_pdf.stat().st_size > 10_000
    with patch.object(cli, "fetch_rss_peers", return_value=[peer_pdf]) as cli_fetch:
        assert cli.main(["fetch-rss", str(pdf_draft), "--years", "2026", "--out", str(tmp_path / "rss")]) == 0
        cli_fetch.assert_called_once()


def test_peer_anchored_stage_b_to_stage_c_anchors_to_area_chair(draft, tmp_path):
    peer_dir = tmp_path / "cohort"
    peer_dir.mkdir()
    for i in range(1, 6):
        (peer_dir / f"policy_{i}.md").write_text(
            BODY + f"\nWe propose Peer marker variant {i} with torque feedback {i}.",
            encoding="utf-8",
        )
    chair = MockProvider("ac-model", chair_score=4)
    judge = MockProvider("judge-model")
    review = run_stage1_audit(
        draft, MockProvider("base"), refs_dir=peer_dir, k=5,
        listwise_perms=2, pairwise_anchors=2, chair_provider=chair, pairwise_provider=judge,
        workers=1,
    )
    assert review.listwise is not None and review.listwise.n_papers == 6
    assert review.listwise.hypothesis.rank_percentile is not None
    assert review.listwise.hypothesis.pl_margin is not None
    assert review.listwise.hypothesis.pl_margin_ci90 is not None
    assert review.comparison is not None
    assert review.comparison.k_peers == 2
    assert len(review.comparison.selected_anchors) == 2
    assert len(chair.prompts) == 1
    assert "peer_anchored_cohort_evidence" in chair.prompts[0]
    assert "stage_b_listwise_plackett_luce" in chair.prompts[0]
    assert "stage_c_bidirectional_pairwise" in chair.prompts[0]


def test_multi_sample_charter_selects_highest_risk_coverage(draft):
    base = charter()
    rich = [dict(item, scientific_risk="Clock mismatch and Add extra seeds") for item in base]
    planner = MockProvider(responses=[
        "invalid json", "invalid json",  # sample 1 fails both tries
        json.dumps({"extension_charter": base}),  # sample 2 valid
        json.dumps({"extension_charter": rich}),  # sample 3 covers both risks
    ])
    review = run_stage1_audit(
        draft, MockProvider(), charter_provider=planner, charter_runs=3, workers=1,
    )
    assert len(review.extension_charter) == 3
    assert "Add extra seeds" in review.extension_charter[0].scientific_risk
    assert any("Charter candidates synthesized: 2/3 valid" in n for n in review.audit.notes)


def _write_multipage_pdf(path: Path, page_texts: list[str]) -> None:
    with PdfPages(path) as pdf:
        for text in page_texts:
            figure = Figure(figsize=(10, 6))
            figure.text(0.03, 0.55, text, fontsize=9, va="center")
            pdf.savefig(figure)
            figure.clear()


def test_peer_max_pages_truncates_9page_peer_and_zero_disables(tmp_path):
    cand_pdf = tmp_path / "candidate.pdf"
    _write_multipage_pdf(
        cand_pdf,
        [
            BODY + "\nWe propose Candidate marker. Page 1 overview.",
            "Method details for candidate visuomotor policy. Page 2 details.",
            "Preliminary results and 7-week extension plan. Page 3 details.",
        ],
    )
    peer_dir = tmp_path / "peers"
    peer_dir.mkdir()
    peer_pages = [
        BODY + f"\nWe propose Peer marker. PEER_PAGE_{i}_CONTENT."
        for i in range(1, 6)
    ] + [
        (
            f"We hypothesize PEER_PAGE_{i}_LEAK_SENTINEL improves manipulation.\n"
            f"Preliminary results confirm PEER_PAGE_{i}_LEAK_SENTINEL on extra tasks."
        )
        for i in range(6, 10)
    ]
    _write_multipage_pdf(peer_dir / "long_peer.pdf", peer_pages)

    with pytest.raises(ValueError):
        run_stage1_audit(cand_pdf, MockProvider(), refs_dir=peer_dir, peer_max_pages=-1)

    ranker_trunc, judge_trunc = MockProvider("rank-trunc"), MockProvider("judge-trunc")
    review_trunc = run_stage1_audit(
        cand_pdf, MockProvider("base"), refs_dir=peer_dir,
        views=("extractive", "full"), listwise_perms=1, peer_max_pages=5,
        listwise_provider=ranker_trunc, pairwise_provider=judge_trunc, workers=1,
    )
    assert ranker_trunc.prompts and judge_trunc.prompts
    assert all("PEER_PAGE_7_LEAK_SENTINEL" not in p for p in ranker_trunc.prompts)
    assert all("PEER_PAGE_7_LEAK_SENTINEL" not in p for p in judge_trunc.prompts)
    assert any("PEER_PAGE_1_CONTENT" in p for p in ranker_trunc.prompts)
    assert any("PEER_PAGE_1_CONTENT" in p for p in judge_trunc.prompts)
    assert (
        "Peer Stage 1 normalization: strict leading 5-page cap (deterministic, zero LLM rewriting)."
        in review_trunc.audit.notes
    )

    ranker_full, judge_full = MockProvider("rank-full"), MockProvider("judge-full")
    review_full = run_stage1_audit(
        cand_pdf, MockProvider("base"), refs_dir=peer_dir,
        views=("extractive", "full"), listwise_perms=1, peer_max_pages=0,
        listwise_provider=ranker_full, pairwise_provider=judge_full, workers=1,
    )
    assert any("PEER_PAGE_7_LEAK_SENTINEL" in p for p in ranker_full.prompts)
    assert any("PEER_PAGE_7_LEAK_SENTINEL" in p for p in judge_full.prompts)
    assert any("Peer Stage 1 symmetry: backmatter stripped" in n for n in review_full.audit.notes)


def test_vision_cohort_end_to_end_and_cli_flags(tmp_path):
    cand_pdf = tmp_path / "candidate.pdf"
    _write_multipage_pdf(
        cand_pdf,
        [
            BODY + "\nWe propose Candidate marker. Visual setup diagram.",
            "Preliminary signal plot and error bars for candidate proposal.",
        ],
    )
    peer_dir = tmp_path / "peers"
    peer_dir.mkdir()
    peer_pdf = peer_dir / "peer_policy.pdf"
    _write_multipage_pdf(
        peer_pdf,
        [BODY + f"\nWe propose Peer marker. Content page {i}." for i in range(1, 7)],
    )

    ranker = MockProvider("rank-vlm")
    judge = MockProvider("judge-vlm")
    cache = ContentAddressedCache(tmp_path / "cache")
    with patch.object(
        pairwise_mod,
        "render_blind_contact_sheet",
        wraps=pairwise_mod.render_blind_contact_sheet,
    ) as pairwise_sheet_spy:
        review = run_stage1_audit(
            cand_pdf, MockProvider("base"), refs_dir=peer_dir,
            listwise_perms=2, peer_max_pages=5, vision_cohort=True,
            listwise_provider=ranker, pairwise_provider=judge,
            cache=cache, workers=2,
        )

    assert len(ranker.image_calls) == 4
    for imgs in ranker.image_calls:
        assert len(imgs) == 2
        assert all(p.is_file() and p.stat().st_size > 0 for p in imgs)
        assert all(p.parent == cache.cache_dir / "blind_contact_sheets" for p in imgs)

    assert len(judge.image_calls) == 2
    ab_imgs, ba_imgs = judge.image_calls
    assert len(ab_imgs) == 2 and len(ba_imgs) == 2
    assert all(p.is_file() and p.stat().st_size > 0 for p in (*ab_imgs, *ba_imgs))
    assert ab_imgs[0] != ba_imgs[0] and ab_imgs[1] != ba_imgs[1]
    assert [
        (Path(call.args[0]), call.kwargs["label"], call.kwargs["max_content_pages"])
        for call in pairwise_sheet_spy.call_args_list
    ] == [
        (cand_pdf, "Paper A", 5),
        (peer_pdf, "Paper B", 5),
        (peer_pdf, "Paper A", 5),
        (cand_pdf, "Paper B", 5),
    ]
    assert review.audit.images_delivered_by_model["rank-vlm"] is True
    assert review.audit.images_delivered_by_model["judge-vlm"] is True
    assert review.audit.images_delivered_by_model["base"] is False
    assert (
        "Multimodal blind cohort vision enabled (leading <=5-page redacted contact sheets; headers and page numbers masked)."
        in review.audit.notes
    )

    parsed_default = cli._parser().parse_args([
        "audit", str(cand_pdf), "--refs-dir", str(peer_dir), "--vision-cohort",
    ])
    assert parsed_default.vision_cohort is True and parsed_default.peer_max_pages == 0

    parsed = cli._parser().parse_args([
        "audit", str(cand_pdf), "--refs-dir", str(peer_dir),
        "--vision-cohort", "--peer-max-pages", "5",
    ])
    assert parsed.vision_cohort is True and parsed.peer_max_pages == 5

    cli_provider = MockProvider("cli-vlm")
    out_prefix = tmp_path / "cli_out" / "cohort_vision"
    with patch.object(cli, "create_provider", return_value=cli_provider):
        assert cli.main([
            "audit", str(cand_pdf), "--refs-dir", str(peer_dir),
            "--vision-cohort",
            "--runs", "1", "--chair-runs", "1", "--charter-runs", "1", "--listwise-perms", "1",
            "--out", str(out_prefix), "--lang", "en",
        ]) == 0
    assert all(out_prefix.with_suffix(ext).is_file() for ext in (".json", ".md", ".pdf"))
    loaded = Stage1Review.model_validate_json(out_prefix.with_suffix(".json").read_bytes())
    assert loaded.audit.images_delivered_by_model["cli-vlm"] is True
    assert (
        "Multimodal blind cohort vision enabled (representative <=5-page redacted contact sheets; headers and page numbers masked)."
        in loaded.audit.notes
    )
    assert any("Peer Stage 1 symmetry: backmatter stripped" in n for n in loaded.audit.notes)


def test_candidate_inside_refs_dir_is_excluded_even_after_backmatter_strip(tmp_path):
    peer_dir = tmp_path / "pool"
    peer_dir.mkdir()
    cand_in_pool = peer_dir / "self_paper.md"
    cand_in_pool.write_text(
        BODY + "\nWe propose Candidate marker.\n\n## References\n[1] Doe et al., 2024.\n",
        encoding="utf-8",
    )
    other_peer = peer_dir / "other_peer.md"
    other_peer.write_text(
        BODY + "\nWe propose Peer marker.\n\n## References\n[1] Roe et al., 2025.\n",
        encoding="utf-8",
    )
    review = run_stage1_audit(cand_in_pool, MockProvider("base"), refs_dir=peer_dir, workers=1)
    assert review.comparison is not None
    assert review.comparison.k_peers == 1
    assert [d.peer_id for d in review.comparison.peer_results] == ["other_peer.md"]


def test_benchmark_rss_awards_extracts_verdict_and_auc(draft):
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "benchmark_rss_awards",
        Path(__file__).resolve().parents[1] / "scripts" / "benchmark_rss_awards.py",
    )
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    import sys
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)

    review = run_stage1_audit(draft, MockProvider("base"), workers=1)
    entry = mod.ManifestEntry(paper_id="demo_award", path=draft, tier="award", title="Demo")
    rec = mod.extract_paper_metrics(entry, review)
    assert rec["stage1_verdict"] == str(review.stage1_verdict.tier)
    assert rec["stage1_verdict_label"] == review.stage1_verdict.label_en
    weak_rec = dict(rec, id="demo_weak", tier="weak", hypothesis_score=1, feasibility_score=1, stage1_verdict="reject")
    summary = mod.summarize_results([rec, weak_rec])
    assert summary["roc_auc"]["award_vs_weak"]["hypothesis_score"] == 1.0
    assert summary["per_tier"]["weak"]["verdict_counts"] == {"reject": 1}
    assert "award_vs_weak" in mod.format_summary_report(summary)


def test_track_override_end_to_end_and_cli(draft, tmp_path, capsys):
    peer_dir = tmp_path / "track_peers"
    peer_dir.mkdir()
    (peer_dir / "policy_peer.md").write_text(
        BODY + "\nWe propose Peer marker for visuomotor diffusion policy.",
        encoding="utf-8",
    )
    (peer_dir / "field_system.md").write_text(
        "## Abstract\n"
        "We present a full-stack autonomous mobile manipulation system for real-world field "
        "deployment and in-the-wild trials. Our integrated robotic system combines system "
        "architecture, benchmark suite evaluation, and real-time deployment pipelines.\n"
        "We hypothesize that integrated runtime monitoring reduces field failures.\n"
        "Unlike prior work, we unify hardware-software co-design for domestic deployment.\n"
        "We propose Peer marker for full-stack system integration.\n"
        "Preliminary results across 30 field trials show 90% uptime.\n"
        "Limitations include battery runtime; we plan extended field trials in Stage 2.\n",
        encoding="utf-8",
    )

    review = run_stage1_audit(
        draft, MockProvider("base"), refs_dir=peer_dir,
        track_override=ContributionType.SYSTEM_INTEGRATION, workers=1,
    )
    assert review.contribution_profile.primary_type == ContributionType.SYSTEM_INTEGRATION
    assert ContributionType.LEARNED_POLICY in review.contribution_profile.secondary_types
    assert ContributionType.SYSTEM_INTEGRATION not in review.contribution_profile.secondary_types
    assert (
        "Track override applied: system_integration (auto-detected: learned_policy)."
        in review.audit.notes
    )
    assert review.comparison is not None
    assert review.comparison.k_peers == 1
    assert [p.peer_id for p in review.comparison.peer_results] == ["field_system.md"]
    assert Stage1Review.model_validate_json(review.model_dump_json()) == review

    parser = cli._parser()
    assert parser.parse_args(["audit", str(draft)]).track == "auto"
    assert parser.parse_args(["audit", str(draft), "--track", "system_integration"]).track == "system_integration"
    assert parser.parse_args(["run", str(draft), "--track", "hardware_mechanism"]).track == "hardware_mechanism"
    assert parser.parse_args([
        "fetch-rss", str(draft), "--track", "system_integration", "--out", str(tmp_path / "rss"),
    ]).track == "system_integration"
    assert parser.parse_args(["inspect", str(draft), "--track", "system_integration"]).track == "system_integration"
    with pytest.raises(SystemExit):
        parser.parse_args(["audit", str(draft), "--track", "invalid_track"])

    assert cli.main(["inspect", str(draft), "--track", "system_integration", "--json"]) == 0
    inspected = json.loads(capsys.readouterr().out)
    assert inspected["contribution_profile"]["primary_type"] == "system_integration"

    with patch.object(cli, "fetch_rss_peers", return_value=[]) as cli_fetch:
        assert cli.main([
            "fetch-rss", str(draft), "--track", "system_integration",
            "--years", "2026", "--out", str(tmp_path / "rss_out"),
        ]) == 0
        cli_fetch.assert_called_once()
        fetched_profile = cli_fetch.call_args.args[2]
        assert fetched_profile.primary_type == ContributionType.SYSTEM_INTEGRATION

    out_prefix = tmp_path / "cli_track_out" / "override"
    with patch.object(cli, "create_provider", return_value=MockProvider("cli-track")):
        assert cli.main([
            "audit", str(draft), "--refs-dir", str(peer_dir),
            "--track", "system_integration",
            "--runs", "1", "--chair-runs", "1", "--charter-runs", "1", "--listwise-perms", "0",
            "--out", str(out_prefix), "--lang", "en",
        ]) == 0
    loaded = Stage1Review.model_validate_json(out_prefix.with_suffix(".json").read_bytes())
    assert loaded.contribution_profile.primary_type == ContributionType.SYSTEM_INTEGRATION
    assert any("Track override applied: system_integration" in n for n in loaded.audit.notes)
    assert loaded.comparison is not None and loaded.comparison.k_peers == 1
    assert [p.peer_id for p in loaded.comparison.peer_results] == ["field_system.md"]



