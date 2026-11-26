"""Mesh builders: raw vertices and faces, lofts, lathes and boxes, and the normal fix they finish with. Callers use
these through `geometry`; this module imports nothing from it, so either can be imported first."""
import math

import bmesh
import bpy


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


def recalc_normals(obj):
    """Point every face normal outward (consistent winding)."""
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(obj.data)
    bm.free()
