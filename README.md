# Blender toolkit

Shared Blender Python for building game assets in the Weapons of Order repositories: mesh construction, materials, studio renders, FBX export and technical validation. It runs in Blender's own Python (`bpy`) and needs no Blender MCP, no Claude, no network, no pip packages and no add-ons beyond the FBX add-on that ships enabled with Blender.

**Tested with Blender 5.2.3 LTS** (Windows 11 locally; Linux in CI, `.github/workflows/blender-toolkit.yml`). The version is `TESTED_BLENDER` in `__init__.py`; importing the toolkit under another minor version prints a warning. Toolkit version: `__version__` (0.1.0).

## Modules

| Module | Holds |
|---|---|
| `__init__.py` | `reset_scene()` (factory settings, metric units; refuses in an interactive Blender), `toolkit_commit()`, version |
| `geometry.py` | `mesh_object`, `loft` (cross-sections, optional tip), `lathe` (revolved profile), `box`, `rect`; live `bevel`, `weighted_normals`, `smooth_by_angle`; `clean`, `recalc_normals`, `triangulate`; `apply_modifiers`, `apply_transforms`, `pivot_to_origin`, `bounds`; `uv_unwrap`; `export_copy` (joined, baked, triangulated copy; sources stay editable) |
| `uv.py` | `unwrap` (smart project, even island scale, pack), `pack`, `texel_density`, `set_texel_density`, `uv_bounds`; padding is in pixels at a stated texture size |
| `materials.py` | `pbr` (one Principled BSDF), procedural `metal`, `leather`, `wood`; `METALS` (measured linear base colours), `hex_color` (sRGB hex to linear) |
| `bake.py` | `bake_map` / `bake_maps` (base colour, normal, roughness, metallic, AO, emission, with high-to-low through a cage), `pack_metallic_smoothness` (Unity) and `pack_orm` (glTF), `baked_material`, `setup` |
| `render.py` | `studio` (CPU Cycles, gradient studio world, three-light rig carried by the camera), `frame`, `render`, `reference_views`; `VIEWS`: front, back, side, top, three_quarter, isometric, plus a detail view of any box |
| `export.py` | `fbx` with `FBX_SETTINGS`; `provenance` and `stamp` (custom properties that travel in the FBX and the `.blend`) |
| `validate.py` | `asset_report` / `passed`; `mesh_issues`, `transform_issues`, `bounds_issues`, `material_issues`, `pbr_issues`, `uv_issues`, `uv_island_issues`, `density_issues`, `island_count`, `budget_issues`, `texture_issues`, `normal_map_issues`, `fbx_issues` (reads the FBX back, corner normals included); `stats`, `fingerprint` |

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

## Proof asset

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

## Visual approval is separate

`validate` checks topology, transforms, bounds, materials, UVs, budgets and the FBX file. It cannot tell whether an asset looks right, reads at gameplay size or matches the art direction. Passing checks never make an asset production-quality. `reference_views` produces the same views with the same lighting every run so a person can compare iterations; approval of those renders is the owner's call and is recorded separately from the technical result. The hammer passes every check; visually it is a clean blockout with plausible materials, not a finished prop (flat-looking steel, faint leather grain).

## Supported today and planned

| Today | Planned (not implemented) |
|---|---|
| Loft, lathe, box and raw-mesh construction; live bevel and weighted normals; smoothing by angle | Booleans, mirror and array helpers; texel-density-aware UVs |
| Procedural metal, leather, wood and generic Principled materials with plausible exported values | Baking procedural detail to image textures so engines get it |
| CPU Cycles studio renders: six named views and a detail view; EEVEE and Workbench via `engine=` | Contact sheets; comparison against reference images |
| Unity-style FBX export, checked by reading the file back | Engine presets for Unreal and Godot; glTF/GLB export |
| Mesh, transform, bounds, material, PBR, UV, budget and FBX checks; fingerprint; provenance stamps | Engraving, rigging, LODs and animation (excluded from this phase) |

Texture baking, UV padding and texel density, an export manifest and baked-versus-procedural comparison renders are planned for v0.2: [PLAN-v0.2.md](PLAN-v0.2.md), proposed and awaiting the owner's approval.

## Limitations and known gaps

- Procedural material detail does not reach the engine: the FBX carries only each material's flat Principled values, as `materials.py` explains.
- `fbx_issues` compares corner normals within 5 degrees, not exactly: a triangulated export (what `export_copy` produces) round-trips to within 0.02 degrees, but a mesh left with quads or n-gons is triangulated by the exporter, which shifts normals a degree or two on non-planar polygons. The check still catches inverted normals, flat-versus-smooth mistakes and axis errors.
- `fbx_issues` proves the file's axes, units, transforms, triangles, bounds, normals and materials, not how an engine shows them. Orientation in Unity was not checked in this phase: woo-rts reports Blender -Y arriving as Unity +Z, while woo-runeforge rotates every imported mesh 180 degrees in `ModelAxisFix`.
- `mesh_issues` does not detect self-intersection; joined parts overlap by design.
- `pbr_issues` reads the Principled node's own values, not image textures.
- `uv_unwrap` is Smart UV Project: non-overlapping islands, but no hand-placed seams or texel-density control.
- Framing fits the bounding sphere, so long thin assets leave margins in some views.
- Byte-identical renders are verified on one machine and Blender build; other CPUs or operating systems may differ slightly.
- Vendoring needs `gh` access to this private repository; consumer CI would need a token.
