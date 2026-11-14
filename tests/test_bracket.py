"""End-to-end proof for Phase 3: the bracket builds, bakes its groove, validates and records itself.

Three defects behind the bracket's first bakes passed every technical check, so these tests pin what the eye
caught instead: the high poly is the low poly with a groove and nothing else, a copy with no groove bakes flat
with the bracket's own ray settings, and the groove itself reaches the map.
"""
import importlib.util
import tempfile
import unittest
from pathlib import Path

import bpy
from mathutils import Vector
from mathutils.kdtree import KDTree

from toolkit.blender import __version__, bake, manifest, uv, validate

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def load(name):
    spec = importlib.util.spec_from_file_location(name, EXAMPLES / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


bracket = load("bracket")

# The v0.1.0 and v0.2.0 regressions (PLAN-v0.3.md, section 4): Phase 3 must not move either asset by a vertex.
HAMMER = "f415c0b3ce590e9b3ed13db7c58ac310fd8a2406e0b2f9da6dd8e5d085451632"
PANEL = "455f6df05e59f57afd6671a9e6674c7d3fbb181936890a655228cb8fc610f1aa"

# Measured at 256 px on Blender 5.2.3, the size the plan bakes the bracket at in CI: a copy with no groove bakes
# 0 tilted texels with the bracket's rays and 799 through the automatic cage at 3 mm; the groove bakes 212, its
# two walls along its 0.65 m length plus the margin. The limits leave room for another platform's rounding.
FLAT_LIMIT, CAGED_FLOOR, GROOVE_FLOOR = 20, 300, 120


def tilted(path):
    """Texels whose normal leans off straight up by more than about two degrees, margin included."""
    image = bpy.data.images.load(str(path), check_existing=False)
    image.colorspace_settings.name = "Non-Color"
    pixels = list(image.pixels)
    bpy.data.images.remove(image)
    return sum(1 for i in range(0, len(pixels), 4) if abs(pixels[i] - 0.5) > 0.02 or abs(pixels[i + 1] - 0.5) > 0.02)


def prepared(size):
    low, high = bracket.build()
    uv.unwrap(low, padding=bracket.PADDING, size=size)
    uv.set_texel_density(low, size, size=size, padding=bracket.PADDING)  # one texel per millimetre at 1024
    return low, high


def twin(obj):
    copy = obj.copy()
    copy.data = obj.data.copy()
    copy.name = copy.data.name = f"{obj.name}_twin"
    bpy.context.scene.collection.objects.link(copy)
    return copy


class Baselines(unittest.TestCase):
    def test_hammer_and_panel_are_unchanged(self):
        self.assertEqual(validate.fingerprint(load("hammer").build()), HAMMER)
        self.assertEqual(validate.fingerprint(load("panel").build()[0]), PANEL)


class Build(unittest.TestCase):
    def test_build_is_reproducible(self):
        first = [validate.fingerprint(obj) for obj in bracket.build()]
        self.assertEqual([validate.fingerprint(obj) for obj in bracket.build()], first)

    def test_the_low_poly_is_one_carved_solid(self):
        low, _ = bracket.build()
        self.assertEqual(validate.mesh_issues(low), [])
        self.assertEqual(validate.interior_face_issues(low), [])
        self.assertEqual(validate.self_intersection_issues(low), [])
        self.assertEqual(validate.shell_count(low), 1)

    def test_the_high_poly_is_the_low_poly_with_a_groove_and_nothing_else(self):
        """Every vertex of the low poly is still in the high poly, and every vertex the high poly adds is in the groove.

        The first high poly was carved alongside the low poly rather than from it, and the second was engraved
        with a border that folded the plate's face over itself, throwing vertices metres away; both baked as
        noise and both passed every check on the low poly. This is the property the bake depends on. Vertices,
        matched exactly, rather than distances to the surface: BVHTree.find_nearest put this mesh's own triangle
        centres up to 0.18 mm off its own surface, on the bevels' sliver triangles.
        """
        low, high = bracket.build()
        self.assertEqual(validate.mesh_issues(high), [])
        self.assertEqual(validate.interior_face_issues(high), [])
        self.assertEqual(validate.self_intersection_issues(high), [])

        def tree(mesh):
            found = KDTree(len(mesh.vertices))
            for vertex in mesh.vertices:
                found.insert(vertex.co, vertex.index)
            found.balance()
            return found

        theirs, mine = tree(high.data), tree(low.data)
        self.assertEqual([v.index for v in low.data.vertices if theirs.find(v.co)[2] > 1e-7], [])
        added = [Vector(v.co) for v in high.data.vertices if mine.find(v.co)[2] > 1e-7]
        centre = [size / 2 - bracket.GROOVE_INSET - bracket.GROOVE_WIDTH / 2 for size in bracket.PLATE[:2]]
        floor = bracket.PLATE[2] - bracket.GROOVE_DEPTH
        stray = [p for p in added if abs(max(abs(p.x) - centre[0], abs(p.y) - centre[1])) > bracket.GROOVE_WIDTH / 2
                 + 1e-6 or not floor - 1e-6 <= p.z <= bracket.PLATE[2] + 1e-6]
        self.assertEqual(stray, [])
        self.assertTrue(any(abs(p.z - floor) < 1e-6 for p in added), "nothing sits at the groove's floor")


class Bake(unittest.TestCase):
    SIZE = 256

    def test_a_copy_with_no_groove_bakes_flat_with_the_bracket_rays(self):
        """The bake records only what differs. With nothing different, any tilt is the bake's own error.

        The automatic cage at the 3 mm the bracket first used is the counter-example: its rays tilt across the
        plate's long triangles and start inside the ribs where they bridge the slot.
        """
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            low, _ = prepared(self.SIZE)
            copy = twin(low)
            flat = bake.bake_map(low, "normal", tmp, name="flat", high=copy, size=self.SIZE, samples=4,
                                 **bracket.RAYS)
            caged = bake.bake_map(low, "normal", tmp, name="caged", high=copy, size=self.SIZE, samples=4,
                                  cage=True, cage_extrusion=0.003, max_ray_distance=0.01)
            self.assertLessEqual(tilted(flat), FLAT_LIMIT)
            self.assertGreater(tilted(caged), CAGED_FLOOR)

    def test_the_groove_reaches_the_map(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            low, high = prepared(self.SIZE)
            carried = bake.bake_map(low, "normal", tmp, name="groove", high=high, size=self.SIZE, samples=4,
                                    **bracket.RAYS)
            self.assertGreater(tilted(carried), GROOVE_FLOOR)
            self.assertEqual(validate.normal_map_issues(carried, size=self.SIZE, obj=low), [])


class FeatureSize(unittest.TestCase):
    def test_the_groove_fits_the_default_density(self):
        low, _ = prepared(1024)
        self.assertEqual(validate.feature_size_issues(low, 1024, features={"groove": bracket.GROOVE_WIDTH}), [])

    def test_a_small_run_names_the_texture_the_groove_needs(self):
        low, _ = prepared(256)
        issues = validate.feature_size_issues(low, 256, features={"groove": bracket.GROOVE_WIDTH})
        self.assertEqual(len(issues), 1)
        self.assertIn("under the advisory 4", issues[0])
        self.assertIn("a 1024 px texture", issues[0])


class Pipeline(unittest.TestCase):
    def test_the_pipeline_passes_and_records_itself(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            # At 256 texels per metre the 5 mm groove is 1.3 texels, under the default advisory 4; the run states
            # a lower minimum, which test_a_small_run_names_the_texture_the_groove_needs covers.
            self.assertEqual(bracket.main(["--out", tmp, "--size", "256", "--samples", "4", "--density", "256",
                                           "--views", "three_quarter", "--min-texels", "1"]), 0)
            out = Path(tmp)
            record = manifest.read(out / "test_bracket.json")
            self.assertTrue(record["passed"], record["checks"])
            self.assertEqual(validate.manifest_issues(out / "test_bracket.json"), [])
            self.assertEqual(validate.urp_issues(record), [])
            self.assertEqual(record["provenance"]["toolkit"], __version__)

            # The Phase 3 checks ran, on the shipped mesh and on the high poly the bake read.
            for check in ("interior_faces", "shells", "self_intersection", "high", "feature_size"):
                self.assertIn(check, record["checks"])
                self.assertEqual(record["checks"][check], [], check)
            self.assertEqual(record["mesh"]["shells"], 1)
            self.assertEqual(record["mesh"]["solver"], "MANIFOLD")

            for texture in record["textures"]:
                self.assertEqual(manifest.digest(out / texture["file"]), texture["sha256"], texture["file"])

            # The groove's close view exists twice from one camera: with the low poly's own material, where it
            # cannot be, and with the baked one, where it is.
            detail = record["renders"]["detail"]
            self.assertEqual(detail["procedural"], {"groove": ["test_bracket_groove_three_quarter.png"]})
            self.assertEqual(detail["baked"], {"groove": ["test_bracket_baked_groove_three_quarter.png"]})
            for name in ("test_bracket_groove_three_quarter.png", "test_bracket_baked_groove_three_quarter.png"):
                self.assertGreater((out / name).stat().st_size, 0, name)

            bpy.ops.wm.open_mainfile(filepath=str(out / "test_bracket.blend"))
            self.assertIn("test_bracket", bpy.data.objects)
            self.assertIn("test_bracket_high", bpy.data.objects)
