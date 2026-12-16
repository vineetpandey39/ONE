"""One reversible thumbnail-only revision of the already-public Ganesh Long."""
from pathlib import Path
import shutil
from datetime import datetime,timezone
from .core import read,write,digest,Blocked

VIDEO='F73Zg79V5t8'
MASTER='cd197a3f69f3cba1fb2f4a1b39d23146d020d06ce9fe84778c4dbca99ec78226'
SEO='69821112213f9f34d65fba7e9bd3d828f605b7021366dd22c27e6bc813204490'
OLD='b57ee3e9a8f511bb261fa8a5733fa8a1c004dc08a1b443c0b0373f6ece3c8f4a'
CANON='publishing/thumbnails/thumbnail-golden-blue-v2.jpg'
MANIFEST='publishing/thumbnails/golden-blue-thumbnail-manifest.json'
PREVIEW='publishing/thumbnails/thumbnail-mobile-preview-only.jpg'
BRIEF='review-package/thumbnail-brief.json'
BASE='publishing/thumbnail-compassion-v2'

def profile(revision='compassion-v2'):
    if revision=='compassion-v2':return {'revision':revision,'base':BASE,'old':OLD,'qa':'thumbnail-compassion-v2'}
    if revision=='spacing-v3':return {'revision':revision,'base':'publishing/thumbnail-spacing-v3',
        'old':'9b3b607bacd21bee59432ea9ae9d701adef33318ecab938b44137de8913fab78','qa':'thumbnail-spacing-v3',
        'art_sha256':'2abdc7db8a6ac691488774c221a350aad6924fe84da52cec914a1f0881d2d9a6'}
    raise Blocked('Unsupported fixed thumbnail revision')

def inside(root,value):
    p=(root/str(value)).resolve()
    if not p.is_relative_to(root.resolve()) or not p.is_file():raise Blocked('Thumbnail revision asset escaped mission or missing')
    return p

def candidate(root,p):
    c=read(root/f"qa/{p['qa']}-candidate.json")
    rendered=c['rendered'];image=inside(root,rendered['canonical_upload']['path'])
    if digest(image)!=rendered['canonical_upload']['sha256']:raise Blocked('Rendered thumbnail changed')
    art=inside(root,c['art']);brief=inside(root,c['brief_path']);fresh=inside(root,c['freshness_receipt'])
    if digest(art)!=c['art_sha256']:raise Blocked('Revision art changed')
    freshness=read(fresh)
    if (digest(fresh)!=c.get('freshness_receipt_sha256') or freshness.get('status')!='DECLARED_FEATURE_FRESHNESS_PASS'
            or freshness.get('art_sha256')!=c['art_sha256']):raise Blocked('Exact source-bound freshness pass required')
    if p['revision']=='spacing-v3':
        current=read(root/MANIFEST);before=current['creative'];after=read(brief)
        if ((c.get('revision_kind') or c.get('revision_category'))!='TYPOGRAPHY_ONLY_REUSE'
                or c['art_sha256']!=current.get('art_sha256') or c['art_sha256']!=p['art_sha256']):raise Blocked('Spacing revision must reuse exact current artwork')
        if c['brief_path']!='review-package/thumbnail-spacing-v3-brief.json':raise Blocked('Exact spacing brief required')
        if any(before.get(k)!=after.get(k) for k in ('art','title_lines','subtitle','hooks','semantic_features')):raise Blocked('Spacing revision cannot change artwork, hook or semantic composition')
    if (c['previous_canonical_sha256']!=p['old'] or c['master_sha256']!=MASTER or c['seo_sha256']!=SEO):raise Blocked('Revision candidate source binding mismatch')
    review=read(root/f"qa/{p['qa']}-review.json")
    if review.get('reviewer')!='Parent Codex technical visual review' or review.get('image_sha256')!=digest(image):raise Blocked('Exact parent visual review required')
    checks=('full_crown','all_faces_clear','large_hook','mobile_readable', 'line_spacing_clear' if p['revision']=='spacing-v3' else 'distinct_composition')
    if not all(review.get('checks',{}).get(k) is True for k in checks):raise Blocked('Incomplete visual QC')
    from PIL import Image
    with Image.open(image) as im:
        if im.size!=(1280,720):raise Blocked('Canonical upload must be1280x720')
    return c,image,brief,fresh

def baseline(root):
    package=read(root/'publishing/package.json');outputs=package['outputs']
    if digest(root/'edit/unbranded/master.mp4')!=MASTER or digest(root/'publishing/seo.json')!=SEO:raise Blocked('Public media/SEO source changed')
    checked={}
    for name,sha in outputs.items():
        if name.replace('\\','/')==CANON:continue
        p=inside(root,name)
        if digest(p)!=sha:raise Blocked('Packaged media, Short cover or SEO changed')
        checked[name]=sha
    expected=read(root/'publishing/upload-long.json')
    checked['publishing/upload-long.json']=digest(root/'publishing/upload-long.json')
    seo=read(root/'publishing/seo.json')
    if (expected.get('recommended_title')!=seo.get('title') or expected.get('description')!=seo.get('description')
            or set(expected.get('tags',[]))!=set(seo.get('tags',[]))):raise Blocked('Upload metadata differs from hash-bound SEO')
    released=read(root/'publishing/public-release-long-receipt.json')
    if released.get('status')!='PUBLISHED_LONG_PUBLIC' or released.get('video_id')!=VIDEO or released.get('master_sha256')!=MASTER:raise Blocked('Exact existing public Long release required')
    return checked,expected

def unchanged(root,checked):
    if any(digest(inside(root,name))!=sha for name,sha in checked.items()):raise Blocked('Protected output changed during thumbnail update')

def archive(root,receipt,p):
    dest=root/p['base']/'rollback';dest.mkdir(parents=True,exist_ok=True)
    paths=[CANON,PREVIEW,MANIFEST,'publishing/package.json',BRIEF,
        'publishing/public-upload-long-readback.json','publishing/private-upload-long-readback.json',
        'publishing/long-public-final-handoff.json','publishing/remote-thumbnails/long.jpg']
    copies={}
    for name in paths:
        src=root/name
        if not src.is_file():continue
        target=dest/name;target.parent.mkdir(parents=True,exist_ok=True)
        if target.exists() and digest(target)!=digest(src):raise Blocked('Immutable rollback snapshot already differs')
        if not target.exists():shutil.copy2(src,target)
        copies[name]=digest(target)
    receipt['rollback']=copies

def finalize(root,c,image,brief,module,receipt,p):
    unchanged(root,receipt['protected_outputs'])
    if digest(root/CANON) not in {p['old'],digest(image)}:raise Blocked('Canonical thumbnail changed outside revision')
    shutil.copy2(image,root/CANON)
    preview=inside(root,c['rendered']['preview_only']['path']);shutil.copy2(preview,root/PREVIEW)
    manifest=read(root/MANIFEST)
    manifest.setdefault('short_cover_source_unchanged',{'creative':manifest.get('creative'),'art_path':manifest.get('art_path'),'art_sha256':manifest.get('art_sha256')})
    manifest.update(creative=read(brief),art_path=str(root/c['art']),art_sha256=c['art_sha256'])
    for row in manifest.get('outputs',[]):
        if Path(row['path']).name==Path(CANON).name:row.update(path=str(root/CANON),sha256=digest(image))
    manifest.update(canonical_upload={**c['rendered']['canonical_upload'],'path':str(root/CANON)},
        preview_only={'path':str(root/PREVIEW),'upload_allowed':False},long_only_revision={'id':p['revision'],'creative':c['rendered'].get('creative'),'art':c['art'],'image_sha256':digest(image)})
    write(root/MANIFEST,manifest)
    package=read(root/'publishing/package.json')
    key=next(k for k in package['outputs'] if k.replace('\\','/')==CANON)
    package['outputs'][key]=digest(image);write(root/'publishing/package.json',package)
    shutil.copy2(brief,root/BRIEF)
    ledger=module.ledger_load();row=ledger.get(MASTER) or {}
    if row.get('video_id')!=VIDEO:raise Blocked('Upload ledger changed')
    row.update(thumbnail_set=True,thumbnail_sha256=digest(image),thumbnail_revision=p['revision'])
    ledger[MASTER]=row;write(root/'runtime/youtube-upload-ledger.json',ledger)
    unchanged(root,receipt['protected_outputs'])
    receipt.update(status='APPLIED_REMOTE_ACK_LOCAL_CANONICAL_UPDATED',thumbnail_sha256=digest(image),shorts_modified=False,seo_modified=False,media_modified=False)
    write(root/p['base']/'receipt.json',receipt)
    return receipt

def run(root,payload):
    root=Path(root).resolve();phase=payload.get('phase','apply')
    p=profile(payload.get('revision','compassion-v2'))
    if phase not in {'apply','readback'} or payload.get('owner_revision_requested') is not True or payload.get('video_id')!=VIDEO:raise Blocked('Exact owner-requested Long-only thumbnail revision required')
    receiptpath=root/p['base']/'receipt.json'
    if phase=='readback':
        from .private_readback import verify
        receipt=read(receiptpath)
        if receipt.get('status')!='APPLIED_REMOTE_ACK_LOCAL_CANONICAL_UPDATED':raise Blocked('Acknowledged applied thumbnail required; readback never resubmits')
        unchanged(root,receipt['protected_outputs'])
        if digest(root/CANON)!=receipt['thumbnail_sha256']:raise Blocked('Applied canonical thumbnail changed')
        result=verify(root,expected_privacy='public',output_role='long')
        row=result['items'][0];old=root/p['base']/'rollback/publishing/remote-thumbnails/long.jpg'
        result.update(revision=p['revision'],previous_remote_thumbnail_sha256=digest(old) if old.exists() else None,
            remote_bytes_same_as_previous=old.exists() and digest(old)==row['remote_thumbnail_sha256'],
            remote_visual_review='PENDING_PARENT_IMAGE_INSPECTION',thumbnail_update_api_calls=0)
        write(root/p['base']/'readback.json',result);return result
    c,image,brief,fresh=candidate(root,p);checked,expected=baseline(root)
    from .publishing import client
    from .private_readback import verify_snippet
    module,access,_,channel=client(root)
    from .floor12 import CHANNEL
    if channel['id']!=CHANNEL or (module.ledger_load().get(MASTER) or {}).get('video_id')!=VIDEO:raise Blocked('Wrong channel or source-bound upload ledger')
    verify_snippet(module._own_video(access,VIDEO),expected,'public')
    if receiptpath.exists():
        receipt=read(receiptpath)
        if receipt.get('candidate_sha256')!=digest(image):raise Blocked('Revision intent belongs to another candidate')
        if receipt.get('status')=='APPLIED_REMOTE_ACK_LOCAL_CANONICAL_UPDATED':return {**receipt,'reused':True,'thumbnail_update_api_calls':0}
        if receipt.get('status')=='REMOTE_ACKNOWLEDGED':return finalize(root,c,image,brief,module,receipt,p)
        raise Blocked('Thumbnail submission outcome uncertain; read-only reconciliation required, never repeat PUT')
    if digest(root/CANON)!=p['old']:raise Blocked('Previous canonical thumbnail changed')
    receipt={'status':'PREPARED','video_id':VIDEO,'master_sha256':MASTER,'seo_sha256':SEO,
        'revision':p['revision'],'candidate_sha256':digest(image),'candidate_manifest_sha256':digest(root/f"qa/{p['qa']}-candidate.json"),
        'review_sha256':digest(root/f"qa/{p['qa']}-review.json"),'brief_sha256':digest(brief),
        'freshness_receipt_sha256':digest(fresh),'protected_outputs':checked,'authorization_reference':'Owner requested a distinct thumbnail; parent technical QC approved reversible thumbnail-only update',
        'maximum_thumbnail_update_calls':1,'automatic_retry':False,'created_at':datetime.now(timezone.utc).isoformat()}
    archive(root,receipt,p);prepared=module.prepare_thumbnail(image)
    receipt['uploaded_thumbnail_payload_sha256']=digest(prepared)
    receipt['status']='SUBMITTING';write(receiptpath,receipt)
    module.set_thumbnail(access,VIDEO,prepared)
    receipt['status']='REMOTE_ACKNOWLEDGED';write(receiptpath,receipt)
    verify_snippet(module._own_video(access,VIDEO),expected,'public')
    return finalize(root,c,image,brief,module,receipt,p)
