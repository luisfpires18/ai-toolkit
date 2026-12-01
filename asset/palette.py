"""Albedo palette against the LorEvolve reference: the benchmark palette distance, a baked-light flag, and a masked
gain and hue correction written to a new texture. Image IO runs in Blender (bpy images, numpy); see API.md.

Palette distance is the WRTS-212 / WRTS-217 benchmark metric (woo-rts .ai/evidence/wrts-217/*/EVIDENCE.md): a 6-colour
median cut of each image, then each albedo colour's RGB distance (0-255 units) to the nearest reference colour,
weighted by its texel share. Transparent texels (alpha < 0.5) and near-black texels (every channel < 10) are left out,
as the benchmark did for the gutter fill. Median cut here splits the box with the widest channel range at its median.

The module top is stdlib only: cli.py imports it in system Python to build its parser.
"""
from pathlib import Path

COLOURS = 6
NEAR_BLACK = 10 / 255
GRID = 64  # baked-light check: luminance is averaged into at most GRID x GRID cells of at least CELL x CELL texels
CELL = 8
BAKED_LIMIT = 0.5
GAIN_LIMITS = (0.25, 4.0)
SAMPLES = 1 << 18  # median cut sees at most this many texels, taken with a fixed stride (deterministic)
YIQ = ((0.299, 0.587, 0.114), (0.596, -0.274, -0.322), (0.211, -0.523, 0.312))


def read(path):
    """RGBA of an image file as float32 (height, width, 4) in 0-1, top row first. Needs bpy."""
    import bpy
    import numpy as np
    image = bpy.data.images.load(str(path), check_existing=False)
    width, height = image.size
    buffer = np.empty(width * height * 4, dtype=np.float32)
    image.pixels.foreach_get(buffer)
    bpy.data.images.remove(image)
    return np.flipud(buffer.reshape(height, width, 4))


def write(pixels, path):
    """Save float RGBA (height, width, 4) as an 8-bit PNG. Needs bpy."""
    import bpy
    import numpy as np
    height, width = pixels.shape[:2]
    image = bpy.data.images.new(Path(path).stem, width, height, alpha=True)
    image.pixels.foreach_set(np.ascontiguousarray(np.flipud(pixels)).ravel())
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    image.filepath_raw, image.file_format = str(path), "PNG"
    image.save()
    bpy.data.images.remove(image)
    return Path(path)


def _pixels(image):
    return read(image) if isinstance(image, (str, Path)) else image


def _valid(pixels):
    """Texels the palette counts: opaque and not near-black."""
    return (pixels[..., 3] >= 0.5) & (pixels[..., :3].max(axis=-1) >= NEAR_BLACK)


def palette(image, colours=COLOURS):
    """[(rgb 0-255 tuple, share)] of a median cut over the valid texels, largest share first; [] when none are valid."""
    import numpy as np
    pixels = _pixels(image)
    rgb = pixels[..., :3][_valid(pixels)] * 255.0
    rgb = rgb[::max(1, len(rgb) // SAMPLES)]
    if not len(rgb):
        return []
    boxes = [rgb]
    while len(boxes) < colours:
        spans = [np.ptp(box, axis=0) if len(box) > 1 else np.zeros(3) for box in boxes]
        widest = max(range(len(boxes)), key=lambda i: spans[i].max())
        if spans[widest].max() == 0:
            break
        box, channel = boxes.pop(widest), int(spans[widest].argmax())
        box = box[np.argsort(box[:, channel], kind="stable")]
        boxes += [box[:len(box) // 2], box[len(box) // 2:]]
    found = [(tuple(round(float(c), 1) for c in box.mean(axis=0)), len(box) / len(rgb)) for box in boxes]
    return sorted(found, key=lambda item: -item[1])


def palette_distance(albedo, reference):
    """The benchmark palette distance (RGB units, 0 = same palette) of albedo against reference; paths or float RGBA
    arrays. ValueError when either has no valid texel."""
    import numpy as np
    ours, theirs = palette(albedo), palette(reference)
    if not ours or not theirs:
        raise ValueError("no opaque, non-black texels to measure a palette on")
    targets = np.array([rgb for rgb, _ in theirs])
    return round(float(sum(share * np.linalg.norm(targets - rgb, axis=1).min() for rgb, share in ours)), 2)


def baked_shading_energy(albedo):
    """Median cell-to-cell luminance change across the texture, over its mean luminance. Luminance of the valid texels
    is averaged into cells (at most GRID x GRID, at least CELL texels a side) and the median step between valid
    neighbours is scaled by the cell count. Smooth baked light changes every cell a little and scores high; flat
    material patches change at few edges and score near 0."""
    import numpy as np
    pixels = _pixels(albedo)
    valid = _valid(pixels)
    luma = pixels[..., :3] @ np.array(YIQ[0], dtype=np.float32)
    grid = max(1, min(GRID, *(n // CELL for n in luma.shape)))
    rows, cols = (np.arange(n) * grid // n for n in luma.shape)
    cell = (rows[:, None] * grid + cols[None, :]).ravel()
    count = np.bincount(cell, valid.ravel(), grid * grid)
    total = np.bincount(cell, (luma * valid).ravel(), grid * grid)
    mean = np.where(count > 0, total / np.maximum(count, 1), np.nan).reshape(grid, grid)
    steps = np.concatenate([np.abs(np.diff(mean, axis=0)).ravel(), np.abs(np.diff(mean, axis=1)).ravel()])
    steps = steps[~np.isnan(steps)]
    level = np.nanmean(mean) if count.any() else 0.0
    return round(float(np.median(steps) * grid / level), 3) if len(steps) and level > 0 else 0.0


def baked_shading_issues(albedo, limit=BAKED_LIMIT):
    """[issue] when the albedo's baked-light energy (baked_shading_energy) is above limit; [] otherwise."""
    energy = baked_shading_energy(albedo)
    if energy <= limit:
        return []
    return [f"albedo looks lit: smooth luminance gradient energy {energy} > {limit} (baked shading; de-light it)"]


def _chroma(pixels):
    """Mean luminance-free colour of the valid texels as (luma median, I, Q)."""
    import numpy as np
    yiq = pixels[..., :3][_valid(pixels)] @ np.array(YIQ, dtype=np.float32).T
    if not len(yiq):
        raise ValueError("no opaque, non-black texels to correct from")
    return float(np.median(yiq[:, 0])), yiq[:, 1].mean(), yiq[:, 2].mean()


def correct(albedo, reference, mask=None, out=None):
    """Bring albedo's palette to the reference's: a global gain (median luminance ratio, clamped to GAIN_LIMITS) and a
    hue rotation (the angle between their mean YIQ chroma), clipped to 0-1, applied only where mask is white (a path or
    a boolean (height, width) array; None: everywhere). Alpha and texels outside the mask keep their exact bytes.
    Writes out (default <albedo stem>_palette.png beside it) and returns the before/after report. ValueError when out
    would overwrite albedo or reference."""
    import numpy as np
    source, target = Path(albedo), Path(reference)
    out = Path(out) if out else source.with_name(f"{source.stem}_palette.png")
    if out.resolve() in (source.resolve(), target.resolve()):
        raise ValueError(f"{out}: originals are never overwritten; pick another --out")
    pixels, wanted = read(source), read(target)
    if mask is None:
        mask = np.ones(pixels.shape[:2], dtype=bool)
    elif not isinstance(mask, np.ndarray):
        mask = read(mask)[..., 0] >= 0.5
    if mask.shape != pixels.shape[:2]:
        raise ValueError(f"mask is {mask.shape[1]}x{mask.shape[0]}, albedo {pixels.shape[1]}x{pixels.shape[0]}")
    region = pixels.copy()
    region[..., 3] *= mask  # measure the masked region only
    (y0, i0, q0), (y1, i1, q1) = _chroma(region), _chroma(wanted)
    gain = float(np.clip(y1 / max(y0, 1e-6), *GAIN_LIMITS))
    shift = float(np.arctan2(q1, i1) - np.arctan2(q0, i0)) if min(np.hypot(i0, q0), np.hypot(i1, q1)) > 0.01 else 0.0
    turn = np.array([[1, 0, 0], [0, np.cos(shift), -np.sin(shift)], [0, np.sin(shift), np.cos(shift)]])
    matrix = np.linalg.inv(YIQ) @ turn @ np.array(YIQ) * gain  # rgb -> yiq, rotate the chroma, back, times the gain
    fixed = pixels.copy()
    fixed[..., :3] = np.where(mask[..., None], np.clip(pixels[..., :3] @ matrix.T.astype(np.float32), 0, 1),
                              pixels[..., :3])
    write(fixed, out)
    return {"albedo": str(source), "reference": str(target), "out": str(out), "gain": round(gain, 4),
            "hue_shift_degrees": round(float(np.degrees(shift)), 2), "masked_texels": int(mask.sum()),
            "before": palette_distance(pixels, wanted), "after": palette_distance(read(out), wanted),
            "baked_shading": {"before": baked_shading_energy(pixels), "after": baked_shading_energy(fixed)}}


def _reference_image(path):
    """An image path, or the image a reference.json (asset/reference.py) points at."""
    if str(path).lower().endswith(".json"):
        import json
        return json.loads(Path(path).read_text(encoding="utf-8"))["path"]
    return path


def command(args, finish):
    """cli.py `palette`: measure the albedo against the reference, correct into --out when given; FAIL on baked light
    in the result, a distance above --max-distance or a bad input."""
    data = {"albedo": args.albedo, "reference": args.reference}
    try:
        reference = _reference_image(args.reference)
        if args.mask and not args.out:
            raise ValueError("--mask needs --out")
        if args.out:
            data = correct(args.albedo, reference, args.mask, args.out)
            distance, image = data["after"], args.out
        else:
            distance, image = palette_distance(args.albedo, reference), args.albedo
            data["distance"] = distance
        issues = baked_shading_issues(image)
    except (OSError, KeyError, ValueError, RuntimeError, ImportError) as error:
        return finish("palette", [str(error)], data, args.report)
    if args.max_distance is not None and distance > args.max_distance:
        issues.append(f"palette distance {distance} > {args.max_distance}")
    return finish("palette", issues, data, args.report)


def add_parser(sub, finish):
    """The `palette` argparse command for cli.py."""
    tone = sub.add_parser("palette", help="albedo palette distance to the reference; masked gain and hue correction")
    tone.add_argument("albedo", help="base-colour texture (.png, .jpg)")
    tone.add_argument("--reference", required=True, help="reference image or reference.json")
    tone.add_argument("--mask", help="image, white where correction applies (needs --out)")
    tone.add_argument("--out", help="write the corrected texture here (the original is never overwritten)")
    tone.add_argument("--max-distance", type=float, help="FAIL above this palette distance")
    tone.add_argument("--report", help="where to write the full report")
    tone.set_defaults(run=lambda args: command(args, finish))
