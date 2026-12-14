"""One source-bound thumbnail anatomy edit, staged independently of published assets."""
from pathlib import Path
from .core import read,write,digest,Blocked,fingerprint

PROMPT="""Use case: precise-object-edit. Image1 is the exact existing thumbnail artwork to EDIT, not a style reference. Make one local anatomy correction only to Lord Shiva's LOWER BODY, especially the two stacked blue feet near the bottom-left. Keep the same two natural legs and both knees under the ivory/gold dhoti; do not amputate or erase a leg. Resolve them into a coherent folded-leg seated pose with ONE clearly visible natural blue foot connected through a clear ankle to the front folded shin. The other foot is naturally tucked behind the opposite shin and completely occluded by the dhoti. Remove the duplicate-looking exposed foot/second row of toes, replacing that small area with anatomically plausible draped fabric and natural occlusion. No detached ankle, duplicate knee, extra calf, extra foot or extra toes. Five natural toes on the single exposed foot. The two knees and leg volumes must connect naturally to the hips. All exposed Shiva skin stays consistently cool blue, including hands/palms/foot. Keep Shiva's exact clean-shaven face, full topknot/crescent, torso, arms, hands and blessing gesture unchanged. Keep the kneeling HUMAN devotee, his warm complexion, pose and feet unchanged. Preserve the ornate Kailash gateway, Ganga/waterfall, sapphire mountains, sunrise, gold materials, lighting and the clean right-side copy lane. Preserve the original16:9 framing and composition. No lettering, logo or watermark; typography is added locally. Do not add any new person, object or religious incident."""

def candidate(root,payload):
    from . import providers
    from .thumbnail_style import render_thumbnails
    root=Path(root);source=root/'images-quality-v3/thumbnail-story-blue-v2.png'
    if payload.get('source_sha256')!=digest(source) or not payload.get('authorization_reference'):
        raise Blocked('Exact inspected thumbnail source and owner correction authorization required')
    if digest(source)!=read(source.with_suffix('.json'))['sha256']:raise Blocked('Thumbnail source provenance changed')
    b=read(root/'review-package/thumbnail-brief.json');target='images-quality-v3/thumbnail-anatomy-v3.png'
    scene={'id':'thumbnail-anatomy-v3-'+fingerprint(PROMPT)[:10],'image':target,'prompt':PROMPT,'reference_mode':'canonical'}
    config=read(root/'config.json');result=providers.generate_image(root,config,scene,source)
    brief={**b,'art':target,'edit_source':str(source.relative_to(root)),'source_sha256':digest(source),
        'generation_prompt':PROMPT,'authorization_reference':payload['authorization_reference'],'scope':'long thumbnail only'}
    write(root/'review-package/thumbnail-anatomy-v3-brief.json',brief)
    rendered=render_thumbnails(config,root/target,root/'publishing/thumbnail-anatomy-v3',b['title_lines'],'शिव भजन',[],
        creative=brief,landscape_hook='मन शिव में लगाओ')
    receipt={'status':'CANDIDATE_READY_FOR_VISUAL_QC','source_sha256':digest(source),'art':target,
        'art_sha256':digest(root/target),'rendered':rendered,'current_uploaded_thumbnail_untouched':True,
        'previous_canonical_sha256':digest(root/'publishing/thumbnails/thumbnail-golden-blue-v2.jpg'),
        'new_image_requests':0 if result.get('reused') else 1,'video_music_unchanged':True}
    write(root/'qa/thumbnail-anatomy-v3-candidate.json',receipt)
    return receipt


def apply_long(root,payload):
    import shutil
    from .publishing import client
    root=Path(root);revision=payload.get('revision','v3')
    if revision not in {'v3','v4'}:raise Blocked('Unknown bounded thumbnail repair revision')
    candidate_receipt=read(root/f'qa/thumbnail-anatomy-{revision}-candidate.json')
    review=read(root/f'qa/thumbnail-anatomy-{revision}-review.json')
    candidate=Path(candidate_receipt['rendered']['canonical_upload']['path'])
    if review.get('reviewer')!='Codex agent visual inspection' or review.get('image_sha256')!=digest(candidate):
        raise Blocked('Exact candidate thumbnail needs actual visual QC')
    checks=('coherent_two_legs','no_duplicate_exposed_foot','blue_skin','both_faces_preserved','story_preserved','large_hook_clear','mobile_checked')
    if not all(review.get(k) is True for k in checks):raise Blocked('Thumbnail anatomy QC incomplete')
    uploads=read(root/'publishing/private-upload-receipt.json');item=next(i for i in uploads['items'] if i['id']=='long')
    if payload.get('video_id')!=item['video_id'] or item['video_id']!='m8Ryx3EG6fY':
        raise Blocked('This source-bound repair may update only the inspected private long video')
    canonical=root/'publishing/thumbnails/thumbnail-golden-blue-v2.jpg'
    prior_delivery=read(root/'publishing/private-delivery-final.json')
    previous=candidate_receipt.get('previous_canonical_sha256') or next(i['local_thumbnail_sha256'] for i in prior_delivery['items'] if i['id']=='long')
    if digest(canonical)!=previous:
        raise Blocked('Current canonical thumbnail changed after repair was commissioned')
    package_path=root/'publishing/package.json';package=read(package_path)
    media={p:digest(root/p) for p in package['outputs'] if str(p).endswith('.mp4')}
    module,access,_,channel=client(root)
    if channel['id']!=item['channel_id']:raise Blocked('Thumbnail repair authenticated channel mismatch')
    before=module._own_video(access,item['video_id'])
    if before['status']['privacyStatus']!='private':raise Blocked('Long thumbnail correction must keep the private review state')
    keys=('title','description','tags','categoryId','defaultLanguage','defaultAudioLanguage')
    metadata={k:before['snippet'].get(k) for k in keys}
    module.set_thumbnail(access,item['video_id'],module.prepare_thumbnail(candidate))
    after=module._own_video(access,item['video_id'])
    if after['status']['privacyStatus']!='private' or {k:after['snippet'].get(k) for k in keys}!=metadata:
        raise Blocked('Thumbnail-only operation changed remote metadata/privacy unexpectedly')
    archive=root/f'publishing/thumbnail-anatomy-{revision}/previous-uploaded-thumbnail.jpg'
    if not archive.exists():shutil.copy2(canonical,archive)
    shutil.copy2(candidate,canonical)
    preview=Path(candidate_receipt['rendered']['preview_only']['path'])
    shutil.copy2(preview,root/'publishing/thumbnails/thumbnail-mobile-preview-only.jpg')
    manifest_path=root/'publishing/thumbnails/golden-blue-thumbnail-manifest.json';manifest=read(manifest_path)
    for row in manifest['outputs']:
        if Path(row['path']).name==canonical.name:row['sha256']=digest(canonical)
    manifest['canonical_upload']['sha256']=digest(canonical)
    manifest['long_thumbnail_revision']={'source_art':candidate_receipt['art'],'canonical_sha256':digest(canonical),
        'scope':'long only; existing Short cover sources remain unchanged','review':f'qa/thumbnail-anatomy-{revision}-review.json'}
    write(manifest_path,manifest)
    for path in package['outputs']:
        if Path(path).name==canonical.name:package['outputs'][path]=digest(canonical)
    write(package_path,package)
    for path,sha in media.items():
        if digest(root/path)!=sha:raise Blocked('Video media changed during thumbnail-only correction')
    result={'status':'LONG_THUMBNAIL_UPDATED_PRIVATE','video_id':item['video_id'],'channel_id':item['channel_id'],
        'studio_url':item['studio_url'],'privacy':'private','previous_thumbnail_sha256':digest(archive),
        'new_thumbnail_sha256':digest(canonical),'candidate_art_sha256':candidate_receipt['art_sha256'],
        'metadata_unchanged':True,'all_three_video_hashes_unchanged':True,'short_thumbnails_untouched':True,
        'package_sha256':digest(package_path),'published':False,'remote_visual_readback':'PENDING'}
    module.ledger_record(item['master_sha256'],thumbnail_set=True,thumbnail_sha256=digest(canonical))
    write(root/f'publishing/long-thumbnail-anatomy-{revision}-update.json',result)
    return result



def intake_builtin(root,payload):
    import shutil
    from .thumbnail_style import render_thumbnails
    root=Path(root);source=root/'images-quality-v3/thumbnail-story-blue-v2.png'
    supplied=Path(payload['artifact_path']).resolve()
    allowed=Path('C:/Users/pc/.codex/generated_images').resolve()
    if not supplied.is_relative_to(allowed) or digest(supplied)!=payload.get('artifact_sha256'):
        raise Blocked('Official tool artifact is missing, outside its output root or changed')
    if payload.get('reference_sha256')!=digest(source):raise Blocked('Original thumbnail edit reference changed')
    target=root/'images-quality-v3/thumbnail-anatomy-v4.png'
    if target.exists() and digest(target)!=digest(supplied):raise Blocked('Preserve existing bounded v4 source revision')
    shutil.copy2(supplied,target)
    provenance={'provider':'OpenAI official built-in image_gen image edit, executed by Codex ALANKAAR',
        'tool_output_artifact':str(supplied),'sha256':digest(target),'reference_sha256':digest(source),
        'edit_scope':'Local stacked-foot/dhoti correction; original faces, blue palm, human position and scene retained',
        'new_music_requests':0,'visual_review':'PENDING'}
    write(target.with_suffix('.json'),provenance)
    brief=read(root/'review-package/thumbnail-brief.json');brief={**brief,'art':str(target.relative_to(root)),
        'scope':'long thumbnail only','edit_source_sha256':digest(source)}
    rendered=render_thumbnails(read(root/'config.json'),target,root/'publishing/thumbnail-anatomy-v4',
        brief['title_lines'],'शिव भजन',[],creative=brief,landscape_hook='मन शिव में लगाओ')
    receipt={'status':'CANDIDATE_READY_FOR_VISUAL_QC','source_sha256':digest(source),'art':str(target.relative_to(root)),
        'art_sha256':digest(target),'rendered':rendered,'current_uploaded_thumbnail_untouched':True,
        'previous_canonical_sha256':digest(root/'publishing/thumbnails/thumbnail-golden-blue-v2.jpg'),
        'provider':provenance['provider'],'new_requests_by_this_intake':0,'video_music_unchanged':True}
    write(root/'qa/thumbnail-anatomy-v4-candidate.json',receipt)
    return receipt
