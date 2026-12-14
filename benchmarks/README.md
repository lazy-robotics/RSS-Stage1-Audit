# Public Validation Benchmarks (`benchmarks/`)

This directory provides **100% public, zero-private-data** evaluation assets for [`scripts/benchmark_rss_awards.py`](../scripts/benchmark_rss_awards.py). No copyrighted third-party PDFs are redistributed here.

## Contents

1. **[`rss2026_public_benchmark.json`](rss2026_public_benchmark.json)** — Reproducible **3×3×3** track-matched validation run (`v0.6.0`, `k=10` self-excluded same-track RSS cohort):
   - **3 RSS 2026 Award Winners**: *FlashSAC* (Outstanding Paper), *NeuralActuator* (Outstanding Systems Paper), *Muninn* (Outstanding Student Paper).
   - **3 RSS 2026 Regular Accepted Papers**: *CAP (p141)*, *SimToolReal (p151)*, *CRAFT (p192)*.
   - **3 Easy Sanity Weak Controls** ([`weak_controls/`](weak_controls/)): obvious Stage 1 failures (`ROC-AUC = 1.000` Real vs. Weak, `3/3 Reject`, `0.000` weak swap-flip).

2. **[`hard_weak_controls/`](hard_weak_controls/)** *(Added in `v0.7.0`)* — **Realistic Hard Negative Controls** modeled after real conference-rejected/withdrawn robotics manuscripts (polished academic writing, clean tables/math, subtle fatal flaws):
   - [`hard_weak_01_confounded_vla_ablation.md`](hard_weak_controls/hard_weak_01_confounded_vla_ablation.md) — **Confounded unfair baselines**: claims `+11.4%` from adaptive action chunking while giving itself DINOv2-Large + 30 Hz closed-loop + 450 demos against ResNet-18 + 10 Hz + 150-demo baselines, with no fixed-$\alpha$ ablation.
   - [`hard_weak_02_overclaimed_math_wrapper.md`](hard_weak_controls/hard_weak_02_overclaimed_math_wrapper.md) — **Decorative math dropped at runtime**: wraps standard 6D-rotation Euclidean Diffusion Policy in $\mathrm{SE}(3)$ Riemannian notation + a trivial orthogonal-projection theorem, drops the manifold step to Euclidean MSE for speed, and reports noise-level `+1.4%` (`p = 0.64`).
   - [`hard_weak_03_narrow_brittle_system.md`](hard_weak_controls/hard_weak_03_narrow_brittle_system.md) — **Narrow brittle systems demo**: polished dual-arm systems formatting reporting `92%` on a hand-flattened white towel over a green screen (`0%` crumpled) via hardcoded HSV thresholds and open-loop waypoints, with no transferable principle.

### Live `v0.7.0` Standalone Hard-Negative Verification (`codex:gpt-6.3-astra:medium`, zero peer cohort)

| Hard Negative Control | Track | Advocate | Skeptic | Area Chair | High Blockers | Stage 1 Verdict |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `hard_weak_01` (*AdaChunk-VLA*, confounded baselines) | `learned_policy` | `4/2` | **`1/3`** | `3/2` | `6` | **`REJECT`** *(blocker-gated)* |
| `hard_weak_02` (*GeoFlow-Diff*, math dropped at runtime) | `learned_policy` | `3/2` | **`1/1`** | `2/1` | `8` | **`REJECT`** |
| `hard_weak_03` (*AutoFold-Station*, brittle green-screen system) | `system_integration` | **`1/3`** | **`1/2`** | **`1/3`** | `7` | **`REJECT`** |

*(In `v0.6.1`, `hard_weak_01`'s hedged `3/2` standalone outcome slipped into `BORDERLINE` despite 6 high-severity Stage 1 blockers; `v0.7.0`'s calibrated `REJECT` tree catches all `3/3` cleanly while keeping legitimate borderline RSS papers such as `CRAFT` and `Muninn` on `BORDERLINE`.)*

## Stress-Testing Against Real Rejected / Withdrawn Papers (Local Only)

Because synthetic controls cannot fully capture the diversity of real conference submissions, we encourage validating locally against publicly visible **OpenReview withdrawn or rejected robotics submissions** (e.g., ICLR / CoRL robotics tracks):

1. Download public withdrawn/rejected PDFs into a local folder outside Git (never redistribute copyrighted third-party PDFs).
2. Add them to a local manifest JSON with `"tier": "weak"` alongside RSS accepted/award papers (`"tier": "regular"` / `"award"`).
3. Run:

```bash
python scripts/benchmark_rss_awards.py local_manifest.json \
  --refs-dir ./rss2026_peers --k 10 \
  --listwise-perms 3 --pairwise-anchors 3 \
  --model codex:gpt-6.3-astra:high \
  --out ./local_benchmark_results.json
```
