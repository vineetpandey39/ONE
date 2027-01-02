"""ARES's autonomous Sonia thumbnail: portrait -> ChatGPT background (LAO) -> exact hook text -> 1280x720.

Everything topic-specific arrives in the SEO package; this module only runs the steps and keeps a
receipt. A failure is returned, never raised, so the upload gate can decide what a missing
thumbnail means instead of the whole ARES job dying.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import time
from pathlib import Path
from typing import Any, Callable, Iterable

from openjarvis.one_agents import sonia_thumbnail_bible, thumbnail_compose, thumbnail_retouch
from openjarvis.one_agents.sonia_thumbnail_review import review_candidates as review_thumbnail_candidates

PROCESS = "Sonia YATRA - Thumbnail"
TERMINAL = {"Successful", "Failed", "Stopped", "Cancelled", "Faulted"}
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png"}
UNSAFE_STANDALONE_ROUTE_CLAIMS = {
    "DIRECT", "DIRECT FLIGHT", "NONSTOP", "NON STOP", "NON-STOP", "NEW ROUTE",
}
DEFAULT_THUMBNAIL_STYLE = "editorial_destination"
BLACK_DUAL_COLOUR_STYLE = "black_dual_colour"
THUMBNAIL_STYLE_ALIASES = {
    "": DEFAULT_THUMBNAIL_STYLE,
    "default": DEFAULT_THUMBNAIL_STYLE,
    "editorial": DEFAULT_THUMBNAIL_STYLE,
    "editorial_destination": DEFAULT_THUMBNAIL_STYLE,
    "black": BLACK_DUAL_COLOUR_STYLE,
    "black_background": BLACK_DUAL_COLOUR_STYLE,
    "black_dual_color": BLACK_DUAL_COLOUR_STYLE,
    "black_dual_colour": BLACK_DUAL_COLOUR_STYLE,
}

EXPERIMENT_FORMATS = (
    {"name": "Single hero", "sonia_expression": "preserve the source portrait expression exactly",
     "posture": "natural posture for the approved story action; preserve head-neck-body proportions", "gesture": "only the approved story gesture, with natural anatomically correct hands",
     "composition": "one oversized story object in the protected centre lane; no decorative objects",
     "primary_colour": [255, 255, 255], "accent_colour": [255, 214, 0],
     "typography": "outline", "vertical_anchor": "adaptive"},
    {"name": "Visual contrast", "sonia_expression": "preserve the source portrait expression exactly",
     "posture": "natural posture for the approved story action; preserve head-neck-body proportions", "gesture": "only the approved story gesture, with natural anatomically correct hands",
     "composition": "one simple visual contrast using only truthful story elements; hero remains unobstructed",
     "primary_colour": [255, 255, 255], "accent_colour": [255, 64, 48],
     "typography": "outline", "vertical_anchor": "top"},
    {"name": "Clean curiosity", "sonia_expression": "preserve the source portrait expression exactly",
     "posture": "natural posture for the approved story action; preserve head-neck-body proportions", "gesture": "only the approved story gesture, with natural anatomically correct hands",
     "composition": "one curiosity object at large scale with a clean silhouette and no collage",
     "primary_colour": [255, 255, 255], "accent_colour": [178, 126, 255],
     "typography": "minimal", "vertical_anchor": "middle"},
    {"name": "Structured glow", "sonia_expression": "preserve the source portrait expression exactly",
     "posture": "natural posture for the approved story action; preserve head-neck-body proportions", "gesture": "only the approved story gesture, with natural anatomically correct hands",
     "composition": "one central structured proof with a clear progression; use a route only when the story itself is a route or itinerary",
     "primary_colour": [255, 255, 255], "accent_colour": [255, 214, 0],
     "typography": "outline", "vertical_anchor": "adaptive", "format_key": "structured_glow"},
)


def structured_glow_prompt(variant: dict[str, Any]) -> str:
    """Fourth ChatGPT direction: the owner's approved dark/fade visual family.

    The structure follows the actual story. An itinerary may use a grounded route,
    while a rule change or comparison must use its truthful steps or contrasts and
    must never inherit an irrelevant flight arc or map.
    """
    if variant.get("format_key") != "structured_glow":
        return ""
    return (
        "\n\nFOURTH VARIANT — STRUCTURED GLOW (mandatory): Use a deep near-black/navy background with "
        "three restrained depth fades: soft navy behind the hook lane, a warm amber bloom behind the central "
        "story proof, and a subtle cyan/teal separation light behind Sonia. Keep roughly 70 percent of the "
        "background dark and uncluttered; no heavy glow stacks or decorative collage. Turn the approved story "
        "into one instantly readable structured visual. If and only if the title/brief is an itinerary or route, "
        "show a grounded destination/route progression with a few large nodes and recognizable verified stops. "
        "Otherwise depict one truthful visual contrast or consequence from the story, staged as part of the scene. "
        "Never invent geography, prices, documents, steps or guarantees. Do not use an airplane or connecting-flight "
        "arc unless the approved story is specifically about a flight. Preserve the clean deterministic text lane."
    )


def _local_fallback_base(portrait: Path, destination: str, out: Path) -> Path:
    """Create a zero-cost, deterministic thumbnail base when ChatGPT image credits are unavailable.

    ChatGPT remains the primary art director.  This fallback keeps the pipeline shippable: Sonia
    stays on the right, the left remains clean for the exact hook, and the destination palette is
    derived from the destination name so consecutive videos do not all look identical.
    """
    from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageOps

    seed = hashlib.sha256(destination.encode("utf-8")).digest()
    accent = (80 + seed[0] % 140, 70 + seed[1] % 130, 70 + seed[2] % 150)
    canvas = Image.new("RGB", thumbnail_compose.SIZE, (10, 19, 36))
    draw = ImageDraw.Draw(canvas)
    for x in range(canvas.width):
        t = x / max(1, canvas.width - 1)
        colour = tuple(int((1 - t) * c + t * a) for c, a in zip((10, 19, 36), accent))
        draw.line((x, 0, x, canvas.height), fill=colour)
    # Large soft destination-colour shapes add depth without pretending to be evidence footage.
    glow = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse((570, -150, 1190, 470), fill=(*accent, 135))
    gd.ellipse((710, 300, 1390, 920), fill=(255, 196, 64, 75))
    canvas = Image.alpha_composite(canvas.convert("RGBA"), glow.filter(ImageFilter.GaussianBlur(55)))

    person = ImageOps.exif_transpose(Image.open(portrait)).convert("RGB")
    person = ImageEnhance.Contrast(person).enhance(1.05)
    target_h = 660
    person.thumbnail((570, target_h), Image.Resampling.LANCZOS)
    mask = Image.new("L", person.size, 0)
    md = ImageDraw.Draw(mask)
    md.rounded_rectangle((0, 0, person.width - 1, person.height - 1), radius=55, fill=255)
    mask = mask.filter(ImageFilter.GaussianBlur(2))
    x = canvas.width - person.width - 22
    y = canvas.height - person.height
    shadow = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    shadow.paste((0, 0, 0, 170), (x + 12, y + 16, x + person.width + 12, y + person.height + 16), mask)
    canvas = Image.alpha_composite(canvas, shadow.filter(ImageFilter.GaussianBlur(16)))
    canvas.paste(person.convert("RGBA"), (x, y), mask)
    out.parent.mkdir(parents=True, exist_ok=True)
    canvas.convert("RGB").save(out, "PNG", optimize=True)
    return out


def pick_portrait(library: Path, seed: str, recent: list[str] | None = None) -> Path:
    """An approved portrait (portraits.json "preferred"), the one used least recently by earlier videos first;
    otherwise the sharpest-looking large image. Raises if the library has nothing usable.

    With one approved photo every thumbnail had the same face and pose (Vietnam and Air France, 2026-10-09). The
    Chairman approved more, and they now rotate: never-used first, then the one used longest ago."""
    from PIL import Image

    files = sorted(p for p in library.glob("*") if p.suffix.lower() in IMAGE_SUFFIXES) if library.is_dir() else []
    if not files:
        raise RuntimeError(f"No Sonia portraits in {library}")
    config = library / "portraits.json"
    if config.is_file():
        preferred = [library / n for n in json.loads(config.read_text(encoding="utf-8")).get("preferred", [])]
        preferred = [p for p in preferred if p.is_file()]
        if preferred:
            order = [Path(r).name for r in (recent or [])]  # most recent first
            # Receipts live in different roots for long-form YATRA and VISTA,
            # and concurrent jobs choose before either receipt exists. Keep a
            # tiny global claim ledger beside the approved portraits so both
            # agents rotate one shared pool rather than converging on the same
            # last image. The exclusive lock makes simultaneous claims safe.
            ledger_path = library / "portrait-usage.json"
            lock_path = library / ".portrait-usage.lock"
            fd = None
            for _ in range(100):
                try:
                    fd = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                    break
                except FileExistsError:
                    try:
                        if time.time() - lock_path.stat().st_mtime > 30:
                            lock_path.unlink(missing_ok=True)
                    except OSError:
                        pass
                    time.sleep(0.02)
            if fd is None:
                raise RuntimeError("Sonia portrait rotation ledger is busy")
            os.close(fd)
            try:
                try:
                    ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    ledger = {}
                # A retry of the same video must preserve its identity source;
                # rotation is across different videos, not across attempts.
                prior = next((library / name for name, usage in ledger.items()
                              if usage.get("seed") == seed[:160] and (library / name) in preferred), None)
                if prior is not None:
                    return prior
                tie = int(hashlib.sha256(seed.encode()).hexdigest(), 16)

                def rank(path: Path) -> tuple[int, int, float, int]:
                    usage = ledger.get(path.name) or {}
                    # A current video receipt is stronger than an old claim;
                    # otherwise least claimed, least recently claimed wins.
                    recent_penalty = len(order) - order.index(path.name) if path.name in order else 0
                    return (recent_penalty, int(usage.get("count") or 0),
                            float(usage.get("last_used") or 0),
                            (tie + preferred.index(path)) % len(preferred))

                chosen = min(preferred, key=rank)
                usage = ledger.get(chosen.name) or {}
                ledger[chosen.name] = {"count": int(usage.get("count") or 0) + 1,
                                       "last_used": time.time(), "seed": seed[:160]}
                tmp = ledger_path.with_suffix(".tmp")
                tmp.write_text(json.dumps(ledger, indent=2), encoding="utf-8")
                tmp.replace(ledger_path)
                return chosen
            finally:
                lock_path.unlink(missing_ok=True)

    def score(path: Path) -> int:
        with Image.open(path) as im:
            return min(im.size)

    return max(files, key=score)


REFERENCE_SHEET_NOTE = (
    "\n\nREFERENCE SHEET (mandatory): the attached image holds two photos of the SAME woman, Sonia. Take her face "
    "exactly from the close-up on the RIGHT panel: eye shape, nose, lips, jawline, cheeks, eyebrows, skin tone and "
    "age. Take her hair and outfit from the LEFT panel. Show her ONCE in the thumbnail, never twice, and never "
    "invent or beautify facial features. Remove only temporary acne/blemishes; keep natural pores and every "
    "permanent facial feature unchanged.")
FACE_MIN_PIXELS = 220  # a face smaller than this in its photo is too few pixels for the image model to copy


def _faces(path: Path) -> tuple[Any, list[tuple[int, int, int, int]]]:
    """(RGB image, face boxes largest first). No detector or no face -> empty list, never an error."""
    from PIL import Image, ImageOps
    image = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
    try:
        import cv2
        import numpy as np
        detector = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
        gray = cv2.cvtColor(np.array(image), cv2.COLOR_RGB2GRAY)
        boxes = detector.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=6, minSize=(40, 40))
        return image, sorted((tuple(int(v) for v in b) for b in boxes), key=lambda b: -b[3])
    except Exception:  # noqa: BLE001 - no OpenCV: fall back to the photo's upper middle
        return image, []


def _crop_around(image: Any, face: tuple[int, int, int, int] | None, *, wide: float, up: float, down: float,
                 height: int = 1024) -> Any:
    from PIL import Image
    if face:
        x, y, w, h = face
        cx = x + w / 2
        box = (max(0, int(cx - wide * w / 2)), max(0, int(y - up * h)),
               min(image.width, int(cx + wide * w / 2)), min(image.height, int(y + down * h)))
    else:
        box = (int(image.width * 0.1), 0, int(image.width * 0.9), int(image.height * 0.6))
    crop = image.crop(box)
    scale = height / crop.height
    return crop.resize((max(1, round(crop.width * scale)), height), Image.LANCZOS)


def reference_sheet(portrait: Path, library: Path, out: Path, *, always_anchor: bool = False, body_anchor: str = "") -> dict[str, Any]:
    """What ChatGPT sees as Sonia: the chosen photo cropped to head and shoulders, plus her clearest close-up.

    Air France, 2026-10-09: the chosen photo was full-length, Sonia's face was 81 px of a 1310 px image, and
    ChatGPT invented a different face. A photo whose face is under FACE_MIN_PIXELS gets a second panel with the
    approved portrait whose face is largest, and the prompt takes the face from it.

    always_anchor adds that close-up even when the chosen face is large (VISTA, 2026-11-03: a single casual kitchen
    photo in harsh light gave ChatGPT nothing steady to hold and the UK visa thumbnail "did not look like Sonia
    from any angle"). The close-up comes from a different approved photo than the chosen one."""
    from PIL import Image
    image, faces = _faces(portrait)
    left = _crop_around(image, faces[0] if faces else None, wide=3.4, up=1.0, down=3.2)
    panels = [left]
    if always_anchor or not faces or faces[0][3] < FACE_MIN_PIXELS:
        anchors = []
        config = library / "portraits.json"
        names = json.loads(config.read_text(encoding="utf-8")).get("preferred", []) if config.is_file() else []
        if always_anchor:
            names = [n for n in names if (library / n).resolve() != Path(portrait).resolve()]
        for candidate in [library / n for n in names if (library / n).is_file()]:
            c_image, c_faces = _faces(candidate)
            if c_faces and c_faces[0][3] >= FACE_MIN_PIXELS:
                anchors.append((c_faces[0][3], c_image, c_faces[0]))
        if anchors:
            _, a_image, a_face = max(anchors, key=lambda a: a[0])
            panels.append(_crop_around(a_image, a_face, wide=1.9, up=0.55, down=1.45))
    if body_anchor:
        approved = json.loads((library / "portraits.json").read_text(encoding="utf8"))["preferred"]
        if body_anchor not in approved or len(panels) != 2:
            raise ValueError("VISTA needs an approved standing portrait and a separate face close-up")
        standing, boxes = _faces(library / body_anchor)
        if not boxes or boxes[0][1] + 4 * boxes[0][3] > standing.height:
            raise ValueError("VISTA standing reference lacks a clear head-to-torso view")
        panels.insert(1, _crop_around(standing, boxes[0], wide=5.0, up=0.8, down=5.5))
    gap = 16
    sheet = Image.new("RGB", (sum(p.width for p in panels) + gap * (len(panels) - 1), 1024), (255, 255, 255))
    x = 0
    for panel in panels:
        sheet.paste(panel, (x, 0))
        x += panel.width + gap
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out, "JPEG", quality=92)
    return {"path": str(out), "panels": len(panels), "face_pixels": faces[0][3] if faces else 0}


def place_approved_portrait(generated: Path, portrait: Path, library: Path, out: Path, *,
                            layout: str, variant_index: int = 0) -> dict[str, Any]:
    """Place an approved real photo of Sonia over the generated host lane.

    We do not ask a generative model to redraw a real host anymore.  The model
    supplies only destination art; this deterministic finish uses source photo
    pixels for Sonia's complete head/upper body.  A soft split, inset card and
    editorial arch provide three layouts without changing her anatomy.
    """
    from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps

    if layout not in ("left", "right"):
        raise ValueError("portrait layout must be left or right")
    source_image, source_faces = _faces(portrait)
    source_path = portrait
    if not source_faces or source_faces[0][3] < FACE_MIN_PIXELS // 2:
        config = library / "portraits.json"
        names = json.loads(config.read_text(encoding="utf-8")).get("preferred", []) if config.is_file() else []
        anchors = []
        for candidate in [library / name for name in names if (library / name).is_file()]:
            image, faces = _faces(candidate)
            if faces:
                anchors.append((faces[0][3], candidate, image, faces[0]))
        if not anchors:
            raise RuntimeError("approved portrait library has no detectable identity face")
        _pixels, source_path, source_image, source_face = max(anchors, key=lambda row: row[0])
    else:
        source_face = source_faces[0]

    canvas = thumbnail_compose._cover(ImageOps.exif_transpose(Image.open(generated)).convert("RGB"))
    # Erase the provider's entire reserved host lane even if it ignored the
    # background-only prompt.  Rebuild that lane from adjacent destination
    # pixels before the real photo is placed, so no synthetic face, hand or
    # body can remain around an inset portrait card.
    host_width = 460
    host_left = 0 if layout == "left" else thumbnail_compose.SIZE[0] - host_width
    sample_box = ((host_width, 0, host_width * 2, thumbnail_compose.SIZE[1]) if layout == "left"
                  else (thumbnail_compose.SIZE[0] - host_width * 2, 0,
                        thumbnail_compose.SIZE[0] - host_width, thumbnail_compose.SIZE[1]))
    neutral_lane = canvas.crop(sample_box).filter(ImageFilter.GaussianBlur(16))
    canvas.paste(neutral_lane, (host_left, 0))
    # Crop around the detected source face without resizing it non-uniformly.
    portrait_crop = _crop_around(source_image, source_face, wide=2.8, up=0.72, down=3.0, height=960)
    mode = max(0, int(variant_index)) % 3
    if mode == 0:  # cinematic full-height split
        width, height, top, radius = 460, 720, 0, 0
    elif mode == 1:  # editorial inset card
        width, height, top, radius = 410, 650, 35, 34
    else:  # tall arch/card, visibly different from the full split
        width, height, top, radius = 430, 680, 20, 96
    left = 0 if layout == "left" else thumbnail_compose.SIZE[0] - width
    if mode == 1:
        left += 22 if layout == "left" else -22
    fitted = ImageOps.fit(portrait_crop, (width, height), method=Image.Resampling.LANCZOS,
                          centering=(0.5, 0.42))
    mask = Image.new("L", (width, height), 255 if radius == 0 else 0)
    if radius:
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, width - 1, height - 1), radius=radius, fill=255)
    # Feather only the inside edge so the photo reads as intentional editorial
    # compositing, while the face itself remains untouched source pixels.
    feather = Image.new("L", (width, height), 255)
    fd = ImageDraw.Draw(feather)
    edge = 24
    for index in range(edge):
        value = round(255 * (index + 1) / edge)
        x = width - edge + index if layout == "left" else edge - index - 1
        fd.line((x, 0, x, height), fill=value)
    if radius:
        mask = ImageChops.multiply(mask, feather)
    else:
        mask = feather
    shadow = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    shadow_mask = mask.filter(ImageFilter.GaussianBlur(14))
    shadow.paste((0, 0, 0, 150), (left + (8 if layout == "left" else -8), top + 8), shadow_mask)
    composed = Image.alpha_composite(canvas.convert("RGBA"), shadow)
    composed.paste(fitted.convert("RGBA"), (left, top), mask)
    if radius:
        border = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
        box = (left, top, left + width - 1, top + height - 1)
        ImageDraw.Draw(border).rounded_rectangle(box, radius=radius, outline=(255, 255, 255, 210), width=4)
        composed = Image.alpha_composite(composed, border)
    out.parent.mkdir(parents=True, exist_ok=True)
    composed.convert("RGB").save(out, "PNG", optimize=True)
    return {"path": str(out), "mode": "approved_source_portrait_pixels",
            "source": str(source_path), "source_face": list(source_face),
            "layout": layout, "portrait_frame": ("split", "inset", "arch")[mode]}


def thumbnail_history(asset_root: Path, exclude: Path | None = None, *,
                      brand: str | None = None, content_format: str | None = None) -> list[dict[str, Any]]:
    """Earlier thumbnails, newest first, including the winning direction and requested style."""
    rows = []
    for folder in asset_root.iterdir() if asset_root.is_dir() else []:
        if not folder.is_dir() or folder.name.startswith("_") or (exclude and folder.resolve() == exclude.resolve()):
            continue
        for name in ("thumbnail-experiment.json", "thumbnail-receipt.json"):
            receipt = folder / "thumbnail" / name
            if receipt.is_file():
                try:
                    data = json.loads(receipt.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    continue
                declared_brand = data.get('brand') or data.get('creative_owner')
                if brand and declared_brand and declared_brand != brand:
                    continue
                if content_format == 'long_form' and (data.get('layout') == 'vertical'
                                                       or folder.name.startswith('vista-')
                                                       or data.get('content_format') == 'short'):
                    continue
                rows.append((receipt.stat().st_mtime, {
                    "layout": data.get("layout") or "right",
                    "portrait": data.get("portrait") or "",
                    "direction": data.get("winner") or data.get("variant") or "",
                    "style": data.get("style") or DEFAULT_THUMBNAIL_STYLE,
                    "typography": data.get("typography") or "outline",
                    "variety": data.get("variety") or {},
                }))
                break
    return [row for _, row in sorted(rows, key=lambda r: r[0], reverse=True)]


def next_layout(history: list[dict[str, Any]]) -> str:
    """Which side Sonia stands on: the opposite of the last video, so consecutive thumbnails never mirror."""
    last = history[0]["layout"] if history else "left"
    return "left" if last == "right" else "right"


LAYOUT_SWAPS = (
    ("Sonia as a large close-up on the RIGHT", "Sonia as a large close-up on the LEFT"),
    ("LEFT 0-38 percent is a low-detail, high-contrast hook zone; CENTRE 38-66 percent contains one large, "
     "unobstructed hero proof of the story ({left_usp}); RIGHT 66-100 percent contains Sonia",
     "RIGHT 62-100 percent is a low-detail, high-contrast hook zone; CENTRE 34-62 percent contains one large, "
     "unobstructed hero proof of the story ({left_usp}); LEFT 0-34 percent contains Sonia"),
    ("Keep the LOWER-LEFT portion of the LEFT 0-38 percent clean",
     "Keep the LOWER-RIGHT portion of the RIGHT 62-100 percent clean"),
    ("inside that lower-left text-safe area", "inside that lower-right text-safe area"),
)


def layout_prompt(template_text: str, layout: str) -> str:
    """The prompt's composition for Sonia on `layout`; the stored template is written for Sonia on the right."""
    if layout == "right":
        return template_text
    for old, new in LAYOUT_SWAPS:
        template_text = template_text.replace(old, new)
    return template_text


def requested_thumbnail_style(thumb: dict[str, Any]) -> str:
    """Resolve an explicit thumbnail style; black is never an automatic default."""
    requested = str(thumb.get("requested_style") or "").strip().casefold().replace("-", "_").replace(" ", "_")
    if requested not in THUMBNAIL_STYLE_ALIASES:
        raise RuntimeError(f"Unsupported thumbnail requested_style: {requested}")
    return THUMBNAIL_STYLE_ALIASES[requested]


BLACK_VARIANT_PALETTES = (
    ("restrained amber/gold story light", "cool cyan/blue separation light"),
    ("deep crimson/magenta story light", "restrained teal separation light"),
    ("electric lime/chartreuse story light", "controlled violet/indigo separation light"),
)


def style_prompt(style: str, recent: list[dict[str, Any]], variant_index: int = 0) -> str:
    """Provider direction for the selected style while keeping premium black layouts opt-in."""
    if style == BLACK_DUAL_COLOUR_STYLE:
        story_light, separation_light = BLACK_VARIANT_PALETTES[
            max(0, int(variant_index)) % len(BLACK_VARIANT_PALETTES)
        ]
        return (
            "\n\nEXPLICIT USER STYLE: Use a predominantly matte-black background with one "
            f"{story_light} on the left and one {separation_light} on Sonia at the right. "
            "Keep the route or destination proof large and simple, preserve the clean text lane, and avoid "
            "turning the frame into a full scenic collage. This premium black dual-colour treatment was "
            "explicitly requested for this video. This palette is mandatory for this experiment variant; "
            "do not substitute the amber/orange plus cyan/blue palette from another variant."
        )
    recent_styles = [str(row.get("style") or "") for row in recent[:2]]
    return (
        "\n\nSTYLE POLICY: Use a topic-led editorial destination background. Do not use the matte-black "
        "dual-colour treatment unless requested_style=black_dual_colour is explicitly present in the approved "
        "thumbnail package. Make the story object, lighting geometry and depth arrangement visibly different "
        "from the two most recent thumbnails; changing only hook text, feathering or accent colour is not enough. "
        f"Recent style receipts: {recent_styles or ['none']}."
    )


def _find_artifact(roots: Iterable[Path], lao_job: str, filename: str) -> Path | None:
    for root in roots:
        for folder in ("artifacts", "artifacts-02", "artifacts-studio"):
            candidate = root / folder / lao_job / filename
            if candidate.is_file() and candidate.stat().st_size > 10_000:
                return candidate
    return None


def experiment_variants(thumb: dict[str, Any]) -> list[dict[str, Any]]:
    """Return four distinct identity-safe creative directions.

    ARES's SEO model may supply one or several hooks.  The visual experiment is
    deliberately fixed at four so the owner's structured-glow family is tested
    alongside the original three rather than replacing them.
    """
    supplied = thumb.get("variants") or []
    anchor = supplied[0] if supplied else {}
    # A short claim word can outscore the truthful route because it is larger.
    # Prefer a supplied neutral origin/destination hook whenever another
    # direction says only DIRECT/NONSTOP/NEW ROUTE.  The route is already part
    # of the approved package; this does not infer or invent geography.
    neutral_route = next((str(v.get("text") or "").strip() for v in supplied
                          if "→" in str(v.get("text") or "")
                          or " TO " in str(v.get("text") or "").upper()), "")
    variants = []
    for index, fmt in enumerate(EXPERIMENT_FORMATS):
        source = supplied[index] if index < len(supplied) else anchor
        text = str(source.get("text") or anchor.get("text") or thumb.get("text") or "WORTH IT?").strip()
        concept = str(source.get("left_usp") or anchor.get("left_usp") or "")
        explicit = sonia_thumbnail_bible.explicit_hook(concept)
        if explicit and sonia_thumbnail_bible.usable_hook(explicit):
            text = explicit
        if neutral_route and text.upper() in UNSAFE_STANDALONE_ROUTE_CLAIMS:
            text = neutral_route
        # Reserve the measured lane before generation. Keep the full approved
        # meaning; calendar words must never win merely because they fit.
        candidates = [text] + [str(v.get('text') or '').strip() for v in supplied]
        # Only reuse hooks supplied for this episode. A precise approved
        # concept still wins, including a sentence ending in a full stop.
        candidates.extend(sonia_thumbnail_bible.explicit_hook(str(v.get('left_usp') or '')) for v in supplied)
        candidates.append(str(thumb.get('text') or '').strip())
        fit = next(((candidate, zone, minimum)
                    for candidate in candidates if sonia_thumbnail_bible.hook_matches_story(candidate, concept)
                    for zone, minimum in ((0.38, 96), (0.38, 84), (0.44, 96), (0.44, 84), (0.48, 84))
                    if thumbnail_compose.fits(candidate, text_zone=zone, min_font=minimum,
                                              typography=fmt['typography'], max_words=4)), None)
        if fit:
            text, text_zone, minimum = fit
        else:
            # Return a plan-stage problem before any paid image request.
            raise ValueError('No readable story hook; supply a complete 1-4 word hook, not a date-only label')
        variants.append({**source, **fmt,
                         "left_usp": source.get("left_usp") or anchor.get("left_usp") or "destination context",
                         "text": text, 'text_zone': text_zone, 'min_font': minimum,
                         'max_words': 4, 'creative_owner': sonia_thumbnail_bible.BRAND})
    return variants


def promote_editorial_approval(root: Path, source: Path, *, approved_by: str,
                               note: str = "") -> dict[str, Any]:
    """Make a user's chosen thumbnail the hash-bound canonical ARES winner.

    The source stays in the video's thumbnail folder.  ARES normalises it to
    YouTube's 1280x720 and under-2-MiB contract, writes final.png atomically,
    and replaces the automatic receipt with an explicit editorial receipt.
    ECHO therefore uploads the approved pixels through the normal agent path;
    no operator-side file swap is needed.
    """
    from PIL import Image, ImageOps

    root = Path(root).resolve()
    source = Path(source).resolve()
    thumb_dir = (root / "thumbnail").resolve()
    if source.parent != thumb_dir or source.suffix.lower() not in IMAGE_SUFFIXES or not source.is_file():
        raise RuntimeError("ARES editorial thumbnail must be an existing image in this video's thumbnail folder")
    image = ImageOps.fit(ImageOps.exif_transpose(Image.open(source)).convert("RGB"),
                         (1280, 720), method=Image.Resampling.LANCZOS)
    staged = thumb_dir / "final.editorial.tmp.png"
    image.save(staged, "PNG", optimize=True, compress_level=9)
    if staged.stat().st_size >= 2 * 1024 * 1024:
        # Palette reduction is deterministic and keeps a real PNG while
        # satisfying YouTube's thumbnail size limit.
        image.quantize(colors=256, method=Image.Quantize.MAXCOVERAGE).save(
            staged, "PNG", optimize=True, compress_level=9
        )
    if staged.stat().st_size >= 2 * 1024 * 1024:
        staged.unlink(missing_ok=True)
        raise RuntimeError("ARES could not normalise the approved thumbnail below YouTube's 2 MiB limit")
    final = thumb_dir / "final.png"
    os.replace(staged, final)
    digest = hashlib.sha256(final.read_bytes()).hexdigest()
    try:
        automatic = json.loads((thumb_dir / "thumbnail-receipt.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        automatic = {}
    receipt = {
        "schema": "sonia-thumbnail-editorial-approval/1",
        "ok": True,
        "source": "editorial_approval",
        "path": str(final),
        "sha256": digest,
        "bytes": final.stat().st_size,
        "size": [1280, 720],
        "approved_by": str(approved_by or "user"),
        "note": str(note or "")[:500],
        "selected_source": str(source),
        "automatic_winner": automatic.get("winner"),
        "selection": "explicit user editorial approval; ECHO must upload this hash-bound canonical thumbnail",
        "variants": [{"ok": True, "source": "editorial_approval", "path": str(final), "sha256": digest}],
    }
    for name in ("editorial-approval-receipt.json", "thumbnail-experiment.json", "thumbnail-receipt.json"):
        path = thumb_dir / name
        temporary = path.with_suffix(path.suffix + ".tmp")
        temporary.write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temporary, path)
    return receipt


def valid_editorial_approval(root: Path) -> dict[str, Any] | None:
    """Return the bound editorial winner only while its canonical pixels are unchanged."""
    root = Path(root)
    receipt_path = root / "thumbnail" / "editorial-approval-receipt.json"
    final = root / "thumbnail" / "final.png"
    try:
        receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if (receipt.get("schema") != "sonia-thumbnail-editorial-approval/1"
            or receipt.get("source") != "editorial_approval" or not final.is_file()):
        return None
    if Path(str(receipt.get("path") or "")).resolve() != final.resolve():
        return None
    if str(receipt.get("sha256") or "") != hashlib.sha256(final.read_bytes()).hexdigest():
        return None
    return receipt


def score_thumbnail(path: Path, qc: dict[str, Any], variant: dict[str, Any], *, portrait: bool = True) -> dict[str, Any]:
    """Transparent vidIQ-style *pre-upload* score, not a prediction of actual CTR."""
    from PIL import Image, ImageStat

    img = Image.open(path).convert("L").resize((320, 180))
    # Contrast is measured where the hook sits, which is the right side when Sonia stands on the left.
    left = img.crop((0, 0, 198, 180)) if qc.get("side", "left") == "left" else img.crop((122, 0, 320, 180))
    stat = ImageStat.Stat(left)
    contrast = min(1.0, (stat.stddev[0] if stat.stddev else 0.0) / 64.0)
    # High entropy behind type becomes clutter; moderate variation keeps context.
    histogram = left.histogram()
    total = sum(histogram) or 1
    occupied = sum(1 for count in histogram if count / total > 0.0005)
    clutter = max(0.0, 1.0 - abs(occupied - 100) / 155.0)
    legibility = min(1.0, float(qc.get("font_size", 0)) / 118.0)
    safe = 1.0 if qc.get("inside_left_zone") else 0.0
    export = 1.0 if qc.get("under_2mb") and qc.get("size") == [1280, 720] else 0.0
    expression = (1.0 if variant.get("sonia_expression") and variant.get("gesture") else 0.5) if portrait else (
        1.0 if variant.get("visual_direction") else 0.5)
    if portrait:
        coverage = 1.0
        score = round(100 * (0.30 * legibility + 0.20 * safe + 0.15 * export +
                             0.15 * contrast + 0.10 * clutter + 0.10 * expression), 1)
    else:
        from PIL import ImageFilter
        edges = img.filter(ImageFilter.FIND_EDGES)
        regions = [ImageStat.Stat(edges.crop((x*80, y*90, (x+1)*80, (y+1)*90))).mean[0]
                   for y in range(2) for x in range(4)]
        blank_quadrants = sum(value < 5 for value in regions)
        coverage = max(0.0, 1.0 - blank_quadrants / 4.0)
        score = round(100 * (0.20 * legibility + 0.10 * safe + 0.10 * export +
                             0.15 * contrast + 0.05 * clutter + 0.10 * expression + 0.30 * coverage), 1)
    return {"score": score, "scale": "vidiq_style_preupload_0_100", "not_actual_ctr": True,
            "signals": {"mobile_legibility": round(legibility * 100), "safe_zone": round(safe * 100),
                        "export_quality": round(export * 100), "hook_contrast": round(contrast * 100),
                        "controlled_clutter": round(clutter * 100), "canvas_coverage": round(coverage * 100),
                        "brief_expression_direction" if portrait else "visual_direction": round(expression * 100)},
            "assessment_scope": "Text/export geometry only; not proof of depicted action, facial emotion, anatomy or CTR"}


def make_thumbnail(package_path: Path, *, tool: Any, artifact_roots: Iterable[Path], variant_index: int = 0,
                   poll_seconds: float = 30, max_wait_seconds: float = 1800,
                   sleep: Callable[[float], None] = time.sleep, layout: str | None = None,
                   portrait: Path | None = None) -> dict[str, Any]:
    package_path = Path(package_path)
    root = package_path.parent.parent
    approved = valid_editorial_approval(root)
    if approved:
        return approved
    pkg = json.loads(package_path.read_text(encoding="utf-8"))
    from openjarvis.one_agents.youtube_channels import SONIA

    SONIA.validate_record(pkg)
    thumb = pkg["thumbnail"]
    variants = thumb.get("variants") or []
    if not variants:
        return {"ok": False, "stage": "plan", "error": "package has no thumbnail variants"}
    variant = variants[min(variant_index, len(variants) - 1)]
    out_dir = root / "thumbnail"
    out_dir.mkdir(parents=True, exist_ok=True)
    try:
        history = thumbnail_history(root.parent, exclude=root, brand=sonia_thumbnail_bible.BRAND, content_format='long_form')
        layout = layout or next_layout(history)
        style = requested_thumbnail_style(thumb)
        portrait = portrait or pick_portrait(Path(thumb["portrait_library"]), pkg.get("recommended_title", ""),
                                             [h["portrait"] for h in history])
        text_side = "left" if layout == "right" else "right"
        destination = pkg.get("destination") or "the destination"
        visual = str(variant.get("left_usp") or "")
        if not sonia_thumbnail_bible.usable_story_visual(visual):
            visual = next((str(row["left_usp"]) for row in variants
                           if sonia_thumbnail_bible.usable_story_visual(str(row.get("left_usp") or ""))),
                          f"One recognisable, large-scale view of {destination} grounded in the title")
        from openjarvis.one_agents import sonia_thumbnail_variety
        variety = sonia_thumbnail_variety.saved_plan(
            out_dir / f"variant-{variant_index + 1}-variety.json",
            title=pkg['recommended_title'], visual=visual, history=history,
            variant_index=variant_index, content_format="long_form")
        sheet = reference_sheet(portrait, Path(thumb["portrait_library"]),
                                out_dir / "reference-sheet.jpg", always_anchor=True)
        from . import yatra_full_art
        full_art = yatra_full_art.enabled(pkg, root)
        if full_art:
            from . import yatra_art_plan
            try:
                script = yatra_art_plan.scenes(root)
            except (ValueError, OSError, KeyError, TypeError, IndexError):
                script = []
            prompt, lettering = yatra_full_art.brief(
                pkg, variant, visual, variety, layout, variant_index, script, style == BLACK_DUAL_COLOUR_STYLE)
        else:
            prompt = sonia_thumbnail_bible.image_prompt(
                title=pkg['recommended_title'], destination=destination, visual=visual,
                expression=variant['sonia_expression'], hook=variant['text'], layout=layout,
                text_zone=float(variant.get('text_zone', 0.38)))
            prompt += sonia_thumbnail_variety.prompt(variety)
            if variant.get("art_reference"):
                from . import yatra_art_plan
                prompt += yatra_art_plan.direction(variant)
            prompt += sonia_thumbnail_bible.IMAGE_DIRECTION
            if variant.get('format_key') != 'structured_glow' or style == BLACK_DUAL_COLOUR_STYLE:
                prompt += style_prompt(style, history, variant_index)
            if style != BLACK_DUAL_COLOUR_STYLE:
                prompt += structured_glow_prompt(variant)
            # Identity is not a creative variable. ChatGPT receives both the
            # selected pose/outfit and the clearest approved face anchor, and must
            # preserve Sonia naturally in the destination scene. Never turn the
            # approved photo into a card or framed portrait.
            prompt += ("\n\nVARIANT DIRECTION (mandatory): Composition: "
                       + str(variety["direction"])
                       + ". Sonia posture: " + str(variant.get("posture") or "close-up")
                       + ". Gesture: " + str(variant.get("gesture") or "only the approved story gesture, with natural anatomically correct hands")
                       + ". Creative variation belongs in the story object, depth, lighting, layout and typography."
                       + "\n\nCHATGPT IDENTITY CONTRACT (mandatory): Show Sonia naturally integrated into the destination "
                         "scene with no portrait card, frame, border, arch or split-screen container. Copy her facial "
                         "identity from the attached approved reference sheet: exact head shape, forehead, eyebrow "
                         "shape, eye spacing, nose, cheeks, lips, jawline, skin tone, age and natural skin texture. "
                         "Do not beautify, de-age, reshape or substitute another woman. Preserve anatomically correct "
                         "hands and the requested gesture. Keep all thumbnail typography out of the generated image; "
                         "the deterministic compositor adds the exact text afterward.")
            if sheet["panels"] == 2:
                prompt += REFERENCE_SHEET_NOTE
    except (RuntimeError, KeyError, IndexError) as exc:
        return {"ok": False, "stage": "plan", "error": f"{type(exc).__name__}: {exc}"}

    def fallback(reason: str) -> dict[str, Any]:
        approved = valid_editorial_approval(root)
        if approved:
            # A generation attempt may have started before the editor approved
            # another candidate.  The late failure must not replace that bound
            # winner with a continuity fallback.
            return approved
        if full_art:
            return {"ok": False, "stage": "generation", "error": reason,
                    "repair_scope": "thumbnail_only", "topic_rejection": False}
        try:
            base = _local_fallback_base(portrait, str(pkg.get("destination") or "Travel"),
                                        out_dir / f"variant-{variant_index + 1}-local-base.png")
            hook_min_font = variant.get('min_font') or (84 if len(str(variant["text"]).split()) == 1
                             and len(str(variant["text"])) > 8 else thumbnail_compose.MIN_FONT)
            composed = thumbnail_compose.compose(base, variant["text"],
                                                  out_dir / f"variant-{variant_index + 1}-final.png",
                                                  primary=tuple(variant.get("primary_colour", [255, 255, 255])),
                                                  accent=tuple(variant.get("accent_colour", [255, 214, 0])),
                                                  side=text_side, min_font=hook_min_font,
                                                  vertical_anchor=str(variant.get("vertical_anchor") or "adaptive"),
                                                  typography=str(variant.get("typography") or "outline"),
                                                  text_zone=float(variant.get('text_zone', 0.38)),
                                                  max_words=int(variant.get('max_words', 3)))
            receipt = {"ok": composed["qc"]["ok"], "path": composed["path"], "qc": composed["qc"],
                       "base": str(base), "portrait": str(portrait), "variant": variant["name"], "layout": layout,
                       "style": style, "typography": composed["qc"]["typography"],
                       "text": variant["text"], "source": "local_fallback", "fallback_reason": reason}
            (out_dir / "thumbnail-receipt.json").write_text(
                json.dumps(receipt, indent=2, ensure_ascii=False), encoding="utf-8")
            return receipt
        except (ValueError, OSError, RuntimeError) as exc:
            return {"ok": False, "stage": "fallback", "error": f"{type(exc).__name__}: {exc}",
                    "fallback_reason": reason}

    filename = f"variant-{variant_index + 1}-base.png"
    started = tool.execute(action="start", mode="publish", process_name=PROCESS, scope="production",
                           confirm_publish=True,
                           input_args={"prompt": prompt, "portraitPath": sheet["path"], "filename": filename,
                                       "chatgptCredentialAssetName": "chatgptLogin"})
    if not started.success:
        return fallback(f"LAO refused the thumbnail job: {started.content}")
    lao_job = str(((started.metadata or {}).get("job") or {}).get("id") or "")
    if not lao_job:
        return fallback("LAO started the thumbnail job without an id")

    status, waited = "Pending", 0.0
    while waited < max_wait_seconds:
        sleep(poll_seconds)
        waited += poll_seconds
        probe = tool.execute(action="status", process_name=PROCESS, scope="production", job_id=lao_job)
        if not probe.success:
            continue
        status = str(((probe.metadata or {}).get("job") or {}).get("status") or status)
        if status in TERMINAL:
            break
    if status != "Successful":
        result = fallback(f"ChatGPT thumbnail job ended as {status}")
        result.update(lao_job=lao_job, chatgpt_status=status)
        return result
    approved = valid_editorial_approval(root)
    if approved:
        return approved
    found = _find_artifact(artifact_roots, lao_job, filename)
    if not found:
        result = fallback(f"job succeeded but {filename} is not on disk")
        result.update(lao_job=lao_job, chatgpt_status=status)
        return result
    approved = valid_editorial_approval(root)
    if approved:
        return approved
    base = out_dir / filename
    shutil.copyfile(found, base)
    # Compact finish only. Sonia remains naturally integrated in ChatGPT's
    # scene; never replace her with a framed portrait card after generation.
    try:
        finish = thumbnail_retouch.retouch(base, out_dir / f"variant-{variant_index + 1}-retouched.png")
    except Exception as exc:  # noqa: BLE001 - a retouch problem never costs the thumbnail
        finish = {"path": str(base), "error": f"{type(exc).__name__}: {str(exc)[:160]}"}
    try:
        # Each variant writes its own file; only the experiment promotes a QC-passed winner to final.png. A failed
        # variant used to overwrite final.png, and the upload gate shipped it (Air France, 2026-10-09).
        if full_art:
            composed = yatra_full_art.finish(finish["path"], out_dir / f"variant-{variant_index + 1}-final.png",
                                             lettering, text_side)
        else:
            hook_min_font = variant.get('min_font') or (84 if len(str(variant["text"]).split()) == 1
                             and len(str(variant["text"])) > 8 else thumbnail_compose.MIN_FONT)
            composed = thumbnail_compose.compose(Path(finish["path"]), variant["text"],
                                                  out_dir / f"variant-{variant_index + 1}-final.png",
                                                  primary=tuple(variant.get("primary_colour", [255, 255, 255])),
                                                  accent=tuple(variant.get("accent_colour", [255, 214, 0])),
                                                  side=text_side, min_font=hook_min_font,
                                                  vertical_anchor=str(variant.get("vertical_anchor") or "adaptive"),
                                                  typography=str(variant.get("typography") or "outline"),
                                                  text_zone=float(variant.get('text_zone', 0.38)),
                                                  max_words=int(variant.get('max_words', 3)))
    except (ValueError, OSError, RuntimeError, TimeoutError) as exc:
        return {"ok": False, "stage": "compose", "lao_job": lao_job, "base": str(base), "error": str(exc)}
    receipt = {"ok": composed["qc"]["ok"], "path": composed["path"], "qc": composed["qc"], "base": str(base),
               "lao_job": lao_job, "portrait": str(portrait), "variant": variant["name"], "text": variant["text"],
               "layout": layout, "style": style, "typography": composed["qc"]["typography"],
               "creative_bible": sonia_thumbnail_bible.VERSION, "story_visual": visual, "variety": variety,
               "creative_owner": sonia_thumbnail_bible.BRAND, "content_format": "long_form",
               "prompt_source": "canonical_sonia_story_first_policy; legacy package template not executed",
               "retouch": finish,
               "identity_lock": {"mode": "chatgpt_reference_sheet",
                                 "reference_sheet": sheet["path"], "panels": sheet["panels"],
                                 "portrait_frames_forbidden": True}}
    approved = valid_editorial_approval(root)
    if approved:
        return approved
    if full_art:
        receipt.update(prompt_source="yatra_full_art", rendered_text=lettering,
                       plan_hash=variant.get("plan_hash"),art_reference=variant.get("art_reference"),
                       prompt_hash=hashlib.sha256(prompt.encode()).hexdigest(),
                       base_hash=hashlib.sha256(base.read_bytes()).hexdigest())
        if not finish.get("pixel_qc", {}).get("verified"):
            receipt.update(ok=False, stage="retouch_review", repair_scope="thumbnail_only",
                           error="Face retouch needs review. Preserve the generated artwork.")
    # A per-variant receipt must not overwrite the experiment decision.  The
    # old shared receipt always described variant 3, even when variant 1/2 won.
    (out_dir / f"variant-{variant_index + 1}-receipt.json").write_text(
        json.dumps(receipt, indent=2, ensure_ascii=False), encoding="utf-8")
    return receipt


def retained_art(previous,root,index,variant,portrait,*,saved_only=False):
    """Keep good ChatGPT jobs, then perform a new whole-batch pixel review."""
    if not previous:return
    stem=f'variant-{index+1}'
    path=previous/f'{stem}-receipt.json'
    if not path.is_file():return
    row=json.loads(path.read_bytes())
    recheck=not row.get('ok') and row.get('retouch',{}).get('pixel_qc',{}).get('verified') and (saved_only or not row.get('qc',{}).get('ocr_tokens') or (row.get('qc',{}).get('inside_text_zone') is False and not row.get('scale_rechecked')))
    if ((not row.get('ok') and not recheck) or row.get('plan_hash')!=variant.get('plan_hash')
            or row.get('text')!=variant['text'] or not row.get('lao_job') or not row.get('prompt_hash')
            or row.get('prompt_source')!='yatra_full_art' or Path(row['portrait'])!=portrait):return
    old_review=previous/f'{stem}-final.png.story-review.json'
    if old_review.exists() and json.loads(old_review.read_bytes()).get('eligible') is False:return
    folder=root/'thumbnail'
    folder.mkdir(exist_ok=True)
    base=previous/f'{stem}-base.png'
    if not base.exists() or hashlib.sha256(base.read_bytes()).hexdigest()!=row['base_hash']:return
    files=[previous/(stem+suffix) for suffix in ('-base.png','-final.png','-retouched.png','-variety.json')]
    if any(not f.is_file() or f.is_symlink() for f in files):return
    for file in files:shutil.copyfile(file,folder/file.name)
    sheet=previous/'reference-sheet.jpg'
    if not (folder/sheet.name).exists():shutil.copyfile(sheet,folder/sheet.name)
    row.update(path=str(folder/files[1].name),base=str(folder/files[0].name),reused_job=row['lao_job'])
    if recheck:
        from . import yatra_full_art
        side='left' if row['layout']=='right' else 'right'
        check=yatra_full_art.finish(folder/files[2].name,folder/files[1].name,row['rendered_text'],side)
        row.update(ok=check['qc']['ok'],qc=check['qc'])
        row['scale_rechecked']=True
        if not row['ok'] and not check['qc'].get('ocr_tokens'):return
    row['retouch']['path']=str(folder/files[2].name)
    row['identity_lock']['reference_sheet']=str(folder/sheet.name)
    (folder/path.name).write_text(json.dumps(row,ensure_ascii=False),encoding='utf8')
    return row


def make_thumbnail_experiment(package_path: Path, *, saved_only=False, previous=None, progress=None, history_root=None, tool: Any, artifact_roots: Iterable[Path],
                              poll_seconds: float = 30, max_wait_seconds: float = 1800,
                              sleep: Callable[[float], None] = time.sleep) -> dict[str, Any]:
    """Generate, score and retain four variants; promote only the winner to final.png."""
    package_path = Path(package_path)
    pkg = json.loads(package_path.read_text(encoding="utf-8"))
    from openjarvis.one_agents.youtube_channels import SONIA

    SONIA.validate_record(pkg)
    approved = valid_editorial_approval(package_path.parent.parent)
    if approved:
        # A user-approved winner is a completed ARES decision. Resuming LYRA
        # must reuse it, not spend another image generation or overwrite it
        # with an automatic score winner.
        return approved
    from . import yatra_art_plan
    from . import yatra_full_art
    strict=yatra_full_art.enabled(pkg,package_path.parent.parent)
    if progress:progress("Researching top 10 videos, three references and three hooks")
    variants = yatra_art_plan.prepare(pkg, package_path.parent.parent, experiment_variants)
    if strict:
        variants=variants or pkg['thumbnail'].get('variants') or []
        proof=yatra_art_plan.validate_strategy(package_path.parent.parent,pkg,variants)
    if variants is None:
        variants = experiment_variants(pkg["thumbnail"])
    pkg["thumbnail"]["variants"] = variants
    package_path.write_text(json.dumps(pkg, ensure_ascii=False, indent=2), encoding="utf-8")
    root = package_path.parent.parent
    history = thumbnail_history(history_root or root.parent, exclude=root, brand=sonia_thumbnail_bible.BRAND, content_format='long_form')
    style = requested_thumbnail_style(pkg["thumbnail"])
    # Rotate the host side between videos and test both hierarchies inside the
    # experiment.  The previous hard-coded `right` made every YATRA thumbnail
    # the same left-hook template regardless of topic.
    base_layout = next_layout(history)
    layouts = (base_layout, "left" if base_layout == "right" else "right", base_layout, "right")
    portrait = pick_portrait(Path(pkg["thumbnail"]["portrait_library"]), pkg.get("recommended_title", ""),
                             [h["portrait"] for h in history])
    results = []
    for index, variant in enumerate(variants):
        if progress:progress(f"ChatGPT artwork {index+1}/4 · {variant['text']}")
        approved = valid_editorial_approval(root)
        if approved:
            return approved
        result = retained_art(previous,root,index,variant,portrait,saved_only=saved_only)
        if saved_only and not result:
            raise ValueError('Incomplete saved artwork; no new image submission during QC')
        result = result or make_thumbnail(package_path, tool=tool, artifact_roots=artifact_roots,
                                variant_index=index, poll_seconds=poll_seconds,
                                max_wait_seconds=max_wait_seconds, sleep=sleep,
                                layout=layouts[index], portrait=portrait)
        if result.get("source") == "editorial_approval":
            return result
        if result.get("ok"):
            result.setdefault('text', variant['text'])
            saved = Path(result["path"])
            result["direction"] = {k: variant.get(k) for k in ("name", "posture", "gesture", "sonia_expression")}
            result["preupload_score"] = score_thumbnail(saved, result["qc"], variant)
        results.append(result)
    approved = valid_editorial_approval(root)
    if approved:
        return approved
    # Review actual generated pixels; prompt labels and contrast scores do
    # not establish story execution or preserved natural anatomy.
    reference = root / 'thumbnail' / 'reference-sheet.jpg'
    if progress:progress("Checking story, text, identity, grip and facial retouch")
    if strict:
        reviews={}
        for row,v in zip(results,variants):
            reviews.update(review_thumbnail_candidates([row], reference=reference,
                title=pkg['recommended_title'], visual=v['left_usp']))
    else:
        reviews = review_thumbnail_candidates(results, reference=reference,
            title=pkg['recommended_title'],
            visual=' '.join(str(v.get('left_usp') or '') for v in variants))
    for row in results:
        row['visual_review'] = reviews.get(str(row.get('path') or ''),
            {'status': 'unavailable', 'eligible': False})
    eligible = [r for r in results if r.get("ok") and r.get("preupload_score")
                and sonia_thumbnail_bible.hook_matches_story(str(r.get('text') or ''),str(r.get('story_visual') or ''))
                and r['visual_review'].get('eligible') is True]
    if strict:
        eligible=[r for r in eligible if r.get("text")==variants[0]["text"] and
                  r.get("plan_hash")==proof and r["visual_review"].get("hand_contract_passed")]
        if len({r.get("lao_job") for r in results if r.get("lao_job") and r.get("prompt_hash") and r.get("base")})!=4:
            eligible=[]
    if eligible:
        strongest = max(float(r['visual_review']['story_score']) for r in eligible)
        eligible = [r for r in eligible if float(r['visual_review']['story_score']) == strongest]
    generated = [r for r in eligible if r.get("source") != "local_fallback"]
    # A local fallback is continuity insurance, not a creative winner. Its
    # simple geometry scored well on mechanical legibility while having no
    # story visual at all (Queen Suthida, 2026-10-10). Prefer any generated,
    # QC-passed candidate; use fallback only when generation produced none.
    if generated:
        eligible = generated
    # Mechanical scoring used to select the same high-contrast composition repeatedly. Prefer a direction and a
    # layout/typography signature that did not win either of the last two videos whenever one passed the same gates.
    recent_families = {row.get("variety", {}).get("family") for row in history[:3]}
    novel = [row for row in eligible if row.get("variety", {}).get("family")
             and row["variety"]["family"] not in recent_families]
    if novel:
        eligible = novel
    recent_directions = {str(row.get("direction") or "") for row in history[:2] if row.get("direction")}
    fresh = [row for row in eligible if str(row.get("variant") or "") not in recent_directions]
    if fresh:
        eligible = fresh
    recent_signatures = {(str(row.get("layout") or ""), str(row.get("typography") or "outline"))
                         for row in history[:2]}
    fresh = [row for row in eligible
             if (str(row.get("layout") or ""), str(row.get("typography") or "outline")) not in recent_signatures]
    if fresh:
        eligible = fresh
    if not eligible:
        # Never leave an older or failed final.png for the gate to upload.
        stale = root / "thumbnail" / "final.png"
        if stale.is_file():
            stale.replace(stale.with_name("final.rejected.png"))
        receipt = {"ok": False, "stage": "experiment", "variants": results,
                   "layout": base_layout, "style": style,
                   "portrait": str(portrait), "error": "No candidate passed image-based story QC; retain completed video and repair thumbnail only",
                   "repair_scope": "thumbnail_only", "topic_rejection": False}
    else:
        winner = max(eligible, key=lambda r: r["preupload_score"]["score"])
        approved = valid_editorial_approval(root)
        if approved:
            return approved
        final = root / "thumbnail" / "final.png"
        shutil.copyfile(winner["path"], final)
        receipt = {"ok": True, "path": str(final), "winner": winner["variant"],
                   "creative_owner": sonia_thumbnail_bible.BRAND, "content_format": "long_form",
                   "creative_bible": sonia_thumbnail_bible.VERSION,
                   "layout": winner.get("layout") or base_layout, "style": style,
                   "typography": winner.get("typography") or "outline",
                   "portrait": str(portrait),
                   "winner_score": winner["preupload_score"], "variants": results,
                   "variety": winner.get("variety") or {},
                   "visual_review": winner["visual_review"],
                   "selection": "Actual-pixel story/anatomy review, then strongest story score, recent variety and mechanical legibility; actual CTR requires YouTube Test & Compare"}
        if strict:
            receipt.update(thumbnail_plan=variants[0]['plan_key'],plan_hash=proof,winning_hook=winner['text'])
        from openjarvis.one_agents import youtube_thumbnail_ab
        receipt["native_ab_test"] = youtube_thumbnail_ab.build_plan(
            root, receipt, visibility="private", content_format=str(pkg.get("content_format") or "long_form"))
    approved = valid_editorial_approval(root)
    if approved:
        return approved
    (root / "thumbnail" / "thumbnail-experiment.json").write_text(
        json.dumps(receipt, ensure_ascii=False, indent=2), encoding="utf-8")
    (root / "thumbnail" / "thumbnail-receipt.json").write_text(
        json.dumps(receipt, ensure_ascii=False, indent=2), encoding="utf-8")
    return receipt
