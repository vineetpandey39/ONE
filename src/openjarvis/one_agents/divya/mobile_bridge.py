"""Dedicated Android bridge for Shloka By Shloka Shorts finishing.

The phone is paired once with Android's Wireless debugging.  No Google or
Xiaomi password, screen PIN, or transient pairing code is stored.  Control is
provided by scrcpy UHID devices, which MIUI treats as a physical mouse and
keyboard and therefore does not require Xiaomi's ``USB debugging (Security
settings)`` switch.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
import json
import time
import http.client
from urllib.parse import urlparse
from pathlib import Path
from typing import Callable, Sequence


ADB = Path(os.environ.get(
    "ONE_ANDROID_ADB",
    r"E:\ONE-Suite\tools\android\platform-tools\adb.exe",
))
SCRCPY = Path(os.environ.get(
    "ONE_ANDROID_SCRCPY",
    r"E:\ONE-Suite\tools\android\scrcpy-win64-v5.0.1\scrcpy.exe",
))
EXPECTED_MODEL = "M2007J3SI"
EXPECTED_SERIAL = "9fdb7f8d"
YOUTUBE = "com.google.android.youtube"
STUDIO = "com.google.android.apps.youtube.creator"
WINDOW_TITLE = "ONE Mobile Bridge - Shloka By Shloka"
CONTROL_STATE = Path(os.environ.get('ONE_MOBILE_CONTROL_STATE',
    r'C:\Users\pc\Documents\Codex\one-mobile-bridge\control.json'))

Runner = Callable[[Sequence[str]], subprocess.CompletedProcess[str]]


def _run(args: Sequence[str], *, timeout: int = 20) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(part) for part in args], capture_output=True, text=True,
        timeout=timeout, check=False, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


def _ok(result: subprocess.CompletedProcess[str], action: str) -> str:
    if result.returncode:
        detail = (result.stderr or result.stdout or "unknown error").strip()
        raise RuntimeError(f"{action} failed: {detail}")
    return (result.stdout or "").strip()


def discover(runner: Runner = _run) -> str:
    """Return the current TLS connection endpoint for the paired phone."""
    _ok(runner([str(ADB), "start-server"]), "ADB start")
    # Windows mDNS can temporarily return no records even while the already
    # paired device has a healthy ADB transport. Prefer that live connection,
    # but verify the physical serial before returning it. No cached IP guess.
    devices=runner([str(ADB),'devices','-l'])
    if devices.returncode==0:
        for line in (devices.stdout or '').splitlines():
            fields=line.split()
            if len(fields)<2 or fields[1]!='device':continue
            endpoint=fields[0]
            if not re.fullmatch(r'\d{1,3}(?:\.\d{1,3}){3}:\d+',endpoint):continue
            serial=runner([str(ADB),'-s',endpoint,'shell','getprop','ro.serialno'])
            if serial.returncode==0 and (serial.stdout or '').strip()==EXPECTED_SERIAL:
                return endpoint
    output = _ok(runner([str(ADB), "mdns", "services"]), "ADB mDNS discovery")
    services = re.findall(r"(\S+)\s+_adb-tls-connect\._tcp\s+(\d{1,3}(?:\.\d{1,3}){3}:\d+)", output)
    matches = list(dict.fromkeys(endpoint for name,endpoint in services
                               if name.startswith('adb-'+EXPECTED_SERIAL+'-')))
    if len(matches) != 1:
        raise RuntimeError(f"Expected one paired Shloka phone, found {len(matches)}")
    return matches[0]


def connect(endpoint: str | None = None, runner: Runner = _run) -> str:
    endpoint = endpoint or discover(runner)
    response=runner([str(ADB), "connect", endpoint])
    output=(response.stdout or '').strip()
    if response.returncode or not re.match(r'^(?:already )?connected to\s',output,re.I):
        # Wireless debugging rotates its TLS port. Rediscover the already-paired
        # physical phone instead of treating a job's cached port as authoritative.
        endpoint=discover(runner)
        output=_ok(runner([str(ADB),'connect',endpoint]),'ADB reconnect')
        if not re.match(r'^(?:already )?connected to\s',output,re.I):
            raise RuntimeError('Paired phone is temporarily unavailable; retain the queued job')
    identity = None
    for attempt in range(3):
        result = runner([str(ADB), "-s", endpoint, "shell", "getprop", "ro.product.model"])
        if result.returncode == 0:
            identity = (result.stdout or "").strip()
            break
        if attempt == 2:
            raise RuntimeError('Paired Shloka phone is offline; retain queued work')
        # ADB can report already-connected for a stale/offline transport.
        # Disconnect only this paired endpoint; never kill the shared server.
        runner([str(ADB), 'disconnect', endpoint])
        endpoint = discover(runner)
        _ok(runner([str(ADB), 'connect', endpoint]), 'ADB reconnect')
        time.sleep(.3)
    model = identity or ""
    if model.strip() != EXPECTED_MODEL:
        raise RuntimeError(f"Refusing unexpected Android model: {model.strip()!r}")
    serial=_ok(runner([str(ADB),'-s',endpoint,'shell','getprop','ro.serialno']),'serial read')
    if serial.strip()!=EXPECTED_SERIAL:
        raise RuntimeError('Refusing an Android device other than the paired Shloka phone')
    return endpoint


def control_request(row, *, state_path=CONTROL_STATE):
    """Use the hidden controller; recover rotated ports without PC input.

    A failed mutation is not replayed: the caller must observe the new screen,
    avoiding a duplicate tap on Upload or Publish after an ambiguous disconnect.
    """
    if row.get('action') not in {'status','screenshot','tap','text','key'}:
        raise ValueError('Unsupported phone action')
    def send(command):
        state=json.loads(Path(state_path).read_text())
        url=urlparse(state['url']);conn=http.client.HTTPConnection(url.hostname,url.port,timeout=20)
        try:
            conn.request('POST','/',json.dumps(command),{'Authorization':'Bearer '+state['token'],
                         'Content-Type':'application/json'})
            response=conn.getresponse();data=response.read()
            if response.status!=200:raise RuntimeError('Phone controller disconnected: '+str(response.status))
            return data
        finally:conn.close()
    try:
        if row['action'] not in {'status','screenshot'}:send({'action':'status'})
        return send(row)
    except (OSError,ValueError,KeyError,http.client.HTTPException,RuntimeError):
        launch_control(state_path=state_path)
        if row.get('action') not in {'status','screenshot'}:
            raise RuntimeError('PHONE_RECONNECTED: inspect screen before retrying the action; no tap replayed')
        return send(row)


def status(endpoint: str | None = None, runner: Runner = _run) -> dict:
    endpoint = connect(endpoint, runner)
    packages = _ok(runner([str(ADB), "-s", endpoint, "shell", "pm", "list", "packages"]), "package read")
    timeout = _ok(runner([str(ADB), "-s", endpoint, "shell", "settings", "get", "system", "screen_off_timeout"]), "timeout read")
    android = _ok(runner([str(ADB), "-s", endpoint, "shell", "getprop", "ro.build.version.release"]), "Android read")
    required = {YOUTUBE, STUDIO}
    installed = {line.removeprefix("package:").strip() for line in packages.splitlines()}
    return {
        "status": "READY" if required <= installed else "BLOCKED",
        "endpoint": endpoint,
        "model": EXPECTED_MODEL,
        "android": android,
        "youtube": YOUTUBE in installed,
        "studio": STUDIO in installed,
        "never_sleep": timeout.strip() == "2147483647",
        "control": "scrcpy-uhid-background",
        "credentials_stored": False,
    }


def launch_control(endpoint: str | None = None, runner: Runner = _run, *, state_path=CONTROL_STATE) -> dict:
    state_path=Path(state_path).resolve()
    endpoint = connect(endpoint, runner)
    if not SCRCPY.is_file():
        raise RuntimeError(f"scrcpy missing: {SCRCPY}")
    def healthy():
        try:
            state=json.loads(state_path.read_text())
            if state['endpoint']!=endpoint:return False
            url=urlparse(state['url'])
            conn=http.client.HTTPConnection(url.hostname,url.port,timeout=2)
            conn.request('POST','/',json.dumps({'action':'status'}),{
                'Authorization':'Bearer '+state['token'],'Content-Type':'application/json'})
            response=conn.getresponse();response.read();conn.close()
            return response.status==200
        except (OSError,ValueError,KeyError,http.client.HTTPException):return False
    if healthy():
        return {'status':'CONTROL_READY','endpoint':endpoint,'mode':'BACKGROUND_UHID','desktop_input':False}
    state_path.parent.mkdir(parents=True,exist_ok=True)
    env=os.environ.copy()
    env['PYTHONPATH']=str(Path(__file__).resolve().parents[3])
    subprocess.Popen(
        [sys.executable,'-m','openjarvis.one_agents.divya.mobile_background','serve',
         str(state_path),'--endpoint',endpoint],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0), close_fds=True,env=env,
    )
    for _ in range(30):
        if healthy():return {'status':'CONTROL_READY','endpoint':endpoint,'mode':'BACKGROUND_UHID','desktop_input':False}
        time.sleep(.3)
    raise RuntimeError('Background mobile controller did not become healthy')


def launch_app(package: str, endpoint: str | None = None, runner: Runner = _run) -> dict:
    if package not in {YOUTUBE, STUDIO}:
        raise ValueError("Only the bound YouTube apps may be launched")
    endpoint = connect(endpoint, runner)
    output = _ok(runner([str(ADB), "-s", endpoint, "shell", "monkey", "-p", package, "1"]), "app launch")
    return {"status": "APP_OPENED", "endpoint": endpoint, "package": package, "receipt": output[-200:]}


def push_short(video: Path, endpoint: str | None = None, runner: Runner = _run) -> dict:
    video = Path(video).resolve()
    if not video.is_file() or video.suffix.casefold() != ".mp4":
        raise ValueError("Existing MP4 Short required")
    endpoint = connect(endpoint, runner)
    remote = f"/sdcard/Movies/ShlokaByShloka/{video.name}"
    _ok(runner([str(ADB), "-s", endpoint, "shell", "mkdir", "-p", "/sdcard/Movies/ShlokaByShloka"]), "media folder")
    _ok(runner([str(ADB), "-s", endpoint, "push", str(video), remote]), "Short transfer")
    return {"status": "SHORT_READY_ON_PHONE", "endpoint": endpoint, "local": str(video), "remote": remote}
