"""Resume a Shloka image job after a confirmed pre-submission attachment failure."""

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .core import Blocked, artifact, digest, fingerprint, mission_lock, read, write
from .floor12 import BRAND, CHANNEL
from .providers import attachment_recovery, configured_image_steps, image_steps


def attachment_checkpoint(root, task, *, continuation=False):
    mission = read(root / 'mission.json')
    today = datetime.now(timezone(timedelta(hours=5, minutes=30))).date().isoformat()
    if (mission.get('production_date') != today or mission.get('mission_id') != task.get('mission_id')
            or mission.get('brand') != BRAND or mission.get('channel_id') != CHANNEL):
        raise Blocked('Recovery requires today’s matching Shloka mission and channel')
    config = read(root / 'config.json')
    context = config.get('image_context_url')
    if not context or not config.get('reuse_logged_in_image_session'):
        raise Blocked('Recovery requires the existing authenticated conversation binding')
    scenes = mission['scenes'][:task.get('limit')]
    reference = artifact(root, scenes[0]['image'])
    reference_hash = digest(reference)
    if read(reference.with_suffix('.json')).get('chat_url') != context:
        raise Blocked('Canonical image does not bind the production conversation')
    accepted = []
    for index, scene in enumerate(scenes):
        target = artifact(root, scene['image'])
        request = {'prompt': scene['prompt'], 'reference_sha256': reference_hash if index else None}
        contextual_request = {**request, 'context_url': context}
        marker = 'DIVYA-' + fingerprint(contextual_request)[:16]
        original = root / 'runtime/providers' / f'{marker}.json'
        steps = configured_image_steps(config, scene, target.name, marker, reference if index else None)
        revised_steps, revised = attachment_recovery(steps, original, reference if index else None, context)
        if target.is_file():
            saved = read(target.with_suffix('.json'))
            expected = [fingerprint(contextual_request)]
            if not index and saved.get('chat_url') == context:
                expected.append(fingerprint(request))
            file_hash = digest(target)
            if (saved.get('sha256') != file_hash or saved.get('request_sha256') not in expected
                    or not saved.get('provider_job') or file_hash in accepted):
                raise Blocked(f'Existing image checkpoint changed: {scene["id"]}')
            if revised != original:
                completed = read(revised)
                if (saved.get('chat_url') != context or saved['provider_job'] != completed.get('job_id')
                        or completed.get('request_hash') != fingerprint({'steps': revised_steps, 'inputs': {}})):
                    raise Blocked('Recovered image does not match the bound conversation workflow')
            accepted.append(file_hash)
            continue
        if continuation:
            expected = fingerprint({'steps': steps, 'inputs': {}})
            saved = read(original) if original.is_file() else {}
            if saved and (saved.get('request_hash') != expected or not saved.get('job_id') or saved.get('terminal_status')):
                raise Blocked('Continuation needs an intact submitted provider checkpoint')
            return {'scene': scene['id'], 'provider_job':saved.get('job_id'), 'provider_receipt':str(original),
                    'request_hash':expected, 'accepted_sha256':accepted}
        if revised == original or revised.exists():
            raise Blocked('No unused confirmed attachment recovery for the first missing scene')
        prior = read(original)
        original_steps = image_steps(scene['prompt'], target.name, marker, reference, True, context)
        if not prior.get('job_id') or prior.get('request_hash') != fingerprint({'steps': original_steps, 'inputs': {}}):
            raise Blocked('Failed LAO checkpoint no longer matches the original request')
        return {'scene': scene['id'], 'prior_provider_job': prior['job_id'],
                'prior_receipt': str(original), 'recovery_receipt': str(revised),
                'request_hash': fingerprint({'steps': revised_steps, 'inputs': {}}),
                'accepted_sha256': accepted}
    raise Blocked('Image set already exists and requires verification')


def resume_images(job_id, evidence_dir, *, expected_checkpoint, claim_now=False, interrupted_job_id=None):
    from openjarvis.one_agents import runtime
    from openjarvis.one_agents.helios_repair_coordination import external_repair_guard

    job = runtime.get_job(job_id)
    if not job or (job['agent_id'], job['status'], job['mode']) != ('alankaar', 'failed', 'execute'):
        raise Blocked('An existing failed ALANKAAR execute job is required')
    task = json.loads(job['task'])
    if (task.get('action'), task.get('brand'), task.get('channel_id')) != ('images', BRAND, CHANNEL):
        raise Blocked('Resume is scoped to Shloka images')
    parent = runtime.get_job(task.get('parent_job', ''))
    if (not parent or parent['agent_id'] != 'helios' or parent['status'] != 'completed'
            or (json.loads(parent['result']).get('handed_to') or {}).get('job_id') != job_id):
        raise Blocked('Existing HELIOS handoff must match the failed image job')
    evidence = Path(evidence_dir)
    if interrupted_job_id:
        relation = read(evidence/'image-replacement.json')
        interrupted = runtime.get_job(interrupted_job_id)
        interrupted_task = json.loads(interrupted['task']) if interrupted else {}
        scope = ('agent_id', 'status', 'mode')
        bindings = ('root', 'brand', 'channel_id', 'mission_id', 'action', 'limit', 'execution_lane')
        if (not interrupted or relation.get('replacement_job') != interrupted_job_id
                or any(interrupted[k] != job[k] for k in scope)
                or any(interrupted_task.get(k) != task.get(k) for k in bindings)
                or not interrupted['error'].startswith('Governor stopped owned recovery after LAO scene 6 live request hash')):
            raise Blocked('Interrupted recovery has no matching replacement evidence')
    root = Path(task['root']).resolve()
    with external_repair_guard(runtime._connect, job), mission_lock(root):
        with runtime._connect() as db:
            active = db.execute(
                "SELECT id FROM jobs WHERE status IN ('running','queued','reserved') AND "
                "(agent_id='alankaar' OR json_extract(CASE WHEN json_valid(task) "
                "THEN task ELSE '{}' END, '$.mission_id')=?)", (task['mission_id'],)).fetchone()
        if active:
            raise Blocked(f'Active work requires reconciliation: {active["id"]}')
        for stop in (root/'stop.request', root/'runtime/stop.request'):
            if stop.exists():
                raise Blocked(f'Operator stop: {stop}')
        checkpoint = attachment_checkpoint(root, task, continuation=bool(interrupted_job_id))
        if fingerprint(checkpoint) != expected_checkpoint:
            raise Blocked('Revised checkpoint changed after validation')
        prefix = 'image-continuation' if interrupted_job_id else 'image-recovery'
        write(evidence/f'{prefix}-checkpoint.json', checkpoint)
        new = runtime.enqueue_job('alankaar', job['task'], mode=job['mode'], tier=job['tier'],
                                  reserved=True, dedupe_key=f'shloka-images:{task["mission_id"]}:{expected_checkpoint}')
        claimed = runtime.claim_job(new['id']) if claim_now else None
        relation_name = 'image-continuation-replacement.json' if interrupted_job_id else 'image-replacement.json'
        write(evidence/relation_name, {'previous_job':job_id, 'replacement_job':new['id'],
              'mission_id':task['mission_id'], 'parent_job':parent['id'], 'scope':'images',
              'checkpoint_sha256':expected_checkpoint, 'claimed_by_caller':claimed is not None,
              'interrupted_job':interrupted_job_id})
        return claimed if claim_now else new
