<div align="center">

# RSS-Stage1-Audit

### Know where your RSS 2027 Stage 1 hypothesis really stands — *before* the 7-week Stage 2 sprint.

**Peer-anchored, first-principles hypothesis auditing, Plackett-Luce same-track cohort ranking, 3× multi-sample Area Chair adjudication, and 49-day Extension Charter planning — built natively for the RSS 2027 Two-Stage Reviewing Protocol.**

[English](README.md) · [简体中文](README_CN.md) · [**Stage 1 Rubric (YAML)**](protocols/rss2027_stage1/rubric.yaml) · [**Example Review Dashboard (PDF)**](examples/sample_stage1_review_en.pdf)

[![CI](https://github.com/lazy-robotics/RSS-Stage1-Audit/actions/workflows/ci.yml/badge.svg)](https://github.com/lazy-robotics/RSS-Stage1-Audit/actions/workflows/ci.yml)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-1d4ed8.svg)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/license-MIT-0d9488.svg)](LICENSE)
[![Protocol: RSS 2027 Stage 1](https://img.shields.io/badge/RSS%202027-Stage%201%20%285%2B1p%20%C2%B7%201--4%20Two--Axis%29-007568.svg)](protocols/rss2027_stage1/rubric.yaml)
[![Tests: 141 Passed](https://img.shields.io/badge/tests-141%20passed-15803d.svg)](tests/)
[![Agent Skill](https://img.shields.io/badge/Agent%20Skill-Codex%20%C2%B7%20Claude%20%C2%B7%20Gemini%20%C2%B7%20Cursor-7c3aed.svg)](#1-use-directly-with-your-ai-agent-recommended)

</div>

---

![RSS-Stage1-Audit At-a-Glance Highlights](figures/hero_summary.png)

> *Built upon and adapted from **[mikutyan4/P-Accept](https://github.com/mikutyan4/P-Accept)** (MIT License), re-engineered natively for the **RSS 2027 Stage 1 Two-Stage Reviewing Protocol**. Independent author-side diagnostic with no affiliation to RSS or the RSS Foundation. Uses **only** the two official RSS 2027 Stage 1 `[1–4]` axes (`Value of Hypothesis` and `Feasibility of Conclusion`), gives well-posed negative results equal scientific standing, and intentionally omits uncalibrated `P(Accept)` predictions.*

---

## How It Works & Why Isolated Single-Paper Scoring Fails

Asking an LLM to *"grade my 5-page Stage 1 abstract 1–4"* in isolation breaks down in two opposite ways: boilerplate ML checklists nitpick missing camera-ready polish or Stage 2 controls, while relaxed rubrics frequently separate obvious weak drafts (`1/4`) yet collapse distinct real robotics manuscripts onto the same middle bucket (`3/4`) with poor ranking resolution.

**RSS-Stage1-Audit solves both failure modes by pairing first-principles single-paper critique with blind, same-track peer anchoring:** your complete blinded manuscript is audited by independent **3× Advocate & First-Principles Skeptic** panels, then blindly shuffled with **$K=10$ same-track prior RSS papers** for dual-axis **Plackett-Luce** ranking (Stage B) and **dynamic 3-anchor bidirectional `A/B vs B/A` duels** (Stage C) — and all of that objective cohort evidence is handed to a **3× Peer-Anchored Area Chair** before final `[1–4]` adjudication and **best-of-3 49-day Extension Charter** planning.

![How RSS-Stage1-Audit Works](figures/workflow_overview.png)

- **Embodiment- & Domain-Aware Peer Retrieval, Title Propagation & Near-Duplicate Self-Exclusion (`v0.8.0`):** Automatically extracts a blinding-safe retrieval title from PDFs/Markdown (preventing opaque filenames like `draft.pdf` from hurting track/topic matching), attaches official author-free RSS manifest titles to cached `pXXX.pdf` peers, filters generic robotics boilerplate stopwords using bigram TF-IDF + **18 robotics embodiment/subfield domain clusters** (quadrotor, quadruped, humanoid, dexterous hand, tactile, surgical, SLAM, simulators, co-design, etc.), excludes near-duplicate / same-title self-matches, classifies all 7 RSS tracks including **Systems Papers (`system_integration`)** with `--track` override, and emits clear warnings whenever cohort topical similarity is low or a strict track pool is sparse.
- **100% Full Blind Draft + Multimodal Vision (`--vision` & `--vision-cohort`):** Single-paper role reviews inspect the complete blinded Stage 1 draft plus optional 6-page PDF renders (`--vision`, Apache-2.0 `pypdfium2`). Adding **`--vision-cohort`** extends blind visual inspection to **Stage B Plackett-Luce and Stage C `A/B vs B/A` duels** via **representative `<=5`-key-page redacted contact sheets** (selecting Page 1 Teaser + 2 richest Method/Figure pages + first 2 Experiments pages, dynamically masking Page 1 headers/authors/affiliations/email footnotes/arXiv strips and Pages 2+ headers/page numbers, and rendering Tile 6 as a uniform blind badge panel so Stage 1 drafts and full papers are visually indistinguishable).
- **First-Principles Risk Splitting (`stage1_blocking` vs. `stage2_routine`) & `1/4` Fatal-Flaw Calibration (`v0.8.0`):** Advocate enforces anti-sycophancy discipline (never inventing unstated ablations to rescue broken drafts), Skeptic defines mandatory `1/4` triggers on both axes, and Area Chair enforces a **Fatal-Flaw Veto** (never splitting the difference between a generous Advocate and a `1/4` Skeptic when verbatim evidence proves confounded baselines, abandoned/decorative math, impossible compute, or brittle heuristics). Routine Stage 2 controls (extra seeds, compute-matched ablations, timing audits) never penalize Stage 1 scores — they flow directly into the 49-day Extension Charter.
- **Dual-Axis Plackett-Luce + Dynamic Stage C Anchors + Peer-Anchored 3× AC:** Fits Hunter's MM Plackett-Luce latent strength ($\hat{\theta}$, $\Delta_{\text{PL}}$, bootstrap 90% CI, normalized peer percentile $r$, Kendall's $\tau$) across $P=3$ blind permutations on both official axes, selects boundary + stratified anchors for zero-position-bias `A/B + B/A` duels, and feeds objective peer standing to 3× Area Chair so discrete `[1–4]` ratings and continuous $\Delta_{\text{PL}}$ reinforce one another.
- **3× Multi-Sample & Cross-Model Panels (`--runs 3`, `--panel-models`) + Deterministic 4-Tier Verdict (`Strong Pass / Pass / Borderline / Reject`):** Eliminates single-sample noise and single-model style drift across Advocate, Skeptic, Area Chair, and Charter Planner (`--charter-runs 3`), and maps the official two axes + same-track peer standing into a transparent, auditable **4-tier Stage 1 readiness verdict** (no fake uncalibrated `P(Accept)`).
- **Zero-Friction Peer Fetching with Compliant Official arXiv Fallback:** When `roboticsproceedings.org` serves a JS anti-bot page, `fetch-rss` / `--auto-fetch-rss` never attempts anti-bot bypass — instead it automatically queries the official `export.arxiv.org` Atom API with strict title-similarity verification (`>= 0.85`, raised to `>= 0.92` for short titles `<= 4` tokens), polite rate limiting, and `%PDF` validation (`19/20` real RSS 2026 hit rate verified live; `fetch-rss` now defaults to `--years 2025 2026` covering 373 official RSS papers).

---

## Public RSS 2026 Validation Benchmark (`n = 9`, 100% Public & Uncherry-Picked)

We evaluated `RSS-Stage1-Audit v0.6.0` strictly blind (`k=10` same-track self-excluded RSS peer pool, `P=3` listwise permutations, `3` dynamic anchors, `codex:gpt-6.3-astra:medium`) on a track-matched **3×3×3** public benchmark (`2 learned_policy + 1 hardware_mechanism` per tier): **3 RSS 2026 official award winners** (*FlashSAC*, *NeuralActuator*, *Muninn*), **3 RSS 2026 regular accepted papers** (*CAP p141*, *SimToolReal p151*, *CRAFT p192*), and **3 original synthetic weak Stage 1 controls** ([`benchmarks/weak_controls/`](benchmarks/weak_controls/)). Full machine-readable results are published in [`benchmarks/rss2026_public_benchmark.json`](benchmarks/rss2026_public_benchmark.json).

| Public Tier (`n=3` each) | Mean `Hyp [1–4]` | Mean `Feas [1–4]` | Mean $\Delta_{\text{PL}}$ (Hyp) | Mean Peer Pct (Hyp) | Weak/Tier Swap-Flip | 4-Tier Stage 1 Verdicts |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| **RSS 2026 Award Winners** | `3.67` | `3.00` | **`+3.29`** | **`72.2%`** | `0.667` | `2 Strong Pass` (*FlashSAC*, *NeuralActuator*) · `1 Borderline` (*Muninn*†) |
| **RSS 2026 Regular Accepted** | `3.67` | `3.00` | **`+2.63`** | **`66.7%`** | `0.444` | `1 Strong Pass` (*CAP*) · `1 Pass` (*SimToolReal*) · `1 Borderline` (*CRAFT*) |
| **Synthetic Weak Controls** | `2.00` | `1.67` | **`-10.23`** | **`0.0%`** | **`0.000`** | **`3 / 3 Reject`** (*all 3 ranked dead last at `0.0%` on both axes*) |

- **Exact Mann-Whitney U ROC-AUC**: **`1.000`** for both *Award vs. Weak* and *Regular vs. Weak* across all 6 rubric & Plackett-Luce metrics (`1.000` Real RSS vs. Weak), with **mean blind rank stability Kendall's $\tau = 0.80$** (`0.71–0.93`).
- **Why Plackett-Luce beats discrete `[1–4]` alone**: Four of the six real RSS 2026 papers tie identically at `Hyp = 4/4, Feas = 3/4` (discrete *Award vs. Regular* `AUC = 0.500`), whereas continuous $\Delta_{\text{PL}}$ resolves them cleanly across a **7.6 log-unit span** (`+6.40` *NeuralActuator* > `+5.88` *CAP* > `+4.63` *FlashSAC* > `+2.65` *SimToolReal* > `-0.63` *CRAFT* > `-1.17` *Muninn*).
- *†Honest reporting (no cherry-picking):* *Muninn* (a trajectory-diffusion sampling speed-up paper) landed at `Borderline` (`-1.17`) against a manipulation-heavy `learned_policy` pool after Skeptic flagged calibration assumptions; we report all 9 papers transparently.
- **Hard Negative Controls & `1/4` Fatal-Flaw Calibration (`v0.7.0`–`v0.8.0`, [`benchmarks/hard_weak_controls/`](benchmarks/hard_weak_controls/)):** Because easy synthetic weak controls are primarily sanity checks, we include 3 realistic conference-rejected-style hard negatives (confounded unfair VLA baselines, decorative $\mathrm{SE}(3)$ math dropped to Euclidean MSE at runtime, and a brittle green-screen robotic system). In `v0.8.0`, anti-sycophancy Advocate + Area Chair Fatal-Flaw Veto eliminate bottom-of-scale softness — driving confounded/dropped-method negatives all the way down to **`1/4 · 1/4` (`REJECT`)** while keeping real award-winning positive controls (*FlashSAC*) steady at **`4/4 · 3/4` (`PASS`)** with zero false downgrades.

## Known Behaviors & Practical Caveats

- **Full Paper vs. Selected 5 Pages vs. Condensed 5-Page Stage 1 Draft:** Single-paper role reviews always inspect 100% of the blinded manuscript text (`View: full`), while cohort comparisons use verbatim section-aligned extractive budgets (`--views extractive`) and optional 5-key-page redacted contact sheets (`--vision-cohort`) to keep Stage 1 drafts and full archival papers comparable without LLM rewriting. Even with `v0.7.0`'s section-aligned extraction (reaching `98%–100%` of full-paper spans), a 12–30 page full paper evaluated via 5 visual key pages still differs in information density from a carefully author-compressed 5-page Stage 1 Extended Abstract. When auditing a completed full-length paper, pass `--views full` (or `--views extractive full`) and increase `--max-image-pages 10` for maximum fidelity.
- **Hybrid Systems Papers (`--track`):** `v0.7.0` substantially expands `system_integration` detection (capturing simulators/playgrounds, full-stack/assistive/teleop platforms, and multi-subsystem integration) and adds `--track <track>` (`auto` by default) so authors of hybrid hardware+learning+systems papers can explicitly pin their intended RSS cohort (`--track system_integration`).
- **Calibrated `1/4` & `REJECT` Gates vs. Rejected Real Papers:** `v0.7.0`–`v0.8.0` close both the `BORDERLINE` verdict loophole and Area Chair's tendency to split the difference (`Adv 4 + Skep 1 -> 3`) on fatally flawed drafts, while keeping `stage2_routine` anti-nitpick protection intact. Even so, subtle real-world ICLR/CoRL/RSS rejected papers remain a harder test than synthetic negatives — see [`benchmarks/README.md`](benchmarks/README.md) for local OpenReview stress-testing instructions.
- **Cross-Disciplinary / Niche Robotics Tracks (`--auto-fetch-rss 2025 2026` & `--allow-cross-track`):** If your paper straddles multiple tracks (e.g., visual-inertial quadrotor MPC, modular co-design + RL, or hardware-software systems), strict single-year single-track filtering may return sparse peers. `v0.8.0` warns automatically when mean topical similarity `< 0.12` or strict same-track peers `< 6` — combine `--auto-fetch-rss 2025 2026` (373 RSS papers) and `--allow-cross-track` (pure topical + embodiment similarity) for the closest technical neighbors.

---

## What Your Agent Returns (Editorial Vector PDF Dashboard — EN & 中文)

Every `rss-stage1-audit run` outputs a strict Pydantic v2 JSON receipt, detailed Markdown, and a multi-page **vector PDF Review Dashboard** (supporting `--lang en` and `--lang zh`, plus zero-network `replay` to switch languages offline):

![RSS-Stage1-Audit Editorial Vector PDF Dashboard Preview](figures/report_pdf_preview.png)

| Official RSS 2027 Stage 1 Axis | Scale `[1–4]` | What RSS-Stage1-Audit Evaluates |
| :--- | :---: | :--- |
| **Value of Hypothesis** *(Primary)* | `1` Limited Interest · `2` Possibly Interesting · `3` Interesting · `4` Strongly Interesting | First-principles scientific value, conceptual delta vs. closest prior work, and potential for broad community adoption if confirmed or decisively falsified (even over established primitives, like ACT / Diffusion Policy). |
| **Feasibility of Conclusion** *(Secondary)* | `1` Weak · `2` Limited · `3` Good · `4` Very Strong | Soundness, preliminary empirical signal, and whether the hypothesis can be decisively supported or falsified within the **~7-week (`49`-day)** Stage 2 window without blocking math, hardware, or data flaws. |

*Inspect synthetic anonymized bilingual dashboard reports generated directly by `RSS-Stage1-Audit v0.6.0`: **[English Dashboard (PDF)](examples/sample_stage1_review_en.pdf)** ([MD](examples/sample_stage1_review_en.md)) · **[简体中文报告 (PDF)](examples/sample_stage1_review_zh.pdf)** ([MD](examples/sample_stage1_review_zh.md)) · **[Validated Schema JSON](examples/sample_stage1_review.json)**.*

---

## Get Started in 30 Seconds

```bash
git clone https://github.com/lazy-robotics/RSS-Stage1-Audit.git && cd RSS-Stage1-Audit
python -m venv .venv && .venv/Scripts/activate   # Linux/macOS: source .venv/bin/activate
python -m pip install -e ".[dev]"
python -m pytest -q
```

### 1. Use Directly with Your AI Agent *(Recommended)*

Install RSS-Stage1-Audit as a native **Agent Skill** across Codex, Claude Code, Gemini/Antigravity, and Cursor in one command:

```powershell
# Windows PowerShell
./scripts/install_skill.ps1

# macOS / Linux
./scripts/install_skill.sh
```

| AI Agent | Just Ask |
| :--- | :--- |
| **Codex CLI** | *"Use RSS-Stage1-Audit to run a 3× Peer-Anchored RSS 2027 Stage 1 audit on `draft.pdf`."* |
| **Claude Code** | *"Audit my Stage 1 robotics abstract with RSS-Stage1-Audit and draft a 7-week Extension Charter."* |
| **Gemini / Antigravity** | *"Benchmark `draft.pdf` against same-track RSS 2026 peers via RSS-Stage1-Audit and output a Chinese PDF."* |
| **Cursor** | *"Inspect `draft.pdf` locally with RSS-Stage1-Audit and check page budget, blinding, and arithmetic."* |

### 2. One-Command CLI Recipes

```powershell
# 1. Local zero-LLM check (extraction, blinding, track, page budget, arithmetic contradictions)
rss-stage1-audit inspect draft.pdf --json

# 2. Full 3× Peer-Anchored Stage 1 audit (auto-fetches same-track RSS 2025+2026 peers via official arXiv fallback, k=10, P=3 Plackett-Luce, 3 dynamic anchors, full + representative 5-page cohort vision)
rss-stage1-audit run draft.pdf `
  --auto-fetch-rss 2025 2026 --k 10 `
  --listwise-perms 3 --pairwise-anchors 3 `
  --runs 3 --chair-runs 3 --charter-runs 3 `
  --vision --vision-cohort --model codex:gpt-6.3-astra:max `
  --workers 4 --cache ./audit_cache --lang en --out ./reports/stage1

# 3. Optional: cross-model heterogeneous CLI panel (Codex + Claude + Gemini eliminates single-vendor bias)
rss-stage1-audit run draft.pdf `
  --refs-dir ./rss2026_peers --k 10 --pairwise-anchors 3 `
  --panel-models codex:gpt-6.3-astra:max claude:sonnet gemini:gemini-2.5-pro `
  --chair-model codex:gpt-6.3-astra:max --lang zh --out ./reports/panel

# 4. Zero-network offline replay in English or Chinese from any saved JSON receipt
rss-stage1-audit replay ./reports/stage1.json --lang zh --out ./reports/stage1_zh
```

*Supports 5 native backends: `codex:model[:effort]`, `claude:model`, `gemini:model`, `openai:model` (OpenAI / Gemini / DeepSeek compatible endpoints), and offline `ollama:model`.*

---

## Acknowledgements & Upstream Attribution

**RSS-Stage1-Audit** is built upon and inspired by **[mikutyan4/P-Accept](https://github.com/mikutyan4/P-Accept)** (MIT License; copyright 2026 P-Accept Contributors; see [`NOTICE`](NOTICE) for upstream revision details). We gratefully build on P-Accept's foundational methodology — blind peer-anchored comparative ranking, Hunter's MM Plackett-Luce latent strength estimation, dynamic Stage C bidirectional anchor duels, and the Agent Skill distribution model — and redesign the ingestion stack, first-principles Advocate/Skeptic/Area Chair review loop, `stage1_blocking` vs. `stage2_routine` risk separation, and 49-day Extension Charter natively for **RSS 2027 Stage 1**.

## Documentation, Benchmarks & License

| Resource | Description |
| :--- | :--- |
| [`protocols/rss2027_stage1/rubric.yaml`](protocols/rss2027_stage1/rubric.yaml) | Official RSS 2027 Stage 1 two-axis `[1–4]` rubric, page budget (`5+1`), and anti-nitpick policies |
| [`protocols/rss2027_stage1/timeline.yaml`](protocols/rss2027_stage1/timeline.yaml) | RSS 2027 Stage 1 → Stage 2 `49`-day extension window specification |
| [`scripts/benchmark_rss_awards.py`](scripts/benchmark_rss_awards.py) · [`benchmarks/`](benchmarks/rss2026_public_benchmark.json) | Reproducible ROC-AUC & Plackett-Luce separation harness + 100% public RSS 2026 3×3×3 results & weak controls |
| [`.agents/skills/rss-stage1-audit/SKILL.md`](.agents/skills/rss-stage1-audit/SKILL.md) | Bundled Agent Skill definition for automated robotics Stage 1 auditing |
| [`NOTICE`](NOTICE) · [`LICENSE`](LICENSE) | **MIT License** (100% permissive MIT / BSD / Apache-2.0 stack; incorporates peer-anchored ideas from [P-Accept](https://github.com/mikutyan4/P-Accept)) |

> **Privacy & Data Authorization:** Only audit manuscripts you are authorized to process and endpoints approved for your material. Blinding is heuristic — verify locally via `rss-stage1-audit inspect` before running remote providers, and never redistribute copyrighted third-party PDFs.
