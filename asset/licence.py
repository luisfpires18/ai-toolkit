"""cli.py hook for the shared commercial licence check (common/licences.py). System Python, stdlib only.

Adds `licence <provider>`; checks `source --record` (a model fetched by hand: an import) before its assets.md row is
written; and makes `provenance` fail on a provenance.json whose stored licence_check route is not allowed for a
commercial project. `source` without --record and `produce` check inside source.py and produce.py.
"""
import functools
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # the folder that holds common/
from common import licences  # noqa: E402

NAME = "provenance.json"


def source(original, finish, args):
    """source --record: the route of --provider, else of the --record source name, before any row is written."""
    if args.record:
        provider = args.provider or re.sub(r"\W", "", args.record.lower())  # "Poly Haven" -> polyhaven
        found, refused = licences.check(provider)
        if refused:
            return finish("source", [refused], {"source": args.record, "licence_check": found}, args.report)
    return original(args)


def provenance(original, finish, args):
    """provenance: stored licence_check routes first (records without one are not re-checked), then the rest."""
    records = []
    for folder in map(Path, args.folders):
        for path in sorted(folder.rglob(NAME)) if folder.is_dir() else []:
            try:
                records.append((path, json.loads(path.read_text(encoding="utf-8"))))
            except (OSError, ValueError):
                continue  # an unreadable record is not a licence question
    issues = licences.record_issues(records)
    return finish("provenance", issues, {"folders": args.folders}, args.report) if issues else original(args)


def add_parser(sub, finish):
    """The `licence` command, and the source and provenance wrappers (the hook runs after both are made)."""
    licences.add_parser(sub, finish)
    for name, wrapper in ("source", source), ("provenance", provenance):
        command = sub.choices[name]
        command.set_defaults(run=functools.partial(wrapper, command.get_default("run"), finish))
