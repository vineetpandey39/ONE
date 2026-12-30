"""Sonia long-form artwork contract, shared by packaging, ONE and release."""
import hashlib
import io
import json
import time
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import urlopen

from PIL import Image, ImageChops, ImageStat, ImageOps

CHANNEL = 'UCyqSprXlCEpBXMQRdkstLqA'


def read(path):
    return Path(path).read_text(encoding='utf8')


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def require(package, selected=None):
    package = Path(package)
    root = package.resolve().parent.parent
    folder = root / 'thumbnail'
    final = folder / 'final.png'
    if not final.is_file() or final.resolve().parent != root / 'thumbnail':
        raise ValueError('no final thumbnail in thumbnail/ (ARES must produce one)')
    if selected is not None and Path(selected).resolve() != final.resolve():
        raise ValueError('thumbnail must be the approved final.png')
    try:
        receipt = json.loads(read(folder / 'thumbnail-receipt.json'))
    except (OSError, ValueError) as exc:
        raise ValueError('thumbnail approval receipt unavailable') from exc
    if not isinstance(receipt, dict) or receipt.get('ok') is not True:
        raise ValueError('thumbnail approval failed')
    if Path(receipt.get('path') or '').resolve() != final.resolve():
        raise ValueError('thumbnail approval path mismatch')
    actual = digest(final)
    expected = receipt.get('sha256')
    if receipt.get('source') != 'editorial_approval':
        review = receipt.get('visual_review') or {}
        winner = next((v for v in receipt.get('variants',[]) if v.get('variant') == receipt.get('winner')
                       and v.get('ok') is True and v.get('source') != 'local_fallback'), None)
        if not winner or not receipt.get('winner') or review.get('eligible') is not True:
            raise ValueError('thumbnail has no eligible reviewed winner')
        expected = review.get('image_sha256')
    if not expected or actual != expected:
        raise ValueError('thumbnail changed after approval')
    pkg=json.loads(read(package))
    sonia = pkg.get('brand')=='sonia_travel_vlogs' and pkg.get('content_format','long_form')=='long_form'
    if sonia and receipt.get('source')=='editorial_approval':
        from .ares_thumbnail import valid_editorial_approval
        if valid_editorial_approval(root)!=receipt or not receipt.get('approved_by'):
            raise ValueError('Missing explicit editorial approval')
    elif sonia:
        from . import yatra_art_plan as art, yatra_full_art, ares_thumbnail, sonia_thumbnail_review
        try:
            variants=pkg['thumbnail']['variants']
            proof=art.validate_strategy(root,pkg,variants)
            attempts=receipt['variants']
            if (receipt.get('creative_bible')!=art.bible.VERSION or receipt.get('plan_hash')!=proof
                    or receipt.get('thumbnail_plan')!=variants[0]['plan_key'] or len(attempts)!=4
                    or len({r['lao_job'] for r in attempts if r.get('lao_job')})!=4
                    or review.get('policy')!=sonia_thumbnail_review.VERSION or review.get('hook_contract_passed') is not True
                    or not winner.get('qc',{}).get('ok') or review!=winner.get('visual_review')
                    or review.get('hand_contract_passed') is not True or not winner.get('retouch',{}).get('pixel_qc',{}).get('verified')
                    or winner['text']!=variants[0]['text'] or receipt.get('winning_hook')!=winner['text']
                    or digest(Path(winner['path']))!=actual):
                raise ValueError('Incomplete ARES approval or winning hook mismatch')
            for i,(row,v) in enumerate(zip(attempts,variants),1):
                base=folder/f'variant-{i}-base.png'
                prompt,words=yatra_full_art.brief(pkg,v,v['left_usp'],row['variety'],row['layout'],i-1,
                    art.scenes(root),row['style']==ares_thumbnail.BLACK_DUAL_COLOUR_STYLE)
                if (row.get('prompt_hash')!=hashlib.sha256(prompt.encode()).hexdigest()
                        or row.get('rendered_text')!=words or row.get('story_visual')!=v['left_usp']
                        or row.get('prompt_source')!='yatra_full_art' or row.get('plan_hash')!=proof
                        or row['text']!=v['text'] or row.get('art_reference')!=v['art_reference']
                        or not row.get('prompt_hash') or base.resolve().parent!=folder or digest(base)!=row['base_hash']):
                    raise ValueError('Unbound ChatGPT artwork')
        except (KeyError,TypeError,IndexError,OSError,AttributeError) as exc:
            raise ValueError('Missing four-phase ARES evidence') from exc
    with Image.open(final) as image:
        if image.width < 640 or abs(image.width / image.height - 16/9) > .02:
            raise ValueError('invalid long-form thumbnail dimensions')
        image.verify()
    return final


def fetch(url):
    parsed = urlsplit(url)
    if parsed.scheme != 'https' or not (parsed.hostname or '').endswith('.ytimg.com') or parsed.username:
        raise ValueError('unexpected YouTube thumbnail origin')
    with urlopen(url, timeout=12) as response:
        return response.read(5_000_000)


def compare(final, body):
    with Image.open(io.BytesIO(body)) as remote, Image.open(final) as target:
        if remote.width < 320:
            raise ValueError('thumbnail readback too small')
        def sample(image):
            return ImageOps.fit(image.convert('RGB'), (160,90), method=Image.Resampling.LANCZOS)
        delta = ImageChops.difference(sample(remote), sample(target))
        return sum(ImageStat.Stat(delta).mean)/3


def verify(package, video_id, lookup, *, attempts=5):
    package = Path(package)
    final = require(package)
    expected = digest(final)
    reason = 'no image'
    for attempt in range(attempts):
        if attempt:
            time.sleep(min(2**attempt, 12))
        row = lookup(video_id)
        snippet = row.get('snippet', {})
        if row.get('id') != video_id or snippet.get('channelId') != CHANNEL:
            raise ValueError('thumbnail readback video/channel mismatch')
        thumbs = snippet.get('thumbnails', {})
        key = next((k for k in ('maxres','standard','high','medium') if thumbs.get(k,{}).get('url')), None)
        if not key:
            continue
        try:
            body = fetch(thumbs[key]['url'])
            error = compare(final, body)
        except (OSError, ValueError) as exc:
            reason = type(exc).__name__
            continue
        if error > 14:
            reason = 'different image'
            continue
        if digest(require(package)) != expected:
            raise ValueError('thumbnail changed during readback')
        proof = dict(video_id=video_id, channel_id=CHANNEL, thumbnail_sha256=expected,
                     remote_sha256=hashlib.sha256(body).hexdigest(), size=key,
                     mae=round(error,3), verified=True, checked_at=time.time())
        path = package.parent / 'thumbnail-readback.json'
        path.write_text(json.dumps(proof,indent=2),encoding='utf8')
        return proof
    raise RuntimeError('thumbnail verification pending on existing video: '+reason)


def release_check(video_id, ledger, lookup):
    rows = [r for r in ledger.values() if r.get('video_id') == video_id]
    if len(rows) != 1 or not rows[0].get('package'):
        raise ValueError('public release needs a unique ledger package')
    package = Path(rows[0]['package'])
    if json.loads(read(package)).get('content_format') == 'youtube_short':
        return
    return verify(package, video_id, lookup, attempts=1)


def report_gate(payload):
    """A completed ECHO job is evidence to read, never authority to send."""
    package = Path(payload['package'])
    delivery = payload.get('delivery_verification') or {}
    if (delivery.get('verified') is not True or delivery.get('channel_id') != CHANNEL
            or delivery.get('privacy_status') != 'private' or delivery.get('processing_status') != 'succeeded'
            or not delivery.get('video_id')):
        raise ValueError('Missing verified private Sonia delivery')
    proof = json.loads(read(package.parent / 'thumbnail-readback.json'))
    if (proof.get('verified') is not True or proof.get('channel_id') != CHANNEL
            or proof.get('video_id') != delivery['video_id']
            or proof.get('thumbnail_sha256') != digest(require(package))):
        raise ValueError('Thumbnail proof does not match ECHO delivery')
    return dict(status='uploaded_private', video_id=delivery['video_id'],
                studio_url='https://studio.youtube.com/video/'+delivery['video_id']+'/edit',
                thumbnail_readback=proof, cleanup=payload.get('storage_cleanup') or {})
