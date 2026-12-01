"""Provider correction recipes on synthetic reproductions of the benchmark defects (no provider output)."""
import json
import tempfile
import unittest
from pathlib import Path

import bmesh

from asset import geometry as geo, recipe, repair, reset_scene, validate
from test_repair import _body, _two_cells


def _open_prop():
    """A crate with its top face missing: the open shell Meshy returns."""
    crate = geo.box("crate", (1, 1, 1), (0, 0, 0.5))
    bm = bmesh.new()
    bm.from_mesh(crate.data)
    bm.faces.ensure_lookup_table()
    top = max(bm.faces, key=lambda f: f.calc_center_median().z)
    bmesh.ops.delete(bm, geom=[top], context="FACES_ONLY")
    bm.to_mesh(crate.data)
    bm.free()
    return crate


class Recipe(unittest.TestCase):
    def setUp(self):
        reset_scene()

    def test_recipe_tripo_rejects_fused_character_and_names_rule(self):
        body = _body(True)
        report = recipe.run(body, "tripo", "character")
        self.assertTrue(report["rejected"])
        self.assertIn("fused-surface-on-rigged-class", report["reasons"][0])
        self.assertEqual([s["repair"] for s in report["steps"]], ["split_overshared_edges", "fix_shell_winding"])

    def test_recipe_tripo_keeps_unfused_character_and_unrigged_class(self):
        self.assertFalse(recipe.run(_body(False), "tripo", "character")["rejected"])
        reset_scene()
        self.assertFalse(recipe.run(_body(True), "tripo", "prop")["rejected"])  # no rig, fused check does not apply

    def test_recipe_meshy_closes_open_shell_prop(self):
        crate = _open_prop()
        self.assertIn("open edges", " ".join(validate.mesh_issues(crate)))
        report = recipe.run(crate, "meshy", "prop")
        self.assertFalse(report["rejected"], report["reasons"])
        fill = next(s for s in report["steps"] if s["repair"] == "fill_open_edges")
        self.assertEqual((fill["open_edges_before"], fill["open_edges_after"]), (4, 0))
        self.assertEqual(validate.mesh_issues(crate), [])

    def test_recipe_both_providers_run_shared_step_functions(self):
        meshy = recipe.run(_open_prop(), "meshy", "building")
        tripo = recipe.run(geo.box("b", (1, 1, 1), (0, 0, 0.5)), "tripo", "building")
        shared = {s["repair"] for s in meshy["steps"]} & {s["repair"] for s in tripo["steps"]}
        self.assertEqual(shared, {"split_overshared_edges", "fix_shell_winding"})
        self.assertTrue(all(hasattr(repair, s["repair"]) for s in meshy["steps"] + tripo["steps"]))
        self.assertIn("remove_ground_plate", [s["repair"] for s in tripo["steps"]])  # building only

    def test_recipe_ground_plate_only_for_building_and_environment(self):
        steps = [s["repair"] for s in recipe.run(geo.box("p", (1, 1, 1), (0, 0, 0.5)), "tripo", "prop")["steps"]]
        self.assertNotIn("remove_ground_plate", steps)

    def test_recipe_refused_step_rejects(self):
        hall = geo.batch([_two_cells("cells"), geo.box("plate", (3.0, 3.0, 0.1), (1.0, 0.5, 0.05))], "hall")
        report = recipe.run(hall, "tripo", "building", self._override({"steps": [
            {"run": "remove_ground_plate", "params": {"max_deleted": 0.0}}]}))
        self.assertTrue(report["rejected"] and "refused" in report["reasons"][0])

    def test_recipe_override_replaces_keys_and_rejects_unknown(self):
        report = recipe.run(_body(True), "tripo", "character", self._override({"reject": []}))
        self.assertFalse(report["rejected"])
        with self.assertRaises(ValueError):
            recipe.load("tripo", self._override({"code": "x"}))
        with self.assertRaises(ValueError):
            recipe.load("nobody")

    def test_recipe_cli_correct_fails_on_reject_and_writes_corrected_model(self):
        from asset import cli, export
        folder = Path(tempfile.mkdtemp())
        export.gltf(folder / "fused.glb", [_body(True)])
        report = folder / "r.json"
        args = ["correct", str(folder / "fused.glb"), "--provider", "tripo", "--class", "character", "--report", str(report)]
        self.assertEqual(cli.main(args + ["--out", str(folder / "out")]), 1)
        self.assertFalse((folder / "out").exists())
        self.assertIn("fused-surface-on-rigged-class", json.loads(report.read_text())["issues"][0])
        self.assertEqual(cli.main(args[:-2] + ["--class", "prop", "--out", str(folder / "out"), "--report", str(report)]), 0)
        self.assertTrue((folder / "out" / "fused.glb").is_file())

    def _override(self, data):
        path = Path(tempfile.mkdtemp()) / "o.json"
        path.write_text(json.dumps(data))
        return path


if __name__ == "__main__":
    unittest.main()
