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


def landscape_affine(bounds,width,height,start,end,time,shot, *, max_zoom=None, protected_regions=None, prominent_motion=False):
    """Shared opt-in affine for picture and protected-mask projection."""
    cap=1.22 if max_zoom is None else float(max_zoom)
    if isinstance(max_zoom,bool) or not math.isfinite(cap) or cap<1:
        raise ValueError('Landscape maximum zoom must be finite and at least one')
    regions=list(protected_regions or [])
    if bounds is not None:regions.append(bounds)
    if not regions:return (1.0,0.0,0.0)
    checked=[]
    for region in regions:
        # Validate every region rather than silently discarding secondary heads.
        camera_bounds(region,1,1,start,end,time,shot,preserve=True)
        checked.append(tuple(map(float,region)))
    x0=min(r[0] for r in checked);y0=min(r[1] for r in checked)
    x1=max(r[2] for r in checked);y1=max(r[3] for r in checked)
    cap=min(cap,1/(x1-x0),1/(y1-y0))
    if cap<=1+1e-12:return (1.0,0.0,0.0)
    w=width-1;h=height-1
    u=float(np.clip((time-start)/max(.001,end-start),0,1));ease=u*u*(3-2*u)
    # A small continuous motion remains when the reviewed union permits it.
    phase=ease if shot%2==0 else 1-ease
    if prominent_motion:
        # Start moving immediately, with smooth deceleration at each shot edge.
        sweep=.74*u+.26*ease
        phase=.12+.88*(sweep if shot%2==0 else 1-sweep)
    zoom=1+(cap-1)*phase
    if zoom<=1+1e-12:return (1.0,0.0,0.0)
    tx=w/2*(1-zoom)+min(26.,w*.02)*(zoom-1)*math.sin(u*math.pi)*(1 if shot%3 else -1)
    ty=h/2*(1-zoom)+min(10.,h*.02)*(zoom-1)*math.sin(u*math.pi)
    # Canvas coverage forbids padding; the same affine retains ALL observed heads.
    lx=max(w*(1-zoom),-x0*w*zoom);rx=min(0.,w-x1*w*zoom)
    ly=max(h*(1-zoom),-y0*h*zoom);ry=min(0.,h-y1*h*zoom)
    if lx>rx+1e-8 or ly>ry+1e-8:return (1.0,0.0,0.0)
    if prominent_motion:
        # Travel across the allowed crop window. Axis clamps retain every reviewed head.
        x_bias=.18+.64*(u if shot%2==0 else 1-u)
        y_bias=.32+.36*(u if shot%3==0 else 1-u)
        tx=lx+(rx-lx)*x_bias
        ty=ly+(ry-ly)*y_bias
    tx=max(lx,min(rx,tx));ty=max(ly,min(ry,ty))
    return (zoom,tx,ty)


def landscape_camera(frame,bounds,start,end,time,shot, *, max_zoom=None, protected_regions=None, prominent_motion=False):
    """Optional capped single-affine camera retaining every reviewed source head."""
    if max_zoom is not None or protected_regions is not None:
        height,width=frame.shape[:2]
        zoom,tx,ty=landscape_affine(bounds,width,height,start,end,time,shot,max_zoom=max_zoom,protected_regions=protected_regions,prominent_motion=prominent_motion)
        if zoom==1.0 and tx==0.0 and ty==0.0:return frame.copy()
        return cv2.warpAffine(frame,np.float32([[zoom,0,tx],[0,zoom,ty]]),(width,height),flags=cv2.INTER_LINEAR,borderMode=cv2.BORDER_CONSTANT)
    if bounds is None:return frame.copy()
    height,width=frame.shape[:2]
    pixels=camera_bounds(bounds,width,height,start,end,time,shot)
    original=camera_bounds(bounds,width,height,start,end,time,shot,preserve=True)
    zoom=(pixels[2]-pixels[0])/(original[2]-original[0])
    tx=pixels[0]-original[0]*zoom;ty=pixels[1]-original[1]*zoom
    tx=max(8-original[0]*zoom,min(width-8-original[2]*zoom,tx))
    ty=max(8-original[1]*zoom,min(height-8-original[3]*zoom,ty))
    return cv2.warpAffine(frame,np.float32([[zoom,0,tx],[0,zoom,ty]]),(width,height),borderMode=cv2.BORDER_REFLECT_101)


def project_protected_regions(regions, bounds, width, height, start, end, time, shot,
                              preserve=False, *, fullbleed=True, output=(608,1080), static_center_x=None):
    """Project reviewed SOURCE masks through the exact full-bleed tracked camera.

    Returned rectangles are normalized to the portrait output. Regions outside
    the crop are omitted. This does not detect faces or change camera motion.
    """
    if not fullbleed:
        raise ValueError('Protected-region projection requires full-bleed geometry')
    if width <= 0 or height <= 0 or min(output) <= 0:
        raise ValueError('Positive canvas dimensions required')
    if static_center_x is not None:
        if not math.isfinite(float(static_center_x)) or not 0<=float(static_center_x)<=1:
            raise ValueError('Static crop center must be normalized')
        wide_width=round(width*output[1]/height)
        if wide_width<output[0]:
            raise ValueError('Static full-height crop cannot cover portrait output')
        left=int(round(max(0,min(wide_width-output[0],wide_width*float(static_center_x)-output[0]/2))))
        projected=[]
        for region in regions:
            if len(region)!=4 or not all(math.isfinite(float(v)) for v in region):
                raise ValueError('Invalid protected region')
            x0,y0,x1,y1=map(float,region)
            if not (0<=x0<x1<=1 and 0<=y0<y1<=1):
                raise ValueError('Protected regions must be normalized nonempty rectangles')
            px0=max(0.0,(x0*wide_width-left)/output[0])
            px1=min(1.0,(x1*wide_width-left)/output[0])
            if px0<px1:
                projected.append([px0,y0,px1,y1])
        return projected
    original=camera_bounds(bounds,width,height,start,end,time,shot,preserve=True)
    if original is None:
        raise ValueError('Source-bound deity head required for portrait masks')
    zoom,tx,ty=1.0,0.0,0.0
    if not preserve:
        pixels=camera_bounds(bounds,width,height,start,end,time,shot)
        zoom=(pixels[2]-pixels[0])/(original[2]-original[0])
        tx=pixels[0]-original[0]*zoom
        ty=pixels[1]-original[1]*zoom
        tx=max(8-original[0]*zoom,min(width-8-original[2]*zoom,tx))
        ty=max(8-original[1]*zoom,min(height-8-original[3]*zoom,ty))
    moved=(original[0]*zoom+tx, original[1]*zoom+ty,
           original[2]*zoom+tx, original[3]*zoom+ty)
    span=min(width,max(height*output[0]/output[1],(moved[2]-moved[0])*1.28))
    if span>height*output[0]/output[1]+1:
        raise ValueError('Deity head cannot fit full-bleed crop')
    center=(moved[0]+moved[2])/2
    left=int(round(max(0,min(width-span,center-span/2))))
    right=min(width,int(math.ceil(left+span)))
    projected=[]
    for region in regions:
        if len(region)!=4 or not all(math.isfinite(float(v)) for v in region):
            raise ValueError('Invalid protected region')
        x0,y0,x1,y1=map(float,region)
        if not (0<=x0<x1<=1 and 0<=y0<y1<=1):
            raise ValueError('Protected regions must be normalized nonempty rectangles')
        px0=max(0.0,(x0*width*zoom+tx-left)/(right-left))
        px1=min(1.0,(x1*width*zoom+tx-left)/(right-left))
        py0=max(0.0,(y0*height*zoom+ty)/height)
        py1=min(1.0,(y1*height*zoom+ty)/height)
        if px0<px1 and py0<py1:
            projected.append([px0,py0,px1,py1])
    return projected
