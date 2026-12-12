"""One approved continuous Music attempt using our existing stored base.

Reuses the production vault resolver, API root, subscription-credit ledger and
single-attempt receipt contract. It never creates a new base or retries audio.
"""
from pathlib import Path
import time
from .core import Blocked,read,write,digest,fingerprint,require_review


def compose(root,config,mission,*,http_factory=None):
    from .providers import vault_key,approved_music_budget,validate_strict_lyric_plan
    from .worker import scripture
    from .autonomy import load_policy,reserve_music_credits,mark_music_outcome
    from openjarvis.speech.elevenlabs_tts import _API_ROOT
    from openjarvis.one_agents.chandan_render import _probe
    root=Path(root);scripture(root,mission);validate_strict_lyric_plan(mission)
    payload=read(root/'review-package/conditioned-music-request.json')
    review=require_review(root,'music-spend-and-rights',payload)
    if review.get('billing_mode')!='subscription_credits' or review.get('attempts_authorized')!=1:
        raise Blocked('One subscription-credit attempt must be authorized')
    if review.get('commercial_music_rights_confirmed') is not True or not review.get('rights_evidence'):
        raise Blocked('Existing commercial Music rights evidence required')
    budget=approved_music_budget(mission,review)
    chunks=payload.get('composition_plan',{}).get('chunks',[])
    total=sum(c['duration_ms'] for c in chunks)
    if not 3000<=total<=600000 or not 1<=len(chunks)<=30:
        raise Blocked('Conditioned composition duration/chunk limit exceeded')
    provenance=mission.get('base_music_provenance',{})
    base=read(Path(provenance['receipt']))
    if (base.get('status')!='COMPLETE' or base.get('song_id')!=mission.get('base_song_id')
            or base.get('audio_sha256')!=provenance.get('audio_sha256')
            or chunks[0].get('conditioning_ref',{}).get('song_id')!=base['song_id']):
        raise Blocked('Stored original instrumental base provenance does not match')
    receipt_path=root/'runtime/music-request.json';target=root/'audio/composition.mp3'
    if receipt_path.exists():
        prior=read(receipt_path)
        if (prior.get('status')=='COMPLETE' and prior.get('request_sha256')==fingerprint(payload)
                and target.is_file() and digest(target)==prior.get('audio_sha256')):
            return {'status':'COMPLETE','files':[str(target),str(receipt_path)],'reused':True,
                    'additional_music_credits':0,'new_provider_requests':0}
        raise Blocked('Existing Music attempt must be reconciled; no automatic retry')
    if target.exists():raise Blocked('Existing audio without a request receipt; do not replace or spend again')
    key=vault_key(config)
    policy=load_policy(Path(config['autonomy_policy_path']))
    reservation=reserve_music_credits(policy,mission['mission_id'],budget['estimated_credits'])
    receipt={'status':'SUBMITTING','provider':'ElevenLabs Music','request_sha256':fingerprint(payload),
             'provider_request_count':1,'architecture':'stored_base_conditioning_v1',
             'base_song_id':base['song_id'],'base_reuse_additional_credits':0,
             'automatic_paid_retry':False,'started_at':time.time(),'credit_reservation':reservation,
             'estimated_credits':budget['estimated_credits'],'maximum_credits':budget['maximum_credits'],
             'actual_credits':None,'lyrics_sha256':fingerprint(mission['lyrics']),
             'bpm':mission['music_direction']['bpm'],'expected_duration_seconds':total/1000,
             'instrumental_breaks':sum(not r.get('lines') for r in mission['sections'])}
    write(receipt_path,receipt);target.parent.mkdir(parents=True,exist_ok=True)
    if http_factory is None:
        import httpx
        http_factory=httpx.Client
    try:
        with http_factory(timeout=900) as client:
            response=client.post(_API_ROOT+'/music',params={'output_format':'mp3_48000_192'},
                headers={'xi-api-key':key,'accept':'audio/mpeg'},json=payload)
        receipt.update(http_status=response.status_code,song_id=response.headers.get('song-id'))
        if not response.is_success:
            receipt['status']='BLOCKED';write(receipt_path,receipt)
            mark_music_outcome(policy,mission['mission_id'],'BLOCKED')
            raise Blocked('Music request refused: HTTP '+str(response.status_code)+'; paid retry remains disabled')
        pending=target.with_suffix('.pending.mp3');pending.write_bytes(response.content)
        media=_probe(pending)
        if not any(s.get('codec_type')=='audio' for s in media['streams']):
            raise RuntimeError('Music response contains no audio')
        pending.replace(target)
        receipt.update(status='COMPLETE',audio_sha256=digest(target),duration=float(media['format']['duration']))
        write(receipt_path,receipt);mark_music_outcome(policy,mission['mission_id'],'COMPLETE')
        write(root/'qa/music-content-gate.json',{'status':'REVIEW_REQUIRED','release_allowed':False,
            'audio_sha256':digest(target),'lyrics_sha256':fingerprint(mission['lyrics']),
            'note':'Composition generation completed; actual sung words, pronunciation, continuity and ending are not yet reviewed.',
            'automatic_paid_retry':False})
        return {'status':'COMPLETE','files':[str(target),str(receipt_path)],'reused':False,
                'estimated_music_credits':budget['estimated_credits'],'actual_music_credits':None,
                'additional_music_credits':None,'new_provider_requests':1,'base_additional_credits':0}
    except Blocked:raise
    except Exception as exc:
        receipt.update(status='OUTCOME_UNKNOWN',error_type=type(exc).__name__);write(receipt_path,receipt)
        mark_music_outcome(policy,mission['mission_id'],'OUTCOME_UNKNOWN')
        raise Blocked('Music outcome unknown; reconcile saved provider receipt before any further request') from None
