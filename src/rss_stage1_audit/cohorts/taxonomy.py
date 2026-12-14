"""Transparent lexical signals for the primary contribution and secondary tracks."""

import re

from ..schema import ContributionProfile, ContributionType as Track

# Phrase matches are counted once. A frequent background term cannot swamp the title.
_SIGNALS = {
    Track.SENSOR_DESIGN: (
        r"(?:tactile|optical|vision based|fingertip|force|flexible|soft|pressure) sensors?",
        r"sensor (?:design|fabrication|calibration|prototype|array)",
        r"(?:optical|tactile|fingertip|vision based) (?:tactile )?sensing",
        r"taxels?|elastomer|photodiodes?|lighttact|gelsight|sensing skin",
    ),
    Track.HARDWARE_MECHANISM: (
        r"tendons?|linkages?|actuators?|underactuated|cable driven|actuation|transmission",
        r"(?:robotic|dexterous|soft|prosthetic|compliant|anthropomorphic) (?:hands?|grippers?)",
        r"(?:hand|finger|gripper|mechanical|mechanism) design|mechanisms?|exoskeletons?",
    ),
    Track.CONTROL_THEORY: (
        r"(?:control )?barrier (?:functions?|certificates?)|lyapunov|cbfs?|clfs?",
        r"reachable tubes?|reach tubes?|tube (?:based )?(?:control|mpc|model predictive)|"
        r"model predictive control",
        r"stability (?:proof|guarantees?|analysis)|invariance|reachability|stabilization",
        r"(?:certifi\w*|robust|nonlinear|optimal|feedback|adaptive|safe) control\w*",
    ),
    Track.LEARNED_POLICY: (
        r"(?:visuomotor|visuotactile|tactile|force|robot|imitation|diffusion|flow|learned|"
        r"manipulation|conditioned|based|action|control|centric|anchored|grounded|rl) polic(?:y|ies)",
        r"imitation learning|reinforcement learning|behavior(?:al)? cloning|policy learning|"
        r"sim to real (?:rl|reinforcement learning|transfer|polic(?:y|ies))",
        r"visuomotor|flow matching|action chunk\w*|vision language action|vla|diffusion policy|"
        r"tactile representation",
        r"(?:train|learn|learning|training) (?:a |an |the )?(?:\w+ ){0,2}polic(?:y|ies)",
    ),
    Track.PERCEPTION_ESTIMATION: (
        r"perception|slam|odometry|localization|object detection|tracking|sensor fusion",
        r"(?:pose|state|depth|motion|force|contact) estimation|scene understanding",
        r"segmentation|(?:3d|scene|surface) reconstruction|point clouds?|mapping",
    ),
    Track.PLANNING_MOTION: (
        r"(?:motion|path|task|route|trajectory|grasp|footstep|sampling based) planning",
        r"planners?|trajectory optimization|path finding|collision avoidance|path planning",
        r"motion generation|task and motion|rrt|prm|planning under uncertainty|pathfinding",
    ),
    Track.SYSTEM_INTEGRATION: (
        r"system integration|integrated (?:robot(?:ic)? )?systems?|end to end (?:robot(?:ic)? )?systems?|"
        r"full stack|systems? paper|system design|hardware software co design|co design|"
        r"(?:dual arm|tabletop) (?:robot(?:ic)? )?system",
        r"(?:robot(?:ic)?|autonomous|mobile manipulation|teleoperation|assistive|humanoid|aerial|field|"
        r"manipulation) (?:system|platform|testbed)|robotics (?:platform|framework|infrastructure|middleware)|"
        r"(?:physics |gpu )?simulat(?:ors?|ion (?:platform|framework|environment|suite)s?)|playgrounds?|"
        r"open source (?:platform|system|hardware|toolkit|benchmark)s?",
        r"field (?:deployment|trials?|experiments?)|in the wild|real world (?:deployment|operation|trials?)|"
        r"system architecture|system trials?|runtime (?:architecture|system|pipeline)|deployment pipeline|"
        r"real time (?:system|pipeline|stack)|vision state machine",
        r"(?:mealtime|surgical|agricultural|warehouse|domestic|household|industrial|underwater|space) "
        r"(?:assistance |robot(?:ic)? )?systems?|human robot (?:interaction )?systems?|multi robot systems?|"
        r"fleet (?:management|deployment)|benchmark(?:ing)? (?:suite|platform|system)s?|"
        r"teleoperation (?:interface|rig|setup)s?",
    ),
}
_RULES = {
    track: [re.compile(r"\b(?:" + cue + r")\b") for cue in cues]
    for track, cues in _SIGNALS.items()
}


def _normalize(text: str) -> str:
    return re.sub(r"[\s‐‑–—_-]+", " ", text.casefold())


def classify_contribution(title: str, text: str) -> ContributionProfile:
    title, body = _normalize(title), _normalize(text)
    opening, lead = body[:320], body[:1800]
    scores: dict[Track, int] = {}
    keywords = []
    early_system_hit = False
    for track, rules in _RULES.items():
        score = 0
        for rule in rules:
            title_hit = rule.search(title)
            opening_hit = None if title_hit else rule.search(opening)
            lead_hit = None if (title_hit or opening_hit) else rule.search(lead)
            hit = title_hit or opening_hit or lead_hit or rule.search(body)
            if hit:
                if title_hit:
                    score += 4
                elif opening_hit:
                    score += 3
                elif lead_hit:
                    score += 2
                else:
                    score += 1
                keywords.append(hit[0])
                if track == Track.SYSTEM_INTEGRATION and (title_hit or opening_hit):
                    early_system_hit = True
        if score:
            scores[track] = score
    other_tracks = sum(1 for track in scores if track != Track.SYSTEM_INTEGRATION)
    if (
        early_system_hit
        and other_tracks >= 3
        and scores.get(Track.SYSTEM_INTEGRATION, 0) >= 3
    ):
        scores[Track.SYSTEM_INTEGRATION] += 3
    ranked = sorted(scores, key=scores.__getitem__, reverse=True)
    combined = f"{title} {body}"
    embodiment = re.search(
        r"\b(humanoid|quadruped|legged robot|manipulator|robot arm|gripper|hand|"
        r"fingertip|drone|quadrotor|mobile robot|autonomous vehicle)s?\b", combined,
    )
    validation = [
        label for label, cue in (
            ("formal", r"\b(theorem|proof|provably|lemma)\b"),
            ("simulation", r"\b(simulation|simulated|mujoco|isaac gym)\b"),
            ("physical", r"\b(real world|physical robot|hardware|real robot|prototype|field trials?)\b"),
            ("benchmark", r"\b(benchmark|dataset)s?\b"),
        ) if re.search(cue, combined)
    ]
    return ContributionProfile(
        primary_type=ranked[0] if ranked else Track.UNKNOWN,
        secondary_types=ranked[1:], embodiment=embodiment[1] if embodiment else "unknown",
        validation_paradigm="+".join(validation) or "unknown",
        keywords=list(dict.fromkeys(keywords)),
    )
