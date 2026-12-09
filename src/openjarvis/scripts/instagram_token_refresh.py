"""Keep Instagram-Login tokens alive.

Instagram-Login tokens (graph.instagram.com, "IGAA..." tokens) last 60 days and can only be
extended by a refresh call made while they are still valid and at least 24 hours old. Nothing
did that, so ImagineIndia's token expired on 2026-11-03 and every reel since skipped Instagram.

Run daily (Windows Scheduled Task "ONE Instagram Token Refresh"). For every registered channel
with an Instagram token it refreshes when the last refresh is 7+ days ago (or unknown), saves the
new token to the vault, live-verifies it, and restores the previous token if verification fails.
No token is ever printed or logged: requests puts the URL (and so the token) in its exception
text, so only exception type names are reported.

    python instagram_token_refresh.py            # refresh whatever is due
    python instagram_token_refresh.py --force    # refresh every channel now
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone

from openjarvis.core import social_accounts as sa

REFRESH_URL = "https://graph.instagram.com/refresh_access_token"
REFRESH_EVERY_DAYS = 7


def _state_path():
    from openjarvis.core.credentials import _default_path  # type: ignore[attr-defined]
    return _default_path().parent / "ig_token_refresh.json"


def _load(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _refresh_call(token: str) -> tuple[str | None, int | None, str]:
    """Return (new_token, expires_in, error). The error text never contains the token."""
    try:
        import truststore
        truststore.inject_into_ssl()
        import requests
        resp = requests.get(REFRESH_URL, params={"grant_type": "ig_refresh_token", "access_token": token}, timeout=30)
    except Exception as exc:  # noqa: BLE001 - message would embed the token URL
        return None, None, f"request failed ({type(exc).__name__})"
    try:
        body = resp.json()
    except ValueError:
        return None, None, f"HTTP {resp.status_code}, unreadable body"
    if resp.status_code != 200 or "access_token" not in body:
        err = body.get("error") or {}
        return None, None, f"HTTP {resp.status_code}: {str(err.get('message', 'no message'))[:160]}"
    return body["access_token"], int(body.get("expires_in") or 0), ""


def refresh_channel(slug: str, state: dict, *, force: bool = False, now: float | None = None) -> str:
    now = now or time.time()
    acct = sa.get_account(slug, "instagram")
    if acct is None:
        return "skipped (no complete Instagram account)"
    last = state.get(slug, {}).get("refreshed_at")
    if not force and last and now - last < REFRESH_EVERY_DAYS * 86400:
        return "not due"
    new_token, expires_in, err = _refresh_call(acct.token)
    if not new_token:
        return f"REFRESH FAILED: {err}"
    old_token = acct.token
    sa.set_account_field(slug, "instagram", sa.PLATFORMS["instagram"]["token_key"], new_token)
    ok, detail = sa.verify_account(slug, "instagram")
    if not ok:
        sa.set_account_field(slug, "instagram", sa.PLATFORMS["instagram"]["token_key"], old_token)
        return f"REFRESHED TOKEN FAILED VERIFY, previous token restored: {detail[:160]}"
    state[slug] = {"refreshed_at": now, "expires_at": now + expires_in,
                   "expires_on": datetime.fromtimestamp(now + expires_in, timezone.utc).strftime("%Y-%m-%d")}
    return f"refreshed, valid until {state[slug]['expires_on']}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args(argv)
    path = _state_path()
    state = _load(path)
    failed = False
    for slug in sa.list_channel_slugs():
        result = refresh_channel(slug, state, force=args.force)
        failed = failed or "FAILED" in result
        print(f"{datetime.now().isoformat(timespec='seconds')} {slug}: {result}")
    path.write_text(json.dumps(state, indent=2), encoding="utf-8")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
