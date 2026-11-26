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
import bmesh
from mathutils import Vector

from .boolean import (  # re-exported, so callers keep using carve.difference, carve.finish_edges and the rest
    FINISH_ANGLE, SOLVERS, CarveError, _arrangement, _boolean, _closed, _edge_angle, _effect_issues, _pick_solver,
    _volume, _would_clamp, difference, finish_edges, intersect, union,
)
from .geometry import bounds, mesh_object, recalc_normals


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
        # Read before any inset: once an inset has folded faces over, a reference read from them counts the
        # folded faces as facing the right way, which is how a border too wide for its faces once got through.
        facing = [Vector(n) for n in {tuple(round(c, 4) for c in face.normal) for face in region}]

        def inset(on, thickness, step, what="", advice=""):
            """Inset `on` and return the ring of new faces. The faces of `on` stay, shrunk to what is inside it."""
            before = set(bm.faces)
            made = bmesh.ops.inset_region(bm, faces=on, thickness=thickness, depth=step,
                                          use_even_offset=True)["faces"]
            if not made:
                raise ValueError(f"an inset of {thickness} m leaves no room on these faces. On a closed surface "
                                 f"there is no edge to inset from, so this needs a subset of the faces")
            # An inset wider than the face has room for folds it back on itself, and the faces come out facing
            # the other way. Sinking those would raise them, so the recess would become a bump.
            # Only an inset across the surface can fold it; a push along the normals makes walls square to it.
            if thickness > 0 and any(max(face.normal.dot(was) for was in facing) < 0
                                     for face in set(on) | (set(bm.faces) - before)):
                raise ValueError(f"{what} is wider than these faces can take: it folds them back on themselves. "
                                 f"{advice}")
            return made

        if border > 0:
            # The ring this makes is the border, which stays put; `region` is now what lies inside it.
            inset(region, border, 0.0, f"a border of {border} m",
                  "A border insets from every edge of the faces, the rims of holes included: use a smaller "
                  "border, faces without holes, or engrave_profile for a groove along a path")
        if width is not None:
            # The band is what is left of the region once its middle is inset away, and it is the band that
            # moves. Sinking the middle and levelling it again does not work: the levelling step is relative to
            # geometry that has already moved, and pushes the middle past the surface it came from.
            band = inset(region, width, 0.0, f"a width of {width} m",
                         "Use a smaller width, or width=None to sink all of it")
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

    A border insets from every edge of the faces, the rims of holes included, so on a face with holes in it the
    border runs in from those too; one that folds any face back over itself is refused. A groove along a path of
    the caller's own, rather than one following the face, is `engrave_profile`.

    The walls are square, so this recess is for the mesh itself. A normal map records nothing of a square groove:
    its floor faces the way the surface does and its walls are edge-on to the bake's rays. A groove meant for a
    map is `engrave_profile` with a `floor`, cut into a copy of the low poly and baked with `bake.bake_maps`.
    """
    return _sink(obj, faces, width, depth, border, raised=False)


def emboss(obj, faces=None, width=None, height=0.001, border=0.0):
    """Raise the same shape instead of sinking it."""
    return _sink(obj, faces, width, height, border, raised=True)


def engrave_profile(obj, path, width, depth, plane="XY", solver="auto", check=True, surface=None, floor=None):
    """Cut a groove of `width` along a path of 2D points, from the top of the object down by `depth`.

    The path is the caller's: a list of (u, v) points read in `plane`, which is "XY", "XZ" or "YZ", and the cut
    goes in along the remaining axis from the object's far side on that axis. `surface` is the world coordinate
    on that axis to cut down from instead, for a face below the top: a plate's own face under the ribs standing
    on it. The cutter reaches `depth` above `surface` as well, so a path crossing anything standing on that face
    tunnels through its foot: keep the path clear of it. Nothing about lettering lives
    here: a typeface is a licensed third-party asset, so a game that wants words brings its own font, in its own
    repository, and hands the geometry to this.

    `floor` is the width at the bottom of the groove; None makes it `width`, with square walls. A groove meant for
    a normal map needs a narrower floor. A square groove's floor faces the way the surface does and its walls are
    edge-on to the bake's rays, so the map records nothing of it, measured on the bracket: not one texel. Sloped
    walls are what the map can carry.

    The path becomes one solid swept along it, mitred where two segments meet and capped square at an open end; a
    path that ends where it starts is a closed loop and comes out as one ring. One solid, because a box per
    segment puts each box's end on the next box's wall at a corner: coplanar faces, which both solvers left
    duplicate vertices along once the walls sloped. It is built from its own corners rather than a rotated cube,
    so the groove lies in the plane it was asked for in all three cases; an Euler rotation about the remaining
    axis only works for one.
    """
    if len(path) < 2:
        raise ValueError("a profile needs at least two points")
    if width <= 0 or depth <= 0:
        raise ValueError("width and depth must be positive")
    if floor is not None and not 0 < floor <= width:
        raise ValueError(f"floor must be more than 0 and no more than the width, {width} m; it is {floor}")
    axes = {"XY": (0, 1, 2), "XZ": (0, 2, 1), "YZ": (1, 2, 0)}
    if plane not in axes:
        raise ValueError(f"unknown plane {plane!r}; use one of {', '.join(sorted(axes))}")
    first, second, through = axes[plane]
    if surface is None:
        surface = bounds([obj])[1][through]
    half = width / 2
    bottom = half if floor is None else floor / 2
    # Straddles the surface, so the groove opens. The walls run straight from the floor up through the surface,
    # so the cutter is as much wider above it as it is narrower below, and the groove is `width` at the surface.
    levels = ((surface - depth, bottom), (surface + depth, 2 * half - bottom))

    points = [Vector(p) for p in path]
    points = [p for i, p in enumerate(points) if i == 0 or (p - points[i - 1]).length >= 1e-9]  # repeats draw nothing
    closed = len(points) > 3 and (points[0] - points[-1]).length < 1e-9
    if closed:
        points.pop()
    if len(points) < 2:
        raise ValueError("the path has no length")
    count = len(points)
    directions = [(points[(i + 1) % count] - points[i]).normalized() for i in range(count if closed else count - 1)]

    def edges(i, reach):
        """Where the groove's two edges pass point i: mitred between the segments that meet there."""
        incoming = directions[i - 1] if closed or i > 0 else None
        outgoing = directions[i] if closed or i < len(directions) else None
        if incoming is None or outgoing is None:  # an open end, capped square and pushed out along the path
            along = outgoing if incoming is None else incoming
            end = points[i] + along * (reach if incoming is not None else -reach)
            across = Vector((-along.y, along.x)) * reach
            return end + across, end - across
        across = Vector((-outgoing.y, outgoing.x))
        mitre = Vector((-incoming.y, incoming.x)) + across
        cosine = mitre.normalized().dot(across) if mitre.length > 1e-9 else 0.0
        if cosine < 0.25:  # past about 150 degrees of turn the mitre reaches out more than twice the width
            raise ValueError(f"the path turns back too sharply at point {i} for one groove; split it there")
        mitre = mitre.normalized() * (reach / cosine)
        return points[i] + mitre, points[i] - mitre

    vertices = []
    for level, reach in levels:
        sides = [edges(i, reach) for i in range(count)]
        for side in (0, 1):
            for corners in sides:
                point = [0.0, 0.0, 0.0]
                point[first], point[second], point[through] = corners[side].x, corners[side].y, level
                vertices.append(tuple(point))

    def at(level, side, i):
        return level * 2 * count + side * count + i % count

    faces = []
    for a in range(len(directions)):
        b = a + 1
        faces += [(at(0, 0, a), at(0, 0, b), at(0, 1, b), at(0, 1, a)),  # floor
                  (at(1, 0, a), at(1, 1, a), at(1, 1, b), at(1, 0, b)),  # top
                  (at(0, 0, a), at(1, 0, a), at(1, 0, b), at(0, 0, b)),  # one wall
                  (at(0, 1, a), at(0, 1, b), at(1, 1, b), at(1, 1, a))]  # the other
    if not closed:
        end = count - 1
        faces += [(at(0, 0, 0), at(0, 1, 0), at(1, 1, 0), at(1, 0, 0)),
                  (at(0, 0, end), at(1, 0, end), at(1, 1, end), at(0, 1, end))]
    cutter = mesh_object("groove", vertices, faces)
    recalc_normals(cutter)
    return difference(obj, [cutter], solver=solver, check=check)
