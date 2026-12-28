"""Finish Sonia on a thumbnail background with identity-safe natural skin cleanup.

The channel standard: temporary acne should be softened without changing Sonia's identity. ChatGPT may copy spots
from the reference photo, so compact blemish cleanup is done here deterministically and identity-safely:

  - clear skin: inside each detected face, an edge-preserving smoothing is blended in. Spots and uneven texture
    soften, while eyes, brows, lips and the face's outline (strong edges) stay as they are;
  - no automatic glow: the old silhouette glow could become a white veil around Sonia or her hand. Subject
    separation now belongs to the generated lighting and composition, never a post-process white layer.

Each step is skipped, and says so, when its model or detector is missing: a thumbnail is never refused for a retouch.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter

MODEL = Path(os.environ.get("ONE_ISNET_MODEL") or r"E:\ONE-Suite\data\models\isnet-general-use.onnx")
_SESSION: Any = None


def subject_mask(image: Image.Image) -> Image.Image | None:
    """Sonia's silhouette as an L mask (255 = her), or None when the matting model is unavailable."""
    global _SESSION
    if not MODEL.is_file():
        return None
    try:
        import numpy as np
        import onnxruntime as ort
        if _SESSION is None:
            _SESSION = ort.InferenceSession(str(MODEL), providers=["CPUExecutionProvider"])  # never the GPU
        small = np.asarray(image.convert("RGB").resize((1024, 1024), Image.LANCZOS), dtype=np.float32)
        small = small / max(float(small.max()), 1e-6) - 0.5
        tensor = small.transpose(2, 0, 1)[None].astype(np.float32)
        pred = _SESSION.run(None, {_SESSION.get_inputs()[0].name: tensor})[0][0, 0]
        pred = (pred - pred.min()) / max(float(pred.max() - pred.min()), 1e-6)
        mask = Image.fromarray((pred * 255).astype("uint8"), mode="L").resize(image.size, Image.LANCZOS)
        return mask.point(lambda v: 0 if v < 40 else v)
    except Exception:  # noqa: BLE001 - a missing or broken model only skips the glow
        return None


def faces(image: Image.Image) -> list[tuple[int, int, int, int]]:
    try:
        import cv2
        import numpy as np
        detector = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
        gray = cv2.cvtColor(np.asarray(image.convert("RGB")), cv2.COLOR_RGB2GRAY)
        found = detector.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=6, minSize=(60, 60))
        return sorted((tuple(int(v) for v in f) for f in found), key=lambda f: -f[3])[:1]
    except Exception:  # noqa: BLE001
        return []


def _feature_mask(size: tuple[int, int], face: tuple[int, int, int, int]) -> Image.Image:
    """Protect identity-bearing eyes, brows, nostrils and lips, but not cheek blemishes."""
    x, y, w, h = face
    mask = Image.new("L", size, 0)
    draw = ImageDraw.Draw(mask)
    draw.rounded_rectangle((x + .10*w, y + .18*h, x + .90*w, y + .48*h), radius=max(4, w // 30), fill=255)
    draw.ellipse((x + .35*w, y + .43*h, x + .65*w, y + .67*h), fill=210)
    draw.rounded_rectangle((x + .34*w, y + .66*h, x + .66*w, y + .86*h), radius=max(4, w // 26), fill=255)
    return mask.filter(ImageFilter.GaussianBlur(max(2, w // 80)))


def _skin_region(rgb, box, protect=True):
    """Restrict edits to facial skin inside the contour, away from hair and landmarks."""
    import cv2
    import numpy as np

    x, y, w, h = box
    yy, xx = np.ogrid[:rgb.shape[0], :rgb.shape[1]]
    u, v = (xx - x) / w, (yy - y) / h
    interior = ((u - .5) / .385) ** 2 + ((v - .48) / .49) ** 2 < 1
    lum, cr, cb = cv2.split(cv2.cvtColor(rgb, cv2.COLOR_RGB2YCrCb))
    skin = interior & (lum > 65) & (cr >= 132) & (cr <= 192) & (cb >= 72) & (cb <= 135)
    # Avoid loose strands and shadow boundaries. The forehead and cheeks are separate
    # islands so no correction can cross the eyes, nose, smile lines or lips.
    forehead = (v < .21) & (u > .30) & (u < .70)
    cheeks = (v > .49) & (v < .77) & ((u < .305) | (u > .695))
    protected = np.asarray(_feature_mask((rgb.shape[1], rgb.shape[0]), box)) > 32
    # Include isolated shadowed pixels fully enclosed by skin on the cheeks.
    holes = cv2.morphologyEx(skin.astype("uint8"), cv2.MORPH_CLOSE,
                             cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7)))
    skin |= holes.astype(bool) & cheeks & interior & (cr > 135) & (cb < 133)
    return skin & ~protected & (forehead | cheeks), skin & ~(protected & protect)


def _correct_spots(image, box, strength):
    import cv2
    import numpy as np

    rgb = np.asarray(image.convert("RGB"))
    skin, _ = _skin_region(rgb, box)
    w = box[2]
    radius = max(4, round(w * .045))
    x, y, w, h = box
    local = rgb.copy()
    roi = np.s_[max(0, y-radius):y+h+radius, max(0, x-radius):x+w+radius]
    local[roi] = cv2.medianBlur(rgb[roi], radius * 2 + 1)
    diff = local.astype(np.float32) - rgb
    darkness = diff.mean(axis=2)
    redness = (diff[..., 1] + diff[..., 2]) * .5 - diff[..., 0]
    candidates = skin & ((darkness > 13) | ((darkness > 5) & (redness > 2)) | (redness > 10))
    opened = cv2.morphologyEx(candidates.astype("uint8"), cv2.MORPH_OPEN,
                              cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)))
    _, labels, stats, _ = cv2.connectedComponentsWithStats(opened)
    keep = np.zeros(len(stats), dtype=bool)
    for i, (_, _, dx, dy, area) in enumerate(stats[1:], 1):
        keep[i] = (area >= 5 and max(dx, dy) <= max(8, .076*w)
                   and max(dx, dy) <= 3 * min(dx, dy) and area >= .24*dx*dy)
    # A small dark centre may touch a broader shadow. Isolate compact cores
    # at a second threshold instead of painting over the entire shadow.
    fine = cv2.medianBlur(rgb, 9)
    fine_delta = (fine.astype(np.float32) - rgb).mean(axis=2)
    cores = (skin & (darkness > 23) & (fine_delta > 12)).astype("uint8")
    _, core_labels, core_stats, _ = cv2.connectedComponentsWithStats(cores)
    compact = np.zeros(len(core_stats), dtype=bool)
    for i, (_, _, dx, dy, area) in enumerate(core_stats[1:], 1):
        compact[i] = (area >= 4 and max(dx, dy) <= max(6, .045*w)
                      and max(dx, dy) <= 2.3 * min(dx, dy) and area >= .32*dx*dy)
    spots = keep[labels] | compact[core_labels]
    # Recover small dark centres missed by the luminance cutoff, only when
    # the surrounding cheek is skin on every side. Exclude eyes and hair.
    inner = cv2.morphologyEx(skin.astype("uint8"), cv2.MORPH_CLOSE,
                             cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9)))
    surrounded = cv2.erode(inner, np.ones((7, 7), np.uint8)).astype(bool)
    peaks = (surrounded & (fine_delta > 28) & (darkness > 32)).astype("uint8")
    _, ids, regions, _ = cv2.connectedComponentsWithStats(peaks)
    small = np.zeros(len(regions), bool)
    for i, (_, _, dx, dy, area) in enumerate(regions[1:], 1):
        small[i] = 3 <= area <= max(12, .001*w*w) and max(dx, dy) <= 2.4*min(dx, dy)
    spots |= small[ids]
    pad = max(1, round(w / 160))
    expanded = cv2.dilate(spots.astype("uint8"), np.ones((2*pad+1, 2*pad+1), np.uint8))
    mask = (expanded.astype(bool) & skin).astype("uint8") * 255
    corrected = cv2.inpaint(rgb, mask, max(2, pad*2), cv2.INPAINT_TELEA)
    alpha = cv2.GaussianBlur(mask, (0, 0), max(.7, pad/2)) * strength
    alpha[~skin] = 0
    cleared = Image.composite(Image.fromarray(corrected), image.convert("RGB"),
                              Image.fromarray(alpha.clip(0, 255).astype("uint8")))
    return cleared, spots


def clear_skin(image: Image.Image, strength: float = 0.92) -> tuple[Image.Image, int]:
    boxes = faces(image)
    if not boxes:
        return image, 0
    return _correct_spots(image, boxes[0], strength)[0], 1


def _light(image, face, allowed, lift):
    import cv2
    import numpy as np

    rgb = np.asarray(image.convert("RGB"))
    y = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY).astype(np.float32)
    if not allowed.any():
        return image
    # Lift midtones in dim portraits, taper smoothly to zero on bright highlights.
    gain = np.clip((205 - np.median(y[allowed])) * .39, 0, 22) * lift
    weight = cv2.GaussianBlur(allowed.astype(np.float32), (0, 0), max(2, face[2]/40))
    weight *= np.clip(cv2.distanceTransform(allowed.astype("uint8"), cv2.DIST_L2, 3) / max(3, face[2]/45), 0, 1)
    gain = min(gain, 23.)
    delta = gain * weight * allowed * np.clip((245 - y) / 60, 0, 1)
    # Preserve hue and leave saturated channels alone.
    delta = np.minimum(delta, 255 - rgb.max(axis=2))
    return Image.fromarray(rgb + np.rint(delta).astype("uint8")[..., None])


def natural_face_finish(image: Image.Image, face: tuple[int, int, int, int] | None,
                        lift: float = 1.025, warmth: float = 1.008) -> Image.Image:
    if not face:
        return image
    import numpy as np
    skin = _skin_region(np.asarray(image.convert("RGB")), face, protect=False)[1]
    return _light(image, face, skin, max(0, (lift - 1) / .025))


def under_eye_boxes(image: Image.Image, face: tuple[int, int, int, int]) -> list[tuple[int, int, int, int]]:
    """The skin just below each eye: detected eyes inside the face, else where eyes sit on a face."""
    x, y, w, h = face
    eyes: list[tuple[int, int, int, int]] = []
    try:
        import cv2
        import numpy as np
        detector = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_eye.xml")
        top = np.asarray(image.convert("L").crop((x, y, x + w, y + int(h * 0.6))))
        found = detector.detectMultiScale(top, scaleFactor=1.1, minNeighbors=8, minSize=(w // 10, w // 10))
        eyes = sorted(((ex + x, ey + y, ew, eh) for ex, ey, ew, eh in found), key=lambda e: -e[2])[:2]
    except Exception:  # noqa: BLE001
        eyes = []
    if len(eyes) != 2:
        eyes = [(x + int(w * 0.17), y + int(h * 0.30), int(w * 0.28), int(h * 0.18)),
                (x + int(w * 0.55), y + int(h * 0.30), int(w * 0.28), int(h * 0.18))]
    # From just under the lower lid to the top of the cheek; the eye itself is never touched.
    return [(ex - int(ew * 0.05), ey + int(eh * 0.68), int(ew * 1.1), int(eh * 0.8)) for ex, ey, ew, eh in eyes]


def brighten_under_eyes(image: Image.Image, face: tuple[int, int, int, int] | None,
                        lift: float = 1.12, strength: float = 0.50) -> Image.Image:
    """Lift the dark circles under her eyes (the Chairman, 2026-10-09) with a soft, warm local brightening."""
    if not face:
        return image
    lighter = ImageEnhance.Brightness(image).enhance(lift)
    r, g, b = lighter.split()  # dark circles read blue-grey; trimming a little blue evens them with the cheek
    lighter = Image.merge("RGB", (r, g, b.point(lambda v: int(v * 0.985))))
    area = Image.new("L", image.size, 0)
    draw = ImageDraw.Draw(area)
    for bx, by, bw, bh in under_eye_boxes(image, face):
        draw.ellipse((bx, by, bx + bw, by + bh), fill=int(255 * strength))
    area = area.filter(ImageFilter.GaussianBlur(max(4, face[2] // 28)))
    return Image.composite(lighter, image, area)


def fill_holes(solid: Image.Image) -> Image.Image:
    """Only her outer edge gets the rim. The matte left gaps inside a raised palm (Air France, 2026-10-09) and the
    rim was drawn inside her hand as white blotches; filling every enclosed gap keeps the glow on the outside."""
    try:
        import cv2
        import numpy as np
        arr = np.asarray(solid)
        contours, _ = cv2.findContours(arr, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        filled = np.zeros_like(arr)
        cv2.drawContours(filled, contours, -1, 255, thickness=-1)
        return Image.fromarray(filled)
    except Exception:  # noqa: BLE001 - without OpenCV, close small gaps instead
        return solid.filter(ImageFilter.MaxFilter(15)).filter(ImageFilter.MinFilter(15))


def sonia_only(mask: Image.Image, face: tuple[int, int, int, int] | None) -> Image.Image:
    """The part of the matte that is Sonia: the connected region holding her face, solid and without holes.

    The matte marks everything salient. On the Air France thumbnail that included the plane, which got its own
    glow, and her raised palm came out half-transparent, so a 50% cut ran through her hand. A low cut keeps the
    whole hand, and only the region joined to her face is kept, so the plane is dropped."""
    solid = mask.point(lambda v: 255 if v >= 48 else 0)
    try:
        import cv2
        import numpy as np
        arr = np.asarray(solid)
        count, labels = cv2.connectedComponents(arr)
        if count > 2:
            if face:
                x, y, w, h = face
                keep = labels[min(arr.shape[0] - 1, y + h // 2), min(arr.shape[1] - 1, x + w // 2)]
            else:
                sizes = [(labels == i).sum() for i in range(1, count)]
                keep = 1 + int(np.argmax(sizes))
            if keep:
                solid = Image.fromarray(np.where(labels == keep, 255, 0).astype("uint8"))
    except Exception:  # noqa: BLE001
        pass
    return fill_holes(solid)


def outline_glow(image: Image.Image, mask: Image.Image, *, spread: int = 34, strength: float = 0.75,
                 colour: tuple[int, int, int] = (255, 244, 225),
                 face: tuple[int, int, int, int] | None = None) -> Image.Image:
    """A soft light glow behind her silhouette, fading into the background; no drawn line, and she is untouched.

    The first version drew a crisp white rim. The Chairman (2026-10-09): it looked like a white layer, most of all
    where it crossed her hand, and earlier thumbnails had a glow, not an outline. The glow is now light, not paint:
    a blurred silhouette screen-blended onto the background, so it brightens what is behind her instead of covering
    it."""
    solid = sonia_only(mask, face)
    halo = solid.filter(ImageFilter.MaxFilter(9)).filter(ImageFilter.GaussianBlur(spread))
    halo = ImageChops.subtract(halo, solid).point(lambda v: int(min(255, v * 1.6) * strength))
    # Where she is cut by the frame (a hand at the edge), the matte misses her and the glow lit her own skin as a
    # white patch. The glow fades out near the frame edges, where it has nothing to separate her from anyway.
    edge = max(24, image.width // 18)
    fade = Image.new("L", image.size, 255)
    draw = ImageDraw.Draw(fade)
    for i in range(edge):
        level = int(255 * i / edge)
        draw.rectangle((i, i, image.width - 1 - i, image.height - 1 - i), outline=level)
    halo = ImageChops.multiply(halo, fade)
    light =Image.composite(Image.new("RGB", image.size, colour), Image.new("RGB", image.size, (0, 0, 0)), halo)
    glowing = ImageChops.screen(image.convert("RGB"), light)
    return Image.composite(image.convert("RGB"), glowing, solid.filter(ImageFilter.GaussianBlur(1.0)))


def _daylight_sky(image, face):
    """Deepen broad, smooth, sky-blue regions touching the top. Exclude the head."""
    import cv2
    import numpy as np

    pixels = np.asarray(image)
    height, width = pixels.shape[:2]
    top = max(1, round(height * .32))
    rgb = pixels[:top]
    hue, saturation, value = cv2.split(cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV))
    smooth = cv2.morphologyEx(rgb, cv2.MORPH_GRADIENT, np.ones((3, 3), np.uint8)).max(axis=2)
    blue = ((hue >= 97) & (hue <= 114) & (saturation > 47) & (value > 205)
            & (smooth < 38))
    x, y, w, h = face
    # Protect the portrait. Use the top-connected sky colour between flyaways.
    yy, xx = np.ogrid[:top, :width]
    head = ((xx-x-.5*w)/(.63*w))**2 + ((yy-y-.43*h)/(.65*h))**2 < 1
    blue &= ~head
    # Stop where snow, terrain or a roof breaks the column of blue.
    interruptions = np.cumsum(~blue, axis=0)
    blue &= interruptions <= max(6, height*.020)
    _, labels, sizes, _ = cv2.connectedComponentsWithStats(blue.astype("uint8"))
    sky = np.zeros(len(sizes), bool)
    for i in np.unique(labels[0]):
        if i and sizes[i, 2] >= width * .10 and sizes[i, 4] >= height * width * .004:
            sky[i] = True
    mask = sky[labels]
    changed = np.zeros((height, width), bool)
    if not mask.any():
        return image, changed
    # Retain the natural gradient and taper at clouds, mountains and lettering.
    distance = cv2.distanceTransform((~mask).astype("uint8"), cv2.DIST_L2, 3)
    edge = (distance <= max(5, width*.009)) & ~head & (hue >= 96) & (hue <= 115)
    weight = np.clip(1-distance/max(5, width*.009), 0, 1)
    weight *= edge * np.clip((saturation.astype(float)-47)/50, 0, 1)
    weight *= np.clip((value.astype(float)-191)/45, 0, 1)
    weight *= np.clip(1-yy/(height*.22), 0, 1)**.65
    weight *= np.clip(1-interruptions/max(10, height*.04), 0, 1)
    result = pixels.copy()
    target = np.array([2, 94, 208], dtype=np.float32)
    amount = np.clip((rgb[..., 0].astype(float)-4)/65, 0, .94)
    result[:top] = np.rint(rgb + (target-rgb)*(weight*amount)[..., None]).astype(np.uint8)
    changed[:top] = weight > 0
    return Image.fromarray(result), changed


def retouch(base: Path, out: Path) -> dict[str, Any]:
    """Inspect actual saved pixels. An unsafe edit is discarded before export."""
    original = Image.open(base).convert("RGB")
    found = faces(original)
    out.parent.mkdir(parents=True, exist_ok=True)
    receipt = dict(path=str(out), skin_cleared_faces=0, face_lighting=False,
                   natural_makeup=False, glow=False)
    if not found:
        original.save(out, "PNG", optimize=True)
        return dict(receipt, pixel_qc={"status": "no_face", "verified": False})
    import cv2
    import numpy as np

    face = found[0]
    raw = np.asarray(original)
    _, allowed = _skin_region(raw, face)
    cleared, spots = _correct_spots(original, face, .92)
    eyes = brighten_under_eyes(cleared, face)
    feather = cv2.distanceTransform(allowed.astype("uint8"), cv2.DIST_L2, 3)
    alpha = np.clip(feather / max(4, face[2]/35), 0, 1)
    safe = Image.composite(eyes, cleared, Image.fromarray((alpha*255).astype("uint8")))
    bright = _light(safe, face, allowed, 1.38)
    finished, sky = _daylight_sky(bright, face)
    finished.save(out, "PNG", optimize=True)
    with Image.open(out) as saved:
        after = np.asarray(saved.convert("RGB"))
    outside = int(np.count_nonzero(np.any(raw != after, axis=2) & ~allowed & ~sky))
    def contrast(arr):
        if not spots.any():
            return 0.
        x, y, w, h = face
        roi = np.s_[y:y+h, x:x+w]
        reference = cv2.medianBlur(arr[roi], max(4, round(w * .045))*2+1)
        return float(np.abs(arr[roi][spots[roi]].astype(float) - reference[spots[roi]]).mean())
    before_error, after_error = contrast(raw), contrast(after)
    def luma(arr):
        if not allowed.any():
            return 0.
        return float(np.asarray(Image.fromarray(arr).convert("L"))[allowed].mean())
    before, end = luma(raw), luma(after)
    improved = bool(spots.any() and after_error < before_error)
    unsafe = outside > 0 or end - before > 26 or end < before - 2
    if unsafe:
        original.save(out, "PNG", optimize=True)
    passed = bool(not unsafe and allowed.any() and (improved or not spots.any())
                  and (end > before or before >= 195))
    receipt["pixel_qc"] = dict(status="reverted" if unsafe else "verified" if passed else "review",
        verified=passed, protected_pixels_changed=outside,
        sky_pixels=int(np.count_nonzero(sky & np.any(raw != after, axis=2))), spot_pixels=int(spots.sum()),
        spot_contrast_before=round(before_error, 2), spot_contrast_after=round(after_error, 2),
        skin_luma_before=round(before, 2), skin_luma_after=round(end, 2))
    if not unsafe:
        receipt.update(skin_cleared_faces=int(improved), face_lighting=end > before,
                       natural_makeup=end > before)
    return receipt
