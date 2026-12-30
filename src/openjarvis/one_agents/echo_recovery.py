"""Resume ECHO checkpoints without changing their authority."""
import hashlib
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import runtime, stages, helios_repair_coordination as coordination
from . import youtube_studio_thumbnail


LOCALIZATION_RECOVERY_PREFIX = "echo-localization-recovery:"
VISTA_DELIVERY_PREFIX = "echo-vista-delivery:"
COMMUNITY_RECOVERY_PREFIX = "echo-community-recovery:"
IST = timezone(timedelta(hours=5, minutes=30))


def is_current_ist_job(job: dict) -> bool:
    return datetime.fromisoformat(job["created_at"]).astimezone(IST).date() == datetime.now(IST).date()


def _community_poll_original(job_id: str) -> tuple[dict, dict]:
    from . import sonia_community

    previous = runtime.get_job(job_id)
    if (not previous or previous["agent_id"] != "echo" or previous["mode"] != "execute"
            or previous["status"] != "failed" or not is_current_ist_job(previous)):
        raise ValueError("Expected today's failed ECHO execute job")
    task = json.loads(previous["task"])
    brief = task.get("brief") or {}
    day = datetime.now(IST).date().isoformat()
    if (task.get("brand") != "sonia_travel_vlogs" or task.get("stage") != "community_poll"
            or brief.get("today") != day or not brief.get("publish_authorized")):
        raise ValueError("Expected today's scheduled Sonia community poll")
    with runtime._connect() as db:
        original = db.execute("SELECT job_id FROM handoff_keys WHERE key=?", (f"sonia:community:{day}",)).fetchone()
        heads = db.execute("SELECT id, result FROM jobs WHERE agent_id='helios' AND status='completed' "
                           "AND result LIKE ?", (f"%{job_id}%",)).fetchall()
    if not original or original["job_id"] != job_id or not any(
        (json.loads(head["result"]).get("handed_to") or {}).get("job_id") == job_id
        and runtime._job_fired_by_trigger("daily-sonia-community-poll", head["id"])
        for head in heads
    ):
        raise ValueError("Missing original HELIOS handoff and trigger receipt")
    return previous, brief


def community_poll_checkpoint(job_id: str) -> tuple[dict, str]:
    from . import sonia_community

    previous, brief = _community_poll_original(job_id)
    day = brief["today"]
    poll = sonia_community.load()
    path = poll.ROOT / day / poll.PREPARED_NAME
    prepared = poll.load_prepared(path, day)
    if not prepared or prepared.get("brief_format") != brief.get("format"):
        raise ValueError("Missing prepared poll or one of its four images")
    digest = hashlib.sha256(path.read_bytes())
    for option in prepared["options"]:
        digest.update(hashlib.sha256(Path(option["image"]).read_bytes()).digest())
    return previous, digest.hexdigest()


def community_poll_copy_checkpoint(job_id: str) -> tuple[dict, str, dict]:
    from . import sonia_community

    previous, brief = _community_poll_original(job_id)
    news_reselection = (brief["format"] == "news_pick"
                        and "News poll fallback needs four eligible story destinations" in previous["error"])
    photo_reselection = (brief["format"] == "famous_vs_hidden"
                         and previous["error"].startswith("community poll not posted: no verified Envato photo for "))
    if not (news_reselection or photo_reselection):
        raise ValueError("Expected a scheduled poll with a supported selection failure")
    poll = sonia_community.load()
    path = runtime._home() / "agent_outputs" / "sonia-poll-evidence" / brief["today"] / f"{job_id}-copy.json"
    raw = path.read_bytes()
    checkpoint = json.loads(raw)
    if checkpoint.get("job_id") != job_id or checkpoint.get("today") != brief["today"]:
        raise ValueError("Revised copy belongs to a different poll")
    copy, reason = poll.validate_copy(checkpoint["copy"], brief)
    if copy is None:
        raise ValueError(f"Invalid revised poll copy: {reason}")
    recent = {place.casefold() for place in brief["recent_places"]}
    places = {option["place"].casefold() for option in copy["options"]}
    if places & recent:
        raise ValueError("Revised poll options must be fresh places")
    if news_reselection and places != {row["place"].casefold() for row in checkpoint["stories"]}:
        raise ValueError("Revised news options require a story for each option")
    if photo_reselection:
        references = checkpoint["references"]
        categories = {group: {row["place"].casefold() for row in references
                              if row["group"] == group and row.get("url", "").startswith("https://")}
                      for group in ("famous", "lesser_known")}
        famous, lesser_known = categories["famous"], categories["lesser_known"]
        failed_places = previous["error"].splitlines()[0].split(" for ", 1)[1].split(", ")
        if (len({option["country"].casefold() for option in copy["options"]}) != 1
                or len(famous) != 2 or len(lesser_known) != 2 or (famous | lesser_known) != places
                or places.intersection(place.casefold() for place in failed_places)):
            raise ValueError("Revised photo options need two referenced places per group in one country and must avoid failed places")
    return previous, hashlib.sha256(raw).hexdigest(), copy


def community_poll_failed_replacement(previous: dict, replacement_id: str) -> dict:
    replacement = runtime.get_job(replacement_id)
    if (not replacement or replacement["status"] != "failed"
            or replacement["agent_id"] != previous["agent_id"]
            or replacement["mode"] != previous["mode"]
            or replacement["task"] != previous["task"] or not is_current_ist_job(replacement)):
        raise ValueError("Expected today's failed replacement of the same Community poll")
    prefix = f"{COMMUNITY_RECOVERY_PREFIX}{previous['id']}:"
    with runtime._connect() as db:
        linked = db.execute("SELECT 1 FROM handoff_keys WHERE job_id=? AND substr(key,1,?)=?",
                            (replacement_id, len(prefix), prefix)).fetchone()
    if not linked:
        raise ValueError("Missing original-to-replacement Community poll handoff")
    return replacement


def resume_community_poll(job_id: str, checkpoint_revision: str, *, revised_copy: bool = False,
                          failed_replacement_id: str = "") -> dict:
    if revised_copy:
        previous, revision, _ = community_poll_copy_checkpoint(job_id)
        revision = "copy-" + revision
        checkpoint_revision = "copy-" + checkpoint_revision
    else:
        previous, revision = community_poll_checkpoint(job_id)
    if revision != checkpoint_revision:
        raise ValueError("Community checkpoint changed since review")
    repair_target = (community_poll_failed_replacement(previous, failed_replacement_id)
                     if failed_replacement_id else previous)
    with coordination.external_repair_guard(runtime._connect, repair_target):
        with runtime._connect() as db:
            active = db.execute("SELECT id FROM jobs WHERE agent_id='echo' "
                                "AND status IN ('queued','reserved','running')").fetchone()
        if active:
            raise coordination.RepairDeferred("ECHO has active work: " + active["id"])
        return stages.head_briefs_worker(
            "helios", "echo",
            carrying_detail="Resuming today's scheduled Sonia poll",
            briefing_detail=("Illustrate and publish the reviewed poll copy" if revised_copy else
                             "Publish or reconcile the prepared poll using its four saved images"),
            awaiting_detail="Awaiting the matching YouTube poll readback",
            extra_awaiting={"recovery_of": job_id, "replaces": repair_target["id"],
                            "checkpoint_revision": revision},
            enqueue=lambda: runtime.enqueue_job(
                "echo", previous["task"], mode=previous["mode"], tier=previous["tier"], reserved=True,
                dedupe_key=f"{COMMUNITY_RECOVERY_PREFIX}{job_id}:{revision}",
            ),
        )


def community_poll_code_fix_checkpoint(job_id: str) -> tuple[dict, str]:
    """A deterministic bug in community_poll.py itself caused the failure before any copy was ever
    written (no prepared poll, no photo exists to checkpoint). The checkpoint is a hash of the fixed
    module, so a resume only proceeds against code that has genuinely changed since the failure, and
    a second code change before the resume fires invalidates it the same way a stale copy would."""
    from . import sonia_community

    previous, brief = _community_poll_original(job_id)
    known_bug = previous["error"].startswith((
        "Invalid poll fallback:", "News poll fallback has no usable headline",
        "News poll fallback needs four eligible story destinations",
        "Next-video fallback needs all four scheduled story destinations",
    ))
    if not known_bug:
        raise ValueError("Expected a known deterministic community-poll copy-selection failure")
    poll = sonia_community.load()
    digest = hashlib.sha256(Path(poll.__file__).read_bytes()).hexdigest()
    return previous, digest


def resume_community_poll_code_fix(job_id: str, checkpoint_revision: str, *,
                                   failed_replacement_id: str = "") -> dict:
    previous, revision = community_poll_code_fix_checkpoint(job_id)
    revision = "codefix-" + revision
    if revision != checkpoint_revision:
        raise ValueError("community_poll.py changed again since this checkpoint was taken")
    repair_target = (community_poll_failed_replacement(previous, failed_replacement_id)
                     if failed_replacement_id else previous)
    with coordination.external_repair_guard(runtime._connect, repair_target):
        with runtime._connect() as db:
            active = db.execute("SELECT id FROM jobs WHERE agent_id='echo' "
                                "AND status IN ('queued','reserved','running')").fetchone()
        if active:
            raise coordination.RepairDeferred("ECHO has active work: " + active["id"])
        return stages.head_briefs_worker(
            "helios", "echo",
            carrying_detail="Resuming today's scheduled Sonia poll after a code fix",
            briefing_detail="Write, illustrate and publish the poll from scratch under the fixed copy selection",
            awaiting_detail="Awaiting the matching YouTube poll readback",
            extra_awaiting={"recovery_of": job_id, "replaces": repair_target["id"],
                            "checkpoint_revision": revision},
            enqueue=lambda: runtime.enqueue_job(
                "echo", previous["task"], mode=previous["mode"], tier=previous["tier"], reserved=True,
                dedupe_key=f"{COMMUNITY_RECOVERY_PREFIX}{job_id}:{revision}",
            ),
        )


def community_poll_recovery_source(job: dict, *, with_copy: bool = False):
    """``with_copy``'s second return value is a reviewed-copy dict, the string "codefix" (a fixed
    bug caused the original failure before any copy existed -- run brief-to-publish fresh, same as
    an ordinary day), or None (reuse the saved prepared-poll checkpoint, ``prepared_only``)."""
    with runtime._connect() as db:
        row = db.execute("SELECT key FROM handoff_keys WHERE job_id=? AND key LIKE ?",
                         (job["id"], COMMUNITY_RECOVERY_PREFIX + "%")).fetchone()
    if not row:
        return ("", None) if with_copy else ""
    previous_id, revision = row["key"].removeprefix(COMMUNITY_RECOVERY_PREFIX).split(":", 1)
    copy: dict | str | None = None
    if revision.startswith("copy-"):
        previous, actual, copy = community_poll_copy_checkpoint(previous_id)
        actual = "copy-" + actual
    elif revision.startswith("codefix-"):
        previous, actual = community_poll_code_fix_checkpoint(previous_id)
        actual = "codefix-" + actual
        copy = "codefix"
    else:
        previous, actual = community_poll_checkpoint(previous_id)
    if actual != revision or previous["task"] != job["task"]:
        raise ValueError("Community recovery job no longer matches its original task and checkpoint")
    return (previous_id, copy) if with_copy else previous_id


def read_vista_delivery_checkpoint(package: Path) -> tuple[str, dict, dict]:
    """Bind the accepted upload and Studio proof to the unchanged package."""
    upload_path = package.with_name("private-upload-receipt.json")
    studio_path = package.with_name("studio-thumbnail-receipt.json")
    package_data, upload_data, studio_data = (
        path.read_bytes() for path in (package, upload_path, studio_path)
    )
    pkg, upload, studio = map(json.loads, (package_data, upload_data, studio_data))
    report = upload.get("report") or {}
    video_id = str(report.get("video_id") or "")
    delivery = report.get("delivery_verification") or {}
    master, thumbnail, caption = (Path(pkg[key]) for key in ("master", "thumbnail", "caption"))
    evidence = studio.get("studio_evidence") or {}
    proof = studio_path.with_suffix(".png")
    if (upload.get("schema") != "vista-private-upload/1"
            or not youtube_studio_thumbnail.VIDEO_ID.fullmatch(video_id)
            or delivery.get("verified") is not True or delivery.get("video_id") != video_id
            or delivery.get("channel_id") != youtube_studio_thumbnail.CHANNEL_ID
            or delivery.get("privacy_status") != "private"
            or delivery.get("processing_status") != "succeeded"
            or not (report.get("caption") or {}).get("id")
            or studio.get("schema") != "sonia-studio-short-thumbnail/1"
            or studio.get("ok") is not True or studio.get("verified_after_reload") is not True
            or studio.get("video_id") != video_id
            or not youtube_studio_thumbnail._persisted_image(evidence.get("image_src"), video_id)
            or Path(studio.get("proof") or "").resolve() != proof.resolve()
            or not proof.is_file()):
        raise ValueError("VISTA delivery recovery requires verified private upload and Studio receipts")
    with master.open("rb") as handle:
        master_hash = hashlib.file_digest(handle, "sha256").hexdigest()
    thumbnail_hash = youtube_studio_thumbnail._sha256(thumbnail)
    if upload.get("master_sha256") != master_hash or studio.get("thumbnail_sha256") != thumbnail_hash:
        raise ValueError("VISTA delivery recovery media hashes differ from the receipts")
    hashes = [
        *(hashlib.sha256(data).hexdigest() for data in (package_data, upload_data, studio_data)),
        master_hash, thumbnail_hash, youtube_studio_thumbnail._sha256(caption),
        youtube_studio_thumbnail._sha256(proof),
    ]
    revision = hashlib.sha256("".join(hashes).encode()).hexdigest()
    return revision, report, {**studio, "receipt": str(studio_path), "resumed": True}


def vista_delivery_revision(job_id: str) -> str:
    with runtime._connect() as db:
        row = db.execute("SELECT key FROM handoff_keys WHERE job_id=? AND key GLOB ?",
                         (job_id, VISTA_DELIVERY_PREFIX + "*")).fetchone()
    return row["key"].rsplit(":", 1)[-1] if row else ""


def read_vista_current_delivery(uploader, video_id: str) -> dict:
    """Read the existing upload without changing visibility or metadata."""
    if not youtube_studio_thumbnail.VIDEO_ID.fullmatch(video_id):
        raise ValueError("Invalid VISTA recovery video ID")
    access, _ = uploader.refresh_access(uploader.load_credentials())
    video = uploader._own_video(access, video_id)
    status = video["status"]
    channel = video["snippet"].get("channelId")
    visibility = status.get("privacyStatus")
    if (video.get("id") != video_id or channel != youtube_studio_thumbnail.CHANNEL_ID
            or status.get("uploadStatus") != "processed" or visibility not in {"private", "public"}):
        raise ValueError("VISTA recovery requires the same processed Sonia upload with known visibility")
    return {"video_id": video_id, "channel_id": channel, "privacy_status": visibility,
            "upload_status": status["uploadStatus"], "checked_at": datetime.now(IST).isoformat()}


def resume_vista_delivery(job_id: str, checkpoint_revision: str) -> dict:
    """Reserve the same task after Studio proof exists, with no upload fallback."""
    previous = runtime.get_job(job_id)
    if (not previous or previous["agent_id"] != "echo" or previous["mode"] != "execute"
            or previous["status"] != "failed"
            or not ("youtube_studio_thumbnail.py" in previous["error"]
                    or previous["error"].startswith("Locator.screenshot: Timeout"))):
        raise ValueError("Expected a failed ECHO Studio thumbnail attempt")
    day = datetime.now(IST).date()
    if not is_current_ist_job(previous):
        raise ValueError("VISTA delivery recovery requires today's IST job")
    task = json.loads(previous["task"])
    slot = task.get("slot")
    if (task.get("brand") != "sonia_travel_vlogs" or task.get("stage") != "vista_short_publish"
            or slot not in {"0900", "1300", "1800"}
            or not runtime._job_fired_by_trigger(f"daily-vista-short-{slot}", task.get("origin_job", ""))):
        raise ValueError("VISTA delivery recovery requires the original standing trigger")
    package = Path(task["package"])
    identity = hashlib.sha256(previous["task"].encode()).hexdigest()
    with coordination.external_repair_guard(runtime._connect, previous):
        with runtime._connect() as db:
            active = db.execute("SELECT id FROM jobs WHERE agent_id='echo' AND status IN ('queued','reserved','running')").fetchone()
        if active:
            raise coordination.RepairDeferred("ECHO has active work: " + active["id"])
        if read_vista_delivery_checkpoint(package)[0] != checkpoint_revision:
            raise ValueError("VISTA delivery checkpoint changed since review")
        return stages.head_briefs_worker(
            "helios", "echo",
            carrying_detail="Resuming the existing VISTA private delivery",
            briefing_detail="Verify the existing video and report delivery",
            awaiting_detail="Awaiting scoped ECHO delivery verification",
            extra_awaiting={"recovery_of": job_id, "checkpoint_revision": checkpoint_revision},
            enqueue=lambda: runtime.enqueue_job(
                "echo", previous["task"], mode=previous["mode"], tier=previous["tier"],
                reserved=True, dedupe_key=f"{VISTA_DELIVERY_PREFIX}{day}:{identity}:{checkpoint_revision}",
            ),
        )


def localization_only_recovery(job_id: str) -> bool:
    return bool(localization_recovery_revision(job_id))


def localization_recovery_revision(job_id: str) -> str:
    if not job_id:
        return ""
    with runtime._connect() as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='handoff_keys'").fetchone():
            return ""
        row = db.execute(
            "SELECT key FROM handoff_keys WHERE job_id=? AND key GLOB ?",
            (job_id, LOCALIZATION_RECOVERY_PREFIX + "*"),
        ).fetchone()
    return row["key"].rsplit(":", 1)[-1] if row else ""


def resume_pending_sweep(job_id: str, *, checkpoint_revision: str = "", localization_only: bool = False) -> dict:
    if checkpoint_revision and not re.fullmatch(r"[0-9a-f]{64}", checkpoint_revision):
        raise ValueError("A revised checkpoint must have a SHA-256 identity")
    previous = runtime.get_job(job_id)
    if not previous or previous['agent_id'] != 'echo' or previous['status'] not in {'completed', 'failed'}:
        raise ValueError('An inactive ECHO attempt is required')
    task = json.loads(previous['task'])
    if task.get('brand') != 'sonia_travel_vlogs' or task.get('stage') != 'pending_comments':
        raise ValueError('Only the existing Sonia sweep contract can resume')
    ist = timezone(timedelta(hours=5, minutes=30))
    day = datetime.fromisoformat(previous['created_at']).astimezone(ist).date()
    if day != datetime.now(ist).date():
        raise ValueError('Past-day sweeps cannot resume')
    identity = hashlib.sha256(previous['task'].encode()).hexdigest()
    dedupe_key = f'echo-sweep-recovery:{day}:{identity}'
    if localization_only:
        result = json.loads(previous.get("result") or "{}")
        reviewed = {row["video_id"] for row in result.get("results", [])
                    if row.get("video_id") and (
                        row.get("waiting") == "private"
                        or any(isinstance(row.get(field), str) and row[field].strip()
                               for field in ("posted", "existing"))
                    )}
        unavailable = {
            row["video_id"] for row in result.get("results", [])
            if row.get("video_id") and row.get("skipped") == "no longer present on the authorised channel"
        }
        if unavailable:
            from . import youtube_publish

            ledger = youtube_publish._load("youtube_api_upload").ledger_load()
            for video_id in unavailable:
                entries = [entry for entry in ledger.values() if entry.get("video_id") == video_id]
                if entries and all(entry.get("youtube_unavailable") is True for entry in entries):
                    reviewed.add(video_id)
        planexium_reviewed = {row["video_id"] for row in result.get("planexium", [])
                              if row.get("video_id") and row.get("channel") == "planexium"
                              and (row.get("waiting") == "private"
                                   or any(isinstance(row.get(field), str) and row[field].strip()
                                          for field in ("posted", "existing")))}
        planexium_targets = task.get("planexium", [])
        inherited_scope = (not result.get("results") and result.get("languages")
                           and localization_only_recovery(job_id))
        if (not checkpoint_revision or previous["status"] != "completed"
                or not task.get("languages") or not isinstance(planexium_targets, list)
                or not isinstance(task.get("videos"), list)
                or (not inherited_scope and (set(task["videos"]) != reviewed
                                             or set(planexium_targets) != planexium_reviewed))):
            raise ValueError("Localization-only recovery requires a revised checkpoint and verified comment coverage")
        dedupe_key = f"{LOCALIZATION_RECOVERY_PREFIX}{day}:{identity}"
    if checkpoint_revision:
        dedupe_key += f':{checkpoint_revision}'
    with coordination.external_repair_guard(runtime._connect, previous):
        with runtime._connect() as db:
            active = db.execute("SELECT id FROM jobs WHERE agent_id='echo' AND status IN ('queued','reserved','running')").fetchone()
        if active:
            raise coordination.RepairDeferred('ECHO has active work: '+active['id'])
        return stages.head_briefs_worker(
            'helios', 'echo',
            carrying_detail='Resuming the existing Sonia localization checkpoint',
            briefing_detail='Apply saved missing translations; preserve existing upload and comment receipts',
            awaiting_detail='Awaiting scoped ECHO recovery verification',
            extra_awaiting={'recovery_of': job_id, 'checkpoint_revision': checkpoint_revision},
            enqueue=lambda: runtime.enqueue_job(
                'echo', previous['task'], mode=previous['mode'], tier=previous['tier'],
                reserved=True, dedupe_key=dedupe_key),
        )
