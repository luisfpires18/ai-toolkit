"""Lyria music: the route table (audio/lyria.json) and the gated adapter `generate` calls for a READY plan.

Routes: lyria/gemini-api (AI Studio key), lyria/vertex-ai (Google Cloud project) and lyria/gemini-app (consumer
app). The app route is handoff only: `plan` WAITs with the steps and the owner imports the file; it is never
automated. An API route generates only when every gate holds, checked before any network call: the route is in
lyria.json with execution "api", the model is one of its verified ids, the route is `allowed` and owner_approved in
common/licences.json (always: every WOO game is commercial), and the plan is READY (plan.py checked API billing in
billing.json and the approved budget). Today no Lyria route is allowed, so Lyria generation stays disabled.
"""
import base64
import json
import os
import tempfile
import urllib.request
from pathlib import Path

from common import usage

PATH = Path(__file__).with_name("lyria.json")
REVISION = "2026-05-20"  # the Interactions API revision the Gemini API docs use
EXTENSIONS = {"audio/mpeg": ".mp3", "audio/mp3": ".mp3", "audio/wav": ".wav"}


def routes():
    """{route: entry} of the verified Lyria routes."""
    return json.loads(PATH.read_text(encoding="utf-8"))["routes"]


def handoff(provider, route):
    """The WAIT reason for an app-only route (the owner makes the file by hand), or None."""
    entry = routes().get(route) if provider == "lyria" else None
    if not entry or entry["execution"] != "handoff":
        return None
    return (f"handoff: {route} is never automated; make the track in the Gemini app, download it, then run "
            f"`audio/cli.py import <file> --source lyria --route {route} --category music`")


def gate(route, model, licence, env):
    """The reason this Lyria call must not run, or None. Called before any network call."""
    entry = routes().get(route)
    if not entry:
        return f"lyria: route {route} is not a verified route in audio/{PATH.name}: nothing generated"
    if entry["execution"] != "api":
        return f"lyria: route {route} is {entry['execution']} only, never automated: nothing generated"
    if model not in entry["models"]:
        return (f"lyria: model {model} is not a verified {route} model id (one of {', '.join(entry['models'])}): "
                f"nothing generated")
    if licence.get("commercial") != "allowed" or not licence.get("owner_approved"):
        return (f"lyria: execution disabled: {route} is commercial {licence.get('commercial')} and not owner_approved "
                f"in common/licences.json; the owner decides: nothing generated")
    missing = [name for name in entry["credentials"] if not env.get(name)]
    return f"lyria: {', '.join(missing)} not set: nothing generated" if missing else None


def request(route, model, prompt, env):
    """(url, headers, body) of one call; Lyria 3 ids use Interactions, lyria-002 uses predict."""
    headers = {"Content-Type": "application/json", "User-Agent": "ai-toolkits-audio"}
    if route == "lyria/gemini-api":
        headers.update({"Api-Revision": REVISION, "x-goog-api-key": env["GEMINI_API_KEY"]})
        return routes()[route]["endpoint"], headers, {"model": model, "input": prompt}
    base = routes()[route]["endpoint"].format(project=env["GOOGLE_CLOUD_PROJECT"])
    headers["Authorization"] = f"Bearer {env['GOOGLE_CLOUD_ACCESS_TOKEN']}"
    if model == "lyria-002":
        return (f"{base}/publishers/google/models/lyria-002:predict", headers,
                {"instances": [{"prompt": prompt}], "parameters": {"sample_count": 1}})
    content = [{"type": "text", "text": prompt}]
    return f"{base}/interactions", headers, {"model": model, "input": [{"type": "user_input", "content": content}]}


def audio(reply):
    """(audio bytes, mime type, lyrics text) from an Interactions or predict reply; ValueError when it has no audio."""
    blocks = [b for step in reply.get("steps") or [] if step.get("type") == "model_output"
              for b in step.get("content") or []]
    sound = [b for b in blocks if b.get("type") == "audio" and b.get("data")]
    if sound:
        lyrics = "\n".join(b["text"] for b in blocks if b.get("type") == "text" and b.get("text"))
        return base64.b64decode(sound[-1]["data"]), sound[-1].get("mime_type", "audio/mpeg"), lyrics or None
    found = [p for p in reply.get("predictions") or [] if p.get("audioContent")]
    if found:
        return base64.b64decode(found[0]["audioContent"]), found[0].get("mimeType", "audio/wav"), None
    raise ValueError(f"no audio in the reply (status {reply.get('status')})")


def call(url, headers, body):
    """POST body, return the parsed JSON reply; urllib raises HTTPError on 4xx/5xx."""
    with urllib.request.urlopen(urllib.request.Request(url, json.dumps(body).encode(), headers), timeout=600) as reply:
        return json.loads(reply.read())


def generate(job, ready, dest, registry, env=None):
    """(issues, report): one Lyria call for a READY plan, its ledger line and the imported file."""
    from audio import provenance  # here, not at the top: provenance imports plan, which imports this module
    env = os.environ if env is None else env
    route, model = ready["route"], job.get("model")
    report = {"provider": "lyria", "operation": ready["operation"], "route": route, "model": model}
    stop = gate(route, model, ready["licence"], env) or (None if job.get("prompt") else "lyria: the job has no prompt")
    if stop:
        return [stop], report
    url, headers, body = request(route, model, job["prompt"], env)
    targets = [Path(dest) / f"{job['name']}{ext}" for ext in sorted(set(EXTENSIONS.values()))]
    if any(t.exists() for t in targets):
        return [f"refused: {job['name']} already exists in {dest}; nothing generated"], report
    total, issue = ready["estimate"]["total"], (ready.get("budget") or {}).get("ref")
    entry = usage.log_call("lyria", ready["estimate"]["count"], total, issue=issue, env=env,
                           operation=ready["operation"], category=job["category"])  # before the call: a crash keeps it
    report["ledger_id"] = entry
    try:
        data, mime, lyrics = audio(call(url, headers, body))
    except (OSError, ValueError, KeyError) as error:  # HTTPError and URLError are OSError
        return [f"lyria: {type(error).__name__}: {error}; no file kept, ledger line left unsettled"], report
    # shortcut: actual = the list price per song; Google's bill is the truth, reconcile against it if they differ
    usage.settle(entry, total, env=env)
    target = Path(dest) / f"{job['name']}{EXTENSIONS.get(mime, '.mp3')}"
    verdict = ready["licence"]
    details = {"tool": "audio/cli.py generate", "model": model, "prompt": job["prompt"], "category": job["category"],
               "issue": issue, "operation": ready["operation"], "route": route, "lyrics": lyrics,
               "usd_estimated": total, "usd_actual": total, "ledger_id": entry}
    licence = f"Lyria {route} (commercial: {verdict['commercial']}, {verdict['source']})"
    with tempfile.TemporaryDirectory() as scratch:
        made = Path(scratch) / target.name  # the import copies it; nothing half-written reaches dest
        made.write_bytes(data)
        issues, imported = provenance.import_audio(made, "lyria", licence, dest, registry, details, env, route)
    return issues, {**report, **(imported or {}), "file": str(target)}
