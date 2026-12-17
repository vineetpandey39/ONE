"""Generate rejected scenes into staging; never turn provider success into QC."""
from pathlib import Path
import shutil
from . import origin_to_ovation as p


def request_file(path, payload):
    from re import fullmatch
    revision = payload.get("repair_revision")
    if revision is None:
        return path / "runtime/visual-repair-request.json"
    if not fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", revision):
        raise ValueError("Invalid visual repair revision")
    return path / "runtime/visual-repair" / revision / "request.json"


def run(path, payload):
    audit_path = request_file(path, payload)
    bound = next((sha for name, sha in payload.get("evidence", {}).items()
                  if Path(name).resolve() == audit_path.resolve()), None)
    if bound != p.digest(audit_path):
        raise ValueError("Visual repair requires a hash-bound request")
    audit = p.read(audit_path)
    revised = payload.get("repair_revision") is not None
    manifest = p.read(path / "mission.json")
    identity_reference = Path(manifest["character_reference"])
    if p.digest(identity_reference) != audit["reference_sha256"]:
        raise ValueError("Reviewed reference changed")
    reference = Path(audit.get("conditioning_reference") or identity_reference)
    if not reference.resolve().is_relative_to(path.resolve()) or not reference.is_file():
        raise ValueError("Repair conditioning must be mission-scoped")
    staging_name = ("visual-repair-" + payload["repair_revision"] if revised
                    else audit.get("staging_name", "visual-repair-v1"))
    staging = path / "production" / staging_name
    if not staging.resolve().is_relative_to((path / "production").resolve()):
        raise ValueError("Repair staging escapes mission")
    shots = []
    for item in audit["rejected"]:
        if payload.get("shot_ids") and item["shot_id"] not in payload["shot_ids"]:
            continue
        original = Path(item["original"])
        if p.digest(original) != item["original_sha256"]:
            raise ValueError("Rejected source changed before review")
        conditioning = Path(item.get("conditioning_reference", str(reference))).resolve()
        if revised and (not conditioning.is_relative_to(path.resolve()) or not conditioning.is_file()
                        or payload["evidence"].get(str(conditioning)) != p.digest(conditioning)):
            raise ValueError("Revised repair conditioning requires bound mission evidence")
        shots.append({"shot_id": item["shot_id"], "reference": str(conditioning),
                      "image": str(staging / (item["shot_id"] + ".png")),
                      "prompt": item["repair_prompt"]})
    # Reattach conditioning when changing between identity portraits and action
    # poses. A reference from an old turn may no longer be in model context.
    groups = {}
    for shot in shots:
        groups.setdefault(shot["reference"], []).append(shot)
    if not shots:
        raise ValueError("Visual repair has no scoped shots")
    staging.mkdir(exist_ok=True)
    provider_results = []
    for index, group in enumerate(groups.values()):
        options = {}
        if revised or audit.get("staging_name"):
            options["checkpoint_dir"] = path / "runtime" / "visual-repair" / bound / str(index)
        provider_results.append(p.image_batch_provider(path, group, reference_already_attached=False, **options))
    receipt = {"status": "visual_review_required", "reference_sha256": p.digest(identity_reference),
               "candidates": [{"shot_id": s["shot_id"], "image": s["image"],
                               "sha256": p.digest(Path(s["image"]))} for s in shots],
               "provider_results": provider_results, "originals_preserved": True, "upload_authorized": False}
    target = audit_path.with_name("result.json") if revised else path / "runtime/visual-repair-result.json"
    p.write(target, receipt)
    return {"_blocked": True, **receipt,
            "blocked_reason": "Corrected candidates require visual QC before replacement and final render"}


def render_reviewed(path, payload):
    """Apply only hash-reviewed candidates, retain originals, rebuild cached cut."""
    review_path = path / "runtime/visual-repair-approval.json"
    bound = next((sha for name, sha in payload.get("evidence", {}).items()
                  if Path(name).resolve() == review_path.resolve()), None)
    if bound != p.digest(review_path):
        raise ValueError("Render requires a hash-bound visual approval")
    review = p.read(review_path)
    audit = p.read(path / "runtime/visual-repair-request.json")
    if review.get("status") != "passed" or not review.get("reviewer"):
        raise ValueError("Visual approval missing")
    master = path / "production/master-v1"
    archive = path / "production/pre-visual-repair-archive"
    archive.mkdir(exist_ok=True)
    for item in audit["rejected"]:
        gate = review["shots"].get(item["shot_id"], {})
        source = Path(gate.get("candidate", ""))
        if (not source.resolve().is_relative_to((path / "production").resolve())
                or not source.is_file() or p.digest(source) != gate.get("sha256")
                or gate.get("anatomy") is not True or gate.get("visual") is not True):
            raise ValueError("Unreviewed repair: " + item["shot_id"])
        if item["shot_id"] in review["batting_shots"] and gate.get("left_handed") is not True:
            raise ValueError("Left-handed action approval required")
    # Validate every candidate before replacing anything. Re-entry is idempotent.
    for item in audit["rejected"]:
        target = Path(item["original"])
        if not target.resolve().is_relative_to(master.resolve()):
            raise ValueError("Original target escapes master")
        backup = archive / (item["shot_id"] + "-" + item["original_sha256"][:12] + ".png")
        if not backup.exists():
            if p.digest(target) != item["original_sha256"]:
                raise ValueError("Original changed")
            shutil.copy2(target, backup)
        candidate = Path(review["shots"][item["shot_id"]]["candidate"])
        if not target.samefile(candidate):
            shutil.copy2(candidate, target)
    for filename in ("master.mp4", "technical-qc.json", "shot-plan.json", "editorial-metadata.json"):
        source = master / filename
        if source.is_file() and not (archive / filename).exists():
            shutil.copy2(source, archive / filename)
    metadata_path = master / "editorial-metadata.json"
    metadata = p.read(metadata_path)
    thumbnail_fix = next((s for s in audit["rejected"] if s["shot_id"] == "thumbnail-repair"), None)
    if thumbnail_fix:
        metadata["thumbnail_prompt"] = thumbnail_fix["repair_prompt"]
        # Older packages have a concept image without a thumbnail_concepts
        # metadata list. ECHO may still select that existing file.
        concept_dir = master / "thumbnails"
        if concept_dir.is_dir():
            for concept_image in concept_dir.glob("*.png"):
                old = archive / (concept_image.stem + "-thumbnail.png")
                if not old.exists():
                    shutil.copy2(concept_image, old)
                shutil.copy2(master / "thumbnail.png", concept_image)
        for concept in metadata.get("thumbnail_concepts", []):
            concept["prompt"] = thumbnail_fix["repair_prompt"]
            name = concept.get("name", "concept-01")
            concept_image = master / "thumbnails" / (name + ".png")
            if concept_image.is_file():
                old = archive / (name + "-thumbnail.png")
                if not old.exists():
                    shutil.copy2(concept_image, old)
                shutil.copy2(master / "thumbnail.png", concept_image)
        p.write(metadata_path, metadata)
    plan = p.read(master / "shot-plan.json")
    fixes = {s["shot_id"]:s for s in audit["rejected"]}
    for shot in plan:
        if shot["shot_id"] in fixes:
            shot["prompt"] = fixes[shot["shot_id"]]["repair_prompt"]
            shot["visual_qc_revision"] = "left-handed-v3"
    p.write(master / "shot-plan.json", plan)
    # A visual review can reject coded overlays independently of scene art.
    # Preserve specific kinetic facts and camera movement while removing only
    # the reviewed placeholder/schematic layers from both render plans.
    overlay_review = review.get("overlay_repair", {})
    remove_overlays = set(overlay_review.get("remove_effects_for", []))
    if remove_overlays:
        if not overlay_review.get("reason"):
            raise ValueError("Overlay cleanup requires an editorial reason")
        for name in ("shot-plan.json", "timed-shot-plan.json"):
            shots = p.read(master / name)
            for shot in shots:
                if shot["shot_id"] in remove_overlays:
                    shot.setdefault("director", {})["effects"] = []
                    shot["director"]["effect_reason"] = overlay_review["reason"]
            p.write(master / name, shots)
    from .chandan_render import render
    result = render(master)
    p.write(path / "runtime/render-result.json", result)
    return {"status": "corrected_master_rendered_review_required", "master":result["master"],
            "master_sha256":result["master_sha256"], "upload_authorized":False}
