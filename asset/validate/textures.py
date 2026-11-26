"""Texture file checks, including baked normal maps."""
import math
from pathlib import Path

import bpy

from .uvs import _uv_triangles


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
