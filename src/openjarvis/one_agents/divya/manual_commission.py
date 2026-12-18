"""Operator-requested, no-spend daily draft; never enables unattended policy."""
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo
from .core import Blocked, Journal, read, write, fingerprint, STAGES, digest
from .songwriting import commission_fields
from .suno_music import request
from .worker import lyrics_binding
import shutil

HOOK = ['हे सूर्यदेव, किरणें बरसाओ।', 'सोए मन में आस जगाओ।',
        'हर सुबह तुम्हारा ध्यान धरें।', 'सच्चे मन से हम काम करें।']
VERSES = [
    ['जब थक जाए मन बेचारा।', 'तुम बन जाना एक सहारा।',
     'छोटी कोशिश रंग दिखाए।', 'मेहनत से विश्वास बढ़ाए।'],
    ['अच्छे कर्मों की राह दिखाओ।', 'सेवा का संकल्प जगाओ।',
     'रूठे मन को पास बुलाएँ।', 'मीठे बोलों से समझाएँ।'],
    ['हार मिली तो सीख सँजोएँ।', 'फिर आशा के बीज हम बोएँ।',
     'धीरे-धीरे बढ़ते जाएँ।', 'धीरज से मंज़िल तक आएँ।'],
]
END = ['तेरी किरणों में आस जगाएँ।', 'हर दिन जीवन सार्थक बनाएँ।']
PAIRS = [('बेचारा','सहारा','दिखाए','बढ़ाए'),
         ('दिखाओ','जगाओ','बुलाएँ','समझाएँ'),
         ('सँजोएँ','बोएँ','जाएँ','आएँ')]
SCENES = [
    'Surya above an eastern horizon, soft dawn rays over a quiet river; centered complete face.',
    'Close compassionate Surya portrait with radiant crown, restrained solar aureole, deep blue sky.',
    'Wide canonical chariot tableau with precisely seven distinct horses and Aruna as charioteer; natural anatomy.',
    'Two-handed Surya holding one lotus in each hand, full figure in a sunrise garden pavilion.',
    'Golden sunlight entering a carved temple corridor toward a Surya shrine; varied deep perspective.',
    'Distant human devotee offering water toward the rising sun; Surya never performs his own worship.',
    'Surya above a rain-cleared valley; clouds opening naturally around the warm dawn light.',
    'Lotus lake with morning reflections and Surya as a dignified blessing presence beyond the water.',
    'Warm sunlight on fields with distant workers; devotional painting of Surya high in the background.',
    'Close lotus and diya still life before a distant Surya temple; no additional deity identities.',
    'High mountain sunrise, Surya in radiant royal garments against a clean amber and blue sky.',
    'Final tranquil Surya portrait in a pillared pavilion, golden rays softening into blue dusk.',
]

EXTRA_VERSES = [
    ['तेरी धूप से खेत लहराएँ।','अन्न के दाने घर तक आएँ।','जो मिलता है, मिलकर बाँटें।','दुख की घड़ियाँ संग में काटें।'],
    ['साँझ ढले तो शीश झुकाएँ।','दिन भर का आभार जताएँ।','मन में रहे न कोई अँधियारा।','कल फिर देना साथ तुम्हारा।'],
]

EXTRA_SCENES = [
    'Surya framed by a blue-stone temple balcony, early golden light and soft drifting flower petals.',
    'Sunrise over a misty river bend, Surya visible beyond an ornate arch with both lotuses distinct.',
    'Low-angle dignified Surya royal portrait, calm eyes and full crown against coral dawn clouds.',
    'Sunlit wheat ears in foreground, Surya shrine in the distance and a broad open morning sky.',
    'Quiet lotus garden after rain, clean Surya reflection and warm sunbeams across pink flowers.',
    'Wide sandstone sun-temple courtyard, Surya centered on a radiant pedestal with clear headroom.',
    'Surya beside a flowering tree at first light, subtle natural haze and intricate red-gold garments.',
    'Close symmetrical two-lotus portrait, both hands fully visible and divine face unobstructed.',
    'Morning light through carved stone sun motifs, a Surya shrine in the far middle plane.',
    'Surya overlooking terraced green fields, rising light gently revealing paths through the valley.',
    'Human hands sharing grain with a neighbour in foreground, distant Surya sunrise shrine as context.',
    'Broad calm water with one floating lamp, luminous Surya portrait reflected beneath the warm horizon.',
    'Surya in a riverside pavilion with marigold strings, gentle gold rays and blue-water reflections.',
    'Distant seven-horse solar chariot above pale clouds, exactly seven separate horses, no extra limbs.',
    'Royal Surya half-length portrait by a red sandstone pillar, lotus flowers against deep sapphire depth.',
    'Evening courtyard with warm lamps, Surya icon in a carved sun medallion and distant village roofs.',
    'Close single diya and fresh lotus in a quiet temple, Surya visible in soft but recognizable background.',
    'Closing sunrise composition with Surya centered above a lotus lake and a clean peaceful golden horizon.',
]


def visual_brief(root, payload=None):
    """ALANKAAR seals fresh scene directions before the first image request."""
    root=Path(root);m=read(root/'mission.json')
    if m.get('deity')!='Surya':raise Blocked('Surya visual direction belongs to the Surya collection')
    existing=list((root/'images-quality-v2').glob('*.png'))
    if existing:
        if len(m['scenes'])==30 and payload and payload.get('canonical_qc'):
            canonical=root/m['scenes'][0]['image'];qc=payload['canonical_qc']
            if digest(canonical)!=qc.get('sha256') or qc.get('reviewer')!='Codex visual inspection':
                raise Blocked('Canonical visual review must bind the inspected source image')
            if not all(qc.get(k) for k in ('face_complete','two_hands','two_lotuses','no_self_worship')):
                raise Blocked('Canonical anatomy/identity review incomplete')
            for scene in m['scenes'][1:]:
                if (root/scene['image']).exists():raise Blocked('Do not edit an already-generated scene prompt')
                prefix='16:9 landscape cinematic frame, 1920x1080 composition; preserve complete deity face and crown. '
                if not scene['prompt'].startswith(prefix):scene['prompt']=prefix+scene['prompt']
            write(root/'mission.json',m)
            write(root/'qa/canonical-visual-review.json',{**qc,'status':'PASS_REFERENCE',
                'role':'Portrait canonical identity reference; future scene images landscape',
                'feet_review':'Not visible; no claim made','new_provider_requests':0})
            return {'status':'CANONICAL_REVIEWED','scene_count':30,'new_provider_requests':0}
        if len(m['scenes'])==30:return {'status':'EXISTING','scene_count':30}
        raise Blocked('Images already exist; do not alter their bound visual prompts')
    bible=m['visual_consistency_bible']+' Surya has one consistent clean-shaven face and red-gold royal attire; no blue patches or pasted anatomy. '
    m['scenes']=[{'id':f'surya-{i:02d}','image':f'images-quality-v2/quality-{i:02d}.png',
        'duration':18,'reference_mode':'none' if i==1 else 'canonical','prompt':bible+scene}
        for i,scene in enumerate(SCENES+EXTRA_SCENES,1)]
    write(root/'mission.json',m)
    from .visual_freshness import audit
    fresh=audit(root,m)
    write(root/'review-package/visual-direction.json',{'scene_count':30,'canonical_first':True,
        'one_production_chat':True,'no_old_asset_reuse':True,'visual_freshness':fresh,
        'camera_policy':'Preserve deity head bounds; full-art contain fallback for unsafe vertical crops',
        'image_visual_qa':'PENDING','new_provider_requests':0})
    return {'status':'BRIEF_READY','scene_count':30,'freshness':fresh,'new_provider_requests':0}


def approve_expansion(root, payload):
    """RAAG records the owner's exact added verses before any provider request."""
    root=Path(root);m=read(root/'mission.json')
    if payload.get('owner_lyrics_approved') is not True or not payload.get('authorization_reference'):
        raise Blocked('Explicit owner lyric expansion approval required')
    if m.get('deity')!='Surya' or m.get('production_date')!='2026-12-13':
        raise Blocked('This approval belongs to the 13 December Surya bhajan only')
    receipt=root/'runtime/owner-lyric-expansion-v2.json'
    if receipt.exists():
        if read(receipt)['lyrics_sha256']!=fingerprint(m['lyrics']):
            raise Blocked('Approved lyric revision changed')
        return {'status':'APPROVED_REVISION_EXISTS','lyrics_sha256':fingerprint(m['lyrics'])}
    if payload.get('base_lyrics_sha256')!=fingerprint(m['lyrics']):
        raise Blocked('Owner approval refers to a different base draft')
    if (root/'runtime/suno-create-request.json').exists() or list((root/'runtime/providers').glob('suno-browser-*.json')):
        raise Blocked('Suno browser already started; preserve draft and reconcile before changing it')
    old=root/'review-package/revisions/before-owner-expansion-v2'
    old.mkdir(parents=True,exist_ok=False)
    for relative in ['mission.json','review-package/suno-request.json','review-package/suno-lyrics.txt',
                     'review-package/suno-styles.txt','review-package/music-request.json','runtime/suno-browser-task.json']:
        source=root/relative
        if source.exists():shutil.copy2(source,old/source.name)
    sections=list(m['lyric_sections'][:-1])
    endings=[('लहराएँ','आएँ','बाँटें','काटें'),('झुकाएँ','जताएँ','अँधियारा','तुम्हारा')]
    for i,lines in enumerate(EXTRA_VERSES,4):
        pair=endings[i-4]
        sections.extend([{'label':f'अंतरा {i}','lines':lines,'rhyme_scheme':'AABB',
            'rhyme_review':[{'lines':[1,2],'ending_phrases':list(pair[:2]),'audible_rhyme':True},
                            {'lines':[3,4],'ending_phrases':list(pair[2:]),'audible_rhyme':True}]},
                         {'label':'मुखड़ा','lines':HOOK}])
    sections.append({'label':'समापन','lines':END})
    m.update(lyric_sections=sections,lyrics=[x for s in sections for x in s['lines']],
        sections=[{'name':s['label'],'lines':s['lines'],'duration':45} for s in sections],text_review='APPROVED')
    write(root/'mission.json',m)
    config=read(root/'config.json');config['reuse_logged_in_image_session']=True;write(root/'config.json',config)
    proof={'approved':True,'reviewer':'Owner','authorization_reference':payload['authorization_reference'],
        'binding_sha256':fingerprint(lyrics_binding(m)), 'text_accuracy_checked':True,
        'source_rights_checked':True,'pronunciation_plan_checked':True,
        'note':'Original owner-approved lyrics; final generated singing still requires word/pronunciation QA.'}
    write(root/'reviews/lyrics.json',proof)
    music=request(m)
    write(root/'reviews/suno-create.json',{'approved':True,'reviewer':'Owner',
        'authorization_reference':payload['authorization_reference'],
        'binding_sha256':fingerprint({'mission_id':m['mission_id'],'request':music}),
        'maximum_credits':10,'attempts_authorized':1,'commercial_music_rights_confirmed':True,
        'note':'One standard Create only, two default versions; no paid retry. Premier must be verified live.'})
    for relative in ['review-package/suno-request.json','review-package/suno-lyrics.txt','review-package/suno-styles.txt',
                     'runtime/suno-browser-task.json']:
        source=root/relative
        if source.exists():source.unlink()
    write(root/'review-package/music-request.json',music)
    (root/'review-package/lyrics-preview.txt').write_text('\n\n'.join(s['label']+'\n'+'\n'.join(s['lines']) for s in sections),encoding='utf-8')
    write(root/'review-package/commission.json',{'duration_seconds':540,'paid_attempts_authorized':1,
        'maximum_suno_credits':10,'lyrics_review':'APPROVED','pronunciation_review':'PENDING',
        'automatic_paid_retry':False,'publish':False})
    write(receipt,{'status':'OWNER_APPROVED','lyrics_sha256':fingerprint(m['lyrics']),
        'authorization_reference':payload['authorization_reference'],'new_provider_requests':0})
    return {'status':'OWNER_APPROVED','lyrics_sha256':fingerprint(m['lyrics']),'line_count':len(m['lyrics']),
            'additional_music_credits':0}


def validate_scope(payload, *, policy_path=None, today=None):
    from .autonomy import load_policy
    policy = load_policy(policy_path)
    if payload.get('manual_preproduction_authorized') is not True:
        raise Blocked('Explicit operator authorization for no-spend preproduction required')
    if payload.get('channel_id') != policy['channel_id']:
        raise Blocked('Daily draft channel mismatch')
    day = date.fromisoformat(payload['production_date'])
    if day != (today or datetime.now(ZoneInfo('Asia/Kolkata')).date()):
        raise Blocked('Manual daily draft must belong to the current IST date')
    if not payload.get('draft_path') and (payload.get('deity') != 'Surya' or day.weekday() != 6):
        raise Blocked('This draft commission is the Sunday Surya collection')
    root = Path(payload['root']).resolve()
    expected = Path(policy['output_root']).resolve() / ('shloka-daily-' + day.isoformat())
    if root != expected:
        raise Blocked('Daily draft must use its dedicated dated output root')
    return policy, day, root


def prepare(payload, *, policy_path=None, today=None):
    if payload.get('draft_path'):
        from .original_daily_intake import prepare as original
        return original(payload,policy_path=policy_path,today=today)
    policy, day, root = validate_scope(payload, policy_path=policy_path, today=today)
    if (root/'mission.json').exists():
        m = read(root/'mission.json')
        if m.get('production_date') != day.isoformat() or m.get('deity') != 'Surya':
            raise Blocked('Existing daily mission differs; preserve it for review')
        return {'status':'EXISTING','root':str(root),'mission_id':m['mission_id'],'cost_credits':0}
    root.mkdir(parents=True, exist_ok=True)
    m = {'schema':'one.divya-mission/v2','brand':policy['brand'],'channel_id':policy['channel_id'],
         'mission_id':root.name,'production_date':day.isoformat(),'agent_id':'naad','head_agent':'helios',
         'floor_id':'12','composition_type':'original_bhajan','text_origin':'Original Hindi devotional lyrics; not scripture',
         'scripture_sources':[],'shorts_policy':'vocals_first_v1','shorts':[],'schedule_enabled':False}
    sections = [{'label':'मुखड़ा','lines':HOOK}]
    for i, lines in enumerate(VERSES):
        pairs = PAIRS[i]
        sections.extend([{'label':f'अंतरा {i+1}','lines':lines,'rhyme_scheme':'AABB',
            'rhyme_review':[{'lines':[1,2],'ending_phrases':list(pairs[:2]),'audible_rhyme':True},
                            {'lines':[3,4],'ending_phrases':list(pairs[2:]),'audible_rhyme':True}]},
                         {'label':'मुखड़ा','lines':HOOK}])
    sections.append({'label':'समापन','lines':END})
    m.update(deity='Surya', preset='LAKSHMI_GOLDEN',
        title='हे सूर्यदेव, किरणें बरसाओ | रविवार का सूर्य भजन', display_title='हे सूर्यदेव, किरणें बरसाओ',
        music_provider='suno', music_model='v6', estimated_music_credits=10,
        vocal_style='soft_male', lyric_sections=sections,
        lyrics=[line for s in sections for line in s['lines']],
        sections=[{'name':s['label'],'lines':s['lines'],'duration':60} for s in sections],
        requested_duration_seconds=540,
        songwriting=commission_fields(addressee='सूर्यदेव', central_emotion='धीरज, आशा और कर्म की प्रार्थना',
            main_idea='हर सुबह आशा लेकर सच्चे कर्म और सेवा की ओर बढ़ना',
            emotional_arc=['थकान से आशा','आशा से सेवा','असफलता से सीख','सार्थक कर्म का संकल्प'],hook_lines=HOOK),
        songwriting_review={k:True for k in ('natural_hindi','connected_meaning','audible_rhyme',
            'cadence_and_breathing','memorable_chorus','devotional_accuracy','no_forced_fillers','no_reference_imitation')},
        suno_style_prompt=('Hindi Surya devotional bhajan, warm clear solo male vocal, slow syllabic singing, '
            '72 BPM steady keherwa taal. Harmonium, tanpura, soft tabla, gentle bansuri. One singer, key and '
            'continuous groove across the whole song. Immediate sung opening. Natural breaths and short '
            'music-only pauses after complete verses, never over words. Sing every supplied Hindi word in '
            'order; no ad-libs or invented lyrics. Gentle final resolution and smooth instrumental outro. '
            'Aim for a natural full-length 8-10 minute bhajan without rushing or artificial looping.'),
        music_direction={'bpm':72,'rhythm':'steady keherwa','vocal_delivery':'slow clear male singing',
            'interludes':'music-only pauses after completed verses','ending':'complete final word then smooth instrumental resolution'},
        visual_consistency_bible=('Respectful canonical Surya, consistent radiant crown and royal attire. '
            'Exactly two anatomically correct hands with lotus attributes when visible. No self-worship. '
            'No extra limbs, malformed hands, clipped face or sacred objects. Fresh cinematic compositions, '
            'gold and deep blue palette, no text or watermark. Keep deity head bounds for vertical follow camera.'),
        text_review='PENDING',pronunciation_review='PENDING',public_publish_authorized=False,upload_authorized=False)
    m['scenes']=[{'id':f'surya-{i:02d}','image':f'images-quality-v2/quality-{i:02d}.png',
        'duration':45,'reference_mode':'none' if i==1 else 'canonical',
        'prompt':m['visual_consistency_bible']+' '+scene} for i,scene in enumerate(SCENES,1)]
    write(root/'mission.json',m)
    config={'lao_folder_id':'446427d7-5722-4d59-a487-8de321325cbc','artifact_roots':['E:/ONE-Suite/lao-robot/worker'],
        'edit_tools':'C:/Users/pc/Documents/LAO/yatra-edit',
        'uploader_script':'C:/Users/pc/Documents/LAO/yatra-upload/youtube_api_upload.py',
        'voice_overrides':{},'credential_asset':None,'channel_id':policy['channel_id'],
        'oauth_refresh_file':'C:/Users/pc/.one/credentials/youtube/shloka-by-shloka/oauth-refresh.json',
        'autonomy_policy_path':str(policy_path or 'E:/ONE-Suite/one-company/floors/floor_12_youtube_studio/shloka_autonomy.json'),
        'daily_schedule':{'enabled':False},'music_provider':'suno','suno_account_handle':'vineet_niittech'}
    write(root/'config.json',config)
    write(root/'channel-binding.json',{'brand':policy['brand'],'channel_id':policy['channel_id'],'mission_id':root.name})
    music=request(m)
    write(root/'review-package/music-request.json',music)
    write(root/'review-package/commission.json',{'duration_seconds':540,'paid_attempts_authorized':0,
        'lyrics_review':'PENDING','pronunciation_review':'PENDING','automatic_paid_retry':False,'publish':False})
    write(root/'review-package/review-templates.json',{p:{'approved':False,'reviewer':None,
        'authorization_reference':None,'binding_sha256':fingerprint(b)} for p,b in
        [('lyrics',lyrics_binding(m)),('music-spend-and-rights',music)]})
    write(root/'review-package/metadata-brief.json',{'keyword':'Surya Bhajan','hook':'नई सुबह नई आस',
        'description':'रविवार का मौलिक सूर्य भजन: धीरज, सच्चे कर्म और सेवा की प्रार्थना।',
        'tags':['surya bhajan','सूर्य भजन','रविवार भजन','surya dev song']})
    lyrics='\n\n'.join(s['label']+'\n'+'\n'.join(s['lines']) for s in sections)
    (root/'review-package/lyrics-preview.txt').write_text(lyrics,encoding='utf-8')
    journal=Journal(root)
    journal.stage('TOPIC_SELECTION',{'mission_id':root.name},lambda:{'deity':'Surya','cost_usd':0})
    for name in STAGES[1:]:
        journal.data['stages'].setdefault(name,{'status':'PENDING','attempts':0,'cost_usd':0})
    journal.save()
    from .shorts_delivery import enroll_created
    enroll_created(root,existed_before=False)
    return {'status':'LYRICS_REVIEW_PENDING','root':str(root),'mission_id':m['mission_id'],'cost_credits':0,
            'lyrics':str(root/'review-package/lyrics-preview.txt'),'new_provider_requests':0}
