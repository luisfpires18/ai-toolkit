"""The LorEvolve reference image behind a generation job, and the pose gate. System Python, stdlib only, no bpy.

reference.json: path, sha256, entry (LorEvolve entry id), image_id, pose (tpose | stance | none), date (UTC). The agent
reads the image through the LorEvolve MCP and saves the file; the toolkit never fetches it.
"""
import hashlib
import json
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
POSES = ("tpose", "stance", "none")
NAME = "reference.json"


def record(image, entry, image_id, pose, out="."):
    """Write out/reference.json for an image file; returns (path, data). ValueError for a missing file, a blank id or an
    unknown pose."""
    image = Path(image)
    if not image.is_file():
        raise ValueError(f"no such image: {image}")
    if not str(entry or "").strip() or not str(image_id or "").strip():
        raise ValueError("a reference needs the LorEvolve entry id and image id")
    if pose not in POSES:
        raise ValueError(f"pose must be one of {', '.join(POSES)}, not {pose!r}")
    data = {"path": str(image), "sha256": hashlib.sha256(image.read_bytes()).hexdigest(), "entry": entry,
            "image_id": image_id, "pose": pose, "date": time.strftime("%Y-%m-%d", time.gmtime())}
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    path = out / NAME
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return path, data


def load(path):
    """The reference.json at path as a dict; ValueError when it is not a valid reference."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    missing = [k for k in ("path", "sha256", "entry", "image_id", "pose", "date") if not data.get(k)]
    if missing or data["pose"] not in POSES:
        raise ValueError(f"{path}: not a valid reference (bad or missing: {', '.join(missing) or 'pose'})")
    return data


def rig_required(klass):
    """True when asset/contracts/classes/<klass>.json sets rig_required; False for an unknown class."""
    path = HERE / "contracts" / "classes" / f"{klass}.json"
    return bool(path.exists() and json.loads(path.read_text(encoding="utf-8")).get("rig_required"))


def pose_issues(klass, reference, adapter):
    """[issue] when a class that needs a rig has a reference that is not a T-pose and the adapter has no native pose
    mode (adapter.native_pose); [] otherwise, or when there is no class or reference. klass may also be a job dict."""
    if isinstance(klass, dict):
        klass, reference = klass.get("class"), reference or klass.get("reference")
    if not klass or not reference or not rig_required(klass) or reference["pose"] == "tpose" or adapter.native_pose:
        return []
    return [f"{adapter.label}: class {klass} needs a rig: reference {reference['entry']}/{reference['image_id']} has pose "
            f"{reference['pose']}, not tpose, and {adapter.name} has no native pose mode"]


def command(args, finish):
    """cli.py `reference record`: PASS with the written reference, FAIL with the reason."""
    try:
        path, data = record(args.image, args.entry, args.image_id, args.pose, args.out)
    except (OSError, ValueError) as error:
        return finish("reference", [str(error)], {"image": args.image}, args.report)
    return finish("reference", [], {"reference": str(path), **data}, args.report)


def add_parser(sub, finish):
    """The `reference record` argparse command for cli.py."""
    rec = sub.add_parser("reference", help="LorEvolve reference image").add_subparsers(dest="action", required=True)
    rec = rec.add_parser("record", help="hash a reference image and write reference.json")
    rec.add_argument("image")
    rec.add_argument("--entry", required=True, help="LorEvolve entry id")
    rec.add_argument("--image-id", required=True, help="LorEvolve image id")
    rec.add_argument("--pose", required=True, choices=POSES)
    rec.add_argument("--out", default=".", help="folder for reference.json")
    rec.add_argument("--report", help="where to write the full report")
    rec.set_defaults(run=lambda args: command(args, finish))
