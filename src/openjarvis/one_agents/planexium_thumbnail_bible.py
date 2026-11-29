"""Shared story-first thumbnail direction for PLANEXIUM's LYRA, ARES and ECHO path."""

import re


VERSION = "planexium-story-first-v1"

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


def usable_hook(text: str) -> bool:
    return str(text).strip().upper().strip("?!.") not in _WEAK_HOOK


BRIEF_DIRECTION = (
    "Pitch three genuinely different visual moments grounded in the supplied science, title and claims. "
    "Each concept must show one recognisable scientific subject plus one large action, contrast, scale relationship "
    "or consequence that the episode actually explains. The phenomenon must work before text is added. Never use "
    "generic cosmic wallpaper, an empty star field, a decorative planet, an abstract glowing orb, a catalogue number, "
    "a data collage or tiny explanatory labels as shorthand for the story. Hooks must add a specific question, scale, "
    "choice or consequence; reject filler such as SPACE, SCIENCE, GUIDE, EXPLAINED or MYSTERY. Distinguish documented "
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
    "the viewer must grasp the subject and the episode's specific story moment in one glance."
)
