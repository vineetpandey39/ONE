"""Park a Short before local vision inference without holding the browser or watchdog."""
import json
from pathlib import Path

from . import render_priority


def waiting(db):
    if not db.execute("SELECT 1 FROM jobs WHERE agent_id IN ('vista','ares','lyra','helios') AND status IN ('queued','reserved') "
                      "AND error='vista_gpu_wait' LIMIT 1").fetchone():
        return False
    return render_priority.paused()


def park_research(connect, job, error, now):
    """Return only the original, still-owned HELIOS research slot to the queue."""
    if not isinstance(error, render_priority.LocalDeferred):
        return False
    with connect() as db:
        return db.execute(
            "UPDATE jobs SET status='queued',error='vista_gpu_wait',updated_at=?,resume_count=resume_count+1 "
            "WHERE id=? AND agent_id='helios' AND mode='execute' AND status='running' "
            "AND external_kind='vista_research_checkpoint' AND external_job=? AND resume_count=?",
            (now, job["id"], "vista-research:" + job["id"], job["resume_count"]),
        ).rowcount == 1


def park(connect, job, error, now, *, recover_failed=False):
    if not isinstance(error, render_priority.LocalDeferred) or not getattr(error, "vista_root", None):
        return False
    root = Path(error.vista_root)
    task = json.loads(job["task"])
    spec = task["production_spec"]
    try:
        saved = json.loads((root / "spec.json").read_bytes())
    except (OSError, ValueError):
        return False
    if (not root.name.endswith("-" + spec["slug"])
            or not (root / "footage-manifest.json").is_file()
            or (root / "editorial-hold.json").exists() or (root / "seo").exists()
            or saved.get("script_source") != "vista_writer"
            or any(saved.get(k) != spec.get(k) for k in ("slug", "slot", "story", "slot_contract"))):
        return False
    task["rebuild_run_dir"] = str(root)
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        if recover_failed:
            if not str(job["error"]).startswith(render_priority.REASON + "\n") or db.execute(
                "SELECT 1 FROM jobs WHERE agent_id='vista' AND (status IN ('queued','running','reserved') "
                "OR created_at>?)", (job["created_at"],)
            ).fetchone():
                return False
        return db.execute(
            "UPDATE jobs SET status='queued',error='vista_gpu_wait',updated_at=?,task=?,resume_count=resume_count+1 "
            "WHERE id=? AND agent_id='vista' AND mode='execute' AND status=? AND task=? "
            "AND external_kind='vista_checkpoint' AND external_job=? AND error IS ? AND resume_count=?",
            (now, json.dumps(task), job["id"], "failed" if recover_failed else "running",
             job["task"], "vista:" + job["id"], job.get("error"), job["resume_count"]),
        ).rowcount == 1


def park_art(connect, job, error, now):
    """Only reattach idempotent artwork checkpoints. Never retry an upload."""
    if not isinstance(error, render_priority.LocalDeferred):
        return False
    task = json.loads(job["task"])
    if task.get("brand") != "sonia_travel_vlogs":
        return False
    if (job["agent_id"], task.get("stage")) == ("ares", "vista_thumbnail_seo"):
        if not task.get("handoff"):
            return False
    elif (job["agent_id"], task.get("stage")) == ("lyra", "seo"):
        package = getattr(error, "saved_package", None)
        if not package or not Path(package["path"]).is_file():
            return False
        task["_gpu_package"] = package
    else:
        return False
    with connect() as db:
        return db.execute(
            "UPDATE jobs SET status='queued',error='vista_gpu_wait',updated_at=?,task=?,"
            "external_kind='sonia_art_checkpoint',external_job=?,resume_count=resume_count+1 "
            "WHERE id=? AND status='running' AND task=? AND resume_count=? "
            "AND external_kind IN ('','sonia_art_checkpoint')",
            (now, json.dumps(task), "sonia-art:" + job["id"], job["id"], job["task"],
             job["resume_count"])).rowcount == 1
