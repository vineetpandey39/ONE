from pathlib import Path
from openjarvis.one_agents import origin_to_ovation as p

root = p.ROOT / "missions/yuvraj-singh-2026-11-28"
master = root / "production/master-v1"
manifest = p.read(root / "mission.json")
plan = p.read(master / "shot-plan.json")
action = {"P02", "P12", "P21", "P22", "P47", "P53", "P62", "P68"}
medical = {f"P{i:02}" for i in range(31, 41)}
return_era = {"P41", "P44", "P45", "P46", "P50", "P51", "P52", "P54", "P55", "P56"}
rejected = []
for s in plan:
    sid = s["shot_id"]
    reason = None
    prompt = s["prompt"]
    if sid in action:
        reason = "Handedness/grip/stance not sufficiently unambiguous for left-handed subject"
        prompt = (f"Original cinematic CGI cricket illustration of Yuvraj Singh, age {s['age']}, era {s['era']}. "
                  "Show an unmistakable LEFT-HANDED batting stance at address, before the shot. "
                  "His anatomical RIGHT shoulder and RIGHT foot lead toward the bowler; LEFT shoulder and LEFT foot are behind. "
                  "Bat held beside his anatomical LEFT hip. RIGHT glove is the TOP hand nearest the handle knob; "
                  "LEFT glove is the BOTTOM hand nearest the blade. Clearly show BOTH forearms continuously from shoulder to glove. "
                  "Three-quarter chest-side camera with full-body framing and both feet visible, neutral balanced stance. "
                  "Do not infer handedness merely from which screen side the bat appears. No mirrored right-handed pose. "
                  "Use correct crease, stumps behind batter, plain kit, pads and helmet. No logos or text. "
                  "Attach approved identity sheet; use plain navy helmet or cap and short visible side hair for 2012, age-appropriate short hair for 2017/2019.")
        if sid == "P22":
            prompt += " Use medium framing focused on both connected arms and grip, not disembodied macro hands."
    elif sid in medical:
        reason = "Medical/private reconstruction and 2012 appearance cannot be accepted as documented event"
        prompt = (f"Original 16:9 cinematic CGI SYMBOLIC cricket biography transition for beat {sid}. "
                  f"Narrative context: {s['narration']} "
                  "Show only an empty unbranded cricket ground viewed from its boundary, with a closed kit bag and folded plain navy cap on a bench. "
                  "Vary motivated camera angle and daylight for this beat. No people, patient, doctor, hospital, treatment equipment, medical records, "
                  "readable writing, awards or logos. This is a symbolic pause in cricket, not a reconstruction of a private event.")
    elif sid in return_era:
        reason = "2012 return-era hair/cap does not follow approved era reference"
        prompt += (" CORRECTION: use bottom 2012 row of attached approved reference: plain navy cap covering head, short visible side hair. "
                   "Do not repeat long uncovered curls from earlier eras. Preserve face, natural anatomy and adult age. No medical scenes.")
    elif sid == "P27":
        reason = "2007 T20 context uses white cricket balls; red-ball illustration is misleading"
        prompt = "Original cinematic CGI cricket equipment still life: six WHITE cricket balls beside one plain wooden bat on a cricket boundary, restrained floodlit bokeh, accurate leather seams, no people or logos or text."
    if reason:
        original = Path(s["image"])
        rejected.append({"shot_id": sid, "original": str(original), "original_sha256": p.digest(original),
                         "reason": reason, "repair_prompt": prompt})
thumb = master / "thumbnail.png"
rejected.append({"shot_id": "thumbnail-repair", "original": str(thumb), "original_sha256": p.digest(thumb),
    "reason": "Small batting figure has insufficiently clear handedness; remove action ambiguity",
    "repair_prompt": "Premium 16:9 cinematic CGI documentary thumbnail. Follow approved Yuvraj identity reference: one large mature front/three-quarter face in plain navy cap on left, empty floodlit CRICKET ground on right. Exact large legible headline BEYOND THE SIXES. Blue and warm gold. NO small action figure, no held bat, no hands, no medical imagery, logos, trophies or other sports."})
p.write(root / "runtime/visual-repair-request.json", {
    "status": "rejected_pending_targeted_regeneration", "scope": "75 scene contact sheets reviewed; action grip detail inspected; thumbnail included",
    "reference_sha256": p.digest(Path(manifest["character_reference"])),
    "rejected": rejected, "reviewed_scene_count": len(plan), "full_editorial_clearance": False,
    "master_sha256": p.digest(master / "master.mp4"), "upload_authorized": False})
p.write(root / "runtime/editorial-qc.json", {"status": "rejected", "mission_id":root.name,
    "master_sha256":p.digest(master/"master.mp4"), "reason":"Visual QC repair required; handedness and era defects", "upload_authorized":False})
print(len(rejected), "assets require staged regeneration")
