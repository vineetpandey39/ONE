"""YATRA-grade channel-relative YouTube outlier evidence for PLANEXIUM."""
from __future__ import annotations

import hashlib
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import sonia_outliers


VERSION = "planexium-yatra-outliers-v1"
PLANEXIUM_CHANNEL_ID = "UCuPYr5_YFDy7f_nt-iT6vDQ"
SEARCH_QUERIES = (
    "astronomy space science discovery explained",
    "NASA mission space exploration science explained",
    "black holes galaxies exoplanets telescope discovery",
    "solar system planets Moon Mars Jupiter science",
    "James Webb Hubble astronomy discovery explained",
    "space mystery universe science documentary",
)
_GENERIC = {
    "about", "after", "astronomy", "explained", "from", "have", "into", "nasa",
    "news", "science", "space", "that", "their", "this", "universe", "what", "when",
    "where", "which", "with", "would", "your",
}
_NON_VISUAL = {
    "administrator", "appoint", "appointed", "chief", "director", "head", "leadership",
    "manager", "retires", "retire", "retirement", "successor",
}
_SINGLE_ENTITY = {
    "artemis", "asteroid", "asteroids", "dragonfly", "europa", "hubble", "juno",
    "mars", "moon", "roman", "saturn", "webb",
}


def _terms(value: str) -> set[str]:
    return {word for word in re.findall(r"[a-z0-9]+", str(value).casefold())
            if len(word) > 3 and word not in _GENERIC}


def _search(binary: Path, query: str, after: str) -> dict:
    """Use YATRA's yt-dlp transport while excluding PLANEXIUM's own uploads."""
    try:
        rows = sonia_outliers._yt(binary, [
            "--flat-playlist", "--playlist-end", "12", "--print",
            "%(.{id,title,channel,channel_id,duration,view_count})j",
            f"ytsearch12:{query} after:{after}",
        ], timeout=30)
        usable = [row for row in rows if row.get("channel_id") != PLANEXIUM_CHANNEL_ID
                  and re.fullmatch(r"UC[A-Za-z0-9_-]{22}", str(row.get("channel_id")))
                  and re.fullmatch(r"[A-Za-z0-9_-]{11}", str(row.get("id")))
                  and isinstance(row.get("duration"), (int, float)) and row["duration"] >= 240]
        return {"query": query, "rows": usable}
    except Exception as exc:
        return {"query": query, "rows": [], "error": type(exc).__name__}


def collect(reusable, output_dir: Path, job_id: str, *, queries=SEARCH_QUERIES) -> dict:
    """Run the exact YATRA 14-day, same-channel median outlier calculation."""
    binary = Path(reusable.__file__).with_name("bin") / "yt-dlp.exe"
    now = datetime.now(timezone.utc)
    after = (now - timedelta(days=14)).date().isoformat()
    with ThreadPoolExecutor(max_workers=8) as pool:
        searches = list(pool.map(lambda q: _search(binary, q, after), queries))
        discovered = sonia_outliers.search_channels(searches)
        peers = list(pool.map(lambda item: sonia_outliers._peer(binary, *item), discovered.items()))
    captured = time.time()
    directory = Path(output_dir) / "planexium-outlier-snapshots"
    directory.mkdir(parents=True, exist_ok=True)
    previous = []
    for path in sorted(directory.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)[:10]:
        try:
            previous.append(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue
    ranked = sonia_outliers.rank(peers, captured, previous)
    pack = {
        "schema": "one.planexium-outlier-snapshot/v1", "strategy": VERSION,
        "captured": captured, "window_days": 14, "queries": list(queries),
        "searches": searches, "peers": peers, "discovered_channels": list(discovered),
        "outliers": [row for row in ranked if row["signal"] == "outlier"],
        "supporting": [row for row in ranked if row["signal"] == "supporting"],
        "thresholds": {"outlier": 2.0, "supporting": 1.2, "minimum_baseline_videos": 3},
    }
    path = directory / f"{job_id}.json"
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(pack, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)
    return {**pack, "snapshot": str(path),
            "snapshot_sha256": hashlib.sha256(path.read_bytes()).hexdigest()}


def follow_up_queries(outliers: list[dict]) -> tuple[str, ...]:
    """Search breakout angles again to obtain independent-channel corroboration."""
    queries = []
    for row in outliers[:4]:
        title = re.sub(r"[^\w\s&]", " ", str(row.get("title") or ""), flags=re.UNICODE)
        words = [word for word in title.split() if not word.isdigit()]
        if words:
            queries.append(" ".join(words[:8]) + " astronomy science")
    return tuple(dict.fromkeys(queries))


def corroborated_support(candidate: dict, initial: dict, confirmation: dict) -> list[dict]:
    """Bind one official topic to >=2 channels including a >=2x outlier."""
    topic_terms = _terms(candidate.get("topic", ""))
    rows = [*initial.get("outliers", []), *initial.get("supporting", []),
            *confirmation.get("outliers", []), *confirmation.get("supporting", [])]
    accepted = []
    for row in rows:
        overlap = topic_terms & _terms(row.get("title", ""))
        if len(overlap) >= 2 or overlap & _SINGLE_ENTITY:
            accepted.append({**row, "matched_terms": sorted(overlap)})
    unique = {row["id"]: row for row in accepted}
    accepted = list(unique.values())
    channels = {row.get("channel_key", row.get("channel")) for row in accepted}
    if len(channels) < 2 or not any(row.get("signal") == "outlier" for row in accepted):
        return []
    return sorted(accepted, key=lambda row: (row.get("signal") == "outlier", row.get("score", 0)), reverse=True)


def footage_preview(candidate: dict, support: list[dict]) -> dict:
    """Fail closed on administrative/personnel stories and invisible angles."""
    topic_terms = _terms(candidate.get("topic", ""))
    visual = sorted(topic_terms - _NON_VISUAL)
    if topic_terms & _NON_VISUAL and not topic_terms & _SINGLE_ENTITY:
        return {"status": "administrative_story_rejected", "visual_terms": visual}
    if len(visual) < 2 and not set(visual) & _SINGLE_ENTITY:
        return {"status": "insufficient_visible_subject", "visual_terms": visual}
    demonstrated = [row["url"] for row in support if set(row.get("matched_terms", [])) & set(visual)]
    return {"status": "metadata_matches" if len(demonstrated) >= 2 else "incomplete",
            "method": "two-independent-channel-title-metadata-plus-official-primary-source",
            "visual_terms": visual[:8], "demonstrated_by": demonstrated[:4]}
