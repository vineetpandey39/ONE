"""One authorized Shorts pair: immediate first publication, native second schedule."""
from pathlib import Path
from datetime import datetime,timezone,timedelta
from .core import read,write,digest,fingerprint,Blocked
from .floor12 import CHANNEL
from .private_readback import verify_snippet

UTC=timezone.utc
IST=timezone(timedelta(hours=5,minutes=30))

def stamp(value):return value.astimezone(UTC).isoformat().replace('+00:00','Z')
def parse(value):
    try:dt=datetime.fromisoformat(value.replace('Z','+00:00'))
    except (ValueError,AttributeError):raise Blocked('Missing or invalid server publication time')
    if dt.tzinfo is None:raise Blocked('Publication time must contain timezone')
    return dt.astimezone(UTC)
def mutable(status):return {k:status[k] for k in ('license','embeddable','publicStatsViewable','selfDeclaredMadeForKids','containsSyntheticMedia') if k in status}

def _coordinate(fetch,put,save,ids,expected,state,now):
    """Read before every mutation; durable intent precedes uncertain network calls."""
    long_id,first_id,second_id=ids
    if len(set(ids))!=3:raise Blocked('Long and Shorts IDs must be distinct')
    current={vid:fetch(vid) for vid in ids}
    for key,vid in zip(('long','short-1','short-2'),ids):
        video=current[vid];privacy=video.get('status',{}).get('privacyStatus')
        verify_snippet(video,expected[key],privacy)
        if video.get('processingDetails',{}).get('processingStatus')!='succeeded':raise Blocked('All three uploads must finish processing before Shorts release')
    if current[long_id]['status']['privacyStatus']!='private' or current[long_id]['status'].get('publishAt'):raise Blocked('Long video must remain private and unscheduled')
    first=current[first_id];second=current[second_id]
    if first['status']['privacyStatus']=='private':
        if state.get('first_publish_intent_utc'):raise Blocked('First publish outcome unresolved; do not repeat mutation')
        if second['status']['privacyStatus']!='private' or second['status'].get('publishAt'):raise Blocked('Both Shorts must initially be private and unscheduled')
        if first['status'].get('publishAt'):raise Blocked('First Short has unexpected schedule')
        state['first_publish_intent_utc']=stamp(now());save(state)
        put(first_id,{**mutable(first['status']),'privacyStatus':'public'})
        first=fetch(first_id)
    if first['status']['privacyStatus']!='public' or not state.get('first_publish_intent_utc'):raise Blocked('First public state not associated with this authorized operation')
    verify_snippet(first,expected['short-1'],'public')
    baseline=parse(first.get('snippet',{}).get('publishedAt'));intent=parse(state['first_publish_intent_utc'])
    if baseline<intent-timedelta(seconds=5) or baseline>now()+timedelta(seconds=60):raise Blocked('Server publishedAt is not a defensible first-publication baseline')
    if state.get('first_published_at_utc') and parse(state['first_published_at_utc'])!=baseline:raise Blocked('First publication baseline changed')
    target=baseline+timedelta(minutes=15)
    state.update(first_published_at_utc=stamp(baseline),second_publish_at_utc=stamp(target));save(state)
    second=fetch(second_id);privacy=second.get('status',{}).get('privacyStatus')
    verify_snippet(second,expected['short-2'],privacy)
    scheduled=second.get('status',{}).get('publishAt')
    if privacy=='public':
        if not state.get('second_schedule_intent_utc') or abs((parse(second['snippet'].get('publishedAt'))-target).total_seconds())>5:raise Blocked('Second public state is not the verified scheduled release')
        phase='BOTH_SHORTS_PUBLIC_VERIFIED'
    elif privacy=='private':
        if scheduled:
            if not state.get('second_schedule_intent_utc') or parse(scheduled)!=target:raise Blocked('Second Short has unexpected schedule')
        else:
            if state.get('second_schedule_intent_utc'):raise Blocked('Schedule outcome unresolved; do not repeat mutation')
            if target<=now()+timedelta(seconds=5):raise Blocked('Exact15minute native schedule is no longer safely in the future; review required')
            state['second_schedule_intent_utc']=stamp(now());save(state)
            put(second_id,{**mutable(second['status']),'privacyStatus':'private','publishAt':stamp(target)})
            second=fetch(second_id)
        verify_snippet(second,expected['short-2'],'private')
        if parse(second['status'].get('publishAt'))!=target:raise Blocked('Native schedule readback differs from exact15minute target')
        phase='FIRST_SHORT_PUBLIC_SECOND_NATIVE_SCHEDULE_VERIFIED'
    else:raise Blocked('Unexpected second Short visibility')
    long_now=fetch(long_id);verify_snippet(long_now,expected['long'],'private')
    if long_now['status'].get('publishAt'):raise Blocked('Long unexpectedly scheduled')
    state.update(status=phase,short1={'video_id':first_id,'visibility':'public','published_at_utc':stamp(baseline),'published_at_ist':baseline.astimezone(IST).isoformat()},short2={'video_id':second_id,'visibility':second['status']['privacyStatus'],'publish_at_utc':stamp(target),'publish_at_ist':target.astimezone(IST).isoformat(),'native_schedule_readback_verified':True},long={'video_id':long_id,'visibility':'private','modified':False},gap_minutes=15,checked_at_utc=stamp(now()),published=True,all_three_public=False)
    save(state);return state


def require_authorization(root,package):
    path=root/'reviews/upload-and-short-schedule-owner-authorization.json';approval=read(path)
    if (approval.get('reviewer')!='Owner' or approval.get('shorts_public_authorized') is not True
            or approval.get('selected_gap_minutes')!=15 or approval.get('long_public_authorized') is not False
            or approval.get('long_privacy')!='private' or approval.get('package_sha256')!=digest(root/'publishing/package.json')
            or approval.get('outputs')!=package.get('outputs') or len(approval.get('outputs') or {})!=8):
        raise Blocked('Exact owner Shorts-only15minute/long-private artifact authorization required')
    if any(digest(root/path)!=sha for path,sha in approval['outputs'].items()):raise Blocked('Owner-authorized outputs changed')
    return digest(path)


def run(root,payload):
    root=Path(root)
    if payload.get('shorts_public_authorized') is not True or payload.get('gap_minutes')!=15:raise Blocked('Explicit Shorts-only authorization and15minute gap required')
    from .publishing import client,require_continuous_lyrics_release
    from .release_quality import require_no_hold
    from filelock import FileLock,Timeout
    try:
        with FileLock(str(root/'runtime/shorts-release-schedule.lock'),timeout=0):
            require_no_hold(root);require_continuous_lyrics_release(root)
            package=read(root/'publishing/package.json');uploaded=read(root/'publishing/private-upload-receipt.json');verified=read(root/'publishing/private-upload-readback.json')
            if package.get('channel_id')!=CHANNEL or uploaded.get('channel_id')!=CHANNEL or verified.get('channel_id')!=CHANNEL:raise Blocked('Release artifacts channel mismatch')
            if uploaded.get('status')!='UPLOADED_PRIVATE' or verified.get('status')!='PRIVATE_CHANNEL_SEO_READBACK_VERIFIED':raise Blocked('Verified private upload/readback required')
            rows=uploaded.get('items') or [];vr=verified.get('items') or []
            if len(rows)!=3 or {x.get('id') for x in rows}!={'long','short-1','short-2'} or len(vr)!=3 or {x.get('id') for x in vr}!={'long','short-1','short-2'}:raise Blocked('Exactly the approved long and two Shorts required')
            authorization_sha256=require_authorization(root,package)
            if any(digest(root/p)!=sha for p,sha in package['outputs'].items()):raise Blocked('Assembled upload artifacts changed')
            module,access,scopes,channel=client(root)
            if channel.get('id')!=CHANNEL or 'https://www.googleapis.com/auth/youtube.force-ssl' not in scopes:raise Blocked('Verified authorized Shloka publishing client required')
            ledger=module.ledger_load();expected={};by_id={x['id']:x for x in rows};readbacks={x['id']:x for x in vr}
            for key,row in by_id.items():
                path=root/f'publishing/upload-{key}.json';body=read(path);expected[key]=body;sha=digest(Path(body['master']));prior=ledger.get(sha) or {};rb=readbacks[key]
                cover=root/('publishing/thumbnails/thumbnail-golden-blue-v2.jpg' if key=='long' else f'publishing/thumbnails/{key}-thumbnail-golden-blue-v2.jpg')
                if row['channel_id']!=CHANNEL or row['master_sha256']!=sha or prior.get('video_id')!=row['video_id'] or prior.get('thumbnail_set') is not True:raise Blocked('Upload media/ledger/thumbnail acknowledgement changed')
                if rb.get('video_id')!=row['video_id'] or rb.get('upload_body_sha256')!=digest(path) or rb.get('thumbnail_upload_ack') is not True:raise Blocked('Exact metadata/cover readback binding required')
                if not cover.is_file() or digest(Path(rb['remote_thumbnail_path']))!=rb.get('remote_thumbnail_sha256'):raise Blocked('Thumbnail evidence changed')
            ids=[by_id[k]['video_id'] for k in ('long','short-1','short-2')]
            binding=fingerprint({'package':digest(root/'publishing/package.json'),'upload':digest(root/'publishing/private-upload-receipt.json'),'readback':digest(root/'publishing/private-upload-readback.json'),'ids':ids,'owner_authorization_sha256':authorization_sha256})
            receipt=root/'publishing/shorts-release-schedule-receipt.json';state=read(receipt) if receipt.exists() else {'owner':'ECHO','channel_id':CHANNEL,'binding_sha256':binding,'authorization':'SHORTS_ONLY_15_MINUTES_LONG_PRIVATE'}
            if state.get('binding_sha256')!=binding:raise Blocked('Release binding changed; do not reuse prior operation')
            auth={'Authorization':'Bearer '+access}
            def fetch(vid):
                data=module._json('https://www.googleapis.com/youtube/v3/videos?part=snippet,status,processingDetails&id='+vid,headers=auth);items=data.get('items') or []
                if len(items)!=1 or items[0].get('id')!=vid:raise Blocked('Exact release target missing')
                return items[0]
            def put(vid,status):
                if vid==ids[0] or vid not in ids[1:]:raise Blocked('Long publication is forbidden')
                return module._json('https://www.googleapis.com/youtube/v3/videos?part=status',headers=auth,method='PUT',data={'id':vid,'status':status})
            return _coordinate(fetch,put,lambda value:write(receipt,value),ids,expected,state,lambda:datetime.now(UTC))
    except Timeout:raise Blocked('Shorts release already active; reconcile existing receipt')
