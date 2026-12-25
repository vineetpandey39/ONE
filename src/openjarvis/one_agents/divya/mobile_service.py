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
from contextlib import contextmanager
from datetime import datetime, timezone, timedelta
from pathlib import Path
from .core import write
from .crosspost import BRAND, CHANNEL, DEFAULT_HOME
from .mobile_queue import policy

LANE='shloka_meta_mobile_v1'


@contextmanager
def service_lock(home):
    # OS ownership is released on process death; no stale sentinel can stop
    # all future scheduled runs. A concurrent tick exits without queue input.
    folder=Path(home)/'service';folder.mkdir(parents=True,exist_ok=True)
    handle=(folder/'tick.lock').open('a+b')
    try:
        handle.seek(0);handle.write(b'0');handle.flush();handle.seek(0)
        if os.name=='nt':
            import msvcrt
            msvcrt.locking(handle.fileno(),msvcrt.LK_NBLCK,1)
        else:
            import fcntl
            fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
        yield
    finally:handle.close()


def tick(home=DEFAULT_HOME, *, probe_only=False, seconds=240):
    from openjarvis.one_agents import runtime, job_recovery
    from .social_health import refresh as refresh_health
    refresh_health(home)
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
        with service_lock(home):
            if not probe_only:
                # Inspect local durable state before buying new queue IDs.
                # Account holds, absent recipes and unchanged completed posts
                # do not need HELIOS/ECHO or a governor/model investigation.
                from .mobile_queue import ingest, status
                from .crosspost import api_due, prepare_api
                blocked=[]
                for path in sorted(Path(p['outputs']).glob('*/publishing/meta-crosspost-ready.json')):
                    try:ingest(home,path);prepare_api(home,path)
                    except Exception as exc:blocked.append({'manifest':str(path),'reason':type(exc).__name__})
                queue=status(home)
                due=[r for r in queue['deliveries'] if r['state'] in {'READY','RETRY'}
                     and float(r.get('next_attempt') or 0)<=time.time()
                     and not p.get('holds',{}).get(r['platform'])]
                with runtime._connect() as db:
                    active=db.execute("""SELECT id,status FROM jobs WHERE status IN ('reserved','queued','running')
                        AND json_extract(CASE WHEN json_valid(task) THEN task ELSE '{}' END,'$.execution_lane')=?
                        LIMIT 1""",(LANE,)).fetchone()
                due=due or (p.get('api_route_enabled') is True and api_due(home))  # our own song, sent by API
                resume=bool(active and active['status']=='reserved' and p.get('enabled'))
                if not p.get('enabled') or (not due and not resume) or (active and not resume):
                    receipt={'status':'WAITING_EXISTING_JOB' if active else 'LOCAL_PREREQUISITE_MONITOR',
                             'queue':queue,'blocked_inputs':blocked,'enqueued':False,
                             'model_calls':0,'chat_session_required':False,
                             'existing_job':active['id'] if active else None,
                             'at_ist':datetime.now(timezone(timedelta(hours=5,minutes=30))).isoformat()}
                    write(Path(home)/'service-last-run.json',receipt)
                    return receipt
            head=({'id':active['id']} if not probe_only and resume else
                  enqueue('helios',json.dumps(payload),mode='execute',
                          dedupe_key=f'shloka-meta-mobile:{slot}:{probe_only}'))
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
                    if result.get('governed')=='refused' or result.get('status')=='BLOCKED':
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
            if probe_only:
                try:receipt['phone_probe']=probe(home)
                except Exception as exc:receipt['phone_probe']={'status':'UNAVAILABLE','reason':type(exc).__name__}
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
