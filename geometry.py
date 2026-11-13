"""Mesh construction, modifiers, normals, transforms and topology helpers.

Units are metres, +Z is up and Blender's front is -Y. Builders return mesh objects linked to `collection`
(default: the scene collection). Modifiers stay live on source objects; export_copy() bakes them.
"""
import math

import bmesh
import bpy
from mathutils import Matrix, Vector


def mesh_object(name, verts, faces, collection=None):
    """New mesh object from vertex coordinates and faces (tuples of vertex indices)."""
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata([tuple(v) for v in verts], [], [tuple(f) for f in faces])
    mesh.validate()
    obj = bpy.data.objects.new(name, mesh)
    (collection or bpy.context.scene.collection).objects.link(obj)
    return obj


def rect(half_x, half_y):
    """Rectangle outline for loft(), centred on the axis."""
    return [(-half_x, -half_y), (half_x, -half_y), (half_x, half_y), (-half_x, half_y)]


def _bridge(name, rings, collection):
    """Join consecutive rings of 3D points (equal counts; a single point is a pole) and cap open ends."""
    n = max(len(r) for r in rings)
    if any(len(r) not in (1, n) for r in rings):
        raise ValueError(f"{name}: every ring needs {n} points or a single pole point")
    verts, rows = [], []
    for ring in rings:
        row = list(range(len(verts), len(verts) + len(ring)))
        verts += ring
        rows.append(row * n if len(ring) == 1 else row)
    faces = []
    for a, b in zip(rows, rows[1:]):
        for k in range(n):
            j = (k + 1) % n
            face = tuple(dict.fromkeys((a[k], a[j], b[j], b[k])))  # a pole collapses the quad to a triangle
            if len(face) >= 3:
                faces.append(face)
    if len(rings[0]) > 1:
        faces.append(tuple(reversed(rows[0])))
    if len(rings[-1]) > 1:
        faces.append(tuple(rows[-1]))
    obj = mesh_object(name, verts, faces, collection)
    recalc_normals(obj)
    return obj


def loft(name, sections, tip=None, collection=None):
    """Join cross-sections [(z, [(x, y), ...]), ...] along +Z (equal point counts) and cap both ends.

    tip=(x, y, z) closes the last end to a point instead of a cap, as on a blade.
    """
    rings = [[(x, y, z) for x, y in outline] for z, outline in sections]
    if tip is not None:
        rings.append([tuple(tip)])
    return _bridge(name, rings, collection)


def lathe(name, profile, segments=32, collection=None):
    """Revolve a (radius, z) profile, listed bottom to top, around +Z.

    A radius of 0 makes a pole; ends with a radius above 0 are capped. Keep segments a multiple of 4 so the
    bounding box equals the largest radius on X and Y.
    """
    rings = []
    for r, z in profile:
        if r <= 1e-9:
            rings.append([(0.0, 0.0, z)])
        else:
            rings.append([(r * math.cos(2 * math.pi * k / segments), r * math.sin(2 * math.pi * k / segments), z)
                          for k in range(segments)])
    return _bridge(name, rings, collection)


def box(name, size, location=(0.0, 0.0, 0.0), collection=None):
    """Axis-aligned box of size (x, y, z) centred on location."""
    x, y, z = (s / 2 for s in size)
    obj = loft(name, [(-z, rect(x, y)), (z, rect(x, y))], collection=collection)
    obj.location = location
    return obj


def bevel(obj, width, segments=2, angle=30.0):
    """Live Bevel modifier on edges sharper than angle (degrees); width in metres."""
    mod = obj.modifiers.new("Bevel", "BEVEL")
    mod.width, mod.segments = width, segments
    mod.limit_method, mod.angle_limit = "ANGLE", math.radians(angle)
    return mod


def smooth_by_angle(obj, angle=30.0):
    """Smooth shading with edges sharper than angle (degrees) kept hard; Blender 4.1+ replacement for auto smooth."""
    obj.data.shade_smooth()
    obj.data.set_sharp_from_angle(angle=math.radians(angle))


def triangulate(obj):
    """Turn the mesh into triangles, keeping its corner normals.

    Engines triangulate anyway (Unity drops concave polygons it cannot split), and Blender's FBX exporter
    triangulates by recomputing normals, which discards baked custom normals such as a Weighted Normal result.
    Triangulating here first keeps them: the exporter then has nothing left to split.
    """
    mod = obj.modifiers.new("Triangulate", "TRIANGULATE")
    mod.keep_custom_normals = True
    apply_modifiers(obj)


def weighted_normals(obj):
    """Live Weighted Normal modifier (face area, keeps sharp edges): large flat faces stay flat beside bevels."""
    mod = obj.modifiers.new("WeightedNormal", "WEIGHTED_NORMAL")
    mod.keep_sharp = True
    return mod


def recalc_normals(obj):
    """Point every face normal outward (consistent winding)."""
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(obj.data)
    bm.free()


def clean(obj, merge_distance=1e-6):
    """Merge duplicate vertices, delete loose edges and vertices, and point normals outward."""
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=merge_distance)
    bmesh.ops.delete(bm, geom=[e for e in bm.edges if not e.link_faces], context="EDGES")
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context="VERTS")
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(obj.data)
    bm.free()


def apply_modifiers(obj):
    """Bake the evaluated modifier stack into the object's mesh and remove the modifiers."""
    depsgraph = bpy.context.evaluated_depsgraph_get()
    baked = bpy.data.meshes.new_from_object(obj.evaluated_get(depsgraph), preserve_all_data_layers=True,
                                            depsgraph=depsgraph)
    old, name = obj.data, obj.data.name
    obj.modifiers.clear()
    obj.data = baked
    if old.users == 0:
        bpy.data.meshes.remove(old)
    baked.name = name


def apply_transforms(obj):
    """Bake the object's world transform into its mesh, unparent it and reset it to identity."""
    if obj.data.users > 1:
        obj.data = obj.data.copy()  # never move other objects that share this mesh
    bpy.context.view_layer.update()  # matrix_world lags behind location/rotation/scale set since the last update
    matrix = obj.matrix_world.copy()
    obj.parent = None
    obj.data.transform(matrix)
    if matrix.determinant() < 0:
        obj.data.flip_normals()  # a mirror turns faces inside out
    obj.matrix_world = Matrix.Identity(4)


def bounds(objects):
    """World-space (min, max) corners of the objects' evaluated bounding boxes."""
    depsgraph = bpy.context.evaluated_depsgraph_get()
    points = [ev.matrix_world @ Vector(c) for o in objects for ev in [o.evaluated_get(depsgraph)] for c in ev.bound_box]
    return (Vector([min(p[i] for p in points) for i in range(3)]),
            Vector([max(p[i] for p in points) for i in range(3)]))


def pivot_to_origin(obj, point=None):
    """Apply obj's transforms, then shift its mesh so point (world space) sits at the world origin.

    point defaults to the bottom centre of the bounds (ground point). Use on export meshes.
    """
    if point is None:
        lo, hi = bounds([obj])
        point = ((lo.x + hi.x) / 2, (lo.y + hi.y) / 2, lo.z)
    apply_transforms(obj)
    obj.data.transform(Matrix.Translation(-Vector(point)))


def uv_unwrap(obj, angle=66.0, margin=0.01):
    """Smart UV Project every face into the active UV map: islands packed without overlap inside 0..1."""
    obj.data.polygons.foreach_set("select", [True] * len(obj.data.polygons))
    bpy.context.view_layer.objects.active = obj
    ctx = dict(active_object=obj, object=obj, selected_objects=[obj], selected_editable_objects=[obj])
    with bpy.context.temp_override(**ctx):
        bpy.ops.object.mode_set(mode="EDIT")
    with bpy.context.temp_override(edit_object=obj, **ctx):
        bpy.ops.uv.smart_project(angle_limit=math.radians(angle), island_margin=margin)
        bpy.ops.object.mode_set(mode="OBJECT")


def export_copy(objects, name, collection=None, triangles=True):
    """One triangulated mesh object joined from copies of objects, with modifiers and transforms applied.

    The originals keep their live modifiers, so the .blend stays editable. collection must be in the scene.
    triangles=False leaves the polygons as they are; see triangulate() for why the default triangulates here.
    """
    copies = []
    for obj in objects:
        copy = obj.copy()
        copy.data = obj.data.copy()
        (collection or bpy.context.scene.collection).objects.link(copy)
        copies.append(copy)
    for copy in copies:
        apply_modifiers(copy)
        apply_transforms(copy)
    first = copies[0]
    with bpy.context.temp_override(active_object=first, object=first, selected_objects=copies,
                                   selected_editable_objects=copies):
        bpy.ops.object.join()
    first.name = first.data.name = name
    if triangles:
        triangulate(first)
    return first
