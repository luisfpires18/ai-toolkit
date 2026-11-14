# Blender toolkit

Shared Blender Python for building game assets in the Weapons of Order repositories: mesh construction, materials, studio renders, FBX export and technical validation. It runs in Blender's own Python (`bpy`) and needs no Blender MCP, no Claude, no network, no pip packages and no add-ons beyond the FBX add-on that ships enabled with Blender.

**Tested with Blender 5.2.3 LTS** (Windows 11 locally; Linux in CI, `.github/workflows/blender-toolkit.yml`). The version is `TESTED_BLENDER` in `__init__.py`; importing the toolkit under another minor version prints a warning. Toolkit version: `__version__` (0.6.0).

## Modules

| Module | Holds |
|---|---|
| `__init__.py` | `reset_scene()` (factory settings, metric units; refuses in an interactive Blender), `toolkit_commit()`, version |
| `geometry.py` | `repeat`, `mirror_seam`, `mirror_copy`, `shells`; `mesh_object`, `loft` (cross-sections, optional tip), `lathe` (revolved profile), `box`, `rect`; live `bevel`, `weighted_normals`, `smooth_by_angle`; `clean`, `recalc_normals`, `triangulate`; `apply_modifiers`, `apply_transforms`, `pivot_to_origin`, `bounds`; `uv_unwrap`; `export_copy` (joined, baked, triangulated copy; sources stay editable) |
| `carve.py` | `difference`, `union`, `intersect` with the solver chosen from the geometry and the result checked; `finish_edges` for the edges a cut leaves; `engrave`, `emboss` and `engrave_profile` |
| `uv.py` | `unwrap` (smart project, even island scale, pack), `pack`, `texel_density`, `set_texel_density`, `uv_bounds`; padding is in pixels at a stated texture size |
| `materials.py` | `pbr` (one Principled BSDF), procedural `metal`, `leather`, `wood`; `METALS` (measured linear base colours), `hex_color` (sRGB hex to linear) |
| `bake.py` | `bake_map` / `bake_maps` (base colour, normal, roughness, metallic, AO, emission, with high-to-low through Blender's automatic cage or straight along each face's normal), `pack_metallic_smoothness` (Unity) and `pack_orm` (glTF), `baked_material`, `setup` |
| `render.py` | `studio` (CPU Cycles, gradient studio world, three-light rig carried by the camera), `frame`, `render`, `reference_views`, `comparison_views`, `detail_views` (named world boxes, optionally with another material such as the baked one); `VIEWS`: front, back, side, top, three_quarter, isometric |
| `rig.py` | `bone`, `chain`, `mirror` (skeletons as plain values), `armature`, `organize` (bone collections), `skeleton` (a stable record), `bind` (automatic or scripted weights, limited and normalized), `weights` |
| `anim.py` | `clip` (keyed clip on its own NLA track), `clips`, `solo`, `pose_at`, `deformed`, `frames`, `fcurves`, `bone_path` |
| `lod.py` | `lod_chain` (collapse-decimated `<base>_LOD<n>` copies), `deviation`, `normal_deviation`, `screen_heights` |
| `export.py` | `fbx` with `FBX_SETTINGS`; `fbx_rig` with `FBX_RIG_SETTINGS`; `gltf` with `GLTF_SETTINGS`; `PRESETS`, `for_engine`; `provenance` and `stamp` (custom properties that travel in the FBX and the `.blend`) |
| `manifest.py` | `build` (optional `rig`, `lods`, `budget`, `engines`), `engine_entry`, `ENGINE_AXES`, `ENGINE_IMPORT`, `rig_entry`, `lod_entry`, `write`, `read`, `texture_entry`, `index`, `index_entry`; `UNITY_IMPORT` (importer settings per map kind), `URP_SLOTS` |
| `validate.py` | `asset_report` / `passed`; `bone_issues`, `skin_issues`, `clip_issues`, `fbx_rig_issues`, `rig_report`; `lod_issues`; `triangle_quality_issues`, `draw_calls`, `texture_memory`, `budget`, `budget_report`; `gltf_issues`, `unreal_issues`, `godot_issues`; `mesh_issues`, `transform_issues`, `bounds_issues`, `material_issues`, `pbr_issues`, `uv_issues`, `uv_island_issues`, `density_issues`, `island_count`, `budget_issues`, `shell_count` / `shell_issues`, `interior_face_issues`, `ngon_issues`, `self_intersection_issues`, `feature_size_issues`, `texture_issues`, `normal_map_issues`, `manifest_issues`, `urp_issues`, `urp_unconsumed`, `fbx_issues` (reads the FBX back, corner normals included); `stats`, `fingerprint` |

Conventions: metres, +Z up, the asset's front faces -Y. `FBX_SETTINGS` is the export call woo-runeforge and woo-rts already use (`FBX_SCALE_ALL`, forward `-Z`, up `Y`, baked space transform, face smoothing, `STRIP` paths), plus triangulation on export.

Export meshes are triangulated by `export_copy` before the FBX is written, because the exporter's own triangulation recomputes corner normals and throws away baked custom normals, such as a Weighted Normal result (up to 12 degrees off, measured on the proof asset's head). `validate.fbx_issues` compares the file's normals with the mesh and reports that kind of loss.

## Run in background mode

From the repository root, with `BLENDER_BIN` set if Blender is not on PATH (`SETUP.md`, "Blender"):

```bash
bash scripts/blender.sh toolkit/blender/tests/run.py
```

```bash
bash scripts/blender.sh toolkit/blender/examples/hammer.py --size 512
```

`scripts/blender.sh` runs `blender --background --python-exit-code 1 --python <script> -- <args>`, so a failing script or test exits 1. Scripts start with `reset_scene()`, which loads factory settings: the owner's startup file, preferences and add-ons cannot change the result, and Blender's online access stays off. In a live Blender (for example through the MCP) `reset_scene()` refuses, because it would discard the open file. Phase scripts that edit a master `.blend` (`modules/blender.md`) skip `reset_scene()` and use the other helpers unchanged.

An asset script follows the proof asset's shape: build sources with live modifiers, `export_copy` them into one mesh, set the pivot, unwrap, `stamp` provenance, `validate.asset_report`, `export.fbx`, `validate.fbx_issues`, then `render.reference_views` for review.

## Use from another repository

Pin a commit and extract only `toolkit/blender/` into an ignored folder. Only this fetch uses the network (and `gh` signed in with access to this private repository); builds run offline from the copy.

1. Commit the pin, a full commit SHA from `main` of this repository, as `Tools/blender-toolkit.ref`, and ignore `Tools/.blender-toolkit/`.
2. Fetch it once per clone and after each pin change (Git Bash):

   ```bash
   ref=$(cat Tools/blender-toolkit.ref); dest=Tools/.blender-toolkit
   rm -rf "$dest" && mkdir -p "$dest"
   gh api "repos/luisfpires18/ai-workflow/tarball/$ref" | tar -xz -C "$dest" --strip-components=1 --wildcards '*/toolkit/blender/*'
   echo "$ref" > "$dest/toolkit/blender/REF"
   ```

   `REF` makes `toolkit_commit()`, and so every stamped asset, record the exact toolkit commit.
3. In each build script, put the folder that holds `toolkit/` on the path:

   ```python
   sys.path.insert(0, str(Path(__file__).resolve().parent / ".blender-toolkit"))
   from toolkit.blender import geometry as geo, materials as mat, export, validate, reset_scene
   ```

Upgrading means changing the pin in a reviewed PR and rebuilding; a geometry change shows as a new `fingerprint` and triangle count.

### Example: woo-runeforge (not added to that repository)

woo-runeforge weapons have the grip centre at the origin, length along +Z, one triangulated mesh per FBX, lowercase file names and material names that exist in `Assets/Models/materials.json`. A builder there could read:

```python
"""Tools/build_test_blade.py: blender -b --factory-startup -P Tools/build_test_blade.py -- <Assets/Models>"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / ".blender-toolkit"))
from toolkit.blender import geometry as geo, materials as mat, export, validate, reset_scene

out = Path(sys.argv[sys.argv.index("--") + 1])
reset_scene()
steel = mat.metal("OldSteel", mat.METALS["iron"], roughness=0.55)
grip = mat.leather("Leather")
blade = geo.loft("blade", [(0.10, geo.rect(0.022, 0.004)), (0.55, geo.rect(0.018, 0.003))], tip=(0, 0, 0.66))
handle = geo.lathe("handle", [(0.0, -0.09), (0.014, -0.085), (0.013, 0.10), (0.0, 0.10)], 16)
for part, material in ((blade, steel), (handle, grip)):
    part.data.materials.append(material)
    geo.bevel(part, 0.001)
asset = geo.export_copy([blade, handle], "test_blade")
geo.pivot_to_origin(asset, (0, 0, 0))          # grip centre already at the origin
geo.uv_unwrap(asset)
export.stamp([asset], export.provenance("Tools/build_test_blade.py", asset_id="test_blade"))
report = validate.asset_report(asset, materials=("OldSteel", "Leather"), max_triangles=800)
report["fbx"] = validate.fbx_issues(export.fbx(out / "test_blade.fbx", [asset]), asset)
print(validate.stats(asset)["triangles"], report)  # manifest.json wants the triangle count
sys.exit(0 if validate.passed(report) else 1)
```

`ModelImport3D` and `ModelAxisFix` in that repository then import the FBX as they do today.

## UVs for texture work

`uv.unwrap(obj, padding=8, size=1024)` unwraps, gives every island the same texel density and packs it, with the padding asked for in **pixels at that texture size**, because bleeding between islands is a pixel problem. `validate.uv_island_issues` then checks the layout a bake needs: a UV map exists, nothing falls outside 0..1, no two faces overlap, the border is at least the padding, and the island count is within a cap.

Texel density is texels per metre of surface. It is **advisory and belongs to the asset**: a long sword, a building and a small prop do not share one sensible number, so each build states its own target and `validate.density_issues` judges it against that. `uv.set_texel_density` never shrinks an asset's UVs to make a target fit; when the islands cannot hold the density asked for, it keeps the density that does fit and returns `fits: False` with the texture size that would have been needed, which `density_issues` reports. Raising the size or lowering the target is then the build's decision, taken in the open.

`geometry.uv_unwrap` is unchanged from v0.1.0, margin as a fraction and no repacking, for the callers that already use it.

## Baking procedural materials

```python
maps = bake.bake_maps(low, ("base_color", "normal"), high=high, out_dir=out, size=1024)
```

An FBX carries only each material's flat Principled values, so everything a procedural material does with noise, ramps and bump is lost at export. Baking renders that shading into images instead. `high` transfers detail from a high-poly through a cage, which is how a normal map carries shapes the low poly does not have.

Three things about Blender's baking are worth knowing, because each one silently produces a plausible but wrong file, and all three were measured before this module was written:

- **There is no metallic bake type, and the `DIFFUSE` pass is black for a metal**, which has no diffuse albedo. Base colour, metallic and emission are therefore baked by routing that Principled input into an Emission shader and baking `EMIT`, which carries whatever procedural nodes drive the input. On the feasibility panel the `DIFFUSE` pass gave a mean of 0.04 against 0.358 through the emission route.
- **The bake needs an image target that is both active and selected** in every material, or it cancels, reports one `Info:` line and leaves a black image. `bake_map` checks the result and raises instead.
- **Geometry sitting where the target sits occludes it**, which turns AO black and poisons cage rays. The target is isolated for the bake and the scene put back afterwards.

How the rays are cast decides what a high-to-low bake records, and the default suits a rounded low poly that the high poly wraps round. `cage=True` casts from Blender's automatic cage, the low poly ballooned out by `cage_extrusion` along its smoothed vertex normals; Blender ignores `max_ray_distance` then. A flat-shaded hard-surface low poly whose high poly is a copy of it with shallow detail cut in wants `cage=False`: each ray goes straight in along its own face's normal, from `cage_extrusion` off the surface, for at most `max_ray_distance`. Measured on the bracket, the automatic cage tilted rays a median 17 degrees across its long triangles and moved its groove by up to 2 mm in the map, and a 3 mm start put ray origins inside the ribs where they bridge the slot. A detail cut inwards never stands outside the low poly, so the start only needs to clear rounding (the bracket uses 0.01 mm), and the reach only the detail's depth. The check that settled it is worth repeating on any new asset: bake the low poly onto an untouched copy of itself, which must come out flat. Anything the map records then is the bake's own error.

Maps are 8-bit PNG, the format the games already use. Base colour and emission are written sRGB, display-encoded, which is what an engine expects and what Unity's sRGB import flag undoes; every other map is linear data and must be imported with sRGB off. Bakes run on CPU Cycles with a fixed seed and no denoising, so a rerun gives the same image.

`validate.texture_issues` checks a texture file is square, a power of two, the size expected, inside 0..1 and not one flat colour. `validate.normal_map_issues` checks unit-length vectors pointing out of the surface, and, **given a reference fixture, the direction of the green channel**: that cannot be judged from an arbitrary map, since both the OpenGL and the DirectX convention look plausible and average near (0.5, 0.5, 1). The fixture is `tests/fixtures/dome_normal_opengl.png`, a dome baked by this toolkit, regenerated by `tests/fixtures/make_normal_fixture.py`; a test holds the committed file to a fresh bake so it cannot drift.

## Carving

```python
plate = carve.difference(plate, [bore_a, bore_b])      # the cutters are consumed
carve.finish_edges(plate, 0.001, segments=2)           # chamfer the edges the cut left
```

Everything in `geometry` adds material; `carve` takes it away. A boolean is the easiest operation in Blender to get a plausible-looking wrong answer from, so this module refuses to hand one back unchecked:

- **The solver is chosen from the geometry.** `MANIFOLD` is fast (0.03 s against `EXACT`'s 0.36 s on the same cut), but on a mesh that is not closed it destroyed one silently: a plate with a face deleted came back as 5 polygons instead of 31, with no error. So `solver="auto"` uses it only when the target **and every cutter** are closed, `EXACT` otherwise, and `MANIFOLD` asked for by name on anything else raises. The solver that made a mesh is recorded on it as `woo_solver`.
- **The result is checked**, through `mesh_issues`, `interior_face_issues` and optionally `shell_issues`, because valid operands can still produce interior faces or split a part in two.
- **The operation has to have done something, in the way that operation means.** A cutter that misses hands back the original mesh, which passes every other check because it was never broken. What counts as right depends on how the operands sit, so each case is judged on its own terms: a difference must remove volume, a union of separate solids must add it, an intersection whose operand *contains* the target is correct precisely because nothing changed, a union with a contained solid likewise, and operands that never touch are named as a caller's mistake rather than waved through.

`finish_edges` is the bevel for carved geometry. A width wider than the wall between two bores eats through it, and a bevel across the n-gons a boolean leaves can fold back on itself, each giving a mesh that renders plausibly and self-intersects. It clamps overlap, validates the result, and reports whether clamping was doing work, which it establishes by beveling a throwaway copy with clamping off and comparing: a silently narrowed chamfer is not the one that was asked for.

`validate.self_intersection_issues` is the gap v0.1 and v0.2 documented. It tests triangle pairs over a spatial grid, with a `limit` on how many pairs it will try, and **a run that exhausts the budget says so** rather than passing: an empty list is checked and clean, a finding is broken, and the "stopped" message is unknown, which `asset_report` fails on like any other issue.

## Engraving and modular geometry

```python
carve.engrave(high, faces=lambda f: f.normal.z > 0.9, width=0.004, depth=0.0012, border=0.02)  # a groove
carve.engrave(high, faces=lambda f: f.normal.z > 0.9, depth=0.0012, border=0.02)               # a panel
carve.engrave_profile(plate, [(-0.06, 0), (0, 0.03), (0.06, 0)], width=0.004, depth=0.002)  # a groove
carve.engrave_profile(high, loop, width=0.005, depth=0.0012, surface=0.014, floor=0.001)       # for a map
```

`engrave` sinks a recess on the faces you choose and `emboss` raises the same shape, both along each face's own normal, so a curved surface works as well as a flat one. A `width` makes a band of that width starting `border` in from the faces' edge, which is a border groove; without one, everything inside the border sinks, which is a panel. `faces` takes indices, a predicate, or None for every face; a border needs an edge to inset from, so asking for one on every face of a closed solid is refused rather than fudged.

**A border insets from every edge of the faces, the rims of holes included.** On a plate face with bores, a slot and the feet of ribs in it, a 16 mm border runs in from each of those as well as from the outer edge, and where they meet it folds the face over itself. `engrave` refuses a border or a band that folds any face back, and leaves the mesh untouched. For a groove that must ignore what is inside a face, use `engrave_profile` along a path of your own.

Two notes from building it. The recess comes from the inset operator's own depth, not from moving the inset face's vertices, which are shared with the ring around them and drag the whole surface along. And it is the **band** that is sunk, not the middle that is sunk and levelled again: the levelling step is relative to geometry that has already moved and pushes the middle past the surface it came from. Phase 3 step 3 fixed where both land. Blender's inset returns the new ring, not the faces inside it, and step 2 had taken the ring for the inside: its panel sank the rim instead, and its band came out 12 mm wide and 4 mm in where 4 mm wide and 20 mm in was asked. The tests now measure where each part ends up, not only that some face reached the depth.

**A groove along a path of your own is `engrave_profile`**, which cuts the points it is given as a boolean and inherits the solver rules and result checks from `difference`. The path becomes one solid swept along it, mitred where two segments meet and capped square at an open end, and a path that ends where it starts comes out as one ring. It is built from its own corners, so the groove lies in whichever of `XY`, `XZ` or `YZ` was asked for. `surface` cuts down from a level below the top, such as a plate's own face under the ribs standing on it; the cutter reaches `depth` above that level too, so keep the path clear of anything standing on the face.

**No fonts.** A typeface is a licensed third-party asset, so nothing here engraves text. A game that wants lettering supplies its own font, in its own repository.

A recess of a millimetre or two is usually meant for a normal map rather than for the shipped mesh: cut it into a copy of the low poly, leave the low poly flat, and let `bake.bake_maps(low, high=high)` carry it over. **The map only carries sloped walls.** A square groove's floor faces the same way as the surface around it, and its walls are edge-on to rays that come straight in, so a tangent-space normal map records nothing of it: not one texel, measured on the bracket and held by a test. `engrave_profile(..., floor=...)` makes the floor narrower than the opening, and those sloped walls are what the map carries. `engrave` makes square walls only, so a recess from it is for the mesh itself, not for a map.

For repeated and mirrored parts:

```python
geo.repeat(rib, 5, (0.03, 0, 0))       # five separate shells
geo.mirror_seam(half, "X")             # a half-shape completed into one closed solid
geo.mirror_copy(bracket, "X")          # a finished solid and its twin: two shells
```

Mirroring is about the **world** plane, so the object's transform is applied first. A Mirror modifier works about the object's own origin, and a solid moved off the plane would otherwise be mirrored onto itself: a box at x 0.04..0.08 came back as eight duplicate vertices rather than a twin. `mirror_seam` is only for a shape that is open along the plane and refuses anything else, since mirroring a closed solid welds nothing while looking finished. Nothing here welds two solids together: that is `carve.union`, which removes the faces between them.

## Skeletons and skinning

```python
bones = [rig.bone("spine", (0, 0, 0), (0, 0, 0.4)),
         *rig.chain(["arm.L", "hand.L"], [(0.05, 0, 0.35), (0.25, 0, 0.35), (0.35, 0, 0.35)], parent="spine")]
arm = rig.armature("Rig", rig.mirror(bones))       # adds arm.R and hand.R, mirrored across X
rig.organize(arm, {"Arms": ["arm.L", "arm.R", "hand.L", "hand.R"]})
rig.bind(mesh, arm)                                 # automatic weights; or weights=lambda co: {"spine": 1.0}
validate.bone_issues(arm, max_bones=64), validate.skin_issues(mesh, arm, max_influences=4)
```

A skeleton is a list of plain dicts, parents before children. `armature` refuses what Blender would silently change: a duplicate name (Blender renames it `.001`), a parent that is unknown or comes later, a bone shorter than 0.1 mm (Blender deletes it), and a connected bone whose head is not its parent's tail (Blender moves the head). `bind` parents the mesh to the armature, keeping its world transform, adds one Armature modifier, and weights it: `weights="AUTO"` is Blender's bone heat weighting, and a callable from a world position to `{bone: weight}` gives scripted weights for rigid parts that heat weighting would blend across a gap. Either way, weights under 0.0001 are dropped, each vertex keeps its four largest (`max_influences`, Unity's default) and they are scaled to sum to 1. That last step is needed: automatic weights on a plain column came out summing to 1.025. A vertex left with no weight raises, so a failed heat solve is never silent.

`bone_issues` checks one root, names without spaces, `|` or non-ASCII characters, `.L`/`.R` twins mirrored across X, deform bones under deform parents (an engine that imports deform bones only would lose the link), bone and depth budgets, and the armature's transform. `skin_issues` checks the modifier and parent, that every vertex is weighted, sums to 1 within 0.001 and sits on at most `max_influences` bones, that no vertex group names a missing or non-deform bone, and that every deform bone moves something.

## Clips and the rig export

```python
anim.clip(arm, "idle", {"shade": [(1, {"rotation": (0, 0, 0)}), (24, {"rotation": (0.2, 0, 0)}),
                                  (48, {"rotation": (0, 0, 0)})]}, loop=True)
export.fbx_rig("out/lamp/test_lamp.fbx", arm, [mesh])
validate.rig_report(arm, [mesh]), validate.fbx_rig_issues("out/lamp/test_lamp.fbx", arm, [mesh])
manifest.build("test_lamp", mesh_entry, materials, rig=manifest.rig_entry(arm))
```

A clip is one action, keyed from plain values (`location`, `rotation` as Euler XYZ radians or a quaternion, `scale`) on whole frames, and put on its own NLA track named after it; the armature is left with no active action, so clips never stack. Rotations are keyed as quaternions, Blender's default bone mode, each on the same side of the sphere as the last. `loop=True` marks the clip (`woo_loop`) and makes its curves cycle. Blender 5 actions are layered: the curves are under `action.layers[...].strips[...].channelbags`, which `anim.fcurves` collects, since `action.fcurves` no longer exists.

`clip_issues` checks that the clip is on the armature's NLA tracks, its name (no `|`, no edge spaces), at least two whole frames, curves only for the armature's pose bones, no key outside the range, and that a loop clip ends where it starts.

`FBX_RIG_SETTINGS` is `FBX_SETTINGS` plus the armature, every NLA strip baked at every frame, Blender's own bone axes (primary Y, secondary X) and no leaf bones; `FBX_SETTINGS` is unchanged, so static exports stay as they were. `fbx_rig_issues` imports the file and compares it with the source: bone names, parents and rest heads, each clip and its frame range, and every mesh's deformed vertices at every frame of every clip. That last comparison is the import-ready check: it measures what the mesh looks like, not how bones are stored. Bone tails are not compared, because FBX stores no length for a leaf bone and the importer guesses one. The file stores each clip under its own name; Blender's importer names it `<armature>|<clip>`, which is why `|` is refused in clip names. The import goes into the current scene, because Blender's importer switches the armature to edit mode through the window's view layer; everything it creates is removed afterwards. The check is a Blender round trip: no engine import has been tested (Phase 6).

## Levels of detail

```python
lods = lod.lod_chain(mesh, ratios=(0.5, 0.25))      # [mesh renamed <name>_LOD0, <name>_LOD1, <name>_LOD2]
validate.lod_issues(lods, max_deviation=0.002)      # metres from LOD0
export.fbx("out/test_hammer_lods.fbx", lods)        # one FBX; Unity builds an LOD Group from the _LOD<n> names
manifest.build(..., lods=manifest.lod_entry(lods))   # triangles, deviation and screen height per LOD
```

Each LOD is a copy of LOD0, collapse-decimated to its ratio of LOD0's triangles, with modifiers applied and triangulated; LOD0 is the mesh itself, unchanged except for its name. Collapse decimation keeps the UV layer, the material slots and the custom normals, and on the hammer, panel and bracket it stays closed, outward and reproducible, deviating 0.2 to 0.9 mm at a quarter of the triangles. Planar dissolve first was measured and left out: 15 % fewer triangles on the hammer for twice the deviation.

`lod_issues` checks each LOD against LOD0: its name, `mesh_issues`, triangles at most 10 % above its ratio's target and fewer than the LOD before, the surface within `max_deviation` (both ways, vertices and face centres onto the nearest point of the other), normals within 20 degrees at the 95th percentile of face area, every material slot kept and still used, and every UV layer kept and clean. The normal bound is a percentile because the nearest face can be an inside one where parts overlap: on the hammer, 1 % of the area matches the handle inside the head. `screen_heights` gives Unity LOD Group heights (0.6, 0.3, 0.15, ...). Unreal and Godot do not read the `_LOD<n>` names; their presets are Phase 6.

## Triangulation, batching and budgets

```python
geo.triangulate(mesh, quad_method="BEAUTY")          # defaults: SHORTEST_DIAGONAL quads, BEAUTY n-gons
validate.triangle_quality_issues(mesh, min_angle=1.0)
row = geo.batch(props, "props_row")                  # 12 objects x 2 materials: 24 draw calls become 2
validate.budget_report([mesh], textures, max_triangles=3000, max_draw_calls=3, max_texture_mib=8)
manifest.build(..., budget=validate.budget([mesh], textures))
```

`triangulate` takes the Triangulate modifier's methods. The defaults are the modifier's own, which every asset so far was built with, so no fingerprint moves; `BEAUTY` avoids long thin triangles on uneven quads. `triangle_quality_issues` reports polygons that are not triangles and triangles with an angle under `min_angle`, which shade badly and cost rasterisation for no visible area.

`batch` joins copies of objects (modifiers and transforms applied, not triangulated); objects sharing a material share a slot, so an engine draws the result once per material instead of once per object and material. `draw_calls` counts that cost. The test that measures it joins twelve two-material parts: 24 calls become 2 with the same triangles.

`budget` states an asset's triangles, draw calls and texture memory; `budget_report` checks them against budgets in the shape `passed()` reads. Texture memory is an **estimate** with a full mip chain: RGBA8 uncompressed (4 bytes per pixel), and the block-compressed formats Unity picks on desktop (BC7 for colour at 1 byte, BC5 for normal maps at 1 byte, BC4 for roughness, metallic and AO at 0.5). The budget is checked against the compressed figure, which is what ships; the engine and platform decide the real format.

**Material atlases are left out.** Measured first: the proof assets use one to three materials, so an atlas saves at most two draw calls per asset, while it needs every material rebaked into one sheet and lowers each part's texel density; Unity's SRP Batcher already makes switching materials that share a shader cheap. A game with many small props on separate materials can plan one with its own numbers.

## glTF and engine presets

```python
export.gltf("out/test_hammer.glb", [mesh])           # GLB: +Y up, metres, modifiers applied
validate.gltf_issues("out/test_hammer.glb", mesh)
export.for_engine("godot", "out/test_hammer", [mesh])  # .glb for Godot, .fbx for Unity and Unreal
validate.unreal_issues(mesh), validate.godot_issues(mesh)
manifest.build(..., engines=manifest.engine_entry({"unity": "a.fbx", "unreal": "a.fbx", "godot": "a.glb"}, kinds))
```

`gltf` writes a GLB with `GLTF_SETTINGS`: Blender (x, y, z) becomes glTF (x, z, -y), one primitive per material, normals and the first UV layer. The exporter reads the real selection rather than a `temp_override`, so `gltf` selects the objects for the call and restores the selection afterwards. `gltf_issues` reads the file back without importing it: a mesh node named like the object with an identity transform, the same triangles per material, bounds under the axis change, normals present, unit length and facing the way each triangle winds, and UVs when the mesh has them. A malformed file is reported, not raised.

`PRESETS` says which file each engine imports: the same FBX for Unity and Unreal, a GLB for Godot. `unreal_issues` checks names Unreal refuses or rewrites, a UV layer for its lightmap generation, and that every `UCX_<name>_<nn>` collision mesh is closed and convex. `godot_issues` checks names ending in Godot's import hints (`-col`, `-noimp`, `-navmesh` and the rest), which turn a mesh into collision or drop it.

`manifest.engine_entry` records, per engine, the file to import, where Blender's axes land (`ENGINE_AXES`, measured in each engine with an asymmetric marker: Unity (-x, z, -y) with the front on +Z, Godot (x, z, -y) with the front on +Z, Unreal (x, -y, z) in centimetres with the front on +Y) and what its importer must be told for each map (`ENGINE_IMPORT`). The toolkit bakes OpenGL normal maps: Unity and Godot read them as they are, and Unreal's entry asks for the green channel to be flipped.

## Engine smoke tests

```bash
python toolkit/blender/engines/smoke.py                     # every engine found
python toolkit/blender/engines/smoke.py --engines godot     # one
```

`engines/smoke.py` runs with a system Python, outside Blender, and is not part of CI because no engine runs on the CI runner. Blender builds the fixtures first (`engines/export_fixtures.py`): an orientation marker (a base, an up post, a nub on the front and one on +X, one material each), the hammer with its LODs, the panel with its baked maps, and the lamp rig, plus `expected.json`. Then each engine found (`UNITY_BIN`, `UNREAL_BIN`, `GODOT_BIN`, or the default install paths in the script) imports them in a throwaway project under `toolkit/blender/out/engines/`, headless: Unity in batch mode with URP added from the editor's built-in package (`engines/unity/Smoke.cs`), Unreal through its Python commandlet with `-nullrhi` (`engines/unreal/smoke.py`), Godot with `--headless` (`engines/godot/smoke.gd`). Each script reports what its engine imported; `engines/compare.py` checks it against `expected.json` and writes `report.json`. An engine that is not found is `not run`, never a pass.

Checked in each engine: where each marker part lands (the axis mapping) and which way the front faces, the size in the engine's unit, an identity transform, triangles and materials per asset, normals facing out, the lamp's bones and clips, and the panel's texture importer settings applied from the manifest and read back. In Unity also the LOD Group built from the `_LOD<n>` names and a URP Lit material with the baked maps in `_BaseMap`, `_BumpMap` and `_MetallicGlossMap`. The run's reports are committed under `engines/results/`, and `tests/test_engine_compare.py` replays them in CI and breaks copies of them to prove each fault is caught.

The first run found a bug that every Blender-side check had passed: `render.comparison_views` and `detail_views` swapped in the baked material by clearing the slots, which resets every face to the first material. The panel's FBX is written before its renders, so it shipped correctly, but its saved `.blend` and anything exported afterwards had lost the strap's leather, and all three engines reported one material instead of two. The views now swap materials in place.

## The manifest: what a build produced

Each asset gets `<asset>.json` beside its FBX, written whole, holding the mesh, the materials, every texture with its size, colour space, hash and **the Unity importer settings it has to be given**, the renders, the provenance and the validation report. The folder's `manifest.json` is an index derived from those: a build updates only its own entry and keeps the others, the way woo-runeforge's `build_weapons.py` already does, so rebuilding one asset never drops the rest.

`validate.manifest_issues` checks a record against the disk: every file it lists exists, every texture's hash still matches, and no material points at a map the textures list omits. On an index it also checks the per-asset files it names agree with it.

`validate.urp_issues` says what Unity URP Lit would make of the maps, judged in Blender against URP's documented rules: colour maps sRGB and data maps linear, each declared with the importer settings that kind needs, and smoothness packed into the alpha of the metallic map rather than shipped as a lone roughness texture. **It cannot prove how the Unity editor behaves**; only an adoption task inside a game repository can. `validate.urp_unconsumed` names the maps URP Lit has no slot for, which is not a fault: a metallic and a roughness map are what the packed `_MetallicGlossMap` is made from, and the gap stays visible instead of being quietly dropped.

## Proof assets

`examples/hammer.py` builds a small smithing hammer (original, procedural) to exercise every module. It is an infrastructure test, not the Runeforge weapon.

- Lofted steel head with a tapered cross peen (rotated into place, rotation baked), lathed hickory handle with a flared butt, lathed leather wrap with ten raised turns; live bevels on all three parts and weighted normals on the head.
- Three materials (`Steel` from the measured iron colour, `Hickory`, `Leather`), each passing `pbr_issues`.
- One joined export mesh `test_hammer`: identity transform, pivot at the grip centre, bounds -0.055..0.075 × ±0.0177 × -0.073..0.265 m (0.130 × 0.0354 × 0.338 m), 2,772 triangles, Smart UV map.
- Outputs in `toolkit/blender/out/hammer/` (gitignored): `test_hammer.blend` (editable parts with live modifiers in `Source`, the baked mesh in `Export`), `test_hammer.fbx`, `test_hammer.json` (provenance, stats, every check) and the renders.
- Reproducible: two builds give the same geometry `fingerprint` and byte-identical PNGs on the same machine. On Blender 5.2.3 the fingerprint is `f415c0b3ce590e9b3ed13db7c58ac310fd8a2406e0b2f9da6dd8e5d085451632`; a change to the asset's geometry changes it, so it is the baseline a regression test holds. FBX and `.blend` bytes differ between runs because both hold timestamps.

Renders from `bash scripts/blender.sh toolkit/blender/examples/hammer.py --size 512` (64 samples):

| Front | Three-quarter | Isometric | Detail |
|---|---|---|---|
| ![front](examples/renders/test_hammer_front.png) | ![three-quarter](examples/renders/test_hammer_three_quarter.png) | ![isometric](examples/renders/test_hammer_isometric.png) | ![detail](examples/renders/test_hammer_detail.png) |

### The panel, for v0.2

`examples/panel.py` is the v0.2 proof: a riveted panel whose detail and materials end up in textures.

```bash
bash scripts/blender.sh toolkit/blender/examples/panel.py
```

- A low poly of 216 triangles, a plain plate and strap, 0.300 × 0.200 × 0.016 m. The six rivets exist only on the high poly, which is three times heavier; they reach the low poly as a normal map, not as geometry.
- Unwrapped to its own advisory target of 1024 texels per metre, packed with 8 px of padding. The target needs at least 768 px of texture: ask for it at 256 px and the run reports that it does not fit and exits 1, rather than handing back a quietly coarser asset. `--density` states another target for a smaller run.
- Five maps: base colour, normal, roughness, metallic, and the packed `_MetallicGlossMap`. Two of them, metallic and roughness, have no URP slot of their own and are listed as unconsumed.
- `test_panel.json` and the folder index record all of it, including the Unity importer settings per texture and the measured difference between the procedural and baked renders.
- Reproducible: two builds give the same mesh fingerprint, byte-identical texture files and byte-identical renders.

| Procedural materials | Driven by the baked maps |
|---|---|
| ![procedural](examples/renders/test_panel_three_quarter.png) | ![baked](examples/renders/test_panel_baked_three_quarter.png) |

Same mesh, same camera, same lighting. The rivets on the right are in the normal map; the mesh has none. Measured difference between the two: 0.0009 mean, 0.35 maximum, the maximum falling on the rivet edges, where the baked normals add shading the low poly cannot have. The normal map itself:

![normal map](examples/renders/test_panel_normal.png)

`examples/bracket.py` is the v0.3 proof: a neutral mounting bracket, carved, whose border groove exists only in its normal map.

```bash
bash scripts/blender.sh toolkit/blender/examples/bracket.py
```

- A plate of 0.240 × 0.160 × 0.014 m with two bores and a slot cut by `carve.difference`, its edges finished at 0.6 mm by `finish_edges`, and four ribs from `geometry.repeat` joined to it by `carve.union`: one closed solid of 1,024 triangles. Its report turns on the checks a carved solid needs, `shells=1` and `self_intersection=True`, checks the high poly as well, and holds the groove to the advisory four texels: 5 mm is 5.1 texels at 1024 per metre. A smaller run either states a lower `--min-texels` or is told the texture size that would carry the groove.
- The high poly is a copy of that mesh with a groove cut along a rectangle on the plate's own face, 16 mm in, 5 mm wide and 1.2 mm deep, with walls sloping to a 1 mm floor (`engrave_profile(..., surface=..., floor=...)`). A copy, not a second build: two meshes carved by the same steps are not the same mesh, and a bake records every difference. A test holds it vertex by vertex: every vertex of the low poly is still there, and every vertex the high poly adds is in the groove.
- Baked with straight rays from 0.01 mm off the surface (`RAYS`). The check behind that choice is a test: the low poly baked onto an untouched copy of itself comes out flat, with no tilted texel, where the automatic cage at 3 mm tilts 799 at 256 px.
- The groove's close view is rendered twice from one camera, with the low poly's own material and with the baked one. Only the second can show it.

| Procedural materials | Driven by the baked maps |
|---|---|
| ![procedural](examples/renders/test_bracket_three_quarter.png) | ![baked](examples/renders/test_bracket_baked_three_quarter.png) |
| ![groove close view, own material](examples/renders/test_bracket_groove_three_quarter.png) | ![groove close view, baked](examples/renders/test_bracket_baked_groove_three_quarter.png) |

The four renders are the default 1024 px output scaled to 512 px for the repository, like the others in that folder; the normal map below is the exact 1024 px file, since scaling a normal map blends its vectors. It shows the groove's two sloped walls on each side, and nothing else.

![normal map](examples/renders/test_bracket_normal.png)

The first bakes of this asset were noise while every technical check passed. Each cause was found by looking at the renders and then measured:

1. The groove was engraved with `carve.engrave` and a 16 mm border, which insets from every edge of the faces: on the plate, the rims of the bores, the slot and the ribs' feet as well as the outer edge. It folded the face over itself, and the high poly crossed itself in 3,101 triangle pairs with vertices thrown 6 m away. An earlier attempt on the 12 mm rib tops had folded the same way. `engrave` now refuses a border that folds, and the report checks the high poly.
2. Blender's automatic cage blends normals across hard edges and then across the plate's long triangles. It tilted the rays a median 17 degrees and moved each texel's sample by up to 2.9 mm.
3. A 3 mm ray start along the face normals put ray origins inside the ribs where they bridge the slot's 22.5-degree bevel, so those rays hit the wrong surface.

With those fixed the map came out flat and the groove invisible, which was the last finding: a square groove gives a normal map nothing to record, so its walls now slope.

### The lamp, for v0.4

`bash scripts/blender.sh toolkit/blender/examples/lamp.py` builds an articulated desk lamp, original and procedural: a round base, two arm segments and a conical shade joined into one mesh of 536 triangles with two materials. It is rigged with four bones in one chain (`base`, `arm_lower`, `arm_upper`, `shade`), weighted by script (each vertex follows the nearest bone, shared half and half within 12 mm of a hinge, so at most two influences), and animated with two clips: `idle` (48 frames, a loop, the shade nods) and `reach` (36 frames, the arms lean forward and the shade tilts back to keep pointing down). It exports `test_lamp.fbx` through `fbx_rig`, passes `rig_report` and `fbx_rig_issues`, writes its manifest with a `rig` entry, and renders three poses from the side with one framing that holds every pose.

| Rest | `idle`, frame 24 | `reach`, frame 36 |
|---|---|---|
| ![rest](examples/renders/test_lamp_rest.png) | ![idle](examples/renders/test_lamp_idle.png) | ![reach](examples/renders/test_lamp_reach.png) |

The renders are the default 768 px output at 16 samples. A lamp was chosen because its joints are plain hinges, so a pose can be judged by eye against what the clip means; the first `reach` leaned the arm backwards, which the render showed and no check could. The `.L`/`.R` rules are tested on a small two-armed fixture, not on the lamp.

### The hammer's LODs, for v0.5

`bash scripts/blender.sh toolkit/blender/examples/hammer_lods.py` builds the v0.1 hammer unchanged (LOD0 keeps its fingerprint) and adds LOD1 and LOD2 at half and a quarter of its 2,772 triangles: 1,386 and 692, deviating 0.36 and 0.72 mm. All three pass `lod_issues`, `triangle_quality_issues`, the hammer's 4,000-triangle and 3-draw-call budget and `fbx_issues`, go into one FBX with Unity's `_LOD<n>` names, and are recorded in the manifest with `lods` and `budget` entries. Each is rendered from the same camera:

| LOD0, 2,772 triangles | LOD1, 1,386 | LOD2, 692 |
|---|---|---|
| ![LOD0](examples/renders/test_hammer_LOD0.png) | ![LOD1](examples/renders/test_hammer_LOD1.png) | ![LOD2](examples/renders/test_hammer_LOD2.png) |

The silhouette holds at every level. Up close, LOD2 shows what it gave up: the head's shading smears where its flat faces and bevels were merged, and the grip's wraps fade. That is what a LOD drawn at a quarter of the screen size should give up; whether it switches at the right distance is for an engine to show (Phase 6). Building this example also fixed `fbx_issues`: it looked up each material's model in a map that held one parent per material, so with several LODs sharing materials every model but the last reported none.

## What has been verified in a real engine

One local run of `engines/smoke.py` on 2026-11-14 (Windows 11), report in [engines/results/2026-11-14/](engines/results/2026-11-14/report.json): 93 checks, all passed, with **Unity 6000.5.7f1** (batch mode, URP 17.5.0 from the editor's built-in package), **Unreal Engine 5.8.4** (Python commandlet, `-nullrhi`) and **Godot 4.7.1** (headless).

| Verified (data read back from the engine after import) | Unity | Unreal | Godot |
|---|---|---|---|
| File imported | FBX | FBX | GLB |
| Axis mapping of the marker's four parts, and the front | (-x, z, -y), front +Z | (x, -y, z) cm, front +Y | (x, z, -y), front +Z |
| Size in the engine's unit; identity transform | yes | yes (cm; static meshes have no transform) | yes |
| Triangles and materials: marker, hammer LOD0, panel, lamp | yes | yes (lamp: materials only, it imports as a skeletal mesh) | yes |
| Normals facing out (stored normal against triangle winding) | yes | yes (not for the skeletal lamp) | yes |
| LOD Group from `_LOD<n>` names | yes, 3 levels | no (imports three static meshes; not expected) | no (not expected) |
| Lamp skeleton and clips | 4 bones; `idle`, `reach` | 5 bones (the armature object becomes a root bone); `test_lampidle`, `test_lampreach` | 4 bones; `idle`, `reach` |
| Panel texture importer settings from `ENGINE_IMPORT`, applied and read back | `textureType`, `sRGBTexture`, `alphaSource` | `CompressionSettings`, `SRGB`, `flip_green_channel` | `compress/mode`, `compress/normal_map`, `process/normal_map_invert_y` |
| URP Lit material with the baked maps | `_BaseMap`, `_BumpMap`, `_MetallicGlossMap`, `_NORMALMAP` on | n/a | n/a |

**Not verified in any engine:** how anything looks (the engines ran headless and rendered no pixels; in-engine screenshots are a deferred owner check on #11); whether LODs switch at sensible distances; animation playback, skinning deformation and retargeting in the engines (only bone counts and clip names); Unreal materials built from the textures, and Godot materials using them; packaged or runtime builds; other engine versions, other platforms (only Windows), and Linux CI (no engine there). Real GPU texture memory is not measured; `budget` is an estimate. No game repository was used.

## Visual approval is separate

`validate` checks topology, transforms, bounds, materials, UVs, budgets and the FBX file. It cannot tell whether an asset looks right, reads at gameplay size or matches the art direction. Passing checks never make an asset production-quality. `reference_views` produces the same views with the same lighting every run so a person can compare iterations; approval of those renders is the owner's call and is recorded separately from the technical result. The hammer passes every check; visually it is a clean blockout with plausible materials, not a finished prop (flat-looking steel, faint leather grain).

## Supported today and planned

| Today | Planned (not implemented) |
|---|---|
| Loft, lathe, box and raw-mesh construction; live bevel and weighted normals; smoothing by angle | Curves and splines as a construction source |
| Procedural metal, leather, wood and generic Principled materials | Hand-authored texture input; material libraries |
| Baking base colour, normal, roughness, metallic, AO and emission, with high-to-low transfer through a cage | Baking from an image-textured material; displacement and curvature maps |
| UV unwrap with padding in pixels and an advisory texel density per asset | Hand-placed seams, UDIM, atlasing several assets into one sheet |
| Unity `_MetallicGlossMap` and glTF ORM channel packing | Texture compression and mip control |
| CPU Cycles studio renders: six named views, named detail views (with the baked material where the detail lives in the maps), and procedural-versus-baked comparison | Contact sheets; comparison against reference images |
| Unity-style FBX export, checked by reading the file back | Engine presets for Unreal and Godot; glTF/GLB export |
| Per-asset manifest and folder index, with the Unity importer settings each texture needs | A consumer that applies those settings, which belongs in a game repository |
| Mesh, transform, bounds, material, PBR, UV, density, texture, normal-map, manifest, URP and FBX checks; fingerprint; provenance stamps | Checks inside a game's own import pipeline (Phase 7, not authorized) |
| GLB export and its check; Unity, Unreal and Godot presets and name rules; engine manifests with axes and importer settings; a headless smoke run in Unity, Unreal and Godot | In-engine renders; engine runs in CI; other engine versions and platforms |
| LOD chains with deviation, normal, material and UV checks; chosen triangulation and sliver checks; batching by material; triangle, draw-call and estimated texture-memory budgets | Material atlases (measured, not worth it here), impostors, engine LOD switching |
| Skeletons from plain values with chains, mirroring and bone collections; binding with automatic or scripted weights; bone, skin and clip checks; keyed clips on NLA tracks; a rig FBX checked by reimporting it and comparing the deformed mesh frame by frame | Humanoid avatars, retargeting, IK, shape keys, root motion; an engine import of the rig (Phase 6) |
| Boolean carving and edge finishing; recessed engraving and embossing, as a band or a panel; grooves along a path, square or with sloped walls for a normal map; repeating and mirroring; shells, interior faces, n-gons and self-intersection, opt-in per asset in `asset_report`; an engraving's width against the texel density | Sculpting, remeshing for detail, texture-space displacement; sloped walls for `engrave` |

The plans this was built to are [PLAN-v0.2.md](PLAN-v0.2.md) and [PLAN-v0.3.md](PLAN-v0.3.md), each approved by the owner on 2026-11-13, and [PLAN-v0.4.md](PLAN-v0.4.md), [PLAN-v0.5.md](PLAN-v0.5.md) and [PLAN-v0.6.md](PLAN-v0.6.md), approved by the owner's direction of 2026-11-14 with Codex ACCEPTED under the milestone-run rule.

The toolkit's overall sequence is the seven-phase roadmap in [issue #11](https://github.com/luisfpires18/ai-workflow/issues/11), which is separate from these version numbers. Phase 1 is v0.1.0, Phase 2 is v0.2.0, Phase 3, advanced geometry and engraving, is v0.3.0, Phase 4, rigging and animation, is v0.4.0, Phase 5, optimization, is v0.5.0, and Phase 6, engine integration, is v0.6.0. Adoption in a game repository is Phase 7, which the owner skipped, and it is not authorized.

## Limitations and known gaps

- Texture memory in `budget` is an estimate from the image size and Unity's default desktop formats; the real figure depends on the engine, the platform and the importer settings.
- An FBX still carries only each material's flat Principled values. Procedural detail reaches an engine through the baked maps, not through the mesh file, so an asset that is exported without baking looks flat in game.
- `fbx_issues` compares corner normals within 5 degrees, not exactly: a triangulated export (what `export_copy` produces) round-trips to within 0.02 degrees, but a mesh left with quads or n-gons is triangulated by the exporter, which shifts normals a degree or two on non-planar polygons. The check still catches inverted normals, flat-versus-smooth mistakes and axis errors.
- `fbx_issues` proves the file's axes, units, transforms, triangles, bounds, normals and materials. How engines import it is the engine smoke run's job (below); woo-rts and woo-runeforge's own conventions (woo-runeforge rotates every imported mesh 180 degrees in `ModelAxisFix`) are a matter for Phase 7, which is not authorized.
- `mesh_issues` does not detect self-intersection; joined parts overlap by design. `self_intersection_issues` does, and `asset_report` runs it only when the build asks (`self_intersection=True`), since the hammer's head surrounds its handle and reports 178 crossing pairs that are meant. A check that runs out of its budget fails the report rather than passing it.
- `asset_report` checks the mesh it is given. A bake reads the high poly too, so an asset with one checks that as well: the bracket's report has a `high` entry, added after a folded high poly passed every check on the low poly and baked as noise.
- `feature_size_issues` judges widths the build states, `{name: metres}`, against the asset's texel density; it does not find features in the mesh. Four texels is advisory and promises nothing about legibility: whether an engraving reads at gameplay distance is judged on a render at gameplay size.
- `engrave` makes square walls, which a normal map cannot carry; a groove meant for a map goes through `engrave_profile` with a `floor`. Neither makes rounded or bevelled groove edges.
- Bake ray settings are per asset. The default automatic cage suits a rounded low poly; a flat-shaded low poly with shallow detail cut into its copy wants `cage=False` and a start just off the surface, as the bracket uses. Nothing picks them for you. Bake the low poly onto an untouched copy of itself, which must come out flat, before trusting a new asset's settings.
- `render.comparison_views`' difference measures everything the bake adds, wanted detail included. It is not a quality score: the bracket's rose from 0.00023 to 0.00059 mean when its groove became visible, because the procedural render has no groove.
- `pbr_issues` reads the Principled node's own values, not image textures.
- `uv.unwrap` is Smart UV Project with even island scale and packing: no hand-placed seams, no UDIM, no atlasing.
- Maps are 8-bit PNG; `image.save()` ignores `color_depth = "16"`, so a normal map can band on a smooth curve. The games use 8-bit today.
- `urp_issues` reads the manifest against URP Lit's documented rules. **No Unity compatibility is claimed until a real engine import is tested**, which belongs to an adoption task in a game repository.
- `normal_map_issues` judges orientation only against a fixture of the same shape, which is what proves the toolkit's own bake convention. It makes no claim about an arbitrary asset's convention.
- Baking from a material that already uses image textures is untested; the toolkit bakes procedural materials.
- Emission is baked from `Emission Color` alone, with emission strength left out.
- A bake is reproducible on one machine and Blender build; the tests compare within 1/255 rather than byte for byte.
- Framing fits the bounding sphere, so long thin assets leave margins in some views.
- Byte-identical renders are verified on one machine and Blender build; other CPUs or operating systems may differ slightly.
- Vendoring needs `gh` access to this private repository; consumer CI would need a token.
