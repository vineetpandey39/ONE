"""Read-only machine and admission status for the shared ONE worker."""
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


def main():
    from openjarvis.one_agents import resource_governor as g
    home = Path(os.environ.get("OPENJARVIS_HOME") or ROOT.parent / "data")
    uri = (home / "agent_queue.db").resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        status = g.report(db)
        status["queue"] = [dict(r) for r in db.execute(
            "SELECT agent_id,status,count(*) AS count FROM jobs WHERE status IN "
            "('queued','reserved','running') GROUP BY agent_id,status")]
    status["pool_startups"] = []
    for file in (home / "resource-workers").glob("*.json"):
        data = json.loads(file.read_text(encoding="utf-8"))
        try:
            if abs(g.psutil.Process(data["pid"]).create_time() - data["started"]) < 120:
                status["pool_startups"].append(data)
        except g.psutil.Error:
            continue
    print(json.dumps(status, indent=2))


if __name__ == "__main__":
    main()
