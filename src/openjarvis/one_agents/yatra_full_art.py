"""Full artwork generation for Sonia YATRA. Local processing never draws type."""
import json
import re
from pathlib import Path

from . import thumbnail_text_qc as check


def enabled(pkg, root):
    return (pkg.get("brand") == "sonia_travel_vlogs"
            and pkg.get("content_format", "long_form") == "long_form"
            and (root / "production-plan.json").is_file())


def headline(pkg, hook):
    destination = str(pkg.get("destination") or "").strip()
    title = pkg["recommended_title"]
    place = re.split(r"\s+(?:tour|guide|trip|itinerary|travel|budget|in|from|for)\b|[|:]", destination, flags=re.I)[0]
    # Country-level itinerary headlines can cover multiple cities.
    match = re.search(r"\b\d+\s+days?\s+([A-Za-z]+)\s+itinerary\b", title, re.I)
    if match and match[1].lower() not in {"trip", "travel", "perfect", "budget", "complete", "best"}:
        place = match[1]
    place = place.strip().upper()
    if not place or place in hook.upper() or len(place.split()) > 3 or len(place) > 24:
        return ""
    return place


def brief(pkg, variant, visual, variety, layout, index, script, black=False):
    hook = variant["text"]
    label = headline(pkg, hook)
    words = " ".join(filter(None, (label, hook)))
    side = "LEFT" if layout == "right" else "RIGHT"
    scene = re.split(r"\bText\s*:", visual, flags=re.I)[0].strip()
    scene = re.sub(r"\s+in a balanced split composition", "", scene, flags=re.I)
    direction = (
        "One immersive close action with a dramatic foreground leading into a real destination.",
        "Show the script's decision through contrasting depth and warm/cool light in one scene.",
        "Build suspense with a close reveal of the key experience and a curious glance.",
        "Structured glow. Sculpt the story hero with warm and cool rim lighting against deep shadows.",
    )[index % 4]
    context = " ".join(script)
    if (index == 0 and re.search(r"lake|झील", context, re.I)
            and re.search(r"boat|नाव", context, re.I)
            and re.search(r"lake|झील", scene, re.I)):
        direction = ("Seat Sonia in a vividly painted local wooden boat. Its prow sweeps from bottom "
                     "centre into brilliant turquoise water. Show the actual lakeside skyline in depth. "
                     "Warm temple eaves can frame a corner when relevant. Use a bright unbranded orange "
                     "outdoor jacket against blue water and sky, sunlight catching her hair.")
        if re.search(r"mountain|पहाड़", context, re.I):
            direction += " Keep the mountain ridge visible between face and headline."
    if black:
        direction += " Honour the requested matte black, gold and purple palette."
    lesson = variant.get("art_lesson") or {}
    light = str(lesson.get("lighting") or "clear directional light")[:100]
    return f"""Create ONE finished horizontal 16:9 YouTube thumbnail including all typography, edge to edge.
SONIA STORY-FIRST THUMBNAIL BIBLE. MrBeast-level impact through dramatic scale, close perspective,
saturated controlled colour and one instantly readable travel moment. No generic postcard, calculator,
unverified claim, logo, watermark, collage or tiny icons. This is an illustrative travel guide.
Story context only: {pkg['recommended_title']}. Visual subject: {scene}
Stage: {direction} Camera idea where compatible: {variety['direction']}
Lighting inspiration only: {light}. Keep the face brighter than the background.
CHATGPT IDENTITY CONTRACT. Reference photos show the same adult Sonia. Show her once on the {layout.upper()},
chest up, participating naturally. Match facial geometry, eyes, forehead, nose, jaw, age, skin tone,
full wavy hair volume, neck and shoulder proportions. Use a naturally expressive curious smile.
Reference is for identity only. Change clothing to a fresh contrasting travel outfit, pose and surroundings.
Soft facial key, catchlights, natural texture, clean blemishes. No static railing pose,
no portrait card, frame, border, arch or split panels. Keep hands natural.
Render ONLY this exact lettering in this order: {json.dumps(words, ensure_ascii=False)}
{f'First line {label} is the huge bold destination headline.' if label else ''}
Hook: {hook} Use 1–2 lines, oversized punchy condensed lettering with depth and strong dark shadows.
Use white, lemon yellow and one contrasting accent on the payoff. Vary letter angles and visual rhythm
to suit the scene. Integrate typography directly into the composition on the {side} half.
Keep letters within 55% width from that side, 5% safe inset on all edges. Leave the face and action clear.
Check exact spelling, punctuation, no other words even on clothes, and readability at 160x90.""", words


def finish(source, target, words, side):
    check.normalize_canvas(Path(source), target)
    result = check.verify_rendered(target, words, side=side)
    result["qc"]["typography"] = "chatgpt_integrated"
    return result
