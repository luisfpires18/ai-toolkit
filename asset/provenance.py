"""assets/<name>/provenance.json for a model from a paid provider. System Python, stdlib only, no bpy.

Fields: provider, model_version, task_id, prompt, estimated_cost, actual_cost (null when unknown), unit, licence,
date, toolkit (asset.__version__ plus the git commit when git answers), file and sha256 (the model; from woo-arsenal's
R10 idea of a content hash so a swapped file is noticed). Meshy and Tripo run through source() or through the MCPs;
`source --record --provider` writes the same file for the MCP case.
"""
import hashlib
import json
import re
import subprocess
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
MODEL_SUFFIXES = (".glb", ".gltf", ".fbx", ".obj")
NAME = "provenance.json"


def toolkit_ref():
    """'0.8.1+abc1234'; just the version when this is not a git checkout."""
    version = re.search(r'__version__ = "([^"]+)"', (HERE / "__init__.py").read_text(encoding="utf-8"))
    ref = version.group(1) if version else "unknown"
    try:
        commit = subprocess.run(["git", "-C", str(HERE), "rev-parse", "--short", "HEAD"],
                                capture_output=True, text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        commit = ""
    return f"{ref}+{commit}" if commit else ref


def ledger_cost(entries, provider, task_id):
    """(estimated, actual) of the ledger line with this provider and task id; (None, None) when there is none."""
    for entry in reversed(entries):
        if task_id and entry["provider"] == provider and entry["task_id"] == task_id:
            return entry["estimated"], entry["actual"]
    return None, None


def write(folder, provider, model_version, task_id, prompt, licence, estimated=None, actual=None, unit=None,
          reference=None, settings=None, operation=None, licence_check=None):
    """Write folder/provenance.json (folder is made); returns its path. reference: a reference.json dict or None;
    settings (the request arguments), operation and licence_check (common/licences.kept) are kept only when given."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    model = next((p for p in sorted(folder.iterdir()) if p.suffix.lower() in MODEL_SUFFIXES), None)
    data = {"provider": provider, "model_version": model_version, "task_id": task_id, "prompt": prompt,
            "estimated_cost": estimated, "actual_cost": actual, "unit": unit, "licence": licence,
            "date": time.strftime("%Y-%m-%d", time.gmtime()), "toolkit": toolkit_ref(),
            "file": model.name if model else None,
            "sha256": hashlib.sha256(model.read_bytes()).hexdigest() if model else None}
    if reference:  # the key is absent without one: provenance.json of M1 assets keeps its fields
        data["reference"] = reference
    for key, value in ("operation", operation), ("settings", settings), ("licence_check", licence_check):
        if value:
            data[key] = value
    path = folder / NAME
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return path
