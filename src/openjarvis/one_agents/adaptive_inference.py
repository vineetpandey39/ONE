"""Per-request local inference admission. No lease survives its request."""
from contextlib import contextmanager, closing
from collections import Counter
from uuid import uuid4
import time

from . import resource_governor as gov, vista_resources as vr, render_priority


class ModelCapacity(render_priority.LocalDeferred):
    """Raised before sending a request. Safe to try another eligible model."""


def idle_device():
    """Unknown external GPU load is a reason to stay on CPU."""
    try:
        import pynvml as nv
        nv.nvmlInit()
        try:
            gpu = nv.nvmlDeviceGetHandleByIndex(0)
            # WDDM reports desktop clients in both lists. A compute-only
            # client, active encoder or high utilisation always vetoes GPU.
            compute = {x.pid for x in nv.nvmlDeviceGetComputeRunningProcesses(gpu)}
            graphics = {x.pid for x in nv.nvmlDeviceGetGraphicsRunningProcesses(gpu)}
            return (nv.nvmlDeviceGetUtilizationRates(gpu).gpu < 25
                    and nv.nvmlDeviceGetEncoderUtilization(gpu)[0] == 0
                    and not (compute - graphics))
        finally:
            nv.nvmlShutdown()
    except Exception:
        return False


SMALL = {"ministral-3:3b", "phi4-mini", "ibm/granite4.1:3b"}
LARGE = {"qwen3.5:9b", "qwen3:8b", "llama3.1:8b"}


def budget(model, ctx):
    # MiB. Leave the central 4 GiB OS reserve untouched. Bound offload on
    # 8 GiB GPUs, including vision projector, KV cache and scratch space.
    extra = max(0, (ctx - 4096 + 4095) // 4096)
    if model in SMALL:
        return 5120 + 512 * extra, 4608, 99
    return 10240 + 1024 * max(0, extra - 1), 5120, 12


def wait_for_slot(connect, seconds=150):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        with closing(connect()) as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE name='one_resources'").fetchone():
                return
            rows = db.execute("SELECT pid,born FROM one_resources WHERE state='step' "
                              "AND job LIKE 'step:ollama:%'").fetchall()
        if not any(gov.alive(pid, born) for pid, born in rows):
            return
        time.sleep(2)


def managed():
    return vr.enabled() or bool(gov.current_job())


def unavailable(reason):
    if vr.enabled():
        vr.defer(reason)
    raise render_priority.LocalDeferred("ONE capacity: " + reason)


@contextmanager
def request(body, connect=None):
    if not managed():
        vr.admit(body)
        yield
        return
    vr.check_deadline()
    opts = body["options"]
    ctx = int(opts.get("num_ctx") or 8192)
    model = body["model"].removesuffix(":latest")
    if model not in SMALL | LARGE:
        vr.admit(body)
        opts.update(num_gpu=0)
        yield
        return
    if connect is None:
        from .runtime import _connect as connect
    peak, vram, layers = budget(model, ctx)
    # Shared workers lack VISTA's durable checkpoint retry. Let an already
    # admitted inference finish without replaying a job or holding a DB lock.
    if gov.current_job() and not vr.enabled():
        wait_for_slot(connect)
    host = gov.sample()
    if 8192 < ctx <= 16384 and model in SMALL:
        vram, layers = 5120, 12
    gpu = ((ctx <= 8192 or (ctx <= 16384 and model in SMALL))
           and not host.blender and idle_device())
    job = gov.current_job() or (vr._scope.get() or {}).get("id", "")
    key = f"step:ollama:{job}:{uuid4().hex}"
    with closing(connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        gov.install(db)
        active = gov.account(db)
        if any(k.startswith("step:ollama:") for k in active):
            unavailable("local inference in progress")
        used = Counter(n.pool for k, n in active.items()
                           if k != job or n.pool != "cpu")
        reserved = sum(n.vram for n in active.values())
        ram = sum(n.ram for n in active.values())
        # Full CPU fallback must fit even if the driver declines offloading.
        need = gov.Need("gpu", peak, vram)
        if not gpu or gov.hold(need, host, used, ram, reserved):
            need = gov.Need("cpu", peak)
            reason = gov.hold(need, host, used, ram, reserved)
            if reason == "RAM reserve":
                required = (peak + ram + gov.RAM_RESERVE) / 1024
                prefix = "VISTA" if vr.enabled() else "ONE"
                raise ModelCapacity(f"{prefix} capacity: need {required:g} GiB available RAM, have {host.ram/1024:.1f}")
            if reason:
                unavailable(reason)
        gov.store(db, key, need, "step", model)
    try:
        opts.update(num_ctx=ctx, num_gpu=layers if need.pool == "gpu" else 0,
                    num_thread=2 if host.blender else 3)
        body["keep_alive"] = 0
        print(f"[ONE inference] {job} {model} {need.pool} ctx={ctx} "
              f"ram_free={host.ram} vram_reserved={need.vram}", flush=True)
        yield
    finally:
        gov.release(connect, key)
