from pathlib import Path
from PIL import Image, ImageDraw
from openjarvis.one_agents import origin_to_ovation as p

root = p.ROOT / "missions/yuvraj-singh-2026-11-28"
manifest = p.read(root / "mission.json")
identity = Image.open(manifest["character_reference"]).convert("RGB")
identity.thumbnail((1200, 680))
pose = Image.open(root / "runtime/icc-batting-pose.webp").convert("RGB").resize((1000, 562))
board = Image.new("RGB", (1200, 1320), "white")
d = ImageDraw.Draw(board)
d.text((20, 10), "IDENTITY / ERA REFERENCE - original CGI character", fill="black")
board.paste(identity, (0, 35))
d.text((20, 730), "POSE ONLY - official ICC Yuvraj LEFT-HANDED batting; preserve limb arrangement; do not mirror", fill="black")
board.paste(pose, (100, 760))
target = root / "runtime/left-handed-conditioning-board.jpg"
board.save(target, quality=95)
request_path = root / "runtime/visual-repair-request.json"
audit = p.read(request_path)
p.write(root / "runtime/visual-repair-request-v1-preserved.json", audit)
audit.update(conditioning_reference=str(target), staging_name="visual-repair-v2",
             pose_source="https://www.icc-cricket.com/news/yuvraj-singhs-greatest-hits")
actions = {"P02", "P12", "P21", "P22", "P47", "P53", "P62", "P68"}
for item in audit["rejected"]:
    if item["shot_id"] in actions:
        item["repair_prompt"] = (
            "Generate one full-frame 16:9 original cinematic CGI cricket biography scene. "
            "The attached board has TWO roles: upper grid is character identity/era; LOWER PHOTO is the exact LEFT-HANDED batting pose. "
            "Reproduce the LOWER PHOTO's anatomical pose and grip without mirroring: same batting direction, same leading leg, same shoulders, "
            "same relative forearms, same hand stack on bat. The real photo is Yuvraj, a LEFT-HANDED batter. "
            "Transform into the CGI character from the upper grid with plain unbranded blue cricket kit, navy helmet, pads and gloves. "
            "Make an original generic stadium, different lighting and illustrative art, not a copy of the source photo. "
            "No logos, letters, sponsors or watermarks anywhere including bat blade and gloves. "
            "The ball is not required; prioritize visible coherent left-handed pose. "
            f"Scene {item['shot_id']}: show full-body follow-through with generous space around both wrists and bat. "
            "For later-era scenes use age-appropriate shorter hair; never let the name or camera direction flip the pose.")
    else:
        item["repair_prompt"] += " Use only UPPER GRID for identity when a person is requested. Ignore LOWER POSE PHOTO for equipment-only or portrait scenes."
p.write(request_path, audit)
print(target)
