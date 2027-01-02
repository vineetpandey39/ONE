"""Floor 12 Short admission and real-progress watchdog. Never grants GPU access."""
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime
from pathlib import Path
from urllib.error import URLError, HTTPError
import hashlib
import os
import json
import shutil
import threading
import time

from . import render_priority

_scope = ContextVar("vista_scope", default=None)
HOUR = 3600
LIMIT = 12 * HOUR
IDLE = 15 * 60


def enabled():
    return _scope.get() is not None


@contextmanager
def scope(job):
    token = _scope.set(job)
    try:
        yield
    finally:
        _scope.reset(token)


def age(job):
    try:
        return max(0, time.time() - datetime.fromisoformat(job["created_at"]).timestamp())
    except (KeyError, TypeError, ValueError):
        return 0


def check_deadline():
    if enabled() and age(_scope.get()) >= LIMIT:
        raise RuntimeError("VISTA production deadline expired; inspect original checkpoint")


def progress(label):
    job = _scope.get()
    if job is None:
        return
    check_deadline()
    thread = threading.current_thread()
    if getattr(thread, "_vista_step", None) != label:
        thread._vista_step = label
        thread._vista_progress = time.time()


def extend(entry, now):
    """Only distinct production milestones can renew an expiring lease."""
    job = entry["job"]
    if job.get("agent_id") != "vista" or job.get("mode") != "execute":
        return False
    if getattr(entry["thread"], "_vista_waiting", False) and age(job) < LIMIT:
        entry["deadline"] = now + min(30, LIMIT - age(job))
        return True
    last = getattr(entry["thread"], "_vista_progress", 0)
    idle = 2100 if getattr(entry["thread"], "_vista_step", "").startswith("Envato ") else IDLE
    if not last or last + idle <= now or age(job) >= LIMIT:
        return False
    entry["deadline"] = min(last + idle, now + LIMIT - age(job))
    return True


def defer(reason):
    raise render_priority.LocalDeferred("VISTA capacity: " + reason)


def check(peak_gib):
    import psutil
    free = psutil.virtual_memory().available / 2**30
    if free < max(5, 4 + peak_gib):
        defer(f"need {4+peak_gib} GiB available RAM, have {free:.1f}")
    if psutil.cpu_percent(interval=.25) >= 85:
        defer("CPU above 85%")


def titli_render(argv):
    args = [str(arg).lower().replace(chr(92), "/") for arg in argv[1:]]
    return any(arg in ("-b", "--background") for arg in args) and any(
        arg.endswith(".blend") and ("/titli-short/" in arg or "/titli-final/" in arg)
        for arg in args)


def blender_busy():
    if render_priority.paused():
        return True
    import psutil
    for process in psutil.process_iter(["name"]):
        if (process.info["name"] or "").lower() == "blender.exe":
            try:
                if titli_render(process.cmdline()):
                    return True
            except psutil.NoSuchProcess:
                continue
            except (psutil.AccessDenied, OSError):
                return True
    return False


def admit(body):
    if not enabled():
        render_priority.require_available()
        return
    check_deadline()
    model = body["model"].removesuffix(":latest")
    options = body["options"]
    if not options.get("num_ctx"):
        options["num_ctx"] = 8192
    # Avoid a second GPU consumer even if a workstation override enables GPU.
    options.update(num_gpu=0, num_thread=3)
    body["keep_alive"] = 0
    if blender_busy():
        if model not in {"qwen3.5:9b", "qwen3:8b", "llama3.1:8b",
                         "ministral-3:3b", "ibm/granite4.1:3b", "phi4-mini"}:
            defer("unprofiled local model")
        peak = 6 if model in {"ministral-3:3b", "ibm/granite4.1:3b", "phi4-mini"} else 10
        check(peak + max(0, (options["num_ctx"] - 8192 + 8191) // 8192))
        options["num_thread"] = 2
    else:
        check(6 if model in {"ministral-3:3b", "ibm/granite4.1:3b", "phi4-mini"} else 10)


@contextmanager
def waiting():
    thread = threading.current_thread()
    thread._vista_waiting = True
    try:
        yield
    finally:
        thread._vista_waiting = False
        thread._vista_progress = time.time()


@contextmanager
def browser_lane(claim, *args, **kwargs):
    with waiting(), claim(*args, **kwargs):
        threading.current_thread()._vista_waiting = False
        yield


def ffmpeg_runner(run, active):
    def guarded(args):
        active()
        if Path(args[0]).stem.lower() == "ffmpeg":
            if any(any(x in str(arg).lower() for x in ("_nvenc", "_cuvid", "_cuda"))
                   or arg in ("-hwaccel", "cuda") for arg in args):
                if blender_busy():
                    defer("Blender owns the GPU")
                gpu_required = True
            else:
                gpu_required = False
            check(3)
            bounded = [args[0], "-filter_complex_threads", "2", "-filter_threads", "2"]
            for arg in args[1:-1]:
                if arg == "-i":
                    bounded.extend(["-threads", "1"])
                bounded.append(arg)
            args = [*bounded, "-threads", "2", args[-1]]
            if gpu_required:
                from .resource_governor import gpu_step
                with gpu_step("vista-ffmpeg", 1536) as reason:
                    if reason:
                        defer(reason)
                    return run(args)
        return run(args)
    return guarded


def disk(path):
    if enabled() and shutil.disk_usage(path).free < 2 * 2**30:
        defer("under 2 GiB free on " + Path(path).anchor)


def checkpoint(connect, job, root):
    """Bind the exact production directory before acquisition or paid work."""
    with connect() as db:
        row = db.execute("SELECT task FROM jobs WHERE id=? AND status='running' "
                         "AND external_kind='vista_checkpoint' AND resume_count=?",
                         (job["id"], job["resume_count"])).fetchone()
        if not row:
            raise RuntimeError("VISTA production lease lost")
        task = json.loads(row[0])
        if task.get("rebuild_run_dir") and Path(task["rebuild_run_dir"]).resolve() != root.resolve():
            raise RuntimeError("VISTA checkpoint changed")
        task["rebuild_run_dir"] = str(root)
        updated = json.dumps(task)
        if not db.execute("UPDATE jobs SET task=? WHERE id=? AND task=? AND status='running' "
                          "AND resume_count=?", (updated, job["id"], row[0], job["resume_count"])).rowcount:
            raise RuntimeError("VISTA checkpoint ownership changed")
        job["task"] = updated
    progress("script saved")


def owns_checkpoint(job):
    owner = {"vista": ("vista_checkpoint", "vista:"),
             "helios": ("vista_research_checkpoint", "vista-research:"),
             "ares": ("sonia_art_checkpoint", "sonia-art:")}.get(job.get("agent_id"))
    return bool(owner and job.get("mode") == "execute"
                and job.get("external_kind") == owner[0]
                and job.get("external_job") == owner[1] + job["id"])


def retry_suffix(connect, job):
    """Only a committed queue deferral grants one additional attempt."""
    if not owns_checkpoint(job):
        return ""
    with connect() as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='vista_retries'").fetchone():
            return ""
        count = db.execute("SELECT sum(attempts) FROM vista_retries WHERE job=? AND reason IN ('capacity','network')",
                           (job["id"],)).fetchone()[0]
    return f":vista-retry:{count}" if count else ""


def retry(connect, job, error, now):
    """Run only after the worker thread has exited. No replay of uploads."""
    if job.get("mode") != "execute" or age(job) >= LIMIT:
        return False
    agent = job.get("agent_id")
    kind = {"vista": "vista_checkpoint", "helios": "vista_research_checkpoint"}.get(agent)
    if agent == "ares" and isinstance(error, render_priority.LocalDeferred) and "VISTA capacity:" in str(error):
        task = json.loads(job["task"])
        if task.get("stage") == "vista_thumbnail_seo" and task.get("handoff"):
            kind = "sonia_art_checkpoint"
    if not kind:
        return False
    capacity = isinstance(error, render_priority.LocalDeferred) and "VISTA capacity:" in str(error)
    network = getattr(error, "vista_acquisition_network", False)
    if not capacity and not (agent == "vista" and network):
        return False
    if agent == "vista" and not json.loads(job["task"]).get("rebuild_run_dir"):
        return False
    reason = "capacity" if capacity else "network"
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS vista_retries (job TEXT, reason TEXT, attempts INTEGER, PRIMARY KEY(job, reason))")
        count = (db.execute("SELECT attempts FROM vista_retries WHERE job=? AND reason=?",
                            (job["id"], reason)).fetchone() or (0,))[0]
        if count >= (144 if capacity else 3):
            return False
        delay = min(300, 30 * 2 ** min(count, 4))
        stamp = int(time.time()) + delay
        marker = f"vista_retry:{stamp}:{reason}: {str(error)[:120] if capacity else type(error).__name__}"
        if agent == "ares":
            db.execute("UPDATE jobs SET external_job=?,external_kind=? WHERE id=? AND status='running' "
                       "AND task=? AND resume_count=? AND external_kind=''",
                       ("sonia-art:"+job["id"], kind, job["id"], job["task"], job["resume_count"]))
        changed = db.execute(
            "UPDATE jobs SET status='queued',error=?,updated_at=? "
            "WHERE id=? AND agent_id=? AND status='running' AND external_kind=? AND external_job=? "
            "AND resume_count=? AND task=?",
            (marker, now, job["id"], agent, kind,
             {"vista":"vista:", "helios":"vista-research:", "ares":"sonia-art:"}[agent]+job["id"], job["resume_count"], job["task"])
        ).rowcount
        if changed:
            db.execute("INSERT OR REPLACE INTO vista_retries VALUES(?,?,?)", (job["id"], reason, count+1))
        return bool(changed)


def submit_once(directory, identity, submit):
    """A missing reply is ambiguous. Never POST twice, even after process loss."""
    digest = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
    folder = Path(directory) / ".vista-intents"
    folder.mkdir(exist_ok=True)
    path = folder / (digest + ".json")
    try:
        intent = path.open("x", encoding="utf8")
    except FileExistsError:
        try:
            saved = json.loads(path.read_bytes())
            if isinstance(saved, dict) and saved.get("id"):
                return saved
        except (OSError, ValueError):
            pass
        raise RuntimeError(f"Unknown LAO submission; inspect {path} before retry") from None
    with intent:
        json.dump({"state": "submitting"}, intent)
        intent.flush()
        os.fsync(intent.fileno())
    result = submit()
    if not result.get("id"):
        raise RuntimeError("LAO did not return a job id")
    temp = path.with_suffix(".tmp")
    with temp.open("w", encoding="utf8") as receipt:
        json.dump({"id": result["id"]}, receipt)
        receipt.flush()
        os.fsync(receipt.fileno())
    temp.replace(path)
    return result


def request_adapter(request, directory, active):
    """Installed only on the private per-run Envato module, never on YATRA."""
    def wrapped(method, path, token=None, json_body=None):
        active()
        if method == "POST" and path == "/jobs":
            args = json_body["input_args"]
            key = {k: args.get(k) for k in ("sceneId", "envatoQuery", "resultIndex", "assetFolder")}
            return submit_once(directory, key, lambda: request(method, path, token, json_body))
        try:
            result = request(method, path, token, json_body)
        except (TimeoutError, ConnectionError, URLError) as exc:
            if method == "GET" and (not isinstance(exc, HTTPError) or exc.code in (408, 502, 503, 504)):
                exc.vista_acquisition_network = True
            raise
        if method == "GET" and path.startswith("/jobs/") and isinstance(result, dict) and result.get("status"):
            progress(f"Envato {path} {result['status']}")
        return result
    return wrapped
