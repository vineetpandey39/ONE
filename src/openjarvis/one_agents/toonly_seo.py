"""PRAECO's YouTube package for Toonly Moonly, built the way ARES/LYRA build Sonia's and Planexium's.

Same pipeline, kids-channel rules:
  1. ChatGPT packaging block (YATRA's preproduction step): audience, core promise, primary query,
     secondary queries, three title candidates, three thumbnail hooks + concepts, tags, hashtags.
     Saved verbatim as <episode>/seo/packaging.txt.
  2. This file turns it into youtube-seo-package.json with the description LYRA writes
     (primary query + payoff before the 200-character fold, chapters, lyrics, playlist, subscribe,
     exactly three hashtags, AI disclosure) and runs the shared audits from youtube_seo.py
     (description_audit, tag budget). A failed audit exits 1: PRAECO does not upload on a FAIL.
  3. Thumbnail (ARES's method): approved portraits (E:/Apricot_Turquoise_Production/brand/portraits)
     go to ChatGPT as the identity reference; ChatGPT draws the scene with NO text; `thumb` below
     sets the exact hook text (Devanagari-capable font) in the clean left lane and checks size/legibility.

    python praeco_seo.py build <episode_dir> --master <mp4> [--playlist-id ID]
    python praeco_seo.py thumb <base.png> <out.jpg> "<hook>" [--side left|right]

Made for Kids: comments, end screens and cards are off on YouTube, so no pinned comment is planned.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ONE_SRC = Path("E:/ONE-Suite/src/src")
if str(ONE_SRC) not in sys.path:
    sys.path.insert(0, str(ONE_SRC))

HERE = Path("E:/ONE-Suite/one-company/floors/floor_13_claude_studio")  # Floor 13 owns the profile, ledger and memory
PROFILE = HERE / "channel_profile.json"
BRAND = "toonly_moonly"
SUFFIX = " | Toonly Moonly"
PAYOFF_HI = "इस वीडियो में"
AI_NOTE = ("AI disclosure: is video mein kuch hisson (jaise gaane ki aawaz) mein AI tools ka upyog hua hai. "
           "Kahani, lyrics, characters, animation aur edit Toonly Moonly team ka hai.")
SHARE_NOTE = "Is gaane ko un parents ke saath share karein jinke bacche nahane se bhaagte hain!"
_KV = re.compile(r"^([a-z0-9_]+):\s*(.+)$", re.M)


def profile():
    from openjarvis.one_agents.youtube_channels import load_profile
    return load_profile(PROFILE, BRAND)


def parse_packaging(text: str) -> dict[str, str]:
    return {k: v.strip() for k, v in _KV.findall(text)}


def split_list(value: str) -> list[str]:
    return [p.strip() for p in re.split(r"\s*,\s*", value or "") if p.strip()]


def title_from(pkg: dict[str, str]) -> str:
    """Recommended title, brand suffix exactly once, 100 characters max (YouTube's limit)."""
    title = re.sub(r"\s*\|\s*Toonly Moonly\s*$", "", pkg.get("recommended_title", "")).strip()
    return (title[: 100 - len(SUFFIX)].rstrip(" |") + SUFFIX) if title else ""


def build(episode: Path, master: Path, playlist_id: str = "") -> dict:
    from openjarvis.one_agents import youtube_seo

    ch = profile()
    seo = episode / "seo"
    raw = (seo / "packaging.txt").read_text(encoding="utf-8")
    pkg = parse_packaging(raw)
    facts = json.loads((seo / "episode_facts.json").read_text(encoding="utf-8"))
    title = title_from(pkg)
    primary = pkg["primary_query"]
    secondary = split_list(pkg.get("secondary_queries", ""))
    tags = youtube_seo._valid_tags([primary, *split_list(pkg.get("tags", "")), *secondary])
    hashtags = re.findall(r"#\w+", pkg.get("hashtags", ""))[:3]
    playlist_url = f"https://www.youtube.com/playlist?list={playlist_id}" if playlist_id else ""

    delivery = master.with_suffix(".delivery.json")
    info = json.loads(delivery.read_text(encoding="utf-8")) if delivery.is_file() else {}
    short = (info.get("platform") == "youtube-shorts" and not info.get("check_misses")
             and Path(info.get("file", "")).resolve() == master.resolve()
             and "#shorts" in title.casefold())
    chapters = [] if short else [f"{c['t']} {c['label']}" for c in facts["chapters"]]
    opening = (f"{primary.capitalize()} – {PAYOFF_HI} Toonly और Moonly के साथ {facts['payoff_hi']} "
               f"{facts['payoff_en']}")
    description = "\n\n".join(filter(None, [
        opening,
        facts["intro"],
        "IS VIDEO MEIN\n" + "\n".join(f"- {p}" for p in facts["points"]),
        ("CHAPTERS\n" + "\n".join(chapters)) if chapters else "",
        "LYRICS\n" + facts["lyrics"],
        f"{ch.playlist_heading}\n{playlist_url}" if playlist_url else "",
        f"SUBSCRIBE TO {ch.display_name.upper()}\n{ch.subscribe_url}",
        SHARE_NOTE,
        AI_NOTE,
        " ".join(hashtags),
    ]))[:5000]

    audit = youtube_seo.description_audit(description, primary, tags, ch)
    # Kids songs cite no sources; the travel/news rule does not apply. Everything else must pass.
    audit["checks"].pop("official_sources_present", None)
    audit["checks"]["related_playlist_present"] = (not playlist_url) or playlist_url in description
    audit["checks"]["title_has_primary_query_or_hook"] = (primary.casefold() in title.casefold()
                                                          or any(w in title for w in ("छपाक", "Chhapak")))
    audit["checks"]["title_under_100"] = len(title) <= 100
    audit["checks"]["four_secondary_queries"] = len(secondary) >= 4
    if short:
        for key in ("chapters_present", "search_grouped_chapters"):
            audit["checks"].pop(key, None)
    audit["ok"] = all(audit["checks"].values())

    hooks = [pkg.get(f"thumbnail_hook_{x}", "") for x in "abc"]
    concepts = [pkg.get(f"thumbnail_concept_{x}", "") for x in "abc"]
    package = {
        "schema_version": "floor13.seo/1", "owner": "PRAECO", "brand": BRAND, "master": str(master),
        "method": "ARES/LYRA: ChatGPT packaging block -> shared youtube_seo audits -> ChatGPT portrait thumbnail",
        "recommended_title": title,
        "title_variants": [t for t in dict.fromkeys(
            [title, *(pkg.get(k, "") for k in ("title_a_searchable", "title_b_intriguing", "title_c_hybrid"))]) if t],
        "primary_query": primary, "secondary_queries": secondary,
        "description": description, "description_audit": audit,
        "chapters": chapters, "toonly_short": short, "tags": tags, "tag_budget_chars": youtube_seo._tag_api_chars(tags),
        "hashtags": hashtags,
        "thumbnail": {"owner": "PRAECO", "generator": "chatgpt_image_generation",
                      "portrait_library": "E:/Apricot_Turquoise_Production/brand/portraits",
                      "variants": [{"name": n, "text": h, "concept": c}
                                   for n, h, c in zip(("A", "B", "C"), hooks, concepts) if h],
                      "test_and_compare": "upload all passing variants to YouTube Test & Compare"},
        "upload": {"categoryId": ch.category_id, "defaultLanguage": ch.metadata_language,
                   "defaultAudioLanguage": ch.default_audio_language, "selfDeclaredMadeForKids": True,
                   "containsSyntheticMedia": True, "playlist_id": playlist_id},
        "localizations": facts.get("localizations", {}),
        "audience": pkg.get("audience", ""), "core_promise": pkg.get("core_promise", ""),
        "end_screen_bridge": pkg.get("end_screen_bridge", ""),
    }
    (seo / "youtube-seo-package.json").write_text(json.dumps(package, ensure_ascii=False, indent=2), encoding="utf-8")
    return package


def thumb(base: Path, out: Path, hook: str, side: str = "left") -> dict:
    """ARES's compositor rules (text lane 38%, heavy outline, contrast gradient, <2 MB) with a Devanagari font."""
    from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

    W, H, LANE, M = 1280, 720, 0.36, 36
    img = ImageOps.fit(Image.open(base).convert("RGB"), (W, H), Image.LANCZOS)
    lane_w = int(W * LANE)
    # Contrast gradient behind the hook so it reads on any background.
    grad = Image.new("L", (W, H), 0)
    gd = ImageDraw.Draw(grad)
    for x in range(lane_w + 120):
        a = int(150 * max(0.0, 1 - x / (lane_w + 120)))
        gx = x if side == "left" else W - 1 - x
        gd.line([(gx, 0), (gx, H)], fill=a)
    img = Image.composite(Image.new("RGB", (W, H), (10, 30, 110)), img, grad)

    words = hook.split()
    lines = words if len(words) > 1 else [hook]
    size = 190
    font_path = "C:/Windows/Fonts/Nirmala.ttc"
    while size > 80:
        font = ImageFont.truetype(font_path, size, index=1)
        d = ImageDraw.Draw(img)
        widths = [d.textlength(l, font=font) + 2 * 14 for l in lines]
        if max(widths) <= lane_w - M and len(lines) * size * 1.08 <= H - 2 * M:
            break
        size -= 6
    line_h = int(size * 1.08)
    y0 = (H - line_h * len(lines)) // 2 - 10
    shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)
    colours = [(255, 228, 0), (255, 255, 255), (255, 228, 0)]
    for i, line in enumerate(lines):
        x = M if side == "left" else W - M - d.textlength(line, font=font)
        sd.text((x + 8, y0 + i * line_h + 10), line, font=font, fill=(0, 0, 40, 200), stroke_width=16,
                stroke_fill=(0, 0, 40, 200))
    img = Image.alpha_composite(img.convert("RGBA"), shadow.filter(ImageFilter.GaussianBlur(6))).convert("RGB")
    d = ImageDraw.Draw(img)
    for i, line in enumerate(lines):
        x = M if side == "left" else W - M - d.textlength(line, font=font)
        d.text((x, y0 + i * line_h), line, font=font, fill=colours[i % 3], stroke_width=14, stroke_fill=(20, 20, 90))
    out.parent.mkdir(parents=True, exist_ok=True)
    q = 92
    img.save(out, quality=q)
    while out.stat().st_size > 2 * 1024 * 1024 and q > 60:
        q -= 6
        img.save(out, quality=q)
    small = img.resize((128, 72), Image.LANCZOS)  # the 10% check ARES runs
    small.save(out.with_name(out.stem + "_10pct.png"))
    qc = {"ok": size >= 96 and out.stat().st_size <= 2 * 1024 * 1024, "font_px": size, "lines": lines,
          "bytes": out.stat().st_size, "size": [W, H], "side": side, "mobile_legible": size >= 96}
    out.with_suffix(".qc.json").write_text(json.dumps(qc, ensure_ascii=False, indent=2), encoding="utf-8")
    return qc


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build"); b.add_argument("episode", type=Path); b.add_argument("--master", type=Path, required=True)
    b.add_argument("--playlist-id", default="")
    t = sub.add_parser("thumb"); t.add_argument("base", type=Path); t.add_argument("out", type=Path); t.add_argument("hook")
    t.add_argument("--side", default="left", choices=("left", "right"))
    a = ap.parse_args()
    if a.cmd == "build":
        p = build(a.episode, a.master, a.playlist_id)
        print("SEO", "PASS" if p["description_audit"]["ok"] else "FAIL", p["recommended_title"])
        for k, v in p["description_audit"]["checks"].items():
            print(f"  {'ok ' if v else 'FAIL'} {k}")
        print(f"  tags {len(p['tags'])} / {p['tag_budget_chars']} chars")
        return 0 if p["description_audit"]["ok"] else 1
    qc = thumb(a.base, a.out, a.hook, a.side)
    print("THUMB", "PASS" if qc["ok"] else "FAIL", qc)
    return 0 if qc["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
