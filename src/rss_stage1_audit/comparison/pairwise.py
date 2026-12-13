"""Normalize both presentation orders to candidate-as-A before counting."""

from collections import Counter
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import threading
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from ..ingestion.render import render_blind_contact_sheet
from ..providers import BaseProvider
from ..providers.cache import ContentAddressedCache
from ..review._requests import RULES, ReviewClient, client, evidence
from ..schema import (
    AxisComparisonStats, CohortTier, ComparisonSummary, EvidencePack, PairwiseAxisOutcome as Outcome,
    PairwisePeerResult,
)

PeerPack = tuple[EvidencePack, str, str]  # evidence, local title, contribution track
Verdict = Literal["A_STRONGER", "B_STRONGER", "EQUIVALENT", "INSUFFICIENT_EVIDENCE", "INCOMPARABLE"]


class _Vote(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", str_strip_whitespace=True)
    hypothesis_outcome: Verdict
    feasibility_outcome: Verdict
    summary: str = Field(min_length=1)


_PROMPT = f"""Bidirectional pairwise review. Judge A and B independently of order.
{RULES}
Stage-1-vs-Full-Paper Symmetry Guard: Both papers are symmetrically presented with
backmatter stripped and fixed semantic-slot extractive budgets (zero LLM rewriting),
preserving main-body experiments. Judge hypothesis value, physical/mathematical soundness,
causal identifiability, and 7-week tractability rather than camera-ready polish or finished
multi-robot deployment volume; never reward full-paper polish over a Stage 1 proposal with
preliminary experiments.
Return exactly hypothesis_outcome (Value of Hypothesis), feasibility_outcome
(Feasibility of Conclusion) and summary (concise rationale for both axes, refer
to A and B). For EACH verdict use exactly one of A_STRONGER, B_STRONGER,
EQUIVALENT, INSUFFICIENT_EVIDENCE, INCOMPARABLE."""
_REVERSE = {Outcome.A_STRONGER: Outcome.B_STRONGER, Outcome.B_STRONGER: Outcome.A_STRONGER}


def _adjudicate(first: str, second: str) -> tuple[Outcome, bool, bool]:
    """Return candidate-relative verdict, consistency and actual order conflict."""
    left, right = Outcome(first), Outcome(second)
    right = _REVERSE.get(right, right)
    if Outcome.INVALID in (left, right):
        return Outcome.INVALID, False, False
    if left == right:
        return left, True, False
    flip = Outcome.INSUFFICIENT_EVIDENCE not in (left, right)
    return Outcome.INSUFFICIENT_EVIDENCE, False, flip


def _stats(outcomes: list[Outcome]) -> AxisComparisonStats:
    counts = Counter(outcomes)
    return AxisComparisonStats(
        wins=counts[Outcome.A_STRONGER], losses=counts[Outcome.B_STRONGER],
        ties=counts[Outcome.EQUIVALENT], incomparable=counts[Outcome.INCOMPARABLE],
        unstable_or_insufficient=counts[Outcome.INVALID] + counts[Outcome.INSUFFICIENT_EVIDENCE],
    )


def run_bidirectional_pairwise(
    candidate_pack: EvidencePack, peer_packs_with_meta: Sequence[PeerPack],
    provider: BaseProvider | ReviewClient, *, cohort_tier: CohortTier,
    workers: int = 4, cache: ContentAddressedCache | None = None,
    selected_anchors: Sequence[str] = (),
    paper_sources: dict[str, Path] | None = None,
    vision_sheet_dir: Path | None = None,
    max_content_pages: int = 5,
    page_selection: Literal["representative", "leading"] = "representative",
) -> ComparisonSummary:
    """Flip rate is the fraction of peers with a substantive order conflict on either axis."""
    if any(pack.view != candidate_pack.view for pack, _, _ in peer_packs_with_meta):
        raise ValueError("Pairwise evidence views must match")
    transport = client(provider, cache)
    candidate = evidence(candidate_pack)
    render_lock = threading.Lock()

    def compare(peer: PeerPack) -> tuple[PairwisePeerResult, bool]:
        pack, title, track = peer
        other = evidence(pack)
        calls = []
        cand_id, peer_id = candidate_pack.paper_id, pack.paper_id
        for order, (a_id, a), (b_id, b) in (
            ("A/B", (cand_id, candidate), (peer_id, other)),
            ("B/A", (peer_id, other), (cand_id, candidate)),
        ):
            duel_images: tuple[Path, ...] = ()
            attached_slots: list[str] = []
            if paper_sources is not None and vision_sheet_dir is not None:
                sheets: list[Path] = []
                with render_lock:
                    for slot_label, pid in (("Paper A", a_id), ("Paper B", b_id)):
                        source_path = paper_sources.get(pid)
                        if source_path is None:
                            continue
                        sheet = render_blind_contact_sheet(
                            source_path, vision_sheet_dir,
                            max_content_pages=max_content_pages, label=slot_label,
                            page_selection=page_selection,
                        )
                        if sheet is not None:
                            sheets.append(sheet)
                            attached_slots.append(slot_label)
                duel_images = tuple(sheets)

            instructions = _PROMPT
            if duel_images:
                if attached_slots == ["Paper A", "Paper B"]:
                    instructions = (
                        f"{_PROMPT}\nAttached blinded contact-sheet images correspond 1-to-1 with "
                        "Paper A (first image) and Paper B (second image). Judge visual evidence "
                        "(architecture diagrams, hardware setups, plots, error bars) symmetrically "
                        "alongside the text."
                    )
                else:
                    instructions = (
                        f"{_PROMPT}\nAttached blinded contact-sheet image corresponds to "
                        f"{', '.join(attached_slots)}. Judge visual evidence (architecture "
                        "diagrams, hardware setups, plots, error bars) symmetrically alongside "
                        "the text."
                    )

            vote, response = transport.ask(
                f"pairwise:{order}", instructions, f"Paper A:\n{a}\n\nPaper B:\n{b}",
                _Vote.model_validate, image_paths=duel_images,
            )
            record = vote.model_dump() if vote else dict(
                hypothesis_outcome="INVALID", feasibility_outcome="INVALID",
                summary="Invalid response after retry.",
            )
            calls.append(dict(order=order, model=response.model, **record))

        def axis(key: str) -> tuple[Outcome, bool, bool]:
            return _adjudicate(calls[0][key], calls[1][key])

        h, hc, hf = axis("hypothesis_outcome")
        f, fc, ff = axis("feasibility_outcome")
        return PairwisePeerResult(
            peer_id=pack.paper_id, peer_title=title, peer_track=track,
            hypothesis_outcome=h, feasibility_outcome=f,
            hypothesis_swap_consistent=hc, feasibility_swap_consistent=fc,
            summary=" | ".join(f"{c['order']}: {c['summary']}" for c in calls), raw_calls=calls,
        ), hf or ff

    with ThreadPoolExecutor(max_workers=workers) as pool:
        comparisons = list(pool.map(compare, peer_packs_with_meta))
    results = [row for row, _ in comparisons]
    flips = sum(flip for _, flip in comparisons)
    return ComparisonSummary(
        view=candidate_pack.view, cohort_tier=cohort_tier, k_peers=len(results),
        hypothesis_stats=_stats([row.hypothesis_outcome for row in results]),
        feasibility_stats=_stats([row.feasibility_outcome for row in results]),
        swap_flip_rate=flips / len(results) if results else 0.0, peer_results=results,
        selected_anchors=list(selected_anchors),
    )
