"""Single host, shared Premier download ledger. No network or browser access."""
import hashlib
import json
import re
import sqlite3
from datetime import datetime, timezone, timedelta
from pathlib import Path
from contextlib import closing

DB = Path(__file__).resolve().parents[5] / "data/suno-shared/quota.sqlite3"
IST = timezone(timedelta(hours=5, minutes=30))


def today():
    return datetime.now(IST).date()


def key(url):
    match = re.fullmatch(r"https://(?:www\.)?suno\.com/song/([\w-]+)/?", url)
    if not match:
        raise ValueError("Official Suno song URL required")
    return match[1].lower()


def reserve(channel, urls, winner, reviews=None):
    if channel not in ("toonly", "shloka", "shloka-shorts-pilot", "shloka-extra") or len(urls) != 2:
        raise ValueError("Expected one channel and two takes")
    if channel == "shloka-shorts-pilot" and not ((reviews or {}).get("owner_approved_extra_download") is True and str((reviews or {}).get("authorization_reference") or "").strip()):
        raise ValueError("Extra pilot download requires explicit owner authorization")
    ids = sorted(set(map(key, urls)))
    if len(ids) != 2 or winner not in urls:
        raise ValueError("Select one take from this Create")
    if channel == "toonly" and not all(str((reviews or {}).get(u) or "").strip() for u in urls):
        raise ValueError("Listen to both previews and record both reviews")
    day = today()
    if channel == "shloka-extra":
        a = reviews or {}
        if (a.get("owner_approved_extra_download") is not True or not a.get("authorization_reference")
                or a.get("date") != day.isoformat() or a.get("urls") != urls or a.get("winner") != winner
                or a.get("maximum_native_wav_downloads") != 1 or a.get("allow_create") is not False):
            raise ValueError("Owner authorization required for this specific extra WAV today")
    start = day.replace(day=12)
    if day < start:
        start = (start.replace(day=1) - timedelta(days=1)).replace(day=12)
    DB.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(DB, timeout=10)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("""CREATE TABLE IF NOT EXISTS slots(
            day TEXT, channel TEXT, song TEXT PRIMARY KEY, other TEXT, proof TEXT,
            UNIQUE(day, channel))""")
        if channel == "shloka-extra" and not db.execute(
            "SELECT 1 FROM slots WHERE day=? AND channel='shloka' AND proof IS NOT NULL", (day.isoformat(),)
        ).fetchone():
            raise ValueError("Extra download requires an existing completed daily Shloka slot")
        if db.execute("SELECT COUNT(*) FROM slots WHERE day>=?", (start.isoformat(),)).fetchone()[0] >= 60:
            raise ValueError("Premier download budget exhausted")
        if db.execute("SELECT 1 FROM slots WHERE song IN (?,?) OR other IN (?,?)", ids + ids).fetchone():
            raise ValueError("Take already reserved or saved. Reconcile before retry")
        if db.execute("SELECT 1 FROM slots WHERE day=? AND channel=?", (day.isoformat(), channel)).fetchone():
            raise ValueError("Daily channel slot already used")
        db.execute("INSERT INTO slots VALUES(?,?,?,?,NULL)",
                   (day.isoformat(), channel, key(winner), next(i for i in ids if i != key(winner))))


def complete(url, path):
    path = Path(path)
    if path.stat().st_size < 1000:
        raise ValueError("Missing audio")
    proof = hashlib.sha256(path.read_bytes()).hexdigest()
    with closing(sqlite3.connect(DB)) as db, db:
        if db.execute("UPDATE slots SET proof=? WHERE song=? AND proof IS NULL",
                      (proof, key(url))).rowcount != 1:
            raise ValueError("No matching pending slot")
    return proof


if __name__ == "__main__":
    import sys
    request = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8-sig"))
    if len(sys.argv) == 2:
        if not request.get("rights_checked") or request.get("creates") != 1:
            raise ValueError("Check rights and use one Create only")
        reserve("toonly", request["urls"], request["winner"], request["reviews"])
        print("Reserved one Toonly download", request["winner"])
    elif len(sys.argv) == 3:
        print(complete(request["winner"], sys.argv[2]))
    else:
        raise ValueError("Pass review JSON and optionally the completed file")
