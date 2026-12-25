"""ONE UNIVERSE's gate: every agent of floors 4, 12 and 13 posts through here (owner's order, 2026-12-25).

The owner ticks, per profile and platform, where it may post (data/one-universe/connections.json, set on the
Connections screen). A door that publishes calls ``flight()``: it refuses when the box is off, fits the caption to the
platform when auto SEO is on, and writes each real step to data/one-universe/events.jsonl, which the screen shows.
It replaces no other gate: approvals, private-first and OLYMPUS stay where they are. It never sees a token.

Standard library only, because the YouTube uploader and the LAO robot load this file by path in other Pythons.
"""
from __future__ import annotations

import hashlib
import json
import msvcrt
import os
import re
import time
from contextlib import contextmanager
from pathlib import Path

PLATFORMS = ("youtube", "facebook", "instagram", "tiktok", "linkedin")
# source = the agent the screen flies the ship from. posts = where an agent can post today. ids = the real accounts.
PROFILES = {
    "aibyvineet": {"floor": "4", "source": "kairos", "posts": ("instagram",), "ids": ()},
    "imagineindia": {"floor": "4", "source": "muse", "posts": ("facebook", "instagram"), "ids": ("1208655322324462", "28638709669130556", "UCK_XMlM5MZjQ2b1hOgJA7LQ")},
    "shloka_by_shloka": {"floor": "12", "source": "divya", "posts": ("youtube", "facebook", "instagram"), "ids": ("UCBT4mvZShb768lDFc6NcUvw",)},
    "sonia_travel_vlogs": {"floor": "12", "source": "vista", "posts": ("youtube",), "ids": ("UCyqSprXlCEpBXMQRdkstLqA",)},
    "planexium": {"floor": "12", "source": "planexium", "posts": ("youtube",), "ids": ("UCuPYr5_YFDy7f_nt-iT6vDQ",)},
    "origin_to_ovation": {"floor": "12", "source": "chandan", "posts": ("youtube",), "ids": ("UClXpP8uPW7uSe0-APZBK0iw",)},
    "toonly_moonly": {"floor": "13", "source": "praeco", "posts": ("youtube",), "ids": ("UCPs1CJKlUK0-Sl3ADhSf0jw",)},
}
# most hashtags, longest caption, and how much of it people see before "more"
SEO = {"instagram": (5, 2200, 125), "facebook": (3, 5000, 125), "tiktok": (5, 2200, 100), "linkedin": (3, 3000, 200)}
STALE = 3 * 3600


class SwitchedOff(RuntimeError):
    """The owner has not ticked this platform for this profile, so nothing was sent."""
    switched_off = True


def home() -> Path:
    if os.environ.get("ONE_UNIVERSE_HOME"):
        return Path(os.environ["ONE_UNIVERSE_HOME"])
    return Path(os.environ.get("OPENJARVIS_HOME") or "E:/ONE-Suite/data") / "one-universe"


@contextmanager
def _locked():
    """One writer at a time across all of ONE's processes; Windows frees the lock if a process dies."""
    home().mkdir(parents=True, exist_ok=True)
    with (home() / "events.lock").open("a+b") as f:
        until = time.monotonic() + 15
        while True:
            try:
                f.seek(0); msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1); break
            except OSError:
                if time.monotonic() > until:
                    raise
                time.sleep(.05)
        try:
            yield
        finally:
            f.seek(0); msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)


# ---- the owner's choices
def connections() -> dict:
    """{profile: {platform: {"on", "seo"}}}. Before the owner's first choice: exactly what already posts today."""
    path = home() / "connections.json"
    try:
        saved = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
        return {p: {q: {"on": q in spec["posts"], "seo": True, **saved.get(p, {}).get(q, {})} for q in PLATFORMS} for p, spec in PROFILES.items()}
    except (OSError, ValueError, AttributeError, TypeError) as exc:
        raise SwitchedOff("ONE UNIVERSE cannot read the owner's connection choices, so nothing is posted") from exc


def choose(profile: str, platform: str, key: str, value: bool) -> None:
    if profile not in PROFILES or platform not in PLATFORMS or key not in ("on", "seo") or not isinstance(value, bool):
        raise ValueError("unknown connection")
    with _locked():
        now = connections(); now[profile][platform][key] = value
        temp = home() / "connections.json.tmp"
        temp.write_text(json.dumps(now, indent=1), encoding="utf-8"); temp.replace(home() / "connections.json")


def require(profile: str, platform: str) -> None:
    if profile not in PROFILES:
        raise SwitchedOff(f"{profile or 'This account'} is not a profile in ONE UNIVERSE, so nothing was sent")
    if not connections()[profile][platform]["on"]:
        raise SwitchedOff(f"{platform} is switched off for {profile} in ONE UNIVERSE, so nothing was sent")


def profile_of(account_id: str) -> str | None:
    return next((p for p, spec in PROFILES.items() if str(account_id) in spec["ids"]), None)


# ---- SEO, different for each platform
TAG = re.compile(r"(?<![\w&/])#[^\W_][\w\u0900-\u097F]*")
WORD = re.compile(r"[\w\u0900-\u097F]{4,}")


def fit(platform: str, caption: str, title: str = "") -> tuple[str, list[str]]:
    """The same caption, fitted to one platform. It moves and trims; it never writes a new claim or a new hashtag."""
    if platform not in SEO:
        return caption, []
    most, longest, seen = SEO[platform]
    did, text = [], caption.strip()
    found = TAG.findall(text)
    tags = [t for i, t in enumerate(found) if t.casefold() not in {f.casefold() for f in found[:i]}]
    if len(tags) > most:
        body = re.sub(r"[ \t]+\n", "\n", re.sub(r"[ \t]{2,}", " ", TAG.sub("", text))).strip()
        text = body + "\n\n" + " ".join(tags[:most]); did.append(f"{len(tags)} hashtags cut to {most}")
    topic = set(WORD.findall(title.casefold()))
    if topic and not topic & set(WORD.findall(text[:seen].casefold())):
        text = title.strip() + "\n\n" + text; did.append("topic moved to the first line")
    if len(text) > longest:
        tail = " ".join(tags[:most]); room = longest - len(tail) - 2
        text = text[:room].rsplit(" ", 1)[0].rstrip() + "\n\n" + tail; did.append(f"cut to {longest} characters")
    return text, did


def check_youtube(snippet: dict) -> list[str]:
    """YouTube packages are written and approved by ARES or PRAECO, so this only checks them and changes nothing."""
    title, text, tags = str(snippet.get("title") or ""), str(snippet.get("description") or ""), snippet.get("tags") or []
    topic, out = set(WORD.findall(title.casefold())), []
    if not 0 < len(title) <= 100:
        out.append("title is not 1 to 100 characters")
    if topic and not topic & set(WORD.findall(text[:200].casefold())):
        out.append("topic is missing from the first lines of the description")
    if not tags:
        out.append("no tags")
    return out


# ---- the record
def _read() -> list[dict]:
    path = home() / "events.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()] if path.is_file() else []


def _add(rows: list[tuple[str, str, dict]], log: list[dict]) -> None:
    """Call it holding the lock, with the log read under that same lock, so numbers never repeat."""
    seq, now = (log[-1]["seq"] if log else 0), int(time.time() * 1000)
    with (home() / "events.jsonl").open("a", encoding="utf-8") as f:
        for n, (mission, kind, data) in enumerate(rows, 1):
            f.write(json.dumps({"seq": seq + n, "t": now, "type": "distribution." + kind, "mission_id": mission, "simulated": False, **data}, ensure_ascii=False) + "\n")


def write(mission: str, kind: str, **data) -> None:
    with _locked():
        _add([(mission, kind, data)], _read())


def _launch(log: list[dict], profile: str, platform: str, title: str, kind: str, **more) -> tuple[str, list[tuple[str, str, dict]]]:
    n = max((int(e["mission_id"][5:]) for e in log if e["mission_id"].startswith("POST-")), default=0) + 1
    mission, spec = f"POST-{n:04d}", PROFILES[profile]
    return mission, [(mission, "mission.created", {"source": spec["source"], "asset": mission, "title": title, "kind": kind, "brand": profile, "floor": spec["floor"], "route": [platform], "scenario": "Agent's post", **more}),
                     (mission, "mission.launched", {}), (mission, "destination.departed", {"eta": 6500, "i": 0, "platform": platform})]


def clean(why: object) -> str:
    """An error text can carry a web address with a secret in it. Those never reach the record."""
    text = re.sub(r"(https?://[^\s?'\"]+)\?[^\s'\"]*", r"\1", str(why))
    text = re.sub(r"(?i)\b(\w*token|\w*secret|bearer)\b\W{1,4}[^\s,'\"&}]{8,}", r"\1 hidden", text)
    return re.sub(r"\b(?:IGA|EAA|ya29\.|1//)[\w.\-/]{12,}", "hidden", text)[:240]


class Steps:
    """Turns what a publisher and a file server really do into events for one stop."""
    KIND = {"validating": "validation_started", "preparing": "preparation_started", "uploading": "upload_started", "processing": "processing_started", "publishing": "verification_started"}

    def __init__(self, emit, platform):
        self.emit, self.at, self.stop, self.mark = emit, "", {"i": 0, "platform": platform}, 0

    def __call__(self, name):
        self.at, self.mark = name, 0
        self.emit("destination." + self.KIND[name], eta={"preparing": 40000, "processing": 30000}.get(name, 9000), **self.stop)

    def sent(self, done, size):
        if self.at != "uploading":
            return
        q = min(3, done * 4 // max(1, size))
        while self.mark < q:
            self.mark += 1; self.emit("destination.upload_progressed", progress=self.mark * 25, **self.stop)
        if done >= size:
            self("processing")


class Flight:
    """One real post on its way. Recording is best effort: a full disk must never stop or repeat a post."""

    def __init__(self, profile, platform, title, kind, quiet=False):
        self.profile, self.platform, self.id, self.done = profile, platform, None, False
        self.stop, self.step = {"i": 0, "platform": platform}, Steps(self.emit, platform)
        if quiet:
            return
        title = " ".join(str(title or kind).split())[:120]
        key = hashlib.sha256("\n".join((profile, platform, title)).encode()).hexdigest()[:16]
        try:
            with _locked():
                log = _read()
                old = next((e["mission_id"] for e in reversed(log) if e.get("key") == key), None)
                mine = [e["type"] for e in log if e["mission_id"] == old] if old else []
                if mine and mine[-1].endswith("destination.failed"):  # the same post, tried again
                    self.id, tries = old, 1 + sum(t.endswith(("departed", "recovery_started")) for t in mine)
                    _add([(old, "destination.recovery_started", {"attempts": tries, **self.stop})], log)
                else:
                    self.id, rows = _launch(log, profile, platform, title, kind, key=key); _add(rows, log)
        except Exception:  # noqa: BLE001
            self.id = None

    def emit(self, kind, **data):
        try:
            if self.id:
                write(self.id, kind, **data)
        except Exception:  # noqa: BLE001
            pass

    def seo(self, caption: str, title: str = "") -> str:
        if not connections()[self.profile][self.platform]["seo"]:
            return caption
        text, did = fit(self.platform, caption, title)
        self.emit("destination.seo_applied", note=", ".join(did) or "caption already fits", **self.stop)
        return text

    def seo_check(self, snippet: dict) -> None:
        if connections()[self.profile][self.platform]["seo"]:
            self.emit("destination.seo_applied", note="; ".join(check_youtube(snippet)) or "the agent's package passes", **self.stop)

    def landed(self, evidence="Read back from the platform.", permalink=None, visibility="public", video_id=None, already=False):
        if already:
            self.emit("destination.reconciled", reason="It was already there, so nothing was uploaded again.", **self.stop)
        self.emit("destination.published", attempts=1, eta=1300, evidence=evidence, permalink=permalink or None, visibility=visibility, video_id=video_id, **self.stop)
        self.emit("mission.completed", landed=1, skipped=0); self.done = True

    def receipt(self, got: dict) -> dict:
        """The Instagram and Facebook publishers of floor 4 all answer with this shape."""
        if got.get("verified"):
            self.landed(permalink=got.get("permalink"), already=got.get("status") == "already_published")
        return got

    def failed(self, why):
        if self.done:
            return
        unsure = self.step.at in ("processing", "publishing"); self.done = True
        self.emit("destination.failed", code="OUTCOME_UNKNOWN" if unsure else "UPLOAD_FAILED", outbox="UNKNOWN" if unsure else "RETRY", reason=clean(why) or "It stopped.",
                  fix="Check the platform first" if unsure else "The agent will try again", **self.stop)


def begin(profile: str, platform: str, title: str, kind: str = "Post") -> Flight:
    """Raises SwitchedOff before anything is sent. A mission the owner launched by hand records itself (tools/live.py)."""
    require(profile, platform)
    return Flight(profile, platform, title, kind, quiet=bool(os.environ.get("ONE_UNIVERSE_FLIGHT")))


@contextmanager
def flight(profile: str, platform: str, title: str, kind: str = "Post"):
    trip = begin(profile, platform, title, kind)
    try:
        yield trip
    except BaseException as exc:
        trip.failed(f"{type(exc).__name__}: {exc}"); raise
    trip.failed("It ended without a receipt.")  # does nothing after landed()


def released(profile: str, video_id: str, at: str | None = None) -> None:
    """A private YouTube draft became public, or got a time to. Shown on the mission that uploaded it."""
    try:
        with _locked():
            log = _read()
            data = {"i": 0, "platform": "youtube", "visibility": "scheduled" if at else "public", "at": at, "permalink": f"https://youtu.be/{video_id}", "video_id": video_id}
            old = next((e["mission_id"] for e in reversed(log) if e.get("video_id") == video_id and e["type"].endswith("destination.published")), None)
            if old:
                _add([(old, "destination.released", data)], log); return
            mission, rows = _launch(log, profile, "youtube", f"YouTube video {video_id}", "Release of an earlier draft")
            _add(rows + [(mission, "destination.published", {"attempts": 1, "eta": 1300, "evidence": "YouTube accepted the change.", **data}), (mission, "mission.completed", {"landed": 1, "skipped": 0})], log)
    except Exception:  # noqa: BLE001 - the video is already public; a missing note must not look like a failed release
        pass


def sweep() -> None:
    """A post whose program died would look active for ever. After three silent hours the screen says so."""
    with _locked():
        log = _read(); last = {e["mission_id"]: e for e in log if e["mission_id"].startswith("POST-")}
        done = {e["mission_id"] for e in log if e["type"].endswith("mission.completed")}
        route = {e["mission_id"]: e["route"][0] for e in log if "route" in e}
        rows = [(m, "destination.failed", {"code": "OUTCOME_UNKNOWN", "outbox": "UNKNOWN", "reason": "The program stopped without saying how it ended.", "fix": "Check the platform first", "i": 0, "platform": route[m]})
                for m, e in last.items() if m not in done and not e["type"].endswith("destination.failed") and time.time() * 1000 - e["t"] > STALE * 1000]
        if rows:
            _add(rows, log)
