"""Studio lighting, camera framing and reference renders.

The three-light rig rides on the camera, so every view of an asset is lit the same way and renders stay comparable
between iterations. Renders are evidence for visual review; they do not judge quality (README.md).
"""
import math
import tempfile
from pathlib import Path

import bpy
from mathutils import Euler, Vector

from .geometry import bounds

# Direction from the asset to the camera, and whether the view is orthographic. Blender's front is -Y.
VIEWS = {
    "front": ((0.0, -1.0, 0.0), False),
    "back": ((0.0, 1.0, 0.0), False),
    "side": ((1.0, 0.0, 0.0), False),
    "top": ((0.0, 0.0, 1.0), True),
    "three_quarter": ((1.0, -1.0, 0.7), False),
    "isometric": ((1.0, -1.0, 1.0), True),  # 35.26 degrees down, orthographic
}

# Light offsets from the asset centre in camera space (x right, y up, z toward the camera), in asset radii,
# and power per square metre of light distance, so exposure stays the same at any asset size.
RIG = {
    "Key": ((-1.6, 1.4, 1.6), 60.0),
    "Fill": ((1.8, 0.0, 1.2), 15.0),
    "Rim": ((0.4, 1.8, -1.8), 80.0),
}


def studio(engine="CYCLES", samples=64, resolution=(1024, 1024), transparent=False, seed=0):
    """Render settings, a gradient studio world and a camera carrying the light rig; returns the camera.

    Defaults render on the CPU with a fixed seed, so a rerun with the same inputs renders the same image.
    """
    scene = bpy.context.scene
    settings = scene.render
    settings.engine = engine
    settings.resolution_x, settings.resolution_y = resolution
    settings.resolution_percentage = 100
    settings.film_transparent = transparent
    settings.image_settings.file_format = "PNG"
    settings.image_settings.color_mode = "RGBA" if transparent else "RGB"
    # No time or path metadata in the PNG: reruns write identical files and no local paths leak into evidence.
    for stamp in ("date", "time", "render_time", "frame", "memory", "hostname", "filename", "scene", "camera"):
        setattr(settings, f"use_stamp_{stamp}", False)
    if engine == "CYCLES":
        cycles = scene.cycles
        cycles.device, cycles.samples, cycles.seed = "CPU", samples, seed
        cycles.use_denoising, cycles.denoiser, cycles.denoising_use_gpu = True, "OPENIMAGEDENOISE", False
    elif engine == "BLENDER_EEVEE":
        scene.eevee.taa_render_samples = samples
    view = scene.view_settings
    view.view_transform, view.look, view.exposure, view.gamma = "AgX", "None", 0.0, 1.0
    scene.world = _world()

    camera = bpy.data.objects.new("RefCamera", bpy.data.cameras.new("RefCamera"))
    camera.data.lens = 85.0
    scene.collection.objects.link(camera)
    scene.camera = camera
    for name, (offset, power) in RIG.items():
        light = bpy.data.objects.new(f"Rig{name}", bpy.data.lights.new(f"Rig{name}", "AREA"))
        light["rig_offset"], light["rig_power"] = offset, power
        light.parent = camera
        scene.collection.objects.link(light)
    return camera


def _world():
    """Dark flat backdrop for the camera; reflections see a gradient from a dark floor to a bright ceiling."""
    world = bpy.data.worlds.new("Studio")
    nodes, links = world.node_tree.nodes, world.node_tree.links
    backdrop = next(n for n in nodes if n.type == "BACKGROUND")
    backdrop.inputs["Color"].default_value = (0.02, 0.02, 0.022, 1.0)
    coords, split = nodes.new("ShaderNodeTexCoord"), nodes.new("ShaderNodeSeparateXYZ")
    height = nodes.new("ShaderNodeMapRange")
    height.inputs["From Min"].default_value = -1.0
    ramp, environment = nodes.new("ShaderNodeValToRGB"), nodes.new("ShaderNodeBackground")
    ramp.color_ramp.elements[0].color = (0.01, 0.01, 0.01, 1.0)
    ramp.color_ramp.elements[1].color = (0.8, 0.8, 0.8, 1.0)
    path, mix = nodes.new("ShaderNodeLightPath"), nodes.new("ShaderNodeMixShader")
    output = next(n for n in nodes if n.type == "OUTPUT_WORLD")
    links.new(coords.outputs["Generated"], split.inputs["Vector"])
    links.new(split.outputs["Z"], height.inputs["Value"])
    links.new(height.outputs["Result"], ramp.inputs["Fac"])
    links.new(ramp.outputs["Color"], environment.inputs["Color"])
    links.new(path.outputs["Is Camera Ray"], mix.inputs["Fac"])
    links.new(environment.outputs["Background"], mix.inputs[1])
    links.new(backdrop.outputs["Background"], mix.inputs[2])
    links.new(mix.outputs["Shader"], output.inputs["Surface"])
    return world


def _aim(direction):
    """Rotation that points a camera or light along direction, image up toward +Z (or +Y when looking straight down)."""
    if abs(direction.normalized().z) > 0.9999:
        return Euler((0.0, 0.0, 0.0)) if direction.z < 0 else Euler((math.pi, 0.0, 0.0))
    return direction.to_track_quat("-Z", "Y").to_euler()


def frame(camera, lo, hi, view="front", margin=1.08):
    """Aim the camera and its lights so the box lo..hi fills the frame from a VIEWS name or a direction vector."""
    direction, ortho = VIEWS[view] if isinstance(view, str) else (view, False)
    direction = Vector(direction).normalized()
    lo, hi = Vector(lo), Vector(hi)
    centre, radius = (lo + hi) / 2, max((hi - lo).length / 2, 1e-4) * margin
    scene = bpy.context.scene
    aspect = max(scene.render.resolution_x, scene.render.resolution_y) / min(scene.render.resolution_x,
                                                                             scene.render.resolution_y)
    lens = camera.data
    if ortho:
        lens.type, lens.ortho_scale = "ORTHO", 2 * radius * aspect
        distance = 4 * radius
    else:
        lens.type = "PERSP"
        distance = radius / math.sin(math.atan(math.tan(lens.angle / 2) / aspect))  # sphere fits the short side
    lens.clip_start, lens.clip_end = max(1e-4, (distance - radius) / 2), (distance + radius) * 2
    camera.location = centre + direction * distance
    camera.rotation_euler = _aim(-direction)
    target = Vector((0.0, 0.0, -distance))  # the asset centre in camera space
    for light in camera.children:
        offset = Vector(light["rig_offset"]) * radius
        light.location = target + offset
        light.rotation_euler = _aim(-offset)
        light.data.size = radius * 1.2
        light.data.energy = light["rig_power"] * offset.length ** 2


def render(path):
    """Render the scene camera to a PNG file; returns the path."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    bpy.context.scene.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)
    return path


def _fill(obj, materials):
    """Put a material (or one per slot, from a list) in obj's slots without removing any. Clearing the slots and
    appending again would reset every face's material index to 0 and lose which face used which material."""
    if isinstance(materials, list) and not materials:
        obj.data.materials.clear()  # it had no slots before; the one added below goes again
        return
    if not obj.data.materials:
        obj.data.materials.append(None)  # a mesh with no slots gets one, so it can show the material
    for i in range(len(obj.data.materials)):
        obj.data.materials[i] = materials[i] if isinstance(materials, list) else materials


def detail_views(objects, out_dir, name, regions, views=("three_quarter",), material=None):
    """Close views of named parts of an asset, so the same crop comes back every run.

    `regions` maps a name to the world box (lo, hi) to frame, which is what makes the view repeatable: a crop
    chosen by eye drifts between runs, and an engraving has to be looked at the size it will be seen. Returns
    {region: [paths]}, which the manifest records alongside the reference views.

    `material` renders the objects with it in place of their own, and puts theirs back afterwards. An engraving
    cut only into the high poly is in the baked maps and nowhere on the low poly, so a close view of it has to be
    rendered with `bake.baked_material`; with the low poly's own material there is nothing there to see.
    """
    camera = bpy.context.scene.camera
    own = {obj.name: [slot.material for slot in obj.material_slots] for obj in objects}
    out = {}
    try:
        if material is not None:
            for obj in objects:
                _fill(obj, material)
        for region, (lo, hi) in regions.items():
            paths = []
            for view in views:
                frame(camera, lo, hi, view, margin=1.0)
                paths.append(render(Path(out_dir) / f"{name}_{region}_{view}.png"))
            out[region] = paths
    finally:
        if material is not None:
            for obj in objects:
                _fill(obj, own[obj.name])
    return out


def comparison_views(obj, out_dir, name, baked_material, views=("three_quarter",), detail=None,
                     detail_view="three_quarter"):
    """Render the same views twice, with the object's own materials and with one driven by its baked maps.

    Writes <name>_<view>.png and <name>_<view>_baked.png from the same camera and rig, and returns
    {"procedural": [...], "baked": [...], "difference": {"mean": x, "max": y}}. The difference is reported for
    the record; whether a bake looks right is a judgement for a person, not a threshold (README.md).
    """
    procedural = reference_views([obj], out_dir, name, views, detail, detail_view)
    original = [slot.material for slot in obj.material_slots]
    try:
        _fill(obj, baked_material)
        baked = reference_views([obj], out_dir, f"{name}_baked", views, detail, detail_view)
    finally:
        _fill(obj, original)
    return {"procedural": procedural, "baked": baked, "difference": difference(procedural, baked)}


def difference(first, second):
    """Mean and maximum channel difference between two lists of rendered images."""
    worst, total, count = 0.0, 0.0, 0
    for a_path, b_path in zip(first, second):
        a, b = (bpy.data.images.load(str(p), check_existing=False) for p in (a_path, b_path))
        try:
            for x, y in zip(list(a.pixels), list(b.pixels)):
                delta = abs(x - y)
                worst = max(worst, delta)
                total += delta
                count += 1
        finally:
            bpy.data.images.remove(a)
            bpy.data.images.remove(b)
    return {"mean": round(total / count, 5) if count else 0.0, "max": round(worst, 5)}


def reference_views(objects, out_dir, name, views=("front", "side", "three_quarter"), detail=None,
                    detail_view="three_quarter"):
    """Render each view of the objects to out_dir/<name>_<view>.png, plus <name>_detail.png framing the world box
    detail=(lo, hi) when given. Call studio() first; returns the paths."""
    camera = bpy.context.scene.camera
    lo, hi = bounds(objects)
    paths = []
    for view in views:
        frame(camera, lo, hi, view)
        paths.append(render(Path(out_dir) / f"{name}_{view}.png"))
    if detail:
        frame(camera, *detail, detail_view, margin=1.0)
        paths.append(render(Path(out_dir) / f"{name}_detail.png"))
    return paths


def clip_strip(arm, action, path, count=6, view="side", radius=0.025):
    """One PNG strip of an animation clip: count poses spread evenly over the action, left to right, each cell
    rendered from the same camera (one framing box around every pose, so nothing moves or rescales between cells).
    The rig is drawn as a stick figure, one thin prism per bone, because an armature itself does not render.
    Call studio() first; its resolution is the cell size. Returns the path."""
    import bmesh
    import numpy as np
    from mathutils import Matrix

    from . import anim, sprite

    start, end = action.frame_range
    poses = [anim.pose_at(arm, action, round(start + (end - start) * i / max(count - 1, 1))) for i in range(count)]
    points = [Vector(p) for pose in poses for ends in pose.values() for p in ends]
    lo = Vector(min(p[i] for p in points) for i in range(3))
    hi = Vector(max(p[i] for p in points) for i in range(3))
    obj = bpy.data.objects.new("ClipStrip", bpy.data.meshes.new("ClipStrip"))
    bpy.context.scene.collection.objects.link(obj)
    camera, cells = bpy.context.scene.camera, []
    frame(camera, lo, hi, view)
    try:
        with tempfile.TemporaryDirectory() as scratch:
            for i, pose in enumerate(poses):
                bm = bmesh.new()
                for head, tail in pose.values():
                    head, tail = Vector(head), Vector(tail)
                    if (tail - head).length > 1e-6:
                        matrix = Matrix.Translation((head + tail) / 2) @ (tail - head).to_track_quat("Z", "Y").to_matrix().to_4x4()
                        bmesh.ops.create_cone(bm, cap_ends=True, segments=6, radius1=radius, radius2=radius,
                                              depth=(tail - head).length, matrix=matrix)
                bm.to_mesh(obj.data)
                bm.free()
                cells.append(sprite._pixels(render(Path(scratch) / f"{i}.png")))
        sprite._save(np.concatenate(cells, axis=1), Path(path))
    finally:
        bpy.data.objects.remove(obj)
    return Path(path)
