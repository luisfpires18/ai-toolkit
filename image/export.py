"""cli.py `export`: an imported (and optionally fitted) image in the form LorEvolve's picture proposal reads, for the
owner or a LorEvolve tool to upload. Pillow plus stdlib; nothing here uploads, stores or creates a proposal.

The shape follows LorEvolve's MCP tool `propose_entry_image`
(src/LorEvolve.Api/Features/Mcp/LorEvolveMcpEntryImageTools.cs, read 2026-12-02, after LOREX-144/#611 and
LOREX-155/#635): `entry` (an entry id, a GUID) with an optional `appearance` (GUID) and `note`, or `proposal` and
`change` for an entry a pending proposal creates; the picture as `image_file` (preferred) or `image_base64` (last
resort); PNG, JPEG or WebP; up to 8 MB as a file, about 6 MB as base64. `asset/cli.py reference record` reads the same
file with the entry id and the LorEvolve image id, which LorEvolve gives the picture once it is approved.

export writes into --out: the image, its <image>.provenance.json (the shared common/provenance.py shape, file and
sha256 of the exported copy, `derived_from` when it is a fitted copy of the imported original) and <image>.lorevolve.json.
"""
import hashlib
import json
import shutil
import uuid
from pathlib import Path

from PIL import Image

from common import provenance

FORMATS = {"PNG": "image/png", "JPEG": "image/jpeg", "WEBP": "image/webp"}  # what propose_entry_image accepts
MAX_FILE_BYTES = 8 * 1024 * 1024       # ImagePreparation.MaxUploadBytes, the image_file route
MAX_BASE64_BYTES = 6 * 1024 * 1024     # "about 6 MB as base64": Kestrel's 8 MiB body limit after base64's 4/3
TOOL = "propose_entry_image"
SUFFIX = ".lorevolve.json"


def _guid(name, value):
    """[issue] when value is set and is not a GUID; LorEvolve answers invalid_input for anything else."""
    if value is None:
        return []
    try:
        uuid.UUID(str(value))
        return []
    except ValueError:
        return [f"--{name} must be a LorEvolve id (a GUID, exactly as a LorEvolve read tool gave it), not {value!r}"]


def target_issues(entry=None, appearance=None, proposal=None, change=None):
    """Issues with where the picture goes: an entry, or a proposal and its image change, never both or neither."""
    if entry and (proposal or change):
        return ["give --entry, or --proposal with --change, not both"]
    if not entry and not (proposal and change):
        return ["give --entry <id>, or --proposal <id> with --change <image change id> for an entry a proposal creates"]
    if appearance and not entry:
        return ["--appearance goes with --entry"]
    return _guid("entry", entry) + _guid("appearance", appearance) + _guid("proposal", proposal)


def _sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _record(path):
    """The provenance record of path, or None."""
    try:
        return json.loads(provenance.record_path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def export(file, out, entry=None, appearance=None, note=None, image_id=None, proposal=None, change=None, source=None):
    """(issues, result). Copies file into out with its provenance record and <file>.lorevolve.json. FAILs with nothing
    written on a bad target, a format or size LorEvolve refuses, a missing provenance or licence, or an existing
    different file in out. source: the imported original whose record a fitted file inherits."""
    file, out = Path(file), Path(out)
    result = {"input": str(file)}
    issues = target_issues(entry, appearance, proposal, change)
    if image_id is not None and not str(image_id).strip():
        issues.append("--image-id is blank: leave it out until LorEvolve has given the approved picture its id")
    if issues:
        return issues, result
    if not file.is_file():
        return [f"no such file: {file}"], result
    try:
        with Image.open(file) as image:
            fmt, size = image.format, list(image.size)
    except OSError as error:
        return [f"cannot read {file.name} as an image: {error}"], result
    if fmt not in FORMATS:
        return [f"{file.name} is {fmt}: LorEvolve takes PNG, JPEG or WebP"], result
    size_bytes = file.stat().st_size
    if size_bytes > MAX_FILE_BYTES:
        return [f"{file.name} is {size_bytes} bytes: LorEvolve takes up to {MAX_FILE_BYTES} (8 MB) as a file"], result
    origin = Path(source) if source else file
    if source and not origin.is_file():
        return [f"no such source: {origin}"], result
    issues = provenance.check([origin], origin.parent)
    if issues:
        return issues + ["export needs the record `import` wrote: give --source <imported original> for a fitted "
                         "copy"], result
    dest = out / file.name
    if dest.resolve() == file.resolve():
        return [f"refusing to export {file} onto itself: choose another --out folder"], result
    if dest.exists() and _sha256(dest) != _sha256(file):
        return [f"refused: {dest} exists with different content"], result
    out.mkdir(parents=True, exist_ok=True)
    shutil.copy2(file, dest)
    digest = _sha256(dest)
    record = {**_record(origin), "file": dest.name, "sha256": digest}
    if origin != file:
        record["derived_from"] = {"file": str(origin.resolve()), "sha256": _sha256(origin)}
    record_file = provenance.write(dest, record)
    arguments = {"entry": entry, "appearance": appearance, "proposal": proposal, "change": change, "note": note,
                 "image_file": dest.name}
    meta = {"tool": TOOL, "arguments": {k: v for k, v in arguments.items() if v is not None},
            "file": dest.name, "mime_type": FORMATS[fmt], "bytes": size_bytes, "sha256": digest, "size": size,
            "base64_ok": size_bytes <= MAX_BASE64_BYTES, "entry": entry, "image_id": image_id,
            "provenance": record_file.name, "licence": record["licence"], "source": record["source"],
            "uploaded": False,
            "note": "the toolkit never uploads: the owner or a LorEvolve tool sends `file` as image_file; LorEvolve "
                    "gives the approved picture its image_id"}
    meta_file = dest.with_name(dest.name + SUFFIX)
    meta_file.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    return [], {**result, "output": str(dest), "metadata": str(meta_file), "provenance_record": str(record_file),
                **meta}


def add_parser(sub, finish):
    """The `export` argparse command for cli.py."""
    exp = sub.add_parser("export", help="the image plus LorEvolve proposal metadata and provenance; never uploads")
    exp.add_argument("file", help="the imported or fitted image (PNG, JPEG or WebP)")
    exp.add_argument("--out", required=True, help="folder for the image, its provenance and .lorevolve.json")
    exp.add_argument("--entry", help="LorEvolve entry id (GUID)")
    exp.add_argument("--appearance", help="with --entry: an appearance id; leave out for the profile picture")
    exp.add_argument("--proposal", help="a pending proposal id holding an image change (an entry it creates)")
    exp.add_argument("--change", help="with --proposal: the image change's own id")
    exp.add_argument("--note", help="one short line for the reviewer, such as \"Wolf, front view\"")
    exp.add_argument("--image-id", help="LorEvolve image id, once the approved picture has one")
    exp.add_argument("--source", help="the imported original whose provenance record a fitted copy inherits")
    exp.add_argument("--report", help="where to write the full report")

    def run(args):
        issues, result = export(args.file, args.out, args.entry, args.appearance, args.note, args.image_id,
                                args.proposal, args.change, args.source)
        return finish("export", issues, result, args.report)

    exp.set_defaults(run=run)
