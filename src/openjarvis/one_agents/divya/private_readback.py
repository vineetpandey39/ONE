"""ECHO reads back exact private media metadata and remote thumbnail evidence."""
from pathlib import Path
from datetime import datetime,timezone
from urllib.request import urlopen,Request
from urllib.parse import urlparse
from .core import read,write,digest,Blocked
from .floor12 import CHANNEL

def verify_snippet(actual,expected,privacy="private"):
    snippet=actual.get('snippet',{});status=actual.get('status',{})
    if snippet.get('channelId')!=CHANNEL or status.get('privacyStatus')!=privacy:
        raise Blocked('Uploaded video channel/privacy mismatch')
    if (snippet.get('title')!=expected['recommended_title'] or snippet.get('description')!=expected['description']
        or set(snippet.get('tags',[]))!=set(expected['tags'])):
        raise Blocked('Remote private video does not match exact ECHO upload SEO')
    return {'channel_verified':True,'privacy_verified':True,'title_verified':True,'description_verified':True,'tags_verified':True}

def verify(root,expected_privacy="private",output_role="all"):
    from .publishing import client
    if output_role not in {'all','long','shorts'}:raise Blocked('Unsupported fixed readback role')
    if output_role=='shorts' and expected_privacy!='private':raise Blocked('Shorts-only readback is private-only; no public authorization')
    suffix='-'+output_role if output_role!='all' else ''
    root=Path(root);receipt=read(root/f'publishing/private-upload{suffix}-receipt.json')
    expected_ids={'long'} if output_role=='long' else ({'short-1','short-2'} if output_role=='shorts' else {'long','short-1','short-2'})
    if receipt.get('status')!='UPLOADED_PRIVATE' or {x.get('id') for x in receipt.get('items',[])}!=expected_ids or len(receipt.get('items',[]))!=len(expected_ids):
        raise Blocked('Exact role-bound private upload receipt required before readback')
    if expected_privacy not in {'private','public'}:raise Blocked('Unsupported verified visibility')
    if expected_privacy=='public':
        released=read(root/f'publishing/public-release{suffix}-receipt.json')
        if released.get('status')!=('PUBLISHED_LONG_PUBLIC' if output_role=='long' else 'PUBLISHED_PUBLIC') or {i['video_id'] for i in released['items']}!={i['video_id'] for i in receipt['items']}:
            raise Blocked('Exact completed public release receipt required')
    module,access,_,channel=client(root)
    if channel['id']!=CHANNEL:raise Blocked('Private readback account mismatch')
    ledger=module.ledger_load();rows=[]
    for item in receipt['items']:
        expected=read(root/f'publishing/upload-{item["id"]}.json');media=Path(expected['master'])
        if output_role=='shorts':
            expected_path=(root/f'edit/unbranded/part-{1 if item["id"]=="short-1" else 2}.mp4').resolve()
            if media.resolve()!=expected_path or expected.get('content_format')!='short_form' or expected.get('upload',{}).get('privacyStatus')!='private' or expected.get('upload',{}).get('publishAt'):
                raise Blocked('Short readback package target must be private unscheduled role-bound media')
        sha=digest(media);prior=ledger.get(sha) or {}
        if prior.get('video_id')!=item['video_id'] or sha!=item['master_sha256']:
            raise Blocked('Private upload source/ledger binding changed')
        if prior.get('thumbnail_set') is not True:raise Blocked('Custom thumbnail upload was not acknowledged as saved')
        actual=module._own_video(access,item['video_id']);checks=verify_snippet(actual,expected,expected_privacy)
        if output_role=='shorts' and actual.get('status',{}).get('publishAt'):raise Blocked('Private Short is unexpectedly scheduled')
        thumbnails=actual['snippet'].get('thumbnails') or {}
        if not thumbnails:raise Blocked('Remote thumbnail metadata missing')
        selected=max(thumbnails.values(),key=lambda t:int(t.get('width',0))*int(t.get('height',0)))
        url=selected['url'];parsed=urlparse(url)
        if parsed.scheme!='https' or not (parsed.hostname or '').endswith('.ytimg.com'):
            raise Blocked('Unexpected official thumbnail evidence host')
        target=root/f'publishing/remote-thumbnails/{item["id"]}.jpg';target.parent.mkdir(exist_ok=True)
        with urlopen(Request(url,headers={'User-Agent':'ONE-ECHO-private-readback'}),timeout=30) as response:
            target.write_bytes(response.read())
        from PIL import Image
        with Image.open(target) as image:dimensions=list(image.size)
        rows.append({**item,**checks,'visibility':expected_privacy,'watch_url':f'https://youtu.be/{item["video_id"]}',
            'expected_metadata':{k:expected[k] for k in ('recommended_title','description','tags')},
            'upload_body_sha256':digest(root/f'publishing/upload-{item["id"]}.json'),
            'thumbnail_upload_ack':True,'remote_thumbnail_url':url,'remote_thumbnail_path':str(target),
            'remote_thumbnail_sha256':digest(target),'remote_thumbnail_dimensions':dimensions,
            'thumbnail_visual_review':'PENDING_CODEX_INSPECTION'})
    result={'status':expected_privacy.upper()+'_CHANNEL_SEO_READBACK_VERIFIED','checked_at_utc':datetime.now(timezone.utc).isoformat(),
        'channel_id':CHANNEL,'items':rows,'uploaded':True,'published':expected_privacy=='public','public_release_authorized':expected_privacy=='public'}
    if output_role!='all':result['output_role']=output_role
    write(root/f'publishing/{expected_privacy}-upload{suffix}-readback.json',result);return result
