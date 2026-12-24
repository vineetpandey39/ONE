"""Actual ARES editorial copy on final measured cuts, with durable provider resume."""
import json
import re
from pathlib import Path
from .core import Blocked, digest, fingerprint, read, selected_music, write
from .daily_lyrics_provider import DraftPending, DraftStopped, _ready


def context(root):
    from .packaging import _short_hook
    root=Path(root);m=read(root/'mission.json');brief=read(root/'review-package/metadata-brief.json')
    plan=read(root/'edit/v2/vocals-first-plan.json');cuts=plan.get('shorts') or []
    if len(cuts)!=2:raise Blocked('Exactly two measured Short cuts required for ARES copy')
    return {'mission_id':m['mission_id'],'deity':m['deity'],'lyrics':m['lyrics'],
            'audio_sha256':digest(selected_music(root)),'lyrics_sha256':fingerprint(m['lyrics']),
            'cue_sha256':digest(root/'lyrics-cues.json'),'plan_sha256':digest(root/'edit/v2/vocals-first-plan.json'),
            'keyword':brief['keyword'],'brief':{k:v for k,v in brief.items() if k!='reviewed_copy_path'},
            'shorts':[{k:cut.get(k) for k in ('id','start','end','hook_overlays')} | {'required_title_prefix':_short_hook(root,m,i)} for i,cut in enumerate(cuts,1)]}


def validate(response, source):
    review=response.get('review') or {}
    if not all(review.get(k) is True for k in ('lyrics_grounded','no_guaranteed_outcomes','original_song_not_scripture')) or not review.get('rationale'):
        raise Blocked('Actual ARES source-grounding editorial review required')
    title=response.get('long_title','')
    if not isinstance(title,str) or not 1<=len(title)<=100 or any(c in title for c in '<>'):
        raise Blocked('ARES long title is invalid')
    if not isinstance(response.get('reviewed_description'),str) or not response['reviewed_description'].strip():
        raise Blocked('ARES description missing')
    rows=response.get('shorts') or []
    if len(rows)!=2:raise Blocked('Actual ARES response needs two Short titles/descriptions')
    for row,cut in zip(rows,source['shorts']):
        title=row.get('title','');description=row.get('description','');hook=cut['required_title_prefix']
        if row.get('id')!=cut['id'] or not isinstance(title,str) or len(title)>100 or not title.startswith(hook) or source['keyword'].casefold() not in title.casefold() or title.casefold().count('#shorts')!=1:
            raise Blocked('Short title must match actual lyric hook, keyword and measured cut')
        if not isinstance(description,str) or hook not in description or 'Full song:' not in description or 'Subscribe:' not in description or not 3<=len([w for w in description.split() if w.startswith('#')])<=5:
            raise Blocked('Short description needs actual hook, links and 3-5 hashtags')
        if any(x in (title+' '+description).casefold() for x in ('part 1','part 2','guaranteed')):
            raise Blocked('No PART or guaranteed result copy')
    return response


def _chapters(m,cues):
    """3-8 chapters on the measured lyric cue clock; a repeated refrain is not a new chapter."""
    cues=[c for c in cues if str(c.get('text') or '').strip()]
    sections=[s for s in m.get('sections') or [] if s.get('lines')]
    rows=[];index=0
    if sections and sum(len(s['lines']) for s in sections)==len(cues):
        seen=set()
        for section in sections:
            line=str(section['lines'][0]).strip()
            rows.append((float(cues[index]['start']),str(section.get('name') or '').strip(),line,line in seen))
            seen.add(line);index+=len(section['lines'])
        fresh=[row for row in rows if not row[3]]
        if len(fresh)>=3:rows=fresh
    if len(rows)<3:
        step=max(1,-(-len(cues)//6))
        rows=[(float(c['start']),'',str(c['text']).strip(),False) for c in cues[::step]]
    chapters=[]
    for start,name,line,_ in rows:
        seconds=int(start) if chapters else 0
        # YouTube ignores the whole chapter list when any chapter is under ten seconds.
        if chapters and seconds-chapters[-1][0]<10:continue
        line=line.rstrip('।॥.!? ')
        chapters.append((seconds,(name+' — '+line if name else line)[:80].strip()))
    if len(chapters)>8:chapters=chapters[:7]+chapters[-1:]
    if len(chapters)<3:raise Blocked('Measured lyric cues cannot support three description chapters')
    return [f'{seconds//60}:{seconds%60:02d} {label}' for seconds,label in chapters]


def complete_description(text,m,cues,keyword):
    """Add the facts the shared SEO audit requires; ARES prose stays, only its own timestamps go.

    Chapters, links and disclosure come from measured cues and channel identity,
    so they never depend on what the writing model remembered to include.
    """
    from openjarvis.one_agents.youtube_seo import PAYOFF
    from .packaging import _SUBSCRIBE,_clean_hook
    lines=[]
    for line in str(text).replace('<','').replace('>','').splitlines():
        words=line.split()
        if re.match(r'\s*\d{1,2}:\d{2}',line):continue
        if words and all(word.startswith('#') for word in words):continue
        lines.append(re.sub(r'(?<!\w)#(?=\w)','',line))
    prose=re.sub(r'\n{3,}','\n\n','\n'.join(lines)).strip()
    keyword=' '.join(str(keyword).split());opening=prose[:200]
    if keyword.casefold() not in opening.casefold() or not PAYOFF.search(opening):
        title=_clean_hook(m.get('display_title') or str(m.get('title') or '').split('|',1)[0])[:80]
        prose=f'{keyword} “{title}” — इस भजन में पूरे बोल के साथ भक्ति और प्रार्थना का भाव सुनिए।\n\n'+prose
    facts=['\n'.join(_chapters(m,cues))]
    notes=[]
    if 'not a scripture quotation' not in prose.casefold():
        notes.append('Original Hindi devotional lyrics; not a scripture quotation.')
    notes.append('AI की सहायता से संगीत और दृश्य तैयार किए गए हैं।')
    if _SUBSCRIBE not in prose:notes.append('Subscribe: '+_SUBSCRIBE)
    tail='\n\n'.join(facts+['\n'.join(notes)])
    # Room for the three channel hashtags inside YouTube's 5000 characters.
    room=4800-len(tail)
    if len(prose)>room:prose=prose[:room].rsplit('\n',1)[0].rstrip()
    return prose+'\n\n'+tail


def run(root,payload=None,*,provider=None):
    root=Path(root);source=context(root);key=fingerprint(source)
    base=root/'runtime/measured-copy-provider'/key
    response=base.with_suffix('.response.json');intent=base.with_suffix('.intent.json');checkpoint=base.with_suffix('.provider.json')
    if response.exists():record=read(response)
    else:
        _ready(Path('E:/ONE-Suite/data/cdp_session_status.json'))
        if intent.exists() and not checkpoint.exists():raise DraftStopped('ARES dispatch ambiguous; preserve intent, no duplicate')
        if checkpoint.exists() and read(checkpoint).get('terminal_status'):raise DraftStopped('ARES terminal; no automatic repetition')
        intent.parent.mkdir(parents=True,exist_ok=True)
        if not intent.exists():
            try:
                with intent.open('x',encoding='utf-8') as f:json.dump({'source':source,'source_key':key},f,ensure_ascii=False)
            except FileExistsError:raise DraftPending('ARES copy request already owned',checkpoint)
        if read(intent).get('source')!=source:raise Blocked('ARES saved source context changed')
        begin,end='BEGIN_SHLOKA_ARES_COPY_JSON','END_SHLOKA_ARES_COPY_JSON'
        prompt=('Act as Shloka By Shloka ARES editor. Write specific emotionally clear Hindi SEO copy for this ORIGINAL devotional bhajan and BOTH exact measured Shorts. '
                'Do not invent scripture, miracles, guaranteed cures, missing words, timestamps or audience metrics. Do not change supplied lyrics/cuts/hooks. '
                'Long title <=100 characters with deity/keyword and meaningful hook. Each Short title <=100 must start EXACT required_title_prefix, include exact keyword and one #Shorts. '
                'Each Short description must contain exact prefix, Full song: https://www.youtube.com/@shlokabyshloka/videos and Subscribe: https://www.youtube.com/@shlokabyshloka?sub_confirmation=1 plus3-5 relevant hashtags. '
                'reviewed_description: at least 300 characters of Hindi prose; its first sentence must contain the exact keyword and the words "इस भजन में" and say what the listener receives. Leave out timestamps, chapters and hashtags there; they are added from measured data. '
                'No PART labels. Perform editorial source review then JSON between '+begin+' and '+end+
                ' schema {long_title,reviewed_description,shorts:[{id,title,description},{id,title,description}],review:{lyrics_grounded:true,no_guaranteed_outcomes:true,original_song_not_scripture:true,rationale:"specific"}}. SOURCE '+json.dumps(source,ensure_ascii=False))
        steps=[{'action':'open_browser'},{'action':'open_tab','args':{'name':'shloka_ares_measured_copy','url':'https://chatgpt.com/'}},
               {'action':'ask_chatgpt','args':{'prompt':prompt,'expected_markers':[begin,end],'timeout_ms':180000,'as':'ares_copy'}}]
        if provider is None:
            from openjarvis.one_agents.planexium_adapters import LaoDraft
            from openjarvis.tools.lao_orchestrator import LaoOrchestratorTool
            provider=LaoDraft(LaoOrchestratorTool(),'446427d7-5722-4d59-a487-8de321325cbc',(Path('E:/ONE-Suite/lao-robot/worker'),))
        try:result,job=provider.run('SHLOKA - ARES measured copy '+key[:16],steps,{},checkpoint,timeout=45)
        except TimeoutError as exc:raise DraftPending('ARES copy WAITING same checkpoint',checkpoint) from exc
        except Exception as exc:raise DraftStopped('ARES provider stopped/ambiguous; no repeat') from exc
        raw=str(result.get('ares_copy') or '')
        write(base.with_suffix('.raw.json'),{'raw_response':raw,'job_id':job,'source_key':key})
        from openjarvis.one_agents.planexium_adapters import _marked_json
        try:value=_marked_json(raw,begin,end)
        except Exception as exc:raise DraftStopped('Malformed actual ARES response archived') from exc
        record={'source_key':key,'response':value,'job_id':job};write(response,record)
    if record.get('source_key')!=key or context(root)!=source:raise Blocked('Measured ARES source changed during provider review')
    value=validate(record['response'],source)
    mission=read(root/'mission.json')
    completed=complete_description(value['reviewed_description'],mission,read(root/'lyrics-cues.json'),source['keyword'])
    result={**value,'reviewed_description':completed,'owner':'ARES','audio_sha256':source['audio_sha256'],'lyrics_sha256':source['lyrics_sha256'],'cue_sha256':source['cue_sha256'],
            'shorts':[{**row,**{k:cut[k] for k in ('id','start','end','hook_overlays')}} for row,cut in zip(value['shorts'],source['shorts'])],
            'provider_provenance':{'provider_job_id':record['job_id'],'response_sha256':digest(response),'source_key':key,'human_owner_approval_claimed':False},
            'description_completion':{'by':'measured_copy_provider','added_from':['lyrics-cues.json','mission.json','channel identity'],'provider_text_sha256':fingerprint(value['reviewed_description'])}}
    target=root/'review-package/ares-measured-copy.json';write(target,result)
    brief=read(root/'review-package/metadata-brief.json');brief['reviewed_copy_path']=str(target.relative_to(root)).replace('\\','/');write(root/'review-package/metadata-brief.json',brief)
    from .packaging import _reviewed_copy
    _reviewed_copy(root,mission,brief)
    return {'status':'ACTUAL_ARES_MEASURED_COPY_READY','path':str(target),'provider_job_id':record['job_id'],'human_owner_approval_claimed':False}
