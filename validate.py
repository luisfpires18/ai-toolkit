"""Technical checks for export meshes and the FBX files made from them.

Each *_issues function returns a list of problems; an empty list passes. Checks read the evaluated mesh (modifiers
applied). Passing says nothing about how an asset looks: visual approval is a separate, human step (README.md).
"""
import hashlib
import math
import re
import struct
from pathlib import Path

import bmesh
import bpy
from mathutils import Vector

from .materials import principled


def _depsgraph():
    return bpy.context.evaluated_depsgraph_get()


def _mesh(obj):
    """Evaluated mesh copy; free it with obj.evaluated_get(depsgraph).to_mesh_clear()."""
    return obj.evaluated_get(_depsgraph()).to_mesh()


def _local_bounds(obj):
    corners = [Vector(c) for c in obj.evaluated_get(_depsgraph()).bound_box]
    return (Vector([min(c[i] for c in corners) for i in range(3)]),
            Vector([max(c[i] for c in corners) for i in range(3)]))


def mesh_issues(obj, closed=True):
    """Topology: open or non-manifold edges (when closed), mixed winding, inside-out normals, loose or duplicate
    vertices, zero-area faces."""
    bm = bmesh.new()
    bm.from_object(obj, _depsgraph())
    try:
        found = {
            "non-manifold or open edges": sum(not e.is_manifold for e in bm.edges) if closed else 0,
            "edges between faces of opposite winding": sum(e.is_manifold and not e.is_contiguous for e in bm.edges),
            "loose vertices": sum(not v.link_faces for v in bm.verts),
            "loose edges": sum(not e.link_faces for e in bm.edges),
            "zero-area faces": sum(f.calc_area() < 1e-12 for f in bm.faces),
            "duplicate vertices": len(bmesh.ops.find_doubles(bm, verts=bm.verts, dist=1e-6)["targetmap"]),
        }
        issues = [f"{n} {what}" for what, n in found.items() if n]
        if closed and bm.faces and bm.calc_volume(signed=True) <= 0:
            issues.append("normals point inward (volume is not positive)")
        return issues
    finally:
        bm.free()


def transform_issues(obj):
    """Rotation, scale and location applied (identity transform, no parent), so engines import what was modelled."""
    issues = [f"parented to {obj.parent.name}"] if obj.parent else []
    matrix = obj.evaluated_get(_depsgraph()).matrix_world
    if matrix.determinant() < 0:
        issues.append("mirrored (negative scale)")
    if matrix.to_quaternion().angle > 1e-5:
        issues.append(f"unapplied rotation of {math.degrees(matrix.to_quaternion().angle):.3f} degrees")
    if (matrix.to_scale() - Vector((1.0, 1.0, 1.0))).length > 1e-5:
        issues.append(f"unapplied scale {tuple(round(s, 5) for s in matrix.to_scale())}")
    if matrix.translation.length > 1e-6:
        issues.append(f"origin at {tuple(round(t, 5) for t in matrix.translation)}, not the world origin")
    return issues


def bounds_issues(obj, lo, hi, tolerance=0.001):
    """Local bounding box must span lo..hi (metres): this pins the dimensions and where the pivot sits."""
    got_lo, got_hi = _local_bounds(obj)
    issues = []
    for label, want, got in (("min", lo, got_lo), ("max", hi, got_hi)):
        for axis, w, g in zip("XYZ", want, got):
            if abs(w - g) > tolerance:
                issues.append(f"bounds {label} {axis} is {g:.4f} m, expected {w:.4f} ± {tolerance} m")
    return issues


def pbr_issues(mat):
    """Physically plausible Principled values (the ones exporters read): metallic 0 or 1, metals at least as bright
    as measured metals, non-metal albedo inside sRGB 30-240 (linear luminance 0.013-0.87), roughness above 0.02."""
    bsdf = principled(mat)
    if bsdf is None:
        return ["no Principled BSDF"]
    r, g, b, _ = bsdf.inputs["Base Color"].default_value
    metallic, roughness = bsdf.inputs["Metallic"].default_value, bsdf.inputs["Roughness"].default_value
    luminance = 0.2126 * r + 0.7152 * g + 0.0722 * b
    issues = []
    if 0.05 < metallic < 0.95:
        issues.append(f"metallic {metallic:.2f}: use 0 or 1")
    elif metallic >= 0.95 and luminance < 0.45:
        issues.append(f"metal base colour luminance {luminance:.3f}: measured metals are 0.45 or more")
    elif metallic <= 0.05 and not 0.013 <= luminance <= 0.87:
        issues.append(f"albedo luminance {luminance:.3f} outside 0.013-0.87")
    if roughness < 0.02:
        issues.append(f"roughness {roughness:.3f}: a perfect mirror")
    return issues


def material_issues(obj, required=()):
    """Every slot holds a material and is used, faces only use existing slots, required names exist, and each
    material passes pbr_issues."""
    slots = [s.material for s in obj.material_slots]
    if not slots:
        return ["no materials"]
    mesh = _mesh(obj)
    used = {p.material_index for p in mesh.polygons}
    obj.evaluated_get(_depsgraph()).to_mesh_clear()
    issues = [f"slot {i} is empty" for i, m in enumerate(slots) if m is None]
    issues += [f"faces use slot {i}, which does not exist" for i in sorted(used) if i >= len(slots)]
    issues += [f"slot {i} ({slots[i].name if slots[i] else 'empty'}) is unused"
               for i in range(len(slots)) if i not in used]
    names = {m.name for m in slots if m}
    issues += [f"missing material {name}" for name in required if name not in names]
    issues += [f"{m.name}: {problem}" for m in dict.fromkeys(m for m in slots if m) for problem in pbr_issues(m)]
    return issues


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
    from .uv import uv_bounds  # local: uv imports nothing from validate, this keeps it that way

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
    from .uv import texel_density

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


def _read_image(path, color_space=None):
    """(image, pixels) for a file on disk. Data maps must be read as Non-Color or Blender converts the values."""
    image = bpy.data.images.load(str(path), check_existing=False)
    if color_space:
        image.colorspace_settings.name = color_space
    return image, list(image.pixels)


def texture_issues(path, size=None, color_space="Non-Color", allow_flat=False):
    """A texture file an engine can use: it exists, is square and a power of two, matches `size` when given,
    carries values in 0..1, and is not a single flat colour unless that is expected."""
    path = Path(path)
    if not path.exists():
        return [f"{path.name} does not exist"]
    image, pixels = _read_image(path, color_space)
    try:
        width, height = image.size
        issues = []
        if width != height:
            issues.append(f"{path.name} is {width} by {height}, not square")
        if width & (width - 1) or width == 0:
            issues.append(f"{path.name} is {width} px, not a power of two")
        if size is not None and width != size:
            issues.append(f"{path.name} is {width} px, expected {size}")
        if not pixels:
            return issues + [f"{path.name} has no pixels"]
        channels = [pixels[i::4] for i in range(3)]
        if min(min(c) for c in channels) < -1e-4 or max(max(c) for c in channels) > 1 + 1e-4:
            issues.append(f"{path.name} has values outside 0..1")
        if not allow_flat and max(max(c) - min(c) for c in channels) < 1e-4:
            issues.append(f"{path.name} is one flat colour, so nothing was baked into it")
        return issues
    finally:
        bpy.data.images.remove(image)


MAX_OFF_LENGTH = 0.02   # share of *smooth* pixels that may fall outside unit length
MAX_EDGE_SHARE = 0.5    # above this, neighbouring pixels disagree everywhere and it is not a normal map
EDGE_ANGLE = 20.0       # degrees between neighbouring normals that marks a pixel as sitting on an edge
MIN_MEDIAN_Z = 0.5      # a tangent-space map faces out of the surface; see normal_map_issues


def _uv_coverage(obj, width, height):
    """The set of pixels the UVs actually cover, by filling each UV triangle.

    Outside them a bake holds margin bleed: colours dilated outward so a filtered sample at an
    island's edge does not pick up the background. Where two islands' bleeds meet, the values blend
    into vectors that are nobody's normal, and no renderer ever samples them. Judging them tells you
    nothing about the asset, so the checks are confined to what the mesh uses."""
    covered = set()
    for _face, triangle in _uv_triangles(obj):
        points = [(u * width, v * height) for u, v in triangle]
        lowest, highest = min(p[1] for p in points), max(p[1] for p in points)
        for y in range(max(0, int(lowest)), min(height, int(highest) + 1)):
            centre = y + 0.5
            crossings = []
            for i in range(3):
                (x0, y0), (x1, y1) = points[i], points[(i + 1) % 3]
                if (y0 <= centre < y1) or (y1 <= centre < y0):
                    crossings.append(x0 + (centre - y0) * (x1 - x0) / (y1 - y0))
            if len(crossings) < 2:
                continue
            for x in range(max(0, int(min(crossings))), min(width, int(max(crossings)) + 1)):
                covered.add((x, y))
    return covered


def normal_map_issues(path, reference=None, size=None, obj=None):
    """A tangent-space normal map: vectors of unit length pointing out of the surface (+Z), stored as linear data.

    Orientation cannot be judged from an arbitrary map: both the OpenGL and the DirectX convention produce
    plausible images whose mean is near (0.5, 0.5, 1), and where a given asset's islands sit in the square says
    nothing about which way its green channel runs. `reference` is therefore for comparing **two bakes of the
    same shape**: the committed dome fixture against a fresh bake of that dome, which is what proves the
    toolkit's bake still produces OpenGL maps. Passing an unrelated asset's map against the dome compares two
    different shapes and means nothing, so an asset's own maps are checked without a reference.
    """
    issues = texture_issues(path, size=size, color_space="Non-Color")
    if any("does not exist" in issue for issue in issues):
        return issues
    image, pixels = _read_image(path, "Non-Color")
    try:
        width, height = image.size

        def vector(x, y):
            """The normal at a pixel, or None where the bake never wrote one and the pixel stayed black."""
            i = (y * width + x) * 4
            if pixels[i] + pixels[i + 1] + pixels[i + 2] <= 0.01:
                return None
            return (pixels[i] * 2 - 1, pixels[i + 1] * 2 - 1, pixels[i + 2] * 2 - 1)

        # A pixel whose neighbours point in a very different direction sits on an edge in the map, where the
        # value is a blend of two directions and is legitimately *shorter* than either. It can never be longer:
        # a blend of unit vectors has length at most one. So edge pixels keep a bound of their own, the ceiling
        # of the same band, while the full rule stays on every other pixel.
        limit = math.cos(math.radians(EDGE_ANGLE))
        covered = _uv_coverage(obj, width, height) if obj is not None else None
        inside, smooth, edge_lengths = [], [], []
        for y in range(height):
            for x in range(width):
                if covered is not None and (x, y) not in covered:
                    continue
                here = vector(x, y)
                if here is None:
                    continue
                inside.append(here)
                length = math.sqrt(sum(c * c for c in here)) or 1e-12
                neighbours = [vector(nx, ny) for nx, ny in
                              ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1))
                              if 0 <= nx < width and 0 <= ny < height]
                steep = False
                for other in neighbours:
                    if other is None:
                        continue
                    span = math.sqrt(sum(c * c for c in other)) or 1e-12
                    if sum(a * b for a, b in zip(here, other)) / (length * span) < limit:
                        steep = True
                        break
                if steep:
                    edge_lengths.append(length)
                else:
                    smooth.append(length)
        if not inside:
            return issues + [f"{Path(path).name} is empty"]

        off = sum(not 0.9 <= length <= 1.1 for length in smooth)
        if smooth and off > len(smooth) * MAX_OFF_LENGTH:
            issues.append(f"{off} of {len(smooth)} normals away from an edge are not unit length, "
                          f"so this is not a normal map")
        over = sum(length > 1.1 for length in edge_lengths)
        if edge_lengths and over > len(edge_lengths) * MAX_OFF_LENGTH:
            issues.append(f"{over} of {len(edge_lengths)} normals on an edge are longer than unit length, "
                          f"which no blend of normals can be, so this is not a normal map")
        if len(edge_lengths) > len(inside) * MAX_EDGE_SHARE:
            issues.append(f"{len(edge_lengths)} of {len(inside)} pixels disagree with their neighbours by more "
                          f"than {EDGE_ANGLE:.0f} degrees, so this is not a normal map")
        # Counting the normals that point inward is the wrong question: a groove wall or a bevel stands near
        # vertical, where z is about zero and noise decides its sign, so a perfectly good map of carved
        # geometry has plenty. What a tangent-space map cannot have is a surface facing inward *overall*.
        # Measured on this toolkit's own output: a carved bracket's median z is 1.000 with 18.6 per cent of its
        # normals below zero, the same map with z inverted is -1.000, and random noise is -0.012.
        middle = sorted(z for _, _, z in inside)[len(inside) // 2]
        if middle < MIN_MEDIAN_Z:
            issues.append(f"the median normal leans {middle:+.2f} out of the surface; a tangent-space map "
                          f"faces outward, so this is inverted, object-space, or not a normal map")
        if reference is not None:
            issues += _orientation_issues(path, reference)
        return issues
    finally:
        bpy.data.images.remove(image)


def _green_gradient(path):
    """Sum of (green above the middle) minus (green below it), over pixels that carry a normal.

    On the toolkit's dome fixture the upper half of the dome tilts one way and the lower half the other, so the
    sign of this figure is the green channel's direction: positive for OpenGL (+Y up), negative for DirectX.
    """
    image, pixels = _read_image(path, "Non-Color")
    try:
        width, height = image.size
        total = 0.0
        for y in range(height):
            for x in range(width):
                i = (y * width + x) * 4
                flat = abs(pixels[i] - 0.5) < 0.02 and abs(pixels[i + 1] - 0.5) < 0.02
                unwritten = pixels[i] + pixels[i + 1] + pixels[i + 2] < 0.01
                if flat or unwritten:
                    continue  # no tilt to read here
                total += (pixels[i + 1] - 0.5) * (1 if y > height / 2 else -1)
        return total
    finally:
        bpy.data.images.remove(image)


def _orientation_issues(path, reference):
    """Compare a map's green direction with a fixture whose convention is known."""
    if not Path(reference).exists():
        return [f"reference fixture {Path(reference).name} is missing, so the convention cannot be judged"]
    wanted = _green_gradient(reference)
    found = _green_gradient(path)
    if abs(wanted) < 1e-6:
        return [f"reference fixture {Path(reference).name} carries no green gradient to compare against"]
    if found * wanted < 0:
        return [f"{Path(path).name} has its green channel inverted against {Path(reference).name}: "
                f"a DirectX normal map where an OpenGL one is wanted, or the reverse"]
    return []


def manifest_issues(path):
    """A manifest that matches what is on disk: the schema is known, every file it lists exists, and every
    texture's hash still matches. An index is checked against the per-asset files it names."""
    from . import manifest

    path = Path(path)
    if not path.exists():
        return [f"{path.name} does not exist"]
    try:
        data = manifest.read(path)
    except ValueError as error:
        return [f"{path.name} is not valid JSON: {error}"]
    if data.get("schema") != manifest.SCHEMA:
        return [f"{path.name} is schema {data.get('schema')}, this toolkit writes {manifest.SCHEMA}"]

    issues = []
    if "assets" in data:  # a folder index
        for asset_id, entry in data["assets"].items():
            for key in ("mesh", "manifest"):
                if not entry.get(key):
                    issues.append(f"{asset_id} has no {key} in the index")
                elif not (path.parent / entry[key]).exists():
                    issues.append(f"{asset_id}: {entry[key]} is in the index but not on disk")
            record = path.parent / entry.get("manifest", "")
            if record.exists():
                asset = manifest.read(record)
                if asset.get("asset_id") != asset_id:
                    issues.append(f"{record.name} is for {asset.get('asset_id')}, indexed as {asset_id}")
                if entry.get("triangles") != asset.get("mesh", {}).get("triangles"):
                    issues.append(f"{asset_id}: the index says {entry.get('triangles')} triangles, "
                                  f"{record.name} says {asset.get('mesh', {}).get('triangles')}")
        return issues

    for key in ("asset_id", "mesh", "materials", "provenance"):
        if key not in data:
            issues.append(f"{path.name} has no {key}")
    mesh_file = data.get("mesh", {}).get("file")
    if mesh_file and not (path.parent / mesh_file).exists():
        issues.append(f"{mesh_file} is in the manifest but not on disk")
    listed = set()
    for texture in data.get("textures", []):
        listed.add(texture.get("file"))
        file = path.parent / texture["file"]
        if not file.exists():
            issues.append(f"{texture['file']} is in the manifest but not on disk")
        elif texture.get("sha256") and manifest.digest(file) != texture["sha256"]:
            issues.append(f"{texture['file']} has changed since the manifest was written")
    for material in data.get("materials", []):
        for kind, file in material.get("maps", {}).items():
            if file not in listed:
                issues.append(f"{material.get('name')} uses {file} for {kind}, which the textures list omits")
    if "rig" in data:
        issues += _rig_entry_issues(data["rig"])
    if "lods" in data:
        issues += _lod_entry_issues(data["lods"])
    if "budget" in data:
        issues += _budget_entry_issues(data["budget"])
    if "engines" in data:
        issues += _engine_entry_issues(data["engines"], path.parent)
    return issues


def _budget_entry_issues(entry):
    """The types validate.budget writes."""
    if not isinstance(entry, dict):
        return ["budget is not an object"]
    issues = []
    for key in ("triangles", "draw_calls"):
        if not isinstance(entry.get(key), int) or isinstance(entry.get(key), bool) or entry[key] < 0:
            issues.append(f"budget {key} is not a whole number")
    for key in ("texture_mib_uncompressed", "texture_mib_compressed"):
        if not _number(entry.get(key)) or entry[key] < 0:
            issues.append(f"budget {key} is not a size")
    return issues


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _lod_entry_issues(lods):
    """The types manifest.lod_entry writes, and a chain that gets lighter and smaller on screen."""
    if not isinstance(lods, list) or not lods:
        return ["lods is not a non-empty list"]
    issues = []
    first = lods[0].get("name", "") if isinstance(lods[0], dict) else ""
    base = first[:-len("_LOD0")] if isinstance(first, str) and first.endswith("_LOD0") else None
    for i, entry in enumerate(lods):
        if not isinstance(entry, dict) or base is None or entry.get("name") != f"{base}_LOD{i}":
            issues.append(f"lods[{i}] is not named {base or '<base>'}_LOD{i}")
            continue
        if not isinstance(entry.get("triangles"), int) or isinstance(entry.get("triangles"), bool)                 or entry["triangles"] < 1:
            issues.append(f"{entry['name']} triangles is not a positive whole number")
        if not _number(entry.get("deviation")) or entry["deviation"] < 0:
            issues.append(f"{entry['name']} deviation is not a distance")
        if not _number(entry.get("screen_height")) or not 0 < entry["screen_height"] <= 1:
            issues.append(f"{entry['name']} screen_height is not in (0, 1]")
    if not issues:
        for a, b in zip(lods, lods[1:]):
            if b["triangles"] >= a["triangles"] or b["screen_height"] >= a["screen_height"]:
                issues.append(f"{b['name']} is not lighter and smaller on screen than {a['name']}")
    return issues


def _rig_entry_issues(rig):
    """The types manifest.rig_entry writes."""
    if not isinstance(rig, dict):
        return ["rig is not an object"]
    issues = []
    if not isinstance(rig.get("bones"), int) or isinstance(rig.get("bones"), bool) or rig.get("bones", 0) < 1:
        issues.append("rig bones is not a positive whole number")
    if not isinstance(rig.get("root"), str) or not rig.get("root"):
        issues.append("rig root is not a bone name")
    if not re.fullmatch(r"[0-9a-f]{64}", str(rig.get("skeleton_sha256", ""))):
        issues.append("rig skeleton_sha256 is not a SHA-256 digest")
    clips = rig.get("clips")
    if not isinstance(clips, list):
        return issues + ["rig clips is not a list"]
    for i, c in enumerate(clips):
        frames = c.get("frames") if isinstance(c, dict) else None
        if not isinstance(c, dict) or not isinstance(c.get("name"), str) or not c.get("name"):
            issues.append(f"rig clip {i} has no name")
            continue
        if not (isinstance(frames, list) and len(frames) == 2 and all(isinstance(f, int) for f in frames)
                and frames[0] < frames[1]):
            issues.append(f"rig clip {c['name']} frames are not [start, end] whole numbers with start < end")
        if not isinstance(c.get("fps"), (int, float)) or isinstance(c.get("fps"), bool) or c.get("fps", 0) <= 0:
            issues.append(f"rig clip {c['name']} fps is not a positive number")
        if not isinstance(c.get("loop"), bool):
            issues.append(f"rig clip {c['name']} loop is not true or false")
    return issues


def urp_issues(data):
    """What Unity URP Lit would make of this asset's maps, judged in Blender against URP's documented rules.

    This reads the manifest, not Unity: it cannot prove how the editor behaves, only that the maps are the kind
    URP can take and that each is declared the way it has to be imported. A map URP Lit has no slot for is
    reported as unconsumed, which is not a fault in the asset but a gap the game would have to close.
    """
    from . import manifest

    issues = []
    for texture in data.get("textures", []):
        kind = texture.get("map")
        wanted = manifest.UNITY_IMPORT.get(kind)
        if wanted is None:
            issues.append(f"{texture.get('file')}: {kind} is not a map this toolkit knows how to import")
            continue
        srgb = texture.get("color_space") == "sRGB"
        if srgb != wanted["sRGBTexture"]:
            issues.append(f"{texture.get('file')}: written as {texture.get('color_space')}, but URP needs "
                          f"sRGBTexture {wanted['sRGBTexture']} for a {kind} map")
        if texture.get("unity") != wanted:
            issues.append(f"{texture.get('file')}: the manifest's Unity settings {texture.get('unity')} are not "
                          f"the ones a {kind} map needs, {wanted}")
    if any(t.get("map") == "roughness" for t in data.get("textures", [])) and \
            not any(t.get("map") == "metallic_smoothness" for t in data.get("textures", [])):
        issues.append("a roughness map alone has no URP slot: pack it with metallic into _MetallicGlossMap, "
                      "where smoothness lives in the alpha")
    return issues


def urp_unconsumed(data):
    """Maps this asset carries that URP Lit has no slot for, each with why it is still worth having.

    Not a fault: a roughness or metallic map is what the packed `_MetallicGlossMap` is made from, and an
    occlusion map waits for a material that has the slot. It is reported so the gap stays visible.
    """
    from . import manifest

    return [f"{texture.get('file')} ({texture.get('map')}) has no URP Lit slot"
            for texture in data.get("textures", []) if texture.get("map") not in manifest.URP_SLOTS]


def shell_count(obj):
    """How many separate pieces of surface the mesh is in. A row of rivets is many; a carved plate should be one."""
    bm = bmesh.new()
    bm.from_object(obj, _depsgraph())
    try:
        seen, shells = set(), 0
        for face in bm.faces:
            if face.index in seen:
                continue
            shells += 1
            queue = [face]
            seen.add(face.index)
            while queue:  # walk the faces reachable across shared edges
                current = queue.pop()
                for edge in current.edges:
                    for linked in edge.link_faces:
                        if linked.index not in seen:
                            seen.add(linked.index)
                            queue.append(linked)
        return shells
    finally:
        bm.free()


def shell_issues(obj, expected=None):
    """How many pieces the mesh is in, against what the build expects. A carve that splits a part in two, or
    leaves a crumb behind, shows up here and nowhere else."""
    count = shell_count(obj)
    if expected is None:
        return []
    return [] if count == expected else [f"{count} separate pieces, expected {expected}"]


def interior_face_issues(obj):
    """Faces sealed inside the mesh, the classic leftover of a boolean or of welding two solids together.

    An interior face is one whose every edge has more than two faces on it: the surface closes over itself there.
    Nothing outside can see it, it renders as nothing, and it breaks an engine's normals and lightmaps.
    """
    bm = bmesh.new()
    bm.from_object(obj, _depsgraph())
    try:
        interior = [face for face in bm.faces
                    if face.edges and all(len(edge.link_faces) > 2 for edge in face.edges)]
        return [f"{len(interior)} faces are sealed inside the mesh"] if interior else []
    finally:
        bm.free()


def ngon_issues(obj, max_sides=4):
    """Polygons with more sides than an engine or a bevel copes with. A boolean leaves them routinely."""
    mesh = _mesh(obj)
    try:
        ngons = [p.index for p in mesh.polygons if len(p.vertices) > max_sides]
        if not ngons:
            return []
        worst = max(len(mesh.polygons[i].vertices) for i in ngons)
        return [f"{len(ngons)} polygons have more than {max_sides} sides, the largest {worst}"]
    finally:
        obj.evaluated_get(_depsgraph()).to_mesh_clear()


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
        from .uv import texel_density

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


def bone_issues(arm, max_bones=None, max_depth=None, tolerance=1e-4):
    """Skeleton rules an engine import depends on: one root; names without spaces, '|' or non-ASCII characters;
    every .L bone with a .R twin mirrored across X (and the reverse); deform bones under deform parents; at least
    one deform bone, at most max_bones of them, chains at most max_depth bones deep; applied armature transforms."""
    if arm.type != "ARMATURE":
        return [f"{arm.name} is a {arm.type}, not an armature"]
    bones = arm.data.bones
    issues = []
    roots = [b.name for b in bones if not b.parent]
    if len(roots) != 1:
        issues.append(f"{len(roots)} root bones {roots}, expected one")
    bad = [b.name for b in bones if " " in b.name or "|" in b.name or not b.name.isascii()]
    if bad:
        issues.append(f"bone names with spaces, '|' or non-ASCII characters: {bad}")
    for b in bones:
        for side, other in ((".L", ".R"), (".R", ".L")):
            if not b.name.endswith(side):
                continue
            twin = bones.get(b.name[:-2] + other)
            if twin is None:
                issues.append(f"{b.name} has no {other} twin")
            elif side == ".L":
                mirrored = Vector((-b.head_local.x, b.head_local.y, b.head_local.z))
                if (twin.head_local - mirrored).length > tolerance:
                    issues.append(f"{twin.name}'s head is not the mirror of {b.name}'s across X")
    loose = [b.name for b in bones if b.use_deform and b.parent and not b.parent.use_deform]
    if loose:
        issues.append(f"deform bones under non-deform parents: {loose}")
    deform = [b for b in bones if b.use_deform]
    if not deform:
        issues.append("no deform bones")
    if max_bones is not None and len(deform) > max_bones:
        issues.append(f"{len(deform)} deform bones, over the budget of {max_bones}")
    depth = max((len(b.parent_recursive) + 1 for b in bones), default=0)
    if max_depth is not None and depth > max_depth:
        issues.append(f"a chain {depth} bones deep, over the limit of {max_depth}")
    return issues + [f"armature {t}" for t in transform_issues(arm)]


def skin_issues(mesh, arm, max_influences=4, tolerance=1e-3):
    """Skinning rules: exactly one Armature modifier, targeting arm; the mesh parented to arm; every vertex weighted,
    its weights summing to 1 within tolerance, on at most max_influences bones; no vertex group named after a missing
    or non-deform bone; no deform bone that moves no vertex."""
    modifiers = [m for m in mesh.modifiers if m.type == "ARMATURE"]
    if not modifiers:
        return [f"{mesh.name} has no Armature modifier"]
    issues = []
    if len(modifiers) > 1:
        issues.append(f"{len(modifiers)} Armature modifiers, expected one")
    if modifiers[0].object != arm:
        target = modifiers[0].object.name if modifiers[0].object else "nothing"
        issues.append(f"the Armature modifier targets {target}, not {arm.name}")
    if mesh.parent != arm:
        issues.append(f"{mesh.name} is not parented to {arm.name}")
    bones = arm.data.bones
    deform = {b.name for b in bones if b.use_deform}
    groups = {g.index: g.name for g in mesh.vertex_groups}
    missing = sorted(n for n in groups.values() if n not in bones)
    if missing:
        issues.append(f"vertex groups named after no bone: {missing}")
    static = sorted(n for n in groups.values() if n in bones and n not in deform)
    if static:
        issues.append(f"vertex groups for non-deform bones: {static}")
    unweighted = unsummed = crowded = 0
    used = set()
    for v in mesh.data.vertices:
        weights = [(groups[g.group], g.weight) for g in v.groups if groups[g.group] in deform and g.weight > 0]
        used.update(n for n, _ in weights)
        total = sum(w for _, w in weights)
        unweighted += not weights
        unsummed += bool(weights) and abs(total - 1.0) > tolerance
        crowded += len(weights) > max_influences
    for n, what in ((unweighted, "with no weight"), (unsummed, f"whose weights do not sum to 1 (within {tolerance})"),
                    (crowded, f"on more than {max_influences} bones")):
        if n:
            issues.append(f"{n} vertices {what}")
    idle = sorted(deform - used)
    if idle:
        issues.append(f"deform bones that move no vertex: {idle}")
    return issues


def _pose_distance(first, second):
    return max(((Vector(a) - Vector(b)).length for bone in first for a, b in zip(first[bone], second[bone])),
               default=0.0)


def clip_issues(arm, action, tolerance=1e-4):
    """A clip an engine imports as meant: on one of arm's NLA tracks, a name without '|' or edge spaces and used
    once, at least two whole frames, curves only for arm's pose bones, no key outside the range, and, for a loop
    clip (woo_loop), the same pose on its first and last frame within tolerance (bone heads and tails, metres)."""
    from . import anim

    issues = []
    clips = anim.clips(arm)
    if action not in clips:
        issues.append(f"{action.name} is not on one of {arm.name}'s NLA tracks")
    name = action.name
    if not name or "|" in name or name != name.strip():
        issues.append(f"clip name {name!r} is empty, has '|' or starts or ends with a space")
    if clips.count(action) > 1:
        issues.append(f"{name} is on {clips.count(action)} NLA strips")
    start, end = action.frame_range
    if start != int(start) or end != int(end):
        issues.append(f"{name}'s frame range {start}..{end} is not whole frames")
    if end - start < 1:
        issues.append(f"{name} has fewer than two frames")
    curves = anim.fcurves(action)
    if not curves:
        issues.append(f"{name} has no curves")
    for curve in curves:
        bone = anim.bone_path(curve.data_path)
        if bone is None:
            issues.append(f"{name} animates {curve.data_path}, which is not a pose-bone transform")
        elif bone not in arm.pose.bones:
            issues.append(f"{name} animates bone {bone!r}, which {arm.name} does not have")
        outside = [p.co.x for p in curve.keyframe_points if not start - 1e-6 <= p.co.x <= end + 1e-6]
        if outside:
            issues.append(f"{name}: {curve.data_path}[{curve.array_index}] has keys outside {start:g}..{end:g}: "
                          f"{outside}")
    if action.get("woo_loop") and end > start:
        gap = _pose_distance(anim.pose_at(arm, action, start), anim.pose_at(arm, action, end))
        if gap > tolerance:
            issues.append(f"loop clip {name} ends {gap:.5f} m away from its first pose")
    return issues


def _base(name):
    """An object or action name without the .001 suffix Blender adds on a clash."""
    return re.sub(r"\.\d{3}$", "", name)


def fbx_rig_issues(path, arm, meshes, frame_step=1, tolerance=1e-4):
    """Import a rig FBX and compare it with arm, meshes and arm's clips: bone names, parents
    and rest heads (tails are not stored for leaf bones), every clip as <armature>|<clip> with the same frame range,
    and every mesh's deformed vertices at every frame_step-th frame of every clip, including the last.
    Everything imported is removed afterwards, and the selection, active object and frame are restored."""
    from . import anim

    bpy.context.view_layer.update()  # matrix_world lags a transform set since the last update
    clips = anim.clips(arm)
    bones = {b.name: (b.parent.name if b.parent else None, arm.matrix_world @ b.head_local) for b in arm.data.bones}
    wanted = {c.name: (tuple(int(f) for f in c.frame_range), anim.frames(c, frame_step)) for c in clips}
    source = {(m.name, c.name): anim.deformed(m, arm, c, wanted[c.name][1]) for m in meshes for c in clips}
    kinds = ("objects", "meshes", "armatures", "actions", "materials", "images")
    before = {kind: set(getattr(bpy.data, kind)) for kind in kinds}
    # Imported into the current scene: the importer switches the new armature to edit mode through the window's
    # view layer, which a temp_override to a scratch scene does not reach. Everything new is removed afterwards.
    scene, view_layer = bpy.context.scene, bpy.context.view_layer
    state = (view_layer.objects.active, list(bpy.context.selected_objects), scene.frame_current)
    issues = []
    try:
        bpy.ops.import_scene.fbx(filepath=str(path), automatic_bone_orientation=False)
        new = [o for o in scene.objects if o not in before["objects"]]
        armatures = [o for o in new if o.type == "ARMATURE"]
        if len(armatures) != 1:
            return [f"{Path(path).name} holds {len(armatures)} armatures, expected one"]
        imported = armatures[0]
        got = {b.name: (b.parent.name if b.parent else None, imported.matrix_world @ b.head_local)
               for b in imported.data.bones}
        for name in sorted(set(bones) ^ set(got)):
            issues.append(f"bone {name} is {'missing from' if name in bones else 'only in'} the FBX")
        for name in sorted(set(bones) & set(got)):
            if bones[name][0] != got[name][0]:
                issues.append(f"bone {name}'s parent is {got[name][0]} in the FBX, {bones[name][0]} here")
            if (bones[name][1] - got[name][1]).length > tolerance:
                issues.append(f"bone {name}'s rest head moved {(bones[name][1] - got[name][1]).length:.5f} m")
        # The importer names each clip <armature object>|<clip>, after its own copy (Rig.001 while Rig exists).
        actions = {a.name.split("|", 1)[1]: a for a in bpy.data.actions if a not in before["actions"]
                   and "|" in a.name and _base(a.name.split("|", 1)[0]) == arm.name}
        objects = {_base(o.name): o for o in new if o.type == "MESH"}
        for clip_name, (frame_range, frames) in wanted.items():
            action = actions.get(clip_name)
            if action is None:
                issues.append(f"clip {clip_name} is not in the FBX (as {arm.name}|{clip_name})")
                continue
            if tuple(int(round(f)) for f in action.frame_range) != frame_range:
                issues.append(f"clip {clip_name} spans {tuple(action.frame_range)} in the FBX, {frame_range} here")
                continue
            for mesh in meshes:
                copy = objects.get(mesh.name)
                if copy is None:
                    issues.append(f"mesh {mesh.name} is not in the FBX")
                    continue
                for frame, want, have in zip(frames, source[(mesh.name, clip_name)],
                                             anim.deformed(copy, imported, action, frames)):
                    if len(want) != len(have):
                        issues.append(f"{mesh.name} has {len(have)} vertices in the FBX, {len(want)} here")
                        break
                    gap = max((Vector(a) - Vector(b)).length for a, b in zip(want, have))
                    if gap > tolerance:
                        issues.append(f"{mesh.name} in {clip_name} at frame {frame} is {gap:.5f} m off")
                        break
        for name in sorted(set(objects) - {m.name for m in meshes}):
            issues.append(f"mesh {name} is only in the FBX")
    finally:
        for kind in kinds:
            collection = getattr(bpy.data, kind)
            for block in [b for b in collection if b not in before[kind]]:
                collection.remove(block)
        for o in bpy.context.selected_objects:
            o.select_set(False)
        for o in state[1]:
            o.select_set(True)
        view_layer.objects.active = state[0]
        scene.frame_set(state[2])
    return issues


def rig_report(arm, meshes, max_bones=None, max_depth=None, max_influences=4, closed=True, tolerance=1e-4):
    """Every rig check in one dict {check: [issues]}, read by passed(): bone_issues; for each mesh mesh_issues,
    skin_issues and its world transform (parented to arm, but otherwise applied); clip_issues for each clip."""
    from . import anim

    report = {"bones": bone_issues(arm, max_bones, max_depth)}
    for mesh in meshes:
        report[f"{mesh.name}: mesh"] = mesh_issues(mesh, closed)
        report[f"{mesh.name}: skin"] = skin_issues(mesh, arm, max_influences)
        report[f"{mesh.name}: transforms"] = [i for i in transform_issues(mesh) if i != f"parented to {arm.name}"]
    for action in anim.clips(arm):
        report[f"clip {action.name}"] = clip_issues(arm, action, tolerance)
    return report


def triangle_count(obj):
    mesh = _mesh(obj)
    mesh.calc_loop_triangles()
    count = len(mesh.loop_triangles)
    obj.evaluated_get(_depsgraph()).to_mesh_clear()
    return count


def budget_issues(obj, max_triangles):
    count = triangle_count(obj)
    return [f"{count} triangles, budget {max_triangles}"] if count > max_triangles else []


def fingerprint(obj, decimals=5):
    """SHA-256 of the evaluated mesh: vertex positions rounded to decimals, faces and material indices.
    Equal across runs when the build is reproducible (FBX and .blend bytes are not: they hold timestamps)."""
    mesh = _mesh(obj)
    digest = hashlib.sha256()
    for v in mesh.vertices:
        digest.update(" ".join(f"{round(c, decimals) + 0.0:.{decimals}f}" for c in v.co).encode())
    for p in mesh.polygons:
        digest.update(f"{p.material_index}:{tuple(p.vertices)}".encode())
    obj.evaluated_get(_depsgraph()).to_mesh_clear()
    return digest.hexdigest()


def stats(obj):
    """Facts for reports: triangles, vertices, bounds, dimensions, materials and fingerprint."""
    lo, hi = _local_bounds(obj)
    mesh = _mesh(obj)
    vertices = len(mesh.vertices)
    obj.evaluated_get(_depsgraph()).to_mesh_clear()
    return {"triangles": triangle_count(obj), "vertices": vertices,
            "bounds": [[round(c, 5) for c in lo], [round(c, 5) for c in hi]],
            "dimensions": [round(c, 5) for c in hi - lo],
            "materials": [s.material.name for s in obj.material_slots if s.material],
            "fingerprint": fingerprint(obj)}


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


def asset_report(obj, bounds=None, tolerance=0.001, materials=(), max_triangles=None, closed=True,
                 shells=None, interior_faces=True, self_intersection=False, max_ngon=None,
                 intersection_limit=DEFAULT_INTERSECTION_LIMIT):
    """Every mesh check in one dict {check: [issues]}; see passed().

    The geometry checks Phase 3 added are opt-in to different degrees, because what counts as a fault depends on
    what the asset is:

    - `interior_faces` is on, since a face sealed inside a mesh is wrong whatever the asset.
    - `shells` takes the number of pieces the build expects, and is skipped when it is not given: a row of
      rivets is many pieces on purpose.
    - `self_intersection` is **off** by default. It is right for a carved solid and wrong for an asset built
      from parts that overlap where they join: the v0.1 hammer reports 178 crossing pairs because its head
      surrounds its handle. Turning it on is the build saying it made one solid, not several pushed together.
    - `max_ngon` is skipped unless given, since an n-gon is a problem for some engines and not others.
    """
    report = {"mesh": mesh_issues(obj, closed), "transforms": transform_issues(obj),
              "materials": material_issues(obj, materials), "uvs": uv_issues(obj)}
    if bounds:
        report["bounds"] = bounds_issues(obj, *bounds, tolerance)
    if max_triangles:
        report["triangles"] = budget_issues(obj, max_triangles)
    if interior_faces:
        report["interior_faces"] = interior_face_issues(obj)
    if shells is not None:
        report["shells"] = shell_issues(obj, shells)
    if self_intersection:
        report["self_intersection"] = self_intersection_issues(obj, limit=intersection_limit)
    if max_ngon is not None:
        report["ngons"] = ngon_issues(obj, max_ngon)
    return report


def passed(report):
    return not any(report.values())


def lod_issues(lods, max_deviation, max_normal_angle=20.0, tolerance=0.1):
    """A LOD chain from lod.lod_chain, LOD0 first, each LOD checked against LOD0: names <base>_LOD<n> in order;
    mesh_issues; triangles at most tolerance above the ratio's target and fewer than the LOD before; shape deviation
    within max_deviation metres; normal deviation (95th percentile) within max_normal_angle degrees; every material
    slot kept and, if LOD0's faces use it, still used; every UV layer kept, passing uv_issues where LOD0 does."""
    from . import lod as lod_module

    if not lods:
        return ["no LODs"]
    first = lods[0]
    base = first.name[:-len("_LOD0")] if first.name.endswith("_LOD0") else None
    issues = [] if base else [f"{first.name} is not named <base>_LOD0"]
    triangles = [triangle_count(o) for o in lods]
    slots = [s.material.name if s.material else None for s in first.material_slots]
    used = {p.material_index for p in first.data.polygons}
    layers = [layer.name for layer in first.data.uv_layers]
    uvs_clean = layers and not uv_issues(first)
    for i, obj in enumerate(lods[1:], start=1):
        label = obj.name
        if base and obj.name != f"{base}_LOD{i}":
            issues.append(f"{obj.name} should be named {base}_LOD{i}")
        issues += [f"{label}: {issue}" for issue in mesh_issues(obj)]
        ratio = obj.get(lod_module.RATIO)
        if not _number(ratio) or not 0 < ratio < 1:
            issues.append(f"{label}: no valid {lod_module.RATIO} (a ratio in (0, 1)), so its triangle target is unknown")
        elif triangles[i] > triangles[0] * ratio * (1 + tolerance):
            issues.append(f"{label}: {triangles[i]} triangles, over {ratio:g} of LOD0's {triangles[0]} by more than "
                          f"{tolerance:.0%}")
        if triangles[i] >= triangles[i - 1]:
            issues.append(f"{label}: {triangles[i]} triangles, not fewer than the {triangles[i - 1]} before it")
        gap = lod_module.deviation(first, obj)
        if gap > max_deviation:
            issues.append(f"{label}: surface deviates {gap * 1000:.2f} mm from LOD0, over {max_deviation * 1000:.2f}")
        angle = lod_module.normal_deviation(first, obj)
        if angle > max_normal_angle:
            issues.append(f"{label}: normals deviate {angle:.1f} degrees (95th percentile), over {max_normal_angle:g}")
        mine = [s.material.name if s.material else None for s in obj.material_slots]
        if mine != slots:
            issues.append(f"{label}: material slots {mine}, LOD0 has {slots}")
        else:
            lost = sorted(slots[k] or str(k) for k in used - {p.material_index for p in obj.data.polygons})
            if lost:
                issues.append(f"{label}: no face uses {lost} any more")
        if [layer.name for layer in obj.data.uv_layers] != layers:
            issues.append(f"{label}: UV layers {[layer.name for layer in obj.data.uv_layers]}, LOD0 has {layers}")
        elif uvs_clean:
            issues += [f"{label}: {issue}" for issue in uv_issues(obj)]
    return issues


def triangle_quality_issues(obj, min_angle=1.0):
    """Polygons that are not triangles, and triangles with an inner angle under min_angle degrees: slivers shade
    badly and cost rasterisation for no visible area. Reads the evaluated mesh."""
    mesh = _mesh(obj)
    try:
        mesh.calc_loop_triangles()
        polygons = sum(len(p.vertices) != 3 for p in mesh.polygons)
        slivers = 0
        for tri in mesh.loop_triangles:
            a, b, c = (mesh.vertices[i].co for i in tri.vertices)
            angles = []
            for p, q, r in ((a, b, c), (b, c, a), (c, a, b)):
                u, v = q - p, r - p
                angles.append(math.degrees(u.angle(v, 0.0)) if u.length and v.length else 0.0)
            slivers += min(angles) < min_angle
    finally:
        obj.evaluated_get(_depsgraph()).to_mesh_clear()
    issues = [f"{polygons} polygons are not triangles"] if polygons else []
    return issues + ([f"{slivers} triangles have an angle under {min_angle:g} degrees"] if slivers else [])


def draw_calls(objects):
    """Draw calls an engine issues for the objects, one per material each object's faces use (an object whose
    faces use no material slot counts one). Batching objects that share materials lowers it."""
    total = 0
    for obj in objects:
        mesh = _mesh(obj)
        try:
            materials = {obj.material_slots[p.material_index].material if p.material_index < len(obj.material_slots)
                         else None for p in mesh.polygons}
        finally:
            obj.evaluated_get(_depsgraph()).to_mesh_clear()
        total += max(1, len(materials))
    return total


# Bytes per pixel of the block-compressed formats Unity picks on desktop for each kind of map.
COMPRESSED_BPP = {"normal": 1.0, "roughness": 0.5, "metallic": 0.5, "ao": 0.5}  # BC5; BC4; others BC7 at 1.0
MIPS = 4.0 / 3.0  # a full mip chain adds a third


def texture_memory(textures):
    """Estimated GPU memory of textures [(path, kind)] in bytes, each with a full mip chain: {"uncompressed":
    RGBA8, "compressed": BC7 for colour, BC5 for normal maps, BC4 for single-channel data}. Estimates only: the
    engine and platform decide the real format."""
    totals = {"uncompressed": 0.0, "compressed": 0.0}
    for path, kind in textures:
        image = bpy.data.images.load(str(path), check_existing=False)
        try:
            width, height = image.size
        finally:
            bpy.data.images.remove(image)
        totals["uncompressed"] += width * height * 4 * MIPS
        totals["compressed"] += width * height * COMPRESSED_BPP.get(kind, 1.0) * MIPS
    return {k: int(round(v)) for k, v in totals.items()}


def budget(objects, textures=()):
    """An asset's cost: triangles, draw calls and estimated texture memory in MiB (both estimates)."""
    memory = texture_memory(textures)
    return {"triangles": sum(triangle_count(o) for o in objects), "draw_calls": draw_calls(objects),
            "texture_mib_uncompressed": round(memory["uncompressed"] / 2 ** 20, 3),
            "texture_mib_compressed": round(memory["compressed"] / 2 ** 20, 3)}


def budget_report(objects, textures=(), max_triangles=None, max_draw_calls=None, max_texture_mib=None):
    """{check: [issues]} against the budgets given (None skips one), read by passed(). The texture budget is
    checked against the compressed estimate, which is what ships."""
    cost = budget(objects, textures)
    report = {}
    for key, limit, actual, unit in (("triangles", max_triangles, cost["triangles"], "triangles"),
                                     ("draw_calls", max_draw_calls, cost["draw_calls"], "draw calls"),
                                     ("texture_memory", max_texture_mib, cost["texture_mib_compressed"],
                                      "MiB of compressed texture (estimated)")):
        if limit is not None:
            report[key] = [f"{actual:g} {unit}, over the budget of {limit:g}"] if actual > limit else []
    return report


def _read_glb(path):
    """(json, binary chunk) of a GLB file."""
    import json
    import struct

    raw = Path(path).read_bytes()
    if len(raw) < 20:
        raise ValueError(f"{Path(path).name} is not a glTF 2.0 binary")
    magic, version, _length = struct.unpack_from("<4sII", raw, 0)
    if magic != b"glTF" or version != 2:
        raise ValueError(f"{Path(path).name} is not a glTF 2.0 binary")
    size, _kind = struct.unpack_from("<I4s", raw, 12)
    data = json.loads(raw[20:20 + size])
    binary = b""
    offset = 20 + size
    if offset + 8 <= len(raw):
        bsize, bkind = struct.unpack_from("<I4s", raw, offset)
        if bkind == b"BIN\x00":
            binary = raw[offset + 8:offset + 8 + bsize]
    return data, binary


def _accessor(data, binary, index):
    """An accessor's values: a list of tuples, or of numbers for scalars."""
    import struct

    acc = data["accessors"][index]
    view = data["bufferViews"][acc["bufferView"]]
    width = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}[acc["type"]]
    code, size = {5121: ("B", 1), 5123: ("H", 2), 5125: ("I", 4), 5126: ("f", 4)}[acc["componentType"]]
    stride = view.get("byteStride") or size * width
    start = view.get("byteOffset", 0) + acc.get("byteOffset", 0)
    values = [struct.unpack_from(f"<{width}{code}", binary, start + i * stride) for i in range(acc["count"])]
    return [v[0] for v in values] if width == 1 else values


def _triangles_per_material(obj):
    mesh = _mesh(obj)
    try:
        mesh.calc_loop_triangles()
        counts = {}
        for tri in mesh.loop_triangles:
            slot = obj.material_slots[tri.material_index].material \
                if tri.material_index < len(obj.material_slots) else None
            key = slot.name if slot else None
            counts[key] = counts.get(key, 0) + 1
        return counts, bool(mesh.uv_layers)
    finally:
        obj.evaluated_get(_depsgraph()).to_mesh_clear()


def gltf_issues(path, obj, tolerance=1e-4):
    """Read a GLB back (no import) and compare it with obj: glTF 2.0; a mesh node named like obj with an identity
    transform; the same triangles per material; bounds equal to Blender's under (x, y, z) -> (x, z, -y); NORMAL on
    every primitive, unit length and facing the way each triangle winds; TEXCOORD_0 when obj has UVs."""
    try:
        data, binary = _read_glb(path)
    except (OSError, ValueError) as error:
        return [str(error)]
    try:
        return _gltf_issues(data, binary, obj, tolerance)
    except (KeyError, IndexError, TypeError, struct.error) as error:
        return [f"{Path(path).name} is malformed: {error!r}"]


def _gltf_issues(data, binary, obj, tolerance):
    node = next((n for n in data.get("nodes", []) if n.get("name") == obj.name and "mesh" in n), None)
    if node is None:
        return [f"no mesh node named {obj.name}"]
    issues = []
    identity = {"translation": [0, 0, 0], "rotation": [0, 0, 0, 1], "scale": [1, 1, 1]}
    moved = [k for k, v in identity.items() if k in node and any(abs(a - b) > 1e-6 for a, b in zip(node[k], v))]
    if "matrix" in node or moved:
        issues.append(f"node {obj.name} has a transform ({', '.join(moved) or 'matrix'}), expected identity")
    want, has_uv = _triangles_per_material(obj)
    materials = [m.get("name") for m in data.get("materials", [])]
    got, points, flipped, bad_length = {}, [], 0, 0
    for prim in data["meshes"][node["mesh"]]["primitives"]:
        attributes = prim.get("attributes", {})
        name = materials[prim["material"]] if "material" in prim else None
        positions = _accessor(data, binary, attributes["POSITION"])
        indices = _accessor(data, binary, prim["indices"]) if "indices" in prim else list(range(len(positions)))
        if indices and max(indices) >= len(positions):
            issues.append(f"the {name} primitive indexes past its {len(positions)} vertices")
            continue
        got[name] = got.get(name, 0) + len(indices) // 3
        points += positions
        if "NORMAL" not in attributes:
            issues.append(f"the {name} primitive has no NORMAL")
        else:
            normals = [Vector(n) for n in _accessor(data, binary, attributes["NORMAL"])]
            bad_length += sum(abs(n.length - 1.0) > 1e-3 for n in normals)
            for i in range(0, len(indices) - 2, 3):
                corner = indices[i:i + 3]
                a, b, c = (Vector(positions[k]) for k in corner)
                face = (b - a).cross(c - a)
                if face.length > 1e-12 and face.dot(normals[corner[0]] + normals[corner[1]] + normals[corner[2]]) < 0:
                    flipped += 1
        if has_uv and "TEXCOORD_0" not in attributes:
            issues.append(f"the {name} primitive has no TEXCOORD_0")
    if got != want:
        issues.append(f"triangles per material are {got} in the file, {want} in Blender")
    if bad_length:
        issues.append(f"{bad_length} normals are not unit length")
    if flipped:
        issues.append(f"{flipped} triangles have normals facing against their winding")
    if points:
        lo, hi = _local_bounds(obj)
        want_box = [lo.x, lo.z, -hi.y, hi.x, hi.z, -lo.y]
        got_box = [min(p[i] for p in points) for i in range(3)] + [max(p[i] for p in points) for i in range(3)]
        if any(abs(a - b) > tolerance for a, b in zip(got_box, want_box)):
            issues.append(f"bounds {[round(v, 5) for v in got_box]} in the file, expected "
                          f"{[round(v, 5) for v in want_box]} (Blender x, z, -y; min then max)")
    return issues


UNREAL_BAD_CHARACTERS = set(" .,/\\:*?\"<>|'#%")
GODOT_HINTS = ("-colonly", "-convcolonly", "-convcol", "-col", "-navmesh", "-noimp", "-occonly", "-occ", "-rigid",
               "-vehicle", "-wheel")


def unreal_issues(obj):
    """Unreal import rules: object and material names without characters Unreal refuses or rewrites; a UV layer
    (its lightmap generation needs one); every UCX_<name>_<nn> collision object closed and convex."""
    issues = []
    names = [obj.name] + [s.material.name for s in obj.material_slots if s.material]
    bad = [n for n in names if set(n) & UNREAL_BAD_CHARACTERS]
    if bad:
        issues.append(f"names Unreal refuses or rewrites: {bad}")
    if obj.type == "MESH" and not obj.data.uv_layers:
        issues.append(f"{obj.name} has no UV layer")
    for hull in [o for o in bpy.data.objects if o.name.startswith(f"UCX_{obj.name}_")]:
        if hull.type != "MESH":
            issues.append(f"{hull.name} is not a mesh")
            continue
        topology = mesh_issues(hull)
        if topology:
            issues.append(f"{hull.name} is not a closed mesh: {topology}")
        bm = bmesh.new()
        bm.from_object(hull, _depsgraph())
        try:
            bm.normal_update()
            concave = any((v.co - f.calc_center_median()).dot(f.normal) > 1e-5 for f in bm.faces for v in bm.verts)
        finally:
            bm.free()
        if concave:
            issues.append(f"{hull.name} is not convex")
    return issues


def godot_issues(obj, allow=()):
    """Godot import hints: an object or material name ending in -col, -noimp, -navmesh and the like makes Godot turn
    the mesh into collision, a navmesh or nothing. Reported unless the hint is in allow."""
    found = []
    for n in [obj.name] + [s.material.name for s in obj.material_slots if s.material]:
        hint = next((h for h in GODOT_HINTS if n.lower().endswith(h)), None)
        if hint and hint not in allow:
            found.append(f"{n} ({hint})")
    return [f"names ending in Godot import hints: {found}"] if found else []


def _engine_entry_issues(entry, folder):
    """The shape manifest.engine_entry writes, for known engines, with each engine's file on disk."""
    from . import manifest

    if not isinstance(entry, dict) or not entry:
        return ["engines is not a non-empty object"]
    issues = []
    for engine, item in entry.items():
        if engine not in manifest.ENGINE_AXES:
            issues.append(f"engines: unknown engine {engine!r}")
            continue
        if not isinstance(item, dict) or not isinstance(item.get("file"), str) or not item["file"]:
            issues.append(f"engines.{engine} has no file")
            continue
        if not (folder / item["file"]).exists():
            issues.append(f"engines.{engine}: {item['file']} is not on disk")
        if item.get("axes") != manifest.ENGINE_AXES[engine]:
            issues.append(f"engines.{engine} axes differ from the measured {manifest.ENGINE_AXES[engine]}")
        if not isinstance(item.get("textures"), dict):
            issues.append(f"engines.{engine} textures is not an object")
    return issues
