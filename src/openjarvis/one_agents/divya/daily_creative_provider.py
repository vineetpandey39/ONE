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

def lyric_index_map(mission):
    line_sections={};section_roles={};cursor=0
    for i,section in enumerate(mission['lyric_sections']):
        label=section['label'].casefold()
        section_roles[i]='mukhda' if any(x in label for x in ('मुखड़ा','मुखड़ा','mukhda','chorus')) else 'antara' if any(x in label for x in ('अंतरा','antara','verse')) else 'closing'
        for j in range(cursor,cursor+len(section['lines'])):line_sections[j]=i
        cursor+=len(section['lines'])
    return line_sections,section_roles

def validate_package(value,mission):
    if value.get('deity')!=mission['deity']:raise DraftStopped('Creative deity mismatch')
    if value.get('source_lyrics_sha256')!=fingerprint(mission['lyrics']):raise DraftStopped('Creative lyric source mismatch')
    if value.get('canonical_anatomy',{}).get('arm_count')!=CANON[mission['deity']]['arms']:raise DraftStopped('Canonical deity anatomy direction mismatch')
    if not isinstance(value.get('visual_consistency_bible'),str) or len(value['visual_consistency_bible'])<80:raise DraftStopped('Identity and native-frame direction required')
    scenes=value.get('scenes')
    if not isinstance(scenes,list) or len(scenes)!=24:raise DraftStopped('Exactly24 native scene briefs required')
    coverage=set()
    line_sections,section_roles=lyric_index_map(mission)
    for n,s in enumerate(scenes,1):
        if s.get('id')!=f'scene-{n:02d}' or s.get('image')!=f'images-daily-v1/scene-{n:02d}.png':raise DraftStopped('Ordered owned native PNG targets required')
        for key in ('prompt','pose','camera','setting','story_action'):
            if not isinstance(s.get(key),str) or not s[key].strip():raise DraftStopped('Scene direction missing: '+key)
        indices=s.get('source_line_indices')
        if not isinstance(indices,list) or not indices or any(type(i)!=int or not 0<=i<len(mission['lyrics']) for i in indices):raise DraftStopped('Scene needs actual authored-line indices')
        coverage.update(indices)
        expected_sections=sorted({line_sections[i] for i in indices})
        expected_roles=sorted({section_roles[i] for i in expected_sections})
        if s.get('lyric_section_ids')!=expected_sections or sorted(s.get('lyric_roles',[]))!=expected_roles or not str(s.get('source_story_relevance','')).strip():raise DraftStopped('Source-story section/role evidence must match actual authored indices')
        if s.get('overlay_group') not in OVERLAYS or not isinstance(s.get('overlay_context'),str):raise DraftStopped('Scene-specific supported devotional overlay direction required')
        if s.get('reference_mode')!=('none' if n==1 else 'canonical'):raise DraftStopped('Identity-only canonical-reference order required')
        if s.get('duration_provisional') is not True or not isinstance(s.get('duration'),(float,int)) or isinstance(s['duration'],bool) or not 1<=s['duration']<=60:raise DraftStopped('Only provisional scene durations accepted')
    if coverage!=set(range(len(mission['lyrics']))):raise DraftStopped('Scene story does not cover every supplied lyric occurrence')
    for role in ('antara','mukhda'):
        if sum(role in s['lyric_roles'] for s in scenes)<6:raise DraftStopped('At least6 declared source-story candidates per Antara/Mukhda theme required')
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

def repair_structured_bible(record, mission):
    """Losslessly render a provider's labeled textual directions as one string."""
    value = record['response']
    bible = value.get('visual_consistency_bible')
    if mission.get('composition_type') == 'original_bhajan_with_traditional_quotes':
        if not isinstance(bible, dict) or not bible:
            raise DraftStopped('Expected a structured visual consistency bible')
        line_sections, section_roles = lyric_index_map(mission)
        scenes = []
        for scene in value['scenes']:
            indices = scene.get('source_line_indices')
            if not isinstance(indices, list) or not indices or any(
                type(i) is not int or i not in line_sections for i in indices
            ):
                raise DraftStopped('Scene needs actual authored-line indices')
            section_ids = sorted({line_sections[i] for i in indices})
            scenes.append({
                **scene,
                'lyric_section_ids': section_ids,
                'lyric_roles': sorted({section_roles[i] for i in section_ids}),
            })
        revised = {
            **value,
            'visual_consistency_bible': json.dumps(bible, ensure_ascii=False),
            'scenes': scenes,
        }
        validate_package(revised, mission)
        return revised
    if not isinstance(bible, dict) or not bible or not all(
        isinstance(key, str) and key.strip() and isinstance(direction, str) and direction.strip()
        for key, direction in bible.items()
    ):
        raise DraftStopped('Expected a structured textual consistency bible')
    revised = {**value, 'visual_consistency_bible': '\n'.join(
        f'{key}: {direction}' for key, direction in bible.items())}
    validate_package(revised, mission)
    return revised

def resume_structured_bible(job_id):
    from openjarvis.one_agents import runtime
    from openjarvis.one_agents.helios_repair_coordination import external_repair_guard
    from .autonomy import load_policy
    from zoneinfo import ZoneInfo

    job = runtime.get_job(job_id)
    payload = json.loads(job['task'])
    result = json.loads(job['result'])
    root = Path(payload['root']).resolve()
    policy = load_policy()
    day = datetime.now(ZoneInfo('Asia/Kolkata')).date().isoformat()
    if (job['agent_id'] != 'alankaar' or job['status'] not in ('completed','blocked','failed')
            or payload.get('action') != 'daily_creative_package' or result.get('_blocked') is not True
            or (result.get('blocked_reason') != 'Identity and native-frame direction required'
                and not (payload.get('creative_bible_repair') and result.get('blocked_reason') == 'Prior creative dispatch/response stopped; explicit reconciliation required'))
            or root.parent != Path(policy['output_root']).resolve()
            or not re.fullmatch(r'shloka-daily-'+re.escape(day)+r'(-[a-z0-9]+)*', root.name)):
        raise DraftStopped('Exact current-day rejected creative package required')
    original = runtime.get_job(payload['provider_result_consumption_of'])
    head = runtime.get_job(payload['parent_job'])
    folder = root/'runtime/daily-creative-provider'
    response = folder/'response.json'
    stopped = folder/'stopped.json'
    record = read(response)
    if (head['agent_id'] != 'helios' or json.loads(head['result'])['handed_to']['job_id'] != original['id']
            or json.loads(original['task'])['mission_id'] != payload['mission_id']
            or json.loads(original['result'])['provider_job_id'] != record['provider_job_id']
            or read(stopped).get('reason') != 'CREATIVE_SCHEMA_REVIEW_REQUIRED'):
        raise DraftStopped('Original HELIOS and provider result binding required')
    repair_structured_bible(record, read(root/'mission.json'))
    revision = {'response_sha256':digest(response), 'stop_sha256':digest(stopped)}
    if payload.get('creative_bible_repair') and payload['creative_bible_repair'] != revision:
        raise DraftStopped('Previously admitted creative repair source changed')
    with external_repair_guard(runtime._connect, job):
        with runtime._connect() as db:
            active = db.execute("SELECT id FROM jobs WHERE status IN ('running','queued','reserved') AND (agent_id='alankaar' AND status='running' OR json_extract(CASE WHEN json_valid(task) THEN task ELSE '{}' END,'$.mission_id')=?)", (payload['mission_id'],)).fetchone()
        if active:
            raise DraftStopped('Existing active work must be reconciled')
        for stop in (root/'stop.request',root/'runtime/stop.request',root/'runtime/owner-stop-pilot.json',root/'reviews/release-hold.json'):
            if stop.exists():
                raise DraftStopped('Operator hold: '+str(stop))
        return runtime.enqueue_job('alankaar',json.dumps({**payload,'creative_bible_repair':revision,'repair_of':job_id,'execution_lane':'shloka_manual_production_v1'},ensure_ascii=False),mode='execute',reserved=True,dedupe_key=f'shloka:creative-bible:{job_id}:{revision["response_sha256"]}')

def run(root,payload=None,*,policy_path=None,provider=None):
    from .autonomy import load_policy
    from .worker import lyrics_binding
    root=Path(root).resolve();payload=payload or {};policy=load_policy(policy_path);m=read(root/'mission.json')
    if (m.get('brand')!='shloka_by_shloka' or m.get('channel_id')!=policy['channel_id'] or m.get('composition_type') not in {'original_bhajan','original_bhajan_with_traditional_quotes'}
        or root!=Path(policy['output_root']).resolve()/m.get('mission_id','') or m.get('deity') not in CANON):raise DraftStopped('Bound original daily Shloka mission required')
    if (root/'publishing/package.json').exists() or (root/'edit/unbranded/master.mp4').exists():raise DraftStopped('Sealed production cannot request a fresh creative draft')
    require_review(root,'lyrics',lyrics_binding(m))
    source={'mission_id':m['mission_id'],'deity':m['deity'],'title':m['title'],'lyrics':m['lyrics'],'lyric_sections':m['lyric_sections'],'lyrics_sha256':fingerprint(m['lyrics']),'lyrics_review_sha256':digest(root/'reviews/lyrics.json')}
    if m.get('composition_type') == 'original_bhajan_with_traditional_quotes':
        direction = m.get('visual_story_direction')
        if not isinstance(direction, str) or not direction.strip() or not m.get('scripture_sources'):
            raise DraftStopped('Quoted devotional bhajan needs source citations and an approved story direction')
        source.update(visual_story_direction=direction, composition_type=m['composition_type'])
    binding=fingerprint({'source':source,'version':VERSION})
    folder=root/'runtime/daily-creative-provider';folder.mkdir(parents=True,exist_ok=True)
    stopped=folder/'stopped.json'
    repair=payload.get('creative_bible_repair')
    if stopped.exists() and not repair:raise DraftStopped('Prior creative dispatch/response stopped; explicit reconciliation required')
    context=folder/'context.json';checkpoint=folder/'provider.json';intent=folder/'intent.json';responsepath=folder/'response.json'
    if context.exists():saved=read(context)
    else:saved={'binding':binding,'source':source,'recent_artifact_history':_history(root)};write(context,saved)
    if saved.get('binding')!=binding:raise DraftStopped('Approved creative source changed; preserve existing checkpoint')
    begin='BEGIN_SHLOKA_DAILY_CREATIVE_JSON';end='END_SHLOKA_DAILY_CREATIVE_JSON'
    prompt=('Author a GENERIC daily original Hindu bhajan creative DRAFT. Return JSON only between '+begin+' and '+end+'. No image generation, web searches or claims of actual visual review. '
      'Exact deity and source_lyrics_sha256 must match SOURCE. Never rewrite the approved lyrics. No miracle/wealth guarantee or invented scripture. Canonical direction: '+CANON[m['deity']]['direction']+
      ' Premium cinematic native16:9 continuous landscapes; complete head/crown, natural generous headroom and coherent limbs. Identity reference fixes deity only, never repeat the reference pose/background. '
      'Create24 distinct scenes following emotional lyric progression; vary actions/camera/setting/scale, not24 seated portraits. Avoid repeated recent episode poses/composition/palette/props. No self-worship or duplicate/ghost deity. '
      'Schema {deity,source_lyrics_sha256,canonical_anatomy:{arm_count},visual_consistency_bible,scenes:[{id:"scene-01",image:"images-daily-v1/scene-01.png",prompt,pose,camera,setting,story_action,source_line_indices:[0],lyric_section_ids:[0],lyric_roles:["mukhda"],source_story_relevance,duration:12,duration_provisional:true,reference_mode:"none for first, canonical for rest",overlay_group:"golden_rays|cloud_drift|water_glints|incense_ribbons|flower_petals|diya_bloom",overlay_context}],'
      'thumbnail_brief:{art:"images-daily-v1/thumbnail-story.png",title_lines:["shortHindi","shortHindi"],subtitle,hooks:[],composition_family,story_moments:["one coherent emotional story, deity LEFT, huge readable copy RIGHT; real quiet background, no opaque text panel"],semantic_features:{camera,deity_position,story_action,story_prop,copy_zone:"right_center",palette,layout}},'
      'metadata_brief:{keyword,proposed_search_title,description,tags:[],source_classification:"Original Hindi bhajan, not scripture"}}. At least6camera choices,6poses,8settings,18actions; cover every zero-based authored-line occurrence using source_line_indices. '
      'Use actual zero-based lyric_section_ids derived from source_line_indices, roles antara/mukhda/closing and concrete source_story_relevance; at least6 distinct scenes genuinely suitable for each Antara/Mukhda theme across bank, preferably each verse. Never invent story relevance to meet counts; later measured geometry/Short eligibility is separate. Thumbnail eachline1–16characters, maximum2lines, large right-side Hindi hook, fresh story-firstcomposition vs recent declaredfeatures. Metadata source-grounded; no fabricated chapter timestamps, Short cuts, image/art SHA or audio approvals. ARES will finalize after measured audio/cuts. SOURCE:'+json.dumps(source,ensure_ascii=False)+' HISTORICAL_METADATA_NOT_NEW_VISUAL_REVIEW:'+json.dumps(saved['recent_artifact_history'],ensure_ascii=False))
    if source.get('visual_story_direction'):
        prompt += (
            ' Follow SOURCE.visual_story_direction as the shot sequence. Stage a connected narrative '
            'in lyric order, with each plot event earned by the text. Describe the output as an original '
            'bhajan with traditional quotations, never a full recitation or a direct scripture rendering.'
        )
    steps=[{'action':'open_browser'},{'action':'open_tab','args':{'name':'shloka_daily_creative','url':'https://chatgpt.com/'}},{'action':'ask_chatgpt','args':{'prompt':prompt,'expected_markers':[begin,end],'timeout_ms':180000,'as':'daily_creative'}}]
    if repair:
        if (not stopped.exists() or read(stopped).get('reason')!='CREATIVE_SCHEMA_REVIEW_REQUIRED'
                or read(stopped).get('binding')!=binding or digest(responsepath)!=repair.get('response_sha256')
                or digest(stopped)!=repair.get('stop_sha256')):
            raise DraftStopped('Exact rejected creative checkpoint required')
        record=read(responsepath)
        if record.get('provider_job_id')!=read(checkpoint).get('job_id'):
            raise DraftStopped('Creative response provider checkpoint mismatch')
        record={**record,'response':repair_structured_bible(record,m)}
    elif responsepath.exists():record=read(responsepath)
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
        except Exception as exc:
            write(folder/'stopped.json',{'reason':'PROVIDER_TERMINAL_OR_AMBIGUOUS','binding':binding,'automatic_retry':False})
            raise DraftStopped('Creative provider terminal/ambiguous; preserve checkpoint, no fallback') from exc
        raw=str(result.get('daily_creative') or '');write(folder/'raw.json',{'provider_job_id':job,'raw_response':raw,'binding':binding})
        from openjarvis.one_agents.planexium_adapters import _marked_json
        try:value=_marked_json(raw,begin,end)
        except Exception as exc:
            write(folder/'stopped.json',{'reason':'MALFORMED_RESPONSE','binding':binding,'automatic_retry':False})
            raise DraftStopped('Malformed real creative response archived; no regeneration') from exc
        record={'binding':binding,'provider_job_id':job,'response':value};write(responsepath,record)
    if record.get('binding')!=binding:raise DraftStopped('Creative response source changed')
    try:audit=validate_package(record['response'],m)
    except DraftStopped:
        write(folder/'stopped.json',{'reason':'CREATIVE_SCHEMA_REVIEW_REQUIRED','binding':binding,'automatic_retry':False})
        raise
    target=root/'review-package/daily-creative-candidate.json'
    candidate={**record['response'],'status':'MODEL_CREATIVE_DRAFT_REVIEW_REQUIRED','provider_provenance':{'session':SESSION,'provider_job_id':record['provider_job_id'],'response_sha256':digest(responsepath),'context_sha256':digest(context),'source_binding_sha256':binding},'required_reviews':['canonical native image anatomy/identity','all native scene frames and human/deity faces/limbs','source-bound face/head ROI and portrait follow','actual audio timing and Short cuts','actual thumbnail/mobile readability and semantic freshness','ARES final measured copy'],'owner_approved':False,'mission_adopted':False}
    if repair:
        candidate['provider_provenance']['structured_bible_repair']={**repair,'normalized_response_sha256':fingerprint(record['response'])}
    if target.exists() and fingerprint(read(target))!=fingerprint(candidate):raise DraftStopped('Existing creative candidate changed; no overwrite')
    write(target,candidate)
    receipt={'status':'CREATIVE_PACKAGE_DRAFT_REVIEW_REQUIRED','candidate_path':str(target),'candidate_sha256':digest(target),'provider_job_id':record['provider_job_id'],'checkpoint':str(checkpoint),'source_binding_sha256':binding,'validation':audit,'images_generated':0,'paid_music_attempts':0,'mission_changed':False,'owner_review_claimed':False}
    write(folder/'receipt.json',receipt);return receipt

def adoption_inputs(root,payload):
    """Verify the original provider response and any admitted deterministic normalization."""
    root=Path(root).resolve();m=read(root/'mission.json')
    from .autonomy import load_policy
    policy=load_policy(None)
    if m.get('brand')!='shloka_by_shloka' or m.get('channel_id')!=policy['channel_id'] or root!=Path(policy['output_root']).resolve()/m['mission_id']:raise DraftStopped('Creative adoption root/channel mismatch')
    from .worker import lyrics_binding
    require_review(root,'lyrics',lyrics_binding(m))
    target=root/'review-package/daily-creative-candidate.json';c=read(target)
    if digest(target)!=payload.get('candidate_sha256'):raise DraftStopped('Exact creative candidate hash required')
    response=root/'runtime/daily-creative-provider/response.json';record=read(response)
    context=root/'runtime/daily-creative-provider/context.json';saved=read(context)
    source=saved['source']
    raw=read(root/'runtime/daily-creative-provider/raw.json')
    checkpoint=read(root/'runtime/daily-creative-provider/provider.json')
    from openjarvis.one_agents.planexium_adapters import _marked_json
    if (raw.get('provider_job_id')!=record.get('provider_job_id') or checkpoint.get('job_id')!=record.get('provider_job_id')
        or raw.get('binding')!=record.get('binding') or fingerprint(_marked_json(raw['raw_response'],'BEGIN_SHLOKA_DAILY_CREATIVE_JSON','END_SHLOKA_DAILY_CREATIVE_JSON'))!=fingerprint(record['response'])):
        raise DraftStopped('Creative raw response/provider checkpoint lineage changed')
    provenance = c['provider_provenance']
    value = record['response']
    repair = provenance.get('structured_bible_repair')
    if repair is not None:
        stopped = response.parent/'stopped.json'
        if (not stopped.exists() or read(stopped).get('reason') != 'CREATIVE_SCHEMA_REVIEW_REQUIRED'
                or read(stopped).get('binding') != record['binding']
                or repair.get('response_sha256') != digest(response)
                or repair.get('stop_sha256') != digest(stopped)):
            raise DraftStopped('Creative normalization checkpoint changed')
        value = repair_structured_bible(record, m)
        if repair.get('normalized_response_sha256') != fingerprint(value):
            raise DraftStopped('Creative normalized response changed')
    if (provenance['response_sha256']!=digest(response) or provenance['context_sha256']!=digest(context)
        or provenance.get('provider_job_id')!=record['provider_job_id']
        or provenance.get('source_binding_sha256')!=record['binding']
        or record['binding']!=saved['binding'] or source['lyrics_sha256']!=fingerprint(m['lyrics'])
        or source['lyrics_review_sha256']!=digest(root/'reviews/lyrics.json') or source['deity']!=m['deity']
        or source['mission_id']!=m['mission_id'] or source['title']!=m['title']
        or any(c.get(k)!=v for k,v in value.items())):raise DraftStopped('Creative real-response/source lineage changed')
    if source.get('visual_story_direction') != m.get('visual_story_direction'):
        raise DraftStopped('Approved visual story direction changed since the creative draft')
    validate_package(value,m)
    return root, m, target, c


def adopt(root,payload):
    """Adopt authored text only through the agent; actual images remain unreviewed."""
    root, m, target, c = adoption_inputs(root,payload)
    receipt=root/'runtime/daily-creative-provider/adoption.json'
    if receipt.exists():
        prior=read(receipt)
        if prior['candidate_sha256']!=digest(target) or prior['scenes_sha256']!=fingerprint(m.get('scenes')):raise DraftStopped('Adopted creative source changed')
        return prior
    if (root/'publishing/package.json').exists() or (root/'edit/unbranded/master.mp4').exists() or any(p.is_file() for p in root.glob('images*/**/*.png')):
        raise DraftStopped('Existing images or sealed production must not be replaced by creative intake')
    write(root/'runtime/daily-creative-provider/mission-before-adoption.json',m)
    scenes=[]
    for n,scene in enumerate(c['scenes']):
        scene={**scene,'prompt':c['visual_consistency_bible']+' '+scene['prompt'],'image_review_status':'QC_PENDING','duration_provisional':True}
        if n:scene.update(force_reference_image=True,reference_image=c['scenes'][0]['image'])
        scenes.append(scene)
    m.update(scenes=scenes,visual_consistency_bible=c['visual_consistency_bible'],visual_quality_profile=VERSION,canonical_reference_review_required=True,native_image_review_required=True)
    write(root/'mission.json',m)
    for name,value in [('thumbnail-brief',c['thumbnail_brief']),('metadata-brief',c['metadata_brief'])]:
        write(root/f'review-package/{name}.json',{**value,'draft_review_status':'AGENT_TEXT_DRAFT_NOT_IMAGE_REVIEW','creative_candidate_sha256':digest(target)})
    result={'status':'CREATIVE_TEXT_ADOPTED_CANONICAL_IMAGE_REVIEW_PENDING','candidate_sha256':digest(target),'scenes_sha256':fingerprint(scenes),'source_lyrics_sha256':fingerprint(m['lyrics']),'images_generated':0,'image_approvals_granted':False,'owner_image_review_claimed':False,'native_ROI_and_measured_timing_required':True}
    write(receipt,result);return result

def resume_creative_adoption(job_id):
    """Reserve the same current-day adoption under its original HELIOS handoff."""
    from openjarvis.one_agents import runtime
    from openjarvis.one_agents.helios_repair_coordination import external_repair_guard
    from zoneinfo import ZoneInfo

    job = runtime.get_job(job_id)
    payload = json.loads(job['task'])
    result = json.loads(job['result'])
    day = datetime.now(ZoneInfo('Asia/Kolkata')).date().isoformat()
    if (job['agent_id'] != 'alankaar' or job['status'] not in ('completed','blocked','failed')
            or payload.get('action') != 'adopt_daily_creative_package'
            or payload.get('mission_id') != 'shloka-daily-'+day
            or result.get('_blocked') is not True
            or result.get('blocked_reason') != 'Creative real-response/source lineage changed'):
        raise DraftStopped('Exact current-day failed creative adoption required')
    head = runtime.get_job(payload['parent_job'])
    if (head['agent_id'] != 'helios' or json.loads(head['result'])['handed_to']['job_id'] != job_id
            or json.loads(head['task']).get('mission_id') != payload['mission_id']):
        raise DraftStopped('Original HELIOS adoption handoff required')
    root, _, target, _ = adoption_inputs(payload['root'], payload)
    with external_repair_guard(runtime._connect, job):
        with runtime._connect() as db:
            active = db.execute("SELECT id FROM jobs WHERE status IN ('running','queued','reserved') AND (agent_id='alankaar' AND status='running' OR json_extract(CASE WHEN json_valid(task) THEN task ELSE '{}' END,'$.mission_id')=?)", (payload['mission_id'],)).fetchone()
        if active:
            raise DraftStopped('Existing active work must be reconciled')
        for stop in (root/'stop.request',root/'runtime/stop.request',root/'runtime/owner-stop-pilot.json',root/'reviews/release-hold.json'):
            if stop.exists():
                raise DraftStopped('Operator hold: '+str(stop))
        return runtime.enqueue_job('alankaar',json.dumps({**payload,'repair_of':job_id,'execution_lane':'shloka_manual_production_v1'},ensure_ascii=False),mode='execute',reserved=True,dedupe_key=f'shloka:creative-adoption:{job_id}:{digest(target)}')


def require_reference(root,mission):
    """Call before images limit>1; a textual anatomy promise is never image QC."""
    if mission.get('visual_quality_profile')!=VERSION:return
    root=Path(root);image=root/mission['scenes'][0]['image'];path=root/'reviews/daily-canonical-reference.json'
    review=read(path) if path.exists() else {}
    checks=('identity_matches_deity','canonical_anatomy','complete_crown_face','consistent_skin','native_frame_reviewed')
    if (not image.is_file() or review.get('image_sha256')!=digest(image) or not review.get('reviewer')
        or review.get('review_kind')!='ACTUAL_NATIVE_IMAGE_AGENT_REVIEW' or review.get('approved') is not True
        or not all(review.get(k) is True for k in checks)):
        raise DraftStopped('Actual canonical native-image identity/anatomy review required before dependent images')
    from .core import artifact
    response=artifact(root,review.get('provider_response_path','missing-canonical-response'))
    if not response.is_file() or digest(response)!=review.get('provider_response_sha256'):raise DraftStopped('Canonical model response evidence changed')
    record=read(response)
    expected=fingerprint({'source_sha256':digest(image),'deity':mission['deity'],'bible':mission['visual_consistency_bible'],'prompt':mission['scenes'][0]['prompt'],'version':VERSION})
    if (record.get('binding')!=expected or review.get('source_binding_sha256')!=expected or record.get('source_sha256')!=digest(image)
        or record.get('provider_job_id')!=review.get('provider_job_id') or any(record.get('verdict',{}).get('checks',{}).get(k)!=review.get(k) for k in checks)):
        raise DraftStopped('Canonical model approval does not match current source/brief/provider response')
