"""Resume an exhausted scheduled commission from an explicitly reviewed brief."""
import json
from datetime import datetime
from pathlib import Path

from . import helios_repair_coordination as coordination
from . import origin_to_ovation as channel

TRIGGER = "alternate-day-origin-to-ovation"


def resume_commission(job_id: str, reviewed_queue: Path, sha256: str):
    from . import runtime

    previous = runtime.get_job(job_id)
    today = datetime.now(channel.IST).date()
    if (not previous or previous["agent_id"] != "helios" or previous["mode"] != "execute"
            or previous["status"] != "failed" or previous.get("external_job")
            or not previous["error"].startswith("No evidence-backed, duplicate-safe canonical subject")
            or datetime.fromisoformat(previous["created_at"]).astimezone(channel.IST).date() != today
            or not runtime._job_fired_by_trigger(TRIGGER, job_id)):
        raise ValueError("Expected today's failed scheduled Origin to Ovation commission")
    reviewed_queue = reviewed_queue.resolve(strict=True)
    if channel.digest(reviewed_queue) != sha256:
        raise ValueError("Reviewed commission queue hash changed")
    checkpoint = channel.read(reviewed_queue)
    if (checkpoint.get("origin_job_id") != job_id or checkpoint.get("business_date") != today.isoformat()
            or len(checkpoint.get("candidates", [])) != 1):
        raise ValueError("Reviewed commission must bind one candidate to the original scheduled job")
    with coordination.external_repair_guard(runtime._connect, previous):
        with runtime._connect() as db:
            active = db.execute(
                """SELECT id FROM jobs WHERE
                   (agent_id IN ('helios','chandan') AND status IN ('reserved','queued','running'))
                   OR CASE WHEN json_valid(task) THEN
                      coalesce(json_extract(task,'$.recovery_of'),'')=?
                      OR coalesce(json_extract(task,'$.parent_job'),'')=?
                   ELSE 0 END LIMIT 1""", (job_id, job_id),
            ).fetchone()
        if active:
            raise coordination.RepairDeferred(f"Existing work {active['id']} requires reconciliation")
        with coordination.repair_dispatch(previous, sha256):
            payload = channel.commission_next(previous, reviewed_queue=reviewed_queue)
            return runtime.enqueue_job(
                "helios", json.dumps({**payload, "recovery_of": job_id, "reviewed_queue_sha256": sha256}),
                mode=previous["mode"], tier=previous["tier"], reserved=True,
                dedupe_key=f"origin-to-ovation:commission:{job_id}:{payload['mission_id']}",
            )
