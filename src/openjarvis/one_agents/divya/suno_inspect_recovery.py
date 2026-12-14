"""Resume the original RAAG inspection after the LAO import failure."""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .core import Blocked, digest, mission_lock, read, write
from .floor12 import bound_payload
from .suno_music import inspect_checkpoint

IMPORT_FAILURE = "cannot import name 'require_automatic_create_allowed'"


def check_checkpoint(root, prior_path, error, today):
    mission = read(root / 'mission.json')
    if mission.get('production_date') != today:
        raise Blocked('Suno inspection recovery requires the current IST business date')
    for stop in ('stop.request', 'runtime/stop.request'):
        if (root / stop).exists():
            raise Blocked(f'Operator stop present: {root / stop}')
    hold = read(root / 'runtime/manual-create-handoff.json')
    if hold.get('active') is not True or hold.get('automatic_create_authorized') is not False:
        raise Blocked('Active owner manual Create hold required')
    followup = read(root / 'runtime/authorized-readiness-followup.json')
    created = read(root / 'runtime/suno-create-request.json')
    if (followup.get('status') != 'AUTHORIZED' or followup.get('new_create_authorized') is not False
            or followup.get('paid_retry_authorized') is not False
            or not created.get('song_urls') or followup.get('song_urls') != created['song_urls']
            or not created.get('request_sha256') or followup.get('request_sha256') != created['request_sha256']):
        raise Blocked('Existing song readiness authority does not match the owner submission')
    prior = read(prior_path)
    if (prior.get('terminal_status') != 'Failed' or not prior.get('job_id')
            or f"LAO {prior['job_id']} Failed:" not in error
            or IMPORT_FAILURE not in error or IMPORT_FAILURE not in prior.get('provider_error', '')):
        raise Blocked('Original LAO checkpoint does not prove the pre-inspection import failure')
    target = inspect_checkpoint(root)
    if list(target.parent.glob('suno-browser-inspect-v1-*.json')) != [prior_path] or target == prior_path:
        raise Blocked('Another inspection checkpoint already exists or the adapter revision is unchanged')
    return target, prior['job_id']


def resume_inspection(job_id, prior_path, evidence_dir):
    from openjarvis.one_agents import runtime
    from openjarvis.one_agents.helios_repair_coordination import external_repair_guard, mission

    job = runtime.get_job(job_id)
    if not job or job['agent_id'] != 'raag' or job['status'] != 'failed':
        raise Blocked('Failed RAAG job required')
    task = bound_payload(job)
    if task.get('action') != 'music_browser_inspect' or task.get('origin_job') != task.get('parent_job'):
        raise Blocked('Only the original HELIOS inspection handoff may resume')
    parent = runtime.get_job(task.get('parent_job', ''))
    if (not parent or parent['agent_id'] != 'helios' or parent['status'] != 'completed'
            or mission(parent) != mission(job)
            or json.loads(parent['result']).get('handed_to', {}).get('job_id') != job_id):
        raise Blocked('Existing HELIOS commissioning authority required')
    root = Path(task['root'])
    prior_path = Path(prior_path).resolve()
    with external_repair_guard(runtime._connect, job), mission_lock(root):
        with runtime._connect() as db:
            active = db.execute("SELECT * FROM jobs WHERE status IN ('running','queued','reserved')").fetchall()
        if any(mission(dict(row)) == mission(job) for row in active):
            raise Blocked('Same mission already has active work')
        today = datetime.now(timezone(timedelta(hours=5, minutes=30))).date().isoformat()
        target, prior_lao = check_checkpoint(root, prior_path, job['error'], today)
        evidence = Path(evidence_dir)
        proof = {'previous_job': job_id, 'parent_job': parent['id'], 'mission_id': task['mission_id'],
                 'scope': task['action'], 'previous_lao_job': prior_lao,
                 'previous_checkpoint': str(prior_path), 'previous_sha256': digest(prior_path),
                 'replacement_checkpoint': str(target)}
        write(evidence / 'suno-inspect-recovery-check.json', proof)
        new = runtime.enqueue_job('raag', job['task'], mode=job['mode'], tier=job['tier'],
                                  reserved=True, dedupe_key=f'shloka-suno-inspect:{job_id}:{target.stem}')
        write(evidence / 'suno-inspect-replacement.json', {**proof, 'replacement_job': new['id']})
        return new
