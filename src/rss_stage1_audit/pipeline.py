"""Orchestrate blinded reviews, cohort selection and a traceable Stage 1 receipt."""

from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .cohorts.matching import CohortSelection, select_and_audit_cohort
from .cohorts.taxonomy import classify_contribution
from .comparison.listwise import run_dual_axis_listwise, select_stage_c_anchors
from .comparison.pairwise import run_bidirectional_pairwise
from .evidence.blind import blind_document
from .evidence.extract import build_evidence_pack
from .ingestion.pdf import (
    check_stage1_page_budget, extract_retrieval_title, load_document,
    run_deterministic_arithmetic_checks, strip_peer_backmatter, truncate_to_stage1_content_pages,
)
from .ingestion.render import render_pdf_pages
from .ingestion.rss_fetch import fetch_rss_peers, load_cached_rss_titles
from .protocol import ExecutionMode
from .providers import BaseProvider
from .providers.cache import ContentAddressedCache
from .review._requests import ReviewClient
from .review.roles import (
    run_advocate_review, run_area_chair_review, run_charter_planner, run_skeptic_review,
    select_best_charter, synthesize_panel_reviews,
)
from .review.verdict import compute_stage1_verdict
from .schema import (
    ContributionType, HypothesisCard, ListwiseSummary, ProtocolAudit, RoleReview, Stage1Review, View,
)


def run_stage1_audit(
    draft_path: str | Path, provider: BaseProvider, *, refs_dir: str | Path | None = None,
    k: int = 10, strict_same_track: bool = True, track_override: ContributionType | None = None,
    views: tuple[View, ...] = ("extractive",),
    advocate_provider: BaseProvider | None = None, skeptic_provider: BaseProvider | None = None,
    chair_provider: BaseProvider | None = None, charter_provider: BaseProvider | None = None,
    pairwise_provider: BaseProvider | None = None, listwise_provider: BaseProvider | None = None,
    panel_providers: Sequence[BaseProvider] = (), runs: int = 1, chair_runs: int = 1,
    charter_runs: int = 1, listwise_perms: int = 0, pairwise_anchors: int = 0,
    peer_max_pages: int = 0, vision_cohort: bool = False,
    auto_fetch_rss: Sequence[int] = (), rss_cache_dir: str | Path | None = None,
    send_images: bool = False, max_image_pages: int = 6,
    workers: int = 4, cache: ContentAddressedCache | None = None, constraints_note: str = "",
) -> Stage1Review:
    if views not in (("extractive",), ("full",), ("extractive", "full")):
        raise ValueError("Use extractive, full or extractive full")
    if (
        k < 0 or workers < 1 or runs < 1 or chair_runs < 1 or charter_runs < 1
        or listwise_perms < 0 or pairwise_anchors < 0 or peer_max_pages < 0
    ):
        raise ValueError(
            "k/listwise_perms/pairwise_anchors/peer_max_pages must be nonnegative "
            "and workers/runs/chair_runs/charter_runs positive"
        )
    override_track = ContributionType(track_override) if track_override is not None else None
    source = load_document(draft_path)
    doc = blind_document(source)
    if not doc.extraction_valid or not doc.blinding_passed:
        raise ValueError("Candidate failed local checks. " + " / ".join(doc.audit_findings))
    retrieval_title = extract_retrieval_title(source.raw_text, doc.title)
    profile = classify_contribution(retrieval_title, doc.blind_text)
    auto_primary = profile.primary_type
    if override_track is not None:
        secondary = list(dict.fromkeys(
            t for t in (auto_primary, *profile.secondary_types)
            if t not in (override_track, ContributionType.UNKNOWN)
        ))
        profile = profile.model_copy(
            update={"primary_type": override_track, "secondary_types": secondary}
        )
    checks = run_deterministic_arithmetic_checks(doc.blind_text)
    packs = {view: build_evidence_pack(doc, view) for view in views}
    # Single-paper reviews always inspect the complete blinded Stage 1 draft; extractive aligns pairwise duels.
    role_pack = packs.get("full") or build_evidence_pack(doc, "full")
    warnings: list[str] = []
    notes = [
        "Author-side diagnostic only. No uncalibrated acceptance probability is computed.",
        f"Role evidence: {role_pack.view}, {role_pack.kept_char_count}/{role_pack.raw_char_count} characters.",
        *doc.audit_findings,
    ]
    if override_track is not None:
        notes.append(
            f"Track override applied: {override_track.value} (auto-detected: {auto_primary.value})."
        )
    if "extractive" in packs:
        ext = packs["extractive"]
        notes.append(f"Pairwise extractive pack: {ext.kept_char_count}/{ext.raw_char_count} characters "
                     f"({len(ext.snippets)} snippets).")

    image_paths: list[Path] = []
    if send_images:
        img_dir = (cache.cache_dir / "rendered_pages") if cache else (Path(source.source_path).parent / ".rss_stage1_audit_pages")
        image_paths = render_pdf_pages(source.source_path, img_dir, max_pages=max_image_pages)
        notes.append(f"Multimodal PDF page images rendered: {len(image_paths)}.")

    peer_paths: list[Path] = []
    manifest_titles: dict[Path, str] = {}
    if refs_dir is not None:
        peer_paths.extend(
            p for p in sorted(Path(refs_dir).iterdir())
            if p.is_file() and p.suffix.lower() in {".pdf", ".md"}
        )
    if auto_fetch_rss:
        rss_dir = Path(rss_cache_dir) if rss_cache_dir else (
            (cache.cache_dir / "rss_peers") if cache else Path(".rss_stage1_audit_rss_cache")
        )
        fetched = fetch_rss_peers(
            retrieval_title, doc.blind_text, profile, years=tuple(auto_fetch_rss),
            cache_dir=rss_dir, k=k, strict_same_track=strict_same_track, workers=max(workers, 4),
        )
        manifest_titles = load_cached_rss_titles(rss_dir, auto_fetch_rss)
        notes.append(f"Auto-fetched RSS {list(auto_fetch_rss)} candidate PDFs: {len(fetched)} in {rss_dir}.")
        peer_paths.extend(fetched)

    source_paths_by_id: dict[str, Path] = {doc.doc_id: Path(source.source_path)}
    cohort: CohortSelection | None = None
    if refs_dir is not None or auto_fetch_rss:
        seen_paths: set[Path] = {Path(source.source_path).resolve()}
        peers = []
        for path in peer_paths:
            resolved = path.resolve()
            if resolved in seen_paths:
                continue
            seen_paths.add(resolved)
            loaded_peer = load_document(path, doc_id=path.name, title=manifest_titles.get(resolved))
            if peer_max_pages > 0:
                loaded_peer = truncate_to_stage1_content_pages(
                    loaded_peer, max_content_pages=peer_max_pages,
                )
            else:
                loaded_peer = strip_peer_backmatter(loaded_peer)
            peer = blind_document(loaded_peer)
            if peer.extraction_valid and not peer.blinding_passed:
                warnings.append(f"Excluded {path.name} after failed blinding.")
                continue
            source_paths_by_id[peer.doc_id] = Path(loaded_peer.source_path)
            peers.append(peer)
        cohort = select_and_audit_cohort(
            doc, profile, peers, k=k, strict_same_track=strict_same_track,
            candidate_retrieval_title=retrieval_title,
        )
        notes.append(f"Cohort: {cohort.audit.k_peers} selected, {len(cohort.adjacent_peers)} adjacent, "
                     f"{len(cohort.excluded)} excluded. Tier: {cohort.audit.cohort_tier}.")
        if peer_max_pages > 0:
            notes.append(
                f"Peer Stage 1 normalization: strict leading {peer_max_pages}-page cap "
                "(deterministic, zero LLM rewriting)."
            )
        else:
            notes.append(
                "Peer Stage 1 symmetry: backmatter stripped + fixed semantic-slot extractive parity "
                "(zero LLM rewriting; full-paper Experiments preserved)."
            )
            notes.append(
                "Feasibility reference note: against completed archival papers, Feasibility ranks reflect "
                "current-stage vs. finished-paper gap; add Stage 1 or 4-6p workshop drafts for same-stage calibration."
            )
        if not strict_same_track:
            warnings.append("Cross-track selection enabled.")
        if not cohort.selected_peers:
            warnings.append("No eligible peers. No comparison was performed.")
        if (
            cohort.selected_peers
            and cohort.audit.mean_similarity is not None
            and cohort.audit.mean_similarity < 0.12
        ):
            warnings.append(
                f"Low peer topical similarity (mean={cohort.audit.mean_similarity:.3f}). "
                "Consider --auto-fetch-rss 2025 2026 and/or --allow-cross-track, "
                "or supply domain-specific --refs-dir PDFs."
            )
        if (
            strict_same_track
            and k > 0
            and 0 < cohort.audit.k_peers < min(k, 6)
            and cohort.adjacent_peers
        ):
            warnings.append(
                f"Only {cohort.audit.k_peers}/{k} strict same-track peers matched "
                f"({len(cohort.adjacent_peers)} adjacent cross-track peers excluded). "
                "Consider --allow-cross-track or --auto-fetch-rss 2025 2026."
            )

    clients: list[ReviewClient] = []

    def track(p: BaseProvider | None) -> ReviewClient:
        rc = ReviewClient(p or provider, cache)
        clients.append(rc)
        return rc

    if panel_providers:
        adv_jobs = [(track(p), r) for p in panel_providers for r in range(1, runs + 1)]
        sk_jobs = [(track(p), r) for p in panel_providers for r in range(1, runs + 1)]
        panel_models = [p.model for p in panel_providers]
    else:
        adv_base = advocate_provider or provider
        sk_base = skeptic_provider or provider
        adv_jobs = [(track(adv_base), r) for r in range(1, runs + 1)]
        sk_jobs = [(track(sk_base), r) for r in range(1, runs + 1)]
        panel_models = list(dict.fromkeys([adv_base.model, sk_base.model]))

    if len(adv_jobs) == 1 and len(sk_jobs) == 1:
        card, pro = run_advocate_review(doc, role_pack, adv_jobs[0][0], image_paths=image_paths, run_index=1)
        con = run_skeptic_review(doc, role_pack, checks, sk_jobs[0][0], image_paths=image_paths, run_index=1)
        cards, advocates, skeptics = [card], [pro], [con]
    else:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            adv_futs = [
                pool.submit(run_advocate_review, doc, role_pack, rc, image_paths=image_paths, run_index=r)
                for rc, r in adv_jobs
            ]
            sk_futs = [
                pool.submit(run_skeptic_review, doc, role_pack, checks, rc, image_paths=image_paths, run_index=r)
                for rc, r in sk_jobs
            ]
            adv_results = [f.result() for f in adv_futs]
            skeptics = [f.result() for f in sk_futs]
        cards = [c for c, _ in adv_results]
        advocates = [r for _, r in adv_results]

    # Stage B (Plackett-Luce listwise) and Stage C (bidirectional pairwise) run BEFORE Area Chair
    # so Area Chair receives objective peer-anchored cohort evidence alongside Advocate/Skeptic.
    comparisons = {}
    listwise_summary: ListwiseSummary | None = None
    cohort_evidence: dict[str, object] | None = None
    if cohort and cohort.selected_peers:
        primary_view = views[0]
        cohort_sources: dict[str, Path] | None = None
        cohort_sheet_dir: Path | None = None
        cohort_max_pages = peer_max_pages or 5
        cohort_page_selection = "leading" if peer_max_pages > 0 else "representative"
        if vision_cohort:
            cohort_sources = source_paths_by_id
            cohort_sheet_dir = (
                (cache.cache_dir / "blind_contact_sheets")
                if cache
                else (Path(source.source_path).parent / ".rss_stage1_audit_cohort_sheets")
            )
            notes.append(
                f"Multimodal blind cohort vision enabled ({cohort_page_selection} <={cohort_max_pages}-page "
                "redacted contact sheets; headers and page numbers masked)."
            )
        peer_packs_by_view = {
            view: [
                (build_evidence_pack(peer.doc, view), peer.doc.title, peer.profile.primary_type.value)
                for peer in cohort.selected_peers
            ]
            for view in views
        }
        anchor_ids: list[str] = []
        if listwise_perms > 0:
            ranker = track(listwise_provider or pairwise_provider)
            listwise_summary = run_dual_axis_listwise(
                packs[primary_view], peer_packs_by_view[primary_view], ranker,
                cohort_tier=cohort.audit.cohort_tier, permutations=listwise_perms, workers=workers,
                paper_sources=cohort_sources, vision_sheet_dir=cohort_sheet_dir,
                max_content_pages=cohort_max_pages, page_selection=cohort_page_selection,
            )
            if pairwise_anchors > 0 and len(cohort.selected_peers) > pairwise_anchors:
                anchor_ids = select_stage_c_anchors(listwise_summary, doc.doc_id, n_anchors=pairwise_anchors)
                notes.append(f"Stage C dynamic anchors ({len(anchor_ids)}/{len(cohort.selected_peers)}): "
                             + ", ".join(anchor_ids))

        judge = track(pairwise_provider)
        anchor_set = set(anchor_ids)
        for view, pack in packs.items():
            duel_peers = (
                [p for p in peer_packs_by_view[view] if p[0].paper_id in anchor_set]
                if anchor_set else peer_packs_by_view[view]
            )
            comparisons[view] = run_bidirectional_pairwise(
                pack, duel_peers, judge, cohort_tier=cohort.audit.cohort_tier,
                workers=workers, selected_anchors=anchor_ids,
                paper_sources=cohort_sources, vision_sheet_dir=cohort_sheet_dir,
                max_content_pages=cohort_max_pages, page_selection=cohort_page_selection,
            )

        cohort_evidence = {
            "cohort_tier": cohort.audit.cohort_tier,
            "k_selected_same_track_peers": cohort.audit.k_peers,
            "mean_tfidf_similarity": (
                round(cohort.audit.mean_similarity, 4) if cohort.audit.mean_similarity is not None else None
            ),
        }
        if listwise_summary is not None:
            cohort_evidence["stage_b_listwise_plackett_luce"] = {
                "n_papers": listwise_summary.n_papers,
                "value_of_hypothesis": {
                    "mean_rank": listwise_summary.hypothesis.mean_rank,
                    "rank_percentile": listwise_summary.hypothesis.rank_percentile,
                    "pl_margin": listwise_summary.hypothesis.pl_margin,
                    "pl_margin_ci90": listwise_summary.hypothesis.pl_margin_ci90,
                    "candidate_ranks": listwise_summary.hypothesis.candidate_ranks,
                    "mean_kendall_tau": listwise_summary.hypothesis.mean_kendall_tau,
                },
                "feasibility_of_conclusion": {
                    "mean_rank": listwise_summary.feasibility.mean_rank,
                    "rank_percentile": listwise_summary.feasibility.rank_percentile,
                    "pl_margin": listwise_summary.feasibility.pl_margin,
                    "pl_margin_ci90": listwise_summary.feasibility.pl_margin_ci90,
                    "candidate_ranks": listwise_summary.feasibility.candidate_ranks,
                    "mean_kendall_tau": listwise_summary.feasibility.mean_kendall_tau,
                },
            }
        primary_cmp = comparisons.get(primary_view)
        if primary_cmp is not None:
            cohort_evidence["stage_c_bidirectional_pairwise"] = {
                "k_duels": primary_cmp.k_peers,
                "selected_anchors_count": len(primary_cmp.selected_anchors),
                "swap_flip_rate": primary_cmp.swap_flip_rate,
                "value_of_hypothesis": primary_cmp.hypothesis_stats.model_dump(),
                "feasibility_of_conclusion": primary_cmp.feasibility_stats.model_dump(),
            }

    chair_jobs = [(track(chair_provider), r) for r in range(1, chair_runs + 1)]
    if len(chair_jobs) == 1:
        chairs = [run_area_chair_review(
            doc, role_pack, advocates, skeptics, checks, chair_jobs[0][0],
            cohort_evidence=cohort_evidence, image_paths=image_paths, run_index=1,
        )]
    else:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            chairs = [
                f.result() for f in [
                    pool.submit(
                        run_area_chair_review, doc, role_pack, advocates, skeptics, checks, rc,
                        cohort_evidence=cohort_evidence, image_paths=image_paths, run_index=r,
                    ) for rc, r in chair_jobs
                ]
            ]

    if any(c.value_of_hypothesis.status == "INVALID" or c.feasibility_of_conclusion.status == "INVALID"
           for c in chairs):
        warnings.append("Area Chair returned an invalid axis after retry; conservative fallback applied.")

    value, feasibility, panel_summary, differences, risks = synthesize_panel_reviews(
        advocates, skeptics, chairs, runs_per_model=runs, panel_models=panel_models,
    )
    # Pick the strongest valid HypothesisCard from the Advocate panel.
    card: HypothesisCard = max(
        zip(cards, advocates, strict=True),
        key=lambda item: (
            item[0].core_hypothesis != "Unavailable due to invalid advocate response.",
            item[1].value_of_hypothesis.score or 0,
        ),
    )[0]

    charter_jobs = [(track(charter_provider), r) for r in range(1, charter_runs + 1)]
    if len(charter_jobs) == 1:
        charter = run_charter_planner(
            doc, role_pack, card, risks, charter_jobs[0][0],
            constraints_note=constraints_note, image_paths=image_paths, run_index=1,
        )
    else:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            charter_candidates = [
                f.result() for f in [
                    pool.submit(
                        run_charter_planner, doc, role_pack, card, risks, rc,
                        constraints_note=constraints_note, image_paths=image_paths, run_index=r,
                    ) for rc, r in charter_jobs
                ]
            ]
        valid_charters = sum(bool(c) for c in charter_candidates)
        notes.append(f"Charter candidates synthesized: {valid_charters}/{len(charter_candidates)} valid; selected best risk coverage.")
        charter = select_best_charter(charter_candidates, risks)
    if not charter:
        warnings.append("Invalid extension charter after retry. No plan available.")

    calls = [call for rc in clients for call in rc.calls]
    delivered: dict[str, bool] = {}
    modes = set()
    for response, cached in calls:
        delivered[response.model] = delivered.get(response.model, False) or response.images_delivered
        if not cached:
            modes.add(response.execution_mode)
    mode = ExecutionMode.REPLAY
    if modes:
        mode = ExecutionMode.REMOTE_NO_TOOLS if ExecutionMode.REMOTE_NO_TOOLS in modes else min(modes)
    notes.append(f"Cache hits: {sum(cached for _, cached in calls)}/{len(calls)}. "
                 f"Live execution modes: {', '.join(sorted(modes)) or 'none'}.")
    audit = ProtocolAudit(
        execution_mode=mode, blinding_passed=doc.blinding_passed, extraction_valid=doc.extraction_valid,
        candidate_page_count=source.page_count, page_budget_warning=check_stage1_page_budget(source),
        cohort_audited=cohort is not None,
        cohort_mean_similarity=cohort.audit.mean_similarity if cohort else None,
        models_used=list(delivered), images_delivered_by_model=delivered,
        warnings=warnings, notes=notes,
    )
    role_reviews: list[RoleReview] = [*advocates, *skeptics, *chairs]
    verdict = compute_stage1_verdict(
        value, feasibility, listwise=listwise_summary,
        comparison=comparisons.get(views[0]), scientific_risks=risks,
    )
    return Stage1Review(
        candidate_id=doc.doc_id, candidate_title=doc.title, contribution_profile=profile,
        hypothesis_card=card, stage1_verdict=verdict,
        value_of_hypothesis=value, feasibility_of_conclusion=feasibility,
        role_reviews=role_reviews, panel_summary=panel_summary, model_disagreements=differences,
        scientific_risks=risks, deterministic_checks=checks, extension_charter=charter, audit=audit,
        comparison=comparisons.get("extractive"), stress_test_comparison=comparisons.get("full"),
        listwise=listwise_summary,
    )
