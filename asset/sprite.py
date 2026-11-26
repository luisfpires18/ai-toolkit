"""2D sprite sheets rendered from a 3D model, and the sprite-sheet check. Runs inside Blender (bpy); see API.md.

A sheet holds one animation: one row per camera angle (row 0 faces the model's front, -Y, then counter-clockwise
seen from above), one column per frame. Every sheet of a model shares one framing, so sizes match between clips.
"""
import math
import tempfile
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector

from . import render, reset_scene
from .geometry import bounds


def load(model):
    """Empty the scene and import a .glb, .gltf, .fbx or open a .blend; returns its mesh objects."""
    model = Path(model)
    suffix = model.suffix.lower()
    if suffix == ".blend":
        bpy.ops.wm.open_mainfile(filepath=str(model))
    else:
        reset_scene()
        if suffix in (".glb", ".gltf"):
            bpy.ops.import_scene.gltf(filepath=str(model))
        elif suffix == ".fbx":
            bpy.ops.import_scene.fbx(filepath=str(model))
        else:
            raise ValueError(f"cannot load {model.name}: use .glb, .gltf, .fbx or .blend")
    meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
    if not meshes:
        raise ValueError(f"no mesh in {model.name}")
    return meshes


def clips(names=None):
    """Actions to render: every action, or the one per name (exact, else first containing it, case-insensitive)."""
    actions = sorted(bpy.data.actions, key=lambda a: a.name)
    if not names:
        return actions
    chosen = []
    for name in names:
        hit = next((a for a in actions if a.name.lower() == name.lower()), None) or \
            next((a for a in actions if name.lower() in a.name.lower()), None)
        if hit is None:
            raise ValueError(f"no animation {name!r}; the model has {[a.name for a in actions]}")
        chosen.append(hit)
    return chosen


def play(action):
    """Make action the only animation playing on the objects it drives (NLA tracks muted)."""
    for obj in bpy.context.scene.objects:
        data = obj.animation_data
        if data is None:
            continue
        for track in data.nla_tracks:
            track.mute = True
        slot = next((s for s in action.slots if s.identifier == "OB" + obj.name), None) if action else None
        strip = next((s for t in data.nla_tracks for s in t.strips if action and s.action == action), None)
        if slot is None and strip is None:
            data.action = None
            continue
        data.action = action
        data.action_slot = slot or strip.action_slot


def frames(action, count):
    """count frames spread evenly over the action, the last one left out so the clip loops."""
    if action is None:
        return [bpy.context.scene.frame_current]
    start, end = action.frame_range
    return [start + (end - start) * i / count for i in range(count)]


def directions(angles, elevation):
    """Camera directions: angle 0 looks at the front (-Y), then counter-clockwise from above."""
    up = math.radians(elevation)
    return [Vector((math.sin(a) * math.cos(up), -math.cos(a) * math.cos(up), math.sin(up)))
            for a in (2 * math.pi * k / angles for k in range(angles))]


def _set_frame(value):
    whole = math.floor(value)
    bpy.context.scene.frame_set(whole, subframe=value - whole)


def sheets(model, out_dir, angles=8, anims=None, count=8, size=128, elevation=30.0, samples=16):
    """Render one PNG sheet per animation (static pose when the model has none); returns {clip: path}."""
    meshes = load(model)
    actions = clips(anims) or [None]
    lo, hi = Vector((math.inf,) * 3), Vector((-math.inf,) * 3)
    for action in actions:  # one framing for every clip and frame, so the sprite never jumps or rescales
        play(action)
        for value in frames(action, count):
            _set_frame(value)
            a, b = bounds(meshes)
            lo, hi = Vector(map(min, lo, a)), Vector(map(max, hi, b))
    camera = render.studio(samples=samples, resolution=(size, size), transparent=True)
    out_dir, made = Path(out_dir), {}
    with tempfile.TemporaryDirectory() as scratch:
        for action in actions:
            play(action)
            cells = []
            for direction in directions(angles, elevation):
                render.frame(camera, lo, hi, view=direction, margin=1.1)
                camera.data.type, camera.data.ortho_scale = "ORTHO", (hi - lo).length * 1.1
                row = []
                for i, value in enumerate(frames(action, count)):
                    _set_frame(value)
                    row.append(_pixels(render.render(Path(scratch) / f"{i}.png")))
                cells.append(row)
            name = action.name if action else "static"
            made[name] = _save(_grid(cells), out_dir / f"{Path(model).stem}_{name}.png")
    return made


def _pixels(path):
    """RGBA rows of a PNG, top row first, as float32 (height, width, 4)."""
    image = bpy.data.images.load(str(path), check_existing=False)
    width, height = image.size
    buffer = np.empty(width * height * 4, dtype=np.float32)
    image.pixels.foreach_get(buffer)
    bpy.data.images.remove(image)
    return np.flipud(buffer.reshape(height, width, 4))


def _grid(cells):
    return np.concatenate([np.concatenate(row, axis=1) for row in cells], axis=0)


def _save(pixels, path):
    height, width = pixels.shape[:2]
    image = bpy.data.images.new(path.stem, width, height, alpha=True)
    image.pixels.foreach_set(np.flipud(pixels).ravel())
    path.parent.mkdir(parents=True, exist_ok=True)
    image.filepath_raw, image.file_format = str(path), "PNG"
    image.save()
    bpy.data.images.remove(image)
    return path


def sheet_issues(path, frame, grid=None):
    """Check a sprite sheet: size a whole number of frames, the grid when given (columns, rows), transparency,
    and every frame non-empty with a clear border (a sprite touching its frame edge is clipped or bleeds)."""
    path = Path(path)
    if not path.exists():
        return [f"no such file: {path}"]
    alpha = _pixels(path)[..., 3]
    height, width = alpha.shape
    fw, fh = frame
    if width % fw or height % fh:
        return [f"{width}x{height} is not a whole number of {fw}x{fh} frames"]
    cols, rows = width // fw, height // fh
    issues = [f"grid is {cols}x{rows}, expected {grid[0]}x{grid[1]}"] if grid and tuple(grid) != (cols, rows) else []
    if alpha.min() >= 1.0:
        return issues + ["no transparent pixels: export RGBA with a transparent background"]
    for r in range(rows):
        for c in range(cols):
            cell = alpha[r * fh:(r + 1) * fh, c * fw:(c + 1) * fw]
            if cell.max() == 0:
                issues.append(f"frame row {r} column {c} is empty")
            elif max(cell[0].max(), cell[-1].max(), cell[:, 0].max(), cell[:, -1].max()) > 0:
                issues.append(f"frame row {r} column {c} touches its edge")
    return issues
