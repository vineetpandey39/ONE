"""Generate rejected scenes into staging; never turn provider success into QC."""
from pathlib import Path
from . import origin_to_ovation as p


def run(path, payload):
    audit_path = path / "runtime/visual-repair-request.json"
    bound = next((sha for name, sha in payload.get("evidence", {}).items()
                  if Path(name).resolve() == audit_path.resolve()), None)
    if bound != p.digest(audit_path):
        raise ValueError("Visual repair requires a hash-bound request")
    audit = p.read(audit_path)
    manifest = p.read(path / "mission.json")
    reference = Path(manifest["character_reference"])
    if p.digest(reference) != audit["reference_sha256"]:
        raise ValueError("Reviewed reference changed")
    staging = path / "production/visual-repair-v1"
    staging.mkdir(exist_ok=True)
    plan = {s["shot_id"]: s for s in p.read(path / "production/master-v1/shot-plan.json")}
    shots = []
    for item in audit["rejected"]:
        original = Path(item["original"])
        if p.digest(original) != item["original_sha256"]:
            raise ValueError("Rejected source changed before review")
        shots.append({"shot_id": item["shot_id"], "reference": str(reference),
                      "image": str(staging / (item["shot_id"] + ".png")),
                      "prompt": item["repair_prompt"]})
    p.image_batch_provider(path, shots)
    receipt = {"status": "visual_review_required", "reference_sha256": p.digest(reference),
               "candidates": [{"shot_id": s["shot_id"], "image": s["image"],
                               "sha256": p.digest(Path(s["image"]))} for s in shots],
               "originals_preserved": True, "upload_authorized": False}
    p.write(path / "runtime/visual-repair-result.json", receipt)
    return {"_blocked": True, **receipt,
            "blocked_reason": "Corrected candidates require visual QC before replacement and final render"}
