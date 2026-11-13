import tempfile
import unittest
from pathlib import Path

import bpy

from toolkit.blender import export, geometry as geo, materials as mat, reset_scene, validate


def strip_normals(path):
    """Copy an FBX with its normal layer renamed, so a reader finds none. The new name is the same length, so every
    record offset in the binary file stays valid."""
    stripped = path.with_name("no_normals.fbx")
    stripped.write_bytes(path.read_bytes().replace(b"LayerElementNormal", b"LayerElementNormaX"))
    return stripped


class Export(unittest.TestCase):
    def setUp(self):
        reset_scene()
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.asset = geo.box("crate", (1.0, 2.0, 3.0), location=(0.0, 0.0, 4.0))
        self.asset.data.materials.append(mat.pbr("Wood", (0.3, 0.2, 0.1)))
        self.asset.data.materials.append(mat.metal("Iron"))
        self.asset.data.polygons[0].material_index = 1
        geo.uv_unwrap(self.asset)
        geo.pivot_to_origin(self.asset)
        export.stamp([self.asset], export.provenance("tests/test_export.py", asset_id="crate"))

    def test_fbx_matches_blender(self):
        path = export.fbx(Path(self.tmp.name) / "crate.fbx", [self.asset])
        self.assertEqual(validate.fbx_issues(path, self.asset), [])

    def test_unbaked_axis_conversion_is_caught(self):
        path = export.fbx(Path(self.tmp.name) / "rotated.fbx", [self.asset], bake_space_transform=False)
        self.assertIn("Lcl Rotation", " ".join(validate.fbx_issues(path, self.asset)))

    def test_z_up_export_is_caught(self):
        path = export.fbx(Path(self.tmp.name) / "zup.fbx", [self.asset], axis_up="Z", axis_forward="Y")
        self.assertIn("GlobalSettings UpAxis", " ".join(validate.fbx_issues(path, self.asset)))

    def test_changed_normals_after_export_are_caught(self):
        """The file keeps the normals it was exported with; changing the mesh's afterwards must be detected."""
        path = export.fbx(Path(self.tmp.name) / "normals.fbx", [self.asset])
        self.assertEqual(validate.fbx_issues(path, self.asset), [])
        geo.smooth_by_angle(self.asset, 180)  # every edge smooth: corner normals now differ from the flat export
        self.assertIn("exported corner normals do not match the mesh's",
                      " ".join(validate.fbx_issues(path, self.asset)))
        self.asset.data.flip_normals()
        issues = " ".join(validate.fbx_issues(path, self.asset))
        self.assertIn("exported corner normals do not match the mesh's", issues)
        self.assertGreater(float(issues.split("worst ", 1)[1].split(" ", 1)[0]), 90.0)  # inverted normals

    def test_missing_normal_layer_is_caught(self):
        path = export.fbx(Path(self.tmp.name) / "stripped.fbx", [self.asset])
        self.assertIn("no Normal layer", " ".join(validate.fbx_issues(strip_normals(path), self.asset)))

    def test_corner_normal_lost_at_a_shared_vertex_is_caught(self):
        """A vertex carries one normal per face it belongs to. If the file holds a duplicate where the mesh has two
        different ones, matching each exported normal to any normal at that vertex would miss it: the normals are
        paired off one to one instead."""
        reset_scene()
        asset = geo.export_copy([geo.box("part", (1.0, 2.0, 3.0))], "triangles")  # as many file corners as mesh ones
        asset.data.materials.append(mat.pbr("Wood", (0.3, 0.2, 0.1)))
        geo.uv_unwrap(asset)
        mesh = asset.data
        source = [tuple(n.vector) for n in mesh.corner_normals]
        shared = [i for i, loop in enumerate(mesh.loops) if loop.vertex_index == mesh.loops[0].vertex_index]
        self.assertGreater(len({tuple(round(c, 3) for c in source[i]) for i in shared}), 1)

        lost = list(source)
        for index in shared:
            lost[index] = source[shared[0]]  # every corner at that vertex now repeats the first one's normal
        mesh.normals_split_custom_set(lost)
        path = export.fbx(Path(self.tmp.name) / "lost_corner.fbx", [asset])
        mesh.normals_split_custom_set(source)  # the mesh is correct again; only the file holds the duplicate

        issues = " ".join(validate.fbx_issues(path, asset))
        self.assertIn("exported corner normals do not match the mesh's", issues)
        self.assertEqual(validate.fbx_issues(export.fbx(Path(self.tmp.name) / "kept.fbx", [asset]), asset), [])

    def test_weighted_normals_survive_export(self):
        """geometry.triangulate (inside export_copy) keeps baked custom normals; without it the exporter's own
        triangulation recomputes them and the Weighted Normal result is lost."""
        reset_scene()
        part = geo.box("part", (1.0, 2.0, 0.5))
        geo.bevel(part, 0.08, 2)
        geo.smooth_by_angle(part, 30)
        geo.weighted_normals(part)
        asset = geo.export_copy([part], "weighted")
        asset.data.materials.append(mat.pbr("Wood", (0.3, 0.2, 0.1)))
        geo.uv_unwrap(asset)
        self.assertIn("custom_normal", asset.data.attributes)
        self.assertTrue(all(len(p.vertices) == 3 for p in asset.data.polygons))
        path = export.fbx(Path(self.tmp.name) / "weighted.fbx", [asset])
        self.assertEqual(validate.fbx_issues(path, asset), [])

        untriangulated = geo.export_copy([part], "untriangulated", triangles=False)
        lost = export.fbx(Path(self.tmp.name) / "lost.fbx", [untriangulated])
        self.assertIn("corner normals", " ".join(validate.fbx_issues(lost, untriangulated)))

    def test_provenance_is_stamped_on_objects_and_scene(self):
        info = export.provenance("tests/test_export.py", asset_id="crate")
        self.assertEqual(info["blender"], bpy.app.version_string)
        self.assertTrue(info["toolkit_commit"])
        self.assertEqual(self.asset["woo_asset_id"], "crate")
        self.assertEqual(bpy.context.scene["woo_generator"], "tests/test_export.py")
