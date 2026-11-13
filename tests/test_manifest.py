import json
import tempfile
import unittest
from pathlib import Path

import bpy

from toolkit.blender import bake, geometry as geo, manifest, materials as mat, reset_scene, uv, validate

SIZE = 64


class Manifest(unittest.TestCase):
    def setUp(self):
        reset_scene()
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.out = Path(self.tmp.name)
        bake.setup(samples=4)
        self.plate = geo.box("plate", (0.2, 0.2, 0.02), location=(0, 0, 0.01))
        self.plate.data.materials.append(mat.metal("Steel"))
        uv.unwrap(self.plate, padding=2, size=SIZE)
        self.maps = bake.bake_maps(self.plate, ("base_color", "normal"), out_dir=self.out, name="asset", size=SIZE,
                                   samples=4)
        (self.out / "asset.fbx").write_bytes(b"not really an fbx, but a file the manifest can point at")

    def record(self, asset_id="asset"):
        return manifest.build(
            asset_id=asset_id,
            mesh={"file": "asset.fbx", "triangles": 12, "kind": "prop"},
            materials=[{"name": "Steel", "slots": [0], "maps": {k: p.name for k, p in self.maps.items()}}],
            textures=[manifest.texture_entry(path, kind) for kind, path in sorted(self.maps.items())],
            provenance={"generator": "tests/test_manifest.py"})

    def test_a_written_manifest_matches_what_is_on_disk(self):
        path = manifest.write(self.out / "asset.json", self.record())
        self.assertEqual(validate.manifest_issues(path), [])
        written = manifest.read(path)
        self.assertEqual(written["schema"], manifest.SCHEMA)
        self.assertTrue(written["passed"])
        self.assertEqual({t["map"] for t in written["textures"]}, {"base_color", "normal"})

    def test_texture_entries_describe_how_to_import_the_file(self):
        entries = {t["map"]: t for t in self.record()["textures"]}
        self.assertEqual(entries["base_color"]["color_space"], "sRGB")
        self.assertTrue(entries["base_color"]["unity"]["sRGBTexture"])
        self.assertEqual(entries["normal"]["unity"], {"textureType": "NormalMap", "sRGBTexture": False})
        self.assertEqual(entries["normal"]["size"], [SIZE, SIZE])
        self.assertEqual(entries["normal"]["bit_depth"], 8)
        self.assertEqual(entries["normal"]["sha256"], manifest.digest(self.maps["normal"]))

    def test_a_changed_texture_is_caught(self):
        path = manifest.write(self.out / "asset.json", self.record())
        self.assertEqual(validate.manifest_issues(path), [])
        self.maps["normal"].write_bytes(self.maps["base_color"].read_bytes())  # same name, different file
        self.assertIn("has changed since the manifest was written", " ".join(validate.manifest_issues(path)))

    def test_a_missing_file_is_caught(self):
        path = manifest.write(self.out / "asset.json", self.record())
        self.maps["normal"].unlink()
        self.assertIn("not on disk", " ".join(validate.manifest_issues(path)))

    def test_a_map_a_material_uses_must_be_listed(self):
        data = self.record()
        data["materials"][0]["maps"]["roughness"] = "asset_roughness.png"
        path = manifest.write(self.out / "asset.json", data)
        self.assertIn("which the textures list omits", " ".join(validate.manifest_issues(path)))

    def test_an_unknown_schema_is_refused(self):
        path = manifest.write(self.out / "asset.json", {**self.record(), "schema": 99})
        self.assertIn("schema 99", " ".join(validate.manifest_issues(path)))

    def test_the_index_keeps_the_assets_this_run_did_not_build(self):
        manifest.write(self.out / "asset.json", self.record())
        manifest.index(self.out, manifest.index_entry(self.record()))
        manifest.index(self.out, {"other": {"mesh": "other.fbx", "triangles": 50, "kind": "prop",
                                            "manifest": "other.json"}})
        assets = json.loads((self.out / manifest.INDEX).read_text())["assets"]
        self.assertEqual(sorted(assets), ["asset", "other"])
        self.assertEqual(assets["asset"]["triangles"], 12)

    def test_the_index_is_checked_against_the_asset_files_it_names(self):
        manifest.write(self.out / "asset.json", self.record())
        index = manifest.index(self.out, manifest.index_entry(self.record()))
        self.assertEqual(validate.manifest_issues(index), [])

        manifest.index(self.out, {"ghost": {"mesh": "ghost.fbx", "triangles": 1, "kind": "prop",
                                            "manifest": "ghost.json"}})
        self.assertIn("in the index but not on disk", " ".join(validate.manifest_issues(index)))

    def test_the_index_catches_a_triangle_count_that_drifted(self):
        manifest.write(self.out / "asset.json", self.record())
        entry = manifest.index_entry(self.record())
        entry["asset"]["triangles"] = 999
        index = manifest.index(self.out, entry)
        self.assertIn("the index says 999 triangles", " ".join(validate.manifest_issues(index)))


class Urp(unittest.TestCase):
    def data(self, *maps):
        return {"textures": [{"file": f"asset_{kind}.png", "map": kind,
                              "color_space": "sRGB" if kind in ("base_color", "emission") else "linear",
                              "unity": manifest.UNITY_IMPORT[kind]} for kind in maps]}

    def test_the_supported_set_is_clean(self):
        self.assertEqual(validate.urp_issues(self.data("base_color", "normal", "emission")), [])
        self.assertEqual(validate.urp_issues(self.data("base_color", "normal", "metallic_smoothness")), [])

    def test_maps_with_no_slot_are_named_but_are_not_faults(self):
        data = self.data("base_color", "normal", "metallic", "roughness", "metallic_smoothness", "ao")
        self.assertEqual(validate.urp_issues(data), [])
        unconsumed = " ".join(validate.urp_unconsumed(data))
        self.assertIn("metallic", unconsumed)
        self.assertIn("roughness", unconsumed)
        self.assertNotIn("asset_normal", unconsumed)

    def test_a_roughness_map_with_nothing_to_pack_it_into_is_reported(self):
        self.assertIn("no URP slot", " ".join(validate.urp_issues(self.data("base_color", "roughness"))))

    def test_a_data_map_written_as_srgb_is_caught(self):
        data = self.data("normal")
        data["textures"][0]["color_space"] = "sRGB"
        self.assertIn("URP needs sRGBTexture False", " ".join(validate.urp_issues(data)))

    def test_wrong_import_settings_are_caught(self):
        data = self.data("normal")
        data["textures"][0]["unity"] = {"textureType": "Default", "sRGBTexture": False}
        self.assertIn("are not the ones a normal map needs", " ".join(validate.urp_issues(data)))
