"""Explicitly approved 45–60 second singing test, isolated from full-song approval."""
from pathlib import Path
from .core import Blocked, read, fingerprint, require_review


def validate(root, mission):
    """Bind one continuous composition to exactly eight contiguous full-draft lines."""
    root=Path(root)
    spec=read(root/'review-package/pilot-spec.json')
    payload=read(root/'review-package/pilot-music-request.json')
    full=mission.get('lyrics') or []
    indices=spec.get('source_line_indices')
    if (not isinstance(indices,list) or len(indices)!=8
            or any(type(i) is not int for i in indices)
            or indices!=list(range(indices[0],indices[0]+8))
            or indices[0]<0 or indices[-1]>=len(full)):
        raise Blocked('Pilot requires exactly eight contiguous source line indices')
    lines=[full[i] for i in indices]
    if (spec.get('pilot_lines')!=lines or any(not isinstance(line,str) or not line.strip() for line in lines)
            or spec.get('full_lyrics_sha256')!=fingerprint(full)):
        raise Blocked('Pilot subset or full lyrics hash is stale')
    if (payload.get('model_id')!='music_v2_5'
            or set(payload)-{'model_id','composition_plan','store_for_inpainting','seed'}):
        raise Blocked('Pilot requires the reviewed Music v2.5 composition payload')
    plan=payload.get('composition_plan') or {}
    chunks=plan.get('chunks') or []
    if set(plan)!={'chunks'} or not 1<=len(chunks)<=4 or any(not isinstance(c,dict) for c in chunks):
        raise Blocked('Pilot must be one continuous mini-composition, not separate verse requests')
    duration=0;requested_lines=[]
    for chunk in chunks:
        if set(chunk)-{'text','duration_ms','positive_styles','negative_styles','context_adherence'}:
            raise Blocked('Pilot chunk contains unsupported fields or conditioning')
        size=chunk.get('duration_ms')
        if type(size) is not int or not 3000<=size<=120000:
            raise Blocked('Pilot chunk duration is invalid')
        duration+=size
        text=chunk.get('text')
        if not isinstance(text,str):raise Blocked('Pilot chunk requires exact lyric text')
        rows=text.splitlines()
        # music_bible.chunk_text supplies a section header and this exact instrumental cue.
        if rows and rows[0].startswith('[') and rows[0].endswith(']'):
            rows=rows[1:]
        if rows==['{instrumental break; no vocals; continue the same song}']:
            continue
        requested_lines.extend(rows)
    if not 45000<=duration<=60000:
        raise Blocked('Pilot duration must be 45–60 seconds maximum')
    if requested_lines!=lines:
        raise Blocked('Pilot request must contain only the exact eight contiguous lyrics')
    estimate=spec.get('estimated_credits')
    if type(estimate) is not int or estimate<=0:
        raise Blocked('Exact pilot Music credit estimate is required')
    return payload,{'pilot_lines':lines,'full_lyrics_sha256':fingerprint(full)},estimate,duration


def compose(root, config, mission, *, http_factory=None):
    if mission.get('brand') in {'divya','shloka_by_shloka'}:
        raise Blocked('DIVYA ElevenLabs music creation is retired; Suno is the sole creation route')
    root=Path(root)
    payload,binding,estimate,duration=validate(root,mission)
    require_review(root,'pilot-lyrics',binding)
    review=require_review(root,'pilot-music-spend-and-rights',payload)
    if (review.get('billing_mode')!='subscription_credits'
            or type(review.get('attempts_authorized')) is not int or review['attempts_authorized']!=1):
        raise Blocked('One subscription-credit pilot attempt must be explicitly authorized')
    if review.get('commercial_music_rights_confirmed') is not True or not review.get('rights_evidence'):
        raise Blocked('Pilot commercial Music rights evidence required')
    maximum=review.get('maximum_credits')
    if type(maximum) is not int or maximum<=0 or estimate>maximum:
        raise Blocked('Pilot request exceeds or lacks exact approved subscription credits')
    # The approved payload defines duration; estimate must not silently change after approval.
    if review.get('estimated_credits')!=estimate:
        raise Blocked('Pilot credit estimate must match the separate spend approval')
    from .music_attempt import submit
    result=submit(root,config,mission,payload,{'estimated_credits':estimate,'maximum_credits':maximum},
        receipt_path=root/'runtime/pilot-music-request.json',target=root/'audio/pilot-v1.mp3',
        reservation_id=mission['mission_id']+':music_pilot:v1',
        receipt_fields={'architecture':'singing_pilot_v1','lyrics_sha256':fingerprint(binding['pilot_lines']),
            'full_lyrics_sha256':binding['full_lyrics_sha256'],'pilot_lines':binding['pilot_lines'],
            'expected_duration_seconds':duration/1000,'full_song_approved':False},
        gate_path=root/'qa/pilot-music-content-gate.json',http_factory=http_factory)
    result.update(pilot=True,full_song_approved=False)
    return result
