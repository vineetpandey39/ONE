"""One approved continuous Music attempt using our existing stored base.

Reuses the production vault resolver, API root, subscription-credit ledger and
single-attempt receipt contract. It never creates a new base or retries audio.
"""
from pathlib import Path
from .core import Blocked,read,fingerprint,require_review


def compose(root,config,mission,*,http_factory=None):
    if mission.get('brand') in {'divya','shloka_by_shloka'}:
        raise Blocked('DIVYA ElevenLabs music creation is retired; Suno is the sole creation route')
    from .providers import approved_music_budget,validate_strict_lyric_plan
    from .worker import scripture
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
    from .music_attempt import submit
    return submit(root,config,mission,payload,budget,
        receipt_path=root/'runtime/music-request.json',target=root/'audio/composition.mp3',
        receipt_fields={'architecture':'stored_base_conditioning_v1','base_song_id':base['song_id'],
            'base_reuse_additional_credits':0,'lyrics_sha256':fingerprint(mission['lyrics']),
            'bpm':mission['music_direction']['bpm'],'expected_duration_seconds':total/1000,
            'instrumental_breaks':sum(not r.get('lines') for r in mission['sections'])},
        http_factory=http_factory)
