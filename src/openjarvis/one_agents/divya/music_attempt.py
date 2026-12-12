"""Shared one-request Music transport; failed or unknown requests never retry."""
from pathlib import Path
import time
from .core import Blocked, read, write, digest, fingerprint


def submit(root, config, mission, payload, budget, *, receipt_path, target,
           reservation_id=None, receipt_fields=None, gate_path=None, http_factory=None):
    if mission.get('brand') in {'divya','shloka_by_shloka'}:
        raise Blocked('DIVYA ElevenLabs music creation is retired; Suno is the sole creation route')
    from .providers import vault_key
    from .autonomy import load_policy, reserve_music_credits, mark_music_outcome
    from openjarvis.speech.elevenlabs_tts import _API_ROOT
    from openjarvis.one_agents.chandan_render import _probe
    root=Path(root);receipt_path=Path(receipt_path);target=Path(target)
    if receipt_path.exists():
        prior=read(receipt_path)
        if (prior.get('status')=='COMPLETE' and prior.get('request_sha256')==fingerprint(payload)
                and target.is_file() and digest(target)==prior.get('audio_sha256')):
            return {'status':'COMPLETE','files':[str(target),str(receipt_path)],'reused':True,
                    'additional_music_credits':0,'new_provider_requests':0}
        raise Blocked('Existing Music attempt must be reconciled; no automatic retry')
    if target.exists() or target.with_suffix('.pending.mp3').exists():
        raise Blocked('Existing audio without a request receipt; do not replace or spend again')
    hold=config.get('music_generation_hold')
    if hold:
        raise Blocked('Music generation held pending diagnosis; no provider request: '+str(hold))
    release_hold=root/'reviews/release-hold.json'
    if release_hold.exists() and read(release_hold).get('active') is True:
        raise Blocked('Mission has an active rejection/release hold; no new Music spending')
    key=vault_key(config)
    policy=load_policy(Path(config['autonomy_policy_path']))
    reservation_id=reservation_id or mission['mission_id']
    reservation=reserve_music_credits(policy,reservation_id,budget['estimated_credits'])
    receipt={'status':'SUBMITTING','provider':'ElevenLabs Music','request_sha256':fingerprint(payload),
             'provider_request_count':1,'automatic_paid_retry':False,'started_at':time.time(),
             'credit_reservation':reservation,'estimated_credits':budget['estimated_credits'],
             'maximum_credits':budget['maximum_credits'],'actual_credits':None,
             **(receipt_fields or {})}
    write(receipt_path,receipt)
    if http_factory is None:
        import httpx
        http_factory=httpx.Client
    try:
        target.parent.mkdir(parents=True,exist_ok=True)
        with http_factory(timeout=900) as client:
            response=client.post(_API_ROOT+'/music',params={'output_format':'mp3_48000_192'},
                headers={'xi-api-key':key,'accept':'audio/mpeg'},json=payload)
        receipt.update(http_status=response.status_code,song_id=response.headers.get('song-id'))
        if not response.is_success:
            receipt['status']='BLOCKED';write(receipt_path,receipt)
            mark_music_outcome(policy,reservation_id,'BLOCKED')
            raise Blocked('Music request refused: HTTP '+str(response.status_code)+'; paid retry remains disabled')
        pending=target.with_suffix('.pending.mp3');pending.write_bytes(response.content)
        media=_probe(pending)
        if not any(s.get('codec_type')=='audio' for s in media['streams']):
            raise RuntimeError('Music response contains no audio')
        pending.replace(target)
        receipt.update(status='COMPLETE',audio_sha256=digest(target),duration=float(media['format']['duration']))
        write(receipt_path,receipt);mark_music_outcome(policy,reservation_id,'COMPLETE')
        write(gate_path or root/'qa/music-content-gate.json',{'status':'REVIEW_REQUIRED','release_allowed':False,
            'audio_sha256':digest(target),'lyrics_sha256':receipt.get('lyrics_sha256'),
            'note':'Actual sung words, pronunciation, continuity and ending require listening review.',
            'automatic_paid_retry':False})
        return {'status':'COMPLETE','files':[str(target),str(receipt_path)],'reused':False,
                'estimated_music_credits':budget['estimated_credits'],'actual_music_credits':None,
                'additional_music_credits':None,'new_provider_requests':1,'base_additional_credits':0}
    except Blocked:
        raise
    except Exception as exc:
        receipt.update(status='OUTCOME_UNKNOWN',error_type=type(exc).__name__);write(receipt_path,receipt)
        mark_music_outcome(policy,reservation_id,'OUTCOME_UNKNOWN')
        raise Blocked('Music outcome unknown; reconcile saved provider receipt before any further request') from None
