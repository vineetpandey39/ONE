"""ImagineIndia's finished reels go on to YouTube Shorts, by API and through ONE UNIVERSE (owner's order, 2026-12-25).

MUSE calls ``after_reel`` once a reel has passed its own review. The upload is always private first. It stays private
until the owner has seen the first one; ``--public`` then opens one video, and ``--always`` lets later ones open by
themselves after YouTube has finished processing them. A problem here is written down and never harms the reel.

    python -m openjarvis.one_agents.imagineindia_shorts                    what was sent and whether it is public
    python -m openjarvis.one_agents.imagineindia_shorts --public <video id>
    python -m openjarvis.one_agents.imagineindia_shorts --always on|off
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import shutil
import sys
import time
from pathlib import Path

from . import universe

UPLOADER = Path("C:/Users/pc/Documents/LAO/yatra-upload/youtube_api_upload.py")
BRAND = "imagineindia"
ASSET = "imagineIndiaYouTubeOAuthClient"
CHANNEL_ID = "UCK_XMlM5MZjQ2b1hOgJA7LQ"
VIDEOS = "https://www.googleapis.com/youtube/v3/videos?part=status"


def home() -> Path:
    return Path(os.environ.get("IMAGINEINDIA_SHORTS_HOME") or "E:/ONE-Suite/data/imagineindia-shorts")


def _read(name: str) -> dict:
    path = home() / name
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def _write(name: str, value: dict) -> None:
    home().mkdir(parents=True, exist_ok=True)
    path = home() / name; temp = path.with_name(path.name + ".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8"); temp.replace(path)


def uploader():
    spec = importlib.util.spec_from_file_location("imagineindia_uploader", UPLOADER)
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    mod.ASSET, mod.EXPECTED_CHANNEL_ID, mod.LEDGER = ASSET, CHANNEL_ID, home() / "upload-ledger.json"
    return mod


def _clean(text: object) -> str:
    return re.sub(r"[<>]", "", str(text or "")).strip()


def package(out: dict, video: Path, title: str = "") -> dict:
    """YouTube's own words, made from what the reel already carries. Nothing here is a new claim."""
    place = out.get("chosen_location") or {}
    name = _clean(place.get("name"))
    hook = " ".join(_clean(out.get("overlay_hook_text")).split()) or name or " ".join(_clean(title).split())
    if not hook:
        raise ValueError("the reel carries no hook and no place, so it has no title")
    if name and name.casefold() not in hook.casefold():
        hook = f"{hook} | {name}"
    room = 100 - len(" #Shorts")
    if len(hook) > room:
        hook = hook[:room].rsplit(" ", 1)[0].rstrip(" |,")
    body = _clean(out.get("facebook_caption") or out.get("instagram_caption"))
    # a follow line for another platform means nothing on YouTube
    body = "\n".join(line for line in body.splitlines() if not re.match(r"\s*(follow|share this)\b", line, re.I)).strip()
    if not re.search(r"\bAI[- ]", body):
        body += "\n\nThis is an AI-generated concept, not real footage."
    found = re.findall(r"#(\w+)", f"{out.get('facebook_hashtags') or ''} {out.get('instagram_hashtags') or ''}")
    words = list(dict.fromkeys(found))
    credit = ""
    if (out.get("final_video_with_audio") or {}).get("has_ambient"):
        track = out.get("ambient_track") or {}; licence = str(track.get("license_ccurl") or "")
        if not re.search(r"creativecommons\.org/(licenses/by(-sa)?/|publicdomain/)", licence):
            raise ValueError("the reel's background music has no licence that allows this use")
        credit = f"\n\nMusic: {_clean(track.get('track_name'))} by {_clean(track.get('artist_name'))}, {licence}"
    tags: list[str] = []
    for word in ([name] if name else []) + [re.sub(r"(?<=[a-z])(?=[A-Z])", " ", w) for w in words]:
        if sum(len(t) + 3 for t in tags) + len(word) < 450 and word.casefold() not in {t.casefold() for t in tags}:
            tags.append(word)
    hashtags = " ".join("#" + w for w in words[:3])
    return {"brand": "imagineindia", "master": str(video), "recommended_title": hook, "title_hashtags": ["#Shorts"],
            "description": (body + credit + ("\n\n" + hashtags if hashtags else "")).strip(), "tags": tags,
            "upload": {"privacyStatus": "private", "categoryId": "19", "defaultLanguage": "en", "defaultAudioLanguage": "hi",
                       "selfDeclaredMadeForKids": False, "containsSyntheticMedia": True}}


def make_public(video_id: str, mod=None) -> dict:
    mod = mod or uploader()
    access, _ = mod.refresh_access(mod.load_credentials()); mod.verify_channel(access)
    now = mod._own_video(access, video_id)["status"]
    if now.get("privacyStatus") != "public":
        keep = {k: now[k] for k in ("embeddable", "license", "publicStatsViewable") if k in now}
        mod._json(VIDEOS, data={"id": video_id, "status": {**keep, "privacyStatus": "public", "selfDeclaredMadeForKids": False, "containsSyntheticMedia": True}},
                  headers={"Authorization": f"Bearer {access}"}, method="PUT")
        if mod._own_video(access, video_id)["status"].get("privacyStatus") != "public":
            raise RuntimeError("YouTube did not confirm that the Short is public")
    return {"video_id": video_id, "state": "public", "permalink": f"https://youtube.com/shorts/{video_id}"}


def after_reel(job_id: str, out: dict, title: str = "", *, execute: bool = True) -> dict:
    """One finished reel, once. Returns what happened and never raises."""
    sent = _read("sent.json"); old = sent.get(job_id) or {}
    always = bool(_read("settings.json").get("always"))
    if old.get("video_id") and not old.get("unverified") and (old.get("state") == "public" or not (always and old.get("opens"))):
        return old
    row = {"title": title, "at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
    try:
        universe.require(BRAND, "youtube")
        source = Path(str((out.get("final_video_with_audio") or {}).get("path") or ""))
        if not source.is_file():
            raise ValueError("the finished reel file is not there")
        # the production line writes every reel to the same path, so this one needs its own copy
        home().mkdir(parents=True, exist_ok=True)
        video = home() / f"{job_id}.mp4"
        if not video.is_file():
            shutil.copy2(source, video)
        universe.form(BRAND, "youtube", video)
        pkg = home() / f"{job_id}.json"
        pkg.write_text(json.dumps(package(out, video, title), ensure_ascii=False, indent=2), encoding="utf-8")
        mod = uploader()
        done = mod.ledger_load().get(mod.file_sha256(video)) or {} if old.get("unverified") else {}
        try:  # an upload whose own steps are all finished only still has to be opened
            report = {"video_id": done["video_id"]} if done.get("video_id") and done.get("delivery_verified_at") else mod.run(pkg, video=video, thumbnail=None, synthetic="yes", execute=execute)
        except Exception:
            # the upload may have landed before the later step failed: the ledger knows
            saved = mod.ledger_load().get(mod.file_sha256(video)) or {}
            if not saved.get("video_id"):
                raise
            if not execute:
                raise
            _write("sent.json", {**_read("sent.json"), job_id: {**row, "video_id": saved["video_id"], "state": "private", "unverified": True}})
            row.update(video_id=saved["video_id"], state="private", unverified=True)  # the next call goes on from here
            raise
        if not execute:
            return {**row, "state": "checked", "channel": report["channel"], "youtube_title": report["title"]}
        row.update(video_id=report["video_id"], state="private", permalink=f"https://youtube.com/shorts/{report['video_id']}", **({"opens": True} if always else {}))
        _write("sent.json", {**_read("sent.json"), job_id: row})
        if always:
            row.update(make_public(row["video_id"], mod))
    except universe.SwitchedOff as exc:
        row.update(state="switched_off", why=str(exc))
    except Exception as exc:  # noqa: BLE001 - the reel itself is already finished
        if BRAND == "aibyvineet":
            from .lao_shorts import quota_error
            if quota_error(exc):
                row.update(quota_exceeded=True)
        row.update(state=row.get("state") or "failed", **({"unverified": True} if row.get("opens") else {}), why=f"{type(exc).__name__}: {str(exc)[:300]}")
    if execute:
        _write("sent.json", {**_read("sent.json"), job_id: row})
    return row


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(); ap.add_argument("--public"); ap.add_argument("--always", choices=["on", "off"])
    a = ap.parse_args()
    if a.always:
        _write("settings.json", {"always": a.always == "on"})
    if a.public:
        sent = _read("sent.json")
        job = next((k for k, v in sent.items() if v.get("video_id") == a.public), None)
        if not job:
            raise SystemExit("This is not a Short that ONE sent.")
        sent[job].update(make_public(a.public)); _write("sent.json", sent)
    print(json.dumps({"always_public": bool(_read("settings.json").get("always")), "sent": _read("sent.json")}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
