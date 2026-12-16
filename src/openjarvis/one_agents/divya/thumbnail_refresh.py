"""Official-art intake and staged Long thumbnail composition; no remote write."""
from pathlib import Path
import shutil
from .core import read,write,digest,Blocked

def candidate(root,payload):
    from .thumbnail_style import render_thumbnails
    from .thumbnail_freshness import assess
    root=Path(root)
    if payload.get('owner_revision_requested') is not True:raise Blocked('Owner creative revision required')
    source=Path(payload['artifact_path']).resolve();allowed=Path('C:/Users/pc/.codex/generated_images').resolve()
    if not source.is_relative_to(allowed) or digest(source)!=payload['artifact_sha256']:raise Blocked('Exact official tool artifact required')
    brief=read(root/'review-package/thumbnail-compassion-v2-brief.json');target=(root/brief['art']).resolve()
    if target!=(root/'images-ganesh-v1/thumbnail-compassion-v2.png').resolve():raise Blocked('Staged revision must not overwrite another source or live canonical thumbnail')
    if target.exists() and digest(target)!=digest(source):raise Blocked('Preserve existing candidate; use a new revision')
    shutil.copy2(source,target)
    if digest(target)!=brief['semantic_features_evidence']['art_sha256']:raise Blocked('Reviewed source changed')
    report=assess(root,brief,phase='candidate')
    rendered=render_thumbnails(read(root/'config.json'),target,root/'publishing/thumbnail-compassion-v2',brief['title_lines'],brief['subtitle'],[],creative=brief,landscape_hook=brief['hooks'][0])
    result={'status':'THUMBNAIL_VARIANT_READY_FOR_PARENT_QC','art':brief['art'],'art_sha256':digest(target),'rendered':rendered,'brief_path':'review-package/thumbnail-compassion-v2-brief.json','freshness_receipt':report['receipt_path'],'freshness_receipt_sha256':digest(Path(report['receipt_path'])),'previous_canonical_sha256':digest(root/'publishing/thumbnails/thumbnail-golden-blue-v2.jpg'),'master_sha256':digest(root/'edit/unbranded/master.mp4'),'seo_sha256':digest(root/'publishing/seo.json'),'current_live_untouched':True,'new_provider_calls_by_intake':0}
    write(root/'qa/thumbnail-compassion-v2-candidate.json',result);return result


def spacing_candidate(root,payload):
    from copy import deepcopy
    from .thumbnail_style import render_thumbnails
    root=Path(root)
    if payload.get('owner_revision_requested') is not True:raise Blocked('Owner typography revision required')
    previous=read(root/'qa/thumbnail-compassion-v2-candidate.json');canonical=root/'publishing/thumbnails/thumbnail-golden-blue-v2.jpg'
    if digest(canonical)!=previous['rendered']['canonical_upload']['sha256']:raise Blocked('Current approved headline source changed')
    brief=deepcopy(read(root/'review-package/thumbnail-brief.json'));art=root/brief['art']
    if digest(art)!=previous['art_sha256']:raise Blocked('Typography-only revision cannot change artwork')
    brief['headline_gap_px']=14
    brief['composition_override']['copy_bounds'][1]-=10/720
    brief['composition_override']['copy_bounds'][3]=.487
    brief['revision_category']='TYPOGRAPHY_ONLY_REUSE'
    write(root/'review-package/thumbnail-spacing-v3-brief.json',brief)
    rendered=render_thumbnails(read(root/'config.json'),art,root/'publishing/thumbnail-spacing-v3',brief['title_lines'],brief['subtitle'],[],creative=brief,landscape_hook=brief['hooks'][0])
    result={'status':'TYPOGRAPHY_ONLY_VARIANT_READY_FOR_PARENT_QC','revision_category':'TYPOGRAPHY_ONLY_REUSE','art':brief['art'],'art_sha256':digest(art),'rendered':rendered,'brief_path':'review-package/thumbnail-spacing-v3-brief.json','freshness_receipt':previous['freshness_receipt'],'freshness_receipt_sha256':previous['freshness_receipt_sha256'],'semantic_novelty_reassessed':False,'previous_canonical_sha256':digest(canonical),'master_sha256':digest(root/'edit/unbranded/master.mp4'),'seo_sha256':digest(root/'publishing/seo.json'),'current_live_untouched':True,'new_provider_calls':0,'typography_delta':{'headline_gap_px':14,'copy_block_y_delta_px':-10,'font_px':126}}
    write(root/'qa/thumbnail-spacing-v3-candidate.json',result);return result
