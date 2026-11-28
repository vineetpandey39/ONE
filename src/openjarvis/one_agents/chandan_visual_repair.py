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
    identity_reference = Path(manifest["character_reference"])
    if p.digest(identity_reference) != audit["reference_sha256"]:
        raise ValueError("Reviewed reference changed")
    reference = Path(audit.get("conditioning_reference") or identity_reference)
    if not reference.resolve().is_relative_to(path.resolve()) or not reference.is_file():
        raise ValueError("Repair conditioning must be mission-scoped")
    staging = path / "production" / audit.get("staging_name", "visual-repair-v1")
    if not staging.resolve().is_relative_to((path / "production").resolve()):
        raise ValueError("Repair staging escapes mission")
    staging.mkdir(exist_ok=True)
    plan = {s["shot_id"]: s for s in p.read(path / "production/master-v1/shot-plan.json")}
    shots = []
    for item in audit["rejected"]:
        if payload.get("shot_ids") and item["shot_id"] not in payload["shot_ids"]:
            continue
        original = Path(item["original"])
        if p.digest(original) != item["original_sha256"]:
            raise ValueError("Rejected source changed before review")
        shots.append({"shot_id": item["shot_id"], "reference": item.get("conditioning_reference", str(reference)),
                      "image": str(staging / (item["shot_id"] + ".png")),
                      "prompt": item["repair_prompt"]})
    p.image_batch_provider(path, shots)
    receipt = {"status": "visual_review_required", "reference_sha256": p.digest(identity_reference),
               "candidates": [{"shot_id": s["shot_id"], "image": s["image"],
                               "sha256": p.digest(Path(s["image"]))} for s in shots],
               "originals_preserved": True, "upload_authorized": False}
    p.write(path / "runtime/visual-repair-result.json", receipt)
    return {"_blocked": True, **receipt,
            "blocked_reason": "Corrected candidates require visual QC before replacement and final render"}
