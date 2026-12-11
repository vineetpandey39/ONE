"""Resume the scheduled static post after a pre-handoff IRIS restart."""

from contextlib import closing
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3

from . import helios_repair_coordination as coordination, lao_checkpoint_recovery, runtime

TRIGGER = "daily-imagineindia-before-after"
PROCESS = "ImagineIndia Before/After Post"
IST = timezone(timedelta(hours=5, minutes=30))


def _business_date(timestamp):
    return datetime.fromisoformat(timestamp.replace("Z", "+00:00")).astimezone(IST).date()


def _check_local_checkpoint(previous, scheduled_for, today):
    job_id = previous["id"]
    scheduled = datetime.fromtimestamp(scheduled_for, IST)
    if (previous["agent_id"] != "ia" or previous["mode"] != "execute"
            or previous["status"] != "failed" or previous["external_job"] or previous["result"]
            or not previous["error"].startswith("Orphaned by a restart before it recorded an external job.")):
        raise ValueError("IRIS job is outside the pre-handoff restart contract")
    if scheduled.date() != today or _business_date(previous["created_at"]) != today:
        raise ValueError("IRIS recovery requires today's IST slot")
    home = runtime._home()
    with closing(sqlite3.connect((home / "company_triggers.db").as_uri() + "?mode=ro", uri=True)) as db:
        fire = db.execute(
            "SELECT f.id FROM trigger_fires f JOIN triggers t ON t.id=f.trigger_id "
            "WHERE f.trigger_id=? AND f.scheduled_for=? AND f.job_id=? "
            "AND f.outcome='enqueued' AND t.enabled=1", (TRIGGER, scheduled_for, job_id),
        ).fetchone()
    if fire is None:
        raise ValueError("original enabled scheduled trigger receipt is missing")
    with closing(runtime._connect()) as db:
        child = db.execute(
            "SELECT id FROM jobs WHERE agent_id='muse' AND "
            "json_extract(CASE WHEN json_valid(task) THEN task ELSE '{}' END, '$.origin_job')=?",
            (job_id,),
        ).fetchone()
        active = db.execute(
            "SELECT id FROM jobs WHERE agent_id IN ('ia','muse') "
            "AND status IN ('reserved','queued','running') LIMIT 1",
        ).fetchone()
    if child or active:
        raise coordination.RepairDeferred(f"existing floor job requires reconciliation: {(child or active)[0]}")
    if (home / "agent_outputs" / f"{job_id}.md").exists():
        raise coordination.RepairDeferred("existing IRIS brief requires reconciliation")
    return fire[0]


def resume_before_after(job_id: str, scheduled_for: float, evidence_dir: Path) -> dict:
    """Queue the original task only after confirming no worker or LAO side effect."""
    previous = runtime.get_job(job_id)
    if previous is None:
        raise ValueError("original IRIS job is missing")
    with coordination.external_repair_guard(runtime._connect, previous):
        today = datetime.now(IST).date()
        fire_id = _check_local_checkpoint(previous, scheduled_for, today)
        api = lao_checkpoint_recovery.client()
        process, scope = api.find_process(PROCESS, "production")
        if process.get("name") != PROCESS or scope != "production" or not process.get("enabled"):
            raise ValueError("enabled LAO production process is missing")
        process_id = process["id"]
        jobs = api.get("/jobs", scope=scope, process_id=process_id)
        if not isinstance(jobs, list) or any(job.get("process_id") != process_id for job in jobs):
            raise ValueError("LAO process job history could not be verified")
        for job in jobs:
            if (job["status"] in {"Pending", "Assigned", "Running"}
                    or _business_date(job["created_at"]) >= today):
                raise coordination.RepairDeferred(f"existing LAO job requires reconciliation: {job['id']}")
        current = runtime.get_job(job_id)
        if current != previous:
            raise coordination.RepairDeferred("original IRIS job changed during reconciliation")
        _check_local_checkpoint(current, scheduled_for, datetime.now(IST).date())
        evidence_dir = Path(evidence_dir)
        checkpoint = evidence_dir / "iris-before-after-checkpoint.json"
        evidence = {"original_job_id": job_id, "trigger_id": TRIGGER, "fire_id": fire_id,
                    "scheduled_for": scheduled_for, "business_date": today.isoformat(),
                    "lao_process_id": process_id, "lao_jobs_checked": len(jobs),
                    "checkpoint": "before IRIS brief and MUSE dispatch"}
        checkpoint.write_text(json.dumps(evidence, indent=2), encoding="utf-8")
        queued = runtime.enqueue_job("ia", previous["task"], mode=previous["mode"], tier=previous["tier"],
                                     dedupe_key=f"{TRIGGER}:{scheduled_for}:resume:{job_id}")
        evidence["replacement_job_id"] = queued["id"]
        (evidence_dir / "iris-before-after-recovery-link.json").write_text(
            json.dumps(evidence, indent=2), encoding="utf-8",
        )
    return queued
