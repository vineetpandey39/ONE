"""Resume a scheduled HERMES discovery attempt before any book was commissioned."""

from contextlib import closing
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import sqlite3

from openjarvis.one_agents import floor_watch, helios_repair_coordination, runtime


def is_discovery_resume(job: dict) -> bool:
    """Recognize only a queue-authorized checkpoint at the execution gate."""
    with closing(runtime._connect()) as db:
        if not db.execute(
            "SELECT 1 FROM sqlite_master WHERE name='hermes_discovery_resumes' AND type='table'"
        ).fetchone():
            return False
        return bool(db.execute(
            "SELECT 1 FROM hermes_discovery_resumes r JOIN jobs j ON j.id=r.job_id "
            "WHERE j.id=? AND j.resume_count=? AND j.resume_count=r.revision "
            "AND j.task=r.task AND j.agent_id='hermes' AND j.status='running' "
            "AND j.mode='execute' AND j.external_job=''",
            (job["id"], job["resume_count"]),
        ).fetchone())


def reserve_discovery(job_id: str, checkpoint_dir: Path) -> dict:
    """Preserve the old attempt, then reserve the same mission for discovery."""
    home = runtime._home()
    ist = timezone(timedelta(hours=5, minutes=30))
    triggers = (home / "company_triggers.db").resolve().as_uri()
    with closing(sqlite3.connect(triggers + "?mode=ro", uri=True)) as db:
        slot = db.execute(
            "SELECT f.scheduled_for FROM trigger_fires f JOIN triggers t ON t.id=f.trigger_id "
            "WHERE f.job_id=? AND t.id='weekly-kdp-book-factory' AND t.agent_id='hermes' "
            "AND t.enabled=1 AND f.outcome='enqueued'", (job_id,),
        ).fetchone()
    if not slot or datetime.fromtimestamp(slot[0], ist).date() != datetime.now(ist).date():
        raise ValueError("Expected an enabled, current-day weekly HERMES slot")

    with closing(runtime._connect()) as db:
        row = db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
    previous = dict(row) if row else None
    if (not previous or previous["agent_id"] != "hermes" or previous["mode"] != "execute"
            or previous["status"] not in {"blocked", "completed"} or previous.get("external_job")):
        raise ValueError("Expected a blocked HERMES discovery job with no external production")
    result = json.loads(previous["result"])
    if (previous["status"] == "completed" and result.get("governed") == "refused"
            and result.get("reason", "").startswith("this job id has already been executed;")
            and previous["resume_count"] > 0):
        prior = checkpoint_dir / f"{job_id}-before-resume-{previous['resume_count']}.json"
        archived = json.loads(prior.read_text(encoding="utf-8"))
        blocked = archived["previous_job"]
        if (archived["job_id"] != job_id or archived["scheduled_for"] != slot[0]
                or blocked["status"] != "blocked" or blocked["task"] != previous["task"]):
            raise ValueError("Execution refusal has no matching blocked discovery checkpoint")
        result = json.loads(blocked["result"])
    elif previous["status"] != "blocked":
        raise ValueError("Expected a blocked HERMES discovery job")
    snapshot = home / "agent_outputs" / "research" / f"{job_id}-trending-now.json"
    if (result.get("mode") != "blocked"
            or Path(result.get("radar_snapshot", "")).resolve() != snapshot.resolve()):
        raise ValueError("Expected the original blocked discovery checkpoint")
    raw = snapshot.read_bytes()
    radar = json.loads(raw)
    if (radar.get("contract") != "one.floor05.book-demand/v1"
            or radar.get("commissioning_eligible") is not False
            or radar.get("candidates") != [] or radar.get("items") != []):
        raise ValueError("Only empty discovery can be retried through this contract")

    mission_db = (home / "publishing_missions.db").resolve().as_uri()
    agents = floor_watch.floor_agents("hermes")
    with helios_repair_coordination.external_repair_guard(runtime._connect, previous):
        with closing(runtime._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            live = db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
            if live is None or dict(live) != previous:
                raise ValueError("HERMES job changed during recovery")
            if db.execute(
                "SELECT 1 FROM jobs WHERE mode!='watch' AND agent_id IN ("
                + ",".join("?" for _ in agents) + ") AND status IN ('queued','running','reserved')",
                agents,
            ).fetchone():
                raise ValueError("Publishing floor has active work")
            with closing(sqlite3.connect(mission_db + "?mode=ro", uri=True)) as missions:
                events = missions.execute(
                    "SELECT id,job_id,event_type FROM events WHERE mission_id=? ORDER BY id",
                    (job_id,),
                ).fetchall()
            if (not any(event[2] == "research_blocked" for event in events)
                    or any(event[1] != job_id or event[2] not in {
                        "research_started", "freshness_gate_completed", "research_blocked",
                        "state_reconciled",
                    } for event in events)):
                raise ValueError("Mission history does not prove discovery stopped before handoff")

            revision = int(previous.get("resume_count") or 0) + 1
            checkpoint = checkpoint_dir / f"{job_id}-before-resume-{revision}.json"
            archived_snapshot = checkpoint.with_suffix(".radar.json")
            with archived_snapshot.open("xb") as handle:
                handle.write(raw)
            with checkpoint.open("x", encoding="utf-8") as handle:
                json.dump({
                    "job_id": job_id, "mission_id": job_id, "scheduled_for": slot[0],
                    "replacement_resume_count": revision, "previous_job": previous,
                    "previous_events": events, "previous_snapshot": str(archived_snapshot),
                    "previous_snapshot_sha256": hashlib.sha256(raw).hexdigest(),
                }, handle, indent=2)
            db.execute(
                "CREATE TABLE IF NOT EXISTS hermes_discovery_resumes "
                "(job_id TEXT PRIMARY KEY, revision INTEGER NOT NULL, task TEXT NOT NULL)"
            )
            db.execute(
                "INSERT OR REPLACE INTO hermes_discovery_resumes VALUES (?, ?, ?)",
                (job_id, revision, previous["task"]),
            )
            db.execute(
                "UPDATE jobs SET status='reserved', progress=0, error='', result='', "
                "heartbeat_at='', updated_at=?, resume_count=? WHERE id=?",
                (runtime._now(), revision, job_id),
            )
            reserved = db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
    return dict(reserved)
