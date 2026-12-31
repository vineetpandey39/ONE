"""Resume only explicitly deferred private Floor 12 work. Never replay an image submission."""
import hashlib
import re
import time
from pathlib import Path

from filelock import FileLock, Timeout

from . import floor12_execute as f

CREATE = "Regenerate thumbnail"
VISUAL = (f.ART, f.HOOK, f.HAND)
STORE = f.HOME / "floor12-reviews"


def pending(data, folder, now, paused, due):
    age = now - data['time']
    if data['status'] != 'Partial' or age < 0 or age > 7*86400:
        return []
    result = []
    for name, step in data['steps'].items():
        if step['status'] != 'Pending':
            continue
        if name == f.SUB and data['video'] in due:
            result.append(name)
        if (name in (*VISUAL, CREATE) and step.get('retry') == 'gpu'
                and step.get('attempts', 0) < 3 and age < 86400 and not paused
                and (name != CREATE or not (folder / 'thumbnail').exists())):
            result.append(name)
    return result


def link_art(data, art, folder):
    """Credit the regenerated review only, never the original uploaded thumbnail."""
    from . import sonia_art_gate
    if (art.get('status') != 'Verified' or art.get('names') != [CREATE]
            or not data.get('source') or art.get('source') != data['source']
            or art['video'] != data['video'] or art['time'] < data['time']
            or art.get('artwork') != folder.name or art['id'] != folder.name):
        return
    package = folder/'seo/youtube-seo-package.json'
    final = sonia_art_gate.require(package)
    if f.sha(final) != art['art_sha']:
        return
    key = f.load(package)['thumbnail']['variants'][0]['plan_key']
    plan = f.load(folder/'thumbnail-research'/key/'plan.json')
    if len(plan['analysis']) != 3 or len(plan['hooks']) != 3:
        return
    descriptions = {f.ART:'3 references analyzed', f.HAND:'Regenerated winner passed hand QC',
                    f.HOOK:' · '.join(str(h['text'])+' '+str(h['score']) for h in plan['hooks'])}
    for name in VISUAL:
        step = data['steps'].get(name, {})
        if step.get('status') == 'Pending' and step.get('retry') == 'gpu':
            step.update(status='Verified', evidence_job=art['id'], evidence_sha=art['art_sha'],
                        detail=descriptions[name]+' · review '+art['id'][-8:])


def reconcile(pointer, due):
    from . import render_priority, sonia_captions as cap
    receipt = f.load(pointer)
    if not receipt.get('steps') or not receipt.get('video'):
        return
    rid = receipt['id']
    if not re.fullmatch('[0-9a-f]{24}', rid):
        return
    folder = pointer.parent/rid
    path = folder/'progress.json'
    if not path.is_file():return
    data = f.load(path)
    key = data.get('repair_key')
    if (receipt['video']!=data['video'] or receipt['names']!=data['names'] or not key or Path(key).name != key or key in ('.','..') or not re.fullmatch(r'[\w-]{11}',data['video']) or data['id'] != rid or data['status'] != 'Partial'
            or hashlib.sha256(('execute:YATRA:'+key).encode()).hexdigest() != pointer.parent.name
            or not 0 <= time.time()-data['time'] <= 7*86400):
        return
    root = Path.home()/'Downloads/YATRA'/key
    record = f.load(root/'seo/api-private-delivery-verification.json')
    delivery = record['delivery']
    if (not delivery['verified'] or delivery['privacy_status']!='private'
            or delivery['video_id']!=data['video'] or delivery['channel_id']!=cap.CHANNEL
            or record['master_sha256']!=data.get('source')):
        return
    other = pointer.with_name('art.json' if pointer.name=='state.json' else 'state.json')
    oid = None
    if other.exists():
        oid = f.load(other)['id']
        if not re.fullmatch('[0-9a-f]{24}', oid):
            return
        sibling = f.load(pointer.parent/oid/'progress.json')
        if sibling['status'] in ('Running', 'Queued'):
            return
        if other.name == 'art.json' and any(data['steps'].get(k,{}).get('status')=='Pending' for k in VISUAL):
            link_art(data,sibling,pointer.parent/oid)
    step = data['steps'].get(f.SUB,{})
    if step.get('status') == 'Pending':
        p = cap.home()/data['video']/'state.json'
        if p.exists():
            state = f.load(p)
            if state['video']==data['video'] and state['source_hash']==f.sha(Path.home()/'Downloads/YATRA'/key/'subtitles/hi.srt'):
                n = sum(t.get('status')=='serving' for t in state['tracks'].values())
                step.update(detail=f"{n} serving · {len(state['pending'])} pending · ECHO")
                if state.get('error')=='OverflowError' and state['pending']:
                    from datetime import datetime, timezone, timedelta
                    when = datetime.fromtimestamp(state['next'], timezone(timedelta(hours=5,minutes=30)))
                    step['detail']+=f' · quota retry from {when:%d %b %H:%M} IST'
                if not state['pending'] and all(state['tracks'].get(k,{}).get('status')=='serving' for k in cap.targets('hi')):
                    step.update(status='Verified')
    if all(s['status']=='Verified' for s in data['steps'].values()):
        data['status']='Verified'
    names = pending(data,folder,time.time(),render_priority.paused(),due)
    if f.load(pointer)['id']!=rid or (other.exists() and f.load(other)['id']!=oid):
        return
    if names:
        for name in names:
            entry=data['steps'][name]
            entry.update(status='Queued',attempts=entry.get('attempts',0)+1)
        data['status']='Queued'
        (folder/'heartbeat').touch()
    if data != f.load(path):
        f.save(path,data)
    if names:
        f.run(dict(key=key,id=rid,names=data['names']))


def sweep():
    from . import sonia_captions
    due = set(sonia_captions.due())
    for kind in ('art.json','state.json'):
        for pointer in STORE.glob('*/'+kind):
            if not re.fullmatch('[0-9a-f]{64}',pointer.parent.name):
                continue
            if time.time()-pointer.stat().st_mtime > 7*86400:
                continue
            try:
                with FileLock(str(pointer.parent/'recovery.lock'),timeout=0):
                    reconcile(pointer,due)
            except Timeout:
                continue
            except Exception as exc:
                f.save(pointer.parent/'recovery-error.json',dict(error=type(exc).__name__,time=time.time()))


if __name__=='__main__':
    sweep()
