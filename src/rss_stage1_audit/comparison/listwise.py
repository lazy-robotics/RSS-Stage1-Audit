"""Dual-axis multi-permutation blind listwise ranking for RSS 2027 Stage 1 cohorts."""

import math
import random
import secrets
import threading
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from itertools import combinations
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from ..ingestion.render import render_blind_contact_sheet
from ..providers import BaseProvider
from ..providers.cache import ContentAddressedCache
from ..review._requests import RULES, ReviewClient, client, evidence
from ..schema import CohortTier, EvidencePack, ListwiseAxisSummary, ListwiseSummary
from .pairwise import PeerPack

AxisKey = Literal["value_of_hypothesis", "feasibility_of_conclusion"]

_SYMMETRY_GUARD = (
    "Stage-1-vs-Full-Paper Symmetry Guard: All papers in the blind cohort are symmetrically "
    "presented with backmatter stripped and fixed semantic-slot extractive budgets (zero LLM "
    "rewriting), without amputating main-body experiments. Judge hypothesis value, "
    "physical/mathematical soundness, causal identifiability, and 7-week tractability rather "
    "than camera-ready polish or finished multi-robot deployment volume."
)

_AXIS_FOCUS: dict[AxisKey, str] = {
    "value_of_hypothesis": (
        "Rank ONLY by Value of Hypothesis (scientific significance, conceptual originality, "
        "physical/mathematical soundness, and potential for broad robotics community impact if "
        "confirmed or decisively falsified). "
        f"{_SYMMETRY_GUARD}"
    ),
    "feasibility_of_conclusion": (
        "Rank ONLY by Feasibility of Conclusion within a ~7-week Stage 2 window (physical/"
        "mathematical soundness, causal identifiability, preliminary signal, and decisive "
        "testability/falsifiability without blocking flaws). "
        f"{_SYMMETRY_GUARD}"
    ),
}


class _RankingVote(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", str_strip_whitespace=True)
    ranking: list[str] = Field(min_length=2)
    rationale: str = Field(min_length=1)


def _kendall_tau(order_a: list[str], order_b: list[str]) -> float:
    pos_b = {item: idx for idx, item in enumerate(order_b)}
    n = len(order_a)
    if n < 2:
        return 1.0
    concordant = discordant = 0
    for i in range(n):
        bi = pos_b[order_a[i]]
        for j in range(i + 1, n):
            if bi < pos_b[order_a[j]]:
                concordant += 1
            else:
                discordant += 1
    total = n * (n - 1) / 2
    return (concordant - discordant) / total


def fit_plackett_luce(
    rankings: Sequence[Sequence[int]],
    n_items: int,
    *,
    max_iter: int = 200,
    tol: float = 1e-7,
    prior_strength: float = 0.05,
) -> list[float]:
    """Fit zero-centered Plackett-Luce log-strengths via Hunter's MM with a mild Gamma prior."""
    if n_items <= 0:
        return []
    if n_items == 1 or not rankings:
        return [0.0] * n_items
    if prior_strength < 0.0:
        raise ValueError("prior_strength must be >= 0")

    valid_rankings = [r for r in rankings if len(r) >= 2]
    if not valid_rankings:
        return [0.0] * n_items

    wins = [float(prior_strength)] * n_items
    for ranking in valid_rankings:
        for item in ranking[:-1]:
            wins[item] += 1.0

    gamma = [1.0] * n_items
    denom_init = float(prior_strength) * 2.0
    eps = 1e-12

    for _ in range(max_iter):
        denom = [denom_init] * n_items
        for ranking in valid_rankings:
            length = len(ranking)
            suffix_sums = [0.0] * length
            running = 0.0
            for k in range(length - 1, -1, -1):
                running += gamma[ranking[k]]
                suffix_sums[k] = running
            inv_prefix = 0.0
            for j in range(length):
                if j < length - 1:
                    inv_prefix += 1.0 / max(suffix_sums[j], eps)
                denom[ranking[j]] += inv_prefix

        new_gamma = [
            wins[i] / denom[i] if denom[i] > eps else 1.0
            for i in range(n_items)
        ]
        mean_g = sum(new_gamma) / n_items
        if mean_g > eps:
            new_gamma = [g / mean_g for g in new_gamma]

        max_diff = max(
            abs(math.log(max(new_gamma[i], eps)) - math.log(max(gamma[i], eps)))
            for i in range(n_items)
        )
        gamma = new_gamma
        if max_diff < tol:
            break

    logs = [math.log(max(g, eps)) for g in gamma]
    mean_log = sum(logs) / n_items
    return [float(x - mean_log) for x in logs]


def _percentile(sorted_vals: Sequence[float], q: float) -> float:
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return float(sorted_vals[0])
    pos = (len(sorted_vals) - 1) * q
    lo = int(math.floor(pos))
    hi = min(lo + 1, len(sorted_vals) - 1)
    frac = pos - lo
    return float(sorted_vals[lo] + frac * (sorted_vals[hi] - sorted_vals[lo]))


def _pl_margin(theta: Sequence[float]) -> float:
    if len(theta) <= 1:
        return 0.0
    return float(theta[0] - (sum(theta[1:]) / (len(theta) - 1)))


def _summarize_axis(
    axis: AxisKey, candidate_id: str, paper_ids: list[str], permutations: int,
    valid_orders: list[list[str]],
) -> ListwiseAxisSummary:
    if not valid_orders:
        return ListwiseAxisSummary(
            axis=axis, permutations=permutations, valid_permutations=0,
        )
    ordered_ids = [candidate_id, *(pid for pid in paper_ids if pid != candidate_id)]
    n = len(ordered_ids)
    cand_ranks = [order.index(candidate_id) + 1 for order in valid_orders]
    mean_rank = sum(cand_ranks) / len(cand_ranks)
    variance = sum((r - mean_rank) ** 2 for r in cand_ranks) / len(cand_ranks)
    rank_std = math.sqrt(variance)
    rank_percentile = round(max(0.0, min(1.0, 1.0 - (mean_rank - 1.0) / max(n - 1, 1))), 4)
    top_q_cutoff = max(1, math.ceil(n / 4))
    top_q_rate = sum(1 for r in cand_ranks if r <= top_q_cutoff) / len(cand_ranks)
    per_paper = {
        pid: sum(order.index(pid) + 1 for order in valid_orders) / len(valid_orders)
        for pid in ordered_ids
    }
    borda_order = sorted(ordered_ids, key=lambda pid: (per_paper[pid], pid))
    if len(valid_orders) >= 2:
        taus = [_kendall_tau(a, b) for a, b in combinations(valid_orders, 2)]
        mean_tau = sum(taus) / len(taus)
    else:
        mean_tau = 1.0

    id_to_idx = {pid: idx for idx, pid in enumerate(ordered_ids)}
    idx_orders = [[id_to_idx[pid] for pid in order] for order in valid_orders]
    theta = fit_plackett_luce(idx_orders, n)
    pl_theta_candidate = round(theta[0], 4)
    pl_margin = round(_pl_margin(theta), 4)
    per_paper_theta = {pid: round(t, 4) for pid, t in zip(ordered_ids, theta, strict=True)}
    peer_order_by_pl = sorted(
        ordered_ids[1:],
        key=lambda pid: (-per_paper_theta[pid], pid),
    )

    if len(idx_orders) >= 2:
        rng = random.Random(202703)
        n_orders = len(idx_orders)
        boot_margins: list[float] = []
        for _ in range(120):
            sample = rng.choices(idx_orders, k=n_orders)
            boot_theta = fit_plackett_luce(sample, n)
            boot_margins.append(_pl_margin(boot_theta))
        boot_margins.sort()
        pl_margin_ci90 = (
            round(_percentile(boot_margins, 0.05), 4),
            round(_percentile(boot_margins, 0.95), 4),
        )
    else:
        pl_margin_ci90 = (pl_margin, pl_margin)

    return ListwiseAxisSummary(
        axis=axis, permutations=permutations, valid_permutations=len(valid_orders),
        candidate_ranks=cand_ranks, mean_rank=round(mean_rank, 4), rank_std=round(rank_std, 4),
        rank_percentile=rank_percentile, top_quartile_rate=round(top_q_rate, 4),
        mean_kendall_tau=round(mean_tau, 4), pl_theta_candidate=pl_theta_candidate,
        pl_margin=pl_margin, pl_margin_ci90=pl_margin_ci90, borda_order=borda_order,
        peer_order_by_pl=peer_order_by_pl,
        per_paper_mean_rank={k: round(v, 4) for k, v in per_paper.items()},
        per_paper_theta=per_paper_theta,
    )


def select_stage_c_anchors(
    listwise: ListwiseSummary, candidate_id: str, n_anchors: int = 3,
) -> list[str]:
    """Select dynamic Stage C pairwise anchors: boundary neighbors + stratified pool anchors."""
    hyp = listwise.hypothesis
    peers = [pid for pid in hyp.peer_order_by_pl if pid != candidate_id]
    if not peers:
        fallback = [pid for pid in hyp.borda_order if pid != candidate_id]
        return list(fallback) if n_anchors <= 0 else fallback[:n_anchors]
    m = len(peers)
    if n_anchors <= 0 or m <= n_anchors:
        return list(peers)

    chosen: list[int] = []

    def add(idx: int) -> None:
        if 0 <= idx < m and idx not in chosen and len(chosen) < n_anchors:
            chosen.append(idx)

    # 1. Boundary neighbors around candidate's hypothesis mean rank slot.
    if hyp.mean_rank is not None:
        slot = max(0, min(m, int(math.floor(hyp.mean_rank - 0.5))))
        add(slot - 1)
        add(slot)

    # 2. Stratified anchors across the peer pool (top, median, lower, then evenly spaced quantiles).
    for idx in (0, m // 2, m - 1):
        add(idx)
    if len(chosen) < n_anchors and n_anchors >= 2:
        for i in range(n_anchors):
            add(int(round(i * (m - 1) / (n_anchors - 1))))
    for idx in range(m):
        if len(chosen) >= n_anchors:
            break
        add(idx)

    return [peers[idx] for idx in sorted(chosen)]


def run_dual_axis_listwise(
    candidate_pack: EvidencePack,
    peer_packs_with_meta: Sequence[PeerPack],
    provider: BaseProvider | ReviewClient,
    *,
    cohort_tier: CohortTier,
    permutations: int = 3,
    workers: int = 4,
    seed: int | None = 2027,
    cache: ContentAddressedCache | None = None,
    paper_sources: dict[str, Path] | None = None,
    vision_sheet_dir: Path | None = None,
    max_content_pages: int = 5,
    page_selection: Literal["representative", "leading"] = "representative",
) -> ListwiseSummary:
    """Rank candidate + same-track peers blindly across P random permutations per official axis."""
    if permutations < 1:
        raise ValueError("permutations must be >= 1")
    if any(pack.view != candidate_pack.view for pack, _, _ in peer_packs_with_meta):
        raise ValueError("Listwise evidence views must match")

    all_packs = [candidate_pack, *(pack for pack, _, _ in peer_packs_with_meta)]
    paper_ids = [pack.paper_id for pack in all_packs]
    texts = {pack.paper_id: evidence(pack) for pack in all_packs}
    transport = client(provider, cache)
    render_lock = threading.Lock()

    jobs: list[tuple[AxisKey, int]] = [
        (axis, perm)
        for axis in ("value_of_hypothesis", "feasibility_of_conclusion")
        for perm in range(1, permutations + 1)
    ]

    def run_one(job: tuple[AxisKey, int]) -> tuple[AxisKey, list[str] | None]:
        axis, perm = job
        axis_offset = 0 if axis == "value_of_hypothesis" else 10000
        rng: random.Random = (
            secrets.SystemRandom()
            if seed is None
            else random.Random(seed + axis_offset + perm * 997)
        )
        shuffled = list(paper_ids)
        rng.shuffle(shuffled)
        labels = [f"Paper_{i:02d}" for i in range(1, len(shuffled) + 1)]
        label_to_id = dict(zip(labels, shuffled, strict=True))
        expected = set(labels)

        def validate_perm(data: dict) -> list[str]:
            parsed = _RankingVote.model_validate(data)
            if len(parsed.ranking) != len(labels) or set(parsed.ranking) != expected:
                raise ValueError("Ranking must be an exact permutation of all blind paper labels")
            return [label_to_id[lbl] for lbl in parsed.ranking]

        perm_images: tuple[Path, ...] = ()
        attached_labels: list[str] = []
        if paper_sources is not None and vision_sheet_dir is not None:
            sheets: list[Path] = []
            with render_lock:
                for label, pid in zip(labels, shuffled, strict=True):
                    source_path = paper_sources.get(pid)
                    if source_path is None:
                        continue
                    sheet = render_blind_contact_sheet(
                        source_path, vision_sheet_dir,
                        max_content_pages=max_content_pages, label=label,
                        page_selection=page_selection,
                    )
                    if sheet is not None:
                        sheets.append(sheet)
                        attached_labels.append(label)
            perm_images = tuple(sheets)

        instructions = (
            f"Blind multi-paper listwise ranking ({axis}, permutation {perm}/{permutations}).\n"
            f"{RULES}\n"
            f"{_AXIS_FOCUS[axis]}\n"
            f"Rank ALL {len(labels)} papers from strongest (index 0) to weakest (index {len(labels)-1}).\n"
            f"Return JSON with exact keys: ranking (exact permutation of {labels}) and rationale (concise summary)."
        )
        if perm_images:
            if len(attached_labels) == len(labels):
                mapping_note = f"{labels[0]}..{labels[-1]} in exact order"
            else:
                mapping_note = ", ".join(attached_labels)
            instructions += (
                f"\nAttached blinded contact-sheet images correspond 1-to-1 with {mapping_note}. "
                "Judge visual evidence (architecture diagrams, hardware setups, plots, error bars) "
                "symmetrically alongside the text."
            )
        body = "\n\n".join(
            f"=== {label} ===\n{texts[pid]}" for label, pid in zip(labels, shuffled, strict=True)
        )
        order, _ = transport.ask(
            f"listwise:{axis}:p{perm}", instructions, body, validate_perm, image_paths=perm_images,
        )
        return axis, order

    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(run_one, jobs))

    by_axis: dict[AxisKey, list[list[str]]] = {"value_of_hypothesis": [], "feasibility_of_conclusion": []}
    for axis, order in results:
        if order is not None:
            by_axis[axis].append(order)

    return ListwiseSummary(
        view=candidate_pack.view, cohort_tier=cohort_tier, n_papers=len(all_packs),
        hypothesis=_summarize_axis("value_of_hypothesis", candidate_pack.paper_id, paper_ids,
                                   permutations, by_axis["value_of_hypothesis"]),
        feasibility=_summarize_axis("feasibility_of_conclusion", candidate_pack.paper_id, paper_ids,
                                    permutations, by_axis["feasibility_of_conclusion"]),
    )
