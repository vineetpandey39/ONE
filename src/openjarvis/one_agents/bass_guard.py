"""Bass control for finished songs, shared by Floor 12 and Floor 13 (Vineet, 2 Jan 2027).

Suno songs carry a 35-40 Hz thump that grows by about 10 dB towards the end, louder than the voice on a television.
Loudness and peak checks never saw it. This removes the thump, holds the remaining bass under the voice range for
the whole song, and refuses a master where it is still there. Length and timing stay exact (zero-phase filters).

    python -m openjarvis.one_agents.bass_guard check <audio or video> ...
    python -m openjarvis.one_agents.bass_guard fix <song> <new.wav>
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import numpy as np

RATE = 48000
THUMP_LIMIT = -12.0   # 30-60 Hz against 250-2000 Hz, worst 10 s
BASS_LIMIT = -4.0     # 30-120 Hz against 250-2000 Hz, worst 10 s
HOLD = -8.0           # where fix() keeps the low band, in dB under the voice range


def load(path) -> np.ndarray:
    raw = subprocess.check_output(["ffmpeg", "-nostdin", "-v", "error", "-i", str(path), "-map", "0:a:0", "-ac", "2",
                                   "-ar", str(RATE), "-f", "f32le", "-"])
    return np.frombuffer(raw, np.float32).reshape(-1, 2).astype(np.float64)


def measure(x: np.ndarray) -> dict:
    w = RATE // 2
    mono = x.mean(1)
    n = len(mono) // w
    if n < 4:
        raise ValueError("Audio is too short to check the bass")
    f = np.fft.rfftfreq(w, 1 / RATE)
    power = np.abs(np.fft.rfft(mono[:n * w].reshape(n, w) * np.hanning(w))) ** 2
    band = lambda a, b: power[:, (f >= a) & (f < b)].sum(1)
    thump, bass, voice = band(30, 60), band(30, 120), band(250, 2000)
    size = min(20, n)
    roll = lambda v: np.convolve(v, np.ones(size) / size, "valid")
    thump, bass, voice = roll(thump), roll(bass), roll(voice)
    loud = voice > voice.max() * 10 ** -1.5           # quiet intros and fades are not judged
    voice = np.maximum(voice, voice.mean() / 4)       # a drum-only bar is judged against the song, not against silence
    rel = lambda v: 10 * np.log10((v[loud] + 1e-12) / voice[loud])
    at = np.flatnonzero(loud)[int(np.argmax(rel(bass)))] / 2
    row = dict(thump_db=round(float(rel(thump).max()), 1), bass_db=round(float(rel(bass).max()), 1), worst_at_s=float(at))
    row["ok"] = row["thump_db"] <= THUMP_LIMIT and row["bass_db"] <= BASS_LIMIT
    return row


def check(path) -> dict:
    return measure(load(path))


def require(path) -> dict:
    row = check(path)
    if not row["ok"]:
        raise ValueError(f"Bass too heavy for a television at {row['worst_at_s']:.0f} s: thump {row['thump_db']} dB "
                         f"(limit {THUMP_LIMIT}), bass {row['bass_db']} dB (limit {BASS_LIMIT}). Run bass_guard fix on the song")
    return row


def process(x: np.ndarray) -> np.ndarray:
    """One pass suits most songs. A song whose drums keep growing while the singing stops gets a firmer one."""
    for hold, split in ((HOLD, 130), (HOLD - 4, 150), (HOLD - 8, 170)):
        y = _pass(x, hold, split)
        if measure(y)["ok"]:
            break
    return y


def _pass(x: np.ndarray, hold: float, split: float) -> np.ndarray:
    from scipy.signal import butter, sosfiltfilt
    from scipy.ndimage import uniform_filter1d
    filt = lambda order, hz, kind, v: sosfiltfilt(butter(order, hz, kind, fs=RATE, output="sos"), v, axis=0)
    y = filt(3, 52, "hp", x)
    low = filt(2, split, "lp", y)
    rest = y - low
    level = lambda v, s: np.sqrt(np.maximum(uniform_filter1d((v ** 2).mean(1), int(s * RATE), mode="nearest"), 1e-14))
    voice = level(filt(2, (250, 2000), "bp", y), 8)
    voice = np.maximum(voice, .3 * np.sqrt((voice ** 2).mean()))
    goal = voice * 10 ** (hold / 20)
    gain = np.minimum(1, goal / level(low, 1.5))                       # the slow build-up
    gain = uniform_filter1d(gain, RATE // 4, mode="nearest")
    hit = level(low * gain[:, None], .06)
    gain *= uniform_filter1d(np.minimum(1, 2.2 * goal / hit), RATE // 50, mode="nearest")   # single heavy hits
    return rest + low * gain[:, None]


def fix(source, target) -> dict:
    """Write a 24-bit 48 kHz WAV. Loudness is left to the mastering step that follows."""
    target = Path(target)
    x = load(source)
    before = measure(x)
    y = x if before["ok"] else process(x)
    peak = float(np.abs(y).max())
    if peak > .99:
        y = y * (.99 / peak)
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "f64le", "-ar", str(RATE), "-ac", "2", "-i", "-",
                    "-c:a", "pcm_s24le", str(target)], input=y.tobytes(), check=True)
    after = check(target)
    row = dict(changed=not before["ok"], before=before, after=after)
    if not after["ok"]:
        raise ValueError(f"Bass still too heavy after the fix: {json.dumps(row)}")
    return row


def main(argv=None) -> int:
    a = list(sys.argv[1:] if argv is None else argv)
    if len(a) >= 2 and a[0] == "check":
        rows = {p: check(p) for p in a[1:]}
        print(json.dumps(rows, indent=1, ensure_ascii=False))
        return 0 if all(r["ok"] for r in rows.values()) else 1
    if len(a) == 3 and a[0] == "fix":
        print(json.dumps(fix(a[1], a[2]), indent=1))
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
