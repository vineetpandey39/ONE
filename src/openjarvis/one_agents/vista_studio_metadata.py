"""Apply VISTA's two additional fields to a verified private Sonia Short."""
from __future__ import annotations

import hashlib
import json
import os
import re
from importlib.resources import files
from pathlib import Path

from openjarvis.one_agents import youtube_studio_thumbnail as studio

VIDEOS = "https://www.googleapis.com/youtube/v3/videos"


def _country(spec: dict) -> str | None:
    countries = {}
    for row in files("tzdata.zoneinfo").joinpath("iso3166.tab").read_text(encoding="utf-8").splitlines():
        if row and not row.startswith("#"):
            _, name = row.split("\t", 1)
            countries[name.casefold()] = name
    countries.update({
        "usa": "United States", "us": "United States",
        "uk": "United Kingdom", "uae": "United Arab Emirates",
        "england": "United Kingdom", "scotland": "United Kingdom",
        "viet nam": "Vietnam",
    })
    def destination(value):
        value = str(value or "").strip().casefold()
        direct = {countries[piece.strip()] for piece in value.split(",") if piece.strip() in countries}
        if direct:
            return direct
        route = re.fullmatch(r"(?:from\s+)?(.+?)\s+to\s+(.+)", value)
        if route and route[1] in countries:
            for alias, name in sorted(countries.items(), key=lambda item: -len(item[0])):
                if re.fullmatch(re.escape(alias) + r"(?:[\s:–-]+(?:travel|trip|flight|flights|visa|entry|guide|itinerary|budget)\b.*)?",
                                route[2]):
                    # A comparison or a second destination is ambiguous.
                    if not re.search(r"\b(?:vs\.?|versus|or|and|to)\b|[/+]", route[2]):
                        return {name}
                    break
        return set()

    story = spec.get("story") or {}
    matches = destination(story.get("destination")) | destination(spec.get("destination"))
    return next(iter(matches)) if len(matches) == 1 else None


def _paid_promotion(uploader, video_id: str, *, expected_privacy: str = "private") -> dict:
    if not studio.VIDEO_ID.fullmatch(video_id) or expected_privacy not in {"private", "public"}:
        raise ValueError("Invalid Sonia video identity or expected visibility")
    access, _ = uploader.refresh_access(uploader.load_credentials())
    headers = {"Authorization": f"Bearer {access}"}
    read_url = f"{VIDEOS}?part=snippet,status,paidProductPlacementDetails&id={video_id}"

    def read():
        items = uploader._json(read_url, headers=headers).get("items") or []
        if (len(items) != 1 or items[0].get("id") != video_id
                or items[0].get("snippet", {}).get("channelId") != studio.CHANNEL_ID
                or items[0].get("status", {}).get("privacyStatus") != expected_privacy):
            raise RuntimeError("VISTA metadata requires the exact Sonia upload and expected visibility")
        return (items[0].get("paidProductPlacementDetails") or {}).get("hasPaidProductPlacement")

    value = read()
    if value is True:
        return {"status": "existing_yes_preserved", "value": True}
    # An existing No does not prove ECHO saved the declaration.
    updated = uploader._json(f"{VIDEOS}?part=paidProductPlacementDetails", headers=headers, method="PUT",
                             data={"id": video_id, "paidProductPlacementDetails": {"hasPaidProductPlacement": False}})
    if (updated.get("id") != video_id or
            (updated.get("paidProductPlacementDetails") or {}).get("hasPaidProductPlacement") is not False
            or read() is not False):
        raise RuntimeError("YouTube did not confirm the paid promotion No write")
    return {"status": "verified", "value": False, "write": "confirmed_put"}


def _location_field(page):
    field = page.get_by_role("textbox", name="Video location", exact=True)
    more = page.get_by_role("button", name=re.compile(r"^show (?:advanced settings|more)$", re.I))
    more.or_(field).filter(visible=True).first.wait_for(state="visible")
    if not field.is_visible():
        more.click()
    field.wait_for(state="visible")
    return field


def _set_country(video_id: str, country: str) -> None:
    from playwright.sync_api import expect, sync_playwright

    launcher = studio._sonia_chrome()
    state = launcher.ensure()
    if str(state).startswith("failed"):
        raise RuntimeError(f"Sonia persistent Chrome is unavailable: {state}")
    with sync_playwright() as playwright:
        browser = playwright.chromium.connect_over_cdp(f"http://127.0.0.1:{launcher.PORT}", timeout=20_000)
        page = browser.contexts[0].new_page()
        page.set_default_timeout(20_000)
        try:
            page.goto(f"https://studio.youtube.com/video/{video_id}/edit", wait_until="domcontentloaded")
            studio._wait_for_sonia_channel(page)
            field = _location_field(page)
            if field.input_value() == country:
                return
            field.fill(country)
            options = page.get_by_role("listbox", name="Video location", exact=True)
            options.get_by_role("option", name=country, exact=True).click()
            expect(options).to_be_hidden()
            expect(field).to_have_value(country)
            save = page.get_by_role("button", name="Save", exact=True)
            save.click()
            # Save disables during the request. Wait for Studio's acknowledgement
            # before reloading so the navigation cannot interrupt the write.
            page.get_by_text("Changes saved", exact=True).filter(visible=True).first.wait_for()
            expect(save).to_be_disabled()
            page.reload(wait_until="domcontentloaded")
            studio._wait_for_sonia_channel(page)
            expect(_location_field(page)).to_have_value(country)
        finally:
            page.close()


def apply(uploader, package: Path, pkg: dict, video_id: str) -> dict:
    """Record each result independently so a Studio issue cannot repeat the upload."""
    if not studio.VIDEO_ID.fullmatch(video_id):
        raise ValueError("VISTA metadata received an invalid video ID")
    receipt = package.with_name("vista-studio-metadata-receipt.json")
    result = {"video_id": video_id}
    try:
        result["paid_promotion"] = _paid_promotion(uploader, video_id)
    except Exception as exc:
        result["paid_promotion"] = {"status": "pending", "error": str(exc)}
    try:
        raw = (package.parent.parent / "spec.json").read_bytes()
        if hashlib.sha256(raw).hexdigest() != (pkg.get("geography_binding") or {}).get("spec.json"):
            raise ValueError("VISTA package has no matching story spec")
        country = _country(json.loads(raw.decode("utf-8-sig")))
        result["destination_country"] = country
        if country and result["paid_promotion"]["status"] != "pending":
            _set_country(video_id, country)
            result["location"] = {"status": "verified", "value": country}
        elif country:
            result["location"] = {"status": "pending", "value": country,
                                  "reason": "private video identity check incomplete"}
        else:
            result["location"] = {"status": "skipped", "reason": "no unambiguous destination country"}
    except Exception as exc:
        result["location"] = {"status": "pending", "error": str(exc)}
    temporary = receipt.with_suffix(".tmp")
    temporary.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temporary, receipt)
    return {**result, "receipt": str(receipt)}
