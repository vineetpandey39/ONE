"""Resume an ALANKAAR derivative preparation after its saved hook draft completes."""
import json
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .core import Blocked, digest, mission_lock, read, selected_music, write
from .floor12 import bound_payload
from .release_quality import require_no_hold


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

