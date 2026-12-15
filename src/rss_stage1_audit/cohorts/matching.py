"""Rank peers using independent track and text signals, then audit only selected peers."""

from dataclasses import dataclass
import re

from ..evidence.blind import BlindedDocument
from ..schema import CohortTier, ContributionProfile, ContributionType
from .similarity import compute_topical_similarities
from .taxonomy import classify_contribution


@dataclass(frozen=True)
class MatchedPeer:
    doc: BlindedDocument
    profile: ContributionProfile
    similarity: float
    alignment: float

    @property
    def rank_score(self) -> float:
        return 0.8 * self.similarity + 0.2 * self.alignment


@dataclass(frozen=True)
class CohortAudit:
    k_peers: int
    mean_similarity: float | None
    min_similarity: float | None
    cohort_tier: CohortTier


@dataclass
class CohortSelection:
    selected_peers: list[MatchedPeer]
    adjacent_peers: list[MatchedPeer]
    excluded: dict[str, str]
    audit: CohortAudit


def audit_cohort(peers: list[MatchedPeer]) -> CohortAudit:
    n = len(peers)
    tier: CohortTier = "audit_only"
    if n >= 10:
        tier = "full_cohort"
    elif n >= 6:
        tier = "small_cohort"
    elif n >= 3:
        tier = "pairwise_only"
    scores = [peer.similarity for peer in peers]
    return CohortAudit(n, sum(scores) / n if n else None, min(scores, default=None), tier)


def _alignment(candidate: ContributionProfile, peer: ContributionProfile) -> float:
    if ContributionType.UNKNOWN in (candidate.primary_type, peer.primary_type):
        return 0.0
    if candidate.primary_type == peer.primary_type:
        return 1.0
    if (candidate.primary_type in peer.secondary_types or
            peer.primary_type in candidate.secondary_types):
        return 0.5
    return 0.0


def _identity(doc: BlindedDocument) -> str:
    return " ".join(doc.blind_text.casefold().split())


def _normalized_title(title: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", title.casefold()))


def select_and_audit_cohort(
    candidate_doc: BlindedDocument,
    candidate_profile: ContributionProfile,
    peer_docs: list[BlindedDocument],
    k: int = 10,
    strict_same_track: bool = True,
    candidate_retrieval_title: str | None = None,
) -> CohortSelection:
    if k < 0:
        raise ValueError("k must be nonnegative")
    if not candidate_doc.extraction_valid or not candidate_doc.blind_text.strip():
        raise ValueError("Candidate has no valid extraction")

    cand_title = (
        candidate_retrieval_title.strip()
        if candidate_retrieval_title is not None and candidate_retrieval_title.strip()
        else candidate_doc.title
    )
    cand_norm_title = _normalized_title(cand_title)

    excluded: dict[str, str] = {}
    unique: list[tuple[BlindedDocument, ContributionProfile]] = []
    ids = {candidate_doc.doc_id}
    texts = {_identity(candidate_doc)}
    cand_title_check = cand_norm_title if len(cand_norm_title.split()) >= 3 else ""
    for doc in peer_docs:
        if not doc.extraction_valid or not doc.blind_text.strip():
            excluded[doc.doc_id] = "invalid extraction"
            continue
        profile = classify_contribution(doc.title, doc.blind_text)
        identity = _identity(doc)
        peer_norm_title = _normalized_title(doc.title)
        same_as_candidate = bool(cand_title_check and peer_norm_title == cand_title_check)
        if doc.doc_id in ids or identity in texts or same_as_candidate:
            excluded[doc.doc_id] = "self or duplicate"
            continue
        ids.add(doc.doc_id)
        texts.add(identity)
        unique.append((doc, profile))

    eligible: list[MatchedPeer] = []
    adjacent: list[MatchedPeer] = []
    if unique:
        query_text = (
            f"{cand_title}\n{cand_title}\n{cand_title}\n"
            f"{candidate_doc.blind_text[:1200]}\n{candidate_doc.blind_text}"
        )
        peer_texts = [
            f"{doc.title}\n{doc.title}\n{doc.title}\n{doc.blind_text[:1200]}\n{doc.blind_text}"
            for doc, _ in unique
        ]
        scores = compute_topical_similarities(query_text, peer_texts, domain_weight=0.22)
        for (doc, profile), score in zip(unique, scores, strict=True):
            if (
                len(candidate_doc.blind_text) >= 1500
                and len(doc.blind_text) >= 1500
                and score >= 0.90
            ):
                excluded[doc.doc_id] = "self or duplicate"
                continue
            alignment = _alignment(candidate_profile, profile)
            peer = MatchedPeer(doc, profile, min(1.0, score), alignment)
            if strict_same_track and alignment < 1.0:
                adjacent.append(peer)
            else:
                eligible.append(peer)

    if strict_same_track:
        eligible.sort(key=lambda peer: (-peer.rank_score, peer.doc.doc_id))
    else:
        eligible.sort(key=lambda peer: (-peer.similarity, -peer.alignment, peer.doc.doc_id))
    adjacent.sort(key=lambda peer: (-peer.similarity, peer.doc.doc_id))
    selected = eligible[:k]
    return CohortSelection(selected, adjacent, excluded, audit_cohort(selected))
