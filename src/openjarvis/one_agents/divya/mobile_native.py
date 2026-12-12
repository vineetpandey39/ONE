"""Bound Android-only executor for inspected Meta app recipes.

No PC windows, desktop input, chat model calls, login automation or paid media
calls. UI changes fail closed rather than falling back to an unguarded tap.
"""
from __future__ import annotations
import json
import re
import struct
import subprocess
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import urlparse
from .mobile_background import BackgroundControl
from .mobile_bridge import ADB, SCRCPY, connect
from .core import write, digest
from .crosspost import bound_path
from .mobile_queue import GateError, HumanRequired

PACKAGES={'facebook':'com.facebook.katana','instagram':'com.instagram.android'}


def human_challenge(nodes):
    labels=' '.join(n.get('label','') for n in nodes).casefold()
    return any(s in labels for s in ("confirm that you're human",'enter the code from the image',
                                    'verify your identity','enter your security code'))


def select(nodes, selector):
    """Require one fresh exact label/resource-id; never choose a similar song."""
    found=[n for n in nodes if all(n.get(k)==v for k,v in selector.items())]
    if len(found)!=1:raise GateError('UI selector missing or ambiguous')
    return found[0]


def public_link(link, platform):
    parsed=urlparse(link);host=parsed.hostname or ''
    domains=['facebook.com','fb.watch'] if platform=='facebook' else ['instagram.com']
    if parsed.scheme!='https' or parsed.username or parsed.password or not any(host==d or host.endswith('.'+d) for d in domains):
        raise GateError('Not a public URL for the target platform')
    if platform=='instagram' and not parsed.path.startswith('/reel/'):
        raise GateError('Not an Instagram Reel permalink')
    return link


class NativePhone:
    def __init__(self, policy, item, plan, folder):
        self.policy=policy;self.item=item;self.plan=plan;self.folder=Path(folder)
        self.package=PACKAGES[item['platform']];self.phone=None;self.sequence=0
        self.share_pending=False

    def __enter__(self):
        self.endpoint=connect()  # mDNS + physical serial, never cached port.
        self.phone=BackgroundControl(self.endpoint).__enter__()
        self.folder.mkdir(parents=True,exist_ok=True)
        return self

    def __exit__(self,*exc):
        if self.phone:self.phone.__exit__(*exc)

    def preflight(self):
        packages=self.phone.adb('shell','pm','list','packages',self.package)
        if 'package:'+self.package not in packages:raise GateError('Required native app missing')
        if 'true' in self.phone.adb('shell','dumpsys','window','policy').split('isStatusBarKeyguard=')[-1][:8]:
            raise GateError('Phone locked: do not store or enter its PIN')

    def snapshot(self):
        for attempt in range(4):
            activity=self.phone.adb('shell','dumpsys','activity','activities')
            resumed='\n'.join(x for x in activity.splitlines() if 'ResumedActivity' in x or 'mResumed' in x)
            chooser=self.share_pending and 'android/com.android.internal.app.MiuiResolverActivity' in resumed
            if self.package in resumed or chooser:break
            if attempt==3:raise GateError('Unexpected foreground phone app')
            time.sleep(.5)
        result=self.phone.adb('shell','uiautomator','dump','/sdcard/one-meta-worker.xml')
        if 'dumped to' not in result.casefold():
            raise GateError('Fresh phone accessibility snapshot unavailable; never reuse stale XML after a moving-video idle error')
        xml=self.phone.adb('shell','cat','/sdcard/one-meta-worker.xml')
        nodes=[]
        for n in ET.fromstring(xml).iter('node'):
            values=n.attrib.copy();values['label']=n.get('text') or n.get('content-desc') or ''
            nodes.append(values)
        if human_challenge(nodes):raise HumanRequired('Native account needs owner human verification')
        if chooser:
            labels={n['label'] for n in nodes}
            if not {'Reels','Cancel','Share'}<=labels:raise GateError('Unexpected Android share destination chooser')
        self.sequence+=1
        (self.folder/f'{self.sequence:04d}.xml').write_text(xml,encoding='utf-8')
        (self.folder/f'{self.sequence:04d}.png').write_bytes(self.phone.adb('exec-out','screencap','-p',binary=True))
        return nodes

    def tap(self,x,y):
        if not 0<=x<1080 or not 0<=y<2400:raise GateError('Point outside paired phone')
        point=struct.pack('<HH',round(x*32767/1079),round(y*32767/2399))
        self.phone.report(71,b'\x01\x00'+point+b'\x01');time.sleep(.12)
        self.phone.report(71,b'\x00\x00'+point+b'\x01');time.sleep(.6)

    def paste(self,text):
        if not 1<=len(text)<=2200:raise GateError('Invalid phone text length')
        data=text.encode('utf-8')
        self.phone.sock.sendall(struct.pack('>BQBI',9,1,0,len(data))+data)
        time.sleep(.2);self.phone.key(25,modifier=1);time.sleep(.5)

    def share_media(self):
        # Exact hash-derived filename and MediaStore URI avoid selecting a
        # neighbouring gallery tile. Never transfer diagnostic audio captures.
        filename='one-meta-'+self.item['media_sha256'][:16]+'.mp4'
        remote='/sdcard/Movies/ShlokaByShloka/'+filename
        self.phone.adb('shell','mkdir','-p','/sdcard/Movies/ShlokaByShloka')
        self.phone.adb('push',self.item['media'],remote)
        self.phone.adb('shell','am','broadcast','-a','android.intent.action.MEDIA_SCANNER_SCAN_FILE',
                       '-d','file://'+remote)
        time.sleep(.5)
        result=self.phone.adb('shell','content','query','--uri','content://media/external/video/media',
            '--projection','_id:_display_name','--where',f'"_display_name=\'{filename}\'"')
        ids=re.findall(r'_id=(\d+),',result)
        if len(ids)!=1:raise GateError('Exact approved media not uniquely indexed on phone')
        self.share_pending=True
        self.phone.adb('shell','am','start','-a','android.intent.action.SEND','-t','video/mp4',
            '--eu','android.intent.extra.STREAM','content://media/external/video/media/'+ids[0],
            '--grant-read-uri-permission','-p',self.package)
        time.sleep(.8)

    def clipboard_link(self):
        def exact(size):
            data=b''
            while len(data)<size:
                chunk=self.phone.sock.recv(size-len(data))
                if not chunk:raise GateError('Clipboard response ended')
                data+=chunk
            return data
        self.phone.sock.settimeout(5);self.phone.sock.sendall(bytes([8,0]))
        for _ in range(8):
            kind=exact(1)[0]
            if kind==0:
                size=struct.unpack('>I',exact(4))[0]
                if size>8192:raise GateError('Not a Reel URL')
                return public_link(exact(size).decode().strip(),self.item['platform'])
            if kind==1:exact(8)
            elif kind==2:
                _,size=struct.unpack('>HH',exact(4));exact(size)
            else:raise GateError('Unexpected device response')
        raise GateError('Missing copied link')

    def step(self,step,cp):
        action=step['action']
        if action=='launch':
            if step.get('reset_to_home'):
                self.phone.adb('shell','am','force-stop',self.package)
            self.phone.adb('shell','monkey','-p',self.package,'-c','android.intent.category.LAUNCHER','1')
            time.sleep(1);return {}
        if action=='tap_visual':
            # Video playback can prevent Android's idle-based AX dump. An
            # inspected stable control patch is the alternative; old XML is
            # never a substitute for fresh screen evidence.
            import cv2,numpy as np
            reference=bound_path(self.item['root'],step['reference'])
            if digest(reference)!=step['reference_sha256']:raise GateError('Phone visual guard changed')
            activity=self.phone.adb('shell','dumpsys','activity','activities')
            resumed='\n'.join(x for x in activity.splitlines() if 'ResumedActivity' in x or 'mResumed' in x)
            if self.package not in resumed:raise GateError('Unexpected foreground phone app')
            current=cv2.imdecode(np.frombuffer(self.phone.adb('exec-out','screencap','-p',binary=True),np.uint8),cv2.IMREAD_COLOR)
            approved=cv2.imread(str(reference));x0,y0,x1,y1=step['rectangle'];x,y=step['point']
            if not (0<=x0<=x<x1<=1080 and 0<=y0<=y<y1<=2400):raise GateError('Visual phone point escapes observed control')
            if current.shape!=approved.shape:raise GateError('Phone display geometry changed')
            error=float(np.mean(np.abs(current[y0:y1,x0:x1].astype(float)-approved[y0:y1,x0:x1].astype(float))))
            if error>8:raise GateError('Phone visual control no longer matches inspected template')
            self.tap(x,y)
            return {'last_visual_guard_mean_error':error,'desktop_input':False}
        nodes=self.snapshot()
        if step.get('guard'):select(nodes,step['guard'])
        elif action not in {'assert','copy_link'}:
            raise GateError('Fresh UI guard required for every phone operation')
        if action=='assert':
            kind=step['kind'];labels=[n['label'] for n in nodes]
            if kind=='identity':
                if self.item['account']['expected_identity'] not in labels:
                    raise GateError('Bound account identity not visible')
                return {'identity_verified':True}
            if kind=='published_identity':
                if self.item['account']['expected_identity'] not in labels:
                    raise GateError('Published owner not visible')
                return {'published_identity_verified':True}
            if kind=='caption':
                if self.item['caption'] not in labels:raise GateError('Caption read-back differs')
                return {'caption_verified':True}
            if kind=='music':
                joined=' '.join(labels).casefold();music=self.plan['music']
                if not all(str(music[k]).casefold() in joined for k in ('title','artist')):
                    raise GateError('Wrong native catalogue recording')
                return {'music_verified':True}
            if kind=='cross_share_off':
                for selector in step.get('switches',[]):
                    switch=select(nodes,selector)
                    if switch.get('checked')!='false':raise GateError('Cross-platform auto-share must be off')
                if not step.get('switches'):raise GateError('Explicit cross-share switch evidence required')
                return {'cross_share_off':True}
            if kind=='visible':select(nodes,step['selector']);return {}
            raise GateError('Unknown assertion')
        if action=='share_media':
            if not cp.get('identity_verified'):raise GateError('Verify the bound account before media handoff')
            self.share_media();return {'phone_media_sha256':self.item['media_sha256']}
        if action in {'tap','publish'}:
            n=select(nodes,step['selector'])
            bounds=list(map(int,re.findall(r'\d+',n['bounds'])))
            self.tap((bounds[0]+bounds[2])//2,(bounds[1]+bounds[3])//2)
            if self.share_pending and n['label']=='Reels':self.share_pending=False
        elif action=='text':
            # Caller must select the observed input first, never an arbitrary field.
            select(nodes,step['input'])
            self.paste(self.item['caption'] if step.get('value')=='$caption' else step['value'])
        elif action=='back':self.tap(775,2335)
        elif action=='drag':
            x1,y1,x2,y2=step['points']
            for i in range(21):
                x=round(x1+(x2-x1)*i/20);y=round(y1+(y2-y1)*i/20)
                if not 0<=x<1080 or not 0<=y<2400:raise GateError('Drag outside phone')
                point=struct.pack('<HH',round(x*32767/1079),round(y*32767/2399))
                self.phone.report(71,b'\x01\x00'+point+b'\x01');time.sleep(.02)
            time.sleep(.6);self.phone.report(71,b'\x00\x00'+point+b'\x01')
        elif action=='sync':
            from .native_sync import audit_preview
            capture=self.folder/'preview-DIAGNOSTIC-ONLY.mp4'
            # Diagnostic capture is never pushed or used as production audio.
            command=[str(SCRCPY),'--serial='+self.endpoint,'--no-playback','--no-control',
                '--max-size=1280','--video-bit-rate=3M','--audio-codec=aac',
                '--record='+str(capture),'--time-limit='+str(min(65,max(20,int(self.plan.get('duration',15))+4)))]
            r=subprocess.run(command,capture_output=True,timeout=85,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            if r.returncode:raise GateError('Native audio preview capture failed')
            music=self.plan['music']
            proof=audit_preview(self.item['media'],bound_path(self.item['root'],music['reference']),
                                capture,music['excerpt_start_seconds'],self.plan.get('geometry',{}))
            write(self.folder/'sync.json',proof)
            if not proof['sync_verified']:raise GateError('Native preview failed word-marker sync')
            return {'sync_verified':True,'sync_receipt':str(self.folder/'sync.json'),
                    'capture_sha256':digest(capture)}
        elif action=='copy_link':
            if not any(n['label'] in {'Copied','Link copied','Link copied to clipboard'} for n in nodes):
                raise GateError('Native Copy link confirmation missing')
            return {'permalink':self.clipboard_link()}
        return {}
