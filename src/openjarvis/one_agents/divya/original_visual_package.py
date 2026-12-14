"""Adopt existing premium scenes into the owner-approved original Shiva prayer."""
from .core import read,write,digest,Blocked
from .premium_visuals import apply_overlay_plan

ORDER=((1,13,15),(19,14,7),(3,12,17),(6,11,2),(4,8,16),(9,20,21),(5,10,18),(22,23,24))
ROLES=('Prayer and inner lamp','Anxious mind finding calm','Returning trust and cleansing','Fear giving way to steady duty','Returning refuge','Compassion and service','Love and companionship','Peaceful resolution')

def prepare(root,payload):
    m=read(root/'mission.json')
    if m.get('composition_type')!='original_bhajan' or len(m['lyrics'])!=30 or len(m['sections'])!=8:
        raise Blocked('Owner-approved30line original Shiva song required')
    approval=read(root/'reviews/music-and-pronunciation.json')
    if not approval.get('approved') or payload.get('audio_sha256')!=digest(root/'audio/composition.mp3'):
        raise Blocked('Exact approved original audio required')
    archive=root/'reviews/before-original-shiva-visual-adoption.json'
    if not archive.exists():write(archive,{'scenes':m['scenes'],'thumbnail':read(root/'review-package/thumbnail-brief.json')})
    bank={int(s['id'].rsplit('-',1)[1]):s for s in m['scenes']}
    cues=read(root/'lyrics-cues.json');cursor=0;scenes=[]
    from .suno_music import _probe_utf8
    total=float(_probe_utf8(root/'audio/master.wav')['format']['duration'])
    for section,nums in enumerate(ORDER):
        start=0 if section==0 else cues[cursor]['start'];cursor+=len(m['sections'][section]['lines'])
        end=cues[cursor]['start'] if cursor<len(cues) else total
        for n in nums:
            scenes.append({**bank[n],'narrative_section':section,'section_start':start,'section_end':end,
                'visual_story_role':ROLES[section],'portrait_preserve_full_frame':n in (9,10,18,20)})
    m.update(scenes=scenes,word_highlighter_required=True,safe_landscape_deity_camera=True,devotional_overlay_policy='scene-rich-v1')
    if payload.get('reviewed_short_windows'):
        m['reviewed_short_windows']=payload['reviewed_short_windows']
    write(root/'mission.json',m)
    brief=read(root/'review-package/thumbnail-brief.json');brief['subtitle']='शिव भजन'
    write(root/'review-package/thumbnail-brief.json',brief)
    metadata=root/'review-package/original-shiva-bhajan/ares-metadata-brief.json'
    brief_copy=read(metadata);measured=read(root/'review-package/original-shiva-bhajan/ares-measured-copy.json')
    if measured['audio_sha256']!=digest(root/'audio/composition.mp3') or measured['cue_sha256']!=digest(root/'lyrics-cues.json'):
        raise Blocked('ARES measured copy is stale')
    brief_copy['reviewed_description']=measured['reviewed_description']
    brief_copy['reviewed_copy_path']='review-package/original-shiva-bhajan/ares-measured-copy.json'
    write(root/'review-package/metadata-brief.json',brief_copy)
    # Retain each source's existing explicit effect group across semantic reordering.
    from .scene_overlays import spec,scene_context
    rows=[{'scene_id':s['id'],'image':s['image'],'role':s['visual_story_role'],**spec(scene_context(s,m))} for s in scenes]
    write(root/'qa/original-shiva-scene-remap.json',{'status':'READY','source_audio_sha256':digest(root/'audio/composition.mp3'),
        'new_provider_requests':0,'scene_count':24,'scenes':rows})
    return {'status':'ORIGINAL_SHIVA_VISUAL_PACKAGE_READY','scenes':24,'subtitle':'शिव भजन','new_provider_requests':0}
