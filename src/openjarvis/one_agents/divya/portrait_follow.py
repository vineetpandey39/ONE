"""Face-safe vertical composition, performed BEFORE scene dissolves.

Bounds are normalized to the approved landscape image and hash-bound by the
caller. Missing annotations preserve the entire image rather than guessing a
face position. No detector downloads or remote calls are required.
"""
import math
import cv2
import numpy as np

VERSION = 'deity-follow-v1'


def camera_bounds(bounds, width, height, start, end, time, shot, preserve=False):
    if bounds is None:
        return None
    if len(bounds) != 4 or not all(math.isfinite(float(v)) for v in bounds):
        raise ValueError('Invalid deity head bounds')
    x0,y0,x1,y1 = map(float,bounds)
    if not (0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1):
        raise ValueError('Deity bounds must be normalized nonempty rectangles')
    if preserve:
        return (x0*width,y0*height,x1*width,y1*height)
    u = float(np.clip((time-start)/max(.001,end-start),0,1))
    ease = u*u*(3-2*u)
    zoom = 1.02+.19*ease if shot%2 == 0 else 1.22-.19*ease
    dx = 26*math.sin(u*math.pi)*(1 if shot%3 else -1)
    dy = 10*math.sin(u*math.pi)
    tx = width/2*(1-zoom)+dx
    ty = height/2*(1-zoom)+dy
    return (x0*width*zoom+tx,y0*height*zoom+ty,
            x1*width*zoom+tx,y1*height*zoom+ty)


def follow(frame, bounds=None, output=(608,1080), *, fullbleed=False):
    """Track a head without cutting its sides; wide heads get a contain layout."""
    height,width = frame.shape[:2]
    ow,oh = output
    if bounds is None:
        if fullbleed:raise ValueError('Full-bleed Short requires source-bound deity head annotation; no matte fallback')
        left,right = 0,width
    else:
        x0,_,x1,_ = bounds
        # Crown/ears have breathing room; a horizontal pan follows the same
        # analytic camera motion rather than a noisy per-frame face detector.
        span = min(width,max(height*ow/oh,(x1-x0)*1.28))
        if fullbleed and span>height*ow/oh+1:
            raise ValueError('Deity head cannot fit full-bleed crop; choose another approved scene instead of matte')
        center = (x0+x1)/2
        left = int(round(max(0,min(width-span,center-span/2))))
        right = min(width,int(math.ceil(left+span)))
    crop = frame[:,left:right]
    if fullbleed:
        return cv2.resize(crop,output,interpolation=cv2.INTER_LANCZOS4)
    scale = min(ow/crop.shape[1],oh/height)
    cw,ch = max(1,round(crop.shape[1]*scale)),max(1,round(height*scale))
    if cw == ow and ch == oh:
        return cv2.resize(crop,output,interpolation=cv2.INTER_LANCZOS4)
    # Deliberate full-art fallback, with no stretching or clipped sacred face.
    background = cv2.resize(frame,output,interpolation=cv2.INTER_LINEAR)
    background = (cv2.GaussianBlur(background,(0,0),22)*.45).astype(np.uint8)
    fitted = cv2.resize(crop,(cw,ch),interpolation=cv2.INTER_LANCZOS4)
    x,y = (ow-cw)//2,(oh-ch)//2
    background[y:y+ch,x:x+cw] = fitted
    return background


def tracked_camera(frame,bounds,start,end,time,shot,preserve=False, *, fullbleed=False):
    height,width=frame.shape[:2]
    if bounds is None or preserve:
        pixels=camera_bounds(bounds,width,height,start,end,time,shot,preserve=True)
        return follow(frame,pixels,fullbleed=fullbleed)
    pixels=camera_bounds(bounds,width,height,start,end,time,shot)
    original=camera_bounds(bounds,width,height,start,end,time,shot,preserve=True)
    zoom=(pixels[2]-pixels[0])/(original[2]-original[0])
    tx=pixels[0]-original[0]*zoom
    ty=pixels[1]-original[1]*zoom
    # Keep the crown and chin inside the landscape working canvas too. A
    # subsequent crop cannot restore pixels already cut by the zoom transform.
    margin=8
    tx=max(margin-original[0]*zoom,min(width-margin-original[2]*zoom,tx))
    ty=max(margin-original[1]*zoom,min(height-margin-original[3]*zoom,ty))
    matrix=np.float32([[zoom,0,tx],[0,zoom,ty]])
    moved=cv2.warpAffine(frame,matrix,(width,height),borderMode=cv2.BORDER_REFLECT_101)
    moved_bounds=(original[0]*zoom+tx,original[1]*zoom+ty,
                  original[2]*zoom+tx,original[3]*zoom+ty)
    return follow(moved,moved_bounds,fullbleed=fullbleed)


def landscape_camera(frame,bounds,start,end,time,shot):
    """Apply the same smooth camera while preserving the reviewed source head."""
    if bounds is None:return frame.copy()
    height,width=frame.shape[:2]
    pixels=camera_bounds(bounds,width,height,start,end,time,shot)
    original=camera_bounds(bounds,width,height,start,end,time,shot,preserve=True)
    zoom=(pixels[2]-pixels[0])/(original[2]-original[0])
    tx=pixels[0]-original[0]*zoom;ty=pixels[1]-original[1]*zoom
    tx=max(8-original[0]*zoom,min(width-8-original[2]*zoom,tx))
    ty=max(8-original[1]*zoom,min(height-8-original[3]*zoom,ty))
    return cv2.warpAffine(frame,np.float32([[zoom,0,tx],[0,zoom,ty]]),(width,height),borderMode=cv2.BORDER_REFLECT_101)
