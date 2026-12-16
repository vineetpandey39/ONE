"""Story-led Sonia composition planning; no paid retries or identity changes."""
import json
import re

VERSION = "sonia-story-variety-v1"
FAMILIES = {
    "immersive_experience": "Integrate Sonia naturally into one experience already described in the approved story; foreground setting, middle-ground hero and destination depth.",
    "environmental_closeup": "Use an intimate environmental close-up with the approved story action prominent behind or beside Sonia; avoid a pasted portrait and tourism postcard.",
    "foreground_story": "Make one truthful story-specific object or experience dominate the foreground, with Sonia and the setting at natural relative scale.",
    "decision_depth": "Show the approved choice through foreground versus background depth in one coherent scene, without boxed panels or a generic versus template.",
    "consequence_scene": "Stage the specific decision or consequence from the brief as one readable scene; invent no danger, offer or personal visit.",
    "journey_perspective": "Use the actual journey's vehicle or setting at bold perspective, with Sonia naturally situated at a credible scale; no route-map shorthand.",
}


def plan(title, visual, history=(), variant_index=0, content_format="long_form"):
    story = f"{title} {visual}"
    words = story.casefold()
    if re.search(r"\b(vs|versus|choose|choice|or|comparison)\b", words):
        pool = ["decision_depth", "consequence_scene", "foreground_story", "environmental_closeup"]
    elif re.search(r"\b(train|flight|road|journey|transport|airport)\b", words):
        pool = ["journey_perspective", "foreground_story", "immersive_experience", "environmental_closeup"]
    else:
        pool = ["immersive_experience", "environmental_closeup", "foreground_story", "consequence_scene"]
    recent = [r.get("variety", {}).get("family") for r in history[:3]]
    fresh = [f for f in pool if f not in recent]
    ordered = fresh + [f for f in pool if f not in fresh]
    family = ordered[variant_index % len(ordered)]
    return {"policy": VERSION, "family": family, "content_format": content_format,
            "direction": FAMILIES[family], "recent_families": recent,
            "story": story, "repeat_policy": "Prefer unseen recent compositions; preserve completed generations and explicit editorial choices."}


def saved_plan(path, **kwargs):
    """Freeze direction for the same story across retries; never regenerate to rotate."""
    story = f"{kwargs['title']} {kwargs['visual']}"
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))
        if saved.get("story") == story and saved.get("policy") == VERSION:
            return saved
    except (OSError, ValueError):
        pass
    value = plan(**kwargs)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    return value


def prompt(value):
    return ("\nSTORY-LED VARIETY: " + value["direction"] +
            " This changes staging, camera perspective and visual hierarchy, not merely host side, font or colour. "
            "Use only elements supported by the current story. Do not copy Maldives, Goa, or any previous scene. "
            "MrBeast story-first energy stays: one clear visual sentence, bold scale, depth and mobile readability. "
            "Black editorial is optional, never a universal template. Layout variation must obey the assigned "
            "text lane and format safe zones. Preserve Sonia's exact facial anatomy, age, hair volume and "
            "head-neck-body proportions. Use only the approved story gesture with natural hands; never freeze the reference pose when it contradicts that story action. Never alter identity for novelty. "
            "Keep natural acne cleanup and bright facial lighting in the existing finishing step.")
