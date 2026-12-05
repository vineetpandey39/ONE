"""Local, no-provider recovery of saved LYRA checkpoints."""
import hashlib
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile

from . import runtime, helios_repair_coordination as coordination
from . import ares_thumbnail, thumbnail_compose, youtube_thumbnail_ab


def _hash(path):
    with Path(path).open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def revised_sonia_tags(package, record, reviewed_tags):
    """Apply an editorially reviewed tag set and rerun the original acceptance checks."""
    from . import youtube_publish, youtube_seo

    if youtube_seo._valid_tags(reviewed_tags, max_tag_chars=36) != reviewed_tags:
        raise ValueError("Reviewed tags must already be clean, unique and fit the YouTube budget")
    revised = {**package, "tags": reviewed_tags}
    revised["description_audit"] = youtube_seo.description_audit(
        package["description"], package["primary_query"], reviewed_tags)
    revised["seo_strategy_audit"] = youtube_seo.seo_strategy_audit(
        {**record, "brand": package["brand"]}, package["recommended_title"],
        {**package, "intro": [package["description"].split("\n", 1)[0]]},
        reviewed_tags, package["thumbnail"]["text"])
    if blockers := youtube_publish.media_metadata_blockers(revised):
        raise ValueError("Revised metadata failed acceptance: " + " | ".join(blockers))
    return revised


def resume_saved_seo_tags(job_id, *, package_sha256, reviewed_tags, evidence_dir):
    """Repair the exact same-day Sonia metadata checkpoint without replaying its handoff."""
    previous = runtime.get_job(job_id)
    ist = timezone(timedelta(hours=5, minutes=30))
    if (not previous or previous["agent_id"] != "lyra"
            or previous["status"] not in {"completed", "failed"}
            or datetime.fromisoformat(previous["created_at"]).astimezone(ist).date()
            != datetime.now(ist).date()):
        raise ValueError("Inactive same-day LYRA checkpoint required")
    task = json.loads(previous["task"])
    if task.get("brand") != "sonia_travel_vlogs" or task.get("stage") != "seo":
        raise ValueError("Unsupported LYRA checkpoint")
    asset_root = runtime._YATRA_ASSET_ROOT.resolve()
    root = (asset_root / task["asset_folder"]).resolve()
    if root.parent != asset_root or not task.get("lao_job"):
        raise ValueError("Invalid LYRA mission root")
    package_path = root / "seo/youtube-seo-package.json"
    master = root / "edit/master.mp4"
    thumb = root / "thumbnail/final.png"
    approval = task.get("private_review_authorization") or {}
    evidence = Path(evidence_dir)
    with coordination.external_repair_guard(runtime._connect, previous):
        with runtime._connect() as db:
            active = db.execute(
                "SELECT id FROM jobs WHERE status IN ('running','queued','reserved') "
                "AND (agent_id IN ('lyra','echo') OR instr(task, ?) > 0)",
                (task["asset_folder"],)).fetchone()
        if active:
            raise coordination.RepairDeferred("Shared packaging is active: " + active["id"])
        saved = package_path.read_bytes()
        if hashlib.sha256(saved).hexdigest() != package_sha256:
            raise ValueError("SEO checkpoint changed")
        package = json.loads(saved)
        receipt = json.loads((thumb.parent / "thumbnail-receipt.json").read_bytes())
        if (package.get("brand") != task["brand"]
                or Path(package["master"]).resolve() != master.resolve()
                or task.get("master_sha256") != approval.get("master_sha256")
                or _hash(master) != approval.get("master_sha256")
                or receipt.get("source") != "editorial_approval" or receipt.get("ok") is not True
                or Path(receipt["path"]).resolve() != thumb.resolve()
                or receipt.get("sha256") != approval.get("selected_thumbnail_sha256")
                or _hash(thumb) != receipt.get("sha256")):
            raise ValueError("Checkpoint master or editorial thumbnail binding failed")
        record = json.loads((root / "production-plan.json").read_bytes())[0]
        revised = revised_sonia_tags(package, record, reviewed_tags)
        updated = json.dumps(revised, ensure_ascii=False, indent=2).encode("utf-8")
        revised_sha256 = hashlib.sha256(updated).hexdigest()
        if revised_sha256 == package_sha256:
            raise ValueError("SEO revision did not change the checkpoint")
        evidence.mkdir(parents=True, exist_ok=True)
        with (evidence / "youtube-seo-package.json.before").open("xb") as handle:
            handle.write(saved)
        with NamedTemporaryFile(dir=package_path.parent, delete=False) as handle:
            temporary = Path(handle.name)
        try:
            temporary.write_bytes(updated)
            temporary.replace(package_path)
        finally:
            temporary.unlink(missing_ok=True)
        return {"job_id": job_id, "checkpoint": task["lao_job"], "package": str(package_path),
                "replaces_sha256": package_sha256, "sha256": revised_sha256,
                "master_sha256": task["master_sha256"], "thumbnail_sha256": receipt["sha256"]}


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
