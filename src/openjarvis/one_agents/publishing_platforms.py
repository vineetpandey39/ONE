"""Platform-owned publishing checkpoints, coordinated exclusively by HERMES."""
from contextlib import closing
from datetime import datetime, timezone
import json
from pathlib import Path

OWNERS = {"google_play_books": "googlebooks", "apple_books": "applebooks",
          "kobo": "kobobooks", "direct_storefront": "directbooks",
          "barnes_noble": "nookbooks", "libraries": "librarybooks"}


def handoff(job, payload, get_job, enqueue):
    if job["agent_id"] != "hermes":
        raise PermissionError("Platform handoffs belong to HERMES")
    platform = payload["platform"]
    owner = OWNERS[platform]
    previous = get_job(payload["source_job_id"])
    if not previous or previous["status"] in {"queued", "reserved", "running"}:
        raise ValueError("Source job is missing or still active")
    task = json.loads(previous["task"])
    result = json.loads(previous["result"])
    if platform == "google_play_books" and payload.get("release_id"):
        from .wide_release import approved
        request = approved(previous, payload["release_id"])
        request.update(phase="verify_select", parent_job_id=job["id"])
        child = enqueue("imprimatur", json.dumps(request), mode="execute",
                        dedupe_key="select-check:"+payload["release_id"])
        return {"agent":"HERMES","handed_to":{"agent":"IMPRIMATUR","job_id":child["id"]}}
    if platform != "google_play_books":
        order = list(OWNERS)
        predecessor = order[order.index(platform) - 1]
        if (previous['agent_id'] != OWNERS[predecessor] or previous['status'] != 'completed'
                or result.get('status') != 'live' or task.get('workflow') != predecessor):
            raise ValueError('Previous platform must be verified live before the next handoff')
        for field in ('run_dir', 'title', 'ebook_asin'):
            if not task.get(field) or result.get(field) != task[field]:
                raise ValueError('Predecessor book identity mismatch')
        child_task = {key: task[key] for key in ('run_dir', 'title', 'ebook_asin')}
        child_task.update(workflow=platform, phase='publish_existing',
                          parent_job_id=job['id'], source_job_id=previous['id'])
        child = enqueue(owner, json.dumps(child_task), mode='execute',
                        dedupe_key=f"platform-handoff:{platform}:{task['ebook_asin']}:{previous['id']}")
        return {'agent': 'HERMES', 'handed_to': {'agent': owner.upper(), 'job_id': child['id']}}
    if task.get("workflow") != platform:
        raise ValueError("Google migration requires its existing pilot")
    if previous["agent_id"] not in {"imprimatur", owner}:
        raise PermissionError("Source is not the platform owner or legacy pilot")
    if not result.get("submission_intent") or not result.get("draft_url"):
        raise ValueError("Only an already-submitted draft can enter observation")
    for field in ("account", "ebook_asin", "run_dir", "title"):
        if not task.get(field) or result.get(field) != task[field]:
            raise ValueError("Source receipt identity mismatch: " + field)
    child = enqueue(owner, json.dumps({**task, "phase": "observe_submission",
                    "source_job_id": previous["id"], "parent_job_id": job["id"]}),
                    mode="execute", reserved=True,
                    dedupe_key=f"platform-observer:{platform}:{task['account']}:{result['draft_url']}")
    return {"agent": "HERMES", "handed_to": {"agent": owner.upper(), "job_id": child["id"]},
            "source_job_id": previous["id"], "draft_url": result["draft_url"]}


def run(job, payload, data_dir, get_job, authorized):
    platform = payload.get("workflow")
    if OWNERS.get(platform) != job["agent_id"]:
        raise PermissionError("Platform task routed to the wrong owner")
    if platform != "google_play_books":
        return {"_blocked": True, "status": "awaiting_platform_connection",
                "reason": "Platform account and verified adapter are not configured",
                "owner": job["agent_id"], "platform": platform}
    from openjarvis.tools import google_play_books as google
    if payload.get("phase") != "observe_submission":
        result = google.run(job, payload, data_dir, browser_authorized=authorized)
        if result.get('submission_intent') and (result.get('exact_title_verified') or result.get('draft_url')) and result['status'] != 'live':
            result.pop('_blocked', None)
            result.pop('_await_login', None)
            result['_await_provider'] = True
            result['next_check_epoch'] = datetime.now(timezone.utc).timestamp() + 1800
        return result
    previous = get_job(payload["source_job_id"])
    if not previous or previous["agent_id"] not in {"imprimatur", "googlebooks"}:
        raise PermissionError("Unknown predecessor")
    receipt = json.loads(previous["result"])
    for field in ("account", "ebook_asin", "run_dir", "title"):
        if receipt.get(field) != payload.get(field):
            raise ValueError("Observer receipt identity mismatch")
    if not receipt.get("submission_intent"):
        raise ValueError("Observer cannot submit or upload a book")
    result = google.observe_submission(receipt, data_dir, authorized=authorized)
    result.update(job_id=job["id"], source_job_id=previous["id"], phase="observe_submission")
    path = google.checkpoint_path(data_dir, job["id"])
    path.parent.mkdir(parents=True, exist_ok=True)
    google.write_checkpoint(path, result)
    result["checkpoint"] = str(path)
    if result["status"] != "live":
        result["_await_provider"] = True
        result["next_check_epoch"] = datetime.now(timezone.utc).timestamp() + 1800
    return result


def resume_due(connect, now=None, enqueue=None):
    now = now or datetime.now(timezone.utc).timestamp()
    with closing(connect()) as db:
        if enqueue is not None:
            from openjarvis.one_agents.paperback_observer import schedule
            schedule(db, enqueue, now)
        rows = db.execute("SELECT id,result FROM jobs WHERE agent_id='googlebooks' "
                          "AND status='awaiting_provider'").fetchall()
        for row in rows:
            result = json.loads(row["result"])
            if float(result.get("next_check_epoch", now + 1800)) > now:
                continue
            db.execute("UPDATE jobs SET status='queued',resume_count=COALESCE(resume_count,0)+1 "
                       "WHERE id=? AND status='awaiting_provider'", (row["id"],))
        db.commit()
        if enqueue is not None:
            completed = db.execute("SELECT id,agent_id,result FROM jobs WHERE status='completed' "
                                   "AND agent_id IN (" + ','.join('?' for _ in OWNERS) + ')',
                                   tuple(OWNERS.values())).fetchall()
            order = list(OWNERS)
            for row in completed:
                platform = next((key for key, value in OWNERS.items() if value == row['agent_id']), None)
                if platform is None or platform == order[-1]:
                    continue
                result = json.loads(row['result'] or '{}')
                if result.get('status') != 'live':
                    continue
                next_platform = order[order.index(platform) + 1]
                enqueue('hermes', json.dumps({'workflow': 'publishing_platform_handoff',
                        'platform': next_platform, 'source_job_id': row['id']}), mode='execute',
                        dedupe_key=f"platform-head-handoff:{row['id']}:{next_platform}")
            from . import wide_release
            wide_release.schedule(db, enqueue, now)


def reserve_observer(job_id):
    from openjarvis.one_agents import runtime
    from openjarvis.one_agents.helios_repair_coordination import external_repair_guard
    job = runtime.get_job(job_id)
    if not job or job['agent_id'] != 'googlebooks' or job['status'] not in {'failed', 'blocked'}:
        raise ValueError('Expected a stopped Google observer')
    task = json.loads(job['task'])
    if task.get('phase') != 'observe_submission' or not task.get('source_job_id'):
        raise ValueError('Only read-only observation can be resumed here')
    with external_repair_guard(runtime._connect, job), closing(runtime._connect()) as db, db:
        changed = db.execute("UPDATE jobs SET status='reserved',error='',resume_count=resume_count+1 "
                             "WHERE id=? AND status=? AND resume_count=?",
                             (job_id, job['status'], job['resume_count']))
        if changed.rowcount != 1:
            raise RuntimeError('Observer changed during reservation')
    return job_id
