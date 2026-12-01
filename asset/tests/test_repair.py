"""Shared repairs and fused-part detection on synthetic reproductions of the benchmark defects (no provider output)."""
import math
import re
import unittest

import bmesh

from asset import boolean, geometry as geo, repair, reset_scene, validate
from asset.geometry import rect


def _two_cells(name):
    """Great Tree Hall body: two cells welded through a shared wall, so the wall's 4 edges have 3 faces each."""
    verts = [(x, y, z) for x in (0.0, 1.0, 2.0) for y in (0.0, 1.0) for z in (0.05, 1.05)]

    def at(x, y, z):
        return verts.index((x, y, z))

    def cell(x0, x1):
        lo, hi = 0.05, 1.05
        return [
            (at(x0, 0, lo), at(x0, 0, hi), at(x0, 1, hi), at(x0, 1, lo)),
            (at(x1, 0, lo), at(x1, 1, lo), at(x1, 1, hi), at(x1, 0, hi)),
            (at(x0, 0, lo), at(x1, 0, lo), at(x1, 0, hi), at(x0, 0, hi)),
            (at(x0, 1, lo), at(x0, 1, hi), at(x1, 1, hi), at(x1, 1, lo)),
            (at(x0, 0, lo), at(x0, 1, lo), at(x1, 1, lo), at(x1, 0, lo)),
            (at(x0, 0, hi), at(x1, 0, hi), at(x1, 1, hi), at(x0, 1, hi)),
        ]

    faces = cell(0.0, 1.0) + [f for f in cell(1.0, 2.0) if f != cell(1.0, 2.0)[0]]
    return geo.mesh_object(name, verts, faces)


def _flip(obj):
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bmesh.ops.reverse_faces(bm, faces=bm.faces[:])
    bm.to_mesh(obj.data)
    bm.free()
    return obj


def _arc(name, side):
    """A bow limb: a 5 cm square section bowed outward along Z."""
    sections = [(z, [(x + side * (0.15 + 0.1 * math.sin(math.pi * z)), y) for x, y in rect(0.025, 0.025)])
                for z in [k / 8 for k in range(9)]]
    return geo.loft(name, sections)


def _body(bridge):
    """Torso, an arm hanging beside it joined at the shoulder and, for the Bastion defect, a bridge at the wrist."""
    torso = geo.box("torso", (0.4, 0.2, 0.6), (0, 0, 0.3))
    parts = [geo.box("arm", (0.08, 0.08, 0.5), (0.3, 0, 0.3)), geo.box("shoulder", (0.2, 0.1, 0.08), (0.24, 0, 0.55))]
    if bridge:
        parts.append(geo.box("bridge", (0.12, 0.03, 0.03), (0.24, 0, 0.12)))
    return boolean.union(torso, parts, check=False)  # check judges each operand against the torso alone


class Repair(unittest.TestCase):
    def setUp(self):
        reset_scene()

    def test_repair_hall_passes_mesh_issues(self):
        """3+ face edges, a fused ground plate and an inside-out shell, repaired in the Hall's order."""
        chimney = _flip(geo.lathe("chimney", [(0.1, 0.9), (0.1, 1.4)], segments=32))
        chimney.location = (0.5, 0.5, 0.0)
        hall = geo.batch([_two_cells("cells"), geo.box("plate", (3.0, 3.0, 0.1), (1.0, 0.5, 0.05)), chimney], "hall")
        self.assertIn("non-manifold", " ".join(validate.mesh_issues(hall)))

        split = repair.split_overshared_edges(hall)
        self.assertEqual((split["status"], split["interior_faces_deleted"], split["edges_split"]), ("PASS", 1, 0))
        winding = repair.fix_shell_winding(hall)
        self.assertEqual((winding["shells"], winding["shells_fixed"], winding["faces_flipped"]), (3, 1, 34))
        plate = repair.remove_ground_plate(hall)
        self.assertEqual((plate["status"], plate["deleted_faces"]), ("PASS", 8))
        self.assertAlmostEqual(plate["cut_at"], 0.101, places=5)

        self.assertEqual(validate.mesh_issues(hall), [])
        self.assertEqual(validate.shell_count(hall), 2)
        self.assertAlmostEqual(geo.bounds([hall])[0].z, 0.101, places=5)

    def test_repair_splits_edges_between_sheets(self):
        """Two solids meeting along one edge (4 faces on it) come apart into two closed shells."""
        a = geo.box("a", (1, 1, 1), (0.5, 0.5, 0.5))
        b = geo.box("b", (1, 1, 1), (1.5, 0.5, 1.5))
        pair = geo.batch([a, b], "pair")
        bm = bmesh.new()
        bm.from_mesh(pair.data)
        bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=1e-6)
        bm.to_mesh(pair.data)
        bm.free()
        self.assertEqual(validate.shell_count(pair), 1)

        report = repair.split_overshared_edges(pair)
        self.assertEqual((report["interior_faces_deleted"], report["edges_split"]), (0, 1))
        self.assertEqual(validate.shell_count(pair), 2)
        self.assertNotIn("non-manifold", " ".join(validate.mesh_issues(pair)))

    def test_repair_refuses_to_delete_too_much(self):
        """A plate that is most of the mesh: the cut would tear it, so nothing changes and the report fails."""
        obj = geo.batch([geo.box("plate", (3.0, 3.0, 0.1), (0, 0, 0.05)), geo.box("hut", (0.2, 0.2, 0.2), (0, 0, 0.15))],
                        "small")
        before = validate.fingerprint(obj)
        report = repair.remove_ground_plate(obj, height=0.11)
        self.assertEqual((report["status"], report["faces_after"]), ("FAIL", 12))
        self.assertIn("would delete 7 of 12 faces", report["reason"])
        self.assertEqual(validate.fingerprint(obj), before)
        self.assertEqual(repair.remove_ground_plate(obj, height=0.11, max_deleted=0.6)["status"], "PASS")

    def test_repair_fills_open_edges_up_to_max_len(self):
        box = geo.box("waystone", (0.1, 0.1, 0.1))
        bm = bmesh.new()
        bm.from_mesh(box.data)
        bm.faces.ensure_lookup_table()
        bmesh.ops.delete(bm, geom=[bm.faces[0]], context="FACES_ONLY")
        bm.to_mesh(box.data)
        bm.free()

        skipped = repair.fill_open_edges(box, max_len=0.3)
        self.assertEqual((skipped["open_edges_before"], skipped["holes_skipped"], skipped["holes_filled"]), (4, 1, 0))
        filled = repair.fill_open_edges(box, max_len=0.5)
        self.assertEqual((filled["holes_filled"], filled["open_edges_after"], filled["faces_after"]), (1, 0, 7))
        self.assertEqual(validate.mesh_issues(box), [])

    def test_repair_flattens_the_thinnest_axis(self):
        sword = geo.box("sword", (0.1, 0.04, 1.0))
        report = repair.flatten_depth(sword, factor=0.5)
        self.assertEqual((report["axis"], report["depth_before"], report["depth_after"]), ("Y", 0.04, 0.02))
        self.assertAlmostEqual(sword.dimensions.y, 0.02, places=6)
        self.assertAlmostEqual(sword.dimensions.z, 1.0, places=6)

    def test_repair_fused_bow_is_flagged(self):
        """Tripo Bow: two mirrored limbs welded at both tips make one shell with a handle; the thin tip bar is
        the bridge."""
        bow = boolean.union(_arc("bow", 1), [_arc("back", -1), geo.box("tip", (0.34, 0.02, 0.02), (0, 0, 0.02)),
                                            geo.box("top", (0.34, 0.02, 0.02), (0, 0, 0.98))],
                             check=False)
        self.assertEqual(validate.shell_count(bow), 1)
        found = validate.fused_surfaces(bow)
        self.assertEqual(len(found), 1)
        self.assertEqual((found[0]["handles"], found[0]["axis"]), (1, "X"))
        self.assertGreater(found[0]["bridging_faces"], 0)
        self.assertIn("parts look fused", " ".join(repair.fused_surface_issues(bow)))
        self.assertEqual(validate.fused_surface_issues(bow, {"handles": 1}), [])

    def test_repair_arm_bridge_is_flagged_with_face_count(self):
        """Bastion: the gauntlet welded to the tabard. The wrist bridge, not the shoulder, is the narrowest neck."""
        found = validate.fused_surfaces(_body(bridge=True))
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["axis"], "X")
        self.assertAlmostEqual(found[0]["at"], 0.23, delta=0.03)
        message = validate.fused_surface_issues(_body(bridge=True))[0]
        count = int(re.search(r"crosses (\d+) faces", message).group(1))
        self.assertEqual(count, found[0]["bridging_faces"])
        self.assertGreaterEqual(count, 4)

    def test_repair_plain_shapes_are_not_fused(self):
        self.assertEqual(validate.fused_surface_issues(geo.box("cube", (0.1, 0.1, 0.1))), [])
        self.assertEqual(validate.fused_surface_issues(geo.lathe("cyl", [(0.1, 0.0), (0.1, 0.5)], segments=16)), [])
        self.assertEqual(validate.fused_surface_issues(_body(bridge=False)), [])

    def test_repair_components_by_shells_and_segments(self):
        two = geo.batch([geo.box("a", (0.1, 0.1, 0.1)), geo.box("b", (0.1, 0.1, 0.1), (1, 0, 0))], "two")
        shells = repair.components(two, "shells")
        self.assertEqual((len(shells["parts"]), shells["faces"]), (2, [6, 6]))
        self.assertEqual([validate.shell_count(p) for p in shells["parts"]], [1, 1])
        self.assertEqual(len(two.data.polygons), 12)

        segments = repair.components(two, "segments", [[0, 1, 2], [3]])
        self.assertEqual((segments["faces"], segments["unassigned"]), ([3, 1, 8], 8))
        self.assertEqual(sum(len(p.data.polygons) for p in segments["parts"]), 12)
        given = repair.components(two, "segments", shells["parts"])
        self.assertEqual(given["parts"], shells["parts"])
        with self.assertRaises(ValueError):
            repair.components(two, "segments", [[0, 1], [1]])
        with self.assertRaises(ValueError):
            repair.components(two, "voxels")
