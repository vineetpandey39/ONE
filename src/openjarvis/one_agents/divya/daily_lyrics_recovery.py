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


def _default_lao_orphan_lookup(cutoff_epoch):
    """Read-only: any LAO job created at/after cutoff that could be an orphaned
    draft dispatch. Studio run-draft jobs never surface a 'name' field, so this
    greps the one marker daily_lyrics_provider's prompt always embeds."""
    import os
    from datetime import datetime
    from openjarvis.tools.lao_orchestrator import _LaoClient, DEFAULT_LAO_BASE_URL
    client = _LaoClient(os.environ.get('LAO_BASE_URL', DEFAULT_LAO_BASE_URL),
                         os.environ.get('LAO_EMAIL', 'admin@example.com'),
                         os.environ.get('LAO_PASSWORD', 'ChangeMe123!'), 15)
    client.login()
    hits = []
    for scope in ('non-production', 'production'):
        for row in client.get('/jobs', scope=scope, limit=200) or []:
            created = row.get('created_at')
            try:
                stamp = datetime.fromisoformat(str(created).replace('Z', '+00:00')).timestamp()
            except (TypeError, ValueError):
                continue
            if stamp >= cutoff_epoch and 'begin_shloka_daily_lyrics_json' in json.dumps(row, ensure_ascii=False).lower():
                hits.append(row.get('id'))
    return hits


def reconcile_ambiguous_dispatch(job_id, evidence_dir, *, lao_lookup=None):
    """A failed run_draft call that raised before any job_id was obtained leaves
    an intent marker with no checkpoint -- daily_lyrics_provider.generate()
    then refuses to redispatch forever ('Ambiguous prior dispatch'), by design,
    since it cannot itself tell a dropped response from a silently accepted
    job. This performs the one check that can: ask LAO's own job history for
    anything matching this mission created since the stuck intent, and only
    then archives the stale marker so a fresh dispatch is possible."""
    from openjarvis.one_agents import runtime
    from openjarvis.one_agents.helios_repair_coordination import external_repair_guard
    from .autonomy import load_policy
    from .continuation import validate_request

    job = runtime.get_job(job_id)
    result = json.loads(job['result'])
    task = json.loads(job['task'])
    if (job['agent_id'] != 'raag' or job['status'] not in ('completed', 'blocked', 'failed')
            or task.get('action') != 'daily_lyrics_draft' or result.get('_blocked') is not True
            or result.get('blocked_reason') != 'Provider stopped or dispatch ambiguous; preserve checkpoint, no fallback/retry'):
        raise Blocked('Exact ambiguous-dispatch RAAG daily draft required')
    root = validate_request(task, load_policy())
    base = root.parent.parent / 'runtime/agent-daily-draft' / root.name
    intent_path = base.with_suffix('.intent.json')
    checkpoint_path = base.with_suffix('.provider.json')
    if not intent_path.exists() or checkpoint_path.exists():
        raise Blocked('Not an ambiguous-dispatch stop: checkpoint already bound or intent absent')
    cutoff = intent_path.stat().st_mtime
    matches = (lao_lookup or _default_lao_orphan_lookup)(cutoff)
    if matches:
        raise Blocked('Possible orphan provider job found; manual reconciliation required, no auto-clear')
    with external_repair_guard(runtime._connect, job):
        with runtime._connect() as db:
            active = db.execute("SELECT id FROM jobs WHERE status IN ('running','queued','reserved') AND (agent_id='raag' OR json_extract(CASE WHEN json_valid(task) THEN task ELSE '{}' END,'$.mission_id')=?)", (task['mission_id'],)).fetchone()
        if active or (root / 'mission.json').exists():
            raise Blocked('Existing active work or mission must be reconciled')
        for stop in (root/'stop.request', root/'runtime/stop.request', root/'runtime/owner-stop-pilot.json', root/'reviews/release-hold.json'):
            if stop.exists():
                raise Blocked('Operator hold: ' + str(stop))
        validate_request(task, load_policy())
        archived = intent_path.with_name(intent_path.stem + '.superseded-' + str(job_id) + '.json')
        intent_path.rename(archived)
        payload = {**task, 'repair_of': job_id}
        queued = runtime.enqueue_job('raag', json.dumps(payload, ensure_ascii=False), mode='execute',
                                      reserved=True, dedupe_key=f'shloka:daily-dispatch-retry:{job_id}')
        write(Path(evidence_dir)/'daily-lyrics-dispatch-reconciliation.json', {
            'previous_job': job_id, 'replacement_job': queued['id'], 'mission_id': task['mission_id'],
            'archived_intent': str(archived), 'lao_lookup_cutoff': cutoff, 'lao_matches': matches})
        return queued


def resume_draft(job_id, revised_path, evidence_dir, *, preset_failure_job_id=None):
    from openjarvis.one_agents import runtime
    from openjarvis.one_agents.helios_repair_coordination import external_repair_guard
    from .autonomy import load_policy
    from .continuation import validate_request

    job = runtime.get_job(job_id)
    result = json.loads(job['result'])
    task = json.loads(job['task'])
    reason = result.get('blocked_reason', '')
    alias_rejection = reason == 'Draft deity differs from selected daily topic'
    if (job['agent_id'] != 'raag' or job['status'] not in ('completed', 'blocked', 'failed')
            or task.get('action') != 'daily_lyrics_draft' or result.get('_blocked') is not True
            or not (alias_rejection or 'Songwriting standard failed:' in reason)):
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
    if alias_rejection:
        from .daily_lyrics_provider import _deity_matches
        if not _deity_matches(record['response'].get('deity'), task['deity']):
            raise Blocked(reason)
    audit = check_revision(record, read(path), task['deity'])
    revision = {'path': str(path), 'sha256': digest(path), 'source_sha256': digest(source)}
    previous = job
    if preset_failure_job_id:
        from .render_preset_recovery import resolve_existing_preset
        failed = runtime.get_job(preset_failure_job_id)
        expected = {**task, 'editorial_revision': revision, 'repair_of': job_id,
                    'execution_lane': 'shloka_manual_production_v1'}
        if (failed['agent_id'] != 'raag' or failed['status'] != 'failed'
                or not failed['error'].startswith('No unambiguous existing render preset for deity; review required')
                or json.loads(failed['task']) != expected):
            raise Blocked('Exact failed editorial preset intake required')
        resolve_existing_preset(task['deity'], read(path).get('preset'))
        previous = failed
    previous_id = previous['id']
    with external_repair_guard(runtime._connect, previous):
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
        if preset_failure_job_id:
            payload['preset_intake_retry_of'] = previous_id
        queued = runtime.enqueue_job('raag', json.dumps(payload, ensure_ascii=False), mode='execute',
                                     reserved=True, dedupe_key=f'shloka:daily-editorial:{previous_id}:{revision["sha256"]}')
        receipt_name = 'daily-lyrics-preset-replacement.json' if preset_failure_job_id else 'daily-lyrics-replacement.json'
        write(Path(evidence_dir)/receipt_name, {'previous_job': previous_id,
              'replacement_job': queued['id'], 'mission_id': task['mission_id'], 'revision': revision,
              'audit': audit, 'provider_job_id': record['job_id']})
        return queued
