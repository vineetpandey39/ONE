"""Long videos go to Facebook as a post, after they are public on YouTube (owner's rule, 2026-12-25).

The YouTube uploader notes each long video in data/one-universe/long-videos.json, and ONE UNIVERSE's gate marks it due
when it goes public. ``python -m openjarvis.one_agents.facebook_long`` posts what is due, through that same gate.
Without ``--post`` it only lists what waits and why. Nothing is sent twice: once Facebook may have published, this
only reads. A video waits while Facebook is not ticked, the Page is not connected, or the owner has not confirmed
that the profile's long videos use only its own music (YouTube's library music may not be used on Facebook).
"""
from __future__ import annotations

import re
import sys
import time
from datetime import datetime
from pathlib import Path

from openjarvis.core import social_accounts

from . import universe

GRAPH, VIDEO = "https://graph.facebook.com/v27.0", "https://graph-video.facebook.com/v27.0"
SLUG = {"shloka_by_shloka": "shloka-by-shloka"}
TRIES = 3
NOT_HERE = re.compile(r"subscribe|सब्सक्राइब|^\s*\(?\d{1,2}:\d{2}", re.I)


class Lost(RuntimeError):
    """Facebook may or may not have published. Never send again; only read."""


def http():
    import requests
    import truststore
    truststore.inject_into_ssl()
    return requests


def answer(response) -> dict:
    if response.status_code >= 400:  # Meta's own text can carry an address with a token, so only the number is kept
        raise RuntimeError(f"Facebook answered with error {response.status_code}")
    return response.json()


def words(entry: dict) -> str:
    """The agent's own YouTube text without the lines that only make sense on YouTube."""
    text = "\n".join(line for line in entry["text"].splitlines() if not NOT_HERE.search(line)).strip()
    return re.sub(r"\n{3,}", "\n\n", text) + ("\n\nMade with the help of AI." if entry.get("ai") else "")


def public_on_youtube(video_id: str) -> bool:
    return http().get("https://www.youtube.com/oembed", params={"url": f"https://www.youtube.com/watch?v={video_id}", "format": "json"}, timeout=30).status_code == 200


def waiting_for(entry: dict, now: float) -> str | None:
    """Why it cannot go yet, in the owner's words. Local checks only."""
    profile = entry["profile"]
    if entry["state"] != "due":
        return "Not public on YouTube yet."
    if entry.get("at") and datetime.fromisoformat(entry["at"].replace("Z", "+00:00")).timestamp() > now:
        return "Waiting for its YouTube release time."
    choice = universe.connections()[profile]["facebook"]
    if not choice["on"]:
        return "Facebook is not ticked for this profile."
    if not choice.get("music"):
        return "Confirm first that long videos use only your own music."
    if social_accounts.get_account(SLUG.get(profile, profile), "facebook") is None:
        return "The Facebook Page is not connected."
    path = Path(entry["path"])
    if not path.is_file() or path.stat().st_size != entry["size"]:
        return "The video file was moved or changed."
    return None


def send(account, entry: dict, text: str, step, sent, keep) -> str:
    """Meta's chunked Page upload. Returns the video's id; raises Lost once publishing may have happened."""
    web, url, head = http(), f"{VIDEO}/{account.account_id}/videos", {"Authorization": "Bearer " + account.token}
    size = entry["size"]
    got = answer(web.post(url, headers=head, data={"upload_phase": "start", "file_size": size}, timeout=60))
    video, session, start, end = str(got["video_id"]), got["upload_session_id"], int(got["start_offset"]), int(got["end_offset"])
    keep(facebook_id=video)
    step("uploading")
    with Path(entry["path"]).open("rb") as f:
        while start < end:
            f.seek(start)
            got = answer(web.post(url, headers=head, data={"upload_phase": "transfer", "upload_session_id": session, "start_offset": start},
                                  files={"video_file_chunk": ("video.mp4", f.read(end - start), "video/mp4")}, timeout=600))
            if int(got["start_offset"]) <= start:
                raise RuntimeError("Facebook did not accept the next part")
            start, end = int(got["start_offset"]), int(got["end_offset"])
            sent(start, size)
    if start != size:
        raise RuntimeError("Facebook did not receive the whole file")
    keep(finishing=True)  # written down before the one request that publishes
    try:
        done = web.post(url, headers=head, data={"upload_phase": "finish", "upload_session_id": session, "title": entry["title"][:255], "description": text}, timeout=120)
        if not answer(done).get("success"):
            raise RuntimeError("no confirmation")
    except Exception as exc:  # noqa: BLE001
        raise Lost("Facebook did not confirm the post") from exc
    return video


def read_back(account, video: str) -> str | None:
    got = answer(http().get(f"{GRAPH}/{video}", headers={"Authorization": "Bearer " + account.token}, params={"fields": "published,permalink_url,status"}, timeout=30))
    if got.get("published") is not True or (got.get("status") or {}).get("video_status") != "ready" or not got.get("permalink_url"):
        return None
    link = got["permalink_url"]
    return link if link.startswith("http") else "https://www.facebook.com" + link


def post(video_id: str, wait: float = 900, pause: float = 20) -> dict:
    entry = universe.claim_long(video_id)
    if entry is None:
        return {"video_id": video_id, "state": "busy"}
    profile = entry["profile"]
    keep = lambda **more: universe.keep_long(video_id, **more)  # noqa: E731
    finishing = False
    try:
        if not public_on_youtube(video_id):
            return keep(state="due", why="YouTube does not show it as public yet.")
        with universe.flight(profile, "facebook", entry["title"], "Long video") as trip:
            account = social_accounts.resolve_for_post(SLUG.get(profile, profile), "facebook")  # checks the Page's name live
            text = trip.seo(words(entry), entry["title"])
            video = send(account, entry, text, trip.step, trip.step.sent, keep)
            finishing = True
            trip.step("publishing")
            until = time.monotonic() + wait
            while not (link := read_back(account, video)):
                if time.monotonic() > until:
                    raise Lost("Facebook is still working on it")
                time.sleep(pause)
            trip.landed(permalink=link)
        return keep(state="posted", permalink=link, why="")
    except Exception as exc:  # noqa: BLE001
        if finishing or isinstance(exc, Lost):
            return keep(state="unknown", why="Facebook has not confirmed it. It will not be sent again, only checked.")
        tries = entry.get("tries", 0) + 1
        return keep(state="due" if tries < TRIES else "failed", tries=tries, why=universe.clean(exc))


def recheck(entry: dict) -> dict:
    """An unconfirmed post: ask Facebook, never send."""
    try:
        account = social_accounts.resolve_for_post(SLUG.get(entry["profile"], entry["profile"]), "facebook")
        link = read_back(account, entry["facebook_id"])
    except Exception:  # noqa: BLE001
        return entry
    return universe.keep_long(entry["video_id"], state="posted", permalink=link, why="") if link else entry


def run(send_now: bool = False) -> list[dict]:
    out = []
    for entry in universe.long_videos():
        if entry["state"] in ("posted", "failed", "sending"):
            out.append(entry); continue
        if entry["state"] == "unknown":
            out.append(recheck(entry) if send_now and entry.get("facebook_id") else entry); continue
        why = waiting_for(entry, time.time())
        if why:
            out.append({**entry, "why": why})
        else:
            out.append(post(entry["video_id"]) if send_now else {**entry, "why": "Ready to post."})
    return out


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    for row in run("--post" in sys.argv[1:]):
        print(row["video_id"], row.get("profile", ""), row["state"], row.get("why", ""), row.get("permalink") or "")
