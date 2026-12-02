"""Objective consistency of a sprite set against a reference set, with Pillow. See API.md `consistency`.

Each sprite (or each frame, with a profile `frame`) is measured, then compared with the reference set: size, pivot,
alpha, palette distance, outline width and frame grid. Style fit, readability and appeal are never scored: they go to
`owner_review` with no verdict, for the owner at milestone close.
"""
import json
import math
from pathlib import Path

from PIL import Image, ImageChops, ImageFilter

from image import handoff, ops

# Default thresholds (the PR for AIT-040 gives the reasons); a --profile JSON overrides any of them.
DEFAULTS = {
    "pivot": "bottom",                # bounding-box point that must line up: bottom (bottom centre) or center
    "pivot_tolerance_px": 1,          # fit's floor rounding moves the pivot by up to 1 px
    "palette_distance": 24,           # RGB Euclidean distance to the nearest reference colour (0-441)
    "palette_off_share": 0.0,         # share of opaque pixels allowed farther than palette_distance
    "outline_luma_max": 80,           # an outline pixel is at most this dark (Rec. 601 luma, 0-255)
    "outline_tolerance_px": 0,        # outline width must equal the reference's
    "alpha_partial_tolerance": 0.02,  # extra share of half-transparent pixels over the reference's
    "frame": None,                    # [w, h]: measure each frame of a sheet; the grid must match the reference
}
OWNER_REVIEW = ["style fit", "readability", "appeal"]
OUTLINE_MAX = 8  # erosion steps; thicker outlines read as fill


def load_profile(path=None):
    """(profile, issues): DEFAULTS overridden by the JSON object at path; unknown keys are issues."""
    profile = dict(DEFAULTS)
    if not path:
        return profile, []
    try:
        data = json.loads(Path(path).read_text())
    except (OSError, ValueError) as error:
        return profile, [f"cannot read profile {path}: {error}"]
    if not isinstance(data, dict):
        return profile, [f"profile {path} is not a JSON object"]
    unknown = sorted(set(data) - set(DEFAULTS))
    if unknown:
        return profile, [f"profile {path} has unknown keys: {', '.join(unknown)}"]
    if data.get("pivot", "bottom") not in ("bottom", "center"):
        return profile, [f"profile {path}: pivot must be bottom or center"]
    frame = data.get("frame")
    if frame is not None and not (isinstance(frame, list) and len(frame) == 2
                                  and all(isinstance(n, int) and n > 0 for n in frame)):
        return profile, [f"profile {path}: frame must be [width, height] in pixels or null"]
    profile.update(data)
    return profile, []


def _frames(image, frame):
    """Crops of each frame, row by row; the whole image without a frame."""
    if not frame:
        return [image]
    fw, fh = frame
    return [image.crop((x, y, x + fw, y + fh)) for y in range(0, image.height - fh + 1, fh)
            for x in range(0, image.width - fw + 1, fw)]


def _pivot(alpha, point):
    box = alpha.getbbox()
    if box is None:
        return None
    left, top, right, bottom = box
    return [(left + right) / 2, bottom if point == "bottom" else (top + bottom) / 2]


def _outline(rgba, luma_max):
    """Outline width in px: rings peeled off the silhouette while at least half of each ring is dark."""
    mask = rgba.getchannel("A").point(lambda a: 255 if a else 0)
    dark = rgba.convert("L").point(lambda v: 255 if v <= luma_max else 0)
    for width in range(OUTLINE_MAX):
        inner = mask.filter(ImageFilter.MinFilter(3))
        ring = ImageChops.subtract(mask, inner)
        ring_px = ring.histogram()[255]
        if not ring_px or ImageChops.multiply(ring, dark).histogram()[255] * 2 < ring_px:
            return width
        mask = inner
    return OUTLINE_MAX


def measure(path, profile):
    """(facts, issue): size, per-frame pivots and outline widths, opaque colour counts, half-transparent share."""
    image, issue = ops._open(path)
    if issue:
        return None, issue
    rgba = image.convert("RGBA")
    alpha = rgba.getchannel("A")
    hist = alpha.histogram()
    visible = sum(hist[1:])
    frames = _frames(rgba, profile["frame"])
    opaque = [(rgb, n) for n, (*rgb, a) in rgba.getcolors(rgba.width * rgba.height) if a == 255]
    return {"file": str(path), "size": list(rgba.size), "frames": len(frames),
            "has_alpha": ops._has_alpha(image), "transparent": hist[0],
            "alpha_partial": sum(hist[1:255]) / visible if visible else 0.0,
            "pivots": [_pivot(f.getchannel("A"), profile["pivot"]) for f in frames],
            "outlines": [_outline(f, profile["outline_luma_max"]) for f in frames],
            "colours": dict((tuple(rgb), n) for rgb, n in opaque)}, None


def _median(values):
    values = sorted(values)
    return values[len(values) // 2] if values else None


def reference_facts(paths, profile):
    """(reference, issues): the expected size, pivot, outline width, palette and alpha from the reference set."""
    if not paths:
        return None, ["reference set has no images"]
    measured, issues = [], []
    for path in paths:
        facts, issue = measure(path, profile)
        issues += [f"reference {issue}"] if issue else []
        measured += [facts] if facts else []
    if issues:
        return None, issues
    sizes = sorted({tuple(f["size"]) for f in measured})
    if len(sizes) > 1:
        return None, [f"reference set mixes sizes {', '.join(f'{w}x{h}' for w, h in sizes)}: it must be one size"]
    pivots = [p for f in measured for p in f["pivots"] if p]
    palette = {}
    for facts in measured:
        for rgb, n in facts["colours"].items():
            palette[rgb] = palette.get(rgb, 0) + n
    return {"files": [f["file"] for f in measured], "size": list(sizes[0]),
            "pivot": [_median(p[0] for p in pivots), _median(p[1] for p in pivots)] if pivots else None,
            "outline": _median(o for f in measured for o in f["outlines"]),
            "alpha_partial": max(f["alpha_partial"] for f in measured),
            "palette": sorted(palette)}, []


def _nearest(rgb, palette):
    # shortcut: brute force over the palette, fine for sprites; painted art with thousands of colours wants a k-d tree
    return min(math.dist(rgb, p) for p in palette) if palette else math.inf


def compare(facts, ref, profile):
    """{check: {passed, value, expected}} for one sprite against the reference facts."""
    checks = {"size": {"value": facts["size"], "expected": ref["size"]}}
    checks["size"]["passed"] = facts["size"] == ref["size"]
    if profile["frame"]:
        sheet = ops.sheet_issues(facts["file"], profile["frame"])
        checks["frame_grid"] = {"passed": not sheet and checks["size"]["passed"], "value": sheet,
                                "expected": f"{facts['frames']} frames of {profile['frame']}, off their edges"}
    partial_max = ref["alpha_partial"] + profile["alpha_partial_tolerance"]
    checks["alpha"] = {"passed": facts["has_alpha"] and facts["transparent"] > 0
                       and facts["alpha_partial"] <= partial_max,
                       "value": {"has_alpha": facts["has_alpha"], "transparent_px": facts["transparent"],
                                 "partial_share": round(facts["alpha_partial"], 4)},
                       "expected": {"has_alpha": True, "transparent_px": "> 0", "partial_share_max": partial_max}}
    off = {rgb: n for rgb, n in facts["colours"].items()
           if _nearest(rgb, ref["palette"]) > profile["palette_distance"]}
    opaque = sum(facts["colours"].values()) or 1
    checks["palette"] = {"passed": sum(off.values()) / opaque <= profile["palette_off_share"],
                         "value": {"off_colours": ["#%02x%02x%02x" % rgb for rgb in sorted(off)][:16],
                                   "off_share": round(sum(off.values()) / opaque, 4),
                                   "max_distance": round(max((_nearest(c, ref["palette"]) for c in off), default=0), 1)},
                         "expected": {"distance_max": profile["palette_distance"],
                                      "off_share_max": profile["palette_off_share"]}}
    shifts = [None if p is None or ref["pivot"] is None else math.dist(p, ref["pivot"]) for p in facts["pivots"]]
    worst = max((s for s in shifts if s is not None), default=0)
    checks["pivot"] = {"passed": None not in shifts and worst <= profile["pivot_tolerance_px"],
                       "value": facts["pivots"], "shift_px": round(worst, 2),
                       "frame": shifts.index(None) if None in shifts else shifts.index(worst) if shifts else 0,
                       "expected": {"pivot": ref["pivot"], "tolerance_px": profile["pivot_tolerance_px"]}}
    outline_off = max(abs(o - ref["outline"]) for o in facts["outlines"])
    checks["outline"] = {"passed": outline_off <= profile["outline_tolerance_px"], "value": facts["outlines"],
                         "expected": {"width_px": ref["outline"], "tolerance_px": profile["outline_tolerance_px"]}}
    return checks


def _reason(name, check):
    """One issue text for a failed check."""
    value, expected = check["value"], check["expected"]
    if name == "size":
        return "size is {}x{}, reference is {}x{}".format(*value, *expected)
    if name == "frame_grid":
        return "frame grid: " + "; ".join(value or [f"size differs from the reference {expected}"])
    if name == "alpha":
        return f"alpha {value}, expected {expected}"
    if name == "palette":
        return (f"palette: {value['off_share']:.1%} of opaque pixels are off the reference palette (up to "
                f"{value['max_distance']} > {expected['distance_max']}): {', '.join(value['off_colours'])}")
    if name == "pivot":
        where = f"frame {check['frame']} " if len(value) > 1 else ""
        if value[check["frame"]] is None:
            return f"{where}pivot: the sprite is empty"
        return (f"{where}pivot {value[check['frame']]} is {check['shift_px']} px from the reference "
                f"{expected['pivot']}, tolerance {expected['tolerance_px']} px")
    return f"outline width {value} px, reference {expected['width_px']} px, tolerance {expected['tolerance_px']} px"


def consistency(folder, reference, profile_path=None):
    """(issues, report): objective PASS/FAIL per sprite under folder against the reference set, plus the
    owner_review list (style fit, readability, appeal) with verdict None; owner_review never affects PASS."""
    profile, issues = load_profile(profile_path)
    report = {"folder": str(folder), "reference": str(reference), "profile": profile, "objective": [],
              "owner_review": []}
    if issues:
        return issues, report
    ref, issues = reference_facts(handoff.images(reference), profile)
    if issues:
        return issues, report
    report["reference_facts"] = {k: v for k, v in ref.items() if k != "palette"}
    report["reference_facts"]["palette_colours"] = len(ref["palette"])
    sprites = handoff.images(folder)
    if not sprites:
        return [f"no images under {folder}"], report
    for path in sprites:
        facts, issue = measure(path, profile)
        checks = compare(facts, ref, profile) if facts else {}
        failed = [issue] if issue else [f"{Path(path).name}: {_reason(n, c)}" for n, c in checks.items()
                                        if not c["passed"]]
        issues += failed
        report["objective"].append({"file": str(path), "passed": not failed, "checks": checks, "issues": failed})
        report["owner_review"].append({"file": str(path), "items": OWNER_REVIEW, "verdict": None,
                                       "note": "the owner judges these at milestone close; never auto-passed"})
    return issues, report
