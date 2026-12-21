"""Reviewed, source-bound production stages executed by ONE, never chat scripts."""
import json
from pathlib import Path
from filelock import FileLock
from .core import read,write,digest,Blocked
ALLOWED={'review_daily_canonical_reference','daily_creative_package','adopt_daily_creative_package','portrait_framing_review','adopt_model_framing','moving_storyboard','music_plan','music_browser_prepare','music_browser_inspect','music_browser_generate','music_browser_download','music_versions_audit','approve_selected_music','premium_visual_brief','thumbnail_art','images','approve_premium_reference','native_image_review','shorts_plan','sequential_timing_candidate','adopt_caption_candidate','word_marker_prepare','apply_portrait_review','prepare_production_review','prepare_short_derivatives','proof','render_review','reframe_shorts','short_labels','thumbnails','shorts_encoded_covers','metadata','assemble','audit','long_publish','shorts_delivery'}

def advance(root,enqueue,get_job):
 root=Path(root).resolve();packet=root/'runtime/production-stage-admissions.json'
 if not packet.exists():return automatic(root,enqueue,get_job)
 with FileLock(str(root/'runtime/production-continuation.lock'),timeout=0):
  a=read(packet);m=read(root/'mission.json')
  if a.get('approved') is not True or not a.get('reviewer') or a.get('mission_id')!=m['mission_id'] or Path(a.get('root','')).resolve()!=root:raise Blocked('Reviewed current-mission stage admission required')
  path=root/'runtime/production-continuation.json';state=read(path) if path.exists() else {'admission_sha256':digest(packet),'steps':{}}
  if state['admission_sha256']!=digest(packet):raise Blocked('Stage admission changed; explicit reconciliation required')
  for i,step in enumerate(a.get('steps') or []):
   action=step['action']
   if action not in ALLOWED:raise Blocked('Unsupported production stage')
   if not step.get('bindings'):raise Blocked('Every stage requires reviewed source bindings')
   for name,h in step['bindings'].items():
    p=(root/name).resolve()
    if not p.is_relative_to(root) or digest(p)!=h:raise Blocked('Production stage source changed')
   row=state['steps'].setdefault(str(i),{})
   if row.get('status')=='COMPLETE':continue
   if row.get('head'):
    job=get_job(row['head']);seen=set()
    while job['id'] not in seen:
     seen.add(job['id']);status=job['status'];result=job.get('result') or '{}';result=json.loads(result) if isinstance(result,str) else result
     if status=='completed' and result.get('handed_to'):
      job=get_job(result['handed_to']['job_id']);continue
     if status=='blocked' and result.get('provider_pending'):
      pending=root/'runtime/provider-continuations'/(job['id']+'.json')
      if pending.exists() and read(pending).get('consumption_job_id'):
       job=get_job(read(pending)['consumption_job_id']);continue
      state.update(status='WAITING_EXISTING_PROVIDER_RESULT',stage=i);write(path,state);return state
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
   if not m.get('scenes'):return pause('WAITING_FRESH_REVIEWED_VISUAL_STORYBOARD')
   if not (root/'qa/music-timing-review.json').exists() or read(root/'qa/music-timing-review.json').get('automatic_render_allowed') is not True:
    if (root/'audio/local-transcript.json').exists() and not (root/'qa/caption-timing-candidate.json').exists():action='sequential_timing_candidate'
    else:return pause('WAITING_SEQUENTIAL_MEASURED_TIMING_REVIEW')
   if action:return queue_automatic(root,m,state,statepath,action,extra,enqueue,get_job)
   if not (root/'edit/v2/caption-cues.json').exists() or not (root/'edit/v2/beat-map.json').exists():return queue_automatic(root,m,state,statepath,'prepare_production_review',{'long_only':True},enqueue,get_job)
   if not (root/'qa/word-marker-consumer-admission.json').exists():return queue_automatic(root,m,state,statepath,'word_marker_prepare',{},enqueue,get_job)
   if not (root/'edit/v2/vocals-first-plan.json').exists():return queue_automatic(root,m,state,statepath,'shorts_plan',{},enqueue,get_job)
   if not (root/'qa/moving-storyboard-production.json').exists():return queue_automatic(root,m,state,statepath,'moving_storyboard',{},enqueue,get_job)
   if not (root/'edit/unbranded/qa.json').exists():return pause('WAITING_SOURCE_BOUND_RENDER_PROOF_ADMISSION')
   if not (root/'publishing/seo.json').exists():
    try:
     from .packaging import _reviewed_copy
     if _reviewed_copy(root,m,read(root/'review-package/metadata-brief.json')) is None:return pause('WAITING_CURRENT_REVIEWED_ARES_COPY')
    except (Blocked,FileNotFoundError,KeyError):return pause('WAITING_CURRENT_REVIEWED_ARES_COPY')
    action='metadata'
   elif not (root/'publishing/package.json').exists():action='assemble'
   elif not (root/'runtime/floor12-naad-audit.json').exists():action='audit'
   else:return pause('QUALITY_PACKAGE_READY_RELEASE_AUTH_OR_OPERATOR_REVIEW_REQUIRED')
 return queue_automatic(root,m,state,statepath,action,extra,enqueue,get_job)

def queue_automatic(root,m,state,statepath,action,extra,enqueue,get_job):
 from .core import fingerprint
 key=action+':'+fingerprint({'mission':digest(root/'mission.json'),'payload':extra})
 row=state['requests'].get(key)
 if row:
  job=get_job(row['head']);result=job.get('result') or '{}';result=json.loads(result) if isinstance(result,str) else result
  if job['status']=='completed' and result.get('handed_to'):job=get_job(result['handed_to']['job_id'])
  if job['status']=='blocked':
   pending=root/'runtime/provider-continuations'/(job['id']+'.json')
   if pending.exists() and read(pending).get('consumption_job_id'):job=get_job(read(pending)['consumption_job_id'])
  state.update(status='WAITING_REGISTERED_ACTION' if job['status'] in ('reserved','running','queued') else 'REVIEW_REGISTERED_ACTION_RESULT',actual_job_id=job['id']);write(statepath,state);return state
 payload={'brand':'shloka_by_shloka','channel_id':m['channel_id'],'root':str(root.resolve()),'mission_id':m['mission_id'],'action':action,'execution_lane':'shloka_daemon_v1',**extra}
 job=enqueue('helios',json.dumps(payload,ensure_ascii=False),mode='execute',reserved=True,dedupe_key='shloka:auto-production:'+m['mission_id']+':'+key)
 state['requests'][key]={'head':job['id'],'action':action};state.update(status='REGISTERED_ACTION_QUEUED',actual_job_id=job['id']);write(statepath,state);return state
