---
name: rss-stage1-audit
description: "Audit RSS 2027 Stage 1 robotics Extended Abstracts with RSS-Stage1-Audit: evaluate Value of Hypothesis and 7-week Feasibility of Conclusion, plan prioritized Extension Charters, and run blind same-track RSS 2025/2026 peer comparisons."
---

# RSS-Stage1-Audit — RSS 2027 Stage 1 Diagnostic Skill

Use this skill when an author asks to audit an RSS 2027 Stage 1 robotics Extended Abstract (PDF or Markdown), stress-test hypothesis value and 7-week (49-day) conclusion feasibility, draft a prioritized Stage 2 Extension Charter, or benchmark a draft against same-track RSS 2025/2026 accepted papers.

## Non-Negotiable Stage 1 Rules

- **Author-side diagnostic only**: RSS-Stage1-Audit is an independent author-side tool unaffiliated with RSS or the RSS Foundation and never replaces human peer review. Only process manuscripts and model endpoints the user is authorized to use.
- **Official two-axis rubric only**:
  1. `value_of_hypothesis` (`1–4`, primary): first-principles significance, originality vs. closest prior work, falsifiability, and broad community impact.
  2. `feasibility_of_conclusion` (`1–4`, secondary): soundness, causal identifiability, preliminary signal, and whether the claim can be clearly supported or decisively falsified within the 49-day (~7-week) Stage 2 extension window.
- **No uncalibrated `P(Accept)`**: Never invent or report an acceptance probability. Prior full-paper acceptance rates cannot calibrate Stage 1 rebuttal/charter invitations, and peer cohorts exclude rejected submissions.
- **No legacy axes**: Do **not** score legacy `experiments` or `clarity` axes. Preliminary experiments, condensed related work, and implicit hypothesis headings are expected in Stage 1. Well-posed negative results have equal scientific standing.
- **Distinguish `stage1_blocking` vs. `stage2_routine`**:
  - `stage1_blocking`: mathematical, physical, causal, or hardware flaws that prevent reaching a sound conclusion within 7 weeks — these legitimately lower Stage 1 feasibility and take top priority in the Extension Charter.
  - `stage2_routine`: standard Stage 2 validation controls (extra seeds, ablations, secondary baselines, cross-embodiment transfer) — route these into the Extension Charter **without** penalizing Stage 1 scores.
- **Page budget**: Stage 1 allows up to 5 content pages + 1 reference page (in-body appendices count toward the 5 content pages; external supplements are ignored).

## CLI Recipes

### 1. Local Preflight (`inspect`)

Always run local extraction, blinding, track classification, page-budget, and fraction/percentage arithmetic checks before calling any model:

```bash
rss-stage1-audit inspect draft.pdf --json
```

Verify `extraction_valid`, `blinding_passed`, `page_budget_warning`, and `deterministic_checks`. Review heuristic blinding output before sending any manuscript to a remote provider.

### 2. Fetch Same-Track RSS 2025/2026 Peers (`fetch-rss`)

Pre-download and cache official RSS 2025/2026 proceedings papers into a local peer library (or let `run --auto-fetch-rss 2025 2026` handle it on demand). Retrieval uses robotics-stopword-filtered bigram TF-IDF plus 18 robotics embodiment/subfield domain clusters and official author-free RSS titles. When `roboticsproceedings.org` serves a non-PDF anti-bot reload page, `fetch-rss` automatically falls back to the official `export.arxiv.org` Atom API with strict title-similarity matching (`>= 0.85`, raised to `>= 0.92` for short titles `<= 4` tokens), polite throttling, and `%PDF` header verification:

```bash
# Default fetches both RSS 2025 and 2026 (373 official papers) for denser topical coverage
rss-stage1-audit fetch-rss draft.pdf --out rss_peers
# Optional: restrict to a single year or widen cross-track topical matching
rss-stage1-audit fetch-rss draft.pdf --years 2026 --allow-cross-track --out rss2026_peers
```

### 3. Run a Stage 1 Audit (`run` / `audit`)

Supported model backends (`--model`, `--panel-models`, `--chair-model`):
- `codex:<model>[:effort]` (e.g., `codex:gpt-6.3-astra:max`, `codex:gpt-6.3-astra:high`)
- `claude:<model>` (e.g., `claude:sonnet`, `claude:claude-opus-4-1` — headless `claude -p --tools ""`)
- `gemini:<model>` (e.g., `gemini:gemini-2.5-pro` — headless `gemini --model ... -p ""`)
- `openai:<model>` (OpenAI-compatible / Gemini / DeepSeek API endpoints)
- `ollama:<model>` (fully local offline models)

**Single-paper audit (fast baseline):**

```bash
rss-stage1-audit run draft.pdf \
  --model codex:gpt-6.3-astra:high \
  --lang en \
  --out reports/draft
```

**Full 3× Peer-Anchored panel + same-track RSS 2026 cohort + Plackett-Luce ranking + dynamic 3-anchor duels + PDF vision:**

```bash
rss-stage1-audit run draft.pdf \
  --model codex:gpt-6.3-astra:max \
  --runs 3 --chair-runs 3 --charter-runs 3 \
  --refs-dir rss2026_peers \
  --k 10 \
  --listwise-perms 3 \
  --pairwise-anchors 3 \
  --vision \
  --vision-cohort \
  --cache .rss_stage1_audit_cache \
  --lang zh \
  --out reports/draft_full
```

Key flags:
- `--runs 3`, `--chair-runs 3`, `--charter-runs 3`: repeat Advocate, Skeptic, Peer-Anchored Area Chair, and Charter Planner across 3 independent runs (default `3`) to quantify rating stability and select the best-covering 49-day charter.
- `--panel-models ...`: cross-check verdicts across a heterogeneous multi-model panel instead of relying on one vendor/checkpoint.
- `--refs-dir rss2026_peers` (or `--auto-fetch-rss 2025 2026` / `--auto-fetch-rss 2026`): build a topically and embodiment-matched peer cohort automatically (add `--allow-cross-track` if the audit warns of low topical similarity `< 0.12` or sparse strict same-track peers `< 6` on cross-disciplinary manuscripts).
- `--track <track>` (default `auto`): optionally override automatic contribution-track classification (`learned_policy`, `hardware_mechanism`, `sensor_design`, `control_theory`, `perception_estimation`, `planning_motion`, `system_integration`) — useful when a hybrid RSS Systems Paper straddles multiple tracks.
- `--k 10`: select up to 10 closest same-track peers for blind dual-axis Plackett-Luce listwise ranking (Stage B) and dynamic anchor selection (Stage C).
- `--peer-max-pages 0` (default): strips peer backmatter (`References` / `Acknowledgements` / `Appendix`) while preserving full-paper Experiments (even on pages 6–8) under section-aligned, density-prioritized verbatim extractive budgets (zero LLM rewriting); pass `--views full` when auditing completed full-length papers if you want full-text peer comparison, or `--peer-max-pages 5` only for opt-in strict leading-5-page sensitivity checks.
- `--listwise-perms 3`: run 3 randomized blind listwise permutations per official axis (`value_of_hypothesis` and `feasibility_of_conclusion`) to fit Hunter's MM latent strength ($\hat{\theta}$, $\Delta_{\text{PL}}$, bootstrap 90% CI, normalized peer percentile, Kendall's $\tau$).
- `--pairwise-anchors 3`: select 3 dynamic boundary + stratified anchors from Stage B for bidirectional `A/B + B/A` duels (`0` compares all selected peers), then pass Stage B + Stage C cohort evidence to Peer-Anchored Area Chair.
- `--vision`: render up to 6 PDF pages via Apache-2.0 `pypdfium2` so multimodal models inspect figures, diagrams, and tables alongside text (recorded in `audit.images_delivered_by_model`).
- `--vision-cohort`: extend blind visual inspection to Stage B Plackett-Luce and Stage C `A/B vs B/A` duels using representative `<=5`-key-page redacted contact sheets (Page 1 Teaser + 2 richest Method pages + first 2 Experiments pages, masking headers/authors/footnotes/arXiv strips/page numbers and normalizing Tile 6 to an identical blind badge card).
- `--lang zh` / `--lang en`: select Chinese (`zh`, default) or English (`en`) headings and narrative labels for the Markdown and PDF reports.
- `--constraints "..."`: pass lab/hardware/compute limits into the 49-day Extension Charter planner.

### 4. Offline Replay & Language Switch (`replay`)

Regenerate Markdown and vector PDF reports offline from a saved JSON record without making any LLM calls:

```bash
rss-stage1-audit replay reports/draft_full.json --lang en --out reports/draft_full_en
rss-stage1-audit replay reports/draft_full.json --lang zh --out reports/draft_full_zh
```

## Interpreting Outputs

1. **Stage 1 Verdict & audit receipt first**: Check `stage1_verdict` (`Strong Pass / Pass / Borderline / Reject` — deterministic readiness tier derived from the two official axes, peer standing, and blocking risks; never an uncalibrated `P(Accept)`) together with `audit.execution_mode`, `blinding_passed`, `extraction_valid`, `page_budget_warning`, `models_used`, and `images_delivered_by_model`.
2. **Adjudication & disagreements**: Review Advocate, Skeptic, and Area Chair rationales together with `model_disagreements`; resolve `stage1_blocking` risks before scheduling `stage2_routine` controls in the 7-week Extension Charter.
3. **Cohort diagnostics**: Treat pairwise advantage ratios, swap-flip rates, and listwise Borda/rank statistics strictly as relative diagnostics within the selected same-track peer cohort — never as `P(Accept)`.
