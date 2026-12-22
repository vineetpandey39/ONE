"""Channel-bound reuse of the existing authorized uploader client."""
import importlib.util,json,os
from pathlib import Path
from .core import read,write,digest,fingerprint,selected_music,require_review,Blocked
from .floor12 import CHANNEL


def require_subscribe_cta(master):
    """Block a long-form upload unless card, pointer click and bell audio are sealed.

    The CTA renderer writes the report beside the final master after replacing
    it in place. Hash binding prevents ECHO from uploading a pre-CTA export.
    Shorts deliberately do not pass through this gate.
    """
    master=Path(master)
    report_path=master.parent/'subscribe-overlay-report.json'
    if not report_path.is_file():
        raise Blocked('Long-form upload requires the subscribe card, mouse click and bell-sound report')
    report=read(report_path)
    placements=report.get('placements') or []
    if (report.get('policy')!='shloka-three-bell-click-v1' or len(placements)!=3
            or report.get('sound')!='bell-click-wobble-v1'
            or float(report.get('bell_click_offset_seconds') or 0)<=0
            or report.get('master_sha256')!=digest(master)):
        raise Blocked('Subscribe CTA report is stale or missing its three card/click/bell requirements')
    if any((p.get('asset') or {}).get('id')!='original-bell-click-animation' for p in placements):
        raise Blocked('Subscribe CTA mouse-hover/click animation is not the approved original asset')
    return {'policy':report['policy'],'count':3,'mouse_click':True,'bell_sound':True,
            'master_sha256':report['master_sha256']}

def client(root):
    # Disable optional host key-log pipes only; retain secure TLS verification.
    os.environ.pop("SSLKEYLOGFILE", None)
    config=read(root/'config.json')
    if config.get('channel_id')!=CHANNEL:
        raise Blocked('Publisher configuration is not bound to Shloka channel')
    spec=importlib.util.spec_from_file_location('shloka_bound_uploader',config['uploader_script'])
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    from openjarvis.one_agents.youtube_production import _lao_robot_config
    module.ROBOT_CONFIG=_lao_robot_config()
    module.EXPECTED_CHANNEL_ID=CHANNEL
    asset=config.get('credential_asset')
    if asset:
        value=module.resolve_vault_asset(asset,config['lao_folder_id'])
        credentials=json.loads(value['password'])
    else:
        refresh=Path(config.get('oauth_refresh_file') or '')
        if not refresh.is_file():
            policy=Path(config.get('autonomy_policy_path') or '')
            required=(read(policy).get('host',{}).get('required_files',[]) if policy.is_file() else [])
            refresh=next((Path(p) for p in required if str(p).endswith('oauth-refresh.json')),Path())
        if not refresh.is_file():
            raise Blocked('Shloka OAuth refresh reference missing; another channel token will not be borrowed.')
        credentials=read(refresh)
        if credentials.get('channel_id')!=CHANNEL:
            raise Blocked('Shloka OAuth refresh reference is bound to a different channel')
    # Reuse the installed uploader without changing its Sonia defaults on disk.
    module.load_credentials=lambda: dict(credentials)
    module.LEDGER=Path(root)/'runtime/youtube-upload-ledger.json'
    access,scopes=module.refresh_access(credentials)
    channel=module.verify_channel(access)
    # Never return credentials, access token or raw provider response to the queue.
    return module,access,scopes,channel


def verify_library_short_metadata(root, video_id):
    """ECHO must read back ARES metadata on the bound channel before release."""
    package=read(root/'publishing/seo.json')
    if package.get('source')!='youtube_shorts_library' or package.get('owner')!='ARES':
        raise Blocked('Official library Short requires an ARES package')
    m,access,_,_=client(root)
    video=m._json('https://www.googleapis.com/youtube/v3/videos?part=snippet,status&id='+video_id,
                  headers={'Authorization':'Bearer '+access})['items'][0]
    expected=package['shorts'][0];snippet=video['snippet']
    if (snippet['channelId']!=CHANNEL or snippet['title']!=expected['title']
            or snippet['description']!=expected['description']
            or set(snippet.get('tags',[]))!=set(expected['tags'])):
        raise Blocked('YouTube metadata differs from the approved ARES package')
    result={'owner':'ECHO','verified':True,'video_id':video_id,
            'privacy':video['status']['privacyStatus'],'package_sha256':digest(root/'publishing/seo.json')}
    write(root/'publishing/seo-readback.json',result)
    return result


def require_continuous_lyrics_release(root):
    """Block stitched songs and any release that bypassed the sung-word review."""
    root=Path(root)
    receipt=read(root/'runtime/music-request.json')
    if (receipt.get('assembled_from_parts') is True or receipt.get('parts')
            or 'section parts' in str(receipt.get('provider') or '').casefold()):
        raise Blocked('Independent verse generations cannot be released as one song; generate one continuous composition')
    mission=read(root/'mission.json')
    audio=selected_music(root)
    if not audio.is_file() or receipt.get('audio_sha256')!=digest(audio):
        raise Blocked('Completed continuous Music receipt does not match the provider recording')
    binding={'audio_sha256':digest(audio),'lyrics_sha256':fingerprint(mission['lyrics'])}
    review=require_review(root,'music-and-pronunciation',binding)
    if (review.get('pronunciation_verified') is not True
            or review.get('lyrics_match_verified') is not True):
        raise Blocked('Every written lyric occurrence and pronunciation must be approved before release')
    audit_path=root/'qa/sung-word-audit.json'
    if not audit_path.is_file() or read(audit_path).get('audio_sha256')!=digest(audio):
        raise Blocked('Hash-bound full-song sung-word audit is required before release')
    return {'architecture':'single_continuous_generation','audio_sha256':digest(audio),
            'lyrics_sha256':binding['lyrics_sha256']}


def require_private_review_source(root):
    """Permit Studio review of an exact owner-selected take, never public release."""
    root=Path(root)
    mission=read(root/'mission.json')
    planpath=root/'edit/v2/vocals-first-plan.json'
    if mission.get('native_image_review_required') is True and planpath.exists() and read(planpath).get('local_derivative_sources') is True:
        from .encoded_short_transport import require_current
        require_current(root)
    qa_path=root/'edit/unbranded/qa.json'
    qa=read(qa_path) if qa_path.is_file() else {}
    if qa.get('review_export') is not True:
        return require_continuous_lyrics_release(root)
    receipt=read(root/'runtime/music-request.json')
    audio=selected_music(root)
    if receipt.get('operation')=='generated_owner_approved_song':
        mission=read(root/'mission.json')
        review=require_review(root,'music-and-pronunciation',
            {'audio_sha256':digest(audio),'lyrics_sha256':fingerprint(mission['lyrics'])})
        if not all(review.get(k) is True for k in ('pronunciation_verified','lyrics_match_verified')):
            raise Blocked('Generated Suno take needs its exact owner listening approval')
    if (receipt.get('provider')!='Suno' or receipt.get('status')!='COMPLETE'
            or receipt.get('operation') not in {'reuse_owner_selected_existing_song','generated_owner_approved_song'}
            or receipt.get('owner_listening_approved') is not True
            or receipt.get('audio_sha256')!=digest(audio)
            or receipt.get('parts') or receipt.get('assembled_from_parts')):
        raise Blocked('Private review requires the exact owner-selected continuous Suno take')
    manifest=read(root/'edit/unbranded/scene-manifest.json')
    if manifest.get('source_music')!=digest(audio):
        raise Blocked('Private review render source differs from the chosen recording')
    for item in qa.get('outputs',[]):
        if item.get('full_decode')!='PASS' or digest(Path(item['path']))!=item.get('sha256'):
            raise Blocked('Private review export changed after decode QA')
    if len(qa.get('outputs',[]))!=3 or qa.get('public_release_allowed') is not False:
        raise Blocked('Private review requires three sealed exports and a public hold')
    return {'status':'PRIVATE_REVIEW_ONLY','audio_sha256':digest(audio),'public_release_allowed':False}


def _upload_role_items(items, output_role):
    if output_role not in {'all','long','shorts'}:raise Blocked('Unsupported fixed upload role')
    if output_role=='long':
        selected=[item for item in items if item.get('id')=='long']
        if len(selected)!=1:raise Blocked('Exactly one Long upload target required')
        return selected
    if output_role=='shorts':
        selected=[item for item in items if item.get('id') in {'short-1','short-2'}]
        if len(selected)!=2 or {x['id'] for x in selected}!={'short-1','short-2'}:raise Blocked('Exactly two distinct Short upload targets required')
        return selected
    return items

def require_short_subscribe_cta(movie):
    movie=Path(movie);receipt=movie.with_suffix('.subscribe.json')
    if not receipt.is_file():raise Blocked('Short upload needs its exact subscribe CTA receipt')
    report=read(receipt)
    if (report.get('master_sha256')!=digest(movie) or report.get('policy')!='shloka-short-bell-click-v1'
            or any(report.get(k) is not True for k in ('mouse_hover_click','bell_sound','source_audio_preserved'))):
        raise Blocked('Short CTA source, mouse/click/bell or original audio preservation is unverified')
    return report


def upload_private(root, *, private_upload_authorized=False, output_role='all'):
    """Upload the long video and two Shorts as PRIVATE, with resumable receipts.

    Public release is deliberately impossible here.  The caller must pass an
    explicit per-run private-upload authorization; pronunciation can therefore
    still be reviewed safely in Studio before any public action.
    """
    root=Path(root)
    _upload_role_items([],output_role) if output_role not in {'all','long','shorts'} else None
    if not private_upload_authorized:
        raise Blocked('Explicit private upload authorization is required')
    from .thumbnail_freshness import publication_gate
    publication_gate(root)
    from .release_quality import require_no_hold
    require_no_hold(root)
    require_private_review_source(root)
    package=read(root/'publishing/package.json')
    if package.get('privacy')!='private' or package.get('published') is not False:
        raise Blocked('Package is not locked to private review')
    seo=read(root/'publishing/seo.json')
    mission=read(root/'mission.json')
    devotion_label={
        'shiva':'शिव-नाम और ध्यान','vishnu':'विष्णु-नाम और ध्यान',
        'krishna':'कृष्ण-नाम और ध्यान','hanuman':'हनुमान-नाम और ध्यान',
        'durga':'माता-नाम और ध्यान','lakshmi':'लक्ष्मी-नाम और ध्यान',
    }.get(str(mission.get('deity') or '').casefold(),'भक्ति और ध्यान')
    module,_,_,channel=client(root)
    if channel.get('id')!=CHANNEL:
        raise Blocked('Authenticated upload channel mismatch')
    upload={'privacyStatus':'private','categoryId':'10','defaultLanguage':'hi',
            'defaultAudioLanguage':'hi','selfDeclaredMadeForKids':False}
    items=[{
        'id':'long','master':root/'edit/unbranded/master.mp4',
        'thumbnail':root/'publishing/thumbnails/thumbnail-golden-blue-v2.jpg',
        'caption':root/'edit/unbranded/lyrics.hi.srt','title':seo['title'],
        'description':seo['description'],'tags':seo['tags'],'content_format':'long_form'}]
    for index,short in enumerate(seo['shorts'],1):
        items.append({'id':f'short-{index}','master':root/f'edit/unbranded/part-{index}.mp4',
            'thumbnail':root/f'publishing/thumbnails/short-{index}-thumbnail-golden-blue-v2.jpg',
            'caption':None,'title':short['title'],'description':short['description'],
            'tags':short['tags'],'content_format':'short_form'})
    items=_upload_role_items(items,output_role)
    if output_role=='shorts':
        for item in items:require_short_subscribe_cta(item['master'])
    else:require_subscribe_cta(items[0]['master'])
    reports=[];long_id=''
    for item in items:
        if long_id:
            item['description']=item['description'].replace(
                'https://www.youtube.com/@shlokabyshloka/videos',f'https://youtu.be/{long_id}')
        for path in (item['master'],item['thumbnail']):
            if not path.is_file():raise Blocked(f'Upload artifact missing: {path.name}')
        pkg={'brand':'shloka_by_shloka','channel_id':CHANNEL,'master':str(item['master']),
             'recommended_title':item['title'],'description':item['description'],'tags':item['tags'],
             'language':'hi','content_format':item['content_format'],'upload':upload,
             'contains_synthetic_media':True,'public_publish_authorized':False}
        pkg_path=root/f'publishing/upload-{item["id"]}.json';write(pkg_path,pkg)
        sha=module.file_sha256(item['master']);prior=module.ledger_load().get(sha) or {}
        if output_role=='shorts' and prior.get('video_id'):
            prior_remote=module._own_video(module.refresh_access(module.load_credentials())[0],prior['video_id'])
            if prior_remote.get('snippet',{}).get('channelId')!=CHANNEL or prior_remote.get('status',{}).get('privacyStatus')!='private' or prior_remote.get('status',{}).get('publishAt'):
                raise Blocked('Short resume must already be private and unscheduled; public videos will not be changed')
        # This isolated client instance serves only this bound mission. Shorts
        # have no chapters; retain every other shared uploader validation.
        chapter_validator=module.validate_chapters
        if item['content_format']=='short_form':
            module.validate_chapters=lambda description: []
        try:
            report=module.run(pkg_path,video=item['master'],thumbnail=item['thumbnail'],
                caption=item['caption'],caption_language='hi',synthetic='yes',execute=True,
                finish=bool(prior.get('video_id')),post_comment=False)
        finally:
            module.validate_chapters=chapter_validator
        video_id=report.get('video_id') or prior.get('video_id')
        actual=module._own_video(module.refresh_access(module.load_credentials())[0],video_id)
        if (actual.get('snippet',{}).get('channelId')!=CHANNEL or
                actual.get('status',{}).get('privacyStatus')!='private' or
                (output_role=='shorts' and actual.get('status',{}).get('publishAt'))):
            raise Blocked('Remote private/channel verification failed')
        safe={'id':item['id'],'video_id':video_id,'studio_url':f'https://studio.youtube.com/video/{video_id}/edit',
              'visibility':'private','channel_id':CHANNEL,'master_sha256':digest(item['master']),
              'thumbnail_set':bool(report.get('thumbnail_set') or prior.get('thumbnail_set')),
              'caption_hi':bool(report.get('caption') or prior.get('caption_hi')),
              'processing':report.get('delivery_verification',{}).get('processing_status')}
        reports.append(safe)
        if item['id']=='long':long_id=video_id
    receipt={'status':'UPLOADED_PRIVATE','channel_id':CHANNEL,'items':reports,
             'public_publish_authorized':False,'pronunciation_review':'PENDING',
             'additional_music_credits':0}
    if output_role!='all':receipt['output_role']=output_role
    suffix='-'+output_role if output_role!='all' else ''
    write(root/f'publishing/private-upload{suffix}-receipt.json',receipt)
    return receipt


def release_public(root, *, public_release_authorized=False):
    """Idempotently release only the three hash-bound private review uploads."""
    root=Path(root)
    if not public_release_authorized:
        raise Blocked('Explicit public release authorization is required')
    from .release_quality import require_no_hold
    require_no_hold(root)
    require_continuous_lyrics_release(root)
    receipt=read(root/'publishing/private-upload-receipt.json')
    items=receipt.get('items') or []
    if receipt.get('status')!='UPLOADED_PRIVATE' or len(items)!=3:
        raise Blocked('Complete three-item private upload receipt is required')
    expected={'long','short-1','short-2'}
    if {item.get('id') for item in items}!=expected:
        raise Blocked('Private receipt does not identify the expected long video and two Shorts')
    module,access,scopes,channel=client(root)
    force_ssl='https://www.googleapis.com/auth/youtube.force-ssl'
    if channel.get('id')!=CHANNEL or force_ssl not in scopes:
        raise Blocked('Public release needs the verified Shloka channel and youtube.force-ssl scope')
    auth={'Authorization':'Bearer '+access};released=[]
    for item in items:
        video_id=item['video_id']
        data=module._json('https://www.googleapis.com/youtube/v3/videos?part=snippet,status,processingDetails&id='+video_id,headers=auth)
        current=(data.get('items') or [None])[0]
        if not current or current.get('snippet',{}).get('channelId')!=CHANNEL:
            raise Blocked(f'Public release target {video_id} is missing or belongs to another channel')
        if current.get('processingDetails',{}).get('processingStatus')!='succeeded':
            raise Blocked(f'Public release target {video_id} has not finished processing')
        status=current.get('status') or {};before=status.get('privacyStatus')
        if before not in {'private','public'}:
            raise Blocked(f'Unexpected visibility for {video_id}: {before}')
        if before!='public':
            mutable={key:status[key] for key in ('license','embeddable','publicStatsViewable','selfDeclaredMadeForKids','containsSyntheticMedia') if key in status}
            mutable['privacyStatus']='public'
            module._json('https://www.googleapis.com/youtube/v3/videos?part=status',headers=auth,
                         method='PUT',data={'id':video_id,'status':mutable})
        verified=module._json('https://www.googleapis.com/youtube/v3/videos?part=snippet,status&id='+video_id,headers=auth)
        actual=(verified.get('items') or [None])[0]
        if (not actual or actual.get('snippet',{}).get('channelId')!=CHANNEL or
                actual.get('status',{}).get('privacyStatus')!='public'):
            raise Blocked(f'Public visibility verification failed for {video_id}')
        released.append({'id':item['id'],'video_id':video_id,'visibility':'public',
                         'url':f'https://youtu.be/{video_id}','channel_id':CHANNEL,
                         'master_sha256':item['master_sha256']})
    result={'status':'PUBLISHED_PUBLIC','channel_id':CHANNEL,'items':released,
            'public_release_authorized':True,'additional_music_credits':0}
    write(root/'publishing/public-release-receipt.json',result)
    return result

def preflight(root):
    from .release_quality import require_no_hold
    require_no_hold(root)
    seo=read(root/'publishing/youtube-seo-package.json')
    if seo.get('owner')!='ARES' or 'ECHO' not in seo.get('handoff',''):
        raise Blocked('ECHO requires the shared ARES SEO handoff')
    if not seo.get('description_audit',{}).get('ok') or not seo.get('seo_strategy_audit',{}).get('ok'):
        raise Blocked('ECHO rejected the ARES SEO audit')
    if seo.get('channel_id')!=CHANNEL:
        raise Blocked('ARES package channel mismatch')
    _,_,scopes,channel=client(root)
    result={'status':'CHANNEL_VERIFIED','channel_id':channel['id'],
            'upload_scope':'https://www.googleapis.com/auth/youtube.upload' in scopes,
            'public_release_authorized':False,'published':False}
    write(root/'runtime/publisher-preflight.json',result)
    return result

def analytics(root):
    module,access,_,channel=client(root)
    data=module._json('https://www.googleapis.com/youtube/v3/channels?part=statistics&id='+CHANNEL,
                     headers={'Authorization':'Bearer '+access})
    item=(data.get('items') or [{}])[0]
    if item.get('id')!=CHANNEL:raise Blocked('Analytics channel mismatch')
    result={'status':'COMPLETE','channel_id':channel['id'],'statistics':item.get('statistics',{}),
            'scope':'Lifetime public channel counters; not retention or real-time Studio metrics'}
    write(root/'runtime/channel-statistics.json',result)
    return result


def refresh_thumbnails(root):
    """Reapply exact mission covers to the three existing uploads; never insert."""
    root=Path(root)
    from .thumbnail_freshness import publication_gate
    publication_gate(root)
    receipt=read(root/'publishing/private-upload-receipt.json')
    manifest=read(root/'publishing/thumbnails/golden-blue-thumbnail-manifest.json')
    hashes={Path(row['path']).name:row['sha256'] for row in manifest['outputs']}
    module,access,_,_=client(root);rows=[]
    for item in receipt['items']:
        name=('thumbnail-golden-blue-v2.jpg' if item['id']=='long' else item['id']+'-thumbnail-golden-blue-v2.jpg')
        cover=root/'publishing/thumbnails'/name
        if digest(cover)!=hashes[name]:raise Blocked('Thumbnail manifest hash changed')
        current=module._own_video(access,item['video_id'])
        if current['snippet']['channelId']!=CHANNEL:raise Blocked('Thumbnail target channel mismatch')
        module.set_thumbnail(access,item['video_id'],module.prepare_thumbnail(cover))
        rows.append({'id':item['id'],'video_id':item['video_id'],'sha256':digest(cover),'saved':True})
    result={'status':'THUMBNAILS_SAVED','items':rows,'channel_id':CHANNEL}
    write(root/'publishing/thumbnail-refresh-receipt.json',result)
    return result
