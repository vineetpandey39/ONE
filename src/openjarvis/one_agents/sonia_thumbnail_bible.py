"""Shared creative direction for LYRA briefs and the ARES image request."""

import re


VERSION = "sonia-story-first-v1"

# These props are never acceptable shorthand for a travel story. Filter old
# packages too, since a resumed ARES run can receive a brief from older code.
_GENERIC_PROP = re.compile(
    r"\b(?:calculators?|receipt\s+(?:graphic|card|overlay)|price\s+(?:stickers?|badges?|tags?)|"
    r"currency\s+(?:collage|montage)|emoji\s+(?:overlay|collage))\b",
    re.IGNORECASE,
)


def usable_story_visual(concept: str) -> bool:
    return bool(concept.strip()) and not _GENERIC_PROP.search(concept)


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
    "Keep her facial anatomy, original pose and expression. Put the exaggeration in visual scale, perspective "
    "and lighting. Keep the supporting story action large and recognisable at 160 x 90; use the destination "
    "as its setting. Build tension through a depicted action or visual contrast that the video actually covers. "
    "Never add calculators, price stickers, generic receipt overlays, currency montages, or emoji collages. "
    "Reserve the opposite-side hook lane for the compositor. No baked lettering, watermark or logo. "
    "At one-inch size the viewer should recognise Sonia and grasp the story moment in a glance."
)
