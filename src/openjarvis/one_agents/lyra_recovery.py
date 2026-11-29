"""Local, no-provider recovery of a saved LYRA thumbnail composition checkpoint."""
import hashlib
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import runtime, helios_repair_coordination as coordination
from . import ares_thumbnail, thumbnail_compose, youtube_thumbnail_ab


def _hash(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def resume_saved_composition(job_id, *, failed_index, rejected_index, hook,
                             base_sha256, rejected_sha256, evidence_dir):
    """Reuse paid pixels; preserve winner/upload/approval and archive replaced receipts.

    Indices are one-based. This repairs local packaging only; no queue replay,
    generation, upload, approval or public experiment is performed.
    """
    previous = runtime.get_job(job_id)
    if not previous or previous['agent_id'] != 'lyra' or previous['status'] not in {'completed', 'failed'}:
        raise ValueError('Inactive LYRA checkpoint required')
    ist = timezone(timedelta(hours=5, minutes=30))
    if datetime.fromisoformat(previous['created_at']).astimezone(ist).date() != datetime.now(ist).date():
        raise ValueError('Past-day checkpoint cannot resume')
    task = json.loads(previous['task'])
    if task.get('brand') != 'sonia_travel_vlogs' or task.get('stage') != 'seo':
        raise ValueError('Unsupported LYRA checkpoint')
    root = (runtime._YATRA_ASSET_ROOT / task['asset_folder']).resolve()
    if root.parent != runtime._YATRA_ASSET_ROOT.resolve():
        raise ValueError('Checkpoint root escaped asset directory')
    evidence = Path(evidence_dir)
    evidence.mkdir(parents=True, exist_ok=True)
    with coordination.external_repair_guard(runtime._connect, previous):
        with runtime._connect() as db:
            active = db.execute("SELECT id FROM jobs WHERE status IN ('running','queued','reserved') "
                                "AND (agent_id IN ('lyra','echo') OR task LIKE ?)",
                                ('%' + task['asset_folder'] + '%',)).fetchone()
        if active:
            raise coordination.RepairDeferred('Shared packaging is active: ' + active['id'])
        thumb = root / 'thumbnail'
        receipt_path = thumb / 'thumbnail-receipt.json'
        receipt = json.loads(receipt_path.read_text(encoding='utf-8'))
        package = json.loads((root / 'seo/youtube-seo-package.json').read_text(encoding='utf-8'))
        if receipt.get('source') == 'editorial_approval':
            raise ValueError('Explicit editorial receipt requires separate review')
        variants = receipt['variants']
        failed, rejected = variants[failed_index - 1], variants[rejected_index - 1]
        if failed.get('ok') or failed.get('stage') != 'compose':
            raise ValueError('Only failed composition checkpoints can resume')
        if rejected.get('variant') == receipt.get('winner'):
            raise ValueError('Cannot replace accepted winner')
        approved_hooks = {package['thumbnail'].get('text')}
        approved_hooks.update(v.get('text') for v in package['thumbnail'].get('variants', []))
        if hook not in approved_hooks:
            raise ValueError('Hook is not present in the existing package')
        base = Path(failed['base']).resolve()
        rejected_path = Path(rejected['path']).resolve()
        if base.parent != thumb or rejected_path.parent != thumb:
            raise ValueError('Thumbnail paths escaped checkpoint')
        if _hash(base) != base_sha256 or _hash(rejected_path) != rejected_sha256:
            raise ValueError('Checkpoint hash mismatch')
        winner_hash = _hash(thumb / 'final.png')
        paths = [receipt_path, thumb / 'thumbnail-experiment.json', thumb / 'native-ab-test.json',
                 root / 'seo/upload-gate.json']
        for path in paths:
            target = evidence / (path.name + '.before')
            if target.exists():
                raise ValueError('Use a fresh evidence directory')
            target.write_bytes(path.read_bytes())
        out = thumb / f'variant-{failed_index}-recovered-final.png'
        if out.exists():
            raise ValueError('Recovered output already exists; reconcile it first')
        composed = thumbnail_compose.compose(base, hook, out, side='right',
                                             vertical_anchor='adaptive', typography='outline')
        if not composed['qc']['ok']:
            raise ValueError('Recovered composition failed QC')
        direction = ares_thumbnail.EXPERIMENT_FORMATS[failed_index - 1]
        replacement = {**failed, **composed, 'ok': True, 'stage': 'recovered_composition',
                       'variant': direction['name'], 'text': hook,
                       'recovery_of': job_id, 'base_sha256': base_sha256,
                       'replaces_sha256': rejected_sha256,
                       'preupload_score': ares_thumbnail.score_thumbnail(out, composed['qc'], direction)}
        replacement.pop('error', None)
        variants[failed_index - 1] = replacement
        variants[rejected_index - 1] = {**rejected, 'ok': False,
            'rejection': 'Visual review: calculator amount does not match the 2.5 lakh story',
            'replaced_by': str(out), 'replaced_by_sha256': _hash(out)}
        old_plan = json.loads(paths[2].read_text(encoding='utf-8'))
        plan = youtube_thumbnail_ab.build_plan(root, receipt, visibility=old_plan['eligibility']['visibility'])
        if plan['blockers']:
            raise ValueError('Recovered experiment remains blocked: ' + str(plan['blockers']))
        for field in ('video_id', 'studio_url', 'private_thumbnail', 'result'):
            if field in old_plan:
                plan[field] = old_plan[field]
        receipt['native_ab_test'] = plan
        gate = json.loads(paths[3].read_text(encoding='utf-8'))
        gate['thumbnail_ab_test'] = plan
        assert _hash(thumb / 'final.png') == winner_hash
        for path, value in [(paths[0], receipt), (paths[1], receipt), (paths[2], plan), (paths[3], gate)]:
            path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')
        result = {'job_id': job_id, 'checkpoint': task['lao_job'], 'recovery': replacement,
                  'winner_sha256_preserved': winner_hash, 'video_id_preserved': gate.get('video_id'),
                  'provider_calls': 0, 'upload_calls': 0}
        (evidence / 'checkpoint-recovery.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
        return result
