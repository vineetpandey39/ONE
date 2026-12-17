"""Source-bound Short covers taken from actual approved encoded frames."""
from pathlib import Path
import shutil
from .core import read,write,digest,fingerprint,Blocked

def covers(root,payload):
    from PIL import Image
    root=Path(root);baseline=read(root/'lineage/shorts-before-electric-v4/baseline.json')
    if payload.get('owner_style_approved') is not True:raise Blocked('Approved Short style required')
    if digest(root/'edit/unbranded/master.mp4')!=baseline['long_master_sha256'] or digest(root/'publishing/thumbnails/thumbnail-golden-blue-v2.jpg')!=baseline['long_thumbnail_sha256']:raise Blocked('Protected public Long changed')
    proof=read(root/'qa/final-encoded-v4/shorts-proof-inputs.json');review=read(root/'reviews/shorts-v4-encoded-technical.json')
    if review.get('status')!='PARENT_TECHNICAL_ENCODED_V4_PASS':raise Blocked('Actual encoded Short visual review required')
    manifest_path=root/'publishing/thumbnails/golden-blue-thumbnail-manifest.json';manifest=read(manifest_path);records=[]
    archive=root/'lineage/shorts-before-electric-v4/publishing/thumbnails';archive.mkdir(parents=True,exist_ok=True)
    if not (archive/manifest_path.name).exists():shutil.copy2(manifest_path,archive/manifest_path.name)
    for n,row in enumerate(proof['outputs'],1):
        movie=root/f'edit/unbranded/short-0{n}-v2.mp4'
        if digest(movie)!=row['sha256'] or review['outputs'].get(f'short-0{n}')!=row['sha256']:raise Blocked('Reviewed encoded Short changed')
        frame=next(p for p in row['proofs'] if abs(p['output_time']-2)<.001);source=(root/frame['path']).resolve()
        if not source.is_relative_to(root.resolve()) or digest(source)!=frame['sha256']:raise Blocked('Encoded cover frame source changed')
        with Image.open(source) as im:
            if im.size!=(1080,1920):raise Blocked('Short cover must be portrait1080x1920')
        target=root/f'publishing/thumbnails/short-{n}-thumbnail-golden-blue-v2.jpg'
        if target.exists() and not (archive/target.name).exists():shutil.copy2(target,archive/target.name)
        shutil.copy2(source,target)
        for entry in manifest['outputs']:
            if Path(entry['path']).name==target.name:entry.update(path=str(target),sha256=digest(target),width=1080,height=1920)
        records.append({'id':f'short-{n}','path':str(target),'sha256':digest(target),'source_video_sha256':digest(movie),'source_time':2.0,'source_frame_sha256':frame['sha256']})
    manifest['short_covers_revision']={'policy':'electric-yellow-black-outline-v4','source':'Actual encoded2sframe; fullbleed artwork and approvedemotionhook','outputs':records}
    if 'short_cover_source_unchanged' in manifest:manifest['prior_short_cover_source']=manifest.pop('short_cover_source_unchanged')
    write(manifest_path,manifest);write(root/'qa/v4-short-covers.json',{'status':'SOURCE_BOUND_ENCODED_SHORT_COVERS_READY','outputs':records,'long_thumbnail_unchanged':True,'new_image_requests':0});return {'status':'REVIEW_READY','outputs':records,'long_thumbnail_unchanged':True}
