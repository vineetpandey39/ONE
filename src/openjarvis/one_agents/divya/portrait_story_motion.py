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