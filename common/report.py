"""One-line verdict plus JSON report, shared by the toolkit CLIs. Stdlib only.

Each CLI prints ONE line, `PASS` or `FAIL: <first issue>`, writes the full report as JSON, and exits 0 PASS, 1 FAIL.
The default report place is <out>/<command>/report.json, where `out` is the calling toolkit's out folder.
"""
import json
from pathlib import Path


def write_report(name, report, path=None, out=None):
    """Write the full report as JSON; the default place is <out>/<name>/report.json. Returns the path."""
    path = Path(path) if path else Path(out) / name / "report.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2))
    return path


def finish(name, issues, report, path=None, out=None):
    """Print the one-line verdict for a list of issues, save the report, and return the exit code."""
    report = {"command": name, "passed": not issues, "issues": issues, **report}
    saved = write_report(name, report, path, out)
    print("PASS" if not issues else f"FAIL: {issues[0]}" + (f" (+{len(issues) - 1} more, see {saved})" if len(issues) > 1 else ""))
    return 0 if not issues else 1
