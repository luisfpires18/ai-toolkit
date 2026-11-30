"""Image checks and fitting with Pillow; no Blender. See API.md. Sizes are (width, height) tuples."""
from pathlib import Path

from PIL import Image

FILTERS = {"nearest": Image.Resampling.NEAREST, "lanczos": Image.Resampling.LANCZOS}


def _open(path):
    """(image, None) or (None, issue) for a missing or unreadable file."""
    path = Path(path)
    if not path.exists():
        return None, f"no such file: {path}"
    try:
        image = Image.open(path)
        image.load()
        return image, None
    except OSError as error:
        return None, f"cannot read {path.name}: {error}"


def sheet_issues(path, frame, grid=None):
    """Same checks and texts as asset/sprite.py sheet_issues (Blender `sprite-check`): size a whole number of
    frames, the grid when given (columns, rows), transparency, and every frame non-empty with a clear border."""
    image, issue = _open(path)
    if issue:
        return [issue]
    alpha = image.convert("RGBA").getchannel("A")
    width, height = alpha.size
    fw, fh = frame
    if width % fw or height % fh:
        return [f"{width}x{height} is not a whole number of {fw}x{fh} frames"]
    cols, rows = width // fw, height // fh
    issues = [f"grid is {cols}x{rows}, expected {grid[0]}x{grid[1]}"] if grid and tuple(grid) != (cols, rows) else []
    if alpha.getextrema()[0] == 255:
        return issues + ["no transparent pixels: export RGBA with a transparent background"]
    for r in range(rows):
        for c in range(cols):
            x, y = c * fw, r * fh
            if alpha.crop((x, y, x + fw, y + fh)).getextrema()[1] == 0:
                issues.append(f"frame row {r} column {c} is empty")
            elif any(alpha.crop(box).getextrema()[1] > 0 for box in (
                    (x, y, x + fw, y + 1), (x, y + fh - 1, x + fw, y + fh),
                    (x, y, x + 1, y + fh), (x + fw - 1, y, x + fw, y + fh))):
                issues.append(f"frame row {r} column {c} touches its edge")
    return issues


def _has_alpha(image):
    return "A" in image.getbands() or "transparency" in image.info


def check(path, size=None, pot=False, alpha=False, mode=None, max_bytes=None, frame=None):
    """Check one image; returns (issues, facts). Only the limits given are checked, plus a fully transparent image.
    With frame, each frame is checked like sheet_issues (empty or touching its edge, so clipped)."""
    image, issue = _open(path)
    if issue:
        return [issue], {"file": str(path)}
    width, height = image.size
    facts = {"file": str(path), "size": [width, height], "mode": image.mode, "bytes": Path(path).stat().st_size,
             "alpha": _has_alpha(image)}
    issues = []
    if size and (width, height) != tuple(size):
        issues.append(f"size is {width}x{height}, expected {size[0]}x{size[1]}")
    if pot and any(n & (n - 1) for n in (width, height)):
        issues.append(f"{width}x{height} is not a power of two on each side")
    if alpha and not facts["alpha"]:
        issues.append(f"no alpha channel (mode {image.mode}): export RGBA")
    if mode and image.mode != mode:
        issues.append(f"colour mode is {image.mode}, expected {mode}")
    if max_bytes is not None and facts["bytes"] > max_bytes:
        issues.append(f"{facts['bytes']} bytes is over the {max_bytes} byte limit")
    if frame:
        issues += sheet_issues(path, frame)
    elif facts["alpha"] and image.convert("RGBA").getchannel("A").getextrema()[1] == 0:
        issues.append("image is empty: every pixel is transparent")
    return issues, facts


def fit(path, out_dir, size, method="lanczos", trim=False, pad=False):
    """Write <out_dir>/<stem>.png: optionally trimmed to its visible pixels, scaled to fit inside size keeping the
    aspect ratio, and optionally centred on a transparent size canvas. Never writes over the input or any existing
    file. Returns (issues, result)."""
    src, result = Path(path), {"input": str(path)}
    dest = Path(out_dir) / f"{src.stem}.png"
    image, issue = _open(src)
    if issue:
        return [issue], result
    if dest.resolve() == src.resolve():
        return [f"refusing to write over the input {src}: choose another --out folder"], result
    if dest.exists():
        return [f"{dest} exists: remove it first, fit never overwrites"], result
    image = image.convert("RGBA")
    box = None
    if trim:
        box = image.getchannel("A").getbbox()
        if box is None:
            return [f"{src.name} is empty: every pixel is transparent, nothing to trim"], result
        image = image.crop(box)
    tw, th = size
    scale = min(tw / image.width, th / image.height)
    image = image.resize((max(1, round(image.width * scale)), max(1, round(image.height * scale))), FILTERS[method])
    if pad:
        canvas = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
        canvas.paste(image, ((tw - image.width) // 2, (th - image.height) // 2))
        image = canvas
    dest.parent.mkdir(parents=True, exist_ok=True)
    image.save(dest)
    return [], {**result, "output": str(dest), "size": list(image.size), "filter": method,
                "trimmed_to": list(box) if box else None, "padded": pad}
