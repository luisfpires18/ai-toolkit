"""cli.py `handoff` and `import`: images made in the owner's own authorized tool (ChatGPT/OpenAI, Gemini) come in
through a written request and a tracked import. Stdlib only; nothing here calls an image API or the network.

image_provider is one of PROVIDERS, resolved Issue > Milestone > .ai/PROJECT.md (`image_provider: <name>` in the
nearest PROJECT.md from the job folder up to the repository root). No toolkit default and no fallback.
`import` means the image was made elsewhere; its licence is the job's `route` (a common/licences.json route).

Job JSON (paths relative to the job file):
  {"name", "prompt", "size": "WxH", "target": the file the image is for, "references"?: [image paths],
   "style_notes"?: text, "model"?: e.g. gpt-image-1, "subscription"?: e.g. chatgpt-plus,
   "route"?: common/licences.json route (else the project's licence_routes entry),
   "issue"?: {"image_provider"?: name}, "milestone"?: {"image_provider"?: name}, "out"?: folder (default <name>)}
"""
import hashlib
import json
import re
import shutil
import time
from pathlib import Path

from common import licences

KEY = "image_provider"
PROVIDERS = ("openai", "gemini", "import")
KEYS = {"name", "prompt", "size", "target", "references", "style_notes", "model", "subscription", "route", "issue",
        "milestone", "out"}
REQUEST = "request.json"
SUFFIX = ".provenance.json"
TOOLS = {"openai": "ChatGPT or the OpenAI tool the owner is authorized for",
         "gemini": "Gemini or the Google tool the owner is authorized for",
         "import": "the owner's own tool"}


def project_value(start="."):
    """(name, PROJECT.md path) of the first `image_provider:` line in the nearest .ai/PROJECT.md; (None, None).
    shortcut: same rule as AIT-032's common/providers.py project_value; call that once both are on main."""
    line = re.compile(rf"^\W*{KEY}\W*?:(.*)$", re.M | re.I)
    here = Path(start).resolve()
    for folder in (here, *here.parents):
        path = folder / ".ai" / "PROJECT.md"
        found = line.search(path.read_text(encoding="utf-8")) if path.is_file() else None
        if found and found.group(1).strip(" `*"):
            return found.group(1).strip(" `*"), str(path)
        if (folder / ".git").exists():
            break
    return None, None


def resolve(issue=None, milestone=None, start="."):
    """(provider, where: "issue", "milestone" or the PROJECT.md path). ValueError when unset or not in PROVIDERS."""
    name, where = issue, "issue"
    if not name:
        name, where = milestone, "milestone"
    if not name:
        name, where = project_value(start)
    if not name:
        raise ValueError(f"no {KEY} set: the owner sets one of {', '.join(PROVIDERS)} on the issue, the milestone "
                         f"or as `{KEY}: <name>` in .ai/PROJECT.md")
    if str(name).strip().lower() not in PROVIDERS:
        raise ValueError(f"unknown {KEY} {name!r} from {where}: one of {', '.join(PROVIDERS)}")
    return str(name).strip().lower(), where


def licence_check(provider, start, route=None):
    """licences.check for the provider; for `import`, the provider of the route the file was made under."""
    return licences.check(route.split("/")[0] if provider == "import" and route else provider, start, route)


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def load_job(path):
    """The job as a dict with paths made absolute and size as [w, h]; ValueError on a bad job."""
    path = Path(path).resolve()
    try:
        job = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise ValueError(f"cannot read job {path}: {error}")
    if not isinstance(job, dict) or set(job) - KEYS:
        raise ValueError(f"job {path.name} must be an object using only {sorted(KEYS)}")
    missing = [k for k in ("name", "prompt", "size", "target") if not job.get(k)]
    if missing:
        raise ValueError(f"job {path.name} has no {', '.join(missing)}")
    width, _, height = str(job["size"]).lower().partition("x")
    if not (width.isdigit() and height.isdigit()):
        raise ValueError(f"job size must be WxH, not {job['size']!r}")
    here = path.parent
    refs = [here / r for r in job.get("references") or []]
    absent = [str(r) for r in refs if not r.is_file()]
    if absent:
        raise ValueError(f"no such reference: {absent[0]}")
    for layer in ("issue", "milestone"):
        if not isinstance(job.get(layer) or {}, dict):
            raise ValueError(f"job {layer} must be an object like {{\"{KEY}\": \"openai\"}}")
    return {**job, "dir": here, "size": [int(width), int(height)], "references": refs,
            "target": here / job["target"], "out": here / job.get("out", job["name"])}


def handoff(job_path):
    """(issues, report, request path or None). Writes <out>/request.json for the owner's tool, after the provider
    resolves and its licence is not refused for a commercial project; writes nothing otherwise."""
    try:
        job = load_job(job_path)
        provider, where = resolve((job.get("issue") or {}).get(KEY), (job.get("milestone") or {}).get(KEY),
                                  job["dir"])
    except ValueError as error:
        return [str(error)], {"job": str(job_path)}, None
    found, refused = licence_check(provider, job["dir"], job.get("route"))
    if refused:
        return [refused], {"job": str(job_path), "provider": provider, "licence_check": found}, None
    request = {"name": job["name"], "provider": provider, "provider_from": where, "tool": TOOLS[provider],
               "model": job.get("model"), "subscription": job.get("subscription"), "route": found["route"],
               "prompt": job["prompt"], "size": job["size"], "style_notes": job.get("style_notes", ""),
               "references": [{"file": str(r), "sha256": sha256(r)} for r in job["references"]],
               "target": str(job["target"]), "date": time.strftime("%Y-%m-%d"),
               "licence_check": licences.kept(found),
               "note": "prefer the owner's subscription allowance; separately billed API use needs the owner's yes"}
    path = job["out"] / REQUEST
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(request, indent=2) + "\n", encoding="utf-8")
    return [], {"request": str(path), **request}, path


def load_request(path):
    """The request handoff wrote; ValueError when it is missing or not a handoff request."""
    if not path:
        raise ValueError("no request: import needs --request <request.json> written by `handoff`")
    try:
        request = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise ValueError(f"cannot read request {path}: {error}")
    if not isinstance(request, dict) or request.get("provider") not in PROVIDERS or not request.get("target"):
        raise ValueError(f"{path} is not a handoff request (no provider or target)")
    return request


def import_image(file, request_path, dest=None):
    """Copy the owner's result to the request's target (or into dest) with a <file>.provenance.json record. Returns
    (issues, result). Refuses a missing request and a route the licence check refuses; never overwrites."""
    try:
        request = load_request(request_path)
    except ValueError as error:
        return [str(error)], {}
    file = Path(file)
    target = Path(dest) / file.name if dest else Path(request["target"])
    found, refused = licence_check(request["provider"], target.parent, request.get("route"))
    if refused:
        return [refused], {"licence_check": found}
    if not file.is_file():
        return [f"no such file: {file}"], {}
    if target.exists() and sha256(target) != sha256(file):
        return [f"refused: {target} exists with different content"], {}
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(file, target)  # copy, never move: the original stays where it is
    entry = {"name": request["name"], "provider": request["provider"], "model": request.get("model"),
             "subscription": request.get("subscription"), "route": found["route"], "request": str(request_path),
             "prompt": request.get("prompt"), "file": file.name, "sha256": sha256(target),
             "date": time.strftime("%Y-%m-%d"), "licence_check": licences.kept(found)}
    record = target.with_name(target.name + SUFFIX)
    record.write_text(json.dumps(entry, indent=2) + "\n", encoding="utf-8")
    return [], {"file": str(target), "provenance": str(record), **entry}
