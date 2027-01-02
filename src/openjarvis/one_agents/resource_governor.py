"""Machine-wide ONE queue admission. All sizes in MiB.

Queue admission uses the jobs transaction. Hardware probes never hold its write
lock. Active legacy jobs count against the limits even during a rolling restart.
"""
from __future__ import annotations

from collections import Counter
from contextvars import Context
from contextlib import closing, contextmanager
from uuid import uuid4
from dataclasses import asdict, dataclass
import json
import os
from pathlib import Path
import queue
import threading
import time

import psutil

from . import render_priority

LIMITS = {"gpu": 1, "cpu": 3, "network": 4}
RAM_RESERVE = 4096
VRAM_RESERVE = 1024
MAX_TEMP = 70


@dataclass(frozen=True)
class Need:
    pool: str
    ram: int = 0
    vram: int = 0


def classify(job):
    """Route by trusted handler and stage, never accept caller budget overrides."""
    try:
        data = json.loads(job["task"])
    except (ValueError, TypeError, KeyError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    agent = job["agent_id"]
    stage = str(data.get("stage") or data.get("action") or "").lower()
    if job["mode"] != "execute":
        return Need("cpu")
    if agent == "alankaar" and str(data.get("action") or stage).lower() in {"finish_pipeline", "render", "short_labels"}:
        return Need("gpu", 3072, 1536)
    if stage in {"gpu_render", "cuda_inference", "blender_render", "nvenc"}:
        return Need("gpu", 4096, 4096 if stage == "cuda_inference" else 2048)
    if stage in {"private_upload", "upload", "publish", "pending_comments", "analytics",
                 "vista_short_publish", "thumbnail_refresh", "visuals", "capture", "narration"}:
        return Need("network")
    if agent == "yatra" and stage == "render":
        return Need("cpu", 4096)
    if agent == "vista":
        # Acquisition precedes inference. Enforce model-specific budgets at
        # the point of use rather than stalling the initial browser phase.
        return Need("cpu")
    if agent in {"chandan", "planexium"} and stage not in {"status", "audit"}:
        return Need("cpu", 3072)
    if agent in {"echo", "fabula", "oculus", "imprimatur", "muse", "scribe",
                 "googlebooks", "applebooks", "kobobooks", "directbooks",
                 "librarybooks", "nookbooks", "herald", "nuntius", "kairos",
                 "peitho", "ares", "raag", "orion", "hestia", "alfa"}:
        return Need("network")
    return Need("cpu")


@dataclass(frozen=True)
class Host:
    ram: int
    cpu: float
    free: int | None
    total: int | None
    temp: int | None
    blender: bool
    sampled: float


def blender_active():
    if render_priority.paused():
        return True
    for proc in psutil.process_iter(["name"]):
        if (proc.info.get("name") or "").lower() in ("blender", "blender.exe"):
            try:
                if any(a in ("-b", "--background") for a in proc.cmdline()[1:]):
                    return True
            except psutil.NoSuchProcess:
                continue
            except (psutil.AccessDenied, OSError):
                return True
    return False


def device():
    """Use the installed NVML driver directly. Never reset or configure the GPU."""
    try:
        import pynvml as nv
        nv.nvmlInit()
        try:
            gpu = nv.nvmlDeviceGetHandleByIndex(0)
            mem = nv.nvmlDeviceGetMemoryInfo(gpu)
            return mem.free >> 20, mem.total >> 20, nv.nvmlDeviceGetTemperature(gpu, nv.NVML_TEMPERATURE_GPU)
        finally:
            nv.nvmlShutdown()
    except Exception:
        return None, None, None


def sample():
    try:
        ram = psutil.virtual_memory().available >> 20
        cpu = psutil.cpu_percent(interval=0.08)
    except (OSError, psutil.Error):
        ram, cpu = 0, 100
    try:
        busy = blender_active()
    except (OSError, psutil.Error):
        busy = True
    return Host(ram, cpu, *device(), busy, time.time())


def hold(need, host, used, reserved_ram, reserved_vram):
    if used[need.pool] >= LIMITS[need.pool]:
        return "pool full"
    if (need.ram or need.vram) and abs(time.time() - host.sampled) > 5:
        return "refresh telemetry"
    if need.vram:
        if host.blender:
            return "Blender priority"
        if host.free is None or host.temp is None or host.total is None:
            return "GPU telemetry unavailable"
        if host.temp >= MAX_TEMP:
            return "GPU temperature"
        if min(host.free, host.total - reserved_vram) < need.vram + VRAM_RESERVE:
            return "VRAM reserve"
    if need.pool == "cpu" and host.ram < RAM_RESERVE:
        return "RAM reserve"
    if need.ram:
        if host.ram < RAM_RESERVE + reserved_ram + need.ram:
            return "RAM reserve"
        if host.cpu >= 85:
            return "CPU load"
    return ""


def capacity():
    try:
        return max(1, int(os.environ.get("ONE_WORKER_MAX_CONCURRENT_JOBS", "6")))
    except ValueError:
        return 6


def install(db):
    db.execute("""CREATE TABLE IF NOT EXISTS one_resources (
        job TEXT PRIMARY KEY, pool TEXT NOT NULL, ram INTEGER NOT NULL,
        vram INTEGER NOT NULL, pid INTEGER NOT NULL, born REAL NOT NULL,
        state TEXT NOT NULL, reason TEXT NOT NULL, changed REAL NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS one_machine (
        id INTEGER PRIMARY KEY CHECK(id=1), snapshot TEXT NOT NULL)""")


def alive(pid, born):
    try:
        return psutil.Process(pid).create_time() == born
    except psutil.NoSuchProcess:
        return False
    except (psutil.Error, OSError):
        return True


def account(db):
    # A watchdog can retire a row while its Python thread is still running.
    # Its reservation survives until the thread returns or the owner dies.
    active = {r["id"]: classify(r) for r in db.execute(
        "SELECT id,agent_id,mode,task FROM jobs WHERE status='running'")}
    for key, pool, ram, vram, pid, born, state, status in db.execute(
        "SELECT r.job,r.pool,r.ram,r.vram,r.pid,r.born,r.state,j.status "
        "FROM one_resources r LEFT JOIN jobs j ON j.id=r.job").fetchall():
        if state == "waiting" and status in ("queued", "reserved"):
            continue
        if state in ("owned", "step") and (status == "running" or alive(pid, born)):
            active[key] = Need(pool, ram, vram)
        elif status != "running" or state != "claimed":
            db.execute("DELETE FROM one_resources WHERE job=?", (key,))
    return active


def store(db, key, need, state, reason=""):
    pid, born = (0, 0) if state == "waiting" else (os.getpid(), psutil.Process().create_time())
    db.execute("""INSERT INTO one_resources VALUES (?,?,?,?,?,?,?,?,?)
        ON CONFLICT(job) DO UPDATE SET pool=excluded.pool,ram=excluded.ram,vram=excluded.vram,
        pid=excluded.pid,born=excluded.born,state=excluded.state,reason=excluded.reason,changed=excluded.changed
        WHERE one_resources.state<>excluded.state OR one_resources.reason<>excluded.reason""",
        (key, need.pool, need.ram, need.vram, pid, born, state, reason, time.time()))


def select(db, candidates, host, *, worker=False):
    """Caller holds BEGIN IMMEDIATE. Oldest eligible job wins across all floors."""
    install(db)
    active = account(db)
    used = Counter(n.pool for n in active.values())
    ram = sum(n.ram for n in active.values())
    vram = sum(n.vram for n in active.values())
    db.execute("INSERT OR REPLACE INTO one_machine VALUES(1,?)", (json.dumps(asdict(host)),))
    full = sum(not k.startswith("step:") for k in active) >= capacity()
    for row in candidates:
        key, need = row["id"], classify(row)
        if key in active:
            continue
        reason = "worker limit" if full else hold(need, host, used, ram, vram)
        if reason:
            store(db, key, need, "waiting", reason)
            continue
        store(db, key, need, "owned" if worker else "claimed")
        return row
    return None

_dispatch = threading.local()


def current_job():
    return getattr(_dispatch, "job_id", "")


def dispatching():
    return bool(getattr(_dispatch, "active", False))


class Ticket:
    """Expose per-job liveness to the existing watchdog, not the pool lifetime."""
    def __init__(self, job_id, target):
        self.job_id = job_id
        self.target = target
        self.done = threading.Event()
        self.thread = None

    def is_alive(self):
        return not self.done.is_set()

    def join(self, timeout=None):
        self.done.wait(timeout)

    def __getattr__(self, key):
        if key.startswith("_vista_") and self.thread is not None and not self.done.is_set():
            return getattr(self.thread, key)
        raise AttributeError(key)


def release(connect, key):
    # A completed target can be awaiting settlement for one worker poll.
    # The running jobs row still counts until settlement.
    with closing(connect()) as db, db:
        db.execute("DELETE FROM one_resources WHERE job=? AND pid=? AND state IN ('owned','step')",
                   (key, os.getpid()))


class Pools:
    """Dedicated bounded daemon pools. No waiting work is preclaimed into them."""
    def __init__(self, connect, limits=None):
        self.connect = connect
        self.queues = {}
        self.threads = []
        for pool, slots in (limits or LIMITS).items():
            inbox = self.queues[pool] = queue.Queue(maxsize=slots)
            for index in range(slots):
                thread = threading.Thread(target=self._work, args=(inbox,),
                                          name=f"one-{pool}-{index}", daemon=True)
                thread.start()
                self.threads.append(thread)

    def claim(self, fn):
        _dispatch.active = True
        try:
            return fn()
        finally:
            _dispatch.active = False

    def submit(self, job, target):
        ticket = Ticket(job["id"], target)
        self.queues[classify(job).pool].put_nowait(ticket)
        return ticket

    def _work(self, inbox):
        thread = threading.current_thread()
        idle = thread.name
        while True:
            work = inbox.get()
            if work is None:
                return
            thread.name = "job-" + work.job_id
            work.thread = thread
            try:
                # Prevent outbox JOB and other context variables leaking into
                # the next floor on a reused thread.
                _dispatch.job_id = work.job_id
                try:
                    Context().run(work.target)
                finally:
                    del _dispatch.job_id
            except BaseException as exc:
                print(f"[resources] {work.job_id}: {type(exc).__name__}", flush=True)
            finally:
                try:
                    release(self.connect, work.job_id)
                except Exception as exc:
                    print(f"[resources] release {work.job_id}: {exc}", flush=True)
                work.done.set()
                work.target = None
                for key in tuple(vars(thread)):
                    if key.startswith("_vista_"):
                        delattr(thread, key)
                thread.name = idle
                inbox.task_done()
                del work


def report(db):
    """Read-only diagnostics, including older workers during deployment."""
    host = sample()
    tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    rows = []
    if "one_resources" in tables:
        rows = [dict(row) for row in db.execute(
            """SELECT r.*,j.agent_id,j.status FROM one_resources r LEFT JOIN jobs j ON j.id=r.job
               WHERE j.status IN ('running','queued','reserved') OR r.state IN ('owned','step')""")]
    running = [dict(r) for r in db.execute("SELECT id,agent_id,mode,task FROM jobs WHERE status='running'")]
    for job in running:
        if not any(row["job"] == job["id"] for row in rows):
            rows.append(dict(job=job["id"], agent_id=job["agent_id"], state="running", status="running",
                             **asdict(classify(job))))
    rows = [row for row in rows if row.get("status") == "running"
            or row["state"] == "waiting" or alive(row["pid"], row["born"])]
    vram = sum(r["vram"] for r in rows if r["state"] != "waiting")
    return dict(host=asdict(host), pools=LIMITS, max_jobs=capacity(), jobs=rows,
                reserved_vram=vram, vram_headroom=VRAM_RESERVE, ram_headroom=RAM_RESERVE,
                available_vram=0 if host.blender or host.free is None or host.temp is None
                or host.temp >= MAX_TEMP or vram else max(0, host.free - VRAM_RESERVE))


@contextmanager
def gpu_step(label, mib, connect=None):
    """For GPU substeps inside mixed jobs. Never wait holding a database lock."""
    if mib <= 0:
        raise ValueError("expected positive MiB")
    if connect is None:
        from .runtime import _connect as connect
    host = sample()
    key = f"step:{label}:{uuid4().hex}"
    need = Need("gpu", 0, mib)
    with closing(connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        install(db)
        values = account(db).values()
        reason = hold(need, host, Counter(n.pool for n in values),
                      sum(n.ram for n in values), sum(n.vram for n in values))
        if not reason:
            store(db, key, need, "step")
    try:
        yield reason
    finally:
        if not reason:
            release(connect, key)


def attest(home: Path, pools):
    import hashlib
    root = home / "resource-workers"
    root.mkdir(parents=True, exist_ok=True)
    path = root / f"{os.getpid()}.json"
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(dict(pid=os.getpid(), started=time.time(), limit=capacity(),
        sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        workers=[t.name for t in pools.threads if t.is_alive()])), encoding="utf-8")
    tmp.replace(path)
