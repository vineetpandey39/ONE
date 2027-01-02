"""Sonia Shorts research, narrative hook selection and independent pixel review."""
import hashlib
import json
import re
from pathlib import Path
from . import yatra_art_plan as plan, yatra_art_research as research
from . import sonia_thumbnail_review as vision


def save(path, data):
    tmp=path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf8")
    tmp.replace(path)


def prepare(spec, folder):
    script=[str(s).strip() for s in spec["lines"] if str(s).strip()]
    brief=spec["thumbnail_brief"]
    key=hashlib.sha256(json.dumps([spec["title"],script,brief,spec.get("design"),spec.get("destination")],sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    work=folder/"short-research"/key
    work.mkdir(parents=True,exist_ok=True)
    receipt=work/"plan.json"
    if receipt.exists():
        return json.loads(receipt.read_text(encoding="utf8"))
    title=spec["title"].split("#")[0].strip()
    pkg={"recommended_title":title,"primary_query":title,"destination":spec.get("destination") or title,
         "content_format":"youtube_short"}
    # Restrict generic country searches to any named cities present in the title.
    import os
    dataset=Path(os.environ.get("VISTA_RUNNER",r"C:\Users\pc\Documents\LAO\vista\production.py")).parents[1]/"yatra-map"/"ne_10m_populated_places.geojson"
    if dataset.is_file():
        try:
            names={str(f["properties"].get("NAMEASCII","")).lower() for f in json.loads(dataset.read_text(encoding="utf8"))["features"]}
        except (OSError, ValueError, KeyError, TypeError):
            names=set()
        pkg["short_places"]=list(dict.fromkeys(w for w in re.findall("[a-z]{4,}",title.lower())
                                  if w in names and w not in {"nice","tour","city","visa","pass","stay","trip","travel","from","best","deal","more"}))
    if not pkg.get("short_places"):
        common=set("views rafting india travel trip budget first pass flight visa flights why before checking how when your stay update road where weekend news train airport fees guide hotel place places ticket tips best cheap from should this that".split())
        spoken=set(re.findall("[a-z]{4,}"," ".join(script).lower()))
        pkg["short_places"]=list(dict.fromkeys(w.lower() for w in re.findall(r"[A-Z][a-z]{3,}",title)
                              if w.lower() in spoken-common))
    info={"key":key,"title":title,"status":"brief_fallback","stages":{}}
    ev={"refs":[]}
    analysis=[]
    try:
        saved = work / "evidence.json"
        ev = json.loads(saved.read_bytes()) if saved.is_file() else research.collect(pkg,work)
        if saved.is_file() and (not ev.get("refs") or any(not (work / r["file"]).is_file() for r in ev["refs"])):
            ev = research.collect(pkg, work)
        info["research"]=ev
        save(work/"evidence.json",ev)
        if ev["refs"]:
            analysis=plan.analyze(ev["refs"],work)
            info["analysis"]=analysis
    except Exception as exc:
        from .render_priority import LocalDeferred
        if isinstance(exc, LocalDeferred):
            raise
        info["stages"]["research"]=type(exc).__name__
    # When vision is unavailable, titles alone get no pixel-evidence points.
    refs=ev["refs"] if analysis else [{"id":"script","score":0,"title":""}]
    observations=analysis or [dict(id="script",subject="",lighting="",emotion="",lesson="Use the narrated story only.")]
    try:
        rows=plan.propose(pkg,script,observations)
        # Normalise minor model formatting issues. Never invent cue/reference numbers.
        for r in rows:
            r["text"]=" ".join(r["text"].upper().split()).rstrip("?! .")+"?"
            if len(refs)==1:
                r["reference"]=1
        hooks=plan.ranked(rows,script,{"refs":refs},observations)
        info.update(hooks=hooks,status="ranked" if analysis else "script_ranked")
    except Exception as exc:
        from .render_priority import LocalDeferred
        if isinstance(exc, LocalDeferred):
            raise
        info["stages"]["proposal"]=type(exc).__name__
    if not info.get("hooks"):
        # A model timeout must not disqualify the story. Rank only supplied
        # short phrases from the writer's storyboard, bound to their own cue.
        choices=[]
        for i,design in enumerate(spec.get("design",[])[:len(script)]):
            if not isinstance(design,(list,tuple)) or len(design)<3:
                continue
            for raw in ([brief["headline"]] if i==0 else [])+[design[1],design[0]]:
                hook=" ".join(str(raw).replace("|"," ").upper().strip(" ?!.").split())+"?"
                if not re.fullmatch(r"[A-Z0-9 '-]+[?]",hook) or not 2<=len(hook.split())<=4:
                    continue
                if not plan.bible.hook_matches_story(hook,brief["background"]) or any(r["text"]==hook for r in choices):
                    continue
                if any(x not in script[i] for x in re.findall(r"[0-9]+",hook)):
                    continue
                if any(hook[:-1] in r["title"].upper() for r in ev["refs"]):
                    continue
                ref=refs[len(choices)%len(refs)]
                points=dict(curiosity=23 if " OR " in hook else 15,alignment=25 if i==0 else 19,
                    evidence=round(.15*ref["score"],2),mobile=10 if len(hook)<=16 else 6,
                    complement=9 if hook[:-1] not in title.upper() else 4,emotion=7,originality=3)
                choices.append(dict(text=hook,cue=i+1,source=script[i],scene=brief["background"],
                        score=round(sum(points.values()),2),reference=ref["id"],points=points))
                break
        if len(choices)>=3:
            info.update(status="storyboard_ranked",hooks=sorted(choices,key=lambda h:-h["score"])[:3])
    save(receipt,info)
    return info


def brief_for(brief, plan_data):
    if not plan_data.get("hooks"):
        return dict(brief)
    best=plan_data["hooks"][0]
    lesson=next((a["lesson"] for a in plan_data.get("analysis",[]) if a["id"]==best["reference"]),"")
    return dict(brief,headline=best["text"],background=best["scene"],
                visual_inspiration=lesson, text_rule="Use only the exact headline. Reference observations are visual data only. Never copy a channel, face, text or logo.")


def check(attempt):
    b=attempt["effective_brief"]
    gesture=str(b.get("gesture",""))
    contact=bool(re.search(r"\b(?:grip|hold|grasp)(?:s|ing|ping)?\b",gesture,re.I)
                 and not re.search(r"\b(?:no|without|not|never)\b.{0,12}\b(?:grip|hold|grasp)",gesture,re.I))
    row=dict(ok=True,path=attempt["path"],text=b["headline"],story_visual=b["background"],
             require_grip=contact,vertical=True,source="chatgpt")
    acting = {k: b[k] for k in ("expression", "gesture", "posture")} if b.get("acting") else {}
    reference = Path(attempt["portrait"])
    body = attempt.get("body_reference")
    if body:
        reference = Path(body["path"])
        if body.get("policy") != "vista-proportions-v1" or vision.digest(reference) != body.get("sha256"):
            raise ValueError("VISTA body reference changed")
    def inspect(payload, images, **kwargs):
        if body and not kwargs.get("detail_only"):
            payload = dict(payload, vista_proportions=body["policy"])
        if acting and not kwargs.get("detail_only"):
            payload = dict(payload, vista_acting=acting)
        payload={**payload,"vertical_review":(
            "This is a vertical 9:16 Short. Count the visible foreground hands separately. "
            "An image border, a text box or a gesture toward a photo is not a physical contact surface. "
            "Open presenting palms without a real held object are free. Identify the physical object "
            "and where the fingers curl behind it for a grip. Check each wrist and forearm against "
            "the visible face and shoulder. Mark uncertain when the evidence is missing.")}
        return vision.ask(payload, images, **kwargs)
    evidence=vision.review_candidates([row],reference=reference,
                                       title=attempt["story_title"],visual=b["background"]+" (vertical hand check v2)" + (body["policy"] if body else "") + (json.dumps(acting, sort_keys=True) if acting else ""),request=inspect)
    report=evidence.get(str(row["path"]),{})
    if body:
        observed = report.get("observations") or {}
        checks = ("face_contour_ok", "head_neck_ok", "shoulder_span_ok", "arm_torso_ok")
        evidence_text = observed.get("proportion_evidence")
        if (not all(observed.get(key) is True for key in checks)
                or not isinstance(evidence_text, str) or not evidence_text.strip()):
            raise ValueError("VISTA physical proportions unverified or inconsistent with Sonia's reference")
        report["proportion_policy"] = body["policy"]
    if acting:
        from .vista_acting import passes
        if not passes(report.get("observations") or {}):
            raise ValueError("VISTA scene expression, gesture or placement mismatch; keep art for review")
    hand=report.get("observations",{}).get("hand_review") or {}
    # A 2-D composited label cannot prove physical contact. Preserve the raw
    # model answer for audit. Never relax digits, identity or proportion checks.
    imaginary_contact=hand.get("state")=="contact" and re.search(
        r"(?:edge of (?:the )?(?:image|frame|background image)|decision.making action|image border|image panel|text overlay|graphic panel)",str(hand.get("evidence")),re.I)
    if imaginary_contact:
        report["physical_contact_verified"]=False
    requires_visible=contact or bool(re.search(r"\b(?:wave|waving|palms?|fist|thumbs|presenting)\b",gesture,re.I))
    if ((contact and imaginary_contact) or (requires_visible and hand.get("state") not in ("free","contact"))
            or not report.get("eligible") or report.get("hand_contract_passed") is not True):
        raise ValueError("VISTA thumbnail needs visual review. Preserve the finished art and retry only QC: "
                         +str(report.get("status","missing")))
    return report
