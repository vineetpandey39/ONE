"""Story-first creative and SEO contract for Shloka By Shloka thumbnails.

The image must communicate the devotional promise before typography is added.
ARES owns the packaging brief, ALANKAAR renders the deterministic Hindi type,
and ECHO may upload only the canonical full-resolution output.
"""
from __future__ import annotations

import re
from typing import Any

from .seo_tags import tag_characters

VERSION = "divya-story-first-v1"

COMPOSITION_FAMILIES=('story_environment','three_quarter_story','foreground_detail_story')
COMPOSITION_DIRECTION={
    'story_environment':'Use an immersive wide or medium environmental story composition with a large recognisable deity and a large visible consequence. Avoid a standalone frontal portrait poster.',
    'three_quarter_story':'Use a fresh low or three-quarter camera angle and a natural story-related pose. Make the supporting action large. Avoid reusing a symmetric frontal bust or oversized circular halo.',
    'foreground_detail_story':'Use one large lyric-grounded sacred object or action in the near foreground, with the deity clearly recognisable in the middle plane. Build strong perspective and depth, not a portrait with decorative props.',
}

def choose_composition(recent):
    avoid=tuple(recent)[:2]
    return next((family for family in COMPOSITION_FAMILIES if family not in avoid),COMPOSITION_FAMILIES[0])

_GENERIC_PROP = re.compile(
    r"\b(?:calculators?|receipt|price\s+(?:stickers?|badges?|tags?)|currency\s+(?:collage|montage)|"
    r"emoji\s+(?:overlay|collage)|generic\s+particles?|part\s*[12])\b",
    re.IGNORECASE,
)
_SELF_WORSHIP = re.compile(r"(?:worships?\s+(?:himself|herself)|own\s+puja|खुद\s+की\s+पूजा)", re.IGNORECASE)

BRIEF_DIRECTION = (
    "DIVYA STORY-FIRST BIBLE: pitch truthful devotional moments, not generic deity posters. "
    "Each direction must show one canonical deity as the single hero, one recognisable sacred setting, and one "
    "large action, contrast or spiritual consequence promised by the actual lyrics. The face reads first, the "
    "story moment second and the setting third at 160x90. Keep a clean opposite-side lane for a two-to-four-word "
    "Hindi hook. Never use PART labels, calculators, badges, fake view counts, generic collages or decorative props "
    "as the story. Preserve correct iconography and anatomy; a deity never performs their own puja. "
    "For NEW artwork, author semantic_features (camera, deity_position, story_action, story_prop, copy_zone, palette, layout), "
    "source-hash-bound semantic_features_evidence and five recent manually reviewed history descriptors. "
    "A brief labels features_are_proposed; actual candidate artwork requires visual_review_approved. "
    "Before remote delivery, record reviewer and exact canonical_thumbnail_sha256 in thumbnail-creative-qc.json "
    "with full_crown, all_faces_clear, large_hook, mobile_readable and distinct_composition checks. "
    "These are manual semantic review checks, not measured CTR predictions."
)

IMAGE_DIRECTION = (
    "DIVYA STORY-FIRST IMAGE DIRECTION: 16:9 cinematic devotional artwork, one immediately readable idea, close "
    "perspective, bold silhouette, strong depth and saturated but controlled sapphire, saffron and antique-gold "
    "accents. Show one canonical deity once as the foreground hero with accurate skin colour, attributes, hands, "
    "feet and sacred objects. Stage one lyric-grounded transformation, choice or consequence in a recognisable "
    "setting. Put exaggeration in scale, light and perspective, never in anatomy or theology. Leave the opposite "
    "side low-detail for deterministic Hindi typography and keep the bottom-right duration area clear. No text, "
    "logo, watermark, collage, duplicate deity, fake metric or self-worship."
)

_DEITY_MOMENTS = {
    "ram": (
        "Lord Rama in a close blue-skinned blessing portrait as an Ayodhya diya path turns darkness into golden light",
        "Lord Rama beside a storm-dark forest path opening toward luminous Ayodhya, showing doubt becoming faith",
        "A single steady diya leading through deep blue shadow toward Lord Rama and the golden Sarayu ghats",
    ),
    "shiva": (
        "Lord Shiva in a close serene portrait as a Kailash storm breaks into a calm golden dawn",
        "Shiva's trident dividing restless blue lightning from a still moonlit meditation space",
        "One luminous Ganga stream and crescent framing Shiva as inner turmoil settles into silence",
    ),
    "hanuman": (
        "Lord Hanuman in a close blessing portrait as a fearful storm path opens toward Rama's golden light",
        "Hanuman carrying the Sanjeevani mountain above a dark valley turning hopeful at dawn",
        "A saffron flag leading through shadow toward Hanuman and a luminous Rama shrine",
    ),
    "krishna": (
        "Lord Krishna in a close flute portrait as a dark Vrindavan grove fills with dawn light and petals",
        "Krishna beside the Yamuna, with restless storm water becoming a calm golden reflection",
        "A single peacock feather and flute leading from deep blue shadow toward luminous Vrindavan",
    ),
    "lakshmi": (
        "Maa Lakshmi in a close blessing portrait as one dark home doorway fills with warm diya light",
        "Lakshmi beside a lotus lake where scattered shadow becomes an ordered golden path of lamps",
        "One lotus opening from midnight blue water toward Maa Lakshmi's compassionate light",
    ),
    "ganesh": (
        "Lord Ganesha in a close blessing portrait as a blocked temple path opens into festival light",
        "Ganesha beside one broken obstacle transforming into a clear marigold-lit doorway",
        "One diya-lit modak path leading from deep blue shadow toward Ganesha's golden mandap",
    ),
    "durga": (
        "Maa Durga in a close protective portrait as a dark storm gives way to a crimson-gold sunrise",
        "Durga's trident separating fear-filled shadow from a luminous temple path",
        "One red chunri line leading through darkness toward Durga's protective golden light",
    ),
    "vishnu": (
        "Lord Vishnu in a close blessing portrait as a turbulent cosmic ocean settles into golden calm",
        "Vishnu's conch and chakra framing a clear path from deep blue shadow to Vaikuntha light",
        "One lotus path crossing dark water toward Vishnu's serene golden radiance",
    ),
}


def _deity_key(mission: dict[str, Any]) -> str:
    value = str(mission.get("deity") or "devotional").casefold()
    if "tulsi" in value:
        return "vishnu"
    return next((key for key in _DEITY_MOMENTS if key in value), value)


def _clean_hook(value: Any) -> str:
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    text = re.sub(r"\bPART\s*[12]\b", "", text, flags=re.IGNORECASE).strip(" -|:")
    return " ".join(text.split()[:4])


def usable_story_visual(concept: str) -> bool:
    return bool(str(concept).strip()) and not _GENERIC_PROP.search(str(concept)) and not _SELF_WORSHIP.search(str(concept))


def story_directions(mission: dict[str, Any], brief: dict[str, Any]) -> list[dict[str, str]]:
    key = _deity_key(mission)
    supplied = [str(item).strip() for item in (brief.get("story_moments") or brief.get("visual_moments") or [])]
    moments = [item for item in supplied if usable_story_visual(item)]
    moments.extend(item for item in _DEITY_MOMENTS.get(key, ()) if item not in moments)
    if not moments:
        deity = str(mission.get("deity") or "the deity")
        moments = [f"A close canonical {deity} portrait with one lyric-grounded transformation in a sacred setting"] * 3
    hooks = [_clean_hook(item) for item in (brief.get("hooks") or []) if _clean_hook(item)]
    fallback = _clean_hook(mission.get("display_title") or mission.get("title")) or "दिव्य भक्ति"
    while len(hooks) < 3:
        hooks.append(fallback)
    names = ("Single hero", "Visual contrast", "Clean curiosity")
    return [{"name": names[i], "left_usp": moments[i % len(moments)], "text": hooks[i]} for i in range(3)]


def generation_prompt(mission: dict[str, Any], brief: dict[str, Any]) -> str:
    # New creative briefs must supply source-bound semantic_features (camera,
    # deity_position, story_action, story_prop, copy_zone, palette, layout),
    # semantic_features_evidence and five reviewed history rows before generation.
    # Candidate artwork needs manual semantic approval; the canonical compositor
    # output then needs full-crown/all-faces/large-hook/mobile/distinct QC.
    concepts = story_directions(mission, brief)
    override=brief.get('composition_override')
    if override is not None:
        if not isinstance(override,dict):raise ValueError('Composition override must be an explicit mapping')
        import math
        def bounds(key):
            value=override.get(key)
            if not isinstance(value,(list,tuple)) or len(value)!=4 or any(not isinstance(x,(int,float)) or not math.isfinite(x) for x in value):raise ValueError('Finite normalized composition bounds required')
            x0,y0,x1,y1=value
            if not (0<=x0<x1<=1 and 0<=y0<y1<=1):raise ValueError('Composition bounds outside canvas')
            return value
        deity=bounds('deity_bounds');copy=bounds('copy_bounds')
        if deity[0]<copy[2] and deity[2]>copy[0] and deity[1]<copy[3] and deity[3]>copy[1]:raise ValueError('Copy lane intersects deity bounds')
        for key in ('palette','camera','story_action','copy_background','layout'):
            if not str(override.get(key) or '').strip():raise ValueError('Complete explicit composition override required')
        identity=str(mission.get('visual_consistency_bible') or '')
        if _deity_key(mission)=='shiva':identity+=' All exposed Shiva skin, palms and fingertips stays cool blue.'
        direction=IMAGE_DIRECTION.replace('sapphire, saffron and antique-gold',str(override['palette']))
        return (direction+' CANONICAL IDENTITY: '+identity+' PRIMARY STORY MOMENT: '+concepts[0]['left_usp']+
                '. EXPLICIT COMPOSITION OVERRIDE (authoritative canvas geometry, normalized x/y): deity-safe bounds '+str(deity)+
                '; clean typography bounds '+str(copy)+'. Keep the complete face, crown and held attributes clear of that copy rectangle. '+
                'Camera: '+str(override['camera'])+'. Story action: '+str(override['story_action'])+'. Layout: '+str(override['layout'])+
                '. Copy background: '+str(override['copy_background'])+'. Palette: '+str(override['palette'])+
                '. Supporting story action must remain outside the typography rectangle. This direction changes action and camera, not merely mirroring the previous image. '+
                'Generate artwork only; no lettering, watermark, UI or fake metrics. Actual source anatomy and mobile composition require manual review.')
    if brief.get('composition_family')=='solar_chariot_action':
        if str(mission.get('deity','')).casefold()!='surya':raise ValueError('Solar chariot composition is for Surya only')
        return (IMAGE_DIRECTION+' PRIMARY STORY MOMENT: '+concepts[0]['left_usp']+'. '
            'OWNER COMPOSITION REVISION: An energetic low three-quarter camera views the golden solar chariot '
            'approaching diagonally from the lower left, bringing first morning light into an indigo dawn sky. '
            'Show Surya seated on the chariot with exactly two lotus-holding hands, Aruna clearly driving in front, '
            'and exactly seven separate white horses in a compact readable group. Use a large foreground chariot '
            'wheel and the diagonal motion as the story cue. Keep Surya\'s face recognisable, with a clean-shaven '
            'canonical face and the complete crown comfortably below the top edge. Keep the deity, chariot and '
            'horses within the LEFT 0-52 percent; reserve the RIGHT 55-97 percent as clean dark indigo for very large '
            'Hindi typography. No frontal bust, no giant circular halo filling the frame, no river-valley portrait '
            'poster, no mirror of the previous thumbnail. Use a restrained solar aureole and saffron sunrise rim '
            'light, bold action perspective and clear silhouettes. The chariot is a devotional visual metaphor '
            'for the song\'s renewed morning hope, not a claim that the song narrates a scriptural incident. '
            'Generate artwork only; no lettering, watermark, UI, fake figures or metrics.')
    composition=COMPOSITION_DIRECTION.get(brief.get('composition_family'),'')
    identity=str(mission.get('visual_consistency_bible') or '')
    if _deity_key(mission)=='shiva':
        identity+=' All exposed Shiva skin including palms and fingertips stays cool blue; no pink or flesh-colour patches.'
    return (IMAGE_DIRECTION + " CANONICAL IDENTITY AND MATERIALS: " + identity + " PRIMARY STORY MOMENT: " + concepts[0]["left_usp"] + ". " + composition +
            " LANDSCAPE COMPOSITOR CONTRACT: 16:9 canvas. Keep the complete deity face, crown, body, hands "
            "and held attributes within the LEFT 0-52 percent of the frame; never cross the 52 percent boundary. "
            "The Hindi compositor's copy lane begins at 55 percent and extends to 97 percent of frame width. "
            "Keep that entire right lane low-detail sapphire background, with subdued story setting behind it, "
            "not a second hero, foreground object, bright flame, high-contrast ornament or light beam. "
            "The spiritual consequence must remain readable through depth and lighting without intruding into "
            "the clean copy lane. Preserve the supplied canonical deity identity and correct anatomy. "
            "Generate artwork only: absolutely no lettering, text, logos, hook boxes, dividers or watermarks.")


def apply_to_package(package: dict[str, Any], mission: dict[str, Any], brief: dict[str, Any]) -> dict[str, Any]:
    thumb = package.setdefault("thumbnail", {})
    directions = story_directions(mission, brief)
    thumb.update(
        creative_bible=VERSION,
        required_layout=("One canonical deity close-up on one side; one large lyric-grounded story consequence in "
                         "depth; clean opposite-side Hindi hook lane; bottom-right duration area clear"),
        text=directions[0]["text"],
        max_words=4,
        variants=directions,
        experiment_directions=["Single hero", "Visual contrast", "Clean curiosity", "Structured glow"],
        generation_prompt=generation_prompt(mission, brief),
        canonical_upload="1280x720 only; mobile preview is review-only and must never be uploaded",
    )
    gates = list(thumb.get("quality_gates") or [])
    for gate in ("canonical deity identity and anatomy", "one readable story moment", "no self-worship",
                 "hook clear of deity face/body", "160x90 story test", "preview-only file excluded from upload"):
        if gate not in gates:
            gates.append(gate)
    thumb["quality_gates"] = gates
    package["divya_seo_bible"] = {
        "version": VERSION,
        "title": "primary devotional query plus specific emotional promise; truthful and mobile-readable",
        "description": "natural primary query before the fold, actual chapters, rights/source note, subscribe link",
        "hashtags": "exactly three visible topic-correct hashtags",
        "tags": "topic-correct coverage within YouTube's 500-character field; no cross-deity leakage",
        "thumbnail_pairing": "title states the searchable topic; image and hook deliver the specific story promise",
    }
    return package


def audit_package(package: dict[str, Any]) -> dict[str, Any]:
    thumb = package.get("thumbnail") or {}
    variants = thumb.get("variants") or []
    description = str(package.get("description") or "")
    hashtags = [word for word in description.split() if word.startswith("#")]
    checks = {
        "ares_owner": package.get("owner") == "ARES",
        "echo_handoff": "ECHO" in str(package.get("handoff") or ""),
        "creative_bible": thumb.get("creative_bible") == VERSION,
        "three_story_variants": len(variants) == 3 and all(usable_story_visual(v.get("left_usp", "")) for v in variants),
        "short_hooks": all(1 <= len(str(v.get("text") or "").split()) <= 4 for v in variants),
        "three_visible_hashtags": len(hashtags) == 3,
        "tag_budget": tag_characters(list(package.get("tags") or [])) <= 500,
    }
    return {"ok": all(checks.values()), "checks": checks, "version": VERSION}
