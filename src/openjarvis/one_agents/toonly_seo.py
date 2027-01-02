"""PRAECO's YouTube package for Toonly Moonly, built the way ARES/LYRA build Sonia's and Planexium's.

Same pipeline, kids-channel rules:
  1. ChatGPT packaging block (YATRA's preproduction step): audience, core promise, primary query,
     secondary queries, three title candidates, three thumbnail hooks + concepts, tags, hashtags.
     Saved verbatim as <episode>/seo/packaging.txt.
  2. This file turns it into youtube-seo-package.json with the description LYRA writes
     (primary query + payoff before the 200-character fold, chapters, lyrics, playlist, subscribe,
     exactly three hashtags, AI disclosure) and runs the shared audits from youtube_seo.py
     (description_audit, tag budget). A failed audit exits 1: PRAECO does not upload on a FAIL.
  3. Export a text-free story cover with both friends and episode_hero.
     Run Floor 13 brand_review.py for the chosen final JPEG.

    python toonly_seo.py thumb <base.png> <out.jpg>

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
    # ChatGPT sometimes puts each tag in quotes, and YouTube tags may not hold quotes.
    return [q for p in re.split(r"\s*,\s*", value or "") if (q := p.strip().strip("\"'“”").strip())]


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
        facts.get("share_note", SHARE_NOTE),
        facts.get("ai_note", AI_NOTE),
        " ".join(hashtags),
    ]))[:5000]

    audit = youtube_seo.description_audit(description, primary, tags, ch)
    # Kids songs cite no sources; the travel/news rule does not apply. Everything else must pass.
    audit["checks"].pop("official_sources_present", None)
    audit["checks"]["related_playlist_present"] = (not playlist_url) or playlist_url in description
    title_words = set(re.findall(r"\w+", title.casefold()))
    audit["checks"]["title_has_primary_query_or_hook"] = (primary.casefold() in title.casefold()
                                                          or all(w in title_words for w in re.findall(r"\w+", primary.casefold()))
                                                          or any(w in title for w in ("छपाक", "Chhapak")))
    audit["checks"]["title_under_100"] = len(title) <= 100
    audit["checks"]["four_secondary_queries"] = len(secondary) >= 4
    if short:
        for key in ("chapters_present", "search_grouped_chapters"):
            audit["checks"].pop(key, None)
    audit["ok"] = all(audit["checks"].values())

    from openjarvis.one_agents.toonly_lao import episode_hero
    hero = episode_hero(json.loads((seo / "brief.json").read_text(encoding="utf-8-sig")))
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
        "thumbnail": {"owner": "PRAECO", "episode_hero": hero, "generator": "chatgpt_image_generation",
                      "portrait_library": "E:/Apricot_Turquoise_Production/brand/portraits",
                      "variants": [{"name": n, "text": "", "episode_hero": hero, "concept": c}
                                   for n, c in zip(("A", "B", "C"), concepts) if c],
                      "test_and_compare": "review each trio at mobile size before selection"},
        "upload": {"categoryId": ch.category_id, "defaultLanguage": ch.metadata_language,
                   "defaultAudioLanguage": ch.default_audio_language, "selfDeclaredMadeForKids": True,
                   "containsSyntheticMedia": True, "playlist_id": playlist_id},
        "localizations": facts.get("localizations", {}),
        "audience": pkg.get("audience", ""), "core_promise": pkg.get("core_promise", ""),
        "end_screen_bridge": pkg.get("end_screen_bridge", ""),
    }
    (seo / "youtube-seo-package.json").write_text(json.dumps(package, ensure_ascii=False, indent=2), encoding="utf-8")
    return package


def thumb(base: Path, out: Path, hook: str = "", side: str = "left") -> dict:
    """Accept old hook arguments for compatibility. Never paint text over the story."""
    from PIL import Image, ImageOps
    img = ImageOps.fit(Image.open(base).convert("RGB"), (1280, 720), Image.Resampling.LANCZOS)
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out, format="JPEG", quality=94, optimize=True)
    with Image.open(out) as exported:
        exported.resize((128, 72), Image.Resampling.LANCZOS).save(out.with_name(out.stem + "_10pct.png"))
    size = out.stat().st_size
    qc = {"ok": size <= 2 * 1024 * 1024, "bytes": size, "size": [1280, 720],
          "text_overlay": False, "requires_brand_review": True}
    out.with_suffix(".qc.json").write_text(json.dumps(qc, indent=2), encoding="utf-8")
    return qc


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build"); b.add_argument("episode", type=Path); b.add_argument("--master", type=Path, required=True)
    b.add_argument("--playlist-id", default="")
    t = sub.add_parser("thumb"); t.add_argument("base", type=Path); t.add_argument("out", type=Path); t.add_argument("hook", nargs="?", default="")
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
