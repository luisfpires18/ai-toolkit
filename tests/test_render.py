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
