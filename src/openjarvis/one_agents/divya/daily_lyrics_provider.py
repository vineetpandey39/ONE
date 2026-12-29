"""Resumable no-spend RAAG draft on dedicated Shloka ChatGPT only."""
import json
from pathlib import Path
from datetime import date,datetime
from zoneinfo import ZoneInfo
from .core import read,write,digest,fingerprint,Blocked

SESSION='shloka-chatgpt'
ROTATION=('Shiva','Hanuman','Ganesh','Vishnu','Lakshmi','Hanuman','Surya')
class DraftPending(Blocked):
    provider_pending=True
    automatic_retry=False
    retry_unchanged=False
    retry_after_seconds=120
    def __init__(self,message,checkpoint):
        super().__init__(message)
        self.checkpoint=str(checkpoint)
        self.provider_job_id=read(checkpoint).get('job_id') if checkpoint.exists() else None
class DraftStopped(Blocked):
    automatic_retry=False
    retry_unchanged=False
    provider_pending=False

def _ready(path):
    data=read(path) if path.is_file() else {}
    rows=data.get('sessions',data)
    if isinstance(rows,list):row=next((x for x in rows if x.get('key',x.get('name'))==SESSION),{})
    else:row=rows.get(SESSION,{})
    if row.get('state')!='logged_in' or row.get('reachable') is False:
        raise DraftStopped('LOGIN_REQUIRED: dedicated shloka-chatgpt account readiness not verified; no other profile fallback')

def _deity_matches(draft_deity,deity):
    """The model writes an all-Hindi draft's own deity field in Hindi too
    (e.g. 'भगवान विष्णु' for 'Vishnu'); accept known Devanagari/alias forms
    for the requested deity instead of only the English rotation name."""
    if draft_deity==deity:return True
    if not isinstance(draft_deity,str) or not draft_deity.strip():return False
    from .packaging import _DEITY_MARKERS
    markers=_DEITY_MARKERS.get(deity.lower())
    if not markers:return False
    lowered=draft_deity.lower()
    return any(marker.lower() in lowered for marker in markers)

def validate_draft(draft,deity):
    from .songwriting import commission_fields,validate_original_song
    if not _deity_matches(draft.get('deity'),deity):raise DraftStopped('Draft deity differs from selected daily topic')
    for key in ('title','display_title','addressee'):
        if not isinstance(draft.get(key),str) or not draft[key].strip():raise DraftStopped('Draft field missing: '+key)
    sections=draft.get('lyric_sections') or []
    if not sections:raise DraftStopped('Real response needs lyric_sections')
    for section in sections:
        if not isinstance(section.get('lines'),list) or any(not isinstance(x,str) for x in section['lines']):raise DraftStopped('Invalid authored lines')
    intent=draft.get('songwriting') or {}
    mission={'composition_type':'original_bhajan','lyric_sections':sections,'lyrics':[x for s in sections for x in s['lines']],
      'songwriting':commission_fields(addressee=draft['addressee'],central_emotion=intent.get('main_emotion',''),main_idea=draft['display_title'],emotional_arc=[x.strip() for x in intent.get('arc','').split(';')],hook_lines=sections[0]['lines']),
      'songwriting_review':draft.get('songwriting_review') or {}}
    from .bhajan_rhythm import check_verse_fit
    check_verse_fit(sections)
    audit=validate_original_song(mission)
    return audit

def generate(payload,*,policy_path=None,provider=None):
    from .autonomy import load_policy
    from .songwriting import permanent_prompt
    p=load_policy(policy_path);root=Path(payload['root']).resolve();day=date.fromisoformat(payload['production_date'])
    if day!=datetime.now(ZoneInfo('Asia/Kolkata')).date() or payload.get('channel_id')!=p['channel_id'] or root!=Path(p['output_root']).resolve()/('shloka-daily-'+day.isoformat()):raise DraftStopped('Exact current IST day/channel/root required')
    deity=payload['deity'];rotation=p.get('daily_deity_rotation',list(ROTATION))
    expected=rotation[day.weekday()] if isinstance(rotation,list) else rotation[str(day.weekday())]
    if deity!=expected:raise DraftStopped('Daily deity rotation mismatch')
    # Keep prompt identity fixed across resumes even if another episode finishes.
    folder=root.parent.parent/'runtime/agent-daily-draft';folder.mkdir(parents=True,exist_ok=True)
    base=folder/root.name;context=base.with_suffix('.context.json');checkpoint=base.with_suffix('.provider.json');intentpath=base.with_suffix('.intent.json');responsepath=base.with_suffix('.response.json');draftpath=base.with_suffix('.json')
    key=fingerprint({'date':str(day),'deity':deity,'channel':p['channel_id'],'root':str(root)})
    if context.exists():
        saved=read(context)
        if saved['binding']!=key:raise DraftStopped('Daily draft binding changed')
    else:
        history=[]
        for mp in sorted(root.parent.glob('shloka-daily-*/mission.json'),reverse=True):
            if mp.parent==root:continue
            m=read(mp);history.append({'mission':mp.parent.name,'title':m.get('title'),'lyrics':m.get('lyrics',[])})
            if len(history)==5:break
        saved={'binding':key,'recent_original_lyrics':history};write(context,saved)
    begin='BEGIN_SHLOKA_DAILY_LYRICS_JSON';end='END_SHLOKA_DAILY_LYRICS_JSON'
    prompt=permanent_prompt()+' Return JSON ONLY between '+begin+' and '+end+'. Original '+deity+' bhajan; no scripture quotation or recognizable copyrighted lyric. Schema: {deity,title,display_title,addressee,lyric_sections:[{label,lines,rhyme_scheme,rhyme_review:[{lines:[1,2],ending_phrases:[],audible_rhyme:true}]}],songwriting:{main_emotion,arc:"opening;development;resolution"},songwriting_review:{natural_hindi:true,connected_meaning:true,audible_rhyme:true,cadence_and_breathing:true,memorable_chorus:true,devotional_accuracy:true,no_forced_fillers:true,no_reference_imitation:true}}. Use exact labels मुखड़ा, अंतरा 1 etc, repeated unchanged मुखड़ा, final समापन. At least3 four-line antaras, four-line mukhaḍā, final2line ending. Fill rhyme evidence for BOTH verse pairs. Review flags are your actual textual editorial selfreview, NOT human/audio certification. Avoid repeating these recent songs; create fresh central story/emotion: '+json.dumps(saved['recent_original_lyrics'],ensure_ascii=False)
    steps=[{'action':'open_browser'},{'action':'open_tab','args':{'name':'shloka_daily_lyrics','url':'https://chatgpt.com/'}},{'action':'ask_chatgpt','args':{'prompt':prompt,'expected_markers':[begin,end],'timeout_ms':180000,'as':'daily_lyrics'}}]
    if responsepath.exists():record=read(responsepath)
    else:
        _ready(Path(p.get('chatgpt_readiness_path','E:/ONE-Suite/data/cdp_session_status.json')))
        if intentpath.exists() and not checkpoint.exists():raise DraftStopped('Ambiguous prior dispatch; reconcile saved intent, no duplicate draft')
        if checkpoint.exists() and read(checkpoint).get('terminal_status'):raise DraftStopped('Prior provider terminal; preserve checkpoint, no auto-regenerate')
        if not intentpath.exists():
            try:
                with intentpath.open('x',encoding='utf-8') as f:json.dump({'binding':key,'session':SESSION,'automatic_retry':False},f)
            except FileExistsError:raise DraftPending('Another actor holds daily draft dispatch',checkpoint)
        if provider is None:
            from openjarvis.one_agents.planexium_adapters import LaoDraft
            from openjarvis.tools.lao_orchestrator import LaoOrchestratorTool
            provider=LaoDraft(LaoOrchestratorTool(),'446427d7-5722-4d59-a487-8de321325cbc',(Path('E:/ONE-Suite/lao-robot/worker'),))
        try:result,job=provider.run('SHLOKA - RAAG daily lyrics '+str(day),steps,{},checkpoint,timeout=45)
        except TimeoutError as e:raise DraftPending('WAITING: resume exact persisted provider checkpoint; no new draft',checkpoint) from e
        except Exception as e:
            import traceback
            write(base.with_suffix('.dispatch-error.json'),{'error_type':type(e).__name__,'error':str(e),'traceback':traceback.format_exc()})
            raise DraftStopped('Provider stopped or dispatch ambiguous; preserve checkpoint, no fallback/retry') from e
        from openjarvis.one_agents.planexium_adapters import _marked_json
        raw=str(result.get('daily_lyrics') or '')
        write(base.with_suffix('.raw.json'),{'job_id':job,'raw_response':raw,'binding':key})
        try:response=_marked_json(raw,begin,end)
        except Exception as e:raise DraftStopped('Malformed real response archived; no auto-regeneration') from e
        record={'job_id':job,'response':response,'binding':key};write(responsepath,record)
    if record['binding']!=key:raise DraftStopped('Response binding changed')
    draft=record['response'];audit=validate_draft(draft,deity)
    # Do not manufacture reviewer/owner approval from model editorial checks.
    draft={**draft,'provider_provenance':{'provider_job_id':record['job_id'],'session':SESSION,'response_sha256':digest(responsepath),'review_kind':'MODEL_TEXTUAL_SELF_REVIEW','human_review_claimed':False},'lyrics_approval':'PENDING'}
    write(draftpath,draft)
    result={'status':'DRAFT_READY_OWNER_LYRICS_REVIEW_PENDING','draft_path':str(draftpath),'draft_sha256':digest(draftpath),'provider_job_id':record['job_id'],'checkpoint':str(checkpoint),'structure_audit':audit,'paid_music_attempts':0,'owner_approved':False}
    write(base.with_suffix('.receipt.json'),result);return result