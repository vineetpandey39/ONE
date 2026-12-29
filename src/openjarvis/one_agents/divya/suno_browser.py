"""Suno UI adapter, executed by the existing LAO browser owner/lease.

Only ordinary rendered controls are used. No private endpoints, auth copying,
provider fallback, or repeated Create after an uncertain result.
"""
from pathlib import Path
from urllib.parse import urlsplit
import re,time
from .core import Blocked,read,write,fingerprint,require_review,digest
from . import suno_quota
from .suno_music import request,SETTINGS
from .suno_create_guard import require_automatic_create_allowed

SELECTOR_VERSION='suno-composer-2026-12-13-v1'
SELECTOR_CONTRACT={
    'account':'a filtered by exact visible authorized handle (avatar alt text ignored)',
    'model':'button, accessible name <model> Model, exact',
    'advanced':'tab, accessible name Advanced, aria-selected=true',
    'lyrics':'[contenteditable="true"][aria-label="Lyrics editor"]',
    'styles':'label Styles, exact',
    'title':'placeholder Song Title (Optional), exact',
    'options':'button, accessible name beginning More Options, aria-expanded',
    'gender':'button, accessible name Male/Female, selected state readback',
    'duration_max_personalize':'label ancestor with exactly two native radio inputs; check value and is_checked',
    'weirdness_style_influence':'input[type="text"][aria-label="<label>"]; exact input_value',
    'variety':'combobox, accessible name Variety; visible Normal readback',
    'paid_plan':'link, accessible name Upgrade to Platinum, exact',
    'create':'button, accessible name Create song, exact; one-click receipt required',
    'song_links':'a[href*="/song/"]',
}

def _capture_controls(page,root):
    target=root/'runtime/suno-selector-contract.json'
    controls=page.locator('a,button,input,textarea,[contenteditable="true"],[role="tab"],[role="combobox"]').evaluate_all('''els=>els.filter(e=>e.getClientRects().length || (e.tagName==='INPUT' && e.type==='radio')).map(e=>({tag:e.tagName,role:e.getAttribute('role'),text:e.innerText?.trim().slice(0,100),aria:e.getAttribute('aria-label'),placeholder:e.getAttribute('placeholder'),expanded:e.getAttribute('aria-expanded'),selected:e.getAttribute('aria-selected'),pressed:e.getAttribute('aria-pressed'),checked:e.getAttribute('aria-checked'),state:e.getAttribute('data-state'),type:e.getAttribute('type'),name:e.getAttribute('name'),value:e.tagName==='INPUT'?e.value:null,native_checked:e.tagName==='INPUT'?e.checked:null,visible:!!e.getClientRects().length}))''')
    write(target,{'version':SELECTOR_VERSION,'url':page.url,'adapter_sha256':digest(Path(__file__)),
        'selectors':SELECTOR_CONTRACT,'controls':controls,'create_clicked':False,'new_provider_requests':0})
    return target

def _selected(control):
    return (any(control.get_attribute(a)=='true' for a in ('aria-pressed','aria-checked'))
            or control.get_attribute('data-state') in {'on','checked'})

def _select_gender(page,value):
    control=page.get_by_role('button',name=value,exact=True)
    if not _selected(control):control.click()
    if not _selected(control):
        raise Blocked('SUNO_SETTING_READBACK: vocal gender button selection could not be verified')


def _account(page, handle):
    # Avatar alt text can be part of an anchor's accessible name. Match the
    # exact visible account handle on the link, not that changing image label.
    return page.locator('a:not([aria-label^="Playbar:"])').filter(has_text=re.compile(r'^\s*'+re.escape(handle)+r'\s*$')).first

def _radio(page,label,value):
    group=page.get_by_text(label,exact=True).evaluate('''el=>{
      for(let p=el;p;p=p.parentElement){const inputs=p.querySelectorAll('input[type="radio"]');
        if(inputs.length===2)return inputs[0].name;if(inputs.length>2)break;}
      return null;}''')
    if not group:raise Blocked('SUNO_CONTROL_CHANGED: '+label)
    return page.locator(f'input[type="radio"][name="{group}"][value="{value}"]')

def _playable_song_media(media):
    """Ignore short UI sounds: a recording needs a real loaded duration."""
    return next((row for row in media if row.get('hasSource') is True
        and isinstance(row.get('duration'),(float,int)) and row['duration']>=30
        and int(row.get('readyState') or 0)>=2),None)


def _wait_created_audio(page,root,urls,timeout_seconds=240):
    """Keep the submitting composer open while inspecting saved song pages."""
    if timeout_seconds<=0:
        return _probe_created_audio(page,root,urls,timeout_seconds=0)
    probe=page.context.new_page()
    try:
        return _probe_created_audio(probe,root,urls,timeout_seconds=timeout_seconds)
    finally:
        probe.close()


def _probe_created_audio(page,root,urls,timeout_seconds=240):
    """Bounded ordinary-UI readiness; never Create, unlock or regenerate."""
    deadline=time.monotonic()+timeout_seconds;observations=[]
    mission=read(root/'mission.json');title=mission['title']
    minimum=float(mission.get('minimum_music_duration_seconds') or 30)
    ready_takes={};playback_durations={};play_attempted=set()
    while time.monotonic()<deadline:
        for url in urls:
            observation={'song_url':url,'download_enabled':False,'playable_duration':None}
            try:
                page.goto(url,wait_until='domcontentloaded')
                more=page.get_by_role('button',name='More options for '+title,exact=True).first
                more.wait_for(state='visible',timeout=15000)
                observation['visible_title']=page.title()
                observation['visible_account_handle']=read(root/'config.json').get('suno_account_handle','vineet_niittech')
                observation['owner_links']=page.locator('a').filter(has_text=re.compile(r'^\s*'+re.escape(observation['visible_account_handle'])+r'\s*$')).evaluate_all('els=>els.filter(e=>e.getClientRects().length).map(e=>({text:e.innerText,href:e.href}))')
                observation['visible_notices']=page.locator('[role="alert"],[role="status"],[data-sonner-toast]').evaluate_all('els=>els.filter(e=>e.getClientRects().length).map(e=>e.innerText)')
                observation['visible_page_excerpt']=page.locator('body').inner_text()[:3000]
                if urlsplit(page.url).path!=urlsplit(url).path:
                    raise Blocked('Created song page changed target')
                more.click()
                download=page.get_by_role('menuitem',name='Download',exact=True)
                download.wait_for(state='visible',timeout=5000)
                observation['download_enabled']=download.is_enabled()
                page.keyboard.press('Escape')
                # Audio elements can be lazy until normal Play is clicked.
                # Probe playback once per exact take, independently of Download.
                if url not in play_attempted:
                    play=page.get_by_role('button',name='Play',exact=True)
                    if play.count() and play.first.is_visible():
                        play_attempted.add(url);play.first.click()
                        observation['play_requested_once']=True
                        page.wait_for_timeout(2500)
                        media=page.locator('audio,video').evaluate_all("(els,id)=>els.map(e=>({readyState:e.readyState,duration:Number.isFinite(e.duration)?e.duration:null,hasSource:!!(e.currentSrc||e.getAttribute('src')),source_matches_song_id:(e.currentSrc||e.getAttribute('src')||'').includes(id),error:e.error?{code:e.error.code,message:e.error.message}:null}))",urlsplit(url).path.rsplit('/',1)[-1])
                        pause=page.get_by_role('button',name='Pause',exact=True)
                        if pause.count() and pause.first.is_visible():pause.first.click()
                        observation['media_after_play']=media
                        observation['visible_notices_after_play']=page.locator('[role="alert"],[role="status"],[data-sonner-toast]').evaluate_all('els=>els.filter(e=>e.getClientRects().length).map(e=>e.innerText)')
                        ready=_playable_song_media(media)
                        if ready and ready.get('source_matches_song_id') is True:
                            playback_durations[url]=ready['duration']
                        write(root/f"runtime/suno-playback-proof-{urlsplit(url).path.rsplit('/',1)[-1]}.json",observation)
                observation['playable_duration']=playback_durations.get(url)
                if url not in playback_durations:
                    from .suno_player_clock import rendered_duration
                    duration,player_rows=rendered_duration(page,url)
                    observation['rendered_player_clock']=player_rows
                    if duration is not None:
                        playback_durations[url]=duration
                        observation['playable_duration']=duration
                        observation['duration_evidence']='exact_song_visible_full_playbar_clock; not decoded media proof'
                if observation['download_enabled'] and url in playback_durations:
                    ready_takes[url]=playback_durations[url]
            except Exception as exc:
                observation['readiness_error']=str(exc).splitlines()[0][:300]
            observations.append(observation)
            write(root/'runtime/suno-created-audio-readiness.json',{
                'status':'WAITING_FOR_CREATED_AUDIO','observations':observations[-6:],
                'create_clicked':False,'download_unlocked':False})
            if time.monotonic()>=deadline:break
        eligible=[(u,d) for u,d in ready_takes.items() if d>=minimum]
        if len(ready_takes)==len(urls) and eligible:
            chosen,duration=max(eligible,key=lambda row:row[1])
            result={'status':'AUDIO_READY','song_url':chosen,'duration':duration,
                'take_durations':ready_takes,'playback_durations':playback_durations,'minimum_duration_seconds':minimum,
                'observations':observations[-6:],'create_clicked':False,'download_unlocked':False}
            write(root/'runtime/suno-created-audio-readiness.json',result)
            return result
        if time.monotonic()<deadline:page.wait_for_timeout(5000)
    eligible=[(u,d) for u,d in ready_takes.items() if d>=minimum]
    if eligible:
        chosen,duration=max(eligible,key=lambda row:row[1])
        result={'status':'AUDIO_READY','song_url':chosen,'duration':duration,
            'take_durations':ready_takes,'playback_durations':playback_durations,'minimum_duration_seconds':minimum,'other_take_not_ready_within_bound':True,
            'observations':observations[-6:],'create_clicked':False,'download_unlocked':False}
        write(root/'runtime/suno-created-audio-readiness.json',result)
        return result
    result={'status':'AUDIO_NOT_READY_WITHIN_BOUND','take_durations':ready_takes,'playback_durations':playback_durations,
        'minimum_duration_seconds':minimum,'observations':observations[-6:],
        'create_clicked':False,'download_unlocked':False,'automatic_paid_retry':False}
    write(root/'runtime/suno-created-audio-readiness.json',result)
    return result


def _require_download_menu_ready(control,root,url):
    """A disabled menu is not a paid-download attempt or quota reservation."""
    if not control.is_enabled():
        write(root/'runtime/suno-download-readiness.json',{
            'status':'SONG_NOT_DOWNLOADABLE','song_url':url,
            'download_disabled':True,'download_unlocked':False,
            'new_provider_requests':0,'create_clicked':False,
            'control_html':control.evaluate('e=>e.outerHTML')})
        raise Blocked('SUNO_SONG_NOT_DOWNLOADABLE: existing song menu is disabled; no quota reserved and no retry generation')


def _toonly_download_review(root,create):
    review_path=root/'suno-review.json'
    if not review_path.exists():raise Blocked('TOONLY_OWNER_SELECTION_REQUIRED: no reviewed winner')
    review=read(review_path)
    if (review.get('owner_selection_approved') is not True or not review.get('authorization_reference')
            or review.get('rights_checked') is not True or review.get('creates')!=1
            or review.get('request_sha256')!=create.get('request_sha256')
            or review.get('urls')!=create.get('song_urls')
            or review.get('winner') not in create.get('song_urls',[])
            or review.get('maximum_native_wav_downloads')!=1
            or not all(str(review.get('reviews',{}).get(u) or '').strip() for u in create['song_urls'])):
        raise Blocked('TOONLY_OWNER_SELECTION_REQUIRED: exact reviewed pair, rights and one owner-approved winner')
    return review


def _download_versions(page,root,*,reconcile=False):
    from .pilot_stop import require_recovery_allowed
    require_recovery_allowed(root, 'music_browser_download')
    create=read(root/'runtime/suno-create-request.json')
    if create.get('status')!='GENERATION_SUBMITTED' or len(create.get('song_urls',[]))!=2:
        raise Blocked('Two source-bound generated song URLs required for download')
    target=root/'runtime/suno-downloads.json'
    manifest=read(target) if target.exists() else {'versions':[],'new_provider_requests':0}
    if len(manifest['versions'])>1:raise Blocked('Shared allowance requires reconciliation: more than one saved alternative')
    if (root/'runtime/suno-download-click.json').exists() and not reconcile:
        raise Blocked('Download unlock already attempted; reconcile without consuming another allowance')
    owner_review=_toonly_download_review(root,create) if read(root/'mission.json').get('brand')=='toonly_moonly' else None
    if owner_review and manifest['versions'] and manifest['versions'][0]['song_url']!=owner_review['winner']:
        raise Blocked('Existing saved take differs from owner selection; never download another')
    page.keyboard.press('Escape')
    if not owner_review and not manifest['versions'] and read(root/'mission.json').get('compare_generated_takes_before_download') is True:
        ready=_wait_created_audio(page,root,create['song_urls'],timeout_seconds=180)
        if ready['status']!='AUDIO_READY':
            raise Blocked('SUNO_NO_FULL_LENGTH_READY_TAKE: no quota or unlock; no new Create')
        create['preferred_download_song_url']=ready['song_url']
        create['download_selection']={'method':'both visible duration previews; choose longest eligible full-length take',
            'take_durations':ready.get('take_durations',{}),'minimum_duration_seconds':ready['minimum_duration_seconds']}
        write(root/'runtime/suno-create-request.json',create)
    # Owner limit: one downloaded alternative per Create; Suno's monthly
    # allowance is shared with Toonly/Moonly. A resume never downloads version 2.
    selection = root/'reviews/owner-wav-selection.json'
    extra = read(selection) if selection.exists() else None
    if extra is not None:
        mission = read(root/'mission.json')
        if (mission.get('brand') != 'shloka_by_shloka' or extra.get('mission_id') != mission.get('mission_id')
                or extra.get('request_sha256') != create.get('request_sha256')
                or extra.get('urls') != create['song_urls'] or extra.get('winner') not in create['song_urls']):
            raise Blocked('Invalid owner WAV selection for this mission')
        create['preferred_download_song_url'] = extra['winner']
    chosen=[manifest['versions'][0]['song_url']] if manifest['versions'] else [owner_review['winner'] if owner_review else create.get('preferred_download_song_url') or create['song_urls'][0]]
    if any(url not in create['song_urls'] for url in chosen):raise Blocked('Saved download belongs to another Create')
    for url in chosen:
        song_id=urlsplit(url).path.rsplit('/',1)[-1]
        prior=next((x for x in manifest['versions'] if x['song_url']==url),None)
        if prior:
            if digest(Path(prior['path']))!=prior['sha256']:raise Blocked('Downloaded audio changed')
            continue
        click_receipt=root/'runtime/suno-download-click.json'
        pending_unlock=click_receipt.exists()
        if pending_unlock and not reconcile:raise Blocked('Download unlock already attempted; reconcile without consuming another allowance')
        anchor=page.locator('a[href="'+urlsplit(url).path+'"]').or_(page.locator('a[href="'+url+'"]'))
        if anchor.count() and anchor.first.is_visible():
            row=anchor.locator('xpath=ancestor::*[.//button[@aria-label="More options"]][1]')
            row.get_by_role('button',name='More options',exact=True).click()
        else:
            # A saved song can be absent from the refreshed Create list. Open
            # its receipted public page, verify the exact title, and use that
            # song's rendered menu; never regenerate or borrow a nearby row.
            page.goto(url,wait_until='domcontentloaded')
            title=read(root/'mission.json')['title']
            control=page.get_by_role('button',name='More options for '+title,exact=True).first
            control.wait_for(state='visible',timeout=45000)
            if urlsplit(page.url).path!=urlsplit(url).path:
                raise Blocked('Suno direct song navigation changed target')
            control.click()
        download=page.get_by_role('menuitem',name='Download',exact=True)
        transfers=[]
        listener=lambda item:transfers.append(item)
        page.on('download',listener)
        try:
            download.wait_for(state='visible',timeout=10000)
            _require_download_menu_ready(download,root,url)
            download.click()
            page.wait_for_timeout(1000)
            if transfers:raise Blocked('SUNO_NATIVE_WAV_FORMAT_SELECTION_REQUIRED: unexpected direct transfer; no fallback or quota reservation')
            if not transfers:
                from .native_wav import select_wav
                page.get_by_role('button',name='WAV',exact=True).wait_for(state='visible',timeout=10000)
                select_wav(page)
                unlock=page.get_by_role('button',name='Unlock & Download',exact=True)
                unlock.wait_for(state='visible',timeout=10000)
                if not unlock.is_enabled():raise Blocked('Suno WAV selection did not enable Unlock')
                if pending_unlock:
                    capture=root/'runtime/suno-download-reconciliation.json'
                    write(capture,{'song_url':url,'body':page.locator('body').inner_text()[-2000:],
                        'unlock_enabled':unlock.is_enabled(),'unlock_html':unlock.evaluate('e=>e.outerHTML'),
                        'formats':page.get_by_role('button',name=re.compile('^(M4A|MP3|WAV)$')).evaluate_all('els=>els.map(e=>({text:e.innerText,html:e.outerHTML}))'),
                        'unlock_repeated':False})
                    page.screenshot(path=str(root/'runtime/suno-download-dialog.png'),full_page=False)
                    prior=read(click_receipt)
                    proof=read(root/'runtime/suno-download-reconciliation.json')
                    prior_body=prior.get('visible_dialog','')
                    current_body=page.locator('body').inner_text()
                    quota=lambda body:re.search(r'Downloads\s+(\d+)',body)
                    before=quota(prior_body);after=quota(current_body)
                    # The prior click was prevented by the disabled control,
                    # and the displayed allowance has not changed. Archive that
                    # non-submission before performing the authorized unlock.
                    disabled_proof=root/'runtime/suno-disabled-unlock-proof.json'
                    if not disabled_proof.exists():
                        raise Blocked('Pending unlock needs preserved disabled-control proof')
                    if (read(disabled_proof).get('unlock_enabled') is not False or not before or not after
                            or before.group(1)!=after.group(1)):
                        raise Blocked('Pending unlock outcome uncertain; do not consume another allowance')
                    archived=root/'runtime/suno-download-not-submitted-disabled.json'
                    if archived.exists():raise Blocked('Later unlock outcome uncertain; disabled-control proof was already used')
                    write(archived,{**prior,'status':'NOT_SUBMITTED_DISABLED_CONTROL',
                        'quota_unchanged':int(after.group(1))})
                quota_lane='toonly' if owner_review else 'shloka'
                quota_review=owner_review['reviews'] if owner_review else None
                pilot_auth=root/'runtime/pilot-authorization.json'
                if root.name.endswith('-shorts-pilot') and pilot_auth.is_file():
                    auth=read(pilot_auth)
                    if (auth.get('request_sha256')!=create['request_sha256'] or auth.get('maximum_credits')!=10 or auth.get('maximum_creates')!=1 or auth.get('maximum_chosen_native_wav_downloads')!=1 or not auth.get('owner_authorization')):raise Blocked('Exact owner pilot budget required for additional chosen download')
                    quota_lane='shloka-shorts-pilot';quota_review={'owner_approved_extra_download':True,'authorization_reference':auth['owner_authorization']}
                require_recovery_allowed(root, 'music_browser_download')
                if extra is not None:
                    import importlib
                    importlib.reload(suno_quota)
                    quota_lane, quota_review = 'shloka-extra', extra
                try:suno_quota.reserve(quota_lane,create['song_urls'],url,quota_review)
                except ValueError as exc:raise Blocked(str(exc)) from exc
                write(click_receipt,{'status':'SUBMITTING','song_url':url,'format':'WAV',
                    'unlock_click_count':1,'maximum_versions':1,'automatic_retry':False,
                    'visible_dialog':page.locator('body').inner_text()[-1200:]})
                with page.expect_download(timeout=120000) as transfer:
                    require_recovery_allowed(root, 'music_browser_download')
                    unlock.click()
                transfers.append(transfer.value)
        except Exception as exc:
            if isinstance(exc, Blocked):raise
            write(root/'runtime/suno-download-menu.json',{'song_url':url,'error':str(exc),'body':page.locator('body').inner_text()[-15000:],
                'controls':page.locator('[role="menuitem"],button').evaluate_all('''els=>els.filter(e=>e.getClientRects().length).map(e=>({role:e.getAttribute('role'),text:e.innerText,aria:e.getAttribute('aria-label'),popup:e.getAttribute('aria-haspopup')}))''')})
            page.keyboard.press('Escape')
            raise Blocked('SUNO_DOWNLOAD_CONTROL_REVIEW_REQUIRED: inspect saved visible menu') from exc
        finally:
            page.remove_listener('download',listener)
        audio=root/'audio/suno-versions'/f'{song_id}.wav'
        if audio.exists():raise Blocked('Unreceipted audio exists; reconcile before another download')
        audio.parent.mkdir(parents=True,exist_ok=True)
        file=transfers[0]
        if file.failure():raise Blocked('Official Suno native WAV download failed')
        pending=audio.with_suffix('.wav.pending');file.save_as(str(pending))
        if pending.stat().st_size<1000:raise Blocked('Downloaded audio is empty')
        from .native_wav import validate
        format_proof=validate(pending)
        if not file.suggested_filename.lower().endswith('.wav'):raise Blocked('Official filename is not WAV; no lossy fallback')
        pending.replace(audio)
        suno_quota.complete(url,audio)
        manifest['versions'].append({'song_id':song_id,'song_url':url,'path':str(audio),'sha256':digest(audio),
            'suggested_filename':file.suggested_filename,'method':'official Suno menu native WAV download','native_format_proof':format_proof,
            'request_sha256':create['request_sha256']})
        write(target,manifest)
        if click_receipt.exists():
            data=read(click_receipt);data.update(status='DOWNLOADED',sha256=digest(audio));write(click_receipt,data)
    return {'status':'SELECTED_VERSION_DOWNLOADED','files':[x['path'] for x in manifest['versions']]+[str(target)],
        'new_provider_requests':0,'create_clicked':False}

def fill_and_verify(page,payload,account_handle):
    from .suno_cookie_preflight import reject_optional_cookies
    reject_optional_cookies(page)
    if not page.url.startswith('https://suno.com/create'):
        raise Blocked('SUNO_ACCOUNT_REQUIRED: sign in to the persistent Suno create session')
    _account(page,account_handle).wait_for(state='visible',timeout=45000)
    model=payload['settings']['model']
    from .suno_model_picker import ensure_exact_model
    ensure_exact_model(page,model)
    if page.get_by_role('tab',name='Advanced',exact=True).get_attribute('aria-selected')!='true':
        page.get_by_role('tab',name='Advanced',exact=True).click()
    lyrics=page.locator('[contenteditable="true"][aria-label="Lyrics editor"]')
    lyrics.fill(payload['lyrics']);page.get_by_label('Styles',exact=True).fill(payload['styles'])
    page.get_by_placeholder('Song Title (Optional)',exact=True).fill(payload['title'])
    from .suno_composer import options_header
    more=options_header(page)
    if more.get_attribute('aria-expanded')=='false':more.click()
    _select_gender(page,payload['settings']['vocal_gender'])
    _radio(page,'Duration','auto').check();_radio(page,'Max Mode','off').check()
    _radio(page,'Personalize','off').check()
    for label,key in [('Weirdness','weirdness'),('Style Influence','style_influence')]:
        field=page.locator(f'input[type="text"][aria-label="{label}"]')
        field.fill(str(payload['settings'][key]));field.press('Tab')
        if field.input_value()!=str(payload['settings'][key]):raise Blocked('SUNO_SETTING_READBACK: '+label)
    variety=page.get_by_role('combobox',name='Variety',exact=True)
    if variety.inner_text().strip()!=payload['settings']['variety']:
        raise Blocked('SUNO_SETTING_READBACK: Variety must be '+payload['settings']['variety'])
    actual=lyrics.inner_text().strip()
    if actual!=payload['lyrics'].strip() or page.get_by_label('Styles',exact=True).input_value()!=payload['styles']:
        raise Blocked('Suno Lyrics/Styles exact readback differs; refuse Create')
    if any(not _radio(page,label,value).is_checked() for label,value in [('Duration','auto'),('Max Mode','off'),('Personalize','off')]):
        raise Blocked('Suno option readback differs')
    return dict(payload['settings'])

def run(engine,args):
    root=Path(args['root']).resolve();mode=args.get('mode','prepare')
    from .pilot_stop import require_recovery_allowed
    require_recovery_allowed(root, 'music_browser_' + mode)
    if mode not in {'prepare','generate','status','inspect','download'}:raise Blocked('Unknown Suno browser action')
    if mode=='generate':require_automatic_create_allowed(root)
    m=read(root/'mission.json')
    if mode not in {'status','inspect','download'} and m.get('selected_suno_song'):
        raise Blocked('Existing owner-selected song: do not prepare or regenerate it')
    session=engine.session
    if getattr(session,'binding_key','')!='shloka-suno':raise Blocked('Suno browser owner lease required')
    from .suno_composer import composer_pages
    matching=composer_pages(session.context.pages)
    if len(matching)>1:raise Blocked('Multiple Suno drafts; choose one before automation')
    page=matching[0] if matching else session.context.new_page()
    if not matching or urlsplit(page.url).path not in {'/create','/auth/session-recovery'}:
        page.goto('https://suno.com/create',wait_until='domcontentloaded')
    session.page=page
    write(root/'runtime/suno-browser-preflight.json',{'url':page.url,'title':page.title(),
        'binding_key':getattr(session,'binding_key',''),'context_page_urls':[p.url for p in session.context.pages],
        'adapter_sha256':digest(Path(__file__))})
    # A restored persistent profile can first land on Suno's ordinary session
    # recovery page. Reuse that tab and wait for the real composer/account;
    # a temporary recovery shell is neither proof of logout nor spend consent.
    try:
        write(root/'runtime/suno-readiness-progress.json',{'stage':'WAITING_FOR_COMPOSER','url':page.url})
        page.wait_for_url(re.compile(r'^https://suno\.com/create(?:[/?#]|$)'),timeout=90000)
        handle=read(root/'config.json').get('suno_account_handle','vineet_niittech')
        write(root/'runtime/suno-readiness-progress.json',{'stage':'WAITING_FOR_ACCOUNT','url':page.url})
        _account(page,handle).wait_for(state='visible',timeout=45000)
        write(root/'runtime/suno-readiness-progress.json',{'stage':'ACCOUNT_VISIBLE','url':page.url})
    except Exception as exc:
        write(root/'runtime/suno-browser-readiness.json',{'status':'ACCOUNT_READINESS_BLOCKED',
            'url':page.url,'title':page.title(),'create_clicked':False,'new_provider_requests':0})
        raise Blocked('SUNO_ACCOUNT_READINESS_REQUIRED: persistent session has not reached the authorized composer') from exc
    if mode=='download':return _download_versions(page,root,reconcile=True)
    if mode=='inspect':
        wait_request=root/'runtime/authorized-readiness-followup.json'
        if wait_request.exists() and read(wait_request).get('status')=='AUTHORIZED':
            hold=read(wait_request);create=read(root/'runtime/suno-create-request.json')
            if hold.get('song_urls')!=create.get('song_urls') or hold.get('request_sha256')!=create.get('request_sha256'):
                raise Blocked('Bounded readiness follow-up belongs to another Create')
            hold.update(status='RUNNING',new_create_authorized=False);write(wait_request,hold)
            ready=_wait_created_audio(page,root,create['song_urls'],timeout_seconds=240)
            hold.update(status='COMPLETE',result=ready);write(wait_request,hold)
        receipt_path=root/'runtime/suno-create-request.json'
        if receipt_path.exists():
            songs=[]
            for position,url in enumerate(read(receipt_path).get('song_urls') or []):
                page.goto(url,wait_until='domcontentloaded')
                title=read(root/'mission.json')['title']
                more=page.get_by_role('button',name='More options for '+title,exact=True).first
                more.wait_for(state='visible',timeout=45000)
                page.wait_for_timeout(2000)
                body=page.locator('body').inner_text()[:14000]
                media=page.locator('audio,video').evaluate_all('''els=>els.map(e=>({tag:e.tagName,readyState:e.readyState,duration:Number.isFinite(e.duration)?e.duration:null,networkState:e.networkState,error:e.error?{code:e.error.code,message:e.error.message}:null,hasSource:!!(e.currentSrc||e.getAttribute('src'))}))''')
                more.click()
                download=page.get_by_role('menuitem',name='Download',exact=True)
                download.wait_for(state='visible',timeout=10000)
                disabled=not download.is_enabled()
                songs.append({'url':url,'title':page.title(),'body':body,'media':media,
                    'download_disabled':disabled,'download_html':download.evaluate('e=>e.outerHTML')})
                page.screenshot(path=str(root/f'runtime/suno-existing-song-{position+1}.png'),full_page=False)
                page.keyboard.press('Escape')
            write(root/'runtime/suno-existing-song-readiness.json',{'songs':songs,
                'new_provider_requests':0,'create_clicked':False,'download_unlocked':False})
        receipt_path=root/'runtime/suno-create-request.json'
        if receipt_path.exists():
            receipt=read(receipt_path)
            urls=receipt.get('song_urls') or []
            if urls and not page.locator('a[href="'+urlsplit(urls[0]).path+'"]').count():
                page.goto(urls[0],wait_until='domcontentloaded')
                page.wait_for_timeout(2500)
                page.screenshot(path=str(root/'runtime/suno-saved-song-inspection.png'),full_page=False)
        contract=_capture_controls(page,root)
        write(root/'runtime/suno-dialog-controls.json',{
            'dialogs':page.get_by_role('dialog').evaluate_all('els=>els.map(e=>({text:e.innerText,html:e.outerHTML.slice(0,24000)}))'),
            'buttons':page.locator('button').evaluate_all('''els=>els.filter(e=>e.getClientRects().length).map(e=>({text:e.innerText,aria:e.getAttribute('aria-label'),disabled:e.disabled,pressed:e.getAttribute('aria-pressed'),state:e.getAttribute('data-state')}))''')})
        songs=page.locator('a[href*="/song/"]').evaluate_all('''els=>els.filter(e=>e.getClientRects().length).map(e=>({href:e.href,parents:[e.parentElement,e.parentElement?.parentElement,e.parentElement?.parentElement?.parentElement].filter(Boolean).map(p=>({tag:p.tagName,role:p.getAttribute('role'),text:p.innerText?.slice(0,800),buttons:[...p.querySelectorAll('button')].map(b=>({text:b.innerText,aria:b.getAttribute('aria-label'),title:b.getAttribute('title')}))}))}))''')
        target=root/'runtime/suno-visible-state.json'
        write(target,{'url':page.url,'title':page.title(),'songs':songs,'body':page.locator('body').inner_text(timeout=15000)[:12000],
            'controls':page.locator('a,button,input,textarea,[contenteditable="true"],[role="tab"],[role="checkbox"],[role="combobox"]').evaluate_all('''els=>els.filter(e=>e.getClientRects().length).map(e=>({tag:e.tagName,role:e.getAttribute('role'),text:e.innerText?.trim().slice(0,100),aria:e.getAttribute('aria-label'),placeholder:e.getAttribute('placeholder'),expanded:e.getAttribute('aria-expanded'),selected:e.getAttribute('aria-selected'),type:e.getAttribute('type')}))'''),
            'adapter_sha256':digest(Path(__file__)),'new_provider_requests':0,'create_clicked':False})
        page.screenshot(path=str(root/'runtime/suno-visible-state.png'),full_page=False)
        return {'status':'PAGE_INSPECTED','files':[str(target),str(root/'runtime/suno-visible-state.png'),str(contract)],
                'new_provider_requests':0,'create_clicked':False}
    if mode=='status':
        handle=read(root/'config.json').get('suno_account_handle','vineet_niittech')
        if not _account(page,handle).is_visible():
            raise Blocked('SUNO_ACCOUNT_REQUIRED: authorized persistent account not visible')
        value={'status':'SESSION_AUTHENTICATED','account':handle,'session_key':'shloka-suno',
               'url':page.url,'new_provider_requests':0,'form_modified':False,'create_clicked':False}
        if (root/'runtime/balance-check-request.json').exists():
            from datetime import datetime,timezone
            profile=page.get_by_role('button',name='Profile menu button',exact=True)
            profile.wait_for(state='visible',timeout=15000)
            profile.click()
            page.wait_for_timeout(700)
            balance={'account':handle,'checked_at_utc':datetime.now(timezone.utc).isoformat(),
                'url':page.url,'body':page.locator('body').inner_text()[-16000:],
                'menus':page.locator('[role="menu"],[role="dialog"]').evaluate_all('els=>els.filter(e=>e.getClientRects().length).map(e=>e.innerText)'),
                'create_clicked':False,'download_unlocked':False,'new_provider_requests':0}
            target=root/'runtime/suno-credit-balance.json';write(target,balance)
            page.screenshot(path=str(root/'runtime/suno-credit-balance.png'),full_page=False)
            page.keyboard.press('Escape')
            value['credit_balance_evidence']=str(target)
        write(root/'runtime/suno-session-verification.json',value)
        return value
    # The long-lived LAO worker must use the current brand voice contract.
    import importlib
    # LAO stays alive across deployments. Refresh the style dependencies too.
    from . import bhajan_rhythm, scripture_weave, suno_music
    importlib.reload(bhajan_rhythm)
    importlib.reload(scripture_weave)
    payload=importlib.reload(suno_music).request(m)
    planned=root/'review-package/suno-request.json'
    if planned.exists() and fingerprint(payload)!=fingerprint(read(planned)):
        raise Blocked('Suno plan differs from the live composer; stop before editing or spending')
    try:
        settings=fill_and_verify(page,payload,read(root/'config.json').get('suno_account_handle','vineet_niittech'))
    except Exception:
        _capture_controls(page,root)
        write(root/'runtime/suno-form-diagnostic.json',{'url':page.url,
            'body':page.locator('body').inner_text(timeout=15000)[:12000],
            'controls':page.locator('a,button,input,textarea,[contenteditable="true"]').evaluate_all('''els=>els.filter(e=>e.getClientRects().length).map(e=>({tag:e.tagName,role:e.getAttribute('role'),text:e.innerText?.trim().slice(0,80),aria:e.getAttribute('aria-label'),placeholder:e.getAttribute('placeholder'),type:e.getAttribute('type'),expanded:e.getAttribute('aria-expanded'),pressed:e.getAttribute('aria-pressed'),checked:e.getAttribute('aria-checked'),state:e.getAttribute('data-state'),className:e.className}))'''),
            'create_clicked':False,'new_provider_requests':0})
        raise
    status=root/'runtime/suno-browser-readback.json'
    contract=_capture_controls(page,root)
    write(status,{'status':'FORM_VERIFIED','request_sha256':fingerprint(payload),'settings_readback':settings,
        'account':read(root/'config.json').get('suno_account_handle','vineet_niittech'),'url':page.url,
        'new_provider_requests':0,'mode':mode,'selector_contract':str(contract),'selector_version':SELECTOR_VERSION})
    if mode=='prepare':return {'status':'FORM_VERIFIED','files':[str(status),str(contract)],'new_provider_requests':0}
    # Preparation never implies spend permission. A hash-bound one-click review
    # is separate from the account balance and from an earlier ElevenLabs cap.
    approval=require_review(root,'suno-create',{'mission_id':m['mission_id'],'request':payload})
    if (approval.get('maximum_credits')!=10 or approval.get('attempts_authorized')!=1
        or approval.get('commercial_music_rights_confirmed') is not True):
        raise Blocked('Exact one-Create10-credit Suno approval and paid rights required')
    if not page.get_by_role('link',name='Upgrade to Platinum',exact=True).is_visible():
        raise Blocked('SUNO_PLAN_REQUIRED: approved Premier account not confirmed')
    receipt=root/'runtime/suno-create-request.json'
    if receipt.exists():raise Blocked('Suno Create already has a receipt; reconcile without another Create')
    before=set(page.locator('a[href*="/song/"]').evaluate_all('(els)=>els.map(e=>e.href)'))
    from .suno_cookie_preflight import reject_optional_cookies
    write(root/'runtime/suno-cookie-preflight.json',reject_optional_cookies(page))
    write(receipt,{'status':'SUBMITTING','request_sha256':fingerprint(payload),'create_click_count':1,
        'maximum_credits':10,'estimated_credits':10,'actual_credits':None,'existing_song_urls':sorted(before),
        'automatic_paid_retry':False,'settings_readback':settings,'created_under_paid_plan':True})
    try:
        page.get_by_role('button',name='Create song',exact=True).click()
        deadline=time.monotonic()+90
        while time.monotonic()<deadline:
            now=set(page.locator('a[href*="/song/"]').evaluate_all('(els)=>els.map(e=>e.href)'))
            new=sorted(now-before)
            if len(new)==2:
                data=read(receipt);data.update(status='GENERATION_SUBMITTED',song_urls=new);write(receipt,data)
                write(root/'runtime/suno-post-create-visible.json',{
                    'song_urls':new,'visible_notices':page.locator('[role="alert"],[role="status"],[data-sonner-toast]').evaluate_all('els=>els.filter(e=>e.getClientRects().length).map(e=>e.innerText)'),
                    'visible_body':page.locator('body').inner_text()[:14000],
                    'expected_title':payload['title'],'request_sha256':fingerprint(payload)})
                ready=_wait_created_audio(page,root,new)
                data=read(receipt);data['audio_readiness']=ready['status']
                if ready['status']=='AUDIO_READY':data['preferred_download_song_url']=ready['song_url']
                write(receipt,data)
                return {'status':'GENERATION_SUBMITTED','song_urls':new,'audio_readiness':ready['status'],
                    'files':[str(receipt),str(root/'runtime/suno-created-audio-readiness.json')],
                    'new_provider_requests':1,'automatic_paid_retry':False}
            if len(new)>2:raise Blocked('Concurrent Suno creation detected; reconcile exact songs')
            time.sleep(2)
        raise Blocked('Suno result unknown after Create; do not click again')
    except Exception:
        data=read(receipt);data['status']='OUTCOME_UNKNOWN';write(receipt,data);raise
