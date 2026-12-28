"""Sonia-only translated captions. Never generate paid audio or change video visibility."""
from __future__ import annotations
import hashlib
import json
import os
from pathlib import Path
import re
import time
from datetime import datetime, timedelta
from urllib.request import Request, urlopen
from urllib.parse import quote, urlencode
from urllib.error import HTTPError
from zoneinfo import ZoneInfo

from .youtube_channels import SONIA
from . import youtube_quota

CHANNEL = "UCyqSprXlCEpBXMQRdkstLqA"
DEFAULT = ("en", "bn", "ta", "te", "mr", "gu", "pa", "ur", "es", "pt-BR", "id", "th", "vi", "ar")
COST_LIMIT = 3600  # project-shared quota, reserve room for other ONE operations
CLOCK = re.compile(r"^(\d{2,}):([0-5]\d):([0-5]\d),(\d{3})$")


def home():
    return Path(os.environ.get("OPENJARVIS_HOME", "E:/ONE-Suite/data")) / "sonia-captions"


def write(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf8")
    temp.replace(path)


def load(path):
    return json.loads(path.read_text(encoding="utf8"))


def base(tag):
    return tag.split("-")[0].lower()


def targets(source):
    codes = {}
    for code in (*DEFAULT, *SONIA.locales):
        if base(code) != base(source):
            codes.setdefault(base(code), code)
    return list(codes.values())


def queue_vista(package, report, srt):
    """Register only a verified private Short. Never repeat upload on queue I/O failure."""
    from .outbox import _only_one
    try:
        with _only_one(home() / "registration.lock", wait=10) as held:
            if not held:
                return {"status": "registration_failed", "error": "queue_busy"}
            return register(package, report, "hi", srt, vista=True)
    except (ValueError, OSError, KeyError, TypeError) as exc:
        return {"status":"registration_failed","error":type(exc).__name__}


def register(package, report, source, srt, *, vista=False):
    vid = report.get("video_id", "")
    proof = report.get("delivery_verification") or {}
    if (not re.fullmatch(r"[\w-]{11}", vid, re.ASCII) or proof.get("video_id") != vid
            or proof.get("verified") is not True or proof.get("channel_id") != CHANNEL
            or proof.get("processing_status") != "succeeded" or proof.get("privacy_status") != "private"
            ):
        return {"status": "no_verified_sonia_delivery"}
    meta = load(Path(package))
    if vista:
        if (meta.get("brand") not in (None, "sonia_travel_vlogs")
                or meta.get("content_format") != "youtube_short"
                or meta.get("language") != source or source != "hi"
                or Path(meta.get("caption") or "").resolve() != Path(srt).resolve()):
            return {"status": "no_verified_sonia_delivery"}
    elif meta.get("brand") != "sonia_travel_vlogs":
        return {"status": "no_verified_sonia_delivery"}
    folder = home() / vid
    path = folder / "state.json"
    if not path.exists():
        folder.mkdir(parents=True, exist_ok=True)
        body = Path(srt).read_bytes()
        parse(body.decode("utf-8-sig"))
        (folder / "source.srt").write_bytes(body)
        write(path, dict(video=vid, source=source, source_hash=hashlib.sha256(body).hexdigest(),
                         created=time.time(), next=0, pending=targets(source), tracks={}, errors={},
                         audio="YouTube manages native automatic dubbing separately"))
    return {"status": "registered", "receipt": str(path), "pending": load(path)["pending"]}


def due():
    result = []
    for p in home().glob("*/state.json"):
        try:
            s = load(p)
            if s["pending"] and s["next"] <= time.time() and s["video"] == p.parent.name:
                result.append((s["next"], s["created"], s["video"]))
        except (ValueError, OSError, KeyError, TypeError):
            continue
    return [v for _, _, v in sorted(result)]


def milliseconds(t):
    m = CLOCK.fullmatch(t)
    if not m:
        raise ValueError("invalid SRT time")
    h, minute, sec, ms = map(int, m.groups())
    return ((h*60 + minute)*60 + sec)*1000 + ms


def parse(text, *, allow_empty=False):
    cues = []
    last = 0
    for i, block in enumerate(re.split(r"\n\s*\n", text.replace("\r","").strip()), 1):
        number, timing, *lines = block.split("\n", 2)
        body = lines[0] if lines else ""
        a, b = map(milliseconds, timing.split(" --> "))
        if int(number) != i or b <= a or a < last or "-->" in body or (not allow_empty and not body.strip()) or "\ufffd" in body:
            raise ValueError("invalid SRT cue")
        last = b
        cues.append((timing, body.strip()))
    return cues


def normalize(original, translated):
    """YouTube may move words across cue boundaries, leaving empty timestamp rows."""
    src = parse(original)
    dst = parse(translated, allow_empty=True)
    if [x[0] for x in dst] != [x[0] for x in src]:
        raise ValueError("caption timing or count changed")
    if src == dst or not any(line for _,line in dst):
        raise ValueError("unchanged or empty translation")
    groups = []
    for timing, line in dst:
        start,end = timing.split(" --> ")
        if not line:
            if groups:
                groups[-1][1] = end
            continue
        if not groups:
            start = src[0][0].split(" --> ")[0]
        groups.append([start,end,line])
    # Long spans of blank text can indicate a broken translation, not reflow.
    for i,(a,b,line) in enumerate(groups):
        if milliseconds(b)-milliseconds(a)>10000:
            raise ValueError("translated cue too long")
    out = "\n\n".join(f"{i}\n{a} --> {b}\n{line}" for i,(a,b,line) in enumerate(groups,1))+"\n"
    parse(out)
    return out


def validate(original, translated):
    src, dst = parse(original), parse(translated)
    starts = {a.split(" --> ")[0] for a,_ in src}
    ends = {a.split(" --> ")[1] for a,_ in src}
    if (dst==src or dst[0][0].split(" --> ")[0]!=src[0][0].split(" --> ")[0]
            or dst[-1][0].split(" --> ")[1]!=src[-1][0].split(" --> ")[1]):
        raise ValueError("source or incomplete translation")
    for stamp,_ in dst:
        a,b=stamp.split(" --> ")
        if a not in starts or b not in ends:
            raise ValueError("cue outside source boundaries")
    return len(dst)


def download(access, track, lang):
    url = "https://www.googleapis.com/youtube/v3/captions/" + quote(track, safe="")
    url += "?" + urlencode({"tfmt":"srt","tlang":lang})
    request = Request(url,headers={"Authorization":"Bearer "+access})
    with youtube_quota.observe(urlopen,request,"",CHANNEL,timeout=40) as r:
        return r.read().decode("utf-8-sig")


def charge(cost):
    day = datetime.now(ZoneInfo("America/Los_Angeles")).date().isoformat()
    path = home() / ("quota-"+day+".json")
    used = load(path)["units"] if path.exists() else 0
    if used+cost > COST_LIMIT:
        raise OverflowError("daily caption budget")
    write(path, {"units":used+cost})


def process(u, vid, limit=4):
    from .outbox import _only_one
    with _only_one(home() / "translation.lock") as held:
        if not held or vid not in due():
            return {"status":"deferred"}
        path = home()/vid/"state.json"
        s = load(path)
        s["next"] = time.time()+1500
        def checkpoint():
            write(path,s)
        checkpoint()
        try:
            body = (path.parent/"source.srt").read_bytes()
            if hashlib.sha256(body).hexdigest()!=s["source_hash"]:
                raise ValueError("source changed")
            if youtube_quota.paused(CHANNEL):
                raise OverflowError("project daily quota")
            charge(2)
            access,_ = u.refresh_access(u.load_credentials())
            if u.verify_channel(access)["id"]!=CHANNEL or u._own_video(access,vid)["snippet"]["channelId"]!=CHANNEL:
                raise ValueError("wrong channel")
            charge(50)
            rows = u.caption_tracks(access,vid)
            active = {base(t["snippet"]["language"]):t for t in rows if t["snippet"].get("trackKind")=="standard"}
            src = active.get(base(s["source"]))
            if not src or src["snippet"].get("status")!="serving" or src["snippet"].get("isDraft", True):
                raise ValueError("source track pending")
            if s.setdefault("source_id",src["id"])!=src["id"]:
                raise ValueError("remote source changed")
            for lang in list(s["pending"]):
                row = active.get(base(lang))
                if row:
                    data = row["snippet"]
                    if data.get("status")=="serving" and data.get("isDraft") is False:
                        s["tracks"][lang]={"id":row["id"],"status":"serving"}
                        s["pending"].remove(lang)
                        s["errors"].pop(lang,None)
                    else:
                        s["errors"][lang]="existing draft, processing or failed; protected"
                elif s["tracks"].get(lang,{}).get("status") in ("submitted","sending"):
                    s["errors"][lang]="waiting for readback; no duplicate"
            checkpoint()
            todo=[k for k in s["pending"] if base(k) not in active and k not in s["tracks"]]
            for lang in todo[:limit]:
                file = path.parent/(lang+".srt")
                try:
                    if not file.exists():
                        charge(200)
                        text = normalize(body.decode("utf-8-sig"), download(access,src["id"],lang))
                        validate(body.decode("utf-8-sig"),text)
                        tmp = file.with_suffix(".part")
                        tmp.write_text(text,encoding="utf8")
                        tmp.replace(file)
                    cues=validate(body.decode("utf-8-sig"),file.read_text(encoding="utf8"))
                    charge(400)
                    s["tracks"][lang]={"status":"sending"}
                    checkpoint()
                    result=u.set_caption(access,vid,file,language=lang,name="Auto-translated")
                    s["tracks"][lang]={"status":"submitted","id":result["id"],"cues":cues}
                    s["errors"].pop(lang,None)
                except HTTPError as exc:
                    if 400<=exc.code<500 and exc.code!=409:
                        s["tracks"].pop(lang,None)
                    s["errors"][lang]=f"HTTP {exc.code}"
                    if exc.code in (401,403,429):
                        raise
                except (ValueError, OSError) as exc:
                    s["errors"][lang]=type(exc).__name__
                finally:
                    s["pending"].remove(lang)
                    s["pending"].append(lang)
                    checkpoint()
            s.pop("error",None)
            if not todo and s["pending"]:
                s["next"]=time.time()+6*3600
        except Exception as exc:
            s["error"]=type(exc).__name__
            if isinstance(exc, OverflowError) or youtube_quota.reason(exc) in youtube_quota.DAILY:
                now=datetime.now(ZoneInfo("America/Los_Angeles"))
                s["next"]=(now+timedelta(days=1)).replace(hour=0,minute=10,second=0).timestamp()
        checkpoint()
        return s


def sweep(u, ids):
    try:
        allowed = set(ids)
        return [process(u,v) for v in [v for v in due() if v in allowed][:2]]
    except Exception as exc:
        return [{"error":type(exc).__name__}]
