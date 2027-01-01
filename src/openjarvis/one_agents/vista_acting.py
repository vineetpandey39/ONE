"""Scene-led direction for Sonia Shorts. No clock or wardrobe inputs."""
import re


# All actions leave the face clear. No unsupported props or implied purchases.
ACTIONS = {
    "weigh": ("thoughtful, slightly knit brows and relaxed closed lips",
              "one curled hand just beneath the chin, other arm lowered"),
    "notice": ("quiet realization, lips barely parted, one brow gently lifted",
               "one index finger indicating the key scene detail, elbow close to torso"),
    "caution": ("serious caution, narrowed gaze and pressed lips",
                "one palm facing camera at chest height as a stop signal"),
    "relief": ("visible relief, softened eyes and a small closed-mouth smile",
               "one hand resting flat on upper chest below the collarbone"),
    "discover": ("quiet awe, soft eyes and gently parted lips",
                 "both hands outside the crop, shoulders turning toward the view"),
    "resolve": ("calm determination, level brows, mouth closed",
                "arms folded low and relaxed, wrists uncrossed and fingers tucked naturally"),
    "doubt": ("skeptical sideways glance, one raised brow and pursed lips",
              "one hand on the hip with elbow angled outward"),
    "delight": ("warm spontaneous laugh with relaxed eyes",
                "one small wave beside the shoulder, fingers relaxed"),
}
SCENES = (
    (r"mistake|trap|avoid|warning|scam|cancel|don.t|गलती|बचें", "caution doubt notice resolve weigh relief"),
    (r"versus|\bvs\b|\bor\b|combo|choice|which|या\b|चुन", "weigh notice doubt resolve discover relief"),
    (r"price|budget|cheap|cost|fare|₹|बजट|खर्च", "doubt weigh notice relief resolve caution"),
    (r"visa|passport|permit|rules|entry|वीज़ा", "resolve relief caution notice weigh doubt"),
    (r"flight|train|airport|route|direct|rail|फ्लाइट", "notice relief discover resolve weigh delight"),
    (r"island|beach|mountain|lagoon|sunset|snow|समुद्र", "discover delight relief notice resolve weigh"),
    (r"itinerary|days|weekend|hotel|stay|दिन", "resolve weigh relief notice doubt discover"),
)
SIDES = ("left", "centre", "right")


def direction(story, index=0, recent=(), cue=""):
    options = next((v for pattern, v in SCENES if re.search(pattern, story, re.I)),
                   "discover notice weigh delight resolve relief").split()
    prior = [item.get("acting", {}) for item in recent[:2]]
    unused = [key for key in options if all(row.get("action") != key for row in prior)]
    action = unused[index % len(unused)]
    expression, gesture = ACTIONS[action]
    last = prior[0].get("side") if prior else None
    if not last and recent and "right" in str(recent[0].get("posture", "")).lower():
        last = "right"
    sides = [side for side in SIDES if side != last]
    side = sides[index % len(sides)]
    focus = "right" if side == "left" else "left" if side == "right" else "upper background"
    gaze = "look directly at the viewer" if action in ("caution", "resolve", "delight") else "look toward the scene detail"
    if action != "notice":
        gesture += "; no pointing finger"
    return dict(expression=expression, gesture=gesture,
                posture=f"Place Sonia at frame {side}, scene detail at {focus}; {gaze}.",
                acting=dict(policy="vista-scene-v1", action=action, side=side),
                reaction_to=str(cue or story)[:180])


def passes(observed):
    return (all(observed.get(k) is True for k in ("expression_matches", "gesture_matches", "placement_matches"))
            and observed.get("double_palm_reveal") is False
            and bool(str(observed.get("acting_evidence") or "").strip()))
