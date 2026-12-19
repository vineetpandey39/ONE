"""Standing NEW-episode Shorts delivery; historical missions never auto-enroll.

Enrollment is created only around a successful first mission creation. It does
not approve lyrics/music or bypass any source, creative, audio or release hold.
"""
from pathlib import Path
from functools import wraps
from datetime import datetime, timezone
import os
from .core import Blocked, read, write, digest, fingerprint

VERSION='shorts-native-stagger-v1'
CHANNEL='UCBT4mvZShb768lDFc6NcUvw'
ENROLLMENT='runtime/shorts-standing-policy-enrollment.json'

class StrategyStopped(Blocked):
    automatic_retry=False
    retry_unchanged=False


def policy():
    value=read(Path(__file__).with_name('shorts_delivery_policy.json'))
    if (value.get('version')!=VERSION or value.get('channel_id')!=CHANNEL
            or value.get('enabled') is not True or value.get('long_mutation_authorized') is not False):
        raise Blocked('Standing Shorts delivery policy is disabled or invalid')
    gap=value.get('default_gap_minutes')
    if isinstance(gap,bool) or not isinstance(gap,int) or not 10<=gap<=15:
        raise Blocked('Standing Shorts gap must be10–15 whole minutes')
    return value


def _parse(value):
    moment=datetime.fromisoformat(value.replace('Z','+00:00'))
    if moment.tzinfo is None:raise Blocked('Policy timestamp must be timezone-aware')
    return moment


def enroll_created(root, *, existed_before, now=None):
    """Internal creation seam: existing mission means NO enrollment or mutation."""
    root=Path(root).resolve()
    if existed_before:return None
    m=read(root/'mission.json');p=policy();moment=now or datetime.now(timezone.utc)
    if m.get('music_source')=='youtube_shorts_library':return None
    if moment<_parse(p['activated_at_utc']):return None
    if m.get('brand')!='shloka_by_shloka' or m.get('channel_id')!=CHANNEL:return None
    target=root/ENROLLMENT
    if target.exists():return enrollment(root,required=True)
    # This is a creation-only creative default, never a change to standing
    # publication authorization or a retroactive edit of historical episodes.
    m['shorts_storyboard_policy']={
        'version':'moving-story-v1','target_scene_seconds':3.4,'max_scene_seconds':4.0,
        'transition':'cut','clean_background_cuts':True,
        'min_distinct_scenes_formula':'ceil(output_duration/4)',
        'dynamic_portrait_story':True,'top_anchor_head_safe':True,'fullbleed':True,
        'effects_from_first_frame':True,'preserve_hook_and_marker_contract':True,
        'reviewed_source_bound_storyboard_required':True,
        'agent_brief':'Before prepare/render, construct and review a source-hash-bound storyboard for each actual Short duration. Use distinct approved scenes at roughly3.4seconds, never more than4seconds each; minimum distinct scenes is ceil(output_duration/4). Verify deity crown/face and all visible human faces through top-anchored fullbleed pan/zoom, with visible devotional effects from frame0. Preserve approved hook text/style/emphasis/timing and measured gold word-marker contract. Use clean hard background cuts between scenes, never crossfade/dissolve deity faces or create duplicate/ghost heads. Do not choose scenes arbitrarily or bypass source/crop review.'}
    write(root/'mission.json',m)
    value={'version':VERSION,'mission_id':m['mission_id'],'root':str(root),'channel_id':CHANNEL,
           'created_at_utc':moment.isoformat(),'policy_sha256':fingerprint(p),
           'initial_mission_sha256':digest(root/'mission.json'),
           'authorization_basis':p['owner_authorization'],'long_mutation_authorized':False}
    if target.exists():
        return enrollment(root,required=True)
    write(target,value)
    return value


def enroll_on_create(fn):
    @wraps(fn)
    def wrapped(root,*args,**kwargs):
        existed=(Path(root)/'mission.json').exists()
        result=fn(root,*args,**kwargs)
        if not existed and (Path(root)/'mission.json').exists():enroll_created(root,existed_before=False)
        return result
    return wrapped


def enrollment(root,required=False):
    root=Path(root).resolve();path=root/ENROLLMENT
    if not path.exists():
        if required:raise Blocked('Historical/unenrolled episode has no standing public authorization')
        return None
    e=read(path);p=policy();m=read(root/'mission.json')
    if m.get('music_source')=='youtube_shorts_library':raise Blocked('Official-library Shorts require separate platform/audio-attach admission; no standing Suno delivery')
    if (e.get('version')!=VERSION or e.get('policy_sha256')!=fingerprint(p)
            or e.get('root')!=str(root) or e.get('mission_id')!=m.get('mission_id')
            or e.get('channel_id')!=CHANNEL or m.get('channel_id')!=CHANNEL
            or e.get('long_mutation_authorized') is not False
            or _parse(e['created_at_utc'])<_parse(p['activated_at_utc'])):
        raise Blocked('Standing Shorts enrollment is stale or belongs to another mission')
    return e


def is_enrolled(root):return enrollment(root) is not None


def require_no_stop(root):
    root=Path(root)
    from .release_quality import require_no_hold
    require_no_hold(root)
    for name in ('runtime/owner-stop-pilot.json','reviews/shorts-delivery-stop.json'):
        path=root/name
        if path.exists() and read(path).get('active') is not False:
            raise Blocked('Owner stop is active; no autonomous Shorts delivery')


def dispatch_allowed(root):
    """Quality/build may finish while an existing episode delivery stop is active."""
    try:require_no_stop(root)
    except Blocked:return False
    return True


def require_main_song_operation(root,action,payload):
    """Block a separately commissioned Shorts song before any provider call."""
    if not is_enrolled(root):return
    if action not in {'music_pilot','music_plan','music_compose','music_browser_prepare','music_browser_generate','music_browser_download'}:return
    m=read(Path(root)/'mission.json')
    short_only=(payload.get('output_role') in ('shorts','short-1','short-2')
                or payload.get('music_purpose') in ('shorts','shorts_pilot')
                or m.get('music_purpose') in ('shorts','shorts_pilot')
                or 'shorts-pilot' in str(m.get('mission_id','')).casefold())
    if short_only:
        exception=payload.get('owner_new_short_song_exception') or {}
        if (exception.get('explicitly_authorized') is not True or exception.get('mission_id')!=m['mission_id']
                or not exception.get('authorization_reference')):
            raise StrategyStopped('Standing Shorts use the approved main WAV; separate Shorts music/pilot needs a new explicit owner exception')


def preview(root,payload=None):
    """No API/provider/media writes: actual imported policy/module proof."""
    root=Path(root);p=policy();e=enrollment(root)
    from . import shorts_release_schedule
    return {'status':'ENROLLED' if e else 'HISTORICAL_NOT_ENROLLED','version':VERSION,
            'policy_sha256':fingerprint(p),'module_sha256':digest(Path(__file__)),
            'scheduler_sha256':digest(Path(shorts_release_schedule.__file__)),
            'pid':os.getpid(),'gap_minutes':p['default_gap_minutes'],'native_schedule_required':True,
            'historical_auto_enrollment':False,'long_mutation_authorized':False,
            'enrollment':e,'new_provider_requests':0,'youtube_mutations':0}


def selftest(root,payload):
    """Imported inside a real seat worker, without providers or YouTube calls."""
    import subprocess,importlib
    import hashlib,marshal
    value=preview(root,payload)
    modules={}
    for name in ('shorts_delivery','portrait_story_motion','revision_v2','devotional_hooks','hook_creative_provider','shorts_policy','short_render_source','shorts_release_schedule','encoded_audio_audit','short_labels','word_marker','floor12'):
        mod=importlib.import_module('.'+name,__package__)
        functions={key:hashlib.sha256(marshal.dumps(value.__code__)).hexdigest()
                   for key,value in vars(mod).items() if callable(value) and hasattr(value,'__code__') and value.__module__==mod.__name__}
        modules[name]={'sha256':digest(Path(mod.__file__)),'version':getattr(mod,'VERSION',None),'imported_callable_sha256':functions}
        if name=='revision_v2':
            modules[name]['imported_class_callable_sha256']={'Revision.camera':hashlib.sha256(marshal.dumps(mod.Revision.camera.__code__)).hexdigest()}
    from .devotional_hooks import HOOK_STYLE
    repo=Path(__file__).resolve().parents[4]
    revision=subprocess.run(['git','rev-parse','HEAD'],cwd=repo,capture_output=True,text=True,check=True).stdout.strip()
    return {**value,'status':'IMPORTED_STRATEGY_SELFTEST_PASS','source_revision':revision,
            'loaded_modules':modules,'hook_style':HOOK_STYLE,'worker_interpreter':__import__('sys').executable,
            'checked_at_utc':datetime.now(timezone.utc).isoformat()}


def require_encoded_audio(root):
    """Require current physical measurements; captions/config are not audio QA."""
    import math
    from .core import selected_music
    root=Path(root);qa=read(root/'qa/encoded-audio-source-binding.json')
    if qa.get('source_sha256')!=digest(selected_music(root)) or qa.get('master_audio_sha256')!=digest(root/'audio/master.wav'):
        raise Blocked('Physical encoded audio QA belongs to another source')
    rows=qa.get('shorts') or []
    plan=read(root/'edit/v2/vocals-first-plan.json')
    if len(rows)!=2:raise Blocked('Two final encoded physical Short audio measurements required')
    def finite(value):return isinstance(value,(float,int)) and not isinstance(value,bool) and math.isfinite(value)
    for n in (1,2):
        video=root/f'edit/unbranded/short-0{n}-v2.mp4'
        found=[r for r in rows if Path(r.get('file','')).resolve()==video.resolve()]
        if len(found)!=1:raise Blocked('Missing exact encoded Short physical QA')
        row=found[0]
        cut=plan['shorts'][n-1]
        if row.get('original_source_sha256',qa['source_sha256'])!=qa['source_sha256']:raise Blocked('Physical QA original recording binding changed')
        if cut.get('audio_edit_map'):
            edit=read(root/cut['audio_edit_map'])
            derived=root/cut['audio_edit_map'];derived=derived.with_name('audio.wav')
            if row.get('derivative_source_sha256')!=digest(derived) or row.get('edit_map_sha256')!=digest(root/cut['audio_edit_map']):
                raise Blocked('Physical QA reference differs from actual Short derivative/edit map')
        if row.get('sha256')!=digest(video) or row.get('receipt_sha256')!=digest(video.with_suffix('.subscribe.json')):
            raise Blocked('Encoded audio/bell measurement or CTA binding is stale')
        samples=row.get('continuity_samples') or []
        if len(samples)<3 or any(not finite(s.get('correlation')) or s['correlation']<.95 or not finite(s.get('output_lag_seconds')) or abs(s['output_lag_seconds'])>.05 for s in samples):
            raise Blocked('Encoded source continuity/lag physical QA failed')
        if row.get('unexplained_near_silent_200ms_bins')!=[]:raise Blocked('Unexpected encoded silent bins remain')
        bells=row.get('cta_signal_checks') or []
        if not bells or any(not finite(b.get('bell_asset_match',{}).get('correlation')) or b['bell_asset_match']['correlation']<.8
            or not finite(b['bell_asset_match'].get('linear_gain')) or b['bell_asset_match']['linear_gain']<=0
            or not finite(b.get('residual_to_baseline_ratio')) or b['residual_to_baseline_ratio']<1.5 for b in bells):
            raise Blocked('Actual added bell signal is not measured')
        transfer=row.get('source_measurement_transfer')
        if transfer:
            prior=Path(transfer.get('prior_qa_path',''))
            if (not prior.resolve().is_relative_to(root.resolve()) or not prior.is_file()
                or digest(prior)!=transfer.get('prior_qa_sha256') or transfer.get('packet_count',0)<=0
                or len(transfer.get('ordered_packets_sha256',''))!=64):raise Blocked('Prior physical QA packet-transfer lineage is invalid')
    return {'status':'PHYSICAL_AUDIO_BELL_HASH_BINDINGS_PASS','sha256':digest(root/'qa/encoded-audio-source-binding.json'),'phonetic_certification':False}


def require_pair_quality(root):
    from .short_render_source import validate_plan
    from .devotional_hooks import resolve
    from .core import selected_music
    root=Path(root);require_no_stop(root)
    require_current_aliases(root)
    validation=validate_plan(root)
    plan=read(root/'edit/v2/vocals-first-plan.json');cues=read(root/'edit/v2/caption-cues.json')
    for cut in plan['shorts']:resolve(root,cut,cues)
    audio=require_encoded_audio(root)
    # Review can be performed by an authorized agent; it is not a fresh owner
    # permission gate. The reviewer must inspect ACTUAL encoded samples.
    path=root/'reviews/shorts-final-encoded-technical.json'
    review=read(path)
    expected={digest(root/f'edit/unbranded/short-0{n}-v2.mp4') for n in (1,2)}
    output_rows=review.get('outputs',[])
    observed=set(output_rows.values()) if isinstance(output_rows,dict) else set()
    for item in output_rows:
        if isinstance(item,dict):observed.add(item.get('sha256'))
    flags=('fullbleed','full_crown','faces_clear','hooks_legible','lyrics_clear','cta_visible','electric_yellow_hooks','no_part_labels','no_header_panel')
    if (not review.get('reviewer') or review.get('approved') is not True or observed!=expected or any(review.get(k) is not True for k in flags)):
        raise Blocked('Actual final encoded Short visual sample review missing/stale')
    if review.get('source_binding')!={'plan_sha256':digest(root/'edit/v2/vocals-first-plan.json'),'hook_package_sha256':digest(root/'review-package/devotional-emotion-hooks.json')}:
        raise Blocked('Encoded visual review belongs to another cut/hook package')
    proofs=review.get('proofs') or []
    if len(proofs)<12:raise Blocked('Both encoded Shorts need entry/hook/CTA/end visual samples')
    for proof in proofs:
        p=Path(proof['path']).resolve()
        if not p.is_relative_to(root.resolve()) or not p.is_file() or digest(p)!=proof.get('sha256'):raise Blocked('Encoded visual sample evidence changed')
    return {'source_sha256':digest(selected_music(root)),'plan':validation,'audio':audio,'visual_review_sha256':digest(path)}


def require_current_aliases(root):
    root=Path(root);rows=read(root/'edit/unbranded/short-labels-qa.json')
    if len(rows)!=2:raise Blocked('Exactly two current upload aliases required')
    for n,row in enumerate(rows,1):
        alias=root/f'edit/unbranded/part-{n}.mp4';source=root/f'edit/unbranded/short-0{n}-v2.mp4'
        if (Path(row['path']).resolve()!=alias.resolve() or row.get('sha256')!=digest(alias)
                or row.get('source_sha256')!=digest(source) or row.get('full_decode')!='PASS'):
            raise Blocked('Upload alias is not the reviewed current encoded Short')


def delivery(root,payload):
    """Normal ECHO delivery: private pair→server readback→native stagger."""
    root=Path(root);enrollment(root,required=True);require_no_stop(root)
    try:require_pair_quality(root)
    except (FileNotFoundError,KeyError) as exc:raise Blocked('Current physical/visual/source Short QA is incomplete; no autonomous upload/publication') from exc
    from .publishing import upload_private
    from .private_readback import verify
    receipt=root/'publishing/shorts-standing-release-receipt.json'
    # Never re-enter the private upload step after a public intent. Reconcile
    # only the scheduler's durable state, preserving unknown network outcomes.
    if not receipt.exists():
        upload_private(root,private_upload_authorized=True,output_role='shorts')
        verify(root,output_role='shorts')
    from .shorts_release_schedule import run
    return run(root,{'profile':'standing_new_episode','gap_minutes':policy()['default_gap_minutes']})


def release(root,payload):
    """Generic episode IDs come only from current private upload/readback."""
    from filelock import FileLock
    from .publishing import client,require_continuous_lyrics_release
    from .private_readback import verify_snippet
    from .shorts_release_schedule import _coordinate,UTC
    root=Path(root);e=enrollment(root,required=True);p=policy();require_no_stop(root)
    gap=payload.get('gap_minutes',p['default_gap_minutes'])
    if isinstance(gap,bool) or not isinstance(gap,int) or not 10<=gap<=15:raise Blocked('Standing native gap must be10–15 minutes')
    with FileLock(str(root/'runtime/shorts-release-schedule.lock'),timeout=0):
        require_continuous_lyrics_release(root);quality=require_pair_quality(root)
        package=read(root/'publishing/package.json')
        if package.get('channel_id')!=CHANNEL or len(package.get('outputs',{}))!=8 or any(digest(root/f)!=s for f,s in package['outputs'].items()):raise Blocked('Current package source hashes/channel changed')
        paths=['publishing/private-upload-shorts-receipt.json','publishing/private-upload-shorts-readback.json']
        uploaded,verified=[read(root/f) for f in paths]
        if uploaded.get('status')!='UPLOADED_PRIVATE' or verified.get('status')!='PRIVATE_CHANNEL_SEO_READBACK_VERIFIED':raise Blocked('Current exact private pair/readback required')
        for value in (uploaded,verified):
            if value.get('channel_id')!=CHANNEL or len(value.get('items',[]))!=2 or {r['id'] for r in value['items']}!={'short-1','short-2'}:raise Blocked('Exactly two current private Shorts on correct channel required')
        rows={r['id']:r for r in uploaded['items']};rb={r['id']:r for r in verified['items']}
        module,access,scopes,channel=client(root)
        if channel.get('id')!=CHANNEL or 'https://www.googleapis.com/auth/youtube.force-ssl' not in scopes:raise Blocked('Verified Shloka publishing client required')
        ledger=module.ledger_load();seo=read(root/'publishing/seo.json');expected={};ids=[]
        for n in (1,2):
            key=f'short-{n}';row=rows[key];proof=rb[key];bodypath=root/f'publishing/upload-{key}.json';body=read(bodypath)
            media=root/f'edit/unbranded/part-{n}.mp4';media_sha=digest(media);prior=ledger.get(media_sha) or {};metadata=seo['shorts'][n-1]
            if (row.get('channel_id')!=CHANNEL or row['master_sha256']!=media_sha or body.get('channel_id')!=CHANNEL
                or Path(body['master']).resolve()!=media.resolve() or body.get('content_format')!='short_form'
                or prior.get('video_id')!=row['video_id'] or prior.get('thumbnail_set') is not True
                or proof.get('video_id')!=row['video_id'] or proof.get('upload_body_sha256')!=digest(bodypath)
                or proof.get('thumbnail_upload_ack') is not True or digest(Path(proof['remote_thumbnail_path']))!=proof.get('remote_thumbnail_sha256')
                or body['recommended_title']!=metadata['title'] or body['description']!=metadata['description'] or set(body['tags'])!=set(metadata['tags'])):
                raise Blocked('Current episode Short identity/source/metadata/cover binding failed')
            ids.append(row['video_id']);expected[key]=body
        if not all(isinstance(v,str) and v for v in ids) or len(set(ids))!=2:raise Blocked('Two distinct real current Short IDs required')
        long_id=None
        for candidate in ('publishing/private-upload-long-receipt.json','publishing/private-upload-receipt.json'):
            path=root/candidate
            if path.exists():
                longs=[r for r in read(path).get('items',[]) if r.get('id')=='long']
                if longs:
                    long_id=longs[0]['video_id'];expected['long']=read(root/'publishing/upload-long.json');break
        ids=[long_id]+ids
        binding=fingerprint({'policy':fingerprint(p),'enrollment':digest(root/ENROLLMENT),'package':digest(root/'publishing/package.json'),
                             'upload':digest(root/paths[0]),'readback':digest(root/paths[1]),'ids':ids,'gap_minutes':gap,'quality':quality})
        receipt=root/'publishing/shorts-standing-release-receipt.json'
        state=read(receipt) if receipt.exists() else {'owner':'ECHO','channel_id':CHANNEL,'mission_id':e['mission_id'],'binding_sha256':binding,'policy':VERSION,'long_mutation_authorized':False}
        if state.get('binding_sha256')!=binding:raise Blocked('Standing release source/authorization binding changed; no automatic mutation retry')
        headers={'Authorization':'Bearer '+access}
        def fetch(vid):
            data=module._json('https://www.googleapis.com/youtube/v3/videos?part=snippet,status,processingDetails&id='+vid,headers=headers)
            items=data.get('items') or []
            if len(items)!=1 or items[0].get('id')!=vid:raise Blocked('Exact current episode video missing')
            return items[0]
        def put(vid,status):
            require_no_stop(root)
            if vid not in ids[1:] or vid==long_id:raise Blocked('Long/other episode mutation forbidden')
            response=module._json('https://www.googleapis.com/youtube/v3/videos?part=status',headers=headers,method='PUT',data={'id':vid,'status':status})
            state.setdefault('status_update_acknowledgements',[]).append({'video_id':vid,'status':response.get('status',{})})
            write(receipt,state)
            return response
        return _coordinate(fetch,put,lambda value:write(receipt,value),ids,expected,state,lambda:datetime.now(UTC),expected_long_privacy='preserve',gap_minutes=gap)
