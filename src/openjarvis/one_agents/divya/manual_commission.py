"""Operator-requested, no-spend daily draft; never enables unattended policy."""
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo
from .core import Blocked, Journal, read, write, fingerprint, STAGES
from .songwriting import commission_fields
from .suno_music import request
from .worker import lyrics_binding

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
    if payload.get('deity') != 'Surya' or day.weekday() != 6:
        raise Blocked('This draft commission is the Sunday Surya collection')
    root = Path(payload['root']).resolve()
    expected = Path(policy['output_root']).resolve() / ('shloka-daily-' + day.isoformat())
    if root != expected:
        raise Blocked('Daily draft must use its dedicated dated output root')
    return policy, day, root


def prepare(payload, *, policy_path=None, today=None):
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
    return {'status':'LYRICS_REVIEW_PENDING','root':str(root),'mission_id':m['mission_id'],'cost_credits':0,
            'lyrics':str(root/'review-package/lyrics-preview.txt'),'new_provider_requests':0}
