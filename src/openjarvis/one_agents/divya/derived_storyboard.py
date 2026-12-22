"""Actual admitted derivative-clock storyboards; same original WAV, no new audio."""
import math
from pathlib import Path
from .core import read,write,digest,Blocked
def build(root,payload=None):
 root=Path(root);m=read(root/'mission.json');path=root/'edit/v2/vocals-first-plan.json';plan=read(path)
 if plan.get('local_derivative_sources') is not True:raise Blocked('Derived storyboard requires actual admitted local derivative plan')
 input_plan_sha256=digest(path)
 from .short_render_source import validate_plan
 validate_plan(root)
 from .portrait_story_motion import geometry,require_storyboard_policy
 from PIL import Image
 annotations={r['image']:r for r in read(root/'reviews/portrait-framing.json')['images']};cues=read(root/'edit/v2/caption-cues.json');cursor=0;sectionmap=[]
 for i,section in enumerate(m['sections']):
  sectionmap.append((i,cursor,cursor+len(section['lines']),section['name']));cursor+=len(section['lines'])
 for cut in plan['shorts']:
  from .short_render_source import verify
  source=verify(root,cut);edit=source['edit'];indices=edit['authored_line_indices']
  if cut.get('output_duration')!=edit['output_duration']:raise Blocked('Derivative output clock changed')
  sections={i for i,a,b,_ in sectionmap if indices and a<=indices[0]<b}
  duration=float(edit['output_duration']);count=max(math.ceil(duration/3.4),math.ceil(duration/4));step=duration/count
  candidates=[]
  for scene in m['scenes']:
   row=annotations.get(scene['image']);relevance=set(scene.get('lyric_section_ids') or [])
   if not sections.intersection(relevance) or not row or not row.get('portrait_eligible'):continue
   if digest(root/scene['image'])!=row['image_sha256']:raise Blocked('Observed storyboard source changed')
   if not row.get('protected_regions'):raise Blocked('Observed protection regions required')
   candidates.append((scene,row))
  chosen=[]
  for i in range(count):
   available=[x for x in candidates if x[1]['image_sha256'] not in {a[1]['image_sha256'] for a in chosen} and (i*step>=10 or x[1].get('hook_headroom_eligible'))]
   if not available:raise Blocked('Insufficient distinct section-relevant observed head-safe sources; creative review required')
   chosen.append(available[0])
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
  cut.update(portrait_visuals=rows,dynamic_portrait_story=True,portrait_transition='cut')
  require_storyboard_policy(root,cut)
 write(path,plan);result={'status':'DERIVED_CLOCK_MOVING_STORYBOARD_READY_PROOF_REQUIRED','input_plan_sha256':input_plan_sha256,'derivative_clocks':[{'id':c['id'],'audio_edit_map_sha256':c['audio_edit_map_sha256'],'output_duration':c['output_duration'],'portrait_visuals':c['portrait_visuals']} for c in plan['shorts']],'plan_sha256':digest(path),'portrait_review_sha256':digest(root/'reviews/portrait-framing.json'),'human_review_claimed':False}
 write(root/'qa/derived-moving-storyboard-production.json',result);return result
