"""Shloka native Meta delivery: durable, serial, evidence-gated phone jobs.

Graph publishing remains separate. UI publication is explicitly labelled
PUBLISHED_UI_VERIFIED and never passed off as Graph owner verification.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from .. import universe
from .core import read, write, digest
from .crosspost import (BRAND, CHANNEL, PLATFORMS, api_due, bound_path, can_stage_for_flight, drain,
                        flight_api_reserved, prepare_api, released_source, route)

SCHEMA = 'one.shloka-native-meta/v1'
TERMINAL = {'PUBLISHED_UI_VERIFIED', 'UNKNOWN'}


class GateError(RuntimeError):
    pass


class HumanRequired(GateError):
    pass


@contextmanager
def database(home):
    home = Path(home); home.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(home/'mobile.sqlite3', timeout=20)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA journal_mode=WAL')
    db.executescript('''
      CREATE TABLE IF NOT EXISTS deliveries(
        id TEXT PRIMARY KEY, platform TEXT NOT NULL, source TEXT NOT NULL,
        media_sha256 TEXT NOT NULL, payload TEXT NOT NULL, state TEXT NOT NULL,
        checkpoint TEXT NOT NULL DEFAULT '{}', next_attempt REAL DEFAULT 0,
        attempts INTEGER DEFAULT 0, error TEXT DEFAULT '', updated REAL NOT NULL,
        UNIQUE(platform,source,media_sha256));
      CREATE TABLE IF NOT EXISTS lease(
        resource TEXT PRIMARY KEY, owner TEXT NOT NULL, until_time REAL NOT NULL);
      CREATE TABLE IF NOT EXISTS events(
        id INTEGER PRIMARY KEY, delivery TEXT, event TEXT, at REAL, detail TEXT);
    ''')
    try:
        with db: yield db
    finally: db.close()


def policy(home):
    p = read(Path(home)/'mobile-policy.json')
    if p.get('schema') != SCHEMA or p.get('brand') != BRAND or p.get('channel_id') != CHANNEL:
        raise GateError('Wrong native-mobile policy identity')
    if p.get('phone_serial') != '9fdb7f8d':
        raise GateError('Wrong paired phone')
    return p


def key(platform, source, sha):
    return hashlib.sha256(json.dumps([BRAND,platform,source,sha]).encode()).hexdigest()[:32]


def ingest(home, path, platforms=PLATFORMS):
    p=policy(home); path=Path(path).resolve(); root=path.parent.parent; m=read(path)
    if m.get('brand')!=BRAND or m.get('channel_id')!=CHANNEL:
        raise GateError('Wrong source channel')
    released_source(root,m,{'start_date':p['start_date']})
    media=bound_path(root,m['media']); sha=digest(media)
    clean=read(bound_path(root,m['clean_master_receipt'])); approval=m.get('approval',{})
    if (approval.get('approved') is not True or approval.get('media_sha256')!=sha
            or not approval.get('permission_id') or clean.get('media_sha256')!=sha
            or clean.get('contains_youtube_subscribe') is not False
            or clean.get('contains_youtube_library_audio') is not False
            or clean.get('platform_watermark_free') is not True):
        raise GateError('Clean master / approval hash mismatch')
    if read(bound_path(root,m.get('source_seo_receipt','publishing/youtube-seo-package.json'))).get('owner')!='ARES':
        raise GateError('ARES source package required')
    rights=m.get('rights',{})
    if rights.get('mode')=='original_crossplatform':
        evidence=read(bound_path(root,rights.get('evidence','')))
        if (rights.get('verified') is not True or rights.get('media_sha256')!=sha
                or evidence.get('verified') is not True or evidence.get('media_sha256')!=sha
                or not set(PLATFORMS)<=set(evidence.get('platforms',[]))):
            raise GateError('Original embedded audio needs hash-bound cross-platform rights evidence')
    elif rights.get('mode')!='platform_native' or rights.get('youtube_audio_removed') is not True:
        raise GateError('Native route needs a silent clean master or licensed embedded original audio')
    rows=[]
    for platform in platforms:
        binding=p['accounts'][platform]; meta=m['platform_metadata'][platform]
        if platform not in approval.get('platforms',[]) or approval.get('target_ids',{}).get(platform)!=binding['account_id']:
            raise GateError('Exact platform target approval required')
        if not 1<=len(meta.get('caption',''))<=2200 or 'subscribe' in meta['caption'].casefold():
            raise GateError('Invalid platform caption')
        ident=key(platform,m['source_video_id'],sha)
        by_api = route(home,m,sha,platform)=='api'
        plan=m.get('mobile_plans',{}).get(platform)
        payload={'root':str(root),'manifest':str(path),'media':str(media),
                 'platform':platform,'source':m['source_video_id'],'media_sha256':sha,
                 'account':binding,'caption':meta['caption'],'plan':plan,'audio_mode':rights.get('mode'),
                 'universe_flight':m.get('universe_flight')}
        state='BLOCKED_HUMAN' if p.get('holds',{}).get(platform) else ('READY' if plan else 'BLOCKED_PLAN')
        with database(home) as db:
            db.execute('BEGIN IMMEDIATE')
            old=db.execute("SELECT *,json_extract(payload,'$.universe_flight') AS flight FROM deliveries WHERE id=?",(ident,)).fetchone()
            if old:
                started = (old['state'] in TERMINAL|{'RUNNING','RETRY'} or old['attempts'] > 0
                           or bool(json.loads(old['checkpoint'])))
                if not can_stage_for_flight(old,payload['universe_flight'],started=started):
                    rows.append({'id':ident,'platform':platform,'state':'BLOCKED_FLIGHT_OWNER'});continue
                if old['state'] in TERMINAL|{'RUNNING','RETRY'} or json.loads(old['checkpoint']):
                    rows.append({'id':ident,'platform':platform,'state':old['state']});continue
            if by_api:
                if old and old['flight'] is None:
                    db.execute("UPDATE deliveries SET state='BY_API',error='',updated=? WHERE id=?",(time.time(),ident))
                rows.append({'id':ident,'platform':platform,'state':'BY_API'});continue
            db.execute('''INSERT INTO deliveries(id,platform,source,media_sha256,payload,state,updated)
                VALUES(?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET
                payload=excluded.payload,state=excluded.state,updated=excluded.updated''',
                (ident,platform,m['source_video_id'],sha,json.dumps(payload,ensure_ascii=False),state,time.time()))
            if state=='BLOCKED_HUMAN':
                db.execute('UPDATE deliveries SET error=? WHERE id=?',
                           ('Native account needs owner human verification',ident))
            elif not plan:
                db.execute('UPDATE deliveries SET error=? WHERE id=?',
                           ('Inspected native app recipe and platform-specific excerpt proof are missing',ident))
        rows.append({'id':ident,'platform':platform,'state':state})
    return rows


def checkpoint(home, ident, state, data, error='', delay=0):
    with database(home) as db:
        db.execute('UPDATE deliveries SET state=?,checkpoint=?,error=?,next_attempt=?,updated=? WHERE id=?',
                   (state,json.dumps(data),error,time.time()+delay,time.time(),ident))
        db.execute('INSERT INTO events(delivery,event,at,detail) VALUES(?,?,?,?)',
                   (ident,state,time.time(),json.dumps({'step':data.get('step'),'error':error})))


def verify_plan(payload, plan):
    if (plan.get('schema')!='one.meta-phone-plan/v1'
            or plan.get('media_sha256')!=payload['media_sha256']
            or plan.get('platform')!=payload['platform']
            or plan.get('account_id')!=payload['account']['account_id']):
        raise GateError('Phone plan does not belong to this account and media')
    music=plan.get('music',{})
    if not music.get('title') or not music.get('artist') or not music.get('reference'):
        raise GateError('Native recording and diagnostic reference required')
    reference=bound_path(payload['root'],music['reference'])
    if digest(reference)!=music.get('reference_sha256'):
        raise GateError('Native reference changed')
    if not isinstance(music.get('excerpt_start_seconds'),(int,float)):
        raise GateError('Exact native excerpt mapping required')
    if not plan.get('steps') or not any(s.get('action')=='sync' for s in plan['steps']):
        raise GateError('Live preview sync stage required')
    # This is a replayable inspected app recipe, not arbitrary Python/shell.
    allowed={'launch','share_media','tap','tap_visual','text','drag','back','sync','assert','publish','copy_link'}
    if any(s.get('action') not in allowed for s in plan['steps']):
        raise GateError('Unsupported native phone operation')
    if sum(s.get('action')=='publish' for s in plan['steps'])!=1:
        raise GateError('Exactly one journalled publish operation required')


def worker(home, *, publish_authorized=False, adapter_factory=None, target_id=None, flight_id=None):
    p=policy(home)
    if not p.get('enabled') or not publish_authorized:
        return {'status':'PAUSED','published':False}
    from .mobile_native import NativePhone
    adapter_factory=adapter_factory or NativePhone
    owner=__import__('uuid').uuid4().hex; now=time.time()
    with database(home) as db:
        db.execute('BEGIN IMMEDIATE')
        # A dead owner may have posted; do not replay its UI writes.
        db.execute("""UPDATE deliveries SET state='UNKNOWN',error='Interrupted phone operation; reconcile before retry'
                   WHERE state='RUNNING' AND updated<? AND json_extract(payload,'$.universe_flight') IS ?""",(now-1800,flight_id))
        lease=db.execute('SELECT * FROM lease WHERE resource=?',(p['phone_serial'],)).fetchone()
        if lease and lease['until_time']>now:return {'status':'QUEUED_PHONE_BUSY','published':False}
        # Only platforms the owner left switched on in ONE UNIVERSE; the others wait here untouched.
        choices=universe.connections()[BRAND]; on=[q for q in PLATFORMS if choices[q]['on']]
        row=db.execute(f"""SELECT * FROM deliveries WHERE state IN ('READY','RETRY') AND next_attempt<=?
             AND platform IN ({','.join('?'*len(on))}) AND (? IS NULL OR id=?)
             AND json_extract(payload,'$.universe_flight') IS ?
             ORDER BY updated LIMIT 1""",(now,*on,target_id,target_id,flight_id)).fetchone()
        if not row:return {'status':'IDLE','published':False}
        db.execute('INSERT OR REPLACE INTO lease VALUES(?,?,?)',(p['phone_serial'],owner,now+1800))
        db.execute("UPDATE deliveries SET state='RUNNING',attempts=attempts+1,updated=? WHERE id=?",(now,row['id']))
    row=dict(row); item=json.loads(row['payload']); cp=json.loads(row['checkpoint'])
    try:
        if flight_api_reserved(home,item['platform'],item['source']):
            raise GateError('This video is reserved for an Ek Udaan API delivery')
        # Re-read authorization and provenance even for resumed jobs.
        manifest=read(item['manifest'])
        if p.get('holds',{}).get(item['platform']):raise HumanRequired('Native account needs owner human verification')
        released_source(Path(item['root']),manifest,{'start_date':p['start_date']})
        if (digest(item['media'])!=item['media_sha256'] or manifest.get('approval',{}).get('approved') is not True
                or manifest['approval'].get('media_sha256')!=item['media_sha256']
                or manifest['approval'].get('target_ids',{}).get(item['platform'])!=item['account']['account_id']
                or p['accounts'][item['platform']]!=item['account']):
            raise GateError('Media, account or approval changed')
        plan=read(bound_path(item['root'],item['plan'])); verify_plan(item,plan)
        plan_sha=digest(bound_path(item['root'],item['plan']))
        if cp.get('plan_sha256',plan_sha)!=plan_sha:raise GateError('Cannot resume a changed plan')
        manifest_sha=digest(item['manifest'])
        if cp.get('manifest_sha256',manifest_sha)!=manifest_sha:raise GateError('Cannot resume a changed source manifest')
        cp['plan_sha256']=plan_sha
        cp['manifest_sha256']=manifest_sha
        def save():
            checkpoint(home,row['id'],'RUNNING',cp)
            with database(home) as db:
                if db.execute('UPDATE lease SET until_time=? WHERE resource=? AND owner=?',
                              (time.time()+1800,p['phone_serial'],owner)).rowcount!=1:
                    raise GateError('Phone lease lost')
        with adapter_factory(p,item,plan,Path(home)/'evidence'/row['id']) as phone:
            phone.preflight()
            for index in range(int(cp.get('step',0)),len(plan['steps'])):
                step=plan['steps'][index]; cp['step']=index
                # Persist BEFORE any UI write; a lost response is never retried.
                if step['action']=='publish':
                    if not all(cp.get(k) for k in ('identity_verified','caption_verified','music_verified','sync_verified','cross_share_off')):
                        raise GateError('Publish gate: account, caption, song, sync and cross-share checks required')
                    cp['publish_sent']=True
                cp['operation_pending']=step['action'];save()
                proof=phone.step(step,cp)
                cp.update(proof or {});cp.pop('operation_pending',None);cp['step']=index+1;save()
            if not cp.get('permalink') or not cp.get('published_identity_verified'):
                raise GateError('Published owner and permalink read-back required')
        checkpoint(home,row['id'],'PUBLISHED_UI_VERIFIED',cp)
        if not item.get('universe_flight'):
            try:universe.begin(BRAND,item['platform'],item.get('title') or item.get('caption') or 'Shloka Reel','Reel, by phone').landed('Read back in the phone app.',cp['permalink'])
            except universe.SwitchedOff:pass  # switched off while the phone was already posting
        return {'id':row['id'],'platform':item['platform'],'status':'PUBLISHED_UI_VERIFIED','published':True,'permalink':cp['permalink'],'verification':'native_app_ui_not_graph'}
    except Exception as exc:
        uncertain=bool(cp.get('publish_sent') or cp.get('operation_pending') in {'tap','drag','text','share_media','publish'})
        state='UNKNOWN' if uncertain else ('BLOCKED_HUMAN' if isinstance(exc,HumanRequired) else ('BLOCKED' if isinstance(exc,GateError) else 'RETRY'))
        if isinstance(exc,HumanRequired):
            p.setdefault('holds',{})[item['platform']]='HUMAN_VERIFICATION_REQUIRED'
            write(Path(home)/'mobile-policy.json',p)
        reason=str(exc) if isinstance(exc,GateError) else type(exc).__name__
        checkpoint(home,row['id'],state,cp,reason,min(3600,30*2**min(row['attempts'],6)))
        return {'id':row['id'],'status':state,'published':False,'reason':reason}
    finally:
        with database(home) as db:db.execute('DELETE FROM lease WHERE resource=? AND owner=?',(p['phone_serial'],owner))


def status(home):
    p=policy(home)
    with database(home) as db:
        rows=[dict(r) for r in db.execute('SELECT id,platform,source,state,error,attempts,next_attempt FROM deliveries ORDER BY updated')]
    return {'enabled':p.get('enabled',False),'account_holds':p.get('holds',{}),'deliveries':rows,'chat_session_required':False}


def daily(home, outputs, *, publish_authorized=False):
    result={'prepared':[],'blocked_inputs':[],'worker_results':[],'published':False}
    for path in sorted(Path(outputs).glob('*/publishing/meta-crosspost-ready*.json')):
        try:result['prepared'].extend(ingest(home,path))
        except Exception as exc:result['blocked_inputs'].append({'manifest':str(path),'reason':type(exc).__name__})
    if policy(home).get('api_route_enabled') is True:
        for path in sorted(Path(outputs).glob('*/publishing/meta-crosspost-ready*.json')):
            try:prepare_api(home,path)
            except Exception as exc:result['blocked_inputs'].append({'manifest':str(path),'reason':type(exc).__name__})
        if publish_authorized and api_due(home):
            result['worker_results']+=[drain(home,p) for p in PLATFORMS]
            result['published']=any(r.get('published') for r in result['worker_results'])
    # One physical device, so platforms are deliberately serial.
    for _ in range(2):
        r=worker(home,publish_authorized=publish_authorized);result['worker_results'].append(r)
        result['published'] |= r.get('published',False)
        if r['status'] in {'IDLE','PAUSED','QUEUED_PHONE_BUSY'}:break
    pending=[r for r in status(home)['deliveries'] if r['state'] not in {'PUBLISHED_UI_VERIFIED','BY_API'}]
    blocked=[r for r in pending if r['state'].startswith('BLOCKED') or r['state']=='UNKNOWN']
    result['status']='BLOCKED' if blocked or result['blocked_inputs'] else ('PENDING' if pending else 'UP_TO_DATE')
    if blocked:result['blocked_reason']='; '.join(sorted({r['state'] for r in blocked}))
    write(Path(home)/'mobile-last-run.json',result)
    return result


def main():
    a=argparse.ArgumentParser();a.add_argument('--home',required=True)
    a.add_argument('command',choices=['status','daily']);a.add_argument('--outputs');a.add_argument('--publish-authorized',action='store_true');args=a.parse_args()
    result=status(args.home) if args.command=='status' else daily(args.home,args.outputs,publish_authorized=args.publish_authorized)
    print(json.dumps(result))


if __name__=='__main__':main()
