"""Keep local technical success separate from accepted content and remote saves."""
from .core import read, digest, Blocked


def require_music_content_review(root):
    """A new composition receipt is not proof that its sung words are correct.

    Legacy exports without this gate keep their existing review route. New
    conditioned tracks bind the actual recording to a listening review before
    final rendering; visual proofs may still be prepared independently.
    """
    gate_path=root/'qa/music-content-gate.json'
    if not gate_path.exists():
        return
    from .core import selected_music, fingerprint, require_review
    source=selected_music(root);gate=read(gate_path)
    if gate.get('audio_sha256')!=digest(source):
        raise Blocked('Sung-word QA gate belongs to a different recording')
    mission=read(root/'mission.json')
    binding={'audio_sha256':digest(source),'lyrics_sha256':fingerprint(mission['lyrics'])}
    try:
        review=require_review(root,'music-and-pronunciation',binding)
    except (Blocked,FileNotFoundError) as exc:
        raise Blocked('Actual sung words and pronunciation require review before final rendering; no automatic paid retry') from exc
    if not all(review.get(k) is True for k in ('pronunciation_verified','lyrics_match_verified')):
        raise Blocked('Sung-word and pronunciation review is incomplete')


def require_no_hold(root):
    path = root / 'reviews/release-hold.json'
    if path.exists() and read(path).get('active') is not False:
        raise Blocked('User rejected this production; release hold must be resolved before rendering or packaging')


def remote_status(root):
    """A prepared asset is never evidence of a saved YouTube change."""
    receipt = root / 'publishing/remote-verification.json'
    if not receipt.exists():
        return {'status': 'UNVERIFIED', 'reason': 'No saved Studio/API readback receipt'}
    r = read(receipt)
    seo = read(root / 'publishing/seo.json')
    expected = {'title': seo['title'], 'description': seo['description'], 'tags': seo['tags']}
    if (r.get('channel_id') != seo['channel_id'] or not r.get('video_id')
            or not r.get('verified_at') or not r.get('readback_evidence')
            or r.get('observed_metadata') != expected
            or r.get('seo_sha256') != digest(root / 'publishing/seo.json')):
        return {'status': 'UNVERIFIED', 'reason': 'Missing, changed or mismatched metadata readback'}
    thumb = root / 'publishing/thumbnails/thumbnail-golden-blue-v2.jpg'
    if (not thumb.exists() or r.get('thumbnail_sha256') != digest(thumb)
            or not r.get('thumbnail_readback_evidence') or r.get('thumbnail_visually_verified') is not True):
        return {'status': 'UNVERIFIED', 'reason': 'Thumbnail save not visually verified'}
    return {'status': 'SAVED_VERIFIED', 'video_id': r['video_id'],
            'verified_at': r['verified_at'], 'scope': 'Long-form metadata and thumbnail only; not publication'}
