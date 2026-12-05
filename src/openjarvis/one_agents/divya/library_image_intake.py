"""Bounded ALANKAAR intake of real, hash-approved portrait image artifacts."""
import json
import time
from pathlib import Path
from PIL import Image
from .core import read, write, artifact, digest, Blocked


def scan(root, expected_count=16, planned=()):
    root=Path(root);approvals_path=root/'qa/image-approvals.json'
    try:approvals=read(approvals_path).get('images',[]) if approvals_path.exists() else []
    except (OSError,ValueError):approvals=[]
    approved={str(row.get('image')):row for row in approvals if row.get('accepted') is True}
    names=list(planned) if planned else sorted(str(p.relative_to(root)).replace('\\','/')
         for p in (root/'images').glob('*.png'))
    accepted=[];pending=[];rejected=[];hashes=set();present=0
    for name in names:
        path=artifact(root,name)
        if not path.is_relative_to(root/'images') or path.suffix.lower()!='.png':
            raise Blocked('Intake assets must be PNGs in this mission images directory')
        if not path.is_file():pending.append({'image':name,'reason':'file not present'});continue
        present+=1;approval=approved.get(name)
        if not approval:pending.append({'image':name,'reason':'visual approval pending'});continue
        try:
            sha=digest(path)
            if approval.get('sha256')!=sha:
                pending.append({'image':name,'reason':'approval hash does not match current image'});continue
            with Image.open(path) as image:
                if image.format!='PNG':raise ValueError('File content is not PNG')
                width,height=image.size;image.load()
            if width<720 or height<1280:raise ValueError('Portrait resolution below 720x1280')
            if abs(width/height-9/16)>.035:raise ValueError('Image is not a portrait 9:16 composition')
            if digest(path)!=sha:
                pending.append({'image':name,'reason':'file changed during intake'});continue
            if sha in hashes:raise ValueError('Duplicate image content is not a distinct scene')
            hashes.add(sha);accepted.append({'image':name,'sha256':sha,'width':width,'height':height,
                                           'visual_reviewer':approval.get('reviewer','owner')})
        except (OSError,ValueError) as exc:rejected.append({'image':name,'reason':str(exc)})
    ready=len(accepted)==expected_count and not rejected and (not planned or len(names)==expected_count)
    return {'status':'READY' if ready else 'WAITING_FOR_IMAGES','expected_count':expected_count,
            'present_count':present,'accepted_count':len(accepted),'accepted':accepted,
            'pending':pending,'rejected':rejected,'visual_approval_required':True}


def intake(root, *, job=None, max_wait_seconds=1200, poll_seconds=3):
    root=Path(root);plan_path=root/'review-package/image-intake-plan.json'
    deadline=time.monotonic()+min(1200,max(0,float(max_wait_seconds)));previous=None
    while True:
        if job:
            from openjarvis.one_agents import runtime
            runtime._require_active_job(job,'ingest Shloka image artifacts')
        plan=read(plan_path) if plan_path.exists() else {}
        expected=int(plan.get('expected_count',16))
        if not 1<=expected<=40:raise Blocked('Image intake expected count must be 1-40')
        result=scan(root,expected,plan.get('images') or [])
        result.update(job_id=job.get('id') if job else None,policy='approved-portrait-image-intake-v1')
        signature=json.dumps(result,sort_keys=True)
        if signature!=previous:
            write(root/'qa/library-image-intake.json',result);previous=signature
            if job:
                from openjarvis.one_agents import stages
                stages.set_stage('alankaar',stages.EXECUTING,
                    f"Shloka image intake: {result['accepted_count']}/{expected} verified; "
                    f"{result['present_count']} files present; awaiting remaining approved artifacts",
                    job_id=job['id'],brand='shloka_by_shloka',mission_id=read(root/'mission.json')['mission_id'])
        if result['status']=='READY':return result
        if time.monotonic()>=deadline:
            result['status']='BLOCKED';result['reason']='Image intake deadline reached; missing or rejected approvals remain'
            write(root/'qa/library-image-intake.json',result)
            raise Blocked(result['reason'])
        time.sleep(min(max(.1,poll_seconds),max(0,deadline-time.monotonic())))
