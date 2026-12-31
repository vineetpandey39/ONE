"""Lossless recovery of a real creative response; no provider retry or image approval."""
import copy
import json
from pathlib import Path
from .core import Blocked, digest, fingerprint, read, require_review, write

CHANNEL = 'UCBT4mvZShb768lDFc6NcUvw'
VERSION = 'creative-bible-object-text-v1'


def project(root, payload, *, get_job=None):
    from .autonomy import load_policy
    from .worker import lyrics_binding
    from .daily_creative_provider import VERSION as CREATIVE_VERSION, validate_package
    from openjarvis.one_agents.planexium_adapters import _marked_json
    root=Path(root).resolve();m=read(root/'mission.json');policy=load_policy()
    if (m.get('brand')!='shloka_by_shloka' or m.get('channel_id')!=CHANNEL or policy['channel_id']!=CHANNEL
            or root!=Path(policy['output_root']).resolve()/m['mission_id'] or m.get('composition_type')!='original_bhajan'):
        raise Blocked('Exact original Shloka mission required')
    require_review(root,'lyrics',lyrics_binding(m))
    for stop in ('stop.request','runtime/stop.request','runtime/owner-stop-pilot.json','reviews/release-hold.json'):
        if (root/stop).exists():raise Blocked('Operator hold prevents creative recovery')
    if get_job is None:
        from openjarvis.one_agents.runtime import get_job
    job=get_job(payload['failed_job_id']);task=json.loads(job['task']);result=json.loads(job['result'])
    if (job.get('agent_id')!='alankaar' or job.get('status') not in {'completed','blocked','failed'}
            or task.get('action')!='daily_creative_package' or Path(task['root']).resolve()!=root
            or task.get('mission_id')!=m['mission_id'] or task.get('channel_id')!=CHANNEL
            or result.get('_blocked') is not True
            or result.get('blocked_reason') not in {'Identity and native-frame direction required','Prior creative dispatch/response stopped; explicit reconciliation required'}):
        raise Blocked('Actual rejected creative-package job required')
    folder=root/'runtime/daily-creative-provider';rp=folder/'response.json';sp=folder/'stopped.json';cp=folder/'context.json'
    if digest(rp)!=payload['response_sha256'] or digest(sp)!=payload['stop_sha256']:
        raise Blocked('Rejected creative response or stop evidence changed')
    record=read(rp);saved=read(cp);raw=read(folder/'raw.json');checkpoint=read(folder/'provider.json');stop=read(sp)
    source=saved['source'];binding=fingerprint({'source':source,'version':CREATIVE_VERSION})
    if (saved['binding']!=binding or record['binding']!=binding or raw['binding']!=binding
            or stop.get('binding')!=binding or stop.get('reason')!='CREATIVE_SCHEMA_REVIEW_REQUIRED'
            or source['mission_id']!=m['mission_id'] or source['deity']!=m['deity'] or source['title']!=m['title']
            or source['lyrics_sha256']!=fingerprint(m['lyrics']) or source['lyrics']!=m['lyrics']
            or source['lyric_sections']!=m['lyric_sections'] or source['lyrics_review_sha256']!=digest(root/'reviews/lyrics.json')
            or not record.get('provider_job_id') or raw.get('provider_job_id')!=record['provider_job_id']
            or checkpoint.get('job_id')!=record['provider_job_id']
            or fingerprint(_marked_json(raw['raw_response'],'BEGIN_SHLOKA_DAILY_CREATIVE_JSON','END_SHLOKA_DAILY_CREATIVE_JSON'))!=fingerprint(record['response'])):
        raise Blocked('Actual creative provider or approved lyric lineage changed')
    value=copy.deepcopy(record['response']);bible=value.get('visual_consistency_bible')
    def textual(v):
        # Text, or a non-empty list of text (e.g. camera_language); both survive json.dumps unchanged.
        return (isinstance(v,str) and bool(v.strip())) or (
            isinstance(v,list) and bool(v) and all(isinstance(x,str) and x.strip() for x in v))
    if not isinstance(bible,dict) or not bible or not all(isinstance(k,str) and k.strip() and textual(v) for k,v in bible.items()):
        raise Blocked('Only a labeled textual bible object may be losslessly adapted')
    value['visual_consistency_bible']=json.dumps(bible,ensure_ascii=False,indent=2)
    assert json.loads(value['visual_consistency_bible'])==bible
    validate_package(value,m)
    candidate={**value,'status':'MODEL_CREATIVE_DRAFT_REVIEW_REQUIRED','owner_approved':False,'mission_adopted':False,
       'provider_provenance':{'session':'shloka-chatgpt','provider_job_id':record['provider_job_id'],
          'response_sha256':digest(rp),'context_sha256':digest(cp),'source_binding_sha256':binding,
          'schema_recovery':{'version':VERSION,'field':'visual_consistency_bible','method':'JSON_OBJECT_TO_TEXT',
             'failed_job_id':payload['failed_job_id'],'input_object_sha256':fingerprint(bible),
             'normalized_text_sha256':fingerprint(value['visual_consistency_bible']),'human_review_claimed':False}}}
    return root,m,candidate


def run(root,payload,*,get_job=None):
    root,m,candidate=project(root,payload,get_job=get_job)
    target=root/'review-package/creative-schema-recovery-candidate.json'
    if target.exists() and fingerprint(read(target))!=fingerprint(candidate):raise Blocked('Existing recovery candidate differs; no overwrite')
    write(target,candidate)
    result={'status':'CREATIVE_SCHEMA_ADAPTED_NO_NEW_PROVIDER','candidate_path':str(target),
            'candidate_sha256':digest(target),'source_lyrics_sha256':fingerprint(m['lyrics']),
            'response_sha256':payload['response_sha256'],'stop_sha256':payload['stop_sha256'],
            'provider_job_id':candidate['provider_provenance']['provider_job_id'],
            'new_provider_requests':0,'images_generated':0,'image_approvals_granted':False}
    write(root/'runtime/creative-schema-recovery/candidate-receipt.json',result);return result


def adopt(root,payload,*,get_job=None):
    root,m,expected=project(root,payload,get_job=get_job)
    target=root/'review-package/creative-schema-recovery-candidate.json';candidate=read(target)
    receipt=read(root/'runtime/creative-schema-recovery/candidate-receipt.json')
    if receipt['candidate_sha256']!=digest(target) or fingerprint(candidate)!=fingerprint(expected):
        raise Blocked('Adapted candidate differs from exact actual response')
    output=root/'runtime/creative-schema-recovery/adoption.json'
    if output.exists():
        prior=read(output)
        if prior['candidate_sha256']!=digest(target) or prior['scenes_sha256']!=fingerprint(m.get('scenes')):raise Blocked('Adopted recovered scenes changed')
        return prior
    if (root/'publishing/package.json').exists() or (root/'edit/unbranded/master.mp4').exists() or any(p.is_file() for p in root.glob('images*/**/*.png')):
        raise Blocked('Cannot replace existing images or sealed production')
    archive=root/'runtime/creative-schema-recovery/mission-before-adoption.json'
    if not archive.exists():write(archive,m)
    scenes=[]
    for n,source in enumerate(candidate['scenes']):
        scene={**source,'prompt':candidate['visual_consistency_bible']+' '+source['prompt'],
               'image_review_status':'QC_PENDING','duration_provisional':True}
        if n:scene.update(force_reference_image=True,reference_image=candidate['scenes'][0]['image'])
        scenes.append(scene)
    from .daily_creative_provider import VERSION as CREATIVE_VERSION
    m.update(scenes=scenes,visual_consistency_bible=candidate['visual_consistency_bible'],
             visual_quality_profile=CREATIVE_VERSION,canonical_reference_review_required=True,native_image_review_required=True)
    write(root/'mission.json',m)
    for name,key in (('thumbnail-brief','thumbnail_brief'),('metadata-brief','metadata_brief')):
        write(root/f'review-package/{name}.json',{**candidate[key],'draft_review_status':'AGENT_TEXT_DRAFT_NOT_IMAGE_REVIEW',
                'creative_candidate_sha256':digest(target),'schema_recovery_version':VERSION})
    result={'status':'RECOVERED_CREATIVE_TEXT_ADOPTED_NATIVE_REVIEWS_PENDING','candidate_sha256':digest(target),
            'scenes_sha256':fingerprint(scenes),'source_lyrics_sha256':fingerprint(m['lyrics']),
            'new_provider_requests':0,'images_generated':0,'image_approvals_granted':False,'human_owner_image_approval_claimed':False}
    write(output,result);return result
