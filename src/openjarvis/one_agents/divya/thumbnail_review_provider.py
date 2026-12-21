"""Actual native/composed/mobile/history model review; no proposed features as facts."""
import json
from pathlib import Path
from .core import read,write,digest,fingerprint,artifact,Blocked
from .daily_lyrics_provider import _ready,DraftPending,DraftStopped
from .thumbnail_freshness import DIMENSIONS,_features
FLAGS=('native_anatomy_coherent','full_crown','all_faces_clear','no_face_text_overlap','large_hook','copy_zone_matches_brief','title_matches_song','mobile_readable','distinct_composition')

def validate(verdict,history):
 if any(type(verdict.get(k)) is not bool for k in FLAGS) or not verdict.get('explanation'):raise Blocked('Actual thumbnail verdict incomplete')
 if not all(verdict[k] for k in FLAGS):raise Blocked('Thumbnail actual visual HOLD: '+str(verdict['explanation']))
 current=_features(verdict.get('observed_features'));past=verdict.get('observed_history') or []
 if len(history)!=5 or len(past)!=5:raise Blocked('Five actual recent thumbnails required')
 for expected,row in zip(history,past):
  if row.get('art_sha256')!=expected['art_sha256'] or not row.get('evidence'):raise Blocked('Actual recent comparison binding missing')
  f=_features(row.get('features'));changed=[k for k in DIMENSIONS if f[k]!=current[k]]
  if len(changed)<3 or not any(k in changed for k in ('story_action','camera')):raise Blocked('Actual observed semantic repetition requires fresh concept')
 return current

def source_binding(root,payload):
 root=Path(root);manifest=read(root/'publishing/thumbnails/golden-blue-thumbnail-manifest.json');brief=read(root/'review-package/thumbnail-brief.json');art=artifact(root,payload.get('art_path') or manifest['creative']['art']);canonical=root/'publishing/thumbnails/thumbnail-golden-blue-v2.jpg';hp=root/payload.get('history_path','qa/thumbnail-semantic-history.json');history=read(hp).get('recent',[])[:5]
 if len(history)!=5:raise Blocked('Five source-native actual history images required')
 actual=[]
 for x in history:
  path=Path(x['art_path']);path=path if path.is_absolute() else root/path
  if digest(path)!=x['art_sha256']:raise Blocked('History thumbnail stale')
  actual.append({'path':str(path),'art_path':str(path),'art_sha256':digest(path),'mission_id':x.get('mission_id')})
 binding={'art_path':str(art),'art_sha256':digest(art),'canonical_thumbnail_sha256':digest(canonical),'manifest_sha256':digest(root/'publishing/thumbnails/golden-blue-thumbnail-manifest.json'),'brief_sha256':digest(root/'review-package/thumbnail-brief.json'),'mission_sha256':digest(root/'mission.json'),'history':actual}
 return binding,brief,canonical

def review(root,payload=None,*,provider=None):
 from PIL import Image
 root=Path(root);payload=payload or {}
 if payload.get('phase','final')!='final':return review_stage(root,payload,provider=provider)
 binding,brief,canonical=source_binding(root,payload);key=fingerprint(binding);work=root/'qa/thumbnail-model-review'/key[:24];response=work/'actual-response.json';checkpoint=work/'provider.json';intent=work/'intent.json';mobile=work/'mobile-160x90.png'
 if response.exists():record=read(response)
 else:
  _ready(Path('E:/ONE-Suite/data/cdp_session_status.json'))
  if intent.exists() and not checkpoint.exists():raise DraftStopped('Thumbnail review dispatch ambiguous; no duplicate')
  if checkpoint.exists() and read(checkpoint).get('terminal_status'):raise DraftStopped('Thumbnail provider terminal; no auto repeat')
  work.mkdir(parents=True,exist_ok=True)
  with Image.open(canonical) as im:im.resize((160,90),Image.Resampling.LANCZOS).save(mobile)
  begin='BEGIN_SHLOKA_THUMB_REVIEW_JSON';end='END_SHLOKA_THUMB_REVIEW_JSON'
  prompt=('Inspect attached ACTUAL source-native artwork, FINAL composed thumbnail,160x90 MOBILE render andFIVE recent actual thumbnails inthatorder. Ignoreproposedsemanticlabels; deriveobservedfeatures frompixels. No CTR/miracle/perfectanatomy/humanapprovalclaims. Title/song '+str(read(root/'mission.json').get('title'))+'. Actualcompositionbrief '+json.dumps(brief,ensure_ascii=False)+'. ReturnJSON between '+begin+' and '+end+' with true/false '+','.join(FLAGS)+', explanation, observed_features:{'+','.join(k+':"specific observed label"' for k in DIMENSIONS)+'}, observed_history:[{art_sha256:"exactprovided",features:{same seven dimensions},evidence:"actual observed details"} x5]. Nativeanatomymeans plausible connectedvisiblelegs/feet/hands/body, naturalhiddenjointsnotmissing. Completehair/crescent/ears andfaceclear. Requireboldlargecopy correctbriefside (right bydefault; honor explicitownercompositionoverride),titlefitsactualsong, nofaceoverlap, actual160x90legibility. Compareatleast3visuallydifferentdimensions includingstoryaction ORcamera againstEVERYrecentimage; palette-only/mirroringnotfresh. Anyuncertainfalse/HOLD. Historyhashes '+json.dumps(binding['history']))
  paths=[binding['art_path'],str(canonical),str(mobile)]+[x['path'] for x in binding['history']]
  steps=[{'action':'open_browser'},{'action':'open_tab','args':{'name':'shloka_thumbnail_review','url':'https://chatgpt.com/'}}]+[{'action':'upload_image_to_chatgpt','args':{'path':path,'as':'thumbnail_'+str(i)}} for i,path in enumerate(paths)]+[{'action':'ask_chatgpt','args':{'prompt':prompt,'expected_markers':[begin,end],'timeout_ms':240000,'as':'thumbnail_review'}}]
  if not intent.exists():
   try:
    with intent.open('x',encoding='utf-8') as f:json.dump({'binding':binding,'automatic_retry':False},f)
   except FileExistsError:raise DraftPending('Thumbnail review held by another actor',checkpoint)
  if provider is None:
   from openjarvis.one_agents.planexium_adapters import LaoDraft
   from openjarvis.tools.lao_orchestrator import LaoOrchestratorTool
   provider=LaoDraft(LaoOrchestratorTool(),'446427d7-5722-4d59-a487-8de321325cbc',(Path('E:/ONE-Suite/lao-robot/worker'),))
  try:result,job=provider.run('SHLOKA - actual thumbnail '+key[:16],steps,{},checkpoint,timeout=45)
  except TimeoutError as e:raise DraftPending('Thumbnail vision WAITING same checkpoint',checkpoint) from e
  except Exception as e:raise DraftStopped('Thumbnail review stopped/ambiguous; no fallback') from e
  raw=str(result.get('thumbnail_review') or '');write(work/'raw-response.json',{'job_id':job,'binding':binding,'raw_response':raw})
  from openjarvis.one_agents.planexium_adapters import _marked_json
  try:verdict=_marked_json(raw,begin,end)
  except Exception as e:raise DraftStopped('Malformed actual thumbnail response archived') from e
  record={'binding':binding,'job_id':job,'verdict':verdict,'mobile_sha256':digest(mobile)};write(response,record)
 current,_,_=source_binding(root,payload)
 if record.get('binding')!=binding or current!=binding or digest(mobile)!=record['mobile_sha256']:raise Blocked('Thumbnail actual proof/source changed')
 try:features=validate(record['verdict'],binding['history'])
 except Blocked:
  write(work/'hold.json',{'status':'THUMBNAIL_REVIEW_REQUIRED','binding':binding,'verdict':record['verdict'],'automatic_retry':False});raise
 reviewer='Dedicated Shloka ChatGPT actual native/composed/mobile/history model review';reference=str(response);history=[]
 for source,observed in zip(binding['history'],record['verdict']['observed_history']):history.append({**source,'features':observed['features'],'reviewer':reviewer,'review_reference':reference,'human_owner_approval_claimed':False})
 hp=root/'qa/model-thumbnail-semantic-history.json';write(hp,{'recent':history,'feature_origin':'MODEL_OBSERVED_ACTUAL_ATTACHED_IMAGES_NOT_PROPOSED'})
 semantic={**brief,'semantic_features':features,'semantic_features_evidence':{'art_path':binding['art_path'],'art_sha256':binding['art_sha256'],'reviewer':reviewer,'review_reference':reference,'visual_review_approved':True,'human_owner_approval_claimed':False,'feature_origin':'MODEL_OBSERVED_ACTUAL_NATIVE'},'freshness_history_path':str(hp)}
 bp=root/'qa/model-thumbnail-semantic-brief.json';write(bp,semantic)
 qc={'canonical_thumbnail_sha256':binding['canonical_thumbnail_sha256'],'native_art_sha256':binding['art_sha256'],'reviewer':reviewer,**{k:record['verdict'][k] for k in FLAGS},'binding':binding,'actual_response_sha256':digest(response),'provider_job_id':record['job_id'],'human_owner_approval_claimed':False,'semantic_brief_path':str(bp),'semantic_brief_sha256':digest(bp),'scope':'Actual model sampled native/composition/mobile and recent image comparison; not perfect anatomy or CTR guarantee'}
 write(root/'reviews/thumbnail-creative-qc.json',qc);return qc

def validate_stage(verdict,history,phase):
 if phase not in ('brief','art') or verdict.get('phase')!=phase:raise Blocked('Thumbnail review phase mismatch')
 if verdict.get('plan_supported') is not True or not verdict.get('explanation'):raise Blocked('Thumbnail plan/actual art requires review')
 if phase=='brief':
  if verdict.get('features_are_proposed') is not True:raise Blocked('Brief features must explicitly remain proposed')
  current=verdict.get('proposed_features')
 else:
  if verdict.get('actual_native_observed') is not True or any(verdict.get(k) is not True for k in ('native_anatomy_coherent','full_crown','all_faces_clear')):raise Blocked('Actual native artwork observation required')
  current=verdict.get('observed_features')
 # Same exact-history and diversity validation without pretending mobile pixels exist.
 proxy={**{k:True for k in FLAGS},'explanation':verdict['explanation'],'observed_features':current,'observed_history':verdict.get('observed_history')}
 return validate(proxy,history)

def review_stage(root,payload,*,provider=None):
 root=Path(root);phase=payload['phase']
 if phase not in ('brief','art'):raise Blocked('Unknown thumbnail phase')
 brief=read(root/'review-package/thumbnail-brief.json');hp=root/payload.get('history_path','qa/thumbnail-semantic-history.json');history=read(hp).get('recent',[])[:5]
 if len(history)!=5:raise Blocked('Five actual history images required before thumbnail generation')
 images=[]
 for h in history:
  path=Path(h['art_path']);path=path if path.is_absolute() else root/path
  if digest(path)!=h['art_sha256']:raise Blocked('Actual history source changed')
  images.append({'art_path':str(path),'art_sha256':digest(path),'mission_id':h.get('mission_id')})
 art=None
 if phase=='art':
  name=payload.get('art_path') or brief.get('art')
  if not name:raise Blocked('Actual native candidate path required')
  art=artifact(root,name)
 binding={'phase':phase,'brief_sha256':digest(root/'review-package/thumbnail-brief.json'),'mission_sha256':digest(root/'mission.json'),'history':images,'native_art_sha256':digest(art) if art else None};work=root/'qa/thumbnail-model-review'/(phase+'-'+fingerprint(binding)[:24]);response=work/'actual-response.json';checkpoint=work/'provider.json';intent=work/'intent.json'
 if response.exists():record=read(response)
 else:
  _ready(Path('E:/ONE-Suite/data/cdp_session_status.json'))
  if intent.exists() and not checkpoint.exists():raise DraftStopped('Thumbnail phase dispatch ambiguous; no duplicate')
  if checkpoint.exists() and read(checkpoint).get('terminal_status'):raise DraftStopped('Thumbnail phase terminal; no automatic repeat')
  work.mkdir(parents=True,exist_ok=True);begin='BEGIN_SHLOKA_THUMB_STAGE_JSON';end='END_SHLOKA_THUMB_STAGE_JSON'
  prompt=('Phase '+phase+'. Inspect FIVE attached ACTUAL recent thumbnails'+(' and attached actual NATIVE candidate artwork.' if art else '. New thumbnail does NOT exist: its concept below is explicitly PROPOSED, never observed.')+' Derive recent image features from actual pixels, not oldlabels. Checkatleast3semanticdimensionsdifferent includingcamera ORstoryaction vsEACHrecent. No CTR/perfectanatomy/humanapproval claims. ReturnJSON between '+begin+' and '+end+' {phase:"'+phase+'",plan_supported:true,explanation:"actual observations/proposal reasoning",'+('actual_native_observed:true,native_anatomy_coherent:true,full_crown:true,all_faces_clear:true,observed_features:' if art else 'features_are_proposed:true,proposed_features:')+'{'+','.join(k+':"specific label"' for k in DIMENSIONS)+'},observed_history:[{art_sha256:"exactprovided",features:{same7dimensions},evidence:"actual visible features"}x5]}. Uncertain/contradictoryflagfalse. Inart phasecheckactualconnectedvisiblelimbs, hands/feet/skin/crown/ears; naturalocclusionnotmissing. Proposedbrief '+json.dumps(brief,ensure_ascii=False)+';historyhashes '+json.dumps(images))
  paths=[x['art_path'] for x in images]+([str(art)] if art else [])
  steps=[{'action':'open_browser'},{'action':'open_tab','args':{'name':'shloka_thumbnail_'+phase,'url':'https://chatgpt.com/'}}]+[{'action':'upload_image_to_chatgpt','args':{'path':x,'as':'actual_'+str(i)}} for i,x in enumerate(paths)]+[{'action':'ask_chatgpt','args':{'prompt':prompt,'expected_markers':[begin,end],'timeout_ms':240000,'as':'stage_review'}}]
  if not intent.exists():
   try:
    with intent.open('x',encoding='utf-8') as f:json.dump({'binding':binding,'automatic_retry':False},f)
   except FileExistsError:raise DraftPending('Thumbnail phase held by another actor',checkpoint)
  if provider is None:
   from openjarvis.one_agents.planexium_adapters import LaoDraft
   from openjarvis.tools.lao_orchestrator import LaoOrchestratorTool
   provider=LaoDraft(LaoOrchestratorTool(),'446427d7-5722-4d59-a487-8de321325cbc',(Path('E:/ONE-Suite/lao-robot/worker'),))
  try:result,job=provider.run('SHLOKA - thumbnail '+phase+' '+fingerprint(binding)[:12],steps,{},checkpoint,timeout=45)
  except TimeoutError as e:raise DraftPending('Thumbnail phase WAITING same checkpoint',checkpoint) from e
  except Exception as e:raise DraftStopped('Thumbnail phase stopped/ambiguous') from e
  raw=str(result.get('stage_review') or '');write(work/'raw-response.json',{'binding':binding,'job_id':job,'raw_response':raw})
  from openjarvis.one_agents.planexium_adapters import _marked_json
  try:verdict=_marked_json(raw,begin,end)
  except Exception as e:raise DraftStopped('Malformed thumbnail phase response archived') from e
  record={'binding':binding,'job_id':job,'verdict':verdict};write(response,record)
 if record.get('binding')!=binding or binding['brief_sha256']!=digest(root/'review-package/thumbnail-brief.json') or binding['mission_sha256']!=digest(root/'mission.json') or (art and digest(art)!=binding['native_art_sha256']) or any(digest(Path(x['art_path']))!=x['art_sha256'] for x in images):raise Blocked('Thumbnail phase source binding stale')
 features=validate_stage(record['verdict'],images,phase);reviewer='Dedicated Shloka ChatGPT actual history'+('/native model review' if art else ' model observation and explicitly proposed concept');reference=str(response)
 recent=[{**x,'features':obs['features'],'reviewer':reviewer,'review_reference':reference,'human_owner_approval_claimed':False} for x,obs in zip(images,record['verdict']['observed_history'])];histpath=work/'observed-history.json';write(histpath,{'recent':recent,'feature_origin':'MODEL_OBSERVED_ACTUAL_HISTORY'})
 reference_art=art or Path(images[0]['art_path'])
 evidence={'art_path':str(reference_art),'art_sha256':digest(reference_art),'reviewer':reviewer,'review_reference':reference,'human_owner_approval_claimed':False,'features_are_proposed':phase=='brief','visual_review_approved':phase=='art','feature_origin':'MODEL_OBSERVED_ACTUAL_NATIVE' if art else 'EXPLICIT_PROPOSAL_REFERENCE_IS_HISTORY_NOT_CANDIDATE'}
 adapter={**brief,'semantic_features':features,'semantic_features_evidence':evidence,'freshness_history_path':str(histpath)};bp=work/'semantic-brief.json';write(bp,adapter)
 from .thumbnail_freshness import assess
 gate=assess(root,adapter,phase='candidate' if art else 'brief')
 receipt={'status':'THUMBNAIL_'+phase.upper()+'_MODEL_EVIDENCE_READY','phase':phase,'binding':binding,'semantic_brief_path':str(bp),'semantic_brief_sha256':digest(bp),'actual_response_sha256':digest(response),'provider_job_id':record['job_id'],'human_owner_approval_claimed':False,'features_are_proposed':phase=='brief','composed_mobile_qc_claimed':False,'freshness_gate':gate}
 write(work/'receipt.json',receipt);return receipt