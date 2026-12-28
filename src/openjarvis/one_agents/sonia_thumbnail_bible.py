"""Shared creative direction for LYRA briefs and the ARES image request."""

import re


VERSION = "sonia-story-first-v3"
BRAND = "sonia_travel_vlogs"

_CALENDAR_OR_FILLER = set(('january february march april may june july august september october november '
                          'december jan feb mar apr jun jul aug sep sept oct nov dec plan guide travel trip').split())


def usable_hook(text: str) -> bool:
    words = re.findall(r"[^\W_]+", str(text).casefold())
    return bool(words) and any(w not in _CALENDAR_OR_FILLER and not w.isdigit() for w in words)


def explicit_hook(concept: str) -> str:
    """Read the editor's own hook; never replace a story with its longest word."""
    match = re.search(r'\b(?:bold\s+)?(?:text|hook):\s*["“]([^"”]{2,60})["”]', concept, re.I)
    if not match:
        match = re.search(r'\b(?:bold\s+)?(?:text|hook):\s*([^\n.!?]{2,55}[!?])', concept, re.I)
    if not match:
        match = re.search(r'\b(?:bold\s+)?(?:text|hook):\s*([^\n.!?]{2,55})(?:\.|$)', concept, re.I)
    return match.group(1).strip().upper() if match else ''


def image_prompt(*, title, destination, visual, expression, hook, layout, text_zone):
    """Sonia-only canonical prompt. Old package templates cannot override this policy."""
    side = 'LEFT' if layout == 'left' else 'RIGHT'
    text_side = 'RIGHT' if side == 'LEFT' else 'LEFT'
    return (
        f'Create a finished 16:9 thumbnail background for Sonia Travel Vlogs ONLY. STORY: {title}. '
        f'DESTINATION: {destination}. APPROVED STORY MOMENT: {visual}. '
        'Use the owner\'s MrBeast-style story-first strategy: one clear visual sentence, one dominant '
        'recognisable travel experience and one large story action, choice or consequence. Build curiosity '
        'before adding text. A pretty beach plus a host cutout alone is not the story. For a choice story, '
        'make the approved contrast visible; for an experience story, stage the actual experience at bold scale. '
        'Use close perspective, strong depth, saturated controlled colours, contextual lighting and subject '
        'separation. Vary the composition, not just accent colours. No calculator, generic price badge or collage. '
        f'Sonia is the only foreground human, naturally integrated on the {side}; no portrait card, frame, '
        'border, arch or split-screen container. Keep her facial anatomy and expression from the approved '
        'reference, full hair volume/length/texture and natural neck, shoulders and head-to-body proportions. '
        f'Expression direction: {expression}; do not distort identity to exaggerate emotion. '
        'Put the exaggeration in story scale, perspective and lighting, never her anatomy or factual claims. '
        'The image must communicate the title\'s specific question at 160x90. No generic tourism postcard or boxed title panel. For a stay-area choice, depict distinct stay options; merely holding a generic map is insufficient. '
        f'Reserve only the {text_side} {round(text_zone * 100)} percent for the exact later hook: {hook}. '
        'Keep the story action and Sonia outside that text lane. Do not render any lettering or numbers. '
        'Face lighting must be bright and natural without a halo or skin-tone change. Skin/acne finishing '
        'is a separate deterministic step; no facial reshaping. No fabricated offer, price, document, '
        'personal travel claim, logo, watermark, extra fingers or tiny details. Output one 1280x720 background.'
    )

# These props are never acceptable shorthand for a travel story. Filter old
# packages too, since a resumed ARES run can receive a brief from older code.
_GENERIC_PROP = re.compile(
    r"\b(?:calculators?|receipt\s+(?:graphic|card|overlay)|price\s+(?:stickers?|badges?|tags?)|"
    r"currency\s+(?:collage|montage)|emoji\s+(?:overlay|collage))\b",
    re.IGNORECASE,
)


def usable_story_visual(concept: str) -> bool:
    # Negated prop lists are instructions, not requested visual objects. Never
    # throw away the real story because its editor wrote "No calculators".
    positive = []
    for clause in re.split(r"(?<=[.!?;])\s+|\n", str(concept)):
        if re.match(r"^\s*(?:no|avoid|without|never(?: use| add)?|do not (?:use|add))\b", clause, re.I):
            if re.search(r"\b(?:but|however|instead)\b", clause, re.I) and _GENERIC_PROP.search(clause):
                return False
            continue
        if _GENERIC_PROP.search(clause):
            return False
        if clause.strip():
            positive.append(clause)
    return bool(positive)


BRIEF_DIRECTION = (
    "Pitch three different visual moments grounded in the title and brief. Show what the viewer is about to "
    "see or decide in the story: one recognisable setting and one large action, contrast, or consequence "
    "that belongs there. For a budget trip, pick the strongest travel experience the itinerary actually covers. "
    "Never paste in a calculator, a price sticker, a generic receipt or decorative icons to illustrate a topic. "
    "The hook should express the specific question, consequence, or choice and add information to the scene. "
    "Avoid one-word filler such as PLAN or GUIDE."
)


IMAGE_DIRECTION = (
    "\n\nSONIA STORY-FIRST THUMBNAIL BIBLE (mandatory creative direction): Use the owner's MrBeast-style "
    "energy: one immediately readable idea, close perspective, a bold silhouette, saturated but controlled "
    "colour, high subject-to-background contrast and strong depth. Stage the background first around one "
    "recognisable visual moment from the brief. Integrate the approved Sonia portrait as the single foreground "
    "human hero in the assigned host lane. Match key light, perspective and a clean rim light to the scene. "
    "Keep her exact facial anatomy, hair and natural expression; allow the approved story action with natural body proportions. Put the exaggeration in visual scale, perspective "
    "and lighting. Keep the supporting story action large and recognisable at 160 x 90; use the destination "
    "as its setting. Build tension through a depicted action or visual contrast that the video actually covers. "
    "Never add calculators, price stickers, generic receipt overlays, currency montages, or emoji collages. "
    "Reserve the opposite-side hook lane for the compositor. No baked lettering, watermark or logo. "
    "At one-inch size the viewer should recognise Sonia and grasp the story moment in a glance."
)


def hook_matches_story(text, concept):
    """An explicit story hook cannot silently become a topic/date label."""
    expected=explicit_hook(concept)
    normal=lambda value: ' '.join(re.findall(r"[^\W_]+",str(value).casefold()))
    if expected and normal(text)!=normal(expected):return False
    if re.search(r"\b(?:first\s+(?:trip|time)|travel\s+guide)\b",str(text),re.I):
        return False
    return usable_hook(text)
