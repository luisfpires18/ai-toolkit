# Asset toolkit features & technical notes

Part of `asset/`; start at [README.md](README.md) or [API.md](API.md). Non-obvious behaviors and gotchas per subsystem.

## UVs
- `uv.unwrap(obj, padding=8, size=1024)` runs Smart UV Project, equalizes texel density, and packs with pixel padding at `size`. `validate.uv_island_issues` checks 0..1 bounds, overlaps, border padding, and island cap.
- Texel density is advisory per asset: `uv.set_texel_density` never shrinks UVs below fit; if a target does not fit at `size`, it returns `fits: False` with the required texture size (reported by `density_issues`).
- `geometry.uv_unwrap` keeps fractional margin and no repacking for legacy callers.

## Baking procedural materials
```python
maps = bake.bake_maps(low, ("base_color", "normal"), high=high, out_dir=out, size=1024)
```
FBX carries only flat Principled values; baking captures procedural shading and high-to-low normal detail into 8-bit PNGs (CPU Cycles, fixed seed, no denoising; sRGB for `base_color`/`emission`, linear for all others).
- **Metals & EMIT route:** Blender has no metallic bake type and `DIFFUSE` bakes black for metals. `base_color`, `metallic`, and `emission` route their Principled input through an Emission shader and bake `EMIT`.
- **Target selection & isolation:** every material needs the target image node active and selected (otherwise Blender silently leaves a black image; `bake_map` raises instead). The target object is isolated during baking so coincident geometry does not poison AO/cage rays.
- **Cage vs straight rays:** `cage=True` (default) balloons along smoothed vertex normals (Blender ignores `max_ray_distance`)—best for rounded low-poly meshes. Flat-shaded hard-surface meshes with shallow cut-in detail need `cage=False` with tiny `cage_extrusion` and bounded `max_ray_distance`. Verify new ray settings by baking low-poly onto an untouched copy of itself (must bake flat).
- **Normal-map orientation:** `validate.normal_map_issues` checks unit-length outward vectors, and checks OpenGL (+Y) green direction against `tests/fixtures/dome_normal_opengl.png` (`tests/fixtures/make_normal_fixture.py`).

## Carving & engraving
```python
plate = carve.difference(plate, [bore_a, bore_b])
carve.finish_edges(plate, 0.001, segments=2)
carve.engrave(high, faces=lambda f: f.normal.z > 0.9, width=0.004, depth=0.0012, border=0.02)
carve.engrave_profile(high, loop, width=0.005, depth=0.0012, surface=0.014, floor=0.001)
```
- **Solver selection:** `solver="auto"` uses fast `MANIFOLD` only when target and all cutters are closed (on open meshes `MANIFOLD` silently destroys geometry), falling back to `EXACT`; requesting `MANIFOLD` on an open mesh raises. Recorded as `woo_solver`.
- **Checked booleans:** results run `mesh_issues`, `interior_face_issues`, optional `shell_issues`, and verify the operation actually changed volume as expected (missing cutters or non-touching operands raise).
- **`finish_edges`:** clamps bevel overlap, validates, and compares against an unclamped copy to report silent narrowing.
- **`self_intersection_issues`:** spatial-grid triangle pair check with pair `limit`; exhausting the budget fails (never passes silently).
- **`engrave` / `emboss`:** insets along face normals (`width` makes a border groove; omit `width` for a recessed panel). Insets from every face edge including holes; refuses folding borders without mutating mesh. Produces square walls (mesh detail only—invisible to straight-ray normal maps).
- **`engrave_profile`:** sweeps a boolean cutter along a 2D path in `XY`/`XZ`/`YZ`; pass `floor` narrower than `width` to slope walls so a normal map captures the groove. No built-in text/fonts (licensing belongs to each game repo).
- **Repeat & mirror:** `geo.repeat`, `geo.mirror_seam` (open half-shape -> one closed solid), `geo.mirror_copy` (two shells). Mirroring applies transforms first and mirrors across the **world** plane. Use `carve.union` to weld two solids.

## Rigging & clips
```python
bones = [rig.bone("spine", (0, 0, 0), (0, 0, 0.4)),
         *rig.chain(["arm.L", "hand.L"], [(0.05, 0, 0.35), (0.25, 0, 0.35), (0.35, 0, 0.35)], parent="spine")]
arm = rig.armature("Rig", rig.mirror(bones))
rig.bind(mesh, arm)
anim.clip(arm, "idle", {"shade": [(1, {"rotation": (0, 0, 0)}), (24, {"rotation": (0.2, 0, 0)}), (48, {"rotation": (0, 0, 0)})]}, loop=True)
export.fbx_rig("out/lamp/test_lamp.fbx", arm, [mesh])
```
- `rig.armature` rejects duplicate names, unknown/out-of-order parents, bones < 0.1 mm, and disconnected connected-bones.
- `rig.bind` supports `"AUTO"` (heat weighting) or a callable `co -> {bone: weight}`, drops weights < `0.0001`, caps at `max_influences` (default 4), normalizes sums to 1, and raises on any unweighted vertex.
- `anim.clip` keys quaternions on whole frames on its own NLA track and leaves no active action so clips never stack (`loop=True` sets `woo_loop` and cycles curves). `anim.fcurves` reads Blender 5 layered actions (`action.layers[...].strips[...].channelbags`).
- `validate.bone_issues` enforces 1 root, ASCII names without spaces or `|`, mirrored `.L`/`.R` twins, deform bones under deform parents, and budgets. `validate.skin_issues` checks normalization, influence caps, and unused deform bones.
- `validate.fbx_rig_issues` round-trips the exported FBX into the scene (cleaning up afterward) and compares bone hierarchy/rest heads, clip ranges, and deformed mesh vertices frame-by-frame.

## LODs, batching & budgets
```python
lods = lod.lod_chain(mesh, ratios=(0.5, 0.25))           # or lod.adaptive_chain(mesh, contract)
validate.lod_issues(lods, max_deviation=0.002)
export.fbx("out/test_hammer_lods.fbx", lods)
row = geo.batch(props, "props_row")
validate.budget_report([mesh], textures, max_triangles=3000, max_draw_calls=3, max_texture_mib=8)
```
- Collapse decimation preserves UVs, material slots, and custom normals (planar dissolve is avoided because it increases deviation). `lod.adaptive_chain` bisects per connected shell while preserving `thin_faces`.
- `lod_issues` checks naming (`_LOD<n>`), `mesh_issues`, triangle ratio (+10% tolerance), bidirectional surface deviation, 95th-percentile area-weighted normal deviation, materials, and UVs. `screen_heights` outputs Unity LOD Group ratios (`0.6, 0.3, 0.15, ...`).
- `geo.triangulate` defaults to `SHORTEST_DIAGONAL` quads / `BEAUTY` n-gons (pass `quad_method="BEAUTY"` to avoid thin slivers checked by `triangle_quality_issues`).
- `geo.batch` merges copies sharing material slots to cut draw calls (`validate.draw_calls`). Material atlases are omitted (minimal savings vs rebaking and texel-density loss under SRP Batcher).
- `validate.budget` estimates compressed desktop VRAM with full mip chain (BC7 colour 1 B/px, BC5 normal 1 B/px, BC4 roughness/metallic/AO 0.5 B/px; plus RGBA8 uncompressed reference).

## glTF, engine presets & smoke tests
```python
export.for_engine("godot", "out/test_hammer", [mesh])    # .glb for Godot, .fbx for Unity/Unreal
manifest.build(..., engines=manifest.engine_entry({"unity": "a.fbx", "unreal": "a.fbx", "godot": "a.glb"}, kinds))
```
- `export.gltf` selects target objects cleanly, restores prior selection, maps Blender `(x,y,z)` -> glTF `(x,z,-y)`, and slides clips to time `0`. `validate.gltf_issues` parses the GLB directly without reimporting.
- `validate.unreal_issues` checks Unreal naming, lightmap UV, and closed/convex `UCX_<name>_<nn>` colliders; `validate.godot_issues` flags unintended Godot import suffixes (`-col`, `-noimp`, `-navmesh`, etc.).
- `manifest.engine_entry` stores per-engine files, measured axis mappings (`ENGINE_AXES`), and texture importer settings (`ENGINE_IMPORT`, including Unreal green-channel flip for OpenGL normals).
- `python asset/cli.py engine smoke [--engines unity unreal godot]` runs headless fixture imports in local engines (`UNITY_BIN`, `UNREAL_BIN`, `GODOT_BIN`), comparing against `expected.json`. Recorded reports live in `asset/engines/results/`; `tests/test_engine_compare.py` replays and faults copies in CI.

## Manifests & URP checks
- Per-asset `<asset>.json` records mesh stats, materials, textures (size, colour space, SHA-256, importer settings), renders, provenance, and checks. Folder `manifest.json` indexes per-asset files without overwriting other entries.
- `validate.manifest_issues` verifies files on disk, texture hashes, material map references, and index consistency.
- `validate.urp_issues` checks URP Lit rules (sRGB vs linear, importer flags, smoothness packed in `_MetallicGlossMap` alpha); `validate.urp_unconsumed` reports source maps without a direct URP slot (e.g. standalone metallic/roughness).
