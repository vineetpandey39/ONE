"""Resume an incomplete comment/localization sweep without changing its authority."""
import hashlib
import json
import re
from datetime import datetime, timedelta, timezone

from . import runtime, stages, helios_repair_coordination as coordination


LOCALIZATION_RECOVERY_PREFIX = "echo-localization-recovery:"


def localization_only_recovery(job_id: str) -> bool:
    if not job_id:
        return False
    with runtime._connect() as db:
        return db.execute(
            "SELECT 1 FROM handoff_keys WHERE job_id=? AND key GLOB ?",
            (job_id, LOCALIZATION_RECOVERY_PREFIX + "*"),
        ).fetchone() is not None


def resume_pending_sweep(job_id: str, *, checkpoint_revision: str = "", localization_only: bool = False) -> dict:
    if checkpoint_revision and not re.fullmatch(r"[0-9a-f]{64}", checkpoint_revision):
        raise ValueError("A revised checkpoint must have a SHA-256 identity")
    previous = runtime.get_job(job_id)
    if not previous or previous['agent_id'] != 'echo' or previous['status'] not in {'completed', 'failed'}:
        raise ValueError('An inactive ECHO attempt is required')
    task = json.loads(previous['task'])
    if task.get('brand') != 'sonia_travel_vlogs' or task.get('stage') != 'pending_comments':
        raise ValueError('Only the existing Sonia sweep contract can resume')
    ist = timezone(timedelta(hours=5, minutes=30))
    day = datetime.fromisoformat(previous['created_at']).astimezone(ist).date()
    if day != datetime.now(ist).date():
        raise ValueError('Past-day sweeps cannot resume')
    identity = hashlib.sha256(previous['task'].encode()).hexdigest()
    dedupe_key = f'echo-sweep-recovery:{day}:{identity}'
    if localization_only:
        result = json.loads(previous.get("result") or "{}")
        reviewed = {row["video_id"] for row in result.get("results", [])
                    if row.get("waiting") == "private" and row.get("video_id")}
        inherited_scope = (not result.get("results") and result.get("languages")
                           and localization_only_recovery(job_id))
        if (not checkpoint_revision or previous["status"] != "completed"
                or not task.get("languages") or task.get("planexium")
                or not isinstance(task.get("videos"), list)
                or (set(task["videos"]) != reviewed and not inherited_scope)):
            raise ValueError("Localization-only recovery requires a revised checkpoint and a verified private sweep")
        dedupe_key = f"{LOCALIZATION_RECOVERY_PREFIX}{day}:{identity}"
    if checkpoint_revision:
        dedupe_key += f':{checkpoint_revision}'
    with coordination.external_repair_guard(runtime._connect, previous):
        with runtime._connect() as db:
            active = db.execute("SELECT id FROM jobs WHERE agent_id='echo' AND status IN ('queued','reserved','running')").fetchone()
        if active:
            raise coordination.RepairDeferred('ECHO has active work: '+active['id'])
        return stages.head_briefs_worker(
            'helios', 'echo',
            carrying_detail='Resuming the existing Sonia localization checkpoint',
            briefing_detail='Apply saved missing translations; preserve existing upload and comment receipts',
            awaiting_detail='Awaiting scoped ECHO recovery verification',
            extra_awaiting={'recovery_of': job_id, 'checkpoint_revision': checkpoint_revision},
            enqueue=lambda: runtime.enqueue_job(
                'echo', previous['task'], mode=previous['mode'], tier=previous['tier'],
                reserved=True, dedupe_key=dedupe_key),
        )
