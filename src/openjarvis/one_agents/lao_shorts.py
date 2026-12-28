"""AI by Vineet Shorts. Gate owns delivery; LAO uses the dedicated Studio profile only."""
from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request
from contextlib import contextmanager
from pathlib import Path

from . import universe

CHANNEL = "UCvfkEBI_9SXsgI-vnPPSVZw"
PROFILE = Path.home() / ".lao/browser-sessions/aibyvineet-youtube"
BASE = "https://studio.youtube.com"
ENDPOINT = "http://127.0.0.1:9247"


def quota_error(exc):
    if not isinstance(exc, urllib.error.HTTPError) or exc.code != 403:
        return False
    try:
        reasons = {e["reason"] for e in json.loads(exc.read())["error"]["errors"]}
        return reasons == {"quotaExceeded"}
    except (ValueError, KeyError, TypeError, OSError):
        return False


def write(path, value):
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", encoding="utf8") as f:
        json.dump(value, f, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    tmp.replace(path)


def deliver(line, key, video, entry, trip, keep):
    from .outbox import _only_one, NotYet
    if line.CHANNEL_ID != CHANNEL or entry["profile"] != "aibyvineet":
        raise ValueError("Unexpected Studio channel")
    universe.require("aibyvineet", "youtube")
    universe.form("aibyvineet", "youtube", video)
    base = line.home()
    mod = line.uploader()
    digest = mod.file_sha256(video)
    state = base / ("studio-" + digest + ".json")
    master = base / (key + ".mp4")
    with _only_one(base / "studio-gate.lock") as mine:
        if not mine:
            raise NotYet("Another AI Station delivery is in progress")
        if master.exists() and mod.file_sha256(master) != digest:
            raise NotYet("Job already belongs to another file")
        mark = json.loads(state.read_text(encoding="utf8")) if state.exists() else {}
        if mark and (mark["channel"], mark["sha"]) != (CHANNEL, digest):
            raise NotYet("Studio receipt mismatch")
        prior = mod.ledger_load().get(digest) or {}
        sent = line._read("sent.json").get(key, {})
        if prior.get("video_id") and prior.get("delivery_verified_at") and not mark:
            if sent.get("video_id") and not sent.get("unverified"):
                return sent
            if not sent.get("video_id"):
                vid = prior["video_id"]
                return dict(video_id=vid, state=prior.get("privacy","private"),
                            permalink=f"https://youtube.com/shorts/{vid}")
        if not mark:
            row = line.after_reel(key, {**entry["youtube"], "final_video_with_audio": {"path": str(video)}}, entry["title"])
            if not row.get("quota_exceeded") or row.get("video_id"):
                return row
            prior = mod.ledger_load().get(digest) or {}
            if prior.get("video_id") or mod._session_file(master).exists() or sent.get("video_id"):
                raise NotYet("Resume existing API upload only; no Studio re-upload")
            if any(mod.file_sha256(p)==digest and mod._session_file(p).exists() for p in base.glob("*.mp4")):
                raise NotYet("Same file has an API upload session")
            mark = dict(channel=CHANNEL, sha=digest, key=key, public=bool(line._read("settings.json").get("always")),
                        package=line.package(entry["youtube"], master, entry["title"]))
        def save(**fields):
            mark.update(fields)
            write(state, mark)
        if prior.get("video_id") and prior["video_id"] != mark.get("id"):
            raise NotYet("Existing API video conflicts with Studio receipt")
        if not mark.get("verified"):
            keep(transport="LAO Studio", sha256=digest)
            trip.step("validating")
            with browser() as page:
                submit(page, mark, save, trip)
        vid = mark["id"]
        row = dict(title=entry["title"], video_id=vid, state=mark["visibility"],
                   permalink=f"https://youtube.com/shorts/{vid}", transport="LAO Studio",
                   at=time.strftime("%Y-%m-%dT%H:%M:%S%z"))
        mod.ledger_record(digest, video_id=vid, title=row["title"], privacy=row["state"], upload_open=False,
                          delivery_verified_at=row["at"], transport="LAO Studio")
        line._write("sent.json", {**line._read("sent.json"), key:row})
        return row


@contextmanager
def browser():
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        try:
            with urllib.request.urlopen(ENDPOINT + "/json/version", timeout=2):
                pass
        except OSError:
            ctx = p.chromium.launch_persistent_context(str(PROFILE), channel="chrome", headless=True)
            own = True
        else:
            ctx = p.chromium.connect_over_cdp(ENDPOINT).contexts[0]
            own = False
        page = ctx.new_page()
        page.set_default_timeout(18000)
        try:
            yield page
        finally:
            if own:
                ctx.close()
            elif not page.is_closed():
                page.close()


def channel(page):
    page.goto(BASE+"/channel/"+CHANNEL+"/videos/short", wait_until="domcontentloaded")
    if not page.url.startswith(BASE+"/channel/"+CHANNEL+"/"):
        raise RuntimeError("Sign in to AI Station By Vineet in LAO")
    page.locator("ytcp-channel-dashboard,ytcp-video-section,ytcp-video-list,ytcp-video-section-content").first.wait_for()
    if not page.url.startswith(BASE+"/channel/"+CHANNEL+"/") or not re.search(
            r"AI Station By Vineet", page.locator("body").inner_text(), re.I):
        raise RuntimeError("Studio did not verify AI Station By Vineet")


def check_matches(page, mark):
    title = mark["package"]["recommended_title"]
    search = page.locator('input#query, input[placeholder*="Search across your channel"]').first
    search.fill(title)
    page.wait_for_timeout(1300)
    area = page.locator("ytcp-search-dialog:visible,ytcp-search-results:visible,ytcp-search-content:visible").first
    area.wait_for()
    text = area.inner_text()
    if not re.search(r"No results|No videos found|No matching", text, re.I):
        raise RuntimeError("Studio search has a possible existing Short; no new upload")
    page.keyboard.press("Escape")


def verify(page, mark, save):
    vid = mark["id"]
    if not re.fullmatch(r"[\w-]{11}", vid):
        raise ValueError("Invalid Studio video ID")
    channel(page)
    link = page.locator(f'ytcp-video-row a[href*="/video/{vid}/edit"]').first
    link.wait_for(state="attached", timeout=45000)
    row = link.locator("xpath=ancestor::ytcp-video-row[1]")
    visibility = "public" if mark["public"] else "private"
    if (mark["package"]["recommended_title"] not in row.inner_text()
            or not re.search(r"(?im)^"+visibility+r"$", row.inner_text())
            or re.search(r"Uploading|Processing|Failed|Draft|Blocked", row.inner_text(), re.I)):
        raise RuntimeError("Awaiting Studio readback of the same Short")
    save(verified=True, visibility=visibility)


def submit(page, mark, save, trip):
    channel(page)
    if mark.get("id"):
        return verify(page, mark, save)
    if mark.get("started"):
        raise RuntimeError("Uncertain Studio submission; existing draft must be reconciled, never re-upload")
    pkg = mark["package"]
    check_matches(page, mark)
    page.locator("#create-icon").first.click()
    page.locator("#text-item-0").first.click()
    file = page.locator('input[type=file]').first
    file.wait_for(state="attached")
    universe.require("aibyvineet","youtube")
    trip.step("uploading")
    save(started=time.time())
    file.set_input_files(pkg["master"])
    dialog = page.locator("ytcp-uploads-dialog")
    title = dialog.locator("#title-textarea #textbox")
    title.wait_for(timeout=60000)
    url = dialog.locator("a[href*='youtu.be/'],a[href*='/shorts/']").first
    url.wait_for(state="attached",timeout=60000)
    vid = re.search(r"(?:youtu.be/|/shorts/)([\w-]{11})", url.get_attribute("href"))[1]
    save(id=vid)
    title.fill(pkg["recommended_title"]+" #Shorts")
    dialog.locator("#description-textarea #textbox").fill(pkg["description"])
    dialog.locator('[name="VIDEO_MADE_FOR_KIDS_NOT_MFK"]').first.click()
    dialog.locator('#toggle-button').first.click()
    dialog.locator('[name="VIDEO_CONTAINS_SYNTHETIC_MEDIA_YES"], [name="VIDEO_ALTERED_CONTENT_YES"]').first.click()
    for _ in range(3):
        dialog.locator("#next-button").click()
        page.wait_for_timeout(700)
    dialog.locator('[name="PRIVATE"]').first.click()
    dialog.get_by_text(re.compile("Upload complete|Checks complete|Processing complete", re.I)).first.wait_for(timeout=240000)
    if mark["public"]:
        dialog.locator('[name="PUBLIC"]').first.click()
    universe.require("aibyvineet","youtube")
    dialog.locator("#done-button").click()
    dialog.wait_for(state="hidden",timeout=90000)
    trip.step("publishing")
    verify(page, mark, save)
