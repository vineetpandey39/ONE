"""Prepare an owner-approved song for a private visual review export."""
from pathlib import Path
from .core import read,write,digest,Blocked

def apply_portrait_review(root,payload):
    import shutil
    root=Path(root);m=read(root/'mission.json');rows=payload.get('annotations',[])
    if payload.get('reviewer')!='Codex agent visual inspection' or len(rows)!=len(m['scenes']):
        raise Blocked('Complete source-bound visual annotations required')
    by_image={row['image']:row for row in rows}
    if len(by_image)!=len(rows):raise Blocked('Duplicate visual annotation')
    from .portrait_follow import camera_bounds
    for scene in m['scenes']:
        row=by_image.get(scene['image'])
        if not row or row['image_sha256']!=digest(root/scene['image']):raise Blocked('Framing review source changed')
        camera_bounds(row['head_bounds'],1920,1080,0,7,0,0,preserve=True)
        scene['portrait_preserve_full_frame']=row.get('preserve_full_frame') is True
    archive=root/'edit/revisions/before-deity-follow-v2';archive.mkdir(parents=True,exist_ok=True)
    for name in ('short-01-v2.mp4','short-02-v2.mp4','part-1.mp4','part-2.mp4','qa.json'):
        source=root/'edit/unbranded'/name
        if source.exists() and not (archive/name).exists():shutil.copy2(source,archive/name)
    write(root/'runtime/production-ready.json',{'status':'CORRECTING_SHORT_FRAMING','public_release_authorized':False})
    write(root/'reviews/portrait-framing.json',{'reviewer':payload['reviewer'],'images':rows,
        'source_crown_limitations':'Some finials touch/cross source top edge; no missing pixels claimed restored',
        'scope':'Head tracking annotations, not certification of hidden fingers or limbs'})
    write(root/'mission.json',m)
    return {'status':'FRAMING_ANNOTATED','images':len(rows),'source_images_modified':False}

def finalize_metadata(root):
    root=Path(root);m=read(root/'mission.json');seo=read(root/'publishing/seo.json')
    if m.get('deity')!='Surya' or m.get('composition_type')!='original_bhajan':
        raise Blocked('This editorial package is for the approved original Surya bhajan')
    seo['title']='नई सुबह नई आस ☀️ | हे सूर्यदेव किरणें बरसाओ | Surya Bhajan'
    cursor=0;chapters=[]
    for section in m['sections']:
        minutes=int(cursor)//60;seconds=int(cursor)%60
        chapters.append(f"{minutes}:{seconds:02d} {section['name']}")
        cursor+=float(section['duration'])
    seo['description']=(
        'नई सुबह, नई आस — “हे सूर्यदेव, किरणें बरसाओ” एक मौलिक हिंदी सूर्य भजन है। '
        'धीमे सुरों में सूर्यदेव की प्रार्थना के साथ धीरज, सच्चे कर्म, सेवा और आभार का भाव सुनें।\n\n'
        'रविवार की सुबह, अपनी दैनिक प्रार्थना या शांत समय में इस Surya Bhajan के साथ जुड़ें।\n\n'
        'हे सूर्यदेव, किरणें बरसाओ।\nसोए मन में आस जगाओ।\n'
        'हर सुबह तुम्हारा ध्यान धरें।\nसच्चे मन से हम काम करें।\n\n'
        'समय के अनुसार भजन\n'+'\n'.join(chapters)+'\n\n'
        'मौलिक हिंदी भक्ति-गीत। प्रस्तुति: Shloka By Shloka।\n\n'
        'आपके मन को कौन-सी पंक्ति छू गई? कमेंट में बताइए।\n'
        'Shloka By Shloka से जुड़ें: https://www.youtube.com/@shlokabyshloka?sub_confirmation=1\n\n'
        '#SuryaBhajan #रविवारभजन #ShlokaByShloka')
    tags=['Surya Bhajan','सूर्य भजन','रविवार भजन','Surya Dev Bhajan','सूर्य देव भजन',
        'हे सूर्यदेव किरणें बरसाओ','नई सुबह नई आस','Hindi Surya Bhajan','Sunday bhajan',
        'morning bhajan','सुबह का भजन','हिंदी भजन','devotional song','bhakti songs','Shloka By Shloka','shlokabyshloka']
    seo['tags']=tags;seo['tag_characters']=len(','.join(tags))
    plan=read(root/'edit/v2/vocals-first-plan.json')
    for item,cut in zip(seo['shorts'],plan['shorts']):
        hook=cut['hook_overlays'][0]['text']
        item['title']=f'{hook} ☀️ | Surya Bhajan #Shorts'
        item['description']=(f'{hook}\n\n“हे सूर्यदेव, किरणें बरसाओ” — हमारे मौलिक हिंदी सूर्य भजन का अंश। '
            'इस प्रार्थना में धीरज, सेवा, सच्चे कर्म और हर नई सुबह की आशा का भाव है।\n\n'
            'पूरा भजन: https://www.youtube.com/@shlokabyshloka/videos\n'
            'आपको कौन-सी पंक्ति पसंद आई? कमेंट में बताइए।\n\n'
            '#SuryaBhajan #Bhakti #Shorts')
        item['tags']=[hook,'Surya Bhajan shorts','सूर्य भजन shorts','Sunday devotional shorts','Shloka By Shloka']
        item['privacy']='private'
    seo['editorial_review']='Source-grounded description; no guaranteed benefits or internal QA notes'
    write(root/'publishing/seo.json',seo)
    return {'status':'REVIEW_READY','files':[str(root/'publishing/seo.json')],'published':False}

def prepare_thumbnail_revision(root,payload):
    import shutil
    root=Path(root);m=read(root/'mission.json')
    if m.get('deity')!='Surya' or payload.get('owner_revision_requested') is not True:
        raise Blocked('Explicit owner Surya thumbnail revision required')
    if not payload.get('authorization_reference'):raise Blocked('Thumbnail revision source instruction missing')
    folder=root/'publishing/thumbnails';archive=folder/'revisions/before-chariot-v2'
    archive.mkdir(parents=True,exist_ok=True)
    for source in folder.iterdir():
        if source.is_file() and not (archive/source.name).exists():shutil.copy2(source,archive/source.name)
    brief=read(root/'review-package/thumbnail-brief.json')
    brief.update(art='images-quality-v2/thumbnail-story-chariot-v2.png',composition_family='solar_chariot_action',
        story_moments=['Surya and Aruna ride a seven-horse golden solar chariot diagonally toward the viewer, bringing dawn light through deep indigo clouds',
            'A close low-angle golden chariot wheel and seven-horse team lead into sunrise with Surya visible above',
            'The solar chariot emerges through a carved sun-temple gateway into new morning light'])
    write(root/'review-package/thumbnail-brief.json',brief)
    meta=read(root/'review-package/metadata-brief.json')
    meta.update(composition_family=brief['composition_family'],story_moments=brief['story_moments'])
    write(root/'review-package/metadata-brief.json',meta)
    write(root/'runtime/thumbnail-owner-revision-v2.json',{'status':'ART_REQUEST_READY',
        'authorization_reference':payload['authorization_reference'],'new_composition':'solar_chariot_action',
        'frontal_bust_rejected':True,'requested_hook_font_px':146})
    write(root/'runtime/production-ready.json',{'status':'REVISING_THUMBNAIL','public_release_authorized':False,
        'complete_lyrical_sections':True})
    return {'status':'READY_FOR_NEW_THUMBNAIL_ART','art':brief['art'],'new_provider_requests':0}

def prepare(root,long_only=False):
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
    from .core import selected_music
    if receipt['audio_sha256']!=digest(selected_music(root)):raise Blocked('Approved song changed')
    receipt.update(owner_listening_approved=True,operation='generated_owner_approved_song')
    write(root/'runtime/music-request.json',receipt)
    write(root/'reviews/user-pronunciation-approval.json',{'approved':True,'audio_sha256':receipt['audio_sha256'],
        'reviewer':'Owner','authorization_reference':read(root/'reviews/music-and-pronunciation.json')['authorization_reference']})
    overlays=[{'scene_id':s['id'],'image_sha256':digest(root/s['image']),**spec(scene_context(s,m))} for s in m['scenes']]
    write(root/'qa/scene-overlay-plan.json',{'status':'PLANNED_FOR_RENDER','scenes':overlays,
        'source_type':'animated graphics, not stock footage','all_scenes_have_layers':all(len(s['layers'])>=2 for s in overlays),
        'visual_review':'PENDING_RENDERED_PROOFS'})
    preserve_agent_briefs(root,m)
    beatpath=root/'edit/v2/beat-map.json'
    if not beatpath.is_file() or read(beatpath).get('source_sha256')!=digest(selected_music(root)):
        from .audio_prepare import _analysis_audio,beat_map
        beat_map(root,_analysis_audio(root))
    result=editorial(root,draft=True,long_only=long_only)
    return {**result,'overlay_scene_count':len(overlays),'public_release_allowed':False}


def preserve_agent_briefs(root,mission):
    """Measured production preparation must not replace a specialist brief."""
    root=Path(root)
    metadata=root/'review-package/metadata-brief.json'
    thumbnail=root/'review-package/thumbnail-brief.json'
    if metadata.is_file() and thumbnail.is_file():
        return {'status':'PRESERVED_AGENT_BRIEFS'}
    raise Blocked('Mission-specific metadata and thumbnail briefs required from the specialist agent before production preparation')
