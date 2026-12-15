"""Offline regression tests for the Stage 1 core."""

import hashlib
import json
from dataclasses import replace
from io import BytesIO
from subprocess import CalledProcessError, CompletedProcess
from unittest.mock import patch

import pytest
from pydantic import ValidationError
from pypdf import PdfWriter

from rss_stage1_audit.cohorts.matching import select_and_audit_cohort
from rss_stage1_audit.cohorts.similarity import (
    ROBOTICS_STOPWORDS, compute_topical_similarities, detect_domain_tags, domain_overlap,
)
from rss_stage1_audit.cohorts.taxonomy import classify_contribution
from rss_stage1_audit.evidence.blind import BlindedDocument, blind_document
from rss_stage1_audit.evidence.extract import build_evidence_pack
from rss_stage1_audit.ingestion.pdf import (
    check_stage1_page_budget, extract_retrieval_title, load_document,
    run_deterministic_arithmetic_checks,
)
from rss_stage1_audit.ingestion.program_index import load_manifest, parse_program_index, save_manifest
from rss_stage1_audit.protocol import (
    ExecutionMode, FEASIBILITY_OF_CONCLUSION_LABELS, VALUE_OF_HYPOTHESIS_LABELS,
    load_rss2027_protocol,
)
from rss_stage1_audit.providers import (
    ClaudeCLIProvider, GeminiCLIProvider, create_provider, parse_json_object,
)
from rss_stage1_audit.providers.cache import ContentAddressedCache, image_content_hashes
from rss_stage1_audit.schema import (
    AxisComparisonStats, AxisReview, ExtractionStatus, RoleReview, Stage1Review,
)


def manuscript(doc_id: str, title: str, body: str) -> BlindedDocument:
    return BlindedDocument(doc_id, title, body, extraction_valid=True, blinding_passed=True)


@pytest.fixture
def candidate() -> BlindedDocument:
    return manuscript("candidate", "Visuomotor diffusion policy",
                      "Imitation learning with tactile feedback for manipulation. " * 12)


def test_invalid_axis_score_is_rejected():
    data = dict(status="SCORED", label="Untrusted", justification="Evidence in E001")
    for score in [5, 0, 3.0, True, "3", None]:
        with pytest.raises(ValidationError):
            AxisReview(**data, score=score)
    for score, label in VALUE_OF_HYPOTHESIS_LABELS.items():
        axis = AxisReview(**data, score=score)
        assert axis.label == label
        role = RoleReview(
            role_name="reviewer", model="test", value_of_hypothesis=axis,
            feasibility_of_conclusion=axis, scientific_risks=[], key_strengths=[], notes="",
        )
        assert role.feasibility_of_conclusion.label == FEASIBILITY_OF_CONCLUSION_LABELS[score]
        assert role.value_of_hypothesis.label == label
        assert RoleReview.model_validate_json(role.model_dump_json()) == role
    with pytest.raises(ValidationError):
        AxisReview(status="INVALID", score=1, justification="Bad output")
    unknown = AxisReview(status="INSUFFICIENT_EVIDENCE", label="Good", justification="No quote")
    assert unknown.label == "" and unknown.score is None


def test_protocol_and_stage1_schema():
    protocol = load_rss2027_protocol()
    assert protocol["timeline"]["extension_window_days"] == 49
    assert VALUE_OF_HYPOTHESIS_LABELS == {
        1: "Limited Interest", 2: "Possibly Interesting", 3: "Interesting", 4: "Strongly Interesting",
    }
    assert FEASIBILITY_OF_CONCLUSION_LABELS == {1: "Weak", 2: "Limited", 3: "Good", 4: "Very Strong"}
    schema = Stage1Review.model_json_schema()
    assert schema["additionalProperties"] is False
    assert schema["properties"]["protocol_id"]["const"] == "rss2027_stage1"
    assert schema["properties"]["schema_version"]["const"] == "1.0.0"
    assert not {"p_accept", "experiments"}.intersection(schema["properties"])


def test_stage1_json_round_trip(candidate):
    axis = {"status": "SCORED", "score": 3, "label": "Wrong", "justification": "See E001"}
    record = {
        "candidate_id": candidate.doc_id, "candidate_title": candidate.title,
        "contribution_profile": classify_contribution(candidate.title, candidate.blind_text).model_dump(),
        "hypothesis_card": {
            "core_hypothesis": "Contact improves stability.",
            "falsification_criterion": "No reduction in drift.",
            "negative_result_value": "Bounds the benefit of contact.",
            "impact_scope": "limited_subfield", "adoption_potential_summary": "Robot manipulation.",
        },
        "value_of_hypothesis": axis, "feasibility_of_conclusion": axis,
        "role_reviews": [], "model_disagreements": [], "scientific_risks": [],
        "deterministic_checks": [], "extension_charter": [],
        "audit": {
            "execution_mode": "local_offline", "blinding_passed": True, "extraction_valid": True,
            "cohort_audited": False, "models_used": [], "images_delivered_by_model": {},
            "warnings": [], "notes": [],
        },
    }
    review = Stage1Review.model_validate_json(json.dumps(record))
    assert review.value_of_hypothesis.label == "Interesting"
    assert review.feasibility_of_conclusion.label == "Good"
    assert Stage1Review.model_validate_json(review.model_dump_json()) == review
    with pytest.raises(ValidationError):
        Stage1Review.model_validate_json(json.dumps({**record, "experiments": []}))


def test_comparison_rates():
    stats = AxisComparisonStats(wins=1, losses=2, ties=1, unstable_or_insufficient=2, incomparable=2)
    assert stats.advantage_ratio == 0.375 and stats.coverage == 0.5
    empty = AxisComparisonStats(wins=0, losses=0, ties=0, unstable_or_insufficient=1, incomparable=0)
    assert empty.advantage_ratio is None and empty.coverage == 0


def test_empty_pdf_cannot_enter_comparison(tmp_path, candidate):
    path = tmp_path / "scan.pdf"
    writer = PdfWriter()
    writer.add_blank_page(width=600, height=800)
    writer.write(path)
    loaded = load_document(path, title="Imitation learning")
    assert loaded.raw_text == ""
    assert loaded.extraction_status == ExtractionStatus.EXTRACTION_FAILED
    assert loaded.extraction_error and loaded.page_texts == [""]
    empty = blind_document(loaded)
    assert not empty.extraction_valid
    profile = classify_contribution(candidate.title, candidate.blind_text)
    cohort = select_and_audit_cohort(candidate, profile, [empty])
    assert cohort.selected_peers == cohort.adjacent_peers == []
    assert "scan" in cohort.excluded and cohort.audit.mean_similarity is None
    with pytest.raises(ValueError):
        select_and_audit_cohort(empty, profile, [candidate])
    assert check_stage1_page_budget(replace(loaded, page_count=6)) is None
    assert check_stage1_page_budget(replace(loaded, page_count=7))


def test_extraction_gates_and_short_template(tmp_path):
    path = tmp_path / "paper.md"
    for text in ("a " * 399, "a" * 450 + "\x01" * 220):
        path.write_text(text, encoding="utf-8")
        assert load_document(path).extraction_status == ExtractionStatus.EXTRACTION_FAILED
    path.write_text("a" * 400, encoding="utf-8")
    assert load_document(path).extraction_status == ExtractionStatus.NATIVE_OK
    path.write_text("Author\nAbstract\n" + "x" * 41 + "\nReferences\n" + "cites " * 100,
                    encoding="utf-8")
    doc = load_document(path)
    assert doc.extraction_status == ExtractionStatus.NATIVE_OK
    assert not blind_document(doc).extraction_valid


def test_stage1_in_body_appendix_is_preserved(tmp_path):
    path = tmp_path / "paper.md"
    path.write_text(
        "Title\nAlice Smith, University of Example\n## Abstract\n"
        "Our contribution is evaluated on physical robots. "
        + "We measure force in controlled tests. " * 20
        + "\nRSS 2027 ICRA IROS CoRL Robotics: Science and Systems\n"
        "alice@lab.edu https://github.com/team/project https://project.example/demo\n"
        "10.15607/RSS.2025.XXI.003 roboticsproceedings.org/rss21/p003.pdf\n"
        "## Appendix A\nA critical in-body derivation.\n## References\n[1] Unrelated citation.",
        encoding="utf-8",
    )
    doc = blind_document(load_document(path))
    assert doc.blinding_passed and doc.extraction_valid
    assert "Appendix A\nA critical in-body derivation." in doc.blind_text
    for leak in ("Alice", "University", "RSS", "ICRA", "IROS", "CoRL", "Robotics:", "10.15607",
                 "github.com", "project.example", "roboticsproceedings", "@", "Unrelated"):
        assert leak not in doc.blind_text


def test_blinding_allows_engineering_at_notation_but_blocks_residual_email(tmp_path):
    path = tmp_path / "metrics.md"
    path.write_text(
        "## Abstract\n"
        "Success Rate (@10 mm) improves at 100 Hz (@100 Hz) with Recall@5 = 92%. "
        + "We evaluate contact-rich manipulation in closed loop. " * 15,
        encoding="utf-8",
    )
    doc = blind_document(load_document(path))
    assert doc.extraction_valid and doc.blinding_passed
    assert "(@10 mm)" in doc.blind_text

    leak_path = tmp_path / "leak.md"
    leak_path.write_text(
        "## Abstract\nContact bob@stanford for dataset access. " + "We test robotic policies. " * 20,
        encoding="utf-8",
    )
    leaked = blind_document(load_document(leak_path))
    assert not leaked.blinding_passed and any("possible email" in f for f in leaked.audit_findings)


def test_pdf_surrogate_characters_are_sanitized(tmp_path):
    path = tmp_path / "surrogate.pdf"
    writer = PdfWriter()
    writer.add_blank_page(width=600, height=800)
    writer.write(path)

    class _FakePage:
        def extract_text(self):
            return "## Abstract\nContact force \ud835\udc53 exceeds limit. " + "We test robotic policies. " * 25

    class _FakeReader:
        pages = [_FakePage()]

    with patch("rss_stage1_audit.ingestion.pdf.PdfReader", return_value=_FakeReader()):
        loaded = load_document(path)
    assert loaded.extraction_status == ExtractionStatus.NATIVE_OK
    loaded.raw_text.encode("utf-8")  # Must not raise UnicodeEncodeError
    doc = blind_document(loaded)
    pack = build_evidence_pack(doc, "extractive")
    assert pack.snippets and all(s.content_sha256 for s in pack.snippets)


def test_image_content_change_invalidates_cache(tmp_path):
    cache = ContentAddressedCache(tmp_path / "cache")
    path = tmp_path / "same-name.png"

    def key(text: bytes) -> str:
        return cache.make_key("role", "test", "prompt", "1.0.0",
                              hashlib.sha256(text).hexdigest(), image_content_hashes([path]))

    path.write_bytes(b"original")
    cache.put(key(b"text"), {"review": "A"})
    assert cache.get(key(b"text")) == {"review": "A"}
    assert cache.get(key(b"changed")) is None
    path.write_bytes(b"different")
    assert cache.get(key(b"text")) is None


def test_same_track_filter_excludes_sensor_only_paper(candidate):
    sensor = manuscript("sensor", "LightTact: an optical tactile fingertip sensor",
                        "Tactile feedback for manipulation. Sensor design and calibration. " * 9)
    peer = manuscript("policy", "Force policy", "We train a diffusion policy. " * 20)
    profile = classify_contribution(candidate.title, candidate.blind_text)
    assert profile.primary_type == "learned_policy"
    cohort = select_and_audit_cohort(candidate, profile, [sensor, peer, candidate, replace(peer, doc_id="copy")])
    assert [p.doc.doc_id for p in cohort.selected_peers] == ["policy"]
    assert [p.doc.doc_id for p in cohort.adjacent_peers] == ["sensor"]
    assert cohort.adjacent_peers[0].profile.primary_type == "sensor_design"
    assert set(cohort.excluded) == {"candidate", "copy"}
    mixed = select_and_audit_cohort(candidate, profile, [sensor, peer], strict_same_track=False)
    assert len(mixed.selected_peers) == 2


@pytest.mark.parametrize(("title", "expected"), [
    ("A tendon-driven linkage hand", "hardware_mechanism"),
    ("Certifiable Gradient-Based Contact-Rich Manipulation via Smoothing-Error Reachable Tubes",
     "control_theory"),
    ("Certifiable tube control with Lyapunov barrier functions", "control_theory"),
    ("Flow matching for visuomotor policies", "learned_policy"),
    ("SLAM and pose estimation", "perception_estimation"),
    ("Collision-free motion planning", "planning_motion"),
    ("System integration for field deployment", "system_integration"),
    ("MuJoCo Playground", "system_integration"),
    ("Unspecified contribution", "unknown"),
])
def test_taxonomy(title, expected):
    assert classify_contribution(title, "").primary_type == expected


def test_systems_papers_classify_with_opaque_filenames_without_misclassifying_other_tracks():
    feast_body = (
        "FEAST: A Flexible Mealtime-Assistance System Tackling In-the-Wild Personalization\n\n"
        "Abstract\nWe present FEAST, an assistive robotic system for personalized mealtime "
        "assistance in the wild. Our full-stack system architecture integrates RGB-D object "
        "detection and pose estimation, collision-free motion planning, compliant gripper "
        "actuation, and learned policy adaptation across real-world deployment trials."
    )
    mujoco_body = (
        "MuJoCo Playground: An Open-Source Framework for GPU-Accelerated Robot Learning\n\n"
        "Abstract\nWe introduce MuJoCo Playground, an open-source GPU physics simulator and "
        "benchmark suite for quadruped, humanoid, and dexterous hand reinforcement learning "
        "with real-time simulation pipelines, perception modules, and real-world deployment."
    )
    mobile_manip_body = (
        "Full-Stack Autonomous Mobile Manipulation System for Household Environments\n\n"
        "Abstract\nWe develop an integrated robotic system combining SLAM, trajectory "
        "optimization, visuomotor diffusion policy skills, and a cable-driven gripper for "
        "autonomous domestic deployment in unstructured homes."
    )
    for title, body in (
        ("paper_042", feast_body),
        ("FEAST: A Flexible Mealtime-Assistance System Tackling In-the-Wild Personalization", feast_body),
        ("paper_042", mujoco_body),
        ("MuJoCo Playground", mujoco_body),
        ("paper_042", mobile_manip_body),
    ):
        assert classify_contribution(title, body).primary_type == "system_integration"

    policy_body = (
        "Force-Grounded Diffusion Policy for Contact-Rich Manipulation\n\n"
        "Abstract\nWe train a visuomotor diffusion policy via imitation learning with action "
        "chunking and fingertip tactile feedback, evaluated on a real robot platform."
    )
    hand_body = (
        "A Tendon-Driven Dexterous Robotic Hand for In-Hand Manipulation\n\n"
        "Abstract\nWe present an underactuated cable-driven mechanical hand design with novel "
        "linkages and compliant actuation validated in a physics simulator."
    )
    control_body = (
        "Certifiable Nonlinear Control with Lyapunov Barrier Functions and Reachable Tubes\n\n"
        "Abstract\nWe derive formal stability guarantees and safe control barrier certificates "
        "for model predictive control on an autonomous mobile platform."
    )
    assert classify_contribution("paper_042", policy_body).primary_type == "learned_policy"
    assert classify_contribution("paper_042", hand_body).primary_type == "hardware_mechanism"
    assert classify_contribution("paper_042", control_body).primary_type == "control_theory"


def test_pool_is_reaudited_after_final_selection(candidate):
    profile = classify_contribution(candidate.title, candidate.blind_text)
    peers = [
        manuscript(f"p{i}", "Diffusion policy",
                   "Tactile feedback for manipulation. " * (i + 1)
                   + "Bimanual reaching in simulation. " * (13 - i)) for i in range(12)
    ]
    for k, expected in [(10, "full_cohort"), (6, "small_cohort"), (3, "pairwise_only"), (2, "audit_only")]:
        cohort = select_and_audit_cohort(candidate, profile, peers, k=k)
        scores = [p.similarity for p in cohort.selected_peers]
        assert scores == sorted(scores, reverse=True)
        assert len(scores) == cohort.audit.k_peers == k
        assert cohort.audit.cohort_tier == expected
        assert cohort.audit.mean_similarity == sum(scores) / k
        assert cohort.audit.min_similarity == min(scores)


def test_full_view_has_no_hidden_truncation():
    text = "A" * 32498 + "中间证据" + "B" * 32498
    pack = build_evidence_pack(manuscript("long", "Long paper", text), view="full")
    assert pack.kept_char_count == pack.raw_char_count == 65_000
    assert pack.compression_ratio == 1
    assert pack.snippets[0].char_span == (0, 65_000)
    assert pack.snippets[0].text == text


def test_extractive_spans_are_verbatim_and_budgeted():
    body = (
        "A challenging problem.\n\nWe hypothesize a lower error.\n\nUnlike prior work, we add feedback."
        "\n\nPreliminary results include 42 trials.\n\nWe propose a mechanism " + "x" * 8000
    )
    pack = build_evidence_pack(manuscript("p", "Example", body))
    assert pack.missing_categories == ["limitations_and_plan"]
    assert pack.kept_char_count < pack.raw_char_count
    assert len({s.category for s in pack.snippets}) == 5
    for snippet in pack.snippets:
        start, end = snippet.char_span
        assert body[start:end] == snippet.text
        assert hashlib.sha256(snippet.text.encode()).hexdigest() == snippet.content_sha256


def test_deterministic_arithmetic_check_flags_mismatch():
    flags = run_deterministic_arithmetic_checks("17/20 (90%), 17/20 (85%), 2/3 (66.7%)")
    assert len(flags) == 1 and "17/20" in flags[0] and "85%" in flags[0]


def test_section_headings_guide_selection_without_counting_empty_sections():
    text = "I. Hypothesis\nContact reduces drift.\n## Results\nErrors fell.\n## Limitations\n"
    pack = build_evidence_pack(manuscript("p", "Sections", text))
    assert [(s.category, s.text) for s in pack.snippets] == [
        ("hypothesis", "Contact reduces drift."), ("preliminary_evidence", "Errors fell."),
    ]
    assert "limitations_and_plan" in pack.missing_categories


def test_extractive_full_paper_prioritizes_method_equations_and_experiment_tables():
    intro_problem = "Contact-rich dexterous manipulation remains difficult under slip and occlusion."
    intro_mech_fluff = (
        "We propose a general framework for robotic tasks across diverse environments. " * 70
    )
    intro_ev_fluff = (
        "Preliminary results show promising outcomes across varied everyday scenes. " * 70
    )
    method_prose = (
        "Our modular software pipeline connects perception buffers to execution threads cleanly. " * 60
    )
    method_eq = (
        "Algorithm 1 optimizes the contact dynamics loss L(theta) = ||tau - J(q)^T f||^2 + lambda * V(x)."
    )
    method_thm = (
        "Theorem 1 bounds controller tracking error under bounded kinematics uncertainty."
    )
    exp_prose = (
        "We conducted evaluation sessions across tabletop workspaces with standardized object sets. " * 55
    )
    exp_table = (
        "Table 1: Our controller achieves 94.2% ± 1.8% success across 40 trials at 100 Hz, "
        "outperforming the baseline (68.0%) by 1.4x with 8.5 ms latency."
    )
    exp_ablation = (
        "Fig. 2 ablation removes force sensing and degrades accuracy by 3.4 cm."
    )
    limitations = (
        "Limitations include single-arm reachability; we plan bimanual experiments in Stage 2."
    )
    body = (
        "## Introduction\n"
        f"{intro_problem}\n\n{intro_mech_fluff}\n\n{intro_ev_fluff}\n\n"
        "We hypothesize that closed-loop force projection lowers slip error.\n\n"
        "Unlike prior work, we couple tactile force feedback directly in the objective.\n\n"
        "## Method\n"
        f"{method_prose}\n\n{method_eq}\n\n{method_thm}\n\n"
        "## Experiments\n"
        f"{exp_prose}\n\n{exp_table}\n\n{exp_ablation}\n\n"
        "## Limitations\n"
        f"{limitations}\n"
    )
    assert len(intro_mech_fluff) > 4400 and len(intro_ev_fluff) > 4000
    assert len(method_prose) > 4400 and len(exp_prose) > 4000
    pack = build_evidence_pack(manuscript("long_paper", "Full Paper", body), view="extractive")
    assert pack.missing_categories == []
    mech_text = "\n".join(s.text for s in pack.snippets if s.category == "mechanism")
    ev_text = "\n".join(s.text for s in pack.snippets if s.category == "preliminary_evidence")
    assert method_eq in mech_text and method_thm in mech_text
    assert exp_table in ev_text and exp_ablation in ev_text
    assert "We propose a general framework" not in mech_text
    assert "Preliminary results show promising outcomes" not in ev_text
    assert len(mech_text.replace("\n", "")) <= 4400
    assert len(ev_text.replace("\n", "")) <= 4000
    prev_end = 0
    for idx, snippet in enumerate(pack.snippets, start=1):
        start, end = snippet.char_span
        assert snippet.evidence_id == f"E{idx:03d}"
        assert start >= prev_end
        assert body[start:end] == snippet.text
        assert hashlib.sha256(snippet.text.encode("utf-8")).hexdigest() == snippet.content_sha256
        prev_end = end


def test_windows_unicode_paths(tmp_path, monkeypatch):
    path = tmp_path / "机器人研究" / "手稿.txt"
    path.parent.mkdir()
    text = "机器人触觉传感与控制实验。" * 50
    path.write_text(text, encoding="utf-8")
    assert load_document(path).raw_text == text
    cache_dir = path.parent / "缓存"
    monkeypatch.setenv("RSS_STAGE1_AUDIT_CACHE_DIR", str(cache_dir))
    cache = ContentAddressedCache()
    assert cache.cache_dir == cache_dir
    key = cache.make_key("审查", "模型", "提示", "1.0.0", load_document(path).content_sha256)
    cache.put(key, {"结果": "内容"})
    assert ContentAddressedCache().get(key) == {"结果": "内容"}


def test_program_manifest(tmp_path):
    html = """
    <!-- <a href="/2025/program/papers/2/">hidden</a> -->
    <a href="/2025/program/papers/1/"><b>Force &amp; Motion</b></a>
    <a href="1/">duplicate</a><a href="/2025/program/">Sessions</a>
    """
    papers = parse_program_index(html, 2025)
    assert len(papers) == 1 and papers[0].title == "Force & Motion"
    assert papers[0].url == "https://roboticsconference.org/2025/program/papers/1/"
    path = tmp_path / "manifest.json"
    pin = save_manifest(papers, 2025, path)
    assert load_manifest(path, pin) == papers
    path.write_text(path.read_text().replace("Force", "Altered"))
    with pytest.raises(ValueError, match="SHA-256"):
        load_manifest(path)


def test_provider_transports(tmp_path, monkeypatch):
    path = tmp_path / "图.png"
    path.write_bytes(b"image")
    codex = create_provider("codex:test:high")
    with patch("rss_stage1_audit.providers.codex_cli.subprocess.run") as run:
        run.return_value = CompletedProcess([], 0, stdout='{"ok": true}')
        response = codex.complete("审查", [path])
        args = run.call_args.args[0]
        assert args[:7] == ["codex", "exec", "--ephemeral", "--skip-git-repo-check", "-s", "read-only", "-m"]
        assert 'web_search="disabled"' in args and 'model_reasoning_effort="high"' in args
        assert args[args.index("-i") + 1] == str(path)
        assert run.call_args.kwargs["input"] == "审查" and run.call_args.kwargs["timeout"] == 960
        assert response.execution_mode == ExecutionMode.REMOTE_NO_TOOLS
        assert response.images_delivered and parse_json_object(response.raw_text) == {"ok": True}

    monkeypatch.delenv("OLLAMA_BASE_URL", raising=False)
    local = create_provider("ollama:vision:7b")
    assert local.model == "vision:7b" and local.execution_mode == ExecutionMode.LOCAL_OFFLINE
    monkeypatch.setenv("OPENAI_BASE_URL", "https://generativelanguage.googleapis.com/v1beta/openai/")
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    remote = create_provider("openai:gemini-test")
    with patch("rss_stage1_audit.providers.openai_compat.urlopen") as send:
        send.side_effect = lambda *a, **kw: BytesIO(b'{"choices":[{"message":{"content":"{}"}}]}')
        assert remote.complete("review", [path]).images_delivered
        req = send.call_args.args[0]
        assert req.full_url.endswith("/v1beta/openai/chat/completions")
        assert req.headers["Authorization"] == "Bearer test-key"
        content = json.loads(req.data)["messages"][0]["content"]
        assert content[1] == {"type": "image_url", "image_url": {"url": "data:image/png;base64,aW1hZ2U="}}
        assert not local.complete("text only").images_delivered


@pytest.mark.parametrize("raw", ["", "{}", "[]", "bad", "null", '{"x": NaN}', "{} extra"])
def test_invalid_provider_output(raw):
    with pytest.raises(ValueError):
        parse_json_object(raw)


def test_claude_and_gemini_provider_factory():
    bare_claude = create_provider("claude")
    assert isinstance(bare_claude, ClaudeCLIProvider)
    assert bare_claude.model == "sonnet"
    assert bare_claude.execution_mode == ExecutionMode.REMOTE_NO_TOOLS

    opus = create_provider("claude:opus")
    assert isinstance(opus, ClaudeCLIProvider) and opus.model == "opus"

    bare_gemini = create_provider("gemini")
    assert isinstance(bare_gemini, GeminiCLIProvider)
    assert bare_gemini.model == "gemini-2.5-pro"
    assert bare_gemini.execution_mode == ExecutionMode.REMOTE_NO_TOOLS

    flash = create_provider("gemini:gemini-2.5-flash")
    assert isinstance(flash, GeminiCLIProvider) and flash.model == "gemini-2.5-flash"

    for invalid in ("claude:", "gemini:", "claude:   ", "gemini:   "):
        with pytest.raises(ValueError):
            create_provider(invalid)


def test_claude_cli_provider_transport_and_honest_images(tmp_path):
    img = tmp_path / "page.png"
    img.write_bytes(b"png")
    provider = create_provider("claude:opus")
    with (
        patch("rss_stage1_audit.providers.claude_cli.shutil.which", return_value="/usr/local/bin/claude"),
        patch("rss_stage1_audit.providers.claude_cli.subprocess.run") as run,
    ):
        run.return_value = CompletedProcess([], 0, stdout='{"ok": true}')
        response = provider.complete("审查提示", [img])
        args = run.call_args.args[0]
        kwargs = run.call_args.kwargs
        assert args == [
            "/usr/local/bin/claude", "-p", "--model", "opus", "--tools", "", "--output-format", "text",
        ]
        assert kwargs["input"] == "审查提示"
        assert kwargs["capture_output"] is True and kwargs["text"] is True
        assert kwargs["encoding"] == "utf-8" and kwargs["errors"] == "replace"
        assert kwargs["timeout"] == 960.0 and not kwargs.get("shell")
        assert response.model == "opus"
        assert response.execution_mode == ExecutionMode.REMOTE_NO_TOOLS
        assert response.images_delivered is False
        assert parse_json_object(response.raw_text) == {"ok": True}


def test_gemini_cli_provider_transport_and_honest_images(tmp_path):
    img = tmp_path / "page.png"
    img.write_bytes(b"png")
    provider = create_provider("gemini:gemini-2.5-flash")
    with (
        patch("rss_stage1_audit.providers.gemini_cli.shutil.which", return_value="/usr/local/bin/gemini"),
        patch("rss_stage1_audit.providers.gemini_cli.subprocess.run") as run,
    ):
        run.return_value = CompletedProcess([], 0, stdout='{"ok": true}')
        response = provider.complete("审查提示", [img])
        args = run.call_args.args[0]
        kwargs = run.call_args.kwargs
        assert args == ["/usr/local/bin/gemini", "--model", "gemini-2.5-flash", "-p", ""]
        assert kwargs["input"] == "审查提示"
        assert kwargs["capture_output"] is True and kwargs["text"] is True
        assert kwargs["encoding"] == "utf-8" and kwargs["errors"] == "replace"
        assert kwargs["timeout"] == 960.0 and not kwargs.get("shell")
        assert response.model == "gemini-2.5-flash"
        assert response.execution_mode == ExecutionMode.REMOTE_NO_TOOLS
        assert response.images_delivered is False
        assert parse_json_object(response.raw_text) == {"ok": True}


@pytest.mark.parametrize(
    ("provider_cls", "module_path", "cli_name"),
    [
        (ClaudeCLIProvider, "rss_stage1_audit.providers.claude_cli", "claude"),
        (GeminiCLIProvider, "rss_stage1_audit.providers.gemini_cli", "gemini"),
    ],
)
def test_claude_and_gemini_cli_retry_and_missing_binary(provider_cls, module_path, cli_name):
    provider = provider_cls(max_retries=2)
    with (
        patch(f"{module_path}.shutil.which", return_value=cli_name),
        patch(f"{module_path}.time.sleep") as sleep,
        patch(f"{module_path}.subprocess.run") as run,
    ):
        run.side_effect = [
            CompletedProcess([cli_name], 1, stdout="", stderr="rate limited"),
            CalledProcessError(1, [cli_name], stderr="transient error"),
            CompletedProcess([cli_name], 0, stdout='{"recovered": true}'),
        ]
        response = provider.complete("prompt")
        assert run.call_count == 3 and sleep.call_count == 2
        assert parse_json_object(response.raw_text) == {"recovered": True}
        assert response.images_delivered is False

    failing = provider_cls(max_retries=1)
    with (
        patch(f"{module_path}.shutil.which", return_value=cli_name),
        patch(f"{module_path}.time.sleep") as sleep,
        patch(f"{module_path}.subprocess.run") as run,
    ):
        run.side_effect = [
            CompletedProcess([cli_name], 1, stdout="", stderr="err1"),
            CompletedProcess([cli_name], 1, stdout="", stderr="err2"),
        ]
        with pytest.raises(CalledProcessError):
            failing.complete("prompt")
        assert run.call_count == 2 and sleep.call_count == 1

    with (
        patch(f"{module_path}.shutil.which", return_value=None),
        patch(f"{module_path}.subprocess.run", side_effect=FileNotFoundError("not found")) as run,
    ):
        with pytest.raises(RuntimeError, match=rf"{cli_name}.*PATH"):
            provider.complete("prompt")
        assert run.call_count == 1
        assert run.call_args.args[0][0] == cli_name


def test_allow_cross_track_ranks_by_pure_similarity_not_track_bonus():
    cand = manuscript(
        "cand",
        "Reinforcement learning policy for modular climbing morphology",
        "We train a reinforcement learning policy for modular climbing robot morphology "
        "topology reconfiguration across stair and doorway obstacles. " * 10,
    )
    cand_profile = classify_contribution(cand.title, cand.blind_text)
    assert cand_profile.primary_type == "learned_policy"

    # Cross-track peer with much higher topical overlap (modular climbing morphology).
    close_hw = manuscript(
        "close_hw",
        "Modular climbing robot linkage and tendon actuator mechanism",
        "Modular climbing robot morphology topology reconfiguration across stair and doorway "
        "obstacles using tendon actuator linkages and mechanical hand design. " * 10,
    )
    # Same-track peer with low topical overlap (unrelated kitchen policy).
    far_policy = manuscript(
        "far_policy",
        "Diffusion policy for kitchen cup wiping",
        "We train a visuomotor diffusion policy with imitation learning for pouring coffee "
        "and wiping kitchen mugs. " * 10,
    )
    assert classify_contribution(close_hw.title, close_hw.blind_text).primary_type == "hardware_mechanism"
    assert classify_contribution(far_policy.title, far_policy.blind_text).primary_type == "learned_policy"

    strict = select_and_audit_cohort(cand, cand_profile, [close_hw, far_policy], k=1, strict_same_track=True)
    assert [p.doc.doc_id for p in strict.selected_peers] == ["far_policy"]

    cross = select_and_audit_cohort(cand, cand_profile, [close_hw, far_policy], k=1, strict_same_track=False)
    assert [p.doc.doc_id for p in cross.selected_peers] == ["close_hw"]


def test_topical_similarity_and_domain_tags_prefer_embodiment_over_boilerplate():
    assert "robot" in ROBOTICS_STOPWORDS and "framework" in ROBOTICS_STOPWORDS
    assert "world" not in ROBOTICS_STOPWORDS and "real" not in ROBOTICS_STOPWORDS
    assert "quadrotor" not in ROBOTICS_STOPWORDS and "simulator" not in ROBOTICS_STOPWORDS

    assert "aerial_quadrotor" in detect_domain_tags("Agile Quadrotor Racing via UAV Flight Control")
    assert "legged_quadruped" in detect_domain_tags("Perceptive Quadruped Parkour over Footholds")
    assert "surgical_medical" in detect_domain_tags("Autonomous Surgical Suturing on Deformable Tissues")
    assert "simulator_sim2real" in detect_domain_tags("Differentiable GPU Physics Simulator for Sim-to-Real")
    assert domain_overlap(frozenset(), frozenset({"aerial_quadrotor"})) == 0.0
    assert domain_overlap(frozenset({"aerial_quadrotor"}), frozenset({"aerial_quadrotor"})) == 1.0

    query = (
        "Agile Quadrotor Flight Control. We propose a novel generalizable robot framework "
        "for fast autonomous drone flight with experimental results."
    )
    peers = [
        "A Novel Generalizable Robot Framework with Fast Experimental Results for Diverse Tasks",
        "Vision-Based Autonomous UAV Flight Control for High-Speed Quadrotor Racing",
        "Autonomous Surgical Grasping and Suturing of Deformable Soft Tissues",
        "Quadruped Legged Locomotion Parkour over Rough Terrain",
        "GPU-Accelerated Differentiable Physics Simulator for Sim-to-Real Transfer",
    ]
    scores = compute_topical_similarities(query, peers, domain_weight=0.22)
    assert len(scores) == len(peers)
    assert all(0.0 <= s <= 1.0 for s in scores)
    # True aerial/quadrotor peer must decisively outscore generic robotics boilerplate and other subfields.
    assert scores[1] > scores[0] + 0.15
    assert scores[1] > scores[2] and scores[1] > scores[3] and scores[1] > scores[4]

    # Empty vocabulary and no domain tags degrades cleanly to zero.
    assert compute_topical_similarities("the robot method framework", ["the novel system", "prior work"]) == [0.0, 0.0]
    assert compute_topical_similarities(query, []) == []


def test_extract_retrieval_title_strips_authors_affiliations_and_venues():
    pdf_header = (
        "arXiv:2601.12345v1 [cs.RO] 12 Jan 2026\n"
        "Proceedings of RSS 2026\n"
        "Agile Quadrotor Flight via Residual\n"
        "Dynamics Learning\n"
        "Alice Smith1, Bob Jones2\n"
        "1 ETH Zurich, 2 MIT CSAIL\n"
        "alice@ethz.ch  https://github.com/team/quad\n\n"
        "Abstract\n"
        "We study agile quadrotor flight under wind disturbances."
    )
    extracted = extract_retrieval_title(pdf_header, fallback="draft_v2")
    assert extracted == "Agile Quadrotor Flight via Residual Dynamics Learning"
    for leak in ("Alice", "Bob", "ETH", "MIT", "@", "github", "arXiv", "RSS"):
        assert leak not in extracted

    single_author_pdf = (
        "Perceptive Quadruped Parkour over Rough Terrain\n"
        "Alice Smith\n"
        "Department of Mechanical Engineering, Stanford University\n"
        "Abstract\n"
        "We train a legged locomotion controller."
    )
    extracted_single = extract_retrieval_title(single_author_pdf, fallback="paper_01")
    assert extracted_single == "Perceptive Quadruped Parkour over Rough Terrain"
    assert "Alice" not in extracted_single and "Stanford" not in extracted_single

    comma_and_authors = (
        "RRT* Kinodynamic Motion Planning for Manipulators\n"
        "Alice Smith and Bob Jones\n"
        "Introduction\n"
        "We analyze sampling-based motion planning."
    )
    assert extract_retrieval_title(comma_and_authors, fallback="p001") == (
        "RRT* Kinodynamic Motion Planning for Manipulators"
    )

    markdown_doc = (
        "# Visuotactile Diffusion Policy for Dexterous Grasping\n"
        "Alice Smith, Bob Jones, Carol Lee\n"
        "## Abstract\n"
        "We propose a contact-grounded visuotactile policy."
    )
    extracted_md = extract_retrieval_title(markdown_doc, fallback="notes")
    assert extracted_md == "Visuotactile Diffusion Policy for Dexterous Grasping"
    assert "Alice" not in extracted_md and "Carol" not in extracted_md

    venue_titled = "RSS 2026: Differentiable Physics Simulator for Soft Robots\nAnonymous Authors\nAbstract\nBody."
    assert extract_retrieval_title(venue_titled, fallback="sim") == (
        "Differentiable Physics Simulator for Soft Robots"
    )

    # Body-only text without heading or single-word title safely falls back.
    assert extract_retrieval_title("## Abstract\nWe study tactile manipulation.", fallback="fallback_title") == "fallback_title"
    assert extract_retrieval_title("Title\nAlice Smith, University of Example\nAbstract\nBody.", fallback="fallback_title") == "fallback_title"
    assert extract_retrieval_title("We propose a general robotic method across diverse tasks. " * 10, fallback="fallback_title") == "fallback_title"


def test_select_and_audit_cohort_uses_candidate_retrieval_title_for_embodiment():
    # Candidate has opaque filename stem "draft_v2", but retrieval title identifies quadruped locomotion.
    cand = manuscript(
        "draft_v2",
        "draft_v2",
        "We train a reinforcement learning policy for agile terrain traversal with depth sensing "
        "and sim-to-real transfer across irregular step obstacles. " * 8,
    )
    retrieval_title = "Perceptive Quadruped Parkour Locomotion Policy"
    cand_profile = classify_contribution(retrieval_title, cand.blind_text)
    assert cand_profile.primary_type == "learned_policy"

    quadruped_peer = manuscript(
        "quad_peer",
        "Sim-to-Real Reinforcement Learning Policy for Quadruped Parkour Locomotion",
        "We train a reinforcement learning policy for quadruped parkour locomotion and foothold "
        "tracking over irregular terrain obstacles with depth sensing. " * 8,
    )
    kitchen_peer = manuscript(
        "kitchen_peer",
        "Visuomotor Diffusion Policy for Kitchen Cloth Folding",
        "We train a visuomotor diffusion policy via imitation learning for folding laundry "
        "and wiping tabletop surfaces with a parallel gripper. " * 8,
    )
    cohort = select_and_audit_cohort(
        cand,
        cand_profile,
        [kitchen_peer, quadruped_peer],
        k=2,
        strict_same_track=True,
        candidate_retrieval_title=retrieval_title,
    )
    assert [p.doc.doc_id for p in cohort.selected_peers] == ["quad_peer", "kitchen_peer"]
    assert cohort.selected_peers[0].similarity > cohort.selected_peers[1].similarity + 0.15


def test_pipeline_warns_on_low_similarity_and_sparse_strict_cohort(tmp_path):
    from rss_stage1_audit.pipeline import run_stage1_audit
    from rss_stage1_audit.providers import BaseProvider, ProviderResponse

    class _MinimalProvider(BaseProvider):
        execution_mode = ExecutionMode.LOCAL_OFFLINE
        model = "stub"

        def complete(self, prompt, image_paths=()):
            if "Role: Charter Planner" in prompt:
                return ProviderResponse(json.dumps({"extension_charter": []}), self.model, self.execution_mode, False)
            if "Bidirectional pairwise" in prompt:
                return ProviderResponse(
                    json.dumps({
                        "hypothesis_outcome": "EQUIVALENT",
                        "feasibility_outcome": "EQUIVALENT",
                        "summary": "Comparable scope.",
                    }),
                    self.model, self.execution_mode, False,
                )
            rating = {
                "status": "SCORED", "score": 3, "justification": "Grounded.",
                "why_not_higher": "Limited.", "counterarguments": ["Scope."],
                "evidence_quotes": ["quadrotor"],
            }
            payload = {
                "value_of_hypothesis": rating,
                "feasibility_of_conclusion": rating,
                "scientific_risks": [],
                "key_strengths": ["Clear hypothesis"],
                "notes": "Consistent.",
            }
            if "Role: Advocate" in prompt:
                payload["hypothesis_card"] = {
                    "core_hypothesis": "Residual dynamics improve quadrotor racing.",
                    "falsification_criterion": "No lap-time gain.",
                    "negative_result_value": "Bounds aerodynamic modeling benefit.",
                    "impact_scope": "limited_subfield",
                    "adoption_potential_summary": "Aerial robotics.",
                }
            return ProviderResponse(json.dumps(payload), self.model, self.execution_mode, False)

    draft = tmp_path / "draft_v2.md"
    draft.write_text(
        "# Agile Quadrotor Flight Policy under Aerodynamic Drag\n"
        "Alice Smith, ETH Zurich\n"
        "## Abstract\n"
        "We train a reinforcement learning policy for high-speed quadrotor drone racing "
        "under aerodynamic drag and motor saturation constraints. " * 6,
        encoding="utf-8",
    )
    refs_dir = tmp_path / "refs"
    refs_dir.mkdir()
    # One unrelated same-track policy peer -> low mean similarity AND sparse strict cohort (1/6).
    (refs_dir / "kitchen_policy.md").write_text(
        "## Abstract\n"
        "We train a visuomotor diffusion policy via imitation learning for folding laundry "
        "and sorting kitchen silverware on a tabletop workspace. " * 8,
        encoding="utf-8",
    )
    # Adjacent cross-track peer excluded under strict_same_track=True.
    (refs_dir / "tactile_sensor.md").write_text(
        "## Abstract\n"
        "We present an optical tactile fingertip sensor design and calibration array using "
        "elastomer taxels and photodiodes for force sensing. " * 8,
        encoding="utf-8",
    )

    review = run_stage1_audit(
        draft,
        _MinimalProvider(),
        refs_dir=refs_dir,
        k=6,
        strict_same_track=True,
        listwise_perms=0,
        workers=1,
    )
    assert review.audit.cohort_mean_similarity is not None
    assert review.audit.cohort_mean_similarity < 0.12
    assert any("Low peer topical similarity" in w for w in review.audit.warnings)
    assert any("strict same-track peers matched" in w for w in review.audit.warnings)


def test_select_and_audit_cohort_excludes_same_title_and_near_duplicate_self():
    cand_body = (
        "We train a fast off-policy reinforcement learning actor-critic policy with batch "
        "normalization, inverted residual blocks, and weight normalization for high-dimensional "
        "humanoid and quadruped robot control tasks across 25 benchmarks. " * 12
    )
    cand = manuscript("cand_local", "cand_local", cand_body)
    retrieval_title = "Fast Off-Policy Actor-Critic for High-Dimensional Robot Control"
    cand_profile = classify_contribution(retrieval_title, cand.blind_text)
    assert cand_profile.primary_type == "learned_policy"

    # Case 1: Same normalized title (different punctuation/spacing) with slightly different text.
    same_title_copy = manuscript(
        "p099.pdf",
        "Fast Off Policy Actor Critic for High Dimensional Robot Control",
        "Alternative proceedings abstract for our reinforcement learning actor-critic policy. " * 10,
    )
    # Case 2: Different filename/title stem, near-identical long body (arXiv vs camera-ready cut).
    near_dup_copy = manuscript(
        "arxiv_copy.pdf",
        "arxiv_copy",
        cand_body + " Additional footnote on hardware telemetry logging.",
    )
    distinct_peer = manuscript(
        "other_policy.pdf",
        "Visuomotor Diffusion Policy for Tactile Manipulation",
        "We train a visuomotor diffusion policy via imitation learning for contact-rich "
        "tabletop manipulation with fingertip tactile feedback. " * 12,
    )
    cohort = select_and_audit_cohort(
        cand,
        cand_profile,
        [same_title_copy, near_dup_copy, distinct_peer],
        k=5,
        strict_same_track=True,
        candidate_retrieval_title=retrieval_title,
    )
    assert [p.doc.doc_id for p in cohort.selected_peers] == ["other_policy.pdf"]
    assert cohort.excluded.get("p099.pdf") == "self or duplicate"
    assert cohort.excluded.get("arxiv_copy.pdf") == "self or duplicate"



