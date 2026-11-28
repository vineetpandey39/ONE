"""Bounded, no-spend recovery of an existing RAAG songwriting audit."""
import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from .core import Blocked, digest, mission_lock, read, write
from .songwriting import validate_original_song


def check_revision(previous, revised, today):
    if previous.get('mission_id') != revised.get('mission_id'):
        raise Blocked('Recovery cannot change mission identity')
    if previous.get('production_date') != today or revised.get('production_date') != today:
        raise Blocked('Recovery requires the current IST business date')
    for key in ('brand', 'channel_id', 'deity', 'composition_type',
                'public_publish_authorized', 'upload_authorized', 'schedule_enabled'):
        if previous.get(key) != revised.get(key):
            raise Blocked('Recovery cannot change mission authority or subject: ' + key)
    editable = {'lyrics', 'lyric_sections', 'songwriting', 'songwriting_review',
                'allowed_repeat_lines', 'sections'}
    if {k:v for k,v in previous.items() if k not in editable} != {k:v for k,v in revised.items() if k not in editable}:
        raise Blocked('Recovery may only revise the songwriting checkpoint')
    return validate_original_song(revised)


def resume_audit(job_id, revised_path, expected_sha256, evidence_dir):
    """Retain the failed job and head authority; enqueue only its repaired audit."""
    from openjarvis.one_agents import runtime
    from openjarvis.one_agents.helios_repair_coordination import external_repair_guard

    job = runtime.get_job(job_id)
    if not job or job['agent_id'] != 'raag' or job['status'] not in ('blocked', 'failed'):
        raise Blocked('An existing failed or blocked RAAG audit is required')
    task = json.loads(job['task'])
    if task.get('action') != 'songwriting_audit' or task.get('brand') != 'shloka_by_shloka':
        raise Blocked('Only the no-spend songwriting audit may resume')
    parent = runtime.get_job(task.get('parent_job', ''))
    if not parent or parent['agent_id'] != 'helios':
        raise Blocked('Existing HELIOS commissioning authority required')
    root = Path(task['root'])
    evidence = Path(evidence_dir)
    revised = read(Path(revised_path))
    with external_repair_guard(runtime._connect, job):
        with mission_lock(root):
            with runtime._connect() as db:
                active = db.execute("SELECT task FROM jobs WHERE status IN ('running','queued','reserved')").fetchall()
            for row in active:
                try:
                    if json.loads(row['task']).get('mission_id') == task['mission_id']:
                        raise Blocked('Same mission already has active work')
                except (ValueError, AttributeError):
                    continue
            target = root / 'mission.json'
            if digest(target) != expected_sha256:
                raise Blocked('Mission changed after review; reconcile before recovery')
            old = read(target)
            result = check_revision(old, revised, datetime.now(ZoneInfo('Asia/Kolkata')).date().isoformat())
            state = read(root / 'runtime/state.json')
            if any(v.get('status') in ('RUNNING', 'COMPLETE') for k, v in state.get('stages', {}).items()
                   if k != 'TOPIC_SELECTION'):
                raise Blocked('Downstream work exists; lyric revision requires reconciliation')
            for stop in (root/'stop.request', root/'runtime/stop.request', root/'reviews/release-hold.json'):
                if stop.exists():
                    raise Blocked('Operator hold must be reconciled: ' + str(stop))
            evidence.mkdir(parents=True, exist_ok=True)
            (evidence/'mission-before.json').write_bytes(target.read_bytes())
            write(target, revised)
            revision = digest(target)
            write(evidence/'checkpoint-check.json', {'previous_job':job_id, 'before_sha256':expected_sha256,
                  'after_sha256':revision, 'validation':result, 'scope':'songwriting_audit only'})
            new = runtime.enqueue_job('raag', job['task'], mode=job['mode'], tier='fast',
                    reserved=True, dedupe_key=f'shloka-songwriting-resume:{job_id}:{revision}')
            write(evidence/'replacement.json', {'previous_job':job_id, 'replacement_job':new['id'],
                  'mission_id':task['mission_id'], 'parent_job':task['parent_job'],
                  'scope':'songwriting_audit', 'checkpoint_sha256':revision})
            return new
