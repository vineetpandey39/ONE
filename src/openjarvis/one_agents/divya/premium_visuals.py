"""ALANKAAR-owned premium scene direction and canonical reference gate."""
from pathlib import Path
from .core import Blocked,read,write,digest,fingerprint
from .suno_music import request

VERSION='divya-premium-devotional-v1'
OVERLAY_GROUPS={
    'golden_rays':('golden_rays','sun_pollen','cloud_drift'),
    'cloud_drift':('cloud_drift','low_mist','golden_rays'),
    'water_glints':('water_glints','low_mist','golden_rays'),
    'incense_ribbons':('incense_ribbons','rising_embers','golden_rays'),
    'flower_petals':('flower_petals','sun_pollen','golden_rays'),
    'diya_bloom':('diya_bloom','rising_embers','flower_petals'),
}
PREMIUM_DIRECTION=(
    'Premium cinematic Hindu devotional artwork with the rich, luminous finish of an ornate devotional film still. '
    'Deep sapphire-blue shadows, controlled saffron and antique-gold accents, dimensional warm key light and cool fill, '
    'clean subject separation, restrained volumetric light through real atmosphere. Crisp expressive eyes and fine natural '
    'skin texture, tactile carved stone, detailed silk folds and intricate sacred ornaments; strong foreground, middle-ground '
    'and distant depth. Rich controlled colour and luminous highlights without clipped whites, dull pastel grading, flat '
    'grey daylight, plastic skin or excessive smoothing. No text, watermark, logos or modern objects. '
    'Wide 16:9 landscape, generous complete-head margin, a distinct camera distance and lighting design for each scene. '
)
SHIVA_IDENTITY=(
    'One consistent canonical Lord Shiva, youthful compassionate clean-shaven face without beard or moustache. '
    'Consistent cool blue skin on all exposed face, torso, arms, hands and feet, darker Neelkanth throat; only the intentional '
    'white tripundra markings differ. Matted hair, one crescent moon, subtle visible third eye, rudraksha beads and one '
    'naturally connected cobra around the neck. Modest traditional drape, exactly two anatomically correct arms and legs '
    'when visible, distinct natural fingers and toes. Trident and damaru must remain intact and plausibly placed. '
    'No self-worship, duplicate deity, detached limb or invented mythological incident. '
)
SCENES=[
    ('golden_rays','Shiva seated in a monumental carved Kailash temple gateway, warm hanging oil lamps frame the foreground, sapphire mountain valley and golden dawn beyond; full seated figure and complete hair visible.'),
    ('cloud_drift','Shiva three-quarter portrait beside a richly carved dark stone pillar, warm diya rim light catches rudraksha and silk, deep blue snowy peaks through the opening.'),
    ('water_glints','A broad Ganga waterfall descends through a mountain gorge behind Shiva, one dignified seated figure on a polished temple terrace, copper sunrise reflected on spray.'),
    ('incense_ribbons','Shiva in a deep lamp-lit stone sanctum with a clear compassionate face, carved columns recede behind him and faint incense ribbons rise at the edges.'),
    ('flower_petals','Shiva rests beneath a flowering Himalayan tree in a temple garden, scattered pale flowers and antique-gold lamps lead the eye into an indigo mountain evening.'),
    ('cloud_drift','Low-angle full Shiva figure on a wide Kailash terrace, one trident beside him, monumental mountains and sculpted deep-blue clouds reveal warm sunrise rays.'),
    ('golden_rays','Close Shiva portrait with complete hair and crescent, detailed cobra scales and warm expressive eyes, rich saffron fabric and temple-lamp bokeh remain subordinate.'),
    ('water_glints','Shiva seated at broad stone steps beside a turquoise alpine lake, foreground lamps and rippling water catch gold, distant peaks remain deep sapphire.'),
    ('incense_ribbons','A human devotee in distant foreground folds hands toward Shiva across a richly carved mountain courtyard, warm lamp rows lead to the calm deity under a blue arch.'),
    ('flower_petals','Shiva and Parvati seated respectfully in a carved mountain pavilion, Shiva consistently blue and Parvati warm natural complexion, two clearly distinct bodies and restrained flower petals.'),
    ('golden_rays','A single trident and damaru stand large in the foreground, Shiva clearly recognizable in the middle ground, a sunlit carved gateway opens to layered Kailash peaks.'),
    ('water_glints','Shiva beside a quiet river bend through cedar-covered mountains, close marigold garlands and lamp-lit stone balustrade create strong foreground depth.'),
    ('diya_bloom','Close rows of flickering brass diyas lead toward a seated Shiva at blue hour, deep temple architecture surrounds the luminous compassionate face.'),
    ('cloud_drift','Wide side view of Shiva at a temple balcony above an immense misty valley, warm edge light reveals the blue skin and carved stone while clouds drift below.'),
    ('flower_petals','Shiva offers a calm blessing gesture from a carved garden seat, all five visible fingers natural, rich blue shadows, gold sunlight and falling petals outside the face.'),
    ('incense_ribbons','Shiva in profile through the foreground of a hanging brass bell and dark carved arch, soft incense edges and warm lamplight against a vast cool mountain landscape.'),
    ('water_glints','Ganga emerging gently from the hair of one calm Shiva flows toward a distant mountain cascade, sacred water catches fine golden highlights without duplicate deity reflections.'),
    ('golden_rays','Shiva standing fully within frame beside Nandi in an ornate stone courtyard, one anatomically natural white bull, warm evening lamps and clear sapphire sky.'),
    ('cloud_drift','Shiva seated on a broad snowy rock framed by the remains of a carved temple arch, strong warm key light preserves facial depth against indigo storm clouds.'),
    ('diya_bloom','A human devotee offers fresh flowers before a Shiva shrine, close brass lamps and carved stone textures, one deity representation in the distance and no self-worship.'),
    ('flower_petals','Close compassionate Shiva looking slightly downward, complete hair and crescent, detailed rudraksha, warm saffron rim light and deep blue garden-temple depth.'),
    ('water_glints','Shiva seated in a river-facing pavilion, layered arches and antique-gold hanging lamps, broad blue water and warm sunrise reflections beyond.'),
    ('incense_ribbons','Quiet final Shiva meditation inside a spacious carved Kailash sanctuary, warm oil lamps and restrained incense frame the figure as deep blue mountains recede beyond.'),
    ('cloud_drift','Closing panoramic temple terrace above Kailash, Shiva complete at left with one intact trident, soft golden dawn opens across sapphire clouds and distant snowy summits.')
]

def prepare(root,payload):
    root=Path(root);m=read(root/'mission.json')
    if str(m.get('deity')).casefold()!='shiva':raise Blocked('Shiva visual revision requires a Shiva mission')
    if not payload.get('owner_revision_authorized') or not payload.get('authorization_reference'):
        raise Blocked('Explicit owner visual-quality revision required')
    if m.get('visual_quality_profile')==VERSION:
        return {'status':'EXISTING_AGENT_BRIEF','scene_count':len(m['scenes']),'new_provider_requests':0}
    before=fingerprint(request(m))
    archive=root/'reviews/rejected-visual-brief-v2.json'
    if not archive.exists():write(archive,{'scenes':m.get('scenes',[]),'visual_consistency_bible':m.get('visual_consistency_bible'),
        'reason':'Owner rejected flat/pale reference; preserve old files and prompt provenance'})
    bible=PREMIUM_DIRECTION+SHIVA_IDENTITY
    scenes=[]
    for i,(effect,story) in enumerate(SCENES,1):
        scenes.append({'id':f'shiva-premium-{i:02d}','image':f'images-quality-v3/quality-{i:02d}.png',
            'duration':18,'reference_mode':'none' if i==1 else 'canonical','prompt':bible+story,
            'overlay_context':story,'overlay_group':effect,'overlay_layers':list(OVERLAY_GROUPS[effect]),'premium_visual_direction':VERSION})
    m.update(visual_consistency_bible=bible,visual_quality_profile=VERSION,scenes=scenes,
        devotional_overlay_policy='scene-rich-v1',visual_reference_review='PENDING')
    if before!=fingerprint(request(m)):raise Blocked('Visual revision changed the approved Suno request')
    write(root/'mission.json',m)
    write(root/'review-package/visual-direction.json',{'owner':'ALANKAAR','version':VERSION,'scene_count':24,
        'benchmark':'Approved 12-Dec premium palette, material richness and dimensional lighting',
        'canonical_review_required':True,'new_provider_requests':0,'rejected_assets_preserved':True})
    write(root/'review-package/thumbnail-brief.json',{'art':'images-quality-v3/thumbnail-story-v1.png',
        'title_lines':['मन शिव में','लगाओ'],'subtitle':'रुद्राष्टकम्','hooks':['मन शिव में लगाओ'],
        'composition_family':'story_environment','story_moments':[
            'Shiva sits clearly at left in an ornate Kailash gateway; a dramatic descending Ganga and golden morning light open a deep sapphire valley beyond, with one small human devotee in foreground'],
        'layout':'Complete Shiva face/hair at left, large bold two-line hook in low-detail right lane; no type over deity'})
    write(root/'review-package/metadata-brief.json',{'owner':'ALANKAAR','keyword':'Rudrashtakam',
        'description':'श्री रुद्राष्टकम् — आठ पारम्परिक संस्कृत श्लोक और अलग फलश्रुति; शिव-स्तुति की शान्त संगीतमय प्रस्तुति।',
        'hooks':['मन शिव में लगाओ'],'tags':['Rudrashtakam','रुद्राष्टकम्','Shiv Stotram','नमामीशमीशान'],
        'story_moments':['Shiva in an ornate Kailash gateway above a deep sapphire valley and descending Ganga in golden dawn']})
    return {'status':'AGENT_PREMIUM_BRIEF_READY','owner':'ALANKAAR','scene_count':24,'new_provider_requests':0,
        'suno_request_unchanged':True,'canonical_image':scenes[0]['image']}

def approve_reference(root,payload):
    root=Path(root);m=read(root/'mission.json');image=root/m['scenes'][0]['image']
    if payload.get('image_sha256')!=digest(image) or payload.get('reviewer')!='Codex agent visual inspection':
        raise Blocked('Reference review must bind the inspected image')
    checks=('premium_depth_and_light','rich_material_detail','complete_face_and_hair','canonical_anatomy','consistent_skin','clean_shaven')
    if not all(payload.get(k) is True for k in checks):raise Blocked('Premium reference visual checks incomplete')
    review={k:payload[k] for k in ('image_sha256','reviewer',*checks)}
    write(root/'reviews/premium-reference.json',{**review,'approved':True,'version':VERSION})
    if payload.get('owner_reference_approved') is True:
        if not payload.get('authorization_reference'):
            raise Blocked('Exact owner reference approval needs authorization evidence')
        write(root/'reviews/premium-reference-owner.json',{'approved':True,'reviewer':'Owner',
            'image_sha256':digest(image),'authorization_reference':payload['authorization_reference'],
            'scope':'Continue remaining premium scene images from this exact reference; music and publication separate'})
    return {'status':'CANONICAL_PREMIUM_REFERENCE_APPROVED','image_sha256':digest(image),'new_provider_requests':0}

def require_reference(root,mission):
    if mission.get('visual_quality_profile')!=VERSION:return
    root=Path(root);path=root/'reviews/premium-reference.json'
    review=read(path) if path.exists() else {}
    image=root/mission['scenes'][0]['image']
    if not image.is_file() or review.get('approved') is not True or review.get('image_sha256')!=digest(image):
        raise Blocked('Corrected premium canonical reference needs visual inspection before remaining images')


def focused_edit_scene(root,payload):
    """One exact-source correction, returned for visual review before adoption."""
    from .core import artifact
    from .providers import generate_image
    root=Path(root);m=read(root/'mission.json');n=int(payload['scene_number'])
    if n<1 or n>len(m['scenes']) or payload.get('technical_repair_authorized') is not True:
        raise Blocked('Authorized exact-source scene correction required')
    if n==1:
        hold=root/'reviews/native-source-hold.json'
        h=read(hold) if hold.exists() else {}
        if (payload.get('canonical_before_dependents') is not True or h.get('active') is not True
            or h.get('source_sha256')!=payload.get('source_sha256')
            or h.get('image')!=m['scenes'][0]['image']
            or (root/'reviews/daily-canonical-reference.json').exists()
            or any((root/s['image']).exists() for s in m['scenes'][1:])):
            raise Blocked('Canonical edit requires matching actual source hold before dependent images')
    old=m['scenes'][n-1];source=artifact(root,old['image'])
    if digest(source)!=payload.get('source_sha256') or not payload.get('edit_instruction') or not payload.get('rejection_reason'):
        raise Blocked('Inspected source hash, concrete defect and focused edit instruction required')
    target=artifact(root,payload['candidate_image'])
    if target==source:raise Blocked('Focused repair must preserve original image')
    corrected={**old,'image':str(target.relative_to(root)),'reference_image':old['image'],
               'prompt':payload['edit_instruction'],'focused_edit_source_sha256':digest(source),
               'force_reference_image':True}
    result=generate_image(root,read(root/'config.json'),corrected,source)
    receipt={'status':'FOCUSED_SCENE_EDIT_REVIEW_PENDING','original_scene':old,'source_sha256':digest(source),
             'rejection_reason':payload['rejection_reason'],'candidate_scene':corrected,'candidate_sha256':digest(target),
             'actual_provider_edit':True,'mission_adopted':False,'files':result['files']}
    write(root/f'reviews/focused-scene-{n:02d}-edit.json',receipt)
    return receipt


def revise_scene_frame(root,payload):
    """Preserve a rejected source crop and commission a wider source revision."""
    root=Path(root);m=read(root/'mission.json');number=int(payload.get('scene_number') or 0)
    if number<2 or number>len(m['scenes']):raise Blocked('Scene repair cannot replace the approved canonical')
    old=dict(m['scenes'][number-1]);source=root/old['image']
    if old.get('frame_repair')=='complete-hair-v1':return {'status':'EXISTING_SCENE_REPAIR','scene':number}
    if payload.get('source_sha256')!=digest(source) or payload.get('reviewer')!='Codex agent visual inspection':
        raise Blocked('Scene repair needs the exact visually inspected source hash')
    write(root/f'reviews/rejected-source-frame-{number:02d}.json',{'scene':old,'source_sha256':digest(source),
        'reason':'Top hair or held attribute clipped at source image edge; framing cannot restore missing pixels'})
    corrected={**old,'image':f'images-quality-v3/quality-{number:02d}-safe-v4.png','frame_repair':'complete-hair-v1'}
    corrected['prompt']=(old['prompt']+' SOURCE FRAME CORRECTION: Move the camera farther away for a medium portrait, '
        'retain the canonical face and visual richness, but show the entire top knot, every hair tip and the complete '
        'trident tip with clearly visible background above them. The highest hair and trident points must sit at least '
        '8 percent below the top edge. Keep all face and hair inside the frame with generous side clearance. '
        'Do not zoom in or crop any part of the head; use a wider medium composition with breathing room.')
    m['scenes'][number-1]=corrected
    if payload.get('enforce_future_headroom') is True:
        for scene in m['scenes'][1:]:
            if (root/scene['image']).exists() or scene.get('headroom_contract')=='full-head-eight-percent-v1':continue
            scene['prompt']+=(' FRAME SAFETY: Use a medium or wide camera distance. The entire top knot, crescent, '
                'hair tips and trident tip must have visible background above them, at least 8 percent of frame height '
                'below the top edge. No close-up crop of head, hair or sacred attributes. Keep face and hair safely inside all edges.')
            scene['headroom_contract']='full-head-eight-percent-v1'
    write(root/'mission.json',m)
    return {'status':'SOURCE_FRAME_REVISION_READY','scene':number,'image':corrected['image'],'new_provider_requests':0}


def revise_thumbnail_skin(root,payload):
    root=Path(root);m=read(root/'mission.json')
    if str(m.get('deity')).casefold()!='shiva':raise Blocked('Blue-palm correction is Shiva-specific')
    brief=read(root/'review-package/thumbnail-brief.json');source=root/brief['art']
    if brief.get('skin_repair')=='blue-palms-v1':return {'status':'EXISTING_THUMBNAIL_SKIN_REPAIR'}
    if payload.get('source_sha256')!=digest(source) or payload.get('reviewer')!='Codex agent visual inspection':
        raise Blocked('Skin correction requires the exact inspected source thumbnail')
    write(root/'reviews/rejected-thumbnail-skin-v1.json',{'brief':brief,'source_sha256':digest(source),
        'reason':'Raised Shiva palm is pink instead of the owner-required consistent blue exposed skin'})
    brief.update(art='images-quality-v3/thumbnail-story-blue-v2.png',skin_repair='blue-palms-v1')
    brief['story_moments'][0]+=(' Preserve the existing approved Shiva identity and luminous environment, but all exposed Shiva '
        'skin MUST be consistently cool blue INCLUDING the raised palm, inner hand, fingertips and nails. '
        'No pink, peach or human flesh-colour patches anywhere on Shiva. Keep the kneeling human devotee naturally warm-skinned '
        'and visually distinct from blue Shiva. Keep complete hair and trident inside the frame.')
    write(root/'review-package/thumbnail-brief.json',brief)
    return {'status':'THUMBNAIL_SKIN_REVISION_READY','art':brief['art'],'new_provider_requests':0}


def apply_overlay_plan(root,payload=None):
    from .scene_overlays import spec,scene_context
    from collections import Counter
    root=Path(root);m=read(root/'mission.json')
    if m.get('visual_quality_profile')!=VERSION or len(m['scenes'])!=len(SCENES):
        raise Blocked('Premium overlay plan needs the same reviewed scene manifest')
    source_request=fingerprint(request(m))
    for scene,(effect,_) in zip(m['scenes'],SCENES):
        scene['overlay_group']=effect;scene['overlay_layers']=list(OVERLAY_GROUPS[effect])
    if fingerprint(request(m))!=source_request:raise Blocked('Overlay plan changed the approved music request')
    write(root/'mission.json',m)
    rows=[{'scene_id':scene['id'],'image':scene['image'],'group':scene['overlay_group'],
        **spec(scene_context(scene,m))} for scene in m['scenes']]
    result={'status':'EXPLICIT_SCENE_OVERLAYS_READY','scenes':rows,
        'group_distribution':dict(Counter(s['overlay_group'] for s in m['scenes'])),
        'source':'Approved procedural animated overlays, not stock footage','new_provider_requests':0}
    write(root/'qa/explicit-scene-overlay-plan.json',result)
    return result


def revise_scene_skin(root,payload):
    root=Path(root);m=read(root/'mission.json');number=int(payload.get('scene_number') or 0)
    if str(m.get('deity')).casefold()!='shiva' or number<2 or number>len(m['scenes']):
        raise Blocked('Skin source repair must target a non-canonical Shiva scene')
    old=dict(m['scenes'][number-1]);source=root/old['image']
    if old.get('skin_repair')=='blue-palms-v1':return {'status':'EXISTING_SCENE_SKIN_REPAIR','scene':number}
    if payload.get('source_sha256')!=digest(source) or payload.get('reviewer')!='Codex agent visual inspection':
        raise Blocked('Skin repair requires the exact inspected source hash')
    write(root/f'reviews/rejected-source-skin-{number:02d}.json',{'scene':old,'source_sha256':digest(source),
        'reason':'Visible Shiva palm rendered pink instead of the owner-required consistent blue'})
    instruction=(' SKIN COLOUR CONTRACT: Every exposed area of SHIVA skin must be consistently cool blue, '
        'including raised palms, inner hands, fingers, fingertips and foot soles. No pink, peach, beige or human '
        'flesh-colour patches on Shiva. Preserve natural warm skin only on separate human devotees or Parvati. '
        'Keep canonical face, full head clearance, accurate anatomy and the rich existing scene composition.')
    corrected={**old,'image':f'images-quality-v3/quality-{number:02d}-blue-v4.png',
        'skin_repair':'blue-palms-v1','prompt':old['prompt']+instruction}
    m['scenes'][number-1]=corrected
    if payload.get('enforce_future_blue') is True:
        for scene in m['scenes'][1:]:
            if (root/scene['image']).exists() or scene.get('skin_contract')=='blue-palms-v1':continue
            scene['prompt']+=instruction;scene['skin_contract']='blue-palms-v1'
    write(root/'mission.json',m)
    return {'status':'SOURCE_SKIN_REVISION_READY','scene':number,'image':corrected['image'],'new_provider_requests':0}


def revise_scene_pose(root,payload):
    root=Path(root);m=read(root/'mission.json');number=int(payload.get('scene_number') or 0)
    if str(m.get('deity')).casefold()!='shiva' or number<2 or number>len(m['scenes']):
        raise Blocked('Bounded pose repair must target a non-canonical Shiva scene')
    old=dict(m['scenes'][number-1]);source=root/old['image']
    if old.get('pose_repair')=='palms-down-v1':raise Blocked('One bounded palm-down source revision already commissioned; inspect and stop')
    if (payload.get('source_sha256')!=digest(source) or payload.get('reviewer')!='Codex agent visual inspection'
        or not payload.get('authorization_reference')):
        raise Blocked('Pose repair requires exact inspected source and bounded correction authorization')
    write(root/f'reviews/rejected-source-pose-{number:02d}.json',{'scene':old,'source_sha256':digest(source),
        'reason':'One skin correction still retained a pink raised palm','authorization_reference':payload['authorization_reference']})
    m['scenes'][number-1]={**old,'image':f'images-quality-v3/quality-{number:02d}-palms-down-v5.png',
        'pose_repair':'palms-down-v1','prompt':old['prompt']+
        ' FINAL BOUNDED POSE CORRECTION: Both hands rest naturally PALM-DOWN on the knees, fingers relaxed, '
        'only blue BACKS of hands visible. No raised hand, no open palm, no blessing hand gesture. '
        'This is a quiet seated river-pavilion meditation. Keep exactly two natural arms, all exposed skin blue, '
        'canonical face and the entire top knot, crescent and trident at least 8 percent below the frame top. '
        'Use a wide medium camera, retain the rich river pavilion, sunset and gold materials.'}
    write(root/'mission.json',m)
    return {'status':'BOUNDED_POSE_REVISION_READY','scene':number,'image':m['scenes'][number-1]['image'],'new_provider_requests':0}


def adopt_focused_canonical(root,payload):
    """Select a technically inspected correction; image/model approval stays separate."""
    from .core import artifact
    root=Path(root);m=read(root/'mission.json');edit=read(root/'reviews/focused-scene-01-edit.json')
    review_path=artifact(root,payload['review_path']);review=read(review_path)
    old=edit['original_scene'];candidate=edit['candidate_scene'];source=root/old['image'];target=root/candidate['image']
    if (digest(review_path)!=payload.get('review_sha256') or review.get('approved') is not True
        or review.get('image_sha256')!=digest(target) or not review.get('reviewer')
        or edit.get('candidate_sha256')!=digest(target) or edit.get('source_sha256')!=digest(source)
        or m['scenes'][0]['image']!=old['image'] or any((root/s['image']).exists() for s in m['scenes'][1:])):
        raise Blocked('Exact reviewed canonical correction before dependents required')
    hold=read(root/'reviews/native-source-hold.json')
    if hold.get('active') is not True or hold.get('source_sha256')!=digest(source):raise Blocked('Matching rejected canonical source hold required')
    m['scenes'][0]={**candidate,'image_review_status':'QC_PENDING'}
    for scene in m['scenes'][1:]:scene.update(reference_image=candidate['image'],force_reference_image=True)
    write(root/'mission.json',m)
    receipt={'status':'CORRECTED_CANONICAL_SELECTED_MODEL_REVIEWS_PENDING','old_source_sha256':digest(source),'candidate_sha256':digest(target),'technical_review_sha256':digest(review_path),'human_owner_approval_claimed':False,'native_model_approval_claimed':False}
    write(root/'reviews/focused-canonical-adoption.json',receipt)
    write(root/'reviews/native-source-hold.json',{**hold,'active':True,'resolution':'Corrected candidate selected; actual native and canonical model reviews REQUIRED before resolving source hold','selected_candidate_sha256':digest(target),'adoption_receipt_sha256':digest(root/'reviews/focused-canonical-adoption.json')})
    return receipt


def resolve_canonical_source_hold(root,payload):
    from .native_image_review import _files,validate
    from .daily_creative_provider import require_reference
    root=Path(root);m=read(root/'mission.json');image=m['scenes'][0]['image'];source,sha,base=_files(root,image)
    hold=read(root/'reviews/native-source-hold.json')
    if hold.get('active') is not True or payload.get('image_sha256')!=sha or hold.get('selected_candidate_sha256')!=sha:raise Blocked('Exact corrected source hold required')
    row=read(base.with_suffix('.review.json'))
    from .core import artifact
    response=artifact(root,row['provider_response_path']) if row.get('provider_response_path') else base.with_suffix('.response.json');actual=read(response)
    if (row.get('source_sha256')!=sha or row.get('image')!=image or row.get('response_sha256')!=digest(response)
        or actual.get('source_sha256')!=sha or actual.get('verdict')!=row.get('verdict') or actual.get('job_id')!=row.get('provider_job_id')):raise Blocked('Actual corrected native model lineage required')
    validate(row['verdict']);require_reference(root,m)
    write(root/'reviews/native-source-hold.json',{**hold,'active':False,'resolution':'Exact corrected source passed bound actual native and canonical model reviews','native_review_sha256':digest(base.with_suffix('.review.json')),'canonical_review_sha256':digest(root/'reviews/daily-canonical-reference.json')})
    return {'status':'CORRECTED_CANONICAL_MODEL_REVIEWS_QUALIFIED','image_sha256':sha,'owner_image_approval_claimed':False}
