"""Bake the normal-map fixture that `validate.normal_map_issues` judges orientation against.

An arbitrary normal map cannot show whether its green channel is inverted: both conventions look plausible and
both average near (0.5, 0.5, 1). This bakes a shape whose answer is known, a dome on a flat plate, so the sign of
its green gradient is the convention. Blender bakes OpenGL (+Y up), which is what Unity wants.

    bash scripts/blender.sh toolkit/blender/tests/fixtures/make_normal_fixture.py

Rerun it when the bake settings or the convention change, and say why in the commit message. The committed file
is `dome_normal_opengl.png`; `test_bake.py` checks a fresh bake still matches it.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))

from toolkit.blender import bake, geometry as geo, materials as mat, reset_scene, uv  # noqa: E402

HERE = Path(__file__).resolve().parent
SIZE = 128


def build():
    """A flat plate with a dome on it: low poly is the bare plate, high poly carries the dome."""
    reset_scene()
    steel = mat.metal("Steel")
    low = geo.box("fixture_low", (0.2, 0.2, 0.02), location=(0, 0, 0.01))
    low.data.materials.append(steel)
    uv.unwrap(low, padding=4, size=SIZE)

    plate = geo.box("fixture_plate", (0.2, 0.2, 0.02), location=(0, 0, 0.01))
    dome = geo.lathe("fixture_dome", [(0.0, 0.0), (0.06, 0.0), (0.055, 0.015), (0.04, 0.028), (0.0, 0.035)], 24)
    dome.location = (0, 0, 0.02)
    geo.smooth_by_angle(dome, 40)
    for part in (plate, dome):
        part.data.materials.append(steel)
    high = geo.export_copy([plate, dome], "fixture_high")
    return low, high


def main():
    low, high = build()
    # The cage has to clear the dome, which stands 35 mm off the plate; the defaults are sized for fine detail.
    path = bake.bake_map(low, "normal", HERE, name="dome", high=high, size=SIZE, samples=8,
                         cage_extrusion=0.05, max_ray_distance=0.12)
    final = path.with_name("dome_normal_opengl.png")
    path.replace(final)
    print(f"wrote {final}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
