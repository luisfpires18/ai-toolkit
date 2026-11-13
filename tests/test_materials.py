import unittest

from toolkit.blender import materials as mat, reset_scene, validate


class Materials(unittest.TestCase):
    def setUp(self):
        reset_scene()

    def test_hex_color_converts_srgb_to_linear(self):
        self.assertEqual(mat.hex_color("#ffffff"), (1.0, 1.0, 1.0))
        self.assertEqual(mat.hex_color("000000"), (0.0, 0.0, 0.0))
        self.assertAlmostEqual(mat.hex_color("#808080")[0], 0.2158605, 6)

    def test_procedural_builders_are_plausible_and_driven_by_nodes(self):
        for material, driven in ((mat.metal("Metal"), "Roughness"), (mat.leather("Leather"), "Base Color"),
                                 (mat.wood("Wood"), "Base Color")):
            with self.subTest(material.name):
                self.assertEqual(validate.pbr_issues(material), [])
                bsdf = mat.principled(material)
                self.assertTrue(bsdf.inputs[driven].is_linked)
                self.assertTrue(bsdf.inputs["Normal"].is_linked)

    def test_metal_table_is_plausible(self):
        for name, colour in mat.METALS.items():
            self.assertEqual(validate.pbr_issues(mat.pbr(name, colour, 1.0, 0.3)), [], name)

    def test_extra_principled_inputs(self):
        coated = mat.pbr("Coated", (0.5, 0.5, 0.5), inputs={"Coat Weight": 0.3})
        self.assertAlmostEqual(mat.principled(coated).inputs["Coat Weight"].default_value, 0.3, 6)

    def test_implausible_values_are_flagged(self):
        cases = {"metallic 0.50": mat.pbr("Half", (0.5, 0.5, 0.5), metallic=0.5),
                 "measured metals": mat.pbr("DarkMetal", (0.1, 0.1, 0.1), metallic=1.0),
                 "albedo luminance": mat.pbr("White", (0.95, 0.95, 0.95)),
                 "perfect mirror": mat.pbr("Mirror", (0.5, 0.5, 0.5), roughness=0.0)}
        for expected, material in cases.items():
            self.assertIn(expected, " ".join(validate.pbr_issues(material)), material.name)
