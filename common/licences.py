"""Commercial-use verdicts per provider route (common/licences.json) and the project's declaration. Stdlib only.

licences.json: {"routes": {"<provider>[/<route>[/<tier>]]": {"commercial": "allowed|refused|unknown",
                "source": "https://<official page>", "verified": "YYYY-MM-DD", "note": "...",
                "owner_approved"?: "YYYY-MM-DD"}}}
commercial, source and verified record what the provider's official page says on that date. owner_approved is the
owner's decision: only the owner adds it, and only a route that is `allowed` and owner_approved may be used.

The nearest .ai/PROJECT.md from the start folder upward (the search stops at the repository root, the folder with
.git) may hold these lines:
  commercial: true|false                               (missing: true; the owner's games are commercial)
  licence_routes: elevenlabs/api/creator, meshy/pro    (the owner's account route per provider)

A run inside a project that is not `commercial: false` is production use: there a route that is not `allowed` and
owner_approved in licences.json, or no route at all, is refused before any provider call, copy or write. Runs
outside a project (no .ai/PROJECT.md: tests, examples) and `commercial: false` projects are not blocked. The toolkit
never guesses `allowed` and never writes owner_approved.
"""
import json
import re
from pathlib import Path

PATH = Path(__file__).with_name("licences.json")
STATES = ("allowed", "refused", "unknown")
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
COMMERCIAL = re.compile(r"^\W*commercial\W*?:\W*(\w+)", re.M | re.I)
ROUTES = re.compile(r"^\W*licence_routes\W*?:(.*)$", re.M | re.I)
KEPT = ("route", "commercial", "source", "verified", "owner_approved")  # the verdict fields a provenance record keeps


def load(path=None):
    """{route: entry} from licences.json; ValueError when an entry lacks a state, an https source or a date."""
    path = Path(path or PATH)
    try:
        routes = json.loads(path.read_text(encoding="utf-8"))["routes"]
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise ValueError(f"cannot read {path.name}: {error}") from None
    for key, entry in routes.items():
        if not (isinstance(entry, dict) and entry.get("commercial") in STATES
                and str(entry.get("source", "")).startswith("https://")
                and DATE.fullmatch(str(entry.get("verified", "")))
                and DATE.fullmatch(str(entry.get("owner_approved", "2000-01-01")))):
            raise ValueError(f"{path.name}: {key} needs commercial {'|'.join(STATES)}, an https source, a "
                             f"verified YYYY-MM-DD date and owner_approved, when present, as YYYY-MM-DD")
    return routes


def project(start="."):
    """{"path", "commercial", "declared", "routes"} of the nearest .ai/PROJECT.md; None outside a project."""
    here = Path(start).resolve()
    for folder in (here, *here.parents):
        path = folder / ".ai" / "PROJECT.md"
        if path.is_file():
            text = path.read_text(encoding="utf-8")
            flag, listed = COMMERCIAL.search(text), ROUTES.search(text)
            routes = [r.strip(" `*") for r in listed.group(1).split(",")] if listed else []
            return {"path": str(path), "declared": bool(flag),
                    "commercial": not flag or flag.group(1).lower() not in ("false", "no"),
                    "routes": [r for r in routes if r]}
        if (folder / ".git").exists():
            break
    return None


def _mine(provider, keys):
    return [k for k in keys if k == provider or k.startswith(provider + "/")]


def verdict(provider, start=".", route=None):
    """The verdict for a provider: the given route, else the project's licence_routes entry for it, else the
    provider's only licences.json entry. {"provider", "route", "commercial", "source", "verified", "note",
    "owner_approved", "project", "production"}; commercial is "unknown" when the route is missing or not in
    licences.json."""
    table, info = load(), project(start)
    provider = provider.strip().lower()
    key = route or next(iter(_mine(provider, (info or {}).get("routes", []))), None)
    if not key:
        own = _mine(provider, table)
        key = own[0] if len(own) == 1 else None
    entry = table.get(key, {}) if key and _mine(provider, [key]) else {}  # another provider's route never counts
    return {"provider": provider, "route": key, "commercial": entry.get("commercial", "unknown"),
            "source": entry.get("source"), "verified": entry.get("verified"), "note": entry.get("note"),
            "owner_approved": entry.get("owner_approved"),
            "project": info and info["path"], "production": bool(info and info["commercial"])}


def refusal(found):
    """The FAIL reason for a verdict in production use, or None when it may go ahead."""
    if not found["production"] or (found["commercial"] == "allowed" and found["owner_approved"]):
        return None
    where = f"commercial project {found['project']}"
    if not found["route"]:
        options = ", ".join(_mine(found["provider"], load())) or f"none in {PATH.name}"
        return (f"licence: no licence route for {found['provider']}: add `licence_routes: <route>` to "
                f"{found['project']} (one of: {options})")
    if found["source"] is None:
        return (f"licence: route {found['route']} is not a common/{PATH.name} route of {found['provider']}: unknown, "
                f"refused for {where}")
    if found["commercial"] == "allowed":
        return (f"licence: route {found['route']} is allowed by its terms ({found['source']}, verified "
                f"{found['verified']}) but not owner_approved in common/{PATH.name}: refused for {where}")
    return (f"licence: route {found['route']} is {found['commercial']} for commercial use (source {found['source']}, "
            f"verified {found['verified']}): refused for {where}")


def check(provider, start=".", route=None):
    """(verdict, refusal reason or None); the one call plan, adapters, import and provenance make first."""
    found = verdict(provider, start, route)
    return found, refusal(found)


def kept(found):
    """The verdict fields written to a provenance record as "licence_check"."""
    return {k: found[k] for k in KEPT}


def record_issues(records, start="."):
    """Issues for provenance records [(path, dict)] whose stored licence_check route is not allowed today. Records
    without licence_check (written before AIT-031) are not checked again, so they still validate unchanged."""
    issues = []
    for path, data in records:
        stored = data.get("licence_check") if isinstance(data, dict) else None
        if isinstance(stored, dict) and stored.get("route"):
            reason = refusal(verdict(str(data.get("provider") or stored["route"].split("/")[0]), start,
                                     stored["route"]))
            if reason:
                issues.append(f"{reason}: {Path(path).as_posix()}")
    return issues


def command(args, finish):
    """cli.py `licence`: PASS when the route may be used in the project, else FAIL: licence: ..."""
    try:
        found, reason = check(args.provider, args.project, args.route)
    except ValueError as error:
        return finish("licence", [str(error)], {"provider": args.provider}, args.report)
    return finish("licence", [reason] if reason else [], found, args.report)


def add_parser(sub, finish):
    """The `licence` command every toolkit CLI adds."""
    cmd = sub.add_parser("licence", help="may this provider route be used for this project (common/licences.json)")
    cmd.add_argument("provider", help="elevenlabs, lyria, openai, gemini, meshy, tripo, polyhaven, ...")
    cmd.add_argument("--route", help="the exact licences.json route (default: the project's licence_routes entry)")
    cmd.add_argument("--project", default=".", help="folder the .ai/PROJECT.md search starts from (default .)")
    cmd.add_argument("--report", help="where to write the full report")
    cmd.set_defaults(run=lambda args: command(args, finish))
    return cmd
