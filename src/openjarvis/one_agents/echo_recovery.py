"""Resume an incomplete comment/localization sweep without changing its authority."""
import hashlib
import json
from datetime import datetime, timedelta, timezone

from . import runtime, stages, helios_repair_coordination as coordination


def resume_pending_sweep(job_id: str) -> dict:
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
            extra_awaiting={'recovery_of': job_id},
            enqueue=lambda: runtime.enqueue_job(
                'echo', previous['task'], mode=previous['mode'], tier=previous['tier'],
                reserved=True, dedupe_key=f'echo-sweep-recovery:{day}:{identity}'),
        )
