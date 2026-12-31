"""ONE local inference admission. No GPU calls, process termination or persistent pause flag."""
from __future__ import annotations

import os
from pathlib import Path
import time

ROOT = Path("E:/Apricot_Turquoise_Production")
REASON = "Blender render active: local inference deferred"
_last_active = float("-inf")


def rendering(name, argv):
    args = [str(a).lower().replace("\\", "/") for a in argv[1:]]
    name = name.lower()
    if name in ("blender", "blender.exe"):
        if any(a in ("-b", "--background") for a in args) and any(
            "/apricot_turquoise_production/" in a or "/floor_13_claude_studio/scene_jobs/" in a
            for a in args
        ):
            return True
        if any(a in ("-f", "-a", "--render-frame", "--render-anim") for a in args):
            return True
        return any(a in ("-b", "--background") for a in args) and any(
            "render" in a or "launch" in a or "moving" in a for a in args if a.endswith(".py"))
    if name not in ("python", "python3", "python.exe", "pythonw.exe", "py.exe"):
        return False
    for arg in args:
        leaf = arg.rsplit("/", 1)[-1]
        if leaf == "verify_batch13.py" and "/floor_13_claude_studio/scene_jobs/" in arg:
            return True
        if leaf in ("render_guarded.py", "remaining28.py", "render_frames.py"):
            return True
        if leaf == "launch.py" and "launch" in args and "/apricot_turquoise_production/" in arg:
            return True
        if leaf == "agent_executor.py" and "--backend" in args and "render" in args:
            return True
    return False


def locked():
    # Never create or change a render lock. An old file without an owner is harmless.
    # Windows byte-range locks reject a competing read even for an empty lock file.
    for path in (ROOT/".floor13-render.lock",
                 Path("F:/Apricot_Turquoise_Production/christmas-review20-face-approved/power-resume.lock")):
        try:
            with path.open('rb', buffering=0) as stream:
                stream.read(1)
        except FileNotFoundError:
            continue
        except OSError:
            return True
    return False


def detect():
    if os.name != "nt":
        return False
    if locked():
        return True
    import psutil
    for p in psutil.process_iter(["name"]):
        name = (p.info.get("name") or "").lower()
        if name not in ("blender.exe", "python.exe", "pythonw.exe", "py.exe"):
            continue
        try:
            argv = p.cmdline()
            if name == 'blender.exe' and any(x in ('-b', '--background') for x in argv):
                # Relative scripts inherit the studio work directory.
                if any('/apricot_turquoise_production/' in x.lower().replace(chr(92), '/') for x in argv):
                    return True
                if rendering(name, argv):
                    return True
                try:
                    if '/apricot_turquoise_production/' in p.cwd().lower().replace(chr(92), '/') + '/':
                        return True
                except (psutil.AccessDenied, OSError):
                    pass
            elif rendering(name, argv):
                return True
        except (psutil.NoSuchProcess, psutil.AccessDenied, OSError):
            continue
    return False


def paused():
    # Cache only a positive answer. The next request after a render starts must check.
    global _last_active
    now = time.monotonic()
    if now - _last_active < 2:
        return True
    if detect():
        _last_active = now
        return True
    return False


def require_available():
    if paused():
        raise LocalDeferred(REASON)


class LocalDeferred(RuntimeError):
    """Temporary capacity constraint, never an approval or a quality verdict."""


def defer_batch(db, rid, batch, now):
    """A skipped local tier is not a repair attempt. Keep unrelated holds and evidence intact."""
    db.executemany(
        "UPDATE obligations SET state='waiting',next_at=?,updated=?,reason=?,attempts=max(0,attempts-1) "
        "WHERE key=? AND state='working'",
        [(now + 60, now, REASON, item['key']) for item in batch])
    db.execute("UPDATE runs SET status='finished',finished=?,output=? WHERE id=? AND status='running'",
               (now, '{"status":"deferred","reason":"render_priority"}', rid))


def unload_resident():
    """Request eviction once at render entry. Only local Ollama, no model downloads or kills."""
    import json
    import urllib.request
    base = 'http://127.0.0.1:11434/api/'
    client = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with client.open(base+'ps', timeout=2) as reply:
        names = [m.get('name') for m in json.load(reply).get('models', [])]
    for name in names:
        if name and name.split(':')[0].lower() in {
            'qwen3.5', 'ministral-3', 'qwen3', 'llama3.1', 'phi4-mini', 'ibm/granite4.1'
        }:
            body = json.dumps(dict(model=name, keep_alive=0, stream=False)).encode()
            req = urllib.request.Request(base+'generate', data=body, headers={'Content-Type':'application/json'})
            with client.open(req, timeout=5):
                pass


def monitor(state):
    """Governor background observer. Eligibility itself is checked synchronously at each call."""
    import json
    next_check = 0.0
    previous = None
    while True:
        try:
            active = paused()
            if active and (active != previous or time.monotonic() >= next_check):
                next_check = time.monotonic() + 30
                if active:
                    try:
                        unload_resident()
                    except (OSError, ValueError) as error:
                        print("Render priority: Ollama eviction unavailable", type(error).__name__, flush=True)
            if active != previous:
                dest = state/'render-priority.json'
                temp = dest.with_suffix('.tmp')
                temp.write_text(json.dumps(dict(pid=os.getpid(), paused=active, changed=time.time())), encoding='utf8')
                temp.replace(dest)
                previous = active
        except Exception as error:
            print("Render priority check:", type(error).__name__, flush=True)
        time.sleep(5)
