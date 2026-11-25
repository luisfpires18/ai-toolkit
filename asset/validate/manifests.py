"""Asset manifest checks: budget, LOD, rig, engine and URP entries."""
import re
from pathlib import Path


def manifest_issues(path):
    """A manifest that matches what is on disk: the schema is known, every file it lists exists, and every
    texture's hash still matches. An index is checked against the per-asset files it names."""
    from .. import manifest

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
    from .. import manifest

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
    from .. import manifest

    return [f"{texture.get('file')} ({texture.get('map')}) has no URP Lit slot"
            for texture in data.get("textures", []) if texture.get("map") not in manifest.URP_SLOTS]


def _engine_entry_issues(entry, folder):
    """The shape manifest.engine_entry writes, for known engines, with each engine's file on disk."""
    from .. import manifest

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
