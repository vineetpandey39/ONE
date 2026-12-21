"""Actual ARES editorial copy on final measured cuts, with durable provider resume."""
import json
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
    result={**value,'owner':'ARES','audio_sha256':source['audio_sha256'],'lyrics_sha256':source['lyrics_sha256'],'cue_sha256':source['cue_sha256'],
            'shorts':[{**row,**{k:cut[k] for k in ('id','start','end','hook_overlays')}} for row,cut in zip(value['shorts'],source['shorts'])],
            'provider_provenance':{'provider_job_id':record['job_id'],'response_sha256':digest(response),'source_key':key,'human_owner_approval_claimed':False}}
    target=root/'review-package/ares-measured-copy.json';write(target,result)
    brief=read(root/'review-package/metadata-brief.json');brief['reviewed_copy_path']=str(target.relative_to(root)).replace('\\','/');write(root/'review-package/metadata-brief.json',brief)
    from .packaging import _reviewed_copy
    _reviewed_copy(root,read(root/'mission.json'),brief)
    return {'status':'ACTUAL_ARES_MEASURED_COPY_READY','path':str(target),'provider_job_id':record['job_id'],'human_owner_approval_claimed':False}
