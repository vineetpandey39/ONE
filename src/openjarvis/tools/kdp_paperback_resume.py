"""Fail-closed browser gates for resuming a saved KDP paperback."""

from contextlib import closing
from datetime import datetime, timezone
from decimal import Decimal
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

from playwright.sync_api import expect

from openjarvis.tools.kdp_browser_publisher import (
    _AI_VALUES, _read_assigned_isbn, _refuse_if_challenged, close_session, open_session,
)
from openjarvis.tools.kdp_print_checkpoint import digest

_DISCLOSURE_FIELDS = {"text": "Texts", "images": "Images", "translations": "Translations"}
_TOOL_PROMPTS = {"text": "ChatGPT", "images": "DALL-E", "translations": "Google Translate"}


def approved_recovery(approval_id: str, task: dict) -> dict:
    from openjarvis.tools.approval_store import ApprovalStore, STATUS_APPROVED

    action = ApprovalStore().get_action(approval_id)
    if (action is None or action.status != STATUS_APPROVED
            or action.action_type != "kdp_paperback_submission"
            or datetime.fromisoformat(action.expires_at) <= datetime.now(timezone.utc)):
        raise PermissionError("Expected an approved current KDP paperback submission")
    payload = action.payload
    if (payload.get("format") != "paperback" or task.get("format") != "paperback"
            or any(payload.get(field) != task.get(field) or not task.get(field)
                   for field in ("run_dir", "scribe_job_id", "ebook_asin"))):
        raise PermissionError("Paperback approval does not cover the existing print task")
    require_disclosure(payload.get("disclosure_levels", {}), payload.get("disclosure_labels", {}))
    return payload


def reserve_failed_submission(job_id: str) -> dict:
    """Reserve the same failed child once an offline repair has been tested."""
    from openjarvis.one_agents import runtime
    from openjarvis.one_agents.helios_repair_coordination import external_repair_guard

    job = runtime.get_job(job_id)
    if not job or job["agent_id"] != "imprimatur" or job["status"] != "failed":
        raise ValueError("Expected the exact failed IMPRIMATUR submission job")
    task = json.loads(job["task"])
    if task.get("phase") != "resume_paperback_submission":
        raise ValueError("Job is outside paperback submission recovery")
    approved = approved_recovery(task["approval_id"], task)
    base = Path(task["run_dir"]) / "paperback"
    draft = approved["draft_id"]
    if any((base / f"{prefix}-{draft}.json").exists()
           for prefix in ("kdp-submission", "kdp-submission-attempt")):
        raise RuntimeError("An earlier publish click requires remote reconciliation")
    with external_repair_guard(runtime._connect, job), closing(runtime._connect()) as db, db:
        updated = db.execute(
            "UPDATE jobs SET status='reserved', error='', updated_at=?, "
            "resume_count=COALESCE(resume_count,0)+1 WHERE id=? AND status='failed'",
            (runtime._now(), job_id),
        )
        if updated.rowcount != 1:
            raise RuntimeError("The previous job changed during reservation")
    runtime._publishing_event(
        job, agent="IMPRIMATUR", event_type="paperback_retry_reserved", stage="print_format",
        summary="Same paperback job reserved after browser checkpoint repair",
        details={"previous_error": job["error"], "approval_id": task["approval_id"]}, status="waiting",
    )
    return runtime.get_job(job_id)


def require_step(page, draft_id: str, title: str, step: str) -> None:
    current = urlsplit(page.url)
    if (current.scheme != "https" or current.netloc != "kdp.amazon.com"
            or current.path != f"/en_US/print-setup/paperback/{draft_id}/{step}"):
        raise RuntimeError(f"Could not verify the expected KDP paperback {step} page")
    page.get_by_text(title, exact=True).first.wait_for(state="visible", timeout=15000)


def require_us_price(page, approved_usd: Decimal) -> tuple[Decimal, Decimal]:
    """Read the primary Amazon.com row before entering an approved price."""
    text = page.locator("body").inner_text()
    row = re.search(
        r"Amazon\.com\s*\(Primary Marketplace\)\s*\$\s*USD\s*"
        r"Min\. \$(\d+\.\d{2}), Max\. \$(\d+\.\d{2})\s*\$(\d+\.\d{2})",
        text,
    )
    if row is None:
        raise RuntimeError("Could not read the Amazon.com paperback limits and print cost")
    minimum, maximum, cost = map(Decimal, row.groups())
    if not approved_usd.is_finite() or not minimum <= approved_usd <= maximum:
        raise ValueError(
            f"KDP Amazon.com paperback price {approved_usd} USD is outside "
            f"{minimum}–{maximum} USD; print cost {cost} USD"
        )
    return minimum, cost


def require_saved_uploads(page, isbn: str, interior_name: str, cover_name: str) -> None:
    page.get_by_text(f"ISBN: {isbn}", exact=False).first.wait_for(
        state="visible", timeout=15000
    )
    if _read_assigned_isbn(page, require_free_confirmation=True) != isbn:
        raise RuntimeError("The saved paperback ISBN does not match the checkpoint")
    text = page.locator("body").inner_text()
    if (f'Manuscript "{interior_name}" uploaded successfully!' not in text
            or f'Cover "{cover_name}" uploaded successfully!' not in text):
        raise RuntimeError("KDP does not show both checkpoint PDF uploads")


def require_disclosure(levels: dict[str, str], labels: dict[str, str]) -> None:
    if labels.keys() != levels.keys() or levels.keys() != _AI_VALUES.keys() or any(
        levels[kind] not in values or not labels[kind] or labels[kind] == "Select"
        for kind, values in _AI_VALUES.items()
    ):
        raise ValueError("The paperback requires all three title-specific AI disclosures")


def apply_declared_details(page, packet):
    """Only reuse explicit, checksum-bound answers for the same edition."""
    if set(getattr(packet, "ai_levels", {})) != set(_AI_VALUES):
        return False
    if digest(packet.metadata_path) != packet.checksums["metadata"]:
        raise ValueError("KDP metadata changed after validation")
    metadata = json.loads(Path(packet.metadata_path).read_text(encoding="utf-8"))
    declaration = metadata.get("ai_disclosure") or {}
    labels = declaration.get("paperback_labels")
    tools = declaration.get("paperback_tools")
    if not labels or not tools:
        return False
    for kind, used in (("text", packet.ai_generated_text), ("images", packet.ai_generated_images)):
        if (packet.ai_levels[kind] != "NONE") != used:
            raise ValueError("Inconsistent title-specific AI declaration")
    set_disclosure_levels(page, packet.ai_levels, labels)
    set_disclosure_tools(page, packet.ai_levels, tools)
    return True


def set_disclosure_levels(page, levels: dict[str, str], labels: dict[str, str]) -> None:
    """Require explicit title-specific answers and verify every control."""
    require_disclosure(levels, labels)
    uses_ai = any(level != "NONE" for level in levels.values())
    answer = "yes" if uses_ai else "no"
    radio = page.locator(f'input[name="has-ai-content"][value="{answer}"]')
    radio.check(timeout=10000)
    expect(radio).to_be_checked()
    if not uses_ai:
        return
    controls = {
        kind: page.locator("p[mdn-text]").filter(has_text=re.compile(f"^{field}$"))
        .locator("xpath=..").locator("[role=combobox]")
        for kind, field in _DISCLOSURE_FIELDS.items()
    }
    if any(control.count() != 1 for control in controls.values()):
        raise RuntimeError("Could not identify all three paperback AI disclosure controls")
    for kind, control in controls.items():
        expect(control).to_be_visible()
        value = control.locator("[mdn-select-value]")
        if value.inner_text().strip() != labels[kind]:
            control.press("ArrowDown", timeout=5000)
            # React opens the menu asynchronously; a second click hits its overlay.
            expect(control).to_have_attribute("aria-expanded", "true", timeout=10000)
            listbox_id = control.get_attribute("aria-controls")
            if not listbox_id or not re.fullmatch(r"[\w-]+", listbox_id):
                raise RuntimeError(f"KDP did not expose the paperback AI {kind} option list")
            page.locator(f"[role=listbox][id='{listbox_id}']").get_by_role(
                "option", name=labels[kind], exact=True
            ).click(timeout=10000)
        if value.inner_text().strip() != labels[kind]:
            raise RuntimeError(f"KDP did not retain the paperback AI {kind} disclosure")


def wait_for_reviewed_preview(page, preview: dict) -> None:
    # Preview assets can keep the load event pending after the UI is visible.
    expected = urlsplit(preview["url"])

    def matches_reviewed_proof(url: str) -> bool:
        current = urlsplit(url)
        return (
            current.scheme == expected.scheme == "https"
            and current.netloc == expected.netloc == "kdp.amazon.com"
            and current.path == expected.path
        )

    page.wait_for_url(matches_reviewed_proof, wait_until="domcontentloaded", timeout=60000)
    _refuse_if_challenged(page)
    page.get_by_text("Print Previewer", exact=True).first.wait_for(
        state="visible", timeout=60000
    )
    for notice in preview["required_notices"]:
        page.get_by_text(notice, exact=False).first.wait_for(
            state="visible", timeout=15000
        )
    if preview.get("pages"):
        expect(page.locator("body")).to_contain_text(
            re.compile(r"/\s*" + str(int(preview["pages"])) + r"\b"), timeout=45000
        )
    proof_text = page.locator("body").inner_text()
    if re.search(r"(?im)^\s*(?:error|\d+\s+errors?)\s*$", proof_text):
        raise RuntimeError("KDP reports print errors; review corrected proof before approval")
    if preview.get("pages") and not re.search(r"/\s*" + str(int(preview["pages"])) + r"\b", proof_text):
        raise RuntimeError("KDP page count no longer matches the reviewed proof")


def set_disclosure_tools(page, levels: dict, tools: dict) -> None:
    required = {kind for kind, level in levels.items() if level != "NONE"}
    if tools.keys() != required or any(not isinstance(tool, str) or not tool.strip() for tool in tools.values()):
        raise ValueError("Title-specific generation tools are required for every AI-generated category")
    for kind, tool in tools.items():
        field = page.get_by_placeholder(f"e.g. {_TOOL_PROMPTS[kind]}", exact=True)
        field.fill(tool, timeout=10000)
        expect(field).to_have_value(tool)


def submit_reviewed_paperback(packet, approved: dict) -> dict:
    """Resume at pricing after KDP preview and disclosure review were saved."""
    base = Path(packet.run_dir) / "paperback"
    draft_id = approved["draft_id"]
    if not re.fullmatch(r"[A-Z0-9]+", draft_id):
        raise ValueError("Invalid KDP paperback draft ID")
    print_files = {name: digest(base / name) for name in ("interior_print.pdf", "cover_wrap_print.pdf")}
    if print_files != approved["print_files"]:
        raise ValueError("Approved paperback PDFs changed")
    checkpoint = json.loads((base / "print_checkpoint.json").read_text(encoding="utf-8"))
    preflight = json.loads((base / "preflight.json").read_text(encoding="utf-8"))
    if (checkpoint["outputs"] != {str(base / name): hash_ for name, hash_ in print_files.items()}
            or any(digest(path) != hash_ for path, hash_ in checkpoint["inputs"].items())
            or preflight["ready"] is not True or preflight["errors"]):
        raise ValueError("The existing print checkpoint no longer passes preflight")
    price = Decimal(str(approved["price_usd"]))
    if price != price.quantize(Decimal("0.01")):
        raise ValueError("Approved paperback price requires exact cents")
    receipt = base / f"kdp-submission-{draft_id}.json"
    marker = base / f"kdp-submission-attempt-{draft_id}.json"
    if marker.exists() or receipt.exists():
        raise RuntimeError("An earlier paperback submission attempt needs KDP reconciliation")
    require_disclosure(approved["disclosure_levels"], approved["disclosure_labels"])
    provenance_path = base / "kdp-disclosure-provenance.json"
    provenance = json.loads(provenance_path.read_text(encoding="utf-8"))
    if (provenance["draft_id"] != draft_id or provenance["print_files"] != print_files
            or (approved.get("tools") and approved["tools"] != provenance["tools"])
            or not provenance["sources"]):
        raise ValueError("Generation tool provenance does not cover this paperback checkpoint")

    page_root = f"https://kdp.amazon.com/en_US/print-setup/paperback/{draft_id}"
    context = open_session()
    page = context.new_page()
    try:
        page.goto(f"{page_root}/content", wait_until="domcontentloaded")
        _refuse_if_challenged(page)
        require_step(page, draft_id, packet.title, "content")
        require_saved_uploads(page, approved["isbn"], *print_files)
        preview_pending = page.get_by_text("Please preview and approve these changes", exact=False)
        if preview_pending.count():
            preview = approved["preview"]
            if digest(preview["evidence_path"]) != preview["sha256"]:
                raise ValueError("Reviewed proof evidence changed")
            page.get_by_role("button", name="Launch Previewer", exact=True).click(timeout=15000)
            wait_for_reviewed_preview(page, preview)
            page.get_by_role("button", name="Approve", exact=True).click(timeout=15000)
            page.wait_for_url(f"{page_root}/content**", timeout=60000)
            require_step(page, draft_id, packet.title, "content")
            if preview_pending.count():
                raise RuntimeError("KDP did not retain print preview approval")
        set_disclosure_levels(page, approved["disclosure_levels"], approved["disclosure_labels"])
        set_disclosure_tools(page, approved["disclosure_levels"], provenance["tools"])

        page.get_by_role("button", name="Save and Continue", exact=True).click(timeout=15000)
        page.wait_for_url(f"{page_root}/pricing**", timeout=60000)
        _refuse_if_challenged(page)
        require_step(page, draft_id, packet.title, "pricing")
        minimum, cost = require_us_price(page, price)
        field = page.get_by_label("Price for Amazon.com in USD", exact=True)
        field.fill(f"{price:.2f}")
        field.press("Tab")
        if Decimal(field.input_value()) != price:
            raise RuntimeError("KDP did not retain the approved Amazon.com paperback price")
        publish = page.get_by_role("button", name="Publish Your Paperback Book", exact=True)
        publish.click(trial=True, timeout=15000)
        evidence = {"draft_id": draft_id, "isbn": approved["isbn"], "price_usd": str(price),
                    "minimum_usd": str(minimum), "print_cost_usd": str(cost), "print_files": print_files,
                    "disclosure_provenance_sha256": digest(provenance_path)}
        with marker.open("x", encoding="utf-8") as stream:
            json.dump(evidence, stream)
        publish.click(timeout=15000)
        acknowledgement = page.get_by_text(re.compile(r"your paperback (book )?has been submitted", re.I))
        acknowledgement.first.wait_for(timeout=30000)
        evidence["acknowledgement"] = acknowledgement.first.inner_text()
        with receipt.open("x", encoding="utf-8") as stream:
            json.dump(evidence, stream, indent=2)
        return {**evidence, "receipt": str(receipt)}
    finally:
        page.close()
        close_session(context)
