"""Route approved Kindle editions through a fresh KDP exclusivity check."""
from contextlib import closing
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import time

from openjarvis.tools import google_play_books as google
from openjarvis.tools.kdp_print_checkpoint import digest


def release_task(source, action):
    task, result = json.loads(source["task"]), json.loads(source["result"])
    if not (source["agent_id"] == "imprimatur" and source["status"] == "completed"
            and task.get("phase") == "poll" and result.get("phase") == "complete"
            and result.get("kdp_status") == "Live" and re.fullmatch("[A-Z0-9]{10}", result.get("asin",""))):
        raise ValueError("Expected completed Kindle Live receipt")
    root = Path(task["run_dir"])
    state = google.read(root / "kdp_publish_state.json")
    if (state.get("asin") != result["asin"] or state.get("scribe_job_id") != task["scribe_job_id"]
            or state.get("kdp_status") != "Live"):
        raise ValueError("KDP checkpoint mismatch")
    data = dict(run_dir=str(root), title=state["title"], ebook_asin=result["asin"],
                account=action.payload["account"], release_id=action.id, source_job_id=source["id"])
    google.require_approval(action, data)
    receipt = google.read(root / "distribution" / "release.json")
    if (receipt.get("asin") != result["asin"] or receipt.get("title") != state["title"]
            or not receipt.get("sha256") or action.payload.get("sha256") != receipt["sha256"]):
        raise ValueError("Distribution package not approved")
    return data


def schedule(db, enqueue, now):
    from openjarvis.tools.approval_store import ApprovalStore
    with closing(ApprovalStore()) as store:
        grants = [a for a in store.list_approved() if a.action_type == "google_play_ebook_release"
                  and a.payload.get("sha256") and datetime.fromisoformat(a.expires_at).timestamp() > now]
    for grant in grants:
        asin = grant.payload.get("ebook_asin")
        if not asin or db.execute("SELECT 1 FROM jobs WHERE agent_id='googlebooks' AND "
                "json_valid(task) AND json_extract(task,'$.ebook_asin')=? LIMIT 1", (asin,)).fetchone():
            continue
        source = db.execute("SELECT id FROM jobs WHERE agent_id='imprimatur' AND status='completed' "
            "AND json_valid(result) AND json_extract(result,'$.asin')=? AND json_extract(result,'$.kdp_status')='Live' "
            "AND json_extract(result,'$.phase')='complete' ORDER BY created_at DESC LIMIT 1", (asin,)).fetchone()
        if source:
            request = dict(workflow="publishing_platform_handoff", platform=google.WORKFLOW,
                           source_job_id=source["id"], release_id=grant.id)
            enqueue("hermes", json.dumps(request), mode="execute", dedupe_key="wide-release:"+grant.id)
    for row in db.execute("SELECT id,result FROM jobs WHERE agent_id='imprimatur' AND status='awaiting_provider' "
                          "AND json_valid(task) AND json_extract(task,'$.phase')='verify_select'").fetchall():
        if json.loads(row["result"]).get("next_check_epoch", now+600) <= now:
            db.execute("UPDATE jobs SET status='queued',resume_count=coalesce(resume_count,0)+1 "
                       "WHERE id=? AND status='awaiting_provider'", (row["id"],))
    db.commit()


def approved(source, approval_id):
    from openjarvis.tools.approval_store import ApprovalStore
    with closing(ApprovalStore()) as store:
        action = store.get_action(approval_id)
    if not action:
        raise PermissionError("Missing distribution approval")
    return release_task(source, action)


def select_evidence(task):
    from openjarvis.tools.kdp_browser_publisher import open_session, close_session, _refuse_if_challenged
    context = open_session()
    page = context.new_page()
    try:
        page.goto("https://kdp.amazon.com/en_US/bookshelf", wait_until="domcontentloaded")
        _refuse_if_challenged(page)
        asin = task["ebook_asin"]
        page.locator("#refreshedbookshelftable-search-input").fill(asin)
        page.locator("#refreshedbookshelftable-search-button-submit").click()
        page.wait_for_timeout(4000)
        _refuse_if_challenged(page)
        card = page.locator('[id^="zme-indie-bookshelf-dual-itemset-itemset-metadata-title-"]')
        if card.count()!=1 or not (card.inner_text().strip().split(": ")[0] == task["title"]
                                   or card.inner_text().strip().startswith(task["title"]+": ")):
            return []
        rows = page.locator("tr").filter(has_text=asin).filter(has_text="Kindle eBook")
        if not rows.count():
            return []
        row = rows.last
        text = row.inner_text()
        if not re.search(r"Kindle eBook\s+Live\s+Submitted on", text):
            return []
        controls = row.evaluate("""e=>Array.from(e.querySelectorAll('a,button,span'))
          .map(n=>n.textContent.trim()).filter(s=>['Enroll in KDP Select','Manage KDP Select'].includes(s))""")
        if len(set(controls))!=1:
            return []
        return [[dict(text=text, asins=re.findall(r"ASIN:\s*([A-Z0-9]{10})",text),
                      cardBound=True, control=controls[0])]]
    finally:
        page.close()
        close_session(context)


def verify(job, payload, get_job, enqueue):
    if job["agent_id"] != "imprimatur":
        raise PermissionError("Only IMPRIMATUR may verify KDP Select")
    task = approved(get_job(payload["source_job_id"]), payload["release_id"])
    groups = select_evidence(task)
    status = google.select_status(groups, task["ebook_asin"])
    if status is None:
        return dict(_await_provider=True, status="awaiting_select_evidence", next_check_epoch=time.time()+900,
                    reason="Awaiting exact Live Kindle row and KDP Select control", **task)
    if status:
        return dict(_blocked=True, status="exclusive", reason="KDP Select is active", **task)
    evidence = Path(task["run_dir"]) / "distribution" / (job["id"]+".json")
    google.write_checkpoint(evidence, groups)
    task.update(workflow=google.WORKFLOW, phase=google.PHASE, select_evidence=str(evidence),
                select_sha256=digest(evidence), business_date=datetime.now(google.IST).date().isoformat(),
                parent_job_id=job["id"])
    child = enqueue("googlebooks", json.dumps(task), mode="execute",
                    dedupe_key=f"google-play-books:{task['account']}:{task['ebook_asin']}:preflight")
    return dict(status="nonexclusive", handed_to=child["id"], **task)
