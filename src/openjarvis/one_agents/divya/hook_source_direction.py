"""Source-bound pre-generation framing directions for declared Short hook seeds."""
from pathlib import Path
from .core import read,write,digest,fingerprint,require_review,mission_lock,artifact,Blocked
VERSION='short-hook-native-headroom-v1'
INSTRUCTION=' SHORT HOOK SOURCE FRAMING: Preserve this scene action, pose, setting and canonical identity, not the reference scale/background. Genuinely widen/recompose the continuous environment: highest crown/hair/ear silhouette20–25percent BELOW native top; principal deity lower-middle about65–70percent image height, feet inside94percent. Keep full face/crown/ears, connected limbs and story props; no blank header, padding, matte, inset, blur strip or border. Natural sky/architecture/foliage above the deity; do not turn all scenes into the same pose.'

def prepare_scene(scene):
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
