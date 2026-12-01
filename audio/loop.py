"""Seamless music loops: cut a loop with a crossfade or zero-crossing seam, and measure the seam. Stdlib only.

Crossfade seam: the loop is the first `length` seconds of the source, and its first `crossfade` seconds are mixed
(equal power) with the source just after the loop end. The loop's last sample then runs into its first sample exactly
as the source ran on, so the seam is continuous. The source must be at least length + crossfade long.
Zero-crossing seam: start and end move to rising zero crossings of the channel mean, the end within the profile's
length tolerance. No mixing, so it needs material that crosses zero often (not sub-bass or silence at the start).

Seam checks compare WINDOW-sample windows on both sides of the seam: last sample to first sample against the largest
sample step inside those windows, and the RMS and octave-band spectrum change across the seam beyond the larger change
between neighbouring windows on either side, so music that changes on its own does not fail.
"""
import array
import cmath
import json
import math
import tempfile
from pathlib import Path

from audio import measure

WINDOW = 2048  # samples per seam window, about 43 ms at 48 kHz; a power of two for the FFT
KEYS = ("seam_step_ratio", "seam_rms_db", "seam_spectral")


def length(seconds=None, bpm=None, bars=None, beats=4):
    """Loop length in seconds from a given length or from tempo and bars, or None to loop the whole source."""
    if seconds is not None:
        return float(seconds)
    if bpm and bars:
        return bars * beats * 60.0 / bpm
    return None


def samples(path):
    """Exact sample count of the first audio stream (ffprobe duration_ts; WAV time base is 1/rate)."""
    text = measure.run(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=duration_ts",
                        "-of", "json", str(path)])
    return int(json.loads(text[text.index("{"):])["streams"][0]["duration_ts"])


def pcm(path, channels, trim="", tail=None):
    """32-bit float samples per channel. `trim` is an atrim filter; `tail` reads only the last `tail` seconds."""
    with tempfile.TemporaryDirectory() as scratch:
        raw = Path(scratch) / "samples.raw"
        measure.run(["ffmpeg", "-nostdin", "-hide_banner", *(["-sseof", f"-{tail}"] if tail else []), "-i", str(path),
                     *(["-af", trim] if trim else []), "-ac", str(channels), "-c:a", "pcm_f32le", "-f", "f32le",
                     str(raw)])
        data = array.array("f", raw.read_bytes())
    return [data[c::channels] for c in range(channels)]


def rising(mean, first=1):
    """Indexes i where the signal crosses zero going up: mean[i - 1] <= 0 < mean[i]."""
    return [i for i in range(max(first, 1), len(mean)) if mean[i - 1] <= 0 < mean[i]]


def mono(chans):
    return [sum(frame) / len(frame) for frame in zip(*chans)]


def cut(path, settings, seconds, rate, channels):
    """FFmpeg filter graph ([0:a] to [o]) that cuts the loop from a shaped WAV, and the loop length in samples.
    Returns (graph, samples, None) or (None, None, reason)."""
    total = samples(path)
    want = round(seconds * rate) if seconds else None
    if settings["seam"] == "crossfade":
        fade = round(settings["crossfade"] * rate)
        want = want or total - fade
        if want <= fade or total < want + fade:
            return None, None, (f"loop: source is {total / rate:.3f} s, a {want / rate:.3f} s loop with a "
                                f"{fade / rate:.3f} s crossfade needs {(want + fade) / rate:.3f} s")
        if not fade:
            return f"[0:a]atrim=end_sample={want}[o]", want, None
        part = "atrim=start_sample={}:end_sample={},asetpts=N/SR/TB[{}]"
        graph = (f"[0:a]asplit=3[a][b][c];[a]{part.format(0, fade, 'head')};[b]{part.format(fade, want, 'body')};"
                 f"[c]{part.format(want, want + fade, 'tail')};[tail][head]acrossfade=ns={fade}:c1=qsin:c2=qsin[seam];"
                 f"[seam][body]concat=n=2:v=0:a=1[o]")
        return graph, want, None
    slack = round(settings["length_tolerance"] * rate)
    if want is not None and want <= 2 * slack:
        return None, None, f"loop: a {want / rate:.3f} s loop is too short for a zero-crossing seam"
    starts = rising(mono(pcm(path, channels, f"atrim=end_sample={WINDOW}")))
    if not starts:
        return None, None, f"loop: no rising zero crossing in the first {WINDOW} samples"
    begin = starts[0]
    goal = begin + want if want else total - slack
    low, high = goal - slack, min(goal + slack + 1, total)
    if want and goal + slack > total:
        return None, None, f"loop: source is {total / rate:.3f} s, shorter than the loop {(goal + slack) / rate:.3f} s"
    # the window starts one sample early so a crossing exactly at `low` is seen
    near = [low - 1 + i for i in rising(mono(pcm(path, channels, f"atrim=start_sample={low - 1}:end_sample={high}")))]
    if not near:
        return None, None, f"loop: no rising zero crossing within {settings['length_tolerance']} s of the loop end"
    end = min(near, key=lambda i: abs(i - goal))
    return f"[0:a]atrim=start_sample={begin}:end_sample={end},asetpts=N/SR/TB[o]", end - begin, None


def fft(values):
    """Radix-2 FFT of a list whose length is a power of two."""
    if len(values) == 1:
        return values
    even, odd = fft(values[0::2]), fft(values[1::2])
    turn = [cmath.exp(-2j * math.pi * k / len(values)) * odd[k] for k in range(len(odd))]
    return [e + t for e, t in zip(even, turn)] + [e - t for e, t in zip(even, turn)]


def bands(window):
    """Magnitude per octave band of a Hann-windowed block (DC left out)."""
    size = len(window)
    spectrum = fft([x * (0.5 - 0.5 * math.cos(2 * math.pi * i / size)) for i, x in enumerate(window)])
    out = [0.0] * (int(math.log2(size // 2)) + 1)
    for k in range(1, size // 2 + 1):
        out[int(math.log2(k))] += abs(spectrum[k])
    return out


def distance(a, b):
    """1 - cosine similarity of two band vectors: 0 same shape, 1 nothing in common."""
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(x * x for x in b))
    return 1 - sum(x * y for x, y in zip(a, b)) / norm if norm else float(any(a) or any(b))


def level(window):
    return 20 * math.log10(max(math.sqrt(sum(x * x for x in window) / len(window)), 1e-6))


def seam(path, facts):
    """Seam measures of a loop file: step ratio, RMS change (dB) and spectral change beyond its neighbours."""
    chans, span = facts["channels"], 2 * WINDOW
    head = pcm(path, chans, f"atrim=end_sample={span}")
    tail = [c[-span:] for c in pcm(path, chans, tail=min(1.0, facts["duration"]))]
    if len(head[0]) < span or len(tail[0]) < span:
        raise RuntimeError(f"shorter than the {span} samples each side the seam checks need")
    step = max(abs(h[0] - t[-1]) for h, t in zip(head, tail))
    inner = max(abs(c[i + 1] - c[i]) for c in head + tail for i in range(span - 1))
    t2, t1 = (mono(tail)[i:i + WINDOW] for i in (0, WINDOW))
    h1, h2 = (mono(head)[i:i + WINDOW] for i in (0, WINDOW))
    rms = abs(level(t1) - level(h1)) - max(abs(level(t2) - level(t1)), abs(level(h1) - level(h2)))
    t2, t1, h1, h2 = map(bands, (t2, t1, h1, h2))
    spectral = distance(t1, h1) - max(distance(t2, t1), distance(h1, h2))
    return {"seam_step_ratio": round(step / max(inner, 1e-4), 2), "seam_rms_db": round(max(rms, 0.0), 2),
            "seam_spectral": round(max(spectral, 0.0), 3)}


def check(path, settings, facts, expected=None):
    """Seam and length issues of one loop file, each starting with the check's name; adds the measures to facts."""
    facts.update(seam(path, facts))
    issues = []
    for name, key, limit in (("seam_step", "seam_step_ratio", "max_seam_step_ratio"),
                             ("seam_rms", "seam_rms_db", "max_seam_rms_db"),
                             ("seam_spectral", "seam_spectral", "max_seam_spectral")):
        if facts[key] > settings[limit]:
            issues.append(f"{name}: {facts[key]}, limit {settings[limit]}")
    if expected is not None and abs(facts["duration"] - expected) > settings["length_tolerance"]:
        issues.append(f"loop_length: {facts['duration']} s, expected {round(expected, 3)} "
                      f"+/- {settings['length_tolerance']} s")
    return issues
