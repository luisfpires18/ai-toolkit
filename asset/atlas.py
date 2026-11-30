"""Pack sprite sheets (see sprite.py: rows = angles, columns = frames) into an atlas plus engine files. Runs in Blender.

godot: atlas.png + frames.tres (SpriteFrames). unity: atlas.png + atlas.json (one rect per frame). rpgmaker: one
`$<clip>.png` character sheet per input sheet (3 frames x 4 directions). API.md has the formats.
"""
import json
from pathlib import Path

import numpy as np

from . import sprite

ENGINES = ("godot", "rpgmaker", "unity")
NAMES = {4: ["down", "left", "up", "right"],
         8: ["down", "down_left", "left", "up_left", "up", "up_right", "right", "down_right"]}
FPS = 8.0


def direction_names(angles):
    return NAMES.get(angles) or [f"a{k}" for k in range(angles)]


def mz_rows(angles):
    """Source row of each RPG Maker row (down, left, right, up), or None when the render lacks the 4 directions."""
    if angles < 4 or angles % 4:
        return None
    return [0, angles // 4, 3 * angles // 4, angles // 2]


def mz_columns(count):
    """3 of count frames: first, a quarter in, half way. For a loop that is contact, passing, opposite contact,
    so column 1 (MZ's idle pose) is the passing pose. Needs at least 3 frames."""
    return [0, max(1, count // 4), max(2, count // 2)]


def cell(pixels, row, col, frame):
    fw, fh = frame
    return pixels[row * fh:(row + 1) * fh, col * fw:(col + 1) * fw]


def pack(sheets, frame):
    """Stack the sheets top to bottom; returns (pixels, {clip: (top, [columns, rows])})."""
    loaded = {Path(p).stem: sprite._pixels(p) for p in sheets}
    width = max(a.shape[1] for a in loaded.values())
    top, places, parts = 0, {}, []
    for clip, a in loaded.items():
        places[clip] = (top, [a.shape[1] // frame[0], a.shape[0] // frame[1]])
        parts.append(np.pad(a, ((0, 0), (0, width - a.shape[1]), (0, 0))))
        top += a.shape[0]
    return np.concatenate(parts, axis=0), places


def rects(places, frame, angles):
    """[(animation, [(x, y, w, h) per frame, y from the top])]: one animation per clip and direction."""
    fw, fh = frame
    names = direction_names(angles)
    return [(f"{clip}_{names[r]}", [(c * fw, top + r * fh, fw, fh) for c in range(cols)])
            for clip, (top, (cols, rows)) in places.items() for r in range(rows)]


def godot_text(animations, atlas_path):
    subs, lines = [], []
    for name, frames in animations:
        ids = []
        for x, y, w, h in frames:
            ids.append(f"r{len(subs)}")
            subs.append(f'[sub_resource type="AtlasTexture" id="{ids[-1]}"]\natlas = ExtResource("1")\n'
                        f'region = Rect2({x}, {y}, {w}, {h})\n')
        body = ", ".join(f'{{\n"duration": 1.0,\n"texture": SubResource("{i}")\n}}' for i in ids)
        lines.append(f'{{\n"frames": [{body}],\n"loop": true,\n"name": &"{name}",\n"speed": {FPS}\n}}')
    return (f'[gd_resource type="SpriteFrames" load_steps={len(subs) + 2} format=3]\n\n'
            f'[ext_resource type="Texture2D" path="{atlas_path}" id="1"]\n\n' + "\n".join(subs) +
            "\n[resource]\nanimations = [" + ", ".join(lines) + "]\n")


def unity_json(animations, atlas, size):
    """Unity's sprite rect origin is the bottom-left corner of the texture, so y is flipped from the PNG's rows."""
    sprites = [{"name": f"{name}_{i}", "rect": {"x": x, "y": size[1] - y - h, "w": w, "h": h}}
               for name, frames in animations for i, (x, y, w, h) in enumerate(frames)]
    return {"image": atlas, "size": list(size), "origin": "bottom-left", "sprites": sprites,
            "animations": {name: [f"{name}_{i}" for i in range(len(frames))] for name, frames in animations}}


def atlas(sheets, engine, out, angles=8, frame=None, res="res://"):
    """Write the engine output for the sheets into out; returns (issues, report). frame defaults to a square of
    sheet height / angles."""
    out = Path(out)
    if engine not in ENGINES:
        raise ValueError(f"engine must be one of {ENGINES}")
    first = sprite._pixels(sheets[0])
    frame = frame or (first.shape[0] // angles,) * 2
    issues = [f"{Path(p).name}: {i}" for p in sheets for i in sprite.sheet_issues(p, frame)]
    if issues:
        return issues, {"engine": engine}
    if any(sprite._pixels(p).shape[0] // frame[1] != angles for p in sheets):
        return [f"every sheet needs {angles} rows (angles) of {frame[0]}x{frame[1]}"], {"engine": engine}
    out.mkdir(parents=True, exist_ok=True)
    if engine == "rpgmaker":
        return rpgmaker(sheets, out, angles, frame)
    pixels, places = pack(sheets, frame)
    png = sprite._save(pixels, out / "atlas.png")
    animations = rects(places, frame, angles)
    size = (pixels.shape[1], pixels.shape[0])
    if engine == "godot":
        engine_file = out / "frames.tres"
        engine_file.write_text(godot_text(animations, res + png.name))
    else:
        engine_file = out / "atlas.json"
        engine_file.write_text(json.dumps(unity_json(animations, png.name, size), indent=2))
    return [], {"engine": engine, "atlas": str(png), "engine_file": str(engine_file), "size": list(size),
                "frame": list(frame), "animations": {n: len(f) for n, f in animations}}


def rpgmaker(sheets, out, angles, frame):
    rows = mz_rows(angles)
    if rows is None:
        return [f"RPG Maker needs the down, left, right and up views: render with --angles 4 or 8, got {angles}"], \
            {"engine": "rpgmaker"}
    fw, fh = frame
    made, issues = {}, []
    for path in sheets:
        pixels = sprite._pixels(path)
        count = pixels.shape[1] // fw
        if count < 3:
            issues.append(f"{Path(path).name}: RPG Maker needs 3 frames, the sheet has {count}")
            continue
        columns = mz_columns(count)
        sheet = np.concatenate([np.concatenate([cell(pixels, r, c, frame) for c in columns], axis=1)
                                for r in rows], axis=0)
        made[Path(path).stem] = str(sprite._save(sheet, out / f"${Path(path).stem}.png"))  # $ = one character
    return issues, {"engine": "rpgmaker", "characters": made, "size": [3 * fw, 4 * fh], "frame": list(frame),
                    "rows": ["down", "left", "right", "up"]}
