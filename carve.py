"""Taking material away: boolean carving, and finishing the edges a cut leaves.

Everything in `geometry` adds material. A hole, a slot or a recess takes it away, and a boolean is the easiest
operation in Blender to get a plausible-looking wrong answer from, so this module refuses to hand one back
unchecked. Three things it does that a bare modifier does not (PLAN-v0.3.md):

- **It picks the solver from the geometry.** `MANIFOLD` is fast, measured at 0.03 s against `EXACT`'s 0.36 s on
  the same cut, but on a mesh that is not closed it silently destroyed one: a plate with a face deleted came back
  as 5 polygons instead of 31, with no error. So `auto` uses it only when the target and every cutter are closed,
  and `MANIFOLD` asked for by name on anything else raises.
- **It checks the result**, not just the inputs: valid operands can still produce interior faces or a shell count
  nobody wanted.
- **It checks the operation did something, in the way that operation means.** A cutter that misses hands back the
  original mesh, which passes every other check because it was never broken. What counts as right depends on how
  the operands sit, so containment and disjoint cases are judged on their own terms rather than by "the volume
  went down": an intersection whose operand contains the target is correct precisely because nothing changed.

The result is one editable mesh with the modifier applied, so a build stays a readable script.
"""
import math

import bmesh
import bpy
from mathutils import Vector

from . import validate
from .geometry import apply_modifiers, bounds, mesh_object, recalc_normals

SOLVERS = ("MANIFOLD", "EXACT", "FLOAT")

# From woo-runeforge's Tools/build_runeforged.py, the bevel these games already ship on carved edges.
FINISH_ANGLE = 30.0


class CarveError(RuntimeError):
    """A carve that did not happen, or whose result cannot be trusted."""


def _volume(obj):
    """Signed volume of the evaluated mesh, in cubic metres. Zero for an empty or open mesh."""
    evaluated = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    mesh = evaluated.to_mesh()
    try:
        if not mesh.polygons:
            return 0.0
        bm = bmesh.new()
        bm.from_mesh(mesh)
        try:
            return bm.calc_volume(signed=True) * abs(obj.matrix_world.determinant())
        finally:
            bm.free()
    finally:
        evaluated.to_mesh_clear()


def _closed(obj):
    """True when the mesh is a closed, manifold surface: what MANIFOLD needs and what volume means anything for."""
    return not validate.mesh_issues(obj, closed=True)


def _arrangement(target, operand, slack=1e-6):
    """How the two sit in space: "disjoint", "operand_contains_target", "target_contains_operand" or "overlapping".

    Taken from world bounding boxes, which is cheap and never claims containment where there is none: a box inside
    a box may still be disjoint in the mesh, so containment is treated as "the volume may legitimately not move",
    not as a promise about what the solver will do.
    """
    (low_a, high_a), (low_b, high_b) = bounds([target]), bounds([operand])
    if any(high_a[i] < low_b[i] - slack or high_b[i] < low_a[i] - slack for i in range(3)):
        return "disjoint"
    if all(low_b[i] <= low_a[i] + slack and high_b[i] >= high_a[i] - slack for i in range(3)):
        return "operand_contains_target"
    if all(low_a[i] <= low_b[i] + slack and high_a[i] >= high_b[i] - slack for i in range(3)):
        return "target_contains_operand"
    return "overlapping"


def _pick_solver(solver, target, operands):
    """MANIFOLD only when every operand is closed; EXACT otherwise. An explicit choice is honoured, except that
    MANIFOLD on geometry it would damage raises rather than destroying it."""
    everything_closed = _closed(target) and all(_closed(operand) for operand in operands)
    if solver == "auto":
        return "MANIFOLD" if everything_closed else "EXACT"
    if solver not in SOLVERS:
        raise ValueError(f"unknown solver {solver!r}; known solvers are {', '.join(SOLVERS)}")
    if solver == "MANIFOLD" and not everything_closed:
        broken = [o.name for o in [target, *operands] if not _closed(o)]
        raise CarveError(f"the MANIFOLD solver needs closed meshes, and {', '.join(broken)} "
                         f"{'is' if len(broken) == 1 else 'are'} not. Use solver='auto' or 'EXACT'")
    return solver


def _effect_issues(operation, arrangement, before, after, polygons_before, polygons_after, operand_name):
    """Whether the operation did what that operation, on operands arranged that way, has to do."""
    changed = abs(after - before) > max(before, 1e-12) * 1e-6
    empty = abs(after) <= 1e-12
    if operation == "DIFFERENCE":
        if arrangement == "operand_contains_target":
            return [] if empty else [f"{operand_name} encloses the target, so nothing should be left, "
                                     f"but {after:.6g} m3 remains"]
        return [] if after < before and changed else [
            f"{operand_name} removed nothing: the volume is still {after:.6g} m3. "
            f"Check that it overlaps the target"]
    if operation == "UNION":
        if arrangement == "target_contains_operand":
            # A solid wholly inside another adds nothing: the union of A and B inside A is A, unchanged, and the
            # operand simply disappears. The faces-between-solids reasoning is for operands that touch.
            return [] if not changed else [
                f"{operand_name} sits inside the target, so the union is the target, "
                f"but the volume moved from {before:.6g} to {after:.6g} m3"]
        return [] if after > before and changed else [
            f"{operand_name} added nothing: the volume is still {after:.6g} m3"]
    if operation == "INTERSECT":
        if arrangement == "operand_contains_target":
            # The whole target is the intersection, so an unchanged volume is the correct answer here.
            return [] if not changed else [f"{operand_name} encloses the target, so the intersection is the whole "
                                           f"target, but the volume moved from {before:.6g} to {after:.6g} m3"]
        if arrangement == "disjoint":
            return [] if empty else [f"{operand_name} does not meet the target, so nothing should be left, "
                                     f"but {after:.6g} m3 remains"]
        return [] if after < before and changed and not empty else [
            f"the intersection with {operand_name} left {after:.6g} m3 of {before:.6g}"]
    return []


def _boolean(target, operands, operation, solver, check, keep, expect_shells):
    if not operands:
        raise ValueError("no operand given")
    chosen = _pick_solver(solver, target, operands)
    skipped = []
    for operand in operands:
        arrangement = _arrangement(target, operand)
        if operation == "DIFFERENCE" and arrangement == "disjoint":
            # Cutting with something that cannot touch the target is a mistake worth naming, not a silent no-op.
            raise CarveError(f"{operand.name} does not overlap {target.name}, so there is nothing to cut away")
        before, polygons_before = _volume(target), len(target.data.polygons)

        modifier = target.modifiers.new(f"{operation.lower()}_{operand.name}", "BOOLEAN")
        modifier.object, modifier.operation, modifier.solver = operand, operation, chosen
        modifier.material_mode = "TRANSFER"
        apply_modifiers(target)

        if check:
            issues = _effect_issues(operation, arrangement, before, _volume(target), polygons_before,
                                   len(target.data.polygons), operand.name)
            if issues:
                raise CarveError("; ".join(issues))
        skipped.append(arrangement)

    if check:
        issues = validate.mesh_issues(target) + validate.interior_face_issues(target)
        if expect_shells is not None:
            issues += validate.shell_issues(target, expect_shells)
        if issues:
            raise CarveError(f"{operation.lower()} left {target.name} broken: {'; '.join(issues)}")
    if not keep:
        for operand in operands:
            bpy.data.objects.remove(operand)
    target["woo_solver"] = chosen  # recorded so the manifest can say which solver made this mesh
    return target


def difference(target, cutters, solver="auto", keep_cutters=False, check=True, expect_shells=None):
    """Cut the cutters out of the target. Returns the target, with the modifiers applied and the cutters removed."""
    return _boolean(target, list(cutters), "DIFFERENCE", solver, check, keep_cutters, expect_shells)


def union(target, others, solver="auto", keep_others=False, check=True, expect_shells=None):
    """Join the others into the target as one solid, removing the faces between them.

    This is how touching modules are joined. Welding them instead leaves those faces sealed inside the mesh:
    measured at 8 non-manifold edges and 48 duplicate vertices on an arrayed and mirrored rib.
    """
    return _boolean(target, list(others), "UNION", solver, check, keep_others, expect_shells)


def intersect(target, other, solver="auto", keep_other=False, check=True, expect_shells=None):
    """Keep only what the target and the other share."""
    return _boolean(target, [other], "INTERSECT", solver, check, keep_other, expect_shells)


def finish_edges(obj, width, segments=2, angle=FINISH_ANGLE, limit=None, check=True):
    """Bevel the edges a cut left, and report what it actually did.

    A bevel on carved geometry fails where one on primitives does not: a width wider than the wall between two
    bores eats through it, and a bevel across the n-gons a boolean leaves can fold back on itself. Both give a
    mesh that renders plausibly and self-intersects. Overlap clamping is on, so Blender narrows the bevel where it
    has to; `width_used` reports what came out, because a silently clamped bevel is not the one that was asked for.

    Returns {"width": asked, "edges": n, "clamped": bool, "triangles": n}. Blender does not report the width it
    settled on, so `clamped` is established by beveling a throwaway copy with clamping off and seeing whether the
    two results differ: if they do, the clamp was doing work and the asset did not get the chamfer it asked for.
    """
    sharp = [edge for edge in obj.data.edges if _edge_angle(obj.data, edge) > math.radians(angle)]
    before = validate.triangle_count(obj)
    clamped = _would_clamp(obj, width, segments, angle)

    modifier = obj.modifiers.new("Finish", "BEVEL")
    modifier.width, modifier.segments = width, segments
    modifier.limit_method, modifier.angle_limit = "ANGLE", math.radians(angle)
    modifier.use_clamp_overlap = True  # Blender narrows the bevel rather than letting it eat through a wall
    apply_modifiers(obj)

    result = {"width": width, "edges": len(sharp), "clamped": clamped,
              "triangles": validate.triangle_count(obj)}
    if check:
        issues = validate.mesh_issues(obj) + validate.interior_face_issues(obj)
        issues += validate.self_intersection_issues(obj)
        if limit is not None and result["triangles"] > limit:
            issues.append(f"{result['triangles']} triangles, limit {limit}")
        if issues:
            raise CarveError(f"the bevel broke {obj.name}: {'; '.join(issues)}. "
                             f"A width of {width} m may be wider than the thinnest wall; "
                             f"{before} triangles became {result['triangles']}")
    return result


def _edge_angle(mesh, edge):
    """Angle between the two faces an edge joins, in radians; 0 where it joins fewer or more than two."""
    faces = [p for p in mesh.polygons if edge.key[0] in p.vertices and edge.key[1] in p.vertices]
    if len(faces) != 2:
        return 0.0
    first, second = (Vector(f.normal) for f in faces)
    return first.angle(second, 0.0)


def _would_clamp(obj, width, segments, angle):
    """Whether overlap clamping will narrow this bevel anywhere.

    Blender reports nothing about it, so the same bevel runs on a throwaway copy with clamping off and the two
    volumes are compared. A clamped bevel removes less material than an unclamped one, so a difference means the
    clamp was doing work, which is the caller's business: the chamfer they get is not the one they asked for.
    """
    trial = obj.copy()
    trial.data = obj.data.copy()
    bpy.context.scene.collection.objects.link(trial)
    try:
        for clamp in (True, False):
            for modifier in list(trial.modifiers):
                trial.modifiers.remove(modifier)
            modifier = trial.modifiers.new("Trial", "BEVEL")
            modifier.width, modifier.segments = width, segments
            modifier.limit_method, modifier.angle_limit = "ANGLE", math.radians(angle)
            modifier.use_clamp_overlap = clamp
            volume = _volume(trial)
            if clamp:
                clamped_volume = volume
            else:
                return abs(volume - clamped_volume) > max(abs(clamped_volume), 1e-12) * 1e-6
    finally:
        mesh = trial.data
        bpy.data.objects.remove(trial)
        bpy.data.meshes.remove(mesh)


# --- Engraving -----------------------------------------------------------------------------------------------
#
# A recess is cut by insetting the faces it goes on and pushing the new region in, not by a boolean. That needs
# no second object, keeps quads, cannot fail the way a boolean can, and the probe behind PLAN-v0.3.md measured it
# at a thousandth of a second. Depth is along each face's own normal, so a groove follows a curved surface.


def _faces_of(bm, faces):
    """Resolve a caller's face selection: indices, a predicate, or None for every face."""
    bm.faces.ensure_lookup_table()
    if faces is None:
        return list(bm.faces)
    if callable(faces):
        return [face for face in bm.faces if faces(face)]
    return [bm.faces[index] for index in faces]


def _sink(obj, faces, width, depth, border, raised):
    """Inset the region and offset part of it along its own normals, using the inset operator's own depth.

    The offset has to come from `inset_region(depth=...)` rather than from moving an inset face's vertices:
    those are shared with the ring around them, so moving them drags the surrounding surface along. Where there
    is no ring, which is the case with no border and no width, the vertices do move directly, because then the
    whole face is meant to go.
    """
    if depth <= 0:
        raise ValueError("depth must be positive; use emboss to raise and engrave to sink")
    if border < 0:
        raise ValueError("border cannot be negative")
    if width is not None and width <= 0:
        raise ValueError("width must be positive, or None to sink everything inside the border")
    offset = depth if raised else -depth
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    try:
        region = _faces_of(bm, faces)
        if not region:
            raise ValueError("no faces to engrave")

        def inset(on, thickness, step):
            made = bmesh.ops.inset_region(bm, faces=on, thickness=thickness, depth=step,
                                          use_even_offset=True)["faces"]
            if not made:
                raise ValueError(f"an inset of {thickness} m leaves no room on these faces. On a closed surface "
                                 f"there is no edge to inset from, so this needs a subset of the faces")
            return made

        if border > 0:
            region = inset(region, border, 0.0)
        if width is not None:
            # The band is what is left of the region once its middle is inset away, and it is the band that
            # moves. Sinking the middle and levelling it again does not work: the levelling step is relative to
            # geometry that has already moved, and pushes the middle past the surface it came from.
            facing = [face.normal.copy() for face in region]
            before = set(bm.faces)
            middle = inset(region, width, 0.0)
            band = [face for face in (set(region) | (set(bm.faces) - before)) if face not in set(middle)]
            if not band:
                raise ValueError(f"a width of {width} m leaves no band on these faces")
            # An inset wider than the face has room for folds it back on itself, and the faces come out facing
            # the other way. Sinking those would raise them, so the recess would become a bump.
            folded = [face for face in band + list(middle)
                      if max(face.normal.dot(was) for was in facing) < 0]
            if folded:
                raise ValueError(f"a width of {width} m is wider than these faces can take: it folds them back "
                                 f"on themselves. Use a smaller width, or width=None to sink all of it")
            inset(band, 0.0, offset)
        elif border > 0:
            inset(region, 0.0, offset)
        else:
            moved = {}
            for face in region:
                for vertex in face.verts:
                    moved.setdefault(vertex, Vector((0.0, 0.0, 0.0)))
                    moved[vertex] += face.normal
            for vertex, direction in moved.items():
                if direction.length_squared > 0:
                    vertex.co += direction.normalized() * offset
        bm.to_mesh(obj.data)
    finally:
        bm.free()
    obj.data.update()
    return obj


def engrave(obj, faces=None, width=None, depth=0.001, border=0.0):
    """Sink a recess into the given faces, `border` in from their edge.

    `width` makes a band of that width, which is a groove following the shape of the face; `width=None` sinks
    everything inside the border, which is a panel. `faces` is a list of face indices, a predicate taking a
    bmesh face, or None for every face. Depth is in metres along each face's own normal, so this works on a
    curved surface as well as a flat one.

    A groove along a path of the caller's own, rather than one following the face, is `engrave_profile`.

    A recess this shallow is usually meant for a normal map rather than for the shipped mesh: engrave the high
    poly, leave the low poly flat, and let `bake.bake_maps(low, high=high)` carry it over.
    """
    return _sink(obj, faces, width, depth, border, raised=False)


def emboss(obj, faces=None, width=None, height=0.001, border=0.0):
    """Raise the same shape instead of sinking it."""
    return _sink(obj, faces, width, height, border, raised=True)


def engrave_profile(obj, path, width, depth, plane="XY", solver="auto", check=True):
    """Cut a groove of `width` along a path of 2D points, from the top of the object down by `depth`.

    The path is the caller's: a list of (u, v) points read in `plane`, which is "XY", "XZ" or "YZ", and the cut
    goes in along the remaining axis from the object's far side on that axis. Nothing about lettering lives
    here: a typeface is a licensed third-party asset, so a game that wants words brings its own font, in its own
    repository, and hands the geometry to this.

    Each segment becomes a box built from its own corners rather than a rotated cube, so the groove lies in the
    plane it was asked for in all three cases; an Euler rotation about the remaining axis only works for one.
    """
    if len(path) < 2:
        raise ValueError("a profile needs at least two points")
    if width <= 0 or depth <= 0:
        raise ValueError("width and depth must be positive")
    axes = {"XY": (0, 1, 2), "XZ": (0, 2, 1), "YZ": (1, 2, 0)}
    if plane not in axes:
        raise ValueError(f"unknown plane {plane!r}; use one of {', '.join(sorted(axes))}")
    first, second, through = axes[plane]
    surface = bounds([obj])[1][through]
    half = width / 2

    cutters = []
    for index in range(len(path) - 1):
        start_point, end_point = Vector(path[index]), Vector(path[index + 1])
        along = end_point - start_point
        if along.length < 1e-9:
            continue  # a repeated point draws nothing
        along.normalize()
        across = Vector((-along.y, along.x))
        tail, head = start_point - along * half, end_point + along * half  # square caps on each end
        outline = [tail + across * half, head + across * half, head - across * half, tail - across * half]

        points = []
        for level in (surface - depth, surface + depth):  # straddles the surface, so the groove opens
            for corner in outline:
                point = [0.0, 0.0, 0.0]
                point[first], point[second], point[through] = corner.x, corner.y, level
                points.append(tuple(point))
        cutter = mesh_object(f"groove{index}", points,
                             [(0, 1, 2, 3), (7, 6, 5, 4),
                              (0, 4, 5, 1), (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0)])
        recalc_normals(cutter)
        cutters.append(cutter)
    if not cutters:
        raise ValueError("the path has no length")
    return difference(obj, cutters, solver=solver, check=check)
