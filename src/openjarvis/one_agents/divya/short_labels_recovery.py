"""Resume an ALANKAAR short_labels stage after its bell-signal review hold
clears on reproduction, never by weakening the physical audit itself.
"""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .core import Blocked, digest, mission_lock, read, write
from .floor12 import bound_payload
from .release_quality import require_no_hold

BLOCKED_REASON = 'Physical added bell signal not verified'


def _verify_hold_still_matches(root, result):
    hold_path = root / 'runtime/production-review-block.json'
    if not hold_path.exists() or read(hold_path) != result:
        raise Blocked('Production review hold file does not match the failed job result')


def _reproduce(root):
    """Re-run the exact same physical bell measurement; never relaxes a threshold."""
    from .encoded_audio_audit import audit
    return audit(root)


def resumable_hold(job, task):
    """Pure shape check for the exact bell-signal review hold; no I/O."""
    if job.get('agent_id') != 'alankaar' or job.get('status') != 'completed' or job.get('mode') != 'execute':
        raise Blocked('Completed ALANKAAR execute job required')
    if task.get('action') != 'short_labels' or task.get('origin_job') != task.get('parent_job'):
        raise Blocked('Only the original HELIOS short_labels handoff may resume')
    result = json.loads(job.get('result') or '{}')
    if (result.get('status') != 'PRODUCTION_STAGE_REVIEW_REQUIRED' or result.get('_blocked') is not True
            or result.get('blocked_reason') != BLOCKED_REASON or result.get('automatic_retry') is not False):
        raise Blocked('Expected the exact bell-signal production review hold')
    return result


def resume_blocked_short_labels(job_id, evidence_dir):
    from openjarvis.one_agents import runtime
    from openjarvis.one_agents.helios_repair_coordination import external_repair_guard, mission

    job = runtime.get_job(job_id)
    if not job:
        raise Blocked('Completed ALANKAAR execute job required')
    task = bound_payload(job)
    result = resumable_hold(job, task)
    parent = runtime.get_job(task['parent_job'])
    if (not parent or parent['agent_id'] != 'helios' or parent['status'] != 'completed'
            or mission(parent) != mission(job)
            or json.loads(parent['result']).get('handed_to', {}).get('job_id') != job_id):
        raise Blocked('Existing HELIOS commissioning authority required')
    root = Path(task['root'])
    with external_repair_guard(runtime._connect, job), mission_lock(root):
        with runtime._connect() as db:
            active = db.execute(
                "SELECT * FROM jobs WHERE status IN ('running','queued','reserved')").fetchall()
        if any(mission(dict(row)) == mission(job) for row in active):
            raise Blocked('Same mission already has active work')
        require_no_hold(root)
        for stop in (root / 'stop.request', root / 'runtime/stop.request'):
            if stop.exists():
                raise Blocked(f'Operator stop present: {stop}')
        ist = timezone(timedelta(hours=5, minutes=30))
        mission_data = read(root / 'mission.json')
        if mission_data.get('production_date') != datetime.now(ist).date().isoformat():
            raise Blocked('Short labels recovery requires the current IST business date')
        _verify_hold_still_matches(root, result)
        before = {name: digest(root / 'edit/unbranded' / name) for name in (
            'short-01-v2.mp4', 'short-02-v2.mp4', 'subscribe-short/subscribe-bell.wav')}
        reproduction = _reproduce(root)
        if reproduction.get('status') != 'PHYSICAL_SHORT_SOURCE_AND_BELL_VERIFIED':
            raise Blocked('Bell-signal measurement still fails; technical cause unresolved')
        after = {name: digest(root / 'edit/unbranded' / name) for name in before}
        if after != before:
            raise Blocked('Short source changed during reproduction; reconciliation required')
        replacement = runtime.enqueue_job('alankaar', job['task'], mode=job['mode'], tier=job['tier'],
                                          reserved=True,
                                          dedupe_key=f"shloka-short-labels-resume:{job_id}:{reproduction['receipt_sha256']}")
        evidence = Path(evidence_dir)
        proof = {'previous_job': job_id, 'parent_job': parent['id'], 'mission_id': task['mission_id'],
                 'blocked_reason': BLOCKED_REASON, 'reproduction_status': reproduction['status'],
                 'reproduction_receipt': reproduction['receipt'], 'reproduction_receipt_sha256': reproduction['receipt_sha256'],
                 'source_hashes_unchanged': before, 'replacement_job': replacement['id']}
        write(evidence / 'short-labels-recovery-check.json', proof)
        return replacement
