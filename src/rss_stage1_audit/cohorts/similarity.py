"""Domain-aware robotics topical similarity for RSS peer prefiltering and cohort matching."""

from collections.abc import Sequence
import re

from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS, TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

# Generic robotics prose terms that swamp TF-IDF without distinguishing subfields or embodiments.
# Discriminating technical terms (including "world" and "real" for world-model / sim-to-real
# bigrams, plus embodiment/method/sensor vocabulary) are intentionally excluded.
_ROBOTICS_BOILERPLATE_STOPWORDS: frozenset[str] = frozenset({
    "robot",
    "robots",
    "robotic",
    "robotics",
    "method",
    "methods",
    "approach",
    "approaches",
    "framework",
    "frameworks",
    "system",
    "systems",
    "model",
    "models",
    "task",
    "tasks",
    "paper",
    "propose",
    "proposed",
    "present",
    "presented",
    "show",
    "demonstrate",
    "demonstrates",
    "results",
    "result",
    "performance",
    "state",
    "art",
    "novel",
    "new",
    "effective",
    "efficient",
    "general",
    "generalist",
    "generalizable",
    "scalable",
    "robust",
    "accurate",
    "fast",
    "high",
    "low",
    "large",
    "multi",
    "end",
    "data",
    "training",
    "trained",
    "evaluation",
    "evaluate",
    "experiments",
    "experiment",
    "experimental",
    "section",
    "figure",
    "table",
    "algorithm",
    "using",
    "via",
    "based",
    "toward",
    "towards",
    "et",
    "al",
    "enables",
    "enable",
    "achieves",
    "achieve",
    "outperforms",
    "existing",
    "prior",
    "work",
    "works",
    "problem",
    "problems",
    "setting",
    "settings",
    "diverse",
    "complex",
})

ROBOTICS_STOPWORDS: frozenset[str] = frozenset(ENGLISH_STOP_WORDS) | _ROBOTICS_BOILERPLATE_STOPWORDS

_DOMAIN_RAW_PATTERNS: dict[str, str] = {
    "aerial_quadrotor": (
        r"\b(?:quadrotors?|quadcopters?|drones?|uavs?|multirotors?|"
        r"aerial (?:robots?|vehicles?|navigation|flight|manipulation)|"
        r"micro aerial|agile flight|flight control|drone racing|mavs?|fixed wing|rotorcraft|vtol)\b"
    ),
    "legged_quadruped": (
        r"\b(?:quadrupeds?|quadrupedal|legged|parkour|footholds?|"
        r"trotting|galloping|gaits?|locomotion|terrain travers\w*)\b"
    ),
    "humanoid_biped": (
        r"\b(?:humanoids?|bipeds?|bipedal|loco manipulation|"
        r"whole body (?:control|teleoperation|manipulation|tracking|motion))\b"
    ),
    "dexterous_hand": (
        r"\b(?:dexterous|in hand|anthropomorphic hands?|robotic hands?|one hand|"
        r"multi finger\w*|multifinger\w*|grasp synthesis|hand manipulation|"
        r"reorientation|prehension)\b"
    ),
    "tactile_force_contact": (
        r"\b(?:tactile|visuotactile|visuo tactile|haptic|"
        r"force (?:feedback|control|sensing|estimation|grounded|aware|torque)|torque|"
        r"contact (?:rich|grounded|sensing|centric|fields?)|"
        r"shear|gelsight|taxels?|slip detection|artificial skin|sensing skin)\b"
    ),
    "deformable_soft": (
        r"\b(?:deformable|soft (?:robots?|robotic|grippers?|tissues?|hands?)|"
        r"cloth|garment|fabric|laundry|folding|rope|cable manipulation|"
        r"elastic|viscoelastic|elastomer|pneumatic|inflatable|hydrogel|granular|fluid|"
        r"fragile objects?)\b"
    ),
    "slam_mapping_navigation": (
        r"\b(?:slam|odometry|lidar|localization|mapping|voxel maps?|pose graph|"
        r"visual inertial|vio|lio|navigation|obstacle avoidance|path planning|"
        r"exploration|occupancy|scene reconstruction|point clouds?|panoptic|"
        r"3d reconstruction|gaussian splatting)\b"
    ),
    "surgical_medical": (
        r"\b(?:surgical|surgery|laparoscopic|endoscopic|suturing|retraction|"
        r"medical robots?|clinical|rehabilitation|prosthetic|exoskeleton|"
        r"catheter|needle|tissue manipulation|deformable tissues?|da vinci)\b"
    ),
    "codesign_modular_morphology": (
        r"\b(?:co design|codesign|morphology|morphological|modular (?:robots?|climbing)|"
        r"reconfigurable|topology|computational design|automated design|"
        r"design optimization|end effector design|embodiment design|"
        r"evolutionary design|self assembly|self reconfiguring)\b"
    ),
    "vla_language": (
        r"\b(?:vla|vision language action|vision language|visual language|vlm|llm|"
        r"large language models?|foundation models?|language conditioned|"
        r"natural language|semantic|instruction following|open vocabulary|embodied ai)\b"
    ),
    "diffusion_flow_policy": (
        r"\b(?:diffusion polic\w*|flow matching|flow polic\w*|action chunk\w*|"
        r"visuomotor polic\w*|imitation learning|behavior(?:al)? cloning|"
        r"demonstration synthesis|few demonstration|denoising polic\w*)\b"
    ),
    "control_safety_mpc": (
        r"\b(?:mpc|model predictive|lyapunov|barrier (?:functions?|certificates?)|"
        r"cbfs?|clfs?|reachable tubes?|reachability|certifi\w* control|"
        r"safe control|safety filter|optimal control|nonlinear control|"
        r"adaptive control|iterative learning control|mppi|control theory|"
        r"stability guarantees?|lqr|feedback control)\b"
    ),
    "simulator_sim2real": (
        r"\b(?:simulat(?:ors?|ion)|sim to real|sim2real|real to sim|real2sim|"
        r"mujoco|isaac(?: gym| sim| lab)?|genesis|brax|physics engine|multiphysics|"
        r"differentiable physics|photorealistic simulator|digital twin|"
        r"domain randomization|hydroelastic|playgrounds?)\b"
    ),
    "teleop_human_retargeting": (
        r"\b(?:teleoperation|teleop|retargeting|human videos?|human demos?|"
        r"human demonstrations?|human to robot|egocentric|motion capture|"
        r"mocap|motion matching|kinesthetic|virtual human)\b"
    ),
    "bimanual_mobile_manip": (
        r"\b(?:bimanual|dual arm|mobile manipulation|mobile manipulator|whole arm|"
        r"household|domestic|kitchen|mealtime|tabletop|tool manipulation|cluttered)\b"
    ),
    "multi_agent_swarm": (
        r"\b(?:multi agent|multi robot|swarms?|cooperative|heterogeneous robots?|"
        r"fleet|formation control|distributed (?:control|optimization|pose|planning)|"
        r"collaborative (?:robots?|flow|manipulation)|adversarial multi agent|"
        r"teaming|ugv uav)\b"
    ),
    "tamp_world_model": (
        r"\b(?:world models?|world simulator|task and motion|tamp|long horizon|"
        r"symbolic planning|temporal logic|ltl|pddl|hierarchical planning|"
        r"motion planning|kinodynamic|rrt|prm|trajectory optimization|"
        r"sampling based planning|goal conditioned|planning under uncertainty)\b"
    ),
    "continuum_tendon_actuator": (
        r"\b(?:continuum robots?|tendons?|tendon driven|cable driven|underactuated|"
        r"actuators?|actuation|linkages?|transmissions?|compliant mechanisms?|"
        r"hybrid hard soft|pneumatic actuators?|series elastic|origami robots?)\b"
    ),
}

DOMAIN_PATTERNS: dict[str, re.Pattern[str]] = {
    tag: re.compile(pattern) for tag, pattern in _DOMAIN_RAW_PATTERNS.items()
}


def _normalize_for_domains(text: str) -> str:
    return re.sub(r"[\s‐‑–—_-]+", " ", text.casefold())


def detect_domain_tags(text: str) -> frozenset[str]:
    """Return the set of robotics embodiment/subfield clusters matched in ``text``."""
    normalized = _normalize_for_domains(text)
    if not normalized.strip():
        return frozenset()
    return frozenset(
        tag for tag, pattern in DOMAIN_PATTERNS.items() if pattern.search(normalized)
    )


def domain_overlap(cand_tags: frozenset[str], peer_tags: frozenset[str]) -> float:
    """Compute Jaccard overlap between candidate and peer domain tag sets."""
    if not cand_tags or not peer_tags:
        return 0.0
    union = cand_tags | peer_tags
    return len(cand_tags & peer_tags) / len(union)


def compute_topical_similarities(
    query_text: str,
    peer_texts: Sequence[str],
    *,
    domain_weight: float = 0.22,
) -> list[float]:
    """Blend robotics-stopword TF-IDF (1-2 gram) cosine similarity with domain-cluster Jaccard."""
    if not peer_texts:
        return []
    weight = min(1.0, max(0.0, float(domain_weight)))
    documents = [query_text, *peer_texts]
    vectorizer = TfidfVectorizer(
        sublinear_tf=True,
        ngram_range=(1, 2),
        stop_words=sorted(ROBOTICS_STOPWORDS),
    )
    try:
        matrix = vectorizer.fit_transform(documents)
        raw_tfidf = cosine_similarity(matrix[:1], matrix[1:])[0].tolist()
    except ValueError as exc:
        if "empty vocabulary" not in str(exc):
            raise
        raw_tfidf = [0.0] * len(peer_texts)

    cand_tags = detect_domain_tags(query_text)
    blended: list[float] = []
    for peer_text, raw_sim in zip(peer_texts, raw_tfidf, strict=True):
        clamped_tfidf = min(1.0, max(0.0, float(raw_sim)))
        overlap = domain_overlap(cand_tags, detect_domain_tags(peer_text)) if cand_tags else 0.0
        score = (1.0 - weight) * clamped_tfidf + weight * overlap
        blended.append(min(1.0, max(0.0, score)))
    return blended
