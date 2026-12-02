"""Import audio the owner or an agent made elsewhere (ElevenLabs, Lyria, a recording) with a provenance record.

Nothing here calls a generation API: the file already exists, this only copies it and records where it came from.
"""
import json
import shutil
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # the folder that holds asset/ and common/
sys.path.append(str(Path(__file__).resolve().parents[1] / "asset"))  # source.py is stdlib only; asset/ imports bpy
import source as registry_rows  # noqa: E402  (record() writes the assets.md row)
from audio import measure, plan, process  # noqa: E402
from common import licences, usage  # noqa: E402

SUFFIX = ".provenance.json"


def record_path(path):
    """The provenance file of an audio file: tone.wav -> tone.wav.provenance.json."""
    path = Path(path)
    return path.with_name(path.name + SUFFIX)


def import_audio(file, source, licence, dest, registry, details, env=None, route=None):
    """Copy file into dest, write its provenance record and its assets.md row. Returns (issues, result). In a
    commercial project (.ai/PROJECT.md from dest upward) a route not allowed in common/licences.json copies nothing."""
    file, dest = Path(file), Path(dest)
    if licence.strip().lower() in registry_rows.BLANK or source.strip().lower() in registry_rows.BLANK:
        return ["refused: --source and --licence must name a real source and licence (not empty or unknown)"], {}
    found, refused = licences.check(source, dest, route)
    if refused:
        return [refused], {"input": str(file), "licence_check": found}
    if not file.is_file():
        return [f"no such file: {file}"], {}
    target = dest / file.name
    if target.exists() and process.sha256(target) != process.sha256(file):
        return [f"refused: {target} exists with different content"], {}
    dest.mkdir(parents=True, exist_ok=True)
    shutil.copy2(file, target)  # copy, never move: the original stays where it is
    entry = {"source": source, "licence": licence, "date": time.strftime("%Y-%m-%d"), "file": file.name,
             "sha256": process.sha256(target), "licence_check": licences.kept(found),
             **{k: v for k, v in details.items() if v is not None}}
    record_path(target).write_text(json.dumps(entry, indent=2) + "\n", encoding="utf-8")
    registry_rows.record(registry, target.stem, source, licence)
    spent = details.get("credits") or details.get("characters")  # the website bills 1 credit per character
    if source.lower() == "elevenlabs" and spent:
        # one ledger line for the credits the owner spent; the call itself was made outside the toolkit
        category = details.get("category")
        ledger_id = usage.log_call("elevenlabs", spent, spent, repo=Path.cwd().name, issue=details.get("issue"),
                                   env=env, operation=plan.OPERATIONS["elevenlabs"].get(category), category=category)
        usage.settle(ledger_id, actual=spent, env=env)
    return [], {"file": str(target), "provenance": str(record_path(target)), "registry": str(registry), **entry}


def check(folder):
    """Issues for every audio file under folder that has no readable provenance record with a licence, and for
    records whose stored licence_check route is not allowed for a commercial project (older records: not re-checked)."""
    issues, records = [], []
    for path in measure.audio_files(folder):
        try:
            records.append((record_path(path), json.loads(record_path(path).read_text(encoding="utf-8"))))
            licence = records[-1][1].get("licence", "")
        except (OSError, ValueError):
            issues.append(f"no provenance record: {path}")
            continue
        if str(licence).strip().lower() in registry_rows.BLANK:
            issues.append(f"provenance lacks a licence: {path}")
    return issues + licences.record_issues(records, folder)
