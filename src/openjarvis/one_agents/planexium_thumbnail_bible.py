"""Shared story-first thumbnail direction for PLANEXIUM's LYRA, ARES and ECHO path."""

import re


VERSION = "planexium-story-first-v2"

_GENERIC_VISUAL = re.compile(
    r"\b(?:generic\s+(?:cosmic|space)\s+wallpaper|empty\s+star\s*field|"
    r"decorative\s+planet|abstract\s+nebula|glowing\s+orb|catalog(?:ue)?[- ]number(?:[- ]only)?|"
    r"evidence\s+(?:grid|collage)|data\s+collage|tiny\s+labels?|random\s+space\s+objects?)\b",
    re.IGNORECASE,
)

_WEAK_HOOK = {
    "SPACE", "SCIENCE", "GUIDE", "EXPLAINED", "MYSTERY", "NEW DISCOVERY",
    "MUST WATCH", "BIG UPDATE", "WHAT'S NEW", "WHATS NEW",
}


def usable_story_visual(concept: str) -> bool:
    """Reject visual shorthand that cannot communicate this episode at phone size."""
    return bool(str(concept).strip()) and not _GENERIC_VISUAL.search(str(concept))


# A hook must carry a story beat, not just name the subject ("A PHOTOGRAPH",
# "DISTANT SISTERS" read as captions). A question, a number/scale, a
# head-to-head, or an action/consequence word gives the viewer a reason to click.
_STORY_WORDS = {
    "HIDES", "HIDE", "HIDDEN", "HIDING", "VANISH", "VANISHES", "VANISHED", "GONE", "LOST",
    "DISAPPEAR", "DISAPPEARS", "DISAPPEARED", "BEFORE", "UNTIL", "AFTER", "NEVER", "AGAIN",
    "CHANGED", "CHANGES", "CHANGE", "BREAKS", "BROKE", "BROKEN", "CRASH", "IMPACT", "HIT",
    "COLLIDE", "COLLISION", "DIES", "DYING", "DEAD", "BORN", "ESCAPE", "ESCAPES", "EATS",
    "SWALLOWS", "ERASED", "BLOCKS", "BLOCKED", "COVERS", "ECLIPSE", "ECLIPSES", "FAKE",
    "REAL", "WRONG", "FIRST", "LAST", "BIGGEST", "LARGEST", "SMALLEST", "FASTEST",
    "CLOSEST", "FARTHEST", "OLDEST", "TOO", "NOT", "NO", "ONLY", "MISSING", "SHRINKS",
    "GROWS", "SPLIT", "SPLITS", "ALIVE", "LIFE", "DANGER", "WARNING", "SECRET", "TRAPPED",
    "FALLING", "FALLS", "FLIPS", "STOPS", "STOPPED", "RETURNS", "RETURN", "PAUSES",
    "FOUND", "FINDS", "FIND", "PULLED", "PULLS", "PULL", "DRAGGED", "DRAGS", "DRAG",
    "SUNLIT", "ABOVE", "TRAIL", "TRAILS", "WOBBLES", "WOBBLED",
}

_QUESTION_OPENERS = {"WHAT", "WHY", "HOW", "WHO", "WHICH", "WHERE"}
_DANGLING_ENDINGS = {"A", "AN", "THE", "AND", "OR", "OF", "TO", "FOR", "WITH", "BY", "IN", "ON"}


def has_story_punch(text: str) -> bool:
    """True when a hook adds a question, scale, contrast or consequence."""
    value = str(text).strip().upper()
    ordered = re.findall(r"[A-Z0-9']+", value)
    words = set(ordered)
    complete_question = ("?" in value and len(ordered) >= 2
                         and ordered[0] in _QUESTION_OPENERS
                         and ordered[-1] not in _DANGLING_ENDINGS)
    return (any(ch.isdigit() for ch in value) or "VS" in words
            or bool(words & _STORY_WORDS) or complete_question)


def usable_hook(text: str) -> bool:
    value = str(text).strip().upper()
    words = re.findall(r"[A-Z0-9']+", value)
    return (value.strip("?!.") not in _WEAK_HOOK
            and 1 <= len(words) <= 3
            and words[-1] not in _DANGLING_ENDINGS
            and has_story_punch(value))


def hook_strength(text: str) -> int:
    """Rank a factual micro-promise, never typography or predicted CTR."""
    value = str(text).strip().upper()
    words = set(re.findall(r"[A-Z0-9']+", value))
    return (3 * int(any(ch.isdigit() for ch in value))
            + 2 * len(words & _STORY_WORDS)
            + 2 * int(bool(words & _QUESTION_OPENERS))
            + int("VS" in words))


def clean_visual_contract(text: str) -> str:
    """Remove directions that ask the image model to bake disclosure copy.

    Provenance remains in receipts. A thumbnail is not the place for a tiny
    'illustration' label, measurement annotation, or other unreadable text.
    """
    sentences = re.split(r"(?<=[.!?])\s+", str(text or "").strip())
    blocked = re.compile(
        r"\b(?:readable|visible|small|subordinate)\s+(?:illustration\s+)?(?:designation|label|annotation|caption)\b",
        re.IGNORECASE,
    )
    return " ".join(sentence for sentence in sentences if sentence and not blocked.search(sentence)).strip()


def add_story_punch(text: str) -> str:
    """Deterministically turn a caption-like hook into a curiosity question.

    Production must not stall on a probabilistic hook, so a subject-only
    caption becomes a question rather than failing the run. Leading articles
    are dropped so the question stays phone-readable.
    """
    if has_story_punch(text):
        return str(text)
    words = str(text).strip().upper().strip("?!.").split()
    if len(words) > 1 and words[0] in {"A", "AN", "THE"}:
        words = words[1:]
    if not words or words[0] not in _QUESTION_OPENERS:
        words = ["WHY", *words[:2]]
    return " ".join(words) + "?"


BRIEF_DIRECTION = (
    "Pitch three genuinely different visual moments grounded in the supplied science, title and claims. "
    "Each concept must show one recognisable scientific subject plus one large action, contrast, scale relationship "
    "or consequence that the episode actually explains. The phenomenon must work before text is added. Never use "
    "generic cosmic wallpaper, an empty star field, a decorative planet, an abstract glowing orb, a catalogue number, "
    "a data collage or tiny explanatory labels as shorthand for the story. Hooks must be natural spoken-English "
    "micro-promises, not a technical noun phrase with a question mark. Prefer a grounded number plus consequence "
    "such as 23 HIDDEN, or a complete curiosity question such as WHAT PULLED IT? Reject pseudo-questions such as "
    "STELLAR WOBBLE? and dangling fragments such as DORMANT WITH?. Distinguish documented "
    "observation, simulation and illustration, and never invent evidence, measurements, danger or mission events."
)


IMAGE_DIRECTION = (
    "\n\nPLANEXIUM STORY-FIRST THUMBNAIL BIBLE (mandatory creative direction): Use the owner's MrBeast-style "
    "story energy without copying another channel's branding: one immediately readable idea, close perspective, a "
    "bold silhouette, controlled saturation, strong depth and decisive subject/background separation. Stage the whole "
    "frame around one recognisable science moment from the approved brief. Make the scientific hero occupy roughly "
    "45-65 percent of the canvas and make its action, contrast, scale relationship or consequence legible at 160 x 90. "
    "Use at most one supporting cue. A person or familiar object may provide scale only when the brief supports it. "
    "Choose the palette from the phenomenon: warm gold, magenta, red, green, neutral or cyan may lead when appropriate; "
    "blue/cyan is not the automatic default across episodes. Put exaggeration in scale, perspective, lighting and depth, "
    "never in the scientific claim. Distinguish observation from illustration or simulation and preserve documented "
    "morphology, hardware and relationships. Never add generic cosmic wallpaper, empty star fields, decorative planets, "
    "abstract glowing orbs, catalogue-number cards, evidence grids, data collages or tiny labels. Reserve one clean "
    "low-detail lane for the compositor. Render no lettering, numbers, arrows, logos or watermarks. At one-inch size, "
    "the viewer must grasp the subject and the episode's specific story moment in one glance. The frame must create "
    "an unresolved but factual visual question; a beautiful subject merely sitting in space is a failed concept."
)
