"""Resume a disk-full failure in the manual Shloka long-review lane."""
import json
import shutil
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .core import Blocked, digest, fingerprint, mission_lock, read, selected_music, write
from .floor12 import bound_payload
from .pilot_stop import require_recovery_allowed
from .release_quality import require_music_content_review, require_no_hold

MIN_FREE_BYTES = 1024**3
IST = timezone(timedelta(hours=5, minutes=30))


def require_space(root):
    free = shutil.disk_usage(root).free
    if free < MIN_FREE_BYTES:
        raise Blocked(f'Long review needs {MIN_FREE_BYTES} free bytes; {free} available')
    return free


def checkpoint(root):
    root = Path(root)
    require_recovery_allowed(root, 'render_review')
    for stop in (root/'stop.request', root/'runtime/stop.request'):
        if stop.exists():
            raise Blocked(f'Operator stop: {stop}')
    require_no_hold(root)
    require_music_content_review(root)
    profile = read(root/'edit/v2/editorial-profile.json')
    mission = read(root/'mission.json')
    sources = [digest(root/scene['image']) for scene in mission['scenes']]
    if sources != profile['image_sha256'] or digest(root/'audio/master.wav') != profile['audio_sha256']:
        raise Blocked('Long review source hashes no longer match its editorial profile')
    music = digest(selected_music(root))
    if read(root/'runtime/music-request.json')['audio_sha256'] != music:
        raise Blocked('The selected recording changed')
    chunks = {}
    for receipt in sorted((root/'edit/unbranded/chunks').glob('part-*.json')):
        video = receipt.with_suffix('.mp4')
        saved = read(receipt)
        if not video.is_file() or digest(video) != saved.get('sha256'):
            raise Blocked(f'Chunk evidence changed: {receipt.name}')
        chunks[video.name] = saved
    inputs = ['mission.json', 'config.json', 'lyrics-cues.json', 'edit/v2/editorial-profile.json',
              'edit/v2/beat-map.json', 'edit/v2/caption-atlas.json', 'edit/v2/word-marker-atlas.json']
    return {'inputs': {name: digest(root/name) for name in inputs},
            'selected_music_sha256': music, 'scene_sha256': sources, 'chunks': chunks}


def resume(parent_id, failed_id, evidence_dir, *, expected_checkpoint):
    from openjarvis.one_agents import runtime
    from openjarvis.one_agents.helios_repair_coordination import external_repair_guard

    parent = runtime.get_job(parent_id)
    failed = runtime.get_job(failed_id)
    if not parent or not failed or parent['agent_id'] != 'helios' or parent['status'] != 'completed':
        raise Blocked('Completed HELIOS handoff and a failed child are required')
    if (failed['agent_id'], failed['status'], failed['mode']) != ('alankaar', 'failed', 'execute'):
        raise Blocked('Expected a failed ALANKAAR execute job')
    if json.loads(parent['result'])['handed_to']['job_id'] != failed_id:
        raise Blocked('Child does not belong to the original HELIOS handoff')
    task = bound_payload(failed)
    if (task.get('action'), task.get('long_only'), task.get('execution_lane'), task.get('parent_job')) != (
            'render_review', True, 'shloka_manual_production_v1', parent_id):
        raise Blocked('Only the original manual long review is eligible')
    if datetime.fromisoformat(failed['created_at']).astimezone(IST).date() != datetime.now(IST).date():
        raise Blocked('Recovery requires today’s IST job')
    root = Path(task['root'])
    with external_repair_guard(runtime._connect, failed), mission_lock(root):
        with closing(runtime._connect()) as db:
            active = db.execute(
                "SELECT id FROM jobs WHERE status IN ('running','queued','reserved') AND "
                "(agent_id='alankaar' OR json_extract(CASE WHEN json_valid(task) "
                "THEN task ELSE '{}' END, '$.mission_id')=?)", (task['mission_id'],)).fetchone()
        if active:
            raise Blocked(f'Active work requires reconciliation: {active["id"]}')
        encoder_log = root/'edit/unbranded/encode.log'
        if ('BrokenPipeError' not in failed['error']
                or 'No space left on device' not in encoder_log.read_text(encoding='utf-8', errors='replace')):
            raise Blocked('Exact disk-full encoder failure is required')
        free = require_space(root)
        saved = checkpoint(root)
        if fingerprint(saved) != expected_checkpoint:
            raise Blocked('Long review checkpoint changed after validation')
        evidence = Path(evidence_dir)
        write(evidence/'long-render-checkpoint.json', {**saved, 'available_bytes': free,
              'minimum_free_bytes': MIN_FREE_BYTES, 'failed_job': failed_id})
        payload = json.loads(parent['task'])
        payload.update(replaces_job_id=failed_id, recovery_checkpoint_sha256=expected_checkpoint)
        replacement = runtime.enqueue_job(
            'helios', json.dumps(payload, ensure_ascii=False), mode=parent['mode'], tier=parent['tier'],
            reserved=True, dedupe_key=f'shloka-long-review:{task["mission_id"]}:{failed_id}:{expected_checkpoint}')
        write(evidence/'long-render-replacement.json', {'previous_parent': parent_id,
              'previous_job': failed_id, 'replacement_parent': replacement['id'],
              'mission_id': task['mission_id'], 'checkpoint_sha256': expected_checkpoint})
        return replacement
