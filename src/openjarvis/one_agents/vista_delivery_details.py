"""Verified YouTube delivery details and performance checkpoints for Sonia Shorts."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

from openjarvis.one_agents import youtube_studio_thumbnail as studio
from openjarvis.one_agents.youtube_channels import SONIA

API = "https://www.googleapis.com/youtube/v3/"
ANALYTICS_SCOPE = "https://www.googleapis.com/auth/yt-analytics.readonly"
THEMES = {
    "entry": r"visa|entry|immigration|permit|eta|evisa|schengen",
    "flight": r"flight|airline|airways|airport|route",
    "planning": r"budget|cost|itinerary|nights?|hotels?|stay|trip",
    "sightseeing": r"places|things to do|sightseeing|attractions",
}
RELATED = re.compile(r"^Related video\b", re.I)


def _request(uploader, headers, resource, *, body=None, **params):
    return uploader._json(API + resource + "?" + urlencode(params), headers=headers, data=body, timeout=15)


def verify_captions(uploader, access, video_id, row):
    tracks = [track for track in uploader.caption_tracks(access, video_id)
              if track.get("snippet", {}).get("language") == "hi"
              and track["snippet"].get("trackKind") == "standard"
              and track["snippet"].get("status") == "serving"
              and track["snippet"].get("isDraft") is False]
    audio = row.get("snippet", {}).get("defaultAudioLanguage")
    return {"status": "verified" if tracks and audio == "hi" else "pending",
            "audio_language": audio, "manual_hindi_caption_ids": [track["id"] for track in tracks]}


def ensure_playlist(uploader, headers, video_id):
    playlist_id = SONIA.playlist_id
    playlists = _request(uploader, headers, "playlists", part="snippet", id=playlist_id).get("items", [])
    if not any(p.get("id") == playlist_id and p.get("snippet", {}).get("channelId") == studio.CHANNEL_ID
               for p in playlists):
        raise ValueError("Configured Travel Vlogs playlist ownership could not be verified")

    def membership():
        rows = _request(uploader, headers, "playlistItems", part="snippet", playlistId=playlist_id,
                        videoId=video_id).get("items", [])
        return next((row["id"] for row in rows if row["snippet"].get("playlistId") == playlist_id
                     and row["snippet"].get("resourceId", {}).get("videoId") == video_id), None)

    if not membership():
        _request(uploader, headers, "playlistItems", part="snippet", body={"snippet": {
            "playlistId": playlist_id, "resourceId": {"kind": "youtube#video", "videoId": video_id},
        }})
    member = membership()
    if not member:
        raise RuntimeError("Travel Vlogs playlist membership did not verify")
    return {"status": "verified", "playlist_id": playlist_id, "playlist_item_id": member}


def related_candidate(rows, video_id, title, country):
    if not country:
        return None

    def themes(value):
        return {name for name, words in THEMES.items() if re.search(rf"\b(?:{words})\b", value, re.I)}

    has_country = re.compile(rf"(?<!\w){re.escape(country)}(?!\w)", re.I).search
    source_themes = themes(title)
    if not has_country(title) or not source_themes:
        return None
    ranked = []
    for row in rows:
        snippet = row.get("snippet", {})
        target_title = snippet.get("title", "")
        candidate_id = row.get("id", "")
        if (candidate_id == video_id or not studio.VIDEO_ID.fullmatch(candidate_id)
                or snippet.get("channelId") != studio.CHANNEL_ID
                or row.get("status", {}).get("privacyStatus") not in {"public", "unlisted"}
                or not has_country(target_title)):
            continue
        if re.search(r"\b(?:vs\.?|versus)\b", target_title, re.I):
            continue
        common = source_themes & themes(target_title)
        if not common:
            continue
        seconds = row.get("contentDetails", {}).get("duration", "")
        duration = re.fullmatch(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", seconds)
        long_form = bool(duration and sum(int(value or 0) * factor
                         for value, factor in zip(duration.groups(), (3600, 60, 1))) > 180)
        if "entry" in source_themes and "entry" not in common:
            continue
        tdac_match = bool(re.search(r"\bTDAC\b", title, re.I)
                          and re.search(r"\bTDAC\b", target_title, re.I))
        ranked.append(((tdac_match, len(common), long_form), {"video_id": candidate_id, "title": target_title}))
    ranked.sort(key=lambda candidate: candidate[0], reverse=True)
    if not ranked or (len(ranked) > 1 and ranked[0][0] == ranked[1][0]):
        return None
    return ranked[0][1]


def _related_editor(page, candidate):
    from playwright.sync_api import expect

    control = page.get_by_role("button", name=RELATED).last
    control.wait_for(state="visible")
    if not re.search(r"\bNone$", control.get_attribute("aria-label") or control.inner_text()):
        return {"status": "existing_preserved"}
    control.click()
    picker = page.get_by_role("dialog", name="Choose specific video", exact=True)
    picker.get_by_role("textbox", name="Search your videos").fill(candidate["title"])
    option = picker.get_by_role("option", name=candidate["title"] + ", Not selected", exact=True)
    option.press("Enter")
    picker.wait_for(state="hidden")
    selected = page.get_by_role("button", name=re.compile(r"^Related video.*" + re.escape(candidate["title"]) + r"$", re.S)).last
    selected.wait_for(state="visible")
    save = page.get_by_role("button", name="Save", exact=True)
    save.click()
    expect(save).to_be_disabled()
    page.reload(wait_until="domcontentloaded")
    selected.wait_for(state="visible")
    return {"status": "verified", **candidate}


def _set_related(video_id, candidate):
    from playwright.sync_api import sync_playwright

    launcher = studio._sonia_chrome()
    state = launcher.ensure()
    if str(state).startswith("failed"):
        raise RuntimeError("Sonia Studio Chrome is unavailable")
    with sync_playwright() as playwright:
        browser = playwright.chromium.connect_over_cdp(f"http://127.0.0.1:{launcher.PORT}", timeout=20_000)
        page = browser.contexts[0].new_page()
        page.set_default_timeout(15_000)
        try:
            page.goto(f"https://studio.youtube.com/video/{video_id}/edit", wait_until="domcontentloaded")
            studio._wait_for_sonia_channel(page)
            return _related_editor(page, candidate)
        finally:
            page.close()


def _attach_related(uploader, headers, video_id, title, country):
    if not country:
        return {"status": "skipped", "reason": "no_single_destination"}
    channels = _request(uploader, headers, "channels", part="contentDetails", id=studio.CHANNEL_ID).get("items", [])
    uploads = channels[0]["contentDetails"]["relatedPlaylists"]["uploads"]
    candidates, pagination = [], {}
    for _ in range(2):
        page = _request(uploader, headers, "playlistItems", part="contentDetails", playlistId=uploads,
                        maxResults=50, **pagination)
        ids = [item["contentDetails"]["videoId"] for item in page.get("items", [])]
        if ids:
            candidates.extend(_request(uploader, headers, "videos", part="snippet,status,contentDetails",
                                       id=",".join(ids)).get("items", []))
        if not page.get("nextPageToken"):
            break
        pagination = {"pageToken": page["nextPageToken"]}
    target = related_candidate(candidates, video_id, title, country)
    if not target:
        return {"status": "skipped", "reason": "no_unique_same_country_and_topic_match"}
    return _set_related(video_id, target)


def _record(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temp, path)


def apply(uploader, package, video_id, country):
    """Run independently from upload and preserve ancillary failures in the delivery receipt."""
    results = {"video_id": video_id}
    path = package.with_name("vista-delivery-details-receipt.json")
    try:
        if not studio.VIDEO_ID.fullmatch(video_id):
            raise ValueError("Invalid VISTA video ID")
        access, _ = uploader.refresh_access(uploader.load_credentials())
        headers = {"Authorization": f"Bearer {access}"}
        videos = _request(uploader, headers, "videos", part="snippet,status", id=video_id).get("items", [])
        row = videos[0]
        if (row.get("id") != video_id or row["snippet"].get("channelId") != studio.CHANNEL_ID
                or row["status"].get("privacyStatus") != "private"):
            raise ValueError("Expected the verified private Sonia Short")
        actions = {
            "captions_and_language": lambda: verify_captions(uploader, access, video_id, row),
            "playlist": lambda: ensure_playlist(uploader, headers, video_id),
            "related_video": lambda: _attach_related(uploader, headers, video_id, row["snippet"]["title"], country),
        }
        for key, action in actions.items():
            try:
                results[key] = action()
            except Exception as exc:
                results[key] = {"status": "pending", "error": type(exc).__name__}
    except Exception as exc:
        results["status"] = "pending"
        results["error"] = type(exc).__name__
    _record(path, results)
    return {**results, "receipt": str(path)}


def _analytics(uploader, headers, scopes, video_id, published, now):
    if ANALYTICS_SCOPE not in scopes:
        return {"status": "oauth_scope_missing"}
    pacific = ZoneInfo("America/Los_Angeles")
    start = published.astimezone(pacific).date()
    end = now.astimezone(pacific).date() - timedelta(days=1)
    if end < start:
        return {"status": "pending_daily_data"}
    metrics = "engagedViews,averageViewDuration,averageViewPercentage,shares,subscribersGained"
    query = urlencode({"ids": "channel==MINE", "startDate": start, "endDate": end, "metrics": metrics,
                       "filters": f"video=={video_id}"})
    reply = uploader._json("https://youtubeanalytics.googleapis.com/v2/reports?" + query,
                           headers=headers, timeout=15)
    return {"status": "available" if reply.get("rows") else "pending_daily_data",
            "requested_start_date": str(start), "requested_end_date": str(end),
            "metrics": dict(zip((c["name"] for c in reply.get("columnHeaders", [])),
                                next(iter(reply.get("rows", [])), [])))}


def checkpoint(uploader, runs, output, *, now=None):
    """Sample published, receipted VISTA Shorts at the existing scheduled VISTA checks."""
    now = now or datetime.now(timezone.utc)
    ids = set()
    for path in sorted(runs.glob("*/seo/private-upload-receipt.json"), reverse=True)[:30]:
        try:
            video_id = json.loads(path.read_text(encoding="utf-8"))["report"]["video_id"]
            if studio.VIDEO_ID.fullmatch(video_id):
                ids.add(video_id)
        except (OSError, ValueError, KeyError, TypeError):
            continue
    if not ids:
        return {"status": "no_vista_receipts", "saved": []}
    access, scopes = uploader.refresh_access(uploader.load_credentials())
    headers = {"Authorization": f"Bearer {access}"}
    rows = _request(uploader, headers, "videos", part="snippet,status,statistics",
                    id=",".join(sorted(ids))).get("items", [])
    saved = []
    for row in rows:
        video_id = row.get("id")
        snippet = row.get("snippet", {})
        if (video_id not in ids or snippet.get("channelId") != studio.CHANNEL_ID
                or row.get("status", {}).get("privacyStatus") != "public" or not snippet.get("publishedAt")):
            continue
        published = datetime.fromisoformat(snippet["publishedAt"])
        age = (now - published).total_seconds() / 3600
        window = next((target for target in (24, 72) if target <= age < target + 16), None)
        if window is None:
            continue
        path = output / f"{video_id}-{window}h.json"
        if path.exists():
            continue
        try:
            analytics = _analytics(uploader, headers, scopes, video_id, published, now)
        except Exception as exc:
            analytics = {"status": "pending", "error": type(exc).__name__}
        _record(path, {"video_id": video_id, "title": snippet.get("title"), "published_at": published.isoformat(),
                       "observed_at": now.isoformat(), "age_hours": round(age, 2), "target_hours": window,
                       "public_counts": row.get("statistics", {}), "analytics": analytics})
        saved.append(str(path))
    return {"status": "checked", "analytics_access": ANALYTICS_SCOPE in scopes, "saved": saved}
