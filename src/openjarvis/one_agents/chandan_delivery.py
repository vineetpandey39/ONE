"""ECHO's explicit authorized delivery checkpoint for the owned Studio route.

The owned browser operator performs the upload when no isolated API binding is
configured. ECHO cannot mark delivery complete from a generated thumbnail or a
video ID alone: it consumes the verified, exact-package upload receipt.
"""
from pathlib import Path
import re
from . import origin_to_ovation as p

CHECKPOINT = 'authorized_channel_delivery'
CHANNEL = 'UClXpP8uPW7uSe0-APZBK0iw'


def package(path):
    manifest = p.read(path / 'mission.json')
    authorization = p.read(path / 'runtime/upload-authorization.json')
    files = {'master': path / 'production/master-v1/master.mp4',
             'thumbnail': path / 'production/master-v1/thumbnail.png',
             'caption': path / 'production/master-v1/captions.srt', 'seo': path / 'runtime/seo.json'}
    hashes = {key + '_sha256': p.digest(file) for key, file in files.items()}
    if (manifest.get('brand') != p.BRAND or manifest.get('mission_id') != path.name
            or manifest.get('upload_authorized') is not True
            or authorization.get('mission_id') != path.name
            or authorization.get('master_sha256') != hashes['master_sha256']
            or authorization.get('channel_id') != CHANNEL
            or authorization.get('visibility') != 'private'
            or not authorization.get('user_instruction')):
        raise ValueError('Explicit same-master private delivery authorization required')
    browser = manifest['browser']
    if (browser.get('owner') != 'origin-to-ovation-chandan-youtube'
            or Path(browser['profile_dir']).resolve() != (p.ROOT / 'chrome-profile').resolve()):
        raise ValueError('Owned CHANDAN browser required')
    from .chandan_release import editorial_ready
    if not editorial_ready(p.read(path / 'production/master-v1/technical-qc.json'),
                           p.read(path / 'runtime/editorial-qc.json'), hashes['master_sha256']):
        raise ValueError('Exact-master editorial and technical review required')
    review = p.read(path / 'runtime/package-review.json')
    if review.get('status') != 'passed' or not review.get('reviewer') or any(review.get(k) != v for k, v in hashes.items()):
        raise ValueError('Exact thumbnail, captions and SEO review required')
    seo = p.read(files['seo'])
    from .origin_to_ovation_seo import audit
    if seo.get('master_sha256') != hashes['master_sha256'] or audit(seo, manifest['subject']):
        raise ValueError('SEO gate failed or points to another master')
    return {'mission_id': path.name, 'channel_id': CHANNEL, 'visibility': 'private',
            'method': 'owned_profile_YouTube_Studio_UI', 'profile_dir': browser['profile_dir'],
            'files': {key: str(file) for key, file in files.items()}, **hashes}


def verify_receipt(path, request):
    receipt = p.read(path / 'runtime/upload-receipt.json')
    required = ('visibility_verified', 'channel_verified', 'thumbnail_verified', 'caption_verified',
                'metadata_verified', 'checks_complete')
    if (receipt.get('mission_id') != path.name or receipt.get('channel_id') != request['channel_id']
            or receipt.get('visibility') != 'private'
            or not re.fullmatch(r'[A-Za-z0-9_-]{11}', str(receipt.get('video_id', '')))
            or not all(receipt.get(key) is True for key in required)
            or any(receipt.get(key) != value for key, value in request.items() if key.endswith('_sha256'))):
        raise ValueError('Channel delivery is incomplete or receipt differs from the reviewed package')
    return receipt


def run(path):
    request = package(path)
    p.write(path / 'runtime/channel-delivery-request.json', request)
    if (path / 'runtime/upload-receipt.json').is_file():
        return {'status': 'delivered_private', 'upload': verify_receipt(path, request)}
    progress = path / 'runtime/upload-in-progress.json'
    existing = p.read(progress) if progress.is_file() else {}
    existing_id = existing.get('video_id')
    if existing_id and (not re.fullmatch(r'[A-Za-z0-9_-]{11}', str(existing_id))
            or any(existing.get(key) != request[key] for key in
                   ('mission_id', 'channel_id', 'master_sha256', 'visibility'))):
        raise ValueError('Saved upload progress differs from this mission, channel or master; inspect before uploading')
    return {'_blocked': True, 'status': 'owned_profile_upload_required', 'mission_id': path.name,
            'resume_video_id': existing_id,
            'blocked_reason': 'Owned Studio upload operator required; verify intended channel, upload or resume the saved video ID, attach reviewed metadata/thumbnail/captions, and save a verified private receipt. Do not create a duplicate.',
            'request': str(path / 'runtime/channel-delivery-request.json')}
