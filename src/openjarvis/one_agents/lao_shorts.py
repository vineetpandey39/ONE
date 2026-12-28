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
            for other in base.glob("*.mp4"):
                if other != master and mod._session_file(other).exists() and mod.file_sha256(other) == digest:
                    raise NotYet("Matching file already has an API upload session")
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
    rows = page.locator('ytcp-video-row')
    page.locator("ytcp-video-section-content").first.wait_for()
    page.get_by_text(re.compile(r"\d+\s*[–-]\s*\d+\s+of\s+\d+|No content available|No Shorts", re.I)).first.wait_for()
    for _ in range(500):
        content = page.locator("body").inner_text()
        counter = re.search(r"(\d+)\s*[–-]\s*(\d+)\s+of\s+([\d,]+)", content)
        if not counter:
            if re.search(r"No content available|No Shorts", content, re.I) and not rows.count():
                return
            raise RuntimeError("Cannot verify Studio Shorts list")
        first, last, total = (int(n.replace(",","")) for n in counter.groups())
        if rows.count() != last - first + 1:
            raise RuntimeError("Incomplete Studio list; retry later")
        for row in rows.all_inner_texts():
            if title.casefold() in row.casefold() or Path(mark["package"]["master"]).stem.replace("-"," ") in row:
                raise RuntimeError("Possible existing Short in Studio; review before sending")
        if last == total:
            return
        page.get_by_role("button",name=re.compile("Next page", re.I)).first.click()
        page.get_by_text(counter[0],exact=True).first.wait_for(state="hidden")
    raise RuntimeError("Could not check all Shorts")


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
        check_matches(page, mark)
        raise RuntimeError("Uncertain Studio submission; existing draft must be reconciled, never re-upload")
    pkg = mark["package"]
    check_matches(page, mark)
    page.get_by_role("button", name="Create", exact=True).click()
    page.get_by_role("menuitem", name="Upload videos", exact=True).click()
    with page.expect_file_chooser() as uploading:
        page.get_by_role("button", name="Select files", exact=True).click()
    universe.require("aibyvineet","youtube")
    if not page.locator(f'a[href="/channel/{CHANNEL}"]').count():
        raise RuntimeError("Channel changed during upload preparation")
    trip.step("uploading")
    save(started=time.time())
    uploading.value.set_files(pkg["master"])
    title = page.get_by_role("textbox",name=re.compile("Add a title"))
    title.wait_for(timeout=60000)
    url = page.locator("a[href*='youtu.be/']:visible,a[href*='/shorts/']:visible").filter(
        has_text=re.compile(r"^https://(youtu\.be/|youtube\.com/shorts/)"))
    url.wait_for(timeout=60000)
    vid = re.search(r"(?:youtu.be/|/shorts/)([\w-]{11})", url.get_attribute("href"))[1]
    save(id=vid)
    title.fill(pkg["recommended_title"]+" #Shorts")
    page.get_by_role("textbox",name=re.compile("Tell viewers")).fill(pkg["description"])
    page.get_by_role("radio",name=re.compile("not made for kids")).click()
    more = page.get_by_text("Show more",exact=True)
    if more.is_visible():
        more.click()
    page.get_by_role("radio",name="Yes, AI was used",exact=True).click()
    page.get_by_role("textbox", name="Tags",exact=True).fill(",".join(pkg["tags"])+",")
    language = page.get_by_role("button",name=re.compile("^Video language ")).last
    if language.is_visible() and "Hindi" not in language.inner_text():
        language.click()
        page.get_by_role("option",name="Hindi",exact=True).click()
    page.get_by_text(re.compile(r"Checks complete.*No issues found",re.I)).first.wait_for(timeout=240000)
    for step in ["Video elements","Checks","Visibility"]:
        page.get_by_role("button",name="Next",exact=True).click()
        page.get_by_role("tab",name=step,selected=True,exact=True).wait_for()
    public = mark["public"]
    page.get_by_role("radio",name="Public" if public else "Private",exact=True).click()
    universe.require("aibyvineet","youtube")
    page.get_by_role("button",name="Publish" if public else "Save",exact=True).click()
    page.get_by_role("button",name="Publish" if public else "Save",exact=True).wait_for(state="hidden",timeout=90000)
    trip.step("publishing")
    verify(page, mark, save)
