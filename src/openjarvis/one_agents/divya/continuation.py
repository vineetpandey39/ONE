"""Clock and success-only provider continuation for the dedicated Shloka worker."""
import json,time
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
from filelock import FileLock
from .core import read,write,digest,Blocked
CHANNEL='UCBT4mvZShb768lDFc6NcUvw'
DAYS=('Shiva','Hanuman','Ganesh','Vishnu','Lakshmi','Hanuman','Surya')
def validate_request(payload,policy):
 from datetime import date
 day=date.fromisoformat(payload['production_date']);root=Path(payload['root']).resolve()
 if day!=datetime.now(ZoneInfo('Asia/Kolkata')).date() or root!=Path(policy['output_root']).resolve()/('shloka-daily-'+day.isoformat()) or payload.get('channel_id')!=CHANNEL or payload.get('deity')!=DAYS[day.weekday()]:raise Blocked('Current daily date/channel/root/weekday scope required')
 return root

def commission(job,enqueue,policy,day):
 root=Path(policy['output_root'])/('shloka-daily-'+day.isoformat())
 if (root/'mission.json').exists():return {'status':'EXISTING_MISSION_PRESERVED','root':str(root),'published':False,'cost_credits':0}
 root.mkdir(parents=True,exist_ok=True)
 payload={'brand':'shloka_by_shloka','channel_id':CHANNEL,'mission_id':root.name,'root':str(root.resolve()),'production_date':day.isoformat(),'deity':DAYS[day.weekday()],'action':'daily_lyrics_draft','execution_lane':'shloka_daemon_v1','manual_preproduction_authorized':True,'origin_job':str(job.get('id') or 'daily-clock')}
 queued=enqueue('helios',json.dumps(payload,ensure_ascii=False),mode='execute',reserved=True,dedupe_key='shloka:original-daily-draft:'+day.isoformat())
 result={'status':'DRAFT_QUEUED_OWNER_LYRICS_APPROVAL_REQUIRED','root':str(root),'job_id':queued['id'],'published':False,'cost_credits':0,'paid_music_authorized':False}
 write(root/'runtime/daily-draft-request.json',result);return result

def draft(payload):
 from .autonomy import load_policy
 from .daily_lyrics_provider import generate
 from .original_daily_intake import prepare
 policy=load_policy();root=validate_request(payload,policy)
 if (root/'mission.json').exists():return {'status':'EXISTING_MISSION_PRESERVED','root':str(root),'mission_id':root.name,'new_provider_requests':0,'published':False}
 if payload.get('editorial_revision'):
  from .daily_lyrics_recovery import consume_revision
  result=consume_revision(payload)
 else:result=generate(payload)
 return prepare({**payload,**result,'manual_preproduction_authorized':True})

def bindings(root):
 names=['mission.json','lyrics-cues.json','edit/v2/vocals-first-plan.json','review-package/devotional-emotion-hooks.json','audio/master.wav','edit/unbranded/short-01-v2.mp4','edit/unbranded/short-02-v2.mp4']
 if (root/'mission.json').exists():
  names += [s['image'] for s in read(root/'mission.json').get('scenes',[]) if s.get('image')]
 names.append('audio/composition.wav')
 return {name:digest(root/name) for name in names if (root/name).is_file()}

def provider_poll_seconds(root, payload):
    # This changes only read-only status calls for in-order native image QC.
    config = root / 'config.json'
    if payload.get('action') == 'native_image_review' and config.is_file():
        if read(config).get('fast_native_image_qc_status') is True:
            return 30
    return 120


def pending(job,payload,exc):
 root=Path(payload['root']);native=getattr(exc,'provider_job_id',None)
 if not native:return
 path=root/'runtime/provider-continuations'/(''.join(c for c in str(job['id']) if c.isalnum() or c in '-_')+'.json')
 if path.exists():return
 write(path,{'status':'WAITING_PROVIDER','original_job_id':job['id'],'agent_id':job['agent_id'],'payload':json.loads(job['task']) if job.get('task') else payload,'native_job_id':native,'bindings':bindings(root),'next_poll':time.time()+provider_poll_seconds(root,payload),'new_provider_requests':0})

def resume(root,enqueue,inspect=None,now=None):
 root=Path(root);now=time.time() if now is None else now;results=[]
 polled=0
 for path in sorted((root/'runtime/provider-continuations').glob('*.json')):
  with FileLock(str(path)+'.lock',timeout=0):
   v=read(path)
   if v['status']!='WAITING_PROVIDER' or v['next_poll']>now:continue
   if polled>=20:break
   polled+=1
   if bindings(root)!=v['bindings']:v['status']='SOURCE_CHANGED_REVIEW_REQUIRED';write(path,v);continue
   next_poll=now+provider_poll_seconds(root,v['payload'])
   v['next_poll']=next_poll;write(path,v)
   if inspect is None:
    from openjarvis.tools.lao_orchestrator import LaoOrchestratorTool
    observed=LaoOrchestratorTool().execute(action='status',job_id=v['native_job_id'],process_name='')
    if not observed.success:continue
    status=observed.metadata['job']['status']
   else:status=inspect(v['native_job_id'])
   if status in ('Successful','Completed'):
    payload={**v['payload'],'provider_result_consumption_of':v['original_job_id']}
    queued=enqueue(v['agent_id'],json.dumps(payload,ensure_ascii=False),mode='execute',reserved=True,dedupe_key='shloka:provider-result:'+v['original_job_id']+':'+v['native_job_id'])
    v.update(status='RESULT_CONSUMPTION_QUEUED',consumption_job_id=queued['id'])
   elif status in ('Failed','Stopped','Cancelled','Canceled'):v.update(status='PROVIDER_TERMINAL_REVIEW_REQUIRED',provider_status=status)
   else:v['next_poll']=next_poll
   write(path,v);results.append(v['status'])
 return results

def tick(enqueue):
 from .autonomy import load_policy
 policy=load_policy()
 if policy.get('enabled') is not True:return
 for root in Path(policy['output_root']).glob('shloka-daily-*'):
  resume(root,enqueue)
  from .authorized_publication import admitted_current_publication
  if (root/'mission.json').exists() and (read(root/'mission.json').get('native_image_review_required') is True or admitted_current_publication(root)):
   from .production_continuation import advance
   from openjarvis.one_agents import runtime
   advance(root,enqueue,runtime.get_job)
 clock=policy.get('daily_preproduction') or {}
 if clock.get('enabled') is not True:return
 local=datetime.now(ZoneInfo('Asia/Kolkata'));due=clock.get('time_ist','07:00')
 if local.strftime('%H:%M')<due:return
 target=Path(policy['state_root'])/'daily-clock.json';target.parent.mkdir(parents=True,exist_ok=True)
 with FileLock(str(target)+'.lock',timeout=0):
  if target.exists() and read(target).get('date')==local.date().isoformat():return
  result=commission({'id':'shloka-daily-clock'},enqueue,policy,local.date())
  write(target,{'date':local.date().isoformat(),'result':result,'paid_music_authorized':False})
