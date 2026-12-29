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
import shutil
import subprocess
import time
import urllib.request
from contextlib import contextmanager
from pathlib import Path

PLATFORMS = ("youtube", "facebook", "instagram", "tiktok", "linkedin")
# long = where a long video may go; every platform takes reels (the owner's list, 2026-12-25).
# after = where a video goes once it is public on YouTube: a short one as a reel, a long one as a hooked post.
# source = the agent the screen flies the ship from. posts = where an agent can post today. ids = the real accounts.
PROFILES = {
    "aibyvineet": {"floor": "4", "source": "kairos", "posts": ("youtube", "instagram"), "long": (), "ids": ("UCvfkEBI_9SXsgI-vnPPSVZw",)},
    "imagineindia": {"floor": "4", "source": "muse", "posts": ("youtube", "facebook", "instagram"), "long": (), "ids": ("1208655322324462", "28638709669130556", "UCK_XMlM5MZjQ2b1hOgJA7LQ")},
    "shloka_by_shloka": {"floor": "12", "source": "divya", "posts": ("youtube", "facebook", "instagram"), "long": ("youtube",), "after": {"post": ("facebook",), "reel": ()}, "ids": ("UCBT4mvZShb768lDFc6NcUvw",)},
    "sonia_travel_vlogs": {"floor": "12", "source": "vista", "posts": ("youtube",), "long": ("youtube",), "after": {"post": ("facebook",), "reel": ("facebook",)}, "ids": ("UCyqSprXlCEpBXMQRdkstLqA",)},
    "planexium": {"floor": "12", "source": "planexium", "posts": ("youtube", "facebook", "instagram"), "long": ("youtube",), "ids": ("UCuPYr5_YFDy7f_nt-iT6vDQ",)},
    "origin_to_ovation": {"floor": "12", "source": "chandan", "posts": ("youtube",), "long": ("youtube",), "ids": ("UClXpP8uPW7uSe0-APZBK0iw",)},
    "toonly_moonly": {"floor": "13", "source": "praeco", "posts": ("youtube",), "long": ("youtube",), "after": {"post": ("facebook",), "reel": ("facebook", "instagram")}, "ids": ("UCPs1CJKlUK0-Sl3ADhSf0jw",)},
}
# most hashtags, longest caption, and how much of it people see before "more"
SEO = {"instagram": (5, 2200, 125), "facebook": (3, 5000, 125), "tiktok": (5, 2200, 100), "linkedin": (3, 3000, 200)}
STALE = 3 * 3600
DOCK, TRANSIT = 15.0, 6.5  # seconds the ship needs at the station and on its way, only when the screen is really open
REEL = 180  # seconds; YouTube counts an upright video up to here as a Short


class SwitchedOff(RuntimeError):
    """The owner has not ticked this platform for this profile, so nothing was sent."""
    switched_off = True


class WrongForm(RuntimeError):
    """The owner allows only reels for this profile here, and this is not one. Nothing was sent."""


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
        return {p: {q: {"on": q in spec["posts"], "seo": True, **({"music": False} if q in spec.get("after", {}).get("reel", ()) else {}), **saved.get(p, {}).get(q, {})} for q in PLATFORMS} for p, spec in PROFILES.items()}
    except (OSError, ValueError, AttributeError, TypeError) as exc:
        raise SwitchedOff("ONE UNIVERSE cannot read the owner's connection choices, so nothing is posted") from exc


def choose(profile: str, platform: str, key: str, value: bool) -> None:
    if profile not in PROFILES or platform not in PLATFORMS or key not in ("on", "seo", "music") or not isinstance(value, bool):
        raise ValueError("unknown connection")
    with _locked():
        now = connections()
        if key not in now[profile][platform]:  # only where reels follow YouTube is there a music choice
            raise ValueError("unknown connection")
        now[profile][platform][key] = value
        temp = home() / "connections.json.tmp"
        temp.write_text(json.dumps(now, indent=1), encoding="utf-8"); temp.replace(home() / "connections.json")


def require(profile: str, platform: str) -> None:
    if profile not in PROFILES:
        raise SwitchedOff(f"{profile or 'This account'} is not a profile in ONE UNIVERSE, so nothing was sent")
    if not connections()[profile][platform]["on"]:
        raise SwitchedOff(f"{platform} is switched off for {profile} in ONE UNIVERSE, so nothing was sent")


def profile_of(account_id: str) -> str | None:
    return next((p for p, spec in PROFILES.items() if str(account_id) in spec["ids"]), None)


# ---- reels and long videos
def shape(path) -> tuple[int, int, float] | None:
    """Width and height as people see them, and seconds. None when the file cannot be measured."""
    try:
        done = subprocess.run([shutil.which("ffprobe") or "ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                               "stream=width,height:stream_side_data=rotation:format=duration", "-of", "json", str(path)],
                              capture_output=True, text=True, timeout=60, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        got = json.loads(done.stdout); stream = got["streams"][0]
        turned = any(abs(int(float(d.get("rotation") or 0))) % 180 == 90 for d in stream.get("side_data_list") or [])
        wide, high = int(stream["width"]), int(stream["height"])
        return (high, wide, float(got["format"]["duration"])) if turned else (wide, high, float(got["format"]["duration"]))
    except (OSError, ValueError, KeyError, IndexError, TypeError, subprocess.SubprocessError):
        return None


def creative_policy():
    import importlib.util
    src = Path(__file__).resolve().parents[4] / "one-company/floors/floor_04_media/lib/creative_gate.py"
    spec = importlib.util.spec_from_file_location("one_reel_gate", src)
    policy = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(policy)
    return policy


def creative_release(profile, path):
    """Resolve the same fail-closed policy in package and standalone Gate processes."""
    if profile not in ("aibyvineet", "planexium"):
        return
    try:
        return creative_policy().require(profile, path)
    except Exception as error:
        raise WrongForm("Creative hold: nine verified scores of at least 9/10 required. " + str(error)) from error


def form(profile: str, platform: str, path) -> str | None:
    """"reel" or "video" (long). Raises WrongForm where the owner allows only reels. None: could not be measured."""
    got = shape(path)
    kind = None if got is None else "reel" if got[1] > got[0] and got[2] <= REEL else "video"
    if profile == "aibyvineet" or (profile == "planexium" and kind != "video"):
        creative_release(profile, path)
    if kind != "reel" and platform not in PROFILES[profile]["long"]:
        if kind or not PROFILES[profile]["long"]:
            raise WrongForm(f"{profile} posts only upright reels up to {REEL // 60} minutes on {platform}, and this is not one, so nothing was sent" if kind
                            else "This video could not be measured, so nothing was sent")
    return kind


def _after() -> dict:
    path = home() / "after-youtube.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def _save_after(now: dict) -> None:
    temp = home() / "after-youtube.json.tmp"
    temp.write_text(json.dumps(now, indent=1, ensure_ascii=False), encoding="utf-8"); temp.replace(home() / "after-youtube.json")


def after_youtube() -> list[dict]:
    return list(_after().values())


def remember(profile: str, video_id: str, path, title: str, text: str, kind: str | None) -> None:
    """A video is on YouTube as a draft. one_agents/after_youtube.py takes it further once it is public."""
    goes = PROFILES[profile].get("after", {}).get("post" if kind == "video" else "reel", ()) if kind else ()
    try:
        with _locked():
            now = _after()
            for platform in goes:
                now.setdefault(f"{video_id}:{platform}", {"key": f"{video_id}:{platform}", "video_id": video_id, "profile": profile, "platform": platform, "form": "post" if kind == "video" else "reel",
                                                          "path": str(Path(path).resolve()), "size": Path(path).stat().st_size, "title": title, "text": text, "state": "draft", "at": None, "why": ""})
            if goes:
                _save_after(now)
    except Exception:  # noqa: BLE001 - the YouTube upload already worked; a missing note must not look like a failed one
        pass


def keep_after(key: str, **more) -> dict:
    with _locked():
        now = _after(); now[key].update(more); _save_after(now)
        return now[key]


def claim_after(key: str, mission: str | None = None) -> dict | None:
    """Only one process may send, and a send that died is never repeated blindly."""
    with _locked():
        now = _after(); entry = now[key]
        if entry["state"] != "due" or entry.get("flight") != mission:
            return None
        entry.update(state="sending", since=int(time.time())); _save_after(now)
        return dict(entry)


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


def _screen() -> bool:
    """The post is ready: ask ONE UNIVERSE's screen to open, and say whether somebody can see it (owner's order, 2026-12-25).
    It answers within about 25 seconds. Without a screen the post goes at once, exactly as before."""
    where = os.environ.get("ONE_UNIVERSE_SCREEN") or ("" if os.environ.get("PYTEST_CURRENT_TEST") or home() != Path("E:/ONE-Suite/data/one-universe") else "http://127.0.0.1:8420")
    if not where:
        return False
    try:
        ask = urllib.request.Request(where + "/screen", data=b"{}", headers={"X-One-Universe": "gate", "Content-Type": "application/json"}, method="POST")
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(ask, timeout=30) as r:
            return bool(json.load(r).get("shown"))
    except Exception:  # noqa: BLE001 - the picture is never a reason to hold a post back
        return False


def clean(why: object) -> str:
    """An error text can carry a web address with a secret in it. Those never reach the record."""
    text = re.sub(r"(https?://[^\s?'\"]+)\?[^\s'\"]*", r"\1", str(why))
    text = re.sub(r"(?i)\b(\w*token|\w*secret|bearer)\b\W{1,4}[^\s,'\"&}]{8,}", r"\1 hidden", text)
    return re.sub(r"\b(?:IGA|EAA|ya29\.|1//)[\w.\-/]{12,}", "hidden", text)[:240]


class Steps:
    """Turns what a publisher and a file server really do into events for one stop."""
    KIND = {"validating": "validation_started", "preparing": "preparation_started", "uploading": "upload_started", "processing": "processing_started", "publishing": "verification_started"}

    def __init__(self, emit, platform, i=0):
        self.emit, self.at, self.stop, self.mark = emit, "", {"i": i, "platform": platform}, 0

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
        self.profile, self.platform, self.id, self.done, self.alone = profile, platform, None, False, True
        self.stop, self.step = {"i": 0, "platform": platform}, Steps(self.emit, platform)
        if quiet:
            return
        title = " ".join(str(title or kind).split())[:120]
        key = hashlib.sha256("\n".join((profile, platform, title)).encode()).hexdigest()[:16]
        leave = None
        try:
            with _locked():
                log = _read()
                old = next((e["mission_id"] for e in reversed(log) if e.get("key") == key), None)
                mine = [e["type"] for e in log if e["mission_id"] == old] if old else []
                if mine and mine[-1].endswith("destination.failed"):  # the same post, tried again
                    self.id, tries = old, 1 + sum(t.endswith(("departed", "recovery_started")) for t in mine)
                    _add([(old, "destination.recovery_started", {"attempts": tries, **self.stop})], log)
                else:
                    self.id, rows = _launch(log, profile, platform, title, kind, key=key); _add(rows[:1], log); leave = rows[1:]
        except Exception:  # noqa: BLE001
            self.id = None
        if self.id:
            shown = _screen()
            if leave and shown:  # the ship docks and takes the cargo while the owner can see it
                self.emit("mission.launch_scheduled", eta=int(DOCK * 1000), docking=True, floor=PROFILES[profile]["floor"]); time.sleep(DOCK)
            for _, name, data in leave or []:
                self.emit(name, **data)
            if leave and shown:  # it arrives before the upload starts, or it would jump to the planet
                time.sleep(TRANSIT)

    @classmethod
    def leg(cls, profile, platform, mission, i, tries=1, shown=False):
        """One stop of a mission that goes to several platforms (outbox.py). voyage() starts such a mission and arrived() ends it."""
        self = cls(profile, platform, "", "", quiet=True)
        self.id, self.alone, self.stop = mission, False, {"i": i, "platform": platform}
        self.step = Steps(self.emit, platform, i)
        if tries:
            self.emit("destination.departed", eta=6500, **self.stop)
            if shown:
                time.sleep(TRANSIT)
        if tries > 1:
            self.emit("destination.recovery_started", attempts=tries, **self.stop)
        return self

    def skipped(self, why):
        self.done = True; self.emit("destination.skipped", reason=clean(why), code="SWITCHED_OFF", **self.stop)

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
        if self.alone:
            self.emit("mission.completed", landed=1, skipped=0)
        self.done = True

    def receipt(self, got: dict) -> dict:
        """The Instagram and Facebook publishers of floor 4 all answer with this shape."""
        if got.get("verified"):
            self.landed(permalink=got.get("permalink"), already=got.get("status") == "already_published")
        return got

    def failed(self, why, fix=None, needs_you=False):
        if self.done:
            return
        if fix:  # the outbox goes on by itself from the saved step
            self.done = True
            self.emit("destination.failed", code="STOPPED", outbox="NEEDS_YOU" if needs_you else "RETRY", reason=clean(why) or "It stopped.", fix=fix, **self.stop)
            return
        unsure = self.step.at in ("processing", "publishing"); self.done = True
        self.emit("destination.failed", code="OUTCOME_UNKNOWN" if unsure else "UPLOAD_FAILED", outbox="UNKNOWN" if unsure else "RETRY", reason=clean(why) or "It stopped.",
                  fix="Check the platform first" if unsure else "The agent will try again", **self.stop)


def begin(profile: str, platform: str, title: str, kind: str = "Post") -> Flight:
    """Raises SwitchedOff before anything is sent. A mission the owner launched by hand records itself (tools/live.py)."""
    require(profile, platform)
    if os.environ.get("ONE_UNIVERSE_JOIN"):  # the outbox has this ship in the air already; its process sends one post at a time
        mission, i = os.environ["ONE_UNIVERSE_JOIN"].split(":")
        trip = Flight.leg(profile, platform, mission, int(i), 0); trip.landed = trip.failed = lambda *a, **k: None
        return trip
    return Flight(profile, platform, title, kind, quiet=bool(os.environ.get("ONE_UNIVERSE_FLIGHT")))


def voyage(profile: str, route: list[str], title: str, kind: str, quiet: bool = False) -> tuple[str | None, bool]:
    """One post for several platforms: (mission, can somebody see it). Docks once; the outbox then visits each stop."""
    try:
        with _locked():
            log = _read(); mission, rows = _launch(log, profile, route[0], title, kind); rows[0][2]["route"] = list(route); _add(rows[:1], log)
    except Exception:  # noqa: BLE001 - recording never stops a post
        return None, False
    shown = not quiet and _screen()
    try:
        if shown:
            write(mission, "mission.launch_scheduled", eta=int(DOCK * 1000), docking=True, floor=PROFILES[profile]["floor"]); time.sleep(DOCK)
        write(mission, "mission.launched")
    except Exception:  # noqa: BLE001
        pass
    return mission, shown


def arrived(mission: str | None, landed: int, skipped: int) -> None:
    try:
        if mission:
            write(mission, "mission.completed", landed=landed, skipped=skipped)
    except Exception:  # noqa: BLE001
        pass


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
            now = _after(); mine = [e for e in now.values() if e["video_id"] == video_id and e["state"] in ("draft", "due")]
            for e in mine:
                e.update(state="due", at=at)
            if mine:
                _save_after(now)
    except Exception:  # noqa: BLE001
        pass
    if os.environ.get("ONE_UNIVERSE_JOIN"):  # the outbox records this landing itself, as public
        return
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
        done = {e["mission_id"] for e in log if e["type"].endswith(("mission.completed", "mission.rejected"))}
        route = {e["mission_id"]: e["route"][0] for e in log if "route" in e}
        rows = [(m, "destination.failed", {"code": "OUTCOME_UNKNOWN", "outbox": "UNKNOWN", "reason": "The program stopped without saying how it ended.", "fix": "Check the platform first", "i": e.get("i", 0), "platform": e.get("platform") or route[m]})
                for m, e in last.items() if m not in done and not e["type"].endswith(("destination.failed", "mission.review_reset", "mission.review_returned")) and time.time() * 1000 - e["t"] > STALE * 1000]
        if rows:
            _add(rows, log)
        now = _after(); dead = [e for e in now.values() if e["state"] == "sending" and time.time() - e.get("since", 0) > STALE]
        for e in dead:
            e.update(state="unknown" if e.get("finishing") else "failed", why="The program stopped while sending it. Check the platform first.")
        if dead:
            _save_after(now)
