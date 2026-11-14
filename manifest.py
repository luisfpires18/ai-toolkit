"""The record of what a build produced: one JSON per asset, and a folder index derived from them.

The per-asset file beside the FBX is authoritative and written whole. The folder's `manifest.json` is an index a
game's import code reads; a build updates only its own entry and keeps the others, as woo-runeforge's
`build_weapons.py` already does, and it can be rebuilt from the per-asset files at any time.

The `unity` block on each texture states the importer settings a consumer has to apply. It is data for a game
repository to act on, not a change to one: a baked normal map imported with Unity's defaults is read as colour
and comes out wrong, and nothing in this repository can fix that from here.
"""
import hashlib
import json
from pathlib import Path

import bpy

SCHEMA = 1
INDEX = "manifest.json"

# What Unity's importer must be told for each kind of map. Everything but colour is data, so sRGB has to be off.
UNITY_IMPORT = {
    "base_color": {"textureType": "Default", "sRGBTexture": True},
    "emission": {"textureType": "Default", "sRGBTexture": True},
    "normal": {"textureType": "NormalMap", "sRGBTexture": False},
    "roughness": {"textureType": "Default", "sRGBTexture": False},
    "metallic": {"textureType": "Default", "sRGBTexture": False},
    "ao": {"textureType": "Default", "sRGBTexture": False},
    "metallic_smoothness": {"textureType": "Default", "sRGBTexture": False, "alphaSource": "FromInput"},
    "orm": {"textureType": "Default", "sRGBTexture": False},
}

# The slots URP Lit has. A map with no slot here has no consumer in Unity today; see validate.urp_issues.
URP_SLOTS = {"base_color": "_BaseMap", "normal": "_BumpMap", "emission": "_EmissionMap",
             "metallic_smoothness": "_MetallicGlossMap", "ao": "_OcclusionMap"}


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def texture_entry(path, kind, relative_to=None):
    """One row of the textures list: what the file is, how to read it, and what it hashed to."""
    path = Path(path)
    image = bpy.data.images.load(str(path), check_existing=False)
    try:
        size = list(image.size)
        depth = image.depth // (4 if image.depth % 3 else 3)  # bits per channel, from bits per pixel
    finally:
        bpy.data.images.remove(image)
    return {"file": path.relative_to(relative_to).as_posix() if relative_to else path.name,
            "map": kind, "size": size, "bit_depth": depth,
            "color_space": "sRGB" if kind in ("base_color", "emission") else "linear",
            "sha256": digest(path), "unity": UNITY_IMPORT.get(kind, {})}


def build(asset_id, mesh, materials, textures=(), renders=None, provenance=None, checks=None, passed=None,
          rig=None, lods=None, budget=None):
    """Assemble the per-asset record. `mesh` and `materials` come from the caller, which knows what it built.
    `rig` (from rig_entry), `lods` (from lod_entry) and `budget` (from validate.budget) are added only when given, so other records stay the same."""
    report = checks or {}
    data = {"schema": SCHEMA, "asset_id": asset_id, "mesh": mesh, "materials": list(materials),
            "textures": list(textures), "renders": renders or {}, "provenance": provenance or {},
            "checks": report, "passed": passed if passed is not None else not any(report.values())}
    if rig is not None:
        data["rig"] = rig
    if lods is not None:
        data["lods"] = lods
    if budget is not None:
        data["budget"] = budget
    return data


def lod_entry(lods, heights=None):
    """Per LOD of a chain (LOD0 first): name, triangles, deviation from LOD0 in metres and Unity screen height."""
    from . import lod, validate

    heights = heights or lod.screen_heights(len(lods))
    if len(heights) != len(lods):
        raise ValueError(f"{len(lods)} LODs but {len(heights)} screen heights")
    return [{"name": o.name, "triangles": validate.triangle_count(o),
             "deviation": 0.0 if i == 0 else round(lod.deviation(lods[0], o), 6), "screen_height": h}
            for i, (o, h) in enumerate(zip(lods, heights))]


def rig_entry(arm):
    """What a rigged asset carries: bone count, root, a digest of rig.skeleton(), and per clip its name, whole
    frame range, the scene's frame rate and whether it loops."""
    from . import anim, rig

    rows = rig.skeleton(arm)
    fps = bpy.context.scene.render.fps / bpy.context.scene.render.fps_base
    return {"bones": len(rows), "root": next(r[0] for r in rows if r[1] is None),
            "skeleton_sha256": hashlib.sha256(json.dumps(rows).encode()).hexdigest(),
            "clips": [{"name": c.name, "frames": [int(c.frame_range[0]), int(c.frame_range[1])], "fps": fps,
                       "loop": bool(c.get("woo_loop"))} for c in anim.clips(arm)]}


def write(path, data):
    """Write the per-asset file whole; returns the path."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1, sort_keys=False) + "\n")
    return path


def read(path):
    return json.loads(Path(path).read_text())


def index(folder, entries, name=INDEX):
    """Merge `entries` into the folder index, keeping the entries of assets this run did not rebuild."""
    path = Path(folder) / name
    merged = {}
    if path.exists():
        existing = json.loads(path.read_text())
        merged = existing.get("assets", existing) if isinstance(existing, dict) else {}
    merged.update(entries)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"schema": SCHEMA, "assets": dict(sorted(merged.items()))}, indent=1) + "\n")
    return path


def index_entry(data):
    """The small part of an asset's record that belongs in the folder index."""
    mesh = data.get("mesh", {})
    return {data["asset_id"]: {"mesh": mesh.get("file"), "triangles": mesh.get("triangles"),
                               "kind": data.get("kind", mesh.get("kind")),
                               "manifest": f"{Path(mesh.get('file', data['asset_id'])).stem}.json"}}
