"""Resume a scheduled Sonia commission that stopped before production."""
import hashlib
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import helios_repair_coordination, provider_capacity, sonia_outliers

TRIGGER = "alternate-day-sonia-travel"
IST = timezone(timedelta(hours=5, minutes=30))


def scheduled_origin(runtime, job_id: str):
    previous = runtime.get_job(job_id)
    if (not previous or previous["agent_id"] != "helios" or previous["mode"] != "execute"
            or previous["status"] != "blocked"
            or not previous["error"].startswith("RuntimeError: No corroborated Sanjeevani yt-dlp outlier;")
            or datetime.fromisoformat(previous["created_at"]).astimezone(IST).date() != datetime.now(IST).date()
            or not runtime._job_fired_by_trigger(TRIGGER, job_id)):
        raise ValueError("Expected today's scheduled Sonia research block")
    return previous


def resume_research(job_id: str, receipt_path: Path, receipt_sha256: str):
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
                """SELECT id FROM jobs WHERE json_valid(task)
                   AND (json_extract(task,'$.fallback_of')=? OR json_extract(task,'$.origin_job')=?)""",
                (job_id, job_id),
            ).fetchone()
        if bound:
            raise ValueError(f"Existing Sonia successor or child {bound['id']} requires reconciliation")
        with helios_repair_coordination.repair_dispatch(previous, receipt_sha256):
            return runtime.enqueue_job(
                "helios", json.dumps({
                    "brand": "sonia_travel_vlogs", "stage": "reviewed_research_resume",
                    "fallback_of": job_id, "original_task": previous["task"],
                    "reviewed_outlier_receipt": {"path": str(receipt_path), "sha256": receipt_sha256},
                }), mode=previous["mode"], tier=previous["tier"], reserved=True,
                dedupe_key=f"sonia-reviewed-research-resume:{job_id}",
            )
