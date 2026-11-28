"""Extract one interior frame per rendered shot for direct editorial review."""
import json
from pathlib import Path
from PIL import Image, ImageDraw
from openjarvis.one_agents import origin_to_ovation as p
from openjarvis.one_agents.chandan_render import _run

root = p.ROOT / "missions/yuvraj-singh-2026-11-28"
master = root / "production/master-v1"
shots = p.read(master / "timed-shot-plan.json")
technical = p.read(master / "technical-qc.json")
assert technical["master_sha256"] == p.digest(master / "master.mp4")
target = root / "runtime/corrected-render-frames"
target.mkdir(exist_ok=True)
batting = {"P02", "P12", "P21", "P22", "P47", "P53", "P62", "P68"}
for shot in shots:
    middle = (shot["start_seconds"] + shot["end_seconds"]) / 2 / technical["tempo"]
    output = target / (shot["shot_id"] + ".jpg")
    _run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-ss", str(middle),
          "-i", str(master / "master.mp4"), "-frames:v", "1", "-vf", "scale=1280:720",
          "-q:v", "2", str(output)])
for page, offset in enumerate(range(0, len(shots), 12), 1):
    sheet = Image.new("RGB", (1280, 4 * 204), "#121212")
    draw = ImageDraw.Draw(sheet)
    for i, shot in enumerate(shots[offset:offset+12]):
        x, y = (i % 3) * 426, (i // 3) * 204
        frame = Image.open(target / (shot["shot_id"] + ".jpg"))
        frame.thumbnail((426, 180))
        sheet.paste(frame, (x, y))
        draw.text((x+6, y+182), shot["shot_id"], fill="white")
    sheet.save(target / f"sheet-{page}.jpg", quality=92)
p.write(target / "extraction-receipt.json", {"master_sha256": technical["master_sha256"],
    "frames": len(shots), "status": "awaiting_direct_visual_review", "batting_details": sorted(batting)})
print(json.dumps({"frames": len(shots), "sheets": page, "directory": str(target)}))
