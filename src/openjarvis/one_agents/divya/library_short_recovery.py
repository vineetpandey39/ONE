"""HELIOS recovery for a failed local ALANKAAR library Short render."""
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .core import Blocked, digest, fingerprint, mission_lock, write
from .floor12 import bound_payload
from .library_image_intake import scan
from .library_short_render import render_inputs


def render_checkpoint(root):
    mission, timing, duration, timing_hash = render_inputs(root)
    planned = [scene['image'] for scene in mission['scenes']]
    intake = scan(root, len(planned), planned)
    if intake['status'] != 'READY':
        raise Blocked('Render recovery requires all approved scene hashes')
    return {
        'mission_id': mission['mission_id'],
        'mission_sha256': digest(root/'mission.json'),
        'config_sha256': digest(root/'config.json'),
        'timing_sha256': timing_hash,
        'duration_seconds': duration,
        'marker_count': len(timing['words']),
        'scene_sha256': {row['image']: row['sha256'] for row in intake['accepted']},
    }


def resume_render(job_id, evidence_dir, *, expected_checkpoint):
    from openjarvis.one_agents import runtime
    from openjarvis.one_agents.helios_repair_coordination import external_repair_guard

    job = runtime.get_job(job_id)
    if not job or (job['agent_id'], job['status'], job['mode']) != ('alankaar', 'failed', 'execute'):
        raise Blocked('An existing failed ALANKAAR execute job is required')
    task = bound_payload(job)
    if task.get('action') != 'library_short_render':
        raise Blocked('Resume is scoped to a local library Short render')
    ist = timezone(timedelta(hours=5, minutes=30))
    today = datetime.now(ist).date()
    if datetime.fromisoformat(job['created_at']).astimezone(ist).date() != today:
        raise Blocked('Render recovery is limited to today’s IST job')
    root = Path(task['root'])
    evidence = Path(evidence_dir)
    with external_repair_guard(runtime._connect, job), mission_lock(root):
        with closing(runtime._connect()) as db:
            active = db.execute(
                "SELECT id FROM jobs WHERE status IN ('running','queued','reserved') AND "
                "(agent_id='alankaar' OR json_extract(CASE WHEN json_valid(task) "
                "THEN task ELSE '{}' END, '$.mission_id')=?)", (task['mission_id'],)).fetchone()
        if active:
            raise Blocked(f'Active work requires reconciliation: {active["id"]}')
        for stop in (root/'stop.request', root/'runtime/stop.request'):
            if stop.exists():
                raise Blocked(f'Operator stop: {stop}')
        checkpoint = render_checkpoint(root)
        if fingerprint(checkpoint) != expected_checkpoint:
            raise Blocked('Revised render checkpoint changed after validation')
        write(evidence/'render-checkpoint.json', checkpoint)
        replacement = runtime.enqueue_job(
            'alankaar', job['task'], mode=job['mode'], tier=job['tier'], reserved=True,
            dedupe_key=f'shloka-library-render:{task["mission_id"]}:{expected_checkpoint}')
        write(evidence/'render-replacement.json', {
            'previous_job': job_id, 'replacement_job': replacement['id'],
            'mission_id': task['mission_id'], 'scope': 'library_short_render',
            'checkpoint_sha256': expected_checkpoint,
        })
        return replacement
