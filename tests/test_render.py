import tempfile
import unittest
from pathlib import Path

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

from toolkit.blender import geometry as geo, materials as mat, render, reset_scene


class Render(unittest.TestCase):
    def setUp(self):
        reset_scene()
        self.box = geo.box("box", (0.1, 0.4, 1.0), location=(0.3, 0.0, 0.5))
        self.box.data.materials.append(mat.metal("Iron"))

    def test_every_view_frames_the_whole_object(self):
        camera = render.studio(samples=1, resolution=(320, 180))
        lo, hi = geo.bounds([self.box])
        corners = [Vector((x, y, z)) for x in (lo.x, hi.x) for y in (lo.y, hi.y) for z in (lo.z, hi.z)]
        scene = bpy.context.scene
        for view in render.VIEWS:
            with self.subTest(view):
                render.frame(camera, lo, hi, view)
                bpy.context.view_layer.update()
                for corner in corners:
                    co = world_to_camera_view(scene, camera, corner)
                    self.assertTrue(0 <= co.x <= 1 and 0 <= co.y <= 1 and co.z > 0, (view, tuple(co)))
        render.frame(camera, lo, hi, "front")
        self.assertLess(camera.location.y, lo.y)  # Blender's front is -Y
        self.assertEqual(len(camera.children), 3)

    def test_reference_views_write_pngs(self):
        render.studio(samples=2, resolution=(48, 32))
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            paths = render.reference_views([self.box], tmp, "box", ("front", "isometric"),
                                           detail=geo.bounds([self.box]))
            self.assertEqual([p.name for p in paths], ["box_front.png", "box_isometric.png", "box_detail.png"])
            for path in paths:
                image = bpy.data.images.load(str(path))
                self.assertEqual(tuple(image.size), (48, 32))
                bpy.data.images.remove(image)

    def test_detail_views_name_each_region_and_render_the_material_asked_for(self):
        """An engraving lives in the baked material, so the close view has to be able to render with it."""
        render.studio(samples=2, resolution=(32, 32))
        iron = self.box.material_slots[0].material
        red = mat.pbr("Red", (0.8, 0.02, 0.02))
        region = {"corner": ((0.25, -0.2, 0.9), (0.35, -0.1, 1.0))}

        def mean_red_lead(path):
            image = bpy.data.images.load(str(path))
            pixels = list(image.pixels)
            bpy.data.images.remove(image)
            return sum(pixels[i] - pixels[i + 1] for i in range(0, len(pixels), 4)) / (len(pixels) / 4)

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            own = render.detail_views([self.box], tmp, "box", region)
            painted = render.detail_views([self.box], tmp, "box_red", region, material=red)
            self.assertEqual({k: [p.name for p in v] for k, v in own.items()},
                             {"corner": ["box_corner_three_quarter.png"]})
            self.assertEqual([p.name for p in painted["corner"]], ["box_red_corner_three_quarter.png"])
            self.assertGreater(mean_red_lead(painted["corner"][0]), mean_red_lead(own["corner"][0]) + 0.05)
        self.assertEqual([slot.material for slot in self.box.material_slots], [iron])  # its own put back


class MaterialSwap(unittest.TestCase):
    """The views that render with another material must give each face its own material back."""

    def test_face_materials_survive_the_swapped_render(self):
        import tempfile
        from toolkit.blender import geometry as geo, materials as mat, render as rnd, reset_scene
        reset_scene()
        box = geo.box("box", (1, 1, 1))
        box.data.materials.append(mat.pbr("A", (1, 0, 0)))
        box.data.materials.append(mat.pbr("B", (0, 0, 1)))
        for p in box.data.polygons:
            p.material_index = p.index % 2
        before = [p.material_index for p in box.data.polygons]
        rnd.studio(samples=1, resolution=(16, 16))
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            rnd.comparison_views(box, tmp, "box", mat.pbr("Baked", (0, 1, 0)))
            rnd.detail_views([box], tmp, "box", {"all": ((-0.5, -0.5, -0.5), (0.5, 0.5, 0.5))},
                             material=mat.pbr("Other", (1, 1, 0)))
        self.assertEqual([p.material_index for p in box.data.polygons], before)
        self.assertEqual([s.material.name for s in box.material_slots], ["A", "B"])
