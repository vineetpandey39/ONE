"""Resume a scheduled HERMES discovery attempt before any book was commissioned."""

from contextlib import closing
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import sqlite3

from openjarvis.one_agents import floor_watch, helios_repair_coordination, runtime

_IST = timezone(timedelta(hours=5, minutes=30))
_SERIES_REJECTION = "candidate did not select exactly one approved catalogue series"
_LOCAL_SYNTHESIS_UNAVAILABLE = (
    "Local research failed: RuntimeError: No approved local synthesis model is installed; "
    "cloud-model fallback is forbidden for floor heads"
)


def _catalogue_snapshot(radar: dict, business_day) -> bool:
    captured = datetime.fromisoformat(radar["captured_at"])
    return (
        captured.tzinfo is not None
        and captured.astimezone(_IST).date() == business_day
        and radar.get("contract") == "one.floor05.book-demand/v1"
        and radar.get("commissioning_eligible") is True
        and bool(radar.get("catalog_evidence"))
        and runtime._fresh_research_quorum(radar)["passed"]
    )


def load_catalogue_snapshot(job: dict) -> dict | None:
    """Read the original research only for a claimed, bound repair revision."""
    if not job.get("resume_count") or not is_discovery_resume(job):
        return None
    with closing(runtime._connect()) as db:
        if not db.execute(
            "SELECT 1 FROM sqlite_master WHERE name='hermes_catalogue_snapshots' AND type='table'"
        ).fetchone():
            return None
        row = db.execute(
            "SELECT path, sha256 FROM hermes_catalogue_snapshots WHERE job_id=? AND revision=?",
            (job["id"], job["resume_count"]),
        ).fetchone()
    if row is None:
        return None
    raw = Path(row["path"]).read_bytes()
    if hashlib.sha256(raw).hexdigest() != row["sha256"]:
        raise ValueError("Saved HERMES research hash changed")
    radar = json.loads(raw)
    if not _catalogue_snapshot(radar, datetime.now(_IST).date()):
        raise ValueError("Saved HERMES research is outside its valid business day or quorum")
    return radar


def is_discovery_resume(job: dict) -> bool:
    """Recognize only a queue-authorized checkpoint at the execution gate."""
    with closing(runtime._connect()) as db:
        if not db.execute(
            "SELECT 1 FROM sqlite_master WHERE name='hermes_discovery_resumes' AND type='table'"
        ).fetchone():
            return False
        return bool(db.execute(
            "SELECT 1 FROM hermes_discovery_resumes r JOIN jobs j ON j.id=r.job_id "
            "WHERE j.id=? AND j.resume_count=? AND j.resume_count=r.revision "
            "AND j.task=r.task AND j.agent_id='hermes' AND j.status='running' "
            "AND j.mode='execute' AND j.external_job=''",
            (job["id"], job["resume_count"]),
        ).fetchone())


def _untried_catalogue_candidate(
    radar: dict, events: list, history: list, *, rejected_winner: str,
    preferred_topic: str | None = None,
) -> dict:
    tried = {rejected_winner.casefold().strip()}
    for _, _, kind, _, details in events:
        key = {"winner_repointed": "promoted", "duplicate_retry": "next_topic",
               "book_demand_shortlist_completed": "winner"}.get(kind)
        if key:
            topic = json.loads(details).get(key)
            if topic:
                tried.add(topic.casefold().strip())
    candidates = [
        row for row in radar["candidates"]
        if row.get("build_eligible") and str(row.get("topic") or "").casefold().strip() not in tried
        and not runtime._find_kdp_topic_duplicate(str(row.get("topic") or ""), history)
    ]
    in_lane, _, _ = runtime._lane_filtered_shortlist(candidates, {})
    if not in_lane:
        raise ValueError("No untried in-lane candidate passes the demand and uniqueness gates")
    if preferred_topic is not None:
        for candidate in in_lane:
            if candidate["topic"] == preferred_topic and candidate["score"] == in_lane[0]["score"]:
                return candidate
        raise ValueError("Preferred subject must be an eligible, unique, top-scoring tied candidate")
    return in_lane[0]


def _rejected_commercial_child(db, job_id: str, result: dict, events: list) -> dict:
    """Require a terminal, reproducible audit refusal and no further handoffs."""
    handoff = result.get("handed_to") or {}
    children = db.execute(
        "SELECT * FROM jobs WHERE id != ? AND instr(task, ?) > 0",
        (job_id, job_id),
    ).fetchall()
    if len(children) != 1 or handoff.get("agent") != "BIBLOS":
        raise ValueError("Commercial reselection requires exactly one linked audit")
    child = dict(children[0])
    task = json.loads(child["task"])
    audit_result = json.loads(child["result"])
    audit = audit_result.get("audit") or {}
    if (child["id"] != handoff.get("job_id") or child["agent_id"] != "biblos"
            or child["status"] != "completed" or child.get("external_job")
            or task.get("mission_id") != job_id or task.get("origin_job") != job_id
            or task.get("phase") != "audit" or task.get("title_id") != job_id
            or audit_result.get("handed_to") is not None or audit.get("build_eligible") is not False):
        raise ValueError("Linked job is not a completed BIBLOS refusal")
    recalculated = runtime.publishing_strategy.commercial_audit(
        job_id, task.get("dimensions") or {}, task.get("evidence") or [],
    )
    if recalculated != audit:
        raise ValueError("BIBLOS refusal differs from the reproducible audit")
    if (not events or events[-1][1:4] != (child["id"], "commercial_score", "commercial_gate")
            or json.loads(events[-1][4]).get("eligible") is not False
            or json.loads(events[-1][4]).get("score") != audit.get("score")):
        raise ValueError("Mission ledger does not confirm the commercial refusal")
    return child


def reserve_discovery(
    job_id: str, checkpoint_dir: Path, *, fresh_snapshot: Path | None = None,
    preferred_topic: str | None = None, selection_reason: str = "",
) -> dict:
    """Preserve the old attempt, then reserve the same mission for discovery."""
    home = runtime._home()
    triggers = (home / "company_triggers.db").resolve().as_uri()
    with closing(sqlite3.connect(triggers + "?mode=ro", uri=True)) as db:
        slot = db.execute(
            "SELECT f.scheduled_for FROM trigger_fires f JOIN triggers t ON t.id=f.trigger_id "
            "WHERE f.job_id=? AND t.id='weekly-kdp-book-factory' AND t.agent_id='hermes' "
            "AND t.enabled=1 AND f.outcome='enqueued'", (job_id,),
        ).fetchone()
    business_day = datetime.now(_IST).date()
    if not slot or datetime.fromtimestamp(slot[0], _IST).date() != business_day:
        raise ValueError("Expected an enabled, current-day weekly HERMES slot")

    with closing(runtime._connect()) as db:
        row = db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
    previous = dict(row) if row else None
    if (not previous or previous["agent_id"] != "hermes" or previous["mode"] != "execute"
            or previous["status"] not in {"blocked", "completed"} or previous.get("external_job")):
        raise ValueError("Expected a blocked HERMES discovery job with no external production")
    result = json.loads(previous["result"])
    duplicate_recovery = (
        previous["status"] == "completed"
        and (previous["resume_count"] == 0 or fresh_snapshot is not None)
        and result.get("mission_id") == job_id and result.get("mode") == "execute"
        and "handed_to" in result and result["handed_to"] is None
        and bool(result.get("duplicate"))
    )
    commercial_recovery = (
        previous["status"] == "completed" and fresh_snapshot is not None
        and result.get("mission_id") == job_id and result.get("mode") == "execute"
        and (result.get("handed_to") or {}).get("agent") == "BIBLOS"
    )
    reselection = duplicate_recovery or commercial_recovery
    if preferred_topic is not None and (not commercial_recovery or not selection_reason.strip()):
        raise ValueError("A commercial tie-break requires an explicit evidence-based selection reason")
    if (previous["status"] == "completed" and result.get("governed") == "refused"
            and result.get("reason", "").startswith("this job id has already been executed;")
            and previous["resume_count"] > 0):
        prior = checkpoint_dir / f"{job_id}-before-resume-{previous['resume_count']}.json"
        archived = json.loads(prior.read_text(encoding="utf-8"))
        blocked = archived["previous_job"]
        if (archived["job_id"] != job_id or archived["scheduled_for"] != slot[0]
                or blocked["status"] != "blocked" or blocked["task"] != previous["task"]):
            raise ValueError("Execution refusal has no matching blocked discovery checkpoint")
        result = json.loads(blocked["result"])
    elif previous["status"] != "blocked" and not reselection:
        raise ValueError("Expected a blocked HERMES discovery job")
    if fresh_snapshot is not None and not reselection:
        raise ValueError("Fresh reselection requires a recorded duplicate or commercial rejection")
    snapshot = home / "agent_outputs" / "research" / f"{job_id}-trending-now.json"
    if ((result.get("mode") != "blocked" and not reselection)
            or Path(result.get("radar_snapshot", "")).resolve() != snapshot.resolve()):
        raise ValueError("Expected the original blocked discovery checkpoint")
    raw = snapshot.read_bytes()
    radar = json.loads(raw)
    selection_radar = radar
    fresh_raw = None
    if fresh_snapshot is not None:
        fresh_raw = fresh_snapshot.read_bytes()
        selection_radar = json.loads(fresh_raw)
        if (not _catalogue_snapshot(selection_radar, business_day)
                or datetime.fromisoformat(selection_radar["captured_at"])
                <= datetime.fromisoformat(radar["captured_at"])):
            raise ValueError("Fresh research must pass quorum and postdate the rejected snapshot")
    snapshot_gates = {
        _SERIES_REJECTION: "authority_fit_gate",
        _LOCAL_SYNTHESIS_UNAVAILABLE: "provider_gate",
    }
    snapshot_gate = snapshot_gates.get(result.get("blocked_reason"))
    reuse_catalogue = snapshot_gate is not None or reselection
    if reuse_catalogue:
        if not _catalogue_snapshot(radar, business_day):
            raise ValueError("Expected an eligible, current-day Floor 05 catalogue snapshot")
    elif (radar.get("contract") != "one.floor05.book-demand/v1"
          or radar.get("commissioning_eligible") is not False
          or radar.get("candidates") != [] or radar.get("items") != []):
        raise ValueError("Expected empty discovery or a recoverable pre-handoff synthesis rejection")

    mission_db = (home / "publishing_missions.db").resolve().as_uri()
    agents = floor_watch.floor_agents("hermes")
    with helios_repair_coordination.external_repair_guard(runtime._connect, previous):
        with closing(runtime._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            live = db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
            if live is None or dict(live) != previous:
                raise ValueError("HERMES job changed during recovery")
            if db.execute(
                "SELECT 1 FROM jobs WHERE mode!='watch' AND agent_id IN ("
                + ",".join("?" for _ in agents) + ") AND status IN ('queued','running','reserved')",
                agents,
            ).fetchone():
                raise ValueError("Publishing floor has active work")
            with closing(sqlite3.connect(mission_db + "?mode=ro", uri=True)) as missions:
                events = missions.execute(
                    "SELECT id,job_id,event_type,stage,details_json FROM events WHERE mission_id=? ORDER BY id",
                    (job_id,),
                ).fetchall()
            pre_handoff = {"research_started", "freshness_gate_completed", "research_blocked",
                           "state_reconciled"}
            if reuse_catalogue:
                pre_handoff.update({"shortlist_lane_filtered", "winner_repointed",
                                    "book_demand_shortlist_completed", "duplicate_retry"})
            blocked_events = [event for event in events if event[2] == "research_blocked"]
            # A provider outage can interrupt a previously reserved duplicate
            # reselection. Retain the pre-handoff event history and verify the
            # selected snapshot against that authorized revision.
            if snapshot_gate == "provider_gate" and previous["resume_count"] > 0:
                bound = db.execute(
                    "SELECT path,sha256 FROM hermes_catalogue_snapshots WHERE job_id=? AND revision=?",
                    (job_id, previous["resume_count"]),
                ).fetchone()
                if bound:
                    bound_raw = Path(bound["path"]).read_bytes()
                    if (hashlib.sha256(bound_raw).hexdigest() == bound["sha256"]
                            and json.loads(bound_raw) == radar):
                        pre_handoff.update({"research_completed", "duplicate_rejected"})
            rejected_child = None
            if commercial_recovery:
                rejected_child = _rejected_commercial_child(db, job_id, result, events)
                pre_handoff.update({"research_completed", "duplicate_rejected"})
                stopped = True
            elif duplicate_recovery:
                pre_handoff.update({"research_completed", "duplicate_rejected"})
                stopped = (bool(events) and events[-1][2:4] == ("duplicate_rejected", "topic_uniqueness_gate")
                           and json.loads(events[-1][4]) == result["duplicate"])
            else:
                stopped = bool(blocked_events) and events[-1] == blocked_events[-1] and (
                    not reuse_catalogue or blocked_events[-1][3] == snapshot_gate)
            if not commercial_recovery and db.execute(
                "SELECT 1 FROM jobs WHERE id != ? AND instr(task, ?) > 0", (job_id, job_id)
            ).fetchone():
                raise ValueError("HERMES discovery has a linked runtime job")
            if (not stopped
                    or any(event[1] != job_id or event[2] not in pre_handoff
                           for event in (events[:-1] if commercial_recovery else events))):
                raise ValueError("Mission history does not prove discovery stopped before handoff")

            selected = None
            revised_raw = raw
            if reselection:
                selected = _untried_catalogue_candidate(
                    selection_radar, events, runtime._kdp_topic_history(),
                    rejected_winner=str((radar.get("winner") or {}).get("topic") or ""),
                    preferred_topic=preferred_topic,
                )
                revised_raw = json.dumps({
                    **selection_radar, "winner": selected, "candidates": [selected],
                    **({"reselected_after_commercial": result["angle"],
                        "replaces_biblos_job_id": rejected_child["id"]} if rejected_child
                       else {"reselected_after_duplicate": result["angle"]}),
                }, ensure_ascii=False).encode("utf-8")
            revision = int(previous.get("resume_count") or 0) + 1
            checkpoint = checkpoint_dir / f"{job_id}-before-resume-{revision}.json"
            archived_snapshot = checkpoint.with_suffix(".radar.json")
            with archived_snapshot.open("xb") as handle:
                handle.write(raw)
            resume_snapshot = archived_snapshot
            if reselection:
                resume_snapshot = checkpoint.with_suffix(".reselected.json")
                with resume_snapshot.open("xb") as handle:
                    handle.write(revised_raw)
                previous_output = home / "agent_outputs" / f"{job_id}.md"
                with checkpoint.with_suffix(".rejected.md").open("xb") as handle:
                    handle.write(previous_output.read_bytes())
            with checkpoint.open("x", encoding="utf-8") as handle:
                json.dump({
                    "job_id": job_id, "mission_id": job_id, "scheduled_for": slot[0],
                    "replacement_resume_count": revision, "previous_job": previous,
                    "previous_events": events, "previous_snapshot": str(archived_snapshot),
                    "rejected_commercial_child": rejected_child,
                    "previous_snapshot_sha256": hashlib.sha256(raw).hexdigest(),
                    "fresh_snapshot": str(fresh_snapshot.resolve()) if fresh_snapshot else None,
                    "fresh_snapshot_sha256": hashlib.sha256(fresh_raw).hexdigest() if fresh_raw else None,
                    "resume_snapshot": str(resume_snapshot),
                    "resume_snapshot_sha256": hashlib.sha256(revised_raw).hexdigest(),
                    "selected_topic": selected["topic"] if selected else None,
                    "selection_reason": selection_reason if preferred_topic is not None else None,
                }, handle, indent=2)
            db.execute(
                "CREATE TABLE IF NOT EXISTS hermes_discovery_resumes "
                "(job_id TEXT PRIMARY KEY, revision INTEGER NOT NULL, task TEXT NOT NULL)"
            )
            db.execute(
                "INSERT OR REPLACE INTO hermes_discovery_resumes VALUES (?, ?, ?)",
                (job_id, revision, previous["task"]),
            )
            if reuse_catalogue:
                db.execute(
                    "CREATE TABLE IF NOT EXISTS hermes_catalogue_snapshots "
                    "(job_id TEXT, revision INTEGER, path TEXT NOT NULL, sha256 TEXT NOT NULL, "
                    "PRIMARY KEY (job_id, revision))"
                )
                db.execute(
                    "INSERT INTO hermes_catalogue_snapshots VALUES (?, ?, ?, ?)",
                    (job_id, revision, str(resume_snapshot.resolve()), hashlib.sha256(revised_raw).hexdigest()),
                )
            db.execute(
                "UPDATE jobs SET status='reserved', progress=0, error='', result='', "
                "heartbeat_at='', updated_at=?, resume_count=? WHERE id=?",
                (runtime._now(), revision, job_id),
            )
            reserved = db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
    return dict(reserved)
