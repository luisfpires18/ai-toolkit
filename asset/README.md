# Asset toolkit (Blender)

Shared Blender Python for building game assets in the Weapons of Order repositories: mesh construction, materials, studio renders, FBX export and technical validation. It runs in Blender's own Python (`bpy`) and needs no Blender MCP, no Claude, no network (except `cli.py source`), no pip packages and no add-ons beyond the FBX add-on that ships enabled with Blender.

**Tested with Blender 5.2.3 LTS** (Windows 11 locally; Linux in CI, `.github/workflows/asset-toolkit.yml`). The version is `TESTED_BLENDER` in `__init__.py`; importing the toolkit under another minor version prints a warning. Toolkit version: `__version__` (0.10.0); what changed in each tag is in [CHANGELOG.md](CHANGELOG.md).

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
| `sprite.py` | `sheets` (2D sprite sheets rendered from a 3D model, one per clip), `sheet_issues` (frame size, grid, transparency) |
| `source.py` | System Python: `source` (through the owner's provider: `providers/` holds the Meshy, Tripo and Poly Haven CC0 adapters and `resolve`), `record` and `rows` for `assets.md`, `provenance_issues`; `provenance.py` writes `assets/<name>/provenance.json` |
| `legacy.py` | System Python: the game's `legacy.json` (assets made before 0.9.0, with source and reason), `--legacy` on `validate` and `provenance`, triangle budgets of a manifest without the toolkit schema |
| `manifest.py` | `build` (optional `rig`, `lods`, `budget`, `engines`), `engine_entry`, `ENGINE_AXES`, `ENGINE_IMPORT`, `rig_entry`, `lod_entry`, `write`, `read`, `texture_entry`, `index`, `index_entry`; `UNITY_IMPORT` (importer settings per map kind), `URP_SLOTS` |
| `validate/` (package: `mesh`, `uvs`, `textures`, `manifests`, `intersection`, `rigs`, `fbx`, `gltf`, `engines`, `reports`; `from asset import validate` re-exports the names below) | `asset_report` / `passed`; `bone_issues`, `skin_issues`, `clip_issues`, `fbx_rig_issues`, `rig_report`; `lod_issues`; `triangle_quality_issues`, `draw_calls`, `texture_memory`, `budget`, `budget_report`; `gltf_issues`, `unreal_issues`, `godot_issues`; `mesh_issues`, `transform_issues`, `bounds_issues`, `material_issues`, `pbr_issues`, `uv_issues`, `uv_island_issues`, `density_issues`, `island_count`, `budget_issues`, `shell_count` / `shell_issues`, `interior_face_issues`, `ngon_issues`, `self_intersection_issues`, `feature_size_issues`, `texture_issues`, `normal_map_issues`, `manifest_issues`, `urp_issues`, `urp_unconsumed`, `fbx_issues` (reads the FBX back, corner normals included); `stats`, `fingerprint` |

Conventions: metres, +Z up, the asset's front faces -Y. `FBX_SETTINGS` is the export call woo-runeforge and woo-rts already use (`FBX_SCALE_ALL`, forward `-Z`, up `Y`, baked space transform, face smoothing, `STRIP` paths), plus triangulation on export.

Export meshes are triangulated by `export_copy` before the FBX is written, because the exporter's own triangulation recomputes corner normals and throws away baked custom normals, such as a Weighted Normal result (up to 12 degrees off, measured on the proof asset's head). `validate.fbx_issues` compares the file's normals with the mesh and reports that kind of loss.

## Run in background mode

From the repository root, with `BLENDER_BIN` set if Blender is not on PATH (root `README.md`):

```bash
bash scripts/blender.sh asset/tests/run.py
```

```bash
bash scripts/blender.sh asset/examples/hammer.py --size 512
```

`scripts/blender.sh` runs `blender --background --python-exit-code 1 --python <script> -- <args>`, so a failing script or test exits 1. Scripts start with `reset_scene()`, which loads factory settings: the owner's startup file, preferences and add-ons cannot change the result, and Blender's online access stays off. In a live Blender (for example through the MCP) `reset_scene()` refuses, because it would discard the open file. Phase scripts that edit a master `.blend` (`modules/blender.md`) skip `reset_scene()` and use the other helpers unchanged.

An asset script follows the proof asset's shape: build sources with live modifiers, `export_copy` them into one mesh, set the pivot, unwrap, `stamp` provenance, `validate.asset_report`, `export.fbx`, `validate.fbx_issues`, then `render.reference_views` for review.

## Pin a tag

Use from another repository: pin a tag (for example `asset-v0.9.0`, made by `scripts/release.sh`) or a full commit SHA and extract only `asset/` and `common/` into an ignored folder. Never track `main`. Only this fetch uses the network (and `gh` signed in with access to this private repository); builds run offline from the copy.

1. Commit the pin, the tag or SHA, as `Tools/blender-toolkit.ref`, and ignore `Tools/.blender-toolkit/`.
2. Fetch it once per clone and after each pin change (Git Bash):

   ```bash
   ref=$(cat Tools/blender-toolkit.ref); dest=Tools/.blender-toolkit
   rm -rf "$dest" && mkdir -p "$dest"
   gh api "repos/luisfpires18/ai-toolkits/tarball/$ref" | tar -xz -C "$dest" --strip-components=1 --wildcards '*/asset/*' '*/common/*'
   echo "$ref" > "$dest/asset/REF"
   ```

   `REF` makes `toolkit_commit()`, and so every stamped asset, record the exact toolkit ref.
3. In each build script, put the folder that holds `asset/` on the path:

   ```python
   sys.path.insert(0, str(Path(__file__).resolve().parent / ".blender-toolkit"))
   from asset import geometry as geo, materials as mat, export, validate, reset_scene
   ```

4. From `asset-v0.11.0`, a game with assets made before `asset-v0.9.0` lists them in its own `legacy.json` beside its other overrides and passes `--legacy <file>` to `validate` and `provenance` (format: [API.md](API.md), section legacy); existing assets are never edited.

Upgrading means changing the pin in a reviewed PR and rebuilding; a geometry change shows as a new `fingerprint` and triangle count.

### Example: woo-runeforge (not added to that repository)

woo-runeforge weapons have the grip centre at the origin, length along +Z, one triangulated mesh per FBX, lowercase file names and material names that exist in `Assets/Models/materials.json`. A builder there could read:

```python
"""Tools/build_test_blade.py: blender -b --factory-startup -P Tools/build_test_blade.py -- <Assets/Models>"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / ".blender-toolkit"))
from asset import geometry as geo, materials as mat, export, validate, reset_scene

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

## Sourcing, provenance and sprites

The owner selects the provider; these commands use it and never switch. Run them from the game repository root.

```bash
python asset/cli.py source Tree_Oak --provider meshy --prompt "low poly oak tree"   # stops: asks the owner's yes
python asset/cli.py source Tree_Oak --provider meshy --prompt "low poly oak tree" --yes
python asset/cli.py provenance assets                             # CI gate: every file has a row
```

Every Meshy or Tripo model gets `assets/<name>/provenance.json` (provider, model version, task id, prompt, estimated and actual cost, licence, date, toolkit version and commit, file hash); `provenance` FAILs a Meshy or Tripo row without it. Assets made before asset 0.9.0 go on the game's own legacy list (`--legacy Art/toolkit/legacy.json` on `provenance` and `validate`): listed ones print `LEGACY: <name>: <reason>` instead of failing, and a manifest without the toolkit schema or the `engines` block is checked only for what it holds (triangle budgets). A row can cover a group of files explicitly with `` `glob:<pattern>` `` in its Name cell (see [API.md](API.md), CLI `provenance`). The provider is `--provider meshy|tripo|polyhaven`, else `ASSET_PROVIDER`, else `asset_provider: <name>` in `.ai/PROJECT.md`; with none set `source` FAILs. There is no default and no fallback: a missing key, a short balance or a provider error FAILs naming that provider. Keys: `MESHY_API_KEY`, `TRIPO_API_KEY` (the Tripo path calls the OpenAPI and bills the Tripo OpenAPI account, not the Tripo Studio subscription that the Tripo MCP uses). Poly Haven needs no key and is all CC0 (`--free` is a deprecated alias of `--provider polyhaven`). Anything else is never downloaded: the FAIL line gives a search link, the owner fetches it, then `source <name> --record "Free asset (Sketchfab, CC-BY: <author>)" --licence CC-BY` writes the row. Add `--blender` once Blender adjusted the asset.

Commercial licence check (AIT-031): `common/licences.json` records, per provider route, whether commercial use is `allowed`, `refused` or `unknown`, with the official source URL and the date it was verified. A game's `.ai/PROJECT.md` says `commercial: true|false` (missing counts as `true`) and names the owner's account route per provider with `licence_routes: elevenlabs/api/creator, meshy/pro`. Only the owner adds `owner_approved: YYYY-MM-DD` to an entry. Inside such a commercial project a route that is not both `allowed` and `owner_approved`, or no route, prints `FAIL: licence: ...` before any provider call, copy or registry row. Outside a project (no `.ai/PROJECT.md`: tests, examples) and in `commercial: false` projects nothing is blocked. `cli.py licence <provider> [--route R] [--project D]` shows the verdict. `source`, `source --record` and `produce` check first; new `provenance.json` files keep the verdict as `licence_check`, and `provenance` FAILs one whose route is no longer allowed. Records without `licence_check` (asset 0.11.0 and older) are not re-checked.

### Animation recipe (Meshy MCP)

1. `meshy_check_balance` (free). Get the owner's yes for the credits below.
2. `meshy_rig` on the model's task id (5 credits, walking and running included).
3. `meshy_list_animations` (free), then `meshy_animate` per action (3 credits each).
4. `meshy_download_model` as GLB into `assets/<name>/`; `source <name> --record MeshyAI --licence "Meshy terms" --provider meshy --task-id <id> --prompt "<prompt>" --model <ai_model>` writes the row and `provenance.json` (Tripo MCP: `--record "Tripo AI" --licence "Tripo terms" --provider tripo ...`).
5. 2D: `bash scripts/blender.sh asset/cli.py sprite assets/<name>/<name>.glb --angles 8 --anims idle walk --frames 8 --size 128 --out assets/<name>/sprites`. Each sheet is checked; check any other sheet with `sprite-check <png> --frame 128 --grid 8x8`.

Rows of a sheet are angles (row 0 faces front, -Y, then counter-clockwise from above); columns are frames. Every clip of one model shares one framing, so the sprite never jumps between sheets.

## Produce one asset

`produce` runs one job through the whole pipeline for the owner's provider (Meshy or Tripo; the job's `provider`, else `ASSET_PROVIDER`, else `.ai/PROJECT.md`) and never switches provider:

```bash
bash scripts/blender.sh asset/cli.py produce assets/Warden/job.json
```

```json
{"name": "Warden", "class": "character", "reference": "reference.json", "provider": "meshy",
 "overrides": {"contract": "character_budget.json"},
 "input": {"file": "warden.glb", "task_id": "<task id>", "model": "meshy-t2.5"}}
```

Without `input` the run stops after the plan: `plan.json` holds the adapter's MCP call (and REST request) with its cost (for `polyhaven`, a free CC0 library fetch with the search words and the job's optional `asset_id`, no generation profile), the line is `WAIT: ...` and the exit code 0. The agent makes that call, downloads the model, adds it as `input` and runs `produce` again. Stages: reference, plan, record, correct, normalize, uv_bake, palette, lod, rig, animation, export, contract, evidence; only plan, record and correct depend on the provider. Evidence goes under `out` (default `<job dir>/<name>`): `report.json`, `metrics.json` (deterministic: a re-run on the same input writes the same bytes), `source/` with `provenance.json`, `textures/`, `export/` (the contract engine's FBX or GLB and its manifest) and `renders/` (front, side, back, three-quarter). Job schema and stage details: [API.md](API.md), section produce.

## Features and proof assets

- [FEATURES.md](FEATURES.md): UVs, baking, carving, engraving, rigging, clips, LODs, budgets, glTF presets, engine smoke tests and the manifest.
- [PROOF-ASSETS.md](PROOF-ASSETS.md): the panel, lamp and hammer assets built to prove each version.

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

### Playback (2026-11-30)

A second local run, `python asset/cli.py engine smoke --engines unity godot` on 2026-11-30, report in [engines/results/2026-11-30/](engines/results/2026-11-30/report.json): 69 checks, all passed, with **Unity 6000.5.7f1** and **Godot 4.7.2** (Unreal not run). Fixtures: the contract humanoid (`examples/rigs.py`, 24 bones, no mesh) with its looping `walk` clip (frames 1..25 at 24 fps, 1.0 s), and the box sprites from `examples/atlas.py` packed for Godot (`frames.tres`, 16 animations of 4 frames at 8 fps).

| Playback verified | Unity | Godot |
|---|---|---|
| Humanoid avatar | `humanoid.fbx` reimported as Humanoid, avatar from the rig contract's Unity bone map (22 bones mapped): `isValid` and `isHuman` | n/a |
| Clip length read back from the engine | `AnimationClip.length` 1.0 s | `Animation.length` 1.0 s |
| Clip played | no (length and `humanMotion` only) | `AnimationPlayer` plays `walk` from 0 for its length; all 24 bone positions then match Blender's pose at frame 25 within 0.01 m |
| SpriteFrames | n/a | `frames.tres` loads; each animation's frame count, every frame's atlas texture and 8 fps match |

Not verified for playback: Unreal (out of scope); Unity playing a clip or sampling a pose, and the muscle/retarget result of the Humanoid avatar; whether Godot loops the clip (glTF carries no loop flag, it imports with loop mode none); an `AnimatedSprite2D` stepping through the frames; skinned meshes. Found by this check: Blender's glTF export keeps a clip that starts at frame 1 at 1/24 s, and Godot then reports 1.0417 s for a 1.0 s clip; the fixture exports with `export_anim_slide_to_zero=True`, `export.GLTF_SETTINGS` does not yet.

**Not verified in any engine:** how anything looks (the engines ran headless and rendered no pixels; in-engine screenshots are a deferred owner check on #11); whether LODs switch at sensible distances; animation playback in Unreal (only bone counts and clip names); skinning deformation (the humanoid fixture has no mesh) and retargeting in the engines; Unreal materials built from the textures, and Godot materials using them; packaged or runtime builds; other engine versions, other platforms (only Windows), and Linux CI (no engine there). Real GPU texture memory is not measured; `budget` is an estimate. No game repository was used.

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
| Unity-style FBX export, checked by reading the file back | - |
| Per-asset manifest and folder index, with the Unity importer settings each texture needs | A consumer that applies those settings, which belongs in a game repository |
| Mesh, transform, bounds, material, PBR, UV, density, texture, normal-map, manifest, URP and FBX checks; fingerprint; provenance stamps | Checks inside a game's own import pipeline beyond the first asset per game (Phase 7) |
| GLB export and its check; Unity, Unreal and Godot presets and name rules; engine manifests with axes and importer settings; a headless smoke run in Unity, Unreal and Godot | In-engine renders; engine runs in CI; other engine versions and platforms |
| LOD chains with deviation, normal, material and UV checks; chosen triangulation and sliver checks; batching by material; triangle, draw-call and estimated texture-memory budgets | Material atlases (measured, not worth it here), impostors, engine LOD switching |
| Skeletons from plain values with chains, mirroring and bone collections; binding with automatic or scripted weights; bone, skin and clip checks; keyed clips on NLA tracks; a rig FBX checked by reimporting it and comparing the deformed mesh frame by frame | Humanoid avatars, retargeting, IK, shape keys, root motion; an engine import of the rig (Phase 6) |
| Boolean carving and edge finishing; recessed engraving and embossing, as a band or a panel; grooves along a path, square or with sloped walls for a normal map; repeating and mirroring; shells, interior faces, n-gons and self-intersection, opt-in per asset in `asset_report`; an engraving's width against the texel density | Sculpting, remeshing for detail, texture-space displacement; sloped walls for `engrave` |
| CLI: `validate`, `engine smoke`, `source`, `provenance`, `sprite`, `sprite-check`, `produce` (one asset job through every stage, see below) | CLI: `polish3d` |

The plans this was built to are [PLAN-v0.2.md](PLAN-v0.2.md) and [PLAN-v0.3.md](PLAN-v0.3.md), each approved by the owner on 2026-11-13, and [PLAN-v0.4.md](PLAN-v0.4.md), [PLAN-v0.5.md](PLAN-v0.5.md) and [PLAN-v0.6.md](PLAN-v0.6.md), approved by the owner's direction of 2026-11-14 with Codex ACCEPTED under the milestone-run rule.

The toolkit's overall sequence is the seven-phase roadmap in [issue #11](https://github.com/luisfpires18/ai-workflow/issues/11), which is separate from these version numbers. Phase 1 is v0.1.0, Phase 2 is v0.2.0, Phase 3, advanced geometry and engraving, is v0.3.0, Phase 4, rigging and animation, is v0.4.0, Phase 5, optimization, is v0.5.0, and Phase 6, engine integration, is v0.6.0. Adoption in a game repository is Phase 7: the owner approved it on 2026-11-14 for one asset per game (woo-runeforge `steel_sword`, woo-rts `Rock`, rpg_woo `fallen_tree`, each pinned to toolkit 0.6.0; woo-arsenal and woo-3d have no Blender models), and anything beyond that needs the owner's per-repository authorization. Status and deferred owner checks are on ai-workflow#11.

## Limitations and known gaps

- Texture memory in `budget` is an estimate from the image size and Unity's default desktop formats; the real figure depends on the engine, the platform and the importer settings.
- An FBX still carries only each material's flat Principled values. Procedural detail reaches an engine through the baked maps, not through the mesh file, so an asset that is exported without baking looks flat in game.
- `fbx_issues` compares corner normals within 5 degrees, not exactly: a triangulated export (what `export_copy` produces) round-trips to within 0.02 degrees, but a mesh left with quads or n-gons is triangulated by the exporter, which shifts normals a degree or two on non-planar polygons. The check still catches inverted normals, flat-versus-smooth mistakes and axis errors.
- `fbx_issues` proves the file's axes, units, transforms, triangles, bounds, normals and materials. How engines import it is the engine smoke run's job (below); woo-rts and woo-runeforge's own conventions (woo-runeforge rotates every imported mesh 180 degrees in `ModelAxisFix`) were handled in Phase 7, one asset per game (ai-workflow#11).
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
