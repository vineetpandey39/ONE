"""Repair a fresh, verified source mismatch before YATRA allocates footage."""
import importlib.util
import json
from pathlib import Path
import re
import time


def load(folder, name):
    spec = importlib.util.spec_from_file_location(name, folder / (name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def retime(record, index, path, seconds):
    row = record["segments"][index]
    row.update(path=str(path), seconds=seconds, mb=round(path.stat().st_size / 1048576, 2))
    cursor = 0
    for row in record["segments"]:
        row["start"] = round(cursor, 2)
        cursor += row["seconds"]
        row["end"] = round(cursor, 2)
    record.update(total_seconds=round(cursor, 2), total_minutes=round(cursor/60, 2))


def check(tool, job, manifest, script, title, lexicon, process, tools, active):
    from . import provider_capacity
    lib = tools / "video-toolchain"
    gate = load(lib, "one_voice_gate")
    repair = load(lib, "one_voice_repair")
    record = json.loads(manifest.read_bytes())
    rows = record["segments"]
    folder = manifest.parent

    def speak(i, target):
        parts = re.split(r"(?m)^\[(\d{1,2}:\d{2})(?:[^\]\n]*?\d{1,2}:\d{2})?\][ \t]*$", script)
        cues = [(t, b.strip()) for t, b in zip(parts[1::2], parts[2::2]) if b.strip()]
        if [t for t, _ in cues] != [s["cue"] for s in rows]:
            raise ValueError("Unmatched script cues, preserve audio")
        text = target.with_suffix(".txt")
        text.write_text(cues[i][1], encoding="utf8")
        active(job, "repair one flagged Sonia source segment")
        provider_capacity.require_available("elevenlabs")
        start = tool.execute(action="start", mode="publish", process_name=process,
            scope="production", confirm_publish=True, input_args={
                "scriptFile": str(text), "videoTitle": title, "destDir": str(target.parent),
                "filename": target.name, "pronunciationFile": str(lexicon) if lexicon.is_file() else ""})
        jid = ((start.metadata or {}).get("job") or {}).get("id")
        if not start.success or not jid:
            raise RuntimeError("Sonia source repair start unconfirmed")
        (target.parent / "job.txt").write_text(str(jid))
        deadline = time.monotonic() + 900
        while time.monotonic() < deadline:
            active(job, "check Sonia source repair")
            probe = tool.execute(action="status", process_name=process, scope="production", job_id=jid)
            state = ((probe.metadata or {}).get("job") or {}).get("status")
            if state == "Successful":
                return
            if state in ("Failed", "Cancelled", "Stopped", "Faulted"):
                raise RuntimeError("Sonia source repair " + state)
            time.sleep(5)
        raise TimeoutError("Sonia source repair pending, preserve paid work")

    change = repair.checked([r["path"] for r in rows], folder, speak, gate.verify)
    if change:
        retime(record, *change)
        backup = folder / "voice-repair" / "before.segments.json"
        if not backup.exists():
            backup.write_bytes(manifest.read_bytes())
        tmp = manifest.with_suffix(".repair.tmp")
        tmp.write_text(json.dumps(record, indent=2), encoding="utf8")
        tmp.replace(manifest)
    return record
