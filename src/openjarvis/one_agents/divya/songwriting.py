"""Permanent RAAG songwriting contract for original Hindi devotional songs.

Traditional scripture, Aarti, mantra and supplied sacred text are deliberately
outside this validator: they must be preserved, sourced and reviewed verbatim.
"""
from __future__ import annotations

import re
import unicodedata
from pathlib import Path
from typing import Any

from .core import Blocked, fingerprint, write
from .bhajan_rhythm import WRITING


STANDARD_VERSION = "divya-devotional-songwriting/v1"
ALLOWED_SCHEMES = {"AABB", "ABAB"}
WEAK_ENDINGS = {"है", "हूँ", "हो", "हैं", "में", "से", "को", "का", "की", "के"}
DEVANAGARI = re.compile(r"[\u0900-\u097f]")


def permanent_prompt() -> str:
    """Canonical prompt appended to every future original-song commission."""
    return (
        "Write one finished, emotionally engaging and connected Hindi devotional song in Devanagari. "
        "Meaning comes before rhyme. Identify the addressee, central emotion, one remembered idea and an "
        "opening-to-ending emotional arc before drafting. Use a short memorable mukhaḍā and intentional chorus "
        "returns. Each antara must develop one coherent new thought. Default to audible AABB rhyme in four-line "
        "verses; use ABAB only when more natural. Grammatical particles such as hai, ho, mein or se do not count "
        "as rhymes by themselves. Never repeat an identical final word as a substitute for rhyme, distort Hindi, "
        "invent words or copy recognizable lyrics. Keep paired lines close in sung duration, syllabic weight and "
        "breathing pattern. Preserve correct grammar, respectful address and devotional facts. Do not rewrite "
        "traditional sacred text to force rhyme. Silently read every line aloud, check connected meaning, audible "
        "rhyme, cadence, hook strength and devotional accuracy, then rewrite weak pairs before returning only the "
        "finished labelled lyrics." + WRITING
    )


def commission_fields(*, addressee: str, central_emotion: str, main_idea: str,
                      emotional_arc: list[str], hook_lines: list[str],
                      default_rhyme_scheme: str = "AABB") -> dict[str, Any]:
    """Stable schema that a lyric-writing agent must fill before approval."""
    return {
        "standard_version": STANDARD_VERSION,
        "addressee": addressee,
        "central_emotion": central_emotion,
        "main_idea": main_idea,
        "emotional_arc": emotional_arc,
        "default_rhyme_scheme": default_rhyme_scheme,
        "hook_lines": hook_lines,
        "prompt": permanent_prompt(),
    }


def _weight(line: str) -> int:
    return len(re.sub(r"[^\u0900-\u097fA-Za-z0-9]", "", line))


def _normalise_line(line: str) -> str:
    return unicodedata.normalize("NFC", str(line)).strip()


def _section_lines(section: dict[str, Any]) -> list[str]:
    return [_normalise_line(line) for line in section.get("lines") or []]


def validate_original_song(mission: dict[str, Any]) -> dict[str, Any]:
    """Fail closed when a new original song is a line collection, not a song.

    Rhyme is judged by a human/RAAG audible-rhyme review. The validator binds
    that evidence to exact line endings and also enforces structural/cadence
    invariants that are safe to check mechanically.
    """
    if mission.get("composition_type") != "original_bhajan":
        return {"status": "NOT_APPLICABLE", "traditional_text_preserved": True}
    standard = mission.get("songwriting") or {}
    if standard.get("standard_version") != STANDARD_VERSION:
        raise Blocked("Original song is missing the permanent DIVYA songwriting standard")
    for key in ("addressee", "central_emotion", "main_idea"):
        if not str(standard.get(key) or "").strip():
            raise Blocked(f"Original song is missing songwriting intent: {key}")
    arc = standard.get("emotional_arc") or []
    if len(arc) < 3 or any(not str(item).strip() for item in arc):
        raise Blocked("Original song needs an opening-to-resolution emotional arc")
    default_scheme = standard.get("default_rhyme_scheme")
    if default_scheme not in ALLOWED_SCHEMES:
        raise Blocked("Original song rhyme scheme must be AABB or ABAB")

    sections = mission.get("lyric_sections") or []
    if len(sections) < 6:
        raise Blocked("Original song needs labelled mukhaḍā, at least two antaras, returns and ending")
    labels = [str(section.get("label") or "").strip() for section in sections]
    if not labels or labels[0] != "मुखड़ा" or labels.count("मुखड़ा") < 3:
        raise Blocked("Original song must open with and intentionally return to the same मुखड़ा")
    if sum(label.startswith("अंतरा") for label in labels) < 2 or labels[-1] != "समापन":
        raise Blocked("Original song needs at least two अंतरा and a resolving समापन")

    hook = [_normalise_line(line) for line in standard.get("hook_lines") or []]
    if not 2 <= len(hook) <= 4 or hook != _section_lines(sections[0]):
        raise Blocked("The memorable hook must exactly match the opening मुखड़ा")
    flattened = [line for section in sections for line in _section_lines(section)]
    lyrics = [_normalise_line(line) for line in mission.get("lyrics") or []]
    if flattened != lyrics:
        raise Blocked("Labelled song structure must bind exactly to mission lyrics")
    if any(flattened.count(line) < 3 for line in hook):
        raise Blocked("Every मुखड़ा line must return unchanged after both antaras")

    problems: list[str] = []
    seen_non_hook: set[str] = set()
    for index, section in enumerate(sections, 1):
        lines = _section_lines(section)
        label = labels[index - 1]
        if not lines or any(not DEVANAGARI.search(line) for line in lines):
            problems.append(f"{label}: lyrics must be non-empty Devanagari")
            continue
        if any(not line.endswith(("।", "॥", "?", "!")) for line in lines):
            problems.append(f"{label}: every sung line needs a natural breathing close")
        weights = [_weight(line) for line in lines]
        if min(weights, default=0) < 8 or max(weights, default=0) > 72:
            problems.append(f"{label}: line cadence is too short or too explanatory")
        if min(weights, default=1) and max(weights) / min(weights) > 1.65:
            problems.append(f"{label}: paired line cadence is unbalanced")
        if label not in {"मुखड़ा", "समापन"}:
            for line in lines:
                if line in seen_non_hook:
                    problems.append(f"{label}: repeated idea/line outside the intentional hook")
                seen_non_hook.add(line)
        if label.startswith("अंतरा"):
            scheme = section.get("rhyme_scheme") or default_scheme
            if scheme not in ALLOWED_SCHEMES or len(lines) != 4:
                problems.append(f"{label}: use one four-line AABB or ABAB verse")
                continue
            evidence = section.get("rhyme_review") or []
            expected_pairs = ({(1, 2), (3, 4)} if scheme == "AABB" else {(1, 3), (2, 4)})
            observed_pairs: set[tuple[int, int]] = set()
            for pair in evidence:
                numbers = tuple(pair.get("lines") or ())
                endings = [_normalise_line(item).rstrip("।॥?!") for item in pair.get("ending_phrases") or []]
                if len(numbers) != 2 or len(endings) != 2:
                    continue
                observed_pairs.add(numbers)
                if pair.get("audible_rhyme") is not True:
                    problems.append(f"{label}: rhyme pair {numbers} was not approved aloud")
                if endings[0] == endings[1] or any(item in WEAK_ENDINGS for item in endings):
                    problems.append(f"{label}: identical/grammatical ending is not a rhyme")
                for line_no, ending in zip(numbers, endings):
                    if not lines[line_no - 1].rstrip("।॥?!").endswith(ending):
                        problems.append(f"{label}: rhyme evidence is not bound to line {line_no}")
            if observed_pairs != expected_pairs:
                problems.append(f"{label}: audible rhyme evidence does not match {scheme}")

    review = mission.get("songwriting_review") or {}
    required_checks = (
        "natural_hindi", "connected_meaning", "audible_rhyme", "cadence_and_breathing",
        "memorable_chorus", "devotional_accuracy", "no_forced_fillers", "no_reference_imitation",
    )
    if any(review.get(check) is not True for check in required_checks):
        problems.append("mandatory silent editing checklist is incomplete")
    if problems:
        raise Blocked("Songwriting standard failed: " + "; ".join(problems[:8]))
    return {
        "status": "PASS", "standard_version": STANDARD_VERSION,
        "section_count": len(sections), "line_count": len(lyrics),
        "hook_sha256": fingerprint(hook), "lyrics_sha256": fingerprint(lyrics),
        "rhyme_scheme": default_scheme,
    }


def audit(root: Path, mission: dict[str, Any]) -> dict[str, Any]:
    result = validate_original_song(mission)
    target = Path(root) / "review-package" / "songwriting-audit.json"
    write(target, {**result, "mission_id": mission.get("mission_id")})
    return {**result, "files": [str(target)]}
