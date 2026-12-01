"""Fused parts: a bridge of surface joining parts that should be separate, such as a bow's mirrored limbs welded at
the tips, or a gauntlet welded to the tabard so bone heat cannot tell arm from body.

The heuristic. A part welded to its neighbour in a second place makes a handle: the shell gains a hole through it
and its genus rises above 0. Genus comes from the Euler characteristic (V - E + F = 2 - 2g - boundary loops), which
is exact for a manifold shell, so a cube, a cylinder or a limb attached at one end is never flagged. To say where the
weld is, the shell is cut by PLANES planes along each of X, Y and Z. Every cross-section loop whose faces can be
removed without splitting the shell runs around a handle; the shortest such loop is the narrowest neck, taken as the
bridge, and the faces it crosses are the bridging faces.

Limits: a part welded in one place only (no handle) is not found. A shape with a real hole (a ring, a mug handle, a
window) is flagged unless the contract allows it with {"handles": n}. The bridge is located to the spacing of the
planes, and its face count is the faces that one cross-section crosses, not the whole bridge. Edges with 3+ faces
break the count: run repair.split_overshared_edges first.
"""
import bmesh

from .mesh import _depsgraph

PLANES = 16


def _shells(bm):
    """Faces grouped into connected shells, in order of their first face index."""
    seen, shells = set(), []
    for face in bm.faces:
        if face.index in seen:
            continue
        seen.add(face.index)
        shell, queue = [], [face]
        while queue:
            current = queue.pop()
            shell.append(current)
            for edge in current.edges:
                for linked in edge.link_faces:
                    if linked.index not in seen:
                        seen.add(linked.index)
                        queue.append(linked)
        shells.append(sorted(shell, key=lambda f: f.index))
    return shells


def _handles(faces):
    verts = {v for f in faces for v in f.verts}
    edges = {e for f in faces for e in f.edges}
    open_edges = [e for e in edges if len(e.link_faces) == 1]
    loops, seen = 0, set()
    for edge in open_edges:  # boundary loops: open edges joined through shared vertices
        if edge in seen:
            continue
        loops += 1
        seen.add(edge)
        queue = [edge]
        while queue:
            for vert in queue.pop().verts:
                for linked in vert.link_edges:
                    if linked not in seen and len(linked.link_faces) == 1:
                        seen.add(linked)
                        queue.append(linked)
    return (2 - loops - (len(verts) - len(edges) + len(faces))) // 2


def _sections(faces, axis, at):
    """Cross-section loops at coordinate `at`: (perimeter, faces) per group of faces linked across the plane."""
    def crossing(edge):
        a, b = (v.co[axis] for v in edge.verts)
        return (a < at) != (b < at)

    def point(edge):
        a, b = edge.verts
        t = (at - a.co[axis]) / (b.co[axis] - a.co[axis])
        return a.co.lerp(b.co, t)

    straddling = {f for f in faces if any(crossing(e) for e in f.edges)}
    sections, seen = [], set()
    for face in sorted(straddling, key=lambda f: f.index):
        if face in seen:
            continue
        seen.add(face)
        group, queue = [], [face]
        while queue:
            current = queue.pop()
            group.append(current)
            for edge in current.edges:
                if crossing(edge):
                    for linked in edge.link_faces:
                        if linked in straddling and linked not in seen:
                            seen.add(linked)
                            queue.append(linked)
        perimeter = 0.0
        for f in group:
            points = [point(e) for e in f.edges if crossing(e)]
            if len(points) == 2:
                perimeter += (points[0] - points[1]).length
        sections.append((perimeter, group))
    return sections


def _splits(faces, cut):
    rest = [f for f in faces if f not in cut]
    if not rest:
        return True
    seen, queue = {rest[0]}, [rest[0]]
    while queue:
        for edge in queue.pop().edges:
            for linked in edge.link_faces:
                if linked not in seen and linked not in cut:
                    seen.add(linked)
                    queue.append(linked)
    return len(seen) < len(rest)


def _neck(faces):
    """(axis, coordinate, faces) of the shortest cross-section loop that does not split the shell, or None."""
    loops = []
    for axis in range(3):
        values = [v.co[axis] for f in faces for v in f.verts]
        lo, hi = min(values), max(values)
        for k in range(PLANES):
            at = lo + (hi - lo) * (k + 0.5) / PLANES
            loops += [(perimeter, axis, k, at, group) for perimeter, group in _sections(faces, axis, at)]
    for perimeter, axis, _, at, group in sorted(loops, key=lambda loop: loop[:3]):
        if not _splits(faces, set(group)):
            return axis, at, group
    return None


def fused_surfaces(obj, contract=None):
    """One dict per shell with more handles than the contract allows ({"handles": n}, default 0): shell, handles,
    allowed, and the narrowest bridge as axis, at (metres), bridging_faces (count) and faces (indices)."""
    allowed = (contract or {}).get("handles", 0)
    bm = bmesh.new()
    bm.from_object(obj, _depsgraph())
    try:
        bm.faces.ensure_lookup_table()
        found = []
        for number, faces in enumerate(_shells(bm)):
            handles = _handles(faces)
            if handles <= allowed:
                continue
            neck = _neck(faces)
            axis, at, group = neck if neck else (None, None, [])
            found.append({"shell": number, "handles": handles, "allowed": allowed,
                          "axis": "XYZ"[axis] if neck else None, "at": round(at, 5) if neck else None,
                          "bridging_faces": len(group), "faces": sorted(f.index for f in group)})
        return found
    finally:
        bm.free()


def fused_surface_issues(obj, contract=None):
    """Shells whose surface has a handle the contract does not allow: parts welded together in a second place."""
    issues = []
    for found in fused_surfaces(obj, contract):
        where = (f"; the narrowest bridge crosses {found['bridging_faces']} faces at {found['axis']} = "
                 f"{found['at']:.3f} m" if found["axis"] else "")
        issues.append(f"shell {found['shell']} has {found['handles']} handle(s), {found['allowed']} allowed: "
                      f"parts look fused{where}")
    return issues
