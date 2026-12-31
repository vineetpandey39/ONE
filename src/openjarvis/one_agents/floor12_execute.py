"""Bounded HELIOS repairs for a verified private YATRA production."""
from pathlib import Path
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time

B, SRC, ENC, ART, HOOK, HAND, SUB, DUB = (
    'Voice cleanup B','Speaker & pitch · source','Speaker & pitch · encoded',
    'Thumbnail research','Three scored hooks','Hand, grip & proportion QC',
    'Translated subtitles','Published audio dubs')
FOCUS='Opening camera focus'
OWNERS={B:'YATRA',FOCUS:'YATRA',SRC:'YATRA',ENC:'YATRA',ART:'ARES',HOOK:'LYRA',HAND:'ARES',SUB:'ECHO',DUB:'ECHO'}
HOME=Path(os.environ.get('OPENJARVIS_HOME','E:/ONE-Suite/data'))
LAO=Path.home()/'Documents/LAO'


def sha(file):
    with file.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()


def load(path):
    return json.loads(path.read_bytes().decode('utf-8-sig'))


def save(path,data):
    tmp=path.with_suffix('.tmp')
    tmp.write_text(json.dumps(data,ensure_ascii=False),encoding='utf8')
    os.replace(tmp,path)


def ff(*args):
    subprocess.run(['ffmpeg','-nostdin','-v','error',*map(str,args)],check=True,timeout=480)


def report_stage(owner,jid,detail=None):
    # Repair workers are separate processes. Never replace or clear a different job.
    try:
        from filelock import FileLock
        from . import stages
        with FileLock(str(stages._lock_path()),timeout=2):
            current=stages.get_stages().get(owner,{})
            if current and current.get('repair_id')!=jid:
                return
            if detail:
                stages._set_stage_locked(owner,stages.EXECUTING,detail,repair_id=jid)
            elif current:
                stages._set_stage_locked(owner,stages.IDLE)
    except Exception:
        pass  # Stage telemetry is best effort. The signed-in dashboard still has progress.json.


def wait_gpu(update,deadline):
    from . import render_priority
    notified=False
    while render_priority.paused():
        if time.monotonic()>=deadline:
            raise render_priority.LocalDeferred(render_priority.REASON)
        if not notified:
            update('Waiting for Blender · retrying automatically')
            notified=True
        time.sleep(5)
    if notified:
        update('GPU available · resuming')


def timing_ok(video,audio):
    from decimal import Decimal
    return abs(Decimal(str(video))-Decimal(str(audio)))<=Decimal('0.100')


def rebuild(root,out):
    import one_audio
    import subscribe_overlay
    edit=root/'edit'
    clean=out/'narration.clean.wav'
    receipt=one_audio.clean_normalized_narration(edit/'narration.before-cleanup.wav',clean)
    if 'voice-B' not in receipt['version']:
        raise ValueError('Unexpected cleanup version')
    # Remove exactly the old stem, preserving the original music and motion cues.
    soundtrack=out/'mix.m4a'
    ff('-i',edit/'soundtrack-premaster.wav','-i',edit/'soundtrack-voice.wav','-i',clean,
       '-filter_complex',"[0:a][1:a][2:a]amix=inputs=3:weights='1 -1 1':normalize=0:duration=first,loudnorm=I=-16:TP=-1.5:LRA=11",
       '-c:a','aac','-b:a','192k',soundtrack)
    schedule=load(edit/'subscribe-overlay-report.json')
    mixed=subscribe_overlay.mix_bell_sound(soundtrack,schedule,out)
    candidate=out/'review.mp4'
    ff('-i',edit/'master.mp4','-i',mixed,'-map','0:v:0','-map','1:a:0','-c','copy','-movflags','+faststart',candidate)
    def probe(p):
        rows=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_entries',
            'stream=codec_type,duration,nb_frames','-of','json',str(p)]))['streams']
        return {r['codec_type']:r for r in rows}
    streams=probe(candidate)
    if streams['video']!=probe(edit/'master.mp4')['video'] or not timing_ok(streams['video']['duration'],streams['audio']['duration']):
        raise ValueError('Timing mismatch')
    ff('-i',candidate,'-map','0:a','-f','null','-')
    return receipt


def voice(root,out,master):
    from one_voice_gate import verify
    segs=load(root/'narration/narration.segments.json')['segments']
    if not segs:raise ValueError('No source segments')
    rows=[]
    cursor=0
    for item in segs:
        path=Path(item['path']).resolve()
        if not path.is_relative_to((root/'narration').resolve()):
            raise ValueError('Unexpected audio path')
        end=cursor+float(item['seconds'])
        rows.append(dict(start=cursor,end=end) if master else dict(file=str(path)))
        cursor=end
    return verify(rows,out,master)['segments']


def saved_research(out,version):
    """Recover recent same-master research after a failed pixel review."""
    current=load(out/'progress.json')
    for folder in sorted(out.parent.glob('*/research.json'),key=lambda p:p.stat().st_mtime,reverse=True)[:5]:
        try:
            prev=load(folder.parent/'progress.json')
            if (prev.get('status')!='Partial' or not current.get('source')
                    or prev.get('video')!=current['video'] or prev.get('source')!=current['source']
                    or prev.get('steps',{}).get(ART,{}).get('status')!='Blocked'):
                continue
            ev=load(folder)
            if ev.get('version')!=version or not 0<=time.time()-ev['time']<21600 or len(ev['refs'])!=3:
                continue
            files=[]
            for ref in ev['refs']:
                src=folder.parent/ref['file']
                if (not re.fullmatch(r'[A-Za-z0-9_-]{11}[.]jpg',ref['file']) or
                        src.resolve().parent!=folder.parent or sha(src)!=ref['sha256']):
                    break
                files.append(src)
            if len(files)==3:
                for src in files:
                    shutil.copyfile(src,out/src.name)
                return ev
        except (OSError,ValueError,KeyError,TypeError,AttributeError):
            continue


def artwork(root,out,pkg,kind):
    from . import yatra_art_plan as art, sonia_thumbnail_review as vision
    if kind==HAND:
        folder=root/'thumbnail'
        image=folder/'final.png'
        receipt=load(folder/'thumbnail-receipt.json')
        row=next(r for r in receipt['variants'] if Path(r['path']).resolve().parent==folder and sha(Path(r['path']))==sha(image))
        dest=out/'winner.png'
        shutil.copyfile(image,dest)
        candidate=dict(row,path=str(dest))
        ref=Path(row.get('portrait') or receipt['portrait']).resolve()
        if not ref.is_relative_to(root.parent):raise ValueError('Reference outside YATRA')
        check=vision.review_candidates([candidate],reference=ref,title=pkg['recommended_title'],
            visual=row['story_visual'])[str(dest)]
        if check.get('status')!='reviewed' or not check.get('hand_contract_passed'):
            raise ValueError('Hand review requires inspection')
        return 'Winner checked · '+check['model']
    if not (out/'research.json').exists():
        ev=saved_research(out,art.research.VERSION) or art.research.collect(pkg,out)
        save(out/'research.json',ev)
    ev=load(out/'research.json')
    if not ev['refs']:raise ValueError('No peer thumbnails')
    if not (out/'analysis.json').exists():
        save(out/'analysis.json',art.analyze(ev['refs'],out))
    analysis=load(out/'analysis.json')
    if kind==ART:return f"{len(analysis)} references analyzed"
    script=art.scenes(root)
    hooks=art.ranked(art.seo(pkg,script,analysis),script,ev,analysis)
    if len(hooks)!=3:raise ValueError('Incomplete scoring')
    save(out/'hooks.json',hooks)
    return ' · '.join(str(h['text'])+' '+str(h['score']) for h in hooks)


def captions(root,out,delivery,kind):
    from . import sonia_captions as cap, youtube_publish
    vid=delivery['video_id']
    u=youtube_publish._load('youtube_api_upload')
    access,_=u.refresh_access(u.load_credentials())
    remote=u._own_video(access,vid)
    if remote['snippet']['channelId']!=cap.CHANNEL or remote['status']['privacyStatus']!='private':
        raise ValueError('Expected same private upload')
    if kind==DUB:
        save(out/'dub-check.json',dict(video=vid,original=remote['snippet'].get('defaultAudioLanguage'),verified=False))
        evidence=HOME/'floor12-reviews'/'studio'/(vid+'.json')
        if evidence.is_file():
            result=load(evidence)
            if (result.get('video')==vid and result.get('channel')==cap.CHANNEL
                    and result.get('url')=='https://studio.youtube.com/video/'+vid+'/translations'
                    and result.get('published') and result.get('checked')):
                save(out/'dub-check.json',result)
                return 'Verified',', '.join(result['published'])+' · Studio '+result['checked']
        return 'Pending','Studio audio track readback required'
    package=root/'seo/youtube-seo-package.json'
    srt=root/'subtitles/hi.srt'
    result=cap.register(package,dict(video_id=vid,delivery_verification=delivery),'hi',srt)
    if result['status']!='registered':raise ValueError('Registration failed')
    p=cap.home()/vid/'state.json'
    if load(p)['source_hash']!=sha(srt):raise ValueError('Caption source changed')
    if vid in cap.due():cap.process(u,vid)
    state=load(p)
    n=sum(r.get('status')=='serving' for r in state['tracks'].values())
    pending=len(state['pending'])
    if pending and state.get('error')=='OverflowError':
        from datetime import datetime,timezone,timedelta
        when=datetime.fromtimestamp(state['next'],timezone(timedelta(hours=5,minutes=30)))
        return 'Pending',f"{n} serving · {pending} pending · quota retry from {when:%d %b %H:%M} IST"
    return ('Pending' if pending or not n else 'Verified',f"{n} serving · {pending} pending · "+str(state.get('error') or 'ECHO'))


def retry_artwork(root,out,package,pkg,*,saved_only=False):
    """Reuse only a blocked sibling job with the same video, master and current research."""
    from . import yatra_art_plan as art
    current=load(out/'progress.json')
    for path in sorted(out.parent.glob('*/progress.json'),key=lambda p:p.stat().st_mtime,reverse=True):
        old=path.parent
        if not re.fullmatch('[a-f0-9]{24}',old.name) or old==out or old.is_symlink():continue
        run=load(path)
        if run.get('names')!=['Regenerate thumbnail']:continue
        if (run.get('status') not in ('Partial','Blocked') or run.get('video')!=current['video']
                or run.get('source')!=current['source'] or time.time()-run.get('time',0)>6*3600):return
        if saved_only and not all((old/'thumbnail'/f'variant-{i}-receipt.json').is_file() for i in range(1,5)):
            continue
        oldpkg=load(old/'seo'/package.name)
        variants=oldpkg['thumbnail'].get('variants',[])
        if not variants or not variants[0].get('plan_key'):return
        try:art.validate_strategy(old,pkg,variants)
        except (ValueError,KeyError,OSError,IndexError,TypeError):return
        if art.scenes(root)!=art.scenes(old):return
        key=variants[0]['plan_key']
        folder=old/'thumbnail-research'/key
        if time.time()-load(folder/'research.json')['time']>21600:return
        shutil.copytree(folder,out/'thumbnail-research'/key)
        pkg['thumbnail']['variants']=variants
        return old/'thumbnail'


def regenerate(root,out,data,update):
    from . import ares_thumbnail,runtime,sonia_art_gate
    from openjarvis.tools.lao_orchestrator import LaoOrchestratorTool
    env={}
    for line in (HOME.parent/'one.env').read_text(encoding='utf-8-sig').splitlines():
        key,_,value=line.partition('=')
        if key.strip().startswith('LAO_'):env[key.strip()]=value.strip().strip(chr(34)).strip(chr(39))
    for k in ('LAO_BASE_URL','LAO_EMAIL','LAO_PASSWORD','LAO_ACCESS_TOKEN','LAO_TOOL_TIMEOUT_SECONDS'):
        if env.get(k):os.environ[k]=env[k]
    package=out/'seo/youtube-seo-package.json'
    package.parent.mkdir(exist_ok=True)
    shutil.copyfile(root/'production-plan.json',out/'production-plan.json')
    pkg=load(root/'seo/youtube-seo-package.json')
    thumb=pkg['thumbnail']
    for field in ('manual','approved','locked','manual_hook','variants','chatgpt_prompt_template'):
        thumb.pop(field,None)
    pkg.pop('thumbnail_receipt',None)
    from .render_priority import LocalDeferred
    # A previous GPU interruption during local QC must not resubmit any art.
    saved_only=False
    for prior in sorted(out.parent.glob('*/progress.json'),key=lambda p:p.stat().st_mtime,reverse=True):
        if prior.parent==out:continue
        last=load(prior)
        if last.get('names')!=['Regenerate thumbnail']:continue
        if last.get('error')=='CalledProcessError' and not (prior.parent/'thumbnail').exists():continue
        err=prior.parent/'error-0.txt'
        saved_only=bool(last.get('video')==data['video'] and last.get('source')==data['source']
                        and err.is_file() and err.read_text(encoding='utf8').startswith('LocalDeferred ')
                        and (prior.parent/'thumbnail/variant-4-base.png').is_file())
        break
    previous=retry_artwork(root,out,package,pkg,saved_only=saved_only)
    if saved_only and not previous:raise ValueError('Missing complete prior batch for QC')
    save(package,pkg)
    deadline=time.monotonic()+2400
    def progress(message):
        update('Saved artwork QC '+message[16:] if saved_only and message.startswith('ChatGPT artwork ') else message)
    while True:
        try:
            receipt=ares_thumbnail.make_thumbnail_experiment(package,tool=LaoOrchestratorTool(),
                artifact_roots=runtime._YATRA_ROBOT_ARTIFACTS,progress=progress,history_root=root.parent,previous=previous,
                poll_seconds=12,max_wait_seconds=1350,saved_only=saved_only)
            break
        except LocalDeferred:
            if not saved_only or time.monotonic()>=deadline:raise
            time.sleep(3)
            wait_gpu(update,deadline)
    if not receipt.get('ok'):
        raise ValueError(receipt.get('error','No approved artwork'))
    final=sonia_art_gate.require(package)
    data.update(artwork=data['id'],art_sha=sha(final))
    return f"10 videos · 3 references · 3 hooks · 4 variants · {receipt['winning_hook']}"


def run(req):
    from . import runtime, sonia_captions
    sys.path[:0]=[str(LAO/'video-toolchain'),str(LAO/'yatra-edit')]
    base=(Path.home()/'Downloads/YATRA').resolve()
    root=(base/req['key']).resolve()
    names=req['names']
    rid=req['id']
    art='Regenerate thumbnail'
    owners={art:'ARES'} if names==[art] else OWNERS
    if (root.parent!=base or root.name!=req['key'] or not re.fullmatch('[0-9a-f]{24}',rid)
            or not names or not set(names)<=owners.keys() or len(names)!=len(set(names))):
        raise ValueError('Invalid request')
    folder=HOME/'floor12-reviews'/hashlib.sha256(('execute:YATRA:'+root.name).encode()).hexdigest()
    out=folder/rid
    state=out/'progress.json'
    data=load(state)
    if data['id']!=rid or data['names']!=names or data['status']!='Queued':raise ValueError('Outdated request')
    data.update(status='Running',pid=os.getpid())
    done=threading.Event()
    def tick():
        while not done.wait(4):(out/'heartbeat').touch()
    threading.Thread(target=tick,daemon=True).start()
    save(state,data)
    try:
        record=load(root/'seo/api-private-delivery-verification.json')
        delivery=record['delivery']
        master=root/'edit/master.mp4'
        package=load(root/'seo/youtube-seo-package.json')
        if (not delivery['verified'] or delivery['video_id']!=data['video'] or delivery['channel_id']!=sonia_captions.CHANNEL
                or package['brand']!='sonia_travel_vlogs' or delivery['privacy_status']!='private'
                or sha(master)!=record['master_sha256']):
            raise ValueError('Private master verification failed')
        if data.get('source',record['master_sha256'])!=record['master_sha256']:
            raise ValueError('Master changed before recovery')
        data['source']=record['master_sha256']
        data['repair_key']=root.name
        deadline=time.monotonic()+1200
        for i,name in sorted(enumerate(owners),key=lambda pair: pair[1] in (ART,HOOK,HAND,art)):
            if name not in names:continue
            entry=data['steps'][name]
            if entry['status']!='Queued':continue
            owner=owners[name].lower()
            jid=owner+'-repair-'+rid+'-'+str(i)
            entry.update(status='Running',job=jid)
            save(state,data)
            submitted=False
            try:
                job=dict(id=jid,floor_id='12',agent_id=owner,mode='execute',
                         task=json.dumps(dict(brand=package['brand'],stage='selected_repair',criterion=name,asset_folder=root.name)))
                status='Verified'
                def stage(message):
                    entry['detail']=message
                    save(state,data)
                    report_stage(owner,jid,f"{root.name[:40]} · {name} · {message[:90]}")
                report_stage(owner,jid,f"{root.name[:40]} · {name}")
                if name in (ART,HOOK,HAND,art):
                    wait_gpu(stage,deadline)
                # A GPU wait must not consume a one-time execution claim.
                entry.pop('unclaimed',None)
                submitted=True
                if runtime._govern(job) is not None:raise PermissionError('Governance refused')
                if name==art:
                    detail=regenerate(root,out,data,stage)
                elif name==B:
                    info=rebuild(root,out)
                    detail=info['version']+' · timing checked'
                    if FOCUS not in names:
                        data.update(review=rid,sha=sha(out/'review.mp4'))
                elif name==FOCUS:
                    from opening_city_focus import render_review
                    if B in names and data['steps'][B]['status']!='Verified':
                        raise ValueError('Voice repair failed')
                    def update(message):
                        entry['detail']=message
                        save(state,data)
                    path=out/'review.mp4'
                    candidate=out/'opening-review.mp4'
                    result=render_review(root,out,path if B in names else master,candidate,update)
                    update('Checking speaker and pitch on final encode')
                    count=voice(root,out,candidate)
                    result.update(segments=count,sha256=sha(candidate),job=jid,source_master=data['source'])
                    save(out/'opening-focus.json',result)
                    os.replace(candidate,path)
                    data.update(review=rid,sha=result['sha256'])
                    detail=' → '.join(result['cities'])+f" · {result['frames']} frames · {count} voice checks"
                elif name in (SRC,ENC):
                    if name==ENC and (B in names or FOCUS in names) and not data.get('review'):raise ValueError('No corrected master')
                    target=(out/'review.mp4' if data.get('review') else master) if name==ENC else None
                    detail=str(voice(root,out,target))+' segments checked'
                elif name in (ART,HOOK,HAND):
                    from .render_priority import LocalDeferred
                    while True:
                        try:
                            detail=artwork(root,out,package,name)
                            break
                        except LocalDeferred:
                            if time.monotonic()>=deadline:raise
                            time.sleep(3)
                            wait_gpu(stage,deadline)
                else:
                    status,detail=captions(root,out,delivery,name)
                entry.update(status=status,detail=detail)
            except Exception as exc:
                (out/f'error-{i}.txt').write_text(type(exc).__name__+' '+str(exc)[:500],encoding='utf8')
                from .render_priority import LocalDeferred
                if isinstance(exc,LocalDeferred) and not submitted and name in (ART,HOOK,HAND,art):
                    entry.update(retry='gpu',unclaimed=True)
                    entry.update(status='Pending',detail='Blender active · retry after render')
                else:
                    reason=str(exc) if str(exc).startswith('incomplete visual analysis for reference ') or str(exc) in ('Timing mismatch','No corrected master','Hand review requires inspection') else 'inspect receipt'
                    entry.update(status='Blocked',detail=type(exc).__name__+' · '+reason)
            finally:
                report_stage(owner,jid)
            save(state,data)
            runtime.floors_bridge.audit(agent_id=owner,floor_id='12',job_id=jid,correlation_id=rid,
                action='execute',approval_level='A0',status='completed' if entry['status']=='Verified' else 'blocked')
        data['status']='Verified' if all(x['status']=='Verified' for x in data['steps'].values()) else 'Partial'
    except Exception as exc:
        data.update(status='Blocked',error=type(exc).__name__)
        (out/'error.txt').write_text(str(exc)[:500],encoding='utf8')
    finally:
        done.set()
        save(state,data)


if __name__=='__main__':
    run(json.load(sys.stdin))
