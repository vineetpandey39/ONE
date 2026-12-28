"""Durable publishing follow-ups discovered from the queue, not HOME or timers."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path


def resume_failed_kdp_poll(job_id: str, *, business_date: str):
    """Reserve the exact failed Bookshelf observation for a fresh worker."""
    return _reserve_failed_kdp(job_id, business_date=business_date, phase="poll")


def resume_failed_kdp_prepare(job_id: str, *, business_date: str):
    """Retry an explicitly repaired packet that failed before browser access."""
    return _reserve_failed_kdp(job_id, business_date=business_date, phase="prepare")


def resume_failed_print_launch(job_id: str, *, business_date: str, original_job_id: str = ""):
    """Reserve a verified print child that failed before saving details."""
    from datetime import timedelta
    from openjarvis.one_agents import helios_repair_coordination, runtime
    from openjarvis.tools.kdp_browser_publisher import validate_packet
    from openjarvis.tools.kdp_print_checkpoint import digest

    previous = runtime.get_job(job_id)
    if not previous or previous["agent_id"] != "imprimatur" or previous["status"] != "failed":
        raise ValueError("Expected failed IMPRIMATUR print child")
    task = json.loads(previous["task"])
    category_failure = ("Locator.check: Clicking the checkbox did not change its state" in previous["error"]
                        and "_choose_categories" in previous["error"] and bool(original_job_id))
    if (task.get("phase") != "print" or task.get("format") != "paperback"
            or not (previous["error"].startswith("BrowserType.launch_persistent_context:") or category_failure)):
        raise ValueError("Only a pre-save paperback launch or category failure can use this recovery")
    anchor = original_job_id or job_id
    ist = timezone(timedelta(hours=5, minutes=30))
    if (datetime.now(ist).date().isoformat() != business_date
            or datetime.fromisoformat(previous["created_at"]).astimezone(ist).date().isoformat() != business_date):
        raise ValueError("Print recovery requires a current-day IST obligation")
    with helios_repair_coordination.external_repair_guard(runtime._connect, previous):
        if runtime.get_job(job_id)["status"] != "failed":
            raise ValueError("Print child changed during recovery")
        root = Path(task["run_dir"]).resolve()
        packet = validate_packet(root)
        state = json.loads((root / "kdp_publish_state.json").read_text(encoding="utf-8"))
        if (state.get("checksums") != packet.checksums or state.get("asin") != task["ebook_asin"]
                or state.get("scribe_job_id") != task["scribe_job_id"]):
            raise ValueError("Print child does not match the submitted book")
        if category_failure and not (
            state.get("stage") == "BLOCKED"
            and str(state.get("url", "")).startswith("https://kdp.amazon.com/en_US/title-setup/paperback/new/details?")
            and not (state.get("print_drafts") or {}).get("paperback")
        ):
            raise ValueError("Existing paperback details require reconciliation")
        checkpoint = json.loads((root / "paperback/print_checkpoint.json").read_text(encoding="utf-8"))
        preflight = json.loads((root / "paperback/preflight.json").read_text(encoding="utf-8"))
        outputs = {str(Path(task[key]).resolve()): digest(task[key]) for key in ("interior_path", "cover_path")}
        if (checkpoint["outputs"] != outputs or any(digest(path) != sha for path, sha in checkpoint["inputs"].items())
                or preflight["ready"] is not True or preflight["errors"]):
            raise ValueError("Print checkpoint or preflight changed")
        with runtime._connect() as db:
            rows = db.execute("SELECT id,status,task,result FROM jobs WHERE agent_id='imprimatur'").fetchall()
            if category_failure:
                linked = db.execute("SELECT job_id FROM handoff_keys WHERE key=?",
                                    (f"kdp-print-launch-recovery:{anchor}",)).fetchone()
                original = runtime.get_job(anchor)
                if not linked or linked["job_id"] != job_id or not original or original["task"] != previous["task"]:
                    raise ValueError("Category retry is not linked to the original print child")
        parent_found = False
        for row in rows:
            if row["status"] in {"running", "reserved", "queued", "awaiting_login"}:
                raise ValueError(f"IMPRIMATUR already has active job {row['id']}")
            if row["status"] == "completed":
                result = json.loads(row["result"] or "{}")
                if any(child.get("job_id") == anchor and child.get("format") == "paperback"
                       for child in (result.get("print_formats") or {}).get("queued", [])):
                    parent_found = True
        if not parent_found:
            raise ValueError("Print child has no completed packet parent")
        return runtime.enqueue_job("imprimatur", previous["task"], mode=previous["mode"],
                                   tier=previous["tier"], reserved=True,
                                   dedupe_key=f"kdp-print-launch-recovery:{anchor}")


def _reserve_failed_kdp(job_id: str, *, business_date: str, phase: str):
    from datetime import timedelta

    from openjarvis.one_agents import helios_repair_coordination, runtime
    from openjarvis.tools.kdp_browser_publisher import load_submitted_packet, validate_packet

    ist = timezone(timedelta(hours=5, minutes=30))
    previous = runtime.get_job(job_id)
    if not previous or previous["agent_id"] != "imprimatur" or previous["status"] != "failed":
        raise ValueError("Expected a failed IMPRIMATUR job")
    payload = json.loads(previous["task"])
    if payload.get("phase") != phase:
        raise ValueError(f"Expected a failed KDP {phase} job")
    with helios_repair_coordination.external_repair_guard(runtime._connect, previous):
        if (
            datetime.now(ist).date().isoformat() != business_date
            or datetime.fromisoformat(previous["created_at"]).astimezone(ist).date().isoformat()
            != business_date
        ):
            raise ValueError("KDP poll recovery requires a current-day IST obligation")
        if runtime.get_job(job_id)["status"] != "failed":
            raise ValueError("Failed KDP poll changed during recovery")
        root = Path(payload["run_dir"]).resolve()
        if phase == "poll":
            load_submitted_packet(root, approval_id=payload["approval_id"],
                                  scribe_job_id=payload["scribe_job_id"])
        else:
            if not previous["error"].startswith("KDP manuscript formatting QC failed:"):
                raise ValueError("Prepare recovery requires a pre-browser manuscript QC failure")
            if (root / "kdp_publish_state.json").exists():
                raise ValueError("Existing KDP checkpoint requires reconciliation before preparation")
            source = runtime.get_job(payload["scribe_job_id"])
            if not source or source["agent_id"] != "scribe" or source["status"] != "awaiting_upload":
                raise ValueError("SCRIBE must be awaiting upload")
            if Path(json.loads(source["result"])["run_dir"]).resolve() != root:
                raise ValueError("SCRIBE output directory does not match preparation")
            validate_packet(root)
        with runtime._connect() as db:
            rows = db.execute(
                "SELECT id, task FROM jobs WHERE agent_id='imprimatur' AND "
                "(status IN ('queued','reserved','running','awaiting_login') OR created_at>?)",
                (previous["created_at"],),
            ).fetchall()
        root = Path(payload["run_dir"]).resolve()
        for row in rows:
            try:
                other = json.loads(row["task"]).get("run_dir")
            except (ValueError, AttributeError):
                continue
            if other and Path(other).resolve() == root:
                raise ValueError(f"Reconcile existing KDP job {row['id']} before recovery")
        return runtime.enqueue_job(
            "imprimatur", previous["task"], mode=previous["mode"], tier=previous["tier"],
            dedupe_key=f"kdp-{phase}-recovery:{job_id}", reserved=True,
        )


def tick(connect, enqueue, *, now=None):
    from . import kdp_bold_recovery, runtime
    if connect is runtime._connect:
        kdp_bold_recovery.sweep(connect)
    now = now or datetime.now(timezone.utc).timestamp()
    with connect() as db:
        rows = [dict(row) for row in db.execute(
            "SELECT id,agent_id,status,task,updated_at FROM jobs "
            "WHERE agent_id IN ('imprimatur','metron') ORDER BY created_at DESC")]
    latest, active = {}, set()
    for row in rows:
        try:
            payload = json.loads(row["task"])
            root = str(payload.get("run_dir") or "")
            if not root:
                continue
            key = (row["agent_id"], root)
            if row["status"] in {"queued", "reserved", "running", "awaiting_login"}:
                active.add(key)
            latest.setdefault(key, (row, payload))
        except (TypeError, ValueError):
            continue
    queued, errors = [], []
    for key, (row, payload) in latest.items():
        if key in active:
            continue
        agent, root = key
        if row["status"] in {"failed", "blocked", "cancelled"}:
            continue
        path = Path(root) / ("kdp_publish_state.json" if agent == "imprimatur" else "marketing/measurement.json")
        try:
            if not path.is_file():
                continue
            state = json.loads(path.read_text(encoding="utf-8"))
            if agent == "imprimatur":
                if state.get("stage") not in {"SUBMITTED", "AWAITING_ASIN"}:
                    continue
                if str(state.get("kdp_status", "")).lower() in {"blocked", "draft"}:
                    continue
                source = state.get("scribe_job_id") or payload.get("scribe_job_id")
                if not source:
                    errors.append({"run_dir": root, "error": "Missing SCRIBE identity"})
                    continue
                updated = datetime.fromisoformat(state["updated_at"]).timestamp()
                if now < updated + float(state.get("next_check_seconds", 1800)):
                    continue
                task = {"phase": "poll", "run_dir": root, "scribe_job_id": source,
                        "approval_id": state.get("approval_id") or payload.get("approval_id", ""),
                        "poll_attempt": int(state.get("poll_attempt", 0)), "recovered_after_restart": True}
                cycle = state["updated_at"]
            else:
                if now < float(state["next_review_epoch"]):
                    continue
                task = {k: v for k, v in payload.items() if k != "metrics"}
                task["phase"] = "measurement_review"
                cycle = str(state["next_review_epoch"])
            identity = hashlib.sha256(f"{agent}|{root}|{cycle}".encode()).hexdigest()
            queued.append(enqueue(agent, json.dumps(task), mode="execute", tier="fast",
                                  dedupe_key=f"publishing-continuation:{identity}")["id"])
        except (OSError, ValueError, KeyError, TypeError) as exc:
            errors.append({"run_dir": root, "error": str(exc)})
    return {"queued": queued, "errors": errors}
