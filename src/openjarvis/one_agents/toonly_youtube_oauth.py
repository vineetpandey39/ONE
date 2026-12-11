"""One-time YouTube API binding for Toonly Moonly (same pattern as Sonia's and Planexium's).

Creates the LAO vault asset `toonlyMoonlyYouTubeOAuthClient` from the ONE Google OAuth client already
used by the other channels (the client pair is copied vault-to-vault and never printed), then waits on
http://127.0.0.1:8765/ for Google's consent. The Chairman picks the Toonly Moonly channel and clicks
Allow; the refresh token is stored in the same asset and the authorised channel is checked against
UCPs1CJKlUK0-Sl3ADhSf0jw. A token for any other channel is discarded.

    python toonly_youtube_oauth.py          # prints AUTH_URL_READY and the URL file path, then waits
"""
from __future__ import annotations

import json
import os
import time
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

API = "http://localhost:18000/api/v1"
SOURCE_ASSET = "soniaYouTubeOAuthClient"      # only its OAuth *client* pair is reused, never its token
ASSET = "toonlyMoonlyYouTubeOAuthClient"
CHANNEL_ID = "UCPs1CJKlUK0-Sl3ADhSf0jw"
REDIRECT = "http://127.0.0.1:8765/"
URL_FILE = Path(os.environ.get("TEMP", "C:/Users/pc/AppData/Local/Temp")) / "toonly_youtube_auth_url.txt"
ROBOT_CONFIG = Path(os.environ.get("LAO_ROBOT_CONFIG") or r"E:\ONE-Suite\lao-robot\worker\config.local.json")
SCOPE = ("https://www.googleapis.com/auth/youtube.upload https://www.googleapis.com/auth/youtube.readonly "
         "https://www.googleapis.com/auth/youtube.force-ssl")
CONSENT_TIMEOUT_SECONDS = 1800


def req(method: str, path: str, body=None, token: str | None = None):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    data = json.dumps(body).encode() if body is not None else None
    if data:
        headers["Content-Type"] = "application/json"
    with urllib.request.urlopen(urllib.request.Request(API + path, data=data, headers=headers, method=method),
                                timeout=60) as r:
        raw = r.read()
        return json.loads(raw) if raw else None


def client_pair(value: dict) -> tuple[str, str]:
    secret = value["password"]
    if secret.lstrip().startswith("{"):
        stored = json.loads(secret)
        return stored["client_id"], stored["client_secret"]
    return value["username"], secret


def main() -> None:
    token = req("POST", "/auth/login", {"email": os.environ.get("LAO_EMAIL", "admin@example.com"), "password": os.environ.get("LAO_PASSWORD", "ChangeMe123!")})["access_token"]
    folder = next(t["folder_id"] for t in req("GET", "/tenants", token=token) if t["scope"] == "production")
    robot = json.loads(ROBOT_CONFIG.read_text())["robot_token"]
    assets = {a["name"]: a for a in req("GET", "/assets?scope=production", token=token)}
    if ASSET in assets:
        client_id, client_secret = client_pair(req("GET", f"/assets/resolve/{ASSET}?folder_id={folder}", token=robot)["value"])
    else:
        client_id, client_secret = client_pair(req("GET", f"/assets/resolve/{SOURCE_ASSET}?folder_id={folder}", token=robot)["value"])
        req("POST", "/assets", {"folder_id": folder, "name": ASSET, "asset_type": "credential",
                                "username": client_id, "password": client_secret,
                                "login_url": "https://accounts.google.com/", "mfa_note": "Toonly Moonly YouTube API (Floor 13)"},
            token=token)
    query = urllib.parse.urlencode({"client_id": client_id, "redirect_uri": REDIRECT, "response_type": "code",
                                    "access_type": "offline", "prompt": "consent select_account", "scope": SCOPE})
    URL_FILE.write_text("https://accounts.google.com/o/oauth2/v2/auth?" + query, encoding="utf-8")
    received: dict = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            received.update(urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query))
            self.send_response(200); self.end_headers()
            self.wfile.write(b"Toonly Moonly authorisation received. You may close this tab.")

        def log_message(self, *_):
            pass

    server = HTTPServer(("127.0.0.1", 8765), Handler)
    server.timeout = 5
    print("AUTH_URL_READY", URL_FILE, flush=True)
    deadline = time.time() + CONSENT_TIMEOUT_SECONDS
    while "code" not in received and "error" not in received:
        if time.time() > deadline:
            server.server_close(); URL_FILE.unlink(missing_ok=True)
            raise SystemExit("Consent not completed in time; nothing stored.")
        server.handle_request()
    server.server_close(); URL_FILE.unlink(missing_ok=True)
    if "error" in received:
        raise SystemExit("Consent refused: " + received["error"][0])
    form = urllib.parse.urlencode({"code": received["code"][0], "client_id": client_id, "client_secret": client_secret,
                                   "redirect_uri": REDIRECT, "grant_type": "authorization_code"}).encode()
    with urllib.request.urlopen(urllib.request.Request("https://oauth2.googleapis.com/token", data=form), timeout=60) as r:
        tokens = json.load(r)
    if not tokens.get("refresh_token"):
        raise SystemExit("Google returned no refresh_token; nothing stored.")
    me = urllib.request.Request("https://www.googleapis.com/youtube/v3/channels?part=id,snippet&mine=true",
                                headers={"Authorization": f"Bearer {tokens['access_token']}"})
    with urllib.request.urlopen(me, timeout=60) as r:
        items = json.load(r).get("items") or []
    if not items or items[0]["id"] != CHANNEL_ID:
        raise SystemExit(f"Authorised channel is {[i['id'] for i in items]}, not Toonly Moonly; token discarded. "
                         "Run again and choose the Toonly Moonly channel.")
    secret = json.dumps({"client_id": client_id, "client_secret": client_secret,
                         "refresh_token": tokens["refresh_token"], "token_uri": "https://oauth2.googleapis.com/token",
                         "scopes": SCOPE.split()})
    record = next(a for a in req("GET", "/assets?scope=production", token=token) if a["name"] == ASSET)
    body = {k: record.get(k) for k in ("folder_id", "name", "asset_type", "username", "login_url", "mfa_note")}
    body["folder_id"] = body["folder_id"] or folder
    body["password"] = secret
    req("PUT", f"/assets/{record['id']}", body, token=token)
    check = req("GET", f"/assets/resolve/{ASSET}?folder_id={folder}", token=robot)["value"]
    if "refresh_token" not in str(check.get("password", "")):
        raise SystemExit("Vault write did not land")
    print("OAUTH_COMPLETE", items[0]["snippet"]["title"], CHANNEL_ID, flush=True)


if __name__ == "__main__":
    main()
