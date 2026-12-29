"""Shared direction for new Shloka songs. Keep musical cues out of sung lyrics."""
from .core import Blocked
import re

WRITING = (
    " Write to 84 BPM, 8-beat keherwa. Sing all antaras to the SAME melodic pattern: "
    "match each line to its counterpart in verse one for length, stress, breath and downbeat. "
    "Use short rhyming couplets with one concrete image each, never prose split across bars. "
    "Lift the final pair into a strong melodic answer; do not trail off or speak the endings. "
    "Check the meaning of every devotional action and who is speaking. Revise forced rhymes. "
    "Keep a four-line hook. For a long narrative with scripture use ten six-line antaras "
    "(three couplets each), return the hook after every two, then resolve gently. "
    "Preserve exact cited words inside each verse and respond with an original line."
)

def music(subject, duration=""):
    return (
        f"Light original devotional bhajan in Hindi, {subject}. {duration}"
        "84 BPM, steady 8-beat keherwa. Warm clear solo male singing at a moderate pace. "
        "One singer, key and groove. Every antara repeats the SAME melodic contour, downbeats, "
        "phrase lengths and breathing points as verse one. Sing tunefully, never recite. "
        "Lift the last two lines of each verse, sustain the cadence; no drop in energy. "
        "Catchy emotional recurring chorus. Soft dholak, tabla, harmonium, bansuri, manjira and tanpura. "
        "After each antara play a 5–7 second music-only response without humming, keeping the pulse. "
        "Sing every written word in order, including traditional lines, without rushing, omissions, "
        "ad-libs or extra repeats. Finish the entire final line, then a gentle instrumental fade."
    )

def check_verse_fit(sections):
    """Flag large written syllable-count mismatches, not an audio or metre certification."""
    baseline = None
    for section in sections:
        if not str(section.get("label", section.get("name", ""))).startswith("अंतरा"):
            continue
        counts = [len(re.findall(r"[अ-औक-ह](?!़?्)", line)) for line in section["lines"]]
        if baseline is None:
            baseline = counts
        if len(counts) != len(baseline) or any(abs(a-b) > max(4, min(a,b)*0.45)
                                               for a,b in zip(counts, baseline)):
            raise Blocked("Antara cadence differs from verse one; review phrasing before generation")
