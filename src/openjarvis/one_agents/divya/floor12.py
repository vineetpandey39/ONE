"""Shloka By Shloka seats; local work is explicit, provider spend stays gated."""
import json
import subprocess
import sys
import hashlib
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from .core import Blocked, Journal, read, write, digest, mission_lock

BRAND='shloka_by_shloka'
CHANNEL='UCBT4mvZShb768lDFc6NcUvw'
ROLES={'naad':'Production coordination and package QA','raag':'Lyrics, music direction and existing audio audit','alankaar':'Consistent imagery, local animation, captions and Shorts'}
ROLES.update(ares='Shloka Unicode-safe metadata',lyra='Shloka verified local package')
ROLES['echo']='Channel-bound publisher preflight, private delivery and read-only channel counters'

def _run_local(job):
    payload=json.loads(job.get('task') or '{}')
    if payload.get('brand')!=BRAND:
        raise ValueError('Explicit Shloka By Shloka brand required')
    if payload.get('channel_id',CHANNEL)!=CHANNEL:
        raise ValueError('Channel mismatch')
    root=Path(payload['root']).resolve()
    if payload.get('action')=='recover_render_preset':
        if job.get('agent_id')!='alankaar':raise ValueError('Render preset recovery belongs to ALANKAAR')
        from .render_preset_recovery import repair
        return repair(root,payload)
    if payload.get('action')=='approve_owner_lyrics':
        if job.get('agent_id')!='raag':raise ValueError('Lyrics approval belongs to RAAG')
        from .owner_lyrics_intake import approve
        return approve(root,payload)
    if payload.get('action')=='daily_lyrics_draft':
        if job.get('agent_id')!='raag':raise ValueError('Daily lyrics belong to RAAG')
        from .continuation import draft
        return draft(payload)
    if payload.get('action')=='authorized_publication_finalize':
        if job.get('agent_id')!='echo':raise ValueError('Delivery finalization belongs to ECHO')
        from .authorized_publication import finalize
        return finalize(root,payload)
    if payload.get('action')=='review_remote_thumbnail':
        if job.get('agent_id')!='naad':raise ValueError('Remote thumbnail review belongs to NAAD')
        from .remote_thumbnail_review import review
        return review(root,payload)
    if payload.get('action')=='authorized_publication':
        if job.get('agent_id')!='echo':raise ValueError('Authorized delivery belongs to ECHO')
        from .authorized_publication import initialize
        from openjarvis.one_agents import runtime
        return initialize(root,payload,runtime.enqueue_job,runtime.get_job)
    if payload.get('action') in {'review_thumbnail_brief','review_thumbnail_art','review_thumbnail_encoded'}:
        if job.get('agent_id')!='naad':raise ValueError('Thumbnail model review belongs to NAAD')
        from .production_continuation import thumbnail_review
        phase={'review_thumbnail_brief':'brief','review_thumbnail_art':'art','review_thumbnail_encoded':'final'}[payload['action']]
        return thumbnail_review(root,{**payload,'phase':phase})
    if payload.get('action') in {'review_shorts_encoded','review_long_encoded','audit_long_encoded_audio'}:
        if job.get('agent_id')!='naad':raise ValueError('Encoded quality belongs to NAAD')
        if payload['action']=='review_shorts_encoded':
            from .hook_creative_provider import review_encoded
            return review_encoded(root)
        if payload['action']=='review_long_encoded':
            from .long_encoded_review import review
            return review(root,payload)
        from .encoded_long_audio_audit import audit
        return audit(root,payload)
    if payload.get('action')=='measured_metadata_copy':
        if job.get('agent_id')!='ares':raise ValueError('Measured copy belongs to ARES')
        from .measured_copy_provider import run
        return run(root,payload)
    if payload.get('action')=='model_encoded_covers':
        if job.get('agent_id')!='alankaar':raise ValueError('Encoded covers belong to ALANKAAR')
        from .production_continuation import model_covers
        return model_covers(root,payload)
    if payload.get('action')=='review_daily_canonical_reference':
        if job.get('agent_id')!='alankaar':raise ValueError('Canonical review belongs to ALANKAAR')
        from .canonical_reference_provider import review
        return review(root,payload)
    if payload.get('action') in {'private_delivery','private_delivery_finalize','authorize_private_delivery'}:
        if job.get('agent_id')!='echo':raise ValueError('Private delivery belongs to ECHO')
        from .private_delivery import initialize,finalize,authorize
        return {'private_delivery':initialize,'private_delivery_finalize':finalize,'authorize_private_delivery':authorize}[payload['action']](root,payload)
    if payload.get('action')=='audit_short_encoded_transport':
        if job.get('agent_id')!='naad':raise ValueError('Final encoded transport belongs to NAAD')
        from .encoded_short_transport import audit
        return audit(root,payload)
    if payload.get('action')=='audit_short_derivative_transport':
        if job.get('agent_id')!='naad':raise ValueError('Physical derivative transport belongs to NAAD')
        from .short_derivative_transport_audit import audit
        return audit(root,payload)
    if payload.get('action')=='build_derived_storyboard':
        if job.get('agent_id')!='alankaar':raise ValueError('Derived storyboards belong to ALANKAAR')
        from .derived_storyboard import build
        with mission_lock(root):return build(root,payload)
    if payload.get('action')=='apply_curated_overlays':
        if job.get('agent_id')!='alankaar':raise ValueError('Curated overlays belong to ALANKAAR')
        from .curated_overlays import apply
        return apply(root,payload)
    if payload.get('action')=='refine_short_hook_sources':
        if job.get('agent_id')!='alankaar':raise ValueError('Measured source framing refinement belongs to ALANKAAR')
        from .hook_source_direction import refine
        return refine(root,payload)
    if payload.get('action')=='amend_short_hook_sources':
        if job.get('agent_id')!='alankaar':raise ValueError('Source art direction belongs to ALANKAAR')
        from .hook_source_direction import apply
        return apply(root,payload)
    if payload.get('action')=='create_short_audio_derivative':
        if job.get('agent_id')!='raag':raise ValueError('Local audio derivatives belong to RAAG')
        from .short_audio_edit_agent import create
        with mission_lock(root):return create(root,payload)
    if payload.get('action')=='resolve_canonical_source_hold':
        if job.get('agent_id')!='alankaar':raise ValueError('Canonical hold resolution belongs to ALANKAAR')
        from .premium_visuals import resolve_canonical_source_hold
        with mission_lock(root):return resolve_canonical_source_hold(root,payload)
    if payload.get('action')=='adopt_focused_scene':
        if job.get('agent_id')!='alankaar':raise ValueError('Focused source selection belongs to ALANKAAR')
        from .focused_scene_adoption import adopt
        if payload.get('from_focused_edit_source_sha256'):
            rp=root/f"reviews/focused-scene-{int(payload['scene_number']):02d}-edit.json";edit=read(rp)
            if edit.get('source_sha256')!=payload['from_focused_edit_source_sha256']:raise Blocked('Focused adoption source receipt differs')
            payload={**payload,'edit_receipt_sha256':digest(rp),'candidate_sha256':edit['candidate_sha256']}
        return adopt(root,payload)
    if payload.get('action')=='adopt_focused_canonical':
        if job.get('agent_id')!='alankaar':raise ValueError('Canonical selection belongs to ALANKAAR')
        from .premium_visuals import adopt_focused_canonical
        with mission_lock(root):return adopt_focused_canonical(root,payload)
    if payload.get('action') in {'recover_daily_creative_schema','adopt_daily_creative_schema'}:
        if job.get('agent_id')!='alankaar':raise ValueError('Creative schema recovery belongs to ALANKAAR')
        from .creative_schema_recovery import run,adopt
        return (run if payload['action']=='recover_daily_creative_schema' else adopt)(root,payload)
    if payload.get('action') in {'daily_creative_package','adopt_daily_creative_package'}:
        if job.get('agent_id')!='alankaar':raise ValueError('Creative package belongs to ALANKAAR')
        from .daily_creative_provider import run,adopt
        return (run if payload['action']=='daily_creative_package' else adopt)(root,payload)
    if payload.get('action')=='portrait_framing_review':
        if job.get('agent_id')!='naad':raise ValueError('Observed ROI belongs to NAAD')
        from .portrait_review_provider import review
        return review(root,payload)
    if payload.get('action') in {'adopt_model_framing','moving_storyboard'}:
        if job.get('agent_id')!='alankaar':raise ValueError('Framing/storyboard belongs to ALANKAAR')
        from .moving_storyboard import adopt_framing,build
        return (adopt_framing if payload['action']=='adopt_model_framing' else build)(root,payload)
    if payload.get('action')=='sequential_timing_candidate':
        if job.get('agent_id')!='naad':raise ValueError('Timing candidate belongs to NAAD')
        from .sequential_timing import propose
        return propose(root,payload)
    if payload.get('action')=='native_image_review':
        if job.get('agent_id')!='naad':raise ValueError('Native image review belongs to NAAD')
        from .native_image_review import review
        return review(root,payload)
    if payload.get('action') in {'render','render_review','reframe_shorts'} and read(root/'mission.json').get('native_image_review_required') is True:
        from .native_image_review import require_all
        require_all(root)
        marker=read(root/'qa/word-marker-consumer-admission.json')
        if marker.get('word_highlighter_required') is not True or marker.get('cue_sha256')!=digest(root/'lyrics-cues.json') or marker.get('atlas_sha256')!=digest(root/'edit/v2/word-marker-atlas.json'):raise Blocked('Current measured gold marker consumer required before rendering')
    if not (root/'mission.json').is_file():
        raise ValueError('Existing mission root required')
    agent=job.get('agent_id','naad');action=payload.get('action','status')
    from .pilot_stop import owner_pause
    pause=owner_pause(root,action)
    if pause:return pause
    from .shorts_delivery import require_main_song_operation
    require_main_song_operation(root,action,payload)
    allowed={'naad':{'status','audit','shorts_qa'},'raag':{'status','scripture','audio_audit','shorts_plan'},'alankaar':{'status','render','proof','short_labels'}}
    allowed['naad'].update({'native_image_review','sequential_timing_candidate'})
    allowed['alankaar'].add('reposition_long_cta')
    allowed['alankaar'].add('prepare_short_derivatives')
    allowed['alankaar'].update({'short_layout_proof','adopt_caption_candidate','hanuman_production_assets'})
    allowed['alankaar'].add('hanuman_reference_intake')
    allowed['alankaar'].add('hanuman_visual_preproduction')
    allowed['alankaar'].add('preview_short_openings')
    allowed['alankaar'].add('thumbnails')
    allowed['alankaar'].add('thumbnail_freshness_candidate')
    allowed['alankaar'].add('thumbnail_spacing_candidate')
    allowed['alankaar'].add('shorts_encoded_covers')
    allowed['alankaar'].add('thumbnail_art')
    allowed['alankaar'].add('prepare_edit')
    allowed['alankaar'].add('prepare_draft')
    allowed['alankaar'].add('render_review')
    allowed['alankaar'].add('reframe_shorts')
    allowed['alankaar'].add('images')
    allowed['alankaar'].add('surya_visual_brief')
    allowed['alankaar'].update({'premium_visual_brief','approve_premium_reference','repair_premium_scene','repair_premium_thumbnail','premium_overlay_plan','repair_premium_scene_skin','repair_premium_scene_pose'})
    allowed['alankaar'].update({'prepare_production_review','original_shiva_visual_package','word_marker_prepare'})
    allowed['alankaar'].add('apply_portrait_review')
    allowed['alankaar'].add('prepare_thumbnail_revision')
    allowed['alankaar'].update({'thumbnail_anatomy_candidate','thumbnail_anatomy_intake'})
    allowed['alankaar'].add('library_short_render')
    allowed['alankaar'].add('library_image_intake')
    allowed.update(ares={'metadata'},lyra={'assemble'})
    allowed['ares'].add('finalize_metadata')
    allowed['echo']={'publisher_preflight','private_upload','public_release','refresh_thumbnails','analytics'}
    allowed['echo'].update({'mobile_status','mobile_control','mobile_push','mobile_music_select'})
    allowed['echo'].add('library_seo_verify')
    allowed['echo'].add('shorts_release_schedule')
    allowed['echo'].update({'shorts_delivery','shorts_delivery_preview'})
    for seat in allowed:allowed[seat].add('shorts_strategy_selftest')
    allowed['echo'].add('long_publish')
    allowed['echo'].add('thumbnail_freshness_apply')
    allowed['echo'].update({'verify_private_uploads','verify_public_uploads','apply_long_thumbnail_anatomy'})
    allowed['echo'].update({'meta_crosspost_daily','meta_crosspost_status'})
    allowed['raag'].update({'lyric_audit','songwriting_audit','music_compose','music_plan','music_pilot'})
    allowed['raag'].update({'music_browser_prepare','music_browser_generate'})
    allowed['raag'].add('music_browser_status')
    allowed['raag'].add('music_browser_inspect')
    allowed['raag'].update({'music_browser_download','music_versions_audit'})
    allowed['raag'].add('approve_selected_music')
    allowed['raag'].add('approve_lyric_expansion')
    if action not in allowed.get(agent,set()):
        raise ValueError('Action not assigned to this seat; music spending and publishing require separate approval')
    journal=Journal(root)
    with mission_lock(root):
        if action=='shorts_strategy_selftest':
            from .shorts_delivery import selftest
            result=selftest(root,payload)
        elif action=='status':
            from .release_quality import remote_status
            hold=read(root/'reviews/release-hold.json') if (root/'reviews/release-hold.json').exists() else None
            result={'status':'BLOCKED' if hold and hold.get('active') is not False else 'READY',
                    'release_hold':hold,'youtube_changes':remote_status(root),
                    'stages':journal.data.get('stages',{}),'render_qa':read(root/'edit/unbranded/qa.json') if (root/'edit/unbranded/qa.json').is_file() else None}
        elif action=='mobile_music_select':
            from .shorts_music_selection import choose
            result=choose(payload.get('music_candidates',[]))
            result['status']='SELECTED'
            write(root/'runtime/shorts-music-selection.json',result)
        elif action in {'mobile_status','mobile_control','mobile_push'}:
            from . import mobile_bridge
            endpoint=payload.get('mobile_endpoint')
            if action=='mobile_status':result=mobile_bridge.status(endpoint)
            elif action=='mobile_control':result=mobile_bridge.launch_control(endpoint)
            else:
                video=(root/str(payload.get('video',''))).resolve()
                if not video.is_relative_to(root):
                    raise ValueError('Mobile media must belong to this mission')
                result=mobile_bridge.push_short(video,endpoint)
        elif action=='shorts_encoded_covers':
            from .short_v4_package import covers
            result=covers(root,payload)
        elif action=='thumbnail_spacing_candidate':
            from .thumbnail_refresh import spacing_candidate
            result=spacing_candidate(root,payload)
        elif action=='thumbnail_freshness_candidate':
            if payload.get('generic_current_long') is True:
                from .long_thumbnail_maintenance import compose
                result=compose(root,payload)
            else:
                from .thumbnail_refresh import candidate
                result=candidate(root,payload)
        elif action=='thumbnail_freshness_apply':
            if payload.get('generic_current_long') is True:
                from .long_thumbnail_maintenance import run
            else:
                from .thumbnail_refresh_apply import run
            result=run(root,payload)
        elif action=='apply_long_thumbnail_anatomy':
            from .thumbnail_anatomy import apply_long
            result=apply_long(root,payload)
        elif action=='verify_public_uploads':
            from .private_readback import verify
            result=verify(root,expected_privacy='public')
        elif action=='long_publish':
            from .long_publish import run
            result=run(root,payload)
        elif action in {'shorts_delivery','shorts_delivery_preview'}:
            from .shorts_delivery import delivery,preview
            result=(delivery if action=='shorts_delivery' else preview)(root,payload)
        elif action=='shorts_release_schedule':
            from .shorts_release_schedule import run
            result=run(root,payload)
        elif action=='verify_private_uploads':
            from .private_readback import verify
            result=verify(root,output_role=payload.get('output_role','all'))
        elif action in {'publisher_preflight','private_upload','public_release','refresh_thumbnails','analytics'}:
            from .publishing import preflight,upload_private,release_public,refresh_thumbnails,analytics
            if action=='publisher_preflight':result=preflight(root)
            elif action=='private_upload':result=upload_private(root,private_upload_authorized=payload.get('private_upload_authorized') is True,output_role=payload.get('output_role','all'))
            elif action=='public_release':
                from .shorts_delivery import is_enrolled,delivery
                result=(delivery(root,payload) if is_enrolled(root) else release_public(root,public_release_authorized=payload.get('public_release_authorized') is True))
            elif action=='refresh_thumbnails':result=refresh_thumbnails(root)
            else:result=analytics(root)
        elif action in {'prepare_edit','prepare_draft'}:
            from .editorial import prepare
            result=prepare(root,draft=action=='prepare_draft')
        elif action=='thumbnail_anatomy_intake':
            from .thumbnail_anatomy import intake_builtin
            result=intake_builtin(root,payload)
        elif action=='thumbnail_anatomy_candidate':
            from .thumbnail_anatomy import candidate
            result=candidate(root,payload)
        elif action=='prepare_thumbnail_revision':
            from .production_review import prepare_thumbnail_revision
            result=prepare_thumbnail_revision(root,payload)
        elif action=='apply_portrait_review':
            from .production_review import apply_portrait_review
            result=apply_portrait_review(root,payload)
        elif action=='finalize_metadata':
            from .production_review import finalize_metadata
            result=finalize_metadata(root)
        elif action in {'original_shiva_visual_package','word_marker_prepare'}:
            from .original_visual_package import prepare as visual_package
            from .word_marker import prepare as marker_package
            result=(visual_package if action=='original_shiva_visual_package' else marker_package)(root,payload)
        elif action=='prepare_production_review':
            from .production_review import prepare
            result=prepare(root,long_only=payload.get('long_only') is True)
        elif action in {'premium_visual_brief','approve_premium_reference','repair_premium_scene','repair_premium_thumbnail','premium_overlay_plan','repair_premium_scene_skin','repair_premium_scene_pose'}:
            from .premium_visuals import prepare,approve_reference,revise_scene_frame,revise_thumbnail_skin,apply_overlay_plan,revise_scene_skin,revise_scene_pose
            if action=='repair_premium_scene' and payload.get('focused_edit') is True:
                from .premium_visuals import focused_edit_scene
                result=focused_edit_scene(root,payload)
            else:
                result={'premium_visual_brief':prepare,'approve_premium_reference':approve_reference,'repair_premium_scene':revise_scene_frame,'repair_premium_thumbnail':revise_thumbnail_skin,'premium_overlay_plan':apply_overlay_plan,'repair_premium_scene_skin':revise_scene_skin,'repair_premium_scene_pose':revise_scene_pose}[action](root,payload)
        elif action=='surya_visual_brief':
            from .manual_commission import visual_brief
            result=visual_brief(root,payload)
        elif action=='images':
            from .worker import images
            mission=read(root/'mission.json')
            config=read(root/'config.json')
            result=images(root,config,mission,payload.get('limit'))
            write(root/'runtime/image-preproduction.json',result)
        elif action in {'meta_crosspost_daily','meta_crosspost_status'}:
            from . import crosspost
            home=Path(payload.get('home',crosspost.DEFAULT_HOME)).resolve()
            if home!=crosspost.DEFAULT_HOME.resolve():
                raise ValueError('Shloka social outbox must use its dedicated production home')
            outputs=Path(payload.get('outputs',root.parent)).resolve()
            if outputs!=root.parent:
                raise ValueError('Social daily ingestion must remain in this Shloka outputs workspace')
            result=(crosspost.daily(home,outputs,publish_authorized=payload.get('publish_authorized') is True)
                    if action=='meta_crosspost_daily' else crosspost.status(home))
        elif action=='library_image_intake':
            from .library_image_intake import intake
            result=intake(root,job=job,max_wait_seconds=payload.get('max_wait_seconds',1200))
        elif action=='library_seo_verify':
            from .publishing import verify_library_short_metadata
            result=verify_library_short_metadata(root,payload['video_id'])
        elif action=='library_short_render' or (action in {'render','proof','reframe_shorts'}
                and read(root/'mission.json').get('music_source')=='youtube_shorts_library'):
            from .library_short_render import render
            result=render(root)
        elif action in {'metadata','thumbnail_art','thumbnails','assemble'}:
            from . import packaging
            result=getattr(packaging,action)(root)
        elif action=='prepare_short_derivatives':
            from .short_render_source import prepare
            result=prepare(root,payload)
        elif action=='reposition_long_cta':
            from .subscribe_cta import reposition_long
            result=reposition_long(root,payload)
        elif action=='short_layout_proof':
            from .short_layout import proof
            result=proof(root,payload)
        elif action=='adopt_caption_candidate':
            if payload.get('candidate_type')=='raw_word_unions':
                from .caption_raw_candidate import adopt
            else:
                from .caption_candidate import adopt
            result=adopt(root,payload)
        elif action=='hanuman_production_assets':
            from .hanuman_production import prepare
            result=prepare(root,payload)
        elif action=='hanuman_reference_intake':
            from .hanuman_preproduction import intake_reference
            result=intake_reference(root,payload)
        elif action=='hanuman_visual_preproduction':
            from .hanuman_preproduction import prepare
            result=prepare(root,payload)
        elif action=='preview_short_openings':
            from .shorts_policy import plan
            result=plan(root,preview=True)
        elif action=='shorts_plan':
            from .shorts_policy import plan
            result=plan(root)
        elif action=='shorts_qa':
            from .short_render_source import validate_plan
            result=validate_plan(root)
        elif action=='scripture':
            from .worker import scripture, lyrics_binding
            mission=read(root/'mission.json')
            result=journal.stage('SCRIPTURE_VERIFICATION',lyrics_binding(mission),lambda:scripture(root,mission))
        elif action=='lyric_audit':
            from .lyric_audit import audit
            result=audit(root)
        elif action=='approve_lyric_expansion':
            if payload.get('original_extension_draft_path'):
                from .original_lyric_extension import approve as approve_expansion
            elif payload.get('extension_draft_path'):
                from .lakshmi_lyric_extension import approve as approve_expansion
            else:
                from .manual_commission import approve_expansion
            result=approve_expansion(root,payload)
        elif action=='songwriting_audit':
            from .songwriting import audit
            mission=read(root/'mission.json')
            result=audit(root,mission)
        elif action=='music_plan':
            from .suno_music import prepare
            result=prepare(root)
        elif action=='music_pilot':
            raise Blocked('DIVYA ElevenLabs pilot creation retired; use Suno music_plan and the authorized browser workflow')
        elif action=='approve_selected_music':
            from .music_versions import approve_selected
            result=approve_selected(root,payload)
        elif action=='music_versions_audit':
            from .music_versions import audit_versions
            result=audit_versions(root)
        elif action in {'music_browser_prepare','music_browser_generate','music_browser_status','music_browser_inspect','music_browser_download'}:
            from .suno_music import browser_job
            result=browser_job(root,read(root/'config.json'),{'music_browser_prepare':'prepare','music_browser_generate':'generate','music_browser_status':'status','music_browser_inspect':'inspect','music_browser_download':'download'}[action])
        elif action=='music_compose':
            from .providers import compose
            mission=read(root/'mission.json');config=read(root/'config.json')
            result=journal.stage('MUSIC_COMPOSITION',{'request':digest(root/'review-package/music-request.json')},
                                 lambda:compose(root,config,mission))
        elif action=='audio_audit':
            from .render import _probe
            from .core import selected_music
            p=selected_music(root)
            result={'status':'PASS','source_sha256':digest(p),'probe':_probe(p),'music_regenerated':False}
        elif action=='short_labels':
            from .short_labels import label_shorts
            result=label_shorts(root)
        elif action in {'proof','render','reframe_shorts','render_review'}:
            cmd=[sys.executable,'-m','openjarvis.one_agents.divya.revision_v2','--root',str(root),'--unbranded']
            if action=='proof':cmd.append('--proof')
            if payload.get('long_only') is True:cmd.append('--long-only')
            if payload.get('long_motion') is True:
                if payload.get('long_only') is not True:raise Blocked('Long motion requires a Long-only output')
                cmd.append('--long-motion')
            if action=='render_review':cmd.append('--review-export')
            if action=='reframe_shorts':cmd.append('--shorts-only')
            if payload.get('reaction_shorts') is True:
                if action!='reframe_shorts':raise Blocked('Reaction edits are a Shorts-only output')
                cmd.append('--reaction-shorts')
            if action=='reframe_shorts' and payload.get('short_id') in {'short-01','short-02'}:
                cmd.extend(['--short-id',payload['short_id']])
            if action=='reframe_shorts' and payload.get('audio_only') is True:
                if payload.get('technical_audio_edge_recovery') is not True or payload.get('short_id') not in {'short-01','short-02'} or not payload.get('silent_sha256'):
                    raise Blocked('Explicit one-Short source-bound audio edge recovery required')
                cmd.extend(['--audio-only','--silent-sha256',payload['silent_sha256']])
            if action=='reframe_shorts' and payload.get('private_review_only') is True:
                cmd.append('--review-export')
            log=root/'runtime/floor12-render.log';log.parent.mkdir(exist_ok=True)
            with log.open('a',encoding='utf-8') as stream:
                subprocess.run(cmd,stdout=stream,stderr=stream,check=True)
            output=('edit/shorts-sita-reactions-v2' if payload.get('reaction_shorts') is True else
                    'edit/long-motion-v2' if payload.get('long_motion') is True else 'edit/unbranded')
            result={'status':'COMPLETE','output':str(root/output),'log':str(log)}
        else:
            qa_path=root/'edit/unbranded/qa.json'
            try:
                qa=read(qa_path)
            except FileNotFoundError as exc:
                raise Blocked('Render audit requires edit/unbranded/qa.json from the same mission') from exc
            for item in qa['outputs']:
                p=Path(item['path']).resolve()
                if not p.is_relative_to(root) or digest(p)!=item['sha256'] or item['full_decode']!='PASS':
                    raise Blocked('Render missing, changed, outside mission, or QA failed')
            result={'status':'REVIEW_READY','files':[i['path'] for i in qa['outputs']], 'pronunciation_review':qa.get('listening_review'),'qa':str(root/'edit/unbranded/qa.json')}
        if action=='audit' and agent=='naad':
            from .shorts_delivery import is_enrolled
            if is_enrolled(root):
                from .hook_creative_provider import review_encoded
                result['encoded_visual_review']=review_encoded(root)
        did_publish=bool(result.get('published')) if action in {'meta_crosspost_daily','long_publish','shorts_release_schedule','shorts_delivery','public_release'} else False
        result.setdefault('cost_usd',0)
        result.setdefault('additional_music_credits',0)
        result.update(agent=agent.upper(),brand=BRAND,channel_id=CHANNEL,published=did_publish)
        write(root/f'runtime/floor12-{agent}-{action}.json',result)
        return result

def bound_payload(job):
    payload=json.loads(job.get('task') or '{}')
    if payload.get('brand')!=BRAND or payload.get('channel_id',CHANNEL)!=CHANNEL:
        raise ValueError('Shloka brand/channel mismatch')
    if not payload.get('root'):
        raise ValueError('Explicit mission root required')
    root=Path(payload['root']).resolve()
    if payload.get('action')=='daily_lyrics_draft':
        from .autonomy import load_policy
        from .continuation import validate_request
        validate_request(payload,load_policy());root.mkdir(parents=True,exist_ok=True)
        return {**payload,'root':str(root),'mission_id':root.name,'channel_id':CHANNEL}
    if payload.get('action')=='manual_daily_prepare':
        from .manual_commission import validate_scope
        validate_scope(payload)
        return {**payload,'root':str(root),'mission_id':root.name,'channel_id':CHANNEL}
    mission=read(root/'mission.json')
    binding=read(root/'channel-binding.json')
    if binding.get('brand')!=BRAND or binding.get('channel_id')!=CHANNEL:
        raise ValueError('Mission belongs to a different channel')
    if binding.get('mission_id')!=mission.get('mission_id'):
        raise ValueError('Mission binding mismatch')
    if payload.get('mission_id',mission['mission_id'])!=mission['mission_id']:
        raise ValueError('Payload mission mismatch')
    payload.update(root=str(root),channel_id=CHANNEL,mission_id=mission['mission_id'])
    return payload


def event(root,job,event_type,**details):
    """Append-only job-scoped trace; no shared last-task file is authoritative."""
    folder=Path(root)/'runtime';folder.mkdir(exist_ok=True)
    with sqlite3.connect(folder/'handoffs.sqlite3',timeout=30) as db:
        db.execute('CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY, created_at TEXT, job_id TEXT, agent_id TEXT, event_type TEXT, details TEXT)')
        db.execute('INSERT INTO events(created_at,job_id,agent_id,event_type,details) VALUES (?,?,?,?,?)',
            (datetime.now(timezone.utc).isoformat(),job.get('id'),job.get('agent_id'),event_type,json.dumps(details,ensure_ascii=False)))


def handoff(job,payload,seat,enqueue):
    from openjarvis.one_agents import stages
    from openjarvis.one_agents import runtime
    runtime._require_active_job(job,'handoff a Shloka task')
    origin=str(payload.get('origin_job') or job.get('id') or '')
    if not origin:raise ValueError('Handoff requires durable origin job ID')
    payload={**payload,'origin_job':origin,'parent_job':job['id']}
    key='shloka:'+hashlib.sha256(json.dumps([origin,payload['root'],CHANNEL,seat,payload.get('action')]).encode()).hexdigest()
    event(payload['root'],job,'handoff_requested',target=seat,mission_id=payload['mission_id'],channel_id=CHANNEL)
    try:
        follow=stages.head_briefs_worker(job['agent_id'],seat,
        carrying_detail=f"Shloka / {payload['mission_id']}: handing {payload.get('action')} to {seat.upper()}",
        briefing_detail=f"{seat.upper()}: scoped Shloka mission; queue if occupied",
        awaiting_detail=f"Shloka / {payload['mission_id']}: queued with {seat.upper()}",
        enqueue=lambda:enqueue(seat,json.dumps(payload,ensure_ascii=False),mode='execute',tier='fast',dedupe_key=key,
            **({'reserved':True} if payload.get('execution_lane')=='shloka_manual_production_v1' else {})),
        announce_receiving=False,
            extra_awaiting={'job_id':job['id'],'brand':BRAND,'mission_id':payload['mission_id']})
    except Exception:
        if stages.get_stages().get(job['agent_id'],{}).get('job_id')==job['id']:
            stages.clear_stage(job['agent_id'])
        event(payload['root'],job,'handoff_failed',target=seat)
        raise
    event(payload['root'],job,'handoff_queued',target=seat,child_job=follow['id'],dedupe_key=key)
    return follow


def run_job(job):
    from openjarvis.one_agents import stages
    from openjarvis.one_agents import runtime
    payload=bound_payload(job);agent=job['agent_id'];action=payload.get('action','status')
    from .pilot_stop import owner_pause
    pause=owner_pause(payload['root'],action)
    if pause:return pause
    if agent not in ROLES:raise ValueError('Unassigned Shloka seat')
    pipeline=action=='verify_pipeline'
    packaging_pipeline=action=='package_pipeline'
    finish_pipeline=action=='finish_pipeline'
    shorts_delivery_pipeline=action=='shorts_delivery_pipeline'
    if shorts_delivery_pipeline:
        payload={**payload,'action':{'naad':'audit','echo':'shorts_delivery'}[agent]}
        local_job={**job,'task':json.dumps(payload)}
    elif pipeline:
        # This is a real no-spend audit chain, not simulated music production.
        payload={**payload,'action':{'naad':'audit','raag':'audio_audit','alankaar':'audit'}[agent]}
        if agent=='alankaar':
            local_job={**job,'agent_id':'naad','task':json.dumps(payload)}
        else:local_job={**job,'task':json.dumps(payload)}
    elif finish_pipeline:
        payload={**payload,'action':{'raag':'shorts_plan','alankaar':'render','ares':'metadata','lyra':'assemble'}[agent]}
        local_job={**job,'task':json.dumps(payload)}
    elif packaging_pipeline:
        payload={**payload,'action':{'alankaar':'thumbnails','ares':'metadata','lyra':'assemble'}[agent]}
        local_job={**job,'task':json.dumps(payload)}
    else:local_job={**job,'task':json.dumps(payload)}
    event(payload['root'],job,'started',action=action,brand=BRAND,mission_id=payload['mission_id'])
    stages.set_stage(agent,stages.EXECUTING,f"Shloka / {payload['mission_id']}: {action}",job_id=job.get('id'),brand=BRAND,mission_id=payload['mission_id'])
    handed=False
    try:
        result=_run_local(local_job);result['agent']=agent.upper()
        if finish_pipeline and agent=='alankaar':
            for extra in ['short_labels','thumbnails']:
                _run_local({**job,'task':json.dumps({**payload,'action':extra})})
        event(payload['root'],job,'completed',action=action,status=result.get('status'))
        # Unique immutable-per-job result prevents concurrent missions from
        # presenting the previous agent/action result as this job's output.
        job_key=hashlib.sha256(str(job.get('id')).encode()).hexdigest()[:24]
        write(Path(payload['root'])/f'runtime/jobs/{job_key}.json',{'job_id':job.get('id'),'mission_id':payload['mission_id'],**result})
        if pipeline and agent!='alankaar':
            runtime._require_active_job(job,'handoff Shloka verification')
            seat={'naad':'raag','raag':'alankaar'}[agent]
            follow=handoff(job,{**payload,'action':'verify_pipeline'},seat,runtime.enqueue_job)
            result['handed_to']={'agent':seat.upper(),'job_id':follow['id']};handed=True
        if packaging_pipeline and agent!='lyra':
            seat={'alankaar':'ares','ares':'lyra'}[agent]
            follow=handoff(job,{**payload,'action':'package_pipeline'},seat,runtime.enqueue_job)
            result['handed_to']={'agent':seat.upper(),'job_id':follow['id']};handed=True
        if finish_pipeline and agent!='lyra':
            seat={'raag':'alankaar','alankaar':'ares','ares':'lyra'}[agent]
            follow=handoff(job,{**payload,'action':'finish_pipeline'},seat,runtime.enqueue_job)
            result['handed_to']={'agent':seat.upper(),'job_id':follow['id']};handed=True
        from .shorts_delivery import is_enrolled,dispatch_allowed
        delivery_scope=(finish_pipeline and agent=='lyra') or (shorts_delivery_pipeline and agent=='naad') or (action=='audit' and agent=='naad' and not pipeline and not shorts_delivery_pipeline)
        if delivery_scope and is_enrolled(payload['root']) and not dispatch_allowed(payload['root']):
            result['delivery_disposition']='CURRENT_EPISODE_DELIVERY_HELD_LOCAL_REVIEW_READY'
        if finish_pipeline and agent=='lyra' and is_enrolled(payload['root']) and dispatch_allowed(payload['root']):
            follow=handoff(job,{**payload,'action':'shorts_delivery_pipeline'},'naad',runtime.enqueue_job)
            result['handed_to']={'agent':'NAAD','job_id':follow['id']};handed=True
        if shorts_delivery_pipeline and agent=='naad' and dispatch_allowed(payload['root']):
            follow=handoff(job,{**payload,'action':'shorts_delivery_pipeline'},'echo',runtime.enqueue_job)
            result['handed_to']={'agent':'ECHO','job_id':follow['id']};handed=True
        if action=='audit' and agent=='naad' and not pipeline and not shorts_delivery_pipeline and payload.get('private_delivery_only') is not True and is_enrolled(payload['root']) and dispatch_allowed(payload['root']):
            follow=handoff(job,{**payload,'action':'shorts_delivery'},'echo',runtime.enqueue_job)
            result['handed_to']={'agent':'ECHO','job_id':follow['id']};handed=True
        return result
    except Blocked as exc:
        from .shorts_delivery import is_enrolled as enrolled
        if getattr(exc,'provider_pending',False):
            from .continuation import pending
            pending(job,payload,exc)
            return {'status':'WAITING_PROVIDER','_blocked':True,'provider_pending':True,
                    'provider_job_id':getattr(exc,'provider_job_id',None),
                    'retry_after_seconds':getattr(exc,'retry_after_seconds',120),
                    'retry_unchanged':False,'automatic_retry':False,'blocked_reason':str(exc),'handed_to':None}
        if _production_lane(payload,action):
            hold={'status':'PRODUCTION_STAGE_REVIEW_REQUIRED','_blocked':True,'blocked_reason':str(exc),'automatic_retry':False,'retry_unchanged':False,'handed_to':None,'new_provider_requests':0,'published':False}
            write(Path(payload['root'])/'runtime/production-review-block.json',hold)
            return hold
        if (getattr(exc,'automatic_retry',None) is False or action in {'shorts_delivery','shorts_delivery_pipeline'}
                or action in {'public_release','shorts_release_schedule'} and enrolled(payload['root'])):
            hold={'status':'SHORTS_STRATEGY_REVIEW_REQUIRED','_blocked':True,'blocked_reason':str(exc),
                  'automatic_retry':False,'retry_unchanged':False,'handed_to':None,'new_provider_requests':0,'published':False}
            write(Path(payload['root'])/'runtime/shorts-delivery-block.json',hold)
            return hold
        from .shorts_policy import active_review
        hold=active_review(Path(payload['root']))
        if hold:
            event(payload['root'],job,'review_required',action=action,policy=hold['policy'])
            return {**hold,'_blocked':True,'blocked_reason':str(exc),'handed_to':None}
        raise
    except Exception as exc:
        if _production_lane(payload,action):
            hold={'status':'PRODUCTION_STAGE_ERROR_REVIEW_REQUIRED','_blocked':True,'blocked_reason':str(exc)[:700],'error_type':type(exc).__name__,'automatic_retry':False,'retry_unchanged':False,'handed_to':None,'published':False}
            write(Path(payload['root'])/'runtime/production-review-block.json',hold)
            return hold
        event(payload['root'],job,'failed',action=action,error_type=type(exc).__name__)
        raise
    finally:
        entry=stages.get_stages().get(agent,{})
        if not handed and entry.get('job_id')==job.get('id'):
            stages.clear_stage(agent)
        # Only release the parent that is waiting for this exact queue row.
        for parent in ['helios','naad','raag','alankaar','ares']:
            stages.worker_finished(parent,str(job.get('id')))


def _production_lane(payload,action):
    from .production_continuation import ALLOWED
    return payload.get('brand')==BRAND and payload.get('execution_lane')=='shloka_daemon_v1' and action in (ALLOWED|{'daily_lyrics_draft'})


def head_job(job,enqueue):
    raw=json.loads(job.get('task') or '{}')
    if raw.get('brand')==BRAND and raw.get('action')=='manual_daily_prepare':
        from .manual_commission import prepare
        result=prepare(raw)
        payload=bound_payload({**job,'task':json.dumps({**raw,'action':'songwriting_audit'})})
        follow=handoff(job,payload,'raag',enqueue)
        return {'agent':'HELIOS','brand':BRAND,'mission_id':result['mission_id'],
                'draft':result,'handed_to':{'agent':'RAAG','job_id':follow['id']},'published':False}
    if raw.get('brand')==BRAND and raw.get('action')=='daily_commission':
        from .autonomy import commission_daily
        return commission_daily(job,enqueue)
    payload=bound_payload(job)
    action=payload.get('action','status')
    from .pilot_stop import owner_pause
    pause=owner_pause(payload['root'],action)
    if pause:return pause
    if action in {'shorts_plan','prepare_edit','prepare_draft','render','render_review','reframe_shorts','finish_pipeline'} and payload.get('long_only') is not True:
        from .shorts_policy import active_review
        hold=active_review(Path(payload['root']))
        if hold:return {**hold,'_blocked':True,'blocked_reason':'Unchanged-source Short opening review hold; owner/source decision required','handed_to':None}
    seat={'recover_render_preset':'alankaar','audit_short_encoded_transport':'naad','refine_short_hook_sources':'alankaar','adopt_focused_scene':'alankaar','private_delivery':'echo','private_delivery_finalize':'echo','authorize_private_delivery':'echo','audit_short_derivative_transport':'naad','build_derived_storyboard':'alankaar','apply_curated_overlays':'alankaar','amend_short_hook_sources':'alankaar','create_short_audio_derivative':'raag','resolve_canonical_source_hold':'alankaar','adopt_focused_canonical':'alankaar','recover_daily_creative_schema':'alankaar','adopt_daily_creative_schema':'alankaar','approve_owner_lyrics':'raag','authorized_publication_finalize':'echo','review_remote_thumbnail':'naad','authorized_publication':'echo','review_thumbnail_brief':'naad','review_thumbnail_art':'naad','review_thumbnail_encoded':'naad','review_shorts_encoded':'naad','review_long_encoded':'naad','audit_long_encoded_audio':'naad','measured_metadata_copy':'ares','model_encoded_covers':'alankaar','review_daily_canonical_reference':'alankaar','daily_creative_package':'alankaar','adopt_daily_creative_package':'alankaar','portrait_framing_review':'naad','adopt_model_framing':'alankaar','moving_storyboard':'alankaar','sequential_timing_candidate':'naad','native_image_review':'naad','daily_lyrics_draft':'raag','shorts_plan':'raag','shorts_qa':'naad','scripture':'raag','songwriting_audit':'raag','audio_audit':'raag','images':'alankaar','render':'alankaar','proof':'alankaar','short_labels':'alankaar','status':'naad','audit':'naad','verify_pipeline':'naad','private_upload':'echo','public_release':'echo','refresh_thumbnails':'echo'}.get(action)
    seat=seat or {'shorts_encoded_covers':'alankaar','thumbnail_spacing_candidate':'alankaar','thumbnail_freshness_candidate':'alankaar','thumbnail_freshness_apply':'echo','long_publish':'echo','prepare_short_derivatives':'alankaar','shorts_release_schedule':'echo','reposition_long_cta':'alankaar','short_layout_proof':'alankaar','adopt_caption_candidate':'alankaar','hanuman_production_assets':'alankaar','hanuman_reference_intake':'alankaar','hanuman_visual_preproduction':'alankaar','preview_short_openings':'alankaar','verify_public_uploads':'echo','thumbnail_anatomy_intake':'alankaar','apply_long_thumbnail_anatomy':'echo','thumbnail_anatomy_candidate':'alankaar','verify_private_uploads':'echo','original_shiva_visual_package':'alankaar','word_marker_prepare':'alankaar','repair_premium_scene_pose':'alankaar','repair_premium_scene_skin':'alankaar','premium_overlay_plan':'alankaar','repair_premium_thumbnail':'alankaar','repair_premium_scene':'alankaar','premium_visual_brief':'alankaar','approve_premium_reference':'alankaar','surya_visual_brief':'alankaar','prepare_production_review':'alankaar','prepare_thumbnail_revision':'alankaar','apply_portrait_review':'alankaar','finalize_metadata':'ares','approve_lyric_expansion':'raag','mobile_status':'echo','mobile_control':'echo','mobile_push':'echo','mobile_music_select':'echo','library_seo_verify':'echo','meta_crosspost_daily':'echo','meta_crosspost_status':'echo',
                  'music_browser_status':'raag','music_browser_inspect':'raag','music_browser_download':'raag','music_versions_audit':'raag','approve_selected_music':'raag',
                  'lyric_audit':'raag','music_compose':'raag','music_plan':'raag','music_pilot':'raag','music_browser_prepare':'raag','music_browser_generate':'raag','publisher_preflight':'echo','analytics':'echo',
                  'prepare_edit':'alankaar','prepare_draft':'alankaar','render_review':'alankaar','reframe_shorts':'alankaar','library_short_render':'alankaar','library_image_intake':'alankaar',
                  'finish_pipeline':'raag','thumbnail_art':'alankaar','thumbnails':'alankaar','metadata':'ares','assemble':'lyra',
                  'package_pipeline':'alankaar'}.get(action)
    if action in {'shorts_delivery','shorts_delivery_preview'}:seat='echo'
    if action=='shorts_delivery_pipeline':seat='naad'
    if action=='shorts_strategy_selftest':
        seat=payload.get('target_seat','naad')
        if seat not in ROLES:raise ValueError('Unknown Shorts strategy selftest seat')
    if not seat:raise ValueError('Unknown devotional action')
    follow=handoff(job,payload,seat,enqueue)
    return {'agent':'HELIOS','brand':BRAND,'mission_id':payload['mission_id'],'handed_to':{'agent':seat.upper(),'job_id':follow['id']},'published':False}
