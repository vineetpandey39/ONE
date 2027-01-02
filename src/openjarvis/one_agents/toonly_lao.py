"""PRAECO's ChatGPT steps, run by the LAO robot exactly as YATRA/ARES/SCRIBE run theirs.

The robot logs in to ChatGPT with the vault asset `chatgptLogin` (no browser session of our own), asks for the
packaging block, sends the approved Toonly/Moonly reference sheet, and generates the thumbnail backgrounds with
NO text. praeco_seo.py then builds/audits the package and keeps the final image text-free.

    python praeco_lao.py packaging <episode_dir>            -> seo/packaging.txt
    python praeco_lao.py thumbnails <episode_dir> [--n 2]   -> seo/thumbnail/variant-X-base.png + -final.jpg
    python toonly_lao.py concept <episode_dir> <name> "<desc>" -> concept/<name>-front.png (Meshy input)

Each episode supplies seo/brief.json: {"episode_hero", "title_seed", "brief", "lyrics_chorus", "teaches", "setting"}.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

ONE_SRC = Path("E:/ONE-Suite/src/src")
if str(ONE_SRC) not in sys.path:
    sys.path.insert(0, str(ONE_SRC))

HERE = Path("E:/ONE-Suite/one-company/floors/floor_13_claude_studio")  # Floor 13 owns the profile, ledger and memory
PORTRAITS = Path("E:/Apricot_Turquoise_Production/brand/portraits")
REFERENCE_SHEET = PORTRAITS / "reference_sheet_toonly_moonly.jpg"
ROBOT_ROOTS = (Path(r"E:\ONE-Suite\lao-robot\worker"),)
TERMINAL = {"Successful", "Failed", "Stopped", "Cancelled", "Faulted"}

PACKAGING_PROMPT = """You are the YouTube packaging producer for Toonly Moonly (Hindi rhymes and kids songs, 3D animated, \
Made for Kids, audience: Indian parents of 2-5 year olds searching on phones and TV). Based only on the brief below, \
create the video packaging. Optimize for truthful qualified clicks from parents, for what Indian parents actually type \
into YouTube search (Hindi, Hinglish and English), and for 30-second retention. Never use another channel's brand or \
character names. Every thumbnail concept shows Toonly AND Moonly reacting to {hero} in one real story beat. Hooks are internal only. No visible text. BRIEF: {brief} Chorus: '{chorus}'. Teaches: {teaches}. Output ONLY these lines, one per line, in exact \
key: value format: audience: | core_promise: | primary_query: (exact natural search phrase parents type, 2-6 words) | \
secondary_queries: (6, comma-separated, mix of Roman Hindi, Devanagari and English) | title_a_searchable: | \
title_b_intriguing: | title_c_hybrid: | recommended_title: (max 70 characters before ' | Toonly Moonly', mix Devanagari \
and Roman) | thumbnail_hook_a: (2-3 words, Devanagari or Hinglish) | thumbnail_hook_b: | thumbnail_hook_c: | \
thumbnail_concept_a: (one visual idea) | thumbnail_concept_b: | thumbnail_concept_c: | tags: (20 comma-separated, most \
important first) | hashtags: (exactly 3) | end_screen_bridge: (next-video promise). End with the line ===END==="""

IDENTITY = (
    "IDENTITY CONTRACT (mandatory): the reference sheet I sent earlier shows our own 3D characters Toonly (orange pup, "
    "left) and Moonly (teal pup, right). Copy both exactly - same soft plush 3D render style, proportions and colours. "
    "Toonly: orange, both floppy ears hanging down, small 3-leaf orange tuft on top of the head, cream face and belly, "
    "pink nose, brown eyes. Moonly: teal/turquoise (never lilac or purple), ONE upright ear on the viewer's LEFT side of "
    "her head and ONE folded floppy ear on the viewer's RIGHT side, heart-shaped white face, peach nose, NO tuft. No "
    "clothes, no eyelashes, only the named episode hero alongside the pair, no unrelated characters, no humans.")
THUMB_PROMPT = (
    "Generate a text-free 16:9 story-first YouTube thumbnail for {title}. "
    "Episode hero: {hero}. Story beat: {concept}. Location: {setting}. " + IDENTITY +
    " Both Toonly and Moonly must appear with {hero}. Show all three in one close interaction. "
    "Frame the hero prominently between two large readable faces. Use gaze and gesture to lead into the action. "
    "Show distinct reactions. Preserve the hero silhouette and both sets of ears. Rich soft light on all three, "
    "simple dimensional backdrop, no halos. Fill the composition. No text lane, words, logos or watermark. "
    "Keep the lower right clear of key details. Make every subject readable at phone size.")

def episode_hero(brief):
    hero = brief.get("episode_hero")
    if not isinstance(hero, str) or not hero.strip():
        raise ValueError("Add episode_hero to seo/brief.json before packaging")
    return hero.strip()


def _tool():
    from openjarvis.tools.lao_orchestrator import LaoOrchestratorTool
    return LaoOrchestratorTool()


def _production_folder() -> str:
    import urllib.request
    api = "http://localhost:18000/api/v1"
    def req(m, p, b=None, t=None):
        h = {"Authorization": f"Bearer {t}"} if t else {}
        d = json.dumps(b).encode() if b is not None else None
        if d: h["Content-Type"] = "application/json"
        with urllib.request.urlopen(urllib.request.Request(api + p, data=d, headers=h, method=m), timeout=30) as r:
            return json.load(r)
    tok = req("POST", "/auth/login", {"email": os.environ.get("LAO_EMAIL", "admin@example.com"), "password": os.environ.get("LAO_PASSWORD", "ChangeMe123!")})["access_token"]
    return next(t["folder_id"] for t in req("GET", "/tenants", t=tok) if t["scope"] == "production")


def run_steps(name: str, steps: list[dict], *, max_wait: float = 1800, poll: float = 20) -> tuple[str, str]:
    tool = _tool()
    started = tool.execute(action="run_draft", steps=steps, draft_name=name, folder_id=_production_folder())
    if not started.success:
        raise RuntimeError(f"LAO refused {name}: {str(started.content)[:300]}")
    job = str(((started.metadata or {}).get("job") or {}).get("id") or "")
    if not job:
        raise RuntimeError(f"LAO returned no job id for {name}")
    status, waited = "Pending", 0.0
    while waited < max_wait:
        time.sleep(poll); waited += poll
        probe = tool.execute(action="status", process_name="", scope="production", job_id=job)
        if probe.success:
            status = str(((probe.metadata or {}).get("job") or {}).get("status") or status)
            print(f"  LAO {name} {job[:8]} {status} ({int(waited)}s)", flush=True)
            if status in TERMINAL:
                break
    if status not in TERMINAL:
        tool.execute(action="stop", process_name="", scope="production", job_id=job)
    return job, status


def _artifact(job: str, filename: str) -> Path | None:
    for root in ROBOT_ROOTS:
        for folder in ("artifacts", "artifacts-02", "artifacts-studio"):
            p = root / folder / job / filename
            if p.is_file() and p.stat().st_size > 0:
                return p
    return None


# Toonly uses the ChatGPT account the Chairman signed in to inside its own persistent profile (toonly-chatgpt,
# port 9351). The shared vault login (chatgptLogin) is deliberately NOT used: it would replace that account.
LOGIN = [
    {"action": "open_browser"},
    {"action": "navigate", "args": {"url": "https://chatgpt.com/"}},
    {"action": "wait_for_any_selector", "args": {"selectors": ["#prompt-textarea", "[contenteditable='true']", "textarea"],
                                                 "timeout_ms": 120000, "as": "composer_ready"}},
]


def packaging(episode: Path) -> Path:
    brief = json.loads((episode / "seo" / "brief.json").read_text(encoding="utf-8"))
    prompt = PACKAGING_PROMPT.format(hero=episode_hero(brief), brief=brief["brief"], chorus=brief["lyrics_chorus"], teaches=brief["teaches"])
    steps = LOGIN + [
        {"action": "ask_chatgpt", "args": {"prompt": prompt, "timeout_ms": 240000, "settle_ms": 4000,
                                           "expected_markers": ["===END==="], "as": "packaging"}},
        {"action": "save_tracker", "args": {"filename": "toonly_packaging", "data": [{"output": "{{packaging}}"}]}},
    ]
    job, status = run_steps("toonly-packaging", steps, max_wait=900)
    found = _artifact(job, "toonly_packaging.json")
    if status != "Successful" or not found:
        raise RuntimeError(f"Packaging job {job} ended {status}; artifact {'found' if found else 'missing'}")
    text = str(json.loads(found.read_text(encoding="utf-8"))[0]["output"])
    keys = re.findall(r"(?m)^([a-z_]+):", text)
    missing = {"primary_query", "recommended_title", "thumbnail_hook_a", "tags", "hashtags"} - set(keys)
    if missing:
        raise RuntimeError(f"Packaging block is missing {sorted(missing)}")
    out = episode / "seo" / "packaging.txt"
    out.write_text(text.split("===END===")[0].strip() + "\n", encoding="utf-8")
    (episode / "seo" / "packaging.receipt.json").write_text(json.dumps({"lao_job": job, "status": status}), encoding="utf-8")
    return out


def identity_check(path: Path) -> dict:
    """Palette hint only. The hero or set may also be purple. Require a separate visual review."""
    from PIL import Image
    im = Image.open(path).convert("HSV").resize((320, 180))
    px = list(im.getdata()); n = len(px)
    def share(lo, hi, smin=110, vmin=110):
        return sum(1 for h, s, v in px if lo <= h <= hi and s >= smin and v >= vmin) / n
    orange, teal, purple = share(8, 28), share(115, 140), share(185, 215)
    return {"ok": orange > 0.04 and teal > 0.04,
            "orange": round(orange, 3), "teal": round(teal, 3), "purple": round(purple, 3)}


def thumbnails(episode: Path, n: int = 2) -> list[dict]:
    from openjarvis.one_agents.toonly_seo import parse_packaging, thumb
    seo = episode / "seo"
    pkg = parse_packaging((seo / "packaging.txt").read_text(encoding="utf-8"))
    brief = json.loads((seo / "brief.json").read_text(encoding="utf-8"))
    out = seo / "thumbnail"; out.mkdir(parents=True, exist_ok=True)
    hero = episode_hero(brief)
    variants = []
    for x in "abc"[:n]:
        variants.append({"name": x.upper(), "hook": pkg.get(f"thumbnail_hook_{x}", ""),
                         "concept": pkg.get(f"thumbnail_concept_{x}", ""), "episode_hero": hero,
                         "base": str(out / f"variant-{x.upper()}-base.png")})
    steps = LOGIN + [
        {"action": "upload_image_to_chatgpt", "args": {"path": str(REFERENCE_SHEET), "as": "reference_attached"}},
        {"action": "ask_chatgpt", "args": {"timeout_ms": 180000, "settle_ms": 4000, "expected_markers": ["READY"],
                                           "as": "reference_ack",
                                           "prompt": "This sheet is the approved character reference for Toonly "
                                                     "(left) and Moonly (right), our own 3D characters, for YouTube "
                                                     "thumbnails. Do not generate anything yet. Reply READY."}},
    ]
    # The hero must look like the one in the film, so its real frames go along when the brief names them.
    look = str(brief.get("hero_reference") or "")
    if look:
        if not Path(look).is_file():
            raise ValueError("hero_reference in seo/brief.json does not exist: " + look)
        steps += [
            {"action": "upload_image_to_chatgpt", "args": {"path": look, "as": "hero_attached"}},
            {"action": "ask_chatgpt", "args": {"timeout_ms": 180000, "settle_ms": 4000, "expected_markers": ["READY"],
                                               "as": "hero_ack",
                                               "prompt": f"These frames are from our finished film and show the episode hero, {hero}. "
                                                         "In both thumbnails copy this exact design: same wing shape, "
                                                         "colours and markings, face, eyes and body. Ignore the "
                                                         "backgrounds here. Do not generate anything yet. Reply READY."}},
        ]
    for v in variants:
        steps.append({"action": "generate_and_download_chatgpt_image", "args": {
            "prompt": THUMB_PROMPT.format(title=brief["title_seed"], concept=v["concept"], setting=brief["setting"],
                                          hero=hero),
            "filename": v["base"], "max_attempts": 3, "always_nudge_fresh_image": True,
            "as": f"thumb_{v['name']}"}})
    job, status = run_steps("toonly-thumbnails", steps, max_wait=2400)
    results = []
    for v in variants:
        base = Path(v["base"])
        if not base.is_file():
            alt = _artifact(job, base.name)
            if alt:
                base.write_bytes(alt.read_bytes())
        if not base.is_file():
            results.append({**v, "ok": False, "error": f"no image ({status})"}); continue
        ident = identity_check(base)
        final = out / f"variant-{v['name']}-final.jpg"
        qc = thumb(base, final) if ident["ok"] else {"ok": False}
        results.append({**v, "lao_job": job, "identity": ident, "qc": qc, "final": str(final),
                        "ok": bool(ident["ok"] and qc.get("ok"))})
    (out / "receipt.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    return results


CONCEPT_PROMPT = (
    "Generate an image. Character design for a NEW original supporting character in the SAME soft plush 3D render style "
    "as the Toonly and Moonly reference sheet I sent (same materials, rounded proportions, big friendly eyes). "
    "CHARACTER: {desc} VIEW: a single character, full body, straight FRONT view, centred, standing on all fours "
    "in a neutral pose, whole body inside the frame with margin, square 1:1. BACKGROUND: plain pure white, no floor, "
    "no shadow, no props, no other characters, no text. This image will be turned into a 3D model, so keep the "
    "silhouette clean and every part clearly visible. It must be an original design, not like any existing cartoon.")


def concept(episode: Path, name: str, desc: str) -> Path:
    """One front-view character concept (input for Meshy image-to-3D) -> <episode>/concept/<name>-front.png"""
    out = episode / "concept"; out.mkdir(parents=True, exist_ok=True)
    target = out / f"{name}-front.png"
    steps = LOGIN + [
        {"action": "upload_image_to_chatgpt", "args": {"path": str(REFERENCE_SHEET), "as": "reference_attached"}},
        {"action": "ask_chatgpt", "args": {"timeout_ms": 180000, "settle_ms": 4000, "expected_markers": ["READY"],
                                           "as": "reference_ack",
                                           "prompt": "This sheet shows our own 3D characters Toonly and Moonly. Use it "
                                                     "only as the STYLE reference for a new character. Do not generate "
                                                     "anything yet. Reply READY."}},
        {"action": "generate_and_download_chatgpt_image", "args": {
            "prompt": CONCEPT_PROMPT.format(desc=desc), "filename": str(target), "max_attempts": 3,
            "always_nudge_fresh_image": True, "as": "concept"}},
    ]
    job, status = run_steps("toonly-concept", steps, max_wait=1800)
    if not target.is_file():
        alt = _artifact(job, target.name)
        if alt:
            target.write_bytes(alt.read_bytes())
    if not target.is_file():
        raise RuntimeError(f"Concept job {job} ended {status}; no image")
    (out / f"{name}.receipt.json").write_text(json.dumps({"lao_job": job, "status": status, "desc": desc}), encoding="utf-8")
    return target


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("packaging"); p.add_argument("episode", type=Path)
    t = sub.add_parser("thumbnails"); t.add_argument("episode", type=Path); t.add_argument("--n", type=int, default=2)
    c = sub.add_parser("concept"); c.add_argument("episode", type=Path); c.add_argument("name"); c.add_argument("desc")
    a = ap.parse_args()
    if a.cmd == "concept":
        print("CONCEPT", concept(a.episode, a.name, a.desc)); return 0
    if a.cmd == "packaging":
        print("PACKAGING", packaging(a.episode)); return 0
    res = thumbnails(a.episode, a.n)
    for r in res:
        print("THUMB", r["name"], "PASS" if r["ok"] else "FAIL", r.get("identity"), r.get("error", ""))
    return 0 if any(r["ok"] for r in res) else 1


if __name__ == "__main__":
    sys.exit(main())
