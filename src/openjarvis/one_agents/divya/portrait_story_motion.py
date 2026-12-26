"""Full-bleed top-anchored devotional storyboard camera and identical mask mapping."""
import math
import cv2
import numpy as np

def geometry(width,height,head,start,end,time,shot):
 u=float(np.clip((time-start)/max(.001,end-start),0,1))
 zoom=1.02+.06*u if shot%2==0 else 1.08-.06*u
 cw=height*9/16/zoom;ch=height/zoom
 if (head[2]-head[0])*width*1.28>cw:raise ValueError('Story source head cannot fit fullbleed camera')
 center=(head[0]+head[2])*width/2+(.05*u-.025)*cw*(1 if shot%2 else -1)
 left=max(0,min(width-cw,center-cw/2))
 return left,0.,cw,ch

def view(frame,head,start,end,time,shot,output=(608,1080)):
 h,w=frame.shape[:2];left,top,cw,ch=geometry(w,h,head,start,end,time,shot);ow,oh=output
 matrix=np.float32([[ow/cw,0,-left*ow/cw],[0,oh/ch,0]])
 return cv2.warpAffine(frame,matrix,output,flags=cv2.INTER_LANCZOS4,borderMode=cv2.BORDER_REFLECT_101)

def project(regions,width,height,head,start,end,time,shot):
 left,top,cw,ch=geometry(width,height,head,start,end,time,shot);out=[]
 for x0,y0,x1,y1 in regions:
  box=[max(0,(x0*width-left)/cw),max(0,y0*height/ch),min(1,(x1*width-left)/cw),min(1,y1*height/ch)]
  if box[0]<box[2] and box[1]<box[3]:out.append(box)
 return out
def shot_head_bounds(row, annotation):
    region=row.get('focus_region_index')
    if region is None:
        return annotation['head_bounds']
    regions=annotation['protected_regions']
    if type(region) is not int or not 0<=region<len(regions) or row.get('head_bounds')!=regions[region]:
        from .core import Blocked
        raise Blocked('Alternate subject crop must match an exact reviewed head region')
    return regions[region]


def require_storyboard_policy(root,cut):
    """New commissions fail closed until the agent supplies reviewed scene variety."""
    from pathlib import Path
    from .core import read,Blocked,digest,artifact
    root=Path(root);mission=read(root/'mission.json')
    if not mission.get('shorts_storyboard_policy'):return
    rows=cut.get('portrait_visuals') or [];duration=float(cut.get('output_duration',cut['end']-cut['start']))
    minimum=math.ceil(duration/4)
    if not cut.get('dynamic_portrait_story') or len({x.get('image') for x in rows})<minimum:raise Blocked('New Short needs reviewed moving multi-scene storyboard; no static hook background fallback')
    approved={s['image'] for s in mission.get('scenes',[])};annotations={x['image']:x for x in read(root/'reviews/portrait-framing.json')['images']};previous=0.
    for row in rows:
        a,b=float(row['start_offset']),float(row['end_offset']);image=row['image'];annotation=annotations.get(image)
        if abs(a-previous)>1e-6 or not 0<b-a<=4.000001 or image not in approved or not annotation:raise Blocked('Reviewed contiguous <=4s scene timeline required')
        sha=digest(artifact(root,image))
        if row.get('image_sha256')!=sha or annotation.get('image_sha256')!=sha:raise Blocked('Storyboard source or head review changed')
        if a<10 and shot_head_bounds(row,annotation)[1]<.14:raise Blocked('Actual top hook crown headroom review required')
        previous=b
    if abs(previous-duration)>1e-6:raise Blocked('Storyboard must cover entire Short including natural ending')