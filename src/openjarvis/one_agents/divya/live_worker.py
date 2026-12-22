"""Dedicated live lane using the existing queue, governance and seat admission.

Only explicitly queued Shloka jobs tagged shloka_daemon_v1 are eligible.
The07:00 IST clock queues approval-first drafts; no lyric/spend approval is inferred.
"""
import os,time,json,threading
from pathlib import Path
from .core import write,Blocked

LANE='shloka_daemon_v1'

def eligible_job_ids(db):
    return [r[0] for r in db.execute("SELECT id FROM jobs WHERE status='reserved' AND json_extract(CASE WHEN json_valid(task) THEN task ELSE '{}' END,'$.brand')='shloka_by_shloka' AND json_extract(CASE WHEN json_valid(task) THEN task ELSE '{}' END,'$.execution_lane')=? ORDER BY created_at",(LANE,)).fetchall()]

def run():
    from openjarvis.one_agents import runtime,job_recovery
    from openjarvis.one_agents.youtube_production import resource_lease
    home=Path(os.environ['OPENJARVIS_HOME'])/'shloka-worker'
    home.mkdir(parents=True,exist_ok=True)
    original=runtime.enqueue_job
    def enqueue(*args,**kwargs):
        kwargs['reserved']=True
        return original(*args,**kwargs)
    runtime.enqueue_job=enqueue
    from filelock import FileLock
    with FileLock(str(home/'worker.instance.lock'),timeout=0):
        import hashlib,marshal,subprocess
        from . import continuation
        write(home/'loaded-runtime.json',{'pid':os.getpid(),'started_at':time.time(),'source_revision':subprocess.check_output(['git','rev-parse','HEAD'],cwd=Path(__file__).resolve().parents[4],text=True).strip(),'continuation_module_sha256':hashlib.sha256(Path(continuation.__file__).read_bytes()).hexdigest(),'imported_tick_code_sha256':hashlib.sha256(marshal.dumps(continuation.tick.__code__)).hexdigest(),'imported_resume_code_sha256':hashlib.sha256(marshal.dumps(continuation.resume.__code__)).hexdigest(),'lane':LANE})
        import importlib
        loaded={}
        for name in ('production_continuation','floor12','daily_lyrics_provider','native_image_review','sequential_timing','daily_creative_provider','portrait_review_provider','hook_creative_provider','devotional_hooks','moving_storyboard','canonical_reference_provider','long_encoded_review','encoded_long_audio_audit','encoded_short_transport','scene_overlays','revision_v2','portrait_follow','measured_copy_provider','thumbnail_review_provider','authorized_publication','remote_thumbnail_review','private_delivery','derived_storyboard','source_extent_guard','focused_scene_adoption','hook_source_direction','short_derivative_transport_audit','short_audio_edit_agent','curated_overlays','render_preset_recovery'):
            module=importlib.import_module('.'+name,__package__)
            loaded[name]={'sha256':hashlib.sha256(Path(module.__file__).read_bytes()).hexdigest(),'callables':{k:hashlib.sha256(marshal.dumps(v.__code__)).hexdigest() for k,v in vars(module).items() if callable(v) and hasattr(v,'__code__') and v.__module__==module.__name__}}
        write(home/'loaded-production-modules.json',{'pid':os.getpid(),'loaded_at':time.time(),'modules':loaded})
        while not (home/'stop.request').exists():
            write(home/'status.json',{'pid':os.getpid(),'state':'IDLE','heartbeat':time.time(),'lane':LANE})
            try:
                from .continuation import tick
                tick(runtime.enqueue_job)
                write(home/'continuation-health.json',{'status':'READY','heartbeat':time.time()})
            except Exception as exc:
                write(home/'continuation-health.json',{'status':'BLOCKED','error_type':type(exc).__name__,'heartbeat':time.time()})
            with runtime._connect() as db:
                rows=eligible_job_ids(db)
            job=None
            for row in rows:
                job=runtime.claim_job(row)
                if job:break
            if not job:
                time.sleep(2);continue
            stop=threading.Event()
            def heartbeat():
                while not stop.wait(10):
                    job_recovery.heartbeat(runtime._connect,job['id'])
                    write(home/'status.json',{'pid':os.getpid(),'state':'RUNNING','job_id':job['id'],'heartbeat':time.time(),'lane':LANE})
            thread=threading.Thread(target=heartbeat,daemon=True);thread.start()
            try:
                result=runtime.execute_job(job)
                if result.get('governed')=='refused':raise Blocked(result.get('reason','Governance refused'))
                runtime.finish_job(job['id'],result)
            except Blocked as exc:
                runtime.mark_blocked(job['id'],{'status':'BLOCKED','blocked_reason':str(exc),'published':False})
            except Exception as exc:
                runtime.fail_job(job['id'],type(exc).__name__)
            finally:
                stop.set();thread.join(timeout=2)
        write(home/'status.json',{'pid':os.getpid(),'state':'STOPPED','heartbeat':time.time(),'lane':LANE})

if __name__=='__main__':run()
