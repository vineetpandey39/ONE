"""Adopt one actual focused edit only after source-attached qualified native QC."""
from pathlib import Path
from .core import read,write,digest,fingerprint,artifact,mission_lock,Blocked


def adopt(root,payload):
 from .native_image_review import validate
 from .hook_source_direction import prepare_scene
 from openjarvis.one_agents.planexium_adapters import _marked_json
 root=Path(root).resolve();number=payload.get('scene_number')
 if type(number) is not int or not 2<=number<=24:raise Blocked('Noncanonical focused scene number required')
 stem=f'focused-scene-{number:02d}';ep=root/f'reviews/{stem}-edit.json';ap=root/f'reviews/{stem}-adoption.json'
 with mission_lock(root):
  if digest(ep)!=payload.get('edit_receipt_sha256'):raise Blocked('Focused edit receipt changed')
  e=read(ep);candidate=e.get('candidate_scene',{});original=e.get('original_scene',{});sha=payload.get('candidate_sha256')
  if e.get('actual_provider_edit') is not True or e.get('mission_adopted') is not False or e.get('candidate_sha256')!=sha:raise Blocked('Actual unadopted provider edit required')
  source=artifact(root,original['image']);image=artifact(root,candidate['image'])
  if digest(source)!=e.get('source_sha256') or digest(image)!=sha or candidate.get('id')!=original.get('id') or original['id']!=f'scene-{number:02d}':raise Blocked('Focused source/image identity changed')
  side=read(image.with_suffix('.json'));request=side.get('request',{})
  if side.get('sha256')!=sha or not side.get('provider_job') or side.get('request_sha256')!=fingerprint(request) or request.get('reference_sha256')!=digest(source) or request.get('prompt')!=prepare_scene(candidate)['prompt']:raise Blocked('Actual focused edit provider lineage differs')
  checkpoint=root/'runtime/providers'/('DIVYA-'+fingerprint(request)[:16]+'.json')
  if read(checkpoint).get('job_id')!=side['provider_job']:raise Blocked('Focused edit provider checkpoint differs')
  qp=root/'qa/native-image-review'/(sha+'.review.json');q=read(qp);responsepath=artifact(root,q.get('provider_response_path',''));response=read(responsepath)
  if not responsepath.name.endswith('.response.json'):raise Blocked('Unexpected native response artifact name')
  rawpath=artifact(root,str(responsepath.relative_to(root)).removesuffix('.response.json')+'.raw.json');raw=read(rawpath)
  if q.get('focused_edit_receipt_sha256')!=digest(ep) or q.get('status')!='MODEL_NATIVE_REVIEW_PASS_QUALIFIED' or q.get('image')!=candidate['image'] or q.get('source_sha256')!=sha or q.get('human_owner_approval_claimed') is not False or digest(responsepath)!=q.get('response_sha256') or response.get('source_sha256')!=sha or response.get('job_id')!=q.get('provider_job_id') or response.get('verdict')!=q.get('verdict') or raw.get('source_sha256')!=sha or raw.get('job_id')!=q.get('provider_job_id'):raise Blocked('Fresh candidate native QC provenance required')
  verdict=_marked_json(raw.get('raw_response',''),'BEGIN_SHLOKA_NATIVE_REVIEW_JSON','END_SHLOKA_NATIVE_REVIEW_JSON')
  if verdict!=q['verdict']:raise Blocked('Native raw response differs from verdict')
  validate(verdict)
  mpath=root/'mission.json';m=read(mpath);matches=[i for i,s in enumerate(m['scenes']) if s.get('id')==original['id']]
  if len(matches)!=1:raise Blocked('Unique selected scene required')
  index=matches[0]
  if ap.exists():
   prior=read(ap)
   if prior.get('edit_receipt_sha256')!=digest(ep) or prior.get('candidate_sha256')!=sha or prior.get('native_review_sha256')!=digest(qp) or m['scenes'][index]!=prior['adopted_scene']:raise Blocked('Existing adoption or selected source changed')
   return prior
  if m['scenes'][index]!=original:raise Blocked('Original selected scene changed before adoption')
  # Candidate may change only actual image/edit provenance; story identity remains original.
  changeable={'image','prompt','reference_image','focused_edit_source_sha256','image_review_status'}
  if {k:v for k,v in candidate.items() if k not in changeable}!={k:v for k,v in original.items() if k not in changeable}:raise Blocked('Focused edit changed story/section semantics')
  updated={**candidate,'image_review_status':'MODEL_NATIVE_REVIEW_PASS_QUALIFIED'}
  archive=root/'lineage'/stem;archive.mkdir(parents=True,exist_ok=False)
  (archive/'mission-before.json').write_bytes(mpath.read_bytes());(archive/'edit-receipt.json').write_bytes(ep.read_bytes())
  before=digest(mpath);m['scenes'][index]=updated;write(mpath,m)
  result={'status':'FOCUSED_SCENE_NATIVE_QUALIFIED_ADOPTED','scene_number':number,'source_sha256':digest(source),'candidate_sha256':sha,'edit_receipt_sha256':digest(ep),'provider_job_id':side['provider_job'],'native_review_sha256':digest(qp),'native_response_sha256':digest(responsepath),'native_raw_sha256':digest(rawpath),'mission_before_sha256':before,'mission_after_sha256':digest(mpath),'adopted_scene':updated,'history':str(archive.relative_to(root)),'new_provider_calls':0,'human_owner_image_approval_claimed':False}
  write(ap,result);return result
