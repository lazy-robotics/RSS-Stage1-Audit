"""Command line entry points for local inspection, acquisition, audit and replay."""

import argparse
import json
import subprocess
from pathlib import Path

from .cohorts.taxonomy import classify_contribution
from .evidence.blind import blind_document
from .evidence.extract import build_evidence_pack
from .ingestion.pdf import (
    check_stage1_page_budget, extract_retrieval_title, load_document,
    run_deterministic_arithmetic_checks,
)
from .ingestion.program_index import fetch_program_index, save_manifest
from .ingestion.rss_fetch import fetch_rss_peers
from .pipeline import run_stage1_audit
from .providers import BaseProvider, create_provider
from .providers.cache import ContentAddressedCache
from .reporting.markdown import render_markdown
from .schema import ContributionProfile, ContributionType, Stage1Review

_TRACK_CHOICES = (
    "auto",
    "learned_policy",
    "hardware_mechanism",
    "sensor_design",
    "control_theory",
    "perception_estimation",
    "planning_motion",
    "system_integration",
)


def _resolve_track(track: str) -> ContributionType | None:
    return None if track == "auto" else ContributionType(track)


def _apply_track_override(
    profile: ContributionProfile, track_override: ContributionType | None
) -> ContributionProfile:
    if track_override is None:
        return profile
    secondary = list(dict.fromkeys(
        t for t in (profile.primary_type, *profile.secondary_types)
        if t not in (track_override, ContributionType.UNKNOWN)
    ))
    return profile.model_copy(update={"primary_type": track_override, "secondary_types": secondary})


def _inspect(path: Path, as_json: bool, track_override: ContributionType | None = None) -> None:
    source = load_document(path)
    doc = blind_document(source)
    pack = build_evidence_pack(doc)
    retrieval_title = extract_retrieval_title(source.raw_text, doc.title)
    profile = _apply_track_override(classify_contribution(retrieval_title, doc.blind_text), track_override)
    report = {
        "candidate_id": doc.doc_id,
        "extraction_status": source.extraction_status,
        "extraction_valid": doc.extraction_valid,
        "extraction_error": source.extraction_error,
        "page_count": source.page_count,
        "page_budget_warning": check_stage1_page_budget(source),
        "blinding_passed": doc.blinding_passed,
        "audit_findings": doc.audit_findings,
        "contribution_profile": profile.model_dump(),
        "extractive_evidence": {
            "snippets": len(pack.snippets), "kept_char_count": pack.kept_char_count,
            "raw_char_count": pack.raw_char_count, "compression_ratio": pack.compression_ratio,
            "missing_categories": pack.missing_categories,
        },
        "deterministic_checks": run_deterministic_arithmetic_checks(doc.blind_text),
    }
    if as_json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        for key, value in report.items():
            print(f"{key.replace('_', ' ').capitalize()}: {json.dumps(value, ensure_ascii=False)}")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="rss-stage1-audit", description="RSS 2027 Stage 1 author diagnostics")
    commands = parser.add_subparsers(dest="command", required=True)
    inspect = commands.add_parser("inspect", help="Check extraction, blinding and evidence locally")
    inspect.add_argument("draft", type=Path)
    inspect.add_argument("--json", action="store_true")
    index = commands.add_parser("index", help="Fetch and pin the annual RSS program directory")
    index.add_argument("--year", type=int, choices=(2025, 2026), required=True)
    index.add_argument("--out", type=Path, required=True)
    fetch = commands.add_parser("fetch-rss", help="Auto-prefilter and cache same-track RSS PDFs for a draft")
    fetch.add_argument("draft", type=Path)
    fetch.add_argument("--years", nargs="+", type=int, choices=(2025, 2026), default=[2025, 2026])
    fetch.add_argument("--k", type=int, default=10)
    fetch.add_argument("--allow-cross-track", action="store_true")
    fetch.add_argument("--workers", type=int, default=6)
    fetch.add_argument("--out", type=Path, required=True, help="Cache directory for manifests and PDFs")
    audit = commands.add_parser("audit", aliases=["run"], help="Run role reviews and optional comparisons")
    audit.add_argument("draft", type=Path)
    audit.add_argument("--refs-dir", type=Path, help="Directory of PDF or Markdown peers")
    audit.add_argument("--auto-fetch-rss", nargs="+", type=int, choices=(2025, 2026),
                       help="Auto-fetch same-track RSS proceedings PDFs for the specified years")
    audit.add_argument("--rss-cache-dir", type=Path, help="Cache directory for auto-fetched RSS PDFs")
    audit.add_argument("--k", type=int, default=10)
    audit.add_argument("--allow-cross-track", action="store_true")
    audit.add_argument("--views", nargs="+", choices=("extractive", "full"), default=["extractive"])
    audit.add_argument(
        "--model", default="codex:gpt-6.3-astra:high",
        help="Primary provider spec (codex:..., claude:sonnet, gemini:gemini-2.5-pro, openai:..., ollama:...)",
    )
    audit.add_argument(
        "--panel-models", nargs="+",
        help="Heterogeneous provider specs for multi-model panel (codex:..., claude:sonnet, gemini:gemini-2.5-pro, openai:..., ollama:...)",
    )
    audit.add_argument("--runs", type=int, default=3, help="Independent Advocate/Skeptic samples per model (default 3)")
    audit.add_argument("--chair-runs", type=int, default=3, help="Independent Area Chair samples (default 3)")
    audit.add_argument("--charter-runs", type=int, default=3, help="Independent Charter Planner samples (default 3)")
    audit.add_argument("--listwise-perms", type=int, default=3,
                       help="Dual-axis listwise ranking permutations when peers exist (0 disables)")
    audit.add_argument("--pairwise-anchors", type=int, default=0,
                       help="Stage C Plackett-Luce anchor count (0 compares all selected peers; e.g. 3 for fast k=10)")
    for role in ("advocate", "skeptic", "chair", "charter", "pairwise", "listwise"):
        audit.add_argument(f"--{role}-model", help=f"Override the {role} provider")
    audit.add_argument("--vision", action="store_true",
                       help="Render PDF pages via pypdfium2 and pass images to role reviewers")
    audit.add_argument("--max-image-pages", type=int, default=6)
    audit.add_argument("--peer-max-pages", type=int, default=0,
                       help="Optional hard cap on leading peer PDF pages (0 = default: strip backmatter only, preserve full-paper Experiments + representative 5-page contact sheets)")
    audit.add_argument("--vision-cohort", action="store_true",
                       help="Attach blinded symmetric <=5-key-page visual contact sheets (Teaser + Method + Experiments, headers & page numbers redacted) to Stage B & Stage C")
    audit.add_argument("--workers", type=int, default=4)
    audit.add_argument("--cache", type=Path, help="Opt-in local response cache directory")
    audit.add_argument("--constraints", default="", help="Resource limits for the charter")
    replay = commands.add_parser("replay", help="Render a saved review offline")
    replay.add_argument("review", type=Path)
    for command in (inspect, fetch, audit):
        command.add_argument(
            "--track", choices=_TRACK_CHOICES, default="auto",
            help="Override automatic contribution track classification (default: auto)",
        )
    for command in (audit, replay):
        command.add_argument("--lang", choices=("zh", "en"), default="zh")
        command.add_argument("--out", type=Path, help="Output file prefix or existing directory")
    return parser


def _output(args: argparse.Namespace, source: Path) -> Path:
    default = source.stem + (".review" if args.command in ("audit", "run") else "")
    if args.out is None:
        return source.with_name(default)
    if args.out.is_dir():
        return args.out / default
    return args.out.with_suffix("") if args.out.suffix.lower() in {".json", ".pdf", ".md"} else args.out


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "inspect":
            _inspect(args.draft, args.json, track_override=_resolve_track(args.track))
            return 0
        if args.command == "index":
            papers = fetch_program_index(args.year)
            digest = save_manifest(papers, args.year, args.out)
            print(f"{len(papers)} papers · SHA-256 {digest}")
            return 0
        if args.command == "fetch-rss":
            source = load_document(args.draft)
            doc = blind_document(source)
            if not doc.extraction_valid:
                raise ValueError("Candidate failed extraction. " + " / ".join(doc.audit_findings))
            retrieval_title = extract_retrieval_title(source.raw_text, doc.title)
            profile = _apply_track_override(
                classify_contribution(retrieval_title, doc.blind_text),
                _resolve_track(args.track),
            )
            pdfs = fetch_rss_peers(
                retrieval_title, doc.blind_text, profile, years=tuple(args.years), cache_dir=args.out,
                k=args.k, strict_same_track=not args.allow_cross_track, workers=args.workers,
            )
            print(f"Track: {profile.primary_type} · Cached {len(pdfs)} RSS PDFs in {args.out}")
            return 0

        from .reporting.pdf import render_pdf

        auditing = args.command in ("audit", "run")
        source = args.draft if auditing else args.review
        prefix = _output(args, source)
        markdown, pdf = Path(f"{prefix}.md"), Path(f"{prefix}.pdf")
        if source.resolve() in (markdown.resolve(), pdf.resolve()):
            raise ValueError("Choose an output prefix that preserves the input manuscript")
        if auditing:
            def override(spec: str | None) -> BaseProvider | None:
                return create_provider(spec) if spec else None

            review = run_stage1_audit(
                source, create_provider(args.model), refs_dir=args.refs_dir, k=args.k,
                views=tuple(args.views), strict_same_track=not args.allow_cross_track,
                track_override=_resolve_track(args.track),
                advocate_provider=override(args.advocate_model), skeptic_provider=override(args.skeptic_model),
                chair_provider=override(args.chair_model), charter_provider=override(args.charter_model),
                pairwise_provider=override(args.pairwise_model), listwise_provider=override(args.listwise_model),
                panel_providers=[create_provider(spec) for spec in (args.panel_models or ())],
                runs=args.runs, chair_runs=args.chair_runs, charter_runs=args.charter_runs,
                listwise_perms=args.listwise_perms, pairwise_anchors=args.pairwise_anchors,
                peer_max_pages=args.peer_max_pages, vision_cohort=args.vision_cohort,
                auto_fetch_rss=tuple(args.auto_fetch_rss or ()),
                rss_cache_dir=args.rss_cache_dir,
                send_images=args.vision, max_image_pages=args.max_image_pages,
                workers=args.workers, cache=ContentAddressedCache(args.cache) if args.cache else None,
                constraints_note=args.constraints,
            )
            prefix.parent.mkdir(parents=True, exist_ok=True)
            Path(f"{prefix}.json").write_text(review.model_dump_json(indent=2), encoding="utf-8")
        else:
            review = Stage1Review.model_validate_json(source.read_bytes())
            prefix.parent.mkdir(parents=True, exist_ok=True)
        markdown.write_text(render_markdown(review, args.lang), encoding="utf-8")
        render_pdf(review, pdf, args.lang)
        print(f"Written {prefix}.{'{json,md,pdf}' if auditing else '{md,pdf}'}")
        return 0
    except (ValueError, OSError, RuntimeError, subprocess.SubprocessError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    raise SystemExit(main())
