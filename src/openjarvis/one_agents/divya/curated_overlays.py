"""Bind curated scene effect directions to actual approved sources; no visual PASS."""
from pathlib import Path
from .core import read,write,digest,Blocked,mission_lock

def validate_rows(mission,proposal):
 from .scene_overlays import SUPPORTED_LAYERS
 rows=proposal.get('rows') or [];scenes=mission['scenes']
 if len(rows)!=len(scenes) or len({x.get('scene_id') for x in rows})!=len(rows):raise Blocked('Complete unique selected scene IDs required')
 table={x['scene_id']:x for x in rows}
 for s in scenes:
  row=table.get(s['id'])
  if not row or row.get('semantic_evidence')!=s.get('overlay_context'):raise Blocked('Curated scene narrative/context changed')
  layers=row.get('proposed_layers')
  if not isinstance(layers,list) or not 2<=len(layers)<=3 or len(set(layers))!=len(layers) or not set(layers)<=SUPPORTED_LAYERS:raise Blocked('Two or three distinct supported scene layers required')
 return table

def apply(root,payload):
 import numpy as np
 from PIL import Image
 from .scene_overlays import spec,rgba
 from .native_image_review import require_all
 root=Path(root);relative=Path(payload.get('proposal_path','qa/scene-overlay-plan-proposal.json'))
 if relative.is_absolute() or '..' in relative.parts or not relative.parts or relative.parts[0]!='qa':raise Blocked('Curated proposal must be episode qa artifact')
 path=root/relative
 if payload.get('proposal_sha256')!=digest(path):raise Blocked('Curated proposal hash changed')
 proposal=read(path);m=read(root/'mission.json');table=validate_rows(m,proposal)
 native=require_all(root);framingpath=root/'reviews/portrait-framing.json';framing=read(framingpath);annotations={x['image']:x for x in framing['images']};updates=[];records=[]
 for scene in m['scenes']:
  image=root/scene['image'];sha=digest(image);a=annotations.get(scene['image'])
  if not a or a.get('image_sha256')!=sha:raise Blocked('Actual selected overlay source/ROI not reviewed')
  if not a.get('protected_regions'):raise Blocked('All observed head masks required')
  with Image.open(image) as im:width,height=im.size
  candidate={**scene,'overlay_layers':table[scene['id']]['proposed_layers'],'overlay_face_regions':a['protected_regions']}
  config=spec(candidate);frame=rgba(0.,candidate,size=(320,180))
  # Source-only rendering demonstrates a nonempty technical effectbank, not encoded visibility.
  arrays=frame if isinstance(frame,tuple) else (frame,)
  if not any(np.asarray(x).size and np.any(np.asarray(x)) for x in arrays):raise Blocked('Curated scene effectbank frame0 unexpectedly empty')
  updates.append(candidate);records.append({'scene_id':scene['id'],'image':scene['image'],'image_sha256':sha,'layers':candidate['overlay_layers'],'protected_regions':a['protected_regions'],'native_size':[width,height],'frame0_bank_nonempty':True,'actual_encoded_visibility_verified':False,'semantic_basis':'Approved scene overlay_context narrative; actual encoded effect placement still requires review'})
 with mission_lock(root):
  current=read(root/'mission.json')
  if current!=m or digest(path)!=payload['proposal_sha256'] or any(digest(root/x['image'])!=x['image_sha256'] for x in records):raise Blocked('Mission/proposal/source changed during curated binding')
  current['scenes']=updates;write(root/'mission.json',current)
 result={'status':'CURATED_SOURCE_BOUND_OVERLAYS_APPLIED_ENCODED_PROOF_REQUIRED','proposal_sha256':digest(path),'portrait_review_sha256':digest(framingpath),'native_model_manifest_sha256':native.get('selected_manifest_sha256'),'mission_sha256':digest(root/'mission.json'),'scenes':records,'all_selected_sources_bound':True,'visual_or_human_approval_claimed':False,'new_provider_calls':0}
 write(root/'qa/curated-scene-overlay-adoption.json',result);return result