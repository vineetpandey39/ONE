"""Floor 4's outbox: one finished post goes to every ticked platform, one after the other, exactly once (owner's order, 2026-12-26).

The post is written down first, with its own copy of the files: data/one-universe/outbox/<key>/. Then each platform gets
its turn, and every step that could matter later is saved before the next request goes out. If anything stops, ``--keep``
(start-one.ps1 starts it every five minutes) goes on from the saved step. It never makes the content again and never
starts over blindly: before anything is sent a second time, the platform itself is asked whether it is already there.

- Instagram: a container can be published once, and its status says whether it was. Only the same container is tried again.
- Facebook reel: the same video number is finished, never a second one. Facebook picture: looked up in the Page's own posts;
  sent again only when it is still not there ten minutes later.
- YouTube: the uploader resumes the same bytes, keeps a ledger, and looks for the same file on the channel.
- Floors 12 and 13: every channel uploads through one file, and its run() hands the finished video over here (carry). ONE sends
  it as a private draft with all its last steps. When that needed longer than the agent could wait, the agent's own job is woken.

    python -m openjarvis.one_agents.outbox                what is waiting and why
    python -m openjarvis.one_agents.outbox --keep         go on with everything that is due
    python -m openjarvis.one_agents.outbox --run <key>    one post now
"""
from __future__ import annotations

import io
import json
import msvcrt
import os
import re
import shutil
import subprocess
import sys
import time
from contextlib import contextmanager, nullcontext
from contextvars import ContextVar
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from . import universe

FINAL = ("posted", "off", "stuck")
WAITS = (60, 300, 900, 1800, 3600, 7200)  # seconds until the next try; the last one repeats
GIVE_UP = 48 * 3600
QUIET = 600  # a Facebook picture that is still not on the Page this long after its request never arrived
GRAPH_FB = "https://graph.facebook.com/v23.0"
JOB: ContextVar[str] = ContextVar("one_job", default="")  # the queue job this thread is working on (runtime.execute_job)
UPLOADER = Path("C:/Users/pc/Documents/LAO/yatra-upload/youtube_api_upload.py")
NAME = {"instagram": "Instagram", "facebook": "Facebook", "youtube": "YouTube"}


class DailyQuota(RuntimeError):
    """Retry this delivery after the Pacific reset, retaining the existing video ID."""


class NotYet(RuntimeError):
    """Not finished and not failed for good: go on later from the saved step."""


class PhotoFetchFailed(NotYet):
    """This media source could not serve an Instagram photo."""


class GiveBack(RuntimeError):
    """The content itself was refused. Sending it again cannot help, so it goes back to the agent."""


def home() -> Path:
    return universe.home() / "outbox"


def _path(key: str) -> Path:
    if not re.fullmatch(r"[\w.-]{3,120}", key):
        raise ValueError("unknown post")
    return home() / key / "entry.json"


def load(key: str) -> dict:
    return json.loads(_path(key).read_text(encoding="utf-8"))


def save(entry: dict) -> None:
    if entry.get("profile") in ("aibyvineet", "planexium") and entry.get("form") == "reel" and entry.get("files"):
        rejected = next((leg for leg in entry["legs"].values() if leg.get("owner_disposition") == "rejected"), None)
        if rejected and not entry.get("creative_rejection_saved"):
            media = _path(entry["key"]).parent / "files" / entry["files"][0]
            universe.creative_policy().feedback(entry["profile"], media, False, "Owner rejected " + str(entry.get("title", ""))[:150])
            entry["creative_rejection_saved"] = True
    path = _path(entry["key"]); temp = path.with_suffix(".tmp")
    with temp.open("w", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False, indent=1)); f.flush(); os.fsync(f.fileno())
    temp.replace(path)


def entries() -> list[dict]:
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(home().glob("*/entry.json"))]


def open_legs(entry: dict) -> list[str]:
    return [p for p in entry["route"] if entry["legs"][p]["state"] not in FINAL
            and not entry["legs"][p].get("owner_disposition")]


@contextmanager
def _only_one(path: Path, wait: float = 0):
    """Yields False when another process holds it. Windows frees it if that process dies."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as f:
        until, held = time.monotonic() + wait, False
        while not held:
            try:
                f.seek(0); msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1); held = True
            except OSError:
                if time.monotonic() >= until:
                    break
                time.sleep(1)
        try:
            yield held
        finally:
            if held:
                f.seek(0); msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)


# ---- accounts and Meta
def account(profile: str, platform: str) -> tuple[str, str, str]:
    """(id, token, graph address). ImagineIndia's two live in LAO's vault, all others in ONE's, checked by name."""
    if profile == "imagineindia":
        from .runtime import _resolve_lao_secret
        if platform == "instagram":
            return (os.environ.get("IMAGINEINDIA_INSTAGRAM_ACCOUNT_ID", "28638709669130556"),
                    _resolve_lao_secret(os.environ.get("LAO_INSTAGRAM_PUBLISH_ASSET", "imagineIndiaInstagramPublishingToken")), "https://graph.instagram.com/v23.0")
        return (os.environ.get("IMAGINEINDIA_FACEBOOK_PAGE_ID", "1208655322324462"),
                _resolve_lao_secret(os.environ.get("LAO_FACEBOOK_PUBLISH_ASSET", "imagineIndiaFacebookPublishingToken")), GRAPH_FB)
    from openjarvis.core import social_accounts
    got = social_accounts.resolve_for_post(profile.replace("_", "-") if profile == "shloka_by_shloka" else profile, platform)
    graph_base = social_accounts.account_graph_base(profile, platform) if platform == "instagram" else GRAPH_FB
    return got.account_id, got.token, graph_base


class Meta:
    def __init__(self, who: tuple[str, str, str]):
        self.id, self.token, self.base = who

    def _do(self, method: str, path: str, **more) -> dict:
        try:
            r = httpx.request(method, f"{self.base}/{path}", headers={"Authorization": "Bearer " + self.token}, timeout=180, **more)
        except httpx.HTTPError as exc:
            raise NotYet(f"Meta did not answer ({type(exc).__name__})") from None
        try:
            body = r.json()
        except ValueError:
            body = {}
        if r.status_code >= 400:
            why = str((body.get("error") or {}).get("message") or "")
            raise NotYet(universe.clean(f"Meta answered {r.status_code}. {why}"))
        return body

    def get(self, path: str, **params) -> dict:
        return self._do("GET", path, params=params)

    def post(self, path: str, data: dict, files=None) -> dict:
        return self._do("POST", path, data=data, files=files)


@contextmanager
def tunnel(folder: Path, *, discovery_wait=40):
    from . import floors_bridge
    exe = os.environ.get("CLOUDFLARED_EXE") or shutil.which("cloudflared") or str(Path.home() / "AppData/Local/Programs/cloudflared/cloudflared.exe")
    if not Path(exe).is_file():
        raise RuntimeError("cloudflared is required to give Meta temporary access to the files")
    with floors_bridge.load("floor_04_media", "imagineindia_carousel").public_https(folder, Path(exe)) as base:
        if discovery_wait:
            time.sleep(discovery_wait)
        yield base


# ---- one platform each. keep() writes to disk before the next request goes out.
def _ready(meta: Meta, box: str, seconds: float) -> str:
    until = time.monotonic() + seconds
    while True:
        code = str(meta.get(box, fields="status_code,status").get("status_code") or "")
        if code in ("FINISHED", "PUBLISHED", "ERROR", "EXPIRED") or time.monotonic() > until:
            return code
        time.sleep(5)


def _on_instagram(meta: Meta, caption: str) -> dict | None:
    rows = meta.get(f"{meta.id}/media", fields="id,caption,permalink", limit=25).get("data") or []
    return next((r for r in rows if str(r.get("caption") or "").strip() == caption.strip()), None)


def _get_hosted_photo(url: str, limit: int) -> bytes:
    try:
        with httpx.stream("GET", url, timeout=6, follow_redirects=False) as response:
            if response.status_code != 200 or not response.headers.get("content-type", "").lower().startswith("image/"):
                raise PhotoFetchFailed("Instagram photo URL did not return an image")
            data = bytearray()
            for chunk in response.iter_bytes(chunk_size=64 * 1024):
                if len(data) + len(chunk) > limit:
                    raise PhotoFetchFailed("Hosted Instagram photo did not match the expected file size")
                data.extend(chunk)
            return bytes(data)
    except httpx.HTTPError:
        raise PhotoFetchFailed("Instagram photo URL could not be fetched over HTTPS") from None


def _check_tunnel_photo(url: str, path: Path) -> None:
    expected = path.read_bytes()
    for delay in (0, 4, 10, 20):
        time.sleep(delay)
        try:
            if _get_hosted_photo(url, len(expected)) == expected:
                return
        except PhotoFetchFailed:
            pass
    raise PhotoFetchFailed("Instagram media tunnel did not serve the approved photo")


def _facebook_photo_url(entry: dict, path: Path) -> str | None:
    """Use only a verified photo from this mission's already-public Facebook post."""
    from PIL import Image, ImageChops, ImageStat

    facebook = entry["legs"].get("facebook", {})
    if facebook.get("state") != "posted" or facebook.get("visibility") != "public" or not facebook.get("id"):
        return None
    try:
        meta = Meta(account(entry["profile"], "facebook"))
        receipt = meta.get(facebook["id"], fields="id,attachments{media,subattachments}")
        items = (receipt.get("attachments") or {}).get("data") or []
        if str(receipt.get("id")) != str(facebook["id"]) or len(items) != 1 or items[0].get("subattachments"):
            return None
        url = ((items[0].get("media") or {}).get("image") or {}).get("src") or ""
        host = urlsplit(url)
        if host.scheme != "https" or not (host.hostname or "").endswith(".fbcdn.net") or host.username or host.password:
            return None
        data = _get_hosted_photo(url, 12 * 1024 * 1024)
        with Image.open(io.BytesIO(data)) as hosted, Image.open(path) as approved:
            if hosted.format != "JPEG" or hosted.width < min(720, approved.width):
                return None
            if abs(hosted.width / hosted.height - approved.width / approved.height) > 0.01:
                return None
            diff = ImageChops.difference(approved.convert("RGB").resize((256, 256)), hosted.convert("RGB").resize((256, 256)))
            return url if max(ImageStat.Stat(diff).mean) < 4 else None
    except (NotYet, OSError, ValueError):
        return None


def _photo_error(message: str) -> bool:
    return "only photo or video can be accepted as media type" in message.casefold()


def _create_instagram_container(meta: Meta, entry: dict, urls: list[str], caption: str, keep) -> str:
    ai = {"is_ai_generated": "true"} if entry["profile"] == "aibyvineet" else {}
    target = f"{meta.id}/media"
    if entry["form"] == "reel":
        last = {"media_type": "REELS", "video_url": urls[0], "caption": caption, "share_to_feed": "true", "thumb_offset": "1500", **ai}
    elif len(urls) == 1:
        last = {"image_url": urls[0], "caption": caption, **ai}
    else:
        parts = []
        for n, url in enumerate(urls[:10], 1):
            part = str(meta.post(target, {"image_url": url, "is_carousel_item": "true"})["id"])
            if _ready(meta, part, 180) != "FINISHED":
                raise NotYet(f"Instagram did not take picture {n}")
            parts.append(part)
        last = {"media_type": "CAROUSEL", "children": ",".join(parts), "caption": caption, **ai}
    box = str(meta.post(target, last)["id"])
    keep(container=box)  # Reconcile this same container even if the process stops during preparation.
    return box


def instagram(entry: dict, leg: dict, trip, keep) -> dict:
    trip.step("validating")
    meta, caption = Meta(account(entry["profile"], "instagram")), leg["caption"]

    def out() -> dict:
        for n in range(6):
            if row := _on_instagram(meta, caption):
                return {"id": str(row["id"]), "permalink": row.get("permalink")}
            time.sleep(5)
        return {"id": leg.get("media_id") or "", "permalink": None}  # its container says PUBLISHED, and that is proof enough

    box = leg.get("container")
    if box:
        code = _ready(meta, box, 240)
        if code == "PUBLISHED":
            return {**out(), "already": True}
        if code in ("ERROR", "EXPIRED"):  # this container was never published and never can be
            keep(container=None, photo_source_failed=leg.get("photo_source")); box = None
        elif code != "FINISHED":
            raise NotYet("Instagram is still preparing it")
    if not box:
        if row := _on_instagram(meta, caption):
            return {"id": str(row["id"]), "permalink": row.get("permalink"), "already": True}
        trip.step("preparing")
        folder = _path(entry["key"]).parent / "files"
        local_photos = entry["form"] in ("image", "images") and not entry["urls"]
        files = [folder / name for name in entry["files"]]
        failed_source = leg.get("photo_source_failed")
        retry_tunnel = failed_source == "tunnel" or (not failed_source and _photo_error(leg.get("why") or ""))
        fallback = _facebook_photo_url(entry, files[0]) if local_photos and len(files) == 1 and retry_tunnel else None
        public = [fallback] if fallback else entry["urls"]
        source = "facebook" if fallback else "tunnel"
        try:
            with nullcontext("") if public else tunnel(folder, discovery_wait=0 if local_photos else 40) as base:
                urls = public or [f"{base}/{file.name}" for file in files]
                if local_photos and not fallback:
                    for url, path in zip(urls, files):
                        _check_tunnel_photo(url, path)
                trip.step("uploading")
                if local_photos:
                    keep(photo_source=source)
                box = _create_instagram_container(meta, entry, urls, caption, keep)
                code = _ready(meta, box, 600)
                if code in ("ERROR", "EXPIRED"):
                    keep(container=None)
                    if local_photos:
                        raise PhotoFetchFailed(f"Instagram could not prepare the hosted photo ({code})")
                if code != "FINISHED":
                    raise NotYet(f"Instagram could not prepare it ({code or 'no answer'})")
        except RuntimeError as exc:
            if local_photos and (isinstance(exc, PhotoFetchFailed) or _photo_error(str(exc)) or "secure slide tunnel" in str(exc)):
                keep(photo_source_failed=source)
                raise PhotoFetchFailed(f"Instagram could not fetch or prepare the photo from {source}. ONE will use the same mission to retry.") from None
            raise
    trip.step("publishing")
    try:
        keep(media_id=str(meta.post(f"{meta.id}/media_publish", {"creation_id": box}).get("id") or ""))
    except NotYet:
        time.sleep(10)
        if _ready(meta, box, 0) != "PUBLISHED":
            raise
    if leg.get("media_id"):
        try:
            proof = meta.get(leg["media_id"], fields="id,permalink")
            return {"id": leg["media_id"], "permalink": proof.get("permalink")}
        except NotYet:
            pass
    if _ready(meta, box, 60) != "PUBLISHED":
        raise NotYet("Instagram has not confirmed it yet")
    return out()


def _on_facebook(meta: Meta, caption: str) -> dict | None:
    rows = meta.get(f"{meta.id}/published_posts", fields="id,message,permalink_url", limit=25).get("data") or []
    return next((r for r in rows if str(r.get("message") or "").strip() == caption.strip()), None)


def facebook_pictures(entry: dict, leg: dict, trip, keep) -> dict:
    trip.step("validating")
    meta, caption, folder = Meta(account(entry["profile"], "facebook")), leg["caption"], _path(entry["key"]).parent / "files"
    if row := _on_facebook(meta, caption):
        return {"id": row["id"], "permalink": row.get("permalink_url"), "already": True}
    if leg.get("sent_at") and time.time() - leg["sent_at"] < QUIET:
        raise NotYet("Facebook has not shown it yet, so ONE is looking again before it sends anything")
    trip.step("uploading")
    if len(entry["files"]) == 1:
        with (folder / entry["files"][0]).open("rb") as f:
            keep(sent_at=time.time())
            got = meta.post(f"{meta.id}/photos", {"caption": caption, "published": "true"}, files={"source": (entry["files"][0], f, "image/jpeg")})
        post = str(got.get("post_id") or got.get("id") or "")
    else:
        for name in entry["files"][len(leg.get("photos") or []):]:  # hidden pictures; the ones already there are kept
            with (folder / name).open("rb") as f:
                one = str(meta.post(f"{meta.id}/photos", {"published": "false"}, files={"source": (name, f, "image/jpeg")})["id"])
            keep(photos=[*(leg.get("photos") or []), one])
        trip.step("publishing"); keep(sent_at=time.time())
        try:
            got = meta.post(f"{meta.id}/feed", {"message": caption, **{f"attached_media[{n}]": json.dumps({"media_fbid": p}) for n, p in enumerate(leg["photos"])}})
        except NotYet:
            keep(photos=[]); raise
        post = str(got.get("id") or "")
    trip.step("publishing")
    for n in range(6):
        if row := _on_facebook(meta, caption):
            return {"id": row["id"], "permalink": row.get("permalink_url")}
        time.sleep(5)
    if post:
        return {"id": post, "permalink": meta.get(post, fields="id,permalink_url").get("permalink_url")}
    raise NotYet("Facebook has not confirmed it yet")


def facebook_reel(entry: dict, leg: dict, trip, keep) -> dict:
    from types import SimpleNamespace

    from .divya.meta_reels import PublishBlocked, ReelAdapter
    trip.step("validating")
    page, token, _ = account(entry["profile"], "facebook")
    line = ReelAdapter("facebook", {}, resolver=lambda *a: (SimpleNamespace(account_id=page, token=token), "https://graph.facebook.com/v27.0"))
    item = {"media": str(_path(entry["key"]).parent / "files" / entry["files"][0]), "title": entry["title"], "caption": leg["caption"]}
    now = dict(leg.get("reel") or {})
    if now.get("phase") in (None, "create_sent"):  # an unfinished video number is seen by nobody
        now = {}
    elif now.get("remote_id"):
        now["upload_url"] = f"https://rupload.facebook.com/video-upload/v27.0/{now['remote_id']}"
        if now["phase"] in ("publish_sent", "publish_confirm_pending") and time.time() - now.get("asked", 0) > QUIET:
            now["phase"] = "processing"  # step() asks first, and only finishes the same video again if it is still not public

    def persist(state):
        fresh = state.get("phase") != now.get("phase"); now.clear(); now.update(state)
        if fresh and now["phase"] == "publish_sent":
            now["asked"] = time.time(); trip.step("publishing")
        elif fresh and now["phase"] == "upload_sent":
            trip.step("uploading")
        keep(reel={k: v for k, v in now.items() if k != "upload_url"})
    until = time.monotonic() + 900
    while time.monotonic() < until:
        try:
            got = (line.reconcile if now.get("phase") in ("publish_sent", "publish_confirm_pending") else line.step)(item, dict(now), persist)
        except PublishBlocked as exc:
            if now.get("phase") not in ("publish_sent", "publish_confirm_pending"):
                keep(reel=None)
            raise NotYet(str(exc)) from None
        if got["status"] == "PUBLISHED":
            link = now.get("permalink") or ""
            return {"id": now["remote_id"], "permalink": link if link.startswith("http") else "https://www.facebook.com" + link}
        time.sleep(got.get("delay", 15))
    raise NotYet("Facebook has not confirmed the reel yet")


def youtube(entry: dict, leg: dict, trip, keep) -> dict:
    from . import aibyvineet_shorts, imagineindia_shorts
    line = aibyvineet_shorts.line if entry["profile"] == "aibyvineet" else imagineindia_shorts
    video = _path(entry["key"]).parent / "files" / entry["files"][0]
    os.environ["ONE_UNIVERSE_JOIN"] = f"{trip.id}:{trip.stop['i']}" if trip.id else ""  # the uploader records on this same ship
    try:
        if entry["profile"] == "aibyvineet" and entry["form"] == "reel":
            from . import lao_shorts
            row = lao_shorts.deliver(line, entry["key"], video, entry, trip, keep)
        else:
            row = line.after_reel(entry["key"], {**entry["youtube"], "final_video_with_audio": {**(entry["youtube"].get("final_video_with_audio") or {}), "path": str(video)}}, entry["title"])
    finally:
        os.environ.pop("ONE_UNIVERSE_JOIN", None)
    if row["state"] == "switched_off":
        raise universe.SwitchedOff(row.get("why") or "YouTube is switched off")
    if row["state"] not in ("private", "public") or row.get("unverified"):
        raise NotYet(row.get("why") or "YouTube is not finished yet")
    return {"id": row["video_id"], "permalink": row.get("permalink"), "visibility": row["state"]}


def _uploader(how: dict):
    """The one YouTube uploader, bound to exactly the channel, sign-in and ledger the agent had bound it to."""
    import importlib.util
    if how.get("root"):  # Shloka's sign-in is not in the vault; its own client opens it and checks the channel
        from .divya.publishing import client
        mod = client(Path(how["root"]))[0]
    else:
        spec = importlib.util.spec_from_file_location("one_outbox_uploader", UPLOADER)
        mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
        mod.ASSET, mod.ROBOT_CONFIG = how["asset"], Path(how["robot"])
    if how.get("root") and mod.EXPECTED_CHANNEL_ID != how["channel"]:
        raise GiveBack("The channel is not the one the agent asked for")
    mod.EXPECTED_CHANNEL_ID, mod.LEDGER = how["channel"], Path(how["ledger"])
    if how.get("no_chapters"):
        mod.validate_chapters = lambda description: []
    return mod


def carried(entry: dict, leg: dict, trip, keep) -> dict:
    """A video of floor 12 or 13: the agent's own uploader, run by ONE until the private draft is complete and read back."""
    import urllib.error
    how = entry["youtube"]; opt = lambda name: Path(how[name]) if how.get(name) else None  # noqa: E731
    os.environ["ONE_UNIVERSE_JOIN"] = f"{trip.id or ''}:{trip.stop['i']}"
    mod = None
    try:
        mod = _uploader(how)
        if mod.file_sha256(Path(how["video"])) != how["sha"]:
            raise GiveBack("The video file was changed after the agent handed it over")
        prior = mod.ledger_load().get(how["sha"]) or {}
        got = mod.run(Path(how["package"]), video=Path(how["video"]), thumbnail=opt("thumbnail"), synthetic=how["synthetic"], execute=True, finish=bool(prior.get("video_id")),
                      post_comment=how["post_comment"], caption=opt("caption"), caption_language=how["caption_language"])
    except urllib.error.HTTPError as exc:
        from . import youtube_quota
        reason = youtube_quota.reason(exc)
        if reason in youtube_quota.DAILY:
            raise DailyQuota(reason) from None
        if exc.code == 400 and "oauth2" not in str(exc.url or "") and "/token" not in str(exc.url or ""):
            raise GiveBack("YouTube refused this video's details (400). The agent has to correct them") from None
        raise NotYet("Google no longer accepts this sign-in. Sign in again" if exc.code in (400, 401) else f"YouTube answered {exc.code}" + (f" ({reason})" if reason else "")) from None
    except (ValueError, KeyError, FileNotFoundError, PermissionError) as exc:
        raise GiveBack(f"{type(exc).__name__}: {exc}") from exc
    except Exception as exc:
        if mod and isinstance(exc, mod.UploadRefused) and not any(t in str(exc) for t in ("right now by another process", "still reading it", "idempotency lock")):
            raise GiveBack(str(exc)) from exc
        raise
    finally:
        os.environ.pop("ONE_UNIVERSE_JOIN", None)
    keep(report=json.loads(json.dumps({**(leg.get("report") or {}), **got}, default=str)))
    return {"id": got["video_id"], "permalink": f"https://youtu.be/{got['video_id']}", "visibility": "private"}


def sender(entry: dict, platform: str):
    if entry["form"] == "carried":
        return carried
    return {"instagram": instagram, "youtube": youtube, "facebook": facebook_reel if entry["form"] == "reel" else facebook_pictures}[platform]


# ---- the line
def _creative_check(profile, form, files, urls=None, youtube=None):
    if profile not in ("aibyvineet", "planexium"):
        return
    if form == "images" and files and all(Path(f).suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"} for f in files):
        return
    if form == "carried":
        files = [(youtube or {}).get("video")]
    if urls or len(files) != 1 or not files[0]:
        raise universe.WrongForm("Creative hold: one locally verified reel required")
    if profile == "planexium" and form in ("carried", "video"):
        size = universe.shape(files[0])
        if size and (size[1] <= size[0] or size[2] > universe.REEL):
            return
    universe.creative_release(profile, files[0])


def put(key: str, profile: str, kind: str, title: str, caption: str, files: list, route: list[str], *, form: str, youtube: dict | None = None, job: str = "", urls: list[str] | None = None) -> dict:
    """Writes one post down, once. The same key again is the same post, whatever new files somebody brings."""
    path = _path(key)
    if path.is_file():
        # Idempotent lookup. _send rechecks the stored media before delivery.
        return load(key)
    _creative_check(profile, form, files, urls, youtube)
    today = time.strftime("%Y-%m-%d")
    other = next((e for e in entries() if e["profile"] == profile and e["kind"] == kind and e["day"] == today and open_legs(e)), None)
    if other:
        raise RuntimeError(f"Today's earlier {kind.lower()} ({other['title'][:60]}) is still going out, so this second one was not sent")
    folder = path.parent / "files"; folder.mkdir(parents=True, exist_ok=True)
    names = []
    for n, source in enumerate(files, 1):
        names.append(f"{n:02d}{Path(source).suffix.lower()}")
        shutil.copy2(source, folder / names[-1])
    entry = {"key": key, "job": job, "day": today, "created": time.time(), "profile": profile, "kind": kind, "form": form, "title": " ".join(title.split())[:120],
             "caption": caption, "files": names, "route": route, "youtube": youtube or {}, "urls": urls or [], "mission": None, "legs": {p: {"state": "waiting", "tries": 0, "next": 0} for p in route}}
    save(entry)
    return entry


def run(key: str, wait: float = 0) -> dict:
    """Every platform that is due, one by one. A problem on one never stops the others."""
    with _only_one(_path(key).with_name("entry.lock"), wait) as mine:
        entry = load(key)
        if not mine:
            return entry
        due = [p for p in open_legs(entry) if entry["legs"][p]["next"] <= time.time()]
        if not due:
            return entry
        shown = False
        if not entry["mission"]:
            entry["mission"], shown = universe.voyage(entry["profile"], entry["route"], entry["title"], entry["kind"]); save(entry)
        for platform in due:
            leg = entry["legs"][platform]
            keep = lambda **more: (leg.update(more), save(entry))  # noqa: E731
            keep(state="sending", tries=leg["tries"] + 1)
            trip = universe.Flight.leg(entry["profile"], platform, entry["mission"], entry["route"].index(platform), leg["tries"], shown)
            try:
                _creative_check(entry["profile"], entry["form"],
                                [_path(key).parent / "files" / f for f in entry["files"]],
                                entry.get("urls"), entry.get("youtube"))
                universe.require(entry["profile"], platform)
                if "caption" not in leg and platform != "youtube":
                    keep(caption=trip.seo(entry["caption"], entry["title"]))  # fixed from here on, because it is also how the post is found again
                got = sender(entry, platform)(entry, leg, trip, keep)
                keep(state="posted", id=got["id"], permalink=got.get("permalink"), visibility=got.get("visibility", "public"), why="", at=time.strftime("%Y-%m-%dT%H:%M:%S%z"))
                trip.landed(f"{NAME[platform]} shows it.", got.get("permalink"), got.get("visibility", "public"), got["id"] if platform == "youtube" else None, already=bool(got.get("already")))
            except universe.WrongForm as exc:
                keep(state="stuck", why=str(exc))
                trip.failed(str(exc), fix="New verified creative review required before dispatch.", needs_you=True)
            except universe.SwitchedOff as exc:
                keep(state="off", why=str(exc)); trip.skipped(str(exc))
            except DailyQuota as exc:
                from . import youtube_quota
                until = youtube_quota.reset_at()
                keep(state="waiting", next=until, quota_until=until, why=str(exc))
                trip.failed(str(exc), fix="Automatic retry after Pacific quota reset", needs_you=False)
            except GiveBack as exc:
                keep(state="stuck", why=universe.clean(exc)); trip.failed(leg["why"], fix="The agent has to correct the content", needs_you=True)
            except Exception as exc:  # noqa: BLE001 - every other stop is saved and tried again from here
                old = time.time() - entry["created"] > GIVE_UP
                pause = WAITS[min(leg["tries"], len(WAITS)) - 1]
                keep(state="stuck" if old else "waiting", next=time.time() + pause, why=universe.clean(exc if isinstance(exc, NotYet) else f"{type(exc).__name__}: {exc}"))
                trip.failed(leg["why"], fix="Check this account. ONE has stopped trying" if old else f"ONE goes on by itself at {time.strftime('%H:%M', time.localtime(leg['next']))}", needs_you=old or leg["tries"] >= 4)
        if not open_legs(entry) and not any(leg["state"] == "stuck" for leg in entry["legs"].values()):  # a stop that needs somebody stays on the screen
            universe.arrived(entry["mission"], sum(leg["state"] == "posted" for leg in entry["legs"].values()), sum(leg["state"] != "posted" for leg in entry["legs"].values()))
        _tell_manifest(entry)
        return entry


def _tell_manifest(entry: dict) -> None:
    """KAIROS wrote its manifest when the job ended. A post that landed later is noted there too, because it learns from it."""
    leg = entry["legs"].get("instagram") or {}
    if entry["profile"] != "aibyvineet" or leg.get("state") != "posted" or not entry.get("job"):
        return
    try:
        for path in (universe.home().parent / "agent_outputs" / "aibyvineet").glob(f"{entry['job']}*/manifest.json"):
            got = json.loads(path.read_text(encoding="utf-8"))
            if got.get("job_id", entry["job"]) == entry["job"] and not got.get("published"):
                got.update(published=True, publish_blocked_reason="", publish_receipt=receipt(entry, "instagram"))
                path.write_text(json.dumps(got, ensure_ascii=False, indent=2), encoding="utf-8")
    except (OSError, ValueError):
        pass


def receipt(entry: dict, only: str | None = None) -> dict:
    """What happened, for the agent's own report. verified = every ticked platform (or the one asked for) shows it."""
    legs = {p: leg for p, leg in entry["legs"].items() if only in (None, p)}
    done = [p for p, leg in legs.items() if leg["state"] == "posted"]
    ok = bool(done) and all(leg["state"] in ("posted", "off") for leg in legs.values())
    first = legs[done[0]] if done else {}
    return {"status": "published" if ok else "going_out", "verified": ok, "outbox": entry["key"], "mission": entry["mission"], "media_id": first.get("id", ""), "permalink": first.get("permalink") or "",
            "platforms": {p: {"status": leg["state"], "id": leg.get("id", ""), "permalink": leg.get("permalink") or "", "why": leg.get("why", "")} for p, leg in entry["legs"].items()}}


def deliver(key: str, *args, beat=None, **more) -> dict:
    """Writes the post down and sends it from its own process, so that a stopped worker never cuts a post in half."""
    put(key, *args, **more)
    return _send(key, beat)


def _send(key: str, beat=None) -> dict:
    if os.environ.get("PYTEST_CURRENT_TEST"):
        return run(key)
    home().mkdir(parents=True, exist_ok=True)
    with (home() / "outbox.log").open("ab") as log:
        env = {**os.environ, "PYTHONPATH": os.pathsep.join([str(Path(__file__).resolve().parents[2]), os.environ.get("PYTHONPATH", "")]), "PYTHONUTF8": "1"}
        child = subprocess.Popen([sys.executable, "-W", "ignore", "-m", "openjarvis.one_agents.outbox", "--run", key], stdout=log, stderr=log, stdin=subprocess.DEVNULL, env=env,
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        until = time.monotonic() + 3600
        while child.poll() is None and time.monotonic() < until:
            time.sleep(5)
            if beat:
                beat()
    return load(key)


def carry_key(sha: str, channel: str) -> str:
    """The same bytes on the same channel are the same post."""
    return f"yt-{sha[:20]}-{channel[-8:]}"


def carry(profile: str, title: str, how: dict) -> dict:
    """Floors 12 and 13: the uploader hands one finished video over and gets its report back. Short trouble is repaired while
    the agent waits. Longer trouble is told to the agent, and --keep goes on without it."""
    key = carry_key(how["sha"], how["channel"]); path = _path(key); path.parent.mkdir(parents=True, exist_ok=True)
    with _only_one(path.with_name("entry.lock"), 1800) as mine:
        if not mine:
            raise NotYet("ONE is still sending this exact video")
        entry = load(key) if path.is_file() else {"key": key, "day": time.strftime("%Y-%m-%d"), "profile": profile, "kind": "YouTube video", "form": "carried", "caption": "", "files": [],
                                                  "route": ["youtube"], "urls": [], "mission": None, "legs": {"youtube": {"state": "waiting", "tries": 0, "next": 0}}}
        leg = entry["legs"]["youtube"]
        if leg.get("owner_disposition"):
            raise GiveBack("The owner rejected this mission." if leg["owner_disposition"] == "rejected"
                           else "This mission is held for owner review.")
        if leg["state"] != "posted":  # the agent may bring corrected details for the same video
            entry.update(title=" ".join(title.split())[:120], youtube=how, job=JOB.get(), created=time.time(), claimed=False)
            leg.update(state="waiting", next=leg.get("quota_until", 0), tries=0 if leg["state"] == "stuck" else leg["tries"]); save(entry)
    for _ in range(3):
        entry = load(key); leg = entry["legs"]["youtube"]
        if leg.get("quota_until", 0) > time.time() and leg["state"] == "waiting":
            break
        if leg["state"] not in FINAL:
            time.sleep(max(0, min(330, leg["next"] - time.time()))); entry = _send(key); leg = entry["legs"]["youtube"]
        if leg["state"] in FINAL or leg["next"] - time.time() > 330:
            break
    if leg["state"] == "posted":
        with _only_one(path.with_name("entry.lock"), 60) as claimed:
            current = load(key)
            current_leg = current["legs"]["youtube"]
            if not claimed or current_leg.get("owner_disposition") or current_leg["state"] != "posted":
                raise GiveBack("This YouTube delivery is no longer available to the worker.")
            save({**current, "claimed": True})
            return current_leg["report"]
    if leg["state"] == "off":
        raise universe.SwitchedOff(leg["why"])
    if leg["state"] == "stuck":
        raise GiveBack(leg["why"])
    raise NotYet(f"{leg['why']}. ONE keeps this upload and goes on by itself. Nothing has to be made again")


def _wake(entry: dict) -> None:
    """ONE finished the upload after the agent's job had already ended as failed: the same job runs again. Its upload step then
    finds the finished video, so only the agent's own last steps are left. Only jobs that are nothing but delivery are woken."""
    with _only_one(_path(entry["key"]).with_name("entry.lock")) as mine:
        if not mine:
            return
        entry = load(entry["key"])
        leg = entry["legs"]["youtube"]
        if entry.get("claimed") or leg.get("owner_disposition") or leg["state"] != "posted":
            return
        _wake_reviewable(entry)


def _wake_reviewable(entry: dict) -> None:
    from . import runtime
    job = runtime.get_job(entry["job"]) if entry.get("job") else None
    if job and job["status"] == "running":
        return
    if job and job["status"] == "failed":
        task = runtime._json_task(job); brand, stage, action = task.get("brand"), task.get("stage"), task.get("action")
        if job["agent_id"] == "echo" and ((brand == "sonia_travel_vlogs" and stage in (None, "seo_complete", "vista_short_publish")) or (brand == "planexium" and stage == "private_upload")
                                          or (brand == "shloka_by_shloka" and (action in ("private_upload", "shorts_delivery") or (action == "long_publish" and task.get("phase") == "upload")))):
            with runtime._connect() as db:
                db.execute("UPDATE jobs SET status='queued', error='', updated_at=?, resume_count=COALESCE(resume_count,0)+1 WHERE id=? AND status='failed'", (runtime._now(), job["id"]))
            print("woke", job["id"], flush=True)
    save({**entry, "claimed": True})


def note(profile: str, platform: str, title: str, kind: str, remote_id: str, permalink: str | None, evidence: str) -> str:
    """A post that something else already sent, read back from the platform. It is shown as found, not as a flight."""
    mission, _ = universe.voyage(profile, [platform], title, kind, quiet=True)
    trip = universe.Flight.leg(profile, platform, mission, 0, 1, False)
    trip.landed(evidence, permalink, already=True); universe.arrived(mission, 1, 0)
    return mission


def _record_owner_rejection(entry: dict, leg: dict) -> None:
    """Keep the draft identity and retire the matching delivery job."""
    from . import runtime

    uploader = _uploader(entry["youtube"])
    uploader.ledger_record(entry["youtube"]["sha"], owner_disposition="rejected",
                           rejected_mission=entry["mission"], rejected_at=leg["rejected_at"],
                           upload_open=False)
    if entry.get("job"):
        reason = f"Rejected by the owner in ONE Universe ({entry['mission']})."
        with runtime._connect() as db:
            db.execute("UPDATE jobs SET status='cancelled', error=?, updated_at=? "
                       "WHERE id=? AND status IN ('queued','failed','completed')",
                       (reason, runtime._now(), entry["job"]))


def set_review_disposition(mission: str, action: str, expected: dict | None = None):
    """Review a specific YouTube delivery under the same lock used by the worker."""
    if not re.fullmatch(r"POST-\d{4,}", mission) or action not in ("status", "reset", "reject", "return", "reject_private", "private"):
        raise ValueError("Select a ONE outbox mission and a review action.")
    matches = [entry for entry in entries() if entry.get("mission") == mission]
    if len(matches) != 1:
        raise ValueError("This mission has no single outbox record to review.")
    key = matches[0]["key"]
    with _only_one(_path(key).with_name("entry.lock")) as held:
        if not held:
            raise ValueError("ONE is working on this mission. Try again when it is held.")
        entry = load(key)
        if entry.get("mission") != mission or entry["route"] != ["youtube"] or "sha" not in entry.get("youtube", {}):
            raise ValueError("This mission has no supported YouTube delivery to review.")
        leg = entry["legs"]["youtube"]
        if leg["state"] not in ("stuck", "posted") or (action in ("reset", "return") and leg["state"] != "stuck"):
            raise ValueError("Review is available on held and posted YouTube outbox missions.")
        rejected = leg.get("owner_disposition") == "rejected"
        if rejected and action in ("reset", "return"):
            raise ValueError("This mission was rejected by the owner.")
        if action == "return" and leg.get("owner_disposition") != "review":
            raise ValueError("This mission is not held for owner review.")
        if action == "private" and not rejected:
            raise ValueError("Reject this mission before changing its YouTube visibility.")

        privatize = action in ("reject_private", "private")
        checked = None
        if action == "status" or privatize or expected is not None:
            from . import youtube_mission_review

            uploader = _uploader(entry["youtube"])
            checked, access, status = youtube_mission_review.inspect(entry, uploader)
            if action == "status":
                return {**checked, "rejected": rejected}
            if not isinstance(expected, dict) or any(expected.get(k) != checked[k] for k in ("video_id", "visibility")):
                raise ValueError("YouTube status changed. Open the status panel again before confirming.")
            if privatize and checked["visibility"] != "public":
                raise ValueError("Only the verified public video can be made private here.")

        if action != "private":
            disposition, kind = {
                "reset": ("review", "mission.review_reset"),
                "reject": ("rejected", "mission.rejected"),
                "reject_private": ("rejected", "mission.rejected"),
                "return": (None, "mission.review_returned"),
            }[action]
            if disposition == "rejected" and entry.get("job"):
                from . import runtime

                job = runtime.get_job(entry["job"])
                if job and job["status"] not in ("queued", "failed", "cancelled", "completed"):
                    raise ValueError("This delivery job is active. Let it finish before rejecting.")
            if leg.get("owner_disposition") != disposition:
                leg.update(owner_disposition=disposition, tries=0, next=0)
                if disposition == "rejected":
                    leg.update(rejected_at=time.time(), state="stuck", why="Rejected by the owner")
                    entry["claimed"] = True
                save(entry)
            if disposition == "rejected":
                _record_owner_rejection(entry, leg)
            with universe._locked():
                log = universe._read()
                last = next((e for e in reversed(log) if e["mission_id"] == mission and e["type"] != "distribution.destination.privatized"), {})
                if last.get("type") != "distribution." + kind:
                    universe._add([(mission, kind, {"platform": "youtube", "i": 0})], log)

        if privatize:
            video_id = checked["video_id"]
            visibility = youtube_mission_review.make_private(uploader, video_id, access, status)
            checked["visibility"] = visibility
            if visibility == "private":
                uploader.ledger_record(entry["youtube"]["sha"], video_id=video_id, privacy="private")
                leg["visibility"] = "private"
                save(entry)
                universe.write(mission, "destination.privatized", i=0, platform="youtube", video_id=video_id, visibility="private")
            return {"state": "rejected", "youtube": {**checked, "rejected": True}, "private_verified": visibility == "private"}
        return disposition or "returned"


# Floor 13 (Vineet, 2 Jan 2027): a long film that went public goes on to the other ticked platforms by itself.
AFTER_RELEASE = ("toonly_moonly",)


def _after_release() -> list[str]:
    """Only long films, only what the gate marked due. Shorts stay with their own route and the phone."""
    from . import after_youtube
    sent = []
    for e in universe.after_youtube():
        if e["profile"] in AFTER_RELEASE and e["form"] == "post" and not e.get("flight"):
            if e["state"] == "unknown":
                after_youtube.recheck(e)  # asks the platform, never sends again
            elif e["state"] == "due" and not after_youtube.waiting_for(e, time.time()):
                after_youtube.post(e["key"]); sent.append(e["key"])
    return sent


def review_delivery(mission: str, platform: str, action: str) -> dict:
    """Review an unresolved delivery using the same lock and checkpoints as the keeper."""
    if not re.fullmatch(r"POST-\d{4,}", mission) or action not in ("delivery_status", "retry", "reject_delivery"):
        raise ValueError("Select a failed outbox delivery")
    if platform not in NAME or (platform == "youtube" and action != "retry"):
        raise ValueError("Use the YouTube status and rejection controls for that delivery")
    keys = [entry["key"] for entry in entries() if entry.get("mission") == mission]
    if len(keys) != 1:
        raise ValueError("This mission has no single outbox record")
    key = keys[0]
    with _only_one(_path(key).with_name("entry.lock")) as held:
        if not held:
            raise ValueError("ONE is already working on this mission")
        entry = load(key)
        leg = entry["legs"].get(platform, {})
        if leg.get("owner_disposition") or leg.get("state") not in ("waiting", "stuck") or not leg.get("why"):
            raise ValueError("This delivery is no longer awaiting retry")
        if action == "retry":
            if leg.get("quota_until", 0) > time.time():
                raise ValueError("YouTube is still waiting for its quota reset")
            leg.update(state="waiting", next=0)
            save(entry)
            return {"key": key}
        if action == "reject_delivery":
            if "youtube" in entry["legs"] and entry["legs"]["youtube"]["state"] != "posted":
                raise ValueError("Review the YouTube delivery before rejecting this mission")
            for pending in entry["legs"].values():
                if pending["state"] not in ("posted", "off"):
                    pending.update(state="stuck", owner_disposition="rejected", why="Rejected by the owner")
            save(entry)
            universe.write(mission, "mission.rejected", i=entry["route"].index(platform), platform=platform)
            return {"state": "rejected"}
        return {"state": "failed", "can_retry": True, "blockers": []}


def keep_going() -> list[str]:
    with _only_one(home() / "keeper.lock") as mine:
        if not mine:
            return []
        out = []
        for entry in entries():
            if any(entry["legs"][p]["next"] <= time.time() for p in open_legs(entry)):
                try:
                    run(entry["key"]); out.append(entry["key"])
                except Exception as exc:  # noqa: BLE001 - one broken post never holds the others back
                    print(entry["key"], universe.clean(exc), flush=True)
        for entry in entries():
            if entry["form"] == "carried" and not entry.get("claimed") and not open_legs(entry) and entry["legs"]["youtube"]["state"] == "posted":
                try:
                    _wake(entry)
                except Exception as exc:  # noqa: BLE001
                    print(entry["key"], universe.clean(exc), flush=True)
        universe.sweep()
        try:
            out += _after_release()
        except Exception as exc:  # noqa: BLE001
            print("after YouTube", universe.clean(exc), flush=True)
        return out


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if "--run" in sys.argv:
        run(sys.argv[sys.argv.index("--run") + 1], wait=1800)
    elif "--keep" in sys.argv:
        print(time.strftime("%Y-%m-%d %H:%M"), keep_going())
    else:
        for e in entries():
            print(e["day"], e["mission"], e["profile"], e["kind"], "|", e["title"][:50])
            for p in e["route"]:
                print("   ", p, e["legs"][p]["state"], e["legs"][p].get("permalink") or "", e["legs"][p].get("why") or "")
