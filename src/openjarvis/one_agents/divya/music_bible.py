"""ElevenLabs Music composition-plan rules for DIVYA devotional songs.

The constants and validation in this module are deliberately provider-facing.
They turn the editorial song into short, lyric-dense vocal chunks and explicit
instrumental chunks before a billable request is allowed.
"""

from __future__ import annotations

from .core import Blocked


VERSION = "divya-eleven-music-bible/v1"

OFFICIAL_SOURCES = (
    "https://elevenlabs.io/docs/eleven-api/guides/how-to/music/composition-plans",
    "https://elevenlabs.io/docs/overview/capabilities/music/best-practices",
    "https://elevenlabs.io/docs/help-center/product/core-capabilities/music/are-there-any-best-practices-for-prompting-eleven-music",
    "https://elevenlabs.io/docs/api-reference/music/compose",
    "https://elevenlabs.io/eleven-music-api",
)

GLOBAL_POSITIVE_STYLES = (
    "one continuous original Hindu devotional song",
    "one lead singer, one key, one tempo, one taal, one melodic identity and one mix throughout",
    "clear natural Hindi diction with syllabic delivery and minimal melisma",
    "sing only the written Devanagari lyrics in their exact order",
    "complete every written word before any instrumental answer",
    "seamless accompaniment across section boundaries without silence, reset or a new-song opening",
)

GLOBAL_NEGATIVE_STYLES = (
    "spoken narration",
    "artist imitation",
    "distorted vocals",
    "missing lyrics",
    "word substitution",
    "paraphrased lyrics",
    "invented lyrics",
    "unwritten lyric repetition",
    "repeat previous lyrics to fill time",
    "endless refrain loop",
    "vocal filler syllables",
    "excessive alaap",
    "long instrumental intro",
    "separate songs per section",
    "section restart",
    "new singer",
    "tempo change",
    "key change",
    "premature cadence",
    "silence or fade between sections",
)


def validate_section_density(section: dict) -> None:
    """Block sparse vocal chunks, the failure mode that causes lyric looping."""
    duration = float(section["duration"])
    lines = list(section.get("lines") or [])
    if not lines:
        if not 3 <= duration <= 40:
            raise Blocked("Instrumental Music chunks must be 3-40 seconds")
        return
    if len(lines) > 8:
        raise Blocked("A vocal Music chunk may contain at most eight lyric lines")
    seconds_per_line = duration / len(lines)
    if not 3 <= seconds_per_line <= 12:
        raise Blocked(
            f"Unsafe lyric density in {section.get('name')!r}: {seconds_per_line:.1f}s per line; "
            "DIVYA requires 3-12s per written line"
        )


def validate_plan(sections: list[dict]) -> None:
    if not sections or len(sections) > 30:
        raise Blocked("ElevenLabs Music plan must contain 1-30 chunks")
    for section in sections:
        validate_section_density(section)
    total = sum(float(section["duration"]) for section in sections)
    if not 3 <= total <= 600:
        raise Blocked("ElevenLabs Music plan must total 3-600 seconds")
    first_vocal = next((row for row in sections if row.get("lines")), None)
    if first_vocal is None:
        raise Blocked("DIVYA Music plan requires sung lyrics")


def normalize_sections(sections: list[dict]) -> list[dict]:
    """Convert sparse editorial sections into safe provider chunks.

    Lyrics are never changed. Oversized vocal time becomes explicit
    instrumental continuation instead of inviting the model to repeat words.
    """
    normalized: list[dict] = []
    for section in sections:
        lines = list(section.get("lines") or [])
        duration = float(section["duration"])
        if not lines:
            remaining = duration
            part = 1
            while remaining:
                size = min(40.0, remaining)
                normalized.append({**section, "name": f"{section['name']} {part}" if duration > 40 else section["name"],
                                   "duration": size, "lines": []})
                remaining -= size
                part += 1
            continue
        groups = [lines[index:index + 8] for index in range(0, len(lines), 8)]
        # An explicitly authored slow phrase must not silently lose vocal time
        # to an instrumental chunk. Retain the existing default for legacy
        # plans and validate the opt-in against the same 3-12s density gate.
        if section.get('preserve_authored_vocal_duration') is True:
            validate_section_density(section)
            vocal_duration = duration
        else:
            vocal_duration = min(duration, len(lines) * 8.0)
        if vocal_duration / len(lines) < 3:
            raise Blocked(f"Not enough duration to sing {section.get('name')!r} clearly")
        consumed = 0.0
        for index, group in enumerate(groups, 1):
            size = vocal_duration * len(group) / len(lines)
            consumed += size
            normalized.append({**section,
                               "name": f"{section['name']} {index}" if len(groups) > 1 else section["name"],
                               "duration": size, "lines": group})
        remaining = round(duration - consumed, 6)
        part = 1
        while remaining > 0:
            size = min(40.0, remaining)
            normalized.append({"name": f"{section['name']} instrumental {part}", "duration": size,
                               "lines": [], "styles": list(section.get("styles") or [])})
            remaining = round(remaining - size, 6)
            part += 1
    validate_plan(normalized)
    return normalized


def chunk_text(section: dict) -> str:
    label = str(section["name"])
    lines = list(section.get("lines") or [])
    if lines:
        return f"[{label}]\n" + "\n".join(lines)
    return f"[{label}]\n{{instrumental break; no vocals; continue the same song}}"


def chunk_styles(section: dict, *, first: bool, final: bool) -> tuple[list[str], list[str]]:
    lines = list(section.get("lines") or [])
    entry = (
        "lead vocal begins on beat one; establish the permanent melody and groove"
        if first and lines else
        "continue directly from the previous section on the same groove and melodic identity"
    )
    exit_style = (
        "after the final complete written word, give one short musical resolution and end"
        if final else
        "do not resolve, stop or fade here; carry the accompaniment into the next chunk"
    )
    local = list(section.get("styles") or [])
    if lines:
        local.insert(0, "sing each written line exactly once; do not repeat or skip a line")
    else:
        local.insert(0, "instrumental continuation only; no sung or spoken words")
    positive = list(dict.fromkeys([*GLOBAL_POSITIVE_STYLES, entry, exit_style, *local]))
    negative = list(GLOBAL_NEGATIVE_STYLES)
    if not lines:
        negative.extend(["vocals", "lyrics", "chanting", "spoken words"])
    return positive[:50], list(dict.fromkeys(negative))[:50]
