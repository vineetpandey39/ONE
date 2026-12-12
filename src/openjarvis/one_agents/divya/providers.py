"""Bindings to existing ONE/LAO providers. No provider is invoked on import."""
from pathlib import Path
import importlib.util
import shutil
import time
from collections import Counter
from .core import Blocked, read, write, digest, fingerprint, require_review
from .music_bible import VERSION as MUSIC_BIBLE_VERSION, chunk_styles, chunk_text, normalize_sections
from .presets import VOCAL_STYLES

def vault_key(config):
    from openjarvis.one_agents.youtube_production import _lao_robot_config
    spec = importlib.util.spec_from_file_location('divya_vault_broker', config['uploader_script'])
    broker = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(broker)
    broker.ROBOT_CONFIG = _lao_robot_config()
    value = broker.resolve_vault_asset('elevenLabsApiKey', config['lao_folder_id'])
    if isinstance(value,dict):
        value = next((value[k] for k in ('password','token','api_key','value') if value.get(k)), '')
    if not value:
        raise Blocked('Existing ElevenLabs vault reference did not resolve')
    return str(value)

def validate_strict_lyric_plan(mission):
    """Refuse provider calls whose vocal plan can omit or invent occurrences."""
    if not mission.get('strict_lyric_plan'):
        return
    expected=list(mission.get('lyrics') or [])
    planned=[line for section in mission.get('sections',[]) for line in (section.get('lines') or [])]
    if not expected or Counter(planned)!=Counter(expected):
        missing=list((Counter(expected)-Counter(planned)).elements())
        extra=list((Counter(planned)-Counter(expected)).elements())
        raise Blocked('Strict lyric plan mismatch; missing='+repr(missing[:6])+' extra='+repr(extra[:6]))
    allowed=set(mission.get('allowed_repeat_lines') or [])
    unexpected=[line for line,count in Counter(expected).items() if count>1 and line not in allowed]
    if unexpected:
        raise Blocked('Strict lyric plan repeats unapproved lines: '+repr(unexpected[:6]))

def music_payload(mission):
    validate_strict_lyric_plan(mission)
    style = VOCAL_STYLES[mission['vocal_style']]['direction']
    direction=mission.get('music_direction')
    if (mission.get('brand')=='shloka_by_shloka'
            and sum(s['duration'] for s in mission['sections'])>=300 and not direction):
        raise Blocked('Long-form Shloka composition requires reviewed lyrics plus music direction')
    if direction:
        required=('bpm','rhythm','phrasing','instruments','vocal_delivery','sync')
        if any(not direction.get(k) for k in required):raise Blocked('Incomplete music direction')
        musical_styles=[str(direction['bpm'])+' BPM',direction['rhythm'],direction['phrasing'],
                        direction['vocal_delivery'],direction['sync']]+direction['instruments']
    else:
        musical_styles=['72 BPM','tanpura drone','natural acoustic instruments']
    model=mission.get('music_model','music_v2_5')
    if model in ('music_v2','music_v2_5'):
        chunks=[]
        sections=normalize_sections(mission['sections'])
        for index,section in enumerate(sections):
            duration=round(section['duration']*1000)
            if not 3000<=duration<=120000:raise ValueError('Music v2 chunk duration must be 3–120 seconds')
            positive, negative = chunk_styles(
                section, first=index == 0, final=index == len(sections) - 1)
            chunks.append({'text':chunk_text(section),'duration_ms':duration,
                'positive_styles':list(dict.fromkeys([
                    'original Hindu devotional music',style,'clear Hindi diction',
                    *musical_styles,*positive])),
                'negative_styles':negative,'context_adherence':'high'})
        if len(chunks)>30 or not 3000<=sum(c['duration_ms'] for c in chunks)<=600000:
            raise Blocked('Music plan exceeds supported chunk count or total duration')
        return {'model_id':model,'composition_plan':{'chunks':chunks}}
    if model!='music_v1':raise ValueError('Unsupported music model')
    return {'model_id':model, 'composition_plan':{
        'positive_global_styles':['original Hindu devotional music',style,'clear natural pronunciation']+musical_styles,
        'negative_global_styles':['spoken narration','artist imitation','distorted vocals'],
        'sections':[{'section_name':s['name'],'duration_ms':round(s['duration']*1000),
                     'positive_local_styles':s['styles'],'negative_local_styles':[], 'lines':s['lines']}
                    for s in mission['sections']]}}

def approved_music_budget(mission, review):
    """Validate either subscription credits or the legacy USD rate approval."""
    import math
    if review.get('billing_mode') == 'subscription_credits':
        estimate = int(mission.get('estimated_music_credits') or 0)
        maximum = review.get('maximum_credits')
        if estimate <= 0 or not isinstance(maximum, int) or maximum <= 0:
            raise Blocked('Exact subscription Music credit approval is required before spending')
        if estimate > maximum:
            raise Blocked('Music request exceeds approved subscription credits')
        return {'billing_mode':'subscription_credits', 'estimated_credits':estimate,
                'maximum_credits':maximum, 'estimated_usd':None, 'maximum_usd':None}
    rate = review.get('quoted_usd_per_minute')
    maximum = review.get('maximum_usd')
    if not isinstance(rate,(int,float)) or not math.isfinite(rate) or rate <= 0:
        raise Blocked('A verified Music rate is required before spending')
    estimate = sum(s['duration'] for s in mission['sections'])/60*rate
    if not isinstance(maximum,(int,float)) or not math.isfinite(maximum) or estimate > maximum:
        raise Blocked('Music request exceeds approved budget')
    return {'billing_mode':'usd', 'estimated_credits':None, 'maximum_credits':None,
            'estimated_usd':estimate, 'maximum_usd':maximum}

def compose(root, config, mission):
    if mission.get('production_mode')=='DRAFT_NOT_COMMISSIONED':
        raise Blocked('Full song is a review draft; full-generation authorization is still missing')
    """Exactly one approved billable attempt. Unknown outcomes require reconciliation."""
    if mission.get('music_architecture')=='stored_base_conditioning_v1':
        from .conditioned_music import compose as conditioned_compose
        return conditioned_compose(root,config,mission)
    root = Path(root)
    payload = music_payload(mission)
    review = require_review(root, 'music-spend-and-rights', payload)
    if review.get('commercial_music_rights_confirmed') is not True or not review.get('rights_evidence'):
        raise Blocked('Music commercial rights have not been confirmed')
    budget = approved_music_budget(mission, review)
    receipt_path = root/'runtime/music-request.json'
    target = root/'audio/composition.mp3'
    if receipt_path.exists():
        saved = read(receipt_path)
        if saved['request_sha256'] != fingerprint(payload):
            raise Blocked('Music request changed; preserve old result and commission a new mission')
        if saved.get('status') == 'COMPLETE' and target.is_file() and digest(target) == saved.get('audio_sha256'):
            return {'files':[str(target),str(receipt_path)],'reused':True}
        raise Blocked('Previous Music attempt exists. Reconcile provider charge/result before any retry')
    if target.exists():
        raise Blocked('Music audio already exists without an API receipt. Reconcile imported song provenance; never spend again to replace it.')
    key = vault_key(config)
    target.parent.mkdir(parents=True,exist_ok=True)
    autonomy_policy = None
    credit_reservation = None
    if config.get('autonomy_policy_path'):
        from .autonomy import load_policy, reserve_music_credits
        autonomy_policy = load_policy(Path(config['autonomy_policy_path']))
        credits = int(mission.get('estimated_music_credits') or
                      autonomy_policy.get('estimated_music_credits_per_job') or 0)
        credit_reservation = reserve_music_credits(autonomy_policy, mission['mission_id'], credits)
    receipt = {'status':'SUBMITTING','request_sha256':fingerprint(payload),**budget,
               'actual_usd':None,'started_at':time.time(),'provider':'ElevenLabs Music',
               'music_bible_version':MUSIC_BIBLE_VERSION,
               'architecture':'single_continuous_generation','provider_request_count':1,
               'expected_lyric_occurrences':sum(len(s.get('lines') or []) for s in mission.get('sections',[])),
               'credit_reservation':credit_reservation}
    write(receipt_path,receipt)
    import httpx
    from openjarvis.speech.elevenlabs_tts import _API_ROOT
    try:
        with httpx.Client(timeout=900) as http:
            response = http.post(_API_ROOT+'/music',params={'output_format':'mp3_48000_192'},
                                 headers={'xi-api-key':key,'accept':'audio/mpeg'},json=payload)
        receipt['http_status'] = response.status_code
        receipt['song_id'] = response.headers.get('song-id')
        if not response.is_success:
            receipt['status'] = 'BLOCKED'
            try:
                detail=response.json().get('detail')
                if isinstance(detail,list):
                    receipt['validation_errors']=[{k:v for k,v in item.items() if k in ('loc','msg','type')} for item in detail]
                elif isinstance(detail,dict):
                    receipt['provider_error_code']=str(detail.get('status',''))[:120]
            except (ValueError,AttributeError):
                pass
            write(receipt_path,receipt)
            raise Blocked('Music API refused approved request; HTTP '+str(response.status_code))
        if not response.headers.get('content-type','').startswith(('audio/','application/octet-stream')):
            raise Blocked('Music response was not audio; reconcile before retry')
        pending = target.with_suffix('.pending.mp3')
        pending.write_bytes(response.content)
        from openjarvis.one_agents.chandan_render import _probe
        media = _probe(pending)
        if not any(s['codec_type']=='audio' for s in media['streams']):
            raise Blocked('Music response contains no valid audio')
        pending.replace(target)
        receipt.update(status='COMPLETE',audio_sha256=digest(target),duration=float(media['format']['duration']),actual_usd=None)
        write(receipt_path,receipt)
        if autonomy_policy:
            from .autonomy import mark_music_outcome
            mark_music_outcome(autonomy_policy, mission['mission_id'], 'COMPLETE')
        return {'files':[str(target),str(receipt_path)],**budget,'actual_usd':None}
    except Blocked:
        if autonomy_policy:
            from .autonomy import mark_music_outcome
            mark_music_outcome(autonomy_policy, mission['mission_id'], 'BLOCKED')
        raise
    except Exception as exc:
        receipt.update(status='OUTCOME_UNKNOWN',error_type=type(exc).__name__)
        write(receipt_path,receipt)
        if autonomy_policy:
            from .autonomy import mark_music_outcome
            mark_music_outcome(autonomy_policy, mission['mission_id'], 'OUTCOME_UNKNOWN')
        raise Blocked('Music outcome unknown; do not resubmit until reconciled') from None

def image_steps(prompt, filename, marker, reference=None, reuse_session=False, context_url=None):
    from openjarvis.one_agents.chandan_reference import CHATGPT_IMAGE_RETRY
    args = {**CHATGPT_IMAGE_RETRY,'max_attempts':1,'prompt':prompt+' Request marker: '+marker,
            'request_marker':marker,'filename':filename,'as':'image_path'}
    if reference:
        args.update(reference_image_path=str(reference),reference_settle_seconds=12)
    login = [] if reuse_session else [
            {'action':'get_credential','args':{'assetName':'chatgptLogin','as':'credential'}},
            {'action':'chatgpt_login_with_credential','args':{'credential':'{{credential}}'}}]
    return [{'action':'open_browser'}, *login,
            {'action':'open_tab','args':{'name':'divya_scene','url':context_url or 'https://chatgpt.com/'}},
            {'action':'wait_for_any_selector','args':{'selectors':['#prompt-textarea',"[contenteditable='true']",'textarea'],'timeout_ms':60000}},
            {'action':'generate_and_download_chatgpt_image','args':args},
            {'action':'switch_tab','args':{'name':'divya_scene','as':'episode_chat_url'}}]

def configured_image_steps(config, scene, filename, marker, reference):
    context = config.get('image_context_url')
    reuse = config.get('reuse_logged_in_image_session', False)
    # The canonical image is already present in a bound production conversation.
    return image_steps(scene['prompt'], filename, marker, None if context and reuse else reference,
                       reuse_session=reuse, context_url=context)


def generate_image(root, config, scene, reference=None):
    """Reuse LAO queue, browser ownership, action, receipt and artifact resolver."""
    from openjarvis.one_agents.planexium_adapters import LaoDraft
    from openjarvis.tools.lao_orchestrator import LaoOrchestratorTool
    from .core import artifact
    root = Path(root)
    target = artifact(root, scene['image'])
    request = {'prompt':scene['prompt'],'reference_sha256':digest(reference) if reference else None}
    context_url=config.get('image_context_url')
    if context_url:
        from urllib.parse import urlsplit
        parsed=urlsplit(context_url)
        if parsed.scheme!='https' or parsed.netloc!='chatgpt.com' or not parsed.path.startswith('/c/'):
            raise Blocked('Image context must be an existing ChatGPT conversation')
        request['context_url']=context_url
    sidecar = target.with_suffix('.json')
    if target.is_file() and sidecar.is_file():
        saved = read(sidecar)
        saved_request = dict(saved.get('request') or {})
        if (context_url and 'context_url' not in saved_request
                and saved.get('chat_url') == context_url):
            # The first canonical image creates the single production chat.
            # Once that URL is bound into config, reconcile the immutable first
            # receipt instead of treating the context binding as a new image.
            saved_request['context_url'] = context_url
            if saved_request == request and saved.get('sha256') == digest(target):
                saved['request'] = saved_request
                saved['request_sha256'] = fingerprint(request)
                write(sidecar, saved)
                return {'files':[str(target),str(sidecar)],'reused':True,
                        'context_reconciled':True}
        if saved['request_sha256'] == fingerprint(request) and saved['sha256'] == digest(target):
            return {'files':[str(target),str(sidecar)],'reused':True}
        raise Blocked('Existing image differs from request; use a new scene revision')
    provider = LaoDraft(LaoOrchestratorTool(),config['lao_folder_id'],tuple(Path(p) for p in config['artifact_roots']))
    marker = 'DIVYA-'+fingerprint(request)[:16]
    steps = configured_image_steps(config, scene, target.name, marker, reference)
    receipt = root/'runtime/providers'/f'{marker}.json'
    if receipt.exists():
        prior=read(receipt)
        if (config.get('reuse_logged_in_image_session') and
                prior.get('terminal_status')=='Stopped' and
                prior.get('job_id') in config.get('image_session_recovery_jobs',[])):
            # Explicitly reconciled pre-generation stop; retain original receipt.
            receipt=receipt.with_name(receipt.stem+'-session-recovery1.json')
        if (prior.get('terminal_status')=='Failed' and
                str(prior.get('provider_error','')).startswith('No browser-session owner is registered')):
            # This verified failure precedes browser acquisition and all generation.
            # Keep it immutable; the reviewed registration change permits one new job.
            receipt=receipt.with_name(receipt.stem+'-registered.json')
    receipt=unsent_image_recovery_receipt(receipt)
    steps, receipt = attachment_recovery(steps, receipt, reference, context_url)
    result, job = provider.run('DIVYA - '+scene['id'],steps,{},receipt,timeout=1800)
    source = provider.artifact(result,job,target.name)
    from PIL import Image
    with Image.open(source) as image:
        image.verify()
    source_hash = digest(source)
    for old in target.parent.glob('*.png'):
        if old != target and digest(old) == source_hash:
            raise Blocked('ChatGPT returned a stale duplicate image')
    target.parent.mkdir(parents=True,exist_ok=True)
    shutil.copy2(source,target)
    write(sidecar,{'provider':'ChatGPT via existing LAO','provider_job':job,'sha256':source_hash,
                   'request_sha256':fingerprint(request),'request':request,'chat_url':result.get('episode_chat_url'),
                   'visual_review':'PENDING','incremental_api_cost_usd':0,'cost_basis':'existing ChatGPT subscription workflow; quota usage not measured'})
    return {'files':[str(target),str(sidecar),str(receipt)],
            'chat_url':result.get('episode_chat_url')}

def attachment_recovery(steps, receipt, reference, context_url):
    """Wait for existing conversation history after a confirmed pre-send failure."""
    if not reference or not context_url or not receipt.is_file():
        return steps, receipt
    prior = read(receipt)
    error = f'generate_and_download_chatgpt_image: could not attach reference image: {reference}'
    if prior.get('terminal_status') != 'Failed' or prior.get('provider_error') != error:
        return steps, receipt
    index = next(i for i, step in enumerate(steps) if step['action'] == 'generate_and_download_chatgpt_image')
    ready = {'action':'wait_for_any_selector', 'args':{
        'selectors':["[data-message-author-role='assistant']", "[data-conversation-role='assistant']"],
        'timeout_ms':120000}}
    return steps[:index] + [ready] + steps[index:], receipt.with_name(receipt.stem+'-attachment-recovery1.json')


def is_chat_limit_failure(reason):
    """ChatGPT refused to load or serve the conversation; no prompt was accepted."""
    text=str(reason or '');lower=text.lower()
    composer_never_loaded=((text.startswith('Timed out waiting for selectors') and '#prompt-textarea' in text)
                           or (text.startswith('Page.goto: net::ERR_HTTP_RESPONSE_CODE_FAILURE')
                               and 'chatgpt.com/c/' in text))
    return composer_never_loaded or any(m in lower for m in ('temporary limit','too many requests','rate limit'))


def batch_fallback_steps(plan_path, reference, output_root, reuse_session=False):
    """One tab, one fresh chat, reference attached once, tab closed afterwards."""
    login = [] if reuse_session else [
            {'action':'get_credential','args':{'assetName':'chatgptLogin','as':'credential'}},
            {'action':'chatgpt_login_with_credential','args':{'credential':'{{credential}}'}}]
    return [{'action':'open_browser'}, *login,
            {'action':'open_tab','args':{'name':'divya_batch','url':'https://chatgpt.com/'}},
            {'action':'wait_for_any_selector','args':{'selectors':['#prompt-textarea',"[contenteditable='true']",'textarea'],'timeout_ms':120000}},
            {'action':'generate_chatgpt_image_batch','args':{'plan_path':str(plan_path),'reference_image_path':str(reference),
                'output_root':str(output_root),'reference_already_attached':False,'retry_backoff_seconds':90,'as':'batch'}},
            {'action':'switch_tab','args':{'name':'divya_batch','as':'episode_chat_url'}},
            {'action':'close_tab'}]


def generate_images_batch_fallback(root, config, scenes, reference):
    """Used only after a ChatGPT limit/composer failure. Normal per-scene path is unchanged.

    Each saved image keeps the exact request identity the normal path computes, so
    later runs reuse it; the alternate route and chat are recorded separately.
    """
    from openjarvis.one_agents.planexium_adapters import LaoDraft
    from openjarvis.tools.lao_orchestrator import LaoOrchestratorTool
    from .core import artifact
    from PIL import Image
    root=Path(root)
    pending=[s for s in scenes if not artifact(root,s['image']).is_file()]
    if not pending:
        return {'files':[],'completed':[],'failed':[]}
    if reference is None:
        raise Blocked('Limit fallback needs the canonical reference image')
    context_url=config.get('image_context_url')
    requests={}
    for scene in pending:
        request={'prompt':scene['prompt'],'reference_sha256':digest(reference)}
        if context_url:
            request['context_url']=context_url
        requests[scene['id']]=request
    batch_id='DIVYA-batch-'+fingerprint([requests[s['id']] for s in pending])[:16]
    staging=Path(config['artifact_roots'][0])/'divya-batch'/root.name/batch_id
    staging.mkdir(parents=True,exist_ok=True)
    plan={'calls':[{'kind':'scene','filename':artifact(root,s['image']).name,'prompt':s['prompt'],'max_attempts':4}
                   for s in pending]}
    plan_path=root/'runtime/providers'/f'{batch_id}-plan.json'
    write(plan_path,plan)
    receipt=unsent_image_recovery_receipt(root/'runtime/providers'/f'{batch_id}.json')
    provider=LaoDraft(LaoOrchestratorTool(),config['lao_folder_id'],tuple(Path(p) for p in config['artifact_roots']))
    steps=batch_fallback_steps(plan_path,reference,staging,reuse_session=config.get('reuse_logged_in_image_session',False))
    result,job=provider.run('DIVYA - limit fallback batch',steps,{},receipt,timeout=900*len(pending)+600)
    batch=result.get('batch') if isinstance(result.get('batch'),dict) else {}
    files,completed,failed=[],[],list(batch.get('failed') or [])
    existing={digest(p) for d in {artifact(root,s['image']).parent for s in scenes} for p in d.glob('*.png')}
    for scene in pending:
        target=artifact(root,scene['image']);source=staging/target.name
        if not source.is_file():
            failed.append({'scene':scene['id'],'reason':'not produced by fallback batch'})
            continue
        with Image.open(source) as image:
            image.verify()
        source_hash=digest(source)
        if source_hash in existing:
            raise Blocked('ChatGPT returned a stale duplicate image in fallback batch')
        existing.add(source_hash)
        target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copy2(source,target)
        request=requests[scene['id']]
        sidecar=target.with_suffix('.json')
        write(sidecar,{'provider':'ChatGPT via existing LAO','provider_job':job,'sha256':source_hash,
                       'request_sha256':fingerprint(request),'request':request,
                       'generation_route':'limit_fallback_batch','fallback_chat_url':result.get('episode_chat_url'),
                       'fallback_receipt':str(receipt),'reference_uploads_in_batch':1,
                       'visual_review':'PENDING','incremental_api_cost_usd':0,'cost_basis':'existing ChatGPT subscription workflow; quota usage not measured'})
        files+= [str(target),str(sidecar)];completed.append(scene['id'])
    return {'files':files+[str(receipt)],'completed':completed,'failed':failed,'chat_url':result.get('episode_chat_url')}


def _verified_owner_preflight_failure(receipt,evidence):
    """Accept operator-inspected complete LAO logs bound to this failed request.

    This is deliberately narrower than matching a timeout string: the owner
    probe must have failed in the very first open_browser step, with no image
    action or artifact. The evidence is local review input, never an inferred
    assertion that an unknown image request was unsent.
    """
    import re
    try:
        previous=read(receipt);proof=read(evidence)
        job=proof.get('job') or {};error=str(previous.get('provider_error') or '')
        if not (previous.get('terminal_status')=='Failed'
                and previous.get('job_id') and previous.get('request_hash')
                and proof.get('schema')=='divya.image-unsent-evidence/v1'
                and proof.get('source')=='lao_orchestrator.logs'
                and proof.get('complete_logs') is True
                and proof.get('verified_by') and proof.get('verification_reference')
                and proof.get('receipt_sha256')==digest(receipt)
                and proof.get('request_hash')==previous.get('request_hash')
                and proof.get('job_id')==previous.get('job_id')==job.get('id')
                and job.get('status')=='Failed' and job.get('error_message')==error
                and proof.get('artifacts')==[]):
            return False
        if not all(part in error for part in ('Get-CimInstance Win32_Process',
                'chrome.exe','--remote-debugging-port=9310','timed out after 15 seconds')):
            return False
        logs=proof.get('logs')
        if not isinstance(logs,list) or len(logs)<4:
            return False
        if any(not isinstance(row,dict) or not row.get('id') for row in logs):
            return False
        if len({row['id'] for row in logs})!=len(logs):
            return False
        messages=[str(row.get('message') or '') for row in logs]
        starts=[message for message in messages if re.match(r'^Step\s+\d+:',message)]
        failures=[message for message in messages if re.match(r'^Step\s+\d+ failed:',message)]
        return (starts==['Step 1: open_browser {}']
                and failures==['Step 1 failed: '+error]
                and 'Job failed: '+error in messages
                and messages.index(starts[0])<messages.index(failures[0]))
    except (OSError,ValueError,TypeError,KeyError):
        return False


def unsent_image_recovery_receipt(receipt,verified_evidence=None):
    """One fresh job only when the shared transport proved no prompt was sent.

    Unknown outcomes, rate limits and a second failed recovery are never
    retried here. A generic owner-probe timeout additionally requires complete
    reviewed logs in the hash-bound sibling pre-generation evidence file.
    Keep the original failed receipt for reconciliation.
    """
    if receipt.exists():
        if receipt.stem.endswith('-owner-preflight-recovery1'):
            return receipt
        previous=read(receipt)
        error=str(previous.get('provider_error',''))
        evidence=Path(verified_evidence) if verified_evidence else receipt.with_name(receipt.stem+'-pre-generation-evidence.json')
        if evidence.is_file() and _verified_owner_preflight_failure(receipt,evidence):
            return receipt.with_name(receipt.stem+'-owner-preflight-recovery1.json')
        if (previous.get('terminal_status')=='Failed'
            and error.startswith('Timed out waiting for selectors')
            and '#prompt-textarea' in error):
            # The composer never became available, therefore no prompt could
            # have been transmitted and no image generation could have begun.
            # Preserve the failed receipt and allow exactly one fresh attempt.
            return receipt.with_name(receipt.stem+'-composer-recovery1.json')
        if (previous.get('terminal_status')=='Failed'
            and error.startswith('BrowserType.connect_over_cdp: Timeout')):
            # The automation browser never attached, so nothing reached ChatGPT.
            return receipt.with_name(receipt.stem+'-cdp-recovery1.json')
        if (previous.get('terminal_status')=='Failed'
            and error.startswith('Page.goto: net::ERR_HTTP_RESPONSE_CODE_FAILURE at https://chatgpt.com/')):
            # ChatGPT never served the page, so no prompt could have been typed.
            return receipt.with_name(receipt.stem+'-navigation-recovery1.json')
        if (previous.get('terminal_status')=='Failed'
            and 'ChatGPT prompt remained in the composer after 3 verified submission attempts.' in error
            and 'unsent prompt' in error):
            return receipt.with_name(receipt.stem+'-unsent-recovery1.json')
    return receipt
