"""Shared Blender Python toolkit for the Weapons of Order games. Runs inside Blender (bpy); see README.md."""
import subprocess
from pathlib import Path

import bpy

__version__ = "0.4.0"
TESTED_BLENDER = (5, 2, 3)  # update with README.md after the tests pass on a new version

if bpy.app.version[:2] != TESTED_BLENDER[:2]:
    print(f"toolkit.blender {__version__}: tested on Blender {'.'.join(map(str, TESTED_BLENDER))}, "
          f"running {bpy.app.version_string}")


def reset_scene(force=False):
    """Empty the file with factory settings (no user startup file, preferences or add-ons) and metric units.

    Refuses in an interactive Blender unless force=True, because it discards the open file.
    """
    if not bpy.app.background and not force:
        raise RuntimeError("reset_scene() discards the open file; run in background mode or pass force=True")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    units = bpy.context.scene.unit_settings
    units.system, units.scale_length, units.length_unit = "METRIC", 1.0, "METERS"
    return bpy.context.scene


def toolkit_commit():
    """Commit this copy of the toolkit came from: the REF file written when vendoring, else git, else 'unknown'."""
    here = Path(__file__).parent
    ref = here / "REF"
    if ref.exists():
        return ref.read_text().strip()
    try:
        git = ["git", "-C", str(here)]
        sha = subprocess.run(git + ["rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
        dirty = subprocess.run(git + ["status", "--porcelain", "--", "."], capture_output=True, text=True,
                               check=True).stdout.strip()
        return sha + ("-dirty" if dirty else "")
    except (OSError, subprocess.CalledProcessError):
        return "unknown"
