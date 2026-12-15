<div align="center">

# RSS-Stage1-Audit

### 在冲刺 7 周 RSS 2027 Stage 2 之前，先看清你的核心假设与真实同行站位。

**专为 RSS 2027 两阶段审稿新规原生打造的作者自查工具：同赛道 Plackett-Luce 盲排锚定 · 第一性原理正反深度辩论 · 3× 多样本领域主席仲裁 · 49 天三态量化扩展计划。**

[English](README.md) · [简体中文](README_CN.md) · [**Stage 1 官方标尺 (YAML)**](protocols/rss2027_stage1/rubric.yaml) · [**中文仪表盘报告示例 (PDF)**](examples/sample_stage1_review_zh.pdf)

[![CI](https://github.com/lazy-robotics/RSS-Stage1-Audit/actions/workflows/ci.yml/badge.svg)](https://github.com/lazy-robotics/RSS-Stage1-Audit/actions/workflows/ci.yml)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-1d4ed8.svg)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/license-MIT-0d9488.svg)](LICENSE)
[![RSS 2027 Stage 1](https://img.shields.io/badge/RSS%202027-Stage%201%20%285%2B1%E9%A1%B5%20%C2%B7%201--4%E5%8F%8C%E8%BD%B4%29-007568.svg)](protocols/rss2027_stage1/rubric.yaml)
[![Tests: 141 Passed](https://img.shields.io/badge/tests-141%20passed-15803d.svg)](tests/)
[![Agent Skill](https://img.shields.io/badge/Agent%20Skill-Codex%20%C2%B7%20Claude%20%C2%B7%20Gemini%20%C2%B7%20Cursor-7c3aed.svg)](#1-直接通过你的-ai-agent-使用推荐)

</div>

---

![RSS-Stage1-Audit 核心实测亮点一览](figures/hero_summary_zh.png)

> *本项目基于开源项目 **[mikutyan4/P-Accept](https://github.com/mikutyan4/P-Accept)**（MIT 协议）的盲审同行锚定思想与核心统计方法深度改造，专为 **RSS 2027 Stage 1 两阶段审稿新规**原生重构。本工具独立维护、仅供作者自查，与 RSS 及 RSS 基金会无官方关联；严格仅使用官方两个 `[1–4]` 维度（**假设价值 `Value of Hypothesis`** 与 **结论可行性 `Feasibility of Conclusion`**），同等珍视严谨负结果，刻意取消未经校准的 `P(Accept)` 录用概率预测。*

---

## 核心原理：为什么单篇裸打 1–4 分会失真？

直接把 5 页 Stage 1 摘要丢给大模型“打个 1–4 分”，总会陷入两个极端：要么拿终稿 ML 清单抠字眼（嫌缺少字面 `Hypothesis:` 标题、嫌 Stage 1 没跑完多机器人真机），要么标尺一松就全员撞分——纯单篇绝对打分虽然能淘汰明显弱稿（`1/4`），但面对不同梯度的真实机器人论文时，极易全部塌缩到同一个中间分档（`3/4`），丧失区分度。

**RSS-Stage1-Audit 通过“第一性原理深审 + 同赛道盲池标杆锚定”双轮驱动彻底破局：** 先由独立的 **3× 支持方 & 第一性原理质疑方** 精读 100% 完整盲稿，挖出本质理论/物理硬伤；再将本稿混入 **$K=10$ 篇同赛道往年 RSS 录用论文**，在双轴上跑 **Plackett-Luce 多轮盲排（Stage B）** 与 **动态 3 锚点双向 `A/B vs B/A` 对决（Stage C）**；最后把客观同赛道排位（$\Delta_{\text{PL}}$、百分位 $r$、90% CI、锚点胜负）交给 **3× 标杆锚定领域主席（Peer-Anchored Area Chair）** 综合裁决 `[1–4]` 分，并择优输出 **49 天扩展计划**。

![RSS-Stage1-Audit 全流程架构](figures/workflow_overview_zh.png)

- **本体与子领域感知的同行精准检索、真实标题还原与近重复自排除（`v0.8.0`）：** 安全提取待测 PDF/Markdown 的纯净检索标题（严格截断在作者/单位之前，防止 `draft.pdf` 类文件名拖垮赛道与主题匹配），自动为拉取的 RSS `pXXX.pdf` 挂载官方目录纯净标题，结合机器人高频泛词停用表 + bigram TF-IDF + **18 类机器人本体/子领域集群标签**（四旋翼、四足、人形、灵巧手、触觉、医疗手术、SLAM、仿真器、软体/形变、协同设计等）精准筛选最贴近同行，自动排除同标题/近重复自身副本，并在平均主题相似度偏低（`< 0.12`）或严格同赛道样本稀疏时主动预警。
- **100% 完整盲稿 + 精选 5 关键页全流程看图（`--vision` & `--vision-cohort`）：** 单篇评审阅读完整盲稿并支持 `--vision`（`pypdfium2` 渲染前 6 页）；开启 **`--vision-cohort`** 后，Stage B 盲排与 Stage C 双向对决自动为每篇论文精选 **5 张代表正文页（首页 Teaser + 图表最丰富的 2 页方法 + 主实验前 2 页）** 拼成盲审图——动态遮盖首页标题/作者/单位/邮箱脚注/arXiv 侧边栏及内页页眉与**原始页码**，第 6 格统一为相同匿名标签卡，做到既不丢实验、又完全看不出原本总页数。
- **风险硬分层（`stage1_blocking` vs. `stage2_routine`）与 `1/4` 致命缺陷一票否决（`v0.8.0`）：** 支持方强化去迎合纪律（严禁为硬伤稿编造正文不存在的消融），质疑方在双轴明确写死 `1/4` 强制触发红线，领域主席引入**致命缺陷一票否决（禁止和稀泥）**条款（面对正文坐实的混杂基线、运行时被丢弃的装饰性数学、物理/算力不可能假设或绿幕硬编码，严禁把 `Adv 4 + Skep 1` 折中成 `3`）；同时完整保留常规 Stage 2 收口项不扣分的护栏，所有常规验证直接进入 49 天扩展计划。
- **双轴 Plackett-Luce 潜强度 + Stage C 动态 3 锚点 + 标杆锚定 AC：** 在两个官方轴上用 Hunter's MM 算法拟合潜强度 $\hat{\theta}$、相对同行优势 $\Delta_{\text{PL}}$、Bootstrap 90% CI、同赛道百分位 $r$ 与 Kendall $\tau$，自动锁定候选稿边界近邻与分层锚点跑双向对决，再送给 3× Area Chair 锚定最终 `[1–4]` 分。
- **全流程 3× 多样本混审 + 四档明确综合评价（`强通过 / 通过 / 边缘 / 拒稿`）：** CLI 默认启用 Advocate × 3、Skeptic × 3、Area Chair × 3 与 Charter × 3，支持多模型混审消偏，并基于官方双轴评分、同赛道 Plackett-Luce 站位与阻断性硬伤确定性输出透明可审计的 **Stage 1 四档综合评价（Strong Pass / Pass / Borderline / Reject）**——一目了然且绝不编造伪校准录用概率。
- **开箱即用同赛道拉取 + 合规官方 arXiv API 自动回退：** 当 `roboticsproceedings.org` 返回 JS 反爬拦截页时，`fetch-rss` / `--auto-fetch-rss` 绝不绕过反爬，而是自动回退至官方 `export.arxiv.org` Atom API，按标题相似度严格核验（`>= 0.85`，4 词以内短标题收紧至 `>= 0.92`）、礼貌限速并校验 `%PDF` 文件头（实测 RSS 2026 自动拉取命中 **`19/20`**，`fetch-rss` 现默认覆盖 `2025 2026` 两年共 373 篇官方论文）。

---

## 100% 公开 RSS 2026 实测验证基准（`n = 9`，真实数据未挑拣）

我们使用 `RSS-Stage1-Audit v0.6.0` 在严格全盲条件（`k=10` 严格同赛道自排除 RSS 论文池、`P=3` 轮 Plackett-Luce 盲排、`3` 动态锚点、`codex:gpt-6.3-astra:medium`）下完成了赛道配平的 **3×3×3** 公开基准测试（每档均含 `2 learned_policy + 1 hardware_mechanism`）：**3 篇 RSS 2026 官方获奖论文**（*FlashSAC*、*NeuralActuator*、*Muninn*）、**3 篇 RSS 2026 普通录用论文**（*CAP p141*、*SimToolReal p151*、*CRAFT p192*）以及 **3 篇原创弱稿 Stage 1 对照**（[`benchmarks/weak_controls/`](benchmarks/weak_controls/)）。完整可审计数据见 [`benchmarks/rss2026_public_benchmark.json`](benchmarks/rss2026_public_benchmark.json)。

| 公开分层（每组 `n=3`） | 平均 `Hyp [1–4]` | 平均 `Feas [1–4]` | 平均 $\Delta_{\text{PL}}$ (Hyp) | 平均同赛道百分位 (Hyp) | 双向翻盘率 | 四档 Stage 1 综合评价分布 |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| **RSS 2026 官方获奖论文** | `3.67` | `3.00` | **`+3.29`** | **`72.2%`** | `0.667` | `2 强通过`（*FlashSAC*、*NeuralActuator*）· `1 边缘`（*Muninn*†） |
| **RSS 2026 普通录用论文** | `3.67` | `3.00` | **`+2.63`** | **`66.7%`** | `0.444` | `1 强通过`（*CAP*）· `1 通过`（*SimToolReal*）· `1 边缘`（*CRAFT*） |
| **原创弱稿 Stage 1 对照** | `2.00` | `1.67` | **`-10.23`** | **`0.0%`** | **`0.000`** | **`3 / 3 拒稿`**（*3 篇双轴全部垫底 `0.0%`，零误放*） |

- **精确 Mann-Whitney U ROC-AUC**：*Award vs. Weak* 与 *Regular vs. Weak* 在 6 项核心指标上全部达到 **`1.000`**（真实录用 vs. 弱稿 `AUC = 1.000`），盲排跨洗牌一致性 **平均 Kendall $\tau = 0.80$**（`0.71–0.93`）。
- **为什么仅靠离散 `[1–4]` 分不够**：6 篇真实 RSS 2026 论文里有 4 篇离散评分完全撞在 `Hyp = 4/4, Feas = 3/4`（Award vs. Regular 离散分 `AUC = 0.500`），而连续 Plackett-Luce $\Delta_{\text{PL}}$ 在它们之间拉出了 **`7.6` 个对数单位**的清晰梯度（`+6.40` *NeuralActuator* > `+5.88` *CAP* > `+4.63` *FlashSAC* > `+2.65` *SimToolReal* > `-0.63` *CRAFT* > `-1.17` *Muninn*）。
- *†如实披露（零挑拣）：* *Muninn* 为轨迹扩散采样加速论文，在偏重接触式操作的 `learned_policy` 对比池中因质疑方标出校准假设风险而落在 `边缘`（`-1.17`）；全部 9 篇结果完整透明公开。
- **高难逼真负对照与 `1/4` 底端校准（`v0.7.0`–`v0.8.0`，[`benchmarks/hard_weak_controls/`](benchmarks/hard_weak_controls/)）：** 针对社区反馈“基础弱对照过于明显”及“硬伤稿心软没给 1 分”，仓库内置 3 篇仿真实顶会拒稿/撤稿模式的高难负样本（混杂不公平基线的 VLA、运行时退化为欧氏 MSE 的花哨流形数学壳、绿幕硬编码脆弱系统）。`v0.8.0` 上线去迎合 Advocate 与 AC 致命缺陷一票否决后，混杂基线（`hw01`）与装饰性数学（`hw02`）在无同行池纯单篇模式下双双直落 **`1/4 · 1/4`（`REJECT`）**，而正对照 *FlashSAC*（RSS'26 最佳论文）依然稳守 **`4/4 · 3/4`（`PASS`）**，零误伤。

## 已知行为与使用建议（Known Behaviors）

- **Full Paper 选 5 页 vs. 全文 vs. 精压 5 页 Stage 1 稿：** 单篇角色评审始终读入 100% 完整盲稿正文（`View: full`），但同赛道对比为了在“零 AI 重写”前提下兼顾 5 页稿与长文，默认采用章节对齐原句抽取（`--views extractive`）+ 5 关键页去码看图（`--vision-cohort`）。即便 `v0.7.0` 已将长文抽取覆盖拉升至正文全段（`98%–100%`），12–30 页完整长文经 5 页选图后的信息密度仍不等同于作者精心压缩的 5 页 Stage 1 版本。若你直接拿完整长文自测，建议加上 `--views full`（或 `--views extractive full`）并调高 `--max-image-pages 10`。
- **混合型 Systems 论文归类（`--track`）：** `v0.7.0` 已显著扩充 `system_integration` 词库与多子系统集成加权（覆盖仿真平台/Playground、全栈/辅助/遥操作/野外系统等），并提供 `--track <track>` 手动覆写参数；若你的论文横跨硬件+学习+系统，建议用 `--track system_integration` 显式锁定赛道。
- **底端 `1/4` 与高难拒稿判定边界：** `v0.7.0`–`v0.8.0` 同时堵住了决策树在被狂喷时仍给 `BORDERLINE` 的漏洞，以及领域主席面对致命硬伤时把 `Adv 4 + Skep 1` 和稀泥成 `3/4` 的问题，并保留 Stage 2 例行检查不误扣分。建议有条件的作者结合本地 OpenReview 撤稿/拒稿论文做进一步压力测试（详见 [`benchmarks/README.md`](benchmarks/README.md)）。
- **跨领域/细分子方向同行匹配（`--auto-fetch-rss 2025 2026` 与 `--allow-cross-track`）：** 对于横跨视觉/控制/硬件/系统的复合型论文（如四旋翼视觉 MPC、模块化形态协同设计等），仅限单年单赛道有时会导致同赛道样本稀疏。`v0.8.0` 会在平均相似度 `< 0.12` 或严格同赛道不足 6 篇时自动预警，推荐组合使用 `--auto-fetch-rss 2025 2026`（373 篇两年全库）与 `--allow-cross-track`（纯主题+本体相似度匹配）。

---

## Agent 直接输出的出版级矢量 PDF 仪表盘报告（支持中英文）

每次 `rss-stage1-audit run` 自动输出经 Pydantic v2 严格校验的 `.json` 回执、详细 `.md` 以及多页**矢量 PDF 仪表盘报告**（包含核心分数卡、3× 多样本投票分布条图、双轴 Plackett-Luce 位次带、同赛道配对条图与 7 周甘特图，支持 `replay` 零联网离线切换中/英文）：

![RSS-Stage1-Audit 中文矢量 PDF 仪表盘预览](figures/report_pdf_preview_zh.png)

| RSS 2027 Stage 1 官方维度 | 评分档位 `[1–4]` | RSS-Stage1-Audit 核心核查标准 |
| :--- | :---: | :--- |
| **假设价值 `Value of Hypothesis`** *(主轴)* | `1` 兴趣有限 · `2` 可能有意思 · `3` 有趣扎实 · `4` 强烈推荐 | 第一性原理科学价值、与最接近工作的概念增量，以及若被证实（或严谨否证）后在机器人社区广泛复用的范式潜力（如 ACT / Diffusion Policy 级别）。 |
| **结论可行性 `Feasibility of Conclusion`** *(副轴)* | `1` 较弱 · `2` 有限 · `3` 良好 · `4` 极强 | 数学/物理论证严谨度、现有初步实验信号，以及能否在 **~7 周（`49` 天）** Stage 2 窗口内排除硬伤、得出决定性的支持或否证结论。 |

*查看由 `RSS-Stage1-Audit v0.6.0` 直接生成的匿名合成双语示例报告：**[简体中文 PDF 仪表盘](examples/sample_stage1_review_zh.pdf)**（[MD](examples/sample_stage1_review_zh.md)） · **[English PDF Dashboard](examples/sample_stage1_review_en.pdf)**（[MD](examples/sample_stage1_review_en.md)） · **[严格契约 JSON](examples/sample_stage1_review.json)**。*

---

## 30 秒快速上手

```bash
git clone https://github.com/lazy-robotics/RSS-Stage1-Audit.git && cd RSS-Stage1-Audit
python -m venv .venv && .venv/Scripts/activate   # Linux/macOS: source .venv/bin/activate
python -m pip install -e ".[dev]"
python -m pytest -q
```

### 1. 直接通过你的 AI Agent 使用（推荐）

一行命令安装为 Codex / Claude Code / Gemini / Antigravity / Cursor 原生 **Agent Skill**：

```powershell
# Windows PowerShell
./scripts/install_skill.ps1

# macOS / Linux
./scripts/install_skill.sh
```

| AI 助手 | 直接这样说 |
| :--- | :--- |
| **Codex CLI** | *“用 RSS-Stage1-Audit 对 `draft.pdf` 跑一次 3× 同赛道标杆锚定的 RSS 2027 Stage 1 审查。”* |
| **Claude Code** | *“用 RSS-Stage1-Audit 审计我这篇 Stage 1 摘要，拆出硬伤并规划 7 周扩展计划。”* |
| **Gemini / Antigravity** | *“用 RSS-Stage1-Audit 对照同赛道 RSS 2026 论文盲排 `draft.pdf`，输出中文 PDF 仪表盘。”* |
| **Cursor** | *“先用 RSS-Stage1-Audit 本地体检 `draft.pdf` 的页数预算、匿名化与算术自洽性。”* |

### 2. 一行 CLI 常用命令

```powershell
# 1. 本地零联网体检（提取质量、双盲去标识、赛道归类、5+1 页预算、分数百分比算术核查）
rss-stage1-audit inspect draft.pdf --json

# 2. 全套 3× 同赛道标杆锚定自查（自动通过官方 arXiv 回退拉取 2025+2026 两年最贴近 RSS 同行 + k=10 + P=3 Plackett-Luce + 3 锚点 + 5 关键页看图）
rss-stage1-audit run draft.pdf `
  --auto-fetch-rss 2025 2026 --k 10 `
  --listwise-perms 3 --pairwise-anchors 3 `
  --runs 3 --chair-runs 3 --charter-runs 3 `
  --vision --vision-cohort --model codex:gpt-6.3-astra:max `
  --workers 4 --cache ./audit_cache --lang zh --out ./reports/stage1

# 3. 可选：多 CLI 异构评审团（Codex + Claude + Gemini 混审消除单模型风格偏置）
rss-stage1-audit run draft.pdf `
  --refs-dir ./rss2026_peers --k 10 --pairwise-anchors 3 `
  --panel-models codex:gpt-6.3-astra:max claude:sonnet gemini:gemini-2.5-pro `
  --chair-model codex:gpt-6.3-astra:max --lang zh --out ./reports/panel

# 4. 随时基于已保存 JSON 零联网离线重建中/英文报告
rss-stage1-audit replay ./reports/stage1.json --lang en --out ./reports/stage1_en
```

*原生支持 5 大后端：`codex:model[:effort]`、`claude:model`、`gemini:model`、`openai:model`（兼容 OpenAI / Gemini / DeepSeek 端点）与纯本地 `ollama:model`。*

---

## 致谢与上游声明

**RSS-Stage1-Audit** 基于开源项目 **[mikutyan4/P-Accept](https://github.com/mikutyan4/P-Accept)**（MIT 协议，原项目版权归 2026 P-Accept Contributors 所有，上游版本与归属详见 [`NOTICE`](NOTICE)）进行深度改造与面向机器人领域重构。本项目吸收了 `P-Accept` 最核心的方法论基石——**盲评同行标杆对比排序、Hunter's MM Plackett-Luce 潜强度建模、Stage C 动态锚点双向对抗与 Agent Skill 分发模式**，并在此基础上针对 **RSS 2027 Stage 1（5+1 页扩展摘要）** 重新设计了全套数据管线、第一性原理正反辩论与标杆锚定领域主席仲裁、`stage1_blocking` / `stage2_routine` 风险分层及 49 天扩展计划。

## 技术文档、验证脚本与开源协议

| 文档 / 脚本 | 说明 |
| :--- | :--- |
| [`protocols/rss2027_stage1/rubric.yaml`](protocols/rss2027_stage1/rubric.yaml) | RSS 2027 Stage 1 官方双轴 `[1–4]` 标尺、`5+1` 页预算与反抠字眼规则 |
| [`protocols/rss2027_stage1/timeline.yaml`](protocols/rss2027_stage1/timeline.yaml) | RSS 2027 Stage 1 → Stage 2 `49` 天扩展窗口配置 |
| [`scripts/benchmark_rss_awards.py`](scripts/benchmark_rss_awards.py) · [`benchmarks/`](benchmarks/rss2026_public_benchmark.json) | 可复现的 RSS 获奖 / 普通录用 / 弱稿 ROC-AUC 与 Plackett-Luce 验证脚本 + 100% 公开 RSS 2026 3×3×3 实测数据与弱稿对照 |
| [`.agents/skills/rss-stage1-audit/SKILL.md`](.agents/skills/rss-stage1-audit/SKILL.md) | 内置 Agent Skill 规范文件 |
| [`NOTICE`](NOTICE) · [`LICENSE`](LICENSE) | **MIT 开源协议**（100% 商业友好 MIT / BSD / Apache-2.0 依赖；同行盲排思想致谢 [P-Accept](https://github.com/mikutyan4/P-Accept)） |

> **隐私与合规提示：** 仅处理您有权使用的稿件与获准的模型端点。双盲清洗为启发式规则，送审前请先用 `rss-stage1-audit inspect` 人工复核，且绝不在公开仓库中分发受版权保护的第三方论文 PDF。
