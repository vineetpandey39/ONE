"""Bounded local image review for Sonia's generated thumbnail candidates.

Pixel legibility is not story quality. Review the actual candidate pixels beside
the approved portrait; never infer visual success from its prompt or filename.
"""
from __future__ import annotations
import base64,hashlib,io,json,urllib.request
from pathlib import Path
from PIL import Image,ImageOps
from openjarvis.one_agents import local_llm

VERSION='sonia-pixel-story-review-v1'
SYSTEM='''Review actual YouTube thumbnail pixels, not the intention of the brief.
Image 1 is Sonia's approved identity reference. Remaining images are candidates in order.
Require a large visible story action, choice or consequence grounded in the brief.
A neutral host holding a generic map against a tourism postcard is NOT a depicted stay-area choice.
Do not mistake readable text, saturated colours or a declared gesture for executed storytelling.
Reject dominant boxed text panels, obviously distorted facial/head-neck-body anatomy, or a substituted face.
Natural reference facial anatomy and full hair must survive; do not demand exaggerated facial distortion.
Do not invent facts or rate predicted CTR. Return JSON only: {"candidates":[{"id":1,
"clear_story":true,"generic_postcard":false,"identity_issue":false,"boxed_panel":false,
"story_score":4,"observed_story":"concrete objects/action actually visible","reason":"short evidence"}]}.
story_score is 0-5. Missing or uncertain observations must not be marked true as a default.'''

def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def _image(path):
    with Image.open(path) as source:
        image=ImageOps.exif_transpose(source).convert('RGB')
        image.thumbnail((768,512))
        output=io.BytesIO();image.save(output,'JPEG',quality=86)
    return base64.b64encode(output.getvalue()).decode('ascii')

def ask(payload,images):
    names=local_llm.installed()
    model=next((name for name in ('ministral-3:3b','qwen3.5:9b') if name in names),None)
    if not model:raise RuntimeError('No installed Sonia vision-review model')
    body={'model':model,'stream':False,'think':False,'format':'json','keep_alive':0,
          'options':local_llm.options(0,4096,num_predict=900),
          'messages':[{'role':'system','content':SYSTEM},{'role':'user','content':json.dumps(payload),'images':images}]}
    request=urllib.request.Request(local_llm.OLLAMA+'/api/chat',data=json.dumps(body).encode(),headers={'Content-Type':'application/json'})
    with urllib.request.urlopen(request,timeout=120) as response:raw=json.loads(response.read())
    return json.loads(raw['message']['content']),model

def review_candidates(candidates,*,reference,title,visual,request=None):
    rows=[r for r in candidates if r.get('ok') and r.get('source')!='local_fallback' and Path(str(r.get('path') or '')).is_file()]
    if not rows:return {}
    evidence={str(r['path']):{'policy':VERSION,'image_sha256':digest(r['path']),
              'reference_sha256':digest(reference),'status':'unavailable','eligible':False} for r in rows}
    payload={'title':title,'approved_visual':visual,'candidates':[{'id':i,'hook':r.get('text'),'requested_visual':r.get('story_visual') or visual} for i,r in enumerate(rows,1)]}
    try:
        response,model=(request or ask)(payload,[_image(reference)]+[_image(r['path']) for r in rows])
        answers=response.get('candidates',[])
        for i,row in enumerate(rows,1):
            matches=[answer for answer in answers if answer.get('id')==i]
            if len(matches)!=1:continue
            answer=matches[0];score=answer.get('story_score')
            valid=(isinstance(score,(int,float)) and not isinstance(score,bool) and 0<=score<=5
                   and isinstance(answer.get('observed_story'),str) and bool(answer['observed_story'].strip())
                   and all(type(answer.get(key)) is bool for key in ['clear_story','generic_postcard','identity_issue','boxed_panel']))
            eligible=(valid and answer['clear_story'] and not any(answer[k] for k in ['generic_postcard','identity_issue','boxed_panel']) and score>=3)
            evidence[str(row['path'])].update(status='reviewed' if valid else 'incomplete',model=model,
                eligible=bool(eligible),story_score=score if valid else 0,observations=answer)
    except Exception as exc:
        for item in evidence.values():item['error']=f'{type(exc).__name__}: {str(exc)[:240]}'
    # Cached evidence is reusable only for these exact candidate/reference bytes.
    for row in rows:
        path=Path(row['path']);path.with_suffix(path.suffix+'.story-review.json').write_text(json.dumps(evidence[str(path)],ensure_ascii=False,indent=2),encoding='utf-8')
    return evidence
