"""Visible, scene-directed devotional animation below captions and CTA."""
import math
import cv2
import numpy as np

VERSION='devotional-scene-rich-v2'
MAX_REVIEWED_FACE_REGIONS=32

SUPPORTED_LAYERS=frozenset({'golden_rays','cloud_drift','sun_pollen','low_mist',
    'water_glints','incense_ribbons','rising_embers','flower_petals','diya_bloom','floating_chaff'})
# Technical scene directions must not fall through the prose keyword matcher.
CONTEXT_LAYERS={
    'golden_rays':('golden_rays','flower_petals','sun_pollen'),
    'cloud_drift':('cloud_drift','sun_pollen','golden_rays'),
    'water_glints':('water_glints','low_mist','golden_rays'),
    'flower_petals':('flower_petals','sun_pollen','golden_rays'),
    'incense_ribbons':('incense_ribbons','golden_rays','rising_embers'),
    'floating_chaff':('floating_chaff','sun_pollen','golden_rays'),
    'diya_bloom':('diya_bloom','rising_embers','flower_petals'),
    'star_drift':('diya_bloom','rising_embers','low_mist'),
}


def scene_context(scene,mission):
    item=dict(scene)
    item['prompt']=scene.get('overlay_context') or scene.get('prompt','').replace(mission.get('visual_consistency_bible',''),' ',1)
    return item

def direction(scene):
    explicit=scene.get('overlay_layers')
    if explicit is not None:
        if (not isinstance(explicit,(list,tuple)) or not 2<=len(explicit)<=3
                or len(set(explicit))!=len(explicit) or any(item not in SUPPORTED_LAYERS for item in explicit)):
            raise ValueError('Explicit devotional overlay plan must contain two or three distinct supported layers')
        return tuple(explicit)
    context=str(scene.get('overlay_context') or scene.get('prompt') or '').strip().casefold()
    if context in CONTEXT_LAYERS:
        return CONTEXT_LAYERS[context]
    text=scene.get('prompt','').casefold()
    if any(x in text for x in ('diya','lamp','evening','dusk')):
        return ('diya_bloom','rising_embers','flower_petals')
    if any(x in text for x in ('river','lake','water','reflection')):
        return ('golden_rays','water_glints','low_mist')
    if any(x in text for x in ('field','grain','wheat','workers','sharing')):
        return ('golden_rays','sun_pollen','floating_chaff')
    if any(x in text for x in ('garden','lotus','flower','marigold')):
        return ('flower_petals','sun_pollen','golden_rays')
    if any(x in text for x in ('temple','corridor','shrine','sanctum')):
        return ('incense_ribbons','golden_rays','rising_embers')
    return ('golden_rays','cloud_drift','sun_pollen')

def spec(scene):
    return {'version':VERSION,'layers':list(direction(scene)),'strength':'prominent' if scene.get('prominent_long_overlays') else 'visible',
        'face_protected':True,'lyrics_protected':True,'transition_seconds':.55,
        'protected_regions':[list(bounds) for bounds in protection(scene)],
        'source':'deterministic animated graphics; no stock footage claimed'}

def protection(scene):
    regions=scene.get('overlay_face_regions')
    if regions is None:
        regions=[scene.get('overlay_face_region',(.18,.02,.82,.67))]
    if not isinstance(regions,(list,tuple)) or not 1<=len(regions)<=MAX_REVIEWED_FACE_REGIONS:
        raise ValueError('One to thirty-two reviewed face regions required')
    validated=[]
    for bounds in regions:
        if (not isinstance(bounds,(list,tuple)) or len(bounds)!=4
                or not all(math.isfinite(float(v)) for v in bounds)):
            raise ValueError('Invalid overlay face region')
        a,b,c,d=map(float,bounds)
        if not (0<=a<c<=1 and 0<=b<d<=1):
            raise ValueError('Overlay face region must be normalized')
        validated.append((a,b,c,d))
    # Separate masks protect every reviewed face without blanking the entire
    # space between an off-centre deity and foreground human faces.
    return [*validated,(0,.78,1,1)]

def rgba(t,scene,size=(480,270),envelope=1.0):
    prominent=bool(scene.get("prominent_long_overlays"))
    w,h=size;yy,xx=np.mgrid[:h,:w].astype(np.float32);x=xx/w;y=yy/h
    rgb=np.zeros((h,w,3),np.float32);alpha=np.zeros((h,w),np.float32)
    def add(mask,color):
        nonlocal rgb,alpha
        mask=np.clip(mask*(1.55 if prominent else 1.),0,.65).astype(np.float32)
        total=alpha+mask
        rgb=(rgb*alpha[:,:,None]+np.array(color,dtype=np.float32)*mask[:,:,None])/np.maximum(total[:,:,None],1e-6)
        alpha=np.clip(total,0,.65)
    for effect in direction(scene):
        if effect=='golden_rays':
            ang=np.arctan2(x-.5,y+.15)
            rays=np.maximum(0,np.cos(ang*23+t*.19))**14
            add(rays*(1-y*.65)*.29,(255,215,120))
        elif effect in ('low_mist','cloud_drift','incense_ribbons'):
            waves=(np.sin(x*15+t*.36+y*4)+np.sin(x*27-y*9-t*.22)+2)/4
            if effect=='incense_ribbons':
                bands=np.exp(-((x-(.12+.035*np.sin(y*10+t*.35)))/.024)**2)
                bands+=np.exp(-((x-(.88+.035*np.cos(y*11+t*.4)))/.025)**2)
                add(bands*(.45+.55*waves)*.31,(235,219,190))
            else:
                band=np.exp(-((y-(.74 if effect=='low_mist' else .18))/.16)**2)
                add(waves*band*.24,(225,215,185))
        elif effect=='water_glints':
            bands=np.maximum(0,np.sin(y*180+t*1.2))**18
            glints=np.maximum(0,np.sin(x*64+t*.6))**12
            window=1.
            if scene.get('water_glint_region'):
                xa,ya,xb,yb=scene['water_glint_region']
                edge=np.minimum(np.minimum(x-xa,xb-x),np.minimum(y-ya,yb-y))
                window=np.clip(edge/.055,0,1)
            add(window*bands*glints*np.exp(-((y-.73)/.12)**2)*.58,(255,230,145))
            if prominent:
                ripple=np.maximum(0,np.cos(y*132+t*2.3+x*2.8))**9
                gaps=(.5+.5*np.sin(x*52+t*1.5+y*9))**3
                add(window*ripple*gaps*np.exp(-((y-.66)/.12)**2)*.42,(228,237,250))
        elif effect=='diya_bloom':
            glow=np.exp(-((x-.13)**2/.018+(y-.72)**2/.07))
            glow+=np.exp(-((x-.87)**2/.018+(y-.72)**2/.07))
            add(glow*(.20+.045*math.sin(t*4.7)+.02*math.sin(t*7.2)),(255,169,66))
        else:
            layer=np.zeros((h,w),np.float32)
            petals=effect in ('flower_petals','floating_chaff')
            count=80 if petals else 72
            for j in range(count):
                px=int(((j*.618034+t*(.014+j%3*.002))%1)*w)
                py=int(((j*.381966+(-1 if effect=='rising_embers' else 1)*t*(.022+j%5*.003))%1)*h)
                if petals:
                    cv2.ellipse(layer,(px,py),(2+j%3,4+j%4),t*23+j*37,0,360,.52,-1,cv2.LINE_AA)
                else:
                    cv2.circle(layer,(px,py),1+j%2,.34 if effect=='sun_pollen' else .49,-1,cv2.LINE_AA)
            color=(255,177,150) if effect=='flower_petals' else (255,210,110)
            add(layer,color)
    # Every layer is masked after compositing. A scene-specific face rectangle
    # may replace the conservative central head/crown safe region after QC.
    protected=protection(scene)
    for xa,ya,xb,yb in protected:
        dx=np.maximum(np.maximum(xa-x,x-xb),0);dy=np.maximum(np.maximum(ya-y,y-yb),0)
        fade=np.clip(np.sqrt(dx*dx+dy*dy)/.065,0,1)
        alpha*=fade*fade*(3-2*fade)
    # Keep the image's ambient light; these are additive translucent layers.
    out=np.empty((h,w,4),np.uint8);out[:,:,:3]=np.clip(rgb,0,255).astype(np.uint8)
    out[:,:,3]=np.clip(alpha*255*envelope,0,170).astype(np.uint8)
    return out

def apply(frame,t,scene,local_time,shot_duration):
    envelope=min(1,max(0,local_time/.55),max(0,(shot_duration-local_time)/.55))
    if scene.get("prominent_long_overlays") and scene.get("opening_overlay"):
        envelope=.48+.52*envelope
    layer=rgba(t,scene,envelope=envelope)
    rgb=cv2.resize(layer[:,:,:3],(frame.shape[1],frame.shape[0]),interpolation=cv2.INTER_LINEAR)[:,:,::-1]
    alpha=cv2.resize(layer[:,:,3],(frame.shape[1],frame.shape[0]),interpolation=cv2.INTER_LINEAR).astype(np.float32)[:,:,None]/255
    # Reapply precise protection at output resolution, avoiding interpolation bleed.
    h,w=frame.shape[:2]
    for xa,ya,xb,yb in protection(scene):
        alpha[int(ya*h):math.ceil(yb*h),int(xa*w):math.ceil(xb*w)]=0
    if scene.get('prominent_long_overlays'):
        tint=cv2.multiply(np.ascontiguousarray(rgb),cv2.cvtColor(alpha,cv2.COLOR_GRAY2BGR),scale=1/255,dtype=cv2.CV_32F)
        return cv2.add(frame,cv2.multiply(cv2.bitwise_not(frame),tint,dtype=cv2.CV_8U))
    return np.clip(frame+(255-frame)*(rgb.astype(np.float32)/255)*alpha,0,255).astype(np.uint8)
