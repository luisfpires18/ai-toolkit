# Toolkit v0.5 plan: optimization (Phase 5)

Status: approved by the owner's direction of 2026-11-14 on issue #11 ("i approve everything"), with Codex ACCEPTED on this PR standing for the approval under the milestone-run rule. Defaults the owner has not seen are in section 8.

Scope: `toolkit/blender/` only. No game repository is touched; adoption is Phase 7, which the owner skipped.

## 1. What Phase 5 is for

Phases 1 to 4 make an asset correct. Phase 5 makes it cheap: fewer triangles at a distance (LODs), triangulation and normals that are chosen rather than left to the exporter, fewer draw calls where several objects share materials, and one report that states an asset's triangle, draw-call and texture cost against a budget.

Headless probes ran on Blender 5.2.3 (Windows 11, `--background --factory-startup`) on the three existing proof assets before writing this plan. The scripts stay in the session's scratch folder.

| Probe | Result |
|---|---|
| Collapse decimation, ratio 0.5 and 0.25 | Hammer 2,772 triangles to 1,386 and 692, panel 216 to 108 and 54, bracket 1,024 to 512 and 256; every result still closed and outward (`mesh_issues` empty), 4 to 30 ms each |
| Shape deviation | Two-sided distance between source and LOD (nearest surface point both ways, BVH): hammer 0.36 mm at 0.5 and 0.69 mm at 0.25; panel 0.26 and 0.48 mm; bracket 0.18 and 0.90 mm |
| Determinism | Decimating two copies gives the same `fingerprint` on all three assets at both ratios |
| What decimation keeps | The UV layer (hammer `uv_issues` empty at 0.25), all three material slots, each still used by faces, and the custom normal layer |
| Planar dissolve before collapse | 15 % fewer triangles on the hammer at the cost of 1.2 to 1.4 mm deviation instead of 0.4 to 0.7; nothing gained on the panel. Not worth a default |
| Face normals after decimation | Area-weighted angle between each LOD face and the source face nearest its centre, hammer at 0.25: median 0.4°, 95th percentile 14.9°. The hammer's 1 % tail at 80 to 94° is the nearest-face match landing on the handle inside the head (its parts overlap by design), so a normal check has to be a percentile, not a maximum |
| Triangulate modifier defaults | `quad_method="SHORTEST_DIAGONAL"`, `ngon_method="BEAUTY"`: what `geometry.triangulate` has always used, so every existing fingerprint depends on them |
| Draw calls | The hammer has 3 materials, the panel 2, the bracket 1. One object costs one draw call per material its faces use |

## 2. Scope

In scope, from Phase 5 of #11:
1. LOD creation and validation: a LOD chain from one mesh by ratio, each LOD checked for topology, shape deviation, kept materials and UVs, and the triangle reduction it promised; exported in one FBX with Unity's `_LOD<n>` naming; recorded in the manifest.
2. Controlled triangulation and normals: the triangulation method as a stated choice, a triangle-quality check (slivers), and a normal check between a LOD and its source.
3. Batching: joining objects that share materials into one mesh, which cuts draw calls from objects × materials to materials. Measured in the tests, not assumed.
4. Reporting: triangles, draw calls and estimated texture memory for an asset (meshes plus its manifest's textures), against stated budgets.

Out of scope, and why:
- **Material atlases.** Measured first: the proof assets use one to three materials, so an atlas saves at most two draw calls per asset, while it needs every material rebaked into one sheet and lowers each part's texel density. Unity's SRP Batcher already makes switching between materials that share a shader cheap. An atlas does not earn its place in the shared toolkit; if a game shows many small props with separate materials, it can be planned there with that game's numbers.
- Engine-side LOD groups, impostors, occlusion: Phase 6 and the engines.
- Remeshing and retopology.

## 3. Proposed modules

### `lod.py` (new)

```python
def lod_chain(obj, ratios=(0.5, 0.25), collection=None): ...
    # [obj renamed <name>_LOD0, <name>_LOD1, ...]: each LOD a collapse-decimated copy of LOD0 at ratio of LOD0's
    # triangles, modifiers applied, triangulated (geometry.triangulate), materials and UVs kept. Ratios strictly
    # decreasing in (0, 1); raises ValueError otherwise. LOD0 is obj itself, unchanged apart from its name.
def deviation(source, lod): ...
    # two-sided largest distance in metres between the surfaces (BVH nearest point, vertices of each onto the other)
def normal_deviation(source, lod, percentile=0.95): ...
    # area-weighted percentile of the angle (degrees) between each lod face and the source face nearest its centre
def screen_heights(count, first=0.6, factor=0.5): ...
    # Unity LODGroup relative screen heights per LOD: 0.6, 0.3, 0.15, ...; the last LOD culls below its height
```

### `geometry.py`

`triangulate(obj, quad_method="SHORTEST_DIAGONAL", ngon_method="BEAUTY")`: the method becomes a parameter with today's defaults, so every existing asset triangulates exactly as before. `batch(objects, name, collection=None)`: one mesh joined from copies of the objects with modifiers and transforms applied, materials merged by name, so draw calls become the number of distinct materials. It is `export_copy` without triangulation forced, kept as a named operation because its purpose (batching) is different and it is reported.

### `validate.py`

```python
def lod_issues(source, lods, max_deviation, max_normal_angle=20.0, tolerance=0.1): ...
def triangle_quality_issues(obj, min_angle=1.0): ...
def draw_calls(objects): ...
def texture_memory(textures): ...
def budget_report(objects, textures=(), max_triangles=None, max_draw_calls=None, max_texture_mb=None): ...
```

- `lod_issues`: per LOD, `mesh_issues`; triangles more than `tolerance` (10 %) above the ratio's target or not below the previous LOD; `deviation` above `max_deviation` metres; `normal_deviation` above `max_normal_angle` degrees; a material slot lost or no longer used; a UV layer lost or failing `uv_issues`; names not `<base>_LOD<n>` in order.
- `triangle_quality_issues`: triangles with an inner angle under `min_angle` degrees (slivers, which shade badly and waste rasterisation) and non-triangles in a mesh meant for export.
- `draw_calls`: the sum over objects of the distinct materials their faces use (an object with no material counts one).
- `texture_memory`: per texture from its file (width, height): uncompressed RGBA8 with a full mip chain (`w * h * 4 * 4/3` bytes), and the block-compressed size Unity's defaults give (BC7 for colour, BC5 for normal maps, BC4 for single-channel data: 1, 1 and 0.5 bytes per pixel, with mips). Both are estimates and labelled so.
- `budget_report`: `{"triangles": [...], "draw_calls": [...], "texture_memory": [...]}` issues against the given budgets, plus the numbers, in the shape `passed()` reads.

### `export.py` and `manifest.py`

`fbx` already exports several objects; `lod_chain` names them so Unity builds an LOD Group on import. `manifest.lod_entry(lods, heights)` records, per LOD, its name, triangles, deviation and screen height; `build(..., lods=None, budget=None)` adds the entries only when given, so existing records do not change. `manifest_issues` checks their types.

## 4. Proof asset

The hammer gains LODs in a separate example, `examples/hammer_lods.py`, so `hammer.py` and its fingerprint stay as they are: LOD0 to LOD2 at ratios 0.5 and 0.25, checked with `lod_issues`, exported as `test_hammer_lods.fbx`, reported with `budget_report`, recorded in a manifest, and rendered side by side from one camera. A batching test joins twelve copies of a two-material part and shows 24 draw calls become 2. Output goes to the ignored `toolkit/blender/out/hammer_lods/`; one comparison render per LOD is committed.

## 5. Tests

The 229 existing tests stay. New tests, one behaviour each:

LODs (`tests/test_lod.py`):
- `lod_chain` names `<base>_LOD0..n`, reaches each ratio within 10 %, keeps materials and UVs, and is reproducible
- bad ratios (not decreasing, 0, 1, negative) raise before anything is created
- `deviation` is 0 for a copy and equals a known offset for a moved copy; `normal_deviation` is 0 for a copy
- `lod_issues` is clean on a good chain and reports each rule on a chain broken for it (too many triangles, a moved LOD, a dropped material, a removed UV layer, a wrong name)
- `screen_heights` halves each step

Optimization and budgets (`tests/test_budget.py`):
- `triangulate` with no arguments gives the same fingerprint as before; `BEAUTY` and `FIXED` give their own, reproducibly
- `triangle_quality_issues` finds a sliver and a quad
- `draw_calls` counts materials used per object; `batch` of twelve two-material copies cuts 24 to 2 and keeps the triangle count
- `texture_memory` of a known PNG matches the formula; a normal map is estimated as BC5
- `budget_report` passes under budgets and reports each budget exceeded
- `manifest_issues` accepts `lods` and `budget` entries and reports malformed ones

End to end (`tests/test_hammer_lods.py`): the pipeline passes, the manifest is valid with three LODs, the FBX holds `_LOD0` to `_LOD2`, and the hammer's own fingerprint is unchanged.

CI runtime is about a minute and a half per job today; decimation costs milliseconds and the renders run small in CI, so the job stays under two minutes.

## 6. Acceptance criteria

1. The 229 existing tests pass; the hammer, panel, bracket and lamp fingerprints and `FBX_SETTINGS` are unchanged.
2. `lod_chain` builds named, triangulated LODs that keep materials and UVs, reproducibly, and refuses bad ratios.
3. `lod_issues` reports every rule in section 3 and is tested against a chain broken for each.
4. Triangulation methods are a parameter with today's defaults; triangle quality is checked.
5. `batch` and `draw_calls` show the draw-call reduction in a test.
6. `texture_memory` and `budget_report` state triangle, draw-call and texture cost against budgets.
7. The manifest records LODs and the budget when given; existing manifests stay valid.
8. The hammer LOD example passes headless, and its comparison renders are committed and looked at by the implementer; the owner's visual check is deferred to #11.
9. Both required CI workflows are green; the toolkit job stays under three minutes.
10. The README documents LODs, triangulation, batching, budgets and why atlases are left out.
11. The last step sets `__version__` to `0.5.0` and updates `.ai/STATE.md`.

## 7. Risks

| Risk | Effect | Mitigation |
|---|---|---|
| Collapse decimation folds thin parts | A LOD looks broken at a distance while closed | `lod_issues` bounds shape and normal deviation; the comparison renders are looked at |
| The normal check is noisy where parts overlap | False reports on assets built from overlapping parts | A percentile, not a maximum (section 1); the threshold is a parameter |
| Texture memory is an estimate | Real cost depends on the engine's compression and platform | Labelled as an estimate with its formula; real numbers come with Phase 6 |
| Unity LOD naming differs from other engines | Unreal and Godot ignore `_LOD<n>` | Phase 6 adds their presets; the README says it |
| Changing `triangulate` breaks fingerprints | Existing assets change silently | Defaults stay what they were; a test pins the hammer fingerprint |

## 8. Settled defaults

| Decision | Default | Why |
|---|---|---|
| LOD ratios | 0.5, 0.25 | Common three-level chain; callers pass others |
| Decimation | collapse only, triangulated | Planar dissolve added deviation for little gain (section 1) |
| Normal check | 95th percentile, 20° | Hammer LOD2 measured 14.9°; overlap noise sits above the 99th |
| Screen heights | 0.6, halving | Unity's LOD Group defaults are close to this; callers pass others |
| Texture estimate | RGBA8 with mips, and BC7/BC5/BC4 with mips | Unity's default formats on desktop |
| Atlases | left out | Section 2 |

## 9. How the work splits

Each step is a branch, a draft PR, CI, a Codex review at effort `medium`, and a merge on ACCEPTED.

1. Step 1, LODs: `lod.py`, `lod_issues`, the manifest `lods` entry, tests, README section. Medium.
2. Step 2, triangulation, batching and budgets: `triangulate` parameters, `batch`, `triangle_quality_issues`, `draw_calls`, `texture_memory`, `budget_report`, the manifest `budget` entry, tests, README section. Medium.
3. Step 3, the hammer LOD example, renders, README, `0.5.0`, `.ai/STATE.md`. Small.

## 10. What this plan does not promise

- That an engine shows the LODs as intended or switches them at the right distance: Phase 6.
- Exact GPU memory: the texture figures are estimates.
- That a LOD looks good: the checks bound deviation, not appearance. The owner's visual check of the comparison renders is deferred to #11.
