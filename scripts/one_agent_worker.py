import importlib
import os
import subprocess
import sys
import time
from pathlib import Path


def ensure_rpds_exports(import_module=importlib.import_module):
    """Recover rpds' public exports when a cache cleanup drops __init__.py.

    ``rpds-py`` keeps its compiled implementation in ``rpds.rpds`` and a
    tiny ``rpds/__init__.py`` re-exports those names.  A partial environment
    cleanup on 2026-11-26 removed only that tiny file while leaving the wheel,
    metadata and compiled extension intact.  Python then treated ``rpds`` as
    an empty namespace package and every jsonschema import failed before a
    scheduled VISTA job could reach its worker.

    Repair the in-process namespace from the installed extension before any
    OpenJarvis import.  This is deterministic, needs no network and fails
    closed if the compiled dependency itself is unavailable.
    """
    root = import_module("rpds")
    if getattr(root, "HashTrieMap", None) is not None:
        return False
    extension = import_module("rpds.rpds")
    exports = tuple(getattr(extension, "__all__", ()))
    for name in exports:
        setattr(root, name, getattr(extension, name))
    if getattr(root, "HashTrieMap", None) is None:
        raise ImportError("rpds compiled extension has no HashTrieMap export")
    root.__all__ = list(exports)
    root.__doc__ = getattr(extension, "__doc__", None)
    return True


# Must run before credentials/runtime import jsonschema (which imports rpds).
ensure_rpds_exports()

REPO_ROOT = Path(__file__).resolve().parents[1]


def committed_revision(repo=REPO_ROOT):
    """Return the checkout revision without treating dirty files as deployed."""
    try:
        return subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True,
            text=True, encoding="utf-8", errors="replace", timeout=10,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


IMPORT_REVISION = committed_revision()

from openjarvis.core.credentials import inject_credentials
from openjarvis.one_agents.runtime import run_worker
from openjarvis.one_agents import runtime as runtime_module
from openjarvis.one_agents.wake import start_wake_listener


def verify_publishing_qc():
    """Exercise the imported guard, not merely a checkout file timestamp."""
    import tempfile
    import zipfile
    from openjarvis.tools.kdp_manuscript_qc import assert_clean_manuscript

    with tempfile.TemporaryDirectory(prefix="one-qc-health-") as directory:
        path = Path(directory) / "probe.docx"
        for text, should_reject in [("Clean title", False), ("&lt;title&gt;Bad&lt;/title&gt;", True)]:
            with zipfile.ZipFile(path, "w") as archive:
                archive.writestr("word/document.xml",
                    '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                    f'<w:body><w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:body></w:document>')
            rejected = False
            try:
                assert_clean_manuscript(path)
            except ValueError:
                rejected = True
            if rejected != should_reject:
                raise RuntimeError("Publishing QC startup probe failed; worker cannot claim jobs")
    return "clean-pass/raw-markup-rejected"



def record_deployment(runtime, revision, *, repo=REPO_ROOT, pid=None):
    """Persist what this interpreter loaded before it can claim production work."""
    import hashlib
    import json
    from datetime import datetime, timezone
    process_id = os.getpid() if pid is None else pid
    files = ["src/openjarvis/one_agents/" + name for name in (
        "runtime.py", "origin_to_ovation.py", "chandan_delivery.py", "chandan_release.py",
        "chandan_scene_review.py", "chandan_render.py", "origin_to_ovation_faceless.py")]
    evidence = {name: hashlib.sha256((repo / name).read_bytes()).hexdigest() for name in files}
    root = runtime._home() / "worker-deployments"
    root.mkdir(parents=True, exist_ok=True)
    target = root / f"{process_id}.json"
    temporary = target.with_suffix(".tmp")
    temporary.write_text(json.dumps({"pid": process_id, "revision": revision,
        "loaded_at": datetime.now(timezone.utc).isoformat(), "source": str(runtime.__file__),
        "source_sha256": evidence, "status": "ready_to_claim"}, indent=2), encoding="utf-8")
    temporary.replace(target)
    return target


def install_revision_gate(runtime, *, started_revision, revision_reader=committed_revision,
                          restart=None, successor=None, retire=None, check_seconds=0.0,
                          on_settled=None):
    """Never let a long-lived worker claim a job with stale committed code.

    A commit made while jobs are running stops new claims, lets the jobs this
    process already owns finish, then replaces the interpreter.  The fresh
    process imports the new checkout before it can claim the next queue row.
    """
    original_claim = runtime.claim_job
    original_finish = runtime._finish_active_job
    original_abandon = runtime._abandon_active_job
    owned = set()
    state = {"checked": 0.0, "revision": started_revision, "successor_started": False}

    def current_revision():
        now = time.monotonic()
        if now - state["checked"] >= check_seconds:
            state["revision"] = revision_reader()
            state["checked"] = now
        return state["revision"]

    def replace_process():
        if restart is not None:
            restart()
            return
        os.execv(sys.executable, [sys.executable, str(Path(__file__).resolve())])

    def start_successor():
        if successor is not None:
            successor()
        else:
            flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
            subprocess.Popen(
                [sys.executable, str(Path(__file__).resolve())],
                cwd=REPO_ROOT,
                close_fds=True,
                creationflags=flags,
            )
        state["successor_started"] = True

    def retire_drained_worker():
        if retire is not None:
            retire()
            return
        # This process owns no work at this point. A successor already loaded
        # the new revision, so exiting cannot interrupt a job or reduce the
        # pre-deployment worker count.
        os._exit(0)

    def claim(job_id=None):
        current = current_revision()
        if started_revision and not current:
            # A failed version read must not authorize a new production claim.
            return None
        changed = bool(started_revision and current and current != started_revision)
        if changed:
            if owned:
                # Never let a long YATRA render freeze unrelated floors after
                # a commit. Start one fresh successor immediately; this old
                # interpreter stops claiming but continues only its owned work.
                # A supplied restart callback is the legacy/unit-test seam: it
                # replaces only after drain unless an explicit successor seam
                # is also supplied. Production has neither callback and uses
                # the immediate detached successor path.
                can_start_successor = successor is not None or restart is None
                if can_start_successor and not state["successor_started"]:
                    print(
                        f"[one-agents] committed revision changed "
                        f"{started_revision[:12]} -> {current[:12]}; "
                        "starting fresh successor while owned work drains",
                        flush=True,
                    )
                    start_successor()
                return None
            if state["successor_started"]:
                retire_drained_worker()
                return None
            print(
                f"[one-agents] committed revision changed "
                f"{started_revision[:12]} -> {current[:12]}; reloading before claim",
                flush=True,
            )
            replace_process()
            return None
        job = original_claim(job_id)
        if job:
            owned.add(job["id"])
        return job

    def finish(job, outcome):
        try:
            result = original_finish(job, outcome)
            if on_settled is not None:
                on_settled(job)
            return result
        finally:
            owned.discard(job["id"])

    def abandon(job):
        try:
            result = original_abandon(job)
            if on_settled is not None:
                on_settled(job)
            return result
        finally:
            owned.discard(job["id"])

    runtime.claim_job = claim
    runtime._finish_active_job = finish
    runtime._abandon_active_job = abandon
    return owned


if __name__ == "__main__":
    started_revision = IMPORT_REVISION
    if not started_revision or committed_revision() != started_revision:
        # Do not label imports from an older checkout with a newer commit.
        raise RuntimeError("Worker revision unknown or changed during import; supervisor must retry")
    qc_evidence = verify_publishing_qc()
    print(
        f"[one-agents] runtime source={runtime_module.__file__} "
        f"agents={len(runtime_module.AGENTS)} marker_v=publishing-research-v3 "
        f"revision={started_revision[:12]} publishing_qc={qc_evidence}",
        flush=True,
    )
    # The worker is a separate OS process from the API server and does not
    # inherit credentials.toml-derived env vars from it. Without this, the
    # worker only sees whatever happens to already be in the parent shell's
    # environment, which is why tool calls (image_generate, leonardo_video_
    # generate, etc.) would intermittently see stale/missing API keys even
    # right after saving a fresh one via the Credential Wallet UI.
    inject_credentials()
    start_wake_listener()
    from sonia_outlier_report import refresh_after_job
    from sonia_checkpoint_monitor import start_monitor

    start_monitor(runtime_module._home() / "agent_outputs")
    install_revision_gate(runtime_module, started_revision=started_revision, on_settled=refresh_after_job)
    record_deployment(runtime_module, started_revision)
    run_worker()
