"""Keep upstream draft success distinct from downstream delivery blockers."""
import json
from pathlib import Path


def canonical_payload(payload):
    payload = dict(payload)
    if payload.get('run_dir'):
        metadata = Path(payload['run_dir']) / 'kdp_metadata.json'
        if metadata.is_file():
            saved = json.loads(metadata.read_text(encoding='utf-8'))
            for key in ('title', 'subtitle'):
                if saved.get(key):
                    payload[key] = saved[key]
    return payload


def delivery_hold(stage, reasons, *, kind="approval"):
    reasons = [str(reason) for reason in reasons if reason]
    if not reasons:
        return {}
    return {"_blocked": True, "blocked_reason": f"{stage}: " + "; ".join(reasons),
            "blocker_kind": kind, "blockers": reasons, "draft_complete": True,
            "external_actions_executed": 0, "recovery_stage": stage,
            "next_action": "Resolve the listed prerequisites, then resume this stage; preserve completed upstream artifacts."}


def print_delivery_hold(draft):
    reasons = ["Print draft uploaded; final submission has not been verified"]
    if draft.get("ai_detail_pending"):
        reasons.append("AI disclosure details pending: " + ", ".join(draft["ai_detail_pending"]))
    if not draft.get("isbn"):
        reasons.append("ISBN assignment has not been verified")
    return delivery_hold("print_submission", reasons, kind="repairable")
