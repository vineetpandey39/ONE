"""Footage-first PLANEXIUM editor using existing acquisition and audio services."""
from __future__ import annotations
import hashlib
import json
import math
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import quote_plus

# Raw shot bytes from this editor revision remain valid: the successor only
# changed post-render QC classification and source-kind accounting.
COMPATIBLE_CINEMATIC_EDITORS = {
    '7dbf9a6eab5834248cfd846126f7d180f34af1f70a77fc134f7206fa5f224001',
    # Same source revision as stored in the Windows checkout with CRLF bytes.
    '8229278ddfb48147ae3a18bf47a81db69ab0cabfb3d15462f5f5eae4dd7e0888',
}


def check_space_safe_black(master, report):
    """Reject blank spans without treating intentionally dark space as blank."""
    from PIL import Image, ImageStat
    import io

    stderr = subprocess.run([
        'ffmpeg', '-hide_banner', '-i', str(master), '-vf',
        'blackdetect=d=2:pic_th=0.98', '-an', '-f', 'null', '-'
    ], capture_output=True, text=True, check=False, timeout=7200).stderr
    hits = [(float(a), float(b)) for a, b in
            re.findall(r'black_start:(\d+\.?\d*) black_end:(\d+\.?\d*)', stderr)]
    blank = []
    for start, end in hits:
        visible = False
        for at in (start + 0.25, (start + end) / 2, max(start + 0.25, end - 0.25)):
            frame = subprocess.run([
                'ffmpeg', '-hide_banner', '-loglevel', 'error', '-ss', str(at),
                '-i', str(master), '-frames:v', '1', '-vf', 'scale=160:90',
                '-f', 'image2pipe', '-vcodec', 'png', '-'
            ], capture_output=True, check=True, timeout=90).stdout
            image = Image.open(io.BytesIO(frame)).convert('L')
            stat = ImageStat.Stat(image)
            # Stars, a dim planet or an orbit line create real structure;
            # a failed render/capture remains essentially uniform black.
            if stat.stddev[0] >= 3.0 or image.getextrema()[1] >= 24:
                visible = True
                break
        if not visible:
            blank.append((start, end))
    if not blank:
        detail = ('none longer than 2s' if not hits else
                  f'{len(hits)} dark-space candidate(s) contained visible image structure')
        report.add('PASS', 'black frames', detail)
    else:
        worst = max((end - start, start) for start, end in blank)
        report.add('FAIL', 'black frames',
                   f'{len(blank)} confirmed blank run(s); longest {worst[0]:.1f}s at {worst[1]:.0f}s')


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def source_input_args(path, offset):
    """Choose FFmpeg input looping from file bytes, not a misleading suffix."""
    path = Path(path)
    if path.suffix.casefold() not in {'.jpg', '.jpeg', '.png'}:
        return ['-ss', f'{offset:.3f}']
    with path.open('rb') as handle:
        magic = handle.read(6)
    # Article CDNs sometimes serve an animated GIF at a cached .jpg URL.
    # image2's ``-loop 1`` can crash on that stream; loop the demuxed GIF
    # instead and let the existing fps/frame-budget filters normalize it.
    if magic in {b'GIF87a', b'GIF89a'}:
        return ['-stream_loop', '-1']
    return ['-loop', '1']


def source_credit(shot):
    """On-screen attribution only for government-sourced media; provenance stays internal."""
    from urllib.parse import urlparse
    asset=shot['asset']
    if shot['kind'] in {'envato','schematic'}:return ''
    urls=[asset.get(k,'') for k in ['source_url','download_url','video_url']]
    government=any((urlparse(url).hostname or '').endswith(('.gov','.gov.in')) for url in urls)
    nasa='nasa' in str(asset.get('provider','')).casefold() or 'nasa' in str(asset.get('credit','')).casefold() or bool(asset.get('nasa_id'))
    if not (government or nasa):return ''
    credit=str(asset.get('credit') or 'NASA')
    for suffix in [' / archival context',' / context',' archive imagery',' archive / context']:
        credit=credit.replace(suffix,'')
    if nasa and 'nasa' not in credit.casefold():credit='NASA / '+credit
    return credit[:120]


def progress(root, phase, **fields):
    path = root/'edit/render-progress.json'
    path.write_text(json.dumps({'status':phase, **fields}), encoding='utf-8')


def usable_start(asset):
    """Skip a measured black leader, preserving the licensed original bytes."""
    window=min(8.0,float(asset['seconds'])*0.5)
    result=subprocess.run(['ffmpeg','-hide_banner','-i',asset['path'],'-t',str(window),
        '-vf','blackdetect=d=1:pix_th=0.1','-an','-f','null','-'],capture_output=True,text=True,
        encoding='utf-8',errors='replace',check=True,timeout=90)
    if not isinstance(result.stderr, str):
        raise RuntimeError('ffmpeg black-leader scan returned no decodable stderr')
    match=re.search(r'black_start:0(?:\.0+)?\s+black_end:([0-9.]+)',result.stderr)
    end=float(match[1]) if match else 0
    return end+0.15 if 0<end<window-0.1 else 0.0


def media_manifest(shots, music):
    manifest={'mode':'footage_first','scenes':{},'music':music}
    for shot in shots:
        row=manifest['scenes'].setdefault(str(shot['scene']),{'kind':'footage_first','assets':[],'shots':[]})
        if not any(a['sha256']==shot['asset']['sha256'] for a in row['assets']):row['assets'].append(shot['asset'])
        row['shots'].append({k:shot[k] for k in ['shot','frames','kind','offset']})
    return manifest


def reuse_music(library, destination):
    """Reuse an explicitly configured, hash-verified production asset."""
    for item in library:
        source=Path(item['path'])
        if item.get('provider')!='Envato' or source.suffix.lower() not in {'.wav','.mp3','.m4a'}:
            raise ValueError('Invalid shared instrumental music entry')
        # Shared-library entries are an optimization over the normal provider
        # workflow.  Storage retention may remove an older mission asset; in
        # that case try the next entry (or acquire a fresh licensed track).
        if not source.is_file():
            continue
        if sha(source)!=item['sha256']:
            raise ValueError('Shared instrumental music integrity mismatch')
        target=Path(destination)/('shared-'+item['sha256'][:12]+source.suffix.lower())
        if not target.exists():shutil.copy2(source,target)
        if sha(target)!=item['sha256']:raise ValueError('Copied shared music changed')
        (Path(destination)/'reuse-receipt.json').write_text(json.dumps({
            'provider':'Envato','source_mission':item['source_mission'],
            'sha256':item['sha256'],'path':str(target),
            'license_review_required_for_current_video':True},indent=2),encoding='utf-8')
        return target
    return None


def repair_envato_account_chooser(steps):
    """Do not trust FedCM trigger success as proof that the web chooser closed.

    Chrome can accept the Continue-with-Google trigger while leaving Google's
    normal account chooser open.  The shared workflow used to skip its DOM
    account click in that state and then wait a minute for Envato selectors
    that could never appear.  A short optional expected-account click is safe
    both ways: it selects the already-vault-bound account when the chooser is
    visible and is a no-op after a genuine FedCM redirect.
    """
    repaired = False
    for step in steps:
        args = step.get('args', {}) if isinstance(step, dict) else {}
        if step.get('action') == 'click_first' and args.get('as') == 'envato_expected_account_selected':
            # This is the same condition that resolves envato_credential.
            # It therefore runs after a failed auth probe (including false
            # FedCM success) but never expands an empty username in an already
            # authenticated session.
            step['when'] = '{{not_envato_music_session_after_reload}}'
            args['timeout_ms'] = 15000
            step['optional'] = True
            repaired = True
    if not repaired:
        raise ValueError('Envato workflow lacks the expected-account chooser fallback')
    return steps


def preserve_envato_download_modal(steps):
    """Remove the pre-download Escape that closes Envato's item modal.

    Playwright's download action targets the page DOM and is not obstructed by
    Chrome's toolbar download bubble.  Escape, however, reaches the webpage
    and closes the asset-detail modal, removing the button that was just
    validated.  Keep all popup cleanup after a completed download instead.
    """
    for index, step in enumerate(steps):
        if (step.get('action') == 'press' and step.get('args', {}).get('key') == 'Escape'
                and any(row.get('action') == 'download_file' for row in steps[index + 1:index + 2])):
            return steps[:index] + steps[index + 1:]
    return steps


def dismiss_music_search_overlay(steps):
    """Dismiss stale panels before selection, never before download."""
    result = []
    for step in steps:
        if step.get('args', {}).get('as') == 'selected_music_asset':
            result.append({'action': 'press', 'args': {'key': 'Escape'}})
        result.append(step)
    return result


def music_overlay_failure(receipt):
    if not receipt.is_file():
        return False
    saved = json.loads(receipt.read_text(encoding='utf-8'))
    error = saved.get('provider_error', '')
    return (saved.get('terminal_status') == 'Failed'
            and 'waiting for locator(":nth-match(a[data-cy=' in error
            and 'item-detail-link' in error
            and 'floating-ui-portal' in error
            and 'intercepts pointer events' in error)


def music_preflight_navigation_failure(draft, receipt):
    """Authorize one retry only with live provider proof of a step-one failure."""
    if not receipt.is_file():
        return False
    saved = json.loads(receipt.read_text(encoding='utf-8'))
    error = str(saved.get('provider_error') or '')
    navigation_destroyed = error == (
        'Locator.count: Execution context was destroyed, most likely because of a navigation')
    browser_closed_during_envato_preflight = error.startswith(
        'Page.goto: Target page, context or browser has been closed\nCall log:\n'
        'navigating to "https://account.envato.com/sign_in?to=envatoapp"')
    if (saved.get('terminal_status') != 'Failed'
            or not (navigation_destroyed or browser_closed_during_envato_preflight)):
        return False
    probe = draft.tool.execute(action='status', job_id=saved['job_id'], process_name='', include_logs=True)
    if not probe.success:
        return False
    payload = probe.metadata or json.loads(probe.content)
    job = payload.get('job') or {}
    messages = [row.get('message', '') for row in payload.get('logs', [])]
    return (job.get('id') == saved['job_id'] and job.get('status') == 'Failed'
            and job.get('error_message') == error and not job.get('output_result')
            and any(message.startswith('Step 1: open_browser ') for message in messages)
            and 'Step 1 failed: ' + error in messages
            and not any(re.match(r'Step ([2-9]|[1-9][0-9]+):', message) for message in messages))


def download_music(draft, steps, query, context, *, failure_limit=10):
    """Advance only past confirmed pre-download failures, preserving receipts."""
    limit=max(1,int(failure_limit))
    new_failures=0
    candidate=1
    while True:
        # v2 adds the durable Envato authentication gate (left Sign in,
        # expected Google/FedCM account, then authenticated-session proof).
        # Keep v1 receipts immutable: LAO correctly refuses to attach a
        # materially changed workflow to an older request checkpoint.
        # v5 scopes the expected-account click to the signed-out path, so an
        # already authenticated session never expands an empty credential.
        # It also removes the pre-download Escape that closed Envato's item
        # modal after the Download button had already passed validation.  Both
        # v2 and v3 failed before a paid download began.
        receipt=context.artifact('receipts/music-v5.json' if candidate==1
            else f'receipts/music-v5-candidate-{candidate}.json')
        resumed=receipt.is_file()
        inputs={'envatoQuery':query,'envatoQueryUrl':quote_plus(query),
            'assetFolder':context.mission_id,'resultIndex':str(candidate),'enablePaidDownload':True}
        # One persistent retry only for proven failure before asset selection.
        # In-flight and ambiguous download receipts must never be replaced.
        selected_steps = steps
        if music_preflight_navigation_failure(draft, receipt):
            receipt = receipt.with_name(receipt.stem + '-preflight-navigation-recovery.json')
            # The failure happened before selection/download. Give the browser
            # redirect time to settle; retain one stable recovery checkpoint.
            if not receipt.exists():
                time.sleep(10)
        if music_overlay_failure(receipt):
            receipt = receipt.with_name(receipt.stem + '-overlay-recovery.json')
            selected_steps = dismiss_music_search_overlay(steps)
        try:
            return draft.run('planexium-envato-music',selected_steps,inputs,receipt,timeout=10800)
        except RuntimeError:
            if selected_steps is steps and music_overlay_failure(receipt):
                continue
            if not draft.subject_rejected(receipt):
                raise
            if not resumed:
                new_failures+=1
                if new_failures==limit:
                    raise
            candidate+=1


def bind_illustrative_stock_requests(plan, science):
    """Bind visible subjects only when every consuming scene explicitly allows the illustration."""
    rules = {
        ('astronomer', 'astronomer computer laboratory'): (
            ('approaching the stellar field', 'stellar characterization'),
            {'query': 'computer scientist laboratory',
             'subject': 'scientist',
             'semantic_fallback_query': 'monitor scientist laboratory',
             'revise_primary_receipts': True,
             'contextual_label': 'Illustrative scientist at a research workstation'}),
        ('simulation', 'engineering simulation workstation'): (
            ('dart established the possibility of deflection', 'hera mission was launched'),
            {'query': 'computer 3D model engineering workstation',
             'subject': 'model',
             'semantic_fallback_query': 'monitor 3D model technical design',
             'revise_primary_receipts': True,
             'contextual_label': 'Illustrative 3D model at an engineering workstation'}),
        ('antenna', 'spacecraft antenna deployment'): (
            ("esa's hera mission approached the asteroid pair", 'obtain images'),
            {'query': 'satellite antenna deep space animation',
             'revise_primary_receipts': True,
             'contextual_label': 'Satellite antenna illustration'}),
        ('soyuz', 'soyuz capsule parachute descent'): (
            ('illustrative reconstructions, not recordings of the actual returns',),
            {'query': 'parachute spacecraft capsule descent', 'subject': 'capsule',
             'contextual_label': 'Illustrative capsule descent - not actual Soyuz footage'}),
        ('maintenance', 'spacecraft maintenance equipment technician'): (
            ('technicians inspecting complex machinery', 'not verified scenes from expedition 74'),
            {'query': 'technician machinery inspection', 'subject': 'machinery',
             'contextual_label': 'Illustrative inspection - not Expedition 74 footage'}),
        ('pleiades', 'pleiades star cluster animation'): (
            ('with the moon occupying the foreground', 'distant cluster forming the background'),
            {'semantic_fallback_query': 'star cluster deep space animation',
             'semantic_fallback_subject': 'cluster',
             'contextual_label': 'Viewing geometry illustration'}),
        ('occultation', 'moon star occultation animation'): (
            ('in an illustrative sequence', 'the disk eventually overlaps that position',
             'interrupting the observer'),
            {'semantic_fallback_query': 'Moon and Star Passing in Space Motion Graphic',
             'semantic_fallback_subject': 'transits behind',
             'semantic_fallback_item': 'moon-planet-animation-background-2834-X4HS5MS',
             'semantic_fallback_catalog_uuid': '19fa59eb-3bec-4ad4-b48f-96a93ae8a9f0',
             'contextual_label': 'Lunar occultation illustration'}),
        ('scanning', 'satellite earth scanning animation'): (
            ('during slow scans, the instrument recorded overlapping images',
             'separate rectangular views gradually covering a planetary disk'),
            {'query': 'Earth scan satellite',
             'subject': 'scan',
             # No pinned item: app.envato.com result links are UUIDs, so an Elements item code never matches.
             'semantic_fallback_query': 'satellite data scan earth',
             'isolate_revised_acquisition': True,
             'contextual_label': 'Planetary scan illustration - simulated imagery'}),
    }
    requests = [dict(row) for row in plan['stock_requests']]
    for index, request in enumerate(requests):
        rule = rules.get((request.get('subject', '').casefold(), request.get('query', '').casefold()))
        if not rule:
            continue
        phrases, brief = rule
        consumers = [int(number) - 1 for number, indices in plan.get('scene_assets', {}).items()
                     if index in indices]
        scenes = science.get('scenes', [])
        if not consumers or not all(0 <= n < len(scenes)
                and scenes[n].get('illustrative') is True
                and all(phrase in scenes[n].get('narration', '').casefold() for phrase in phrases)
                for n in consumers):
            continue
        if request.get('query', '').casefold() == 'engineering simulation workstation' and not all(
                'researchers examining abstract three-dimensional models'
                in scenes[n].get('media_query', '').casefold() for n in consumers):
            continue
        if request.get('query', '').casefold() == 'spacecraft antenna deployment':
            if not all('conceptual imaging instrument movement'
                       in scenes[n].get('media_query', '').casefold() for n in consumers):
                continue
            request['blocked_keywords'] = [
                *request.get('blocked_keywords', []), 'earth', 'ground', 'observatory',
                'coastal city', 'research station',
            ]
        request.update(brief)
    return {**plan, 'stock_requests': requests}


def acquire(root, tools):
    import yaml
    from openjarvis.one_agents.planexium import load_config
    from openjarvis.one_agents import runtime
    from openjarvis.one_agents.youtube_channels import PLANEXIUM, ProductionContext
    from openjarvis.one_agents.planexium_adapters import LaoDraft, EnvatoAdapter, envato_lease, provider_browser
    from openjarvis.tools.lao_orchestrator import LaoOrchestratorTool
    config=load_config();lao=Path(config['lao_root'])
    plan=json.loads((root/'cinematic-plan.json').read_text(encoding='utf-8'))
    plan=bind_illustrative_stock_requests(plan, json.loads((root/'science-plan.json').read_text(encoding='utf-8')))
    ctx=ProductionContext(PLANEXIUM,root/'cinematic-assets',plan['revision'])
    ctx.root.mkdir(parents=True,exist_ok=True)
    draft=LaoDraft(LaoOrchestratorTool(),config.get('lao_folder_id') or runtime._PEITHO_LAO_FOLDER_ID,
        tuple(Path(p) for p in config.get('artifact_roots',[])) or runtime._YATRA_ROBOT_ARTIFACTS)
    draft.on_wait=lambda detail:progress(root,'waiting_for_provider',detail=detail)
    draft.on_progress=lambda detail:progress(root,'acquiring_footage_and_music',detail=detail)
    queue=Path('E:/ONE-Suite/data/agent_queue.db');lock=Path(config['provider_lock'])
    # Reuse the installed music workflow, with this channel's profile and paths.
    music=ctx.artifact('music');music.mkdir(exist_ok=True)
    picker=runtime._yatra_pick_music_track
    track=picker(music)
    if track is None:
        track=reuse_music(config.get('music_library',[]),music)
    if track is None:
        workflow=yaml.safe_load((lao/'yatra-music/workflow.yaml').read_text(encoding='utf-8'))
        steps=preserve_envato_download_modal(
            repair_envato_account_chooser(workflow['steps']))
        for step in steps:
            if step['action']=='open_browser':step['args'].update(provider_browser(ctx,'envato',profile_root=Path(config['browser_root'])))
            if step['action']=='download_file':step['args']['dest_dir']=str(music)
        query=plan['music_query']
        with envato_lease(lock,queue,ctx.mission_id,wait_seconds=3600,on_wait=draft.on_wait):
            download_music(draft,steps,query,ctx,
                failure_limit=config.get('stock_policy',{}).get('envato_failure_threshold',10))
        runtime._yatra_unpack_music(music)
        track=picker(music)
        if track is None:raise RuntimeError('Music provider finished without a usable instrumental track')
    adapter=EnvatoAdapter(draft,lao/'yatra-acquisition/workflow.yaml',ctx,queue,lock,
        wait_seconds=3600,profile_root=Path(config['browser_root']),
        failure_limit=config.get('stock_policy',{}).get('envato_failure_threshold',10))
    cached=[adapter.accepted(i,request) for i,request in enumerate(plan['stock_requests'],1)]
    if all(cached):
        stock=[row[0] for row in cached]
        if len({row['sha256'] for row in stock})!=len(stock):raise ValueError('Duplicate cached editorial footage')
    else:
        stock=adapter(brand='planexium',mission_id=ctx.mission_id,output_root=ctx.root,requests=plan['stock_requests'])['assets']
    from openjarvis.one_agents.planexium_motion_coverage import supplement
    voice = json.loads((root/'narration/narration.segments.json').read_text(encoding='utf-8'))
    original_count = len(plan['stock_requests'])
    inspected = {}
    while True:
        for number, asset in enumerate(stock, 1):
            identity = asset['sha256']
            if identity not in inspected:
                progress(root, 'inspecting_downloaded_footage', detail=f'Checking clip {number}/{len(stock)} for black leaders')
                inspected[identity] = usable_start(asset)
            asset['usable_in'] = inspected[identity]
        extra = supplement(plan, voice, stock, original_count=original_count)
        if extra is None:
            break
        plan = extra
        (root/'edit/cinematic-coverage-plan.json').write_text(json.dumps({
            'canonical_plan_sha256': sha(root/'cinematic-plan.json'),
            'narration_sha256': sha(root/'narration/narration.segments.json'),
            'plan': plan}, indent=2), encoding='utf-8')
        progress(root, 'acquiring_coverage_footage',
                 detail=f'Acquiring additional distinct licensed clip {len(plan["stock_requests"])-original_count}/4 for measured narration coverage')
        stock = adapter(brand='planexium', mission_id=ctx.mission_id, output_root=ctx.root,
                        requests=plan['stock_requests'])['assets']
    (root/'edit/cinematic-coverage-plan.json').write_text(json.dumps({
        'canonical_plan_sha256': sha(root/'cinematic-plan.json'),
        'narration_sha256': sha(root/'narration/narration.segments.json'),
        'plan': plan}, indent=2), encoding='utf-8')
    from openjarvis.one_agents.planexium_context import bind_pipeline_context
    bind_pipeline_context(root, plan, stock)
    result={'stock':stock,'music':{'path':str(track),'sha256':sha(track),'provider':'Envato'},'revision':plan['revision']}
    if (music/'reuse-receipt.json').exists():
        result['music']['reuse']=json.loads((music/'reuse-receipt.json').read_text(encoding='utf-8'))
    (root/'edit/cinematic-assets.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    return result


def shot_plan(science, voice, stock, original, *, mapping=None, primary_offsets=None):
    """Keep real evidence separate from illustrative stock; no text-card filler."""
    sequence=[]
    source_scenes=primary_offsets if primary_offsets is not None else {1:18,3:0,6:6,8:11,11:17,14:22,16:25}
    frames_before=0
    # Different contextual assets within every chapter, instead of a 60s card.
    preferred={1:[3,2,0],2:[3,0],3:[2,3,7],4:[3,2,6],5:[2,1,0,7],6:[2,1,6],7:[0,6,2],
        8:[3,2,0],9:[4,0],10:[3,4,0],11:[3,6,2],12:[3,2,6],13:[4,0],14:[3,2,1],15:[2,0,1],16:[2,0,5]}
    if mapping:preferred={int(k):v for k,v in mapping.items()}
    for number,(scene,segment) in enumerate(zip(science['scenes'],voice['segments'],strict=True),1):
        remaining=round(segment['seconds']*30);index=0
        while remaining:
            frames=min(remaining,[120,150,105,165,135][index%5]);remaining-=frames
            evidence=number in source_scenes and index%4==0
            choices=preferred.get(number,list(range(len(stock))))
            asset=original if evidence else stock[choices[index%len(choices)]%len(stock)]
            # At most one short chapter punctuation per four scenes.
            kind='primary' if evidence else 'envato'
            sequence.append({'scene':number,'shot':index+1,'frames':frames,'start_frame':frames_before,
                'kind':kind,'asset':asset,'offset':source_scenes.get(number,0) if evidence else index*3.7,
                'callout':scene['title'] if index==1 else '',
                'diagram':False})
            frames_before+=frames;index+=1
    return sequence


def editorial_frame_limit(kind, asset, scene):
    """Return the bounded beat length for one verified editorial asset."""
    if kind == 'archive':
        from openjarvis.one_agents.planexium_editorial import archive_hold_seconds
        return round(archive_hold_seconds(scene) * 30)
    proof = asset.get('context_label_proof') or {}
    bound_label = (
        bool(asset.get('contextual_label'))
        and proof.get('policy') == 'authored-illustration-v1'
        and proof.get('label') == asset.get('contextual_label')
        and proof.get('asset_sha256') == asset.get('sha256')
    )
    # Labelled, hash-bound motion may absorb a short-clip deficit for at most
    # 32 seconds. Ordinary licensed clips retain the twenty-second ceiling.
    return 960 if bound_label else 600


CINEMATIC_SCENE_SYNC_TOLERANCE = 0.04


def fit_all_motion_frames(templates, assets, scene, narration_seconds):
    """Fit the measured narration using only available source frames."""
    budget = round(narration_seconds * 30)
    planned = [round(template['seconds'] * 30) for template in templates]
    if not planned or abs(budget - sum(planned)) > 15:
        raise ValueError('All-motion shot plan cannot fit measured narration')
    limits = []
    for template, asset in zip(templates, assets, strict=True):
        limit = editorial_frame_limit(template['kind'], asset, scene)
        if Path(asset['path']).suffix.lower() not in {'.jpg', '.jpeg', '.png'}:
            available = float(asset['seconds']) - float(asset.get('usable_in', 0)) - float(template.get('offset', 0))
            limit = min(limit, math.floor(available * 30 + 1e-9))
        limits.append(limit)
    frames = [min(count, limit) for count, limit in zip(planned, limits)]
    if min(frames) <= 0:
        raise ValueError('All-motion shot plan has an empty source range')
    remaining = budget - sum(frames)
    for index in reversed(range(len(frames))):
        adjustment = max(1 - frames[index], min(remaining, limits[index] - frames[index]))
        frames[index] += adjustment
        remaining -= adjustment
    # If the nearest frame is unavailable, the preceding frame can still
    # satisfy the same per-scene sync check used on the master.
    if remaining and (
        remaining != 1
        or abs(sum(frames) / 30 - narration_seconds) >= CINEMATIC_SCENE_SYNC_TOLERANCE
    ):
        raise ValueError('All-motion shot plan lacks enough distinct source frames for narration')
    return frames


def validate_unique_timeline(shots):
    """Reject replayed frames and stock cycling before any encoding occurs."""
    from openjarvis.one_agents.space_research import source_identity
    used = {}
    for shot in shots:
        asset = shot['asset']
        identity = (source_identity(asset) if asset.get('sha256') or asset.get('download_url')
                    or asset.get('source_url') else ('path', str(Path(asset['path']).resolve())))
        start = float(asset.get('usable_in', 0)) + float(shot['offset'])
        end = start + shot['frames'] / 30
        image = Path(asset['path']).suffix.lower() in {'.jpg', '.jpeg', '.png'}
        previous = used.setdefault(identity, [])
        if previous and (image or shot['kind'] != 'primary'):
            raise ValueError('Repeated illustrative asset: shorten the script or supply distinct relevant visuals')
        if not image and (start < 0 or end > float(asset['seconds']) + 0.001):
            raise ValueError('Shot exceeds finite source duration; looping is forbidden')
        if any(start < b - .001 and end > a + .001 for a, b in previous):
            raise ValueError('Repeated source frames: overlapping primary footage ranges')
        previous.append((start, end))
    return {'shots': len(shots), 'unique_assets': len(used), 'repeated_illustrative_assets': 0,
            'overlapping_source_ranges': 0, 'video_looping': False}


def render(root, tools, *, resolve_settings=None):
    from openjarvis.one_agents.planexium_render import _load, _command
    from openjarvis.one_agents import space_research
    from openjarvis.one_agents.youtube_motion import assignment
    from openjarvis.one_agents.youtube_footage_styles import callout_style,callout_filter
    format_family=assignment(root)['format_family']
    sys.path.insert(0,str(tools))
    assembly=_load(tools/'assemble.py','planexium_cinematic_assembly')
    qc=_load(tools/'qc.py','planexium_cinematic_qc')
    work=root/'edit';work.mkdir(exist_ok=True)
    science=json.loads((root/'science-plan.json').read_text(encoding='utf-8'))
    progress(root,'acquiring_footage_and_music',scene=0,total_scenes=len(science['scenes']))
    editorial=json.loads((root/'cinematic-plan.json').read_text(encoding='utf-8'))
    from openjarvis.one_agents.planexium_asset_repair import load_active
    local_repair = load_active(root)
    if local_repair:
        editorial = local_repair['plan']
        editorial['scene_shots'] = local_repair['scene_shots']
        assets = local_repair['assets']
        overlays_enabled = local_repair.get('render_options', {}).get('overlays_enabled', True)
    else:
        assets=acquire(root,tools)
        overlays_enabled = True
    for number, asset in enumerate(assets['stock'], 1):
        progress(root, 'inspecting_downloaded_footage', detail=f"Checking clip {number}/{len(assets['stock'])} for black leaders")
        if 'usable_in' not in asset:
            asset['usable_in']=usable_start(asset)
    progress(root, 'building_edit', detail='All footage accepted; preparing authored scene shots')
    voice_path=root/'narration/narration.segments.json';voice=json.loads(voice_path.read_text(encoding='utf-8'))
    media=json.loads((root/'media-manifest.json').read_text(encoding='utf-8'))['scenes']
    source=next((a['source_video'] for row in media.values() for a in row.get('assets',[]) if a.get('source_video')),None)
    original=root/'sources/cinematic-original.mp4'
    from openjarvis.one_agents.planexium_obs import probe_source
    if local_repair:
        original_info={'seconds':0};credit='Local verified repair'
    elif source:
        original.parent.mkdir(exist_ok=True)
        if not original.exists():original.write_bytes(space_research.read_public(source['video_url'],limit=250_000_000))
        original_info=probe_source(original)
        credit='W Eric Holland / NASA APOD' if 'CRS35-Holland' in source['video_url'] else 'Official source video / original creator credit retained'
    elif editorial.get('scene_shots') and original.exists():
        original_info=probe_source(original);credit='Eric Holland / NASA APOD'
    else:
        image=next((a for row in media.values() for a in row.get('assets',[]) if Path(a['path']).suffix.lower() in {'.jpg','.png','.jpeg'}),None)
        if image is None:image=space_research.nasa_image(science['video_title'],root/'sources/cinematic-primary')
        original=Path(image['path']);original_info={'seconds':3600};credit=image.get('credit','NASA archive imagery')
    if not local_repair:
        coverage_plan = json.loads((root/'edit/cinematic-coverage-plan.json').read_text(encoding='utf-8'))
        if (coverage_plan['canonical_plan_sha256'] != sha(root/'cinematic-plan.json')
                or coverage_plan['narration_sha256'] != sha(root/'narration/narration.segments.json')):
            raise ValueError('Measured coverage plan no longer matches sealed inputs')
        editorial = coverage_plan['plan']
    primary_offsets=None if editorial.get('revision')=='retention-v1' else {i:0 for i,s in enumerate(science['scenes'],1) if s.get('visual_kind') in {'obs','image'}}
    if not editorial.get('scene_shots'):
        from openjarvis.one_agents.planexium_editorial import build_scene_shots
        editorial['scene_shots']=build_scene_shots(root,science,voice,assets,
            {'path':str(original),**original_info,'sha256':sha(original),'credit':credit},media,editorial)
    if editorial.get('scene_shots'):
        shots=[];cursor=0
        for number,segment in enumerate(voice['segments'],1):
            templates=editorial['scene_shots'][str(number)]
            budget=round(segment['seconds']*30)
            fixed=sum(round(t['seconds']*30) for t in templates if 'seconds' in t)
            flexible=[t for t in templates if 'seconds' not in t]
            scene = science['scenes'][number-1]
            scene_assets = []
            for t in templates:
                asset=dict(t['asset'])
                matched=next((a for a in assets['stock'] if a['sha256']==asset['sha256']),None)
                if matched:asset['usable_in']=matched.get('usable_in',0)
                if sha(asset['path'])!=asset['sha256']:raise ValueError('Editorial asset bytes changed')
                scene_assets.append(asset)
            motion_frames = None
            if not flexible:
                motion_frames = fit_all_motion_frames(templates, scene_assets, scene, segment['seconds'])
            elif budget <= fixed:
                raise ValueError('Unique shot plan cannot fit measured narration')
            remaining = budget - fixed
            still_count = len(flexible)
            for index, (t, asset) in enumerate(zip(templates, scene_assets)):
                if motion_frames is not None:
                    frames = motion_frames[index]
                elif 'seconds' in t:
                    frames = round(t['seconds'] * 30)
                else:
                    frames = remaining // still_count
                    remaining -= frames
                    still_count -= 1
                frame_limit = editorial_frame_limit(t['kind'], asset, scene)
                if frames<=0 or frames>frame_limit:
                    raise ValueError('Shot exceeds its bounded editorial beat; supply more distinct visuals')
                shots.append({'scene':number,'shot':index+1,'frames':frames,'start_frame':cursor,
                    'kind':t['kind'],'asset':asset,'offset':t.get('offset',0),
                    'callout':science['scenes'][number-1]['title'] if overlays_enabled and index==0 else '',
                    'diagram':False})
                cursor+=frames
    else:
        shots=shot_plan(science,voice,assets['stock'],{'path':str(original),**original_info,'sha256':sha(original),'credit':credit},
            mapping=editorial.get('scene_assets'),primary_offsets=primary_offsets)
    motion_path=root/'motion-copy.json'
    if motion_path.exists():
        from openjarvis.one_agents.planexium_editorial import apply_director_copy
        apply_director_copy(shots,json.loads(motion_path.read_text(encoding='utf-8')))
    if not overlays_enabled:
        for shot in shots:
            shot['callout'] = ''
            shot.pop('science_overlay', None)
    # Keep contextual labels unobscured by director or science overlays.
    for shot in shots:
        if shot["asset"].get("contextual_label"):
            shot["callout"] = ""
    from openjarvis.one_agents.youtube_science_overlays import overlay_kind
    for number,scene in enumerate(science['scenes'],1) if overlays_enabled else ():
        kind=overlay_kind(scene['narration']) if editorial.get('science_overlays_enabled',True) else None
        eligible=next((s for s in shots if s['scene']==number and s['kind'] not in {'primary','authored_scientific_motion'} and s['frames']>=120 and not s['asset'].get('contextual_label')),None)
        if kind and eligible:
            eligible['science_overlay']=kind
            eligible['callout']=''
    if resolve_settings:
        # Reuse the approved native Fusion explainer only when the narration
        # explicitly discusses BOTH origin hypotheses. Never infer this from stock.
        for number, scene in enumerate(science['scenes'], 1):
            narration_text = scene['narration'].casefold()
            if all(word in narration_text for word in ('mars', 'impact', 'asteroid')):
                eligible = next((s for s in shots if s['scene']==number and
                    s['kind'] not in {'primary','authored_scientific_motion'} and s['frames']>=120 and not s['asset'].get('contextual_label') and not s.get('science_overlay')), None)
                if eligible:
                    eligible.update(fusion_diagram='moon_origins', callout='')
                    break
    uniqueness = validate_unique_timeline(shots)
    (work/'timeline-uniqueness.json').write_text(json.dumps(uniqueness, indent=2), encoding='utf-8')
    (work/'render-media-manifest.json').write_text(json.dumps(media_manifest(shots,assets['music']),indent=2),encoding='utf-8')
    directory=work/'cinematic';directory.mkdir(exist_ok=True)
    cuts=[];font='C\\:/Windows/Fonts/arial.ttf'
    from openjarvis.one_agents.planexium_shared_motion import SharedMotion
    with SharedMotion(root,tools,format_family) as shared:
        shared_specs=shared.plan(shots)
        for ordinal,shot in enumerate(shots,1):
            progress(root,'editing_footage',scene=shot['scene'],total_scenes=len(science['scenes']),shot=ordinal,total_shots=len(shots))
            target=directory/f'shot-{ordinal:03d}.mp4';receipt=target.with_suffix('.json')
            recipe={'context_renderer':sha(Path(__file__).with_name('planexium_context.py')),'shot':shot,'native_fusion':bool(resolve_settings),'shared_spec':shared_specs.get(ordinal),'shared_library':shared.library_hash if ordinal in shared_specs else None}
            signature=hashlib.sha256(json.dumps({**recipe,'editor':sha(Path(__file__))},sort_keys=True).encode()).hexdigest()
            compatible={hashlib.sha256(json.dumps({**recipe,'editor':editor},sort_keys=True).encode()).hexdigest()
                        for editor in COMPATIBLE_CINEMATIC_EDITORS}
            prior=json.loads(receipt.read_text(encoding='utf-8')) if receipt.exists() else {}
            if not (target.exists() and prior.get('signature') in ({signature}|compatible) and prior.get('sha256')==sha(target)):
                seconds=shot['frames']/30;duration=float(shot['asset']['seconds']);start=shot['asset'].get('usable_in',0)
                offset=start+shot['offset']
                # Blur-fill preserves the original source framing and its creator credit.
                filters=('[0:v]split=2[bg][fg];[bg]scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,boxblur=28:2[blur];'
                    '[fg]scale=1920:1080:force_original_aspect_ratio=decrease[fit];[blur][fit]overlay=(W-w)/2:(H-h)/2,'
                    'fps=30,setsar=1,tpad=stop_mode=clone:stop_duration=1,setpts=N/(30*TB)')
                if shot['kind']=='archive':
                    filters+=",zoompan=z='min(pzoom+0.00015,1.035)':x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2':d=1:s=1920x1080:fps=30"
                from openjarvis.one_agents.planexium_context import context_filter
                filters += context_filter(shot['asset'], directory, ordinal, font)
                label=source_credit(shot)
                if label:
                    label_file=directory/f'credit-{ordinal}.txt';label_file.write_text(label,encoding='utf-8')
                    label_path=label_file.as_posix().replace(':','\\:')
                    filters+=f",drawtext=fontfile='{font}':textfile='{label_path}':fontsize=23:fontcolor=white@0.85:x=36:y=36:box=1:boxcolor=black@0.35:boxborderw=9"
                if shot['callout'] and ordinal not in shared_specs and not resolve_settings:
                    text=directory/f'callout-{ordinal}.txt'
                    limit=callout_style(format_family)['max_chars'];caption=shot['callout']
                    if len(caption)>limit:caption=caption[:limit-1].rsplit(' ',1)[0]+'…'
                    text.write_text(caption,encoding='utf-8')
                    filters+=callout_filter(text,format_family)
                if shot.get('science_overlay'):
                    from openjarvis.one_agents.youtube_science_overlays import explanatory_filter
                    overlay,kind=explanatory_filter(directory,ordinal,science['scenes'][shot['scene']-1]['narration'],seconds)
                    filters+=overlay
                source_args=source_input_args(shot['asset']['path'], offset)
                if ordinal in shared_specs and not resolve_settings:
                    shared.render(shared_specs[ordinal],filters,[*source_args,'-i',shot['asset']['path']],target)
                else:
                    _command(['ffmpeg','-y','-v','error',*source_args,'-i',shot['asset']['path'],
                        '-filter_complex',filters,'-frames:v',str(shot['frames']),'-an','-c:v','libx264','-preset','veryfast','-crf','19',
                        '-pix_fmt','yuv420p','-r','30','-fps_mode','cfr','-movflags','+faststart',str(target)])
                probe=_command(['ffprobe','-v','error','-select_streams','v:0','-show_entries','stream=nb_frames,avg_frame_rate','-of','json',str(target)])
                stream=json.loads(probe.stdout)['streams'][0]
                if int(stream['nb_frames'])!=shot['frames'] or stream['avg_frame_rate']!='30/1':
                    raise RuntimeError('Rendered shot failed its measured frame budget')
                receipt.write_text(json.dumps({'signature':signature,'sha256':sha(target),'measured_frames':int(stream['nb_frames'])}),encoding='utf-8')
            cuts.append(target)
    listing=directory/'concat.txt';listing.write_text('\n'.join("file '"+p.as_posix().replace("'","'\\''")+"'" for p in cuts),encoding='utf-8')
    picture=work/'picture.mp4';_command(['ffmpeg','-y','-v','error','-f','concat','-safe','0','-i',str(listing),'-c','copy',str(picture)])
    progress(root,'mixing_music_and_voice',scene=len(science['scenes']),total_scenes=len(science['scenes']))
    narration=work/'narration.m4a';assembly.concat_narration(voice_path,narration)
    soundtrack=work/'soundtrack.m4a';music=Path(assets['music']['path']);total=voice['total_seconds']
    # An audible, measured bed with voice-driven ducking; retain a standalone stem.
    bed=work/'music-bed.m4a'
    _command(['ffmpeg','-y','-v','error','-stream_loop','-1','-i',str(music),'-t',str(total),'-af',
        f'loudnorm=I=-23:TP=-3:LRA=9,afade=t=in:d=1.2,afade=t=out:st={total-3}:d=3',
        '-c:a','aac','-b:a','192k',str(bed)])
    assembly.sfx.CACHE=work/'sfx-cache'
    effects=[(voice['segments'][i]['start'],assembly.sfx.transition_for(i)) for i in range(3,len(voice['segments']),4)]
    audio_args=['ffmpeg','-y','-v','error','-i',str(narration),'-i',str(bed)]
    for _,path in effects:audio_args+=['-i',str(path)]
    chain=(
        '[0:a]aformat=sample_rates=48000:channel_layouts=stereo,asplit=2[v][key];'
        '[1:a]aformat=sample_rates=48000:channel_layouts=stereo[m];'
        '[m][key]sidechaincompress=threshold=0.09:ratio=3:attack=20:release=450[ducked];')
    legs=''
    for i,(at,_) in enumerate(effects,2):
        chain+=f'[{i}:a]aformat=sample_rates=48000:channel_layouts=stereo,volume=0.22,adelay={round(at*1000)}|{round(at*1000)}[s{i}];'
        legs+=f'[s{i}]'
    chain+=f'[v][ducked]{legs}amix=inputs={2+len(effects)}:normalize=0,loudnorm=I=-16:TP=-1.5:LRA=11[out]'
    _command(audio_args+['-filter_complex',chain,
        '-map','[out]','-t',str(total),'-c:a','aac','-b:a','192k',str(soundtrack)])
    master=work/'master.mp4';_command(['ffmpeg','-y','-v','error','-i',str(picture),'-i',str(soundtrack),
        '-map','0:v:0','-map','1:a:0','-c','copy','-t',str(total),'-movflags','+faststart',str(master)])
    if resolve_settings:
        from openjarvis.one_agents.planexium_resolve import finish
        finish(root, resolve_settings, shots, format_family)
    progress(root,'technical_and_editorial_qc',scene=len(science['scenes']),total_scenes=len(science['scenes']))
    report=qc.Report();duration=qc.check_streams(master,report);qc.check_sync(master,voice_path,duration,report)
    check_space_safe_black(master,report);qc.check_silence(master,report);qc.check_loudness(master,report)
    scene_frames={i:sum(s['frames'] for s in shots if s['scene']==i) for i in range(1,len(voice['segments'])+1)}
    report.add('PASS' if all(abs(scene_frames[i]/30-v['seconds'])<CINEMATIC_SCENE_SYNC_TOLERANCE for i,v in enumerate(voice['segments'],1)) else 'FAIL','per-scene sync','Shot frame budgets against narration')
    envato_frames=sum(s['frames'] for s in shots if s['kind']=='envato' and s['asset'].get('provider')=='Envato')
    report.add('PASS' if envato_frames > 0 and any(s['kind'] in {'primary','archive'} for s in shots) else 'FAIL','source coverage','Licensed Envato footage plus credited primary-source evidence; no full-screen text-card filler')
    report.add('PASS','source uniqueness',json.dumps(uniqueness))
    audio_check=_command(['ffmpeg','-hide_banner','-i',str(bed),'-af','volumedetect','-f','null','-'])
    measured=re.search(r'mean_volume:\s*(-?[0-9.]+) dB',audio_check.stderr)
    mean_db=float(measured[1]) if measured else float('-inf')
    report.add('PASS' if math.isfinite(mean_db) and mean_db>-45 else 'FAIL','music stem',f'Non-silent Envato instrumental bed: measured mean {mean_db:.1f} dBFS; voice-ducked in mix')
    rows=[{'level':level,'check':check,'detail':detail} for level,check,detail in report.rows]
    if resolve_settings:
        rows.append({'level':'PASS','check':'Resolve/Fusion render','detail':'Completed MCP job; exact frames, native Fusion beats and audio verified; project retained'})
    (work/'qc-report.json').write_text(json.dumps(rows,indent=2),encoding='utf-8')
    (work/'cinematic-edit-report.json').write_text(json.dumps({'shots':shots,'music':assets['music'],
        'music_bed_lufs_target':-23,'music_bed_measured_mean_dbfs':mean_db,'narration_mix_lufs_target':-16,'envato_screen_fraction':envato_frames/sum(scene_frames.values()),
        'full_screen_typography_fraction':0,'illustrative_stock_disclosed':True,'transition_sound_cues':len(effects),
        'weekday_format':format_family,'director_overlay_shots':sum(bool(s.get('director_authored')) for s in shots)},indent=2),encoding='utf-8')
    if report.failed:raise RuntimeError('Cinematic master failed technical/editorial QC')
    shared.finish()
    progress(root,'qc_passed',scene=len(science['scenes']),total_scenes=len(science['scenes']))
    return {'master':str(master),'seconds':duration,'qc':rows}
