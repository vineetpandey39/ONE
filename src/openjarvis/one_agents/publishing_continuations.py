"""Durable publishing follow-ups discovered from the queue, not HOME or timers."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path


def resume_failed_kdp_poll(job_id: str, *, business_date: str):
    """Reserve the exact failed Bookshelf observation for a fresh worker."""
    from datetime import timedelta

    from openjarvis.one_agents import helios_repair_coordination, runtime
    from openjarvis.tools.kdp_browser_publisher import load_submitted_packet

    ist = timezone(timedelta(hours=5, minutes=30))
    previous = runtime.get_job(job_id)
    if not previous or previous["agent_id"] != "imprimatur" or previous["status"] != "failed":
        raise ValueError("Expected a failed IMPRIMATUR job")
    payload = json.loads(previous["task"])
    if payload.get("phase") != "poll":
        raise ValueError("Only a failed KDP Bookshelf poll can be resumed here")
    with helios_repair_coordination.external_repair_guard(runtime._connect, previous):
        if (
            datetime.now(ist).date().isoformat() != business_date
            or datetime.fromisoformat(previous["created_at"]).astimezone(ist).date().isoformat()
            != business_date
        ):
            raise ValueError("KDP poll recovery requires a current-day IST obligation")
        if runtime.get_job(job_id)["status"] != "failed":
            raise ValueError("Failed KDP poll changed during recovery")
        load_submitted_packet(payload["run_dir"], approval_id=payload["approval_id"],
                              scribe_job_id=payload["scribe_job_id"])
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
            dedupe_key=f"kdp-poll-recovery:{job_id}", reserved=True,
        )


def tick(connect, enqueue, *, now=None):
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
