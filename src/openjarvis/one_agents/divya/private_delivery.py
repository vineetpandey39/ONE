"""Source-bound private-only delivery admission, never public authorization."""
from pathlib import Path
from .core import read,write,digest,artifact,Blocked
from .floor12 import CHANNEL


def _validate(root,payload):
    root=Path(root).resolve();authpath=artifact(root,payload.get('authorization_path','runtime/owner-private-upload-authorization.json'))
    auth=read(authpath);m=read(root/'mission.json');pack=read(root/'publishing/package.json')
    if (auth.get('reviewer')!='Owner' or not auth.get('authorization_reference') or auth.get('private_upload_authorized') is not True
        or auth.get('root')!=str(root) or auth.get('mission_id')!=m['mission_id'] or auth.get('channel_id')!=CHANNEL
        or m.get('channel_id')!=CHANNEL or pack.get('channel_id')!=CHANNEL
        or auth.get('package_sha256')!=digest(root/'publishing/package.json') or auth.get('outputs')!=pack['outputs']
        or payload.get('authorization_sha256',digest(authpath))!=digest(authpath)):
        raise Blocked('Exact owner private upload authorization/package binding required')
    if pack.get('privacy')!='private' or pack.get('published') is not False or len(pack['outputs'])!=8:
        raise Blocked('Eight-output sealed private package required')
    if any(digest(artifact(root,name))!=sha for name,sha in pack['outputs'].items()):raise Blocked('Sealed package changed')
    from .thumbnail_freshness import publication_gate
    from .release_quality import require_no_hold
    from .publishing import require_private_review_source
    publication_gate(root);require_no_hold(root);require_private_review_source(root)
    audit=read(root/'runtime/floor12-naad-audit.json')
    if audit.get('status')!='REVIEW_READY':raise Blocked('Actual final NAAD quality package required')
    seo=read(root/'publishing/youtube-seo-package.json')
    if seo.get('owner')!='ARES' or seo.get('channel_id')!=CHANNEL or not seo.get('description_audit',{}).get('ok') or not seo.get('seo_strategy_audit',{}).get('ok'):
        raise Blocked('Actual ARES SEO handoff/audits required')
    return root,authpath,auth,pack


def initialize(root,payload):
    root,ap,auth,pack=_validate(root,payload)
    bindings={**pack['outputs'],str(ap.relative_to(root)):digest(ap),'runtime/floor12-naad-audit.json':digest(root/'runtime/floor12-naad-audit.json')}
    steps=[{'action':'private_upload','payload':{'output_role':'long','private_upload_authorized':True}},
           {'action':'private_upload','payload':{'output_role':'shorts','private_upload_authorized':True}},
           {'action':'verify_private_uploads','payload':{'output_role':'long'},'wait_for_server':'long'},
           {'action':'verify_private_uploads','payload':{'output_role':'shorts'},'wait_for_server':'shorts'},
           {'action':'review_remote_thumbnail','payload':{'role':'long'}},
           {'action':'review_remote_thumbnail','payload':{'role':'shorts'}},
           {'action':'private_delivery_finalize','payload':{'authorization_path':str(ap.relative_to(root)),'authorization_sha256':digest(ap)}}]
    for step in steps:step['bindings']=bindings
    value={'approved':True,'reviewer':'Owner private authorization validated by ECHO','mission_id':auth['mission_id'],'root':str(root),'scope':'OWNER_AUTHORIZED_PRIVATE_DELIVERY_ONLY','owner_authorization_path':str(ap.relative_to(root)),'owner_authorization_sha256':digest(ap),'steps':steps}
    packet=root/'runtime/production-stage-admissions.json';state=root/'runtime/production-continuation.json'
    if packet.exists() and read(packet)!=value:
        old=read(packet);s=read(state) if state.exists() else {};rows=s.get('steps',{})
        if s.get('admission_sha256')!=digest(packet) or len(rows)!=len(old.get('steps',[])) or any(row.get('status')!='COMPLETE' for row in rows.values()):raise Blocked('Existing production admission active; normal reconciliation required')
        archive=root/'runtime/private-delivery-admission-history'/digest(packet);archive.mkdir(parents=True,exist_ok=True)
        (archive/'production-stage-admissions.json').write_bytes(packet.read_bytes());(archive/'production-continuation.json').write_bytes(state.read_bytes());state.unlink()
    if not packet.exists() or read(packet)!=value:write(packet,value)
    return {'status':'PRIVATE_DELIVERY_GRAPH_ADMITTED','packet_sha256':digest(packet),'public_authorized':False,'uploads_performed_by_initializer':0,'automatic_worker_continuation':True}


def finalize(root,payload):
    root,ap,auth,pack=_validate(root,payload)
    from .publishing import client
    rows=[]
    for role,expected in [('long',{'long'}),('shorts',{'short-1','short-2'})]:
        receipt=read(root/f'publishing/private-upload-{role}-receipt.json');rb=read(root/f'publishing/private-upload-{role}-readback.json')
        if receipt.get('status')!='UPLOADED_PRIVATE' or rb.get('status')!='PRIVATE_CHANNEL_SEO_READBACK_VERIFIED' or rb.get('published') is not False or {x['id'] for x in rb['items']}!=expected or len(rb['items'])!=len(expected):raise Blocked('Actual role-bound private readbacks required')
        for row in rb['items']:
            if row.get('visibility')!='private' or row.get('channel_id')!=CHANNEL or not all(row.get(k) for k in ('channel_verified','privacy_verified','title_verified','description_verified','tags_verified')):raise Blocked('Private identity/metadata readback failed')
            prior=next((x for x in receipt['items'] if x['id']==row['id']),{})
            if prior.get('video_id')!=row['video_id'] or prior.get('master_sha256')!=row['master_sha256']:raise Blocked('Upload/readback identities differ')
            upload=read(root/f'publishing/upload-{row["id"]}.json');media=Path(upload['master'])
            if digest(media)!=row['master_sha256'] or not media.resolve().is_relative_to(root) or str(media.relative_to(root)) not in pack['outputs']:raise Blocked('Private media no longer sealed')
            rows.append(row)
    ids=[x['video_id'] for x in rows]
    if len(set(ids))!=3:raise Blocked('Three distinct private video IDs required')
    remote_reviews=_remote_reviews(root)
    module,access,_,channel=client(root)
    if channel['id']!=CHANNEL:raise Blocked('Publisher channel differs')
    actual=module._json('https://www.googleapis.com/youtube/v3/videos?part=snippet,status,processingDetails&id='+','.join(ids),headers={'Authorization':'Bearer '+access}).get('items',[])
    if len(actual)!=3 or {v['id'] for v in actual}!=set(ids) or any(v['snippet']['channelId']!=CHANNEL or v['status']['privacyStatus']!='private' or v['status'].get('publishAt') or v.get('processingDetails',{}).get('processingStatus')!='succeeded' for v in actual):raise Blocked('Private unscheduled processing-complete remote proof required')
    result={'status':'PRIVATE_PREVIEWS_READY','package_sha256':digest(root/'publishing/package.json'),'owner_authorization_sha256':digest(ap),'items':rows,'uploaded':True,'published':False,'public_authorized':False,'server_processing_verified':True,'remote_thumbnail_reviews':remote_reviews}
    write(root/'publishing/private-delivery-receipt.json',result);return result


def authorize(root,payload):
    """Bind an existing episode-owned private intent to the finished package."""
    from .core import fingerprint,selected_music
    root=Path(root).resolve();ip=artifact(root,payload.get('intent_path','reviews/private-upload-standing-intent.json'))
    intent=read(ip);m=read(root/'mission.json');pack=read(root/'publishing/package.json')
    ownerpath=root/'reviews/music-and-pronunciation.json';owner=read(ownerpath)
    quote='Ab sab videos direct upload karo, and agent mn end to end bake-in ho jana chahiye step'
    if (intent.get('reviewer')!='Owner' or intent.get('private_upload_authorized') is not True
        or intent.get('standing_authorization_reference')!=quote or not intent.get('current_build_authorization_reference')
        or intent['current_build_authorization_reference']!=owner.get('authorization_reference') or owner.get('approved') is not True
        or intent.get('root')!=str(root) or intent.get('mission_id')!=m['mission_id'] or intent.get('channel_id')!=CHANNEL
        or m.get('channel_id')!=CHANNEL or intent.get('lyrics_sha256')!=fingerprint(m['lyrics'])
        or intent.get('native_audio_sha256')!=digest(selected_music(root)) or intent.get('owner_audio_review_sha256')!=digest(ownerpath)
        or any(intent.get(k) is True for k in ('public_authorized','long_public_authorized','shorts_public_authorized'))
        or payload.get('intent_sha256')!=digest(ip)):
        raise Blocked('Immutable current episode owner private intent/source required')
    if pack.get('privacy')!='private' or pack.get('published') is not False or pack.get('channel_id')!=CHANNEL or len(pack.get('outputs',{}))!=8 or any(digest(artifact(root,n))!=h for n,h in pack['outputs'].items()):
        raise Blocked('Actual sealed eight-output private package required')
    from .thumbnail_freshness import publication_gate
    from .release_quality import require_no_hold
    from .publishing import require_private_review_source
    publication_gate(root);require_no_hold(root);require_private_review_source(root)
    if read(root/'runtime/floor12-naad-audit.json').get('status')!='REVIEW_READY':raise Blocked('Final NAAD quality package required')
    seo=read(root/'publishing/youtube-seo-package.json')
    if seo.get('owner')!='ARES' or seo.get('channel_id')!=CHANNEL or not seo.get('description_audit',{}).get('ok') or not seo.get('seo_strategy_audit',{}).get('ok'):raise Blocked('ARES SEO audits required')
    auth={'reviewer':'Owner','private_upload_authorized':True,'authorization_reference':quote+'; current episode: '+intent['current_build_authorization_reference'],
          'root':str(root),'mission_id':m['mission_id'],'channel_id':CHANNEL,'package_sha256':digest(root/'publishing/package.json'),'outputs':pack['outputs'],
          'source_intent_path':str(ip.relative_to(root)),'source_intent_sha256':digest(ip),'lyrics_sha256':intent['lyrics_sha256'],'native_audio_sha256':intent['native_audio_sha256'],
          'owner_audio_review_sha256':digest(ownerpath),'public_authorized':False}
    target=root/'runtime/owner-private-upload-authorization.json'
    if target.exists() and read(target)!=auth:raise Blocked('Existing private authorization differs; reconcile without replacement')
    if not target.exists():write(target,auth)
    return {'status':'SEALED_PACKAGE_PRIVATE_AUTHORIZATION_BOUND','authorization_path':str(target.relative_to(root)),'authorization_sha256':digest(target),'source_intent_sha256':digest(ip),'public_authorized':False,'provider_calls':0}


def _remote_reviews(root):
    """Validate current exact CDN/local binding and actual saved model evidence."""
    from .remote_thumbnail_review import sources,validate
    from .core import fingerprint
    from openjarvis.one_agents.planexium_adapters import _marked_json
    result=[]
    for role,filename in [('long','long-remote-thumbnail.json'),('shorts','shorts-remote-thumbnail-technical.json')]:
        binding,_,_=sources(root,{'role':role});path=Path(root)/'reviews'/filename
        if not path.is_file():raise Blocked('Actual CDN model comparison receipt missing')
        q=read(path);work=Path(root)/'qa/remote-thumbnail-review'/fingerprint(binding)[:24]
        response=work/'actual-response.json';rawpath=work/'raw-response.json';checkpoint=work/'provider.json'
        if not response.is_file() or not rawpath.is_file() or not checkpoint.is_file():raise Blocked('Actual CDN model response lineage missing')
        actual=read(response);raw=read(rawpath)
        if q.get('approved') is not True or q.get('human_owner_approval_claimed') is not False or any(q.get(k)!=v for k,v in binding.items()) or not q.get('provider_job_id') or q.get('actual_response_sha256')!=digest(response) or actual.get('binding')!=binding or raw.get('binding')!=binding or actual.get('job_id')!=q['provider_job_id'] or raw.get('job_id')!=q['provider_job_id'] or read(checkpoint).get('job_id')!=q['provider_job_id'] or actual.get('verdict')!=q.get('actual_verdict'):
            raise Blocked('Current CDN/local/video hashes or actual model provenance changed')
        verdict=_marked_json(raw.get('raw_response',''),'BEGIN_SHLOKA_REMOTE_THUMB_JSON','END_SHLOKA_REMOTE_THUMB_JSON')
        if verdict!=q['actual_verdict']:raise Blocked('Actual CDN raw response differs')
        validate(verdict)
        result.append({'role':role,'review_sha256':digest(path),'actual_response_sha256':digest(response),'raw_response_sha256':digest(rawpath),'provider_job_id':q['provider_job_id'],'binding_sha256':fingerprint(binding)})
    return result
