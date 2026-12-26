"""DIVYA's sole active music provider: authorized Suno browser workflow.

No unofficial API, ElevenLabs fallback, or autonomous paid retry. Request
preparation and audio intake are local; a browser worker owns the Create click.
"""
from pathlib import Path
import re,shutil,json,subprocess
from .core import Blocked,read,write,fingerprint,digest
from .suno_create_guard import require_automatic_create_allowed

VERSION='divya-suno-v1'
STYLE=('Hindi Hanuman devotional bhajan, 72 BPM, gentle steady keherwa taal, '
       'warm clear solo male vocal, slow syllabic singing with natural breaths, '
       'memorable flowing melody, acoustic harmonium, tanpura drone, soft tabla '
       'and light dholak, intimate lead vocal above restrained accompaniment. '
       'One consistent singer, key and groove throughout. Short instrumental '
       'answers between verses, with harmonium carrying the melody. Sing the '
       'supplied Hindi lyrics in order with complete phrases. Gentle final vocal '
       'resolution followed by a soft instrumental outro and natural fade.')
SETTINGS={'model':'v6','vocal_gender':'Male','duration':'Auto','max_mode':False,
          'weirdness':50,'style_influence':50,'variety':'Normal','personalize':False}
ROUTE={'session_key':'shloka-suno','start_url':'https://suno.com/create',
       'transport':'existing_authorized_chrome_cdp','fallback_sessions':[],
       'process_name':'SHLOKA - Suno Music'}

def _probe_utf8(path):
    result=subprocess.run(['ffprobe','-v','error','-show_streams','-show_format','-of','json',str(path)],
        capture_output=True,check=True)
    return json.loads(result.stdout.decode('utf-8'))

def request(mission):
    sections=[s for s in mission.get('sections',[]) if s.get('lines')]
    lines=list(mission.get('lyrics') or [])
    if not lines:raise Blocked('Suno requires reviewed devotional lyrics')
    # A provider plan cannot silently drop, add or reorder written occurrences.
    if sections and [x for s in sections for x in s['lines']]!=lines:
        raise Blocked('Suno lyric sections differ from approved sung-line order')
    if not sections:sections=[{'name':'Verse 1','lines':lines}]
    chunks=[];sung=[];verse=0
    for section_index,s in enumerate(sections):
        name=s.get('name','')
        chorus=bool(re.search(r'मुखड़ा|chorus|refrain',name,re.I))
        ending=bool(re.search(r'समापन|closing|coda|outro',name,re.I))
        if chorus:label='Chorus'
        elif ending:label='Outro'
        else:
            verse+=1;label=f'Verse {verse}'
        chunks.append('['+label+']\n'+'\n'.join(s['lines']))
        sung.extend(s['lines'])
        pause_all=mission.get('suno_pause_between_all_sections') is True
        if ((pause_all and section_index<len(sections)-1) or (not pause_all and not chorus and not ending)):
            chunks.append('[Instrumental Break]')
    chunks.append('[Instrumental Outro]')
    deity=str(mission.get('deity') or 'Hindu')
    style=mission.get('suno_style_prompt') or STYLE.replace('Hanuman',deity)
    from .scripture_weave import PROFILE, style_for
    if mission.get('music_arrangement') == PROFILE:
        style = style_for(mission, sections)
    if not isinstance(style,str) or len(style)>1000:raise Blocked('Suno Styles must be a separate prompt of at most1000characters')
    settings=dict(SETTINGS)
    if mission.get('brand')=='toonly_moonly':
        # Nursery voices are a separate reviewed profile, never Shloka's male default.
        if mission.get('suno_vocal_profile')!='preschool_kids':
            raise Blocked('TOONLY_KIDS_VOICE_REQUIRED: explicit preschool_kids profile before Create')
        if mission.get('suno_vocal_gender')!='Female':
            raise Blocked('TOONLY_KIDS_VOICE_REQUIRED: Female setting supports the high-pitched kids brief; never Male')
        model=mission.get('suno_model','v6.1')
        if model not in {'v6','v6.1'}:
            raise Blocked('TOONLY_SUNO_MODEL_REQUIRED: reviewed v6 or v6.1 only')
        if not re.search(r"children|kids|child|choir",style,re.I) or re.search(r"adult male|male lead|male vocal",style,re.I):
            raise Blocked('TOONLY_KIDS_STYLE_REQUIRED: kids singing throughout; no adult male lead')
        settings.update(model=model,vocal_gender='Female',variety='Off' if model=='v6.1' else 'Normal')
    text='\n\n'.join(chunks)
    if len(text)>5000:raise Blocked('Suno Lyrics exceed the current5000character editor limit')
    return {'schema':VERSION,'provider':'Suno','title':mission.get('title','Devotional bhajan'),
        'lyrics':text,'styles':style,'settings':settings,'browser_route':dict(ROUTE),
        'lyrics_sha256':fingerprint(sung),'expected_sung_lines':sung,
        'standard_create_credits':10,'expected_versions':2,'automatic_paid_retry':False,
        'commercial_plan_required':True,'automatic_model_fallback':False}

def prepare(root):
    root=Path(root);payload=request(read(root/'mission.json'))
    target=root/'review-package/suno-request.json'
    if target.exists() and read(target)!=payload:
        raise Blocked('Existing Suno package changed; preserve it and create a reviewed revision')
    write(target,payload)
    for filename,value in [('suno-lyrics.txt',payload['lyrics']),('suno-styles.txt',payload['styles'])]:
        (target.parent/filename).write_text(value,encoding='utf-8')
    ticket=root/'runtime/suno-browser-task.json'
    if not ticket.exists():write(ticket,{'status':'AWAITING_AUTHORIZED_BROWSER_WORKER',
        'request_sha256':fingerprint(payload),'request':str(target),'route':ROUTE,
        'paid_create_submitted':False,'automatic_paid_retry':False})
    return {'status':read(ticket)['status'],'provider':'Suno','files':[str(target),
        str(target.parent/'suno-lyrics.txt'),str(target.parent/'suno-styles.txt'),str(ticket)],
        'new_provider_requests':0,'music_created':False}

def inspect_checkpoint(root):
    revision = digest(Path(__file__).with_name('suno_browser.py'))[:12]
    return Path(root) / f'runtime/providers/suno-browser-inspect-v1-{revision}.json'


def browser_job(root,config,mode='prepare'):
    """Hand off to the existing LAO CDP lease; no direct API/session copying."""
    root=Path(root)
    if mode not in {'prepare','generate','status','inspect','download'}:raise Blocked('Unknown Suno browser mode')
    if mode=='generate':require_automatic_create_allowed(root)
    mission=read(root/'mission.json')
    if mode not in {'status','inspect','download'}:
        if mission.get('selected_suno_song'):raise Blocked('Use the selected recording; no new Suno browser creation')
        prepare(root)
    if mode=='generate':
        from .core import require_review
        require_review(root,'suno-create',{'mission_id':mission['mission_id'],'request':request(mission)})
    from openjarvis.one_agents.planexium_adapters import LaoDraft
    from openjarvis.tools.lao_orchestrator import LaoOrchestratorTool
    provider=LaoDraft(LaoOrchestratorTool(),config['lao_folder_id'],tuple(Path(p) for p in config['artifact_roots']))
    checkpoint=root/f'runtime/providers/suno-browser-{mode}-v1.json'
    if mode=='inspect':
        checkpoint=inspect_checkpoint(root)
    if mode=='download':
        checkpoint=checkpoint.with_name(checkpoint.stem+'-'+digest(Path(__file__).with_name('suno_browser.py'))[:12]+'.json')
    if mode=='prepare' and checkpoint.exists() and read(checkpoint).get('terminal_status')=='Failed':
        revision=digest(Path(__file__).with_name('suno_browser.py'))[:12]
        checkpoint=checkpoint.with_name(checkpoint.stem+'-readiness-'+revision+'.json')
    result,job_id=provider.run('SHLOKA - Suno Music '+mode,
        [{'action':'open_browser','args':{'start_url':'' if mode in {'inspect','download'} else ROUTE['start_url']}},
         {'action':'suno_music_browser','args':{'root':str(root),'mode':mode,'as':'suno'}}],{},
         checkpoint,timeout=600)
    value=result.get('suno') or result
    return {**value,'provider_job':job_id,'provider':'Suno'}

def compose(root,config,mission):
    root=Path(root);receipt=root/'runtime/music-request.json'
    filename=read(receipt).get('audio_file','composition.mp3') if receipt.exists() else 'composition.wav'
    if filename not in {'composition.wav','composition.mp3'}:raise Blocked('Invalid source audio filename')
    audio=root/'audio'/filename
    payload=selection_request(mission) if mission.get('selected_suno_song') else request(mission)
    if receipt.exists():
        prior=read(receipt)
        if (prior.get('provider')=='Suno' and prior.get('status')=='COMPLETE'
            and prior.get('request_sha256')==fingerprint(payload) and audio.is_file()
            and digest(audio)==prior.get('audio_sha256')):
            return {'status':'COMPLETE','provider':'Suno','files':[str(audio),str(receipt)],
                    'reused':True,'additional_music_credits':0}
        raise Blocked('Existing music receipt belongs to a different/held attempt; never substitute old audio')
    prepare(root)
    raise Blocked('SUNO_BROWSER_REQUIRED: prepared Suno request awaits authorized browser generation/intake; ElevenLabs is retired for DIVYA')

def selection_request(mission):
    selection=mission['selected_suno_song']
    return {'provider':'Suno','operation':'reuse_owner_selected_existing_song',
        'song_url':selection['song_url'],'model':selection['model'],
        'expected_duration':selection['expected_duration'],
        'lyrics_sha256':fingerprint(mission.get('original_requested_lyrics') or mission['lyrics'])}

def intake_selected(root,source,proof):
    """Lock an existing chosen recording without claiming a new generation."""
    root=Path(root);m=read(root/'mission.json');binding=selection_request(m);source=Path(source)
    if not proof.get('authorization_reference') or proof.get('song_url')!=binding['song_url']:
        raise Blocked('Owner selection and exact existing Suno song required')
    if not re.fullmatch(r'https://suno\.com/song/[a-fA-F0-9-]{36}',binding['song_url']):
        raise Blocked('Invalid selected Suno URL')
    receipt=root/'runtime/music-request.json'
    if receipt.exists():
        return compose(root,{},m)
    import math
    media=_probe_utf8(source);seconds=float(media['format']['duration'])
    if not math.isfinite(seconds) or seconds<=0 or abs(seconds-binding['expected_duration'])>2:
        raise Blocked('Downloaded audio does not match selected song duration/format')
    suffix=source.suffix.lower();source_sha=digest(source)
    if suffix=='.wav':
        from .native_wav import validate
        native=validate(source)
        if (proof.get('native_format_proof',{}).get('format')!='WAV'
                or proof.get('audio_sha256')!=source_sha):
            raise Blocked('Hash-bound official native WAV provenance required for selected song')
    elif suffix=='.mp3' and proof.get('legacy_existing_mp3') is True:
        legacy_path=Path(proof.get('legacy_artifact_receipt') or '')
        if not legacy_path.is_file():raise Blocked('Existing legacy MP3 artifact receipt required')
        legacy=read(legacy_path)
        if (legacy.get('provider')!='Suno' or legacy.get('song_url')!=binding['song_url']
                or legacy.get('audio_sha256')!=source_sha or media['format'].get('format_name')!='mp3'):
            raise Blocked('Legacy MP3 receipt does not bind this selected recording')
        native={'format':'MP3','legacy_existing_source':True,'converted_to_native_wav':False,
                'legacy_artifact_receipt_sha256':digest(legacy_path)}
    else:raise Blocked('Native WAV required for selected song; no new MP3 fallback')
    target=root/('audio/composition'+suffix)
    if target.exists():raise Blocked('Unreceipted selected music must not be overwritten')
    target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(source,target)
    saved={**proof,'provider':'Suno','status':'COMPLETE','operation':binding['operation'],
        'request_sha256':fingerprint(binding),'audio_sha256':digest(target),'duration':seconds,
        'lyrics_sha256':binding['lyrics_sha256'],'model':binding['model'],
        'audio_file':target.name,'source_format':native,
        'new_provider_requests':0,'additional_generation_credits':0,'automatic_paid_retry':False}
    write(receipt,saved)
    write(root/'qa/music-content-gate.json',{'status':'OWNER_SELECTED_LISTENING_APPROVED',
        'audio_sha256':saved['audio_sha256'],'lyrics_sha256':saved['lyrics_sha256'],
        'release_allowed':False,'note':'Selected listening approval recorded; align actual sung words before export.'})
    return {'status':'COMPLETE','provider':'Suno','files':[str(target),str(receipt)],'additional_generation_credits':0}

def intake(root,source,proof):
    """Accept a downloaded authorized Suno song, with immutable provenance."""
    root=Path(root);payload=request(read(root/'mission.json'));source=Path(source)
    if (proof.get('request_sha256')!=fingerprint(payload) or proof.get('created_under_paid_plan') is not True
            or proof.get('settings_readback')!=payload['settings'] or not proof.get('authorization_reference')):
        raise Blocked('Exact Suno request, settings, paid creation rights and owner authorization required')
    url=str(proof.get('song_url') or '')
    if not re.fullmatch(r'https://suno\.com/song/[a-fA-F0-9-]{36}',url):
        raise Blocked('Canonical Suno song URL required')
    media=_probe_utf8(source)
    if not any(s.get('codec_type')=='audio' for s in media['streams']):raise Blocked('Suno download contains no audio')
    suffix=source.suffix.lower()
    if suffix=='.wav':
        from .native_wav import validate
        native=validate(source)
        if not proof.get('native_format_proof') or proof.get('native_format_proof',{}).get('format')!='WAV':raise Blocked('Official native WAV provenance required')
    elif suffix=='.mp3' and proof.get('legacy_existing_mp3') is True:
        native={'format':'MP3','legacy_existing_source':True,'converted_to_native_wav':False}
    else:raise Blocked('Native WAV required; only explicitly adopted existing MP3 is legacy eligible')
    target=root/('audio/composition'+suffix);receipt=root/'runtime/music-request.json'
    if receipt.exists() or target.exists():raise Blocked('Existing music must not be overwritten')
    target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(source,target)
    saved={**proof,'provider':'Suno','status':'COMPLETE','request_sha256':fingerprint(payload),
        'audio_sha256':digest(target),'duration':float(media['format']['duration']),
        'lyrics_sha256':payload['lyrics_sha256'],'automatic_paid_retry':False,'audio_file':target.name,'source_format':native}
    write(receipt,saved)
    write(root/'qa/music-content-gate.json',{'status':'REVIEW_REQUIRED','release_allowed':False,
        'audio_sha256':saved['audio_sha256'],'lyrics_sha256':saved['lyrics_sha256'],
        'note':'Actual sung words, pronunciation, continuity and ending still require review.'})
    return {'provider':'Suno','status':'COMPLETE','files':[str(target),str(receipt)],'additional_generation_requests':0}
