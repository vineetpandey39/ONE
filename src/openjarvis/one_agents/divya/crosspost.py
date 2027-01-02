"""Durable Shloka Meta outbox; account setup never silently enables posting."""
from __future__ import annotations
import argparse
import hashlib
import json
import sqlite3
import time
import ipaddress
from urllib.parse import urlparse
from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timezone
from pathlib import Path
from .. import universe
from .core import read,write,digest
from .meta_reels import ReelAdapter,UnknownOutcome,ReadFailure,PublishBlocked,SOCIAL_CHANNEL,verify_mobile_owner

BRAND='shloka_by_shloka'
CHANNEL='UCBT4mvZShb768lDFc6NcUvw'
PLATFORMS=('facebook','instagram')
DEFAULT_HOME=Path('E:/ONE-Suite/data/shloka-crosspost')


def public_https(url):
    parsed=urlparse(url)
    host=parsed.hostname or ''
    if parsed.scheme!='https' or not host or parsed.username or parsed.password:return False
    try:return ipaddress.ip_address(host).is_global
    except ValueError:return '.' in host and not host.endswith(('.local','.localhost'))


def initialize(home):
    home=Path(home);home.mkdir(parents=True,exist_ok=True);path=home/'config.json'
    if not path.exists():
        write(path,{'brand':BRAND,'channel_id':CHANNEL,'social_channel':SOCIAL_CHANNEL,
            'api_version':'v27.0','start_date':'2026-12-05',
            'platforms':{p:{'paused':True,'account_id':None,
                'expected_identity':'Shloka By Shloka' if p=='facebook' else 'shlokabyshloka',
                'vault_section':f'social_{SOCIAL_CHANNEL}_{p}',
                'login':'facebook' if p=='facebook' else 'instagram'} for p in PLATFORMS}})
    config=read(path)
    if (config.get('brand')!=BRAND or config.get('channel_id')!=CHANNEL
            or config.get('social_channel')!=SOCIAL_CHANNEL):raise PublishBlocked('Crosspost configuration brand mismatch')
    for p,b in config['platforms'].items():
        if p not in PLATFORMS or b.get('vault_section')!=f'social_{SOCIAL_CHANNEL}_{p}':
            raise PublishBlocked('Crosspost account vault reference is not Shloka-bound')
    with connection(home):pass
    return config


@contextmanager
def connection(home):
    home=Path(home);home.mkdir(parents=True,exist_ok=True)
    db=sqlite3.connect(home/'outbox.sqlite3',timeout=30);db.row_factory=sqlite3.Row
    db.execute('PRAGMA journal_mode=WAL')
    db.execute('''CREATE TABLE IF NOT EXISTS outbox(
      id TEXT PRIMARY KEY,platform TEXT,source_video_id TEXT,media_sha256 TEXT,permission_id TEXT,
      account_id TEXT,status TEXT,payload TEXT,checkpoint TEXT DEFAULT '{}',attempts INTEGER DEFAULT 0,
      next_attempt REAL DEFAULT 0,lease_until REAL DEFAULT 0,error TEXT DEFAULT '',created REAL,updated REAL,
      UNIQUE(platform,source_video_id,media_sha256))''')
    try:
        with db:yield db
    finally:db.close()


def bound_path(root,name):
    path=(Path(root)/str(name)).resolve()
    if not path.is_relative_to(Path(root).resolve()):raise PublishBlocked('Crosspost asset escapes mission')
    return path


def released_source(root,manifest,config):
    binding=read(Path(root)/'channel-binding.json')
    if binding.get('brand')!=BRAND or binding.get('channel_id')!=CHANNEL:
        raise PublishBlocked('Mission is not the Shloka channel')
    receipt=read(bound_path(root,manifest['source_public_receipt']))
    video=str(manifest['source_video_id'])
    if not receipt.get('verified') or receipt.get('video_id')!=video:
        raise PublishBlocked('Verified public source receipt required')
    if receipt.get('states',{}).get(video)!='public' and receipt.get('privacy')!='public':
        raise PublishBlocked('Private/unreleased videos are not crosspost sources')
    at=(receipt.get('authorization') or {}).get('at') or receipt.get('verified_at') or ''
    if not at or at[:10]<config.get('start_date','2026-12-05'):
        raise PublishBlocked('Source predates the configured crosspost start date')


def gate(item,binding):
    if not binding.get('account_id'):return 'BLOCKED_ACCOUNT','Shloka account is not bound'
    if binding.get('paused',True):return 'PAUSED','Platform is paused'
    if not universe.connections()[BRAND][item['platform']]['on']:return 'PAUSED','Switched off in ONE UNIVERSE'
    approval=item['approval'];platform=item['platform']
    if approval.get('target_ids',{}).get(platform)!=binding['account_id']:
        return 'BLOCKED_PERMISSION','Approval target does not match the bound account'
    if platform not in approval.get('platforms',[]) or approval.get('approved') is not True:
        return 'BLOCKED_PERMISSION','No publishing permission for this platform'
    rights=item['rights'];mode=rights.get('mode')
    if mode=='platform_native':
        if rights.get('youtube_audio_removed') is not True:return 'BLOCKED_RIGHTS','YouTube library audio must be removed'
        return 'WAITING_MOBILE_MUSIC','Attach music from this platform own catalogue on the bound mobile account'
    if (mode!='original_crossplatform' or rights.get('verified') is not True
            or rights.get('media_sha256')!=item['media_sha256'] or not rights.get('evidence')):
        return 'BLOCKED_RIGHTS','Verified cross-platform audio rights required'
    if platform=='instagram' and binding.get('login')!='facebook' and (not public_https(item.get('public_video_url',''))
            or item.get('public_video_url_sha256')!=item['media_sha256']):
        return 'BLOCKED_MEDIA_HOST','Instagram API requires a hash-bound publicly accessible HTTPS video URL'
    return 'READY',''


def phone_started(home,platform,video):
    if not (Path(home)/'mobile.sqlite3').exists():return False
    from .mobile_queue import TERMINAL,database
    with database(home) as db:
        return any(r['state'] != 'BY_API' and (r['flight'] or r['state'] in TERMINAL|{'RUNNING'}
                   or json.loads(r['checkpoint'])) for r in db.execute(
                   "SELECT state,checkpoint,json_extract(payload,'$.universe_flight') AS flight "
                   'FROM deliveries WHERE platform=? AND source=?',(platform,video)))


def flight_api_reserved(home, platform, video):
    if not (Path(home)/'outbox.sqlite3').exists():return False
    with connection(home) as db:
        return db.execute("""SELECT 1 FROM outbox WHERE platform=? AND source_video_id=?
             AND json_extract(payload,'$.universe_flight') IS NOT NULL LIMIT 1""",(platform,video)).fetchone() is not None


def can_stage_for_flight(row, flight, *, started):
    """Only an untouched legacy row may be adopted; an assigned flight never changes."""
    return row['flight'] == flight or (row['flight'] is None and flight is not None and not started)


def route(home,manifest,sha,platform):
    """Owner's rule: a song from the app's own library goes by phone, our own song goes by API.

    The API is used only when it could really post this file now; until then the phone keeps doing it.
    Whichever route started a video finishes it, so it can never be posted by both.
    """
    home=Path(home);video=manifest['source_video_id']
    if flight_api_reserved(home,platform,video):return 'api'
    policy=read(home/'mobile-policy.json') if (home/'mobile-policy.json').exists() else {}
    if policy.get('api_route_enabled') is not True:return 'phone'
    with connection(home) as db:
        if any(r['status'] in {'PUBLISHED','UNKNOWN','LEASED'} or json.loads(r['checkpoint']) for r in
               db.execute('SELECT status,checkpoint FROM outbox WHERE platform=? AND source_video_id=?',(platform,video))):return 'api'
    if phone_started(home,platform,video):return 'phone'
    item={'platform':platform,'approval':manifest.get('approval') or {},'rights':manifest.get('rights') or {},'media_sha256':sha,
          'public_video_url':manifest.get('public_video_url',''),'public_video_url_sha256':manifest.get('public_video_url_sha256','')}
    return 'api' if gate(item,initialize(home)['platforms'][platform])[0]=='READY' else 'phone'


def prepare_api(home,path):
    """Queue only the platforms whose song may go by API. Local work, nothing is sent."""
    path=Path(path).resolve();m=read(path);sha=digest(bound_path(path.parent.parent,m['media']))
    chosen=[p for p in PLATFORMS if route(home,m,sha,p)=='api']
    return prepare(home,path,chosen) if chosen else []


def api_due(home):
    with connection(home) as db:
        return bool(db.execute("""SELECT 1 FROM outbox WHERE status IN ('READY','RETRY') AND next_attempt<=?
             AND json_extract(payload,'$.universe_flight') IS NULL LIMIT 1""",(time.time(),)).fetchone())


def prepare(home,manifest_path,platforms=PLATFORMS):
    config=initialize(home);manifest_path=Path(manifest_path).resolve()
    root=manifest_path.parent.parent;m=read(manifest_path)
    if m.get('brand')!=BRAND or m.get('channel_id')!=CHANNEL:raise PublishBlocked('Crosspost manifest brand mismatch')
    released_source(root,m,config)
    media=bound_path(root,m['media'])
    if not media.is_file() or media.suffix.lower()!='.mp4':raise PublishBlocked('Approved local MP4 required')
    sha=digest(media);clean=read(bound_path(root,m['clean_master_receipt']));approval=m.get('approval') or {}
    retain_cta = (clean.get('contains_youtube_subscribe') is True
                  and approval.get('retain_existing_cta') is True
                  and approval.get('media_sha256') == sha
                  and (m.get('rights') or {}).get('mode') == 'original_crossplatform')
    if (clean.get('media_sha256')!=sha or (clean.get('contains_youtube_subscribe') is not False and not retain_cta)
            or clean.get('contains_youtube_library_audio') is not False
            or clean.get('platform_watermark_free') is not True):
        raise PublishBlocked('Need a clean hash-bound Meta master without YouTube CTA, captured song or platform watermark')
    if approval.get('media_sha256')!=sha or not approval.get('permission_id'):
        raise PublishBlocked('Media-specific crosspost approval required')
    rights=m.get('rights') or {}
    if rights.get('mode')=='original_crossplatform':
        evidence=read(bound_path(root,rights.get('evidence','')))
        if (evidence.get('verified') is not True or evidence.get('media_sha256')!=sha
                or not set(PLATFORMS)<=set(evidence.get('platforms',[]))):
            raise PublishBlocked('Cross-platform rights review does not cover this media and both targets')
    seo_path=bound_path(root,m.get('source_seo_receipt','publishing/youtube-seo-package.json'))
    if read(seo_path).get('owner')!='ARES':raise PublishBlocked('ARES source SEO receipt required')
    queued=[];now=time.time()
    for platform in platforms:
        meta=m.get('platform_metadata',{}).get(platform,{})
        if not meta.get('caption') or not meta.get('title'):raise PublishBlocked('Platform-specific title/caption required')
        if 'subscribe' in meta['caption'].casefold():raise PublishBlocked('Meta copy must use Follow, not YouTube Subscribe')
        item={'platform':platform,'source_video_id':m['source_video_id'],'media':str(media),'media_sha256':sha,
              'permission_id':approval['permission_id'],'approval':approval,'rights':m.get('rights') or {},
              'title':meta['title'],'caption':meta['caption'],'public_video_url':m.get('public_video_url',''),
              'public_video_url_sha256':m.get('public_video_url_sha256',''),'mission_root':str(root),
              'universe_flight':m.get('universe_flight')}
        item['provenance']={'ares_source_seo':{'path':str(seo_path),'sha256':digest(seo_path)},
            'alankaar_clean_master':{'path':str(bound_path(root,m['clean_master_receipt'])),'sha256':sha},
            'meta_caption_review':'media-specific crosspost approval; no separate agent job claimed'}
        state,reason=gate(item,config['platforms'][platform]);ident=hashlib.sha256(
            json.dumps([BRAND,platform,m['source_video_id'],sha]).encode()).hexdigest()[:32]
        with connection(home) as db:
            db.execute('BEGIN IMMEDIATE')
            # A Meta-only CTA copy and its sealed source are two files for one delivery.
            other = db.execute('''SELECT 1 FROM outbox WHERE platform=? AND source_video_id=? AND id<>?
                AND (? OR json_extract(payload,'$.approval.source_media_sha256') IS NOT NULL) LIMIT 1''',
                (platform, item['source_video_id'], ident, bool(approval.get('source_media_sha256')))).fetchone()
            if other:
                queued.append({'id':ident,'platform':platform,'status':'BLOCKED_FLIGHT_OWNER'});continue
            old=db.execute("SELECT *,json_extract(payload,'$.universe_flight') AS flight FROM outbox WHERE id=?",(ident,)).fetchone()
            if old:
                started = (old['status'] in {'PUBLISHED','UNKNOWN','LEASED','RETRY'}
                           or old['attempts'] > 0 or bool(json.loads(old['checkpoint'])))
                if not can_stage_for_flight(old,item['universe_flight'],started=started):
                    queued.append({'id':ident,'platform':platform,'status':'BLOCKED_FLIGHT_OWNER'});continue
                if old['status'] in {'PUBLISHED','UNKNOWN','LEASED','RETRY'} or json.loads(old['checkpoint']):
                    queued.append({'id':ident,'platform':platform,'status':old['status']});continue
            db.execute('''INSERT INTO outbox(id,platform,source_video_id,media_sha256,permission_id,
               account_id,status,payload,error,created,updated) VALUES(?,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(id) DO UPDATE SET account_id=excluded.account_id,status=excluded.status,
               payload=excluded.payload,error=excluded.error,permission_id=excluded.permission_id,updated=excluded.updated''',
               (ident,platform,m['source_video_id'],sha,approval['permission_id'],config['platforms'][platform].get('account_id'),
                state,json.dumps(item,ensure_ascii=False),reason,now,now))
        queued.append({'id':ident,'platform':platform,'status':state})
        if state=='WAITING_MOBILE_MUSIC':
            write(root/f'publishing/meta-{platform}-mobile-handoff.json',{
                'brand':BRAND,'outbox_id':ident,'target_account_id':config['platforms'][platform]['account_id'],
                'video':str(media),'media_sha256':sha,'platform':platform,'caption':meta['caption'],
                'action':'Verify bound account, attach this platform licensed native catalogue song, then publish once',
                'song':item['rights'].get('native_song',{}),'status':state})
    return queued


def status(home):
    mobile_policy=Path(home)/'mobile-policy.json'
    if mobile_policy.exists() and read(mobile_policy).get('enabled') is True:
        from .mobile_queue import status as mobile_status
        return {'brand':BRAND,'route':'native_app_ui','mobile':mobile_status(home)}
    config=initialize(home)
    with connection(home) as db:
        rows=db.execute('SELECT id,platform,source_video_id,media_sha256,account_id,status,attempts,next_attempt,error,checkpoint FROM outbox ORDER BY created').fetchall()
    return {'brand':BRAND,'platforms':{p:{'paused':b.get('paused',True),'bound':bool(b.get('account_id')),
              'vault_section':b['vault_section']} for p,b in config['platforms'].items()},
            'outbox':[dict(row) for row in rows]}


def worker(home,*,platform=None,publish_authorized=False,adapter_factory=ReelAdapter,now=None,reconcile_id=None,target_id=None,flight_id=None):
    config=initialize(home);now=time.time() if now is None else now
    if not publish_authorized and not reconcile_id:return {'status':'DRY_RUN','published':False}
    with connection(home) as db:
        db.execute('BEGIN IMMEDIATE')
        db.execute("""UPDATE outbox SET status='UNKNOWN',lease_until=0,error='Worker lease expired; reconcile before retry'
                   WHERE status='LEASED' AND lease_until<? AND json_extract(payload,'$.universe_flight') IS ?""",(now,flight_id))
        if reconcile_id:
            row=db.execute("SELECT * FROM outbox WHERE id=? AND json_extract(payload,'$.universe_flight') IS ?",(reconcile_id,flight_id)).fetchone()
        else:row=db.execute("""SELECT * FROM outbox WHERE status IN ('READY','RETRY') AND next_attempt<=?
             AND (? IS NULL OR platform=?) AND (? IS NULL OR id=?)
             AND json_extract(payload,'$.universe_flight') IS ?
             ORDER BY created LIMIT 1""",(now,platform,platform,target_id,target_id,flight_id)).fetchone()
        if not row:return {'status':'IDLE','published':False}
        row=dict(row)
        if row['status']=='PUBLISHED':return {'id':row['id'],'status':'PUBLISHED','published':True}
        if reconcile_id and row['status'] not in {'UNKNOWN','RETRY'}:
            return {'id':row['id'],'status':row['status'],'published':False}
        db.execute("UPDATE outbox SET status='LEASED',lease_until=?,attempts=attempts+1,updated=? WHERE id=?",(now+300,now,row['id']))
    item=json.loads(row['payload']);checkpoint=json.loads(row['checkpoint']);binding=config['platforms'][row['platform']]
    attempt=row['attempts']+1
    def persist(value):
        with connection(home) as db:
            changed=db.execute("UPDATE outbox SET checkpoint=?,updated=? WHERE id=? AND status='LEASED' AND attempts=?",
                               (json.dumps(value),time.time(),row['id'],attempt)).rowcount
        if not changed:raise UnknownOutcome('Outbox lease expired before checkpoint was saved')
    try:
        state,reason=gate(item,binding)
        if state!='READY':outcome={'status':state,'reason':reason,'checkpoint':checkpoint}
        elif binding['account_id']!=row['account_id']:raise PublishBlocked('Outbox target changed; fresh account approval required')
        elif digest(Path(item['media']))!=row['media_sha256']:raise PublishBlocked('Approved media changed')
        elif phone_started(home,row['platform'],row['source_video_id']):raise PublishBlocked('The phone route already took this video')
        elif universe.form(BRAND,row['platform'],item['media'])=='video':raise PublishBlocked('Only an upright reel goes out as a Reel')
        else:
            if reconcile_id and checkpoint.get('phase') not in {'create_sent','upload_sent','publish_sent','publish_confirm_pending','published','processing'}:
                raise PublishBlocked('No submitted operation exists to reconcile')
            adapter=adapter_factory(row['platform'],binding,config.get('api_version','v27.0'))
            outcome=(adapter.reconcile(item,checkpoint,persist) if reconcile_id else adapter.step(item,checkpoint,persist))
    except UnknownOutcome:
        outcome={'status':'UNKNOWN','reason':'Meta write outcome unknown; read-back reconciliation required'}
    except ReadFailure:
        outcome={'status':'RETRY','reason':'Meta status read failed; bounded retry','delay':min(3600,30*2**min(row['attempts'],6))}
    except Exception as exc:
        # Never put raw API/provider errors or credential values in the queue.
        outcome={'status':'BLOCKED','reason':type(exc).__name__+': account, media or publishing gate requires review'}
    next_at=now+max(10,float(outcome.get('delay',30))) if outcome['status']=='RETRY' else 0
    with connection(home) as db:
        changed=db.execute("""UPDATE outbox SET status=?,error=?,next_attempt=?,lease_until=0,updated=?
                            WHERE id=? AND status='LEASED' AND attempts=?""",
             (outcome['status'],outcome.get('reason',''),next_at,time.time(),row['id'],attempt)).rowcount
    if not changed:return {'id':row['id'],'platform':row['platform'],'status':'UNKNOWN','published':False}
    if outcome['status']=='PUBLISHED' and not item.get('universe_flight'):
        try:universe.begin(BRAND,row['platform'],item['title'],'Reel').landed(permalink=(outcome.get('checkpoint') or {}).get('permalink'))
        except universe.SwitchedOff:pass  # switched off while Meta was already publishing
    return {'id':row['id'],'platform':row['platform'],'status':outcome['status'],'published':outcome['status']=='PUBLISHED'}


def drain(home,platform,*,budget_seconds=180,adapter_factory=ReelAdapter):
    """Finish the normal multi-phase flow today; bound waits and unsafe outcomes."""
    deadline=time.monotonic()+budget_seconds;reconcile_id=None;result={'status':'IDLE','published':False}
    for _ in range(16):
        if time.monotonic()>=deadline:return result
        result=worker(home,platform=platform,publish_authorized=True,
                      adapter_factory=adapter_factory,reconcile_id=reconcile_id)
        if result['status'] not in {'RETRY','UNKNOWN'}:return result
        with connection(home) as db:
            row=db.execute('SELECT checkpoint,next_attempt FROM outbox WHERE id=?',(result['id'],)).fetchone()
        if result['status']=='UNKNOWN':
            if not json.loads(row['checkpoint']).get('remote_id'):return result
            reconcile_id=result['id'];wait=10
        else:
            reconcile_id=None;wait=max(0,float(row['next_attempt'])-time.time())
        if wait>deadline-time.monotonic():return result
        while wait>0:
            part=min(wait,30);time.sleep(part);wait-=part
    return result


def daily(home,outputs,*,publish_authorized=False):
    # Native app delivery is isolated from Graph credentials and verification.
    mobile_policy=Path(home)/'mobile-policy.json'
    if mobile_policy.exists() and read(mobile_policy).get('enabled') is True:
        from .mobile_queue import daily as mobile_daily
        return mobile_daily(home,outputs,publish_authorized=publish_authorized)
    initialize(home);prepared=[];blocked=[]
    # Explicit clean-media commissions only. Private runs, raw draft files and
    # an arbitrary latest master never become sources merely because they exist.
    for path in sorted(Path(outputs).glob('*/publishing/meta-crosspost-ready*.json')):
        try:prepared.extend(prepare(home,path))
        except Exception as exc:blocked.append({'manifest':str(path),'reason':type(exc).__name__})
    if publish_authorized:
        with ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(lambda p:drain(home,p),PLATFORMS))
    else:results=[worker(home,platform=p,publish_authorized=False) for p in PLATFORMS]
    result={'prepared':prepared,'blocked_inputs':blocked,'worker_results':results,'published':any(r['published'] for r in results)}
    write(Path(home)/'daily-last-run.json',result);return result


def reconcile_mobile(home,ident,receipt_path,*,owner_verifier=verify_mobile_owner):
    """Seal a native-music completion only with account/recording/excerpt/sync proof."""
    config=initialize(home);proof=read(Path(receipt_path))
    with connection(home) as db:
        row=db.execute('SELECT * FROM outbox WHERE id=?',(ident,)).fetchone()
        if not row:raise PublishBlocked('Unknown mobile outbox id')
        item=json.loads(row['payload']);platform=row['platform'];binding=config['platforms'][platform]
        if item.get('universe_flight'):
            raise PublishBlocked('This delivery belongs to the Ek Udaan flight')
        if (item['approval'].get('target_ids',{}).get(platform)!=binding.get('account_id')
                or not binding.get('account_id') or item['approval'].get('approved') is not True):
            raise PublishBlocked('Native completion target is not approved and bound')
        song=(item['rights'].get('native_song') or {}).get(platform,{})
        actual=proof.get('native_music') or {}
        if (item['rights'].get('mode')!='platform_native' or song.get('verified') is not True
                or not song.get('catalog_id') or actual.get('catalog_id')!=song['catalog_id']
                or actual.get('title')!=song.get('title') or actual.get('artist')!=song.get('artist')
                or actual.get('word_marker_sync_verified') is not True
                or actual.get('excerpt_start_seconds') is None or not actual.get('excerpt_duration_seconds')
                or proof.get('account_id')!=binding.get('account_id') or proof.get('platform')!=platform
                or proof.get('media_sha256')!=row['media_sha256'] or not proof.get('identity_verified')
                or proof.get('published') is not True or not proof.get('remote_id') or not proof.get('evidence')):
            raise PublishBlocked('Native music completion needs verified account, exact recording, excerpt and word-sync evidence')
        host=__import__('urllib.parse',fromlist=['urlparse']).urlparse(proof.get('permalink','')).hostname
        expected='instagram.com' if platform=='instagram' else 'facebook.com'
        if not host or not (host==expected or host.endswith('.'+expected)):
            raise PublishBlocked('Native publication permalink is not from the target platform')
        remote_permalink=owner_verifier(platform,binding,proof['remote_id'],config.get('api_version','v27.0'))
        if remote_permalink.rstrip('/')!=proof['permalink'].rstrip('/'):
            raise PublishBlocked('Native publication permalink does not match the verified owner read-back')
        changed=db.execute("""UPDATE outbox SET status='PUBLISHED',checkpoint=?,error='',lease_until=0,updated=?
                           WHERE id=? AND json_extract(payload,'$.universe_flight') IS NULL AND status<>'LEASED'""",
            (json.dumps({'phase':'published','mobile_proof':str(Path(receipt_path).resolve()),
                'proof_sha256':digest(Path(receipt_path)),'remote_id':proof['remote_id'],'permalink':proof['permalink']}),time.time(),ident)).rowcount
        if not changed:raise PublishBlocked('Delivery ownership changed during mobile reconciliation')
    return {'id':ident,'platform':platform,'status':'PUBLISHED','published':True}


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--home',default=str(DEFAULT_HOME))
    sub=parser.add_subparsers(dest='command',required=True)
    sub.add_parser('init');sub.add_parser('status')
    p=sub.add_parser('prepare');p.add_argument('manifest')
    p=sub.add_parser('daily');p.add_argument('--outputs',required=True);p.add_argument('--publish-authorized',action='store_true')
    p=sub.add_parser('worker');p.add_argument('--platform',choices=PLATFORMS);p.add_argument('--publish-authorized',action='store_true')
    p=sub.add_parser('reconcile');p.add_argument('outbox_id')
    p=sub.add_parser('reconcile-mobile');p.add_argument('outbox_id');p.add_argument('receipt')
    p=sub.add_parser('complete-mobile');p.add_argument('outbox_id');p.add_argument('receipt')
    args=parser.parse_args();home=Path(args.home)
    if args.command=='init':result={'config':str(home/'config.json'),'platforms':initialize(home)['platforms']}
    elif args.command=='status':result=status(home)
    elif args.command=='prepare':result=prepare(home,args.manifest)
    elif args.command=='worker':result=worker(home,platform=args.platform,publish_authorized=args.publish_authorized)
    elif args.command=='reconcile':result=worker(home,reconcile_id=args.outbox_id)
    elif args.command in {'reconcile-mobile','complete-mobile'}:result=reconcile_mobile(home,args.outbox_id,args.receipt)
    else:result=daily(home,args.outputs,publish_authorized=args.publish_authorized)
    print(json.dumps(result,ensure_ascii=True))


if __name__=='__main__':main()
