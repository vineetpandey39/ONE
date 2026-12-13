"""Prepare an owner-approved song for a private visual review export."""
from pathlib import Path
from .core import read,write,digest,Blocked

def prepare(root):
    from .editorial import prepare as editorial
    from .scene_overlays import spec,scene_context
    from .suno_music import _probe_utf8
    root=Path(root)
    from .release_quality import require_music_content_review
    require_music_content_review(root)
    m=read(root/'mission.json');cues=read(root/'lyrics-cues.json')
    if len(cues)!=len(m['lyrics']):raise Blocked('Every approved sung line needs measured caption timing')
    for scene in m['scenes']:
        p=root/scene['image']
        if not p.exists() or digest(p)!=read(p.with_suffix('.json'))['sha256']:
            raise Blocked('All fresh images and provenance must be present')
    seconds=float(_probe_utf8(root/'audio/master.wav')['format']['duration'])
    cursor=0
    for i,section in enumerate(m['sections']):
        start=0 if i==0 else cues[cursor]['start'];cursor+=len(section['lines'])
        end=cues[cursor]['start'] if cursor<len(cues) else seconds
        section['duration']=round(end-start,3)
    m['devotional_overlay_policy']='scene-rich-v1';write(root/'mission.json',m)
    receipt=read(root/'runtime/music-request.json')
    if receipt['audio_sha256']!=digest(root/'audio/composition.mp3'):raise Blocked('Approved song changed')
    receipt.update(owner_listening_approved=True,operation='generated_owner_approved_song')
    write(root/'runtime/music-request.json',receipt)
    write(root/'reviews/user-pronunciation-approval.json',{'approved':True,'audio_sha256':receipt['audio_sha256'],
        'reviewer':'Owner','authorization_reference':read(root/'reviews/music-and-pronunciation.json')['authorization_reference']})
    overlays=[{'scene_id':s['id'],'image_sha256':digest(root/s['image']),**spec(scene_context(s,m))} for s in m['scenes']]
    write(root/'qa/scene-overlay-plan.json',{'status':'PLANNED_FOR_RENDER','scenes':overlays,
        'source_type':'animated graphics, not stock footage','all_scenes_have_layers':all(len(s['layers'])>=2 for s in overlays),
        'visual_review':'PENDING_RENDERED_PROOFS'})
    brief=read(root/'review-package/metadata-brief.json')
    brief.update(hooks=['नई सुबह नई आस','मन में उजाला','हर दिन नई आशा'],story_moments=[
        'Surya in a close canonical portrait as a dark quiet river valley opens into a warm golden sunrise, expressing renewed hope',
        'Surya beside a sunlit field and a clear village path, expressing sincere work and sharing',
        'A single steady diya leads through blue shadow toward Surya and a calm golden dawn'])
    write(root/'review-package/metadata-brief.json',brief)
    write(root/'review-package/thumbnail-brief.json',{'art':'images-quality-v2/thumbnail-story-v1.png',
        'title_lines':['नई सुबह','नई आस'],'subtitle':'सूर्य भजन',
        'hooks':brief['hooks'],'story_moments':brief['story_moments']})
    result=editorial(root,draft=True)
    return {**result,'overlay_scene_count':len(overlays),'public_release_allowed':False}
