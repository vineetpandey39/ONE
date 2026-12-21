"""One resumable, source-bound creative draft; no mission/image/review adoption."""
import json,re
from pathlib import Path
from datetime import datetime,timezone
from .core import read,write,digest,fingerprint,require_review
from .daily_lyrics_provider import DraftPending,DraftStopped,SESSION,_ready

VERSION='daily-creative-draft-v1'
CANON={
 'Shiva':{'arms':2,'direction':'One youthful clean-shaven Shiva; blue face, inner palms and feet, Neelkanth throat, tripundra, crescent in matted hair, rudraksha, one connected cobra, intact trident/damaru; no duplicate deity or self-worship.'},
 'Hanuman':{'arms':2,'direction':'One dignified Hanuman, coherent monkey face and single connected tail, warm natural skin, sacred attire, intact gada; Ram-bhakti and respectful Sita association. No invented scriptural episode.'},
 'Ganesh':{'arms':4,'direction':'One coherent elephant-headed Ganesha, single connected trunk, four connected arms with axe, noose, blessing and modak; two coherent legs, no extra body or detached fingers.'},
 'Vishnu':{'arms':4,'direction':'One blue Vishnu with four connected arms, coherent conch, chakra, gada and lotus; natural crown, no mixed-deity iconography or invented episode.'},
 'Lakshmi':{'arms':4,'direction':'One Lakshmi on a lotus, four coherent arms with two lotuses, abhaya and varada gestures; natural complexion, traditional silk, coherent legs; no guaranteed wealth or showering coins.'},
 'Surya':{'arms':2,'direction':'One luminous Surya with two connected arms and lotuses, respectful solar iconography; if chariot shown use seven coherent horses and Aruna respectfully; no invented miracle.'},
}
OVERLAYS={'golden_rays','cloud_drift','water_glints','incense_ribbons','flower_petals','diya_bloom'}

def _history(root):
    rows=[]
    for path in sorted(root.parent.glob('shloka-daily-*/mission.json'),reverse=True):
        if path.parent==root or not re.fullmatch(r'shloka-daily-\d{4}-\d{2}-\d{2}',path.parent.name):continue
        m=read(path)
        brief=path.parent/'review-package/thumbnail-brief.json'
        thumb=path.parent/'publishing/thumbnails/thumbnail-golden-blue-v2.jpg'
        rows.append({'mission_id':path.parent.name,'mission_sha256':digest(path),'deity':m.get('deity'),
                     'scene_descriptors':[{'pose':s.get('pose'),'camera':s.get('camera'),'prompt':s.get('prompt','')[:600]} for s in m.get('scenes',[])],
                     'thumbnail_declared_features':read(brief).get('semantic_features') if brief.exists() else None,
                     'thumbnail_sha256':digest(thumb) if thumb.exists() else None,
                     'evidence_kind':'HISTORICAL_ARTIFACT_METADATA_NOT_NEW_VISUAL_REVIEW'})
        if len(rows)==5:break
    return rows

def validate_package(value,mission):
    if value.get('deity')!=mission['deity']:raise DraftStopped('Creative deity mismatch')
    if value.get('source_lyrics_sha256')!=fingerprint(mission['lyrics']):raise DraftStopped('Creative lyric source mismatch')
    if value.get('canonical_anatomy',{}).get('arm_count')!=CANON[mission['deity']]['arms']:raise DraftStopped('Canonical deity anatomy direction mismatch')
    if not isinstance(value.get('visual_consistency_bible'),str) or len(value['visual_consistency_bible'])<80:raise DraftStopped('Identity and native-frame direction required')
    scenes=value.get('scenes')
    if not isinstance(scenes,list) or len(scenes)!=24:raise DraftStopped('Exactly24 native scene briefs required')
    coverage=set()
    for n,s in enumerate(scenes,1):
        if s.get('id')!=f'scene-{n:02d}' or s.get('image')!=f'images-daily-v1/scene-{n:02d}.png':raise DraftStopped('Ordered owned native PNG targets required')
        for key in ('prompt','pose','camera','setting','story_action'):
            if not isinstance(s.get(key),str) or not s[key].strip():raise DraftStopped('Scene direction missing: '+key)
        indices=s.get('source_line_indices')
        if not isinstance(indices,list) or not indices or any(type(i)!=int or not 0<=i<len(mission['lyrics']) for i in indices):raise DraftStopped('Scene needs actual authored-line indices')
        coverage.update(indices)
        if s.get('overlay_group') not in OVERLAYS or not isinstance(s.get('overlay_context'),str):raise DraftStopped('Scene-specific supported devotional overlay direction required')
        if s.get('reference_mode')!=('none' if n==1 else 'canonical'):raise DraftStopped('Identity-only canonical-reference order required')
        if s.get('duration_provisional') is not True or not isinstance(s.get('duration'),(float,int)) or isinstance(s['duration'],bool) or not 1<=s['duration']<=60:raise DraftStopped('Only provisional scene durations accepted')
    if coverage!=set(range(len(mission['lyrics']))):raise DraftStopped('Scene story does not cover every supplied lyric occurrence')
    for key,minimum in [('camera',6),('pose',6),('setting',8),('story_action',18)]:
        if len({s[key].strip().casefold() for s in scenes})<minimum:raise DraftStopped('Insufficient declared scene variety: '+key)
    if len({s['prompt'].strip().casefold() for s in scenes})!=24:raise DraftStopped('Repeated image prompt')
    thumb=value.get('thumbnail_brief') or {};lines=thumb.get('title_lines')
    if not isinstance(lines,list) or not 1<=len(lines)<=2 or any(not isinstance(x,str) or not 1<=len(x)<=16 for x in lines):raise DraftStopped('Large short Hindi thumbnail lines required')
    if thumb.get('art')!='images-daily-v1/thumbnail-story.png' or not isinstance(thumb.get('story_moments'),list) or not thumb['story_moments']:raise DraftStopped('Story-first native thumbnail art brief required')
    features=thumb.get('semantic_features') or {}
    if not all(isinstance(features.get(k),str) and features[k].strip() for k in ('camera','deity_position','story_action','story_prop','copy_zone','palette','layout')) or not features['copy_zone'].startswith('right'):raise DraftStopped('Right-side copy and explicit freshness features required')
    meta=value.get('metadata_brief') or {}
    if not all(isinstance(meta.get(k),str) and meta[k].strip() for k in ('keyword','description','proposed_search_title','source_classification')) or not isinstance(meta.get('tags'),list) or not meta['tags']:raise DraftStopped('Source-grounded ARES metadata brief required')
    if any(k in value for k in ('approved','owner_approved','parent_approved','visual_review','source_image_verified')):raise DraftStopped('A provider draft cannot grant image or owner review')
    return {'scene_count':24,'declared_variety_checked':True,'image_anatomy_verified':False,'measured_timing_available':False}

def run(root,payload=None,*,policy_path=None,provider=None):
    from .autonomy import load_policy
    from .worker import lyrics_binding
    root=Path(root).resolve();payload=payload or {};policy=load_policy(policy_path);m=read(root/'mission.json')
    if (m.get('brand')!='shloka_by_shloka' or m.get('channel_id')!=policy['channel_id'] or m.get('composition_type')!='original_bhajan'
        or root!=Path(policy['output_root']).resolve()/m.get('mission_id','') or m.get('deity') not in CANON):raise DraftStopped('Bound original daily Shloka mission required')
    require_review(root,'lyrics',lyrics_binding(m))
    source={'mission_id':m['mission_id'],'deity':m['deity'],'title':m['title'],'lyrics':m['lyrics'],'lyric_sections':m['lyric_sections'],'lyrics_sha256':fingerprint(m['lyrics']),'lyrics_review_sha256':digest(root/'reviews/lyrics.json')}
    binding=fingerprint({'source':source,'version':VERSION})
    folder=root/'runtime/daily-creative-provider';folder.mkdir(parents=True,exist_ok=True)
    context=folder/'context.json';checkpoint=folder/'provider.json';intent=folder/'intent.json';responsepath=folder/'response.json'
    if context.exists():saved=read(context)
    else:saved={'binding':binding,'source':source,'recent_artifact_history':_history(root)};write(context,saved)
    if saved.get('binding')!=binding:raise DraftStopped('Approved creative source changed; preserve existing checkpoint')
    begin='BEGIN_SHLOKA_DAILY_CREATIVE_JSON';end='END_SHLOKA_DAILY_CREATIVE_JSON'
    prompt=('Author a GENERIC daily original Hindu bhajan creative DRAFT. Return JSON only between '+begin+' and '+end+'. No image generation, web searches or claims of actual visual review. '
      'Exact deity and source_lyrics_sha256 must match SOURCE. Never rewrite the approved lyrics. No miracle/wealth guarantee or invented scripture. Canonical direction: '+CANON[m['deity']]['direction']+
      ' Premium cinematic native16:9 continuous landscapes; complete head/crown, natural generous headroom and coherent limbs. Identity reference fixes deity only, never repeat the reference pose/background. '
      'Create24 distinct scenes following emotional lyric progression; vary actions/camera/setting/scale, not24 seated portraits. Avoid repeated recent episode poses/composition/palette/props. No self-worship or duplicate/ghost deity. '
      'Schema {deity,source_lyrics_sha256,canonical_anatomy:{arm_count},visual_consistency_bible,scenes:[{id:"scene-01",image:"images-daily-v1/scene-01.png",prompt,pose,camera,setting,story_action,source_line_indices:[0],duration:12,duration_provisional:true,reference_mode:"none for first, canonical for rest",overlay_group:"golden_rays|cloud_drift|water_glints|incense_ribbons|flower_petals|diya_bloom",overlay_context}],'
      'thumbnail_brief:{art:"images-daily-v1/thumbnail-story.png",title_lines:["shortHindi","shortHindi"],subtitle,hooks:[],composition_family,story_moments:["one coherent emotional story, deity LEFT, huge readable copy RIGHT; real quiet background, no opaque text panel"],semantic_features:{camera,deity_position,story_action,story_prop,copy_zone:"right_center",palette,layout}},'
      'metadata_brief:{keyword,proposed_search_title,description,tags:[],source_classification:"Original Hindi bhajan, not scripture"}}. At least6camera choices,6poses,8settings,18actions; cover every zero-based authored-line occurrence using source_line_indices. '
      'Thumbnail eachline1–16characters, maximum2lines, large right-side Hindi hook, fresh story-firstcomposition vs recent declaredfeatures. Metadata source-grounded; no fabricated chapter timestamps, Short cuts, image/art SHA or audio approvals. ARES will finalize after measured audio/cuts. SOURCE:'+json.dumps(source,ensure_ascii=False)+' HISTORICAL_METADATA_NOT_NEW_VISUAL_REVIEW:'+json.dumps(saved['recent_artifact_history'],ensure_ascii=False))
    steps=[{'action':'open_browser'},{'action':'open_tab','args':{'name':'shloka_daily_creative','url':'https://chatgpt.com/'}},{'action':'ask_chatgpt','args':{'prompt':prompt,'expected_markers':[begin,end],'timeout_ms':180000,'as':'daily_creative'}}]
    if responsepath.exists():record=read(responsepath)
    else:
        status=Path(policy.get('chatgpt_readiness_path','E:/ONE-Suite/data/cdp_session_status.json'));_ready(status)
        data=read(status);rows=data.get('sessions',data);row=next((x for x in rows if x.get('key')==SESSION),{}) if isinstance(rows,list) else rows.get(SESSION,{})
        try:age=(datetime.now(timezone.utc)-datetime.fromisoformat(row['checked_at'].replace('Z','+00:00'))).total_seconds()
        except (KeyError,ValueError,TypeError):age=float('inf')
        if row.get('account_match') is not True or age>3600:raise DraftStopped('Dedicated account identity/freshness not verified')
        if intent.exists() and not checkpoint.exists():raise DraftStopped('Ambiguous previous creative dispatch; no duplicate')
        if checkpoint.exists() and read(checkpoint).get('terminal_status'):raise DraftStopped('Terminal creative provider checkpoint; no auto retry')
        if not intent.exists():
            try:
                with intent.open('x',encoding='utf-8') as f:json.dump({'binding':binding,'session':SESSION,'automatic_retry':False},f)
            except FileExistsError:raise DraftPending('Creative draft dispatch already owned',checkpoint)
        if provider is None:
            from openjarvis.one_agents.planexium_adapters import LaoDraft
            from openjarvis.tools.lao_orchestrator import LaoOrchestratorTool
            provider=LaoDraft(LaoOrchestratorTool(),'446427d7-5722-4d59-a487-8de321325cbc',(Path('E:/ONE-Suite/lao-robot/worker'),))
        try:result,job=provider.run('SHLOKA - ALANKAAR daily creative '+m['mission_id'],steps,{},checkpoint,timeout=45)
        except TimeoutError as exc:raise DraftPending('Resume exact saved creative checkpoint; no new request',checkpoint) from exc
        except Exception as exc:raise DraftStopped('Creative provider terminal/ambiguous; preserve checkpoint, no fallback') from exc
        raw=str(result.get('daily_creative') or '');write(folder/'raw.json',{'provider_job_id':job,'raw_response':raw,'binding':binding})
        from openjarvis.one_agents.planexium_adapters import _marked_json
        try:value=_marked_json(raw,begin,end)
        except Exception as exc:raise DraftStopped('Malformed real creative response archived; no regeneration') from exc
        record={'binding':binding,'provider_job_id':job,'response':value};write(responsepath,record)
    if record.get('binding')!=binding:raise DraftStopped('Creative response source changed')
    audit=validate_package(record['response'],m)
    target=root/'review-package/daily-creative-candidate.json'
    candidate={**record['response'],'status':'MODEL_CREATIVE_DRAFT_REVIEW_REQUIRED','provider_provenance':{'session':SESSION,'provider_job_id':record['provider_job_id'],'response_sha256':digest(responsepath),'context_sha256':digest(context),'source_binding_sha256':binding},'required_reviews':['canonical native image anatomy/identity','all native scene frames and human/deity faces/limbs','source-bound face/head ROI and portrait follow','actual audio timing and Short cuts','actual thumbnail/mobile readability and semantic freshness','ARES final measured copy'],'owner_approved':False,'mission_adopted':False}
    if target.exists() and fingerprint(read(target))!=fingerprint(candidate):raise DraftStopped('Existing creative candidate changed; no overwrite')
    write(target,candidate)
    receipt={'status':'CREATIVE_PACKAGE_DRAFT_REVIEW_REQUIRED','candidate_path':str(target),'candidate_sha256':digest(target),'provider_job_id':record['provider_job_id'],'checkpoint':str(checkpoint),'source_binding_sha256':binding,'validation':audit,'images_generated':0,'paid_music_attempts':0,'mission_changed':False,'owner_review_claimed':False}
    write(folder/'receipt.json',receipt);return receipt
