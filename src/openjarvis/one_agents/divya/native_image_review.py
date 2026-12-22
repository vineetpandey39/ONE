"""Full-native per-source model anatomy review, never owner approval or perfection."""
from pathlib import Path
from .core import read,write,digest,fingerprint,artifact,Blocked
from .daily_lyrics_provider import _ready,DraftPending,DraftStopped

LEGACY_HEAD_REVIEW_PROTOCOL='visible-head-occlusion-qualified-v2'
REVIEW_PROTOCOL='visible-transition-local-source-v4'
VALIDATOR_VERSION='partial-visible-occlusion-qualified-v3'
TRANSITION_REVIEW_PROTOCOL='visible-transition-occlusion-qualified-v3'

CHAIN_STATES={'connected','naturally_occluded','not_visible','contradictory','unknown'}
PARTS=('hip_to_knee','knee_to_calf','calf_to_ankle','ankle_to_foot')
CHECKS=('hands_digits','body_proportions','skin_consistency','whole_head','animal_hooves')

def validate(verdict):
    if verdict.get('verdict') not in {'PASS_QUALIFIED','HOLD','REJECT'}:raise Blocked('Native review verdict missing')
    if not isinstance(verdict.get('observations'),str) or not verdict['observations'].strip():raise Blocked('Native review observations required')
    chains=verdict.get('leg_chains') or {}
    if set(chains)!={'left','right'}:raise Blocked('Separate left/right native joint tracing required')
    critical=[];partial=[]
    for side,parts in chains.items():
        if set(parts)!=set(PARTS):raise Blocked('Complete hip/knee/calf/ankle/foot trace required')
        for part,row in parts.items():
            if row.get('state') not in CHAIN_STATES or type(row.get('visible')) is not bool or not row.get('evidence'):raise Blocked('Each joint needs visible/occlusion evidence')
            if row['state']=='contradictory' or (row['visible'] and row['state'] in {'unknown','not_visible'}):critical.append(side+':'+part)
            if row['visible'] and row['state']=='naturally_occluded':partial.append(side+':'+part)
            if row['state']=='connected' and row['visible'] is not True:raise Blocked('Invisible joint cannot be certified connected')
    checks=verdict.get('checks') or {}
    if set(checks)!=set(CHECKS):raise Blocked('Native head/skin/hands/proportion/animal checks required')
    for name,row in checks.items():
        if row.get('state') not in {'clear','naturally_occluded','not_applicable','uncertain','contradictory'} or not row.get('evidence'):raise Blocked('Native check evidence missing')
        if row['state'] in {'uncertain','contradictory'}:critical.append(name)
    if checks['whole_head']['state']!='clear':critical.append('whole_head_not_clear')
    if verdict.get('perfect_anatomy_claimed') is not False:raise Blocked('No perfect anatomy claim permitted')
    if critical and verdict['verdict']=='PASS_QUALIFIED':raise Blocked('Positive native review contradicts unresolved visible joints/checks: '+','.join(critical))
    if verdict['verdict']!='PASS_QUALIFIED':raise Blocked('Native anatomy operator review required: '+verdict['verdict'])
    return {'qualified':True,'critical_unresolved':False,'occluded_joints_certified':False,'partially_visible_occluded_connections_unverified':partial,'validator_version':VALIDATOR_VERSION}

def _files(root,image):
    selected={x['image'] for x in read(root/'mission.json')['scenes']}
    if image not in selected:raise Blocked('Only currently selected source-native image may be reviewed')
    source=artifact(root,image);sha=digest(source)
    base=root/'qa/native-image-review'/sha
    return source,sha,base

def _candidate_files(root,payload):
    """Review an actual focused-edit output before selecting it in the mission."""
    root=Path(root);number=int(payload['focused_edit_scene_number']);m=read(root/'mission.json')
    if number<2 or number>len(m['scenes']):raise Blocked('Focused candidate review cannot replace canonical gates')
    rp=root/f'reviews/focused-scene-{number:02d}-edit.json';r=read(rp);old=m['scenes'][number-1]
    receipt_bound=(payload.get('edit_receipt_sha256')==digest(rp) if 'edit_receipt_sha256' in payload else payload.get('focused_edit_source_sha256')==r.get('source_sha256'))
    if (not receipt_bound or r.get('actual_provider_edit') is not True
        or r.get('mission_adopted') is not False or r.get('original_scene')!=old
        or digest(artifact(root,old['image']))!=r.get('source_sha256')
        or r.get('candidate_scene',{}).get('image')!=payload.get('image')):
        raise Blocked('Exact unadopted focused edit/current source receipt required for candidate review')
    source=artifact(root,payload['image']);sha=digest(source)
    if sha!=r.get('candidate_sha256') or payload.get('image_sha256',sha)!=sha:
        raise Blocked('Focused candidate image changed')
    return source,sha,root/'qa/native-image-review'/sha


def review(root,payload,*,provider=None):
    root=Path(root);image=payload['image'];candidate=payload.get('focused_edit_scene_number') is not None
    source,sha,base=_candidate_files(root,payload) if candidate else _files(root,image)
    if payload.get('image_sha256',sha)!=sha:raise Blocked('Requested native source hash changed')
    receipt=base.with_suffix('.review.json');response=base.with_suffix('.response.json');checkpoint=base.with_suffix('.provider.json');intent=base.with_suffix('.intent.json')
    if receipt.exists():
        saved=read(receipt)
        if saved['source_sha256']!=sha:raise Blocked('Native review stale')
        actual_path=artifact(root,saved['provider_response_path']) if saved.get('provider_response_path') else response
        actual=read(actual_path)
        if saved.get('response_sha256')!=digest(actual_path) or actual.get('source_sha256')!=sha or actual.get('job_id')!=saved.get('provider_job_id') or actual.get('verdict')!=saved.get('verdict'):raise Blocked('Cached native actual response lineage changed')
        return {**saved,'audit':validate(saved['verdict']),'cache_consumer_validator_version':VALIDATOR_VERSION,'new_provider_requests':0}
    protocol=payload.get('review_protocol',REVIEW_PROTOCOL)
    if protocol not in {REVIEW_PROTOCOL,LEGACY_HEAD_REVIEW_PROTOCOL,TRANSITION_REVIEW_PROTOCOL}:raise Blocked('Unsupported native image review protocol')
    base=base.parent/sha/protocol/'assessment'
    response=base.with_suffix('.response.json');checkpoint=base.with_suffix('.provider.json');intent=base.with_suffix('.intent.json')
    if payload.get('consume_existing_only') is True and not response.exists():raise Blocked('Saved native model response required; no new provider dispatch authorized')
    begin='BEGIN_SHLOKA_NATIVE_REVIEW_JSON';end='END_SHLOKA_NATIVE_REVIEW_JSON'
    prompt=('Inspect this EXACT attached FULL NATIVE image, not a contact sheet. Trace each visible hip→knee→calf→ankle→foot separately; two visible feet alone is NOT approval. Check impossible foot placement, disconnected legs, proportions, extra fingers, deity skin incl innerpalms/feet, complete hair/crescent/ears, humans and animals. Bovine hooves must not be human toes. Natural cloth/body occlusion is NOT missing leg; do not certify invisible joints. WHOLE_HEAD means the complete VISIBLE outer crown/finial/hair silhouette and face lie inside the native frame with no clipped edge. A naturally hidden opposite ear behind hair, ornaments or head angle does NOT by itself fail whole_head: use clear for the visible framing and explicitly qualify the hidden ear as unverified. Cropped crown/finial/face, obstructed deity identity, or genuinely ambiguous visible framing MUST remain uncertain/contradictory and HOLD. Never certify unseen ear geometry or perfect anatomy. If a critical visible connection is uncertain HOLD, contradiction REJECT. No perfect anatomy claim. Return JSON between '+begin+' and '+end+' schema {verdict:"PASS_QUALIFIED|HOLD|REJECT",observations:"specific source observations",perfect_anatomy_claimed:false,leg_chains:{left:{hip_to_knee:{visible:true,state:"connected|naturally_occluded|not_visible|contradictory|unknown",evidence:"specific"},knee_to_calf:{...},calf_to_ankle:{...},ankle_to_foot:{...}},right:{same four fields}},checks:{hands_digits:{state:"clear|naturally_occluded|not_applicable|uncertain|contradictory",evidence:"specific"},body_proportions:{...},skin_consistency:{...},whole_head:{...},animal_hooves:{...}}}. Ground all observations in actual attachment. SourceSHA '+sha)
    if protocol in {TRANSITION_REVIEW_PROTOCOL,REVIEW_PROTOCOL}:
        prompt += (' VISIBILITY IS PER TRANSITION: visible=true means the actual connecting segment between the two named joints is traceable, not merely that either endpoint is visible. '
                   'When an opaque garment or foreground object hides the connecting segment, even if both endpoints are visible, record visible=false and naturally_occluded only when the visible endpoints and occluder are anatomically plausible. '
                   'Describe the occluder, visible endpoints and unverified connection explicitly. If visible geometry is contradictory, record contradictory and REJECT regardless of occlusion. If a visible transition cannot be traced or the occlusion explanation is uncertain, HOLD. '
                   'Before responding, cross-check every row: connected requires visible=true; naturally_occluded and not_visible require visible=false; a visible unknown or contradictory row cannot coexist with PASS_QUALIFIED.')
    if protocol==REVIEW_PROTOCOL:
        prompt += (' SOURCE PROVENANCE IS ENFORCED LOCALLY: the supplied source SHA is correlation metadata for the original native file, not a byte-equality test for a mounted ChatGPT attachment. '
                   'The upload service may transcode or resize the visual attachment. You must not compute or certify source byte equality, and must not reject visual quality merely because processed attachment bytes differ. '
                   'The local agent independently checks the original file SHA before and after review and binds the actual upload/job/response. Assess only the actual visible image here. '
                   'Naturally concealed connecting segments are unverified, not certified connected. A plausible cloth-occluded connection with no visible contradiction may be qualified; genuine visible extra/fused/disconnected limbs, uncertain visible transitions, clipped crown/face or obstructed identity MUST remain HOLD/REJECT.')
    steps=[{'action':'open_browser'},{'action':'open_tab','args':{'name':'shloka_native_anatomy','url':'https://chatgpt.com/'}},{'action':'upload_image_to_chatgpt','args':{'path':str(source),'as':'full_native_attached'}},{'action':'ask_chatgpt','args':{'prompt':prompt,'expected_markers':[begin,end],'timeout_ms':240000,'as':'native_review'}}]
    if response.exists():record=read(response)
    else:
        _ready(Path('E:/ONE-Suite/data/cdp_session_status.json'))
        if intent.exists() and not checkpoint.exists():raise DraftStopped('Native review dispatch ambiguous; reconcile intent, no duplicate review')
        if checkpoint.exists() and read(checkpoint).get('terminal_status'):raise DraftStopped('Native review terminal; no automatic repeat')
        intent.parent.mkdir(parents=True,exist_ok=True)
        if not intent.exists():
            try:
                with intent.open('x',encoding='utf-8') as f:f.write('{"source_sha256":"'+sha+'","automatic_retry":false}')
            except FileExistsError:raise DraftPending('Native review owned by another actor',checkpoint)
        if provider is None:
            from openjarvis.one_agents.planexium_adapters import LaoDraft
            from openjarvis.tools.lao_orchestrator import LaoOrchestratorTool
            provider=LaoDraft(LaoOrchestratorTool(),'446427d7-5722-4d59-a487-8de321325cbc',(Path('E:/ONE-Suite/lao-robot/worker'),))
        try:result,job=provider.run('SHLOKA - native anatomy '+sha[:16],steps,{},checkpoint,timeout=45)
        except TimeoutError as e:raise DraftPending('Native anatomy WAITING same checkpoint; no duplicate review',checkpoint) from e
        except Exception as e:raise DraftStopped('Native anatomy provider stopped/ambiguous; no automatic retry') from e
        raw=str(result.get('native_review') or '');write(base.with_suffix('.raw.json'),{'job_id':job,'raw_response':raw,'source_sha256':sha})
        from openjarvis.one_agents.planexium_adapters import _marked_json
        try:verdict=_marked_json(raw,begin,end)
        except Exception as e:raise DraftStopped('Malformed native review archived; no new request') from e
        record={'job_id':job,'source_sha256':sha,'review_protocol':protocol,'verdict':verdict};write(response,record)
    if digest(source)!=sha or record['source_sha256']!=sha:raise Blocked('Native source changed during review')
    if candidate:
        _,candidate_sha,_=_candidate_files(root,payload)
        if candidate_sha!=sha:raise Blocked('Focused candidate/source changed during review')
    audit=validate(record['verdict'])
    result={'status':'MODEL_NATIVE_REVIEW_PASS_QUALIFIED','image':image,'source_sha256':sha,'verdict':record['verdict'],'audit':audit,'provider_job_id':record['job_id'],'response_sha256':digest(response),'provider_response_path':str(response.relative_to(root)),'review_protocol':protocol,'reviewer':'Dedicated Shloka ChatGPT model full-native review','human_owner_approval_claimed':False,'scope':'Full-native model assessment, not perfect anatomy or encoded crop certification'}
    if candidate:result['focused_edit_receipt_sha256']=digest(root/f'reviews/focused-scene-{int(payload["focused_edit_scene_number"]):02d}-edit.json')
    write(receipt,result);return result

def require_all(root):
    root=Path(root);rows=[]
    for scene in read(root/'mission.json')['scenes']:
        source,sha,base=_files(root,scene['image']);p=base.with_suffix('.review.json')
        if not p.exists():raise Blocked('Missing full-native model anatomy review: '+scene['image'])
        row=read(p)
        if row.get('source_sha256')!=sha or row.get('image')!=scene['image'] or row.get('human_owner_approval_claimed') is not False:raise Blocked('Stale or incorrectly attributed native review')
        response=artifact(root,row['provider_response_path']) if row.get('provider_response_path') else base.with_suffix('.response.json')
        if not response.exists() or row.get('response_sha256')!=digest(response):raise Blocked('Native actual response evidence missing/stale')
        actual=read(response)
        if actual.get('source_sha256')!=sha or actual.get('verdict')!=row.get('verdict') or actual.get('job_id')!=row.get('provider_job_id'):raise Blocked('Native verdict differs from bound actual provider response')
        validate(row['verdict']);rows.append({'image':scene['image'],'source_sha256':sha,'review_sha256':digest(p)})
    if not rows:raise Blocked('Selected native image manifest empty')
    result={'status':'ALL_SELECTED_NATIVE_MODEL_REVIEWS_QUALIFIED','images':rows,'selected_manifest_sha256':fingerprint(rows),'perfect_anatomy_certified':False}
    write(root/'qa/native-image-review/selected-manifest.json',result);return result