"""PRAECO's YouTube API boundary for Toonly Moonly (same installed uploader as Sonia, Planexium and CHANDAN).

Binding: LAO vault asset `toonlyMoonlyYouTubeOAuthClient` (made by toonly_youtube_oauth.py) and channel
UCPs1CJKlUK0-Sl3ADhSf0jw. The uploader refuses any other authenticated channel before a byte is sent.
Nothing here falls back to a browser or to another brand's credential.

    python toonly_upload.py check   <episode_dir>                     read-only: token, channel, gates, package
    python toonly_upload.py private <episode_dir> --variant A          upload private only, on the owner's recorded word
    python toonly_upload.py publish <episode_dir> --variant A          upload private -> verify -> public
    python toonly_upload.py refresh <episode_dir> --video-id ID --variant A   metadata + thumbnail on a live video

Gates (all must pass, or nothing is sent): craft standard PASS for this exact master, Floor 13 SEO audit PASS,
thumbnail identity + legibility QC PASS, Made for Kids = true, AI disclosure = true, colour comparison PASS,
and for publish the owner's recorded go-live word for exactly these files (owner_decision.py on Floor 13).
Going public is PRAECO's standing authority from the Chairman (2026-12-11), recorded in
agents/praeco/permissions.yaml; it covers Made-for-Kids Toonly Moonly uploads that pass every gate, nothing else.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import sys
import time
import uuid
from pathlib import Path

HERE = Path("E:/ONE-Suite/one-company/floors/floor_13_claude_studio")  # Floor 13 owns the profile, ledger and memory
UPLOADER = Path("C:/Users/pc/Documents/LAO/yatra-upload/youtube_api_upload.py")
ASSET = "toonlyMoonlyYouTubeOAuthClient"
CHANNEL_ID = "UCPs1CJKlUK0-Sl3ADhSf0jw"
LEDGER = HERE / "memory" / "upload-ledger.json"


class GateFailed(Exception):
    pass


def uploader():
    spec = importlib.util.spec_from_file_location("toonly_uploader_" + uuid.uuid4().hex, UPLOADER)
    if not spec or not spec.loader:
        raise RuntimeError("Installed YouTube API uploader unavailable")
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    mod.ASSET, mod.EXPECTED_CHANNEL_ID, mod.LEDGER = ASSET, CHANNEL_ID, LEDGER
    return mod


def _sha(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def gates(episode: Path, variant: str) -> dict:
    seo = episode / "seo"
    pkg = json.loads((seo / "youtube-seo-package.json").read_text(encoding="utf-8"))
    master = Path(pkg["master"])
    problems = []
    craft = master.with_suffix(".craft.json")
    if not master.is_file():
        problems.append(f"master missing: {master}")
    elif not craft.is_file():
        problems.append("no craft report next to the master (run craft_check.py / Floor 13 qa)")
    else:
        c = json.loads(craft.read_text(encoding="utf-8"))
        if not (c.get("pass") or c.get("ok") or c.get("verdict") == "PASS"):
            problems.append("craft standard FAILED for this master")
    if not pkg.get("description_audit", {}).get("ok"):
        problems.append("SEO description audit FAILED")
    thumb = seo / "thumbnail" / f"variant-{variant}-final.jpg"
    qc_path = thumb.with_suffix(".qc.json")
    if not thumb.is_file() or not qc_path.is_file() or not json.loads(qc_path.read_text(encoding="utf-8")).get("ok"):
        problems.append(f"thumbnail {variant} missing or failed QC")
    receipt = seo / "thumbnail" / "receipt.json"
    if receipt.is_file():
        rows = {r["name"]: r for r in json.loads(receipt.read_text(encoding="utf-8"))}
        if variant in rows and not rows[variant].get("identity", {}).get("ok"):
            problems.append(f"thumbnail {variant} failed the character identity check")
    up = pkg.get("upload") or {}
    if up.get("selfDeclaredMadeForKids") is not True:
        problems.append("package is not Made for Kids")
    if up.get("containsSyntheticMedia") is not True:
        problems.append("package does not declare AI/synthetic content")
    if not problems:
        brief = json.loads((seo / "brief.json").read_text(encoding="utf-8-sig"))
        if pkg.get("thumbnail", {}).get("episode_hero") != str(brief.get("episode_hero", "")).strip():
            problems.append("Episode hero changed. Rebuild the package.")
        import subprocess
        review = subprocess.run([sys.executable, str(HERE / "brand_review.py"), "check",
                                 str(thumb), str(master)], capture_output=True, text=True, errors="replace")
        if review.returncode:
            problems.append("Trio cover review required. " + review.stderr.strip()[-300:])
    if problems:
        raise GateFailed("; ".join(problems))
    return {"package": pkg, "master": master, "thumbnail": thumb, "master_sha256": _sha(master)}


def upload_package(episode: Path, g: dict) -> Path:
    pkg = dict(g["package"])
    up = dict(pkg.get("upload") or {})
    up["privacyStatus"] = "private"          # the uploader only creates private videos; going public is a 2nd step
    pkg["upload"] = up
    pkg["brand"] = "toonly_moonly"
    pkg["playlist_id"] = up.get("playlist_id") or ""
    pkg["pinned_comment_draft"] = ""        # comments are off on Made for Kids videos
    out = episode / "seo" / "upload-package.json"
    out.write_text(json.dumps(pkg, ensure_ascii=False, indent=2), encoding="utf-8")
    return out


def _auth(mod):
    access, scopes = mod.refresh_access(mod.load_credentials())
    channel = mod.verify_channel(access)
    return access, scopes, channel


def make_public(mod, access: str, video_id: str) -> dict:
    video = mod._own_video(access, video_id)
    status = dict(video["status"])
    body = {"id": video_id, "status": {"privacyStatus": "public",
                                       "selfDeclaredMadeForKids": True,
                                       "embeddable": status.get("embeddable", True),
                                       "license": status.get("license", "youtube"),
                                       "publicStatsViewable": status.get("publicStatsViewable", True),
                                       "containsSyntheticMedia": True}}
    mod._json("https://www.googleapis.com/youtube/v3/videos?part=status", data=body,
              headers={"Authorization": f"Bearer {access}"}, method="PUT")
    after = mod._own_video(access, video_id)["status"]
    if after.get("privacyStatus") != "public" or after.get("madeForKids") is not True:
        raise RuntimeError(f"Public/Made-for-Kids verification failed: {after}")
    return after


def verify_visual_review(master: Path) -> None:
    """Require the reviewed Titli v1 master before a new upload."""
    import subprocess
    result = subprocess.run([sys.executable, str(HERE / "scene_review.py"), "check", str(master)],
                            capture_output=True, text=True, encoding="utf-8", errors="replace")
    if result.returncode:
        raise GateFailed("Titli and V4 visual review required. " + (result.stderr or result.stdout).strip()[-500:])


def verify_colour(master: Path) -> None:
    """The colour comparison with the earlier approved long films must be on record for this exact master."""
    import subprocess
    result = subprocess.run([sys.executable, str(HERE / "colour_gate.py"), "verify", str(master)],
                            capture_output=True, text=True, encoding="utf-8", errors="replace")
    if result.returncode:
        raise GateFailed("Colour comparison required. " + (result.stderr or result.stdout).strip()[-300:])


def verify_go_live(episode: Path, variant: str, g: dict) -> dict:
    """Vineet's own go-live word, recorded for exactly these files (Vineet, 24 Dec 2026). One word, one release."""
    try:
        d = json.loads((episode / "seo" / "go-live.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise GateFailed("No go-live word from the owner for this package") from None
    files = [episode / "seo" / "youtube-seo-package.json", g["master"], g["thumbnail"]]
    if (d.get("decision") != "golive" or not str(d.get("words", "")).strip() or d.get("variant") != variant
            or d.get("files") != {str(p.resolve()): _sha(p) for p in files}):
        raise GateFailed("The go-live word belongs to other files. Show the owner the changed package again")
    return d


def check(episode: Path, variant: str) -> dict:
    g = gates(episode, variant)
    verify_visual_review(g["master"])
    verify_colour(g["master"])
    mod = uploader()
    report = mod.run(upload_package(episode, g), video=g["master"], thumbnail=g["thumbnail"],
                     synthetic="yes", execute=False)
    return {"gates": "PASS", **{k: report.get(k) for k in ("channel", "title", "scopes", "stage_b_possible",
                                                          "already_uploaded_as", "languages")}}


def private(episode: Path, variant: str) -> dict:
    """Private upload only, so YouTube's copyright check runs before release (Vineet, 2 Jan 2027). Never goes public."""
    g = gates(episode, variant)
    verify_colour(g["master"])
    try:
        d = json.loads((episode / "seo" / "private-upload.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise GateFailed("No private-upload word from the owner for this package") from None
    files = [episode / "seo" / "youtube-seo-package.json", g["master"], g["thumbnail"]]
    if (d.get("decision") != "private" or not str(d.get("words", "")).strip() or d.get("variant") != variant
            or d.get("files") != {str(p.resolve()): _sha(p) for p in files}):
        raise GateFailed("The private-upload word belongs to other files")
    mod = uploader()
    report = mod.run(upload_package(episode, g), video=g["master"], thumbnail=g["thumbnail"],
                     synthetic="yes", execute=True)
    video_id = report.get("video_id") or report.get("already_uploaded_as")
    if not video_id:
        raise RuntimeError("Uploader returned no video id")
    access, _, _ = _auth(mod)
    status = mod._own_video(access, video_id)["status"]
    receipt = {"video_id": video_id, "url": f"https://youtu.be/{video_id}", "status": status,
               "thumbnail": str(g["thumbnail"]), "master_sha256": g["master_sha256"], "owner_words": d["words"],
               "at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
               "uploader": {k: report.get(k) for k in ("thumbnail_set", "stage_b")}}
    (episode / "seo" / "private-receipt.json").write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding="utf-8")
    if status.get("privacyStatus") != "private" or status.get("madeForKids") is not True:
        raise RuntimeError(f"Private/Made-for-Kids verification failed: {status}")
    return receipt


def publish(episode: Path, variant: str) -> dict:
    g = gates(episode, variant)
    verify_visual_review(g["master"])
    verify_colour(g["master"])
    word = verify_go_live(episode, variant, g)
    mod = uploader()
    report = mod.run(upload_package(episode, g), video=g["master"], thumbnail=g["thumbnail"],
                     synthetic="yes", execute=True)
    video_id = report.get("video_id") or report.get("already_uploaded_as")
    if not video_id:
        raise RuntimeError("Uploader returned no video id")
    access, _, _ = _auth(mod)
    after = make_public(mod, access, video_id)
    receipt = {"video_id": video_id, "url": f"https://youtu.be/{video_id}", "status": after,
               "thumbnail": str(g["thumbnail"]), "master_sha256": g["master_sha256"],
               "authority": "PRAECO standing authority, Chairman 2026-12-11; go-live word: " + word["words"], "at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
               "uploader": {k: report.get(k) for k in ("thumbnail_set", "stage_b")}}
    (episode / "seo" / "publish-receipt.json").write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding="utf-8")
    (episode / "seo" / "go-live.json").replace(episode / "seo" / f"go-live-used-{video_id}.json")
    return receipt


def refresh(episode: Path, video_id: str, variant: str) -> dict:
    """Bring a video that is already live up to the current package: snippet, localizations, thumbnail."""
    g = gates(episode, variant)
    mod = uploader()
    access, scopes, _ = _auth(mod)
    mod._own_video(access, video_id)
    resource, _ = mod.build_video_resource(json.loads(upload_package(episode, g).read_text(encoding="utf-8")), synthetic=True)
    localizations, _ = mod.build_localizations(g["package"], resource["snippet"]["defaultLanguage"])
    if mod.FORCE_SSL not in scopes:
        raise RuntimeError("token lacks youtube.force-ssl; cannot edit metadata")
    body = {"id": video_id, "snippet": resource["snippet"]}
    part = "snippet"
    if localizations:
        body["localizations"] = localizations; part = "snippet%2Clocalizations"
    mod._json(f"https://www.googleapis.com/youtube/v3/videos?part={part}", data=body,
              headers={"Authorization": f"Bearer {access}"}, method="PUT")
    mod.set_thumbnail(access, video_id, mod.prepare_thumbnail(g["thumbnail"]))
    live = mod._own_video(access, video_id)
    return {"video_id": video_id, "title": live["snippet"]["title"], "tags": len(live["snippet"].get("tags") or []),
            "localized": sorted(localizations), "made_for_kids": live["status"].get("madeForKids"),
            "privacy": live["status"].get("privacyStatus")}


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=("check", "private", "publish", "refresh"))
    ap.add_argument("episode", type=Path)
    ap.add_argument("--variant", default="A")
    ap.add_argument("--video-id")
    a = ap.parse_args()
    try:
        if a.cmd == "check":
            out = check(a.episode, a.variant)
        elif a.cmd == "private":
            out = private(a.episode, a.variant)
        elif a.cmd == "publish":
            out = publish(a.episode, a.variant)
        else:
            if not a.video_id:
                ap.error("refresh needs --video-id")
            out = refresh(a.episode, a.video_id, a.variant)
    except GateFailed as exc:
        print("GATE FAIL:", exc); return 2
    print(json.dumps(out, ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
