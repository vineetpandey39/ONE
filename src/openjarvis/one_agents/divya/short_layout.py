"""Source-bound per-Short crop review; never changes long-form camera policy."""
from pathlib import Path
from .core import read,write,digest,selected_music,Blocked

def proof(root,payload):
 import cv2
 from .revision_v2 import Revision
 root=Path(root);plan=read(root/'edit/v2/vocals-first-plan.json')
 if payload.get('technical_layout_authorized') is not True:raise Blocked('Explicit scoped layout review required')
 audio=selected_music(root)
 if payload['audio_sha256']!=digest(audio):raise Blocked('Short layout source changed')
 follow=[s['image'] for s in read(root/'mission.json')['scenes'] if int(s['id'].rsplit('-',1)[1]) in (5,6,7,15,16,18,19)]
 override={'status':'TECHNICAL_SHORT_LAYOUT_REVIEW','audio_sha256':digest(audio),'plan_sha256':digest(root/'edit/v2/vocals-first-plan.json'),
  'source_images':{p:digest(root/p) for p in follow},'short_ids':[s['id'] for s in plan['shorts']],
  'follow_images':follow,'reason':'Primary full-heightHanuman-follow; secondaryRam/humans entirely outsidecrop. Longprofile unchanged.',
  'authorization_reference':payload.get('authorization_reference')}
 write(root/'reviews/short-layout-overrides.json',override)
 motion=Revision(root,'');rows=[];out=root/'qa/short-layout-proof';out.mkdir(exist_ok=True)
 for cut in plan['shorts']:
  motion.active_short=cut
  for offset in (.2,2.,7.):
   path=out/f'{cut["id"]}-{offset:.1f}s.jpg';cv2.imwrite(str(path),motion.portrait(cut['start']+offset))
   rows.append({'short':cut['id'],'offset':offset,'source_time':cut['start']+offset,'path':str(path),'sha256':digest(path)})
 result={'status':'SHORT_LAYOUT_FRAMES_READY','frames':rows,'override_sha256':digest(root/'reviews/short-layout-overrides.json'),
  'long_profile_unchanged':True,'audio_source_unchanged':True,'rendered_encoded_review':'PENDING'}
 write(out/'manifest.json',result);return result
