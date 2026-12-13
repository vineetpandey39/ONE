"""Suno UI adapter, executed by the existing LAO browser owner/lease.

Only ordinary rendered controls are used. No private endpoints, auth copying,
provider fallback, or repeated Create after an uncertain result.
"""
from pathlib import Path
from urllib.parse import urlsplit
import re,time
from .core import Blocked,read,write,fingerprint,require_review,digest
from .suno_music import request,SETTINGS

def _radio(page,label,value):
    group=page.get_by_text(label,exact=True).evaluate('''el=>{
      for(let p=el;p;p=p.parentElement){const inputs=p.querySelectorAll('input[type="radio"]');
        if(inputs.length===2)return inputs[0].name;if(inputs.length>2)break;}
      return null;}''')
    if not group:raise Blocked('SUNO_CONTROL_CHANGED: '+label)
    return page.locator(f'input[type="radio"][name="{group}"][value="{value}"]')

def fill_and_verify(page,payload,account_handle):
    if not page.url.startswith('https://suno.com/create'):
        raise Blocked('SUNO_ACCOUNT_REQUIRED: sign in to the persistent Suno create session')
    page.get_by_role('link',name=account_handle,exact=True).wait_for(state='visible',timeout=45000)
    model=payload['settings']['model']
    if not page.get_by_role('button',name=model+' Model',exact=True).is_visible():
        raise Blocked('SUNO_MODEL_REQUIRED: select '+model+'; no model fallback')
    if page.get_by_role('tab',name='Advanced',exact=True).get_attribute('aria-selected')!='true':
        page.get_by_role('tab',name='Advanced',exact=True).click()
    lyrics=page.locator('[contenteditable="true"][aria-label="Lyrics editor"]')
    lyrics.fill(payload['lyrics']);page.get_by_label('Styles',exact=True).fill(payload['styles'])
    page.get_by_placeholder('Song Title (Optional)',exact=True).fill(payload['title'])
    more=page.get_by_role('button',name=re.compile('^More Options'))
    if more.get_attribute('aria-expanded')=='false':more.click()
    page.get_by_role('checkbox',name=payload['settings']['vocal_gender'],exact=True).check()
    _radio(page,'Duration','auto').check();_radio(page,'Max Mode','off').check()
    _radio(page,'Personalize','off').check()
    for label,key in [('Weirdness','weirdness'),('Style Influence','style_influence')]:
        field=page.locator(f'input[type="text"][aria-label="{label}"]')
        field.fill(str(payload['settings'][key]));field.press('Tab')
        if field.input_value()!=str(payload['settings'][key]):raise Blocked('SUNO_SETTING_READBACK: '+label)
    variety=page.get_by_role('combobox',name='Variety',exact=True)
    if variety.inner_text().strip()!='Normal':raise Blocked('SUNO_SETTING_READBACK: Variety must be Normal')
    actual=lyrics.inner_text().strip()
    if actual!=payload['lyrics'].strip() or page.get_by_label('Styles',exact=True).input_value()!=payload['styles']:
        raise Blocked('Suno Lyrics/Styles exact readback differs; refuse Create')
    if any(not _radio(page,label,value).is_checked() for label,value in [('Duration','auto'),('Max Mode','off'),('Personalize','off')]):
        raise Blocked('Suno option readback differs')
    return dict(payload['settings'])

def run(engine,args):
    root=Path(args['root']).resolve();mode=args.get('mode','prepare')
    if mode not in {'prepare','generate','status','inspect'}:raise Blocked('Unknown Suno browser action')
    m=read(root/'mission.json')
    if mode not in {'status','inspect'} and m.get('selected_suno_song'):
        raise Blocked('Existing owner-selected song: do not prepare or regenerate it')
    session=engine.session
    if getattr(session,'binding_key','')!='shloka-suno':raise Blocked('Suno browser owner lease required')
    matching=[p for p in session.context.pages if urlsplit(p.url).hostname=='suno.com']
    if len(matching)>1:raise Blocked('Multiple Suno drafts; choose one before automation')
    page=matching[0] if matching else session.context.new_page()
    if not matching or urlsplit(page.url).path not in {'/create','/auth/session-recovery'}:
        page.goto('https://suno.com/create',wait_until='domcontentloaded')
    session.page=page
    write(root/'runtime/suno-browser-preflight.json',{'url':page.url,'title':page.title(),
        'binding_key':getattr(session,'binding_key',''),'context_page_urls':[p.url for p in session.context.pages],
        'adapter_sha256':digest(Path(__file__))})
    if mode=='inspect':
        target=root/'runtime/suno-visible-state.json'
        write(target,{'url':page.url,'title':page.title(),'body':page.locator('body').inner_text(timeout=15000)[:12000],
            'controls':page.locator('a,button,input,textarea,[contenteditable="true"],[role="tab"],[role="checkbox"],[role="combobox"]').evaluate_all('''els=>els.filter(e=>e.getClientRects().length).map(e=>({tag:e.tagName,role:e.getAttribute('role'),text:e.innerText?.trim().slice(0,100),aria:e.getAttribute('aria-label'),placeholder:e.getAttribute('placeholder'),expanded:e.getAttribute('aria-expanded'),selected:e.getAttribute('aria-selected'),type:e.getAttribute('type')}))'''),
            'adapter_sha256':digest(Path(__file__)),'new_provider_requests':0,'create_clicked':False})
        page.screenshot(path=str(root/'runtime/suno-visible-state.png'),full_page=False)
        return {'status':'PAGE_INSPECTED','files':[str(target),str(root/'runtime/suno-visible-state.png')],
                'new_provider_requests':0,'create_clicked':False}
    # A restored persistent profile can first land on Suno's ordinary session
    # recovery page. Reuse that tab and wait for the real composer/account;
    # a temporary recovery shell is neither proof of logout nor spend consent.
    try:
        page.wait_for_url(re.compile(r'^https://suno\.com/create(?:[/?#]|$)'),timeout=90000)
        handle=read(root/'config.json').get('suno_account_handle','vineet_niittech')
        page.get_by_role('link',name=handle,exact=True).wait_for(state='visible',timeout=45000)
    except Exception as exc:
        write(root/'runtime/suno-browser-readiness.json',{'status':'ACCOUNT_READINESS_BLOCKED',
            'url':page.url,'title':page.title(),'create_clicked':False,'new_provider_requests':0})
        raise Blocked('SUNO_ACCOUNT_READINESS_REQUIRED: persistent session has not reached the authorized composer') from exc
    if mode=='status':
        handle=read(root/'config.json').get('suno_account_handle','vineet_niittech')
        if not page.get_by_role('link',name=handle,exact=True).is_visible():
            raise Blocked('SUNO_ACCOUNT_REQUIRED: authorized persistent account not visible')
        value={'status':'SESSION_AUTHENTICATED','account':handle,'session_key':'shloka-suno',
               'url':page.url,'new_provider_requests':0,'form_modified':False,'create_clicked':False}
        write(root/'runtime/suno-session-verification.json',value)
        return value
    payload=request(m)
    try:
        settings=fill_and_verify(page,payload,read(root/'config.json').get('suno_account_handle','vineet_niittech'))
    except Exception:
        write(root/'runtime/suno-form-diagnostic.json',{'url':page.url,
            'body':page.locator('body').inner_text(timeout=15000)[:12000],
            'controls':page.locator('a,button,input,textarea,[contenteditable="true"]').evaluate_all('''els=>els.filter(e=>e.getClientRects().length).map(e=>({tag:e.tagName,role:e.getAttribute('role'),text:e.innerText?.trim().slice(0,80),aria:e.getAttribute('aria-label'),placeholder:e.getAttribute('placeholder'),type:e.getAttribute('type'),expanded:e.getAttribute('aria-expanded')}))'''),
            'create_clicked':False,'new_provider_requests':0})
        raise
    status=root/'runtime/suno-browser-readback.json'
    write(status,{'status':'FORM_VERIFIED','request_sha256':fingerprint(payload),'settings_readback':settings,
        'account':read(root/'config.json').get('suno_account_handle','vineet_niittech'),'url':page.url,
        'new_provider_requests':0,'mode':mode})
    if mode=='prepare':return {'status':'FORM_VERIFIED','files':[str(status)],'new_provider_requests':0}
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
                return {'status':'GENERATION_SUBMITTED','song_urls':new,'files':[str(receipt)],'new_provider_requests':1}
            if len(new)>2:raise Blocked('Concurrent Suno creation detected; reconcile exact songs')
            time.sleep(2)
        raise Blocked('Suno result unknown after Create; do not click again')
    except Exception:
        data=read(receipt);data['status']='OUTCOME_UNKNOWN';write(receipt,data);raise
