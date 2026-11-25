"""Static FBX checks against the mesh it was exported from."""
import math

from .mesh import _depsgraph, _local_bounds, _mesh, triangle_count


# What export.FBX_SETTINGS writes: +Y up, +Z front, +X right, 1 file unit = 100 cm.
FBX_AXES = {"UpAxis": 1, "UpAxisSign": 1, "FrontAxis": 2, "FrontAxisSign": 1, "CoordAxis": 0, "CoordAxisSign": 1,
            "UnitScaleFactor": 100.0}


def _to_blender(x, y, z):
    """FBX axes back to Blender's: the inverse of up Y, front Z."""
    return (x, -z, y)


def _pair_up(candidates, right):
    """Largest one-to-one pairing between left items and `right` right items (Kuhn's algorithm).

    candidates[i] lists the right indices left item i may take. Returns {right index: left index}. Taking the
    closest candidate first would be wrong: two normals can each be within tolerance of both of two mesh normals,
    and the greedy choice can leave the second one with nothing although a valid pairing exists.
    """
    taken = {}

    def claim(left, seen):
        for j in candidates[left]:
            if j not in seen:
                seen.add(j)
                if j not in taken or claim(taken[j], seen):  # the holder steps aside if it has another candidate
                    taken[j] = left
                    return True
        return False

    for i in range(len(candidates)):
        claim(i, set())
    return taken


def _normal_issues(data, obj, scale, max_angle=5.0, decimals=5):
    """Compare the exported corner normals with the source mesh's, allowing max_angle degrees of difference.

    Both sides are grouped by vertex position (rounded to `decimals`, so 10 um by default), because export may
    reorder vertices and split polygons while keeping each corner's position and normal. Positions and normals are
    float64 in the file, so the rounded keys match on both sides.

    Where a vertex has as many exported corners as mesh corners, which is the case for the triangulated meshes
    `geometry.export_copy` makes, `_pair_up` looks for a one-to-one pairing within the tolerance, so two exported
    normals cannot both stand in for the same corner and a lost corner normal is reported. Where the exporter split
    polygons there are more exported corners than mesh corners, and each is only matched by direction.

    A mesh of triangles round-trips to within 0.02 degrees. On a mesh with larger polygons the exporter
    triangulates and recomputes the normals, which differs from Blender's own corner normals by a degree or two on
    non-planar polygons; hence the tolerance. It still catches inverted normals (180 degrees), flat shading
    exported as smooth or the reverse, and axis mistakes (90 degrees).
    """
    layer = {e.id: e for e in data[b"LayerElementNormal"].elems}
    mapping = layer[b"MappingInformationType"].props[0].decode()
    if mapping != "ByPolygonVertex":
        return [f"normals are mapped {mapping}, expected ByPolygonVertex"]
    reference = layer[b"ReferenceInformationType"].props[0].decode()
    values = layer[b"Normals"].props[0]
    if reference == "IndexToDirect":
        order = layer[b"NormalsIndex"].props[0]
    elif reference == "Direct":
        order = range(len(values) // 3)
    else:
        return [f"normals are stored {reference}, expected Direct or IndexToDirect"]
    corners = data[b"PolygonVertexIndex"].props[0]
    if len(order) != len(corners):
        return [f"{len(order)} normals for {len(corners)} polygon corners"]

    coords = data[b"Vertices"].props[0]
    found = {}
    for corner, index in zip(corners, order):
        vertex = corner if corner >= 0 else ~corner  # the last corner of a polygon is stored as ~index
        position = _to_blender(*(coords[3 * vertex + i] * scale for i in range(3)))
        found.setdefault(tuple(round(c, decimals) for c in position), []).append(
            _to_blender(*(values[3 * index + i] for i in range(3))))

    mesh = _mesh(obj)
    try:
        wanted = {}
        for index, loop in enumerate(mesh.loops):
            key = tuple(round(c, decimals) for c in mesh.vertices[loop.vertex_index].co)
            wanted.setdefault(key, []).append(tuple(mesh.corner_normals[index].vector))
    finally:
        obj.evaluated_get(_depsgraph()).to_mesh_clear()

    issues = []
    for label, a, b in (("the mesh", wanted, found), ("the file", found, wanted)):
        extra = [key for key in a if key not in b]
        if extra:
            issues.append(f"{len(extra)} vertex positions are in {'the file' if label == 'the mesh' else 'the mesh'}"
                          f" but not in {label}, for example {extra[0]}")
    if issues:
        return issues

    limit, worst, wrong, unmatched = math.cos(math.radians(max_angle)), 0.0, 0, 0
    for key, normals in found.items():
        source = wanted[key]
        dots = [[sum(a * b for a, b in zip(normal, other)) for other in source] for normal in normals]
        candidates = [[j for j, dot in enumerate(row) if dot >= limit] for row in dots]
        for row, close in zip(dots, candidates):
            if not close:  # nothing at this vertex is near this exported normal, however the rest is paired
                worst = max(worst, math.degrees(math.acos(max(-1.0, min(1.0, max(row, default=-1.0))))))
        # One exported corner per mesh corner: pair them off, so two exported normals cannot share one corner's.
        # Where the exporter split polygons there are more exported corners, and each is matched by direction only.
        if len(source) == len(normals):
            taken = _pair_up(candidates, len(source))
            wrong += len(normals) - len(taken)
            unmatched += len(source) - len(taken)
        else:
            wrong += sum(not close for close in candidates)
            unmatched += sum(not any(row[j] >= limit for row in dots) for j in range(len(source)))

    if wrong:
        detail = f", worst {worst:.1f} degrees away" if worst > max_angle else ", each near one already paired"
        issues.append(f"{wrong} exported corner normals do not match the mesh's within {max_angle} degrees{detail}")
    if unmatched:
        issues.append(f"{unmatched} of the mesh's corner normals are not in the file")
    return issues


def fbx_issues(path, obj, tolerance=1e-4):
    """Read an FBX back with the parser bundled in Blender's FBX add-on (no import) and compare it with obj:
    FBX_AXES, an identity-transform model named like obj, the same triangles and bounds (Blender X, Y, Z as file
    X, -Z, Y), the same materials, a UV layer, obj's woo_* provenance properties, and every corner normal compared
    with the mesh's own (`_normal_issues`)."""
    from io_scene_fbx import parse_fbx

    root, _version = parse_fbx.parse(str(path))

    def children(elem, kind):
        return [e for e in elem.elems if e.id == kind]

    def props70(elem):
        return {p.props[0].decode(): p.props[4:] for c in children(elem, b"Properties70") for p in children(c, b"P")}

    def name(elem):
        return elem.props[1].split(b"\x00\x01")[0].decode()

    settings = props70(children(root, b"GlobalSettings")[0])
    issues = [f"GlobalSettings {key} is {settings.get(key, [None])[0]}, expected {want}"
              for key, want in FBX_AXES.items() if settings.get(key, [None])[0] != want]
    objects = children(root, b"Objects")[0]
    parent = {c.props[1]: c.props[2] for c in children(children(root, b"Connections")[0], b"C") if c.props[0] == b"OO"}
    model = next((m for m in children(objects, b"Model") if m.props[2] == b"Mesh" and name(m) == obj.name), None)
    if model is None:
        return issues + [f"no mesh model named {obj.name}"]
    model_props = props70(model)
    for key, identity in (("Lcl Translation", (0, 0, 0)), ("Lcl Rotation", (0, 0, 0)), ("Lcl Scaling", (1, 1, 1))):
        got = model_props.get(key, identity)  # an absent property is the identity
        if any(abs(g - w) > 1e-6 for g, w in zip(got, identity)):
            issues.append(f"{key} is {list(got)}, expected {list(identity)}")
    issues += [f"user property {key} missing" for key in obj.keys() if key.startswith("woo_") and key not in model_props]

    geometry = next((g for g in children(objects, b"Geometry") if parent.get(g.props[0]) == model.props[0]), None)
    if geometry is None:
        return issues + ["model has no geometry"]
    data = {e.id: e for e in geometry.elems}
    triangles, corners = 0, 0
    for index in data[b"PolygonVertexIndex"].props[0]:
        corners += 1
        if index < 0:  # a negative index closes a polygon
            triangles, corners = triangles + corners - 2, 0
    if triangles != triangle_count(obj):
        issues.append(f"{triangles} triangles in the file, {triangle_count(obj)} in Blender")
    scale = settings.get("UnitScaleFactor", [100.0])[0] / 100.0  # file units to metres
    coords = data[b"Vertices"].props[0]
    file_lo = [min(coords[i::3]) * scale for i in range(3)]
    file_hi = [max(coords[i::3]) * scale for i in range(3)]
    lo, hi = _local_bounds(obj)
    want_lo, want_hi = (lo.x, lo.z, -hi.y), (hi.x, hi.z, -lo.y)
    if any(abs(a - b) > tolerance for a, b in zip(file_lo + file_hi, want_lo + want_hi)):
        issues.append(f"file bounds {[round(c, 5) for c in file_lo]}..{[round(c, 5) for c in file_hi]} m, "
                      f"expected {[round(c, 5) for c in want_lo]}..{[round(c, 5) for c in want_hi]}")
    issues += [f"no {layer.decode()[12:]} layer" for layer in (b"LayerElementNormal", b"LayerElementUV")
               if layer not in data]
    if b"LayerElementNormal" in data:
        issues += _normal_issues(data, obj, scale)
    # A material shared by several models (LODs of one asset) has one OO connection per model, so this one is
    # looked up among all of them, not in the one-parent map.
    links = {(c.props[1], c.props[2]) for c in children(children(root, b"Connections")[0], b"C") if c.props[0] == b"OO"}
    in_file = {name(m) for m in children(objects, b"Material") if (m.props[0], model.props[0]) in links}
    in_blender = {s.material.name for s in obj.material_slots if s.material}
    if in_file != in_blender:
        issues.append(f"materials in the file {sorted(in_file)}, in Blender {sorted(in_blender)}")
    return issues
