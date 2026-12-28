"""Resume a scheduled Sonia commission that stopped before production."""
import hashlib
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import helios_repair_coordination, provider_capacity, sonia_outliers

TRIGGER = "alternate-day-sonia-travel"
IST = timezone(timedelta(hours=5, minutes=30))


def scheduled_origin(runtime, job_id: str, require_today: bool = True):
    """Fresh research is day-bound; sealed paid delivery may finish overnight."""
    previous = runtime.get_job(job_id)
    if (not previous or previous["agent_id"] != "helios" or previous["mode"] != "execute"
            or not ((previous["status"] == "blocked" and (previous.get("error") or "").startswith(
                "RuntimeError: No corroborated Sanjeevani yt-dlp outlier;"))
                or (not require_today and previous["status"] == "completed" and not previous.get("error")))
            or (require_today and datetime.fromisoformat(previous["created_at"]).astimezone(IST).date() != datetime.now(IST).date())
            or not runtime._job_fired_by_trigger(TRIGGER, job_id)):
        raise ValueError("Expected today's scheduled Sonia research block")
    return previous


def resume_research(job_id: str, receipt_path: Path, receipt_sha256: str, *, replaces: str = ""):
    from . import runtime

    previous = scheduled_origin(runtime, job_id)
    outputs = (runtime._home() / "agent_outputs").resolve()
    receipt_path = receipt_path.resolve(strict=True)
    if not receipt_path.is_relative_to(outputs):
        raise ValueError("Reviewed research must be under agent_outputs")
    raw = receipt_path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != receipt_sha256:
        raise ValueError("Reviewed research hash changed")
    receipt = json.loads(raw)
    if not str(receipt.get("viewers_question") or "").strip():
        raise ValueError("Reviewed research requires the viewer question")
    def load_snapshot(path, digest):
        snapshot = Path(path).read_bytes()
        if hashlib.sha256(snapshot).hexdigest() != digest:
            raise ValueError("Sanjeevani snapshot hash changed")
        pack = json.loads(snapshot)
        if datetime.fromtimestamp(pack["captured"], IST).date() != datetime.now(IST).date():
            raise ValueError("Sanjeevani snapshot is outside today's commission")
        return pack

    pack = load_snapshot(receipt["research_snapshot"], receipt["research_snapshot_sha256"])
    support_pack = pack
    if "corroboration_snapshot" in receipt:
        support_pack = load_snapshot(receipt["corroboration_snapshot"], receipt["corroboration_snapshot_sha256"])
    outlier, corroboration = receipt["outlier"], receipt["corroboration"]
    if (receipt.get("original_job") != job_id or receipt.get("status") != "reviewed_research_pick"
            or outlier not in pack["outliers"]
            or corroboration not in support_pack["outliers"] + support_pack["supporting"]
            or not sonia_outliers.supports_brief(receipt["brief"], [outlier, corroboration])):
        raise ValueError("Reviewed research does not bind today's commission to corroborated evidence")
    brand = runtime._youtube_sonia_brand()
    prior = runtime._sonia_recent_topics(
        runtime.memory.prior_titles("12", brand["vault_floor_name"]), limit=25, include_shorts=False)
    if repeat := runtime._sonia_brief_repeat(receipt["brief"], prior):
        raise ValueError(f"Reviewed topic repeats Sonia coverage: {repeat}")
    provider_capacity.require_available("elevenlabs")
    with helios_repair_coordination.external_repair_guard(runtime._connect, previous):
        with runtime._connect() as db:
            bound = db.execute(
                """SELECT id, status, error, external_job, task FROM jobs WHERE json_valid(task)
                   AND (json_extract(task,'$.fallback_of')=? OR json_extract(task,'$.origin_job')=?
                        OR json_extract(task,'$.parent_job')=? OR json_extract(task,'$.origin_job')=?)""",
                (job_id, job_id, replaces or job_id, replaces or job_id),
            ).fetchall()
        if replaces:
            if len(bound) != 1 or bound[0]["id"] != replaces:
                raise ValueError("Expected one blocked Sonia predecessor and no production children")
            failed = bound[0]
            task = json.loads(failed["task"])
            if (failed["status"] != "blocked" or failed["external_job"]
                    or failed["error"] != "KeyError: 'viewers_question'"
                    or task.get("fallback_of") != job_id
                    or task.get("stage") != "reviewed_research_resume"
                    or task.get("reviewed_outlier_receipt", {}).get("sha256") == receipt_sha256):
                raise ValueError("Predecessor must have stopped before production on the missing viewer question")
        elif bound:
            raise ValueError(f"Existing Sonia successor or child {bound[0]['id']} requires reconciliation")
        dedupe = f"sonia-reviewed-research-resume:{job_id}"
        replacement = {"replaces": replaces} if replaces else {}
        if replaces:
            dedupe += f":replace:{replaces}"
        with helios_repair_coordination.repair_dispatch(previous, receipt_sha256):
            return runtime.enqueue_job(
                "helios", json.dumps({
                    "brand": "sonia_travel_vlogs", "stage": "reviewed_research_resume",
                    "fallback_of": job_id, "original_task": previous["task"],
                    "reviewed_outlier_receipt": {"path": str(receipt_path), "sha256": receipt_sha256},
                    **replacement,
                }), mode=previous["mode"], tier=previous["tier"], reserved=True,
                dedupe_key=dedupe,
            )



def _delivery_origin(runtime, job_id: str):
    """Keep the sealed fallback origin while verifying its scheduled parent."""
    try:
        return scheduled_origin(runtime, job_id, False)
    except ValueError:
        job = runtime.get_job(job_id)
        if not job or (job["agent_id"], job["mode"], job["status"]) != ("helios", "execute", "completed"):
            raise
        brief = json.loads(job.get("task") or "{}")
        brand = "sonia_travel_vlogs"
        if brief.get("brand") != brand or brief.get("stage") != "topic_fallback":
            raise
        parent_id = brief.get("fallback_of")
        hold_id = brief.get("editorial_hold_job")
        child_id = (json.loads(job["result"]).get("handed_to") or {}).get("job_id")
        if not all((parent_id, hold_id, child_id)) or parent_id == job_id:
            raise
        parent = scheduled_origin(runtime, parent_id, False)
        if parent["status"] != "completed":
            raise
        for key, origin, status in ((hold_id, parent_id, "failed"), (child_id, job_id, "completed")):
            row = runtime.get_job(key)
            if not row or (row["agent_id"], row["mode"], row["status"]) != ("fabula", "execute", status):
                raise
            task = json.loads(row["task"])
            if task.get("brand") != brand or task.get("origin_job") != origin:
                raise
        return job


def release_reviewed_render(job_id: str, review_path: Path, review_sha256: str):
    """Continue a held scheduled master through the normal HELIOS report."""
    from . import runtime, travel_editorial, yatra_obs

    held = runtime.get_job(job_id)
    if not held or (held["agent_id"], held["mode"], held["status"]) != ("yatra", "execute", "completed"):
        raise ValueError("Expected a completed YATRA render")
    task, result = json.loads(held["task"]), json.loads(held["result"])
    if (task.get("stage") != "render" or task.get("hold_for_editorial_qc") is not True
            or result.get("status") != "awaiting_editorial_qc" or result.get("handed_to")
            or not result["cut"]["qc"]["ok"] or result.get("published") is not False):
        raise ValueError("Expected a technically verified master on editorial hold")
    # The master and paid/source receipts below bind the existing commission.
    # Completing it after midnight must not require a new research run.
    origin = _delivery_origin(runtime, task["origin_job"])
    checkpoint = task["checkpoint"]
    root = (runtime._YATRA_ASSET_ROOT / result["asset_folder"]).resolve()
    root.relative_to(runtime._YATRA_ASSET_ROOT.resolve())
    master = root / "edit/master.mp4"
    raw = review_path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != review_sha256:
        raise ValueError("Editorial review hash changed")
    review = json.loads(raw)
    digest = result["master_sha256"]
    if (review.get("decision") != "release_to_private_packaging"
            or review.get("render_job") != job_id or review.get("master_sha256") != digest
            or not review.get("findings") or result["lao_job"] != checkpoint
            or Path(result["cut"]["master"]).resolve() != master):
        raise ValueError("Editorial review is not bound to this held master")
    with helios_repair_coordination.external_repair_guard(runtime._connect, held):
        if travel_editorial.digest(master) != digest:
            raise ValueError("Rendered master hash changed")
        preview = travel_editorial.visual_handoff(root, digest)
        if travel_editorial.digest(preview["receipt"]) != review["visual_review_sha256"]:
            raise ValueError("Encoded evidence review hash changed")
        visuals_path = Path(task["visuals_receipt"])
        visuals = yatra_obs.validate_visuals_receipt(visuals_path, checkpoint=checkpoint, asset_root=root)
        capture = yatra_obs.validate_capture_receipt(
            Path(task["oculus_receipt"]), checkpoint=checkpoint, asset_root=root, visuals_receipt=visuals_path)
        context = visuals["context"]
        if context["origin_job"] != origin["id"]:
            raise ValueError("Visual receipts belong to another commission")
        payload = {
            "brand": "sonia_travel_vlogs", "worker": "yatra", "format": "travel_video_production",
            "title": context["video_title"], "published": False, "output": f"LAO job {checkpoint}",
            "lao_job": checkpoint, "asset_folder": result["asset_folder"], "master_sha256": digest,
            "origin_job": origin["id"], "render_job": job_id, "visual_review": preview, "cut": result["cut"],
            "editorial_review": {"path": str(review_path.resolve()), "sha256": review_sha256},
            "captures": capture,
            **{key: context.get(key) for key in ("opening_map", "footage", "obs_plan", "narration", "music")},
        }
        return runtime.enqueue_job("helios", json.dumps(payload), mode="report", tier="fast",
                                   dedupe_key=runtime._travel_handoff_key(payload, "helios-report"))
