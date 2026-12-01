"""A game's legacy list: assets made before asset 0.9.0, which `validate --legacy` and `provenance --legacy` report as
LEGACY with the game's reason instead of failing them. System Python at the module top, stdlib only.

The list is the game's file (beside its other overrides, e.g. Art/toolkit/legacy.json); the toolkit never writes it
and never rewrites a listed asset. Only listed assets are exempt; every other asset keeps every check.

  {"assets": {"<name or path>": {"source": "<where it came from>", "reason": "<why it is legacy>"}}}

A key without a slash names an asset: an assets.md row Name, a file name before its first dot, a folder name, or a
manifest's asset_id. A key with a slash is a path suffix (e.g. Assets/Models/manifest.json). Keys ignore case.
cli.py loads this file as a hook: add_parser adds --legacy to the validate and provenance commands.
"""
import functools
import json
from pathlib import Path

# what a manifest without the toolkit schema cannot show
SCHEMALESS = ["schema", "listed files on disk", "texture hashes", "materials", "lods", "rig", "engines"]


def load(path):
    """{lower-case key: {"name", "source", "reason"}}; ValueError when the file is not a legacy list."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise ValueError(f"cannot read legacy list {path}: {error}")
    assets = data.get("assets") if isinstance(data, dict) else None
    if not isinstance(assets, dict) or set(data) != {"assets"}:
        raise ValueError(f'legacy list {path} must be {{"assets": {{<name>: {{"source", "reason"}}}}}}')
    for name, entry in assets.items():
        if not (isinstance(entry, dict) and set(entry) == {"source", "reason"}
                and all(isinstance(v, str) and v.strip() for v in entry.values())):
            raise ValueError(f"legacy list {path}: {name!r} needs exactly a non-empty source and reason")
    return {name.lower(): {"name": name, **entry} for name, entry in assets.items()}


def find(entries, names, path=None):
    """The entry for the first of names on the list, else the first path-suffix key matching path; None."""
    for name in names:
        if name and str(name).lower() in entries:
            return entries[str(name).lower()]
    where = "/" + Path(path).resolve().as_posix().lower() if path is not None else ""
    return next((e for k, e in entries.items() if "/" in k and where.endswith("/" + k.strip("/"))), None)


def note(entry, skipped):
    return f"LEGACY: {entry['name']}: {entry['reason']} (source: {entry['source']}; not checked: " \
           f"{', '.join(skipped) or 'nothing'})"


def budget_issues(data, contract=None):
    """(issues, counted) for a manifest without the toolkit schema: each triangle count it holds (mesh.triangles, or
    {name: {"triangles"}} as a game index writes) is a whole number and, with a class contract, within its budget."""
    mesh = data.get("mesh")
    if isinstance(mesh, dict) and "triangles" in mesh:
        found = {data.get("asset_id") or "mesh": mesh["triangles"]}
    else:
        found = {k: v["triangles"] for k, v in data.items() if isinstance(v, dict) and "triangles" in v}
    issues = []
    for name, count in sorted(found.items()):
        if not isinstance(count, int) or isinstance(count, bool) or count < 0:
            issues.append(f"{name}: triangles {count!r} is not a whole number")
        elif contract and count > contract["max_triangles"]:
            issues.append(f"{name} has {count} triangles, over the {contract['class']} budget of "
                          f"{contract['max_triangles']}")
    return issues, len(found)


def validate(original, finish, args):
    """cli.py validate with --legacy: a listed manifest is checked for what it can show; anything else as before."""
    if not args.legacy or (args.override and not args.contract):
        return original(args)
    path = Path(args.manifest)
    try:
        listed = load(args.legacy)
    except ValueError as error:
        return finish("validate", [str(error)], {"manifest": str(path)}, args.report)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return original(args)  # today's message for a missing or broken file
    from asset import manifest, validate as checks  # imports bpy: validate runs under scripts/blender.sh
    if not isinstance(data, dict) or data.get("schema") not in (None, manifest.SCHEMA):
        return original(args)  # a schema this toolkit does not know is no legacy format: today's error
    entry = find(listed, [data.get("asset_id"), path.parent.name, path.stem], path)
    if entry is None:
        return original(args)
    try:
        contract = checks.load_contract(args.contract, args.override) if args.contract else None
    except ValueError as error:
        return finish("validate", [str(error)], {"manifest": str(path)}, args.report)
    if data.get("schema") == manifest.SCHEMA:  # the toolkit's own format, maybe from before the engines block
        skipped = [] if "engines" in data or "assets" in data else ["engines"]
        issues = (checks.contract_issues(path, args.contract, args.override, engine=not skipped) if contract
                  else checks.manifest_issues(path))
    else:  # a game's own format: only its triangle counts can be checked
        issues, counted = budget_issues(data, contract)
        skipped = SCHEMALESS + ([] if counted else ["triangle counts"]) + ([] if contract else ["class contract"])
    print(note(entry, skipped))
    legacy = {"name": entry["name"], "source": entry["source"], "reason": entry["reason"], "not_checked": skipped}
    return finish("validate", issues, {"manifest": str(path), "legacy": legacy}, args.report)


def provenance(original, finish, args):
    """cli.py provenance with --legacy: a listed paid row without provenance.json is LEGACY, not FAIL."""
    if not args.legacy:
        return original(args)
    try:
        listed = load(args.legacy)
    except ValueError as error:
        return finish("provenance", [str(error)], {"folders": args.folders}, args.report)
    import source  # cli.py puts asset/ on the path: source.py is stdlib only
    notes = []
    issues = source.provenance_issues(args.registry, args.folders, listed, notes)
    if notes:
        print("\n".join(notes))
    return finish("provenance", issues, {"folders": args.folders, "legacy": notes}, args.report)


def add_parser(sub, finish):
    """Adds --legacy to cli.py validate and provenance (the hook runs after both are made)."""
    for name, wrapper in ("validate", validate), ("provenance", provenance):
        command = sub.choices[name]
        command.add_argument("--legacy", help="a game's legacy.json: listed assets made before asset 0.9.0 are "
                             "reported as LEGACY with their reason")
        command.set_defaults(run=functools.partial(wrapper, command.get_default("run"), finish))
