"""Read and change the visibility of an exact YouTube outbox delivery."""

import re


def inspect(entry, uploader):
    leg = entry['legs']['youtube']
    ledger = uploader.ledger_load().get(entry['youtube']['sha']) or {}
    ids = {str(value) for value in (ledger.get('video_id'), leg.get('id'), leg.get('studio_video_id'),
                                    (leg.get('report') or {}).get('video_id')) if value}
    if not ids:
        return {'visibility': 'untracked', 'video_id': None}, None, None
    if len(ids) != 1 or not re.fullmatch(r'[A-Za-z0-9_-]{11}', next(iter(ids))):
        return {'visibility': 'unknown', 'video_id': None}, None, None
    video_id = ids.pop()
    try:
        access, _ = uploader.refresh_access(uploader.load_credentials())
        video = uploader._own_video(access, video_id)
    except Exception:
        # The uploader and OAuth client can raise provider errors with sensitive details.
        return {'visibility': 'unknown', 'video_id': video_id}, None, None
    if video.get('id') != video_id or video.get('snippet', {}).get('channelId') != entry['youtube']['channel']:
        return {'visibility': 'unknown', 'video_id': None}, None, None
    status = video.get('status') or {}
    privacy = status.get('privacyStatus')
    visibility = 'scheduled' if privacy == 'private' and status.get('publishAt') else privacy
    return {'visibility': visibility if visibility in ('public', 'private', 'unlisted', 'scheduled') else 'unknown',
            'video_id': video_id, 'title': video['snippet'].get('title'), 'publish_at': status.get('publishAt')}, access, status


def make_private(uploader, video_id, access, existing):
    # Omitting selfDeclaredMadeForKids and containsSyntheticMedia preserves their current values.
    # Other mutable status settings are sent back because YouTube may reset them when omitted.
    status = {key: existing[key] for key in ('license', 'embeddable', 'publicStatsViewable') if key in existing}
    status['privacyStatus'] = 'private'
    try:
        uploader._json('https://www.googleapis.com/youtube/v3/videos?part=status', method='PUT',
                       headers={'Authorization': f'Bearer {access}'}, data={'id': video_id, 'status': status})
    except Exception:
        # A transport error can arrive after the change. Always read back the same video.
        pass
    try:
        remote = uploader._own_video(access, video_id).get('status') or {}
    except Exception:
        return 'unknown'
    privacy = remote.get('privacyStatus')
    if privacy == 'private' and remote.get('publishAt'):
        return 'scheduled'
    return privacy if privacy in ('private', 'public', 'unlisted') else 'unknown'
