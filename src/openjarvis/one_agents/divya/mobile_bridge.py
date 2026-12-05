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
YOUTUBE = "com.google.android.youtube"
STUDIO = "com.google.android.apps.youtube.creator"
WINDOW_TITLE = "ONE Mobile Bridge - Shloka By Shloka"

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
    output = _ok(runner([str(ADB), "mdns", "services"]), "ADB mDNS discovery")
    matches = re.findall(r"_adb-tls-connect\._tcp\s+(\d{1,3}(?:\.\d{1,3}){3}:\d+)", output)
    if len(matches) != 1:
        raise RuntimeError(f"Expected one paired Shloka phone, found {len(matches)}")
    return matches[0]


def connect(endpoint: str | None = None, runner: Runner = _run) -> str:
    endpoint = endpoint or discover(runner)
    output = _ok(runner([str(ADB), "connect", endpoint]), "ADB connect")
    if "connected" not in output.casefold() and "already" not in output.casefold():
        raise RuntimeError(f"ADB did not confirm connection: {output}")
    model = _ok(runner([str(ADB), "-s", endpoint, "shell", "getprop", "ro.product.model"]), "model read")
    if model.strip() != EXPECTED_MODEL:
        raise RuntimeError(f"Refusing unexpected Android model: {model.strip()!r}")
    return endpoint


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
        "control": "scrcpy-uhid",
        "credentials_stored": False,
    }


def launch_control(endpoint: str | None = None, runner: Runner = _run) -> dict:
    endpoint = connect(endpoint, runner)
    if not SCRCPY.is_file():
        raise RuntimeError(f"scrcpy missing: {SCRCPY}")
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    subprocess.Popen(
        [str(SCRCPY), "--serial", endpoint, "--window-title", WINDOW_TITLE,
         "--no-audio", "--keep-active", "--mouse=uhid", "--keyboard=uhid"],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=flags, close_fds=True,
    )
    return {"status": "CONTROL_STARTED", "endpoint": endpoint, "mode": "UHID", "title": WINDOW_TITLE}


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
