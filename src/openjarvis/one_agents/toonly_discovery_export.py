"""Operator-only read-only metadata export to Floor 13. No tokens in output."""
import json
import os
import sys
from datetime import datetime
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import urlencode

CHANNEL = "UCPs1CJKlUK0-Sl3ADhSf0jw"


def export():
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from openjarvis.one_agents import toonly_upload as api
    m = api.uploader()
    token, scopes, channel = api._auth(m)
    if channel.get("id") != CHANNEL or api.CHANNEL_ID != CHANNEL:
        raise ValueError("Wrong studio channel")

    def get(method, **params):
        return m._json("https://www.googleapis.com/youtube/v3/" + method + "?" + urlencode(params),
                       headers={"Authorization": "Bearer " + token})

    uploads = get("channels", part="contentDetails", mine="true")["items"][0]
    if uploads["id"] != CHANNEL:
        raise ValueError("Wrong uploads owner")
    playlist = uploads["contentDetails"]["relatedPlaylists"]["uploads"]
    page = get("playlistItems", part="contentDetails", playlistId=playlist, maxResults=50)
    ids = [x["contentDetails"]["videoId"] for x in page["items"]]
    if not ids:
        raise ValueError("Empty uploads response")
    rows = get("videos", part="snippet,statistics,status,contentDetails", id=",".join(ids))["items"]
    videos = {}
    for r in rows:
        n, s = r["snippet"], r["status"]
        if n["channelId"] != CHANNEL:
            raise ValueError("Unexpected video owner")
        if s["privacyStatus"] != "public":
            continue
        videos[r["id"]] = dict(title=n["title"], published=n["publishedAt"],
            views=int(r["statistics"]["viewCount"]), kids=s.get("madeForKids"),
            format="short" if "#shorts" in (n["title"]+" "+n["description"]).lower() else "video",
            region=r["contentDetails"].get("regionRestriction"))
    if not videos:
        raise ValueError("No public uploads returned")
    path=api.HERE/"artifacts/quaero/public.json"
    path.parent.mkdir(parents=True,exist_ok=True)
    payload=dict(channel=CHANNEL, videos=videos, latest_uploads=len(ids),
                 exported_at=datetime.now().astimezone().isoformat(),
                 analytics_scope=any("yt-analytics.readonly" in x for x in scopes))
    with NamedTemporaryFile("w",dir=path.parent,encoding="utf8",delete=False) as f:
        json.dump(payload,f,ensure_ascii=False,indent=2)
    os.replace(f.name,path)
    print("Public metadata exported",len(videos))


if __name__=="__main__":
    export()
