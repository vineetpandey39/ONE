"""Preserve failed candidates and retry only three visually rejected frames."""
import json
from openjarvis.one_agents import origin_to_ovation as p, runtime as r

root = p.ROOT / "missions/yuvraj-singh-2026-11-28"
prior = r.get_job("chandan-17e96fac1274")
assert prior["status"] not in {"running", "queued", "reserved"}, prior["status"]
request = root / "runtime/visual-repair-request.json"
audit = p.read(request)
p.write(root / "runtime/visual-repair-request-before-final-three.json", audit)
review = p.read(root / "runtime/visual-repair-approval.json")
pose = root / "production/visual-repair-v3/P62.png"
assert review["shots"]["P62"]["sha256"] == p.digest(pose)
archive = root / "production/visual-repair-v3/rejected-editorial"
archive.mkdir(exist_ok=True)
briefs = {
    "P51": "Create ONE 16:9 cinematic CGI illustration of the single adult protagonist from the attached identity sheet, 2012 bottom row: navy cap, short side hair, blue cricket shirt. Frontal medium close-up on an EMPTY cricket outfield. Determined expression. ONLY ONE PERSON IN THE ENTIRE FRAME. No teammates, background people, copies, clones, collage, text, logos or medical imagery. Scene P51.",
    "P54": "Create ONE 16:9 cinematic CGI illustration. Single adult protagonist from attached identity sheet, 2012 bottom row, navy cap and short side hair, plain blue cricket training shirt and trousers. Medium-wide FRONT three-quarter view walking alone out of empty practice nets in daylight. Both natural hands relaxed and visible. ONLY ONE PERSON IN THE ENTIRE FRAME. No teammates, background people, copies, clones, bat, text, logos or medical imagery. Scene P54.",
    "P53": "IMAGE-TO-IMAGE: Use the attached APPROVED LEFT-HANDED CGI BATTING FRAME as the exact pose reference. Preserve image orientation, connected arms and hand stack: anatomical RIGHT hand nearest handle knob, anatomical LEFT hand nearest blade. The COMPLETE WOODEN BAT BLADE must be clearly visible extending to UPPER LEFT, handle continuous through both gloves. Preserve blue kit, helmet, identity and correct left-handed action. Vary background stadium lighting only, with a slightly tighter medium-full frame including the bat and both feet. No missing bat, mirrored pose, extra limbs, logos or text. ONE 16:9 cinematic CGI frame. Scene P53."
}
for item in audit["rejected"]:
    sid = item["shot_id"]
    if sid not in briefs:
        continue
    candidate = root / "production/visual-repair-v3" / (sid + ".png")
    backup = archive / (sid + "-" + p.digest(candidate)[:12] + ".png")
    assert candidate.resolve().is_relative_to(root.resolve())
    candidate.rename(backup)
    item["repair_prompt"] = briefs[sid]
    if sid == "P53":
        item["conditioning_reference"] = str(pose)
p.write(request, audit)
payload = {"brand": "origin_to_ovation", "mission_id": root.name,
    "stage": "produce", "from_agent": "helios", "parent_job": "helios-f8afd62e01a1",
    "continuation_of": prior["id"], "checkpoint": "visual_qc_repair",
    "evidence": {str(request): p.digest(request), str(pose): p.digest(pose)}}
job = r.enqueue_job("chandan", json.dumps(payload), mode="execute", reserved=True)
p.write(root / "runtime/visual-repair-final-three-job.json", job)
print(job["id"])
