# Plan: toolkit/blender v0.2, texture baking and the PBR asset pipeline

Status: **approved by the owner on 2026-11-13**, on PR #7, with all six defaults in section 8 and two conditions that are folded into the design. Implementation runs as the three reviewed PRs in section 9. Owner-directed, no Issue.

Scope of the plan: the shared toolkit only. No game repository is read-write in this work, no Rune-specific or RTS-specific art, and no engine project files. The proof asset is a neutral test panel.

## 1. Why, and what v0.1.0 leaves open

v0.1.0 builds meshes, gives them procedural materials, exports FBX and validates the result. Its documented gap is that **the procedural detail never reaches the engine**: the FBX carries only each material's flat Principled values, so a hammer's hammered steel arrives in Unity as one grey. v0.2 closes that gap by baking the procedural shading into textures, and by making the texture side as checkable as the mesh side already is.

### What the games do today (read-only survey, 2026-11-13)

| Finding | Where | Consequence for v0.2 |
|---|---|---|
| URP materials are built in code from `materials.json`; the only texture slots used are `_BaseMap`, `_BumpMap` and `_EmissionMap`, plus scalar `_Metallic` and `_Smoothness` | woo-runeforge `Assets/Editor/ModelImport3D.cs:78-108` | A metallic, roughness or AO **map** has no consumer in Runeforge today. v0.2 may produce them, but must not pretend they are consumed |
| A blade is already baked in Blender: `DIFFUSE` with `pass_filter {"COLOR"}`, `NORMAL` in tangent space, and `EMIT` from a glow material; Cycles CPU, 8 samples, `cage_extrusion=0.003`, `max_ray_distance=0.03`, `margin=8`, `image.save()` after `bpy.data.images.new(is_data=not colour)` | woo-runeforge `Tools/build_runeforged.py:220-240` | This is the convention to generalize, not to reinvent. The toolkit's defaults should match it |
| Importer settings are applied in code: `textureType = NormalMap` for normals, `sRGBTexture = false` for normal and glow masks; everything else stays at Unity defaults (max size 2048) | woo-runeforge `ModelImport3D.cs:124-137` | The manifest must state, per texture, the importer settings the consumer has to apply |
| Textures in `Assets/Models/Textures/` import with Sprite type and mipmaps off, a side effect of project defaults rather than a decision | the committed `.meta` files | A real trap for baked maps. v0.2 records what is required; fixing it is a game-repository task |
| The RTS uses a 512 px palette image with 64 px cells and every part's UVs collapsed to one cell centre, sampled `Closest` | woo-rts `Assets/Art/Blender/blender_buildings.py:27-61` | A legitimate second style. v0.2 must not assume one unwrap-and-bake path for everything; the palette path stays untouched |
| No texel density, atlas, channel packing or compression convention is written down anywhere | searched both repos' docs | v0.2 proposes one and puts the numbers in the manifest, as a recommendation, not a rule imposed on the games |
| Generated art is recorded in prose tables (`Docs/ATTRIBUTION.md`, `THIRD_PARTY_ASSETS.md`), and the blade maps are not yet listed | woo-runeforge, woo-rts | The manifest should carry provenance in a form those tables can be filled from |

### Feasibility already measured (headless probes, Blender 5.2.3, this machine)

- Every map type bakes in background mode: `DIFFUSE` 0.4 s, `ROUGHNESS` 0.8 s, `AO` 0.9 s, `NORMAL` high-to-low with a cage 0.6 s, `EMIT` 0.1 s, all at 512 px and 16 samples.
- There is **no metallic bake type** (`BAKE_TYPES`: COMBINED, AO, SHADOW, POSITION, NORMAL, UV, ROUGHNESS, EMIT, ENVIRONMENT, DIFFUSE, GLOSSY, TRANSMISSION). Metallic, and any other Principled input, must be routed into an Emission shader and baked as `EMIT`.
- A bake needs an Image Texture node that is both **active and selected** in every material of the target. Setting that flag with an `is` identity test silently fails, because `bpy` re-wraps structs; `==` or direct assignment is required. The operator then returns `CANCELLED` with only an `Info:` line, which is easy to miss in a log.
- `uv.pack_islands` and `uv.average_islands_scale` run headless under a `temp_override` in edit mode, as `uv_unwrap` already does.
- `image.save()` ignores `scene.render.image_settings.color_depth`: a file written with `color_depth = "16"` came back 8-bit. 16-bit output needs another route and is not assumed here.

## 2. Scope

**In scope**

1. Baking procedural materials to base colour, normal, roughness, metallic, AO and emission maps.
2. UV generation and UV validation: islands, padding, overlap, texel density.
3. High-poly to low-poly normal baking with a cage.
4. An export manifest tying mesh, textures, material assignments, checks and provenance together.
5. Comparable renders of the procedural material and of the baked result.
6. Texture validation, and a check of what URP Lit would make of the maps, done inside Blender.
7. Determinism and headless execution, as in v0.1.0.
8. Backwards compatibility: every v0.1.0 entry point keeps its signature and the 38 existing tests pass unchanged.

**Out of scope, stated so the boundary is not argued later**

- Any change inside a game repository, including the URP import code that would be needed to consume a metallic or AO map.
- Running Unity, or adding any Unity, Godot or Unreal dependency to the shared Python core.
- Engraving, rigging, LODs, animation, atlasing several assets into one sheet, texture compression, and the RTS palette workflow.
- Adopting the toolkit in Runeforge or the RTS; that is separately authorized after v0.2.

## 3. Proposed modules

New files, kept small; nothing is added to a module that does not already own that subject.

### `bake.py` (new, the bulk of the work)

```python
MAPS = ("base_color", "normal", "roughness", "metallic", "ao", "emission")

def bake_maps(low, maps=("base_color", "normal"), high=None, size=1024, samples=16,
              out_dir=None, name=None, cage_extrusion=0.003, max_ray_distance=0.03,
              margin=8) -> dict          # {map name: Path}
def pack_metallic_smoothness(metallic, roughness, path)   # URP _MetallicGlossMap: metallic in R, smoothness in A
def pack_orm(ao, roughness, metallic, path)               # the glTF/Unreal convention, optional
```

- One target image per map, `Non-Color` for every map except base colour and emission.
- **Base colour, metallic and any other Principled input are baked by routing that input into an Emission shader and baking `EMIT`**, not through the `DIFFUSE` pass. Metallic has no bake type at all, and the `DIFFUSE` pass is black for a metal, which has no diffuse albedo: the feasibility run in section 4 measured a mean of 0.04 from the `DIFFUSE` pass against 0.358 through the emission route on the same asset, and the error showed plainly in the comparison render. Where the input is driven by procedural nodes, what drives it is connected to the emission, so the detail is carried. `DIFFUSE` with `pass_filter={"COLOR"}` stays available for a purely dielectric asset.
- The rewiring happens on **copies of the materials assigned to a temporary copy of the object**, in a try/finally, so the source material cannot be left broken when a bake raises.
- The bake target is **isolated**: everything except it and the high poly is hidden for the bake. Geometry sitting in the same place as the target, such as the parts an `export_copy` was joined from, otherwise occludes it; the same run measured an AO map at mean 0.016 (nearly black) that became 0.448 once the sources were hidden.
- `high` switches on `use_selected_to_active` with a cage, defaults taken from `build_runeforged.py`.
- Saved as 8-bit PNG, the format the games already use. 16-bit normal output is a known gap (section 7).
- Fixed Cycles CPU settings, seed 0, denoising off, so a rerun gives the same image.

### `uv.py` (new; `geometry.uv_unwrap` stays as a thin wrapper, so v0.1.0 callers do not break)

```python
def unwrap(obj, angle=66.0, margin_px=8, size=1024, uniform_density=True)
def pack(obj, margin_px=8, size=1024, rotate=True)
def texel_density(obj, size) -> dict     # min, max, mean texels per metre
def set_texel_density(obj, texels_per_metre, size) -> dict   # achieved, target, fits, needed_size
```

Padding is given in pixels at a stated texture size, because that is what bleeding depends on, and converted to Blender's fraction internally. `uniform_density` runs `average_islands_scale` before packing, so one asset does not have a crisp handle and a blurry head.

**Texel density is advisory and per asset** (owner's condition, approved 2026-11-13). The shared default of 1024 texels per metre is a starting point, not a rule: a long sword, an RTS building and a small prop have different needs and each asset states its own target, which the manifest records. `set_texel_density` never quietly shrinks an asset's UVs to make a target fit. When the islands cannot hold the requested density inside 0..1 at the given size, it leaves the UVs at the density that does fit, returns `fits: False` with the achieved value and the texture size that would have been needed, and `validate.density_issues` reports the mismatch as an issue. A build that wants the target met can then raise the size or lower the target deliberately; it cannot be silently degraded.

### `manifest.py` (new)

Two files, with one authority between them:

- **Per asset, authoritative:** `<asset>.json` beside the FBX, holding everything about that asset. A build writes its own file whole; it never reads or merges another asset's.
- **Per folder, derived:** `manifest.json`, an index of every asset in that folder. A build updates only its own entry and keeps the entries of assets this run did not rebuild, the way `build_weapons.py` already does. It can be rebuilt from the per-asset files at any time, so a lost or stale index is never a problem.

The index entry is the small part a game's import code reads: `{asset_id: {"mesh": <fbx name>, "triangles": n, "kind": <caller's label>, "manifest": "<asset>.json"}}`. Everything else lives in the per-asset file:

```python
def write(path, data) -> Path             # the per-asset file, written whole
def index(folder, entries) -> Path        # merge these entries into manifest.json, keep the rest
def read(path) -> dict
```

Per-asset schema:

```json
{
  "schema": 1,
  "asset_id": "toolkit_test_panel",
  "mesh": {"file": "test_panel.fbx", "triangles": 0, "dimensions": [0, 0, 0], "fingerprint": "..."},
  "materials": [{"name": "Steel", "slots": [0], "values": {"base_color": "#7f858c", "metallic": 1.0, "roughness": 0.35},
                 "maps": {"base_color": "test_panel_basecolor.png", "normal": "test_panel_normal.png"}}],
  "textures": [{"file": "test_panel_basecolor.png", "map": "base_color", "size": [1024, 1024], "color_space": "sRGB",
                "bit_depth": 8, "sha256": "...", "unity": {"textureType": "Default", "sRGBTexture": true}}],
  "renders": {"procedural": ["..._front.png"], "baked": ["..._front_baked.png"]},
  "provenance": {"generator": "...", "toolkit": "0.2.0", "toolkit_commit": "...", "blender": "5.2.3 LTS", "...": "..."},
  "checks": {"passed": true, "mesh": [], "textures": [], "uvs": []}
}
```

The `unity` block states the importer settings the consumer must apply; it is data for a game repository to act on, not a change to one. Maps with no consumer in a given game are still listed, so the gap is visible.

### `validate.py` (added to, nothing existing changed)

```python
def texture_issues(path, map_kind, size=None, color_space=None)   # existence, size, power of two, bit depth,
                                                                  # colour space, value range, flat/empty image
def normal_map_issues(path, convention="opengl", reference=None)  # unit-length vectors, +Z dominant, and, against a
                                                                  # reference fixture, the green channel's direction
def uv_island_issues(obj, size, margin_px=8, max_islands=None)    # overlap, padding in pixels, islands outside 0..1
def density_issues(obj, size, target, tolerance=0.25)             # texel density spread and target
def manifest_issues(path)                                         # schema, files exist, hashes match, maps declared;
                                                                  # on an index, that every entry's asset file exists
                                                                  # and agrees with it
def urp_issues(manifest)                                          # what URP Lit would do with this set of maps
```

**Normal-map orientation is checked against a reference fixture** (owner's condition, approved 2026-11-13). An arbitrary normal map cannot tell you whether its green channel is inverted: both conventions produce plausible-looking images, and the mean of a tangent-space map is near (0.5, 0.5, 1) either way. So `normal_map_issues` splits into two kinds of check:

- **Without a reference**, it only states what can be known from the image alone: the vectors are unit length, +Z dominant, the map is not flat where it should carry detail, and it is stored as linear data rather than sRGB. It does not claim to know the convention.
- **With a reference**, it does. The fixture is a known shape baked by the toolkit itself and committed under `tests/fixtures/`: a small dome whose upper half must be lighter in green for OpenGL (+Y up) and darker for DirectX. The check compares the signed green gradient across that shape, so an inverted channel is a definite failure rather than a guess. The fixture is generated by a committed script and regenerated when the convention or the bake settings change, with the reason in the commit message.

An asset's own maps are then checked against the convention the fixture establishes.

`urp_issues` is a static check against URP Lit's rules, run in Blender with no Unity involved: base colour must be sRGB and the data maps linear, a normal map must be tangent space with +Y up, smoothness lives in the alpha of the metallic map, an emission map must be black where nothing glows, and a map listed in the manifest that URP Lit has no slot for is reported as unconsumed.

### `render.py` (added to)

```python
def comparison_views(objects, out_dir, name, views=..., baked_material=None)
```

Renders the same views twice from the same camera and rig, once with the procedural material and once with a Principled material fed by the baked maps, writing `<name>_<view>.png` and `<name>_<view>_baked.png`, plus a difference image and a mean/maximum difference figure. The figure is reported, never used as a pass or fail: the eye decides, as in v0.1.0.

## 4. Proof asset

`examples/panel.py`, a neutral riveted panel, original and procedural, replacing nothing:

- A low-poly plate, a high-poly version with bevelled rivets and a chamfered rim, so the normal bake has real detail to carry.
- Two materials, steel and leather, so multi-material baking and slot assignment are exercised.
- Unwrapped with a stated texel density, packed with 8 px of padding at 1024 px.
- Outputs: `.blend`, FBX, six maps, the packed URP metallic-gloss map, comparison renders, the manifest, and a validation report. Everything lands in the ignored `toolkit/blender/out/`; four small renders are committed as evidence, as the hammer's are.
### The proof asset has already been through a feasibility run

Building `examples/panel.py` and the modules it calls is implementation, which this task does not authorize. Proving that the panel is the right proof asset is planning, so the panel was built once as a throwaway script against the **v0.1.0 API and raw `bpy` only**, with no new toolkit module, run headless and offline (`--background --factory-startup --offline-mode`) on Blender 5.2.3. The script lives in the session scratch folder and is not committed; what it produced is in `docs/v0.2-feasibility/`.

| What the run exercised | Measured |
|---|---|
| Low poly, two materials, from v0.1.0 `export_copy` | 216 triangles, 112 vertices, 0.30 x 0.20 x 0.016 m, and `mesh`, `uvs` and `materials` checks all clean |
| High poly with six domed rivets and a rounder strap | 1,320 triangles |
| Unwrap, even island scale, pack with 8 px padding at 512 px | texel density 730 to 815 per metre, mean 773, spread 11 per cent |
| Bake times at 512 px, 16 samples | base colour 0.13 s, roughness 0.46 s, AO 0.59 s, metallic 0.13 s, normal with cage 0.44 s; whole run 12 s |
| Procedural detail reaching the maps | roughness varies across the map (standard deviation 0.22), rather than the single flat value an FBX carries |
| High-poly detail reaching the low poly | 19 per cent of the normal map is not flat; the six rivets are visible in the baked render on a mesh that has none |
| Base colour route | `DIFFUSE` pass mean 0.04 against emission route 0.358; the render difference against the procedural original fell from 0.0313 to 0.0012 mean when the emission route was used |
| Determinism | a second bake of the same map was identical, maximum channel difference 0.0 |
| URP channel packing | metallic in R (mean 0.411) and smoothness in A (mean 0.772) written to one RGBA PNG |
| Source materials after the emission rewiring | intact, every Principled output reconnected to its material output |
| Comparison renders | same camera and rig, mean difference 0.0012, maximum 0.733 at the rivet edges, which is where the baked normals add shading the procedural low poly cannot have |

Committed as evidence: [`compare_procedural.png`](docs/v0.2-feasibility/compare_procedural.png), the low poly with its procedural materials; [`compare_baked.png`](docs/v0.2-feasibility/compare_baked.png), the same mesh and view with a material driven only by the baked maps; and [`test_panel_normal.png`](docs/v0.2-feasibility/test_panel_normal.png), the normal map carrying the rivets. The pair is the clearest statement of what v0.2 is for, and of what the comparison renders in section 3 will look like. Neither image is a quality claim: this is a grey test panel.

Two findings from the run are already folded back into the design above: the emission route for base colour, and isolating the bake target. That is what a feasibility run is for.

### The asset itself

- The hammer stays exactly as it is, as the v0.1.0 regression. Its baseline is the geometry fingerprint

  ```text
  f415c0b3ce590e9b3ed13db7c58ac310fd8a2406e0b2f9da6dd8e5d085451632
  ```

  which `validate.fingerprint` returns for `test_hammer` on Blender 5.2.3 LTS, as `toolkit/blender/README.md` records and as `bash scripts/blender.sh toolkit/blender/examples/hammer.py` prints in `test_hammer.json`. The regression test holds that value as a constant, so any change to geometry, modifiers or triangulation that moves a vertex fails the test rather than quietly passing. A deliberate change to the hammer means updating the constant, the README and the plan in the same PR, with the reason in the commit message. Blender's own float behaviour could in principle move the value on a future version; that is why `TESTED_BLENDER` exists, and a version bump that changes it is reported, not silently absorbed.

## 5. Tests

Added to the existing suite, which must keep passing unchanged. Names are indicative.

**Baking**
- `test_flat_material_bakes_to_its_own_values`: a known base colour, metallic and roughness bake to those values within 1/255, after the colour space conversion.
- `test_metallic_bake_uses_the_emission_route`: metal bakes to 1.0, dielectric to 0.0, and the source material's links are intact afterwards.
- `test_metal_base_colour_is_not_black`: the failure the feasibility run found, where the `DIFFUSE` pass empties a metal's albedo.
- `test_bake_isolates_its_target`: AO on an open surface stays bright with the joined-from parts still in the scene.
- `test_procedural_detail_reaches_the_map`: a noise-driven roughness bakes to an image with real variance, which is the point of v0.2.
- `test_high_poly_detail_lands_in_the_normal_map`: a bump present only on the high poly appears in the low poly's normal map; without the cage it does not.
- `test_normal_map_is_flat_where_the_surface_is_flat`: a plane bakes to (0.5, 0.5, 1).
- `test_bake_is_reproducible`: two bakes of the same asset agree within 1/255 per channel.
- `test_bake_failure_is_reported`: a missing UV map, or a material without an image target, raises instead of silently writing an empty image (the `CANCELLED` trap from section 1).
- `test_packing_puts_smoothness_in_alpha`: `pack_metallic_smoothness` writes metallic to R and 1 - roughness to A.

**UVs**
- `test_pack_keeps_the_requested_padding`: measured in pixels at the stated size.
- `test_islands_do_not_overlap`, `test_islands_stay_inside_the_unit_square`.
- `test_texel_density_is_uniform_after_averaging`, `test_set_texel_density_hits_the_target`.
- `test_unattainable_density_is_reported_not_silently_degraded`: a target no texture size can hold returns `fits: False` with the size it would need, leaves the UVs valid, and `density_issues` reports it.
- `test_density_target_is_per_asset`: two assets with different targets both validate against their own.

**Validation**
- `test_texture_issues_catch_wrong_colour_space_and_size`, including a non-power-of-two image and a map saved as sRGB that should be linear.
- `test_normal_map_issues_catch_an_inverted_green_channel`: the committed dome fixture, and the same fixture with its green channel flipped, which must fail. Without a reference the check makes no claim about the convention, which a second test asserts.
- `test_normal_fixture_is_reproducible`: the committed fixture matches a fresh bake of the same dome, so it cannot drift unnoticed.
- `test_urp_issues_report_an_unconsumed_map` and `test_urp_issues_accept_the_supported_set`.
- `test_manifest_issues_catch_a_missing_file_and_a_stale_hash`.

**End to end and compatibility**
- `test_panel_pipeline_writes_everything_and_passes`, the v0.2 equivalent of the hammer test.
- `test_hammer_is_unchanged`: the v0.1.0 asset still builds, passes every check, and its fingerprint equals the constant `f415c0b3ce590e9b3ed13db7c58ac310fd8a2406e0b2f9da6dd8e5d085451632` from section 4.
- `test_v01_entry_points_keep_their_signatures`: `geometry.uv_unwrap`, `export_copy`, `export.fbx`, `validate.asset_report` called exactly as v0.1.0 callers call them.

CI: the existing `blender-toolkit` workflow runs them at 256 px to keep the job short; the proof asset runs at 1024 px locally. The job's runtime is a release criterion, not an afterthought: it must stay under about three minutes.

## 6. Acceptance criteria

1. `bash scripts/blender.sh toolkit/blender/tests/run.py` passes, with the 38 v0.1.0 tests among them and the hammer's fingerprint still `f415c0b3ce590e9b3ed13db7c58ac310fd8a2406e0b2f9da6dd8e5d085451632`.
2. `bash scripts/blender.sh toolkit/blender/examples/panel.py` runs offline, with `--factory-startup --offline-mode`, and writes mesh, maps, manifest, renders and a passing validation report.
3. Two runs produce the same geometry fingerprint, maps equal within 1/255 per channel, and byte-identical PNG renders on this machine.
4. The baked base colour and roughness of a procedural material show real variation, measured, not asserted in prose.
5. A normal map baked from a high-poly carries detail the low-poly mesh does not have, shown by a committed comparison render.
6. The manifest validates against its own schema check, every file it lists exists with a matching hash, and it names the Unity importer settings for each texture.
7. `urp_issues` is clean for the supported set, and names metallic, roughness and AO maps as unconsumed by Runeforge today.
8. Comparison renders of the procedural and baked materials are committed, with the measured difference stated and no claim that either is production quality.
9. The README documents the new modules, the defaults, the limits, and how a game repository would consume the maps, without any change to a game repository.
10. CI green, and the Codex review ACCEPTED, as for v0.1.0.

## 7. Risks

| Risk | Why it matters | Mitigation |
|---|---|---|
| A bake that silently does nothing | `bpy.ops.object.bake` returns `CANCELLED` with only an `Info:` line when no image texture node is active and selected, and leaves a black image. Measured, and it cost a debugging round in the probe | The bake helper checks the operator result and raises; a test covers it |
| A bake that is quietly wrong rather than empty | Two of these were measured in the feasibility run: the `DIFFUSE` pass gives a metal a black base colour, and geometry coincident with the target drives AO to nearly black. Both produce a plausible-looking file | The design now bakes base colour through the emission route and isolates the target; tests assert a metal's base colour is not black and that AO on an open surface is bright |
| Rewiring materials for the metallic bake corrupts the source | The emission route has to change links | Bake from a temporary copy of the object and its materials, in a try/finally; a test asserts the source is intact |
| Bake time in CI | 0.4 to 0.9 s per map at 512 px here; 2048 px is roughly sixteen times that per map, on a shared runner with no GPU | CI bakes at 256 px; sizes are arguments; the workflow's runtime is an acceptance criterion |
| Bake determinism across machines | AO and diffuse bakes are sampled; thread count and tiling may perturb the last bit | Compare within 1/255 rather than byte for byte; pin samples, seed and CPU; state the limit in the README, as v0.1.0 does for renders |
| 8-bit normal maps band on smooth curves | `image.save()` ignored `color_depth = "16"` in the probe | Ship 8-bit, which is what the games use today, and record the gap; investigate `save_render` during implementation and report what it does |
| Maps that no game can consume | Runeforge's URP import has no metallic, roughness or AO slot | Produce them only when asked, mark them unconsumed in the manifest and in `urp_issues`, and leave the engine change to a separately authorized task |
| Unity importer defaults silently ruin a baked map | Baked maps dropped into `Assets/Models/Textures/` today would import as Sprites with mipmaps off | The manifest states the required settings; the README says plainly that applying them is the game repository's job |
| Procedural materials are driven by object coordinates | Baking is then sensitive to scale and to the unwrap, and seams can show | The proof asset covers a multi-material, multi-island case; seam bleed is handled by padding, which is validated |
| Scope creep into atlasing and compression | Both are tempting next to baking | Explicitly out of scope above |

## 8. Settled defaults

Approved by the owner on 2026-11-13, on PR #7. These are the defaults the implementation uses; a build may override any of them per asset.

| Decision | Approved |
|---|---|
| Texture size | 1024 px, 2048 px for close-up assets, overridable per asset |
| Texel density | 1024 texels per metre, configurable per asset and **advisory**, recorded in the manifest |
| Channel packing | Unity `_MetallicGlossMap` (metallic in R, smoothness in A); ORM optional |
| Maps baked by default | base colour and normal |
| Ambient occlusion | opt-in only |
| Manifests | per-asset JSON, plus the derived folder `manifest.json` index |

Two conditions came with the approval, and both are folded into the design above rather than kept as notes:

1. **Texel density stays advisory and configurable**, and an unattainable target is reported, never met by silently degrading the asset. See `set_texel_density` and `density_issues` in section 3.
2. **Normal-map orientation is judged against a known reference fixture**, not inferred from an arbitrary map. See `normal_map_issues` in section 3.

The standing scope limits are unchanged and repeated here because they outlast this document: no game-repository changes, no gameplay work, and no claim of Unity compatibility until a real engine import is tested.

## 9. How the work is split

Each step is a branch, a draft PR, CI, a Codex review at effort `medium`, and a merge on ACCEPTED, as v0.1.0 was.

1. **UVs and UV validation** (`uv.py`, `validate` additions, tests). Self-contained, and the thing baking depends on.
2. **Baking** (`bake.py`, channel packing, texture and normal-map validation, tests). The largest step.
3. **Manifest, comparison renders and the proof asset** (`manifest.py`, `render.comparison_views`, `examples/panel.py`, README, `urp_issues`, committed evidence renders).

Splitting it this way keeps each review small enough to be useful, and leaves the toolkit usable after every merge. Version becomes `0.2.0` in the last step, with the tested Blender version unchanged at 5.2.3 LTS.

An estimate, for planning only: step 1 small, step 2 large, step 3 medium.

## 10. What this plan deliberately does not promise

- That a baked asset looks good. Every check here is technical; visual approval stays the owner's, separate from CI, exactly as in v0.1.0.
- That Unity behaves as `urp_issues` predicts. That check reads URP Lit's documented rules inside Blender; only an adoption task in a game repository can confirm it in the editor, and that task is not authorized here.
- That baking replaces hand-authored textures for hero assets.
