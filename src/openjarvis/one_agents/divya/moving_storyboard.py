"""Source-observed framing adoption and section-relevant moving raw Shorts."""
import math
from pathlib import Path
from .core import read,write,digest,Blocked,mission_lock

def adopt_framing(root,payload=None):
 root=Path(root)
 from .portrait_review_provider import assemble
 review=assemble(root);rows={x['image']:x for x in review['images']}
 with mission_lock(root):
  m=read(root/'mission.json')
  if m.get('native_image_review_required') is not True:raise Blocked('Existing missions are not auto-reframed')
  from .source_extent_guard import observed_fullframe_sources
  extents=observed_fullframe_sources(root,m)
  for scene in m['scenes']:
   row=rows[scene['image']]
   if digest(root/scene['image'])!=row['image_sha256']:raise Blocked('Observed framing source changed')
  for scene in m['scenes']:
   row=rows[scene['image']];tight=row['head_bounds'][1]<.10 or scene.get('id') in extents
   scene.update(reviewed_source_face_regions=row['protected_regions'],overlay_face_regions=row['protected_regions'],landscape_preserve_full_frame=tight,landscape_max_zoom=1.0 if tight else 1.04,safe_landscape_deity_camera=True)
  write(root/'mission.json',m)
 result={'status':'OBSERVED_FRAMING_ADOPTED','reviewer':review['reviewer'],'portrait_review_sha256':digest(root/'reviews/portrait-framing.json'),'mission_sha256':digest(root/'mission.json'),'human_owner_approval_claimed':False}
 if extents:
  result['essential_source_extent_review_sha256']=digest(root/'qa/landscape-essential-extent-observations.json')
  write(root/'qa/landscape-essential-extent-adoption.json',{'status':'SOURCE_BOUND_FULL_FRAME_FLAGS_APPLIED_NOT_ENCODED_QC','observations_sha256':result['essential_source_extent_review_sha256'],'scene_ids':list(extents),'mission_sha256':result['mission_sha256'],'actual_encoded_qc_claimed':False})
 write(root/'reviews/framing-model-adoption.json',result);return result

def build(root,payload=None):
 root=Path(root);m=read(root/'mission.json');path=root/'edit/v2/vocals-first-plan.json';plan=read(path)
 if plan.get('local_derivative_sources'):raise Blocked('Derived plans require their explicit source-admission rebinding')
 from .short_render_source import validate_plan
 validate_plan(root)
 from .portrait_story_motion import geometry,require_storyboard_policy
 from PIL import Image
 annotations={r['image']:r for r in read(root/'reviews/portrait-framing.json')['images']};cues=read(root/'edit/v2/caption-cues.json');cursor=0;sectionmap=[]
 for i,section in enumerate(m['sections']):
  sectionmap.append((i,cursor,cursor+len(section['lines']),section['name']));cursor+=len(section['lines'])
 for cut in plan['shorts']:
  indices=[i for i,c in enumerate(cues) if c['end']>cut['start'] and c['start']<cut['end']]
  sections={i for i,a,b,_ in sectionmap if indices and a<=indices[0]<b}
  duration=float(cut['end']-cut['start']);count=max(math.ceil(duration/3.4),math.ceil(duration/4));step=duration/count
  candidates=[]
  for scene in m['scenes']:
   row=annotations.get(scene['image']);relevance=set(scene.get('lyric_section_ids') or [])
   if not sections.intersection(relevance) or not row or not row.get('portrait_eligible'):continue
   if digest(root/scene['image'])!=row['image_sha256']:raise Blocked('Observed storyboard source changed')
   if not row.get('protected_regions'):raise Blocked('Observed protection regions required')
   candidates.append((scene,row))
  chosen=[]
  direction=m.get('reviewed_portrait_shots',{}).get(cut['id'])
  if direction is not None and len(direction)!=count:raise Blocked('Shot direction must cover the exact planned shot count')
  for i in range(count):
   available=[x for x in candidates if x[1]['image_sha256'] not in {a[1]['image_sha256'] for a in chosen} and (i*step>=10 or x[1].get('hook_headroom_eligible'))]
   if not available:raise Blocked('Insufficient distinct section-relevant observed head-safe sources; creative review required')
   if direction is None:
    chosen.append(available[0])
   else:
    spec=direction[i]
    matches=[pair for pair in available if pair[0]['image']==spec['image'] and pair[1]['image_sha256']==spec['image_sha256']]
    if len(matches)!=1:raise Blocked('Reviewed shot missing, repeated, irrelevant or lacks headroom')
    scene,row=matches[0]
    if 'focus_region_index' in spec:
     from .portrait_story_motion import shot_head_bounds
     row={**row,'head_bounds':shot_head_bounds(spec,row),'focus_region_index':spec['focus_region_index']}
    chosen.append((scene,row))
  rows=[]
  for i,(scene,row) in enumerate(chosen):
   a=i*step;b=duration if i==count-1 else (i+1)*step
   with Image.open(root/scene['image']) as im:w,h=im.size
   for t in (a,b):
    left,top,cw,ch=geometry(w,h,row['head_bounds'],a,b,t,i);x0,y0,x1,y1=row['head_bounds']
    if not left<=x0*w<x1*w<=left+cw or not top<=y0*h<y1*h<=top+ch:raise Blocked('Actual moving crop clips observed head')
    for ax,ay,bx,by in row['protected_regions']:
     intersects=ax*w<left+cw and bx*w>left and ay*h<top+ch and by*h>top
     if intersects and not (left<=ax*w<bx*w<=left+cw and top<=ay*h<by*h<=top+ch):raise Blocked('Actual moving crop partially clips another observed human/deity/animal head')
   rows.append({'image':scene['image'],'image_sha256':row['image_sha256'],'start_offset':a,'end_offset':b,'head_bounds':row['head_bounds'],'portrait_transition':'cut'})
   if 'focus_region_index' in row:rows[-1]['focus_region_index']=row['focus_region_index']
  cut.update(portrait_visuals=rows,dynamic_portrait_story=True,portrait_transition='cut')
  require_storyboard_policy(root,cut)
 write(path,plan);result={'status':'SOURCE_BOUND_MOVING_STORYBOARD_READY_PROOF_REQUIRED','plan_sha256':digest(path),'portrait_review_sha256':digest(root/'reviews/portrait-framing.json'),'human_review_claimed':False}
 write(root/'qa/moving-storyboard-production.json',result);return result
