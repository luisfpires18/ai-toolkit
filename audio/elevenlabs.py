"""ElevenLabs adapter for cli.py `generate`: sound effects (sfx), ambience and text to speech (voice). Stdlib only.

Called only by generate.py after plan.plan() returned a READY plan: provider resolved, commercial licence checked,
price inside the allowance and an approved task or milestone budget. Order: check the job and the target before any
call, read the subscription balance (free), write the ledger estimate line, make the one paid call, keep the audio
only when the whole reply arrived, settle the actual credits from the balance drop, then import the file with its
provenance record (provenance.import_audio). A 4xx/5xx or a cut reply leaves no file and the ledger line unsettled
(actual null). Never buys credits; the key comes from ELEVENLABS_API_KEY only.
"""
import json
import os
import tempfile
import urllib.parse
import urllib.request
from pathlib import Path

from audio import measure, process, provenance
from common import economics, usage

API = "https://api.elevenlabs.io/v1"
KEY = "ELEVENLABS_API_KEY"
balance = provenance.registry_rows.elevenlabs_balance  # credits left (GET /user/subscription, free)
FORMAT = "mp3_44100_128"  # output_format every plan can use; the file is MP3
SECONDS = (0.5, 30)  # duration_seconds the sound-generation endpoint accepts


def request(job):
    """(url, body) of the job's one call; ValueError when the job cannot be sent as it is."""
    category, text = job["category"], job.get("prompt")
    if not text:
        raise ValueError(f"{category} needs prompt: the {'text to speak' if category == 'voice' else 'sound'}")
    if job.get("loop") and category != "ambience":
        raise ValueError("loop is for ambience only")
    body = {"text": text, "model_id": job["model"]}
    if category == "voice":
        voice = job.get("voice")
        if not isinstance(voice, dict) or not voice.get("id"):
            raise ValueError('voice needs "voice": {"id": <ElevenLabs voice id>, "settings"?: {...}} in the job')
        if voice.get("settings"):
            body["voice_settings"] = voice["settings"]
        return f"{API}/text-to-speech/{urllib.parse.quote(voice['id'], safe='')}?output_format={FORMAT}", body
    seconds = job.get("seconds")
    if category == "ambience" and seconds is None:
        raise ValueError(f"ambience needs seconds ({SECONDS[0]} to {SECONDS[1]}): the price depends on it")
    if seconds is not None:
        if not SECONDS[0] <= seconds <= SECONDS[1]:
            raise ValueError(f"seconds must be {SECONDS[0]} to {SECONDS[1]} for sound effects, not {seconds}")
        body["duration_seconds"] = seconds
    if job.get("loop"):
        body["loop"] = True  # the provider's own seamless-loop option; AIT-036 then cuts and checks the seam
    return f"{API}/sound-generation?output_format={FORMAT}", body


def call(url, body, key):
    """POST body, return the audio bytes; urllib raises HTTPError on 4xx/5xx. A short or empty reply is a ValueError."""
    headers = {"Content-Type": "application/json", "xi-api-key": key, "User-Agent": "ai-toolkits-audio"}
    with urllib.request.urlopen(urllib.request.Request(url, json.dumps(body).encode(), headers), timeout=300) as reply:
        data = reply.read()
        size = reply.headers.get("Content-Length")
    if not data or (size and int(size) != len(data)):
        raise ValueError(f"cut reply: {len(data)} of {size or 'unknown'} bytes")
    return data


def loop_profile():
    """The ambience profile with the music_loop seam settings (AIT-036)."""
    found = measure.profiles()
    return {**found["ambience"], "loop": found["music_loop"]["loop"]}


def generate(job, ready, dest, registry, env=None):
    """(issues, report): one ElevenLabs call for a READY plan, its ledger line and the imported file."""
    env = os.environ if env is None else env
    report = {"provider": "elevenlabs", "operation": ready["operation"], "route": ready["route"]}
    key = env.get(KEY)
    if not key:
        return [f"{KEY} not set: the owner's ElevenLabs key is needed to generate"], report
    try:
        url, body = request(job)
    except ValueError as error:
        return [str(error)], report
    target = Path(dest) / f"{job['name']}.mp3"
    if target.exists():
        return [f"refused: {target} exists; nothing generated"], report
    if job.get("loop") and measure.missing_tools():
        return ["loop needs ffmpeg and ffprobe on PATH: install FFmpeg; nothing generated"], report
    try:
        before = balance(key)
    except (OSError, ValueError, KeyError) as error:
        return [f"elevenlabs balance: {type(error).__name__}: {error}; nothing generated"], report
    economics.snapshot("elevenlabs", before, env)
    total, issue = ready["estimate"]["total"], (ready.get("budget") or {}).get("ref")
    entry = usage.log_call("elevenlabs", total, total, issue=issue, env=env, operation=ready["operation"],
                           balance_before=before, category=job["category"])  # before the call: a crash keeps it
    report["ledger_id"] = entry
    with tempfile.TemporaryDirectory() as scratch:
        made = Path(scratch) / target.name  # the import copies it; nothing half-written reaches dest
        try:
            made.write_bytes(call(url, body, key))
        except (OSError, ValueError) as error:  # HTTPError and URLError are OSError
            return [f"elevenlabs: {type(error).__name__}: {error}; no file kept, ledger line left unsettled"], report
        try:
            after = balance(key)
            actual = before - after
            economics.snapshot("elevenlabs", after, env)
        except (OSError, ValueError, KeyError):
            actual = after = None  # the call succeeded; the estimate stays the spend until reconciled
        usage.settle(entry, actual, env=env, balance_after=after)
        verdict = ready["licence"]
        details = {"tool": "audio/cli.py generate", "model": job["model"], "prompt": job["prompt"],
                   "voice_id": (job.get("voice") or {}).get("id"), "category": job["category"], "issue": issue,
                   "operation": ready["operation"], "seconds": job.get("seconds"), "loop": job.get("loop"),
                   "credits_estimated": total, "credits_actual": actual, "ledger_id": entry}
        licence = f"ElevenLabs {verdict['route']} (commercial: {verdict['commercial']}, {verdict['source']})"
        issues, imported = provenance.import_audio(made, "elevenlabs", licence, dest, registry, details, env,
                                                   verdict["route"])
    report.update({**(imported or {}), "file": str(target)})  # imported "file" is the record's bare name
    if issues or not job.get("loop"):
        return issues, report
    try:
        issues, looped = process.process(target, "ambience", loop_profile(), job["out"])
    except RuntimeError as error:  # FFmpeg failed: the imported file and its record stay
        issues, looped = [f"loop: {error}"], {}
    return issues, {**report, "loop": looped}
