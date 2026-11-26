"""UV checks: layout, island overlap and padding, texel density and feature size."""
import math

from .mesh import _depsgraph, _mesh


def uv_issues(obj, unit_square=True):
    """A UV map exists and, when unit_square, stays inside 0..1 (texture baking needs that)."""
    mesh = _mesh(obj)
    try:
        if not mesh.uv_layers:
            return ["no UV map"]
        uvs = [0.0] * (len(mesh.loops) * 2)
        mesh.uv_layers.active.data.foreach_get("uv", uvs)
        outside = sum(not -1e-4 <= c <= 1 + 1e-4 for c in uvs)
        return [f"{outside} UV coordinates outside 0..1"] if unit_square and outside else []
    finally:
        obj.evaluated_get(_depsgraph()).to_mesh_clear()


def _uv_triangles(obj):
    """The evaluated mesh's own triangles as (face index, ((u, v), (u, v), (u, v))) in the active UV map.

    Blender's triangulation, not a fan from each polygon's first corner: a fan across a concave n-gon covers
    area the face does not have, which would read as an overlap with whatever lies in the dent.
    """
    mesh = _mesh(obj)
    try:
        if not mesh.uv_layers.active:
            return []
        uv = mesh.uv_layers.active.data
        mesh.calc_loop_triangles()
        return [(triangle.polygon_index, tuple(tuple(uv[loop].uv) for loop in triangle.loops))
                for triangle in mesh.loop_triangles]
    finally:
        obj.evaluated_get(_depsgraph()).to_mesh_clear()


def _cross(o, p, q):
    return (p[0] - o[0]) * (q[1] - o[1]) - (p[1] - o[1]) * (q[0] - o[0])


def _degenerate(triangle, epsilon=1e-12):
    """A UV triangle with no area: a face whose UVs collapse to a point or a line covers nothing."""
    return abs(_cross(*triangle)) <= epsilon


def _overlapping(a, b):
    """True when two UV triangles share area. Touching edges do not count, and a triangle with no area never
    overlaps anything: it has no area to share."""
    if _degenerate(a) or _degenerate(b):
        return False
    for triangle, other in ((a, b), (b, a)):  # separating axis: an edge of either triangle may split them
        for i in range(3):
            p, q = triangle[i], triangle[(i + 1) % 3]
            side = _cross(p, q, triangle[(i + 2) % 3])
            if side == 0:
                continue  # the third corner sits on this edge, so it separates nothing
            sign = 1.0 if side > 0 else -1.0
            # Separated when no corner of the other triangle reaches into this one's side. A corner exactly on
            # the edge does not: faces that share an edge, which is most of a triangulated mesh, only touch.
            if all(_cross(p, q, point) * sign <= 1e-12 for point in other):
                return False
    return True


def _overlapping_faces(triangles, cells=64):
    """Faces whose UV triangles share area with another face's, sorted.

    Triangles are bucketed into a grid first, so only neighbours are compared; comparing every pair would be
    hopeless on a mesh of a few thousand triangles.
    """
    triangles = [pair for pair in triangles if not _degenerate(pair[1])]  # nothing with no area can overlap
    grid = {}
    boxes = []
    for index, (face, triangle) in enumerate(triangles):
        us = [p[0] for p in triangle]
        vs = [p[1] for p in triangle]
        box = (min(us), min(vs), max(us), max(vs))
        boxes.append(box)
        for cu in range(int(box[0] * cells), int(box[2] * cells) + 1):
            for cv in range(int(box[1] * cells), int(box[3] * cells) + 1):
                grid.setdefault((cu, cv), []).append(index)

    found, checked = set(), set()
    for bucket in grid.values():
        for i, first in enumerate(bucket):
            for second in bucket[i + 1:]:
                pair = (first, second) if first < second else (second, first)
                if pair in checked:
                    continue
                checked.add(pair)
                face_a, a = triangles[first]
                face_b, b = triangles[second]
                if face_a == face_b:
                    continue  # triangles of one n-gon share edges by construction
                box_a, box_b = boxes[first], boxes[second]
                if box_a[2] <= box_b[0] or box_b[2] <= box_a[0] or box_a[3] <= box_b[1] or box_b[3] <= box_a[1]:
                    continue
                if _overlapping(a, b):
                    found.update((face_a, face_b))
    return sorted(found)


def uv_island_issues(obj, size=1024, padding=8, max_islands=None, unit_square=True):
    """UV layout a bake can use: a UV map exists, islands stay inside 0..1, no two faces overlap, and the layout
    leaves at least `padding` pixels of unused border at `size` so neighbouring islands cannot bleed into each
    other. `max_islands` caps how many separate pieces the unwrap may produce."""
    from ..uv import uv_bounds  # local: uv imports nothing from validate, this keeps it that way

    issues = uv_issues(obj, unit_square)
    if issues:
        return issues
    bounds = uv_bounds(obj)
    if bounds is None:
        return ["no UV map"]

    faces = _overlapping_faces(_uv_triangles(obj))
    if faces:
        issues.append(f"{len(faces)} faces overlap in the UV map, for example face {faces[0]}")

    border = min(bounds[0], bounds[1], 1 - bounds[2], 1 - bounds[3]) * size
    if border < padding - 0.5:
        issues.append(f"islands reach within {border:.1f} px of the edge at {size} px, less than the {padding} px "
                      f"of padding asked for")
    if max_islands is not None:
        count = island_count(obj)
        if count > max_islands:
            issues.append(f"{count} UV islands, at most {max_islands} wanted")
    return issues


def island_count(obj, decimals=5):
    """How many separate pieces the UV map is in.

    Islands follow the mesh: two faces belong to the same island when they share an edge whose two endpoints have
    the same UV in both, which is what not being a seam means. Grouping by UV position alone would merge pieces
    that only touch at a point, and a cap on islands would then pass for a layout that breaks it.
    """
    mesh = _mesh(obj)
    try:
        if not mesh.uv_layers.active or not len(mesh.polygons):
            return 0
        uv = mesh.uv_layers.active.data
        group = list(range(len(mesh.polygons)))

        def find(x):
            while group[x] != x:
                group[x] = group[group[x]]
                x = group[x]
            return x

        edges = {}  # edge index -> [(face, {vertex: uv})]
        for face in mesh.polygons:
            loops = list(face.loop_indices)
            for position, loop in enumerate(loops):
                following = loops[(position + 1) % len(loops)]
                corner = {mesh.loops[loop].vertex_index: (round(uv[loop].uv.x, decimals),
                                                          round(uv[loop].uv.y, decimals)),
                          mesh.loops[following].vertex_index: (round(uv[following].uv.x, decimals),
                                                               round(uv[following].uv.y, decimals))}
                edges.setdefault(mesh.loops[loop].edge_index, []).append((face.index, corner))

        for sharing in edges.values():
            for i, (face_a, uvs_a) in enumerate(sharing):
                for face_b, uvs_b in sharing[i + 1:]:
                    if uvs_a == uvs_b:  # same edge, same UVs on both sides: not a seam
                        group[find(face_a)] = find(face_b)
        return len({find(face.index) for face in mesh.polygons})
    finally:
        obj.evaluated_get(_depsgraph()).to_mesh_clear()


def density_issues(obj, target, size=1024, tolerance=0.25, uniformity=0.35, result=None):
    """Texel density against an asset's own advisory target, in texels per metre.

    `tolerance` is how far the mean may sit from the target, as a fraction; `uniformity` how far the spread between
    the loosest and tightest face may go. `result` is what `uv.set_texel_density` returned: when it reports the
    target did not fit, that is stated here with the texture size it would have needed, rather than the asset
    quietly carrying a lower density than it was asked for.
    """
    from ..uv import texel_density

    measured = texel_density(obj, size)
    if measured["mean"] <= 0:
        return ["no UV map, so no texel density"]
    issues = []
    if result is not None and not result.get("fits", True):
        needed = result.get("needed_size")
        issues.append(f"target {result['target']:.0f} texels per metre does not fit at {size} px; the UVs hold "
                      f"{result['achieved']:.0f}" + (f", and {needed} px would be needed" if needed else ""))
    elif abs(measured["mean"] - target) > target * tolerance:
        issues.append(f"texel density {measured['mean']:.0f} per metre, target {target:.0f} "
                      f"(tolerance {tolerance:.0%})")
    if measured["spread"] > uniformity:
        issues.append(f"texel density varies by {measured['spread']:.0%} across the asset, "
                      f"from {measured['min']:.0f} to {measured['max']:.0f} per metre")
    return issues


def feature_size_issues(obj, size, density=None, minimum_texels=4, *, features):
    """Features too fine for the texture that has to carry them. `features` is {name: width in metres}.

    A 0.4 mm groove on an asset at 1024 texels per metre is less than half a texel wide, so a bake cannot carry it
    whatever the mesh says. `density` is the asset's texels per metre; None measures the mean over `obj`'s UVs at
    `size`. A finding names the width in texels and the density and texture size that would carry the feature at
    `minimum_texels`, as `density_issues` does for a target that does not fit, so a build can widen the one or
    raise the other knowingly.

    Advisory, and no promise of legibility (PLAN-v0.3.md): four texels survive sampling and a mip level or two.
    Whether a viewer sees the feature depends on distance, screen, mip and material, and is judged on a render at
    gameplay size. Nothing here changes the asset.
    """
    if minimum_texels <= 0:
        raise ValueError("minimum_texels must be positive")
    unmeasurable = {name: width for name, width in features.items() if not width > 0}
    if unmeasurable:
        raise ValueError(f"feature widths must be positive metres: {unmeasurable}")
    if density is None:
        from ..uv import texel_density

        density = texel_density(obj, size)["mean"]
        if density <= 0:
            return ["no UV map, so no texel density to judge features against"]
    issues = []
    for name, width in features.items():
        texels = width * density
        if texels < minimum_texels:
            needed = minimum_texels / width
            texture = 2 ** max(0, math.ceil(math.log2(size * needed / density)))
            issues.append(f"{name}: {width * 1000:.3g} mm is {texels:.2g} texels at {density:.0f} texels per metre, "
                          f"under the advisory {minimum_texels:g}; {needed:.0f} texels per metre would carry it, "
                          f"a {texture} px texture at this layout")
    return issues
