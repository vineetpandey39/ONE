"""Actual source-attached model canonical QC, separate from geometry/owner review."""
import json
from pathlib import Path
from .core import read,write,digest,fingerprint,artifact
from .daily_lyrics_provider import DraftPending,DraftStopped,_ready
from .daily_creative_provider import VERSION,CANON

REVIEW_PROTOCOL='visible-qualified-local-source-v2'

CHECKS=('identity_matches_deity','canonical_anatomy','complete_crown_face','consistent_skin','native_frame_reviewed','attributes_correct','premium_brief_fidelity')
BEGIN='BEGIN_SHLOKA_CANONICAL_REVIEW_JSON'
END='END_SHLOKA_CANONICAL_REVIEW_JSON'

def validate(value):
    if value.get('verdict')!='PASS':raise DraftStopped('Actual canonical model review HOLD; no dependent images')
    if any(value.get('checks',{}).get(k) is not True or not isinstance(value.get('evidence',{}).get(k),str) or not value['evidence'][k].strip() for k in CHECKS):
        raise DraftStopped('Each canonical check needs observed evidence, not generic approval')

def review(root,payload=None,*,provider=None,readiness_path=None):
    root=Path(root);payload=payload or {};m=read(root/'mission.json')
    if m.get('brand')!='shloka_by_shloka' or m.get('visual_quality_profile')!=VERSION or m.get('deity') not in CANON:raise DraftStopped('Generic daily canonical source required')
    scene=m['scenes'][0];image=artifact(root,scene['image']);sha=digest(image)
    if payload.get('image_sha256',sha)!=sha:raise DraftStopped('Canonical requested source changed')
    from PIL import Image
    with Image.open(image) as native:
        width,height=native.size
    if width<1280 or height<720 or abs(width/height-16/9)>.05:raise DraftStopped('Full native landscape canonical image required')
    binding=fingerprint({'source_sha256':sha,'deity':m['deity'],'bible':m['visual_consistency_bible'],'prompt':scene['prompt'],'version':VERSION})
    folder=root/'qa/canonical-reference-provider'/binding/REVIEW_PROTOCOL;folder.mkdir(parents=True,exist_ok=True)
    response=folder/'response.json';checkpoint=folder/'provider.json';intent=folder/'intent.json';stopped=folder/'stopped.json'
    if stopped.exists():raise DraftStopped('Canonical review stopped; reconcile source, no automatic repeat')
    if response.exists():record=read(response)
    else:
        _ready(Path(readiness_path or 'E:/ONE-Suite/data/cdp_session_status.json'))
        if intent.exists() and not checkpoint.exists():raise DraftStopped('Ambiguous canonical dispatch; no duplicate')
        if checkpoint.exists() and read(checkpoint).get('terminal_status'):raise DraftStopped('Terminal canonical checkpoint; no retry')
        if not intent.exists():
            try:
                with intent.open('x',encoding='utf-8') as stream:json.dump({'binding':binding,'source_sha256':sha,'session':'shloka-chatgpt'},stream)
            except FileExistsError:raise DraftPending('Canonical review dispatch already owned',checkpoint)
        prompt=('Inspect ONLY the exact attached full-native canonical image, not an imagined ideal. This is model image QC, never human/owner approval. '
                'Compare principal deity identity, correct sacred attributes, all visible connected limbs/hands/feet, plausible proportions, skin colour including palms, full crown/hair/ears/face and premium lighting/material/brief fidelity. '
                'VISIBLE-QUALIFIED ANATOMY: judge visible joint chains, hands, digits, proportions and tail segments for contradictions. Natural cloth/body occlusion is not a missing or disconnected limb. Explicitly qualify hidden hips, knees or tail origins as unverified; never certify hidden joints or perfect anatomy. A positive canonical_anatomy check concerns observable coherence only. HOLD for visible extra/fused/disconnected limbs, implausible proportions, genuinely ambiguous VISIBLE anatomy, or concealment preventing deity identity or required sacred-attribute assessment. Keep complete crown/face/ears, visible skin including palms, required attributes and actual brief fidelity strict. '
                'SOURCE PROVENANCE: local code hashes the source before and after this review and binds the exact upload path. ChatGPT may transform uploaded image bytes. Do NOT compute, invent or certify file SHA equality, and do not treat a processed-attachment byte hash as an image defect. Your job is visual observation, not transport integrity certification. No editing/generation or invented scripture. '
                'Deity '+m['deity']+'; direction '+CANON[m['deity']]['direction']+'; approved visual bible '+m['visual_consistency_bible']+'; exact scene '+scene['prompt']+
                '; native dimensions '+str([width,height])+'; sourceSHA '+sha+'. Return JSON between '+BEGIN+' and '+END+
                ' {verdict:"PASS|HOLD",checks:{'+','.join(k+':true|false' for k in CHECKS)+'},evidence:{'+','.join(k+':"specific actually observed details"' for k in CHECKS)+'}}.')
        steps=[{'action':'open_browser'},{'action':'open_tab','args':{'name':'shloka_canonical_review','url':'https://chatgpt.com/'}},
               {'action':'upload_image_to_chatgpt','args':{'path':str(image),'as':'canonical_native_source'}},
               {'action':'ask_chatgpt','args':{'prompt':prompt,'expected_markers':[BEGIN,END],'timeout_ms':240000,'as':'canonical_review'}}]
        if provider is None:
            from openjarvis.one_agents.planexium_adapters import LaoDraft
            from openjarvis.tools.lao_orchestrator import LaoOrchestratorTool
            provider=LaoDraft(LaoOrchestratorTool(),'446427d7-5722-4d59-a487-8de321325cbc',(Path('E:/ONE-Suite/lao-robot/worker'),))
        try:result,job=provider.run('SHLOKA - canonical native image review '+binding[:16],steps,{},checkpoint,timeout=45)
        except TimeoutError as exc:raise DraftPending('Canonical review waiting same saved provider job',checkpoint) from exc
        except Exception as exc:
            write(stopped,{'reason':'PROVIDER_TERMINAL_OR_AMBIGUOUS','automatic_retry':False})
            raise DraftStopped('Canonical provider stopped; no fallback') from exc
        raw=str(result.get('canonical_review') or '');write(folder/'raw.json',{'binding':binding,'provider_job_id':job,'raw_response':raw})
        from openjarvis.one_agents.planexium_adapters import _marked_json
        try:value=_marked_json(raw,BEGIN,END)
        except Exception as exc:
            write(stopped,{'reason':'MALFORMED_REAL_RESPONSE','automatic_retry':False})
            raise DraftStopped('Malformed canonical response archived') from exc
        record={'binding':binding,'review_protocol':REVIEW_PROTOCOL,'source_sha256':sha,'provider_job_id':job,'verdict':value};write(response,record)
    if record.get('binding')!=binding or record.get('source_sha256')!=digest(image):raise DraftStopped('Canonical response source changed')
    try:validate(record['verdict'])
    except DraftStopped:
        write(stopped,{'reason':'MODEL_HOLD_OR_UNCERTAIN','response_sha256':digest(response),'automatic_retry':False})
        raise
    value=record['verdict']
    receipt={'approved':True,'review_protocol':REVIEW_PROTOCOL,'source_binding_scope':'Locally hashed source/upload path; model visual observations only','reviewer':'Dedicated Shloka ChatGPT source-attached canonical model review','review_kind':'ACTUAL_NATIVE_IMAGE_AGENT_REVIEW',
             'image':scene['image'],'image_sha256':sha,'native_dimensions':[width,height],**value['checks'],'observed_evidence':value['evidence'],
             'provider_job_id':record['provider_job_id'],'provider_response_sha256':digest(response),'provider_response_path':str(response.relative_to(root)),'source_binding_sha256':binding,'human_owner_approval_claimed':False,
             'geometry_or_encoded_crop_approval_claimed':False,'authorization_reference':'Actual model observations of this exact attached native canonical source; no owner approval claim'}
    target=root/'reviews/daily-canonical-reference.json';write(target,receipt)
    return {'status':'CANONICAL_MODEL_REFERENCE_REVIEW_PASS','review_path':str(target),'review_sha256':digest(target),'provider_job_id':record['provider_job_id'],'image_sha256':sha,'images_generated':0,'human_owner_approval_claimed':False}
