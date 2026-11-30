"""Dispatch an exact VISTA checkpoint after scoped footage repair."""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import footage_geography, helios_repair_coordination


def resume_footage_job(job_id: str, run_dir: Path, manifest_sha256: str):
    """Reserve a same-task successor for the revised, already reviewed media."""
    from . import runtime

    previous = runtime.get_job(job_id)
    if (not previous or previous["agent_id"] != "vista" or previous["mode"] != "execute"
            or previous["status"] != "failed" or previous["external_job"] != f"vista:{job_id}"
            or previous["external_kind"] != "vista_checkpoint"
            or not previous["error"].startswith("Contextual footage needs same-topic recovery")):
        raise ValueError("Expected a failed VISTA contextual footage checkpoint")
    ist = timezone(timedelta(hours=5, minutes=30))
    day = datetime.now(ist).date()
    if datetime.fromisoformat(previous["created_at"]).astimezone(ist).date() != day:
        raise ValueError("VISTA footage resume requires today's IST job")
    task = json.loads(previous["task"])
    slug = task["production_spec"]["slug"]
    cinema = runtime._load_vista_runner()
    root = (cinema.ROOT / "runs").resolve()
    run_dir = run_dir.resolve()
    matches = list(root.glob(f"*-{slug}"))
    if (run_dir.parent != root or matches != [run_dir]
            or not run_dir.name.startswith(day.strftime("%Y%m%d") + "-")):
        raise ValueError("VISTA checkpoint location is ambiguous or outside today's run")
    if (run_dir / "editorial-hold.json").exists() or (run_dir / "seo" / "youtube-seo-package.json").exists():
        raise ValueError("VISTA checkpoint has an editorial hold or a completed package")
    if not runtime._job_fired_by_trigger(f"daily-vista-short-{task['slot']}", task["origin_job"]):
        raise ValueError("VISTA checkpoint has no authentic standing trigger receipt")
    with helios_repair_coordination.external_repair_guard(runtime._connect, previous):
        active = {"queued", "reserved", "running"}
        if any(row["status"] in active for row in runtime.list_agent_jobs("vista", 100)):
            raise ValueError("VISTA already has an active job")
        manifest = run_dir / "footage-manifest.json"
        if footage_geography.sha(manifest) != manifest_sha256:
            raise ValueError("VISTA footage checkpoint changed since review")
        footage_geography.validate_run(run_dir)
        with helios_repair_coordination.repair_dispatch(previous, manifest_sha256):
            return runtime.enqueue_job(
                "vista", previous["task"], mode="execute", tier=previous["tier"], reserved=True,
                dedupe_key=f"vista-footage-resume:{job_id}:{manifest_sha256}",
            )
