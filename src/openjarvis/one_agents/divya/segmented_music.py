"""Section-wise devotional Music generation with resume-safe local assembly.

Preparing a plan is free.  Generation remains behind the existing per-part
review, rights and credit gates in :mod:`providers`; stitching additionally
requires a hash-bound human listening approval for every generated part.
"""
from __future__ import annotations

import copy
import re
import subprocess
from pathlib import Path

from .core import Blocked, digest, fingerprint, read, require_review, write
from .providers import compose, music_payload


CREDITS_PER_SECOND = 15
CROSSFADE_SECONDS = 0.08


def _part_id(label: str, index: int) -> str:
    clean = str(label).strip()
    if clean == "मुखड़ा":
        return "mukhda"
    if clean == "समापन":
        return "samapan"
    match = re.fullmatch(r"अंतरा\s+(\d+)", clean)
    return f"antara-{match.group(1)}" if match else f"section-{index:02d}"


def _part_mission(parent: dict, part_id: str, label: str, section: dict) -> dict:
    mission = copy.deepcopy(parent)
    lines = [str(line).replace("-", " ") for line in section.get("lines", [])]
    if not lines:
        raise Blocked(f"Segmented vocal part has no lyrics: {label}")
    direction = copy.deepcopy(parent["music_direction"])
    direction["phrasing"] = (
        "Sing every written line exactly once, in order, beginning on beat one; "
        "use one natural breath between lines; never skip, merge, swallow, repeat, "
        "substitute or invent a word; after the final complete word, resolve briefly on the tonic"
    )
    direction["sync"] = (
        "Start vocals on beat one and finish with a short tonic resolution so approved parts join cleanly"
    )
    seconds = int(section["duration"])
    mission.update(
        mission_id=f"{parent['mission_id']}-part-{part_id}",
        parent_mission=parent["mission_id"],
        lyrics=lines,
        written_lyrics=list(section["lines"]),
        sections=[{
            "name": label,
            "duration": seconds,
            "lines": lines,
            "styles": list(section.get("styles") or []) + [
                f"same {direction['bpm']} BPM tempo, tonal centre, arrangement and lead-vocal character across every part",
                "complete Hindi words with crisp consonants and no added lyric",
            ],
        }],
        music_direction=direction,
        strict_lyric_plan=True,
        allowed_repeat_lines=[],
        estimated_music_credits=seconds * CREDITS_PER_SECOND,
        requested_duration_seconds=seconds,
        public_publish_authorized=False,
        upload_authorized=False,
        schedule_enabled=False,
    )
    return mission


def prepare(root: Path) -> dict:
    """Write seven (or N) free part manifests; never call a provider."""
    root = Path(root).resolve()
    parent = read(root / "mission.json")
    config = read(root / "config.json")
    binding = read(root / "channel-binding.json")
    sections = parent.get("sections") or []
    expanded = [line for section in sections for line in section.get("lines", [])]
    if expanded != list(parent.get("lyrics") or []):
        raise Blocked("Segment order must reproduce the approved parent lyrics exactly")

    unique: dict[str, tuple[str, dict]] = {}
    order: list[str] = []
    for index, section in enumerate(sections, 1):
        label = str(section.get("name") or "").strip()
        part_id = _part_id(label, index)
        candidate = (label, section)
        if part_id in unique and list(unique[part_id][1].get("lines") or []) != list(section.get("lines") or []):
            raise Blocked(f"Repeated section label changed lyrics: {label}")
        unique.setdefault(part_id, candidate)
        order.append(part_id)

    part_rows = []
    for part_id, (label, section) in unique.items():
        part_root = root / "parts" / part_id
        mission = _part_mission(parent, part_id, label, section)
        payload = music_payload(mission)
        write(part_root / "mission.json", mission)
        write(part_root / "config.json", config)
        write(part_root / "channel-binding.json", {
            **binding, "mission_id": mission["mission_id"], "parent_mission": parent["mission_id"]
        })
        write(part_root / "review-package/music-request.json", payload)
        write(part_root / "review-package/review-templates.json", {
            "music-spend-and-rights": {
                "approved": False,
                "reviewer": None,
                "authorization_reference": None,
                "binding_sha256": fingerprint(payload),
                "billing_mode": "subscription_credits",
                "maximum_credits": mission["estimated_music_credits"],
                "automatic_paid_retry": False,
            }
        })
        part_rows.append({
            "part": part_id,
            "label": label,
            "duration_seconds": section["duration"],
            "estimated_credits": mission["estimated_music_credits"],
            "request_sha256": fingerprint(payload),
            "lyrics_sha256": fingerprint(mission["lyrics"]),
        })

    plan = {
        "schema": "one.divya-segmented-music/v1",
        "status": "REVIEW_READY",
        "provider_called": False,
        "parent_mission": parent["mission_id"],
        "bpm": parent["music_direction"]["bpm"],
        "vocal_style": parent["vocal_style"],
        "parts": part_rows,
        "order": order,
        "unique_part_count": len(part_rows),
        "expanded_section_count": len(order),
        "estimated_credits_total": sum(row["estimated_credits"] for row in part_rows),
        "crossfade_seconds": CROSSFADE_SECONDS,
        "automatic_paid_retry": False,
    }
    write(root / "runtime/segmented-music-plan.json", plan)
    return plan


def generate(root: Path, part_ids: list[str] | None = None) -> dict:
    """Run at most one already-approved attempt for each requested/missing part."""
    root = Path(root).resolve()
    plan = read(root / "runtime/segmented-music-plan.json")
    requested = set(part_ids or [row["part"] for row in plan["parts"]])
    unknown = requested - {row["part"] for row in plan["parts"]}
    if unknown:
        raise Blocked("Unknown segmented Music parts: " + ", ".join(sorted(unknown)))
    results = []
    for row in plan["parts"]:
        if row["part"] not in requested:
            continue
        part_root = root / "parts" / row["part"]
        result = compose(part_root, read(part_root / "config.json"), read(part_root / "mission.json"))
        receipt = read(part_root / "runtime/music-request.json")
        results.append({
            "part": row["part"], "status": receipt["status"],
            "reused": bool(result.get("reused")),
            "audio_sha256": receipt.get("audio_sha256"),
            "reserved_credits": (receipt.get("credit_reservation") or {}).get("reserved_credits"),
        })
    return {"status": "COMPLETE", "parts": results, "published": False}


def _assembly_binding(root: Path, plan: dict) -> dict:
    rows = []
    for row in plan["parts"]:
        part_root = root / "parts" / row["part"]
        receipt = read(part_root / "runtime/music-request.json")
        audio = part_root / "audio/composition.mp3"
        if receipt.get("status") != "COMPLETE" or not audio.is_file() or receipt.get("audio_sha256") != digest(audio):
            raise Blocked(f"Completed hash-bound audio required for {row['part']}")
        rows.append({"part": row["part"], "audio_sha256": digest(audio), "song_id": receipt.get("song_id")})
    return {"parent_mission": plan["parent_mission"], "parts": rows, "order": plan["order"]}


def stitch(root: Path) -> dict:
    """Locally join human-approved parts; this method never calls a provider."""
    root = Path(root).resolve()
    plan = read(root / "runtime/segmented-music-plan.json")
    binding = _assembly_binding(root, plan)
    review = require_review(root, "parts-pronunciation", binding)
    if not all(review.get(key) is True for key in ("pronunciation_verified", "lyrics_match_verified")):
        raise Blocked("Every generated part requires listening approval before stitching")

    target = root / "audio/composition.mp3"
    if target.exists():
        raise Blocked("Final composition already exists; preserve it and reconcile before replacement")
    target.parent.mkdir(parents=True, exist_ok=True)
    inputs: list[str] = []
    for part_id in plan["order"]:
        inputs += ["-i", str(root / "parts" / part_id / "audio/composition.mp3")]
    chain, previous = [], "[0:a]"
    for index in range(1, len(plan["order"])):
        label = f"[x{index}]" if index < len(plan["order"]) - 1 else "[out]"
        chain.append(f"{previous}[{index}:a]acrossfade=d={CROSSFADE_SECONDS}:c1=tri:c2=tri{label}")
        previous = label
    subprocess.run([
        "ffmpeg", "-v", "error", "-y", *inputs, "-filter_complex", ";".join(chain),
        "-map", "[out]", "-c:a", "libmp3lame", "-b:a", "320k", str(target),
    ], check=True)
    parts = []
    for row in plan["parts"]:
        receipt = read(root / "parts" / row["part"] / "runtime/music-request.json")
        parts.append({
            "part": row["part"], "song_id": receipt.get("song_id"),
            "audio_sha256": receipt["audio_sha256"], "uses": plan["order"].count(row["part"]),
            "credits": (receipt.get("credit_reservation") or {}).get("reserved_credits"),
        })
    receipt = {
        "status": "COMPLETE", "provider": "ElevenLabs Music (section parts, stitched locally)",
        "assembled_from_parts": True, "parts": parts, "order": plan["order"],
        "crossfade_seconds": CROSSFADE_SECONDS,
        "credits_total": sum(row["credits"] or 0 for row in parts),
        "additional_credits_for_assembly": 0, "audio_sha256": digest(target),
        "listening_approval_sha256": fingerprint(binding),
    }
    write(root / "runtime/music-request.json", receipt)
    return {"status": "COMPLETE", "files": [str(target), str(root / "runtime/music-request.json")], **receipt}
