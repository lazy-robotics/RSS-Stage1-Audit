#!/usr/bin/env python3
"""RSS Best-Paper & Tier-Separation Validation Benchmark for RSS-Stage1-Audit.

Evaluates a JSON manifest of labeled RSS manuscripts (tier: "award" | "regular" | "weak")
with `run_stage1_audit` against a reference peer cohort (`--refs-dir`), then reports
per-tier Stage 1 rubric averages, Plackett-Luce margins, rank percentiles, swap-flip rate,
and exact Mann-Whitney U ROC-AUC separation across tiers (zero extra dependencies).
"""

from __future__ import annotations

import argparse
import gc
import json
import math
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

try:
    from rss_stage1_audit.pipeline import run_stage1_audit
    from rss_stage1_audit.providers import create_provider
    from rss_stage1_audit.providers.cache import ContentAddressedCache
    from rss_stage1_audit.schema import ListwiseAxisSummary, Stage1Review
except ImportError:  # Allow running directly from a source checkout without editable install.
    _SRC = Path(__file__).resolve().parents[1] / "src"
    if str(_SRC) not in sys.path:
        sys.path.insert(0, str(_SRC))
    from rss_stage1_audit.pipeline import run_stage1_audit
    from rss_stage1_audit.providers import create_provider
    from rss_stage1_audit.providers.cache import ContentAddressedCache
    from rss_stage1_audit.schema import ListwiseAxisSummary, Stage1Review

Tier = Literal["award", "regular", "weak"]
TIERS: tuple[Tier, ...] = ("award", "regular", "weak")
AUC_METRICS: tuple[str, ...] = (
    "hypothesis_score",
    "feasibility_score",
    "hypothesis_pl_margin",
    "feasibility_pl_margin",
    "hypothesis_rank_percentile",
    "feasibility_rank_percentile",
    "pairwise_hypothesis_advantage",
)


@dataclass(frozen=True)
class ManifestEntry:
    paper_id: str
    path: Path
    tier: Tier
    title: str = ""


def compute_roc_auc(positives: Sequence[float], negatives: Sequence[float]) -> float | None:
    """Compute exact ROC-AUC via the pure-Python Mann-Whitney U statistic (0.5 tie credit)."""
    pos = [float(v) for v in positives if v is not None and not math.isnan(float(v))]
    neg = [float(v) for v in negatives if v is not None and not math.isnan(float(v))]
    if not pos or not neg:
        return None
    concordant = 0.0
    for p in pos:
        for n in neg:
            if p > n:
                concordant += 1.0
            elif p == n:
                concordant += 0.5
    return round(concordant / (len(pos) * len(neg)), 6)


def _mean(values: Sequence[float | int | None]) -> float | None:
    clean = [float(v) for v in values if v is not None and not math.isnan(float(v))]
    return round(sum(clean) / len(clean), 4) if clean else None


def _rank_percentile(axis: ListwiseAxisSummary, n_papers: int) -> float | None:
    if axis.rank_percentile is not None:
        return axis.rank_percentile
    if axis.mean_rank is not None and n_papers > 1:
        return round((n_papers - axis.mean_rank) / (n_papers - 1), 4)
    return None


def load_manifest(manifest_path: Path) -> list[ManifestEntry]:
    """Load labeled manuscript entries from a manifest JSON list or wrapper object."""
    raw = json.loads(manifest_path.read_text(encoding="utf-8"))
    if isinstance(raw, dict):
        for key in ("papers", "manuscripts", "items"):
            if isinstance(raw.get(key), list):
                raw = raw[key]
                break
    if not isinstance(raw, list) or not raw:
        raise ValueError("Manifest JSON must be a non-empty list or contain a 'papers' list.")

    entries: list[ManifestEntry] = []
    base_dir = manifest_path.resolve().parent
    for idx, item in enumerate(raw, start=1):
        if not isinstance(item, dict) or "path" not in item or "tier" not in item:
            raise ValueError(f"Manifest entry #{idx} must be an object with 'path' and 'tier'.")
        tier = str(item["tier"]).strip().lower()
        if tier not in TIERS:
            raise ValueError(f"Manifest entry #{idx} has invalid tier {tier!r}; expected one of {TIERS}.")
        raw_path = Path(str(item["path"]))
        resolved = raw_path if raw_path.is_absolute() else (base_dir / raw_path)
        if not resolved.exists() and raw_path.exists():
            resolved = raw_path.resolve()
        paper_id = str(item.get("id") or resolved.stem)
        title = str(item.get("title") or "")
        entries.append(ManifestEntry(paper_id=paper_id, path=resolved, tier=tier, title=title))  # type: ignore[arg-type]
    return entries


def extract_paper_metrics(entry: ManifestEntry, review: Stage1Review) -> dict[str, Any]:
    """Extract rubric, verdict, Plackett-Luce listwise, and pairwise diagnostics from a Stage1Review."""
    lw = review.listwise
    comp = review.comparison or review.stress_test_comparison
    verdict = review.stage1_verdict
    return {
        "id": entry.paper_id,
        "path": str(entry.path),
        "tier": entry.tier,
        "title": entry.title or review.candidate_title,
        "track": review.contribution_profile.primary_type.value,
        "stage1_verdict": str(verdict.tier) if verdict else None,
        "stage1_verdict_label": verdict.label_en if verdict else None,
        "stage1_verdict_label_zh": verdict.label_zh if verdict else None,
        "hypothesis_score": review.value_of_hypothesis.score,
        "feasibility_score": review.feasibility_of_conclusion.score,
        "hypothesis_pl_margin": lw.hypothesis.pl_margin if lw else None,
        "feasibility_pl_margin": lw.feasibility.pl_margin if lw else None,
        "hypothesis_rank_percentile": _rank_percentile(lw.hypothesis, lw.n_papers) if lw else None,
        "feasibility_rank_percentile": _rank_percentile(lw.feasibility, lw.n_papers) if lw else None,
        "hypothesis_kendall_tau": lw.hypothesis.mean_kendall_tau if lw else None,
        "feasibility_kendall_tau": lw.feasibility.mean_kendall_tau if lw else None,
        "pairwise_hypothesis_advantage": comp.hypothesis_stats.advantage_ratio if comp else None,
        "pairwise_feasibility_advantage": comp.feasibility_stats.advantage_ratio if comp else None,
        "swap_flip_rate": comp.swap_flip_rate if comp else None,
        "warnings": list(review.audit.warnings),
    }


def _verdict_counts(bucket: Sequence[dict[str, Any]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for rec in bucket:
        v = rec.get("stage1_verdict")
        if v:
            counts[str(v)] = counts.get(str(v), 0) + 1
    return counts


def summarize_results(records: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate per-tier means, verdict distribution, swap-flip rate, and exact pairwise-tier ROC-AUC metrics."""
    by_tier: dict[str, list[dict[str, Any]]] = {t: [] for t in TIERS}
    for rec in records:
        by_tier[rec["tier"]].append(rec)

    per_tier: dict[str, dict[str, Any]] = {}
    for tier in TIERS:
        bucket = by_tier[tier]
        per_tier[tier] = {
            "count": len(bucket),
            "verdict_counts": _verdict_counts(bucket),
            "mean_hypothesis_score": _mean([r["hypothesis_score"] for r in bucket]),
            "mean_feasibility_score": _mean([r["feasibility_score"] for r in bucket]),
            "mean_hypothesis_pl_margin": _mean([r["hypothesis_pl_margin"] for r in bucket]),
            "mean_feasibility_pl_margin": _mean([r["feasibility_pl_margin"] for r in bucket]),
            "mean_hypothesis_rank_percentile": _mean([r["hypothesis_rank_percentile"] for r in bucket]),
            "mean_feasibility_rank_percentile": _mean([r["feasibility_rank_percentile"] for r in bucket]),
            "mean_swap_flip_rate": _mean([r["swap_flip_rate"] for r in bucket]),
        }

    tier_pairs: tuple[tuple[str, Tier, Tier], ...] = (
        ("award_vs_regular", "award", "regular"),
        ("regular_vs_weak", "regular", "weak"),
        ("award_vs_weak", "award", "weak"),
    )
    roc_auc: dict[str, dict[str, float | None]] = {}
    for label, pos_tier, neg_tier in tier_pairs:
        roc_auc[label] = {
            metric: compute_roc_auc(
                [r[metric] for r in by_tier[pos_tier] if r.get(metric) is not None],
                [r[metric] for r in by_tier[neg_tier] if r.get(metric) is not None],
            )
            for metric in AUC_METRICS
        }

    return {
        "n_papers": len(records),
        "overall_swap_flip_rate": _mean([r["swap_flip_rate"] for r in records]),
        "per_tier": per_tier,
        "roc_auc": roc_auc,
    }


def _fmt(value: float | None, digits: int = 3) -> str:
    return f"{value:.{digits}f}" if value is not None else "n/a"


def format_summary_report(summary: dict[str, Any]) -> str:
    """Format a compact console report for per-tier statistics and ROC-AUC separation."""
    lines = [
        f"=== RSS Stage 1 Validation Benchmark (n={summary['n_papers']}) ===",
        f"Overall pairwise swap-flip rate: {_fmt(summary['overall_swap_flip_rate'])}",
        "",
        "Per-Tier Means:",
        f"{'Tier':<10} {'N':>3} {'Hyp[1-4]':>9} {'Feas[1-4]':>10} {'PL_Hyp':>9} {'PL_Feas':>9} {'Pct_Hyp':>9} {'Pct_Feas':>9} {'Flip':>7}",
    ]
    for tier in TIERS:
        t = summary["per_tier"][tier]
        vc = ", ".join(f"{k}:{v}" for k, v in sorted(t.get("verdict_counts", {}).items())) or "-"
        lines.append(
            f"{tier:<10} {t['count']:>3} "
            f"{_fmt(t['mean_hypothesis_score'], 2):>9} "
            f"{_fmt(t['mean_feasibility_score'], 2):>10} "
            f"{_fmt(t['mean_hypothesis_pl_margin']):>9} "
            f"{_fmt(t['mean_feasibility_pl_margin']):>9} "
            f"{_fmt(t['mean_hypothesis_rank_percentile']):>9} "
            f"{_fmt(t['mean_feasibility_rank_percentile']):>9} "
            f"{_fmt(t['mean_swap_flip_rate']):>7}  [{vc}]"
        )
    lines.extend(["", "Exact ROC-AUC Separation (Mann-Whitney U):"])
    lines.append(f"{'Metric':<32} {'award_vs_reg':>14} {'reg_vs_weak':>14} {'award_vs_weak':>14}")
    roc = summary["roc_auc"]
    for metric in AUC_METRICS:
        lines.append(
            f"{metric:<32} "
            f"{_fmt(roc['award_vs_regular'][metric]):>14} "
            f"{_fmt(roc['regular_vs_weak'][metric]):>14} "
            f"{_fmt(roc['award_vs_weak'][metric]):>14}"
        )
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="benchmark_rss_awards.py",
        description="Validate RSS-Stage1-Audit Stage 1 separation across award/regular/weak RSS tiers.",
    )
    parser.add_argument("manifest", type=Path, help="Manifest JSON of labeled manuscripts (tier: award|regular|weak)")
    parser.add_argument("--refs-dir", type=Path, default=None, help="Directory of reference peer PDFs/Markdowns")
    parser.add_argument("--k", type=int, default=10, help="Maximum same-track reference peers per candidate")
    parser.add_argument("--listwise-perms", type=int, default=3, help="Blind dual-axis listwise permutations")
    parser.add_argument("--pairwise-anchors", type=int, default=3, help="Dynamic Stage C pairwise anchors (0 = all)")
    parser.add_argument("--runs", type=int, default=3, help="Independent Advocate/Skeptic runs per candidate")
    parser.add_argument("--chair-runs", type=int, default=3, help="Independent Peer-Anchored Area Chair runs")
    parser.add_argument("--charter-runs", type=int, default=1, help="Stage 2 charter runs per candidate")
    parser.add_argument("--model", default="codex:gpt-6.3-astra:high", help="Primary provider:model[:effort]")
    parser.add_argument("--cache", type=Path, default=None, help="Local content-addressed response cache directory")
    parser.add_argument("--out", type=Path, default=None, help="Optional JSON output path for benchmark results")
    parser.add_argument("--workers", type=int, default=3, help="Parallel worker threads per audit")
    parser.add_argument("--allow-cross-track", action="store_true", help="Allow cross-track reference peers")
    parser.add_argument(
        "--views", nargs="+", choices=("extractive", "full"), default=["extractive"],
        help="Comparison evidence views passed to run_stage1_audit",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    entries = load_manifest(args.manifest)
    provider = create_provider(args.model)
    cache = ContentAddressedCache(args.cache) if args.cache else None

    records: list[dict[str, Any]] = []
    for idx, entry in enumerate(entries, start=1):
        print(f"[{idx}/{len(entries)}] Auditing {entry.paper_id} (tier={entry.tier})...", flush=True)
        review = run_stage1_audit(
            entry.path,
            provider,
            refs_dir=args.refs_dir,
            k=args.k,
            strict_same_track=not args.allow_cross_track,
            views=tuple(args.views),
            runs=args.runs,
            chair_runs=args.chair_runs,
            charter_runs=args.charter_runs,
            listwise_perms=args.listwise_perms,
            pairwise_anchors=args.pairwise_anchors,
            workers=args.workers,
            cache=cache,
        )
        rec = extract_paper_metrics(entry, review)
        records.append(rec)
        print(
            f"    -> track={rec['track']} | Hyp={rec['hypothesis_score']}/4 Feas={rec['feasibility_score']}/4 "
            f"| PL_Hyp={_fmt(rec['hypothesis_pl_margin'])} | Verdict={rec['stage1_verdict']}",
            flush=True,
        )
        del review
        gc.collect()

    summary = summarize_results(records)
    print("\n" + format_summary_report(summary))

    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "manifest": str(args.manifest),
            "refs_dir": str(args.refs_dir) if args.refs_dir else None,
            "model": args.model,
            "k": args.k,
            "listwise_perms": args.listwise_perms,
            "summary": summary,
            "papers": records,
        }
        args.out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\nSaved benchmark results to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
