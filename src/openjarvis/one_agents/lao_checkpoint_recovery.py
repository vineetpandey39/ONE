"""Bounded LAO engine deployment and durable failed-preproduction recovery.

Never creates a fresh process or replays paid narration. Unknown retry outcomes
remain pending for reconciliation rather than issuing a second POST.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ENGINE_REPO = Path(r"C:\Users\pc\Documents\LAO\chatgpt-stream-repair")
WORKER_ROOT = Path(os.environ.get("LAO_WORKER_ROOT") or r"E:\ONE-Suite\lao-robot\worker")


def _activate_engine_support() -> None:
    """Atomically restore reviewed sibling modules required by workflow_engine."""
    source = ENGINE_REPO / "obs_ws.py"
    target = WORKER_ROOT / "obs_ws.py"
    if not source.is_file():
        raise RuntimeError("Reviewed LAO OBS support module is missing")
    payload = source.read_bytes()
    compile(payload, str(source), "exec")
    if target.is_file() and target.read_bytes() == payload:
        return
    if target.is_file():
        current = target.read_bytes()
        backup = target.with_name("obs_ws.backup-" + hashlib.sha256(current).hexdigest()[:16] + ".py")
        if not backup.exists():
            backup.write_bytes(current)
    fd, temporary = tempfile.mkstemp(prefix="obs-ws-deploy-", suffix=".py", dir=WORKER_ROOT)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, target)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def client():
    from openjarvis.tools.lao_orchestrator import _LaoClient, DEFAULT_LAO_BASE_URL
    result = _LaoClient(os.environ.get("LAO_BASE_URL", DEFAULT_LAO_BASE_URL),
                        os.environ.get("LAO_EMAIL", "admin@example.com"),
                        os.environ.get("LAO_PASSWORD", "ChangeMe123!"), 30)
    result.login()
    return result


_V10_REEL_VARS = (
    "frame_1_path", "frame_2_path", "frame_3_path", "frame_4_path", "frame_5_path",
    "video_1_prompt", "video_2_prompt", "video_3_prompt", "video_4_prompt", "video_5_prompt",
    "voiceover_script",
)


def checkpoint_of(job):
    checkpoint = (job.get("output_result") or {}).get("__resume_checkpoint__")
    if not isinstance(checkpoint, dict):
        raise RuntimeError("LAO recovery requires an existing saved checkpoint; fresh start forbidden")
    if not isinstance(checkpoint.get("step_index"), int) or checkpoint["step_index"] < 1:
        raise RuntimeError("LAO checkpoint has no safe completed step")
    variables = checkpoint.get("vars") or {}
    has_yatra_script = bool(variables.get("yatra_script_response") and variables.get("yatra_packaging_response"))
    has_v10_reel = all(variables.get(name) for name in _V10_REEL_VARS)
    if not has_yatra_script and not has_v10_reel:
        raise RuntimeError(
            "Saved YATRA script/packaging or V10 reel frames/video/narration missing; refuse regeneration"
        )
    return checkpoint


def evidence_for(external_job):
    job = client().get(f"/jobs/{external_job}")
    checkpoint = checkpoint_of(job)
    browser_context = checkpoint.get("browser_context") or {}
    # Never expose credential variables or complete input_args to a model.
    return {"lao_error": str(job.get("error_message") or "")[:4000],
            "lao_status": job.get("status"),
            "resume_step": checkpoint["step_index"],
            "saved_script_present": True,
            "conversation_url": browser_context.get("conversation_url", ""),
            "assistant_response_shape": _assistant_response_shape(browser_context)}


def _assistant_response_shape(browser_context: dict) -> list[dict]:
    """Return bounded DOM structure evidence, never the full production reply."""
    endpoint = str(browser_context.get("browser_cdp_url") or "")
    conversation = str(browser_context.get("conversation_url") or "")
    if not endpoint.startswith("http://127.0.0.1:") or not conversation.startswith("https://chatgpt.com/c/"):
        return []
    selectors = (
        "[data-markdown-text-style='assistant-message']",
        "div:has(> [data-conversation-role='assistant'])",
        "[data-message-author-role='assistant']",
    )
    try:
        from playwright.sync_api import sync_playwright
        manager = sync_playwright().start()
        try:
            browser = manager.chromium.connect_over_cdp(endpoint)
            pages = [page for context in browser.contexts for page in context.pages
                     if page.url == conversation]
            if len(pages) != 1:
                return [{"error": "checkpoint conversation page not uniquely attached"}]
            page = pages[0]
            result = []
            marker = "===SCENE_PLAN_START==="
            for selector in selectors:
                elements = page.locator(selector)
                count = elements.count()
                text = elements.nth(count - 1).inner_text(timeout=5000) if count else ""
                prefix = " ".join(str(text or "").split())[:240]
                result.append({"selector": selector, "count": count,
                               "latest_prefix": prefix,
                               "scene_marker_index": str(text or "").find(marker)})
            return result
        finally:
            # Stopping Playwright disconnects this diagnostic client. Do not
            # call browser.close(), which could terminate the owned session.
            manager.stop()
    except Exception as exc:  # evidence enrichment must never block repair
        return [{"error": f"{type(exc).__name__}: {str(exc)[:180]}"}]


def _overlay_reviewed_engine_patch(current: bytes, base_revision: str,
                                   repair_revision: str) -> bytes:
    """Layer only the reviewed repair delta onto the live engine and retest it.

    The worker can legitimately contain a newer, previously deployed composite
    than the engine repository's checkout. Replacing it with the repair branch
    would regress those live fixes. A clean three-way-like patch application
    preserves the live bytes; the repair commit's complete test suite then runs
    against the combined candidate before it can be deployed.
    """
    patch = subprocess.run(
        ["git", "diff", "--binary", base_revision, repair_revision, "--", "workflow_engine.py"],
        cwd=ENGINE_REPO, capture_output=True, check=True,
    ).stdout
    if not patch:
        raise RuntimeError("Reviewed engine repair contains no workflow_engine.py change")
    with tempfile.TemporaryDirectory(prefix="lao-engine-overlay-") as temporary:
        root = Path(temporary)
        candidate_path = root / "workflow_engine.py"
        candidate_path.write_bytes(current)
        applied = subprocess.run(
            ["git", "apply", "--whitespace=nowarn", "-"], cwd=root,
            input=patch, capture_output=True,
        )
        if applied.returncode:
            raise RuntimeError("Reviewed engine repair does not apply cleanly to the live engine")
        candidate = candidate_path.read_bytes()
        compile(candidate, str(candidate_path), "exec")

        checkout = root / "review"
        added = subprocess.run(
            ["git", "worktree", "add", "--detach", str(checkout), repair_revision],
            cwd=ENGINE_REPO, capture_output=True, text=True,
        )
        if added.returncode:
            raise RuntimeError("Could not create isolated live-overlay verification checkout")
        try:
            (checkout / "workflow_engine.py").write_bytes(candidate)
            tested = subprocess.run(
                [sys.executable, "-m", "unittest", "discover", "-v"], cwd=checkout,
                capture_output=True, text=True, timeout=900,
            )
            if tested.returncode:
                detail = (tested.stdout + "\n" + tested.stderr)[-2000:]
                raise RuntimeError(f"Live-overlay engine tests failed: {detail}")
        finally:
            subprocess.run(
                ["git", "worktree", "remove", "--force", str(checkout)], cwd=ENGINE_REPO,
                capture_output=True, text=True,
            )
        return candidate


def activate_engine(*, revision: str = ""):
    """Deploy a committed engine only onto a known ancestor, atomically.

    Agent bootstrap is installed/reloaded by safe maintenance once. Subsequent
    jobs import the new engine at the job boundary, without global restarts.
    """
    source = ENGINE_REPO / "workflow_engine.py"
    target = WORKER_ROOT / "workflow_engine.py"
    bootstrap = (WORKER_ROOT / "agent.py").read_text(encoding="utf-8")
    if "importlib.reload(engine_module).WorkflowEngine" not in bootstrap:
        raise RuntimeError("LAO job-boundary loader not deployed; safe maintenance required")
    if revision:
        resolved = subprocess.run(
            ["git", "rev-parse", "--verify", f"{revision}^{{commit}}"], cwd=ENGINE_REPO,
            capture_output=True, text=True, check=True,
        ).stdout.strip()
        head = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=ENGINE_REPO,
            capture_output=True, text=True, check=True,
        ).stdout.strip()
        ancestor = subprocess.run(
            ["git", "merge-base", "--is-ancestor", head, resolved], cwd=ENGINE_REPO,
            capture_output=True,
        )
        if ancestor.returncode:
            raise RuntimeError("Reviewed engine repair is not based on the current repository HEAD")
        patch_base = head
        if resolved == head:
            # Normal operator flow is test -> commit -> deploy that commit. In
            # that case HEAD already names the repair, so HEAD..revision is an
            # empty delta. Layer only the reviewed tip commit onto a divergent
            # live composite; never overwrite the composite wholesale.
            parent = subprocess.run(
                ["git", "rev-parse", "--verify", f"{resolved}^{{commit}}^"],
                cwd=ENGINE_REPO, capture_output=True, text=True,
            )
            if parent.returncode:
                raise RuntimeError("Current-HEAD engine repair has no parent commit to review")
            patch_base = parent.stdout.strip()
        reviewed = subprocess.run(
            ["git", "show", f"{resolved}:workflow_engine.py"], cwd=ENGINE_REPO,
            capture_output=True, check=True,
        ).stdout
        base = subprocess.run(
            ["git", "show", f"{patch_base}:workflow_engine.py"], cwd=ENGINE_REPO,
            capture_output=True, check=True,
        ).stdout
        current = target.read_bytes()
        current_normalized = current.replace(b"\r\n", b"\n")
        if current_normalized == base.replace(b"\r\n", b"\n"):
            expected = reviewed
            source_label = f"{resolved}:workflow_engine.py"
        else:
            lineage = subprocess.run(
                ["git", "rev-list", "--ancestry-path", f"{patch_base}..{resolved}"],
                cwd=ENGINE_REPO, capture_output=True, text=True, check=True,
            ).stdout.splitlines()
            preserved = any(
                subprocess.run(
                    ["git", "show", f"{item}:workflow_engine.py"], cwd=ENGINE_REPO,
                    capture_output=True, check=True,
                ).stdout.replace(b"\r\n", b"\n") == current_normalized
                for item in lineage
            )
            if preserved:
                expected = reviewed
                source_label = f"{resolved}:workflow_engine.py (preserved live baseline)"
            else:
                expected = _overlay_reviewed_engine_patch(current, patch_base, resolved)
                source_label = f"live engine + reviewed delta {patch_base[:12]}..{resolved[:12]}"
    else:
        status = subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"],
                                cwd=ENGINE_REPO, capture_output=True, text=True, check=True)
        if status.stdout.strip():
            raise RuntimeError("LAO engine has uncommitted changes; deployment refused")
        expected = source.read_bytes()
        source_label = str(source)
    compile(expected, source_label, "exec")
    current = target.read_bytes()
    if current == expected:
        _activate_engine_support()
        return hashlib.sha256(expected).hexdigest()
    revisions = subprocess.run(["git", "log", "--all", "--format=%H", "--", "workflow_engine.py"],
                               cwd=ENGINE_REPO, capture_output=True, text=True, check=True).stdout.splitlines()
    known = any(subprocess.run(["git", "show", f"{rev}:workflow_engine.py"],
                              cwd=ENGINE_REPO, capture_output=True, check=True).stdout.replace(b"\r\n", b"\n")
                == current.replace(b"\r\n", b"\n") for rev in revisions)
    if not known and not revision:
        raise RuntimeError("Live LAO engine diverged from reviewed history; refuse overwrite")
    backup = target.with_name("workflow_engine.backup-" + hashlib.sha256(current).hexdigest()[:16] + ".py")
    if not backup.exists():
        backup.write_bytes(current)
    fd, temporary = tempfile.mkstemp(prefix="engine-deploy-", suffix=".py", dir=WORKER_ROOT)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(expected)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, target)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    _activate_engine_support()
    return hashlib.sha256(target.read_bytes()).hexdigest()


def _check_browser_open_failure(api, parent, previous, payload):
    """Prove that retrying the original inputs will not repeat generation."""
    if (previous.get("agent_id") == "muse"
            and payload.get("brand") == "imagineindia"
            and payload.get("creative_bible") == "V10"):
        _check_v10_preflight_failure(api, parent, previous)
        return
    if (previous.get("agent_id") != "fabula" or previous.get("status") != "failed"
            or payload.get("brand") != "sonia_travel_vlogs" or payload.get("stage")
            or parent.get("status") != "Failed" or parent.get("output_result")):
        raise RuntimeError("Expected failed Sonia FABULA browser-open attempt with no outputs")
    process = api.get(f"/processes/{parent['process_id']}")
    if process.get("name") != "Sonia YATRA - Preproduction" or not process.get("enabled"):
        raise RuntimeError("Original LAO preproduction process is unavailable")
    logs = api.get(f"/jobs/{parent['id']}/logs")
    messages = [str(entry.get("message") or "") for entry in logs]
    steps = [message for message in messages if re.match(r"Step \d+:", message)]
    if (steps != ["Step 1: open_browser {}"]
            or not any(message.startswith("Step 1 failed: BrowserType.connect_over_cdp: Timeout")
                       for message in messages)
            or api.get(f"/jobs/{parent['id']}/artifacts")):
        raise RuntimeError("LAO logs or artifacts do not support a pre-generation browser retry")


def _check_v10_preflight_failure(api, parent, previous):
    """Allow only a failed read-only Leonardo preflight before any media work."""
    if (previous.get("status") not in {"blocked", "failed"}
            or parent.get("status") != "Failed" or parent.get("output_result")):
        raise RuntimeError("Expected failed V10 preflight with no saved outputs")
    process = api.get(f"/processes/{parent['process_id']}")
    if (process.get("name") != "ImagineIndia Reel - Twice Daily Production"
            or not process.get("enabled")):
        raise RuntimeError("Original V10 production process is unavailable")
    logs = api.get(f"/jobs/{parent['id']}/logs")
    messages = [str(entry.get("message") or "") for entry in logs]
    steps = [re.match(r"Step (\d+): (\w+)", message).groups()
             for message in messages if re.match(r"Step (\d+): (\w+)", message)]
    artifacts = api.get(f"/jobs/{parent['id']}/artifacts")
    if (steps != [("1", "open_browser"), ("2", "get_credential"),
                  ("3", "leonardo_capacity_preflight")]
            or not any((message.startswith("Step 3 failed: Page.goto: Timeout")
                        and "https://app.leonardo.ai/auth/login" in message)
                       or message.startswith("Step 3 failed: Page.screenshot: Timeout")
                       for message in messages)
            or any(artifact.get("artifact_type") != "screenshot" for artifact in artifacts)):
        raise RuntimeError("LAO logs or artifacts do not support a V10 pre-generation browser retry")


def _complete_yatra_scene_checkpoint(parent, checkpoint, scene):
    """Attach the reviewed final scene to the preserved reconciliation prefix."""
    variables = checkpoint["vars"]
    recovery = variables.get("__scene_plan_recovery__") or {}
    scenes = recovery.get("scenes") or {}
    expected = recovery.get("expected_scene_count")
    if (parent.get("status") != "Failed"
            or recovery.get("target") != "yatra_reconciled_scene_response"
            or not isinstance(expected, int) or expected < 2
            or set(scenes) != {str(i) for i in range(1, expected)}
            or recovery.get("end_received")
            or not variables.get("yatra_scene_response")):
        raise RuntimeError("Expected a failed YATRA reconciliation with only its final scene missing")
    headers = re.findall(r"(?im)^\s*scene_(\d+):", scene)
    if (headers != [f"{expected:02d}"] or not scene.startswith(f"scene_{expected:02d}:\n")
            or "===" in scene):
        raise RuntimeError("Reviewed scene must contain only the missing final scene")
    return {**checkpoint, "vars": {**variables, "__scene_plan_recovery__": {
        **recovery, "scenes": {**scenes, str(expected): scene}, "end_received": True,
    }}}


def resume_failed(connect, previous, *, reviewed_conversation_url="", resume_user_stopped=False,
                  retry_browser_open=False, reviewed_final_scene=""):
    """Retry the existing LAO checkpoint once and attach ONE to its successor."""
    from openjarvis.one_agents.floor_watch import _enqueue_collection
    payload = json.loads(previous.get("task") or "{}")
    if payload.get("stage") == "narration":
        raise RuntimeError("This recovery path cannot regenerate narration")
    external = str(previous.get("external_job") or "")
    if not external:
        raise RuntimeError("No external checkpoint to resume")
    api = client()
    parent = api.get(f"/jobs/{external}")
    if reviewed_final_scene and (reviewed_conversation_url or resume_user_stopped or retry_browser_open
                                 or previous.get("agent_id") != "fabula" or previous.get("status") != "failed"
                                 or payload.get("brand") != "sonia_travel_vlogs"):
        raise RuntimeError("Reviewed final scene requires the original failed FABULA preproduction")
    if reviewed_final_scene:
        process = api.get(f"/processes/{parent['process_id']}")
        if process.get("name") != "Sonia YATRA - Preproduction" or not process.get("enabled"):
            raise RuntimeError("Reviewed final scene requires the enabled YATRA preproduction process")
    if retry_browser_open:
        if reviewed_conversation_url or resume_user_stopped:
            raise RuntimeError("Browser-open retry requires the original failed job and inputs")
        _check_browser_open_failure(api, parent, previous, payload)
        checkpoint = None
    else:
        checkpoint = checkpoint_of(parent)
    if reviewed_conversation_url and not re.fullmatch(r"https://chatgpt\.com/c/[A-Za-z0-9_-]{8,}", reviewed_conversation_url):
        raise RuntimeError("Reviewed recovery URL must identify a ChatGPT conversation")
    root = Path(os.environ.get("OPENJARVIS_HOME", Path.home() / ".openjarvis")) / "lao_recovery"
    root.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha256(external.encode()).hexdigest()
    receipt = root / (key + ".json")
    lock = root / (key + ".lock")
    if not receipt.exists():
        allowed_terminal = {"Failed", "Stopped"} if resume_user_stopped else {"Failed"}
        if parent.get("status") not in allowed_terminal:
            raise RuntimeError("External job is not failed; refuse duplicate retry")
        active = [j for j in api.list_jobs("production")
                  if j.get("process_id") == parent.get("process_id")
                  and j.get("status") in {"Pending", "Assigned", "Running"}]
        if active:
            raise RuntimeError("LAO production already active; recovery deferred")
        if reviewed_final_scene:
            checkpoint = _complete_yatra_scene_checkpoint(parent, checkpoint, reviewed_final_scene)
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.close(fd)
        except FileExistsError:
            raise RuntimeError("Earlier LAO retry outcome needs reconciliation; no duplicate POST")
        if reviewed_final_scene:
            inputs = {**(parent.get("input_args") or {}), "__resume_checkpoint__": checkpoint}
            successor = api.post("/jobs", {"process_id": parent["process_id"], "input_args": inputs})
        elif reviewed_conversation_url:
            # Legacy checkpoints predate browser provenance. A human-reviewed
            # exact conversation may enrich it, never change saved vars/step.
            enriched = {**checkpoint, "browser_context": {
                **(checkpoint.get("browser_context") or {}),
                "conversation_url": reviewed_conversation_url}}
            inputs = {**(parent.get("input_args") or {}), "__resume_checkpoint__": enriched}
            successor = api.post("/jobs", {"process_id": parent["process_id"], "input_args": inputs})
        else:
            successor = api.post(f"/jobs/{external}/retry", {})
        successor_id = successor.get("id")
        if not successor_id or successor_id == external:
            raise RuntimeError("LAO retry returned no distinct successor; reconciliation required")
        receipt.write_text(json.dumps({"parent": external, "successor": successor_id}), encoding="utf-8")
    successor_id = json.loads(receipt.read_text(encoding="utf-8"))["successor"]
    with connect() as db:
        existing = db.execute("SELECT id FROM jobs WHERE external_job=? AND id!=? LIMIT 1",
                              (successor_id, previous["id"])).fetchone()
    if existing:
        return f"saved LAO successor already attached to {existing['id']}"
    return _enqueue_collection(connect, previous["id"], successor_id)
