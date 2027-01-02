"""Dispatch an exact VISTA checkpoint after scoped footage repair."""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import footage_geography, helios_repair_coordination


def resume_watchdog_job(job_id: str, spec_sha256: str, *, approved_day: str = ""):
    """Reserve an exact-task successor for a timed-out, partially acquired Short."""
    from . import runtime

    previous = runtime.get_job(job_id)
    if (not previous or previous["agent_id"] != "vista" or previous["mode"] != "execute"
            or previous["status"] != "failed" or previous["external_job"] != f"vista:{job_id}"
            or previous["external_kind"] != "vista_checkpoint"
            or not previous["error"].startswith("Job exceeded watchdog timeout of ")):
        raise ValueError("Expected a timed-out VISTA checkpoint")
    ist = timezone(timedelta(hours=5, minutes=30))
    now = datetime.now(ist)
    day = datetime.fromisoformat(previous["created_at"]).astimezone(ist).date()
    if approved_day:
        if day.isoformat() != approved_day or (now.date() - day).days not in (0, 1):
            raise ValueError("VISTA approved recovery date does not match the current or previous IST day")
    elif day != now.date():
        raise ValueError("VISTA watchdog recovery requires today's IST job")
    task = json.loads(previous["task"])
    if not runtime._job_fired_by_trigger(f"daily-vista-short-{task['slot']}", task["origin_job"]):
        raise ValueError("VISTA checkpoint has no authentic standing trigger receipt")
    runner = runtime._load_vista_runner()
    with helios_repair_coordination.external_repair_guard(runtime._connect, previous):
        if any(row["status"] in {"queued", "reserved", "running"}
               for row in runtime.list_agent_jobs("vista", 100)):
            raise ValueError("VISTA already has an active job")
        run = runner.partial_acquisition_run(task["production_spec"], day.strftime("%Y%m%d"))
        if run is None or footage_geography.sha(run / "spec.json") != spec_sha256:
            raise ValueError("VISTA requires the checked partial acquisition checkpoint")
        if approved_day:
            task["rebuild_run_dir"] = str(run.resolve())
        revision = f"watchdog-partial:{spec_sha256}"
        with helios_repair_coordination.repair_dispatch(previous, revision):
            return runtime.enqueue_job(
                "vista", json.dumps(task) if approved_day else previous["task"],
                mode="execute", tier=previous["tier"], reserved=not approved_day,
                dedupe_key=f"vista-watchdog-resume:{job_id}:{spec_sha256}",
            )


def resume_exhausted_topic(job_id: str, spec_sha256: str):
    """Recover a failed mixed-provider slot through HELIOS's original trigger."""
    from . import runtime

    previous = runtime.get_job(job_id)
    if (not previous or previous["agent_id"] != "vista" or previous["mode"] != "execute"
            or previous["status"] != "failed" or previous["external_job"] != f"vista:{job_id}"
            or previous["external_kind"] != "vista_checkpoint"):
        raise ValueError("Expected a failed VISTA production checkpoint")
    reason, _, traceback = previous["error"].partition("\n\nTraceback")
    if (not reason.startswith("Pexels: no verified unique footage for slot ")
            or "_acquire_envato_vertical_assets" not in traceback
            or "EssentialFootageUnavailable" not in traceback):
        raise ValueError("Expected an exhausted mixed-provider location-proof slot")

    ist = timezone(timedelta(hours=5, minutes=30))
    now = datetime.now(ist)
    if datetime.fromisoformat(previous["created_at"]).astimezone(ist).date() != now.date():
        raise ValueError("VISTA topic recovery requires today's IST job")
    task = json.loads(previous["task"])
    origin = task["origin_job"]
    if not runtime._job_fired_by_trigger(f"daily-vista-short-{task['slot']}", origin):
        raise ValueError("VISTA checkpoint has no authentic standing trigger receipt")

    with helios_repair_coordination.external_repair_guard(runtime._connect, previous):
        active = {"queued", "reserved", "running"}
        if any(row["status"] in active for row in runtime.list_agent_jobs("vista", 100)):
            raise ValueError("VISTA already has an active job")
        checkpoint = saved_script_run(runtime._load_vista_runner().ROOT,
                                      task["production_spec"], now.strftime("%Y%m%d"))
        if (checkpoint is None
                or footage_geography.sha(checkpoint / "spec.json") != spec_sha256):
            raise ValueError("VISTA requires the checked pre-narration script revision")
        with helios_repair_coordination.repair_dispatch(previous, f"topic-fallback:{spec_sha256}"):
            return runtime._vista_footage_topic_fallback(previous, task, reason, reserved=True)


def saved_script_run(root: Path, spec: dict, day: str) -> Path | None:
    """Find the current commission's script saved before acquisition."""
    slug = str(spec.get("slug") or "")
    if not slug or any(char in slug for char in "/\\*?[]"):
        return None
    matches = list((root / "runs").glob(f"{day}-*-{slug}"))
    if len(matches) != 1:
        return None
    run = matches[0]
    if ((run / "editorial-hold.json").exists() or (run / "seo").exists()
            or (run / "footage-manifest.json").exists()
            or any((run / "narration").glob("segment-*.mp3"))):
        return None
    try:
        saved = json.loads((run / "spec.json").read_text(encoding="utf-8"))
        if (isinstance(saved, dict) and saved.get("script_source") == "vista_writer"
                and all(saved.get(key) == spec.get(key)
                        for key in ("slug", "story", "slot", "slot_contract"))):
            footage_geography.requirements(saved)
            return run
    except (OSError, ValueError, TypeError, KeyError):
        return None
    return None


def resume_degenerate_subject_slot(job_id: str, run_dir: Path, spec_sha256: str):
    """Reserve a same-task successor once a location-proof slot's subject,
    identical to a word already in its own place name (e.g. place "Vanganga
    Lake Garden", subject "lake"), stops crashing the whole Short.

    footage_geography's gate still rejects that subject; production.py now
    routes the rejection through the existing unprovable-slot downgrade
    instead of letting it escape as a raw ValueError.
    """
    from . import runtime

    previous = runtime.get_job(job_id)
    if (not previous or previous["agent_id"] != "vista" or previous["mode"] != "execute"
            or previous["status"] != "failed" or previous["external_job"] != f"vista:{job_id}"
            or previous["external_kind"] != "vista_checkpoint"
            or not previous["error"].startswith("Location-proof subject lacks an independent visible noun")):
        raise ValueError("Expected a failed VISTA degenerate-subject checkpoint")
    ist = timezone(timedelta(hours=5, minutes=30))
    day = datetime.now(ist).date()
    if datetime.fromisoformat(previous["created_at"]).astimezone(ist).date() != day:
        raise ValueError("VISTA degenerate-subject resume requires today's IST job")
    task = json.loads(previous["task"])
    slug = task["production_spec"]["slug"]
    cinema = runtime._load_vista_runner()
    root = (cinema.ROOT / "runs").resolve()
    run_dir = run_dir.resolve()
    matches = list(root.glob(f"*-{slug}"))
    if (run_dir.parent != root or matches != [run_dir]
            or not run_dir.name.startswith(day.strftime("%Y%m%d") + "-")):
        raise ValueError("VISTA checkpoint location is ambiguous or outside today's run")
    if ((run_dir / "editorial-hold.json").exists() or (run_dir / "footage-manifest.json").exists()
            or (run_dir / "seo" / "youtube-seo-package.json").exists()):
        raise ValueError("VISTA checkpoint already has an editorial hold or completed media")
    if not runtime._job_fired_by_trigger(f"daily-vista-short-{task['slot']}", task["origin_job"]):
        raise ValueError("VISTA checkpoint has no authentic standing trigger receipt")
    with helios_repair_coordination.external_repair_guard(runtime._connect, previous):
        active = {"queued", "reserved", "running"}
        if any(row["status"] in active for row in runtime.list_agent_jobs("vista", 100)):
            raise ValueError("VISTA already has an active job")
        if footage_geography.sha(run_dir / "spec.json") != spec_sha256:
            raise ValueError("VISTA checkpoint spec changed since review")
        revision = f"subject-downgrade-fix:{spec_sha256}"
        with helios_repair_coordination.repair_dispatch(previous, revision):
            return runtime.enqueue_job(
                "vista", previous["task"], mode="execute", tier=previous["tier"], reserved=True,
                dedupe_key=f"vista-degenerate-subject-resume:{job_id}:{spec_sha256}",
            )


def resume_footage_job(job_id: str, run_dir: Path, manifest_sha256: str):
    """Reserve a same-task successor for the revised, already reviewed media."""
    from . import runtime

    previous = runtime.get_job(job_id)
    reason, _, traceback = previous["error"].partition("\n\nTraceback") if previous else ("", "", "")
    # A contextual rejection raised directly inside _acquire_envato_vertical_assets's
    # own final review pass (fixed in production.py to wrap going forward) left
    # already-failed jobs with the raw "VISTA visual review held slot" message
    # instead of this prefix. The traceback's exception name is unambiguous
    # ground truth for those, the same way resume_exhausted_topic reads its own
    # traceback instead of trusting only the first line.
    if (not previous or previous["agent_id"] != "vista" or previous["mode"] != "execute"
            or previous["status"] != "failed" or previous["external_job"] != f"vista:{job_id}"
            or previous["external_kind"] != "vista_checkpoint"
            or not (reason.startswith("Contextual footage needs same-topic recovery")
                    or (reason == "timed out" and "httpx.ReadTimeout" in traceback
                        and (run_dir / "geography-review").is_dir()
                        and not any((run_dir / "narration").glob("segment-*.mp3")))
                    or ("ContextualFootageUnavailable" in traceback
                        and "_acquire_envato_vertical_assets" in traceback))):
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
