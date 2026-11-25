"""Principled BSDF materials: generic PBR, plus procedural metal, leather and wood.

Colours are linear RGB, as Blender stores them; hex_color() converts an sRGB hex code. Texture scales are per
metre of object space, so detail stays the same size on any asset.

The Principled node's own Base Color, Metallic and Roughness values always hold the material's average look, even
where procedural nodes drive them. FBX export and validate.pbr_issues read those values; the procedural detail shows
only in Blender renders until it is baked to image textures (not implemented yet).
"""
import bpy

# Linear base colours (F0) of common metals, as listed in published PBR reference charts.
METALS = {
    "iron": (0.560, 0.570, 0.580),
    "silver": (0.972, 0.960, 0.915),
    "aluminium": (0.913, 0.922, 0.924),
    "gold": (1.000, 0.766, 0.336),
    "copper": (0.955, 0.638, 0.538),
}


def hex_color(code):
    """'#rrggbb' in sRGB -> linear (r, g, b)."""
    code = code.lstrip("#")
    srgb = [int(code[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return tuple(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in srgb)


def principled(mat):
    """The material's Principled BSDF node, or None."""
    if mat is None or mat.node_tree is None:
        return None
    return next((n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)


def pbr(name, base_color, metallic=0.0, roughness=0.5, inputs=None):
    """New material with one Principled BSDF. inputs: other sockets by name, e.g. {"Coat Weight": 0.3}."""
    mat = bpy.data.materials.new(name)  # Blender 5 materials always have a node tree with a Principled BSDF
    bsdf = principled(mat)
    values = {"Base Color": (*base_color, 1.0), "Metallic": metallic, "Roughness": roughness, **(inputs or {})}
    for socket, value in values.items():
        bsdf.inputs[socket].default_value = value
    mat.diffuse_color, mat.metallic, mat.roughness = (*base_color, 1.0), metallic, roughness  # viewport display
    return mat


def _node(mat, kind, **inputs):
    node = mat.node_tree.nodes.new(kind)
    for socket, value in inputs.items():
        node.inputs[socket].default_value = value
    return node


def _link(mat, output, socket):
    mat.node_tree.links.new(output, socket)


def _object_coords(mat, scale=(1.0, 1.0, 1.0)):
    coords = _node(mat, "ShaderNodeTexCoord")
    mapping = _node(mat, "ShaderNodeMapping", Scale=scale)
    _link(mat, coords.outputs["Object"], mapping.inputs["Vector"])
    return mapping.outputs["Vector"]


def _ramp(mat, fac, low, high):
    ramp = _node(mat, "ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].color = (*low, 1.0)
    ramp.color_ramp.elements[1].color = (*high, 1.0)
    _link(mat, fac, ramp.inputs["Fac"])
    return ramp.outputs["Color"]


def _vary(mat, fac, value, spread, socket):
    """Drive socket with fac (0..1) mapped to value ± spread; the mean stays near value."""
    span = _node(mat, "ShaderNodeMapRange", **{"To Min": max(0.0, value - spread), "To Max": min(1.0, value + spread)})
    _link(mat, fac, span.inputs["Value"])
    _link(mat, span.outputs["Result"], socket)


def _bump(mat, height, depth):
    bump = _node(mat, "ShaderNodeBump", Distance=depth)
    _link(mat, height, bump.inputs["Height"])
    _link(mat, bump.outputs["Normal"], principled(mat).inputs["Normal"])


def metal(name, base_color=METALS["iron"], roughness=0.35, variation=0.12, scale=60.0, bump_depth=0.0001):
    """Metallic 1. Noise varies roughness by ± variation and adds faint hammer marks to the normal."""
    mat = pbr(name, base_color, 1.0, roughness)
    noise = _node(mat, "ShaderNodeTexNoise", Scale=scale, Detail=6.0)
    _link(mat, _object_coords(mat), noise.inputs["Vector"])
    _vary(mat, noise.outputs["Fac"], roughness, variation, principled(mat).inputs["Roughness"])
    _bump(mat, noise.outputs["Fac"], bump_depth)
    return mat


def leather(name, base_color=hex_color("#4a2f1d"), roughness=0.6, grain=900.0, bump_depth=0.0002):
    """Dielectric leather: Voronoi pebble grain in the normal and roughness, slight colour mottling."""
    mat = pbr(name, base_color, 0.0, roughness)
    bsdf = principled(mat)
    coords = _object_coords(mat)
    cells = _node(mat, "ShaderNodeTexVoronoi", Scale=grain)
    mottle = _node(mat, "ShaderNodeTexNoise", Scale=grain / 30, Detail=4.0)
    _link(mat, coords, cells.inputs["Vector"])
    _link(mat, coords, mottle.inputs["Vector"])
    _link(mat, _ramp(mat, mottle.outputs["Fac"], [c * 0.8 for c in base_color], [c * 1.2 for c in base_color]),
          bsdf.inputs["Base Color"])
    _vary(mat, cells.outputs["Distance"], roughness, 0.08, bsdf.inputs["Roughness"])
    _bump(mat, cells.outputs["Distance"], bump_depth)
    return mat


def wood(name, base_color=hex_color("#a0703f"), grain_color=None, roughness=0.55, grain=120.0, axis="Z",
         bump_depth=0.0001):
    """Dielectric wood: noise-distorted wave bands whose grain lines run along axis ("X", "Y" or "Z")."""
    grain_color = grain_color or tuple(c * 0.55 for c in base_color)
    average = tuple((a + b) / 2 for a, b in zip(base_color, grain_color))
    mat = pbr(name, average, 0.0, roughness)
    bsdf = principled(mat)
    stretch = tuple(0.08 if a == axis else 1.0 for a in "XYZ")  # long noise along the grain
    bands = _node(mat, "ShaderNodeTexWave", Scale=grain, Distortion=8.0, Detail=4.0)
    bands.wave_type, bands.bands_direction = "BANDS", "Y" if axis == "X" else "X"
    _link(mat, _object_coords(mat, stretch), bands.inputs["Vector"])
    _link(mat, _ramp(mat, bands.outputs["Fac"], base_color, grain_color), bsdf.inputs["Base Color"])
    _vary(mat, bands.outputs["Fac"], roughness, 0.06, bsdf.inputs["Roughness"])
    _bump(mat, bands.outputs["Fac"], bump_depth)
    return mat
