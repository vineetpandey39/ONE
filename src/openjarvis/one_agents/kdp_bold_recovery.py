"""One local recovery for a pre-browser bold-only QC failure."""
import json
import os
import re
import tempfile
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from xml.dom import minidom

IST = timezone(timedelta(hours=5, minutes=30))
FAILURE = re.compile(r"KDP manuscript formatting QC failed: paragraph \d+: unrendered bold Markdown(?:; paragraph \d+: unrendered bold Markdown)*")
BOLD = re.compile(r"\*\*([^*\n]+)\*\*")
W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def render(xml):
    doc = minidom.parseString(xml)
    count = 0
    for p in doc.getElementsByTagNameNS(W, "p"):
        texts = p.getElementsByTagNameNS(W, "t")
        text = "".join(n.firstChild.data for n in texts if n.firstChild)
        if not BOLD.search(text):
            continue
        run = texts[0].parentNode
        if (len(texts) != 1 or run.parentNode != p or run.localName != "r"
                or any(n.localName not in ("rPr", "t") for n in run.childNodes if n.localName)
                or any("code" in n.getAttributeNS(W, "val").lower()
                       for n in p.getElementsByTagNameNS(W, "pStyle"))
                or "**" in BOLD.sub("", text)):
            raise ValueError("Ambiguous Markdown; manual review required")
        for i, part in enumerate(BOLD.split(text)):
            if not part:
                continue
            clone = run.cloneNode(True)
            t = clone.getElementsByTagNameNS(W, "t")[0]
            t.firstChild.data = part
            t.setAttribute("xml:space", "preserve")
            if i % 2:
                props = clone.getElementsByTagNameNS(W, "rPr")
                fmt = props[0] if props else doc.createElementNS(W, "w:rPr")
                if not props:
                    clone.insertBefore(fmt, t)
                bold = fmt.getElementsByTagNameNS(W, "b")
                if bold:
                    bold[0].setAttributeNS(W, "w:val", "1")
                else:
                    fmt.appendChild(doc.createElementNS(W, "w:b"))
            p.insertBefore(clone, run)
        p.removeChild(run)
        count += 1
    if not count:
        raise ValueError("No bold markers found")
    return doc.toxml(encoding="utf-8"), count


def repair(path):
    from openjarvis.tools.kdp_manuscript_qc import assert_clean_manuscript
    original = path.read_bytes()
    with tempfile.TemporaryDirectory(dir=path.parent) as folder:
        candidate = Path(folder) / path.name
        with zipfile.ZipFile(path) as src, zipfile.ZipFile(candidate, "w") as out:
            xml, count = render(src.read("word/document.xml"))
            for entry in src.infolist():
                out.writestr(entry, xml if entry.filename == "word/document.xml" else src.read(entry))
        assert_clean_manuscript(candidate)
        backup = path.with_suffix(".docx.pre-bold")
        with backup.open("xb") as stream:
            stream.write(original)
        if path.read_bytes() != original:
            raise ValueError("Manuscript changed during QC")
        os.replace(candidate, path)
    return count


def recover(job_id):
    from . import runtime, helios_repair_coordination
    from openjarvis.tools.kdp_browser_publisher import validate_packet
    job = runtime.get_job(job_id)
    if not job or job["agent_id"] != "imprimatur" or job["status"] != "failed" or job["resume_count"]:
        return
    task = json.loads(job["task"])
    if (task.get("phase") != "prepare" or not FAILURE.fullmatch(job["error"].split("\n")[0].strip())
            or datetime.fromisoformat(job["created_at"]).astimezone(IST).date() != datetime.now(IST).date()):
        return
    root = Path(task["run_dir"]).resolve()
    if root.parent != Path("C:/Users/pc/Documents/LAO/kdp-book-factory/output").resolve():
        return
    with helios_repair_coordination.external_repair_guard(runtime._connect, job), runtime._connect() as db:
        db.execute("BEGIN IMMEDIATE")
        source = db.execute("SELECT result FROM jobs WHERE id=? AND agent_id='scribe' AND status='awaiting_upload'",
                            (task["scribe_job_id"],)).fetchone()
        if not source or Path(json.loads(source["result"])["run_dir"]).resolve() != root:
            return
        if not db.execute("SELECT 1 FROM jobs WHERE id=? AND status='failed' AND task=? AND error=? AND coalesce(resume_count,0)=0",
                          (job_id, job["task"], job["error"])).fetchone():
            return
        if db.execute("SELECT 1 FROM jobs WHERE agent_id='imprimatur' AND id<>? AND json_valid(task) AND "
                      "(json_extract(task,'$.scribe_job_id')=? OR json_extract(task,'$.run_dir')=?)",
                      (job_id, task["scribe_job_id"], task["run_dir"])).fetchone():
            return
        checkpoint = root / "kdp_publish_state.json"
        path = root / "KDP_Book_Professional.docx"
        if checkpoint.exists() or path.is_symlink() or not path.is_file():
            return
        try:
            validate_packet(root)
        except ValueError as exc:
            if not FAILURE.fullmatch(str(exc)):
                raise
        else:
            return
        count = repair(path)
        packet = validate_packet(root)
        if checkpoint.exists() or packet.title != task["title"] or Path(packet.manuscript_path).resolve() != path:
            raise ValueError("KDP packet changed")
        db.execute("UPDATE jobs SET status='queued',resume_count=1,error='',updated_at=? WHERE id=?",
                   (runtime._now(), job_id))
        return count


def sweep(connect):
    try:
        _sweep(connect)
    except Exception as exc:
        print(f"[KDP QC] scan deferred: {exc}", flush=True)


def _sweep(connect):
    with connect() as db:
        ids = [row["id"] for row in db.execute(
            "SELECT id FROM jobs WHERE agent_id='imprimatur' AND status='failed' AND coalesce(resume_count,0)=0 "
            "AND created_at>=? AND error LIKE 'KDP manuscript formatting QC failed:%'",
            (datetime.now(IST).replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc).isoformat(),))]
    for jid in ids:
        try:
            if recover(jid):
                print(f"[KDP QC] repaired and requeued {jid}", flush=True)
        except Exception as exc:
            print(f"[KDP QC] deferred {jid}: {exc}", flush=True)
