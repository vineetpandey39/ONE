"""Run only the requested Origin mission through real governed runtime handlers."""
import json
import os
import traceback
import threading
import time
from pathlib import Path

os.environ.setdefault("OPENJARVIS_HOME", "E:/ONE-SUITE/data")
from openjarvis.one_agents import runtime
from openjarvis.one_agents.origin_to_ovation import ROOT, write


def enqueue(agent, task, **kwargs):
    return runtime.enqueue_job(agent, task, reserved=True, **kwargs)


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--mission", default="sachin-first-video")
    parser.add_argument("--resume-job", help="Continue this exact existing same-mission job and its durable handoffs")
    parser.add_argument("--thumbnail-revision", help="Reviewed editorial metadata SHA-256 for a blocked ECHO retry")
    parser.add_argument("--stop-before-agent", help="Leave this downstream handoff reserved for separate operation")
    args = parser.parse_args()
    mission = args.mission
    if not mission or Path(mission).name != mission or "/" in mission or "\\" in mission:
        raise ValueError("Invalid mission name")
    state = ROOT / "missions" / mission / "runtime"
    state.mkdir(exist_ok=True)
    # Windows lock prevents concurrent local mission drivers.
    import msvcrt
    with (state / "runner.lock").open("a+b") as lock:
        lock.seek(0)
        if not lock.read(1):
            lock.write(b"0")
            lock.flush()
        lock.seek(0)
        msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        runtime.enqueue_job = enqueue_original_guard(runtime.enqueue_job, mission)
        if args.resume_job:
            job = runtime.get_job(args.resume_job)
            validate_scope(job["task"], mission)
            if args.thumbnail_revision:
                job = resume_blocked_thumbnail(job, state, args.thumbnail_revision)
        else:
            if args.thumbnail_revision:
                parser.error("--thumbnail-revision requires --resume-job")
            job = enqueue("helios", json.dumps({"brand": "origin_to_ovation",
                          "mission_id": mission, "stage": "commission"}), mode="execute",
                          dedupe_key=f"origin_to_ovation:{mission}:runtime-commission-records-v2")
        while job:
            job = recover_failed(job, state, mission)
            validate_scope(job["task"], mission)
            if job["status"] == "completed":
                result = json.loads(job.get("result") or "{}")
            elif job["status"] == "reserved":
                with runtime._connect() as db:
                    changed = db.execute(
                        "UPDATE jobs SET status='running', updated_at=? WHERE id=? AND status='reserved'",
                        (runtime._now(), job["id"])).rowcount
                if changed != 1:
                    raise RuntimeError("Queue ownership changed")
                job = runtime.get_job(job["id"])
                print(json.dumps({"agent": job["agent_id"], "job_id": job["id"], "status": "running"}), flush=True)
                stop_heartbeat = threading.Event()
                def keep_ownership():
                    while not stop_heartbeat.wait(30):
                        runtime.job_recovery.heartbeat(runtime._connect, job["id"])
                runtime.job_recovery.heartbeat(runtime._connect, job["id"])
                heartbeat_thread = threading.Thread(target=keep_ownership, daemon=True)
                heartbeat_thread.start()
                try:
                    result = runtime.execute_job(job)
                    blocked = bool(result.get("_blocked")) or result.get("governed") == "refused"
                    if blocked:
                        runtime.mark_blocked(job["id"], result)
                    else:
                        runtime.finish_job(job["id"], result)
                except Exception as error:
                    runtime.fail_job(job["id"], error)
                    write(state / "last-error.json", {"job": job["id"], "error": str(error),
                                                     "traceback": traceback.format_exc()})
                    write(state / "active.json", {"job_id": job["id"], "agent": job["agent_id"],
                          "status": "failed", "error": str(error)})
                    raise
                finally:
                    stop_heartbeat.set()
                    heartbeat_thread.join(timeout=2)
            else:
                raise RuntimeError(f"Existing job {job['id']} is {job['status']}; inspect before retry")
            write(state / "last-result.json", {"job": job["id"], "agent": job["agent_id"], "result": result})
            write(state / "active.json", {"job_id": result.get("next_job") or job["id"],
                  "agent": result.get("to_agent") or job["agent_id"],
                  "status": "handoff_pending" if result.get("next_job") else runtime.get_job(job["id"])["status"],
                  "result_status": result.get("status"), "previous_job": job["id"]})
            print(json.dumps(result), flush=True)
            next_id = result.get("next_job")
            job = runtime.get_job(next_id) if next_id else None
            if job and job["agent_id"] == args.stop_before_agent:
                print("Downstream handoff preserved:", job["id"], flush=True)
                break


def validate_scope(task, mission):
    payload = json.loads(task)
    if payload.get("brand") != "origin_to_ovation" or payload.get("mission_id") != mission:
        raise ValueError("Isolated driver may only execute its commissioned brand and mission")


def resume_blocked_thumbnail(job, state, revision):
    from openjarvis.one_agents import echo_recovery, helios_repair_coordination
    from openjarvis.one_agents import origin_to_ovation as origin, origin_to_ovation_thumbnails as thumbnails

    result = json.loads(job.get("result") or "{}")
    task = json.loads(job["task"])
    if (job["agent_id"] != "echo" or job["mode"] != "execute" or job["status"] != "blocked"
            or result.get("status") != "thumbnail_concepts_rejected"
            or not echo_recovery.is_current_ist_job(job)):
        raise ValueError("Expected today's blocked ECHO thumbnail concepts")
    mission = state.parent
    master = mission / "production/master-v1"
    metadata_path = master / "editorial-metadata.json"
    with helios_repair_coordination.external_repair_guard(runtime._connect, job):
        origin.verify_packet(task, mission, "echo")
        if origin.read(mission / "mission.json").get("upload_policy") != "package_only_until_later_explicit_user_instruction":
            raise ValueError("Thumbnail recovery requires the existing package-only policy")
        if origin.digest(metadata_path) != revision:
            raise ValueError("Thumbnail metadata changed since review")
        concepts = origin.read(metadata_path).get("thumbnail_concepts") or []
        previous_names = {concept["name"] for concept in result["concepts"]}
        earlier = thumbnails.earlier_thumbnails(mission.parent, mission.name)
        if not concepts or any(
            not concept.get("name") or Path(concept["name"]).name != concept["name"]
            or concept["name"] in previous_names or concept.get("title")
            or not concept.get("prompt") or not concept.get("headline")
            or thumbnails.headline_repeats(concept["headline"], earlier)
            for concept in concepts
        ):
            raise ValueError("Expected fresh, distinct thumbnail concepts that preserve ARES SEO")
        with runtime._connect() as db:
            active = db.execute(
                "SELECT id FROM jobs WHERE agent_id='echo' AND status IN ('queued','reserved','running')"
            ).fetchone()
        if active:
            raise helios_repair_coordination.RepairDeferred("ECHO has active work: " + active["id"])
        replacement = enqueue(job["agent_id"], job["task"], mode=job["mode"], tier=job["tier"],
                              dedupe_key=f"origin_to_ovation:thumbnail-retry:{job['id']}:{revision}")
        write(state / f"retry-{job['id']}.json",
              {"previous": job["id"], "retry": replacement["id"], "checkpoint_revision": revision})
        return replacement


def recover_failed(job, state, mission, max_retries=20):
    """Walk persisted failed retries without reexecuting their claimed job IDs."""
    attempts = 0
    seen = set()
    while job["status"] == "failed":
        validate_scope(job["task"], mission)
        old = job["id"]
        if attempts >= max_retries or old in seen:
            raise RuntimeError("Failed retry chain exhausted; inspect before retry")
        seen.add(old)
        task = job["task"]
        packet = json.loads(task)
        if (job["agent_id"] == "chandan" and packet.get("checkpoint") in
                {"scene_visual_qc", "reviewed_scene_images_to_render"}):
            # CHANDAN dedupes even terminal checkpoint identities. A deliberate
            # recovery is a descendant of the failure, not a replay of its ID.
            # Retain the original evidence: changed inputs still fail closed.
            packet.update(continuation_of=old, retry_of=old)
            task = json.dumps(packet)
        job = enqueue(job["agent_id"], task, mode=job["mode"],
                      dedupe_key=f"origin_to_ovation:retry:{old}")
        write(state / f"retry-{old}.json", {"previous": old, "retry": job["id"]})
        attempts += 1
    return job


def enqueue_original_guard(original, mission="sachin-first-video"):
    """Reserve only this runner's mission jobs, leaving shared workers untouched."""
    def guarded(agent, task, **kwargs):
        validate_scope(task, mission)
        kwargs["reserved"] = True
        return original(agent, task, **kwargs)
    return guarded


if __name__ == "__main__":
    main()
