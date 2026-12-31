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
Soft bright facial midtones, catchlights, natural skin texture. Clean temporary blemishes on
both cheeks including her right cheek. Preserve facial geometry, hair volume and individual strands.
When a clear daytime sky is part of the scene, use a rich cobalt-blue gradient with bright horizon.
Keep sunsets, night scenes and indoor settings true to the story. No static railing pose,
no portrait card, frame, border, arch or split panels. For visible hands show a continuous forearm, wrist and palm with natural joints,
one opposing thumb and four correctly spaced fingers per hand. Respect natural occlusion.
Trace the arm from her shoulder to establish anatomical left or right before posing a hand.
Size visible hands relative to the same adult face, shoulder width and camera depth.
Allow natural foreshortening of curled fingers. Keep wrist width and forearm taper continuous
through the cuff. No child-sized hands, balloon hands or pinched wrists. Preserve head size.
Plan the reach from shoulder to elbow to wrist before placing fingers. If the shoulder
is behind a door jamb, keep that arm inside, naturally lowered or holding a backpack
strap near the chest. Never force a grip across a barrier. Use a rail only when easily
reachable with a neutral wrist. Do not prescribe a universal thumb direction.
For grips, fingers curl around the actual edge with contact shadows, thumb on the opposing
surface, wrist aligned with the sleeve. No fused, duplicated, floating or intersecting digits.
Leave room for the entire interaction inside the frame or keep unnecessary hands out of view.
Render ONLY this exact lettering in this order: {json.dumps(words, ensure_ascii=False)}
{f'First line {label} is the huge bold destination headline.' if label else ''}
Hook: {hook} Use 1–2 lines, oversized punchy condensed lettering with depth and strong dark shadows.
Use white, lemon yellow and one contrasting accent on the payoff. Vary letter angles and visual rhythm
to suit the scene. Integrate typography directly into the composition on the {side} half.
Keep letters within 55% width from that side, 5% safe inset on all edges. Leave the face and action clear.
Check exact spelling, punctuation, no other words even on clothes, and readability at 160x90.""", words


def scale_review(target, words, side, result):
    """Require two independent scale measurements and an exact blind transcript."""
    from tempfile import TemporaryDirectory
    from PIL import Image
    qc = result['qc']
    if not qc.get('ocr_tokens') or qc['ok'] or qc.get('spelling_exact') or qc.get('inside_text_zone') or not qc.get('readable'):
        return result
    with TemporaryDirectory() as folder, Image.open(target) as image:
        checks = []
        for width in (480, 800):
            probe = Path(folder)/'probe.png'
            image.resize((width, width*9//16)).save(probe)
            layout = check.read_layout(probe)
            row = check.verify_rendered(target, words, side=side, reader=lambda _:layout)['qc']
            if not row['ok']:
                return result
            checks.append(row)
    readback = transcribe(target)
    if ' '.join(' '.join(readback['lines']).upper().split()) != ' '.join(words.upper().split()):
        return result
    result['qc'] = dict(checks[-1], native_ocr=qc, scaled_ocr=checks, blind_readback=readback,
                        typography='chatgpt_integrated')
    return result


def finish(source, target, words, side):
    check.normalize_canvas(Path(source), target)
    result = check.verify_rendered(target, words, side=side)
    qc = result["qc"]
    qc["typography"] = "chatgpt_integrated"
    # Display type can defeat Windows OCR. A second reader can resolve spelling only.
    if (not qc["spelling_exact"] and qc.get("inside_text_zone") and qc.get("readable")
            and qc.get("side") == side and qc.get("under_2mb") and qc.get("size") == [1280, 720]):
        qc["windows_spelling_exact"] = False
        try:
            qc["blind_readback"] = transcribe(target)
            visible = " ".join(qc["blind_readback"]["lines"])
            normalize = lambda s: " ".join(s.upper().split())
            if normalize(visible) == normalize(words):
                qc["ok"] = qc["spelling_exact"] = True
        except (StopIteration, OSError, ValueError, KeyError, RuntimeError, TypeError) as exc:
            qc["readback_error"] = str(exc)[:180]
    return scale_review(target, words, side, result)


def transcribe(path):
    """Independent blind read. Never pass expected copy or source title to the verifier."""
    import urllib.request
    from . import local_llm, sonia_thumbnail_review as vision

    names = local_llm.installed()
    model = next(n for n in ("ministral-3:3b", "qwen3.5:9b") if n in names)
    body = dict(model=model, stream=False, think=False, format="json", keep_alive=0,
                options=local_llm.options(0, 4096, num_predict=160),
                messages=[dict(role="user", images=[vision._image(path)],
                               content='Transcribe all visible lettering from top to bottom verbatim. '
                                       'Include every digit and punctuation. Do not correct spelling. '
                                       'Return JSON {"lines":["first line","second line"]}.')])
    from openjarvis.one_agents import render_priority
    render_priority.require_available()
    req = urllib.request.Request(local_llm.OLLAMA + "/api/chat", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=90) as response:
        lines = json.loads(json.load(response)["message"]["content"])["lines"]
    if not isinstance(lines, list) or not all(isinstance(x, str) for x in lines):
        raise ValueError("missing readback")
    return {"model": model, "lines": lines}
