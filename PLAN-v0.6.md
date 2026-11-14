# Toolkit v0.6 plan: engine integration (Phase 6)

Status: approved by the owner's direction of 2026-11-14 on issue #11 ("i approve everything"), with Codex ACCEPTED on this PR standing for the approval under the milestone-run rule. Defaults the owner has not seen are in section 8.

Scope: `toolkit/blender/` only, with engine projects created as throwaway fixtures under the ignored `toolkit/blender/out/`. No game repository is touched (Phase 6's own rule on #11); Phase 7 is skipped.

## 1. What Phase 6 is for

Until now every export was checked inside Blender: `fbx_issues` reads the file back, `fbx_rig_issues` reimports it, and the README says plainly that no engine import has been tested. Phase 6 adds glTF/GLB, per-engine export presets and checks, manifests that say what each engine's importer must be told, and smoke tests that import the toolkit's output into real Unity, Unreal and Godot editors and compare what they report with what Blender built.

Probes ran before writing this plan, on this machine (Windows 11), all headless:

| Probe | Result |
|---|---|
| Engines present | Unity 6000.5.7f1 (`D:\Unity\Editor\Editor\Unity.exe`, URP among its built-in packages), Unreal Engine 5.8 (`UnrealEditor-Cmd.exe`), Godot 4.7.1 (`Godot_v4.7.1-stable_win64_console.exe`). None of them runs on the Linux CI runner |
| glTF export | `export_scene.gltf` (Khronos glTF Blender I/O 5.2.41) writes the hammer as GLB in 0.12 s: one mesh, three primitives (one per material) with `POSITION`, `NORMAL`, `TEXCOORD_0`, 668 + 1,724 + 380 = 2,772 triangles, materials Hickory, Leather, Steel. Blender (x, y, z) is glTF (x, z, -y). Its `use_selection` reads the real selection, not a `temp_override` |
| Unity, batch mode | `-createProject` 26 s; importing the hammer FBX and reading it back with an editor script 8 s: identity rotation and scale, 2,772 triangles, 3 submeshes, the three materials, bounds in metres |
| Godot, headless | `--import` 5 s, then a script loads the GLB: one `MeshInstance3D`, identity transform, 2,772 triangles, the three materials, bounds in metres |
| Unreal, commandlet | A minimal `.uproject` with the Python plugin and `-run=pythonscript -nullrhi`: 13 s to import the hammer FBX (the Unity preset, unchanged) and write a JSON of the result: a StaticMesh of 2,772 triangles, three material slots, bounds in centimetres (0.13 m became 13.0) |
| Orientation | An asymmetric marker (a base, an up post, a nub on the front -Y, a nub on +X, one material each), centre of each part as each engine reports it: **Unity** (x, y, z) → (-x, z, -y), front on +Z; **Godot** (GLB) → (x, z, -y), front on +Z (`MODEL_FRONT`); **Unreal** (FBX) → (100x, -100y, 100z) cm, front on +Y. All three are rotations from Blender's right-handed space into the engine's own, so nothing is mirrored |

So all three engines can be driven headless here in seconds, which the README could not claim until now. They cannot run in CI, so the engine tests are a local smoke run with committed evidence, and CI tests the comparison logic on recorded engine output.

## 2. Scope

In scope, from Phase 6 of #11:
1. GLB/glTF export with fixed settings, checked by reading the file back, as `fbx_issues` does for FBX.
2. Per-engine presets: Unity (FBX, `FBX_SETTINGS` as today), Unreal (the same FBX, front arriving on +Y as measured, and Unreal's naming rules checked), Godot (GLB, and Godot's import-hint name suffixes checked).
3. Engine-appropriate manifests: per engine, the file to import and the importer settings each texture needs (Unity's `UNITY_IMPORT` already exists; Unreal compression settings and sRGB; Godot `.import` options).
4. Real engine smoke tests in throwaway fixture projects: orientation, scale, triangle count, materials and normals in all three engines, LOD Groups and URP Lit material and texture settings in Unity.

Out of scope:
- Any game repository; packaging or runtime builds; engine-side scripts shipped to games.
- Skeletal mesh import in engines beyond one rig smoke import (the lamp) in each: retargeting and animation blueprints are game work.
- Unreal Nanite, Godot import scripts, Unity Addressables.

## 3. Proposed modules

### `export.py`

```python
GLTF_SETTINGS = dict(export_format="GLB", use_selection=True, export_yup=True, export_apply=True,
                     export_extras=True, export_texcoords=True, export_normals=True, export_materials="EXPORT")
def gltf(path, objects, **overrides): ...   # selects the objects for the call and restores the selection after
PRESETS = {"unity": ("fbx", FBX_SETTINGS), "unreal": ("fbx", FBX_SETTINGS), "godot": ("glb", GLTF_SETTINGS)}
def for_engine(engine, path, objects): ...  # the right exporter and settings for that engine
```

### `validate.py`

```python
def gltf_issues(path, obj, tolerance=1e-4): ...
def unreal_issues(obj): ...
def godot_issues(obj): ...
```

- `gltf_issues` parses the GLB (JSON chunk and binary chunk, no import): glTF 2.0; one mesh node named like obj with an identity transform; the same triangles per material and in total; bounds equal to Blender's under (x, y, z) → (x, z, -y); `NORMAL` and `TEXCOORD_0` present when the mesh has them; normals unit length and facing the same way as each triangle's winding; the materials by name.
- `unreal_issues`: names Unreal refuses or rewrites (spaces and `. , / \ : * ? " < > | ' # %`), a `UCX_` collision mesh that is not a closed convex hull named after its asset, and a mesh with no UV layer (Unreal's lightmap generation needs one).
- `godot_issues`: object or material names ending in Godot's import hints (`-col`, `-colonly`, `-convcol`, `-convcolonly`, `-navmesh`, `-noimp`, `-occ`, `-occonly`, `-rigid`, `-vehicle`, `-wheel`) unless the build asks for them, which would turn a mesh into collision or drop it silently.

### `manifest.py`

`ENGINE_IMPORT`: per engine and map kind, what the importer must be told: Unity's existing `UNITY_IMPORT`; Unreal `CompressionSettings` (`TC_Default`, `TC_Normalmap`, `TC_Masks`) and `SRGB`; Godot `compress/mode`, `compress/normal_map` and `process/normal_map_invert_y` (the toolkit bakes OpenGL normals, which Godot uses as they are). `engine_entry(engines, files)`: per engine, the file to import, the measured axis mapping and the texture settings. `build(..., engines=None)`; `manifest_issues` checks the entry's types.

### `engines/` (new; runs outside Blender, not in CI)

```
toolkit/blender/engines/smoke.py        # system Python: exports fixtures with Blender, runs each engine found, compares
toolkit/blender/engines/unity/Smoke.cs  # editor script: imports, reads back, applies and reads importer settings, URP Lit
toolkit/blender/engines/godot/smoke.gd  # headless script: loads each GLB, reads back
toolkit/blender/engines/unreal/smoke.py # commandlet Python: imports each FBX, reads back
toolkit/blender/engines/compare.py      # plain Python: the comparison of an engine's report with Blender's expectation
```

`smoke.py` finds engines from `UNITY_BIN`, `UNREAL_BIN`, `GODOT_BIN` (or the probed default paths), creates fixture projects under `toolkit/blender/out/engines/` (a Unity project with URP added from the editor's built-in package, a minimal Unreal `.uproject` with the Python plugin, a Godot `project.godot`), exports the fixtures (the orientation marker, the hammer with its LODs, the panel with its baked maps and manifest, the lamp rig), runs each engine, and writes `report.json`: per engine and fixture, what was measured, what was expected, and pass or fail. An engine that is not found is reported as `not run`, never as passed. A run's report is committed under `toolkit/blender/engines/results/` as evidence.

`compare.py` holds the expectation logic and is unit-tested in CI against recorded engine output (`tests/fixtures/engines/*.json`), so the comparison is covered even though the engines are not.

What each engine run checks:

| Check | Unity | Unreal | Godot |
|---|---|---|---|
| Axis mapping and front, from the marker | (-x, z, -y), front +Z | (100x, -100y, 100z) cm, front +Y | (x, z, -y), front +Z |
| Scale (dimensions) and identity transform | yes | yes (cm) | yes |
| Triangles and materials per asset | yes | yes | yes |
| Normals face out (stored normal against triangle winding) | yes | yes | yes |
| LOD Group from `_LOD<n>` names | yes | reported, not expected | reported, not expected |
| Texture importer settings from the manifest, URP Lit material with the maps in its slots | yes | compression and sRGB applied and read back | `.import` options read back |
| Rig: skeleton bone count and clip names after import (the lamp) | yes | yes | yes |

## 4. Proof asset

No new asset: the engine run uses the marker (built in `engines/smoke.py` from `geometry.box`), the hammer and its LODs, the panel and the lamp. Each proof asset's fingerprint stays as it is. Evidence: the committed `report.json` of a full run, and the engines' own logs summarised in the PR.

## 5. Tests

The 255 existing tests stay. New CI tests:

glTF and presets (`tests/test_gltf.py`):
- `gltf` writes a GLB whose `gltf_issues` is empty for the hammer, the panel and the bracket
- `gltf_issues` reports a wrong node name, a moved node, missing normals, flipped normals, a missing material and a triangle-count change (each from a file exported after breaking the source or by editing the JSON chunk)
- `for_engine` uses FBX for Unity and Unreal and GLB for Godot; `FBX_SETTINGS` is unchanged
- `gltf` restores the selection and active object it changed
- `unreal_issues` and `godot_issues` each report every rule on a mesh broken for it and pass clean meshes

Manifests (`tests/test_engines.py`):
- `engine_entry` lists each engine's file, axes and texture settings; `manifest_issues` accepts it and reports malformed entries; manifests without it stay valid
- `compare.py` passes the recorded good run of each engine and reports each wrong case built from it (a swapped axis, a mirrored axis, a scale of 100, a lost material, flipped normals, a missing LOD Group, a wrong texture setting, a missing clip), and reports `not run` for an absent engine as not passed

CI runtime stays about the same: GLB export is fast and no engine runs in CI.

## 6. Acceptance criteria

1. The 255 existing tests pass; every proof asset's fingerprint and `FBX_SETTINGS` are unchanged.
2. `gltf` and `gltf_issues` work and are tested against each break in section 5.
3. Engine presets, `unreal_issues` and `godot_issues` exist and are tested.
4. Manifests carry engine entries with importer settings per engine, validated.
5. `engines/smoke.py` runs Unity, Unreal and Godot headless here and its committed report shows each check in section 3 as measured, with any failure explained or fixed; an engine that could not run is reported `not run`.
6. `compare.py` is covered in CI by recorded engine output.
7. Both required CI workflows are green; the toolkit job stays under three minutes.
8. The README lists exactly what was verified in a real engine (which engine, version and check) and what was not.
9. The last step sets `__version__` to `0.6.0` and updates `.ai/STATE.md` (Phases 4 to 6 done; Phase 7 not authorized).

## 7. Risks

| Risk | Effect | Mitigation |
|---|---|---|
| Engines cannot run in CI | Engine behaviour can regress unseen | Recorded output tests the comparison in CI; the README says the engine run is local, with its date and versions |
| A Unity editor is already open on this machine (another project) | Licence or lock conflicts | Fixture projects are separate folders; batch mode on its own project worked during the probes |
| Engine versions differ on the owner's other machines | Results may not transfer | The report records each engine's version; the README names them |
| Unreal's front arrives on +Y, not its +X forward | Static meshes face sideways in an Unreal level | Recorded as measured; Unreal's `Force Front XAxis` import option or a per-game export axis is the game's choice, stated in the README, not changed here |
| URP package resolution offline | The Unity fixture cannot add URP | It uses the editor's built-in package; if that fails, URP checks are reported `not run` with the error |
| Long engine runs | Slow local loop | Each engine took 5 to 26 s in the probes |

## 8. Settled defaults

| Decision | Default | Why |
|---|---|---|
| Unity and Unreal file | the same FBX (`FBX_SETTINGS`) | Both import it at the right scale and with identity transforms (section 1); one file is simpler |
| Godot file | GLB | Godot's native import path; FBX in Godot goes through a converter |
| glTF up axis | +Y (`export_yup`) | The glTF standard |
| Unreal front | +Y, as it lands | Matches Unreal's skeletal mesh convention; a game picks `Force Front XAxis` if it wants +X |
| Normal maps | OpenGL (+Y), as baked | Unity and Godot use OpenGL normals; Unreal's importer flips green for DirectX when told, which its manifest entry states |
| Engine run | local, evidence committed | No engine on the CI runner |

## 9. How the work splits

Each step is a branch, a draft PR, CI, a Codex review at effort `medium`, and a merge on ACCEPTED.

1. Step 1, glTF and presets: `gltf`, `GLTF_SETTINGS`, `PRESETS`, `for_engine`, `gltf_issues`, `unreal_issues`, `godot_issues`, `ENGINE_IMPORT`, `engine_entry`, tests, README section. Medium.
2. Step 2, engine smoke tests: `engines/` (runner, three engine scripts, `compare.py`), recorded output fixtures and their CI tests, a full local run with its report committed, fixes the run calls for. Large.
3. Step 3, the version: README's verified and not-verified list, `0.6.0`, `.ai/STATE.md`. Small.

## 10. What this plan does not promise

- That engine results hold on other engine versions or machines: the report names the versions used.
- Runtime or packaged-build behaviour, or how an asset looks in an engine: the checks read imported data, not pixels. In-engine screenshots for the owner are a deferred check on #11.
- Anything in a game repository.
