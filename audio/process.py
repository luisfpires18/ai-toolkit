"""Turn one source file into a game-ready file for a category profile, and record it in the folder's manifest.json.

Chain: resample and set channels, trim silence (silenceremove), fade (afade), then loudnorm two-pass: pass 1 measures,
pass 2 applies the measured values in linear mode. A profile with a `loop` block cuts the loop (audio/loop.py)
between shaping and loudnorm, so the one linear gain keeps the seam. The source is only read; an existing output is
never replaced.
"""
import hashlib
import json
import re
import tempfile
from pathlib import Path

from audio import loop, measure

MANIFEST = "manifest.json"


def sha256(path):
    """Hex SHA-256 of a file."""
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def shape(profile):
    """The filter chain before loudness: sample rate, channel layout, silence trim and fades."""
    layout = {1: "mono", 2: "stereo"}[profile["channels"]]
    chain = [f"aresample={profile['sample_rate']}", f"aformat=channel_layouts={layout}"]
    trim = f"silenceremove=start_periods=1:start_threshold={profile['silence_threshold_db']}dB"
    head = ([trim] if profile["trim_silence"] else []) + ([f"afade=t=in:d={profile['fade_in']}"] if profile["fade_in"] else [])
    tail = ([trim] if profile["trim_silence"] else []) + ([f"afade=t=in:d={profile['fade_out']}"] if profile["fade_out"] else [])
    chain += head
    if tail:  # the end, worked on reversed so neither trim nor fade needs the length
        chain += ["areverse", *tail, "areverse"]
    return ",".join(chain)


def second_pass(profile, measured):
    """loudnorm with pass 1's measured values, linear so the whole file gets one gain."""
    # loudnorm reads measured_LRA=0 (a steady tone) as "not given" and then misapplies the gain; 0.1 is its floor here
    return (f"loudnorm=I={profile['loudness']}:TP={profile['true_peak']}:LRA=20:"
            f"measured_I={measured['integrated_lufs']}:measured_TP={measured['true_peak_dbtp']}:"
            f"measured_LRA={max(measured['lra'], 0.1)}:measured_thresh={measured['thresh']}:offset={measured['offset']}:"
            f"linear=true:print_format=summary,aresample={profile['sample_rate']}")


def target(source, out, profile):
    """Where the processed file goes: <out>/<source stem>.<profile format>."""
    return Path(out) / f"{Path(source).stem}.{profile['format']}"


def refusal(source, output):
    """Why process must not run, or None. Checked before anything is written."""
    if not Path(source).is_file():
        return f"no such file: {source}"
    if output.resolve() == Path(source).resolve():
        return f"output would overwrite the input: {output}"
    if output.exists():
        return f"output exists, not overwritten: {output}"
    return None


def process(source, name, profile, out, length=None):
    """Process one file. Returns (issues, report); issues come from refusals, FFmpeg errors or the output's checks.
    `length` (s) is the loop length for a loop profile; None loops the whole source."""
    output = target(source, out, profile)
    reason = refusal(source, output)
    if reason:
        return [reason], {"input": str(source), "output": str(output)}
    output.parent.mkdir(parents=True, exist_ok=True)
    first = shape(profile)
    with tempfile.TemporaryDirectory() as scratch:
        shaped = Path(scratch) / "shaped.wav"
        measure.run(["ffmpeg", "-nostdin", "-hide_banner", "-i", str(source), "-af", first, "-c:a", "pcm_f32le",
                     str(shaped)])
        cut, tags = None, []
        if "loop" in profile:
            rate, chans = profile["sample_rate"], profile["channels"]
            graph, count, reason = loop.cut(shaped, profile["loop"], length, rate, chans)
            if reason:
                return [reason], {"input": str(source), "output": str(output)}
            looped = Path(scratch) / "loop.wav"
            measure.run(["ffmpeg", "-nostdin", "-hide_banner", "-i", str(shaped), "-filter_complex", graph, "-map",
                         "[o]", "-c:a", "pcm_f32le", str(looped)])
            cut = {"length": length, "samples": count, "seam": profile["loop"]["seam"], "filter": graph}
            shaped = looped
            if profile["loop"]["metadata"]:  # Vorbis comments that RPG Maker and some engine plugins read
                tags = ["-metadata", "LOOPSTART=0", "-metadata", f"LOOPLENGTH={count}"]
        measured = measure.loudness(shaped, profile["silence_threshold_db"])
        if measured["integrated_lufs"] == float("-inf"):
            return [f"loudness: {source} is silent after trimming"], {"input": str(source), "output": str(output)}
        second = second_pass(profile, measured)
        log = measure.run(["ffmpeg", "-nostdin", "-hide_banner", "-n", "-i", str(shaped), "-af", second,
                           *profile["encode"], *tags, "-ar", str(profile["sample_rate"]), "-ac",
                           str(profile["channels"]), str(output)])
    issues, facts = measure.check(output, profile, length)
    entry = {"source": Path(source).as_posix(), "source_sha256": sha256(source), "sha256": sha256(output),
             "profile": name, "settings": profile, "ffmpeg": measure.ffmpeg_version(), "filter": f"{first},{second}",
             "normalization": (re.findall(r"Normalization Type:\s*(\w+)", log) or ["unknown"])[-1].lower(),
             "pass1": {k: measured[k] for k in ("integrated_lufs", "true_peak_dbtp", "lra")},
             "measured": {k: facts.get(k) for k in ("integrated_lufs", "true_peak_dbtp", "lra", "duration",
                                                    "leading_silence", "trailing_silence", *loop.KEYS)
                          if k in facts}}
    if cut:
        entry["loop"] = cut
    manifest = record(output, entry)
    return issues, {"input": str(source), "output": str(output), "manifest": str(manifest), **entry}


def record(output, entry):
    """Add or replace the output's entry in manifest.json beside it. Returns the manifest path."""
    path = output.parent / MANIFEST
    data = json.loads(path.read_text()) if path.exists() else {"schema": 1, "files": {}}
    data["files"][output.name] = entry
    path.write_text(json.dumps(data, indent=2) + "\n")
    return path
