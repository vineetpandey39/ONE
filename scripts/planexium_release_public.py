"""Publish one reviewed PLANEXIUM draft after explicit operator authorization.

The script never uploads media. It replaces the thumbnail on an existing owned
video, changes only that video's visibility to public, and writes a redacted
read-back receipt into the mission directory.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from openjarvis.one_agents.planexium import _channel_uploader, load_config


def _scheduled_publish_at(value: str | None, *, now: datetime | None = None) -> str | None:
    if not value:
        return None
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("--publish-at must include a timezone")
    parsed = parsed.astimezone(timezone.utc).replace(microsecond=0)
    current = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    if parsed <= current:
        raise ValueError("--publish-at must be in the future")
    return parsed.isoformat().replace("+00:00", "Z")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mission", type=Path, required=True)
    parser.add_argument("--video-id", required=True)
    parser.add_argument("--thumbnail", type=Path, required=True)
    parser.add_argument("--authorize-public", action="store_true")
    parser.add_argument("--publish-at", help="Future ISO-8601 time; keeps the video private until then")
    args = parser.parse_args()
    if not args.authorize_public:
        raise PermissionError("Explicit --authorize-public is required")

    scheduled_publish_at = _scheduled_publish_at(args.publish_at)
    mission = args.mission.resolve()
    thumbnail = args.thumbnail.resolve()
    if not thumbnail.is_relative_to(mission) or not thumbnail.is_file():
        raise ValueError("Thumbnail must be a mission-local reviewed artifact")
    if thumbnail.stat().st_size > 2 * 1024 * 1024:
        raise ValueError("YouTube thumbnail exceeds 2 MiB")

    config = load_config()
    uploader = _channel_uploader(config, mission / "upload-ledger.json")
    access, scopes = uploader.refresh_access(uploader.load_credentials())
    auth = {"Authorization": "Bearer " + access}
    endpoint = (
        "https://www.googleapis.com/youtube/v3/videos"
        "?part=snippet,status,processingDetails&id=" + args.video_id
    )
    before_items = uploader._json(endpoint, headers=auth).get("items") or []
    if len(before_items) != 1:
        raise RuntimeError("Target video does not exist")
    before = before_items[0]
    if before.get("snippet", {}).get("channelId") != config["channel_id"]:
        raise PermissionError("Target video belongs to another channel")
    if before.get("processingDetails", {}).get("processingStatus") != "succeeded":
        raise RuntimeError("Target video has not finished processing")
    if before.get("status", {}).get("privacyStatus") not in {"private", "public"}:
        raise RuntimeError("Target visibility is not eligible for public release")

    uploader.set_thumbnail(access, args.video_id, thumbnail)
    status = before.get("status") or {}
    mutable = {
        key: status[key]
        for key in (
            "license", "embeddable", "publicStatsViewable",
            "selfDeclaredMadeForKids", "containsSyntheticMedia",
        )
        if key in status
    }
    mutable["privacyStatus"] = "private" if scheduled_publish_at else "public"
    if scheduled_publish_at:
        mutable["publishAt"] = scheduled_publish_at
    uploader._json(
        "https://www.googleapis.com/youtube/v3/videos?part=status",
        headers=auth,
        method="PUT",
        data={"id": args.video_id, "status": mutable},
    )

    after_items = uploader._json(endpoint, headers=auth).get("items") or []
    if len(after_items) != 1:
        raise RuntimeError("Published video read-back failed")
    after = after_items[0]
    tracks = uploader.caption_tracks(access, args.video_id)
    manual_tracks = [
        row for row in tracks
        if (row.get("snippet") or {}).get("trackKind") != "ASR"
    ]
    after_status = after.get("status", {})
    expected_visibility = "private" if scheduled_publish_at else "public"
    checks = {
        "channel": after.get("snippet", {}).get("channelId") == config["channel_id"],
        "visibility": after_status.get("privacyStatus") == expected_visibility,
        "publish_at": (after_status.get("publishAt") == scheduled_publish_at
                       if scheduled_publish_at else True),
        "processing": after.get("processingDetails", {}).get("processingStatus") == "succeeded",
        "thumbnail_response": bool((after.get("snippet") or {}).get("thumbnails")),
        "captions": bool(manual_tracks),
    }
    if not all(checks.values()):
        raise RuntimeError("Public release verification failed: " + json.dumps(checks))

    receipt = {
        "schema": "one.planexium-public-release/v2",
        "verified_at": datetime.now(timezone.utc).isoformat(),
        "mission_id": mission.name,
        "video_id": args.video_id,
        "channel_id": config["channel_id"],
        "title": after.get("snippet", {}).get("title"),
        "visibility_before": before.get("status", {}).get("privacyStatus"),
        "visibility": expected_visibility,
        "release_mode": "scheduled" if scheduled_publish_at else "immediate",
        "scheduled_publish_at": scheduled_publish_at,
        "processing_status": "succeeded",
        "thumbnail": str(thumbnail),
        "thumbnail_sha256": hashlib.sha256(thumbnail.read_bytes()).hexdigest(),
        "caption_languages": sorted({
            str((row.get("snippet") or {}).get("language")) for row in manual_tracks
        }),
        "checks": checks,
        "url": "https://youtu.be/" + args.video_id,
        "public_release_authorized": True,
        "oauth_scope_count": len(scopes or ()),
    }
    path = mission / "public-release-receipt.json"
    path.write_text(json.dumps(receipt, indent=2), encoding="utf-8")
    health_path = mission / "production-health.json"
    health = json.loads(health_path.read_text(encoding="utf-8")) if health_path.is_file() else {}
    release_status = "scheduled_public" if scheduled_publish_at else "published_public"
    release_stage = "scheduled" if scheduled_publish_at else "published"
    health.update(status=release_status, current_stage=release_stage, production_complete=True,
                  uploaded=True, published=not bool(scheduled_publish_at), public_publish_authorized=True,
                  private_video_id=args.video_id, public_video_id=args.video_id,
                  scheduled_publish_at=scheduled_publish_at,
                  blocked_reason=None, error_class=None,
                  updated_at=receipt["verified_at"])
    health_path.write_text(json.dumps(health, indent=2), encoding="utf-8")
    gate_path = mission / "review-gate.json"
    gate = json.loads(gate_path.read_text(encoding="utf-8"))
    gate.update(status=release_status, public_publish_authorized=True,
                public_release_complete=not bool(scheduled_publish_at), public_video_id=args.video_id,
                scheduled_publish_at=scheduled_publish_at,
                public_thumbnail_sha256=receipt["thumbnail_sha256"])
    gate_path.write_text(json.dumps(gate, indent=2), encoding="utf-8")
    ledger_path = mission / "upload-ledger.json"
    ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
    for entry in ledger.values():
        if entry.get("video_id") == args.video_id:
            entry.update(privacy=expected_visibility, public_release_verified_at=receipt["verified_at"],
                         scheduled_publish_at=scheduled_publish_at,
                         public_thumbnail_sha256=receipt["thumbnail_sha256"])
    ledger_path.write_text(json.dumps(ledger, indent=2), encoding="utf-8")
    production_ledger_path = mission.parent / "production-ledger.json"
    if production_ledger_path.is_file():
        production_ledger = json.loads(production_ledger_path.read_text(encoding="utf-8"))
        production_ledger.setdefault(mission.name, {}).update(
            status=release_status, public_video_id=args.video_id,
            scheduled_publish_at=scheduled_publish_at,
            public_release_verified_at=receipt["verified_at"])
        production_ledger_path.write_text(json.dumps(production_ledger, indent=2), encoding="utf-8")
    print(json.dumps(receipt, indent=2))


if __name__ == "__main__":
    main()
