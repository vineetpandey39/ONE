"""Verify a model-rendered thumbnail: exact hook spelling, readable size, safe lane.

ChatGPT renders punchier thumbnail typography than the local compositor, but
image models can misspell or add stray words. Windows OCR reads the rendered
text back; a thumbnail is accepted only when it says exactly the hook and
nothing else, at phone-readable size, inside the reserved text side.
"""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any, Callable

from PIL import Image

_OCR_SCRIPT = Path(__file__).resolve().parents[1] / "tools" / "thumbnail_text_ocr.ps1"
# Shapes OCR confuses on heavy display type; folded on both sides.
_FOLD = str.maketrans({"0": "O", "1": "I", "5": "S", "8": "B", "|": "I", "L": "I"})
CANVAS = (1280, 720)
MIN_FONT = 84
# Measured cap height is ~0.72 of the em size for heavy sans-serif display type.
CAP_RATIO = 0.72


def read_layout(image: str | Path, *, timeout: int = 120) -> dict[str, Any]:
    """OCR lines with word boxes, via the Windows OCR engine."""
    done = subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(_OCR_SCRIPT), str(image)],
        capture_output=True, text=True, encoding='utf-8-sig', timeout=timeout)
    if done.returncode != 0:
        raise RuntimeError("Windows OCR failed: " + ((done.stderr or done.stdout).strip() or str(done.returncode))[:300])
    if not done.stdout:raise ValueError("Missing Windows OCR response")
    data = json.loads(done.stdout)
    lines = data.get("lines") or []
    data["lines"] = [lines] if isinstance(lines, dict) else lines
    for line in data["lines"]:
        words = line.get("words") or []
        line["words"] = [words] if isinstance(words, dict) else words
    return data


def tokens(text: str) -> list[str]:
    return re.findall(r"[A-Z0-9]+", str(text).upper().translate(_FOLD))


def normalize_canvas(source: Path, out: Path) -> Path:
    """Centre-crop to 16:9 and resize to 1280x720 JPEG (well under 2 MB)."""
    image = Image.open(source).convert("RGB")
    width, height = image.size
    target_h = round(width * 9 / 16)
    if target_h <= height:
        top = (height - target_h) // 2
        image = image.crop((0, top, width, top + target_h))
    else:
        target_w = round(height * 16 / 9)
        left = (width - target_w) // 2
        image = image.crop((left, 0, left + target_w, height))
    image.resize(CANVAS, Image.Resampling.LANCZOS).save(out, quality=92)
    return out


def verify_rendered(path: Path, hook: str, *, side: str = "left",
                    reader: Callable[[Path], dict[str, Any]] | None = None) -> dict[str, Any]:
    """QC receipt in the compositor's schema, measured from the rendered pixels."""
    layout = (reader or read_layout)(path)
    words = [w for line in layout["lines"] for w in line["words"] if tokens(w.get("text", ""))]
    found = [t for w in words for t in tokens(w["text"])]
    expected = tokens(hook)
    spelled = found == expected
    width = float(layout.get("width") or CANVAS[0])
    scale = CANVAS[0] / width if width else 1.0
    cap = max((float(w["h"]) for w in words), default=0.0) * scale
    font = round(cap / CAP_RATIO) if cap else 0
    left = min((float(w["x"]) for w in words), default=0.0) * scale
    right = max((float(w["x"]) + float(w["w"]) for w in words), default=0.0) * scale
    centre = (left + right) / 2
    measured_side = "left" if centre < CANVAS[0] / 2 else "right"
    in_lane = (right <= CANVAS[0] * 0.6) if side == "left" else (left >= CANVAS[0] * 0.4)
    size = list(Image.open(path).size)
    under_2mb = Path(path).stat().st_size < 2 * 1024 * 1024
    readable = font >= MIN_FONT
    qc = {"size": size, "font_size": font, "font_size_source": "ocr_cap_height_estimate",
          "side": measured_side, "text_left_edge": round(left), "text_right_edge": round(right),
          "inside_text_zone": in_lane, "inside_left_zone": in_lane, "readable": readable,
          "minimum_font_size": MIN_FONT, "under_2mb": under_2mb, "bytes": Path(path).stat().st_size,
          "spelling_exact": spelled, "expected_tokens": expected, "ocr_tokens": found,
          "accent_colour": None, "primary_colour": None}
    qc["ok"] = bool(spelled and readable and in_lane and measured_side == side
                    and size == list(CANVAS) and under_2mb)
    return {"path": str(path), "text": hook, "qc": qc}
