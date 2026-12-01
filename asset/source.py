"""Model sourcing and the assets.md registry. System Python, stdlib only, no bpy.

The owner selects the provider (meshy, tripo or polyhaven: providers.resolve); there is no default and no fallback.
Paid steps spend credits only with yes=True (the owner's yes). A model that is not CC0 is never downloaded: the owner
gets a link.
"""
import fnmatch
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # the folder that holds common/
from common import economics, licences, usage  # noqa: E402
try:
    from . import legacy as legacy_module
    from . import provenance as prov
    from . import reference as ref_module
    from . import providers
    from .providers import base, meshy, tripo
except ImportError:  # cli.py imports this file as a top-level module, outside the asset package
    import legacy as legacy_module
    import provenance as prov
    import reference as ref_module
    import providers
    from providers import base, meshy, tripo

HEADER = ["Name", "Source", "Processing", "Licence", "Issue"]
ELEVENLABS = "https://api.elevenlabs.io/v1"  # read-only: the subscription figures
SIDECARS = (".meta", ".import", ".uid")  # engine files that follow their asset
BLANK = {"", "-", "?", "unknown", "tbd"}
PAID_SOURCES = ("meshy", "tripo")  # a row whose Source starts with these needs provenance.json
GLOB = re.compile(r"`glob:([^`]+)`")  # a Name cell that says it covers files: `glob:Assets/Audio/sfx/*`


def elevenlabs_balance(key):
    """Characters left on the subscription."""
    got = base.http(f"{ELEVENLABS}/user/subscription", key=key, auth="xi-api-key")
    return got["character_limit"] - got["character_count"]


BALANCES = {"meshy": ("MESHY_API_KEY", meshy.meshy_balance), "tripo": ("TRIPO_API_KEY", tripo.tripo_balance),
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


def source(name, out, registry, prompt=None, env=None, yes=False, free=False, processing="-", provider=None,
           start="."):
    """One model through the owner's provider only: provider= (the task flag), else ASSET_PROVIDER in env, else
    .ai/PROJECT.md from start upward. free=True is the deprecated alias of provider="polyhaven". A missing key, short
    balance or provider error is an issue naming that provider. Returns (issues, report); a row and provenance.json
    are written only on success."""
    env, target = env or {}, Path(out) / name
    if free:
        if provider not in (None, "polyhaven"):
            return [f"--free means --provider polyhaven, not {provider}"], {}
        provider = "polyhaven"
    try:
        provider, where = providers.resolve(provider, env, start)
    except ValueError as error:
        return [str(error)], {}
    found, refused = licences.check(provider, start)  # before the adapter: its plan may read the balance online
    if refused:
        return [refused], {"provider": provider, "provider_from": where, "licence_check": found}
    adapter, report = providers.get(provider, env), {"provider": provider, "provider_from": where}
    job = {"provider": provider, "operation": "text-to-3d", "model": None, "settings": {}, "reference": None,
           "prompt": prompt or name, "name": name, "out": target}
    try:
        plan = adapter.plan(job)
        cost, actual = plan["cost"], None
        if cost:
            over = usage.refusal(provider, cost)  # a refusal even with yes
            if over:
                return [f"refused: {over}"], report
            if not yes:
                return [f"needs the owner's yes to spend about {cost} {adapter.label} credits "
                        f"(balance {plan['balance']}); rerun with --yes"], report
            economics.snapshot(provider, plan["balance"])
            entry = usage.log_call(provider, cost, cost, operation=job["operation"].replace("-", "_"),
                                   balance_before=plan["balance"])  # before the call: a crash still leaves the estimate
        result = adapter.submit(job)
        if cost:
            try:
                after = adapter.balance()
                actual = plan["balance"] - after
                economics.snapshot(provider, after)
            except (OSError, ValueError, KeyError):
                actual, after = None, None
            usage.settle(entry, actual, result["task_id"], balance_after=after)
    except base.ProviderError as error:
        return [str(error)], report
    except (OSError, ValueError, KeyError, RuntimeError) as error:
        return [f"{adapter.label}: {type(error).__name__}: {error}"], report
    if not result["file"]:
        return [f"{adapter.label}: no CC0 match: ask the owner before downloading from {result['links'][0]}"], \
            {**report, "links": result["links"]}
    fields = adapter.record(result)
    record(registry, name, fields["source"], fields["licence"], processing)
    if cost:
        prov.write(target, provider, fields["model"], result["task_id"], job["prompt"], fields["licence"], cost,
                   actual, plan["unit"], licence_check=licences.kept(found))
    return [], {**report, "file": str(result["file"]), "source": fields["source"]}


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


def record_provenance(out, name, provider, task_id=None, prompt=None, model=None, licence="", env=None,
                      reference=None):
    """provenance.json for a model made through an MCP call; the cost comes from the usage ledger line with this task
    id (null when there is none). Returns the path."""
    if reference:  # a path to reference.json
        reference = ref_module.load(reference)
    estimated, actual = prov.ledger_cost(usage.entries(env), provider, task_id)
    model = model or providers.ADAPTERS[provider].capabilities["text-to-3d"]
    return prov.write(Path(out) / name, provider, model, task_id, prompt, licence, estimated, actual,
                      usage.price(provider)["unit"], reference, licence_check=licences.kept(licences.verdict(provider)))


def covers(row, where):
    """True when the row's Name holds a `glob:<pattern>` matching where (a path relative to the registry's folder,
    lower case; `*` crosses folders, a pattern ending in / covers everything under that folder)."""
    return any(fnmatch.fnmatchcase(where, p.strip().lower() + ("*" if p.strip().endswith("/") else ""))
               for p in GLOB.findall(row["Name"]))


def provenance_issues(registry, folders, legacy=None, notes=None):
    """Every file under folders needs a row (its name before the first dot, or a parent folder's, else a glob row
    covering it) with a source and a licence. Engine sidecars (.meta, .import, .uid) and hidden files are skipped.
    legacy: legacy.load() of the game's list; a listed paid row without provenance.json adds a LEGACY line to notes
    instead of an issue."""
    if not Path(registry).exists():
        return [f"no registry: {registry}"]
    table = {r["Name"].lower(): r for r in rows(registry)}
    globs, home = [r for r in table.values() if GLOB.search(r["Name"])], Path(registry).resolve().parent
    notes = [] if notes is None else notes
    issues, unproven, excused = [], set(), set()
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
            if row is None and globs:
                where = path.resolve()
                where = (where.relative_to(home) if where.is_relative_to(home) else where).as_posix().lower()
                row = next((r for r in globs if covers(r, where)), None)
            if row is None:
                issues.append(f"no assets.md row: {path.as_posix()}")
            elif row["Source"].lower() in BLANK or row["Licence"].lower() in BLANK:
                issues.append(f"row {row['Name']} lacks a source or licence: {path.as_posix()}")
            elif row["Source"].lower().startswith(PAID_SOURCES) and not any(
                    (d / prov.NAME).exists() for d in (path.parent, folder / row["Name"])):
                entry = legacy_module.find(legacy, [row["Name"], *keys], path) if legacy else None  # per file
                if entry and entry["name"] not in excused:
                    excused.add(entry["name"])  # one line per listed asset
                    notes.append(legacy_module.note(entry, [prov.NAME]) + f": {path.as_posix()}")
                elif not entry and row["Name"] not in unproven:
                    unproven.add(row["Name"])  # one line per row, not per file
                    issues.append(f"{row['Source']} row {row['Name']} has no {prov.NAME}: {path.as_posix()}")
    return issues
