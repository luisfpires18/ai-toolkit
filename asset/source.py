"""Model sourcing and the assets.md registry. System Python, stdlib only, no bpy.

Order (ai-workflow modules/assets.md): Meshy, then Tripo, then a free CC0 model from Poly Haven. Paid steps spend
credits only with yes=True (the owner's yes). A model that is not CC0 is never downloaded: the owner gets a link.
"""
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # the folder that holds common/
from common import usage  # noqa: E402
try:
    from . import provenance as prov
except ImportError:  # cli.py imports this file as a top-level module, outside the asset package
    import provenance as prov

HEADER = ["Name", "Source", "Processing", "Licence", "Issue"]
MESHY = "https://api.meshy.ai/openapi"
TRIPO = "https://api.tripo3d.ai/v2/openapi"
POLYHAVEN = "https://api.polyhaven.com"
ELEVENLABS = "https://api.elevenlabs.io/v1"  # read-only: the subscription figures
POLL = 10  # seconds between task polls; tests set 0
TIMEOUT = 1800
MODELS = {"meshy": "latest (text-to-3d preview, then refine)", "tripo": "default (text_to_model)"}
SIDECARS = (".meta", ".import", ".uid")  # engine files that follow their asset
BLANK = {"", "-", "?", "unknown", "tbd"}
PAID_SOURCES = ("meshy", "tripo")  # a row whose Source starts with these needs provenance.json


def http(url, data=None, key=None, auth="Authorization"):
    """GET, or POST when data is given; returns the decoded JSON."""
    headers = {"Content-Type": "application/json", "User-Agent": "ai-toolkits-asset"}
    if key:
        headers[auth] = f"Bearer {key}" if auth == "Authorization" else key
    body = json.dumps(data).encode() if data is not None else None
    with urllib.request.urlopen(urllib.request.Request(url, body, headers), timeout=60) as reply:
        return json.load(reply)


def fetch(url, path):
    """Download url to path; returns the path."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    request = urllib.request.Request(url, headers={"User-Agent": "ai-toolkits-asset"})
    with urllib.request.urlopen(request, timeout=300) as reply:
        path.write_bytes(reply.read())
    return path


def wait(poll):
    """poll() -> (state, task) with state 'done', 'failed' or anything else; returns the finished task."""
    end = time.time() + TIMEOUT
    while time.time() < end:
        state, task = poll()
        if state == "done":
            return task
        if state == "failed":
            raise RuntimeError(f"task failed: {task}")
        time.sleep(POLL)
    raise TimeoutError(f"task not finished after {TIMEOUT} s")


def meshy_balance(key):
    return http(f"{MESHY}/v1/balance", key=key)["balance"]


def meshy_make(prompt, out, key):
    """Text to 3D preview, then refine (texture); returns (the GLB path, the refine task id)."""
    def task(mode, extra):
        made = http(f"{MESHY}/v2/text-to-3d", {"mode": mode, **extra}, key)["result"]
        def poll():
            got = http(f"{MESHY}/v2/text-to-3d/{made}", key=key)
            state = {"SUCCEEDED": "done", "FAILED": "failed", "CANCELED": "failed"}.get(got["status"], "")
            return state, got
        return made, wait(poll)
    preview, _ = task("preview", {"prompt": prompt, "ai_model": "latest"})
    refine_id, refined = task("refine", {"preview_task_id": preview})
    return fetch(refined["model_urls"]["glb"], out / f"{out.name}.glb"), refine_id


def tripo_balance(key):
    return http(f"{TRIPO}/user/balance", key=key)["data"]["balance"]


def tripo_make(prompt, out, key):
    """Text to model; returns (the GLB path, the task id)."""
    made = http(f"{TRIPO}/task", {"type": "text_to_model", "prompt": prompt}, key)["data"]["task_id"]
    def poll():
        got = http(f"{TRIPO}/task/{made}", key=key)["data"]
        state = {"success": "done", "failed": "failed", "cancelled": "failed", "banned": "failed",
                 "expired": "failed"}.get(got["status"], "")
        return state, got
    output = wait(poll)["output"]
    return fetch(output.get("pbr_model") or output["model"], out / f"{out.name}.glb"), made


def elevenlabs_balance(key):
    """Characters left on the subscription."""
    got = http(f"{ELEVENLABS}/user/subscription", key=key, auth="xi-api-key")
    return got["character_limit"] - got["character_count"]


# label, key variable, usage.PRICES provider (the cost of one model is read from that table), balance, make, licence
PAID = (("MeshyAI", "MESHY_API_KEY", "meshy", meshy_balance, meshy_make, "Meshy terms"),
        ("Tripo AI", "TRIPO_API_KEY", "tripo", tripo_balance, tripo_make, "Tripo terms"))
BALANCES = {"meshy": ("MESHY_API_KEY", meshy_balance), "tripo": ("TRIPO_API_KEY", tripo_balance),
            "elevenlabs": ("ELEVENLABS_API_KEY", elevenlabs_balance)}


def balances(env):
    """{provider: the provider's own account balance, or a short reason there is none}. Read-only requests."""
    found = {}
    for provider, (variable, read) in BALANCES.items():
        if not env.get(variable):
            found[provider] = f"{variable} not set"
            continue
        try:
            found[provider] = read(env[variable])
        except (OSError, ValueError, KeyError) as error:  # an unreachable account must not hide the local figures
            found[provider] = f"unavailable ({type(error).__name__})"
    return found


def words(text):
    """Lower-case words of a name: Tree_Oak, tree-oak and TreeOak all give {'tree', 'oak'}."""
    return set(re.sub(r"([a-z])([A-Z])", r"\1 \2", text).lower().replace("_", " ").replace("-", " ").split())


def polyhaven_find(name):
    """Poly Haven model id whose id, name, tags or categories hold every word of name, or None."""
    wanted = words(name)
    for asset_id, info in sorted(http(f"{POLYHAVEN}/assets?t=models").items()):
        have = words(asset_id) | words(info.get("name", ""))
        for tag in info.get("tags", []) + info.get("categories", []):
            have |= words(tag)
        if wanted <= have:
            return asset_id
    return None


def polyhaven_get(asset_id, out):
    """Download the 1k glTF and the files it includes into out; returns the .gltf path."""
    gltf = http(f"{POLYHAVEN}/files/{asset_id}")["gltf"]["1k"]["gltf"]
    for relative, include in gltf.get("include", {}).items():
        target = (out / relative).resolve()
        if not target.is_relative_to(out.resolve()):  # the listing comes from the network
            raise ValueError(f"include outside the asset folder: {relative}")
        fetch(include["url"], target)
    return fetch(gltf["url"], out / f"{out.name}.gltf")


def ask_links(name):
    query = urllib.parse.quote(" ".join(sorted(words(name))))
    return [f"https://sketchfab.com/search?q={query}&type=models&features=downloadable",
            f"https://poly.pizza/search/{query}"]


def source(name, out, registry, prompt=None, env=None, yes=False, free=False, processing="-", only=None):
    """Walk the order for one model (only="meshy" or "tripo": that paid provider alone, then Poly Haven).
    Returns (issues, report); a row and provenance.json are written only on success."""
    env, target, log = env or {}, Path(out) / name, []
    for label, variable, provider, balance, make, licence in () if free else PAID:
        if only and only != provider:
            continue
        cost = usage.price(provider)["cost"]
        key = env.get(variable)
        if not key:
            log.append(f"{label}: {variable} not set")
            continue
        credits = balance(key)
        if credits < cost:
            log.append(f"{label}: balance {credits} below {cost}")
            continue
        over = usage.refusal(provider, cost)  # a refusal even with yes
        if over:
            return [f"refused: {over}"], {"log": log}
        if not yes:
            return [f"needs the owner's yes to spend about {cost} {label} credits (balance {credits}); "
                    f"rerun with --yes, or --free"], {"log": log}
        entry = usage.log_call(provider, cost, cost)  # before the call: a crash still leaves the estimate
        path, task_id = make(prompt or name, target, key)
        try:
            actual = credits - balance(key)
        except (OSError, ValueError, KeyError):
            actual = None
        usage.settle(entry, actual, task_id)
        record(registry, name, label, licence, processing)
        prov.write(target, provider, MODELS[provider], task_id, prompt or name, licence, cost, actual,
                   usage.price(provider)["unit"])
        return [], {"log": log, "file": str(path), "source": label}
    found = polyhaven_find(name)
    if found:
        path = polyhaven_get(found, target)
        label = f"Free asset (Poly Haven: {found})"
        record(registry, name, label, "CC0", processing)
        return [], {"log": log, "file": str(path), "source": label}
    links = ask_links(name)
    log.append("Poly Haven: no CC0 match")
    return [f"no CC0 match: ask the owner before downloading from {links[0]}"], {"log": log, "links": links}


def cells(line):
    return [c.strip() for c in line.strip().strip("|").split("|")]


def rows(registry):
    """Rows of the registry table as dicts keyed by HEADER; [] when the file is missing."""
    path = Path(registry)
    found = []
    for line in path.read_text(encoding="utf-8").splitlines() if path.exists() else []:
        row = cells(line)
        if not line.lstrip().startswith("|") or row[0] == "Name" or not row[0].strip("-: "):
            continue
        found.append(dict(zip(HEADER, row + [""] * len(HEADER))))
    return found


def record(registry, name, source, licence, processing="-"):
    """Write or update the row for name, keeping its Issue cell."""
    path = Path(registry)
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else ["# Assets", ""]
    if not any(cells(line)[0] == "Name" for line in lines if line.lstrip().startswith("|")):
        lines += ["| " + " | ".join(HEADER) + " |", "|" + "---|" * len(HEADER)]
    new = [name, source, processing, licence, "-"]
    table = [i for i, line in enumerate(lines) if line.lstrip().startswith("|")]
    for i in table:
        old = cells(lines[i])
        if old[0] == name:
            new[4] = old[4] if len(old) > 4 else "-"
            lines[i] = "| " + " | ".join(new) + " |"
            break
    else:
        lines.insert(table[-1] + 1, "| " + " | ".join(new) + " |")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def record_provenance(out, name, provider, task_id=None, prompt=None, model=None, licence="", env=None):
    """provenance.json for a model made through an MCP call; the cost comes from the usage ledger line with this task
    id (null when there is none). Returns the path."""
    estimated, actual = prov.ledger_cost(usage.entries(env), provider, task_id)
    return prov.write(Path(out) / name, provider, model or MODELS[provider], task_id, prompt, licence, estimated,
                      actual, usage.price(provider)["unit"])


def provenance_issues(registry, folders):
    """Every file under folders needs a row (its name before the first dot, or a parent folder's) with a source and
    a licence. Engine sidecars (.meta, .import, .uid) and hidden files are skipped."""
    if not Path(registry).exists():
        return [f"no registry: {registry}"]
    table = {r["Name"].lower(): r for r in rows(registry)}
    issues, unproven = [], set()
    for folder in map(Path, folders):
        if not folder.is_dir():
            issues.append(f"no such folder: {folder}")
            continue
        for path in sorted(p for p in folder.rglob("*") if p.is_file()):
            relative = path.relative_to(folder)
            if path.suffix in SIDECARS or path.name == prov.NAME or any(part.startswith(".") for part in relative.parts):
                continue
            keys = [path.name.split(".")[0], *reversed(relative.parent.parts)]
            row = next((table[k.lower()] for k in keys if k.lower() in table), None)
            if row is None:
                issues.append(f"no assets.md row: {path.as_posix()}")
            elif row["Source"].lower() in BLANK or row["Licence"].lower() in BLANK:
                issues.append(f"row {row['Name']} lacks a source or licence: {path.as_posix()}")
            elif row["Source"].lower().startswith(PAID_SOURCES) and row["Name"] not in unproven and not any(
                    (d / prov.NAME).exists() for d in (path.parent, folder / row["Name"])):
                unproven.add(row["Name"])  # one line per row, not per file
                issues.append(f"{row['Source']} row {row['Name']} has no {prov.NAME}: {path.as_posix()}")
    return issues
