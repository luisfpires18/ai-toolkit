"""Read facts from audio files with ffprobe and ffmpeg, and check them against a profile. Stdlib only.

Every ffmpeg call writes to a file or to `-f null -`; nothing here opens an audio device or plays sound.
"""
import json
import re
import shutil
import subprocess
from pathlib import Path

from audio import loop

PROFILES = Path(__file__).resolve().parent / "profiles.json"
AUDIO = {".wav", ".ogg", ".mp3", ".flac", ".opus", ".m4a", ".aif", ".aiff"}
MIN_MEASURE = 3.0  # seconds; shorter clips are measured looped, since integrated loudness needs 400 ms gating blocks


def profiles():
    """The category profiles from profiles.json, by name."""
    return json.loads(PROFILES.read_text())


def missing_tools():
    """Names of the FFmpeg programs not on PATH."""
    return [tool for tool in ("ffmpeg", "ffprobe") if not shutil.which(tool)]


def run(command):
    """Run an FFmpeg program with no stdin; return stderr. Raises RuntimeError with its last line on failure."""
    result = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8",
                            errors="replace")
    if result.returncode:
        lines = (result.stderr or result.stdout).strip().splitlines()
        raise RuntimeError(f"{command[0]} failed: {lines[-1] if lines else result.returncode}")
    return result.stdout + result.stderr


def ffmpeg_version():
    """The first line of `ffmpeg -version`."""
    return run(["ffmpeg", "-version"]).splitlines()[0]


def probe(path):
    """Container format, codec, sample rate, channels and duration of the first audio stream."""
    text = run(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries",
                "format=format_name,duration:stream=codec_name,sample_rate,channels", "-of", "json", str(path)])
    data = json.loads(text[text.index("{"):])
    if not data.get("streams"):
        raise RuntimeError(f"no audio stream in {path}")
    stream, form = data["streams"][0], data["format"]
    return {"format": form["format_name"], "codec": stream["codec_name"], "sample_rate": int(stream["sample_rate"]),
            "channels": int(stream["channels"]), "duration": round(float(form["duration"]), 3)}


def loudness(path, threshold_db=-60, facts=None):
    """Integrated loudness, true peak and loudness range (loudnorm), plus leading and trailing silence (silencedetect).
    Also returns loudnorm's measured_* values for a second, linear loudnorm pass."""
    facts = facts or probe(path)
    duration = facts["duration"]
    loop = ""
    if duration < MIN_MEASURE:
        loop = f"aloop=loop=-1:size={max(1, round(duration * facts['sample_rate']))},atrim=duration={MIN_MEASURE},"
    graph = (f"[0:a]asplit[a][b];[a]silencedetect=n={threshold_db}dB:d=0.01,anullsink;"
             f"[b]{loop}loudnorm=print_format=json[o]")
    text = run(["ffmpeg", "-nostdin", "-hide_banner", "-nostats", "-i", str(path), "-filter_complex", graph,
                "-map", "[o]", "-f", "null", "-"])
    ebu = json.loads(text[text.rindex("{"):text.rindex("}") + 1])
    starts = [float(x) for x in re.findall(r"silence_start: (\S+)", text)]
    ends = [float(x) for x in re.findall(r"silence_end: (\S+)", text)]
    leading = (ends[0] if ends else duration) if starts and starts[0] <= 0.001 else 0.0
    trailing = 0.0
    if starts and (len(ends) < len(starts) or ends[-1] >= duration - 0.005):
        trailing = duration - starts[-1]
    return {"integrated_lufs": float(ebu["input_i"]), "true_peak_dbtp": float(ebu["input_tp"]),
            "lra": float(ebu["input_lra"]), "thresh": float(ebu["input_thresh"]),
            "offset": float(ebu["target_offset"]), "leading_silence": round(max(leading, 0.0), 3),
            "trailing_silence": round(max(trailing, 0.0), 3)}


def check(path, profile, length=None):
    """Issues of one file against a profile, each starting with the check's name, and the measured facts.
    A profile with a `loop` block also gets the seam checks, and the loop length check when `length` (s) is given."""
    try:
        facts = probe(path)
        facts.update(loudness(path, profile["silence_threshold_db"], facts))
    except (RuntimeError, ValueError, KeyError) as error:
        return [f"{path}: readable: {error}"], {}
    issues = []
    if profile["format"] not in facts["format"].split(","):
        issues.append(f"format: {facts['format']}, expected {profile['format']}")
    if facts["codec"] != profile["codec"]:
        issues.append(f"codec: {facts['codec']}, expected {profile['codec']}")
    if facts["sample_rate"] != profile["sample_rate"]:
        issues.append(f"sample_rate: {facts['sample_rate']} Hz, expected {profile['sample_rate']}")
    if facts["channels"] != profile["channels"]:
        issues.append(f"channels: {facts['channels']}, expected {profile['channels']}")
    if not profile["min_duration"] <= facts["duration"] <= profile["max_duration"]:
        issues.append(f"duration: {facts['duration']} s, expected {profile['min_duration']} to "
                      f"{profile['max_duration']} s")
    if not abs(facts["integrated_lufs"] - profile["loudness"]) <= profile["tolerance"]:
        issues.append(f"loudness: {facts['integrated_lufs']} LUFS, expected {profile['loudness']} "
                      f"+/- {profile['tolerance']}")
    if not facts["true_peak_dbtp"] <= profile["true_peak"]:
        issues.append(f"true_peak: {facts['true_peak_dbtp']} dBTP, limit {profile['true_peak']}")
    for side in ("leading", "trailing"):
        if facts[f"{side}_silence"] > profile[f"max_{side}_silence"]:
            issues.append(f"{side}_silence: {facts[f'{side}_silence']} s, limit {profile[f'max_{side}_silence']} s")
    if "loop" in profile:
        try:
            issues += loop.check(path, profile["loop"], facts, length)
        except (RuntimeError, ValueError) as error:
            issues.append(f"seam: {error}")
    return [f"{path}: {issue}" for issue in issues], facts


def audio_files(target):
    """The audio file itself, or every audio file under a folder, sorted."""
    target = Path(target)
    if target.is_dir():
        return sorted(p for p in target.rglob("*") if p.suffix.lower() in AUDIO)
    return [target]
