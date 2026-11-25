"""UV generation and measurement for textured assets.

Padding is given in pixels at a stated texture size, because bleeding between islands is a pixel problem, and is
converted to Blender's 0..1 fraction here. Texel density is texels per metre of surface, the figure that decides how
sharp an asset looks at a given texture size.

Density targets are advisory and belong to the asset, not to the toolkit: a long sword, a building and a small prop
do not share one sensible number. `set_texel_density` therefore never shrinks an asset's UVs to make a target fit;
when the islands cannot hold the requested density it keeps the density that does fit and says so, and
`validate.density_issues` reports the mismatch.
"""
import math

import bpy

DEFAULT_DENSITY = 1024.0  # texels per metre; the shared starting point, overridden per asset
DEFAULT_SIZE = 1024
DEFAULT_PADDING = 8  # pixels between islands at DEFAULT_SIZE


def _edit(obj, operations):
    """Run UV operators on obj in edit mode with every face selected, then return to object mode."""
    obj.data.polygons.foreach_set("select", [True] * len(obj.data.polygons))
    bpy.context.view_layer.objects.active = obj
    ctx = dict(active_object=obj, object=obj, selected_objects=[obj], selected_editable_objects=[obj])
    with bpy.context.temp_override(**ctx):
        bpy.ops.object.mode_set(mode="EDIT")
    try:
        with bpy.context.temp_override(edit_object=obj, **ctx):
            operations()
    finally:
        with bpy.context.temp_override(edit_object=obj, **ctx):
            bpy.ops.object.mode_set(mode="OBJECT")


def unwrap(obj, angle=66.0, padding=DEFAULT_PADDING, size=DEFAULT_SIZE, uniform=True):
    """Smart UV Project, then even out island scale and pack with `padding` pixels between islands at `size`.

    uniform=True gives every island the same texel density, so one asset does not have a crisp handle and a blurry
    head. Pass uniform=False to keep the relative scales Smart UV Project chose.
    """
    def run():
        bpy.ops.uv.smart_project(angle_limit=math.radians(angle), island_margin=0.0)
        if uniform:
            bpy.ops.uv.average_islands_scale()
        bpy.ops.uv.pack_islands(margin=padding / size, margin_method="FRACTION", rotate=True, shape_method="AABB")

    _edit(obj, run)


def pack(obj, padding=DEFAULT_PADDING, size=DEFAULT_SIZE, rotate=True, scale=True):
    """Repack the existing UV islands with `padding` pixels between them at `size`.

    scale=False keeps every island its current size, which is what holding a texel density means: packing is
    otherwise free to grow the islands to fill the square, and would undo the density.
    """
    _edit(obj, lambda: bpy.ops.uv.pack_islands(margin=padding / size, margin_method="FRACTION", rotate=rotate,
                                               scale=scale, shape_method="AABB"))


def _evaluated(obj):
    return obj.evaluated_get(bpy.context.evaluated_depsgraph_get())


def _face_densities(obj, size):
    """Texels per metre for every face with area, from the evaluated mesh in world space.

    Areas are summed over the mesh's own triangles, not over a fan from each polygon's first corner: a fan
    across a concave n-gon counts the dent as surface, which would report a lower density than the face has.
    """
    evaluated = _evaluated(obj)
    mesh = evaluated.to_mesh()
    try:
        if not mesh.uv_layers.active:
            return []
        uv = mesh.uv_layers.active.data
        matrix = obj.matrix_world  # a scaled object covers more metres per texel, so measure where it really is
        mesh.calc_loop_triangles()
        areas = {}  # polygon index -> [uv area, world area]
        for triangle in mesh.loop_triangles:
            a, b, c = (uv[loop].uv for loop in triangle.loops)
            uv_area = abs((b.x - a.x) * (c.y - a.y) - (c.x - a.x) * (b.y - a.y)) / 2
            points = [matrix @ mesh.vertices[vertex].co for vertex in triangle.vertices]
            world_area = (points[1] - points[0]).cross(points[2] - points[0]).length / 2
            total = areas.setdefault(triangle.polygon_index, [0.0, 0.0])
            total[0] += uv_area
            total[1] += world_area
        return [math.sqrt(uv_area) * size / math.sqrt(world_area)
                for uv_area, world_area in areas.values() if world_area > 1e-12 and uv_area > 0]
    finally:
        evaluated.to_mesh_clear()


def texel_density(obj, size=DEFAULT_SIZE):
    """Texel density of the asset: {min, max, mean, spread}, in texels per metre. spread is the span as a
    fraction of the mean, so 0 is perfectly uniform."""
    values = _face_densities(obj, size)
    if not values:
        return {"min": 0.0, "max": 0.0, "mean": 0.0, "spread": 0.0}
    mean = sum(values) / len(values)
    return {"min": min(values), "max": max(values), "mean": mean,
            "spread": (max(values) - min(values)) / mean if mean else 0.0}


def uv_bounds(obj):
    """(min u, min v, max u, max v) of the active UV map, or None when there is none."""
    evaluated = _evaluated(obj)
    mesh = evaluated.to_mesh()
    try:
        if not mesh.uv_layers.active or not len(mesh.loops):
            return None
        coords = [0.0] * (len(mesh.loops) * 2)
        mesh.uv_layers.active.data.foreach_get("uv", coords)
        return (min(coords[0::2]), min(coords[1::2]), max(coords[0::2]), max(coords[1::2]))
    finally:
        evaluated.to_mesh_clear()


def _scale_uvs(obj, factor):
    """Scale the active UV map about the centre of its islands' bounding box."""
    low_u, low_v, high_u, high_v = uv_bounds(obj)
    centre = ((low_u + high_u) / 2, (low_v + high_v) / 2)
    layer = obj.data.uv_layers.active.data
    coords = [0.0] * (len(obj.data.loops) * 2)
    layer.foreach_get("uv", coords)
    for i in range(0, len(coords), 2):
        coords[i] = centre[0] + (coords[i] - centre[0]) * factor
        coords[i + 1] = centre[1] + (coords[i + 1] - centre[1]) * factor
    layer.foreach_set("uv", coords)
    obj.data.update()


def set_texel_density(obj, texels_per_metre=DEFAULT_DENSITY, size=DEFAULT_SIZE, padding=DEFAULT_PADDING):
    """Scale the UVs towards `texels_per_metre` at `size`, without ever degrading the asset to make it fit.

    Returns {"target", "achieved", "fits", "needed_size"}. When the islands at the target density would not fit
    inside 0..1 with the padding, the UVs are left at the largest density that does fit, `fits` is False and
    `needed_size` is the texture size at which the target would have fitted. The caller, or
    `validate.density_issues`, decides what to do about it; nothing is silently reduced behind its back.
    """
    current = texel_density(obj, size)["mean"]
    if current <= 0:
        return {"target": texels_per_metre, "achieved": 0.0, "fits": False, "needed_size": None}

    _scale_uvs(obj, texels_per_metre / current)
    usable = 1.0 - 2 * padding / size  # the padding also has to fit around the islands
    low_u, low_v, high_u, high_v = uv_bounds(obj)
    span = max(high_u - low_u, high_v - low_v)
    if span <= usable + 1e-9:
        pack(obj, padding, size, scale=False)
        return {"target": texels_per_metre, "achieved": texel_density(obj, size)["mean"], "fits": True,
                "needed_size": size}

    _scale_uvs(obj, usable / span)  # back to the density that does fit
    pack(obj, padding, size, scale=False)
    achieved = texel_density(obj, size)["mean"]
    needed = size * span / usable
    return {"target": texels_per_metre, "achieved": achieved, "fits": False,
            "needed_size": int(math.ceil(needed / 256) * 256)}
