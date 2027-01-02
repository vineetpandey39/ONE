"""Offline Director Cut v1 contract shared by LAO and Floor 13."""
import hashlib, json, re
from pathlib import Path

FIELDS = 'goal anticipation action reaction contact path gaze expression camera angle target continuity'.split()
DUO = {'toonly','moonly'}

def require(ok, why):
    if not ok:
        raise ValueError(why)

def strings(row, keys):
    for key in keys:
        value = row.get(key)
        require(isinstance(value,str) and value.strip().lower() not in ('','none','tbd','n/a','-','unknown'), 'Missing '+key)

def digest(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()

def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))

def cues(b,x,y):
    matches=[]
    cursor=x
    for c in b['cues']:
        lo,hi=c[:2] if isinstance(c,list) else c['clip_ms']
        require(type(lo)==type(hi)==int and 0<=lo<hi<=b['duration_ms'],'Invalid cue bounds')
        if lo<y and hi>x:
            require(lo<=cursor,'Gap in actual audio cues')
            matches.append(c)
            cursor=max(cursor,hi)
    require(cursor>=y,'Missing measured cue')
    return matches

def assets(b,items):
    require(isinstance(items,list) and items,'Missing asset manifest')
    index={}
    for item in items:
        strings(item,'id kind source style scale materials pivot rig interactions acceptance'.split())
        key=item['id']
        require(re.fullmatch('[a-zA-Z0-9_-]+',key) and key not in index,'Duplicate or unsafe id '+key)
        require(item['kind'] in ('hero','character','prop','environment'),'Asset kind '+key)
        if key in DUO or item['source']=='reuse_approved_v6':
            require(b['mode']=='long_form' and key in DUO and item['source']=='reuse_approved_v6' and item['kind']=='character' and not item.get('meshy_prompt'),'Canonical V6 only')
        else:
            require(item['source'] in ('generate_meshy','reuse_verified_meshy','original_blender'),'Unknown source for '+key)
            require(item['source']!='original_blender' or item['kind']!='hero','Meshy required for hero '+key)
            require(b.get('asset_policy')!='hero_meshy' or item['source']!='generate_meshy' or item['kind']=='hero','Meshy only for a new hero, not '+key)
            if item['source']=='generate_meshy':
                strings(item,['meshy_prompt'])
                require(not re.search(r'\b(procedural|placeholder|stand-in)\b',item['meshy_prompt'],re.I),'No substitute assets')
        index[key]=item
    require({'hero','environment'}<={a['kind'] for a in items},'Hero and environment required')
    if b['mode']=='long_form':
        require(DUO<=index.keys(),'Both V6 friends required')
    return index

def validate(b,items,shots):
    index=assets(b,items)
    usage={key:[] for key in index}
    cursor=0
    if b['mode']=='short':
        require(20<=len(shots)<=30,'Require 20-30 short beats')
    else:
        require(b['phase']=='final_audio' and re.fullmatch('[a-fA-F0-9]{64}',b['approved_audio_sha256']),'Audio lock required')
    for number,row in enumerate(shots,1):
        x,y=row['start_ms'],row['end_ms']
        require(type(x)==type(y)==int and x==cursor<y and row['shot']==number,'Discontinuous shot '+str(number))
        if not 2000<=y-x<=3000:
            strings(row,['motivated_hold'])
            require(b['mode']!='short' or y-x<=3500,'Short exceeds hold limit')
        strings(row,FIELDS)
        require(row['cue']==cues(b,x,y),'Wrong cue')
        refs=row['assets']
        require(isinstance(refs,list) and refs and set(refs)<=index.keys(),'Unresolved assets '+str(refs))
        require(any(index[k]['kind']=='environment' for k in refs),'Missing set')
        for key in refs:
            usage[key].append(number)
        cursor=y
    require(cursor==b['duration_ms'],'Actual duration mismatch')
    require(all(usage.values()),'Unused assets')
    return usage

def deliver(b,data,out,slots):
    items=data.get('asset_manifest')
    assets(b,items)
    if b.get('phase')=='concept_lyrics':
        require(data.get('director_cut') and data.get('lyrics_hi'),'Missing concept')
        return
    rows=data['shots']
    require(len(rows)==len(slots),'Missing director slots')
    shots=[]
    for raw,(i,x,y) in zip(rows,slots):
        require(isinstance(raw,list) and len(raw) in (14,15) and raw[0]==i,'Invalid slot '+str(i))
        row=dict(zip(FIELDS,raw[2:14]),shot=i,start_ms=x,end_ms=y,assets=raw[1],cue=cues(b,x,y))
        if len(raw)==15:
            row['motivated_hold']=raw[-1]
        shots.append(row)
    usage=validate(b,items,shots)
    for item in items:
        item['shots']=usage[item['id']]
    data['shots']=shots
    lines=['# Director Cut — '+b['title'],data['story_hi']]
    for row in shots:
        lines.extend([f"## {row['shot']} · {row['start_ms']}–{row['end_ms']} ms · "+', '.join(row['assets']),
                      json.dumps(row['cue'],ensure_ascii=False),
                      *['- **'+k+'** '+row[k] for k in FIELDS+(['motivated_hold'] if 'motivated_hold' in row else [])]])
    (out/'DIRECTOR-CUT.md').write_text('\n\n'.join(lines),encoding='utf8')
    for name,content in [('asset-manifest',items),('shot-map',shots)]:
        (out/(name+'.json')).write_text(json.dumps(content,ensure_ascii=False,indent=2),encoding='utf8')


def slots(b):
 duration=b['duration_ms']
 if type(duration)!=int or duration<=0 or not b.get('cues'):raise ValueError('Require measured duration and cues')
 n=round(duration/2400)
 if b['mode']=='short':n=max(20,min(30,n))
 n=max(1,n)
 if b['mode']=='short' and duration>3500*n:raise ValueError('Selected interval cannot fit 20-30 beats within 3500 ms')
 points=[round(i*duration/n) for i in range(n+1)]
 if b.get('phase')=='final_audio':
  for cue in b['cues']:
   at=cue[0] if isinstance(cue,list) else cue['clip_ms'][0]
   i=round(at*n/duration)
   if 0<i<n and 2000<=at-points[i-1]<=3000 and 2000<=points[i+1]-at<=3000:points[i]=at
 return [[i+1,x,y] for i,(x,y) in enumerate(zip(points,points[1:]))]

