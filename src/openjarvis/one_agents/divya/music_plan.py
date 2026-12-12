"""Zero-credit composition planning with exact lyric and duration admission.

This module can call only /music/plan. A valid plan never authorizes audio.
"""
import copy,re,time,unicodedata
from .core import Blocked,read,write,digest,fingerprint

KINDS={'full','pilot'}

def pilot_payload(plan):
    cleaned=copy.deepcopy(plan)
    for chunk in cleaned.get('chunks',[]):
        for key in ('conditioning_ref','condition_strength'):
            if key in chunk and chunk[key] is None:chunk.pop(key)
    return {'model_id':'music_v2_5','composition_plan':cleaned,
            'store_for_inpainting':True,'seed':12122028}

def lyric_lines(plan):
    lines=[]
    for chunk in plan.get('chunks',[]):
        for line in str(chunk.get('text') or '').splitlines():
            line=line.strip()
            if not line or re.fullmatch(r'\[[^\n]*\]',line) or re.fullmatch(r'\{[^\n]*\}',line):continue
            lines.append(unicodedata.normalize('NFC',line))
    return lines

def validate(plan,expected,kind):
    chunks=plan.get('chunks') or []
    problems=[]
    if not 1<=len(chunks)<=30:problems.append('unsupported chunk count')
    durations=[]
    for chunk in chunks:
        duration=chunk.get('duration_ms')
        if isinstance(duration,bool) or not isinstance(duration,int) or not 3000<=duration<=120000:
            problems.append('invalid chunk duration')
        else:durations.append(duration)
        if any(len(chunk.get(key) or [])>50 for key in ('positive_styles','negative_styles')):
            problems.append('style count exceeded')
    total=sum(durations)
    if not 3000<=total<=600000:problems.append('unsupported total duration')
    if kind=='pilot' and (not 45000<=total<=60000 or len(chunks)>4):
        problems.append('pilot must be 45-60 seconds and at most four chunks')
    observed=lyric_lines(plan)
    if observed!=[unicodedata.normalize('NFC',line.strip()) for line in expected]:
        problems.append('exact lyric occurrences or order changed')
    return {'ok':not problems,'problems':list(dict.fromkeys(problems)),
        'expected_lines':len(expected),'observed_lines':len(observed),
        'duration_seconds':total/1000,'chunk_count':len(chunks)}

def prepare(root,*,kind='full',http_factory=None):
    if kind not in KINDS:raise Blocked('Only full or pilot free planning is allowed')
    if read(Path(root)/'mission.json').get('brand') in {'divya','shloka_by_shloka'}:
        raise Blocked('DIVYA ElevenLabs planning retired; use Suno music_plan')
    from .providers import vault_key
    from openjarvis.speech.elevenlabs_tts import _API_ROOT
    mission=read(root/'mission.json');config=read(root/'config.json')
    request=read(root/f'review-package/{kind}-free-plan-request.json')
    if request.get('model_id')!='music_v2_5':raise Blocked('Explicit music_v2_5 planner required')
    if not isinstance(request.get('prompt'),str) or not 1<=len(request['prompt'])<=4100:
        raise Blocked('Free planner prompt is missing or exceeds supported length')
    expected=mission['lyrics'] if kind=='full' else read(root/'review-package/pilot-spec.json')['pilot_lines']
    receipt_path=root/f'runtime/{kind}-free-plan-request.json'
    plan_path=root/f'review-package/{kind}-provider-plan.json'
    if receipt_path.exists():
        prior=read(receipt_path)
        if (prior.get('status')=='COMPLETE' and prior.get('request_sha256')==fingerprint(request)
                and plan_path.is_file() and prior.get('plan_sha256')==digest(plan_path)):
            return {**prior,'reused':True,'new_provider_calls':0,'files':[str(plan_path),str(receipt_path)]}
        raise Blocked('Existing free plan requires reconciliation; no automatic replacement request')
    key=vault_key(config)
    receipt={'status':'SUBMITTING','endpoint':'/music/plan','request_sha256':fingerprint(request),
        'documented_credit_cost':0,'music_generation_calls':0,'audio_generation_authorized':False,
        'source':'https://elevenlabs.io/docs/api-reference/music/create-composition-plan','started_at':time.time()}
    write(receipt_path,receipt)
    if http_factory is None:
        import httpx
        http_factory=httpx.Client
    try:
        with http_factory(timeout=180) as client:
            response=client.post(_API_ROOT+'/music/plan',headers={'xi-api-key':key},json=request)
        receipt['http_status']=response.status_code
        if not response.is_success:
            receipt['status']='PROVIDER_REFUSED';write(receipt_path,receipt)
            raise Blocked('Free planner refused: HTTP '+str(response.status_code))
        plan=response.json();write(plan_path,plan)
        audit=validate(plan,expected,kind)
        audit_path=root/f'review-package/{kind}-plan-audit.json';write(audit_path,audit)
        receipt.update(status='COMPLETE' if audit['ok'] else 'PLAN_REVIEW_REQUIRED',
            plan_sha256=digest(plan_path),audit=audit,finished_at=time.time())
        if audit['ok'] and kind=='pilot':
            output=root/'review-package/pilot-music-request.json'
            write(output,pilot_payload(plan))
        write(receipt_path,receipt)
        return {**receipt,'new_provider_calls':1,'files':[str(plan_path),str(audit_path),str(receipt_path)]}
    except Blocked:raise
    except Exception as exc:
        receipt.update(status='OUTCOME_UNKNOWN',error_type=type(exc).__name__);write(receipt_path,receipt)
        raise Blocked('Free planner outcome unknown; saved request must be reconciled') from exc
