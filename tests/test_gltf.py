import importlib.util
import json
import struct
import tempfile
import unittest
from pathlib import Path

import bpy

from toolkit.blender import export, geometry as geo, manifest, materials as mat, reset_scene, validate

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def load(name):
    spec = importlib.util.spec_from_file_location(name, EXAMPLES / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


hammer, panel, bracket = load("hammer"), load("panel"), load("bracket")


def rewrite(path, edit_json=None, edit_binary=None):
    """Rewrite a GLB after changing its JSON (a dict) and/or binary chunk (a bytearray)."""
    data, binary = validate._read_glb(path)
    binary = bytearray(binary)
    if edit_json:
        edit_json(data)
    if edit_binary:
        edit_binary(data, binary)
    text = json.dumps(data).encode()
    text += b" " * (-len(text) % 4)
    binary += b"\0" * (-len(binary) % 4)
    body = struct.pack("<I4s", len(text), b"JSON") + text + struct.pack("<I4s", len(binary), b"BIN\0") + binary
    Path(path).write_bytes(struct.pack("<4sII", b"glTF", 2, 12 + len(body)) + body)


def negate_normals(data, binary):
    for prim in data["meshes"][0]["primitives"]:
        acc = data["accessors"][prim["attributes"]["NORMAL"]]
        view = data["bufferViews"][acc["bufferView"]]
        start = view.get("byteOffset", 0) + acc.get("byteOffset", 0)
        for i in range(acc["count"] * 3):
            value = struct.unpack_from("<f", binary, start + 4 * i)[0]
            struct.pack_into("<f", binary, start + 4 * i, -value)


class Gltf(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_proof_assets_round_trip(self):
        for module in (hammer, panel, bracket):
            built = module.build()
            obj = built[0] if isinstance(built, tuple) else built
            with self.subTest(obj.name):
                path = export.gltf(self.dir / f"{obj.name}.glb", [obj])
                self.assertEqual(validate.gltf_issues(path, obj), [])

    def test_each_break_is_reported(self):
        obj = hammer.build()
        path = export.gltf(self.dir / "h.glb", [obj])
        cases = {
            "no mesh node named": lambda d: d["nodes"][0].update(name="other"),
            "has a transform (translation)": lambda d: d["nodes"][0].update(translation=[0, 0.1, 0]),
            "has no NORMAL": lambda d: d["meshes"][0]["primitives"][0]["attributes"].pop("NORMAL"),
            "has no TEXCOORD_0": lambda d: d["meshes"][0]["primitives"][0]["attributes"].pop("TEXCOORD_0"),
            "triangles per material": lambda d: d["materials"][0].update(name="Renamed"),
        }
        original = path.read_bytes()
        for text, edit in cases.items():
            with self.subTest(text):
                path.write_bytes(original)
                rewrite(path, edit_json=edit)
                issues = validate.gltf_issues(path, obj)
                self.assertTrue(any(text in i for i in issues), issues)
        path.write_bytes(original)
        rewrite(path, edit_binary=negate_normals)
        self.assertTrue(any("facing against their winding" in i for i in validate.gltf_issues(path, obj)))
        path.write_bytes(original)

        def fewer(d):
            acc = d["accessors"][d["meshes"][0]["primitives"][0]["indices"]]
            acc["count"] -= 3
        rewrite(path, edit_json=fewer)
        self.assertTrue(any("triangles per material" in i for i in validate.gltf_issues(path, obj)))
        path.write_bytes(original)
        rewrite(path, edit_json=lambda d: d["accessors"][
            d["meshes"][0]["primitives"][0]["attributes"]["POSITION"]].update(count=3))
        self.assertTrue(any("indexes past its 3 vertices" in i for i in validate.gltf_issues(path, obj)))
        path.write_bytes(original)

        def stretch(d, b):
            acc = d["accessors"][d["meshes"][0]["primitives"][0]["attributes"]["POSITION"]]
            start = d["bufferViews"][acc["bufferView"]].get("byteOffset", 0) + acc.get("byteOffset", 0)
            struct.pack_into("<f", b, start, 1.0)
        rewrite(path, edit_binary=stretch)
        self.assertTrue(any(i.startswith("bounds") for i in validate.gltf_issues(path, obj)))
        path.write_bytes(original)
        rewrite(path, edit_json=lambda d: d.pop("accessors"))
        self.assertTrue(validate.gltf_issues(path, obj)[0].startswith("h.glb is malformed"))
        (self.dir / "bad.glb").write_bytes(b"nope")
        self.assertEqual(validate.gltf_issues(self.dir / "bad.glb", obj), ["bad.glb is not a glTF 2.0 binary"])

    def test_bounds_follow_the_axis_change(self):
        reset_scene()
        box = geo.box("box", (0.1, 0.2, 0.3), location=(0.0, -0.1, 0.15))
        geo.apply_transforms(box)
        path = export.gltf(self.dir / "box.glb", [box])
        self.assertEqual(validate.gltf_issues(path, box), [])
        data, binary = validate._read_glb(path)
        acc = data["accessors"][data["meshes"][0]["primitives"][0]["attributes"]["POSITION"]]
        self.assertEqual([round(v, 4) for v in acc["min"] + acc["max"]], [-0.05, 0.0, 0.0, 0.05, 0.3, 0.2])

    def test_selection_is_restored(self):
        reset_scene()
        a, b = geo.box("a", (1, 1, 1)), geo.box("b", (1, 1, 1))
        b.select_set(True)
        bpy.context.view_layer.objects.active = b
        export.gltf(self.dir / "a.glb", [a])
        state = lambda: ([o.name for o in bpy.context.view_layer.objects if o.select_get()],  # noqa: E731
                         bpy.context.view_layer.objects.active)
        self.assertEqual(state(), (["b"], b))
        for exporter in (export.gltf, export.fbx):
            with self.subTest(exporter.__name__), self.assertRaises(ValueError):
                exporter(self.dir / "none.glb", [])
            self.assertEqual(state(), (["b"], b))
            self.assertFalse((self.dir / "none.glb").exists())


class Presets(unittest.TestCase):
    def setUp(self):
        reset_scene()
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)

    def tearDown(self):
        self.tmp.cleanup()

    def test_for_engine(self):
        box = geo.box("box", (1, 1, 1))
        folder = Path(self.tmp.name)
        self.assertEqual([export.for_engine(e, folder / "box", [box]).suffix for e in ("unity", "unreal", "godot")],
                         [".fbx", ".fbx", ".glb"])
        with self.assertRaises(ValueError):
            export.for_engine("cryengine", folder / "box", [box])

    def test_unreal_rules(self):
        box = geo.box("crate", (1, 1, 1))
        box.data.materials.append(mat.pbr("Wood", (0.5, 0.3, 0.1)))
        self.assertEqual(validate.unreal_issues(box), ["crate has no UV layer"])
        geo.uv_unwrap(box)
        self.assertEqual(validate.unreal_issues(box), [])
        box.data.materials[0].name = "Wood #2"
        self.assertTrue(any("refuses or rewrites" in i for i in validate.unreal_issues(box)))
        box.data.materials[0].name = "Wood"
        geo.box("UCX_crate_00", (0.5, 0.5, 0.5))
        self.assertEqual(validate.unreal_issues(box), [])
        dent = geo.lathe("UCX_crate_01", [(0.0, 0.0), (0.3, 0.0), (0.1, 0.2), (0.3, 0.4), (0.0, 0.4)], 8)
        self.assertEqual(validate.unreal_issues(box), [f"{dent.name} is not convex"])

    def test_godot_rules(self):
        box = geo.box("rock", (1, 1, 1))
        self.assertEqual(validate.godot_issues(box), [])
        box.name = "rock-col"
        self.assertEqual(validate.godot_issues(box), ["names ending in Godot import hints: ['rock-col (-col)']"])
        self.assertEqual(validate.godot_issues(box, allow=("-col",)), [])
        box.name = "rock-convcolonly"
        self.assertTrue(any("-convcolonly" in i for i in validate.godot_issues(box)))


class EngineManifest(unittest.TestCase):
    def test_engine_entry(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            folder = Path(tmp)
            for name in ("a.fbx", "a.glb"):
                (folder / name).write_bytes(b"")
            entry = manifest.engine_entry({"unity": "a.fbx", "unreal": "a.fbx", "godot": "a.glb"}, ["normal"])
            self.assertEqual(entry["unreal"]["textures"]["normal"]["flip_green_channel"], True)
            self.assertEqual(entry["godot"]["axes"]["front"], "+z")
            path = manifest.write(folder / "a.json", manifest.build("a", {"file": "a.fbx"}, [], engines=entry))
            self.assertEqual(validate.manifest_issues(path), [])
            data = json.loads(path.read_text())
            data["engines"]["unity"]["axes"] = {"x": "x"}
            data["engines"]["godot"]["file"] = "missing.glb"
            data["engines"]["cry"] = {}
            path.write_text(json.dumps(data))
            issues = validate.manifest_issues(path)
            for text in ("axes differ", "missing.glb is not on disk", "unknown engine 'cry'"):
                self.assertTrue(any(text in i for i in issues), (text, issues))
            with self.assertRaises(ValueError):
                manifest.engine_entry({"cry": "a.fbx"})
            self.assertNotIn("engines", manifest.build("x", {"file": "x"}, []))
