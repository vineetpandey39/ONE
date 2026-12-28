"""Read-only, episode-specific YouTube evidence for YATRA artwork."""
import hashlib
import io
import json
import math
import os
import re
import statistics
import time
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image
from . import sonia_outliers as yt, sonia_art_gate as art

VERSION = 'yatra-art-research-1'


def terms(s):
    return set(re.findall(r"[^\W_]+", str(s).casefold())) - set(
        'trip tour guide travel itinerary days day india from hindi in the to and for budget places best how a plan'.split())


def short_peers(binary, channels, pool):
    """Confirm peers on each creator's Shorts tab. Hydrate flat rows in batches."""
    from datetime import datetime
    from urllib.parse import urlencode
    from .youtube_publish import _load
    channels=channels[:8]
    tabs=pool.map(lambda c:flat(binary,'https://www.youtube.com/channel/'+c+'/shorts',40),channels)
    owner={r['id']:ch for ch,tab in zip(channels,tabs) for r in tab
           if re.fullmatch(r'[\w-]{11}',r.get('id',''),re.ASCII)}
    peers={ch:[] for ch in channels}
    if not owner:
        return peers
    api=_load("youtube_api_upload")
    access,_=api.refresh_access(api.load_credentials())
    for i in range(0,len(owner),50):
        query=urlencode(dict(part="snippet,statistics",id=",".join(list(owner)[i:i+50]),
                             fields="items(id,snippet(channelId,publishedAt),statistics(viewCount))"))
        payload=api._json("https://www.googleapis.com/youtube/v3/videos?"+query,
                          headers={"Authorization":"Bearer "+access}, timeout=12)
        for item in payload.get("items",[]):
            vid=item["id"]
            channel=item["snippet"]["channelId"]
            if channel!=owner.get(vid) or "viewCount" not in item.get("statistics",{}):
                continue
            peers[channel].append(dict(id=vid,channel_id=channel,shorts_tab=True,
                timestamp=datetime.fromisoformat(item['snippet']['publishedAt'].replace('Z','+00:00')).timestamp(),
                view_count=int(item["statistics"]["viewCount"])))
    return peers


def is_short(row):
    return row.get('shorts_tab') is True or 0 < (row.get('duration') or 0) <= 180 and bool(
        re.search(r'#shorts?\b', row.get('title') or '', re.I))


def short_locations(pkg):
    possible = terms(pkg["primary_query"])
    # Use only the verified place names in the short's own SEO query when supplied.
    return set(pkg.get("short_places") or ()) & possible


def queries(pkg):
    if pkg.get("content_format")=="youtube_short":
        title=pkg["primary_query"][:90]
        dest=str(pkg.get("destination") or title)[:60]
        keys=[w for w in re.findall(r"[A-Z][A-Za-z]{2,}",title) if terms(w)
              and w.lower() not in {"views","why","indian","what","when","where","update","new","tips","idea","before","your","this","that","visa","flight","ticket","check","news"}]
        if pkg.get("short_places"):
            keys = list(pkg["short_places"])[:3]
        return list(dict.fromkeys([title+" #shorts", dest+" "+' '.join(keys[:2])+" #shorts"]+
            [w+" travel #shorts" for w in keys[:3]]+[dest+" #shorts"]))[:5]
    key = str(pkg.get('destination') or pkg['primary_query']).strip()[:90]
    if not terms(key):
        key = pkg['primary_query'][:90]
    return [key + suffix for suffix in ('',' from India Hindi',' itinerary',' budget trip',' travel mistakes')]


def flat(binary, url, count):
    try:
        return yt._yt(binary, ['--flat-playlist','--extractor-args','youtubetab:approximate_date',
            '--playlist-end',str(count),'--print','%(.{id,title,channel,channel_id,duration,view_count,timestamp})j',url],timeout=28)
    except (OSError, ValueError, TimeoutError, subprocess.TimeoutExpired):
        return []


def candidates(pkg, batches):
    vertical=pkg.get("content_format")=="youtube_short"
    anchors = terms(queries(pkg)[0]) | (terms(pkg.get("destination","")) if vertical else set())
    unique = {}
    for rows in batches:
        for r in rows:
            title = r.get('title') or ''
            if (not re.fullmatch(r'[a-zA-Z0-9_-]{11}', r.get('id') or '')
                    or not re.fullmatch(r'UC[a-zA-Z0-9_-]{22}', r.get('channel_id') or '')
                    or r['channel_id'] == yt.SONIA_CHANNEL_ID or (not is_short(r) if vertical else (r.get('duration') or 0)<240)
                    or not r.get('timestamp') or not r.get('view_count') or (not vertical and '#shorts' in title.lower())):
                continue
            overlap = anchors & terms(title)
            if not overlap:
                continue
            if vertical:
                places=terms(pkg.get("destination",""))
                significant=terms(pkg["primary_query"])-set("or vs views idea tips what before news why this update check your visa new".split())
                if short_locations(pkg) and not (short_locations(pkg) & overlap):
                    continue
                if not ((places | significant) & overlap):
                    continue
            unique[r['id']] = dict(r, relevance=len(overlap)/len(anchors))
    return sorted(unique.values(),key=lambda r:(r['relevance'],r['view_count']),reverse=True)


def rank(rows, peers, now, previous=None, *, vertical=False):
    previous = previous or {}
    elapsed = (now-previous.get('time',now))/86400
    def age(r):
        return max(1.,(now-r['timestamp'])/86400)
    def rate(r):
        return r['view_count']/age(r)
    results = []
    for r in rows:
        if r['timestamp']>now:
            continue
        prior = [x for x in peers.get(r['channel_id'],[]) if x.get('id')!=r['id']
                 and (is_short(x) if vertical else (x.get('duration') or 0)>=240) and x.get('view_count') is not None
                 and 0<(x.get('timestamp') or 0)<r['timestamp'] and age(x)<=age(r)*3]
        baseline = statistics.median(map(rate,prior)) if len(prior)>=3 else None
        mult = rate(r)/baseline if baseline else None
        old = previous.get('views',{}).get(r['id'])
        delta = (r['view_count']-old)/elapsed if .25<=elapsed<=14 and old is not None and r['view_count']>=old else None
        results.append(dict(r,views_day=round(rate(r),2),prior_count=len(prior),prior_ids=[x['id'] for x in prior],
            baseline=baseline,outlier=round(mult,2) if mult is not None else None,recent_day=delta))
    for r in results:
        def relative(k):
            return math.log1p(r[k])/max(.01,math.log1p(max(x[k] for x in results)))
        india = bool(re.search(r'\b(india|indian|hindi|delhi|mumbai|inr)\b|[ऀ-ॿ₹]',r['title'],re.I))
        parts = dict(outlier=30*min(1,math.log1p(r['outlier'] or 0)/math.log(11)),
                     velocity=25*relative('views_day'), relevance=20*r['relevance'],
                     views=10*relative('view_count'), india=10*india, momentum=0.)
        if r['recent_day'] is not None:
            parts['momentum']=5*min(1,r['recent_day']/max(1,2*r['views_day']))
        r.update(score=round(sum(parts.values()),2),points={k:round(v,2) for k,v in parts.items()})
    return sorted(results,key=lambda r:r['score'],reverse=True)[:10]


def collect(pkg, folder, *, batches=None, peers=None):
    binary = Path(os.environ.get('SANJEEVANI_RESEARCH_LIBRARY',r'E:\ONE-Suite\sanjeevani\research_library.py')).with_name('bin')/'yt-dlp.exe'
    qs = queries(pkg)
    vertical = pkg.get("content_format")=="youtube_short"
    now = time.time()
    with ThreadPoolExecutor(5) as pool:
        if batches is None:
            batches=list(pool.map(lambda q: flat(binary,'ytsearch25:'+q,25) if vertical else flat(binary,'ytsearch12:'+q,12),qs))
        rows=candidates(pkg,batches)
        channels=list(dict.fromkeys(r['channel_id'] for r in rows))[:15]
        if peers is None and vertical:
            # Shorts-tab flat rows often lack dates and views. Retain only same-channel search results.
            def short_history(channel):
                owner=next(r.get("channel") for r in rows if r["channel_id"]==channel)
                batch=flat(binary,"ytsearch30:"+str(owner)[:65]+" #shorts",30)
                return list({r["id"]:r for r in batch+rows if r.get("channel_id")==channel and r.get("id") and is_short(r)}.values())
            try:
                peers=short_peers(binary,channels,pool)
            except (RuntimeError, OSError, ValueError, KeyError, TypeError):
                peers={}
            if not any(peers.values()):
                peers=dict(zip(channels[:5],pool.map(short_history,channels[:5])))
        if peers is None:
            peers=dict(zip(channels,pool.map(lambda c:flat(binary,'https://www.youtube.com/channel/'+c+'/videos',60),channels)))
    snapshot=folder/'snapshot.json'
    previous=json.loads(snapshot.read_text(encoding='utf8')) if snapshot.is_file() else {}
    if not previous:
        history=Path(os.environ.get('OPENJARVIS_HOME',r'E:\ONE-Suite\data'))/'agent_outputs'/'sonia-outlier-snapshots'
        for path in sorted(history.glob('*.json'),key=lambda p:p.stat().st_mtime,reverse=True)[:10]:
            try:
                pack=json.loads(path.read_text(encoding='utf8'))
                if not 6*3600 <= now-pack['captured'] <= 14*86400:
                    continue
                views={v['id']:v['view_count'] for p in pack['peers'] for v in p['rows']
                       if isinstance(v.get('view_count'),int)}
                if any(r['id'] in views for r in rows):
                    previous=dict(time=pack['captured'],views=views)
                    break
            except (KeyError,ValueError,TypeError,OSError):
                continue
    if rows:
        snapshot.write_text(json.dumps(dict(time=now,views={r['id']:r['view_count'] for r in rows})),encoding='utf8')
    top=rank(rows,peers,now,previous,vertical=vertical)
    refs=[]
    for row in top:
        if time.time()-now>155:
            break
        if row['channel_id'] in [x['channel_id'] for x in refs]:
            continue
        vid=row['id']
        path=folder/(vid+'.jpg')
        try:
            body=path.read_bytes() if path.exists() else art.fetch('https://i.ytimg.com/vi/'+vid+'/hqdefault.jpg')
            with Image.open(io.BytesIO(body)) as image:
                if image.width<320:
                    continue
                image.verify()
            if not path.exists():
                path.write_bytes(body)
        except (OSError,ValueError):
            continue
        refs.append(dict(row,sha256=hashlib.sha256(body).hexdigest(),file=path.name,
                         url='https://www.youtube.com/watch?v='+vid))
        if len(refs)==3:
            break
    return dict(version=VERSION,time=now,queries=qs,matched=len(rows),top=top,refs=refs,
                method='Approximate upload dates, lifetime views/day. Unknown baseline or repeat snapshot earns zero for that term.')
