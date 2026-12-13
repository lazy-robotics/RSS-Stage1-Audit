"""Normalize both presentation orders to candidate-as-A before counting."""

from collections import Counter
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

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
Return exactly hypothesis_outcome (Value of Hypothesis), feasibility_outcome
(Feasibility of Conclusion) and summary (concise rationale for both axes, refer
to A and B). For EACH verdict use exactly one of A_STRONGER, B_STRONGER,
EQUIVALENT, INSUFFICIENT_EVIDENCE, INCOMPARABLE. Do not prefer a longer or more
polished paper, and do not penalize a Stage 1 proposal for preliminary experiments
versus finished multi-robot camera-ready validation; compare the scientific value
of the core hypothesis and the 7-week tractability of reaching a decisive conclusion."""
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
) -> ComparisonSummary:
    """Flip rate is the fraction of peers with a substantive order conflict on either axis."""
    if any(pack.view != candidate_pack.view for pack, _, _ in peer_packs_with_meta):
        raise ValueError("Pairwise evidence views must match")
    transport = client(provider, cache)
    candidate = evidence(candidate_pack)

    def compare(peer: PeerPack) -> tuple[PairwisePeerResult, bool]:
        pack, title, track = peer
        other = evidence(pack)
        calls = []
        for order, a, b in (("A/B", candidate, other), ("B/A", other, candidate)):
            vote, response = transport.ask(
                f"pairwise:{order}", _PROMPT, f"Paper A:\n{a}\n\nPaper B:\n{b}", _Vote.model_validate,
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
