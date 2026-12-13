# RSS 2027 Stage 1 · Event-Triggered Variable Compliance for Contact-Rich Robotic Insertion (Synthetic Example)

> **仅供作者自查，非 RSS 官方评审。未计算未经校准的录用概率。**

## 结论摘要

| 指标 | 诊断结果 |
| --- | --- |
| Stage 1 综合评价（作者诊断） | **强通过（Strong Pass）** — 主轴 4/4 且同赛道盲排领先、7 周可行性稳健，具备稳进 Stage 2 的第一梯队实力。 |
| 假设价值 [1-4] | 4/4 · Strongly Interesting |
| 结论可行性 [1-4] | 4/4 · Very Strong |
| 贡献赛道 | learned_policy |
| 角色共识与分歧 | 1 处差异，详见下文 |
| 多样本评审面板 | 2 个模型 × 2 轮 · 支持方 假设 [4, 4, 4, 3] / 可行 [4, 4, 4, 4] · 质疑方 假设 [3, 3, 4, 3] / 可行 [4, 4, 3, 4] · 领域主席 假设 [4, 4] / 可行 [4, 4] |
| 同赛道多轮排序 · 摘录证据 · 假设价值 | 平均位次 1.67 / 7（同赛道百分位 88.9% · Δ_PL +1.07）· 逐轮 [2, 1, 2] · Kendall τ = 0.84 |
| 同赛道多轮排序 · 摘录证据 · 结论可行性 | 平均位次 2.33 / 7（同赛道百分位 77.8% · Δ_PL +0.68）· 逐轮 [2, 2, 3] · Kendall τ = 0.78 |
| 同赛道 · 摘录证据 · 假设价值 | 胜/负/平 4/0/2 · 覆盖率 100.0% · 换序翻转率 0.0% |
| 同赛道 · 摘录证据 · 结论可行性 | 胜/负/平 1/0/5 · 覆盖率 100.0% · 换序翻转率 0.0% |
| Stage 1 高风险硬伤 / Stage 2 常规验证 | 1 / 1 |
| 前三项建议 | 1. Run unloaded high-acceleration perturbation sweeps and gravity/inertia-compensated gating ablations / 2. Train 3 independent seeds x 200 paired insertion episodes against velocity-scheduled and fixed-compliance baselines / 3. Execute 30 randomized paired physical insertion trials and profile end-to-end sensor-to-command latency |

## 假设卡片

| 要素 | 内容 |
| --- | --- |
| 核心假设 | Coupling contact-event innovation with online compliance adaptation improves insertion reliability over fixed or velocity-scheduled impedance without slowing free-space motion. |
| 否证标准 | Falsified if budget-matched velocity-scheduled impedance matches insertion success within 5 pp across held-out clearances and wrench perturbations. |
| 负结果价值 | Clarifies whether explicit contact-event gating justifies its sensor complexity over simpler impedance schedules. |
| 影响范围 | broad_robotics_community |
| 推广潜力 | Drop-in control wrapper compatible with any visuomotor policy outputting end-effector targets. |

## 多样本评审投票分布

评审模型 (2): codex:gpt-6.3-astra, openai:gemini-4-pro · 每模型轮次: 2

| 角色 | 评分轴 | 投票列表 | 中位数 | 均值 | 最小–最大 | 一致率 |
| --- | --- | --- | --- | --- | --- | --- |
| 支持方 | 假设价值 | [4, 4, 4, 3] | 4.00 | 3.75 | 3–4 | 75.0% |
| 支持方 | 结论可行性 | [4, 4, 4, 4] | 4.00 | 4.00 | 4–4 | 100.0% |
| 质疑方 | 假设价值 | [3, 3, 4, 3] | 3.00 | 3.25 | 3–4 | 75.0% |
| 质疑方 | 结论可行性 | [4, 4, 3, 4] | 4.00 | 3.75 | 3–4 | 75.0% |
| 领域主席 | 假设价值 | [4, 4] | 4.00 | 4.00 | 4–4 | 100.0% |
| 领域主席 | 结论可行性 | [4, 4] | 4.00 | 4.00 | 4–4 | 100.0% |

## 独立角色评审

### 支持方 · codex:gpt-6.3-astra

Strong paradigm candidate for contact-rich manipulation.

**主要优势**
- Broadly reusable control principle
- Clear falsification criterion

#### 假设价值 · 4/4 · Strongly Interesting

Event-triggered compliance control decouples free-space speed from contact safety using a minimal transferable architectural primitive.

**证据原文**
- Compliance gain adapts continuously from wrist wrench innovation.

**反方论据**
- Requires verifying advantage over fixed low-impedance tuning.

#### 结论可行性 · 4/4 · Very Strong

Working simulator and single-arm testbed allow decisive support or falsification within 49 days.

**证据原文**
- Preliminary 50-trial peg insertion improves 64% -&gt; 88%.

### 质疑方 · openai:gemini-4-pro

Distinguished 1 modeling blocker from routine Stage 2 replication.

**主要优势**
- Clean mathematical specification

#### 假设价值 · 3/4 · Interesting

Genuine contact bottleneck, but wrist wrench transients from inertial acceleration may confound event detection.

**反方论据**
- Simple velocity-scheduled impedance might achieve comparable robustness.

**分档边界说明**
- Needs clean separation between contact transitions and free-space inertial forces.

#### 结论可行性 · 4/4 · Very Strong

All discriminating ablations run cleanly on the existing simulation and Franka pipeline within 7 weeks.

### 领域主席仲裁 · codex:gpt-6.3-astra

Synthetic anonymized example illustrating RSS-Stage1-Audit v0.2 dashboard output.

**主要优势**
- Clear paradigm reach
- Tractable 7-week falsification

#### 假设价值 · 4/4 · Strongly Interesting

Value of Hypothesis — Advocate [4, 4, 4] vs Skeptic [3, 3, 4] → Area Chair [4] (adjudicated 4). Siding with Advocate: inertial wrench decoupling is a high-value empirical boundary condition that makes Stage 2 informative even under falsification.

#### 结论可行性 · 4/4 · Very Strong

Unanimous 4/4 across all panel samples; controlled perturbations decisively resolve the core claim within 49 days.


## 明确分歧与综合判断

- Value of Hypothesis — Advocate [4, 4, 4, 3] vs Skeptic [3, 3, 4, 3] → Area Chair [4, 4] (adjudicated 4).

### 假设价值 · 4/4 · Strongly Interesting

Value of Hypothesis — Advocate [4, 4, 4] vs Skeptic [3, 3, 4] → Area Chair [4] (adjudicated 4). Siding with Advocate: inertial wrench decoupling is a high-value empirical boundary condition that makes Stage 2 informative even under falsification.

### 结论可行性 · 4/4 · Very Strong

Unanimous 4/4 across all panel samples; controlled perturbations decisively resolve the core claim within 49 days.

## 科学风险与 Stage 2 验证清单

### Stage 1 关键硬伤（影响 Stage 1 评分）

| 等级 | 类别 | 风险 | 分析 | 证据 |
| --- | --- | --- | --- | --- |
| 高 | modeling_assumption | Inertial wrench transients may trigger false compliance switches | High-acceleration free-space motions induce wrist force spikes unrelated to external contact. | Compliance gain adapts continuously from wrist wrench innovation. |

### Stage 2 常规验证项（不扣 Stage 1 分，转入七周计划）

| 等级 | 类别 | 风险 | 分析 | 证据 |
| --- | --- | --- | --- | --- |
| 中 | statistical_validity | Replicate across 3 training seeds and matched impedance budgets | Preliminary evaluation uses 1 training seed and 50 rollouts; expand to 3 seeds x 200 paired trials in Stage 2. | Preliminary 50-trial peg insertion improves 64% -&gt; 88%. |


## 确定性算术核查

- 无

## 同赛道双轴多轮排序

view = `extractive` (摘录证据) · 对照分层: `small_cohort` · n_papers = 7

| 评分轴 | 有效轮次 | 本稿逐轮位次 | 平均位次 ± 标准差 | 同赛道百分位 | Plackett-Luce 优势 Δ_PL | 90% CI | 前 25% 比率 | Kendall τ |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 假设价值 | 3/3 | [2, 1, 2] | 1.67 ± 0.47 | 88.9% | +1.07 | [+0.74, +1.38] | 100.0% | 0.84 |
| 结论可行性 | 3/3 | [2, 2, 3] | 2.33 ± 0.47 | 77.8% | +0.68 | [+0.39, +0.94] | 66.7% | 0.78 |

### Borda 综合排序表

| 综合位次 | 稿件编号 | 假设价值 (平均位次) | 结论可行性 (平均位次) | PL θ (假设 / 可行) |
| --- | --- | --- | --- | --- |
| 1 | RSS_Peer_05 | #1 (1.33) | #1 (1.67) | +1.18 / +0.96 |
| 2 | **synthetic_stage1_demo** (本稿) | #2 (1.67) | #2 (2.33) | +0.92 / +0.58 |
| 3 | RSS_Peer_06 | #3 (2.67) | #3 (2.67) | +0.34 / +0.31 |
| 4 | RSS_Peer_02 | #4 (4.00) | #5 (5.00) | -0.18 / -0.35 |
| 5 | RSS_Peer_03 | #5 (5.00) | #4 (4.00) | -0.52 / -0.14 |
| 6 | RSS_Peer_04 | #6 (6.00) | #6 (5.67) | -0.76 / -0.58 |
| 7 | RSS_Peer_01 | #7 (7.00) | #7 (6.67) | -0.98 / -0.78 |

## 同赛道 双向配对比较 · 摘录证据

'extractive' · small_cohort · n = 6 · Stage C 锚点数: 3

胜负以本稿为准。A/B 中本稿为 A，B/A 中本稿为 B。换序一致性按假设、可行性排列。Stage C 聚焦于 Plackett-Luce 筛选的锚点（RSS_Peer_05, RSS_Peer_06, RSS_Peer_03）。

| 对照稿件 | 赛道 | 假设价值 | 结论可行性 | 换序一致 | 判定理由 |
| --- | --- | --- | --- | --- | --- |
| Synthetic Same-Track Policy Peer #1 | learned_policy | 胜 | 胜 | 是 / 是 | Both orders agree cleanly under RSS 2027 Stage 1 criteria. |
| Synthetic Same-Track Policy Peer #2 | learned_policy | 胜 | 平 | 是 / 是 | Both orders agree cleanly under RSS 2027 Stage 1 criteria. |
| Synthetic Same-Track Policy Peer #3 | learned_policy | 胜 | 平 | 是 / 是 | Both orders agree cleanly under RSS 2027 Stage 1 criteria. |
| Synthetic Same-Track Policy Peer #4 | learned_policy | 胜 | 平 | 是 / 是 | Both orders agree cleanly under RSS 2027 Stage 1 criteria. |
| Synthetic Same-Track Policy Peer #5 | learned_policy | 平 | 平 | 是 / 是 | Both orders agree cleanly under RSS 2027 Stage 1 criteria. |
| Synthetic Same-Track Policy Peer #6 | learned_policy | 平 | 平 | 是 / 是 | Both orders agree cleanly under RSS 2027 Stage 1 criteria. |

## 七周扩展计划

### 1. Run unloaded high-acceleration perturbation sweeps and gravity/inertia-compensated gating ablations · 14 天

| 要素 | 执行细节 |
| --- | --- |
| 关联假设 | Decouple contact events from free-space inertial wrench spikes |
| 科学风险 | [stage1_blocking] Inertial wrench transients may trigger false compliance switches |
| 动机 | Establish false-trigger bounds before multi-seed policy training. |
| 控制变量 | payload mass, peak acceleration, filter cutoff, sensor latency |
| 测量方法 | False-trigger rate (%) and true-contact detection delay (ms) |
| 支持假设 | False triggers &lt;= 5% with &gt;= 90% true contact detection within 20 ms. |
| 否证假设 | False triggers &gt; 10% even after inertial compensation falsifies raw wrench gating. |
| 无法判定 | 95% CIs straddle decision margins across payload variations. |
| 备选方案 | Evaluate compensation purely in calibrated simulator traces if wrist sensor drifts. |

### 2. Train 3 independent seeds x 200 paired insertion episodes against velocity-scheduled and fixed-compliance baselines · 21 天

| 要素 | 执行细节 |
| --- | --- |
| 关联假设 | Verify compliance advantage beyond velocity-scheduled baselines |
| 科学风险 | [stage2_routine] Replicate across 3 training seeds and matched impedance budgets |
| 动机 | Eliminate single-seed variance and confirm robust closed-loop gain. |
| 控制变量 | training seeds, clearance geometry, control frequency, action chunking |
| 测量方法 | Paired insertion success rate (%) and peak contact force (N) with 95% CIs |
| 支持假设 | Lower CI bound clears +5 pp success without exceeding force safety cap. |
| 否证假设 | Upper CI bound falls below +5 pp over velocity-scheduled impedance. |
| 无法判定 | Seed variance causes CI to span [-5, +5] pp. |
| 备选方案 | Focus 3-seed replication on the 2 tightest clearance tasks first. |

### 3. Execute 30 randomized paired physical insertion trials and profile end-to-end sensor-to-command latency · 14 天

| 要素 | 执行细节 |
| --- | --- |
| 关联假设 | Confirm physical transfer under real sensor noise and loop latency |
| 科学风险 | [stage2_routine] Bounded physical validation on 7-DoF arm |
| 动机 | Verify real-world timing feasibility within the remaining Stage 2 window. |
| 控制变量 | peg clearance, initial pose offset, wrist F/T calibration |
| 测量方法 | Physical success rate (%) and p95 control loop latency (ms) |
| 支持假设 | Consistent physical improvement and p95 latency below 15 Hz budget (66.7 ms). |
| 否证假设 | No real-arm benefit or persistent latency overruns. |
| 无法判定 | Hardware downtime prevents &gt;= 20 paired trials. |
| 备选方案 | Deliver injected-delay hardware-in-the-loop simulation robustness audit. |


## 协议与审计记录

| 字段 | 记录 |
| --- | --- |
| 协议及版本 | rss2027_stage1 · 1.0.0 |
| 稿件编号 | synthetic_stage1_demo |
| 执行模式 | local_offline |
| 提取有效 | 是 |
| 匿名化通过 | 是 |
| PDF 页数 | 6 |
| 页数警告 | 无 |
| 已审计对照组 | 是 |
| 平均相似度 | 0.2415 |
| 图像送达 · codex:gpt-6.3-astra | 是 |
| 图像送达 · openai:gemini-4-pro | 是 |

**警告**
- 无

**备注**
- Synthetic anonymized example generated via RSS-Stage1-Audit v0.5.0.
- Role evidence: full, 24000/24000 characters.
- Multimodal PDF page images rendered: 6.
