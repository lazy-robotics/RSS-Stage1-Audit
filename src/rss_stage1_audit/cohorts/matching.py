"""Rank peers using independent track and text signals, then audit only selected peers."""

from dataclasses import dataclass

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from ..evidence.blind import BlindedDocument
from ..schema import CohortTier, ContributionProfile, ContributionType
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


def select_and_audit_cohort(
    candidate_doc: BlindedDocument,
    candidate_profile: ContributionProfile,
    peer_docs: list[BlindedDocument],
    k: int = 10,
    strict_same_track: bool = True,
) -> CohortSelection:
    if k < 0:
        raise ValueError("k must be nonnegative")
    if not candidate_doc.extraction_valid or not candidate_doc.blind_text.strip():
        raise ValueError("Candidate has no valid extraction")

    excluded: dict[str, str] = {}
    unique: list[tuple[BlindedDocument, ContributionProfile]] = []
    ids = {candidate_doc.doc_id}
    texts = {_identity(candidate_doc)}
    for doc in peer_docs:
        if not doc.extraction_valid or not doc.blind_text.strip():
            excluded[doc.doc_id] = "invalid extraction"
            continue
        profile = classify_contribution(doc.title, doc.blind_text)
        identity = _identity(doc)
        if doc.doc_id in ids or identity in texts:
            excluded[doc.doc_id] = "self or duplicate"
            continue
        ids.add(doc.doc_id)
        texts.add(identity)
        unique.append((doc, profile))

    eligible: list[MatchedPeer] = []
    adjacent: list[MatchedPeer] = []
    if unique:
        corpus = [candidate_doc, *(doc for doc, _ in unique)]
        vectorizer = TfidfVectorizer(sublinear_tf=True, stop_words="english")
        documents = [f"{doc.title}\n{doc.blind_text}" for doc in corpus]
        try:
            matrix = vectorizer.fit_transform(documents)
            scores = cosine_similarity(matrix[:1], matrix[1:])[0].tolist()
        except ValueError as exc:
            if "empty vocabulary" not in str(exc):
                raise
            scores = [0.0] * len(unique)
        for (doc, profile), score in zip(unique, scores, strict=True):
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
