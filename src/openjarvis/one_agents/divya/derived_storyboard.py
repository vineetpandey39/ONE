"""Actual admitted derivative-clock storyboards; same original WAV, no new audio."""
import math
from pathlib import Path
from .core import read,write,digest,Blocked,selected_music,artifact
def _safe_crop(root,scene,row,a,b,shot):
 from PIL import Image
 from .portrait_story_motion import geometry
 with Image.open(root/scene['image']) as im:w,h=im.size
 for t in (a,b):
  try:left,top,cw,ch=geometry(w,h,row['head_bounds'],a,b,t,shot)
  except ValueError:return False
  x0,y0,x1,y1=row['head_bounds']
  if not left<=x0*w<x1*w<=left+cw or not top<=y0*h<y1*h<=top+ch:return False
  for ax,ay,bx,by in row['protected_regions']:
   intersects=ax*w<left+cw and bx*w>left and ay*h<top+ch and by*h>top
   if intersects and not (left<=ax*w<bx*w<=left+cw and top<=ay*h<by*h<=top+ch):return False
 return True

def _populate(root,m,plan):
 from .portrait_story_motion import geometry,require_storyboard_policy
 from PIL import Image
 annotations={r['image']:r for r in read(root/'reviews/portrait-framing.json')['images']};cursor=0;sectionmap=[]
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
  intervals=[(i*step,duration if i==count-1 else (i+1)*step) for i in range(count)]
  recipe=edit.get('technical_recipe',{})
  if recipe.get('scope') in {'owner-approved-lanka-antara','lanka-original-speed-mukhda'}:
   # A reviewed story sequence can draw on another section's shots of the same narrative.
   # The lead alternates two existing headroom-safe shots while the top hook is live.
   review=read(root/'reviews/lanka-portrait-shot-direction.json')
   if review.get('portrait_review_sha256')!=digest(root/'reviews/portrait-framing.json'):
    raise Blocked('Current Lanka framing review changed')
   specs=review.get('sequences',{}).get(recipe['name'],[])
   phase_end=10.
   if not specs or duration<=phase_end or len(specs)<=3:raise Blocked('Complete source-bound Lanka scene direction required')
   tail_count=len(specs)-3
   bounds=[0.,10./3,20./3,phase_end]+[phase_end+(duration-phase_end)*(i+1)/tail_count for i in range(tail_count)]
   intervals=list(zip(bounds,bounds[1:]))
   scenes={scene['id']:scene for scene in m['scenes']}
   for i,(spec,(a,b)) in enumerate(zip(specs,intervals,strict=True)):
    scene=scenes[spec['id']]
    annotation=annotations[scene['image']]
    if 'focus_region_index' in spec:
     from .portrait_story_motion import shot_head_bounds
     annotation={**annotation,'head_bounds':shot_head_bounds(spec,annotation),'focus_region_index':spec['focus_region_index']}
    if (scene['image']!=spec['image'] or digest(root/scene['image'])!=spec['image_sha256']
            or (a<10 and annotation['head_bounds'][1]<.14)
            or not _safe_crop(root,scene,annotation,a,b,i)):
     raise Blocked('Reviewed Lanka shot changed or moving crop would cover a head')
    chosen.append((scene,annotation))
  else:
   for i,(a,b) in enumerate(intervals):
    available=[x for x in candidates if x[1]['image_sha256'] not in {v[1]['image_sha256'] for v in chosen} and (a>=10 or x[1].get('hook_headroom_eligible'))]
    safe=next((x for x in available if _safe_crop(root,x[0],x[1],a,b,i)),None)
    if safe is None:raise Blocked('Insufficient distinct section-relevant all-head-safe sources; creative review required')
    chosen.append(safe)
  rows=[]
  for i,((scene,row),(a,b)) in enumerate(zip(chosen,intervals,strict=True)):
   with Image.open(root/scene['image']) as im:w,h=im.size
   for t in (a,b):
    left,top,cw,ch=geometry(w,h,row['head_bounds'],a,b,t,i);x0,y0,x1,y1=row['head_bounds']
    if not left<=x0*w<x1*w<=left+cw or not top<=y0*h<y1*h<=top+ch:raise Blocked('Actual moving crop clips observed head')
    for ax,ay,bx,by in row['protected_regions']:
     intersects=ax*w<left+cw and bx*w>left and ay*h<top+ch and by*h>top
     if intersects and not (left<=ax*w<bx*w<=left+cw and top<=ay*h<by*h<=top+ch):raise Blocked('Actual moving crop partially clips another observed human/deity/animal head')
   shot={'image':scene['image'],'image_sha256':row['image_sha256'],'start_offset':a,'end_offset':b,'head_bounds':row['head_bounds'],'portrait_transition':'cut'}
   if 'focus_region_index' in row:shot['focus_region_index']=row['focus_region_index']
   rows.append(shot)
  cut.update(portrait_visuals=rows,dynamic_portrait_story=True,portrait_transition='cut')
  require_storyboard_policy(root,cut)
 return plan

def build(root,payload=None):
 root=Path(root);payload=payload or {};path=root/'edit/v2/vocals-first-plan.json'
 if not path.exists() or payload.get('refresh_portrait_directions') is True:return bootstrap(root,payload)
 plan=read(path)
 if plan.get('local_derivative_sources') is not True:raise Blocked('Derived storyboard requires actual admitted derivative plan')
 from .short_render_source import validate_plan
 validate_plan(root);before=digest(path);m=read(root/'mission.json');plan=_populate(root,m,plan)
 if digest(path)!=before:raise Blocked('Plan changed during source-bound storyboard construction')
 write(path,plan);result={'status':'DERIVED_CLOCK_MOVING_STORYBOARD_READY_PROOF_REQUIRED','input_plan_sha256':before,'plan_sha256':digest(path),'portrait_review_sha256':digest(root/'reviews/portrait-framing.json'),'human_review_claimed':False}
 write(root/'qa/derived-moving-storyboard-production.json',result);return result


def bootstrap(root,payload):
 from .short_render_source import verify
 root=Path(root);m=read(root/'mission.json');specs=payload.get('derivatives')
 if specs is None:
  specs=[]
  parent=root/'audio/short-derivatives';manifest=read(parent/'agent-preparation.json') if (parent/'agent-preparation.json').exists() else {}
  names={x.get('name') for x in manifest.get('derivatives',[]) if isinstance(x,dict)}
  for mp in sorted(parent.glob('*/edit-map.json')):
   if (mp.parent/'agent-preparation.json').exists() or mp.parent.name in names:specs.append({'name':mp.parent.name})
 if not isinstance(specs,list) or not specs:raise Blocked('Actual agent-prepared derivative maps required; no operator recipe invented')
 sections=[];cursor=0
 for section in m['sections']:
  sections.append((list(range(cursor,cursor+len(section['lines']))),section['name']));cursor+=len(section['lines'])
 cuts=[];byrole={}
 for spec in specs:
  name=spec.get('name','')
  if not name or Path(name).name!=name or name in ('.','..'):raise Blocked('One owned derivative directory name required')
  mp=artifact(root,'audio/short-derivatives/'+name+'/edit-map.json');edit=read(mp);indices=edit['authored_line_indices'];matches=[label for rows,label in sections if rows==indices]
  if len(matches)!=1:raise Blocked('Whole unambiguous lyrical section required')
  role='antara' if matches[0].startswith('अंतरा') else 'mukhda' if matches[0]=='मुखड़ा' else None
  if role is None:raise Blocked('Derived pair must be complete Antara and Mukhda')
  if role in byrole:raise Blocked('Multiple derivative candidates for same role; review required')
  cut={'id':'short-01' if role=='antara' else 'short-02','start':edit['source_start'],'end':edit['source_end'],'audio_edit_map':str(mp.relative_to(root)),'audio_edit_map_sha256':digest(mp),'canonical_input_cues_path':spec.get('canonical_input_cues_path','lyrics-cues.json'),'output_duration':edit['output_duration'],'pitch_preserving_tempo':edit['tempo'],'hook_overlays':[],'complete_lyrical_sections':True,'phrase_boundary_end':True}
  verify(root,cut) # Actual source/timing/rate/rest transport admission, not fabricated QA.
  byrole[role]=(name,cut)
 if set(byrole)!={'antara','mukhda'}:raise Blocked('Exactly one admitted Antara plus one Mukhda required')
 plan={'shorts':[byrole[k][1] for k in ('antara','mukhda')]};_populate(root,m,plan)
 prepared=[]
 for role,cut in zip(('antara','mukhda'),plan['shorts']):prepared.append({'name':byrole[role][0],'canonical_input_cues_path':cut['canonical_input_cues_path'],'dynamic_portrait_story':True,'portrait_visuals':cut['portrait_visuals']})
 resultpayload={'technical_derivatives_authorized':True,'source_sha256':digest(selected_music(root)),'derivatives':prepared};out=root/'runtime/derived-storyboard-prepare-payload.json';write(out,resultpayload)
 result={'status':'SOURCE_BOUND_DERIVED_STORYBOARD_BOOTSTRAP_READY_PREPARE_REQUIRED','prepare_payload_path':str(out),'prepare_payload_sha256':digest(out),'source_sha256':resultpayload['source_sha256'],'portrait_review_sha256':digest(root/'reviews/portrait-framing.json'),'derivatives':[{'name':byrole[k][0],'edit_map_sha256':byrole[k][1]['audio_edit_map_sha256'],'output_duration':byrole[k][1]['output_duration']} for k in ('antara','mukhda')],'automatic_encoded_qc_claimed':False,'hooks_provider_called':False}
 write(root/'qa/derived-storyboard-bootstrap.json',result);return result
