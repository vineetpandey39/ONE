"""Resume an ALANKAAR derivative preparation after its saved hook draft completes."""
import json
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .core import Blocked, digest, mission_lock, read, selected_music, write
from .floor12 import bound_payload
from .release_quality import require_no_hold


def failed_preparation_checkpoint(root, task, job):
    """Bind a post-hook rendering failure to its already accepted inputs."""
    from .devotional_hooks import binding, hook_tile_spec
    from .short_render_source import verify
    result = json.loads(job.get('result') or '{}')
    if (job.get('agent_id'), job.get('mode')) != ('alankaar', 'execute') or job.get('status') not in ('completed', 'blocked'):
        raise Blocked('Expected terminal ALANKAAR preparation attempt')
    if result.get('status') != 'PRODUCTION_STAGE_ERROR_REVIEW_REQUIRED' or not result.get('_blocked') or result.get('error_type') != 'KeyError':
        raise Blocked('Expected the reproduced preparation KeyError')
    if task.get('action') != 'prepare_short_derivatives' or task.get('technical_derivatives_authorized') is not True:
        raise Blocked('Only authorized derivative preparation may resume')
    root = Path(root)
    paths = ['edit/v2/vocals-first-plan.json', 'edit/v2/caption-atlas.json', 'review-package/devotional-emotion-hooks.json', 'lyrics-cues.json']
    plan, atlas, package, cues = [read(root / name) for name in paths]
    if (task['source_sha256'] != digest(selected_music(root)) or plan.get('source_sha256') != task['source_sha256']
            or package.get('audio_sha256') != task['source_sha256'] or len(plan.get('shorts', [])) != 2):
        raise Blocked('Prepared source binding changed')
    for spec, cut in zip(task['derivatives'], plan['shorts']):
        if Path(cut['audio_edit_map']).parent.name != spec['name'] or cut['portrait_visuals'] != spec['portrait_visuals']:
            raise Blocked('Prepared derivative recipe changed')
        verify(root, cut)
        matches = [row for row in package['shorts'] if row.get('source_binding') == binding(cut, cues)]
        if len(matches) != 1 or matches[0]['hook_overlays'] != cut['hook_overlays'] or not matches[0]['review_provenance'].get('job_id'):
            raise Blocked('Persisted creative hook binding changed')
        for hook in cut['hook_overlays']:
            tile = hook_tile_spec(hook)
            rows = [row for row in atlas if row['text'] == tile['text'] and row['file'] == tile['file']]
            if len(rows) != 1 or digest(root / tile['file']) != rows[0]['sha256']:
                raise Blocked('Existing shaped hook tile changed')
    return {name: digest(root / name) for name in paths}


def resume_failed_preparation(job_id, evidence_dir, *, expected_checkpoint):
    from openjarvis.one_agents import runtime
    from openjarvis.one_agents.helios_repair_coordination import external_repair_guard
    from .core import fingerprint
    from .pilot_stop import owner_pause

    job = runtime.get_job(job_id)
    task = bound_payload(job)
    root = Path(task['root'])
    ist = timezone(timedelta(hours=5, minutes=30))
    parent = runtime.get_job(task['parent_job'])
    if parent.get('agent_id') != 'helios' or json.loads(parent['result']).get('handed_to', {}).get('job_id') != job_id:
        raise Blocked('Existing HELIOS handoff required')
    with external_repair_guard(runtime._connect, job), mission_lock(root):
        with closing(runtime._connect()) as db:
            active = db.execute("SELECT id FROM jobs WHERE status IN ('running','queued','reserved') AND (agent_id='alankaar' OR json_extract(CASE WHEN json_valid(task) THEN task ELSE '{}' END, '$.mission_id')=?)", (task['mission_id'],)).fetchone()
        if active:
            raise Blocked(f'Active job requires reconciliation: {active["id"]}')
        require_no_hold(root)
        if owner_pause(root, task['action']):
            raise Blocked('Operator stop remains active')
        checkpoint = failed_preparation_checkpoint(root, task, job)
        if checkpoint != expected_checkpoint:
            raise Blocked('Preparation checkpoint changed after reproduction')
        if datetime.fromisoformat(job['created_at']).astimezone(ist).date() != datetime.now(ist).date():
            raise Blocked('Only today’s IST job may resume')
        replacement = runtime.enqueue_job('alankaar', job['task'], mode=job['mode'], tier=job['tier'], reserved=True,
                                          dedupe_key=f'shloka-prepare-repair:{job_id}:{fingerprint(checkpoint)}')
        write(Path(evidence_dir)/'preparation-replacement.json', {'previous_job': job_id, 'replacement_job': replacement['id'],
              'mission_id': task['mission_id'], 'checkpoint': checkpoint})
        return replacement


def pending_hook(job, checkpoint):
    result = json.loads(job.get('result') or '{}')
    if (job.get('agent_id'), job.get('status'), job.get('mode')) != ('alankaar', 'blocked', 'execute'):
        raise Blocked('Expected a blocked ALANKAAR execute job')
    if (result.get('status') != 'WAITING_PROVIDER' or result.get('provider_pending') is not True
            or not result.get('provider_job_id') or result['provider_job_id'] != checkpoint.get('job_id')
            or not checkpoint.get('request_hash')):
        raise Blocked('Exact pending hook provider checkpoint required')
    return result['provider_job_id']


def resume_pending_hook(job_id, evidence_dir, *, expected_checkpoint):
    from openjarvis.one_agents import runtime
    from openjarvis.one_agents.helios_repair_coordination import external_repair_guard
    from openjarvis.tools.lao_orchestrator import LaoOrchestratorTool

    job = runtime.get_job(job_id)
    task = bound_payload(job)
    if task.get('action') != 'prepare_short_derivatives' or task.get('technical_derivatives_authorized') is not True:
        raise Blocked('Only authorized derivative preparation may resume')
    ist = timezone(timedelta(hours=5, minutes=30))
    if datetime.fromisoformat(job['created_at']).astimezone(ist).date() != datetime.now(ist).date():
        raise Blocked('Only today’s IST job may resume')
    parent = runtime.get_job(task['parent_job'])
    if parent.get('agent_id') != 'helios' or json.loads(parent['result']).get('handed_to', {}).get('job_id') != job_id:
        raise Blocked('Existing HELIOS handoff required')
    root = Path(task['root'])
    with external_repair_guard(runtime._connect, job), mission_lock(root):
        with closing(runtime._connect()) as db:
            active = db.execute(
                "SELECT id FROM jobs WHERE (status='running' AND agent_id='alankaar') OR (status IN ('running','queued','reserved') AND "
                "(json_extract(CASE WHEN json_valid(task) THEN task ELSE '{}' END, '$.mission_id')=?))",
                (task['mission_id'],)).fetchone()
        if active:
            raise Blocked(f'Active job requires reconciliation: {active["id"]}')
        require_no_hold(root)
        for stop in (root/'stop.request', root/'runtime/stop.request', root/'runtime/owner-stop-pilot.json'):
            if stop.exists():
                raise Blocked(f'Operator stop: {stop}')
        if digest(selected_music(root)) != task['source_sha256']:
            raise Blocked('Approved derivative source changed')
        checkpoints = [p for p in (root/'runtime/providers').glob('DIVYA-HOOKS-*.json')
                       if digest(p) == expected_checkpoint]
        if len(checkpoints) != 1:
            raise Blocked('Exact persisted hook checkpoint required')
        checkpoint = checkpoints[0]
        provider_id = pending_hook(job, read(checkpoint))
        response = LaoOrchestratorTool().execute(action='status', job_id=provider_id, process_name='')
        if not response.success:
            raise Blocked('Provider status unavailable')
        remote = (response.metadata or json.loads(response.content)).get('job') or {}
        if remote.get('id') != provider_id or remote.get('status') != 'Successful' or not (remote.get('output_result') or {}).get('hook_copy'):
            raise Blocked('Existing hook job has not returned successful copy')
        if datetime.fromisoformat(job['created_at']).astimezone(ist).date() != datetime.now(ist).date():
            raise Blocked('Business date changed before dispatch')
        replacement = runtime.enqueue_job('alankaar', job['task'], mode=job['mode'], tier=job['tier'],
                                          reserved=True, dedupe_key=f'shloka-hook-resume:{job_id}:{expected_checkpoint}')
        write(Path(evidence_dir)/'hook-replacement.json', {
            'previous_job': job_id, 'replacement_job': replacement['id'], 'mission_id': task['mission_id'],
            'provider_job_id': provider_id, 'provider_status': remote['status'],
            'checkpoint': str(checkpoint), 'checkpoint_sha256': expected_checkpoint})
        return replacement

