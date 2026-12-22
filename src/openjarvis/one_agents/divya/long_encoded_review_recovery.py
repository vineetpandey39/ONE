"""Resume a NAAD review_long_encoded stage after its dispatch-ambiguous hold,
never by skipping or weakening the actual model review. The underlying bug:
long_encoded_review.review() writes dispatch-intent.json before calling the
LAO provider; if that call fails before a provider checkpoint exists, every
later call sees "intent exists, no checkpoint" and refuses to retry forever,
even though no external job was ever actually dispatched. This only clears
that exact abandoned-intent shape; it never bypasses the model review itself.
"""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .core import Blocked, fingerprint, mission_lock, read, write
from .floor12 import bound_payload
from .release_quality import require_no_hold

BLOCKED_REASON = 'Long vision stopped/ambiguous; preserve checkpoint'


def _verify_hold_still_matches(root, result):
    hold_path = root / 'runtime/production-review-block.json'
    if not hold_path.exists() or read(hold_path) != result:
        raise Blocked('Production review hold file does not match the failed job result')


def resumable_hold(job, task):
    """Pure shape check for the exact stuck LAO-dispatch hold; no I/O."""
    if job.get('agent_id') != 'naad' or job.get('status') != 'completed' or job.get('mode') != 'execute':
        raise Blocked('Completed NAAD execute job required')
    if task.get('action') != 'review_long_encoded' or task.get('origin_job') != task.get('parent_job'):
        raise Blocked('Only the original HELIOS review_long_encoded handoff may resume')
    result = json.loads(job.get('result') or '{}')
    if (result.get('status') != 'PRODUCTION_STAGE_REVIEW_REQUIRED' or result.get('_blocked') is not True
            or result.get('blocked_reason') != BLOCKED_REASON or result.get('automatic_retry') is not False):
        raise Blocked('Expected the exact Long-vision dispatch-ambiguous hold')
    return result


def resume_blocked_long_encoded_review(job_id, evidence_dir):
    from openjarvis.one_agents import runtime
    from openjarvis.one_agents.helios_repair_coordination import external_repair_guard, mission
    from . import long_encoded_review as review_module

    job = runtime.get_job(job_id)
    if not job:
        raise Blocked('Completed NAAD execute job required')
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
            raise Blocked('Long encoded review recovery requires the current IST business date')
        _verify_hold_still_matches(root, result)
        binding = review_module.snapshot(root)
        key = fingerprint(binding)[:24]
        work = root / 'qa/long-encoded-vision' / key
        intent = work / 'dispatch-intent.json'
        checkpoint = work / 'provider.json'
        response = work / 'actual-response.json'
        if not intent.exists() or checkpoint.exists() or response.exists():
            raise Blocked('Expected an abandoned intent-only dispatch with no provider checkpoint or response')
        if read(intent).get('binding') != binding:
            raise Blocked('Long vision source binding changed since the stuck dispatch; reconciliation required')
        archived = work / f'dispatch-intent.abandoned-{job_id}.json'
        intent.replace(archived)
        replacement = runtime.enqueue_job('naad', job['task'], mode=job['mode'], tier=job['tier'],
                                          reserved=True,
                                          dedupe_key=f"shloka-long-review-resume:{job_id}:{key}")
        evidence = Path(evidence_dir)
        proof = {'previous_job': job_id, 'parent_job': parent['id'], 'mission_id': task['mission_id'],
                 'blocked_reason': BLOCKED_REASON, 'binding_key': key,
                 'abandoned_intent': str(archived), 'abandoned_intent_restored_on_retry_failure': False,
                 'replacement_job': replacement['id']}
        write(evidence / 'long-encoded-review-recovery-check.json', proof)
        return replacement
