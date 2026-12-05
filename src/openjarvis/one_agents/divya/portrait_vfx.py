"""Deterministic low-resolution edge VFX, composited below shaped lyrics."""
import math
import subprocess
from pathlib import Path
import cv2
import numpy as np

VERSION='portrait-devotional-vfx-v1'
EFFECTS=['lotus petals','soft god rays','lower fog','light streaks','edge particles']
DEFAULT_PROTECTED=((170,100,740,1040),(0,1100,1080,400))
CAMERAS=('gentle_push','gentle_pull','drift_left','drift_right','breathing')


def shot_plan(duration, scenes, fps=30):
    total=round(float(duration)*fps)
    if total<len(scenes) or not scenes:raise ValueError('Each scene requires at least one frame')
    rows=[]
    for i,scene in enumerate(scenes):
        start=round(i*total/len(scenes));end=round((i+1)*total/len(scenes))
        mode=scene.get('camera') or CAMERAS[i%len(CAMERAS)]
        if mode not in CAMERAS:raise ValueError('Unrecognized portrait camera mode')
        rows.append({'image':scene['image'],'start_frame':start,'frames':end-start,
                     'start':start/fps,'end':end/fps,'camera':mode})
    return rows


def camera_filter(mode,frames):
    progress=f'on/{max(1,frames-1)}'
    zoom={'gentle_push':f'1.015+0.025*{progress}',
          'gentle_pull':f'1.04-0.025*{progress}',
          'drift_left':'1.035','drift_right':'1.035',
          'breathing':f'1.02+0.012*sin({progress}*PI)'}[mode]
    # Top-anchor the very small crop so a crown/peacock feather is never
    # removed merely to create camera motion. Most source art has floor below.
    x='iw/2-iw/zoom/2';y='0'
    if mode=='drift_left':x=f'(iw-iw/zoom)*(0.75-0.5*{progress})'
    if mode=='drift_right':x=f'(iw-iw/zoom)*(0.25+0.5*{progress})'
    return ("scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,zoompan=z='"+zoom+"':x='"+x+"':y='"+y+
            f"':d={frames}:s=1080x1920:fps=30,format=yuv420p")


def frame_rgba(t, protected=DEFAULT_PROTECTED, size=(270,480)):
    width,height=size;sx=width/1080;sy=height/1920
    alpha=np.zeros((height,width),np.uint8)
    # Narrow rays stay on the outer architecture; no beams across the face.
    for side in (0,1):
        edge=0 if side==0 else width-1;direction=1 if side==0 else -1
        for j in range(3):
            sway=2*math.sin(t*.17+j)
            pts=np.array([[edge,int(40*sy)],
                [int(edge+direction*(23+j*13+sway)*width/270),int((620+j*95)*sy)],
                [int(edge+direction*(10+j*8+sway)*width/270),int((620+j*95)*sy)]],np.int32)
            cv2.fillConvexPoly(alpha,pts,int(11+5*math.sin(t*.3+j)))
    # Slow low-contrast fog below the protected lyric lane.
    yy,xx=np.mgrid[0:height,0:width]
    fog=np.exp(-((yy/height-.91)/.12)**2)*(5+3*np.sin(xx/width*5+t*.23))
    alpha=np.maximum(alpha,fog.astype(np.uint8))
    for i in range(18):
        side=i%2;band=width*.13
        x=(i*19.37+math.sin(t*.3+i)*5)%band
        if side:x=width-1-x
        y=(i*53.1+t*(9+i%4))%height
        angle=(i*23+t*12)%180
        cv2.ellipse(alpha,(int(x),int(y)),(1 if i%3 else 2,3 if i%3 else 5),angle,0,360,
                    int(26+9*math.sin(t*.7+i)),-1,cv2.LINE_AA)
    for i in range(9):
        side=i%2;x=int((7+i*7)%int(width*.12))
        if side:x=width-1-x
        y=int((i*71+t*(11+i%3))%height)
        cv2.circle(alpha,(x,y),1,28,cv2.FILLED,cv2.LINE_AA)
    for side in (0,1):
        x=int((18+7*math.sin(t*.23))*width/270)
        if side:x=width-1-x
        y=int((t*18+side*height*.5)%height)
        cv2.line(alpha,(x,y),(x+(-2 if side else 2),min(height-1,y+35)),14,1,cv2.LINE_AA)
    alpha=cv2.GaussianBlur(alpha,(3,3),.6)
    # Masks are applied after blur: no glow bleed over face or lyrics.
    for x,y,w,h in protected:
        alpha[max(0,int(y*sy)-1):min(height,math.ceil((y+h)*sy)+1),
              max(0,int(x*sx)-1):min(width,math.ceil((x+w)*sx)+1)]=0
    rgba=np.empty((height,width,4),np.uint8)
    rgba[:,:,:3]=(255,223,155);rgba[:,:,3]=alpha
    return rgba


def render_overlay(path,duration,*,protected=DEFAULT_PROTECTED,fps=30):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    cmd=['ffmpeg','-v','error','-y','-f','rawvideo','-pix_fmt','rgba','-s','270x480',
         '-r',str(fps),'-i','pipe:0','-an','-c:v','ffv1','-level','3','-pix_fmt','bgra',
         '-threads','2',str(path)]
    process=subprocess.Popen(cmd,stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,
                             creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    try:
        for index in range(round(duration*fps)):
            process.stdin.write(frame_rgba(index/fps,protected).tobytes())
        process.stdin.close();error=process.stderr.read();code=process.wait()
    except BaseException:
        process.kill();process.wait();raise
    if code:raise RuntimeError(error.decode(errors='replace'))
    return {'policy':VERSION,'effects':EFFECTS,'protected_regions':list(protected),
            'overlay_resolution':[270,480],'opacity_max':int(frame_rgba(1,protected)[:,:,3].max()),
            'frames':round(duration*fps),'file':str(path)}
