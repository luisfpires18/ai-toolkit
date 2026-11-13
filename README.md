# Blender toolkit

Shared Blender Python for building game assets in the Weapons of Order repositories: mesh construction, materials, studio renders, FBX export and technical validation. It runs in Blender's own Python (`bpy`) and needs no Blender MCP, no Claude, no network, no pip packages and no add-ons beyond the FBX add-on that ships enabled with Blender.

**Tested with Blender 5.2.3 LTS** (Windows 11 locally; Linux in CI, `.github/workflows/blender-toolkit.yml`). The version is `TESTED_BLENDER` in `__init__.py`; importing the toolkit under another minor version prints a warning. Toolkit version: `__version__` (0.2.0).

## Modules

| Module | Holds |
|---|---|
| `__init__.py` | `reset_scene()` (factory settings, metric units; refuses in an interactive Blender), `toolkit_commit()`, version |
| `geometry.py` | `repeat`, `mirror_seam`, `mirror_copy`, `shells`; `mesh_object`, `loft` (cross-sections, optional tip), `lathe` (revolved profile), `box`, `rect`; live `bevel`, `weighted_normals`, `smooth_by_angle`; `clean`, `recalc_normals`, `triangulate`; `apply_modifiers`, `apply_transforms`, `pivot_to_origin`, `bounds`; `uv_unwrap`; `export_copy` (joined, baked, triangulated copy; sources stay editable) |
| `carve.py` | `difference`, `union`, `intersect` with the solver chosen from the geometry and the result checked; `finish_edges` for the edges a cut leaves; `engrave`, `emboss` and `engrave_profile` |
| `uv.py` | `unwrap` (smart project, even island scale, pack), `pack`, `texel_density`, `set_texel_density`, `uv_bounds`; padding is in pixels at a stated texture size |
| `materials.py` | `pbr` (one Principled BSDF), procedural `metal`, `leather`, `wood`; `METALS` (measured linear base colours), `hex_color` (sRGB hex to linear) |
| `bake.py` | `bake_map` / `bake_maps` (base colour, normal, roughness, metallic, AO, emission, with high-to-low through a cage), `pack_metallic_smoothness` (Unity) and `pack_orm` (glTF), `baked_material`, `setup` |
| `render.py` | `studio` (CPU Cycles, gradient studio world, three-light rig carried by the camera), `frame`, `render`, `reference_views`; `VIEWS`: front, back, side, top, three_quarter, isometric, plus a detail view of any box |
| `export.py` | `fbx` with `FBX_SETTINGS`; `provenance` and `stamp` (custom properties that travel in the FBX and the `.blend`) |
| `manifest.py` | `build`, `write`, `read`, `texture_entry`, `index`, `index_entry`; `UNITY_IMPORT` (importer settings per map kind), `URP_SLOTS` |
| `validate.py` | `asset_report` / `passed`; `mesh_issues`, `transform_issues`, `bounds_issues`, `material_issues`, `pbr_issues`, `uv_issues`, `uv_island_issues`, `density_issues`, `island_count`, `budget_issues`, `shell_count` / `shell_issues`, `interior_face_issues`, `ngon_issues`, `self_intersection_issues`, `texture_issues`, `normal_map_issues`, `manifest_issues`, `urp_issues`, `urp_unconsumed`, `fbx_issues` (reads the FBX back, corner normals included); `stats`, `fingerprint` |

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

Maps are 8-bit PNG, the format the games already use. Base colour and emission are written sRGB, display-encoded, which is what an engine expects and what Unity's sRGB import flag undoes; every other map is linear data and must be imported with sRGB off. Bakes run on CPU Cycles with a fixed seed and no denoising, so a rerun gives the same image.

`validate.texture_issues` checks a texture file is square, a power of two, the size expected, inside 0..1 and not one flat colour. `validate.normal_map_issues` checks unit-length vectors pointing out of the surface, and, **given a reference fixture, the direction of the green channel**: that cannot be judged from an arbitrary map, since both the OpenGL and the DirectX convention look plausible and average near (0.5, 0.5, 1). The fixture is `tests/fixtures/dome_normal_opengl.png`, a dome baked by this toolkit, regenerated by `tests/fixtures/make_normal_fixture.py`; a test holds the committed file to a fresh bake so it cannot drift.

## Carving

```python
plate = carve.difference(plate, [bore_a, bore_b])      # the cutters are consumed
carve.finish_edges(plate, 0.001, segments=2)           # chamfer the edges the cut left
```

Everything in `geometry` adds material; `carve` takes it away. A boolean is the easiest operation in Blender to get a plausible-looking wrong answer from, so this module refuses to hand one back unchecked:

- **The solver is chosen from the geometry.** `MANIFOLD` is fast � 0.03 s against `EXACT`'s 0.36 s on the same cut � but on a mesh that is not closed it destroyed one silently: a plate with a face deleted came back as 5 polygons instead of 31, with no error. So `solver="auto"` uses it only when the target **and every cutter** are closed, `EXACT` otherwise, and `MANIFOLD` asked for by name on anything else raises. The solver that made a mesh is recorded on it as `woo_solver`.
- **The result is checked**, through `mesh_issues`, `interior_face_issues` and optionally `shell_issues`, because valid operands can still produce interior faces or split a part in two.
- **The operation has to have done something, in the way that operation means.** A cutter that misses hands back the original mesh, which passes every other check because it was never broken. What counts as right depends on how the operands sit, so each case is judged on its own terms: a difference must remove volume, a union of separate solids must add it, an intersection whose operand *contains* the target is correct precisely because nothing changed, a union with a contained solid likewise, and operands that never touch are named as a caller's mistake rather than waved through.

`finish_edges` is the bevel for carved geometry. A width wider than the wall between two bores eats through it, and a bevel across the n-gons a boolean leaves can fold back on itself, each giving a mesh that renders plausibly and self-intersects. It clamps overlap, validates the result, and reports whether clamping was doing work, which it establishes by beveling a throwaway copy with clamping off and comparing: a silently narrowed chamfer is not the one that was asked for.

`validate.self_intersection_issues` is the gap v0.1 and v0.2 documented. It tests triangle pairs over a spatial grid, with a `limit` on how many pairs it will try, and **a run that exhausts the budget says so** rather than passing: an empty list is checked and clean, a finding is broken, and the "stopped" message is unknown, which `asset_report` fails on like any other issue.

## Engraving and modular geometry

```python
carve.engrave(high, faces=lambda f: f.normal.z > 0.9, width=0.004, depth=0.0012, border=0.02)  # a groove
carve.engrave(high, faces=lambda f: f.normal.z > 0.9, depth=0.0012, border=0.02)               # a panel
carve.engrave_profile(plate, [(-0.06, 0), (0, 0.03), (0.06, 0)], width=0.004, depth=0.002)  # a groove
```

`engrave` sinks a recess on the faces you choose and `emboss` raises the same shape, both along each face's own normal, so a curved surface works as well as a flat one. A `width` makes a band following the face, which is a border groove; without one, everything inside the border sinks, which is a panel. `faces` takes indices, a predicate, or None for every face; a border needs an edge to inset from, so asking for one on every face of a closed solid is refused rather than fudged, and so is a band too wide for its face, which would fold the face back on itself and turn the recess into a bump.

Two notes from building it. The recess comes from the inset operator's own depth, not from moving the inset face's vertices, which are shared with the ring around them and drag the whole surface along. And it is the **band** that is sunk, not the middle that is sunk and levelled again: the levelling step is relative to geometry that has already moved and pushes the middle past the surface it came from.

**A groove along a path of your own is `engrave_profile`**, which cuts the points it is given as a boolean and inherits the solver rules and result checks from `difference`. Each segment is built from its own corners, so the groove lies in whichever of `XY`, `XZ` or `YZ` was asked for.

**No fonts.** A typeface is a licensed third-party asset, so nothing here engraves text. A game that wants lettering supplies its own font, in its own repository.

A recess of a millimetre or two is usually meant for a normal map rather than for the shipped mesh. Engrave the high poly, leave the low poly flat, and let `bake.bake_maps(low, high=high)` carry it over; a test holds exactly that, with the low poly still six faces afterwards.

For repeated and mirrored parts:

```python
geo.repeat(rib, 5, (0.03, 0, 0))       # five separate shells
geo.mirror_seam(half, "X")             # a half-shape completed into one closed solid
geo.mirror_copy(bracket, "X")          # a finished solid and its twin: two shells
```

Mirroring is about the **world** plane, so the object's transform is applied first. A Mirror modifier works about the object's own origin, and a solid moved off the plane would otherwise be mirrored onto itself: a box at x 0.04..0.08 came back as eight duplicate vertices rather than a twin. `mirror_seam` is only for a shape that is open along the plane and refuses anything else, since mirroring a closed solid welds nothing while looking finished. Nothing here welds two solids together: that is `carve.union`, which removes the faces between them.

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

## Visual approval is separate

`validate` checks topology, transforms, bounds, materials, UVs, budgets and the FBX file. It cannot tell whether an asset looks right, reads at gameplay size or matches the art direction. Passing checks never make an asset production-quality. `reference_views` produces the same views with the same lighting every run so a person can compare iterations; approval of those renders is the owner's call and is recorded separately from the technical result. The hammer passes every check; visually it is a clean blockout with plausible materials, not a finished prop (flat-looking steel, faint leather grain).

## Supported today and planned

| Today | Planned (not implemented) |
|---|---|
| Loft, lathe, box and raw-mesh construction; live bevel and weighted normals; smoothing by angle | Booleans, mirror and array helpers |
| Procedural metal, leather, wood and generic Principled materials | Hand-authored texture input; material libraries |
| Baking base colour, normal, roughness, metallic, AO and emission, with high-to-low transfer through a cage | Baking from an image-textured material; displacement and curvature maps |
| UV unwrap with padding in pixels and an advisory texel density per asset | Hand-placed seams, UDIM, atlasing several assets into one sheet |
| Unity `_MetallicGlossMap` and glTF ORM channel packing | Texture compression and mip control |
| CPU Cycles studio renders: six named views, a detail view, and procedural-versus-baked comparison | Contact sheets; comparison against reference images |
| Unity-style FBX export, checked by reading the file back | Engine presets for Unreal and Godot; glTF/GLB export |
| Per-asset manifest and folder index, with the Unity importer settings each texture needs | A consumer that applies those settings, which belongs in a game repository |
| Mesh, transform, bounds, material, PBR, UV, density, texture, normal-map, manifest, URP and FBX checks; fingerprint; provenance stamps | Rigging, LODs and animation (Phases 4 and 5) |
| Boolean carving and edge finishing; recessed engraving and embossing, as a band or a panel; grooves along a path; repeating and mirroring; shells, interior faces, n-gons and self-intersection | Sculpting, remeshing for detail, texture-space displacement |

The plan this was built to is [PLAN-v0.2.md](PLAN-v0.2.md), approved by the owner on 2026-11-13.

The toolkit's overall sequence is the seven-phase roadmap in [issue #11](https://github.com/luisfpires18/ai-workflow/issues/11), which is separate from these version numbers. Phase 1 is v0.1.0 and Phase 2 is v0.2.0, both complete. Phase 3, advanced geometry and engraving, is approved and planned in [PLAN-v0.3.md](PLAN-v0.3.md): its carving and edge finishing are merged, its engraving and modular geometry are in review, and its validation, proof asset and the 0.3.0 release remain. Adoption in a game repository is Phase 7 and is not authorized.

## Limitations and known gaps

- An FBX still carries only each material's flat Principled values. Procedural detail reaches an engine through the baked maps, not through the mesh file, so an asset that is exported without baking looks flat in game.
- `fbx_issues` compares corner normals within 5 degrees, not exactly: a triangulated export (what `export_copy` produces) round-trips to within 0.02 degrees, but a mesh left with quads or n-gons is triangulated by the exporter, which shifts normals a degree or two on non-planar polygons. The check still catches inverted normals, flat-versus-smooth mistakes and axis errors.
- `fbx_issues` proves the file's axes, units, transforms, triangles, bounds, normals and materials, not how an engine shows them. Orientation in Unity was not checked in this phase: woo-rts reports Blender -Y arriving as Unity +Z, while woo-runeforge rotates every imported mesh 180 degrees in `ModelAxisFix`.
- `mesh_issues` does not detect self-intersection; joined parts overlap by design.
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
