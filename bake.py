"""Bake procedural materials into the texture maps an engine can read.

What an FBX carries is each material's flat Principled values; everything a procedural material does with noise,
ramps and bump is lost at export. Baking renders that shading into images instead, so the asset looks in the engine
the way it looks in Blender.

Three things here are not obvious, and all three were measured before the module was written (PLAN-v0.2.md):

- Blender has no metallic bake type, and its `DIFFUSE` pass is black for a metal, which has no diffuse albedo. Any
  Principled input, base colour included, is therefore baked by routing it into an Emission shader and baking
  `EMIT`, which carries whatever procedural nodes drive it.
- `bpy.ops.object.bake` needs an image texture node that is both active and selected in every material of the
  target. Without one it returns `CANCELLED`, reports only an `Info:` line, and leaves a black image, so the
  result is checked here rather than trusted.
- Geometry in the same place as the bake target occludes it, which turns AO black and poisons cage rays. The
  target is isolated for the bake and the scene is put back afterwards.

Bakes run on CPU Cycles with a fixed seed and no denoising, so a rerun gives the same image.
"""
import math
from pathlib import Path

import bpy

from .materials import principled

# Maps and how each is baked: the Principled input routed through an Emission shader, or a Cycles bake type.
# sRGB is for what the eye reads as colour; everything else is data and must stay linear. An sRGB map is written
# display-encoded, which is what an engine expects to be handed and what Unity's sRGB import flag undoes.
MAPS = {
    "base_color": {"input": "Base Color", "srgb": True},
    "metallic": {"input": "Metallic", "srgb": False},
    "roughness": {"type": "ROUGHNESS", "srgb": False},
    "normal": {"type": "NORMAL", "srgb": False},
    "ao": {"type": "AO", "srgb": False},
    "emission": {"input": "Emission Color", "srgb": True},
}

# Taken from woo-runeforge's Tools/build_runeforged.py, the bake these games already ship.
CAGE_EXTRUSION = 0.003
MAX_RAY_DISTANCE = 0.03
MARGIN = 8


def _image(name, size, srgb, alpha=False):
    image = bpy.data.images.new(name, size, size, alpha=alpha, float_buffer=False)
    image.colorspace_settings.name = "sRGB" if srgb else "Non-Color"
    image.file_format = "PNG"
    return image


def _target_node(material, image):
    """Add an image texture node and make it the one the bake writes to: active and selected, nothing else."""
    node = material.node_tree.nodes.new("ShaderNodeTexImage")
    node.image = image
    for other in material.node_tree.nodes:
        other.select = False  # `is` would not work here: bpy re-wraps structs, so identity is not preserved
    node.select = True
    material.node_tree.nodes.active = node
    return node


def _emission_route(material, socket_name):
    """Route a Principled input into an Emission shader so `EMIT` bakes that input's value.

    Returns what is needed to undo it. Whatever drives the input is connected, so procedural detail is carried.
    """
    tree = material.node_tree
    output = next(n for n in tree.nodes if n.type == "OUTPUT_MATERIAL")
    bsdf = principled(material)
    if bsdf is None or socket_name not in bsdf.inputs:
        return None
    emission = tree.nodes.new("ShaderNodeEmission")
    socket = bsdf.inputs[socket_name]
    if socket.is_linked:
        tree.links.new(socket.links[0].from_socket, emission.inputs["Color"])
    else:
        value = socket.default_value
        value = tuple(value) if hasattr(value, "__len__") else (value, value, value, 1.0)
        emission.inputs["Color"].default_value = value[:3] + (1.0,)
    tree.links.new(emission.outputs["Emission"], output.inputs["Surface"])
    return (material, bsdf, output, emission)


def _restore(routes):
    for material, bsdf, output, emission in routes:
        material.node_tree.links.new(bsdf.outputs["BSDF"], output.inputs["Surface"])
        material.node_tree.nodes.remove(emission)


def _materials(obj):
    return [slot.material for slot in obj.material_slots if slot.material]


def setup(scene=None, samples=16, seed=0):
    """Cycles on the CPU with a fixed seed and no denoising: the settings a bake must have to be repeatable."""
    scene = scene or bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device, scene.cycles.samples, scene.cycles.seed = "CPU", samples, seed
    scene.cycles.use_denoising = False
    scene.render.bake.margin = MARGIN
    scene.render.bake.use_clear = True
    return scene


def _bake(kind, low, high, selected_to_active, **options):
    """Run the operator with the right selection, and refuse to pass off a cancelled bake as a result."""
    visible = {}
    for obj in bpy.context.scene.objects:
        visible[obj.name] = obj.hide_render
        obj.hide_render = obj not in (low, high)  # anything else would occlude the target
        obj.select_set(False)
    try:
        targets = [high, low] if selected_to_active else [low]
        for obj in targets:
            obj.select_set(True)
        bpy.context.view_layer.objects.active = low
        status = bpy.ops.object.bake(type=kind, use_selected_to_active=selected_to_active, margin=MARGIN, **options)
        if status != {"FINISHED"}:
            raise RuntimeError(f"{kind} bake returned {status}; check that every material has an image target "
                               f"and the mesh has a UV map")
    finally:
        for obj in bpy.context.scene.objects:
            if obj.name in visible:
                obj.hide_render = visible[obj.name]


def bake_map(low, kind, out_dir, name=None, high=None, size=1024, samples=16,
             cage_extrusion=CAGE_EXTRUSION, max_ray_distance=MAX_RAY_DISTANCE, cage=True):
    """Bake one map of `low` and save it as <out_dir>/<name>_<kind>.png; returns the path.

    `kind` is a key of MAPS. `high` bakes that object's shading onto `low` through a cage, for every map and not
    only the normal one: a high poly carries its own materials and its own shape, so its roughness, metallic and
    occlusion belong on the low poly too.

    `cage=True` casts the rays from Blender's automatic cage, `low` ballooned out along its smoothed vertex
    normals, which suits a rounded low poly wrapped by a high poly; Blender ignores `max_ray_distance` then.
    `cage=False` casts each ray straight in along its own face's normal, which suits a flat-shaded low poly whose
    high poly is a copy of it with shallow detail cut in. There the smoothed normals are wrong: blended across a
    hard edge and then across a long triangle, they tilted the bracket's rays a median 17 degrees and moved its
    groove by up to 2 mm in the map.
    """
    if kind not in MAPS:
        raise ValueError(f"unknown map {kind!r}; known maps are {', '.join(sorted(MAPS))}")
    if not _materials(low):
        raise ValueError(f"{low.name} has no material to bake from")
    if not low.data.uv_layers.active:
        raise ValueError(f"{low.name} has no UV map; unwrap it first (uv.unwrap)")

    setup(samples=samples)
    recipe = MAPS[kind]
    name = name or low.name
    image = _image(f"{name}_{kind}", size, recipe["srgb"])
    nodes = [(material, _target_node(material, image)) for material in _materials(low)]
    routes = []
    # With a high poly every map is baked from it onto the low poly's UVs, through a cage. Without one, the low
    # poly bakes its own shading.
    transfer = high is not None
    rays = dict(use_cage=cage, cage_extrusion=cage_extrusion, max_ray_distance=max_ray_distance) if transfer else {}
    try:
        if "input" in recipe:
            routes = [route for material in _materials(low)
                      if (route := _emission_route(material, recipe["input"])) is not None]
            if transfer:
                routes += [route for material in _materials(high)
                           if (route := _emission_route(material, recipe["input"])) is not None]
            _bake("EMIT", low, high, transfer, **rays)
        else:
            space = {"normal_space": "TANGENT"} if recipe["type"] == "NORMAL" else {}
            _bake(recipe["type"], low, high, transfer, **rays, **space)
    finally:
        _restore(routes)
        for material, node in nodes:
            material.node_tree.nodes.remove(node)

    path = Path(out_dir) / f"{name}_{kind}.png"
    path.parent.mkdir(parents=True, exist_ok=True)
    image.filepath_raw = str(path)
    image.save()
    return path


def bake_maps(low, maps=("base_color", "normal"), high=None, out_dir=".", name=None, size=1024, samples=16,
              **options):
    """Bake several maps of one object; returns {map: Path}. Defaults to what Unity URP consumes today."""
    return {kind: bake_map(low, kind, out_dir, name, high, size, samples, **options) for kind in maps}


def _load(path):
    """Load a data map and read it as it was written: Blender assumes sRGB otherwise and converts the values."""
    image = bpy.data.images.load(str(path), check_existing=False)
    image.colorspace_settings.name = "Non-Color"
    return image, list(image.pixels)


def pack_metallic_smoothness(metallic, roughness, path):
    """Unity's `_MetallicGlossMap`: metallic in red, smoothness (1 - roughness) in alpha."""
    metallic_image, metallic_px = _load(metallic)
    roughness_image, roughness_px = _load(roughness)
    try:
        if metallic_image.size[:] != roughness_image.size[:]:
            raise ValueError(f"metallic is {tuple(metallic_image.size)} and roughness is "
                             f"{tuple(roughness_image.size)}; they must match")
        pixels = [0.0] * len(metallic_px)
        for i in range(0, len(pixels), 4):
            pixels[i] = metallic_px[i]
            pixels[i + 3] = 1.0 - roughness_px[i]
        return _write(path, metallic_image.size[0], metallic_image.size[1], pixels)
    finally:
        bpy.data.images.remove(metallic_image)
        bpy.data.images.remove(roughness_image)


def pack_orm(ao, roughness, metallic, path):
    """The glTF and Unreal layout: occlusion in red, roughness in green, metallic in blue."""
    images = []
    try:
        channels = []
        for source in (ao, roughness, metallic):
            image, pixels = _load(source)
            images.append(image)
            channels.append(pixels)
        if len({image.size[:] for image in images}) != 1:
            raise ValueError(f"the three maps differ in size: {[tuple(i.size) for i in images]}")
        pixels = [0.0] * len(channels[0])
        for i in range(0, len(pixels), 4):
            pixels[i], pixels[i + 1], pixels[i + 2] = channels[0][i], channels[1][i], channels[2][i]
            pixels[i + 3] = 1.0
        return _write(path, images[0].size[0], images[0].size[1], pixels)
    finally:
        for image in images:
            bpy.data.images.remove(image)


def _write(path, width, height, pixels):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    packed = bpy.data.images.new(path.stem, width, height, alpha=True, float_buffer=False)
    packed.colorspace_settings.name = "Non-Color"  # packed channels are data, never colour
    packed.file_format = "PNG"
    packed.pixels = pixels
    packed.filepath_raw = str(path)
    packed.save()
    bpy.data.images.remove(packed)
    return path


def baked_material(name, maps):
    """A Principled material driven by baked maps, for comparing the bake against the procedural original."""
    from .materials import pbr

    material = pbr(name, (1.0, 1.0, 1.0))
    bsdf = principled(material)
    tree = material.node_tree
    for kind, socket in (("base_color", "Base Color"), ("roughness", "Roughness"), ("metallic", "Metallic"),
                         ("emission", "Emission Color")):
        if kind in maps:
            node = tree.nodes.new("ShaderNodeTexImage")
            node.image = bpy.data.images.load(str(maps[kind]), check_existing=True)
            node.image.colorspace_settings.name = "sRGB" if MAPS[kind]["srgb"] else "Non-Color"
            tree.links.new(node.outputs["Color"], bsdf.inputs[socket])
    if "normal" in maps:
        node = tree.nodes.new("ShaderNodeTexImage")
        node.image = bpy.data.images.load(str(maps["normal"]), check_existing=True)
        node.image.colorspace_settings.name = "Non-Color"
        normal_map = tree.nodes.new("ShaderNodeNormalMap")
        tree.links.new(node.outputs["Color"], normal_map.inputs["Color"])
        tree.links.new(normal_map.outputs["Normal"], bsdf.inputs["Normal"])
    return material
