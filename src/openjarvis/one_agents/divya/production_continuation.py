"""Reviewed, source-bound production stages executed by ONE, never chat scripts."""
import json
from pathlib import Path
from filelock import FileLock
from .core import read,write,digest,Blocked
ALLOWED={'recover_render_preset','audit_short_encoded_transport','refine_short_hook_sources','adopt_focused_scene','private_delivery','private_delivery_finalize','authorize_private_delivery','audit_short_derivative_transport','build_derived_storyboard','apply_curated_overlays','amend_short_hook_sources','create_short_audio_derivative','resolve_canonical_source_hold','adopt_focused_canonical','repair_premium_scene','approve_owner_lyrics','recover_daily_creative_schema','adopt_daily_creative_schema','authorized_publication_finalize','review_remote_thumbnail','authorized_publication','private_upload','verify_private_uploads','shorts_release_schedule','review_thumbnail_brief','review_thumbnail_art','review_thumbnail_encoded','model_encoded_covers','review_shorts_encoded','review_long_encoded','audit_long_encoded_audio','measured_metadata_copy','review_daily_canonical_reference','daily_creative_package','adopt_daily_creative_package','portrait_framing_review','adopt_model_framing','moving_storyboard','music_plan','music_browser_prepare','music_browser_inspect','music_browser_generate','music_browser_download','music_versions_audit','approve_selected_music','premium_visual_brief','thumbnail_art','images','approve_premium_reference','native_image_review','shorts_plan','sequential_timing_candidate','adopt_caption_candidate','word_marker_prepare','apply_portrait_review','prepare_production_review','prepare_short_derivatives','proof','render_review','reframe_shorts','short_labels','thumbnails','shorts_encoded_covers','metadata','assemble','audit','long_publish','shorts_delivery'}

def advance(root,enqueue,get_job):
 root=Path(root).resolve();packet=root/'runtime/production-stage-admissions.json'
 if not packet.exists():return automatic(root,enqueue,get_job)
 with FileLock(str(root/'runtime/production-continuation.lock'),timeout=0):
  a=read(packet);m=read(root/'mission.json')
  if a.get('approved') is not True or not a.get('reviewer') or a.get('mission_id')!=m['mission_id'] or Path(a.get('root','')).resolve()!=root:raise Blocked('Reviewed current-mission stage admission required')
  path=root/'runtime/production-continuation.json';state=read(path) if path.exists() else {'admission_sha256':digest(packet),'steps':{}}
  if state['admission_sha256']!=digest(packet):raise Blocked('Stage admission changed; explicit reconciliation required')
  hold=root/'reviews/native-source-hold.json'
  if hold.exists() and read(hold).get('active') is True and not a.get('steps'):
   state.update(status='BLOCKED_NATIVE_SOURCE_REVIEW_REQUIRED',source_hold_sha256=digest(hold));write(path,state);return state
  for i,step in enumerate(a.get('steps') or []):
   action=step['action']
   if hold.exists() and read(hold).get('active') is True and not source_hold_allows(root,m,read(hold),step):
    state.update(status='BLOCKED_NATIVE_SOURCE_REVIEW_REQUIRED',stage=i,source_hold_sha256=digest(hold));write(path,state);return state
   if action not in ALLOWED:raise Blocked('Unsupported production stage')
   if not step.get('bindings'):raise Blocked('Every stage requires reviewed source bindings')
   for name,h in step['bindings'].items():
    p=(root/name).resolve()
    if not p.is_relative_to(root) or digest(p)!=h:raise Blocked('Production stage source changed')
   for gate in step.get('wait_for',[]):
    target=(root/gate['path']).resolve()
    if not target.is_relative_to(root):raise Blocked('Technical receipt outside mission')
    if not target.exists() or (gate.get('approved') is True and read(target).get('approved') is not True):
     state.update(status='WAITING_REQUIRED_TECHNICAL_RECEIPT',stage=i,required_receipt=gate['path']);write(path,state);return state
   row=state['steps'].setdefault(str(i),{})
   if row.get('status')!='COMPLETE' and step.get('wait_for_server') and not server_ready(root,step['wait_for_server'],state,path,i):return state
   if row.get('status')=='COMPLETE':continue
   if row.get('head'):
    job=get_job(row['head']);seen=set()
    while job['id'] not in seen:
     seen.add(job['id']);status=job['status'];result=job.get('result') or '{}';result=json.loads(result) if isinstance(result,str) else result
     if status=='completed' and result.get('handed_to'):
      job=get_job(result['handed_to']['job_id']);continue
     if status in ('blocked','completed') and result.get('provider_pending'):
      pending=root/'runtime/provider-continuations'/(job['id']+'.json')
      if pending.exists() and read(pending).get('consumption_job_id'):
       job=get_job(read(pending)['consumption_job_id']);continue
      state.update(status='WAITING_EXISTING_PROVIDER_RESULT',stage=i);write(path,state);return state
     if result.get('_blocked'):
      state.update(status='BLOCKED_STAGE_REVIEW_REQUIRED',stage=i,actual_job_id=job['id']);write(path,state);return state
     if status=='completed':row.update(status='COMPLETE',actual_terminal_job=job['id']);break
     state.update(status='WAITING_CHILD' if status in ('reserved','running','queued') else 'BLOCKED_STAGE_REVIEW_REQUIRED',stage=i,actual_job_id=job['id']);write(path,state);return state
    continue
   if action=='music_browser_generate':
    from .suno_create_guard import require_automatic_create_allowed
    require_automatic_create_allowed(root)
    if (root/'runtime/suno-create-request.json').exists():raise Blocked('Existing paid intent must be reconciled, never recreated')
   if action in {'long_publish','shorts_delivery'}:
    from .shorts_delivery import require_no_stop,require_pair_quality
    require_no_stop(root);require_pair_quality(root)
   payload={'brand':'shloka_by_shloka','channel_id':m['channel_id'],'root':str(root),'mission_id':m['mission_id'],'execution_lane':'shloka_daemon_v1',**step.get('payload',{}),'action':action}
   if payload['root']!=str(root) or payload['channel_id']!=m['channel_id'] or payload['mission_id']!=m['mission_id']:raise Blocked('Stage payload changes scope')
   job=enqueue('helios',json.dumps(payload,ensure_ascii=False),mode='execute',reserved=True,dedupe_key='shloka:production-stage:'+m['mission_id']+':'+digest(packet)+':'+str(i))
   row.update(head=job['id'],status='QUEUED');state.update(status='WAITING_CHILD',stage=i);write(path,state);return state
  if a.get('continue_automatic_after_complete') is True:
   for i in range(len(a.get('steps') or [])):
    row=state['steps'].get(str(i),{});terminal=row.get('actual_terminal_job')
    if row.get('status')!='COMPLETE' or not terminal:raise Blocked('Automatic handoff requires actual terminal jobs for every admitted stage')
    job=get_job(terminal);result=job.get('result') or '{}';result=json.loads(result) if isinstance(result,str) else result
    if job.get('status')!='completed' or result.get('provider_pending') or result.get('_blocked') or result.get('handed_to'):raise Blocked('Automatic handoff cannot accept pending, negative or unconsumed stage results')
   state['status']='ADMITTED_PRODUCTION_STAGES_COMPLETE';write(path,state)
   return {**state,'automatic_continuation':automatic(root,enqueue,get_job)}
  state['status']='ADMITTED_PRODUCTION_STAGES_COMPLETE';write(path,state);return state


def automatic(root,enqueue,get_job):
 """Produce safe requests from real artifacts; missing creative reviews are pauses."""
 from .core import fingerprint,require_review
 from .worker import lyrics_binding
 root=Path(root);m=read(root/'mission.json');statepath=root/'runtime/automatic-production-requests.json'
 state=read(statepath) if statepath.exists() else {'requests':{}}
 def pause(reason):
  state.update(status=reason,new_provider_requests=0);write(statepath,state);return state
 if m.get('native_image_review_required') is not True:return pause('EXISTING_EPISODE_NOT_AUTOMATICALLY_RECOMMISSIONED')
 try:require_review(root,'lyrics',lyrics_binding(m))
 except (Blocked,FileNotFoundError):return pause('WAITING_SOURCE_BOUND_OWNER_LYRICS_APPROVAL')
 action=None;extra={}
 if not (root/'review-package/suno-request.json').exists():action='music_plan'
 elif not m.get('scenes'):
  candidate=root/'review-package/daily-creative-candidate.json'
  action='adopt_daily_creative_package' if candidate.exists() else 'daily_creative_package'
  if candidate.exists():extra={'candidate_sha256':digest(candidate)}
 elif (root/'runtime/suno-downloads.json').exists() and not (root/'qa/suno-versions/summary.json').exists():action='music_versions_audit'
 elif not (root/'audio/master.wav').exists():
  create=root/'runtime/suno-create-request.json'
  if create.exists():
   if read(create).get('song_urls'):return pause('WAITING_OWNER_NATIVE_TAKE_SELECTION_SINGLE_WAV_AND_LISTENING')
   action='music_browser_inspect'
  else:
   from .suno_music import request
   try:approval=require_review(root,'suno-create',{'mission_id':m['mission_id'],'request':request(m)})
   except (Blocked,FileNotFoundError):return pause('WAITING_EXPLICIT_CAPPED_SUNO_CREATE_APPROVAL')
   if approval.get('maximum_credits')!=10 or approval.get('attempts_authorized')!=1 or approval.get('commercial_music_rights_confirmed') is not True:return pause('WAITING_EXACT_SINGLE_CREATE_10_CREDIT_RIGHTS_APPROVAL')
   form=root/'runtime/suno-browser-readback.json'
   action='music_browser_generate' if form.exists() and read(form).get('request_sha256')==fingerprint(request(m)) else 'music_browser_prepare'

 else:
  missing=[scene for scene in m.get('scenes',[]) if not (root/scene['image']).exists()]
  first=m['scenes'][0] if m.get('scenes') else None
  if first and not (root/first['image']).exists():return queue_automatic(root,m,state,statepath,'images',{'limit':1},enqueue,get_job)
  for scene in m.get('scenes',[]):
   source=root/scene['image']
   if source.exists():
    from .native_image_review import _files
    _,_,base=_files(root,scene['image'])
    if not base.with_suffix('.review.json').exists():action='native_image_review';extra={'image':scene['image'],'image_sha256':digest(source)};break
  if not action and missing:
   if not (root/'reviews/daily-canonical-reference.json').exists():return queue_automatic(root,m,state,statepath,'review_daily_canonical_reference',{'image_sha256':digest(root/m['scenes'][0]['image'])},enqueue,get_job)
   from .premium_visuals import require_reference
   try:
    require_reference(root,m)
    from .daily_creative_provider import require_reference as require_daily_reference
    require_daily_reference(root,m)
   except (Blocked,FileNotFoundError):return pause('WAITING_ACTUAL_CANONICAL_PREMIUM_REFERENCE_REVIEW')
   return queue_automatic(root,m,state,statepath,'images',{'limit':[i+1 for i,x in enumerate(m['scenes']) if not (root/x['image']).exists()][min(2,len(missing)-1)],'source_bank_fingerprint':fingerprint({x['image']:digest(root/x['image']) for x in m['scenes'] if (root/x['image']).exists()})},enqueue,get_job)
  if not action and not (root/'reviews/framing-model-adoption.json').exists():
   from .portrait_review_provider import files
   for scene in m['scenes']:
    _,base=files(root,scene['image'])
    if not base.with_suffix('.response.json').exists():return queue_automatic(root,m,state,statepath,'portrait_framing_review',{'image':scene['image'],'image_sha256':digest(root/scene['image'])},enqueue,get_job)
   return queue_automatic(root,m,state,statepath,'adopt_model_framing',{},enqueue,get_job)
  if not action:
   if not (root/'qa/curated-scene-overlay-adoption.json').exists():
    proposal=root/'qa/scene-overlay-plan-proposal.json'
    if not proposal.exists():return pause('WAITING_SOURCE_BOUND_CURATED_OVERLAY_DIRECTIONS')
    return queue_automatic(root,m,state,statepath,'apply_curated_overlays',{'proposal_path':'qa/scene-overlay-plan-proposal.json','proposal_sha256':digest(proposal)},enqueue,get_job)
   if not m.get('scenes'):return pause('WAITING_FRESH_REVIEWED_VISUAL_STORYBOARD')
   if not (root/'qa/music-timing-review.json').exists() or read(root/'qa/music-timing-review.json').get('automatic_render_allowed') is not True:
    if (root/'audio/local-transcript.json').exists() and not (root/'qa/caption-timing-candidate.json').exists():action='sequential_timing_candidate'
    else:return pause('WAITING_SEQUENTIAL_MEASURED_TIMING_REVIEW')
   if action:return queue_automatic(root,m,state,statepath,action,extra,enqueue,get_job)
   if m.get('preset') is None:return queue_automatic(root,m,state,statepath,'recover_render_preset',{'mission_sha256':digest(root/'mission.json')},enqueue,get_job)
   if not (root/'edit/v2/caption-cues.json').exists() or not (root/'edit/v2/beat-map.json').exists():return queue_automatic(root,m,state,statepath,'prepare_production_review',{'long_only':True},enqueue,get_job)
   if not (root/'qa/word-marker-consumer-admission.json').exists():return queue_automatic(root,m,state,statepath,'word_marker_prepare',{},enqueue,get_job)
   derived=any((root/'audio/short-derivatives').glob('*/agent-preparation.json'))
   if derived and not (root/'qa/short-tempo-transport-measurements.json').exists():return queue_automatic(root,m,state,statepath,'audit_short_derivative_transport',{},enqueue,get_job)
   planpath=root/'edit/v2/vocals-first-plan.json'
   if not planpath.exists():
    if derived:
     prepared=root/'runtime/derived-storyboard-prepare-payload.json'
     if not prepared.exists():return queue_automatic(root,m,state,statepath,'build_derived_storyboard',{},enqueue,get_job)
     return queue_automatic(root,m,state,statepath,'prepare_short_derivatives',read(prepared),enqueue,get_job)
    return queue_automatic(root,m,state,statepath,'shorts_plan',{},enqueue,get_job)
   local=read(planpath).get('local_derivative_sources') is True
   if local and not (root/'qa/derived-short-render-admission.json').exists():
    prepared=root/'runtime/derived-storyboard-prepare-payload.json'
    if not prepared.exists():return pause('WAITING_ACTUAL_SOURCE_BOUND_DERIVATIVE_PREPARATION_PAYLOAD')
    return queue_automatic(root,m,state,statepath,'prepare_short_derivatives',read(prepared),enqueue,get_job)
   proofname='qa/derived-moving-storyboard-production.json' if local else 'qa/moving-storyboard-production.json'
   if not (root/proofname).exists():return queue_automatic(root,m,state,statepath,'build_derived_storyboard' if local else 'moving_storyboard',{},enqueue,get_job)
   inputs=render_inputs(root)
   proof=root/'qa/automatic-render-proof.json'
   if not proof.exists() or read(proof).get('inputs')!=inputs:return queue_automatic(root,m,state,statepath,'proof',{},enqueue,get_job)
   if not (root/'edit/unbranded/long-only-qa.json').exists():return queue_automatic(root,m,state,statepath,'render_review',{'long_only':True},enqueue,get_job)
   if not (root/'edit/unbranded/qa.json').exists():return queue_automatic(root,m,state,statepath,'reframe_shorts',{},enqueue,get_job)
   if not (root/'edit/unbranded/short-labels-qa.json').exists():return queue_automatic(root,m,state,statepath,'short_labels',{},enqueue,get_job)
   if local:
    from .encoded_short_transport import require_current
    try:require_current(root)
    except (Blocked,FileNotFoundError):
     names=['qa/encoded-audio-source-binding.json','qa/short-tempo-transport-measurements.json']+[f'edit/unbranded/{n}.mp4' for n in ('short-01-v2','short-02-v2','part-1','part-2')]
     return queue_automatic(root,m,state,statepath,'audit_short_encoded_transport',{'encoded_source_bindings':{n:digest(root/n) for n in names}},enqueue,get_job)
   if not (root/'qa/encoded-long-audio-source-binding.json').exists():return queue_automatic(root,m,state,statepath,'audit_long_encoded_audio',{},enqueue,get_job)
   if not (root/'reviews/long-final-encoded-model.json').exists():return queue_automatic(root,m,state,statepath,'review_long_encoded',{},enqueue,get_job)
   if not (root/'reviews/shorts-final-encoded-technical.json').exists():return queue_automatic(root,m,state,statepath,'review_shorts_encoded',{},enqueue,get_job)
   thumb=read(root/'review-package/thumbnail-brief.json');art=root/thumb['art']
   if not thumb.get('semantic_features_evidence'):return queue_automatic(root,m,state,statepath,'review_thumbnail_brief',{},enqueue,get_job)
   if not art.exists():return queue_automatic(root,m,state,statepath,'thumbnail_art',{},enqueue,get_job)
   if thumb['semantic_features_evidence'].get('visual_review_approved') is not True:return queue_automatic(root,m,state,statepath,'review_thumbnail_art',{},enqueue,get_job)
   if not (root/'publishing/thumbnails/thumbnail-golden-blue-v2.jpg').exists():return queue_automatic(root,m,state,statepath,'thumbnails',{},enqueue,get_job)
   if not (root/'reviews/thumbnail-creative-qc.json').exists():return queue_automatic(root,m,state,statepath,'review_thumbnail_encoded',{},enqueue,get_job)

   if not (root/'qa/v4-short-covers.json').exists():return queue_automatic(root,m,state,statepath,'model_encoded_covers',{},enqueue,get_job)

   if not (root/'publishing/seo.json').exists():
    try:
     from .packaging import _reviewed_copy
     if _reviewed_copy(root,m,read(root/'review-package/metadata-brief.json')) is None:return queue_automatic(root,m,state,statepath,'measured_metadata_copy',{},enqueue,get_job)
    except (Blocked,FileNotFoundError,KeyError):return queue_automatic(root,m,state,statepath,'measured_metadata_copy',{},enqueue,get_job)
    action='metadata'
   elif not (root/'publishing/package.json').exists():action='assemble'
   elif not (root/'runtime/floor12-naad-audit.json').exists():
    action='audit'
    # A private-only continuation owns its later explicit ECHO packet.
    # Do not let the legacy standalone audit dispatch public-capable Shorts.
    if (root/'reviews/private-upload-standing-intent.json').exists():extra={'private_delivery_only':True}
   else:
    intent=root/'reviews/private-upload-standing-intent.json'
    if not intent.exists():return pause('QUALITY_PACKAGE_READY_RELEASE_AUTH_OR_OPERATOR_REVIEW_REQUIRED')
    authorization=root/'runtime/owner-private-upload-authorization.json'
    if not authorization.exists():return queue_automatic(root,m,state,statepath,'authorize_private_delivery',{'intent_sha256':digest(intent)},enqueue,get_job)
    receipt=root/'publishing/private-delivery-receipt.json'
    if receipt.exists() and read(receipt).get('status')=='PRIVATE_PREVIEWS_READY':return pause('PRIVATE_PREVIEWS_READY_PUBLIC_AUTHORIZATION_GATE_UNCHANGED')
    return queue_automatic(root,m,state,statepath,'private_delivery',{'authorization_sha256':digest(authorization)},enqueue,get_job)
 return queue_automatic(root,m,state,statepath,action,extra,enqueue,get_job)

def queue_automatic(root,m,state,statepath,action,extra,enqueue,get_job):
 from .core import fingerprint
 inputs=render_inputs(root)
 key=action+':'+fingerprint({'inputs':inputs,'payload':extra})
 row=state['requests'].get(key)
 if row:
  job=get_job(row['head']);result=job.get('result') or '{}';result=json.loads(result) if isinstance(result,str) else result
  if job['status']=='completed' and result.get('handed_to'):job=get_job(result['handed_to']['job_id'])
  if job['status']=='blocked':
   pending=root/'runtime/provider-continuations'/(job['id']+'.json')
   if pending.exists() and read(pending).get('consumption_job_id'):job=get_job(read(pending)['consumption_job_id'])
  if action=='proof' and job['status']=='completed':write(root/'qa/automatic-render-proof.json',{'status':'ACTUAL_REGISTERED_PROOF_COMPLETE_NOT_MODEL_CERTIFICATION','inputs':inputs,'actual_job_id':job['id']})
  state.update(status='WAITING_REGISTERED_ACTION' if job['status'] in ('reserved','running','queued') else 'REVIEW_REGISTERED_ACTION_RESULT',actual_job_id=job['id']);write(statepath,state);return state
 payload={'brand':'shloka_by_shloka','channel_id':m['channel_id'],'root':str(root.resolve()),'mission_id':m['mission_id'],'action':action,'execution_lane':'shloka_daemon_v1',**extra}
 job=enqueue('helios',json.dumps(payload,ensure_ascii=False),mode='execute',reserved=True,dedupe_key='shloka:auto-production:'+m['mission_id']+':'+key)
 state['requests'][key]={'head':job['id'],'action':action};state.update(status='REGISTERED_ACTION_QUEUED',actual_job_id=job['id']);write(statepath,state);return state


def render_inputs(root):
 from .continuation import bindings
 values=bindings(root)
 for key in ('edit/unbranded/short-01-v2.mp4','edit/unbranded/short-02-v2.mp4'):values.pop(key,None)
 for key in ('edit/v2/word-marker-atlas.json','reviews/portrait-framing.json','edit/v2/editorial-profile.json'):
  if (root/key).exists():values[key]=digest(root/key)
 return values

def model_covers(root,payload=None):
 root=Path(root);m=read(root/'mission.json');r=read(root/'reviews/shorts-final-encoded-technical.json')
 if r.get('approved') is not True or not r.get('provider_job_id') or (m.get('native_image_review_required') and r.get('gold_word_marker_visible') is not True):raise Blocked('Actual encoded model/gold review required')
 if r['source_binding']['plan_sha256']!=digest(root/'edit/v2/vocals-first-plan.json') or r['source_binding']['hook_package_sha256']!=digest(root/'review-package/devotional-emotion-hooks.json'):raise Blocked('Model cover review source changed')
 from .shorts_delivery import enrollment
 enrollment(root,required=True)
 specs=[]
 for n,row in enumerate(r['outputs'],1):
  movie=root/f'edit/unbranded/short-0{n}-v2.mp4'
  if row['sha256']!=digest(movie):raise Blocked('Encoded review media changed')
  p=root/f'reviews/model-short{n}-cover-admission.json';write(p,{'status':'VISUAL_PASS','reviewer':r['reviewer'],'media_sha256':row['sha256'],'source_model_review_sha256':digest(root/'reviews/shorts-final-encoded-technical.json'),'scope':r['scope'],'human_owner_approval_claimed':False})
  specs.append({'path':str(p.relative_to(root)),'sha256':digest(p)})
 from .short_v4_package import covers
 return covers(root,{'owner_style_approved':True,'style_authorization_basis':'Existing standing enrolled owner strategy, not a fresh owner image approval','protected_long_sha256':digest(root/'edit/unbranded/master.mp4'),'protected_thumbnail_sha256':digest(root/'publishing/thumbnails/thumbnail-golden-blue-v2.jpg'),'plan_sha256':digest(root/'edit/v2/vocals-first-plan.json'),'encoded_reviews':specs})


def thumbnail_review(root,payload):
 root=Path(root);phase=payload.get('phase','final');history=root/'qa/thumbnail-semantic-history.json'
 if not history.exists():
  snapshots=root/'qa/current-thumbnail-history-sources';snapshots.mkdir(parents=True,exist_ok=True);rows=[]
  import shutil
  for previous in sorted(root.parent.glob('shloka-daily-*'),reverse=True):
   if previous==root:continue
   receipts=[previous/'publishing'/name for name in ('public-release-long-receipt.json','public-release-receipt.json','manual-public-upload-receipt.json')]
   published=any(p.exists() and (read(p).get('published') is True or read(p).get('status') in ('PUBLISHED_LONG_PUBLIC','PUBLISHED_PUBLIC')) for p in receipts)
   if not published:continue
   pointer=previous/'publishing/current-long-thumbnail.json'
   source=Path(read(pointer)['thumbnail_path']) if pointer.exists() else previous/'publishing/thumbnails/thumbnail-golden-blue-v2.jpg'
   if not source.exists():continue
   if pointer.exists() and digest(source)!=read(pointer)['thumbnail_sha256']:raise Blocked('Current published thumbnail pointer changed')
   target=snapshots/(previous.name+'-'+digest(source)[:12]+'.jpg')
   if not target.exists():shutil.copy2(source,target)
   rows.append({'mission_id':previous.name,'art_path':str(target),'art_sha256':digest(target),'source_path':str(source),'feature_origin':'ACTUAL_CURRENT_SELECTED_ARTIFACT_NOT_VISUAL_REVIEW'})
   if len(rows)==5:break
  if len(rows)!=5:raise Blocked('Five current published thumbnail sources required for actual semantic review')
  write(history,{'recent':rows})
 from .thumbnail_review_provider import review
 result=review(root,{**payload,'phase':phase})
 adapter=Path(result['semantic_brief_path'])
 if digest(adapter)!=result['semantic_brief_sha256']:raise Blocked('Observed semantic adapter changed')
 brief=read(adapter);write(root/'review-package/thumbnail-brief.json',brief)
 manifest=root/'publishing/thumbnails/golden-blue-thumbnail-manifest.json'
 if manifest.exists() and phase=='final':
  value=read(manifest);value['creative']=brief;write(manifest,value)
 return result


def server_ready(root,role,state,path,index):
 """Bounded read-only processing/caption poll, never another upload/model request."""
 import time
 row=state.setdefault('server_wait',{}).setdefault(str(index),{'attempts':0,'next_poll':0})
 if time.time()<row['next_poll']:return False
 if row['attempts']>=20:state.update(status='SERVER_PROCESSING_REVIEW_REQUIRED',stage=index);write(path,state);return False
 row.update(attempts=row['attempts']+1,next_poll=time.time()+30)
 from .publishing import client
 module,access,_,channel=client(root);receipt=read(root/f'publishing/private-upload-{role}-receipt.json');items=receipt['items'];ids=[x['video_id'] for x in items]
 if receipt['channel_id']!=channel['id'] or len(set(ids))!=len(items):raise Blocked('Processing wait current channel/video binding changed')
 data=module._json('https://www.googleapis.com/youtube/v3/videos?part=snippet,status,processingDetails&id='+','.join(ids),headers={'Authorization':'Bearer '+access});videos=data.get('items') or []
 ready=len(videos)==len(ids) and all(v['id'] in ids and v['snippet']['channelId']==channel['id'] and v['status']['privacyStatus']=='private' and v.get('processingDetails',{}).get('processingStatus')=='succeeded' for v in videos)
 if ready and role=='long':
  captions=module._json('https://www.googleapis.com/youtube/v3/captions?part=snippet&videoId='+ids[0],headers={'Authorization':'Bearer '+access}).get('items') or []
  ready=any(c.get('snippet',{}).get('language')=='hi' and c['snippet'].get('status')=='serving' for c in captions)
 state.update(status='SERVER_READY' if ready else 'WAITING_READONLY_SERVER_PROCESSING',stage=index);write(path,state);return ready


def source_hold_allows(root,mission,hold,step):
 """Only source-bound readonly QA and its verified resolution can run under hold."""
 if step.get('action') not in {'native_image_review','review_daily_canonical_reference','resolve_canonical_source_hold'}:return False
 source=Path(root)/mission['scenes'][0]['image'];sha=digest(source);payload=step.get('payload',{})
 adoption=Path(root)/'reviews/focused-canonical-adoption.json'
 return (hold.get('selected_candidate_sha256')==sha and payload.get('image_sha256')==sha
         and (step['action']!='native_image_review' or payload.get('image')==mission['scenes'][0]['image'])
         and adoption.exists() and hold.get('adoption_receipt_sha256')==digest(adoption)
         and read(adoption).get('candidate_sha256')==sha)
