"""Public YouTube performance evidence for the Sonia long-form research pilot."""
from __future__ import annotations

import json
import os
import re
import sqlite3
import statistics
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path


RUNS = 18
DAY = 86400
VIDEO = "https://www.youtube.com/watch?v="
SONIA_CHANNEL_ID = "UCyqSprXlCEpBXMQRdkstLqA"
SEARCH_QUERIES = (
    "India budget trip itinerary Hindi tourist places",
    "international trip from India budget itinerary Hindi travel guide",
    "India weekend trip train route travel guide Hindi budget",
    "{month} India travel destinations budget itinerary Hindi",
    "cheap international destinations for Indians visa flights travel Hindi",
    "India tourist places budget itinerary 3 days Hindi weekend trip",
)


def reserve(output_dir: Path, root: str) -> int | None:
    """Assign a pilot slot once per original commission across retries/workers."""
    output_dir.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(output_dir / "sonia-outlier-pilot.sqlite3") as db:
        db.execute("CREATE TABLE IF NOT EXISTS runs (slot INTEGER PRIMARY KEY, root TEXT UNIQUE NOT NULL, started REAL NOT NULL)")
        db.execute("BEGIN IMMEDIATE")
        existing = db.execute("SELECT slot FROM runs WHERE root=?", (root,)).fetchone()
        if existing:
            return existing[0]
        slot = db.execute("SELECT COUNT(*) FROM runs").fetchone()[0] + 1
        if slot > RUNS:
            return None
        db.execute("INSERT INTO runs VALUES (?, ?, ?)", (slot, root, time.time()))
        return slot


def commission_root(connect, job: dict, payload: dict, output_dir: Path) -> str | None:
    """Find the original commission, excluding work started before rollout."""
    marker = output_dir / "sonia-outlier-pilot-start.txt"
    if not marker.is_file():
        return None
    cutoff = marker.read_text(encoding="utf-8").strip()
    root, created = job["id"], str(job.get("created_at") or "")
    parent = payload.get("fallback_of")
    seen = {root}
    with connect() as db:
        while parent:
            if parent in seen:
                return None
            seen.add(parent)
            row = db.execute("SELECT id, created_at, task FROM jobs WHERE id=? AND agent_id='helios'", (parent,)).fetchone()
            if not row:
                return None
            root, created = row["id"], row["created_at"]
            try:
                task = json.loads(row["task"])
            except ValueError:
                break
            parent = task.get("fallback_of") if isinstance(task, dict) else None
    return root if created and cutoff and created >= cutoff else None


def _yt(binary: Path, args: list[str], *, timeout: int) -> list[dict]:
    result = subprocess.run([
        str(binary), "--ignore-config", "--compat-options", "no-certifi", "--no-warnings",
        "--no-progress", "--skip-download", "--socket-timeout", "6", "--retries", "0", *args,
    ], capture_output=True, encoding="utf-8", errors="replace", timeout=timeout, check=False)
    return [json.loads(line) for line in result.stdout.splitlines() if line.startswith("{")]


def _search(binary: Path, query: str, after: str) -> dict:
    try:
        rows = _yt(binary, ["--flat-playlist", "--playlist-end", "12", "--print",
                            "%(.{id,title,channel,channel_id,duration,view_count})j",
                            f"ytsearch12:{query} after:{after}"], timeout=30)
        usable = [row for row in rows if row.get("channel_id") != SONIA_CHANNEL_ID
                  and re.fullmatch(r"UC[A-Za-z0-9_-]{22}", str(row.get("channel_id")))
                  and re.fullmatch(r"[A-Za-z0-9_-]{11}", str(row.get("id")))
                  and isinstance(row.get("duration"), (int, float)) and row["duration"] >= 240]
        return {"query": query, "rows": usable}
    except (OSError, subprocess.TimeoutExpired, ValueError) as exc:
        return {"query": query, "rows": [], "error": type(exc).__name__}


def search_channels(searches: list[dict]) -> dict[str, list[str]]:
    """Promote a mix of YouTube's best matches and high-view candidates per query."""
    selected: dict[str, list[str]] = {}
    for search in searches:
        rows = search["rows"]
        # Keep one relevance-first result and use views to prioritize the rest.
        # Channel-level comparison below determines the winner, not this count.
        ordered = rows[:1] + sorted(rows, key=lambda r: r.get("view_count") or 0, reverse=True)
        used = set()
        for row in ordered:
            channel = row["channel_id"]
            if channel in used:
                continue
            used.add(channel)
            videos = selected.setdefault(channel, [])
            if row["id"] not in videos:
                videos.append(row["id"])
            if len(used) == 3:
                break
    return selected


def _peer(binary: Path, channel_id: str, candidates: list[str]) -> dict:
    try:
        page = f"https://www.youtube.com/channel/{channel_id}"
        listing = _yt(binary, ["--flat-playlist", "--playlist-end", "10", "--print", "%(.{id})j",
                               f"{page}/videos"], timeout=20)
        ids = list(dict.fromkeys([*candidates, *(row["id"] for row in listing
                                 if re.fullmatch(r"[A-Za-z0-9_-]{11}", str(row.get("id"))))]))
        if not ids:
            return {"channel": channel_id, "rows": [], "error": "No public uploads returned"}
        rows = _yt(binary, ["--ignore-no-formats-error", "--ignore-errors", "--print",
                            "%(.{id,title,channel,channel_id,timestamp,view_count,duration})j", *[VIDEO + vid for vid in ids]], timeout=75)
        rows = [row for row in rows if row.get("id") in ids and row.get("channel_id") == channel_id]
        name = next((row["channel"] for row in rows if row.get("channel")), channel_id)
        return {"channel": name, "rows": rows,
                "channel_id": channel_id, "requested": len(ids), "discovered_video_ids": list(candidates)}
    except (OSError, subprocess.TimeoutExpired, ValueError) as exc:
        return {"channel": channel_id, "rows": [], "error": type(exc).__name__}


def rank(peers: list[dict], captured: float, previous: list[dict]) -> list[dict]:
    """Compare long-form uploads to their own channel. Label estimates explicitly."""
    earlier = next((p for p in sorted(previous, key=lambda p: p["captured"], reverse=True)
                    if 12 * 3600 <= captured - p["captured"] <= 72 * 3600), None)
    old = {row["id"]: row["view_count"] for peer in (earlier or {}).get("peers", [])
           for row in peer["rows"] if type(row.get("view_count")) is int}
    ranked = []
    for peer in peers:
        rows = [r for r in peer["rows"] if (type(r.get("view_count")) is int and r["view_count"] >= 0
                and isinstance(r.get("timestamp"), (float, int)) and isinstance(r.get("duration"), (float, int))
                and r["duration"] >= 240 and DAY <= captured - r["timestamp"] <= 90 * DAY)]
        for candidate in rows:
            age = (captured - candidate["timestamp"]) / DAY
            if age > 14:
                continue
            # Only uploads older than the candidate count as its prior baseline.
            baseline = [r for r in rows if r["timestamp"] < candidate["timestamp"]]
            if len(baseline) < 3:
                continue
            comparison = [r for r in baseline if captured - r["timestamp"] <= 3 * age * DAY]
            matched = [r for r in comparison if r["id"] in old and r["view_count"] >= old[r["id"]]]
            if (earlier and candidate["timestamp"] <= earlier["captured"] and len(matched) >= 3
                    and candidate["id"] in old and candidate["view_count"] >= old[candidate["id"]]):
                delta_days = (captured - earlier["captured"]) / DAY
                rate = (candidate["view_count"] - old[candidate["id"]]) / delta_days
                rates = [(r["view_count"] - old[r["id"]]) / delta_days for r in matched]
                method = "observed_views_per_day_since_prior_snapshot"
                comparison = matched
            else:
                if len(comparison) < 3:
                    continue
                rate = candidate["view_count"] / age
                rates = [r["view_count"] / ((captured - r["timestamp"]) / DAY) for r in comparison]
                method = "estimated_average_views_per_day_similar_age"
            median = statistics.median(rates)
            if median and rate >= 1.2 * median:
                ranked.append({**candidate, "channel": peer["channel"], "age_days": round(age, 2),
                               "channel_key": peer.get("channel_id", peer["channel"]),
                               "signal": "outlier" if rate >= 2 * median else "supporting",
                               "rate": round(rate, 1), "baseline_rate": round(median, 1),
                               "score": round(rate / median, 2), "method": method,
                               "baseline_video_ids": [r["id"] for r in comparison],
                               "url": VIDEO + candidate["id"]})
    unique = {row["id"]: row for row in sorted(ranked, key=lambda row: row["score"])}
    return sorted(unique.values(), key=lambda row: row["score"], reverse=True)


def follow_up_queries(outliers: list[dict]) -> tuple[str, ...]:
    """Search again around breakout angles to find independent corroboration."""
    queries = []
    for row in outliers[:3]:
        title = str(row.get("title") or "").split("|", 1)[0]
        title = re.sub(r"[^\w\s&]", " ", title, flags=re.UNICODE)
        words = [word for word in title.split() if not word.isdigit()]
        if words:
            queries.append(" ".join(words[:7]) + " travel India Hindi")
    return tuple(dict.fromkeys(queries))


def collect(reusable, output_dir: Path, job_id: str, *, queries=SEARCH_QUERIES) -> dict:
    binary = Path(reusable.__file__).with_name("bin") / "yt-dlp.exe"
    now = datetime.now(timezone.utc)
    after = (now - timedelta(days=14)).date().isoformat()
    with ThreadPoolExecutor(max_workers=8) as pool:
        searches = list(pool.map(lambda q: _search(binary, q.format(month=now.strftime("%B")), after), queries))
        discovered = search_channels(searches)
        peers = list(pool.map(lambda item: _peer(binary, *item), discovered.items()))
    captured = time.time()
    directory = output_dir / "sonia-outlier-snapshots"
    directory.mkdir(exist_ok=True)
    previous = []
    for path in sorted(directory.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)[:10]:
        try:
            previous.append(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue
    ranked = rank(peers, captured, previous)
    ranked_ids = {row["id"] for row in ranked}
    search_support = []
    for peer in peers:
        for row in peer["rows"]:
            if row["id"] in ranked_ids or row["id"] not in peer.get("discovered_video_ids", []):
                continue
            age = (captured - (row.get("timestamp") or 0)) / DAY
            if 1 <= age <= 14 and (row.get("duration") or 0) >= 240 and (row.get("view_count") or 0) / age >= 1000:
                search_support.append({**row, "url": VIDEO + row["id"], "age_days": round(age, 2),
                                       "channel_key": peer["channel_id"], "signal": "search_support",
                                       "method": "fresh_viewing_evidence_channel_baseline_unqualified"})
    pack = {"captured": captured, "searches": searches, "peers": peers,
            "discovered_channels": list(discovered),
            "outliers": [row for row in ranked if row["signal"] == "outlier"],
            "supporting": [row for row in ranked if row["signal"] == "supporting"] + search_support}
    path = directory / f"{job_id}.json"
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(pack, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)
    return {**pack, "snapshot": str(path)}


def supports_brief(brief: str, evidence: list[dict]) -> bool:
    marker = re.search(r"(?im)^\s*(?:\*\*)?Shared demand anchor:\s*(.+)$", brief)
    topic = re.search(r"(?im)^\s*(?:\*\*)?Destination/Topic:\s*(.+)$", brief)
    headline = re.search(r"(?im)^\s*(?:\*\*)?Chosen headline:\s*(.+)$", brief)
    if not marker or not topic or not headline:
        return False
    anchor = " ".join(re.findall(r"[^\W_]+", marker[1].casefold()))
    if anchor in {"", "travel", "budget", "budget travel", "cheap travel", "india", "indian", "south india",
                  "travel guide", "trip", "itinerary", "pilgrimage", "rail travel", "hindi"}:
        return False
    def matches(text):
        return f" {anchor} " in " " + " ".join(re.findall(r"[^\W_]+", str(text).casefold())) + " "
    if not matches(topic[1]) or not matches(headline[1]):
        return False
    cited = [row for row in evidence if re.search(re.escape(row["url"]) + r"(?![\w-])", brief)
             and matches(row.get("title", ""))]
    channels = {row.get("channel_key", row["channel"]) for row in cited}
    return len(channels) >= 2 and any(row.get("signal") == "outlier" for row in cited)


def footage_preview(brief: str) -> dict:
    """Check named locations in licensed-stock search metadata, without acquisition."""
    places = re.findall(r"(?im)^\s*(?:\*\*)?Footage location:\s*(.+?)\s*$", brief)
    places = list(dict.fromkeys(p.strip("* \t")[:75] for p in places if p.strip("* \t")))[:2]
    if not places:
        return {"status": "no_named_locations"}
    directory = Path(os.environ.get("YATRA_ACQUISITION_DIR", r"C:\Users\pc\Documents\LAO\yatra-acquisition"))
    try:
        probe = """
import json, sys
from concurrent.futures import ThreadPoolExecutor
from acquire_scenes import resolve_vault_asset
from stuck_shot import pexels_key, pexels_search, _names_place

key = pexels_key(resolve_vault_asset)
if not key:
    sys.exit(2)
places = json.loads(sys.argv[1])
def preview(place):
    rows = pexels_search(key, place)
    return [row['pageURL'] for row in rows
            if row['videos']['large'] and _names_place(row['tags'], place)][:3]
with ThreadPoolExecutor(max_workers=len(places)) as pool:
    print(json.dumps(dict(zip(places, pool.map(preview, places), strict=True))))
"""
        finished = subprocess.run([sys.executable, "-c", probe, json.dumps(places)], cwd=directory,
                                  capture_output=True, encoding="utf-8", timeout=70, check=False)
        if finished.returncode:
            return {"status": "unavailable", "locations": places}
        results = json.loads(finished.stdout.splitlines()[-1])
        return {"status": "metadata_matches" if all(results.values()) else "incomplete",
                "provider": "Pexels", "locations": results}
    except Exception as exc:
        return {"status": "unavailable", "locations": places, "error_type": type(exc).__name__}
