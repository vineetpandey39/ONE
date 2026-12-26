"""@aibyvineet's daily reel goes on to YouTube Shorts on "AI Station by Vineet" (owner's list, 2026-12-25).

KAIROS's reel is posted on Instagram first; then ``after_reel`` sends the same file, private, by API and through ONE
UNIVERSE. The steps are ImagineIndia's own (imagineindia_shorts), with this channel, its words and its own ledger.

    python -m openjarvis.one_agents.aibyvineet_shorts                    what was sent and whether it is public
    python -m openjarvis.one_agents.aibyvineet_shorts --public <video id>
    python -m openjarvis.one_agents.aibyvineet_shorts --always on|off
"""
from __future__ import annotations

import importlib.util
import os
import re
from pathlib import Path

from . import imagineindia_shorts as _first

# a second copy of the same steps, so that the two channels can never share a setting
_spec = importlib.util.spec_from_file_location(__package__ + "._aibyvineet_line", _first.__file__)
line = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(line)
line.BRAND, line.ASSET, line.CHANNEL_ID = "aibyvineet", "aibyvineetYouTubeOAuthClient", "UCvfkEBI_9SXsgI-vnPPSVZw"
line.home = lambda: Path(os.environ.get("AIBYVINEET_SHORTS_HOME") or "E:/ONE-Suite/data/aibyvineet-shorts")


def package(out: dict, video: Path, title: str = "") -> dict:
    """The reel's own headline and caption, with the two Instagram lines said the YouTube way."""
    name = " ".join(line._clean(title.replace("*", "")).split())
    if not name:
        raise ValueError("the reel has no headline, so it has no title")
    room = 100 - len(" #Shorts")
    if len(name) > room:
        name = name[:room].rsplit(" ", 1)[0].rstrip(" ,")
    body, words = [], []
    for row in line._clean(out.get("caption")).splitlines():
        if re.fullmatch(r"\s*(#\w+\s*)+", row):
            words += re.findall(r"#(\w+)", row)
        elif re.match(r"\s*Follow\b", row, re.I):
            body.append("Subscribe karo AI Station by Vineet: roz ek AI system, seedhi Hindi mein.\nInstagram: aibyvineet")
        else:
            body.append(re.sub(r"^\s*Reel save kar lo", "Video save kar lo", row))
    tags = list(dict.fromkeys(words + ["AI Station by Vineet", "AI Hindi", "ChatGPT Hindi", "AI tools"]))
    text = "\n".join(body).strip() + "\n\nVoice: elevenlabs.io" + ("\n\n" + " ".join("#" + w for w in words[:3]) if words else "")
    return {"brand": "aibyvineet", "master": str(video), "recommended_title": name, "title_hashtags": ["#Shorts"], "description": text, "tags": tags,
            "upload": {"privacyStatus": "private", "categoryId": "27", "defaultLanguage": "en", "defaultAudioLanguage": "hi",
                       "selfDeclaredMadeForKids": False, "containsSyntheticMedia": True}}


line.package = package


def after_reel(job_id: str, video: Path, caption: str, title: str, *, execute: bool = True) -> dict:
    """One posted reel, once. Returns what happened and never raises."""
    return line.after_reel(job_id, {"final_video_with_audio": {"path": str(video)}, "caption": caption}, title, execute=execute)


if __name__ == "__main__":
    line.main()
