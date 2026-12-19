"""Staged Long-thumbnail maintenance; sealed delivery and Short assets stay immutable."""
from pathlib import Path
import shutil
from urllib.parse import urlparse
from urllib.request import urlopen,Request
from .core import read,write,digest,Blocked,selected_music

CANON='publishing/thumbnails/thumbnail-golden-blue-v2.jpg'
BASE='publishing/long-thumbnail-maintenance'
POINTER='publishing/current-long-thumbnail.json'

def owned(root,path):
    p=(Path(root)/str(path)).resolve()
    if not p.is_relative_to(Path(root).resolve()) or not p.is_file():raise Blocked('Maintenance artifact escaped mission or missing')
    return p

def compose(root,payload):
    from .thumbnail_style import render_thumbnails
    root=Path(root).resolve();brief=read(owned(root,payload['brief_path']));art=owned(root,brief['art']);out=(root/payload['output_dir']).resolve()
    if not out.is_relative_to(root/'publishing') or out==root/'publishing' or out.is_relative_to(root/'publishing/thumbnails'):raise Blocked('Maintenance compositor requires a separate staged publishing directory')
    if out.exists() and any(out.iterdir()):raise Blocked('Staged revision directory already populated')
    return render_thumbnails(read(root/'config.json'),art,out,brief['title_lines'],brief['subtitle'],[],creative=brief,landscape_hook=' '.join(brief['title_lines']))

def scope(root,payload):
    releasepath=root/'publishing/public-release-long-receipt.json';release=read(releasepath)
    if (payload.get('generic_current_long') is not True or payload.get('owner_revision_requested') is not True
        or not payload.get('authorization_reference') or release.get('status')!='PUBLISHED_LONG_PUBLIC'
        or payload.get('video_id')!=release.get('video_id') or len(release.get('items',[]))!=1
        or release['items'][0].get('id')!='long' or release['items'][0].get('video_id')!=release['video_id']):raise Blocked('Exact authorized already-public Long required')
    from .floor12 import CHANNEL
    if release.get('channel_id')!=CHANNEL:raise Blocked('Wrong release channel')
    packagepath=root/'publishing/package.json';package=read(packagepath);checks={}
    for name,sha in package['outputs'].items():
        if digest(owned(root,name))!=sha:raise Blocked('Sealed package artifact changed')
        checks[name]=sha
    for name in ['publishing/package.json','publishing/upload-long.json','publishing/public-release-long-receipt.json','runtime/music-request.json']:
        checks[name]=digest(owned(root,name))
    for name in ['publishing/long-public-final-handoff.json','publishing/long-only-delivery-receipt.json']:
        if (root/name).exists():checks[name]=digest(root/name)
    for p in (root/'publishing').glob('*.json'):
        if p!=root/POINTER:checks[str(p.relative_to(root))]=digest(p)
    for p in (root/'runtime').glob('*handoff*.json'):
        checks[str(p.relative_to(root))]=digest(p)
    audio=selected_music(root);checks[str(audio.relative_to(root))]=digest(audio)
    if digest(root/'edit/unbranded/master.mp4')!=release['master_sha256']:raise Blocked('Public Long media changed')
    expected=read(root/'publishing/upload-long.json');seo=read(root/'publishing/seo.json')
    if expected.get('recommended_title')!=seo['title'] or expected.get('description')!=seo['description'] or set(expected.get('tags',[]))!=set(seo['tags']):raise Blocked('Long metadata differs from sealed SEO')
    return release,checks,expected

def unchanged(root,checks):
    if any(digest(owned(root,name))!=sha for name,sha in checks.items()):raise Blocked('Protected sealed delivery changed during thumbnail maintenance')

def candidate(root,release):
    c=read(root/'qa/long-thumbnail-maintenance-candidate.json');image=owned(root,c['canonical_path']);art=owned(root,c['art']);brief=owned(root,c['brief_path']);mobile=owned(root,c['mobile_path']);fresh=owned(root,c['freshness_receipt'])
    if not image.is_relative_to(root/'publishing') or image.is_relative_to(root/'publishing/thumbnails'):raise Blocked('New Long thumbnail must remain in staging')
    if c.get('video_id')!=release['video_id'] or c.get('owner_revision_requested') is not True or not c.get('authorization_reference'):raise Blocked('Candidate authorization changed')
    if digest(image)!=c['canonical_sha256'] or digest(art)!=c['art_sha256'] or digest(fresh)!=c['freshness_receipt_sha256']:raise Blocked('Candidate source changed')
    freshness=read(fresh)
    if freshness.get('status')!='DECLARED_FEATURE_FRESHNESS_PASS' or freshness.get('art_sha256')!=digest(art):raise Blocked('Exact semantic freshness pass required')
    if c['master_sha256']!=release['master_sha256'] or c['seo_sha256']!=digest(root/'publishing/seo.json') or c['package_sha256']!=digest(root/'publishing/package.json'):raise Blocked('Candidate delivery binding changed')
    current=read(root/POINTER)['thumbnail_sha256'] if (root/POINTER).exists() else digest(root/CANON)
    if c['previous_canonical_sha256']!=current:raise Blocked('Candidate previous-thumbnail binding changed')
    auditpath=root/'qa/thumbnail-revision-audit/actual-current-cdn.json';audit=read(auditpath)
    if (audit.get('video_id')!=release['video_id'] or audit.get('privacy')!='public'
        or audit.get('sha256')!=c.get('expected_previous_remote_sha256')
        or digest(owned(root,audit['path']))!=audit['sha256']):raise Blocked('Expected remote preimage lacks source-bound audit')
    review=read(root/'qa/long-thumbnail-maintenance-review.json')
    if (review.get('reviewer')!='Parent Codex technical visual review' or review.get('image_sha256')!=digest(image)
        or not all(review.get('checks',{}).get(k) is True for k in ['full_crown','all_faces_clear','large_hook','mobile_readable','distinct_composition'])):raise Blocked('Exact parent full/mobile visual QC required')
    from PIL import Image
    with Image.open(image) as im:
        if im.size!=(1280,720):raise Blocked('Canonical staged thumbnail must be1280x720')
    return c,image,[art,brief,mobile,fresh,auditpath,owned(root,audit['path']),root/'qa/long-thumbnail-maintenance-review.json']

def remote_preimage(actual,base,expected):
    import hashlib
    sizes=actual.get('snippet',{}).get('thumbnails') or {}
    if not sizes:raise Blocked('Current public thumbnail metadata missing')
    url=max(sizes.values(),key=lambda x:int(x.get('width',0))*int(x.get('height',0)))['url'];u=urlparse(url)
    if u.scheme!='https' or not (u.hostname or '').endswith('.ytimg.com'):raise Blocked('Unexpected preimage thumbnail host')
    with urlopen(Request(url,headers={'User-Agent':'ONE-thumbnail-maintenance-preimage'}),timeout=30) as response:data=response.read(8*1024*1024+1)
    if len(data)>8*1024*1024:raise Blocked('Remote preimage exceeds bounded evidence limit')
    sha=hashlib.sha256(data).hexdigest();path=base/f'preimage-{sha}.jpg';path.write_bytes(data)
    if sha!=expected:raise Blocked('Current remote thumbnail changed since reviewed preimage; no thumbnail update submitted')
    return {'path':str(path),'sha256':sha,'url':url}

def run(root,payload):
    from .publishing import client
    from .private_readback import verify_snippet
    from .floor12 import CHANNEL
    root=Path(root).resolve();phase=payload.get('phase','apply');release,checks,expected=scope(root,payload)
    if phase not in {'apply','readback'}:raise Blocked('Unsupported maintenance phase')
    base=root/BASE;intentpath=base/'intent.json'
    c,image,evidence=candidate(root,release) if phase=='apply' and not intentpath.exists() else (None,None,[])
    module,access,_,channel=client(root)
    if channel['id']!=CHANNEL or (module.ledger_load().get(release['master_sha256']) or {}).get('video_id')!=release['video_id']:raise Blocked('Public Long account/ledger mismatch')
    actual=module._own_video(access,release['video_id']);verify_snippet(actual,expected,'public')
    if phase=='readback':
        intent=read(intentpath)
        if intent.get('status')!='ACKNOWLEDGED_CURRENT_THUMBNAIL_SELECTED':raise Blocked('Readback requires acknowledged maintenance, never resubmits')
        unchanged(root,intent['protected_outputs']);pointer=read(root/POINTER)
        if digest(owned(root,pointer['thumbnail_path']))!=pointer['thumbnail_sha256']:raise Blocked('Selected staged image changed')
        sizes=actual['snippet'].get('thumbnails') or {};url=max(sizes.values(),key=lambda x:int(x.get('width',0))*int(x.get('height',0)))['url'];u=urlparse(url)
        if u.scheme!='https' or not (u.hostname or '').endswith('.ytimg.com'):raise Blocked('Unexpected remote thumbnail host')
        target=base/'remote-current.jpg'
        with urlopen(Request(url,headers={'User-Agent':'ONE-thumbnail-maintenance-readback'}),timeout=30) as response:data=response.read(8*1024*1024+1)
        if len(data)>8*1024*1024:raise Blocked('Remote thumbnail exceeds bounded evidence limit')
        target.write_bytes(data)
        result={'status':'PUBLIC_LONG_SEO_VERIFIED_REMOTE_IMAGE_PENDING_VISUAL_REVIEW','video_id':release['video_id'],'remote_thumbnail_path':str(target),'remote_thumbnail_sha256':digest(target),'remote_thumbnail_url':url,'previous_remote_thumbnail_sha256':intent.get('previous_remote_sha256'),'same_bytes_as_previous':digest(target)==intent.get('previous_remote_sha256'),'thumbnail_update_calls':0,'sealed_delivery_unchanged':True}
        write(base/'readback.json',result);return result
    if intentpath.exists():
        intent=read(intentpath)
        if intent.get('status')=='ACKNOWLEDGED_CURRENT_THUMBNAIL_SELECTED':return {**intent,'reused':True,'thumbnail_update_calls':0}
        raise Blocked('Prior maintenance outcome requires read-only reconciliation; no repeated thumbnail update')
    base.mkdir(parents=True,exist_ok=True)
    preimage=remote_preimage(actual,base,c['expected_previous_remote_sha256'])
    rollback=base/'rollback';rollback.mkdir(exist_ok=False)
    archived={}
    paths=[root/name for name in checks]+[root/'qa/long-thumbnail-maintenance-candidate.json',*evidence]
    paths+=list((root/'publishing').glob('*readback*.json'))
    for name in ['publishing/thumbnails/golden-blue-thumbnail-manifest.json','review-package/thumbnail-brief.json','runtime/youtube-upload-ledger.json',POINTER]:
        if (root/name).exists():paths.append(root/name)
    for path in paths:
        target=rollback/path.relative_to(root);target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(path,target);archived[str(path.relative_to(root))]=digest(target)
    intent={'status':'SUBMITTING','video_id':release['video_id'],'master_sha256':release['master_sha256'],'candidate_sha256':digest(image),'protected_outputs':checks,'archived_evidence':archived,'authorization_reference':payload['authorization_reference'],'previous_remote_sha256':preimage['sha256'],'verified_remote_preimage':preimage,'maximum_thumbnail_update_calls':1,'automatic_retry':False}
    prepared=module.prepare_thumbnail(image);intent['uploaded_payload_sha256']=digest(prepared);write(intentpath,intent)
    module.set_thumbnail(access,release['video_id'],prepared)
    intent['status']='REMOTE_ACKNOWLEDGED';write(intentpath,intent)
    verify_snippet(module._own_video(access,release['video_id']),expected,'public');unchanged(root,checks)
    write(root/POINTER,{'video_id':release['video_id'],'thumbnail_path':str(image),'thumbnail_sha256':digest(image),'art_sha256':c['art_sha256'],'maintenance_intent':str(intentpath),'sealed_canonical_not_overwritten':True})
    intent['status']='ACKNOWLEDGED_CURRENT_THUMBNAIL_SELECTED';write(intentpath,intent);return intent
