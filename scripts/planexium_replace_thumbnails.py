"""Hash-bound replacement of thumbnails on existing PLANEXIUM videos."""
from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from openjarvis.one_agents.planexium import _channel_uploader, load_config


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    if not args.execute:
        raise PermissionError("Explicit --execute is required")

    manifest_path = args.manifest.resolve()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("schema") != "one.planexium-thumbnail-rebuild/v1":
        raise ValueError("Unexpected thumbnail manifest schema")
    items = manifest.get("items") or []
    if not items or len({item.get("video_id") for item in items}) != len(items):
        raise ValueError("Manifest needs distinct video IDs")

    config = load_config()
    uploader = _channel_uploader(config, manifest_path.parent / "youtube-thumbnail-ledger.json")
    access, scopes = uploader.refresh_access(uploader.load_credentials())
    auth = {"Authorization": "Bearer " + access}
    verified = []
    for item in items:
        video_id = str(item.get("video_id") or "")
        thumbnail = Path(str(item.get("thumbnail") or "")).resolve()
        if not thumbnail.is_relative_to(manifest_path.parent) or not thumbnail.is_file():
            raise ValueError(f"Thumbnail for {video_id} is not a manifest-local file")
        if thumbnail.stat().st_size > 2 * 1024 * 1024 or digest(thumbnail) != item.get("sha256"):
            raise ValueError(f"Thumbnail hash/size check failed for {video_id}")
        endpoint = (
            "https://www.googleapis.com/youtube/v3/videos"
            "?part=snippet,status,processingDetails&id=" + video_id
        )
        before_items = uploader._json(endpoint, headers=auth).get("items") or []
        if len(before_items) != 1:
            raise RuntimeError(f"Video {video_id} does not exist")
        before = before_items[0]
        snippet = before.get("snippet") or {}
        if snippet.get("channelId") != config["channel_id"]:
            raise PermissionError(f"Video {video_id} belongs to another channel")
        if snippet.get("title") != item.get("expected_title"):
            raise ValueError(f"Title binding changed for {video_id}")
        if before.get("processingDetails", {}).get("processingStatus") != "succeeded":
            raise RuntimeError(f"Video {video_id} processing is incomplete")
        visibility = before.get("status", {}).get("privacyStatus")
        if visibility not in {"private", "unlisted", "public"}:
            raise RuntimeError(f"Unexpected visibility for {video_id}: {visibility}")

        uploader.set_thumbnail(access, video_id, thumbnail)
        after_items = uploader._json(endpoint, headers=auth).get("items") or []
        if len(after_items) != 1:
            raise RuntimeError(f"Read-back failed for {video_id}")
        after = after_items[0]
        checks = {
            "channel": after.get("snippet", {}).get("channelId") == config["channel_id"],
            "title": after.get("snippet", {}).get("title") == item.get("expected_title"),
            "visibility_preserved": after.get("status", {}).get("privacyStatus") == visibility,
            "processing": after.get("processingDetails", {}).get("processingStatus") == "succeeded",
            "thumbnail_response": bool(after.get("snippet", {}).get("thumbnails")),
        }
        if not all(checks.values()):
            raise RuntimeError(f"Thumbnail verification failed for {video_id}: {checks}")
        verified.append({
            "video_id": video_id,
            "title": item["expected_title"],
            "hook": item.get("hook"),
            "thumbnail": str(thumbnail),
            "thumbnail_sha256": item["sha256"],
            "visibility": visibility,
            "checks": checks,
            "url": "https://youtu.be/" + video_id,
        })

    receipt = {
        "schema": "one.planexium-thumbnail-rebuild-receipt/v1",
        "verified_at": datetime.now(timezone.utc).isoformat(),
        "channel_id": config["channel_id"],
        "strategy": manifest.get("strategy"),
        "count": len(verified),
        "oauth_scope_count": len(scopes or ()),
        "items": verified,
    }
    receipt_path = manifest_path.parent / "youtube-replacement-receipt.json"
    receipt_path.write_text(json.dumps(receipt, indent=2), encoding="utf-8")
    print(json.dumps(receipt, indent=2))


if __name__ == "__main__":
    main()
