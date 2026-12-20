"""Explicit, hash-bound CHANDAN reference review and production continuations."""
from pathlib import Path
import json
import shutil
import re

from . import origin_to_ovation as pipeline

PRODUCTION = 'reviewed_reference_to_production'
REGENERATE = 'regenerate_rejected_reference'
PREPRODUCTION = 'reviewed_reference_to_preproduction'
SAVED_PREPRODUCTION = 'validate_repaired_preproduction'
IMAGES = 'reviewed_pack_to_scene_images'
VISUAL_REPAIR = 'visual_qc_repair'


def owned_manifest(path):
    manifest = pipeline.read(path / 'mission.json')
    if (manifest.get('brand') != pipeline.BRAND or manifest.get('mission_id') != path.name
            or Path(manifest['browser']['profile_dir']).resolve() != (pipeline.ROOT / 'chrome-profile').resolve()):
        raise ValueError('Mission or dedicated browser ownership mismatch')
    calendar = manifest.get('content_calendar', {})
    if calendar.get('mission_id') != path.name or calendar.get('subject_id') != manifest.get('subject_id'):
        raise ValueError('Existing same-subject calendar reservation required')
    return manifest


def reference_file(path, manifest):
    reference = Path(manifest['character_reference']).resolve()
    if not reference.is_relative_to((path / 'production/character-bible').resolve()) or not reference.is_file():
        raise ValueError('Missing mission-scoped reference')
    return reference


def validate_reference(path):
    manifest = owned_manifest(path)
    reference = reference_file(path, manifest)
    review_path = path / 'runtime/reference-review.json'
    review = pipeline.read(review_path)
    checks = ('identity_consistent', 'age_accuracy', 'three_quarter_reference', 'anatomy',
              'clearly_cgi', 'dignified_framing', 'no_invented_markings')
    if (review.get('status') != 'passed' or review.get('reference_sha256') != pipeline.digest(reference)
            or not review.get('reviewer') or not all(review.get(k) is True for k in checks)):
        raise ValueError('Hash-bound reference editorial review has not passed')
    return manifest, reference, review_path


def validate_pack(path):
    manifest, reference, review_path = validate_reference(path)
    master = path / 'production/master-v1'
    required = [master / name for name in ('shot-plan.json', 'narration.txt', 'editorial-metadata.json', 'generate_narration.py')]
    required += [path / 'research/claim-ledger.md', path / 'research/source-register.json']
    if not all(p.is_file() and p.stat().st_size for p in required):
        raise ValueError('Production pack incomplete')
    plan = pipeline.read(master / 'shot-plan.json')
    if len(plan) < 50 or len({s['shot_id'] for s in plan}) != len(plan):
        raise ValueError('Full unique-shot long-form plan required')
    for shot in plan:
        age = shot.get('age')
        if (Path(shot['reference']).resolve() != reference or (not age and not (type(age) is int and age == 0)) or not shot.get('era')
                or not shot.get('prompt') or not shot.get('narration') or not shot.get('claim_ids')
                or not Path(shot['image']).resolve().is_relative_to(master.resolve())):
            raise ValueError('Shot missing reviewed reference, age, era, source, direction or scoped output')
    sources = pipeline.read(path / 'research/source-register.json')
    if isinstance(sources, list):
        known = {s['claim_id'] for s in sources if str(s.get('url', '')).startswith('https://')}
    elif isinstance(sources, dict) and isinstance(sources.get('sources'), dict):
        # Rich source registers key records by source ID; their claim binding remains
        # authoritative in the Markdown ledger that ARES also consumes.
        registered = sources['sources']
        if not registered or not all(str(item.get('url', '')).startswith('https://') for item in registered.values()):
            raise ValueError('Source register contains a missing or non-HTTPS source')
        ledger_text = (path / 'research/claim-ledger.md').read_text(encoding='utf-8-sig')
        known = set(re.findall(r'^\|\s*(C\d+)\s*\|.*https://', ledger_text, re.MULTILINE))
    else:
        raise ValueError('Unsupported source-register schema')
    if any(set(s['claim_ids']) - known for s in plan):
        raise ValueError('Shot refers to an unknown source claim')
    from .origin_to_ovation_story import build_contract, validate
    errors = validate(plan, build_contract(plan, pipeline.read(master / 'editorial-metadata.json'), manifest['subject']))
    if errors:
        raise ValueError('; '.join(errors))
    return required + [reference, review_path]


def enqueue_continuation(mission_id, previous_job_id, checkpoint, *, reason='', runtime=None):
    """Reserve one real floor job. Caller runs the supported one_agent_run_once runner."""
    if runtime is None:
        from . import runtime
    path = pipeline.mission_path({'brand': pipeline.BRAND, 'mission_id': mission_id})
    manifest = owned_manifest(path)
    previous = runtime.get_job(previous_job_id)
    packet = json.loads(previous['task'])
    if (previous['agent_id'] != 'chandan' or packet.get('mission_id') != mission_id
            or packet.get('brand') != pipeline.BRAND or previous['status'] not in ('completed', 'review_required', 'failed', 'blocked')):
        raise ValueError('Terminal same-mission CHANDAN lineage required')
    if checkpoint in {PRODUCTION, SAVED_PREPRODUCTION, IMAGES}:
        evidence = validate_pack(path)
        if checkpoint == SAVED_PREPRODUCTION:
            if previous['status'] != 'failed' or packet.get('checkpoint') != PREPRODUCTION:
                raise ValueError('Failed preproduction checkpoint required for saved-pack recovery')
            evidence += [path / 'production/master-v1/effects-direction.json']
    elif checkpoint == VISUAL_REPAIR:
        request = path / 'runtime/visual-repair-request.json'
        audit = pipeline.read(request)
        reference = reference_file(path, manifest)
        if audit.get('reference_sha256') != pipeline.digest(reference) or not audit.get('rejected'):
            raise ValueError('Visual repair requires the current reference and explicit rejected evidence')
        evidence = [request, reference]
        if audit.get('conditioning_reference'):
            conditioning = Path(audit['conditioning_reference']).resolve()
            if (not conditioning.is_relative_to(path.resolve()) or not conditioning.is_file()
                    or pipeline.digest(conditioning) != audit.get('conditioning_reference_sha256')):
                raise ValueError('Visual repair conditioning reference is missing or changed')
            evidence.append(conditioning)
        for item in audit['rejected']:
            original = Path(item['original']).resolve()
            if (not original.is_relative_to(path.resolve()) or not original.is_file()
                    or pipeline.digest(original) != item.get('original_sha256')
                    or not str(item.get('repair_prompt') or '').strip()):
                raise ValueError('Visual repair source is missing, changed, or outside the mission')
            evidence.append(original)
    elif checkpoint == PREPRODUCTION:
        _, reference, review_path = validate_reference(path)
        evidence = [reference, review_path, path / 'research/commission-brief.json']
        source_addendum = path / 'research/preproduction-source-addendum.json'
        if source_addendum.is_file():
            evidence.append(source_addendum)
    elif checkpoint == REGENERATE:
        if not reason.strip():
            raise ValueError('Explicit rejection reason required')
        evidence = [reference_file(path, manifest), path / 'research/commission-brief.json']
    else:
        raise ValueError('Unsupported continuation checkpoint')
    task = {'brand': pipeline.BRAND, 'mission_id': mission_id, 'stage': 'produce', 'from_agent': 'helios',
            'parent_job': packet['parent_job'], 'continuation_of': previous_job_id, 'checkpoint': checkpoint,
            'rejection_reason': reason, 'evidence': {str(p): pipeline.digest(p) for p in evidence}}
    # Existing stable checkpoint dedupe applies even to completed/failed rows; no retry chain is created.
    with runtime._connect() as db:
        rows = db.execute("SELECT id,task FROM jobs WHERE agent_id='chandan' AND status IN ('running','reserved','queued')").fetchall()
    for row in rows:
        active = json.loads(row['task'])
        if active.get('mission_id') == mission_id and active.get('brand') == pipeline.BRAND:
            if active.get('continuation_of') == previous_job_id and active.get('checkpoint') == checkpoint:
                return runtime.get_job(row['id'])
            raise ValueError('Mission already has an active CHANDAN continuation')
    return runtime.enqueue_job('chandan', json.dumps(task), mode='execute', reserved=True)


def resume_failed_scene_review(previous_job_id, *, runtime=None):
    """Resume interrupted local QC without repeating the image generation stage."""
    from datetime import datetime, timedelta, timezone
    from . import chandan_scene_review as review
    from .helios_repair_coordination import external_repair_guard
    from .helios_self_heal import _active_for_agent, _launch_fresh_code_job
    if runtime is None:
        from . import runtime
    previous = runtime.get_job(previous_job_id)
    packet = json.loads(previous['task'])
    if (previous['agent_id'] != 'chandan' or previous['status'] != 'failed'
            or packet.get('brand') != pipeline.BRAND or packet.get('checkpoint') != review.QC):
        raise ValueError('Failed CHANDAN scene review checkpoint required')
    path = pipeline.mission_path(packet)
    manifest = owned_manifest(path)
    today = datetime.now(timezone(timedelta(hours=5, minutes=30))).date().isoformat()
    if manifest.get('commissioned_date') != today:
        raise ValueError('Scene review recovery requires today’s mission')
    with external_repair_guard(runtime._connect, previous):
        if _active_for_agent(runtime._connect, 'chandan', previous_job_id):
            raise ValueError('CHANDAN already has active work')
        pipeline.verify_packet(packet, path, 'chandan')
        validate_pack(path)
        task = {**packet, 'continuation_of': previous_job_id, 'retry_of': previous_job_id}
        job = runtime.enqueue_job('chandan', json.dumps(task), mode='execute', reserved=True,
                                  dedupe_key=f'{pipeline.BRAND}:{path.name}:{review.QC}:retry:{previous_job_id}')
        if job.get('status') == 'reserved':
            _launch_fresh_code_job(job['id'])
        return job


def resume_held_scene_review(previous_job_id, *, runtime=None, independent_receipt=None):
    """Resume only local pixel QC on the original evidence after a reviewer revision."""
    from datetime import datetime, timedelta, timezone
    from . import chandan_scene_review as review
    from .helios_repair_coordination import external_repair_guard
    from .helios_self_heal import _active_for_agent, _launch_fresh_code_job
    if runtime is None:
        from . import runtime
    previous = runtime.get_job(previous_job_id)
    packet = json.loads(previous['task'])
    result = json.loads(previous.get('result') or '{}')
    if (previous['agent_id'] != 'chandan' or previous['status'] != 'blocked'
            or packet.get('brand') != pipeline.BRAND or packet.get('checkpoint') != review.QC
            or result.get('status') != 'scene_visual_review_required'
            or result.get('mission_id') != packet.get('mission_id')):
        raise ValueError('A held CHANDAN pixel review is required')
    path = pipeline.mission_path(packet)
    manifest = owned_manifest(path)
    today = datetime.now(timezone(timedelta(hours=5, minutes=30))).date().isoformat()
    if manifest.get('commissioned_date') != today:
        raise ValueError('Scene review recovery requires today’s mission')
    runtime_db = runtime._connect
    with external_repair_guard(runtime_db, previous):
        if _active_for_agent(runtime_db, 'chandan', previous_job_id):
            raise ValueError('CHANDAN already has active work')
        pipeline.verify_packet(packet, path, 'chandan')
        saved = pipeline.read(path / 'runtime/scene-visual-qa.json')
        if (saved.get('status') != 'review_required' or not saved.get('rejected')
                or saved['rejected'] != result.get('rejected')
                or (independent_receipt is None and (saved.get('review_version') not in {review.VERSION, 'scene-review-v2'}
                or saved.get('review_version') == review.PIXEL_REVIEW_VERSION))):
            raise ValueError('Saved hold must match the previous reviewer revision')
        validate_pack(path)
        archive = path / 'runtime' / ('scene-visual-qa-' + previous_job_id + '.json')
        if archive.exists() and pipeline.digest(archive) != pipeline.digest(path / 'runtime/scene-visual-qa.json'):
            raise ValueError('Archived review differs from current held evidence')
        if not archive.exists():
            shutil.copy2(path / 'runtime/scene-visual-qa.json', archive)
        task = {**packet, 'continuation_of': previous_job_id, 'retry_of': previous_job_id,
                'review_revision': review.PIXEL_REVIEW_VERSION,
                'evidence': {**packet['evidence'], str(archive): pipeline.digest(archive)}}
        revision = review.PIXEL_REVIEW_VERSION
        if independent_receipt is not None:
            receipt = Path(independent_receipt).resolve()
            if not receipt.is_relative_to((path / 'runtime').resolve()):
                raise ValueError('Independent review receipt must be mission-scoped')
            task['independent_review'] = str(receipt)
            task['evidence'][str(receipt)] = pipeline.digest(receipt)
            revision = 'independent:' + pipeline.digest(receipt)
        dedupe = f'{pipeline.BRAND}:{path.name}:{review.QC}:{revision}'
        job = runtime.enqueue_job('chandan', json.dumps(task), mode='execute', reserved=True,
                                  dedupe_key=dedupe)
        if job.get('status') == 'reserved':
            _launch_fresh_code_job(job['id'])
        return job


def resume_visual_repair(previous_job_id, revision, *, runtime=None):
    """Launch a hash-bound repair revision without replacing prior evidence."""
    from datetime import datetime, timedelta, timezone
    from .chandan_visual_repair import request_file
    from .helios_repair_coordination import external_repair_guard
    from .helios_self_heal import _active_for_agent, _launch_fresh_code_job
    if runtime is None:
        from . import runtime
    previous = runtime.get_job(previous_job_id)
    packet = json.loads(previous["task"])
    result = json.loads(previous.get("result") or "{}")
    if (previous["agent_id"] != "chandan" or previous["status"] != "blocked"
            or packet.get("checkpoint") != VISUAL_REPAIR
            or result.get("status") != "visual_review_required"):
        raise ValueError("Held visual repair lineage required")
    path = pipeline.mission_path(packet)
    manifest = owned_manifest(path)
    reference = reference_file(path, manifest)
    task = {**packet, "repair_revision": revision, "continuation_of": previous_job_id,
            "retry_of": previous_job_id}
    request = request_file(path, task)
    audit = pipeline.read(request)
    today = datetime.now(timezone(timedelta(hours=5, minutes=30))).date().isoformat()
    if (audit.get("source_job") != previous_job_id or audit.get("business_date") != today
            or audit.get("reference_sha256") != pipeline.digest(reference)):
        raise ValueError("Revised request must bind today's hold and reference")
    allowed = {item["shot_id"] for item in result["candidates"]}
    selected = [item["shot_id"] for item in audit["rejected"]]
    if not selected or len(set(selected)) != len(selected) or not set(selected) <= allowed:
        raise ValueError("Revised repair must target only held candidates")
    evidence = {str(request): pipeline.digest(request), str(reference): pipeline.digest(reference)}
    older_request = request_file(path, packet)
    older_audit = pipeline.read(older_request)
    inputs = {item["shot_id"]: item for item in older_audit["rejected"]}
    for item in audit["rejected"]:
        original = inputs[item["shot_id"]]
        source = Path(item["original"]).resolve()
        conditioning = Path(item["conditioning_reference"]).resolve()
        if (str(source) != str(Path(original["original"]).resolve())
                or pipeline.digest(source) != original["original_sha256"]
                or item["original_sha256"] != original["original_sha256"]
                or not item["repair_prompt"].strip()
                or not conditioning.is_relative_to(path.resolve())
                or pipeline.digest(conditioning) != item["conditioning_reference_sha256"]):
            raise ValueError("Revised frame inputs are missing, changed, or unscoped")
        evidence[str(source)] = item["original_sha256"]
        evidence[str(conditioning)] = item["conditioning_reference_sha256"]
    task["evidence"] = evidence
    task.pop("shot_ids", None)
    pipeline.verify_packet(task, path, "chandan")
    with external_repair_guard(runtime._connect, previous):
        if _active_for_agent(runtime._connect, "chandan", previous_job_id):
            raise ValueError("CHANDAN already has active work")
        dedupe = f"{pipeline.BRAND}:{path.name}:{VISUAL_REPAIR}:{revision}"
        job = runtime.enqueue_job("chandan", json.dumps(task), mode="execute", reserved=True,
                                  dedupe_key=dedupe)
        if job.get("status") == "reserved":
            _launch_fresh_code_job(job["id"])
        return job


def run_checkpoint(path, job, payload):
    """Called inside the governed worker, before any image batch or phase advancement."""
    manifest = owned_manifest(path)
    manifest.update(upload_authorized=False, public_publish_authorized=False,
                    upload_policy='package_only_until_later_explicit_user_instruction', fresh_code_required=True)
    if payload['checkpoint'] == IMAGES:
        validate_pack(path)
        master = path / 'production/master-v1'
        plan = pipeline.read(master / 'shot-plan.json')
        from .origin_to_ovation_story import write_contract
        contract = write_contract(master, plan, pipeline.read(master / 'editorial-metadata.json'),
                                  manifest['subject'], pipeline.write)
        if contract['validation']['status'] != 'passed':
            raise ValueError('; '.join(contract['validation']['errors']))
        result = pipeline.image_batch_provider(path, plan, reference_already_attached=False)
        receipt = {'status': 'scene_images_ready_for_editorial_review',
                   'continuation_of': payload['continuation_of'], 'provider': result,
                   'evidence': {s['image']: pipeline.digest(Path(s['image'])) for s in plan},
                   'editorial_review': 'pending', 'upload_authorized': False}
        pipeline.write(path / 'runtime/scene-images-result.json', receipt)
        return receipt
    if payload['checkpoint'] == SAVED_PREPRODUCTION:
        files = validate_pack(path)
        plan = pipeline.read(path / 'production/master-v1/shot-plan.json')
        return {'status': 'production_pack_ready_for_editorial_review', 'shots': len(plan),
                'shot_plan': str(path / 'production/master-v1/shot-plan.json'),
                'continuation_of': payload['continuation_of'], 'reused_saved_pack': True,
                'evidence': {str(p): pipeline.digest(p) for p in files},
                'upload_authorized': False}
    if payload['checkpoint'] == PREPRODUCTION:
        validate_reference(path)
        source_addendum = path / 'research/preproduction-source-addendum.json'
        if source_addendum.is_file() and payload['evidence'].get(str(source_addendum)) != pipeline.digest(source_addendum):
            raise ValueError('Preproduction source addendum must be bound to the continuation')
        from .chandan_preproduction import generate
        result = generate(path)
        validate_pack(path)
        return {**result, 'status': 'production_pack_ready_for_editorial_review',
                'upload_authorized': False}
    if payload['checkpoint'] == PRODUCTION:
        validate_pack(path)
        manifest['production_phase'] = 'reference_then_produce'
        manifest['reference_review_required'] = True
        pipeline.write(path / 'mission.json', manifest)
        return None
    reference = reference_file(path, manifest)
    sha = pipeline.digest(reference)
    archive = reference.parent / 'rejected' / (reference.stem + '-' + sha[:12] + reference.suffix)
    archive.parent.mkdir(exist_ok=True)
    if not archive.exists():
        shutil.copy2(reference, archive)
    correction = 'reference-correction-' + sha[:12]
    target = reference.parent / (correction + '.png')
    manifest.update(production_phase='reference_first', reference_review_required=True)
    pipeline.write(path / 'mission.json', manifest)
    pipeline.write(path / 'runtime/reference-review.json', {'status': 'rejected', 'reference_sha256': sha,
                   'reason': payload['rejection_reason'], 'preserved_reference': str(archive), 'job_id': job['id']})
    if manifest['subject_id'] in {'roger-federer', 'andre-agassi'}:
        # The original prompt generated an unrelated identity. Do not condition
        # the replacement on that image or its conversation.
        from .chandan_reference import run_reference
        return {**run_reference(path, job, replacement=target, rejection_reason=payload['rejection_reason']),
                'rejected_reference': str(archive),
                'continuation_of': payload['continuation_of']}
    from .chandan_reference import reference_prompt
    prompt = reference_prompt(manifest, pipeline.read(path / 'research/commission-brief.json'))
    prompt += (' Correct the attached rejected sheet: ' + payload['rejection_reason'] +
               ' Remove all invented bib numbers, jersey numbers, sponsor marks and lettering. '
               'Leave competition bibs blank unless explicitly sourced in this brief. Preserve recognisable, age-locked identity across front, three-quarter and side-profile views.')
    from . import stages
    stages.set_stage('chandan', stages.EXECUTING, manifest['subject'] + ': correcting rejected reference')
    pipeline.image_provider(path, {'shot_id': correction, 'image': str(target), 'reference': str(archive), 'prompt': prompt})
    manifest['character_reference'] = str(target)
    pipeline.write(path / 'mission.json', manifest)
    receipt = {'status': 'reference_ready_for_editorial_review', 'reference': str(target),
               'sha256': pipeline.digest(target), 'rejected_reference': str(archive), 'job_id': job['id'], 'upload_authorized': False}
    pipeline.write(path / 'runtime/reference-result.json', receipt)
    return receipt
