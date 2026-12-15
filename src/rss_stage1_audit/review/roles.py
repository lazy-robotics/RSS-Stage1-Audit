"""Blinded, independent Stage 1 roles and conservative synthesis."""

import json
import math
from collections import Counter
from collections.abc import Sequence
from statistics import median as _median
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from ..evidence.blind import BlindedDocument
from ..providers import BaseProvider, ImagePaths
from ..providers.cache import ContentAddressedCache
from ..schema import (
    AxisReview, AxisVoteSummary, CharterItem, EvidencePack, HypothesisCard, PanelSummary,
    RoleReview, ScientificRisk,
)
from ._requests import RULES, WINDOW, ReviewClient, client, evidence, parse_review_response

_REVIEW = """
Return value_of_hypothesis and feasibility_of_conclusion as separate objects, each with
status ("SCORED" or "INSUFFICIENT_EVIDENCE"), score (integer 1-4 or null if insufficient),
justification (concise, substantive first-principles reasoning), evidence_quotes (verbatim
string array), why_not_higher (empty string "" if scored 4; if scored < 4, state ONLY the
decisive substantive gap — never cite Stage 2 routine work or missing section headings),
counterarguments (string array). Also include key_strengths (string array), notes (string),
scientific_risks (array, empty if none). Each risk needs title, detail, evidence_quote,
severity (high/medium/low), stage ("stage1_blocking" if it threatens the core scientific
thesis or makes a decisive 7-week conclusion infeasible; "stage2_routine" if it is a
standard Stage 2 control/seed/audit/transfer check that does NOT penalize Stage 1 scores),
and category from """ + ", ".join(ScientificRisk.model_json_schema()["properties"]["category"]["enum"]) + "."
_ADVOCATE = """Role: Advocate (Senior Robotics Researcher). Make the strongest scientifically
defensible case on first principles: why the bottleneck matters to robotics, why the core
mechanism or paradigm insight is genuinely differentiated, what cross-robotics community
adoption it could unlock if confirmed (or decisively falsified), and why a decisive conclusion
is tractable within 7 weeks.
Anti-Sycophancy Discipline:
- Be a rigorous Senior Robotics Researcher, NOT a cheerleader or sycophant.
- NEVER invent unstated ablations, hidden mechanisms, or imagined fixes to rescue a broken
  manuscript. Judge ONLY what the manuscript actually formulates and supports.
- Score honestly across the full 1-4 official rubric:
  * Argue for 4/4 cross-robotics value when a genuinely differentiated, broadly transferable
    principle warrants it, distinguishing broad robotics paradigm reach (4/4) from solid
    subfield-specific impact (3/4), and ALREADY cleanly isolated low-risk feasibility (4/4)
    from well-grounded proposals with substantive 7-week work remaining (3/4).
  * If the manuscript as written is tautological or purely incremental scaling/tuning with no
    generalizable robotics principle, rests on blatantly confounded or unfair baselines with
    zero controlled isolation, abandons or bypasses its claimed core math/mechanism at runtime,
    depends on privileged oracle simulator state or physically impossible hardware/compute
    budgets, or relies on a brittle hardcoded heuristic, score 1/4 or 2/4 honestly -- do NOT
    inflate a fatally flawed manuscript to 3/4 or 4/4.
Also return hypothesis_card with core_hypothesis, falsification_criterion,
negative_result_value, impact_scope (limited_subfield/broad_robotics_community/unclear)
and adoption_potential_summary."""
_SKEPTIC = """Role: Skeptic (First-Principles Domain Referee). Score independently on 1-4.
Do NOT act as a boilerplate ML checklist auditor or apply camera-ready full-paper standards.
Focus strictly on substantive scientific threats:
- On Value of Hypothesis: challenge the CORE thesis itself -- is the targeted bottleneck
  genuine in real robotics or a benchmark artifact? Could a fundamentally simpler paradigm
  achieve the same gain? Are the central physical/modeling assumptions brittle under real
  robotics noise/dynamics, or are unrelated components bundled without real synergy?
  Apply crisp low-end boundaries:
  * 1/4 (Limited Interest) -- MANDATORY when any fatal hypothesis flaw is present:
    (a) blatantly confounded or unfair baselines with zero controlled isolation of the
        claimed mechanism;
    (b) claimed theoretical or algorithmic novelty that is mathematically trivial, decorative,
        or abandoned/bypassed in actual implementation;
    (c) purely incremental dataset/model scaling or hyperparameter/prompt tweaking with no
        generalizable robotics principle;
    (d) brittle hardcoded heuristics or benchmark-gaming tricks with no transferable insight;
    (e) vacuous, tautological, or unfalsifiable core claim.
  * 2/4 (Possibly Interesting): legitimate but narrow or derivative thesis where simpler
    baselines nearly suffice, or unresolved confounds/scope limits without fatal invalidation.
  * 3/4 (Interesting): solid subfield RSS paper with a genuine robotics mechanism whose
    primary impact remains specialized rather than cross-robotics.
  NEVER deduct points for missing literal "Hypothesis:" headings, single-benchmark Stage 1
  scope, or unfinished cross-embodiment/cross-sensor transfer.
- On Feasibility of Conclusion: apply crisp boundaries across the 7-week Stage 2 window:
  * 1/4 (Weak) -- MANDATORY when any fatal 7-week feasibility flaw is present:
    (a) core compute, latency, sensing, or physical assumptions are impossible by orders of
        magnitude (e.g., infeasible model size or control frequency on target hardware);
    (b) claimed real-world robotics conclusion rests purely on privileged oracle simulator
        state with no viable physical-world transfer path or real empirical signal;
    (c) zero viable empirical signal or experimental design capable of separating the claimed
        mechanism from confounds within 7 weeks;
    (d) unfalsifiable claims where no 7-week test can yield a decisive scientific verdict.
  * 2/4 (Limited): serious unresolved 7-week execution, hardware, or causal-isolation gaps
    without fatal physical impossibility, pure-oracle dependency, or complete confounding.
  * 3/4 (Good): well-grounded Stage 1 proposal with substantive 7-week execution, ablation,
    theoretical clarification, or planned physical robot validation remaining.
  * Routine Stage 2 controls (extra training seeds, compute-matched cadence checks, minor
    leakage/timing audits): classify as stage="stage2_routine" and NEVER treat them as a
    1-2/4 blocker.
Enforce strict prose-score consistency: if your prose identifies any fatal unrefuted flaw
listed above, you MUST assign 1/4 -- never soften a fatal critique into 2/4 and never hedge
with a polite 3/4.
Reserve 4/4 on Feasibility for proposals whose core causal mechanisms are ALREADY cleanly
isolated with low 7-week execution risk; award 4/4 on Value of Hypothesis when no substantive
first-principles objection undermines broad cross-robotics value.
Distinguish missing Stage 2 work from a demonstrated flaw."""
_AREA_CHAIR = """Role: Area Chair (Senior RSS Meta-Reviewer). Adjudicate neutrally and
independently between the Advocate and Skeptic reviews against the full blinded Stage 1
manuscript under the official RSS 2027 Stage 1 rubric.
Do NOT default blindly to either Advocate or Skeptic. Apply the Fatal-Flaw Veto vs
Non-Fatal Protection rule in BOTH Peer-Anchored and Standalone modes:
- Fatal-Flaw Veto (Anti-Splitting Rule): When Skeptic exposes a concrete, unrefuted fatal
  Stage 1 flaw supported by verbatim manuscript evidence -- (a) blatantly confounded or
  unfair baselines with zero controlled causal isolation; (b) claimed core math or method
  that is mathematically trivial, decorative, or abandoned/bypassed in actual implementation;
  (c) tautological or purely incremental scaling/tuning or a brittle hardcoded heuristic with
  no generalizable robotics principle; (d) physically or computationally impossible
  assumptions by orders of magnitude; or (e) pure privileged oracle-simulator evidence with
  no viable physical-world signal or falsifiable 7-week test -- DO NOT split the difference
  with a generous Advocate (Advocate 4 + Skeptic 1 != 3; Advocate 3 + Skeptic 1 != 2).
  Side decisively with 1/4! Enforce strict prose-score consistency: if your own adjudication
  confirms a fatal unrefuted flaw, your score MUST be 1/4 -- NEVER soften it into 2/4 or 3/4.
- Non-Fatal Stage 2 Protection: Conversely, when NO fatal unrefuted flaw exists and
  Skeptic's lower score rests only on stage2_routine controls, missing camera-ready polish,
  or non-fatal scope limits, do NOT mechanically take min(Advocate, Skeptic) -- uphold 4/4
  or 3/4 fairly.
Remember that single-paper absolute scoring in a vacuum suffers from calibration drift.
Peer-Anchored Adjudication:
- When `peer_anchored_cohort_evidence` is present in the dossier, use the blind same-track RSS
  peer ranking (rank percentile `r`, Plackett-Luce `pl_margin`, Kendall tau consistency, and
  bidirectional anchor pairwise W/L/T outcomes) TOGETHER with first-principles Advocate/Skeptic
  scrutiny to anchor `[1-4]` objectively on both axes:
  * Beating or matching strong same-track RSS peers with positive `pl_margin` and cross-subfield
    paradigm reach supports `4/4` on Value of Hypothesis (and ALREADY cleanly isolated core
    mechanisms with low 7-week execution risk supports `4/4` on Feasibility).
  * Mid-pack same-track standing, subfield-bounded impact, or well-grounded proposals carrying
    substantive 7-week execution or causal-isolation work aligns with `3/4` (a strong RSS score).
  * When `peer_anchored_cohort_evidence` shows bottom-quartile/bottom-10% collapse alongside
    fatal flaws, uphold `1/4` decisively. When reviewers expose serious non-fatal
    `stage1_blocking` flaws or the paper lands in the bottom-third peer ranking with negative
    `pl_margin`, uphold `1/4` or `2/4` instead of inflating to a polite `3/4`.
- When `peer_anchored_cohort_evidence` is absent (standalone audit), adjudicate neutrally on
  first principles using the full 1-to-4 calibration on both axes:
  * If Skeptic's 3/4 rests on formalistic nitpicks or `stage2_routine` controls while the core
    idea genuinely promises broadly transferable robotics impact, award 4/4 on Value of Hypothesis.
  * If Skeptic credibly shows subfield-bounded impact, uphold 3/4 on Value of Hypothesis even
    when the design is solid; likewise assign 3/4 (Good) on Feasibility when substantive 7-week
    ablations, theoretical clarifications, or physical robot trials remain, reserving 4/4
    (Very Strong) for proposals with ALREADY cleanly isolated mechanisms and minimal 49-day risk.
  * When reviewers expose fatal unrefuted flaws, enforce the Fatal-Flaw Veto and assign 1/4;
    when reviewers expose serious non-fatal `stage1_blocking` flaws, uphold `1/4` or `2/4`
    instead of inflating to a polite `3/4` (never treat `stage2_routine` controls as 1-2/4 blockers).
Explicitly state why you sided with Advocate, Skeptic, or between them on each axis (and cite
peer-anchored evidence whenever provided).
Only add scientific_risks if Advocate and Skeptic missed an important point."""


def _body(doc: BlindedDocument, pack: EvidencePack) -> str:
    if not doc.extraction_valid or not doc.blinding_passed or doc.doc_id != pack.paper_id:
        raise ValueError("Expected matching, valid blinded evidence")
    return evidence(pack)


def _invalid() -> AxisReview:
    return AxisReview(status="INVALID", score=None, justification="Invalid response after retry.")


def _review(
    role: str, instructions: str, body: str, transport: ReviewClient,
    *, image_paths: ImagePaths = (), run_index: int = 1,
) -> tuple[HypothesisCard | None, RoleReview]:
    def parse(data: dict[str, Any]) -> tuple[HypothesisCard | None, RoleReview]:
        fields = data.copy()
        card = HypothesisCard.model_validate(fields.pop("hypothesis_card", None)) if role == "Advocate" else None
        fields.update(role_name=role, model=transport.provider.model)
        return card, RoleReview.model_validate(fields)

    result, response = transport.ask(
        role, instructions + "\n" + RULES + _REVIEW, body, parse,
        image_paths=image_paths, run_index=run_index,
    )
    if result is not None:
        card, review = result
        return card, review.model_copy(update={"model": response.model})

    # A bad score must not invalidate an independently well-formed sibling axis.
    try:
        data = parse_review_response(response.raw_text)
    except ValueError:
        data = {}

    def recover(key: str) -> AxisReview:
        try:
            return AxisReview.model_validate(data.get(key), context={"axis": key})
        except ValidationError:
            return _invalid()

    try:
        card = HypothesisCard.model_validate(data.get("hypothesis_card"))
    except ValidationError:
        card = None
    risks = []
    if isinstance(data.get("scientific_risks"), list):
        for item in data["scientific_risks"]:
            try:
                risks.append(ScientificRisk.model_validate(item))
            except ValidationError:
                continue
    return card, RoleReview(
        role_name=role, model=response.model, scientific_risks=risks, key_strengths=[],
        notes="Incomplete role response after retry. Only independently validated fields retained.",
        value_of_hypothesis=recover("value_of_hypothesis"),
        feasibility_of_conclusion=recover("feasibility_of_conclusion"),
    )


def run_advocate_review(
    blind_doc: BlindedDocument, evidence_pack: EvidencePack, provider: BaseProvider | ReviewClient,
    cache: ContentAddressedCache | None = None, *, image_paths: ImagePaths = (), run_index: int = 1,
) -> tuple[HypothesisCard, RoleReview]:
    card, review = _review(
        "Advocate", _ADVOCATE, _body(blind_doc, evidence_pack), client(provider, cache),
        image_paths=image_paths, run_index=run_index,
    )
    if card is None:
        missing = "Unavailable due to invalid advocate response."
        card = HypothesisCard(core_hypothesis=missing, falsification_criterion=missing,
                              negative_result_value=missing, impact_scope="unclear",
                              adoption_potential_summary=missing)
    return card, review


def run_skeptic_review(
    blind_doc: BlindedDocument, evidence_pack: EvidencePack, deterministic_checks: list[str],
    provider: BaseProvider | ReviewClient, cache: ContentAddressedCache | None = None,
    *, image_paths: ImagePaths = (), run_index: int = 1,
) -> RoleReview:
    body = ("Deterministic arithmetic checks: " + json.dumps(deterministic_checks)
            + "\n" + _body(blind_doc, evidence_pack))
    return _review(
        "Skeptic", _SKEPTIC, body, client(provider, cache),
        image_paths=image_paths, run_index=run_index,
    )[1]


def run_area_chair_review(
    blind_doc: BlindedDocument, evidence_pack: EvidencePack,
    advocate: RoleReview | Sequence[RoleReview], skeptic: RoleReview | Sequence[RoleReview],
    deterministic_checks: list[str], provider: BaseProvider | ReviewClient,
    cache: ContentAddressedCache | None = None, *, image_paths: ImagePaths = (), run_index: int = 1,
    cohort_evidence: dict[str, Any] | None = None,
) -> RoleReview:
    advs = [advocate] if isinstance(advocate, RoleReview) else list(advocate)
    skeps = [skeptic] if isinstance(skeptic, RoleReview) else list(skeptic)
    payload: dict[str, Any] = {
        "advocate_reviews": [r.model_dump() for r in advs],
        "skeptic_reviews": [r.model_dump() for r in skeps],
        "deterministic_checks": deterministic_checks,
    }
    if cohort_evidence is not None:
        payload["peer_anchored_cohort_evidence"] = cohort_evidence
    dossier = json.dumps(payload, ensure_ascii=False)
    body = "Role reviews to adjudicate:\n" + dossier + "\n\n" + _body(blind_doc, evidence_pack)
    return _review(
        "Area Chair", _AREA_CHAIR, body, client(provider, cache),
        image_paths=image_paths, run_index=run_index,
    )[1]


class _Plan(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    extension_charter: list[CharterItem] = Field(min_length=3, max_length=5)

    @model_validator(mode="after")
    def check_plan(self) -> "_Plan":
        if sum(item.estimated_days for item in self.extension_charter) > WINDOW:
            raise ValueError("Charter exceeds the extension window")
        actions = set()
        for item in self.extension_charter:
            if item.estimated_days < 1 or not item.controlled_variables:
                raise ValueError("Positive days and controls required")
            values = [s for s in item.model_dump().values() if isinstance(s, str)]
            if not all(s.strip() for s in values + item.controlled_variables):
                raise ValueError("Blank charter field")
            actions.add(item.required_action.strip().casefold())
        if len(actions) != len(self.extension_charter):
            raise ValueError("Repeated action")
        return self


def run_charter_planner(
    blind_doc: BlindedDocument, evidence_pack: EvidencePack, hypothesis_card: HypothesisCard,
    scientific_risks: list[ScientificRisk], provider: BaseProvider | ReviewClient,
    cache: ContentAddressedCache | None = None, constraints_note: str = "",
    *, image_paths: ImagePaths = (), run_index: int = 1,
) -> list[CharterItem]:
    instructions = f"""Role: Charter Planner. Produce a 7-week Extension Charter.
{RULES}
Prioritize any stage1_blocking risks first, then organize stage2_routine controls cleanly into
the 7-week schedule. Return extension_charter, an array of 3-5 distinct concrete actions in
priority order. Use positive integer estimated_days totaling at most {WINDOW}, nonempty string
array controlled_variables and nonempty strings elsewhere. Specify quantitative decision
criteria, what would falsify the claim, when the result is inconclusive, and a
resource-aware fallback. Required keys: {', '.join(CharterItem.model_fields)}."""
    body = json.dumps({
        "hypothesis_card": hypothesis_card.model_dump(),
        "scientific_risks": [r.model_dump() for r in scientific_risks],
        "constraints": constraints_note,
    }, ensure_ascii=False) + "\n" + _body(blind_doc, evidence_pack)
    plan, _ = client(provider, cache).ask(
        "charter", instructions, body, _Plan.model_validate,
        image_paths=image_paths, run_index=run_index,
    )
    return plan.extension_charter if plan else []


def select_best_charter(
    candidates: Sequence[list[CharterItem]], scientific_risks: Sequence[ScientificRisk],
) -> list[CharterItem]:
    """Choose the valid 49-day charter covering the most blocking and routine scientific risks."""
    valid = [plan for plan in candidates if plan]
    if not valid:
        return []
    if len(valid) == 1:
        return valid[0]

    def _tokens(text: str) -> set[str]:
        return {tok for tok in text.casefold().split() if len(tok) >= 4}

    blocking_tokens = [_tokens(r.title) for r in scientific_risks if r.stage == "stage1_blocking"]
    routine_tokens = [_tokens(r.title) for r in scientific_risks if r.stage == "stage2_routine"]

    def _score(plan: list[CharterItem]) -> tuple[int, int, int, int]:
        blob = _tokens(" ".join(
            f"{item.scientific_risk} {item.required_action} {item.motivation} {item.measurement}"
            for item in plan
        ))
        block_hits = sum(1 for toks in blocking_tokens if toks and (toks & blob))
        routine_hits = sum(1 for toks in routine_tokens if toks and (toks & blob))
        total_controls = sum(len(item.controlled_variables) for item in plan)
        total_days = sum(item.estimated_days for item in plan)
        return (block_hits, routine_hits, total_controls, total_days)

    return max(valid, key=_score)


def summarize_axis_votes(reviews: Sequence[RoleReview], attr: str) -> AxisVoteSummary:
    scores = [
        getattr(r, attr).score for r in reviews
        if getattr(r, attr).status == "SCORED" and getattr(r, attr).score is not None
    ]
    if not scores:
        return AxisVoteSummary()
    mode_count = Counter(scores).most_common(1)[0][1]
    return AxisVoteSummary(
        scores=scores,
        median=round(float(_median(scores)), 4),
        mean=round(sum(scores) / len(scores), 4),
        min_score=min(scores),
        max_score=max(scores),
        agreement_ratio=round(mode_count / len(scores), 4),
    )


def synthesize_panel_reviews(
    advocates: Sequence[RoleReview],
    skeptics: Sequence[RoleReview],
    chairs: Sequence[RoleReview] = (),
    *,
    runs_per_model: int = 1,
    panel_models: Sequence[str] = (),
) -> tuple[AxisReview, AxisReview, PanelSummary, list[str], list[ScientificRisk]]:
    """Aggregate a single or multi-sample review panel with transparent vote distributions."""
    if not advocates or not skeptics:
        raise ValueError("Expected at least one Advocate and one Skeptic review")
    if len(advocates) == 1 and len(skeptics) == 1 and len(chairs) <= 1:
        val, feas, diffs, risks = synthesize_role_reviews(
            advocates[0], skeptics[0], chairs[0] if chairs else None,
        )
    else:
        differences: list[str] = []

        def aggregate(key: str, name: str, attr: str) -> AxisReview:
            adv_axes = [getattr(r, attr) for r in advocates]
            sk_axes = [getattr(r, attr) for r in skeptics]
            ch_axes = [getattr(r, attr) for r in chairs]
            valid_chairs = [ax for ax in ch_axes if ax.status == "SCORED" and ax.score is not None]
            adv_scores = [ax.score for ax in adv_axes if ax.status == "SCORED" and ax.score is not None]
            sk_scores = [ax.score for ax in sk_axes if ax.status == "SCORED" and ax.score is not None]
            quotes = list(dict.fromkeys(q for ax in (*valid_chairs, *adv_axes, *sk_axes) for q in ax.evidence_quotes))
            counters = list(dict.fromkeys(c for ax in (*valid_chairs, *adv_axes, *sk_axes) for c in ax.counterarguments))
            if valid_chairs:
                ch_scores = [ax.score for ax in valid_chairs]
                chosen_score = int(math.floor(_median(ch_scores)))
                primary = next((ax for ax in valid_chairs if ax.score == chosen_score), valid_chairs[0])
                all_scores = set(adv_scores + sk_scores + ch_scores)
                reasons = primary.justification
                if len(all_scores) > 1:
                    split = (f"{name} — Advocate {adv_scores} vs Skeptic {sk_scores} "
                             f"→ Area Chair {ch_scores} (adjudicated {chosen_score}).")
                    differences.append(split)
                    reasons = f"{split} {primary.justification}"
                    counters.append(split)
                return AxisReview.model_validate(dict(
                    score=chosen_score, status="SCORED", justification=reasons,
                    counterarguments=counters, evidence_quotes=quotes,
                    why_not_higher=primary.why_not_higher,
                ), context={"axis": key})

            all_valid = adv_scores + sk_scores
            score = min(all_valid, default=None)
            status = "SCORED" if all_valid else (
                "INVALID" if all(ax.status == "INVALID" for ax in (*adv_axes, *sk_axes))
                else "INSUFFICIENT_EVIDENCE"
            )
            split = f"{name} — Advocate {adv_scores} vs Skeptic {sk_scores}. Retained {score}."
            if len(set(all_valid)) > 1:
                differences.append(split)
                counters.append(split)
            reasons = f"{split} Advocate: {adv_axes[0].justification} | Skeptic: {sk_axes[0].justification}"
            return AxisReview.model_validate(dict(
                score=score, status=status, justification=reasons,
                counterarguments=counters, evidence_quotes=quotes,
                why_not_higher=" | ".join(dict.fromkeys(filter(None, [ax.why_not_higher for ax in (*adv_axes, *sk_axes)]))),
            ), context={"axis": key})

        val = aggregate("value_of_hypothesis", "Value of Hypothesis", "value_of_hypothesis")
        feas = aggregate("feasibility_of_conclusion", "Feasibility of Conclusion", "feasibility_of_conclusion")
        stage_rank = {"stage1_blocking": 0, "stage2_routine": 1}
        severity = {"high": 0, "medium": 1, "low": 2}
        all_risks = [risk for r in (*advocates, *skeptics, *chairs) for risk in r.scientific_risks]
        unique: dict[tuple[str, str], ScientificRisk] = {}
        for risk in sorted(all_risks, key=lambda r: (stage_rank[r.stage], severity[r.severity])):
            unique.setdefault((risk.category, " ".join(risk.title.casefold().split())), risk)
        diffs, risks = differences, list(unique.values())

    models = list(dict.fromkeys(panel_models or [r.model for r in (*advocates, *skeptics, *chairs)]))
    panel = PanelSummary(
        runs_per_model=runs_per_model,
        panel_models=models,
        advocate_hypothesis=summarize_axis_votes(advocates, "value_of_hypothesis"),
        advocate_feasibility=summarize_axis_votes(advocates, "feasibility_of_conclusion"),
        skeptic_hypothesis=summarize_axis_votes(skeptics, "value_of_hypothesis"),
        skeptic_feasibility=summarize_axis_votes(skeptics, "feasibility_of_conclusion"),
        chair_hypothesis=summarize_axis_votes(chairs, "value_of_hypothesis"),
        chair_feasibility=summarize_axis_votes(chairs, "feasibility_of_conclusion"),
    )
    return val, feas, panel, diffs, risks


def synthesize_role_reviews(
    advocate: RoleReview, skeptic: RoleReview, chair: RoleReview | None = None,
) -> tuple[AxisReview, AxisReview, list[str], list[ScientificRisk]]:
    differences: list[str] = []

    def combine(
        key: str, name: str, a: AxisReview, b: AxisReview, c: AxisReview | None,
    ) -> AxisReview:
        if c is not None and c.status == "SCORED" and c.score is not None:
            counters = list(dict.fromkeys(c.counterarguments + a.counterarguments + b.counterarguments))
            quotes = list(dict.fromkeys(c.evidence_quotes + a.evidence_quotes + b.evidence_quotes))
            reasons = c.justification
            if len({(a.status, a.score), (b.status, b.score), (c.status, c.score)}) > 1:
                split = (f"{name} — Advocate {a.score or a.status} vs Skeptic {b.score or b.status} "
                         f"→ Area Chair adjudicated {c.score}.")
                differences.append(split)
                reasons = f"{split} {c.justification}"
                counters.append(split)
            return AxisReview.model_validate(dict(
                score=c.score, status="SCORED", justification=reasons, counterarguments=counters,
                evidence_quotes=quotes, why_not_higher=c.why_not_higher,
            ), context={"axis": key})

        scores = [v.score for v in (a, b) if v.score is not None]
        score = min(scores, default=None)
        reasons = f"Advocate: {a.justification} | Skeptic: {b.justification}"
        counters = list(dict.fromkeys(a.counterarguments + b.counterarguments))
        if (a.status, a.score) != (b.status, b.score):
            choice = f"Retained {score}" if scores else "No valid score"
            split = f"{name} — Advocate {a.score or a.status} vs Skeptic {b.score or b.status}. {choice}."
            differences.append(split)
            reasons = f"{split} {reasons}"
            counters.append(split)
        elif a.justification.strip().casefold() != b.justification.strip().casefold():
            # Surface competing readings without claiming semantic contradiction.
            differences.append(f"{name} — Same rating, different rationales. {reasons}")
        elif (a.why_not_higher, a.counterarguments) != (b.why_not_higher, b.counterarguments):
            left = " ".join([a.why_not_higher, *a.counterarguments]).strip()
            right = " ".join([b.why_not_higher, *b.counterarguments]).strip()
            differences.append(f"{name} — Different caveats. Advocate: {left} | Skeptic: {right}")
        status = "SCORED" if scores else (
            "INVALID" if a.status == b.status == "INVALID" else "INSUFFICIENT_EVIDENCE"
        )
        return AxisReview.model_validate(dict(
            score=score, status=status, justification=reasons, counterarguments=counters,
            evidence_quotes=list(dict.fromkeys(a.evidence_quotes + b.evidence_quotes)),
            why_not_higher=" | ".join(dict.fromkeys(filter(None, [a.why_not_higher, b.why_not_higher]))),
        ), context={"axis": key})

    value = combine(
        "value_of_hypothesis", "Value of Hypothesis",
        advocate.value_of_hypothesis, skeptic.value_of_hypothesis,
        chair.value_of_hypothesis if chair else None,
    )
    feasibility = combine(
        "feasibility_of_conclusion", "Feasibility of Conclusion",
        advocate.feasibility_of_conclusion, skeptic.feasibility_of_conclusion,
        chair.feasibility_of_conclusion if chair else None,
    )
    stage_rank = {"stage1_blocking": 0, "stage2_routine": 1}
    severity = {"high": 0, "medium": 1, "low": 2}
    all_risks = [*advocate.scientific_risks, *skeptic.scientific_risks, *(chair.scientific_risks if chair else ())]
    unique: dict[tuple[str, str], ScientificRisk] = {}
    for risk in sorted(all_risks, key=lambda r: (stage_rank[r.stage], severity[r.severity])):
        unique.setdefault((risk.category, " ".join(risk.title.casefold().split())), risk)
    return value, feasibility, differences, list(unique.values())
