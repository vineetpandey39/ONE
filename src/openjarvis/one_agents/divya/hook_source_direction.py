"""Source-bound pre-generation framing directions for declared Short hook seeds."""
from pathlib import Path
from .core import read,write,digest,fingerprint,require_review,mission_lock,artifact,Blocked
VERSION='short-hook-native-headroom-v1'
INSTRUCTION=' SHORT HOOK SOURCE FRAMING: Preserve this scene action, pose, setting and canonical identity, not the reference scale/background. Genuinely widen/recompose the continuous environment: highest crown/hair/ear silhouette20–25percent BELOW native top; principal deity lower-middle about65–70percent image height, feet inside94percent. Keep full face/crown/ears, connected limbs and story props; no blank header, padding, matte, inset, blur strip or border. Natural sky/architecture/foliage above the deity; do not turn all scenes into the same pose.'

REFINED_INSTRUCTION=INSTRUCTION.replace('silhouette20–25percent BELOW native top; principal deity lower-middle about65–70percent image height', 'silhouette25–30percent BELOW native top, targeting30percent continuous environmental headroom; principal deity lower-middle about55–60percent image height')

def prepare_scene(scene):
 if scene.get('short_hook_headroom_refinement')=='observed-undershoot-v2':
  if REFINED_INSTRUCTION.strip() not in scene['prompt']:raise Blocked('Refined headroom source marker/prompt mismatch')
  return scene
 if scene.get('short_hook_headroom_seed') is not True:return scene
 return {**scene,'prompt':scene['prompt'] if INSTRUCTION.strip() in scene['prompt'] else scene['prompt']+INSTRUCTION}

def apply(root,payload=None):
 from .worker import lyrics_binding
 root=Path(root).resolve();payload=payload or {}
 with mission_lock(root):
  receiptpath=root/'qa/hook-source-direction.json'
  if receiptpath.exists():
   prior=read(receiptpath)
   if prior.get('payload_sha256')!=fingerprint(payload):raise Blocked('Framing amendment already applied; no repeated mutation')
   m=read(root/'mission.json');table={s['id']:s for s in m['scenes']}
   if any(fingerprint(table[r['scene_id']]['prompt'])!=r['amended_prompt_sha256'] for r in prior['rows']):raise Blocked('Amended source changed')
   return prior
  missionpath=root/'mission.json';m=read(missionpath);require_review(root,'lyrics',lyrics_binding(m))
  if payload.get('mission_sha256')!=digest(missionpath):raise Blocked('Current mission source changed')
  ids=payload.get('scene_ids')
  if ids is None:ids=[s['id'] for s in m['scenes'] if s.get('short_hook_headroom_seed') is True]
  if not ids or len(ids)!=len(set(ids)):raise Blocked('Explicit unique eligible seed directions required')
  if root.name=='shloka-daily-2026-12-22' and not set(ids)<=set('scene-'+n for n in ('09','11','12','17','18','19','20','21','23','24')):raise Blocked('Outside current episode approved ungenerated seed scope')
  table={s['id']:s for s in m['scenes']};rows=[]
  preserved={str(artifact(root,s['image'])):digest(artifact(root,s['image'])) for s in m['scenes'] if artifact(root,s['image']).is_file()}
  for sid in ids:
   scene=table.get(sid)
   if not scene or not set(scene.get('lyric_roles',[]))&{'antara','mukhda'} or not scene.get('source_story_relevance'):raise Blocked('Seed lacks source-story role evidence')
   target=artifact(root,scene['image'])
   if target.exists() or target.with_suffix('.json').exists():raise Blocked('Only ungenerated assets may be amended')
   before=fingerprint(scene['prompt'])
   if payload.get('expected_prompt_sha256',{}).get(sid)!=before:raise Blocked('Source story prompt changed before framing direction')
   ref=artifact(root,scene.get('reference_image',''))
   if not ref.is_file():raise Blocked('Canonical reference source unavailable')
   preserved[str(ref)]=digest(ref)
   request={'prompt':scene['prompt'],'reference_sha256':digest(ref)}
   config=read(root/'config.json')
   if not scene.get('force_reference_image') and config.get('image_context_url'):request['context_url']=config['image_context_url']
   marker='DIVYA-'+fingerprint(request)[:16]
   if list((root/'runtime/providers').glob(marker+'*.json')):raise Blocked('Scene already submitted or pending; preserve original provider request')
   for plan in (root/'runtime/providers').glob('*plan.json'):
    if any(c.get('filename')==target.name for c in read(plan).get('calls',[])):raise Blocked('Scene belongs to an existing provider batch')
   updated=prepare_scene({**scene,'short_hook_headroom_seed':True})
   rows.append({'scene_id':sid,'original_prompt_sha256':before,'amended_prompt_sha256':fingerprint(updated['prompt']),'image':scene['image'],'native_geometry_verified':False});table[sid]=updated
  archive=root/'lineage/short-hook-direction-before-v1';archive.mkdir(parents=True,exist_ok=False)
  (archive/'mission.json').write_bytes(missionpath.read_bytes())
  before_sha=digest(missionpath);bible_sha=fingerprint(m.get('visual_consistency_bible'))
  m['scenes']=[table[s['id']] for s in m['scenes']]
  if any(digest(Path(p))!=h for p,h in preserved.items()):raise Blocked('Existing assets/reference changed')
  write(missionpath,m)
  receipt={'status':'SHORT_SEED_HEADROOM_DIRECTIONS_APPLIED_NATIVE_QC_PENDING','version':VERSION,'payload_sha256':fingerprint(payload),'mission_before_sha256':before_sha,'mission_after_sha256':digest(missionpath),'before_mission_path':str((archive/'mission.json').relative_to(root)),'original_bible_sha256':bible_sha,'preserved_assets':preserved,'rows':rows,'image_or_encoded_approval_claimed':False,'new_provider_calls':0}
  write(receiptpath,receipt);return receipt


def refine(root,payload):
 root=Path(root).resolve()
 with mission_lock(root):
  priorpath=root/'qa/hook-source-direction.json';prior=read(priorpath)
  if payload.get('prior_direction_receipt_sha256')!=digest(priorpath):raise Blocked('Prior framing direction changed')
  rp=root/'qa/hook-source-direction-refinement.json';mp=root/'mission.json';m=read(mp);table={s['id']:s for s in m['scenes']}
  if rp.exists():
   saved=read(rp)
   if saved.get('payload_sha256')!=fingerprint(payload) or any(fingerprint(table[r['scene_id']]['prompt'])!=r['amended_prompt_sha256'] for r in saved['rows']):raise Blocked('Refinement already applied or selected prompt changed')
   return saved
  if payload.get('mission_sha256')!=digest(mp):raise Blocked('Current refinement mission changed')
  ep=artifact(root,payload['evidence_path'])
  if digest(ep)!=payload.get('evidence_sha256'):raise Blocked('Observed undershoot evidence changed')
  evidence=read(ep);observed=next((r for r in evidence.get('rows',[]) if r.get('scene_id')=='scene-17'),{})
  selected=table.get('scene-17',{})
  if not observed.get('actual_full_native_viewed') or observed.get('selected_image')!=selected.get('image') or observed.get('image_sha256')!=digest(artifact(root,selected.get('image',''))) or not 0<=observed.get('estimated_deity_crown_top_fraction',1)<.20:raise Blocked('Actual selected source undershoot evidence required')
  ids=payload.get('scene_ids',[]);allowed={'scene-'+n for n in ('18','19','20','21','23','24')}
  if root.name!='shloka-daily-2026-12-22' or not ids or len(ids)!=len(set(ids)) or not set(ids)<=allowed:raise Blocked('Refinement outside current approved seed scope')
  priorrows={r['scene_id']:r for r in prior.get('rows',[])};priorids=set(priorrows);rows=[]
  for sid in ids:
   scene=table.get(sid,{})
   if sid not in priorids or scene.get('short_hook_headroom_seed') is not True or scene['prompt'].count(INSTRUCTION)!=1 or scene.get('short_hook_headroom_refinement'):raise Blocked('Only original v1 seeds may be refined')
   if payload.get('expected_prompt_sha256',{}).get(sid)!=fingerprint(scene['prompt']) or priorrows[sid]['amended_prompt_sha256']!=fingerprint(scene['prompt']):raise Blocked('Seed prompt changed from v1 direction')
   target=artifact(root,scene['image']);ref=artifact(root,scene['reference_image'])
   if target.exists() or target.with_suffix('.json').exists():raise Blocked('Generated source cannot be refined')
   request={'prompt':scene['prompt'],'reference_sha256':digest(ref)};config=read(root/'config.json')
   if not scene.get('force_reference_image') and config.get('image_context_url'):request['context_url']=config['image_context_url']
   if list((root/'runtime/providers').glob('DIVYA-'+fingerprint(request)[:16]+'*.json')):raise Blocked('Pending source cannot be refined')
   for plan in (root/'runtime/providers').glob('*plan.json'):
    if any(c.get('filename')==target.name for c in read(plan).get('calls',[])):raise Blocked('Pending batch source cannot be refined')
   newprompt=scene['prompt'].replace(INSTRUCTION,REFINED_INSTRUCTION)
   rows.append({'scene_id':sid,'original_prompt_sha256':fingerprint(scene['prompt']),'amended_prompt_sha256':fingerprint(newprompt),'reference_sha256':digest(ref),'image':scene['image']})
   table[sid]={**scene,'prompt':newprompt,'short_hook_headroom_refinement':'observed-undershoot-v2'}
  archive=root/'lineage/short-hook-direction-refinement-v2';archive.mkdir(parents=True,exist_ok=False);(archive/'mission-before.json').write_bytes(mp.read_bytes());(archive/'prior-direction.json').write_bytes(priorpath.read_bytes());(archive/'undershoot-evidence.json').write_bytes(ep.read_bytes())
  before=digest(mp);m['scenes']=[table[s['id']] for s in m['scenes']];write(mp,m)
  result={'status':'OBSERVED_SHORT_SEED_REFINEMENT_APPLIED_NATIVE_QC_PENDING','version':'observed-undershoot-v2','payload_sha256':fingerprint(payload),'mission_before_sha256':before,'mission_after_sha256':digest(mp),'prior_direction_receipt_sha256':digest(priorpath),'evidence_sha256':digest(ep),'rows':rows,'history':str(archive.relative_to(root)),'new_provider_calls':0,'native_geometry_verified':False}
  write(rp,result);return result
