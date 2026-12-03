"""Report the Sonia research pilot from worker receipts and read-only YouTube data."""
from __future__ import annotations

import argparse
import json
import sqlite3
import statistics
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode

from openjarvis.one_agents import runtime


def object_json(value):
    try:
        result = json.loads(value or "{}")
        return result if isinstance(result, dict) else {}
    except ValueError:
        return {}


def references(record, ids):
    """Job links are structured values, never substring matches in narrative text."""
    if isinstance(record, str):
        return {record} & ids
    if isinstance(record, dict):
        return {link for value in record.values() for link in references(value, ids)}
    if isinstance(record, list):
        return {link for value in record for link in references(value, ids)}
    return set()


def monitor(directory: Path, fetch=None, *, changed_job_id: str | None = None) -> dict | None:
    path = directory / "sonia-outlier-pilot.sqlite3"
    report_path = directory / "sonia-outlier-pilot-status.json"
    old = object_json(report_path.read_text(encoding="utf-8")) if report_path.is_file() else {}
    samples = old.get("public_view_checkpoints", {})
    checkpoint_path = directory / "sonia-checkpoint-status.json"
    if checkpoint_path.is_file():
        for video, checkpoints in object_json(checkpoint_path.read_text(encoding="utf-8")).get("videos", {}).items():
            samples.setdefault(video, {}).update(checkpoints)
    if not path.is_file():
        return None if changed_job_id else {"status": "awaiting_first_run", "runs": []}
    with sqlite3.connect(path) as db:
        roots = list(db.execute("SELECT slot, root FROM runs ORDER BY slot"))
    cutoff = (directory / "sonia-outlier-pilot-start.txt").read_text(encoding="utf-8").strip()
    with runtime._connect() as db:
        jobs = {row["id"]: dict(row) for row in db.execute("""
            SELECT id,agent_id,status,created_at,updated_at,task,result,error FROM jobs
            WHERE created_at >= ? AND mode!='watch'
            AND agent_id IN ('helios','fabula','oculus','yatra','lyra','ares','echo')
            ORDER BY created_at
        """, (cutoff,))}
    ids = set(jobs)
    links = {job_id: set() for job_id in ids}
    records = {job_id: (object_json(row["task"]), object_json(row["result"])) for job_id, row in jobs.items()}
    for job_id, (task, result) in records.items():
        for linked in (references(task, ids) | references(result, ids)) - {job_id}:
            links[job_id].add(linked)
            links[linked].add(job_id)

    runs = []
    for slot, root in roots:
        lineage, pending = set(), [root]
        while pending:
            node = pending.pop()
            if node not in lineage:
                lineage.add(node)
                pending.extend(links.get(node, ()) - lineage if node in links else ())
        chain, decisions, deliveries = [], [], {}
        for job_id, row in jobs.items():
            if job_id not in lineage:
                continue
            task, result = records[job_id]
            chain.append({k: row[k] for k in ("id", "agent_id", "status", "updated_at")} | {
                "stage": task.get("stage") or result.get("stage"), "error": (row["error"] or "")[:600]})
            receipt = directory / f"{job_id}-yatra-research-attempts.json"
            if receipt.is_file():
                research = object_json(receipt.read_text(encoding="utf-8"))
                if research.get("pilot"):
                    decisions.append({**research["pilot"], "receipt": str(receipt), "brief": result.get("evidence_path")})
            # Only a delivery explicitly verified by the canonical uploader qualifies.
            delivery = result.get("delivery_verification") or task.get("delivery_verification") or {}
            if isinstance(delivery, dict) and delivery.get("verified") and delivery.get("video_id"):
                deliveries[delivery["video_id"]] = delivery
        runs.append({"slot": slot, "root": root, "decisions": decisions, "jobs": chain, "deliveries": deliveries})

    if changed_job_id and not any(job["id"] == changed_job_id for run in runs for job in run["jobs"]):
        return None

    video_ids = sorted({video for run in runs for video in run["deliveries"]})
    lookup_error = None
    if video_ids and fetch:
        try:
            now = datetime.now(timezone.utc)
            for video in fetch(video_ids):
                if video["status"]["privacyStatus"] != "public":
                    continue
                published = datetime.fromisoformat(video["snippet"]["publishedAt"].replace("Z", "+00:00"))
                age = (now - published).total_seconds() / 3600
                entry = samples.setdefault(video["id"], {})
                for label, threshold in (("48h", 48), ("7d", 168)):
                    if threshold <= age < threshold + 8 and label not in entry:
                        entry[label] = {"captured_at": now.isoformat(), "age_hours": round(age, 2),
                                        "views": int(video["statistics"]["viewCount"])}
                    elif age >= threshold + 8 and label not in entry:
                        entry[label] = {"status": "checkpoint_missed"}
        except Exception as exc:
            lookup_error = type(exc).__name__
    comparison = {}
    for arm in ("outlier-led", "standard-research-fallback"):
        arm_videos = {video for run in runs if run["decisions"] and run["decisions"][-1]["decision"] == arm
                      for video in run["deliveries"]}
        comparison[arm] = {"videos_delivered": len(arm_videos)}
        for checkpoint in ("48h", "7d"):
            counts = [samples[video][checkpoint]["views"] for video in arm_videos
                      if "views" in samples.get(video, {}).get(checkpoint, {})
                      and samples[video][checkpoint].get("status") != "captured_late"]
            comparison[arm][checkpoint] = {"sample_size": len(counts),
                                          "median_views": statistics.median(counts) if counts else None}
    return {"status": "monitoring", "checked_at": datetime.now(timezone.utc).isoformat(),
            "runs": runs, "public_view_checkpoints": samples, "comparison": comparison,
            "youtube_lookup_error": lookup_error}


def fetch_public_stats(video_ids):
    from openjarvis.one_agents.youtube_publish import _load

    youtube = _load("youtube_api_upload")
    access, _ = youtube.refresh_access(youtube.load_credentials())
    youtube.verify_channel(access)
    query = urlencode({"id": ",".join(video_ids), "part": "snippet,status,statistics"})
    response = youtube._json("https://www.googleapis.com/youtube/v3/videos?" + query,
                             headers={"Authorization": "Bearer " + access})
    return [row for row in response.get("items", []) if row["snippet"]["channelId"] == youtube.EXPECTED_CHANNEL_ID]


def write_report(directory: Path, report: dict) -> Path:
    path = directory / "sonia-outlier-pilot-status.json"
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(path)
    return path


def refresh_after_job(job: dict) -> None:
    if job.get("mode") == "watch" or job.get("agent_id") not in {"helios", "fabula", "oculus", "yatra", "lyra", "ares", "echo"}:
        return
    try:
        directory = runtime._home() / "agent_outputs"
        task = object_json(job.get("task"))
        reconciled = job.get("agent_id") == "helios" and task.get("stage") == "distribution_complete"
        report = monitor(directory, fetch_public_stats if reconciled else None, changed_job_id=job["id"])
        if report is not None:
            write_report(directory, report)
    except Exception as exc:
        print(f"[sonia-outlier-report] {job['id']}: {type(exc).__name__}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-youtube", action="store_true", help="Read worker receipts only")
    args = parser.parse_args()
    directory = runtime._home() / "agent_outputs"
    report = monitor(directory, None if args.no_youtube else fetch_public_stats)
    path = write_report(directory, report)
    print(json.dumps({"report": str(path), "status": report["status"], "slots": len(report["runs"]),
                      "youtube_lookup_error": report.get("youtube_lookup_error")}))


if __name__ == "__main__":
    main()
