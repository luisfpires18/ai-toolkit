"""Bounded self-intersection check."""
from mathutils import Vector

from .mesh import _depsgraph, _mesh
from .uvs import _cross


DEFAULT_INTERSECTION_LIMIT = 400_000


def self_intersection_issues(obj, limit=DEFAULT_INTERSECTION_LIMIT, cells=16):
    """Triangles of one mesh that pass through each other, which carving and welding both produce.

    Triangles are bucketed into a grid of `cells` per axis and only those sharing a cell are compared. `limit`
    caps how many pairs are tested.

    Pairs that share a vertex or an edge are tested like any other, because a fan folded back crosses its
    neighbour away from what they share. Ordinary adjacency is told apart by geometry rather than by topology:

    - A corner the two share lies on the other's plane, so the edge through it ends on that plane rather than
      passing through, and ending on a plane is a touch. "On the plane" allows a tenth of a micrometre per metre
      of geometry, since a bevel's corner patch is only planar to a nanometre or two at real coordinates.
    - A crossing computed on a triangle's own boundary is a touch as well, so `_inside` keeps a margin relative
      to that triangle's area.
    - Two faces in one plane are judged by the area they share, not by whether they meet: neighbours share an
      edge, which is a line and has no area, while a duplicate or folded face covers the same ground.

    **Running out of budget is reported, never silently passed.** The three outcomes are distinct: an empty list
    means checked and clean, a finding means broken, and the "stopped" message means unknown, which
    `asset_report` fails on exactly like any other issue. Raise `limit` or simplify the mesh to settle it.
    """
    mesh = _mesh(obj)
    try:
        mesh.calc_loop_triangles()
        matrix = obj.matrix_world
        triangles = [tuple(matrix @ mesh.vertices[v].co for v in t.vertices) for t in mesh.loop_triangles]
        corners = [tuple(t.vertices) for t in mesh.loop_triangles]
    finally:
        obj.evaluated_get(_depsgraph()).to_mesh_clear()
    if len(triangles) < 2:
        return []

    # The grid's bounds come from the transformed triangles themselves. Transforming two corners of the local
    # bounding box would not do: under a rotation those two corners no longer span the world-space extent, and
    # triangles outside it get clamped into the wrong cells, where they never meet what they cross.
    points = [point for triangle in triangles for point in triangle]
    low = Vector([min(point[i] for point in points) for i in range(3)])
    high = Vector([max(point[i] for point in points) for i in range(3)])
    span = max((high - low)[i] for i in range(3)) or 1.0
    def cell_of(value, axis):
        return min(cells - 1, max(0, int((value - low[axis]) / span * cells)))

    grid = {}
    for index, triangle in enumerate(triangles):
        # Every cell the triangle's bounding box touches, not just the ones its corners land in: a face wider
        # than a cell would otherwise share no bucket with the face it crosses in the middle.
        ranges = [range(cell_of(min(p[i] for p in triangle), i), cell_of(max(p[i] for p in triangle), i) + 1)
                  for i in range(3)]
        for cu in ranges[0]:
            for cv in ranges[1]:
                for cw in ranges[2]:
                    grid.setdefault((cu, cv, cw), []).append(index)

    tested, found, checked = 0, [], set()
    for bucket in grid.values():
        for i, first in enumerate(bucket):
            for second in bucket[i + 1:]:
                pair = (first, second) if first < second else (second, first)
                if pair in checked:
                    continue
                checked.add(pair)
                # Sharing a vertex or an edge is not a reason to skip the pair: a fan folded back on itself
                # crosses its neighbour away from the vertex they share. The geometry test handles ordinary
                # adjacency on its own, because a shared corner lies exactly on the other's plane, which counts
                # as touching rather than crossing.
                tested += 1
                if tested > limit:
                    total = len(triangles) * (len(triangles) - 1) // 2
                    message = (f"checked {limit} of up to {total} triangle pairs and stopped; "
                               f"{obj.name} is not proven free of self-intersection")
                    return ([f"{len(found)} pairs of triangles pass through each other"] if found else []) + [message]
                if _triangles_cross(triangles[pair[0]], triangles[pair[1]]):
                    found.append(pair)
    return [f"{len(found)} pairs of triangles pass through each other"] if found else []


def _triangles_cross(a, b):
    """True when two triangles in 3D intersect: an edge of one passes through the face of the other, or the two
    lie in one plane and cover the same area, which is duplicated or doubled-back geometry."""
    for triangle, other in ((a, b), (b, a)):
        normal = (triangle[1] - triangle[0]).cross(triangle[2] - triangle[0])
        if normal.length_squared < 1e-24:
            continue  # no plane to cross
        normal.normalize()
        offset = normal.dot(triangle[0])
        # What counts as "on this plane". The deviation to allow for follows the coordinates, not the triangle:
        # a vertex two triangles share is on the plane by construction, but a bevel's corner patch is only planar
        # to a nanometre or two at coordinates of a tenth of a metre, and read literally that looks like a
        # crossing at the very edge the two share. A tenth of a micrometre on a metre-sized object is a tolerance
        # a modeller would recognise, and it is far below any real intersection.
        span = max((p - q).length for p in (*triangle, *other) for q in (*triangle, *other))
        reach = max(p.length for p in (*triangle, *other))
        flat = 1e-7 * (span + reach) or 1e-12
        sides = [normal.dot(point) - offset for point in other]
        sides = [0.0 if abs(s) <= flat else s for s in sides]
        if all(s == 0.0 for s in sides):
            # Coplanar: there is no side to change, so an edge test sees nothing. Two faces in one plane that
            # cover the same ground are a real failure, a duplicate face or a surface folded onto itself, and they
            # z-fight in every engine. Overlap here means shared *area*, which is why it is judged by whether one
            # triangle's middle falls inside the other: neighbours in one plane meet along an edge or at a corner,
            # and the slivers a bevel leaves around a corner would otherwise read as crossings.
            first, second = _flatten(triangle, normal), _flatten(other, normal)
            shared = _shared_area(first, second)
            return shared > 1e-6 * min(abs(_cross(*first)) / 2, abs(_cross(*second)) / 2)
        if all(s > 0.0 for s in sides) or all(s < 0.0 for s in sides):
            return False  # the other triangle is wholly on one side: they cannot meet
        for i in range(3):
            first, second = sides[i], sides[(i + 1) % 3]
            if first * second >= 0:
                continue  # this edge stays on one side, or ends on the plane, which is touching
            point = other[i] + (other[(i + 1) % 3] - other[i]) * (first / (first - second))
            if _inside(triangle, point, normal):
                return True
    return False


def _anticlockwise(polygon):
    return list(polygon) if _cross(*polygon[:3]) >= 0 else list(reversed(polygon))


def _shared_area(first, second):
    """Area two 2D triangles have in common, by clipping one against the other's edges (Sutherland-Hodgman).

    Measuring the area is what distinguishes two faces covering the same ground from two that merely meet along
    an edge or at a corner: the latter share a line, which has no area. Judging it by whether a centroid falls
    inside the other triangle would miss a pair that crosses in a narrow lens, which is what two long thin
    triangles do.
    """
    subject, clipper = _anticlockwise(first), _anticlockwise(second)
    for i in range(len(clipper)):
        p, q = clipper[i], clipper[(i + 1) % len(clipper)]
        inside, subject = subject, []
        if not inside:
            return 0.0
        for j, current in enumerate(inside):
            following = inside[(j + 1) % len(inside)]
            here, there = _cross(p, q, current), _cross(p, q, following)
            if here >= 0:
                subject.append(current)
            if (here >= 0) != (there >= 0):
                span = here - there
                if span:
                    ratio = here / span
                    subject.append((current[0] + (following[0] - current[0]) * ratio,
                                    current[1] + (following[1] - current[1]) * ratio))
    return abs(sum(subject[i][0] * subject[(i + 1) % len(subject)][1]
                   - subject[(i + 1) % len(subject)][0] * subject[i][1]
                   for i in range(len(subject)))) / 2 if len(subject) > 2 else 0.0


def _flatten(triangle, normal):
    """A triangle in its own plane as 2D points: drop the axis the plane faces most squarely, which is the one
    that loses the least."""
    drop = max(range(3), key=lambda i: abs(normal[i]))
    keep = [i for i in range(3) if i != drop]
    return tuple((point[keep[0]], point[keep[1]]) for point in triangle)


def _inside(triangle, point, normal, margin=1e-6):
    """True when a point lies properly inside a triangle, not on or beside its boundary.

    The margin is relative to the triangle's own area, which is what makes this usable on the slivers a bevel
    leaves around a corner: there, a neighbour's shared vertex sits a nanometre off the plane, and the crossing
    the arithmetic computes lands exactly on this triangle's corner. A point on the boundary is a touch, not a
    crossing, so it has to stay out of the answer however small the triangle is.
    """
    twice_area = ((triangle[1] - triangle[0]).cross(triangle[2] - triangle[0])).length
    limit = margin * twice_area
    for i in range(3):
        edge = triangle[(i + 1) % 3] - triangle[i]
        if normal.dot(edge.cross(point - triangle[i])) <= limit:
            return False
    return True
