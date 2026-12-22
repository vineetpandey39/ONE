"""Source-bound pre-generation framing directions for declared Short hook seeds."""
from pathlib import Path
from .core import read,write,digest,fingerprint,require_review,mission_lock,Blocked
VERSION='short-hook-native-headroom-v1'
INSTRUCTION=' SHORT HOOK SOURCE FRAMING: Preserve this scene action, pose, setting and canonical identity, not the reference scale/background. Genuinely widen/recompose the continuous environment: highest crown/hair/ear silhouette20–25percent BELOW native top; principal deity lower-middle about65–70percent image height, feet inside94percent. Keep full face/crown/ears, connected limbs and story props; no blank header, padding, matte, inset, blur strip or border. Natural sky/architecture/foliage above the deity; do not turn all scenes into the same pose.'

def prepare_scene(scene):
 if scene.get('short_hook_headroom_seed') is not True:return scene
 return {**scene,'prompt':scene['prompt'] if INSTRUCTION.strip() in scene['prompt'] else scene['prompt']+INSTRUCTION}

def apply(root,payload=None):
 from .worker import lyrics_binding
 root=Path(root);payload=payload or {}
 with mission_lock(root):
  m=read(root/'mission.json');require_review(root,'lyrics',lyrics_binding(m));ids=payload.get('scene_ids')
  if ids is None:
   ids=[]
   for role in ('antara','mukhda'):
    candidates=[s for s in m['scenes'] if role in s.get('lyric_roles',[])]
    if len(candidates)<6:raise Blocked('Six declared source-story hook candidates per role required')
    ids += [s['id'] for s in candidates[:6]]
   ids=list(dict.fromkeys(ids))
  if not ids or len(ids)!=len(set(ids)):raise Blocked('Explicit unique seed directions required')
  table={s['id']:s for s in m['scenes']};rows=[]
  for sid in ids:
   s=table.get(sid)
   if not s or (root/s['image']).exists():raise Blocked('Headroom amendment may only target ungenerated current sources')
   before=fingerprint(s['prompt']);expected=payload.get('expected_prompt_sha256',{}).get(sid,before)
   if before!=expected:raise Blocked('Source story prompt changed before framing direction')
   updated=prepare_scene({**s,'short_hook_headroom_seed':True});rows.append({'scene_id':sid,'original_prompt_sha256':before,'amended_prompt_sha256':fingerprint(updated['prompt']),'image':s['image'],'native_geometry_verified':False});table[sid]=updated
  m['scenes']=[table[s['id']] for s in m['scenes']];write(root/'mission.json',m)
  receipt={'status':'SHORT_SEED_HEADROOM_DIRECTIONS_APPLIED_NATIVE_QC_PENDING','version':VERSION,'rows':rows,'image_or_encoded_approval_claimed':False,'new_provider_calls':0};write(root/'qa/hook-source-direction.json',receipt);return receipt
