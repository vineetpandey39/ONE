"""Connect one YouTube channel to ONE by API. The owner clicks Allow; this program only waits and stores the result.

It uses the Google app that Sonia and Toonly already use, because its sign-ins have no end date. The consent page opens
in the channel's own Chrome session, or in the owner's own Chrome when that is where the channel lives. A sign-in for any channel other than the profile's own is thrown away.
usage: python -m openjarvis.one_agents.youtube_connect <profile>
"""
from __future__ import annotations

import json
import secrets
import shutil
import sys
import time
import urllib.parse
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from . import toonly_youtube_oauth as vault, universe

SHLOKA = Path.home() / ".one/credentials/youtube/shloka-by-shloka/oauth-refresh.json"
ORIGIN = Path("E:/ONE-Suite/data/youtube/origin_to_ovation/runtime-config.json")
WAIT_SECONDS = 2 * 3600
# profile: (port of its Chrome session, or None = the owner's own Chrome; vault asset; None = Shloka's own file)
TARGETS = {"shloka_by_shloka": (9362, None), "origin_to_ovation": (9350, "originToOvationYouTubeOAuthClient"), "imagineindia": (9320, "imagineIndiaYouTubeOAuthClient"),
           "aibyvineet": (None, "aibyvineetYouTubeOAuthClient")}


def write_json(path: Path, value: dict) -> None:
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(json.dumps(value, indent=2, ensure_ascii=False), encoding="utf-8"); temp.replace(path)


def wait_for_consent(url: str, state: str, port: int | None, name: str) -> str:
    got: dict = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            q = {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).items()}
            ok = q.get("state") == state and ("code" in q or "error" in q)
            if ok:
                got.update(q)
            self.send_response(200 if ok else 404); self.end_headers()
            self.wfile.write(f"ONE received the answer for {name}. You may close this tab.".encode() if ok else b"")

        def log_message(self, *_):
            pass

    server = HTTPServer(("127.0.0.1", 8765), Handler); server.timeout = 5
    try:
        if port is None:
            webbrowser.open(url)
        else:
            urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{port}/json/new?{urllib.parse.quote(url, safe='')}", method="PUT"), timeout=10).close()
        print("WAITING for the owner in", name, flush=True)
        end = time.time() + WAIT_SECONDS
        while not got:
            if time.time() > end:
                raise SystemExit("Nobody answered in time; nothing changed.")
            server.handle_request()
    finally:
        server.server_close()
    if "error" in got:
        raise SystemExit("Google said no: " + got["error"][:60] + "; nothing changed.")
    return got["code"]


def post(url: str, form: dict) -> dict:
    with urllib.request.urlopen(urllib.request.Request(url, data=urllib.parse.urlencode(form).encode()), timeout=60) as r:
        return json.load(r)


def store(profile: str, asset: str | None, channel: str, creds: dict, admin: str, folder: str) -> None:
    if asset is None:
        old = json.loads(SHLOKA.read_text(encoding="utf-8"))
        shutil.copy2(SHLOKA, SHLOKA.with_name("oauth-refresh.previous.json"))
        write_json(SHLOKA, {**old, **creds, "channel_id": channel})
        return
    body = {"folder_id": folder, "name": asset, "asset_type": "credential", "username": creds["client_id"], "password": json.dumps(creds),
            "login_url": "https://accounts.google.com/", "mfa_note": f"YouTube API for {profile}"}
    old = next((a for a in vault.req("GET", "/assets?scope=production", token=admin) if a["name"] == asset), None)
    vault.req("PUT" if old else "POST", f"/assets/{old['id']}" if old else "/assets", body, token=admin)
    if profile == "origin_to_ovation":  # CHANDAN's uploader looks for its channel here
        config = json.loads(ORIGIN.read_text(encoding="utf-8"))
        write_json(ORIGIN, {**config, "upload": {"brand": profile, "verified": True, "channel_id": channel, "credential_asset": asset}})


def main(profile: str) -> None:
    port, asset = TARGETS[profile]
    channels = [i for i in universe.PROFILES[profile]["ids"] if i.startswith("UC")]
    if len(channels) != 1:
        raise SystemExit("This profile's channel id is not known yet, so no sign-in can be checked against it.")
    admin = vault.req("POST", "/auth/login", {"email": vault.os.environ.get("LAO_EMAIL", "admin@example.com"), "password": vault.os.environ.get("LAO_PASSWORD", "ChangeMe123!")})["access_token"]
    folder = next(t["folder_id"] for t in vault.req("GET", "/tenants", token=admin) if t["scope"] == "production")
    robot = json.loads(vault.ROBOT_CONFIG.read_text())["robot_token"]
    app, key = vault.client_pair(vault.req("GET", f"/assets/resolve/{vault.SOURCE_ASSET}?folder_id={folder}", token=robot)["value"])
    state = secrets.token_urlsafe(24)
    url = "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode({
        "client_id": app, "redirect_uri": vault.REDIRECT, "response_type": "code", "access_type": "offline",
        "prompt": "consent select_account", "scope": vault.SCOPE, "state": state})
    code = wait_for_consent(url, state, port, profile)
    got = post("https://oauth2.googleapis.com/token", {"code": code, "client_id": app, "client_secret": key, "redirect_uri": vault.REDIRECT, "grant_type": "authorization_code"})
    if not got.get("refresh_token") or not set(vault.SCOPE.split()) <= set(got.get("scope", "").split()):
        raise SystemExit("Not every permission was allowed; nothing changed. Run it again and tick all of them.")
    with urllib.request.urlopen(urllib.request.Request("https://www.googleapis.com/youtube/v3/channels?part=id,snippet&mine=true", headers={"Authorization": f"Bearer {got['access_token']}"}), timeout=60) as r:
        mine = (json.load(r).get("items") or [{"id": "", "snippet": {"title": "no channel"}}])[0]
    if mine["id"] != channels[0]:
        raise SystemExit(f"The owner chose '{mine['snippet']['title']}', which is not {profile}; nothing changed. Run it again.")
    store(profile, asset, channels[0], {"client_id": app, "client_secret": key, "refresh_token": got["refresh_token"], "token_uri": "https://oauth2.googleapis.com/token", "scopes": vault.SCOPE.split()}, admin, folder)
    print("CONNECTED", mine["snippet"]["title"], "| end date:", got.get("refresh_token_expires_in") or "none", flush=True)


if __name__ == "__main__":
    main(sys.argv[1])
