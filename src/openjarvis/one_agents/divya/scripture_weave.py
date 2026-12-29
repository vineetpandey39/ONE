"""Opt-in Suno arrangement for original bhajans with exact traditional excerpts."""

from .core import Blocked

PROFILE = "scripture_weave_v1"

def style_for(mission, sections):
    """Validate exact excerpt positions and return a continuous light arrangement."""
    weave = mission.get("scripture_weave")
    if not isinstance(weave, dict):
        raise Blocked("Scripture weave requires source-bound excerpt details")

    excerpts = weave.get("excerpts")
    sources = mission.get("scripture_sources")
    if not isinstance(excerpts, list) or not excerpts or not isinstance(sources, list) or not sources:
        raise Blocked("Scripture weave requires traditional excerpts and source citations")

    section_lines = [section["lines"] for section in sections]
    positions = set()
    for excerpt in excerpts:
        if not isinstance(excerpt, dict):
            raise Blocked("Malformed scripture excerpt")
        section, line = excerpt.get("section_index"), excerpt.get("line_index")
        source_index = excerpt.get("source_index")
        exact = excerpt.get("exact_text")
        if (
            type(section) is not int or not 0 <= section < len(section_lines)
            or type(line) is not int or not 0 < line < len(section_lines[section]) - 1
            or type(source_index) is not int or not 0 <= source_index < len(sources)
            or not isinstance(exact, str) or not exact.strip()
            or section_lines[section][line] != exact or (section, line) in positions
        ):
            raise Blocked("Each traditional line must be exact and embedded inside an antara")
        source = sources[source_index]
        if not isinstance(source, dict) or not all(source.get(k) for k in ("edition", "locator", "rights")):
            raise Blocked("Each traditional excerpt needs its edition, locator and rights basis")
        positions.add((section, line))

    for section, line in positions:
        if (section, line - 1) in positions or (section, line + 1) in positions:
            raise Blocked("Follow each traditional line with an original line in the same antara")

    minutes = weave.get("target_minutes", [7, 8])
    if minutes not in ([7, 8], [10, 10]):
        raise Blocked("Scripture weave supports a 7–8 minute or 10 minute brief")
    duration = "7–8 minutes" if minutes == [7, 8] else "10 minutes"
    legacy = (
        f"Light original devotional bhajan, aim for {duration} in one continuous take. "
        "Warm clear solo vocal, steady gentle keherwa, soft tabla, tanpura, light harmonium "
        "and sparse bansuri. Maintain the same singer, key, pulse and accompaniment "
        "through the original and traditional lines. Sing each written line in order, "
        "keeping the original diction of the quoted text. Use natural breaths and brief "
        "instrumental answers while the groove continues. Avoid skipped lines, extra "
        "words, unwritten repetitions and section resets. Sing the entire ending before "
        "a gentle cadence and fade. Use a fresh melody without musical references."
    )

    # Preserve the signed request of a previously prepared song on resume.
    if mission.get('suno_style_prompt') == legacy:
        return legacy
    from .bhajan_rhythm import music, check_verse_fit
    check_verse_fit(sections)
    return music(mission.get('deity','devotional'), f"Aim for {duration} in one continuous take. ")
