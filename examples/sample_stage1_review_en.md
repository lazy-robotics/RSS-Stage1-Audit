# RSS 2027 Stage 1 · Event-Triggered Variable Compliance for Contact-Rich Robotic Insertion (Synthetic Example)

> **Author diagnostic only. Not an official RSS review. No uncalibrated acceptance probability is computed.**

## Executive summary

| Measure | Finding |
| --- | --- |
| Stage 1 verdict (diagnostic) | **Strong Pass** — Top-tier 4/4 hypothesis with solid 7-week feasibility and strong same-track standing; Stage 2 ready. |
| Value of Hypothesis [1-4] | 4/4 · Strongly Interesting |
| Feasibility of Conclusion [1-4] | 4/4 · Very Strong |
| Contribution track | learned_policy |
| Role agreement / disagreements | 1 differences detailed below |
| Multi-sample review panel | 2 models × 2 runs · Advocate Hyp [4, 4, 4, 3] / Feas [4, 4, 4, 4] · Skeptic Hyp [3, 3, 4, 3] / Feas [4, 4, 3, 4] · Area Chair Hyp [4, 4] / Feas [4, 4] |
| Same-track listwise rank · Extractive evidence · Value of Hypothesis | Mean rank 1.67 / 7 (Peer pct 88.9% · Δ_PL +1.07) · Perms [2, 1, 2] · Kendall τ = 0.84 |
| Same-track listwise rank · Extractive evidence · Feasibility of Conclusion | Mean rank 2.33 / 7 (Peer pct 77.8% · Δ_PL +0.68) · Perms [2, 2, 3] · Kendall τ = 0.78 |
| Same-track · Extractive evidence · Value of Hypothesis | W/L/T 4/0/2 · Coverage 100.0% · Swap-flip 0.0% |
| Same-track · Extractive evidence · Feasibility of Conclusion | W/L/T 1/0/5 · Coverage 100.0% · Swap-flip 0.0% |
| Stage 1 high blockers / Stage 2 routine | 1 / 1 |
| Top 3 recommended actions | 1. Run unloaded high-acceleration perturbation sweeps and gravity/inertia-compensated gating ablations / 2. Train 3 independent seeds x 200 paired insertion episodes against velocity-scheduled and fixed-compliance baselines / 3. Execute 30 randomized paired physical insertion trials and profile end-to-end sensor-to-command latency |

## Hypothesis card

| Element | Assessment |
| --- | --- |
| Core hypothesis | Coupling contact-event innovation with online compliance adaptation improves insertion reliability over fixed or velocity-scheduled impedance without slowing free-space motion. |
| Falsification criterion | Falsified if budget-matched velocity-scheduled impedance matches insertion success within 5 pp across held-out clearances and wrench perturbations. |
| Negative-result value | Clarifies whether explicit contact-event gating justifies its sensor complexity over simpler impedance schedules. |
| Impact scope | broad_robotics_community |
| Adoption potential | Drop-in control wrapper compatible with any visuomotor policy outputting end-effector targets. |

## Multi-sample panel vote distribution

Panel models (2): codex:gpt-6.3-astra, openai:gemini-4-pro · Runs per model: 2

| Role | Axis | Votes | Median | Mean | Min–Max | Agreement |
| --- | --- | --- | --- | --- | --- | --- |
| Advocate | Value of Hypothesis | [4, 4, 4, 3] | 4.00 | 3.75 | 3–4 | 75.0% |
| Advocate | Feasibility of Conclusion | [4, 4, 4, 4] | 4.00 | 4.00 | 4–4 | 100.0% |
| Skeptic | Value of Hypothesis | [3, 3, 4, 3] | 3.00 | 3.25 | 3–4 | 75.0% |
| Skeptic | Feasibility of Conclusion | [4, 4, 3, 4] | 4.00 | 3.75 | 3–4 | 75.0% |
| Area Chair | Value of Hypothesis | [4, 4] | 4.00 | 4.00 | 4–4 | 100.0% |
| Area Chair | Feasibility of Conclusion | [4, 4] | 4.00 | 4.00 | 4–4 | 100.0% |

## Independent role reviews

### Advocate · codex:gpt-6.3-astra

Strong paradigm candidate for contact-rich manipulation.

**Key strengths**
- Broadly reusable control principle
- Clear falsification criterion

#### Value of Hypothesis · 4/4 · Strongly Interesting

Event-triggered compliance control decouples free-space speed from contact safety using a minimal transferable architectural primitive.

**Evidence**
- Compliance gain adapts continuously from wrist wrench innovation.

**Counterarguments**
- Requires verifying advantage over fixed low-impedance tuning.

#### Feasibility of Conclusion · 4/4 · Very Strong

Working simulator and single-arm testbed allow decisive support or falsification within 49 days.

**Evidence**
- Preliminary 50-trial peg insertion improves 64% -&gt; 88%.

### Skeptic · openai:gemini-4-pro

Distinguished 1 modeling blocker from routine Stage 2 replication.

**Key strengths**
- Clean mathematical specification

#### Value of Hypothesis · 3/4 · Interesting

Genuine contact bottleneck, but wrist wrench transients from inertial acceleration may confound event detection.

**Counterarguments**
- Simple velocity-scheduled impedance might achieve comparable robustness.

**Score boundary note**
- Needs clean separation between contact transitions and free-space inertial forces.

#### Feasibility of Conclusion · 4/4 · Very Strong

All discriminating ablations run cleanly on the existing simulation and Franka pipeline within 7 weeks.

### Area Chair · codex:gpt-6.3-astra

Synthetic anonymized example illustrating RSS-Stage1-Audit v0.2 dashboard output.

**Key strengths**
- Clear paradigm reach
- Tractable 7-week falsification

#### Value of Hypothesis · 4/4 · Strongly Interesting

Value of Hypothesis — Advocate [4, 4, 4] vs Skeptic [3, 3, 4] → Area Chair [4] (adjudicated 4). Siding with Advocate: inertial wrench decoupling is a high-value empirical boundary condition that makes Stage 2 informative even under falsification.

#### Feasibility of Conclusion · 4/4 · Very Strong

Unanimous 4/4 across all panel samples; controlled perturbations decisively resolve the core claim within 49 days.


## Explicit disagreements and synthesis

- Value of Hypothesis — Advocate [4, 4, 4, 3] vs Skeptic [3, 3, 4, 3] → Area Chair [4, 4] (adjudicated 4).

### Value of Hypothesis · 4/4 · Strongly Interesting

Value of Hypothesis — Advocate [4, 4, 4] vs Skeptic [3, 3, 4] → Area Chair [4] (adjudicated 4). Siding with Advocate: inertial wrench decoupling is a high-value empirical boundary condition that makes Stage 2 informative even under falsification.

### Feasibility of Conclusion · 4/4 · Very Strong

Unanimous 4/4 across all panel samples; controlled perturbations decisively resolve the core claim within 49 days.

## Scientific risks and Stage 2 validation

### Stage 1 blocking risks (affect Stage 1 scores)

| Severity | Category | Risk | Detail | Evidence |
| --- | --- | --- | --- | --- |
| High | modeling_assumption | Inertial wrench transients may trigger false compliance switches | High-acceleration free-space motions induce wrist force spikes unrelated to external contact. | Compliance gain adapts continuously from wrist wrench innovation. |

### Stage 2 routine validation (non-blocking; routed to Extension Charter)

| Severity | Category | Risk | Detail | Evidence |
| --- | --- | --- | --- | --- |
| Medium | statistical_validity | Replicate across 3 training seeds and matched impedance budgets | Preliminary evaluation uses 1 training seed and 50 rollouts; expand to 3 seeds x 200 paired trials in Stage 2. | Preliminary 50-trial peg insertion improves 64% -&gt; 88%. |


## Deterministic arithmetic checks

- None

## Same-track dual-axis listwise ranking

view = `extractive` (Extractive evidence) · Cohort tier: `small_cohort` · n_papers = 7

| Axis | Valid perms | Candidate ranks | Mean ± std | Peer percentile | PL margin Δ_PL | 90% CI | Top-quartile rate | Kendall τ |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Value of Hypothesis | 3/3 | [2, 1, 2] | 1.67 ± 0.47 | 88.9% | +1.07 | [+0.74, +1.38] | 100.0% | 0.84 |
| Feasibility of Conclusion | 3/3 | [2, 2, 3] | 2.33 ± 0.47 | 77.8% | +0.68 | [+0.39, +0.94] | 66.7% | 0.78 |

### Compact Borda ranking table

| Borda rank | Paper ID | Value of Hypothesis (mean rank) | Feasibility of Conclusion (mean rank) | PL θ (Hyp / Feas) |
| --- | --- | --- | --- | --- |
| 1 | RSS_Peer_05 | #1 (1.33) | #1 (1.67) | +1.18 / +0.96 |
| 2 | **synthetic_stage1_demo** (Candidate) | #2 (1.67) | #2 (2.33) | +0.92 / +0.58 |
| 3 | RSS_Peer_06 | #3 (2.67) | #3 (2.67) | +0.34 / +0.31 |
| 4 | RSS_Peer_02 | #4 (4.00) | #5 (5.00) | -0.18 / -0.35 |
| 5 | RSS_Peer_03 | #5 (5.00) | #4 (4.00) | -0.52 / -0.14 |
| 6 | RSS_Peer_04 | #6 (6.00) | #6 (5.67) | -0.76 / -0.58 |
| 7 | RSS_Peer_01 | #7 (7.00) | #7 (6.67) | -0.98 / -0.78 |

## Same-track bidirectional pairwise comparison · Extractive evidence

'extractive' · small_cohort · n = 6 · Stage C anchors: 3

Outcomes are candidate-relative. The candidate is A in A/B and B in B/A. Swap consistency lists hypothesis then feasibility. Stage C focused on Plackett-Luce selected anchors (RSS_Peer_05, RSS_Peer_06, RSS_Peer_03).

| Peer | Track | Value of Hypothesis | Feasibility of Conclusion | Swap consistent | Verdict rationale |
| --- | --- | --- | --- | --- | --- |
| Synthetic Same-Track Policy Peer #1 | learned_policy | Win | Win | Yes / Yes | Both orders agree cleanly under RSS 2027 Stage 1 criteria. |
| Synthetic Same-Track Policy Peer #2 | learned_policy | Win | Tie | Yes / Yes | Both orders agree cleanly under RSS 2027 Stage 1 criteria. |
| Synthetic Same-Track Policy Peer #3 | learned_policy | Win | Tie | Yes / Yes | Both orders agree cleanly under RSS 2027 Stage 1 criteria. |
| Synthetic Same-Track Policy Peer #4 | learned_policy | Win | Tie | Yes / Yes | Both orders agree cleanly under RSS 2027 Stage 1 criteria. |
| Synthetic Same-Track Policy Peer #5 | learned_policy | Tie | Tie | Yes / Yes | Both orders agree cleanly under RSS 2027 Stage 1 criteria. |
| Synthetic Same-Track Policy Peer #6 | learned_policy | Tie | Tie | Yes / Yes | Both orders agree cleanly under RSS 2027 Stage 1 criteria. |

## 7-week Extension Charter

### 1. Run unloaded high-acceleration perturbation sweeps and gravity/inertia-compensated gating ablations · 14 days

| Element | Plan |
| --- | --- |
| Hypothesis | Decouple contact events from free-space inertial wrench spikes |
| Scientific risk | [stage1_blocking] Inertial wrench transients may trigger false compliance switches |
| Motivation | Establish false-trigger bounds before multi-seed policy training. |
| Controlled variables | payload mass, peak acceleration, filter cutoff, sensor latency |
| Measurement | False-trigger rate (%) and true-contact detection delay (ms) |
| Positive interpretation | False triggers &lt;= 5% with &gt;= 90% true contact detection within 20 ms. |
| Negative interpretation | False triggers &gt; 10% even after inertial compensation falsifies raw wrench gating. |
| Inconclusive condition | 95% CIs straddle decision margins across payload variations. |
| Fallback plan | Evaluate compensation purely in calibrated simulator traces if wrist sensor drifts. |

### 2. Train 3 independent seeds x 200 paired insertion episodes against velocity-scheduled and fixed-compliance baselines · 21 days

| Element | Plan |
| --- | --- |
| Hypothesis | Verify compliance advantage beyond velocity-scheduled baselines |
| Scientific risk | [stage2_routine] Replicate across 3 training seeds and matched impedance budgets |
| Motivation | Eliminate single-seed variance and confirm robust closed-loop gain. |
| Controlled variables | training seeds, clearance geometry, control frequency, action chunking |
| Measurement | Paired insertion success rate (%) and peak contact force (N) with 95% CIs |
| Positive interpretation | Lower CI bound clears +5 pp success without exceeding force safety cap. |
| Negative interpretation | Upper CI bound falls below +5 pp over velocity-scheduled impedance. |
| Inconclusive condition | Seed variance causes CI to span [-5, +5] pp. |
| Fallback plan | Focus 3-seed replication on the 2 tightest clearance tasks first. |

### 3. Execute 30 randomized paired physical insertion trials and profile end-to-end sensor-to-command latency · 14 days

| Element | Plan |
| --- | --- |
| Hypothesis | Confirm physical transfer under real sensor noise and loop latency |
| Scientific risk | [stage2_routine] Bounded physical validation on 7-DoF arm |
| Motivation | Verify real-world timing feasibility within the remaining Stage 2 window. |
| Controlled variables | peg clearance, initial pose offset, wrist F/T calibration |
| Measurement | Physical success rate (%) and p95 control loop latency (ms) |
| Positive interpretation | Consistent physical improvement and p95 latency below 15 Hz budget (66.7 ms). |
| Negative interpretation | No real-arm benefit or persistent latency overruns. |
| Inconclusive condition | Hardware downtime prevents &gt;= 20 paired trials. |
| Fallback plan | Deliver injected-delay hardware-in-the-loop simulation robustness audit. |


## Protocol and audit receipt

| Field | Record |
| --- | --- |
| Protocol and schema | rss2027_stage1 · 1.0.0 |
| Candidate ID | synthetic_stage1_demo |
| Execution mode | local_offline |
| Valid extraction | Yes |
| Blinding passed | Yes |
| PDF pages | 6 |
| Page budget warning | None |
| Cohort audited | Yes |
| Mean similarity | 0.2415 |
| Images delivered · codex:gpt-6.3-astra | Yes |
| Images delivered · openai:gemini-4-pro | Yes |

**Warnings**
- None

**Notes**
- Synthetic anonymized example generated via RSS-Stage1-Audit v0.5.0.
- Role evidence: full, 24000/24000 characters.
- Multimodal PDF page images rendered: 6.
