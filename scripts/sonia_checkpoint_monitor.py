"""Read-only pilot performance checkpoints, independent of production completion.

Public counters are observed near the due instant. Analytics uses Pacific calendar
dates (not an exact rolling-hour window), and missing/delayed metrics stay missing.
"""
from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

ANALYTICS_SCOPE = "https://www.googleapis.com/auth/yt-analytics.readonly"
CHECKPOINTS = {"48h": 48, "7d": 168}


def collect_analytics(youtube, access, scopes, video_id, published, due, reach=None):
    if ANALYTICS_SCOPE not in scopes:
        return {"status": "authorization_required", "required_scope": ANALYTICS_SCOPE}
    zone = ZoneInfo("America/Los_Angeles")
    dates = {"startDate": published.astimezone(zone).date().isoformat(),
             "endDate": due.astimezone(zone).date().isoformat()}
    result = {"status": "pending", "window": dates,
              "window_basis": "Pacific calendar days through checkpoint date; not exact rolling hours"}
    groups = {"retention": "views,averageViewDuration,averageViewPercentage"}
    for name, metrics in groups.items():
        query = urlencode({"ids": "channel==MINE", **dates, "filters": "video==" + video_id,
                           "metrics": metrics})
        try:
            response = youtube._json("https://youtubeanalytics.googleapis.com/v2/reports?" + query,
                                     headers={"Authorization": "Bearer " + access}, timeout=25)
            rows = response.get("rows", [])
            result[name] = ({"status": "available", "metrics": dict(zip(
                [c["name"] for c in response["columnHeaders"]], rows[0]))}
                if rows else {"status": "data_pending"})
        except Exception as exc:
            # No tokens, request headers or arbitrary provider bodies in receipts.
            code = getattr(exc, "code", None)
            result[name] = {"status": "authorization_required" if code in (401, 403)
                            else "unsupported_query" if code == 400 else "retryable_error",
                            "http_status": code, "error_type": type(exc).__name__}
    try:
        result['reach'] = reach(video_id, dates['startDate'], dates['endDate']) if reach else {'status': 'reporting_setup_pending'}
    except Exception as exc:
        from sonia_reach_reporting import error_status
        result['reach'] = error_status(exc)
    result["status"] = "available" if all(result[k]["status"] == "available" for k in ('retention', 'reach')) else "incomplete"
    return result


def update_video(store, video, now, analytics):
    if video["status"]["privacyStatus"] != "public":
        return
    published = datetime.fromisoformat(video["snippet"]["publishedAt"].replace("Z", "+00:00"))
    entry = store.setdefault(video["id"], {})
    for label, hours in CHECKPOINTS.items():
        due = published + timedelta(hours=hours)
        sample = entry.setdefault(label, {"due_at": due.isoformat(), "status": "scheduled"})
        if now < due:
            continue
        if "views" not in sample:
            lateness = (now - due).total_seconds()
            sample.update(views=int(video["statistics"]["viewCount"]), captured_at=now.isoformat(),
                          age_hours=round((now-published).total_seconds()/3600, 3),
                          late_by_seconds=round(lateness),
                          status="captured" if lateness <= 900 else "captured_late",
                          source="youtube_data_api")
        previous = sample.get("analytics", {})
        last = sample.get("analytics_checked_at")
        # Query completed calendar days again after provider processing delay.
        settled = now >= due + timedelta(days=3)
        if previous.get("status") == "available" and sample.get("analytics_settled"):
            continue
        if previous.get("reach", {}).get("status") == "data_pending" and not sample.get("reach_date_v2"):
            last = None
        if last and now - datetime.fromisoformat(last) < timedelta(hours=6):
            continue
        sample["analytics"] = analytics(video["id"], published, due)
        sample["reach_date_v2"] = True
        sample["analytics_checked_at"] = now.isoformat()
        sample["analytics_settled"] = settled and sample["analytics"].get("status") == "available"


def delivery_ids(report, state, ledger, now):
    # A gate delivery can be public days after upload. Keep tracking open
    # checkpoints even when the research pilot has stopped selecting topics.
    ids = {vid for run in (report or {}).get("runs", []) for vid in run["deliveries"]}
    for item in ledger.values():
        if not isinstance(item, dict) or not item.get("video_id"):
            continue
        try:
            uploaded = datetime.fromisoformat(item.get("uploaded_at", ""))
            if timedelta(0) <= now - uploaded <= timedelta(days=30):
                ids.add(item["video_id"])
        except (ValueError, TypeError):
            continue
    for vid, windows in state.get("videos", {}).items():
        if any(not windows.get(key, {}).get("analytics_settled") for key in CHECKPOINTS):
            ids.add(vid)
    return sorted(ids)


def tick(directory, now=None):
    from sonia_outlier_report import monitor
    from openjarvis.one_agents.youtube_publish import _load

    now = now or datetime.now(timezone.utc)
    directory.mkdir(parents=True, exist_ok=True)
    # Transaction is an inter-process lease: old/new workers cannot double collect.
    with sqlite3.connect(directory / "sonia-checkpoints.sqlite3", timeout=1) as db:
        db.execute("CREATE TABLE IF NOT EXISTS state (id INTEGER PRIMARY KEY, value TEXT)")
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT value FROM state WHERE id=1").fetchone()
        state = json.loads(row[0]) if row else {"videos": {}}
        if state.get("checked_at") and now-datetime.fromisoformat(state["checked_at"]) < timedelta(minutes=5):
            return state
        report = monitor(directory)
        youtube = _load("youtube_api_upload")
        ids = delivery_ids(report, state, youtube.ledger_load(), now)
        if ids:
            access, scopes = youtube.refresh_access(youtube.load_credentials())
            youtube.verify_channel(access)
            state["analytics_access"] = "available" if ANALYTICS_SCOPE in scopes else "authorization_required"
            from sonia_reach_reporting import ensure_job, collect_reach, error_status
            setup = state.get('reach_reporting', {})
            if ANALYTICS_SCOPE in scopes and (not setup.get('checked_at') or
                    now-datetime.fromisoformat(setup['checked_at']) >= timedelta(hours=6)):
                try:
                    setup = {'status': 'configured', 'job': ensure_job(youtube, access)}
                except Exception as exc:
                    setup = error_status(exc)
                setup['checked_at'] = now.isoformat()
                state['reach_reporting'] = setup
            def reach(vid, start, end):
                if setup.get('status') != 'configured':
                    return {k:v for k,v in setup.items() if k != 'job'} or {'status':'reporting_setup_pending'}
                return collect_reach(youtube, access, directory, setup['job'], vid, start, end)
            for offset in range(0, len(ids), 50):
                query = urlencode({"id": ",".join(ids[offset:offset+50]), "part": "snippet,status,statistics"})
                videos = youtube._json("https://www.googleapis.com/youtube/v3/videos?"+query,
                                       headers={"Authorization": "Bearer " + access}, timeout=25)
                for video in videos.get("items", []):
                    if video["snippet"]["channelId"] != youtube.EXPECTED_CHANNEL_ID:
                        continue
                    update_video(state["videos"], video, now, lambda vid, start, end:
                                 collect_analytics(youtube, access, scopes, vid, start, end, reach))
        state["checked_at"] = now.isoformat()
        db.execute("INSERT OR REPLACE INTO state VALUES (1, ?)", (json.dumps(state),))
        target = directory / "sonia-checkpoint-status.json"
        temp = target.with_suffix(".tmp")
        temp.write_text(json.dumps(state, indent=2), encoding="utf-8")
        temp.replace(target)
        return state


def start_monitor(directory):
    def loop():
        while True:
            try:
                from openjarvis.one_agents import youtube_quota, sonia_captions
                if youtube_quota.paused(sonia_captions.CHANNEL):
                    threading.Event().wait(300)
                    continue
                state = tick(directory)
                print("[sonia-checkpoints] " + json.dumps({"checked_at": state.get("checked_at"),
                      "analytics_access": state.get("analytics_access")}), flush=True)
            except Exception as exc:
                print("[sonia-checkpoints] retry: " + type(exc).__name__, flush=True)
            threading.Event().wait(300)
    thread = threading.Thread(target=loop, name="sonia-performance-checkpoints", daemon=True)
    thread.start()
    return thread
