"""Fresh-process ONE queue dispatcher; no Codex/chat session is required.

The company scheduler calls tick. HELIOS hands the bound commission to ECHO;
normal ONE seat admission prevents conflicting channel tasks. This private
lane claims only its own reserved jobs and leaves every other queue untouched.
"""
from __future__ import annotations
import argparse
import json
import os
import threading
import time
from datetime import datetime, timezone, timedelta
from pathlib import Path
from .core import write
from .crosspost import BRAND, CHANNEL, DEFAULT_HOME
from .mobile_queue import policy

LANE='shloka_meta_mobile_v1'


def tick(home=DEFAULT_HOME, *, probe_only=False, seconds=240):
    from openjarvis.one_agents import runtime, job_recovery
    from openjarvis.one_agents.youtube_production import resource_lease
    p=policy(home); root=Path(p['mission_root'])
    original=runtime.enqueue_job
    def enqueue(*args,**kwargs):
        kwargs['reserved']=True
        return original(*args,**kwargs)
    runtime.enqueue_job=enqueue
    slot=int(time.time()//900)
    payload={'brand':BRAND,'channel_id':CHANNEL,'root':str(root),
             'mission_id':'shloka-meta-crossposting','action':'meta_crosspost_status' if probe_only else 'meta_crosspost_daily',
             'execution_lane':LANE,'home':str(Path(home).resolve()),'publish_authorized':not probe_only,
             'outputs':p['outputs']}
    completed=[]
    try:
        with resource_lease(Path(home)/'service','tick'):
            head=enqueue('helios',json.dumps(payload),mode='execute',
                         dedupe_key=f'shloka-meta-mobile:{slot}:{probe_only}')
            deadline=time.monotonic()+seconds
            while time.monotonic()<deadline:
                with runtime._connect() as db:
                    ids=[r[0] for r in db.execute("""SELECT id FROM jobs WHERE status='reserved'
                       AND json_extract(CASE WHEN json_valid(task) THEN task ELSE '{}' END,'$.execution_lane')=?
                       AND agent_id IN ('helios','echo') ORDER BY created_at""",(LANE,)).fetchall()]
                job=None
                for ident in ids:
                    job=runtime.claim_job(ident)
                    if job:break
                if not job:
                    if not ids:break
                    time.sleep(2);continue
                stop=threading.Event()
                def heartbeat():
                    while not stop.wait(10):
                        job_recovery.heartbeat(runtime._connect,job['id'])
                thread=threading.Thread(target=heartbeat,daemon=True);thread.start()
                try:
                    # This process imports the committed code afresh each tick.
                    result=runtime.execute_job(job)
                    if result.get('governed')=='refused':
                        runtime.mark_blocked(job['id'],result)
                    else:runtime.finish_job(job['id'],result)
                    completed.append({'id':job['id'],'agent':job['agent_id'],'result':result})
                except Exception as exc:
                    runtime.fail_job(job['id'],type(exc).__name__)
                    completed.append({'id':job['id'],'error':type(exc).__name__})
                finally:stop.set();thread.join(timeout=2)
            receipt={'head_job':head['id'],'completed':completed,
                     'at_ist':datetime.now(timezone(timedelta(hours=5,minutes=30))).isoformat(),
                     'chat_session_required':False,'probe_only':probe_only}
            write(Path(home)/'service-last-run.json',receipt)
            return receipt
    finally:runtime.enqueue_job=original


def probe(home):
    from .mobile_bridge import connect, ADB
    import subprocess
    endpoint=connect()
    packages=subprocess.run([str(ADB),'-s',endpoint,'shell','pm','list','packages'],
                 capture_output=True,text=True,timeout=20,check=True,
                 creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)).stdout
    from .mobile_queue import status
    return {'status':'PHONE_READY','endpoint':endpoint,
            'facebook_installed':'package:com.facebook.katana' in packages.splitlines(),
            'instagram_installed':'package:com.instagram.android' in packages.splitlines(),
            'queue':status(home),'published':False,'desktop_input':False}


def main():
    p=argparse.ArgumentParser();p.add_argument('--home',default=str(DEFAULT_HOME));p.add_argument('--probe-only',action='store_true')
    a=p.parse_args();print(json.dumps(tick(a.home,probe_only=a.probe_only),ensure_ascii=True))


if __name__=='__main__':main()
