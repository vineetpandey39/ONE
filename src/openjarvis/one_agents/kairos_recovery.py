"""Resume an IRIS carousel stopped before any paid or publishing side effect."""

import hashlib
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit

from . import floors_bridge, helios_repair_coordination as coordination, runtime, stages


TRIGGER = "daily-aibyvineet-carousel"
IST = timezone(timedelta(hours=5, minutes=30))
ORPHAN = "Orphaned by a restart before it recorded an external job."


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _original(job_id: str, seen: frozenset[str] = frozenset()) -> tuple[dict, dict]:
    if job_id in seen:
        raise ValueError("Cyclic KAIROS recovery chain")
    previous = runtime.get_job(job_id)
    if not previous or previous["agent_id"] != "kairos" or previous["status"] not in {"completed", "failed"}:
        raise ValueError("Inactive KAIROS job required")
    task = json.loads(previous["task"])
    result = json.loads(previous.get("result") or "{}")
    parent_id = task.get("recovery_of")
    orphan = bool(parent_id and previous["status"] == "failed"
                  and (previous.get("error") or "").startswith(ORPHAN) and not result)
    expected_error = "no_usable_copy" if parent_id else "evidence_insufficient"
    if (previous["mode"] != "execute" or task["brand"] != "aibyvineet"
            or (not orphan and (result.get("error") != expected_error or result.get("published") is not False))
            or previous.get("external_job") or result.get("run_dir")):
        raise ValueError("KAIROS recovery requires a stop before rendering or publication")
    if datetime.fromisoformat(previous["created_at"]).astimezone(IST).date() != datetime.now(IST).date():
        raise ValueError("The original carousel belongs to a past business day")
    outputs = runtime._home() / "agent_outputs" / "aibyvineet"
    if parent_id:
        parent, _ = _original(parent_id, seen | {job_id})
        original = json.loads(parent["task"])
        for key in ("recovery_of", "evidence_checkpoint", "checkpoint_sha256"):
            original.pop(key, None)
        if any(task.get(key) != value for key, value in original.items()) or set(task) != (
                original.keys() | {"recovery_of", "evidence_checkpoint", "checkpoint_sha256"}):
            raise ValueError("KAIROS replacement changed its parent task")
        with runtime._connect() as db:
            key = f"kairos-evidence:{parent_id}:{task['checkpoint_sha256']}"
            reservation = db.execute("SELECT job_id FROM handoff_keys WHERE key=?", (key,)).fetchone()
        if reservation is None or reservation["job_id"] != job_id:
            raise ValueError("KAIROS copy failure has no bound reservation")
        if orphan:
            if any(outputs.glob(f"{job_id}-*")):
                raise ValueError("Orphaned KAIROS already has local production artifacts")
            return previous, original
        rejected = outputs / f"{job_id}-rejected" / "copy_candidates.json"
        if (Path(result.get("copy_candidates") or "").resolve() != rejected.resolve()
                or not rejected.is_file()
                or set(rejected.parent.iterdir()) != {rejected}
                or set(outputs.glob(f"{job_id}-*")) != {rejected.parent}):
            raise ValueError("KAIROS copy stop has unexpected or missing artifacts")
        return previous, original
    origin = runtime.get_job(task["origin_job"])
    if (not origin or origin["agent_id"] != "ia"
            or json.loads(origin.get("result") or "{}").get("handed_to", {}).get("job_id") != job_id
            or task.get("publish_authorized") is not True
            or task.get("publish_authority") != f"standing_owner_policy:{TRIGGER}"
            or not runtime._job_fired_by_trigger(TRIGGER, origin["id"])):
        raise ValueError("The original IRIS handoff and scheduled publishing receipt are required")
    if any(outputs.glob(f"{job_id}-*")):
        raise ValueError("Existing KAIROS assets require reconciliation before recovery")
    return previous, task


def _checkpoint(previous: dict, path: str, sha256: str) -> tuple[str, list[dict]]:
    file = Path(path).resolve()
    runs = (runtime._home() / "daily_governor" / "runs").resolve()
    if not file.is_relative_to(runs):
        raise ValueError("Recovery checkpoint must be in a governor run directory")
    raw = file.read_bytes()
    if _digest(raw) != sha256:
        raise ValueError("KAIROS checkpoint hash mismatch")
    saved = json.loads(raw)
    now = datetime.now(timezone.utc)
    if (saved["recovery_of"] != previous["id"] or saved["researcher"] != "sanjeevani"
            or saved["business_date"] != now.astimezone(IST).date().isoformat()
            or saved["task_sha256"] != _digest(previous["task"].encode())):
        raise ValueError("KAIROS checkpoint belongs to a different task or date")
    evidence = floors_bridge.load("floor_04_media", "aibyvineet_evidence")
    pillar, rows = saved["pillar"], saved["rows"]
    if evidence is None or pillar not in evidence.PILLARS:
        raise ValueError("KAIROS evidence contract unavailable or pillar invalid")
    for row in rows:
        verified = row["verification"]
        published = datetime.fromisoformat(row["published_at"])
        url = urlsplit(row["source_url"])
        if (verified.get("sourceChecked") is not True or verified.get("url") != row["source_url"]
                or verified.get("headline") != row["title"] or verified.get("publishedAt") != row["published_at"]
                or url.scheme not in {"http", "https"} or not url.hostname
                or not row.get("source_type") or row["source_type"] == "unknown"
                or not timedelta() <= now - published <= timedelta(hours=24)):
            raise ValueError("KAIROS checkpoint contains stale or unverified evidence")
        if not row.get("evidence_id"):
            row["evidence_id"] = "src-" + _digest(row["source_url"].encode())[:16]
    if len({row["evidence_id"] for row in rows}) != len(rows):
        raise ValueError("KAIROS checkpoint contains ambiguous citation IDs")
    if not evidence.verify({"eligible": rows}, pillar)["ok"]:
        raise ValueError("KAIROS revised evidence did not meet the original quorum")
    return pillar, rows


def _recover_copy(previous: dict, path: str, sha256: str, pillar: str, rows: list[dict]) -> str:
    if not (previous.get("error") or "").startswith(ORPHAN):
        return ""
    raw = Path(path).read_bytes()
    if _digest(raw) != sha256:
        raise ValueError("KAIROS checkpoint hash mismatch")
    saved = json.loads(raw)
    task = json.loads(previous["task"])
    parent = runtime.get_job(task["recovery_of"])
    old_pillar, old_rows = _checkpoint(parent, task["evidence_checkpoint"], task["checkpoint_sha256"])
    copy = saved.get("completed_copy") or {}
    if (pillar != old_pillar or rows != old_rows or copy.get("status") != "Successful"
            or not copy.get("id") or not copy.get("raw")
            or not datetime.fromisoformat(previous["created_at"]) <= datetime.fromisoformat(copy["created_at"])
            <= datetime.fromisoformat(copy["finished_at"]) <= datetime.fromisoformat(previous["updated_at"])):
        raise ValueError("KAIROS orphan recovery requires completed LAO copy against the same evidence")
    evidence = floors_bridge.load("floor_04_media", "aibyvineet_evidence")
    carousel = floors_bridge.load("floor_04_media", "aibyvineet_carousel")
    items = evidence.verify({"eligible": rows}, pillar)["items"]
    carousel.select({"chatgpt": copy["raw"]}, items, pillar)
    return copy["raw"]


def resume_evidence_job(job_id: str, *, checkpoint: str, sha256: str) -> dict:
    """Reserve the concrete replacement through IRIS and preserve the old row."""
    previous, original = _original(job_id)
    checkpoint = str(Path(checkpoint).resolve())
    if json.loads(previous["task"]).get("checkpoint_sha256") == sha256:
        raise ValueError("KAIROS copy recovery requires a revised checkpoint")
    with coordination.external_repair_guard(runtime._connect, previous):
        pillar, rows = _checkpoint(previous, checkpoint, sha256)
        _recover_copy(previous, checkpoint, sha256, pillar, rows)
        with runtime._connect() as db:
            replacement = db.execute(
                "SELECT job_id FROM handoff_keys WHERE key LIKE ? LIMIT 1",
                (f"kairos-evidence:{job_id}:%",),
            ).fetchone()
            active = db.execute(
                "SELECT id FROM jobs WHERE agent_id IN ('ia', 'kairos') "
                "AND mode='execute' AND status IN ('running', 'queued', 'reserved')"
            ).fetchone()
        if replacement:
            raise coordination.RepairDeferred(
                f"KAIROS replacement {replacement['job_id']} must be reconciled first"
            )
        if active:
            raise coordination.RepairDeferred(f"IRIS/KAIROS already has active production: {active['id']}")
        task = {**original, "recovery_of": job_id,
                "evidence_checkpoint": checkpoint, "checkpoint_sha256": sha256}
        with coordination.repair_dispatch(previous, sha256):
            return stages.head_briefs_worker(
                "ia", "kairos",
                carrying_detail="Resuming the scheduled aibyvineet carousel",
                briefing_detail="Use the re-verified Sanjeevani source checkpoint",
                awaiting_detail="Awaiting today's KAIROS carousel and provider receipt",
                extra_awaiting={"recovery_of": job_id, "checkpoint_revision": sha256},
                enqueue=lambda: runtime.enqueue_job(
                    "kairos", json.dumps(task), mode="execute", tier=previous["tier"],
                    reserved=True, dedupe_key=f"kairos-evidence:{job_id}:{sha256}",
                ),
            )


def load_reserved_evidence(job: dict) -> tuple[dict, list[dict], str]:
    task = json.loads(job["task"])
    reference = {key: task.pop(key) for key in
                 ("recovery_of", "evidence_checkpoint", "checkpoint_sha256")}
    previous, original = _original(reference["recovery_of"])
    if task != original:
        raise ValueError("KAIROS recovery changed the original task or authority")
    with runtime._connect() as db:
        key = f"kairos-evidence:{previous['id']}:{reference['checkpoint_sha256']}"
        reservation = db.execute("SELECT job_id FROM handoff_keys WHERE key=?", (key,)).fetchone()
    if reservation is None or reservation["job_id"] != job["id"]:
        raise ValueError("KAIROS recovery has no bound reservation")
    pillar, rows = _checkpoint(previous, reference["evidence_checkpoint"], reference["checkpoint_sha256"])
    copy = _recover_copy(previous, reference["evidence_checkpoint"], reference["checkpoint_sha256"], pillar, rows)
    # Preserve the stored original brief. Supply its IRIS-approved revision
    # to the worker as a bounded list of the exact verified source URLs.
    task["pillar"] = pillar
    task["angle"] = ("Use ONLY these source-verified items from the last 24 hours.\n"
                     + "\n".join(f"URL: {row['source_url']}" for row in rows))
    return {**job, "task": json.dumps(task)}, rows, copy
