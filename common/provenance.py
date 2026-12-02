"""The shared provenance record: <file>.provenance.json next to each imported file (audio, image). Stdlib only.

Every record has source, licence, date, file and sha256 (of the imported copy), plus licence_check (AIT-031) and
the toolkit's own details. check() is what `audio/cli.py provenance` and `image/cli.py provenance` run.
"""
import json
from pathlib import Path

from common import licences

SUFFIX = ".provenance.json"
BLANK = {"", "-", "?", "unknown", "tbd"}  # same as asset/source.py BLANK: not a real source or licence


def record_path(path):
    """The provenance file of a file: tone.wav -> tone.wav.provenance.json."""
    path = Path(path)
    return path.with_name(path.name + SUFFIX)


def write(target, entry):
    """Write entry as target's record and return the record's path."""
    path = record_path(target)
    path.write_text(json.dumps(entry, indent=2) + "\n", encoding="utf-8")
    return path


def check(files, start="."):
    """Issues naming every file with no readable record or a record without a licence, and records whose stored
    licence_check route is not allowed today for the project found from start (older records: not re-checked)."""
    issues, records = [], []
    for path in files:
        try:
            records.append((record_path(path), json.loads(record_path(path).read_text(encoding="utf-8"))))
            licence = records[-1][1].get("licence", "")
        except (OSError, ValueError, AttributeError):
            issues.append(f"no provenance record: {path}")
            continue
        if str(licence).strip().lower() in BLANK:
            issues.append(f"provenance lacks a licence: {path}")
    return issues + licences.record_issues(records, start)
