"""Windowless phone controls guarded by an inspected, stable UI image patch."""
from pathlib import Path
import cv2
import numpy as np
from .mobile_background import BackgroundControl
from .mobile_native import PACKAGES
from .core import digest,write,Blocked


def guarded_tap(platform,reference,rectangle,point,output):
    reference=Path(reference);output=Path(output)
    x0,y0,x1,y1=map(int,rectangle);x,y=map(int,point)
    if not (0<=x0<=x<x1<=1080 and 0<=y0<=y<y1<=2400):
        raise Blocked('Visual phone control requires a bounded observed target')
    approved=cv2.imread(str(reference))
    if approved is None or approved.shape[:2]!=(2400,1080):raise Blocked('Inspected phone screenshot required')
    with BackgroundControl() as phone:
        activity=phone.adb('shell','dumpsys','activity','activities')
        resumed='\n'.join(line for line in activity.splitlines() if 'ResumedActivity' in line or 'mResumed' in line)
        if PACKAGES[platform] not in resumed:raise Blocked('Unexpected active phone app')
        raw=phone.adb('exec-out','screencap','-p',binary=True)
        current=cv2.imdecode(np.frombuffer(raw,np.uint8),cv2.IMREAD_COLOR)
        anchor=approved[y0:y1,x0:x1];actual=current[y0:y1,x0:x1]
        if actual.shape!=anchor.shape:raise Blocked('Phone target geometry changed')
        error=float(np.mean(np.abs(actual.astype(float)-anchor.astype(float))))
        if error>8:raise Blocked('Visual phone target changed; inspect fresh screen rather than repeat tap')
        phone.tap(x,y)
        output.parent.mkdir(parents=True,exist_ok=True)
        output.write_bytes(phone.adb('exec-out','screencap','-p',binary=True))
    write(output.with_suffix('.json'),{'platform':platform,'action':'guarded_phone_tap',
        'reference_sha256':digest(reference),'anchor_rectangle':rectangle,'point':point,
        'anchor_mean_error':error,'result_screenshot_sha256':digest(output),'desktop_input':False})
    return str(output)
