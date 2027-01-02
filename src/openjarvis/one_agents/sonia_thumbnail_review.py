"""Bounded local image review for Sonia's generated thumbnail candidates.

Pixel legibility is not story quality. Review the actual candidate pixels beside
the approved portrait; never infer visual success from its prompt or filename.
"""
from __future__ import annotations
import base64,hashlib,io,json,re,urllib.request
from pathlib import Path
from PIL import Image,ImageOps
from openjarvis.one_agents import local_llm

VERSION='sonia-pixel-story-review-v7-arm-scale'
SYSTEM='''Review actual YouTube thumbnail pixels, not the intention of the brief.
Image 1 is Sonia's approved identity reference. ONLY the LAST image is the ONE candidate.
Require a large visible story action, choice or consequence grounded in the brief.
A neutral host holding a generic map against a tourism postcard is NOT a depicted stay-area choice.
Do not mistake readable text, saturated colours or a declared gesture for executed storytelling.
Reject dominant boxed text panels, obviously distorted facial/head-neck-body anatomy, or a substituted face.
Natural reference facial anatomy and full hair must survive; do not demand exaggerated facial distortion.
Inspect every visible foreground hand, especially at image edges. Report hand_review.state as
absent (no hand visible), free (no object contact), contact (touching, grasping, resting)
or uncertain. Describe the visible digits, thumb direction, wrist to sleeve connection and
contact surface in evidence. Natural occlusion can hide fingers. Reject duplicated, fused,
missing or twisted digits, a disconnected wrist, an impossible thumb, floating or penetrating
contact, or a grip that fails to wrap around the object's edge. Trace the arm from shoulder through cuff to determine left versus right.
Check each visible hand against the same subject's face and shoulder width in perspective.
Judge palm breadth, curled versus open fingers, depth and foreshortening. No fixed face ratio.
Reject miniaturized or oversized hands, pinched or swollen wrists, or implausible forearm
taper into the cuff. Record each scale check separately and explain relative size in evidence.
Inspect the whole arm in the full image before the hand. Follow shoulder, elbow, forearm,
wrist and contact point in depth. Set wrist_ok false for a forced reversal, disconnected
arm or reach through a barrier even if the fingers look correct. Describe the chain in evidence.
Reject a mirrored hand or thumb orientation incompatible with palm and forearm. On a rail
check the closed fist and continuity above and below the grasp. Assess the weakest hand.
Mark uncertain checks false. Do not infer validity from a story score.
Do not invent facts or rate predicted CTR. Return JSON only: {"candidates":[{"id":1,
"clear_story":true,"generic_postcard":false,"identity_issue":false,"boxed_panel":false,
"story_score":4,"observed_story":"concrete objects/action actually visible",
"visible_text":"transcribe the prominent hook exactly","choice_options":["actual visible option one","actual visible option two"],
"generic_map_prop":false,"reason":"short evidence",
"hand_review":{"state":"absent/free/contact/uncertain","digits_ok":false,"thumb_ok":false,
"wrist_ok":false,"contact_ok":false,"occlusion_ok":false,"hand_face_scale_ok":false,"wrist_scale_ok":false,"forearm_scale_ok":false,"evidence":"specific observation"}}]}.
Use choice_options=[] when there are not two distinct visibly depicted alternatives. Holding a single folded
map is NOT two hotel choices. A generic map prop is true for an unfolded map without depicted alternative options.
story_score is 0-5. Missing or uncertain observations must not be marked true as a default.'''

def hand_check(answer, require_grip=False, *, detail_only=False):
    """Require explicit evidence even when the thumbnail has no visible hand."""
    report = answer.get("hand_review")
    if not isinstance(report, dict):
        return False
    evidence = report.get("evidence")
    if not isinstance(evidence, str) or len(evidence.strip()) < 8:
        return False
    state = report.get("state")
    if require_grip and state != "contact":
        return False
    if state == "absent":
        return not re.search(r"\b(holding|holds|gripping|grips|waving|pointing|fingers|hands?)\b",
                             str(answer.get("observed_story", "")), re.I)
    if state not in ("free", "contact"):
        return False
    if not all(report.get(k) is True for k in ("digits_ok", "thumb_ok", "wrist_ok")):
        return False
    # Only the full frame supplies the face and shoulder reference.
    if not detail_only and not all(report.get(k) is True for k in
            ("hand_face_scale_ok", "wrist_scale_ok", "forearm_scale_ok")):
        return False
    if state == "free":
        return not re.search(r"\b(gripping|grips|holding|holds|grasping)\b",
                             str(answer.get("observed_story", "")), re.I)
    return all(report.get(k) is True for k in ("contact_ok", "occlusion_ok"))


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def _image(path, crop=None, *, vertical=False):
    with Image.open(path) as source:
        image=ImageOps.exif_transpose(source).convert('RGB')
        if crop is not None:
            x,y,x2,y2=crop
            if not (0<=x<x2<=image.width and 0<=y<y2<=image.height):
                raise ValueError("Invalid grip detail")
            image=image.crop(crop)
        image.thumbnail((512,896) if vertical else (768,512))
        output=io.BytesIO();image.save(output,'JPEG',quality=86)
    return base64.b64encode(output.getvalue()).decode('ascii')

def pose_matches(report):
    return (report.get("visible_fingers")==4 and report.get("thumb_visible") is False
            and report.get("back_of_hand_visible") is True)

def grip_detail(path, box, terms, request, dorsal=False):
    # Independently identify the surface without disclosing the expected answer.
    payload={"instruction":"Inspect this close-up only. Identify the object touching the fingers by its actual color, material and shape. Give the object in English. Inspect every digit and wrist. Return hand_review with state, evidence and all five boolean checks."}
    if dorsal:
        payload["inspect_pose"]=True
    detail=_image(path,box)
    response,model=request(payload,[detail],detail_only=True)
    report=response.get("hand_review") or {}
    if not isinstance(report,dict):
        return {"passed":False,"review":report,"model":model,"box":box}
    evidence=report.get("evidence","")
    if isinstance(evidence,dict):
        evidence=" ".join(v for v in evidence.values() if isinstance(v,str))
        report["evidence"]=evidence
    if not isinstance(evidence,str):
        evidence=""
    ok=(not dorsal or pose_matches(report)) and hand_check(response,True,detail_only=True) and bool(terms) and any(
        re.search(r"\b"+re.escape(term.strip())+r"\b",evidence,re.I)
        for term in terms if term.strip())
    return {"passed":bool(ok),"review":report,"model":model,"box":box}

def ask(payload,images,*,detail_only=False):
    names=local_llm.installed()
    priority=('qwen3.5:9b','ministral-3:3b') if detail_only or payload.get('grip_region') or payload.get('vertical_review') else ('ministral-3:3b','qwen3.5:9b')
    model=next((name for name in priority if name in names),None)
    if not model:raise RuntimeError('No installed Sonia vision-review model')
    body={'model':model,'stream':False,'think':False,'format':'json','keep_alive':0,
          'options':local_llm.options(0,4096,num_predict=900),
          'messages':[{'role':'system','content':('Inspect the single hand closeup. Check anatomical handedness against wrist rotation and thumb opposition. occlusion_ok means the object and fingers overlap in a physically plausible way, including when some fingers are hidden. Output JSON {"hand_review":{"state":"contact/free/uncertain","digits_ok":false,"thumb_ok":false,"wrist_ok":false,"contact_ok":false,"occlusion_ok":false,"evidence":"describe surface color and object, fingers and wrist"}}. Set each to true only if visually correct. Natural hidden fingers are allowed.' if detail_only else SYSTEM)},{'role':'user','content':json.dumps(payload),'images':images}]}
    if detail_only and payload.get("inspect_pose"):
        body["messages"][0]["content"]+=" Report visible_fingers as observed count excluding thumb. thumb_visible means any part of thumb is visible. back_of_hand_visible means dorsal side faces camera. Count from pixels."
        fields={key:{"type":"boolean"} for key in ("digits_ok","thumb_ok","wrist_ok","contact_ok","occlusion_ok","thumb_visible","back_of_hand_visible")}
        fields.update(state={"type":"string"},visible_fingers={"type":"integer"},evidence={"type":"string"})
        body["format"]={"type":"object","required":["hand_review"],"properties":{"hand_review":{"type":"object","required":list(fields),"properties":fields}}}
    if not detail_only:
        def schema(fields):
            return {"type":"object","required":list(fields),"properties":fields}
        flag={"type":"boolean"}
        string={"type":"string"}
        hands=schema(dict(state=string,evidence=string,digits_ok=flag,thumb_ok=flag,
                          wrist_ok=flag,contact_ok=flag,occlusion_ok=flag,
                          hand_face_scale_ok=flag,wrist_scale_ok=flag,forearm_scale_ok=flag))
        item=schema(dict(id={"type":"integer"},clear_story=flag,generic_postcard=flag,
                         identity_issue=flag,boxed_panel=flag,story_score={"type":"integer"},
                         observed_story=string,visible_text=string,choice_options={"type":"array","items":string},
                         generic_map_prop=flag,reason=string,hand_review=hands))
        if payload.get("vista_proportions"):
            for key in ("face_contour_ok", "head_neck_ok", "shoulder_span_ok", "arm_torso_ok", "proportion_evidence"):
                item["properties"][key] = string if key == "proportion_evidence" else flag
                item["required"].append(key)
            body["messages"][0]["content"] += (
                " Image 1 is a three-panel identity sheet of one person. Compare the last image to "
                "the RIGHT face close-up for cheek and jaw contour and CENTRE standing view for head "
                "scale, neck length, shoulder span, upper arms and torso relative to the head. "
                "Account for pose, expression, hair and fabric. Reject widening and slimming equally. "
                "Mark unverifiable checks false. Describe the visible comparisons in proportion_evidence.")
        if payload.get("vista_acting"):
            for key in ("expression_matches", "gesture_matches", "placement_matches", "double_palm_reveal", "acting_evidence"):
                item["properties"][key] = string if key == "acting_evidence" else flag
                item["required"].append(key)
            body["messages"][0]["content"] += (
                " Describe the final image's eyes, mouth, hand action and frame side in acting_evidence. "
                "Compare those pixels with vista_acting. Mark uncertain matches false. "
                "double_palm_reveal means both palms presenting the scene, even when mirrored.")
        body["format"]=schema({"candidates":{"type":"array","items":item,"minItems":1,"maxItems":1}})
    from openjarvis.one_agents import render_priority
    render_priority.require_available()
    request=urllib.request.Request(local_llm.OLLAMA+'/api/chat',data=json.dumps(body).encode(),headers={'Content-Type':'application/json'})
    try:
        with urllib.request.urlopen(request,timeout=120) as response:raw=json.loads(response.read())
    except TimeoutError:
        # Transport fallback only. Never override a completed negative review.
        if not payload.get('vertical_review') or model != 'qwen3.5:9b' or 'ministral-3:3b' not in names:
            raise
        render_priority.require_available()
        model = body['model'] = 'ministral-3:3b'
        body.pop('think', None)
        request=urllib.request.Request(local_llm.OLLAMA+'/api/chat',data=json.dumps(body).encode(),headers={'Content-Type':'application/json'})
        with urllib.request.urlopen(request,timeout=240) as response:raw=json.loads(response.read())
    return json.loads(raw['message']['content']),model

def review_candidates(candidates,*,reference,title,visual,request=None):
    rows=[r for r in candidates if r.get('ok') and r.get('source')!='local_fallback' and Path(str(r.get('path') or '')).is_file()]
    if not rows:return {}
    evidence={str(r['path']):{'policy':VERSION,'image_sha256':digest(r['path']),
              'reference_sha256':digest(reference),
              'contract_sha256':hashlib.sha256(json.dumps([title,visual,r.get('text'),r.get('story_visual'),r.get('require_grip'),r.get('grip_box'),r.get('grip_terms'),r.get('dorsal_grip')],ensure_ascii=False).encode()).hexdigest(),
              'status':'unavailable','eligible':False} for r in rows}
    pending=[]
    for row in rows:
        path=Path(row['path']);expected=evidence[str(path)]
        try:
            cached=json.loads(path.with_suffix(path.suffix+'.story-review.json').read_text(encoding='utf-8'))
            if cached.get('status')=='reviewed' and all(cached.get(k)==expected[k] for k in ['policy','image_sha256','reference_sha256','contract_sha256']):
                evidence[str(path)]=cached;continue
        except (OSError,ValueError):pass
        pending.append(row)
    rows=pending
    if not rows:return evidence
    for row in rows:
        # Isolate candidates. A multi-candidate vision request leaked the new
        # design's hotel keys into its description of the old postcard image.
        payload={'title':title,'candidate_id':1,'requires_visible_choice':bool(re.search(r'choose|choice|versus|\bvs\b|two .*options|stay here',visual+' '+str(row.get('text') or ''),re.I)),
                 'instruction':'Describe only the last image. Transcribe its actual text and objects before judging; do not infer objects from the topic.'}
        try:
            if row.get("grip_box"):
                with Image.open(row["path"]) as original:
                    width,height=original.size
                payload["grip_region"]=[round(v*100/d,1) for v,d in zip(row["grip_box"],[width,height,width,height])]
                payload["instruction"]+=" Inspect the possible hand in grip_region (left,top,right,bottom percentages from top left) at the edge. Identify the surface visually. Do not assume contact."
            response,model=(request or ask)(payload,[_image(reference),_image(row['path'],vertical=True) if row.get('vertical') else _image(row['path'])])
            answers=response.get('candidates',[])
            if len(answers)!=1:continue
            answer=answers[0];score=answer.get('story_score')
            valid=(isinstance(score,(int,float)) and not isinstance(score,bool) and 0<=score<=5
                   and isinstance(answer.get('observed_story'),str) and bool(answer['observed_story'].strip())
                   and all(type(answer.get(key)) is bool for key in ['clear_story','generic_postcard','identity_issue','boxed_panel']))
            options=answer.get('choice_options')
            caption=str(answer.get('observed_story') or '')
            stay_choice=payload['requires_visible_choice'] and bool(re.search(r'hotel|stay|accommodation',title+' '+visual+' '+str(row.get('text') or ''),re.I))
            held_map=(bool(re.search(r'hold\w*\b.{0,50}\bmap\b',caption,re.I))
                      and not re.search(r'key|card',caption,re.I))
            choice_ok=(not payload['requires_visible_choice'] or
                isinstance(options,list) and len({str(x).strip().casefold() for x in options if str(x).strip()})>=2
                and answer.get('generic_map_prop') is False and not (stay_choice and held_map))
            from openjarvis.one_agents.sonia_thumbnail_bible import hook_matches_story
            words=lambda value:set(re.findall(r'[^\W_]+',str(value).casefold()))
            hook_ok=(hook_matches_story(str(row.get('text') or ''),str(row.get('story_visual') or ''))
                     and bool(words(row.get('text'))) and words(row.get('text'))<=words(answer.get('visible_text') or ''))
            hand_ok=hand_check(answer, require_grip=bool(row.get('require_grip')))
            if row.get("grip_box") or row.get("grip_terms") or row.get("dorsal_grip"):
                detail=grip_detail(row["path"],row["grip_box"],row["grip_terms"],request or ask,bool(row.get("dorsal_grip")))
                evidence[str(row["path"])]["contact_detail"]=detail
                hand_ok=hand_ok and detail["passed"] and hand_check(answer,True)
            eligible=(valid and hand_ok and choice_ok and hook_ok and answer['clear_story'] and not any(answer[k] for k in ['generic_postcard','identity_issue','boxed_panel']) and score>=3)
            evidence[str(row['path'])].update(status='reviewed' if valid else 'incomplete',model=model,
                eligible=bool(eligible),story_score=score if valid else 0,observations=answer,
                hand_contract_passed=hand_ok,choice_contract_passed=bool(choice_ok),hook_contract_passed=bool(hook_ok))
        except Exception as exc:
            from .render_priority import LocalDeferred
            if isinstance(exc, LocalDeferred):
                raise
            evidence[str(row['path'])]['error']=f'{type(exc).__name__}: {str(exc)[:240]}'
    # Cached evidence is reusable only for these exact candidate/reference bytes.
    for row in rows:
        path=Path(row['path']);path.with_suffix(path.suffix+'.story-review.json').write_text(json.dumps(evidence[str(path)],ensure_ascii=False,indent=2),encoding='utf-8')
    return evidence
