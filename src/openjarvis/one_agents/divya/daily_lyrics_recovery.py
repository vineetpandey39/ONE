"""Resume a rejected daily lyric draft using a hash-bound editorial revision."""
import json
from pathlib import Path

from .core import Blocked, digest, read, write
from .daily_lyrics_provider import validate_draft


def check_revision(source, revised, deity):
    original = source['response']
    editable = {'lyric_sections', 'songwriting_review'}
    if {k:v for k,v in original.items() if k not in editable} != {k:v for k,v in revised.items() if k not in editable}:
        raise Blocked('Editorial revision cannot change topic, title or intent')
    if original['lyric_sections'] == revised['lyric_sections']:
        raise Blocked('Editorial revision must change lyrics, not merely review flags')
    return validate_draft(revised, deity)


def consume_revision(payload):
    from .autonomy import load_policy
    from .continuation import validate_request
    root = validate_request(payload, load_policy())
    revision = payload['editorial_revision']
    base = root.parent.parent / 'runtime/agent-daily-draft' / root.name
    source = base.with_suffix('.response.json')
    path = Path(revision['path'])
    if digest(source) != revision['source_sha256'] or digest(path) != revision['sha256']:
        raise Blocked('Editorial source or revision changed')
    record, revised = read(source), read(path)
    audit = check_revision(record, revised, payload['deity'])
    for stop in (root/'stop.request', root/'runtime/stop.request', root/'runtime/owner-stop-pilot.json', root/'reviews/release-hold.json'):
        if stop.exists():
            raise Blocked('Operator hold: ' + str(stop))
    target = base.with_suffix('.editorial-draft.json')
    write(target, {**revised, 'provider_provenance': {'provider_job_id': record['job_id'],
          'response_sha256': revision['source_sha256'], 'revision_sha256': revision['sha256'],
          'review_kind': 'MODEL_TEXTUAL_EDITORIAL_REVISION', 'human_review_claimed': False},
          'lyrics_approval': 'PENDING'})
    return {'draft_path': str(target), 'draft_sha256': digest(target), 'structure_audit': audit}


def resume_draft(job_id, revised_path, evidence_dir):
    from openjarvis.one_agents import runtime
    from openjarvis.one_agents.helios_repair_coordination import external_repair_guard
    from .autonomy import load_policy
    from .continuation import validate_request

    job = runtime.get_job(job_id)
    result = json.loads(job['result'])
    task = json.loads(job['task'])
    if (job['agent_id'] != 'raag' or job['status'] not in ('completed', 'blocked', 'failed')
            or task.get('action') != 'daily_lyrics_draft' or result.get('_blocked') is not True
            or 'Songwriting standard failed:' not in result.get('blocked_reason', '')):
        raise Blocked('Exact rejected RAAG daily draft required')
    root = validate_request(task, load_policy())
    parent = runtime.get_job(task['parent_job'])
    original = runtime.get_job(task['provider_result_consumption_of'])
    # A WAITING_PROVIDER draft can poll through several consumption hops before
    # it resolves; HELIOS's handed_to always names the first RAAG dispatch, not
    # whichever hop is immediately upstream, so 'repair_of' (carried unchanged
    # across every hop) is the correct ancestor to check it against.
    ancestor_id = task.get('repair_of') or original['id']
    if (parent['agent_id'] != 'helios' or json.loads(parent['result'])['handed_to']['job_id'] != ancestor_id
            or json.loads(original['task'])['mission_id'] != task['mission_id']):
        raise Blocked('Original HELIOS and provider continuation binding required')
    source = root.parent.parent / 'runtime/agent-daily-draft' / (root.name + '.response.json')
    path = Path(revised_path).resolve()
    record = read(source)
    if record['job_id'] != json.loads(original['result'])['provider_job_id']:
        raise Blocked('Saved provider response differs from original job')
    audit = check_revision(record, read(path), task['deity'])
    revision = {'path': str(path), 'sha256': digest(path), 'source_sha256': digest(source)}
    with external_repair_guard(runtime._connect, job):
        with runtime._connect() as db:
            active = db.execute("SELECT id FROM jobs WHERE status IN ('running','queued','reserved') AND (agent_id='raag' OR json_extract(CASE WHEN json_valid(task) THEN task ELSE '{}' END,'$.mission_id')=?)", (task['mission_id'],)).fetchone()
        if active or (root/'mission.json').exists():
            raise Blocked('Existing active work or mission must be reconciled')
        for stop in (root/'stop.request', root/'runtime/stop.request', root/'runtime/owner-stop-pilot.json', root/'reviews/release-hold.json'):
            if stop.exists():
                raise Blocked('Operator hold: ' + str(stop))
        validate_request(task, load_policy())
        payload = {**task, 'editorial_revision': revision, 'repair_of': job_id,
                   'execution_lane': 'shloka_manual_production_v1'}
        queued = runtime.enqueue_job('raag', json.dumps(payload, ensure_ascii=False), mode='execute',
                                     reserved=True, dedupe_key=f'shloka:daily-editorial:{job_id}:{revision["sha256"]}')
        write(Path(evidence_dir)/'daily-lyrics-replacement.json', {'previous_job': job_id,
              'replacement_job': queued['id'], 'mission_id': task['mission_id'], 'revision': revision,
              'audit': audit, 'provider_job_id': record['job_id']})
        return queued
