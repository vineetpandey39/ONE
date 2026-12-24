"""Dashboard Recover button: run cdp-session-monitor's own --recover for one session."""
import json
import os
import subprocess
import sys
import threading
from datetime import datetime, timezone
from pathlib import Path

MONITOR = Path(__file__).resolve().parents[4] / "cdp-session-monitor" / "cdp_session_monitor.py"
MAX_RUNNING = 3
STUCK_SECONDS = 15 * 60
_running: dict[str, subprocess.Popen] = {}
_lock = threading.Lock()


def _file(data_dir, key):
    return Path(data_dir) / "cdp_recover" / f"{key}.json"


def _read(path):
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def status(data_dir, key, now=None):
    """Last recovery of one session, or None. A runner that died is a failure, not 'running'."""
    value = _read(_file(data_dir, key))
    if not value.get("status"):
        return None
    if value["status"] == "running":
        proc = _running.get(key)
        if proc is not None:
            dead = proc.poll() is not None
            if dead:  # it may have written its result between our read and this poll
                value = _read(_file(data_dir, key)) or value
        else:  # started before a server restart
            now = now or datetime.now(timezone.utc)
            try:
                dead = (now - datetime.fromisoformat(value["started_at"])).total_seconds() > STUCK_SECONDS
            except (KeyError, ValueError, TypeError):
                dead = True
        if dead and value.get("status") == "running":
            value.update(status="failed", detail="Recovery stopped before finishing; try again")
    return {k: value.get(k) for k in ("status", "detail", "started_at", "finished_at")}


def _env(data_dir):
    """start-one.ps1 gives this server an isolated HOME. The monitor needs the owner's own
    profile, where the browser sessions and the robots' leases on them live."""
    env = {**os.environ, "OPENJARVIS_HOME": str(data_dir)}
    owner = env.get("ONE_OWNER_PROFILE")
    if owner:
        drive, tail = os.path.splitdrive(owner)
        env.update(HOME=owner, USERPROFILE=owner, HOMEDRIVE=drive, HOMEPATH=tail)
    return env


def start(data_dir, key, known_keys):
    """-> (http_status, body). Never starts a second run for the same session."""
    if key not in known_keys:
        return 404, {"detail": "Unknown session"}
    with _lock:
        current = status(data_dir, key)
        if current and current["status"] == "running":
            return 409, {"detail": "Recovery is already running for this session"}
        if sum(p.poll() is None for p in _running.values()) >= MAX_RUNNING:
            return 429, {"detail": f"{MAX_RUNNING} recoveries are already running; wait for one to finish"}
        path = _file(data_dir, key)
        path.parent.mkdir(parents=True, exist_ok=True)
        value = {"status": "running", "detail": "", "window": _read(path).get("window"),
                 "started_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(value), encoding="utf-8")
        os.replace(tmp, path)
        try:
            _running[key] = subprocess.Popen(
                [sys.executable, "-W", "ignore", str(MONITOR), "--recover", key],
                cwd=str(MONITOR.parent), env=_env(data_dir),
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError as exc:
            path.write_text(json.dumps({**value, "status": "failed", "detail": type(exc).__name__}), encoding="utf-8")
            return 500, {"detail": "Could not start the recovery"}
    return 202, status(data_dir, key)
