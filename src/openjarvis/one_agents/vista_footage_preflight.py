"""Cheap pre-script check that a VISTA topic's named places have place-proven stock.

The hard location-proof gate (``vista_footage.matches`` / ``footage_geography``)
is unchanged.  It only fires after the script is written, so a topic whose place
never appears in provider metadata (Dhordo tent city, Radhanagar shoreline, Al
Ain, 2026-12-06) burnt all four daily topic attempts and produced nothing.  This
asks the same question earlier and cheaper: does Pexels metadata name the place?
A topic with named places and none provable is rejected before any script exists.
The preflight itself fails open: if Pexels is unreachable it never blocks the slot.
"""
from __future__ import annotations

import json
import re
import urllib.parse
import urllib.request
from typing import Callable

from openjarvis.one_agents import footage_geography as geo

MIN_PROVEN_CLIPS = 2
_SPLIT = re.compile(r"[|;:,/()&+\u2013\u2014]|\bvs\.?\b|\bversus\b|\bor\b|\band\b|\bto\b|\bin\b|\bfrom\b", re.I)
_GENERIC = {
    "travel", "guide", "complete", "tour", "plan", "trip", "itinerary", "which", "better", "best", "why",
    "how", "new", "update", "launch", "launches", "flights", "flight", "route", "routes", "visa", "visas",
    "the", "for", "a", "an", "of", "is", "are", "your", "you", "day", "days", "days", "full", "top", "places",
    "visit", "tourist", "budget", "hotel", "hotels", "stay", "winter", "summer", "december", "january", "2026",
    "2027", "indian", "indians", "travellers", "travelers", "uae", "india", "north", "south", "east", "west",
    "city", "airlines", "airline", "air", "arabia", "after", "before", "tent", "beach", "desert", "camp", "resort",
}
_COUNTRY_ONLY = {"india", "uae", "usa", "uk", "europe", "asia"}


def named_places(brief: str) -> list[str]:
    """Specific place names from the brief's Destination/Topic and headline lines."""
    lines = []
    for key in ("Destination/Topic", "Chosen headline"):
        for match in re.finditer(rf"(?im)^\s*(?:\*\*)?{re.escape(key)}:\s*(.+)$", brief or ""):
            lines.append(match.group(1))
    found: list[str] = []
    for line in lines:
        for chunk in _SPLIT.split(line):
            words = [w for w in re.findall(r"[A-Za-z][A-Za-z'\u2019-]*", chunk)]
            while words and words[0].casefold() in _GENERIC:
                words.pop(0)
            while words and words[-1].casefold() in _GENERIC:
                words.pop()
            if not words or len(words) > 3 or not words[0][0].isupper():
                continue
            name = " ".join(words)
            if name.casefold() in _COUNTRY_ONLY or any(w.casefold() in _GENERIC and len(words) == 1 for w in words):
                continue
            if name.casefold() not in {f.casefold() for f in found}:
                found.append(name)
    return found[:6]


def pexels_search(key: str, query: str) -> list[dict]:
    url = "https://api.pexels.com/videos/search?" + urllib.parse.urlencode({"query": query[:100], "per_page": 80})
    request = urllib.request.Request(url, headers={"Authorization": key, "User-Agent": "Mozilla/5.0 (compatible; ONE-VISTA/1.0)"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response).get("videos", [])


def _title(video: dict) -> str:
    slug = urllib.parse.urlparse(video.get("url", "")).path.rstrip("/").split("/")[-1]
    return " ".join(p for p in slug.split("-") if not p.isdigit())


def proven_clips(place: str, search: Callable[[str], list[dict]]) -> int:
    """Pexels clips whose own title names the place, the same evidence the hard gate reads."""
    return sum(geo.place_matches(_title(video), place) for video in search(place))


def check(brief: str, search: Callable[[str], list[dict]]) -> dict:
    places = named_places(brief)
    if not places:
        return {"ok": True, "places": [], "note": "no specific place named; hard gate decides later"}
    proven, unproven = [], []
    for place in places:
        (proven if proven_clips(place, search) >= MIN_PROVEN_CLIPS else unproven).append(place)
    if not proven:
        return {"ok": False, "places": places, "proven": [], "unproven": unproven,
                "note": "No named place has place-proven Pexels footage: " + ", ".join(unproven)}
    return {"ok": True, "places": places, "proven": proven, "unproven": unproven, "note": ""}


def probe(brief: str) -> dict:
    """Runtime entry point. Fails open on credential or network trouble, never on a clean 'no'."""
    try:
        import sys
        sys.path.insert(0, r"C:\Users\pc\Documents\LAO\yatra-acquisition")
        import acquire_scenes
        import stuck_shot
        key = stuck_shot.pexels_key(acquire_scenes.resolve_vault_asset)
        if not key:
            return {"ok": True, "places": [], "note": "preflight unavailable: no Pexels key"}
        return check(brief, lambda query: pexels_search(key, query))
    except Exception as exc:  # noqa: BLE001 - the new filter must never be the reason a slot is lost
        return {"ok": True, "places": [], "note": f"preflight unavailable: {type(exc).__name__}: {str(exc)[:120]}"}


def hint(verdict: dict) -> str:
    proven = verdict.get("proven") or []
    if not proven:
        return ""
    return ("\nFootage-proven places (stock metadata names these; use ONLY these for location-proof shots): "
            + ", ".join(proven))
