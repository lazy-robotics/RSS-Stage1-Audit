"""Strict data contracts for evidence, reviews and Stage 1 comparisons."""

from enum import StrEnum
from typing import Annotated, Any, Literal, Self

from pydantic import (
    BaseModel, ConfigDict, Field, StrictInt, ValidationInfo, model_validator,
)

from .protocol import (
    FEASIBILITY_OF_CONCLUSION_LABELS, VALUE_OF_HYPOTHESIS_LABELS, ExecutionMode,
)

View = Literal["extractive", "full"]
EvidenceCategory = Literal[
    "problem", "hypothesis", "mechanism", "delta", "preliminary_evidence", "limitations_and_plan"
]
CohortTier = Literal["full_cohort", "small_cohort", "pairwise_only", "audit_only"]
Stage1VerdictTier = Literal["STRONG_PASS", "PASS", "BORDERLINE", "REJECT", "UNSCORED"]
Count = Annotated[int, Field(ge=0)]
Ratio = Annotated[float, Field(ge=0, le=1)]


class _StrictModel(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", allow_inf_nan=False)


class ExtractionStatus(StrEnum):
    NATIVE_OK = "NATIVE_OK"
    EXTRACTION_FAILED = "EXTRACTION_FAILED"


class ContributionType(StrEnum):
    HARDWARE_MECHANISM = "hardware_mechanism"
    SENSOR_DESIGN = "sensor_design"
    CONTROL_THEORY = "control_theory"
    LEARNED_POLICY = "learned_policy"
    PERCEPTION_ESTIMATION = "perception_estimation"
    PLANNING_MOTION = "planning_motion"
    SYSTEM_INTEGRATION = "system_integration"
    UNKNOWN = "unknown"


class ContributionProfile(_StrictModel):
    primary_type: ContributionType
    secondary_types: list[ContributionType] = Field(default_factory=list)
    embodiment: str = ""
    validation_paradigm: str = ""
    keywords: list[str] = Field(default_factory=list)


class EvidenceSnippet(_StrictModel):
    evidence_id: str
    category: EvidenceCategory
    text: str
    char_span: tuple[Count, Count]
    content_sha256: str


class EvidencePack(_StrictModel):
    paper_id: str
    view: View
    snippets: list[EvidenceSnippet]
    raw_char_count: Count
    kept_char_count: Count
    compression_ratio: Ratio
    missing_categories: list[EvidenceCategory]


class HypothesisCard(_StrictModel):
    core_hypothesis: str
    falsification_criterion: str
    negative_result_value: str
    impact_scope: Literal["limited_subfield", "broad_robotics_community", "unclear"]
    adoption_potential_summary: str


class AxisReview(_StrictModel):
    """An isolated review defaults to the primary axis unless context specifies feasibility."""

    # A single input review may be reused for both axes with different label scales.
    model_config = ConfigDict(revalidate_instances="always")

    status: Literal["SCORED", "INSUFFICIENT_EVIDENCE", "INVALID"]
    score: StrictInt | None = Field(default=None, ge=1, le=4)
    label: str = ""
    justification: str
    evidence_quotes: list[str] = Field(default_factory=list)
    counterarguments: list[str] = Field(default_factory=list)
    why_not_higher: str = ""

    @model_validator(mode="after")
    def derive_label(self, info: ValidationInfo) -> Self:
        if (self.status == "SCORED") != (self.score is not None):
            raise ValueError("A score is required exactly when status is SCORED")
        axis = info.field_name or (info.context or {}).get("axis")
        labels = (
            FEASIBILITY_OF_CONCLUSION_LABELS
            if axis == "feasibility_of_conclusion"
            else VALUE_OF_HYPOTHESIS_LABELS
        )
        self.label = labels[self.score] if self.score is not None else ""
        return self


class ScientificRisk(_StrictModel):
    category: Literal[
        "problem_relevance", "modeling_assumption", "observation_leakage", "temporal_leakage",
        "unfair_baseline", "causal_confound", "arithmetic_inconsistency", "physical_feasibility",
        "statistical_validity", "generalization_overclaim", "falsifiability_gap", "other",
    ]
    severity: Literal["high", "medium", "low"]
    stage: Literal["stage1_blocking", "stage2_routine"] = "stage1_blocking"
    title: str
    detail: str
    evidence_quote: str


class CharterItem(_StrictModel):
    hypothesis_link: str
    scientific_risk: str
    required_action: str
    motivation: str
    controlled_variables: list[str]
    measurement: str
    positive_interpretation: str
    negative_interpretation: str
    inconclusive_condition: str
    estimated_days: Count
    fallback_plan: str


class PairwiseAxisOutcome(StrEnum):
    A_STRONGER = "A_STRONGER"
    B_STRONGER = "B_STRONGER"
    EQUIVALENT = "EQUIVALENT"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"
    INCOMPARABLE = "INCOMPARABLE"
    INVALID = "INVALID"


class PairwisePeerResult(_StrictModel):
    peer_id: str
    peer_title: str
    peer_track: str
    hypothesis_outcome: PairwiseAxisOutcome
    feasibility_outcome: PairwiseAxisOutcome
    hypothesis_swap_consistent: bool
    feasibility_swap_consistent: bool
    summary: str
    raw_calls: list[dict[str, Any]] = Field(default_factory=list)


class AxisComparisonStats(_StrictModel):
    wins: Count
    losses: Count
    ties: Count
    unstable_or_insufficient: Count
    incomparable: Count
    advantage_ratio: Ratio | None = None
    coverage: Ratio = 0.0

    @model_validator(mode="after")
    def derive_rates(self) -> Self:
        comparable = self.wins + self.losses + self.ties
        total = comparable + self.unstable_or_insufficient + self.incomparable
        self.advantage_ratio = (self.wins + 0.5 * self.ties) / comparable if comparable else None
        self.coverage = comparable / total if total else 0.0
        return self


class ComparisonSummary(_StrictModel):
    view: View
    cohort_tier: CohortTier
    k_peers: Count
    hypothesis_stats: AxisComparisonStats
    feasibility_stats: AxisComparisonStats
    swap_flip_rate: Ratio
    peer_results: list[PairwisePeerResult]
    selected_anchors: list[str] = Field(default_factory=list)


class ListwiseAxisSummary(_StrictModel):
    axis: Literal["value_of_hypothesis", "feasibility_of_conclusion"]
    permutations: Count
    valid_permutations: Count
    candidate_ranks: list[Count] = Field(default_factory=list)
    mean_rank: float | None = None
    rank_std: float | None = None
    rank_percentile: Ratio | None = None
    top_quartile_rate: Ratio | None = None
    mean_kendall_tau: float | None = None
    pl_theta_candidate: float | None = None
    pl_margin: float | None = None
    pl_margin_ci90: tuple[float, float] | None = None
    borda_order: list[str] = Field(default_factory=list)
    peer_order_by_pl: list[str] = Field(default_factory=list)
    per_paper_mean_rank: dict[str, float] = Field(default_factory=dict)
    per_paper_theta: dict[str, float] = Field(default_factory=dict)


class ListwiseSummary(_StrictModel):
    view: View
    cohort_tier: CohortTier
    n_papers: Count
    hypothesis: ListwiseAxisSummary
    feasibility: ListwiseAxisSummary


class AxisVoteSummary(_StrictModel):
    scores: list[StrictInt] = Field(default_factory=list)
    median: float | None = None
    mean: float | None = None
    min_score: StrictInt | None = None
    max_score: StrictInt | None = None
    agreement_ratio: Ratio | None = None


class PanelSummary(_StrictModel):
    runs_per_model: Count
    panel_models: list[str]
    advocate_hypothesis: AxisVoteSummary
    advocate_feasibility: AxisVoteSummary
    skeptic_hypothesis: AxisVoteSummary
    skeptic_feasibility: AxisVoteSummary
    chair_hypothesis: AxisVoteSummary
    chair_feasibility: AxisVoteSummary


class _ReviewAxes(_StrictModel):
    value_of_hypothesis: AxisReview
    feasibility_of_conclusion: AxisReview


class RoleReview(_ReviewAxes):
    role_name: str
    model: str
    scientific_risks: list[ScientificRisk]
    key_strengths: list[str]
    notes: str


class ProtocolAudit(_StrictModel):
    execution_mode: ExecutionMode
    blinding_passed: bool
    extraction_valid: bool
    candidate_page_count: Count | None = None
    page_budget_warning: str | None = None
    cohort_audited: bool
    cohort_mean_similarity: Ratio | None = None
    models_used: list[str]
    images_delivered_by_model: dict[str, bool]
    warnings: list[str]
    notes: list[str]


class Stage1Verdict(_StrictModel):
    tier: Stage1VerdictTier
    label_en: str
    label_zh: str
    summary_en: str
    summary_zh: str
    basis: list[str] = Field(default_factory=list)


class Stage1Review(_ReviewAxes):
    schema_version: Literal["1.0.0"] = "1.0.0"
    protocol_id: Literal["rss2027_stage1"] = "rss2027_stage1"
    candidate_id: str
    candidate_title: str
    contribution_profile: ContributionProfile
    hypothesis_card: HypothesisCard
    stage1_verdict: Stage1Verdict | None = None
    role_reviews: list[RoleReview]
    panel_summary: PanelSummary | None = None
    model_disagreements: list[str]
    scientific_risks: list[ScientificRisk]
    deterministic_checks: list[str]
    comparison: ComparisonSummary | None = None
    stress_test_comparison: ComparisonSummary | None = None
    listwise: ListwiseSummary | None = None
    extension_charter: list[CharterItem]
    audit: ProtocolAudit
