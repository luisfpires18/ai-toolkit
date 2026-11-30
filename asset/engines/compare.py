"""Compare what an engine reported after importing the smoke fixtures with what Blender built.

Plain Python (no bpy), so it runs in engines/smoke.py and in the CI tests (tests/test_engine_compare.py), which feed
it recorded engine reports. compare() returns one row per check: {"engine", "fixture", "check", "status", "detail"}
with status "pass", "fail" or "not run". An engine that did not run is never a pass.
"""
FILES = {"unity": "fbx", "unreal": "fbx", "godot": "glb"}
# Which side of each triangle's winding (cross(b - a, c - a) of the engine's own vertex data) the stored normals
# sit on for a correct, outward-facing mesh, measured in the first full run (2026-11-14). It differs because Unity
# mirrors X on import and keeps the triangle order. A mesh imported inside out shows the other side.
NORMAL_SIDE = {"unity": "along", "unreal": "against", "godot": "against"}
# Unreal turns the armature object itself into a root bone above the skeleton's own root.
EXTRA_BONES = {"unreal": 1}
TOLERANCE = 0.002  # metres, scaled to the engine's unit
SIZE_TOLERANCE = 0.01  # relative
LENGTH_TOLERANCE = 0.001  # seconds
POSE_TOLERANCE = 0.01  # metres: a bone's position after playback


def to_engine(point, axes):
    """A Blender point in an engine's axes and unit: axes maps each Blender axis to a signed engine axis."""
    scale = 100.0 if axes.get("unit") == "cm" else 1.0
    out = [0.0, 0.0, 0.0]
    for i, axis in enumerate("xyz"):
        target = axes[axis]
        sign = -1.0 if target.startswith("-") else 1.0
        out["xyz".index(target[-1])] = sign * point[i] * scale
    return out


def _row(engine, fixture, check, ok, detail=""):
    return {"engine": engine, "fixture": fixture, "check": check, "status": "pass" if ok else "fail",
            "detail": detail}


def _main_mesh(model):
    meshes = model.get("meshes") or []
    for mesh in meshes:
        if str(mesh.get("name", "")).endswith("LOD0"):
            return mesh
    return meshes[0] if meshes else None


def _vector(value):
    return isinstance(value, list) and len(value) == 3 and all(isinstance(v, (int, float)) for v in value)


def _required(engine, fixture):
    """The mesh fields a report must carry for a fixture: Unreal's skeletal import of the rig reports no triangles,
    normals or transform, and Unreal static meshes have no transform of their own."""
    fields = {"materials": list, "size": "vector"}
    if not (engine == "unreal" and fixture == "lamp"):
        fields.update(triangles=int, normals_along_winding=int, normals_against_winding=int)
    if engine != "unreal" and fixture != "lamp":
        fields.update(rotation="vector", scale="vector")
    if fixture == "marker":
        fields["centres"] = dict
    return fields


def _field_issues(engine, fixture, mesh, model):
    missing = []
    for key, kind in _required(engine, fixture).items():
        value = mesh.get(key)
        ok = _vector(value) if kind == "vector" else isinstance(value, kind) and not isinstance(value, bool)
        if not ok:
            missing.append(key)
    if fixture == "lamp" and not isinstance(model.get("clips"), list):
        missing.append("clips")
    if fixture == "lamp" and not isinstance(model.get("bones", 0) or
                                            max((m.get("bones", 0) for m in model.get("meshes", [])), default=0),
                                            int):
        missing.append("bones")
    if fixture == "hammer_lods" and engine == "unity" and not isinstance(model.get("lod_group"), int):
        missing.append("lod_group")
    return missing


def _close(a, b, tolerance):
    return all(abs(x - y) <= tolerance for x, y in zip(a, b))


def _clip_found(name, clips):
    # Unity keeps the take name, Godot the NLA track name, Unreal joins mesh and take (test_lampidle).
    return any(c == name or c.endswith(f"|{name}") or c.endswith(name) for c in clips)


def compare(engine, report, expected):
    """Rows for every check of one engine's report (None: the engine did not run)."""
    fixtures = [k for k in ("marker", "hammer_lods", "panel", "lamp") if k in expected]
    if report is None:
        return [{"engine": engine, "fixture": "*", "check": "run", "status": "not run",
                 "detail": "engine not found or not started"}]
    rows = []
    if report.get("error"):
        rows.append(_row(engine, "*", "run", False, report["error"][:500]))
    axes = expected["axes"][engine]
    unit = 100.0 if axes.get("unit") == "cm" else 1.0
    models = report.get("models", {})
    sides = []
    for fixture in fixtures:
        want = expected[fixture]
        model = models.get(want[FILES[engine]])
        if model is None:
            rows.append(_row(engine, fixture, "imported", False, f"{want[FILES[engine]]} missing from the report"))
            continue
        mesh = _main_mesh(model)
        if mesh is None:
            rows.append(_row(engine, fixture, "imported", False, "no mesh in the report"))
            continue
        missing = _field_issues(engine, fixture, mesh, model)
        if missing:
            rows.append(_row(engine, fixture, "report complete", False, f"missing or malformed: {missing}"))
            continue
        if "materials" in mesh:
            got = sorted(m for m in mesh["materials"] if m)
            rows.append(_row(engine, fixture, "materials", got == want["materials"], f"{got} vs {want['materials']}"))
        if "triangles" in mesh:
            rows.append(_row(engine, fixture, "triangles", mesh["triangles"] == want["triangles"],
                             f"{mesh['triangles']} vs {want['triangles']}"))
        if "size" in mesh:
            size = [abs(v) for v in to_engine(want["dimensions"], axes)]
            ok = all(abs(g - w) <= SIZE_TOLERANCE * max(w, 1e-9) for g, w in zip(mesh["size"], size))
            rows.append(_row(engine, fixture, "scale", ok, f"{[round(v, 4) for v in mesh['size']]} vs "
                                                           f"{[round(v, 4) for v in size]}"))
        if "rotation" in mesh and fixture != "lamp":
            ok = _close(mesh["rotation"], [0, 0, 0], 1e-3) and _close(mesh["scale"], [1, 1, 1], 1e-4)
            rows.append(_row(engine, fixture, "identity transform", ok,
                             f"rotation {mesh['rotation']}, scale {mesh['scale']}"))
        if "normals_along_winding" in mesh:
            along, against = mesh["normals_along_winding"], mesh["normals_against_winding"]
            total = along + against
            side = "along" if along >= against else "against"
            share = max(along, against) / total if total else 0.0
            sides.append(side)
            rows.append(_row(engine, fixture, "normals", total > 0 and share >= 0.99 and side == NORMAL_SIDE[engine],
                             f"{along} along and {against} against the winding; expected {NORMAL_SIDE[engine]}"))
        if fixture == "marker":
            centres = mesh.get("centres", {})
            for name, point in want["centres"].items():
                target = to_engine(point, axes)
                got = centres.get(name)
                rows.append(_row(engine, fixture, f"axes: {name}", got is not None and
                                 _close(got, target, TOLERANCE * unit), f"{got} vs {target}"))
            if "Front" in centres and "Base" in centres:
                front = [a - b for a, b in zip(centres["Front"], centres["Base"])]
                axis = max(range(3), key=lambda i: abs(front[i]))
                found = ("+" if front[axis] > 0 else "-") + "xyz"[axis]
                rows.append(_row(engine, fixture, "front", found == axes["front"], f"{found} vs {axes['front']}"))
        if fixture == "hammer_lods" and engine == "unity":
            rows.append(_row(engine, fixture, "LOD group", model.get("lod_group") == want["lods"],
                             f"{model.get('lod_group')} vs {want['lods']}"))
        if fixture == "lamp":
            bones = model.get("bones", 0) or max((m.get("bones", 0) for m in model.get("meshes", [])), default=0)
            target = want["bones"] + EXTRA_BONES.get(engine, 0)
            rows.append(_row(engine, fixture, "bones", bones == target, f"{bones} vs {target}"))
            clips = model.get("clips", [])
            missing = [c for c in want["clips"] if not _clip_found(c, clips)]
            rows.append(_row(engine, fixture, "clips", not missing, f"{clips}; missing {missing}"))
    for file, item in expected.get("textures", {}).items():
        want = item.get(engine, {})
        got = report.get("textures", {}).get(file)
        if not isinstance(got, dict):
            rows.append(_row(engine, file, "texture settings", False, f"{got}"))
            continue
        wrong = {k: (got.get(k), v) for k, v in want.items() if str(got.get(k)).lower() != str(v).lower()}
        rows.append(_row(engine, file, "texture settings", not wrong, f"{wrong or want}"))
    if engine == "unity":
        urp = report.get("urp") if isinstance(report.get("urp"), dict) else {}
        maps = set(item["kind"] for item in expected.get("textures", {}).values())
        slots = urp.get("slots", {})
        needed = {"_BaseMap": "base_color", "_BumpMap": "normal", "_MetallicGlossMap": "metallic_smoothness"}
        empty = [s for s, kind in needed.items() if kind in maps and not slots.get(s)]
        ok = (urp.get("available") and urp.get("material_shader") == "Universal Render Pipeline/Lit" and not empty
              and "_NORMALMAP" in urp.get("keywords", []))
        rows.append(_row(engine, "panel", "URP Lit material", bool(ok),
                         f"shader {urp.get('material_shader')}, empty slots {empty}, keywords {urp.get('keywords')}"))
    return rows + _playback(engine, report, expected) + _sprites(engine, report, expected)


def _playback(engine, report, expected):
    """Unity: the humanoid imports as a valid Humanoid avatar, each clip at Blender's length. Godot: each clip's
    length, and the bone positions after AnimationPlayer played it for that length against Blender's pose at the
    clip's last frame. Unreal playback is not checked."""
    want = expected.get("humanoid")
    if engine not in ("unity", "godot") or not want:
        return []
    playback = report.get("playback")
    if not isinstance(playback, dict):
        return [_row(engine, "humanoid", "playback reported", False, f"{playback}")]
    rows = []
    if engine == "unity":
        avatar = playback.get("avatar") if isinstance(playback.get("avatar"), dict) else {}
        rows.append(_row(engine, "humanoid", "Humanoid avatar", bool(avatar.get("valid") and avatar.get("human")),
                         f"{avatar or playback.get('error')}"))
        clips = playback.get("clips")
    else:
        clips = playback.get(want["glb"])
    clips = clips if isinstance(clips, dict) else {}
    for name, length in want["clips"].items():
        got = next((v for c, v in clips.items() if _clip_found(name, [c])), None)
        seconds = got.get("length") if isinstance(got, dict) else None
        ok = isinstance(seconds, (int, float)) and abs(seconds - length) <= LENGTH_TOLERANCE
        rows.append(_row(engine, "humanoid", f"clip length: {name}", ok, f"{seconds} s vs {length} s"
                                                                           f"{'' if got else f'; clips {sorted(clips)}'}"))
        if engine == "godot":
            pose = got.get("pose") if isinstance(got, dict) and isinstance(got.get("pose"), dict) else {}
            off = {}
            for bone, point in want["final_pose"][name].items():
                target = to_engine(point, expected["axes"][engine])
                if not (_vector(pose.get(bone)) and _close(pose[bone], target, POSE_TOLERANCE)):
                    off[bone] = (pose.get(bone), [round(v, 4) for v in target])
            rows.append(_row(engine, "humanoid", f"final pose: {name}", not off,
                             f"{len(want['final_pose'][name]) - len(off)} bones within {POSE_TOLERANCE} m"
                             f"{f'; off {off}' if off else ''}"))
    return rows


def _sprites(engine, report, expected):
    """Godot: the SpriteFrames .tres loads with each animation's frame count, every frame textured, at the fps."""
    want = expected.get("sprites")
    if engine != "godot" or not want:
        return []
    got = (report.get("sprites") or {}).get(want["tres"])
    if not isinstance(got, dict):
        return [_row(engine, "sprites", "SpriteFrames loaded", False, f"{want['tres']}: {got}")]
    wrong = {}
    for name in sorted(set(want["animations"]) | set(got)):
        item = got.get(name) if isinstance(got.get(name), dict) else {}
        count = want["animations"].get(name)
        if not (item.get("frames") == count and item.get("textured") == count and item.get("speed") == want["fps"]):
            wrong[name] = (item or None, count)
    return [_row(engine, "sprites", "SpriteFrames frame counts", not wrong,
                 f"{len(want['animations'])} animations at {want['fps']} fps" + (f"; wrong {wrong}" if wrong else ""))]


def passed(rows):
    """True only when every row passed: a 'not run' row is not a pass."""
    return bool(rows) and all(r["status"] == "pass" for r in rows)
