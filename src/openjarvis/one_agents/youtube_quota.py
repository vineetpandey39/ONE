"""Daily YouTube usage estimates for instrumented calls. No URLs, tokens or payloads stored."""
import io
import json
import os
import sqlite3
import time
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

PACIFIC = ZoneInfo("America/Los_Angeles")
DAILY = {"quotaExceeded", "dailyLimitExceeded", "dailyLimitExceededUnreg"}


def reset_at():
    return (datetime.now(PACIFIC) + timedelta(days=1)).replace(
        hour=0, minute=10, second=0, microsecond=0).timestamp()


def reason(exc):
    if not isinstance(exc, HTTPError) or exc.code != 403:
        return ""
    if hasattr(exc, "youtube_reason"):
        return exc.youtube_reason
    try:
        body = exc.read()
        exc.fp = exc.file = io.BytesIO(body)
        exc.read = exc.fp.read
        code = json.loads(body)["error"]["errors"][0]["reason"]
        exc.youtube_reason = code if isinstance(code, str) and code.isalpha() else ""
    except (OSError, LookupError, TypeError, ValueError, AttributeError):
        exc.youtube_reason = ""
    return exc.youtube_reason


def _db():
    folder = Path(os.environ.get("OPENJARVIS_HOME", "E:/ONE-Suite/data")) / "youtube"
    if os.environ.get("PYTEST_CURRENT_TEST") and folder.resolve() == Path("E:/ONE-Suite/data/youtube").resolve():
        raise OSError("tests require an isolated usage ledger")
    folder.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(folder / "api-usage.sqlite", timeout=3)
    db.execute("""CREATE TABLE IF NOT EXISTS calls (
        day TEXT, project TEXT, channel TEXT, method TEXT, result TEXT,
        requests INTEGER, units INTEGER, resume REAL,
        PRIMARY KEY(day,project,channel,method,result))""")
    return db


def record(project, channel, method, units, result):
    day = datetime.now(PACIFIC).date().isoformat()
    resume = reset_at() if result in DAILY and method not in ("videos.insert", "search.list") else 0
    with closing(_db()) as db, db:
        if not project:
            row = db.execute("SELECT project FROM calls WHERE channel=? AND project!='' ORDER BY day DESC,rowid DESC LIMIT 1", (channel,)).fetchone()
            project = row[0] if row else ""
        db.execute("""INSERT INTO calls VALUES (?,?,?,?,?,1,?,?)
            ON CONFLICT DO UPDATE SET requests=requests+1, units=units+excluded.units,
            resume=max(resume,excluded.resume)""",
            (day, project, channel, method, result, units, resume))


def paused(channel):
    try:
        with closing(_db()) as db:
            until = db.execute("""SELECT max(resume) FROM calls WHERE project=(
              SELECT project FROM calls WHERE channel=? AND project!='' ORDER BY day DESC, rowid DESC LIMIT 1)
              AND resume>?""", (channel,time.time())).fetchone()[0]
            return until or 0
    except (OSError,sqlite3.Error):
        return 0


def observe(opener, req, project, channel, **kwargs):
    url = urlsplit(req.full_url)
    if url.hostname not in ("www.googleapis.com","youtube.googleapis.com") or "/youtube/v3/" not in url.path:
        return opener(req, **kwargs)
    resource = url.path.split("/youtube/v3/")[1].split("/")[0]
    verb = {"GET":"list","POST":"insert","PUT":"update","DELETE":"delete"}.get(req.get_method(),"other")
    method = resource + "." + verb
    if resource == "captions" and verb == "list" and "/captions/" in url.path:
        method = "captions.download"
    units = {"captions.download":200,"captions.list":50,"captions.insert":400,"captions.update":450,"captions.delete":50,
             "search.list":0,"videos.insert":0}.get(method, 1 if verb=="list" else 50)
    result = "transport"
    try:
        response = opener(req, **kwargs)
        result = "accepted"
        return response
    except HTTPError as exc:
        result = reason(exc) or str(exc.code)
        raise
    finally:
        try:
            record(project, channel, method, units if result=="accepted" else 0, result)
        except (OSError,sqlite3.Error):
            pass  # Accounting must never turn a successful remote write into a retry.

def report(day=None):
    """Per-channel estimates for metered endpoints only, by Pacific quota day."""
    day = day or datetime.now(PACIFIC).date().isoformat()
    with closing(_db()) as db:
        db.row_factory = sqlite3.Row
        return [dict(row) for row in db.execute("""
            SELECT day,project,channel,method,result,requests,units AS estimated_units
            FROM calls WHERE day=? ORDER BY project,channel,units DESC""", (day,))]


if __name__ == "__main__":
    print(json.dumps(report(), indent=2))
