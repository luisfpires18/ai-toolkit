"""Regenerate the sprite-sheet fixtures and expected.json with the real Blender `sprite-check`. Run once, from the repo root:

    bash scripts/blender.sh image/tests/fixtures/make_fixtures.py

Sheets come from the same animated cube as asset/tests/test_sprite.py (2 angles x 3 frames of 32 px); flat.png and
gap.png are the broken sheets that test builds. expected.json holds, per case, the issues `asset/cli.py sprite-check`
reported; image/tests/test_parity.py asserts `image/cli.py sheet-check` reports the same without Blender.
"""
import json
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "asset"), str(ROOT / "asset" / "tests")]
import numpy as np  # noqa: E402

from asset import cli, sprite  # noqa: E402
from test_sprite import animated_glb  # noqa: E402

CASES = [  # sheet, --frame, --grid
    ("box_bob.png", "32x32", "3x2"), ("box_slide.png", "32x32", "3x2"), ("box_bob.png", "30x30", None),
    ("box_bob.png", "32x32", "4x2"), ("box_bob.png", "16x16", None), ("box_slide.png", "48x32", None),
    ("flat.png", "32x32", None), ("gap.png", "32x32", None), ("gap.png", "32", "1x1"),
]

scratch = Path(tempfile.mkdtemp())
made = sprite.sheets(animated_glb(scratch / "box.glb"), HERE, angles=2, anims=["bob", "slide"], count=3, size=32,
                     samples=4)
opaque = sprite._pixels(made["bob"])
opaque[..., 3] = 1.0
sprite._save(opaque, HERE / "flat.png")
gap = np.zeros((32, 64, 4), dtype=np.float32)
gap[8:24, 8:24] = 1.0
sprite._save(gap, HERE / "gap.png")

expected = []
for sheet, frame, grid in CASES:
    report = scratch / "report.json"
    cli.main(["sprite-check", str(HERE / sheet), "--frame", frame, "--report", str(report)] + (["--grid", grid] if grid else []))
    expected.append({"sheet": sheet, "frame": frame, "grid": grid, "issues": json.loads(report.read_text())["issues"]})
(HERE / "expected.json").write_text(json.dumps(expected, indent=1) + "\n")
print(f"wrote {len(made) + 2} sheets and {len(expected)} cases to {HERE}")
