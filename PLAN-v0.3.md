# Plan: toolkit/blender v0.3, advanced geometry and engraving

Phase 3 of the roadmap in [issue #11](https://github.com/luisfpires18/ai-workflow/issues/11). Status: **approved by the owner on 2026-11-13**, on PR #12, with the six defaults in section 8 and three corrections that are folded into the design. Implementation runs as the three reviewed PRs in section 9.

Scope: the shared toolkit only. No game repository is touched, no game-specific design or lore enters the toolkit, and adoption stays Phase 7. The proof asset is a neutral carved bracket.

## 1. What Phase 3 is for

v0.2 can build a shape, bake its materials and check the result. It cannot take material away. Everything the toolkit makes today is additive: lofts, lathes, boxes and bevels. A hole, a slot, a recessed border or an engraved groove needs geometry subtracted, and a crisp engraving usually belongs on a high poly that is baked down rather than in the shipped mesh. Phase 3 adds that, and the geometry checks that make carved output trustworthy, because a boolean is the single easiest way to produce a mesh that looks right and is quietly broken.

### Feasibility, measured before writing this

Two headless probes on Blender 5.2.3, against the merged v0.2.0 toolkit. Scripts are in the session scratch folder, not committed.

| Question | Measured |
|---|---|
| Which boolean solvers exist | `FLOAT`, `EXACT`, `MANIFOLD` |
| Cutting three bores and a slot from a plate | `FLOAT` 0.02 s, `MANIFOLD` 0.03 s, `EXACT` 0.36 s; all three left a closed mesh with no issues `mesh_issues` can see |
| Determinism | `EXACT` gave the same geometry fingerprint twice |
| What a boolean does to topology | 11 to 13 n-gons on a 89-polygon result, so carved meshes need triangulating and checking |
| A bevel on boolean-made edges | works: 342 triangles became 1,130, still closed and clean |
| **A non-manifold target** | **`MANIFOLD` silently destroyed it**: a plate with one face deleted came back as 5 polygons instead of 31, with no error. `FLOAT` and `EXACT` both returned 31 |
| Existing UVs through a boolean | the UV map survives but the new faces land on the island edge, so padding is gone: `islands reach within 0.0 px of the edge`. Unwrapping after the boolean is clean |
| Engraving by inset and push | 0.001 s, closed and clean, no second object needed |
| Array plus mirror, merge options on | **8 non-manifold edges and 48 duplicate vertices**: welding touching copies leaves the shared faces inside the mesh |
| An engraved groove baked from a high poly | reaches the normal map: 4.1 per cent of written pixels tilted, `normal_map_issues` clean |
| Self-intersection | two boxes sharing the same space still report nothing, as v0.2's README admits |

Three of those are the reason this plan looks the way it does: the `MANIFOLD` trap, the UV ordering, and the fact that welding modular copies is not the way to join them.

## 2. Scope

**In scope**

1. Boolean carving: difference, union and intersection, with the solver chosen safely and the preconditions checked.
2. Recessed engraving: grooves and sunken panels, both as geometry and as high-poly detail meant for baking.
3. High-poly detail that is built to be baked, tying into v0.2's `bake_maps` rather than duplicating it.
4. Reusable modular geometry: repeating and mirroring parts, joining them without leaving interior faces.
5. Geometry validation for carved meshes: shells, interior faces, self-intersection, n-gons, and feature size against the texture resolution that has to carry it.
6. A neutral proof asset, deterministic fixtures and reference renders.

**Out of scope, named so it is not argued later**

- Any game repository, any faction or lore design, any Runeforge rune or RTS palette convention. The toolkit stays game-agnostic.
- Text engraving from system fonts: a font is a third-party asset with its own licence, and the toolkit does not ship or depend on one. Engraving takes geometry and 2D paths the caller supplies. (Open decision 3.)
- Rigging, LODs, engine integration and adoption: Phases 4, 5, 6 and 7.
- Sculpting, remeshing for detail, and texture-space displacement.

## 3. Proposed modules

### `carve.py` (new)

Booleans and engraving are one subject, taking material away, and they do not belong in `geometry.py`, which is about putting it there.

```python
SOLVERS = ("MANIFOLD", "EXACT", "FLOAT")

def difference(target, cutters, solver="auto", keep_cutters=False, check=True)
def union(target, others, solver="auto", keep_others=False, check=True)
def intersect(target, other, solver="auto", check=True)
def engrave(obj, faces, width, depth, border=0.0)        # inset and push: a groove in the surface
def engrave_profile(obj, path, width, depth, plane="XY")  # a groove following 2D points the caller gives
def emboss(obj, faces, width, height, border=0.0)         # the same, raised instead of sunken

def finish_edges(obj, width, segments=2, angle=30.0, limit=None) -> dict  # bevel the edges a cut left
```

- **`solver="auto"` is the point of this module, and it checks every operand, not just the target** (owner's correction, approved 2026-11-13). `MANIFOLD` is used only when the target **and every cutter** are closed and manifold; one bad cutter sends the whole operation to `EXACT`, since a boolean is only as sound as the worst shape in it. `MANIFOLD` measured 0.03 s against `EXACT`'s 0.36 s on a clean cut, so the fast path is worth having, but never at the price of a silently destroyed mesh. An explicit solver is honoured, and `MANIFOLD` asked for by name on an operand that is not closed raises instead of quietly mangling the result.
- **The result is checked, not assumed** (same correction). With `check=True`, which is the default, the output is run through `mesh_issues`, `interior_face_issues` and `shells` before the function returns, and a broken result raises with the issues named. A valid input pair can still produce a bad result, and a boolean that looks plausible is exactly the failure this module exists to prevent. `check=False` is for a build that means to carve in several passes and validate once at the end, and it says so at the call site.
- **The geometry has to have actually changed, in the way the operation means.** A cutter that misses the target, or a solver that quietly declines, hands back the original mesh: every other check passes, because that mesh was never broken, and the hole is simply not there. So `check=True` measures the closed volume on each side, and what counts as right depends on how the operands sit relative to each other, which a bounding-box test establishes before the operation. Treating "the volume went down" as the rule for every case would reject correct results:

  | Operation | Operands | A correct result | Reported as wrong |
  |---|---|---|---|
  | `difference` | overlapping | volume falls | unchanged: the cutter did nothing |
  | `difference` | cutter contains the target | nothing is left, and the function says the cut removed the whole target rather than returning an empty mesh quietly | anything remaining |
  | `difference` | disjoint | **nothing to do**: the function says so and leaves the target alone, rather than pretending to cut | — |
  | `union` | separate solids | volume rises | unchanged |
  | `union` | operand inside the target | volume unchanged, polygon count changes, because the faces between the two solids are gone | nothing changed at all |
  | `intersect` | partly overlapping | volume falls and something is left | unchanged, or nothing left |
  | **`intersect`** | **operand contains the target** | **volume unchanged: the whole target is the intersection** | a volume that moved |
  | `intersect` | disjoint | nothing is left, and the function says the operands do not meet | anything remaining |

  The containment and disjoint rows are the point: an intersection where the operand swallows the target is correct precisely because nothing changed, and a difference between solids that never touch is a caller mistake worth naming rather than a silent no-op. A failure raises and names the operand it concerns. The cost is one `bmesh.calc_volume` on each side plus a bounds comparison.
- Cutters are consumed by default, since a cutter left in the scene is the commonest way to poison a later bake (v0.2 learned that the hard way with AO).
- Every operation applies the modifier and leaves one editable mesh, so a build stays a readable script rather than a pile of live modifiers.
- `engrave` uses the inset-and-push route the probe measured at a thousandth of a second, not a boolean: it needs no second object, keeps quads, and cannot fail the way a boolean can.
- `engrave_profile` takes points from the caller. No fonts, no bundled shapes, nothing with a licence attached.
- **`finish_edges` is the robust bevel issue #11 asks for**, and it belongs here rather than in `geometry.py` because the edges that need it are the ones a cut just made. `geometry.bevel` adds a live modifier and leaves the consequences to the caller; a bevel on carved geometry fails in ways a shape built from primitives does not. A width wider than the thinnest wall between two bores eats through it, a bevel across the n-gons a boolean leaves can fold back on itself, and either produces a mesh that renders plausibly and is self-intersecting. So `finish_edges` applies the bevel with overlap clamping on, limited to edges sharper than `angle`, and then validates: still closed, no interior faces, no new self-intersection, and the triangle count within `limit` if one is given. It reports what it did — the width actually used, how many edges were beveled, and whether clamping reduced the width — because a silently clamped bevel is a bevel the artist did not get. The probe measured a bevel on boolean edges working on clean input: 342 triangles became 1,130, closed and clean. This is the wrapper that keeps that true on input that is not clean.

### `geometry.py` (added to)

```python
def repeat(obj, count, offset)                   # copies spaced along offset, each its own shell
def mirror_seam(obj, axis="X", tolerance=1e-5)   # complete a half-shape across the plane: ONE closed shell
def mirror_copy(obj, axis="X")                   # a mirrored twin of a finished solid: TWO shells
def shells(obj) -> int                           # how many separate pieces the mesh is in
```

The probe showed why this needs care: an array and a mirror with their merge options on left 8 non-manifold edges and 48 duplicate vertices, because welding two touching copies leaves the faces they share sealed inside the mesh.

**Mirroring is two different jobs, so it is two functions** (owner's correction, approved 2026-11-13; the earlier draft said mirrored pieces stay separate and then showed a signature that welded them, which is the contradiction).

- `mirror_seam` is for a **genuine symmetry seam**: a half-shape, open along the mirror plane, whose two halves become one closed solid. It is only valid on such a shape, so it checks first that the mesh has boundary vertices lying on the plane within `tolerance` and raises if it does not — mirroring a shape that is already closed, or one that does not reach the plane, cannot produce a seam and would weld nothing or weld the wrong things. It welds only the vertices on the plane, and afterwards asserts the result is one closed shell with no interior faces.
- `mirror_copy` is for **a finished solid and its twin**: a left and a right bracket. Nothing is welded, the result is two shells, and `shells()` counts them. If the two overlap in space, which `mirror_copy` reports, joining them is `carve.union`, not a weld.
- `repeat` likewise makes separate shells, one per copy, which is what a row of rivets is. Copies that touch and must become one solid go through `carve.union`.

No function in this module welds two solids together. That is the measured lesson: welding is for a seam within one shape, and union is for two shapes.

### `validate.py` (added to)

```python
def shell_issues(obj, expected=None)            # how many pieces, against what the build expects
def interior_face_issues(obj)                   # faces sealed inside the mesh, the classic boolean leftover
def self_intersection_issues(obj, limit=None)   # triangles that pass through each other, or that it gave up
def ngon_issues(obj, max_sides=4)               # what a boolean leaves behind
def feature_size_issues(obj, size, density, minimum_texels=4)  # a groove too fine for its texture
```

`self_intersection_issues` is the gap v0.2's README admits. It is a triangle-pair test like `_overlapping`, in three dimensions, over a bounding-volume grid; the cost is the risk, so it takes a `limit` on the pairs it will test and the proof asset measures what that costs.

**A bounded check that runs out of budget reports that it did** (owner's correction, approved 2026-11-13). Stopping early is not a clean result and must never read as one: when the limit is reached the function returns an issue saying so — `checked 200000 of 480000 triangle pairs and stopped; this mesh is not proven free of self-intersection` — alongside anything it did find before stopping. So the three outcomes are distinct and a caller can tell them apart: an empty list means checked and clean, a finding means broken, and the incomplete message means unknown. `asset_report` treats the incomplete message as an issue like any other, so an asset cannot pass by being too big to check. Raising `limit` or simplifying the mesh is then the build's decision, taken in the open, which is the same rule Phase 2 settled for an unattainable texel density.

`feature_size_issues` is the one that catches an engraving nobody will ever see: a 0.4 mm groove on an asset unwrapped at 1024 texels per metre is less than half a texel wide, so the bake cannot carry it whatever the geometry says. It uses the texel density `uv.texel_density` already measures, and reports the measured width in texels together with the texture size, or the density, that would carry the feature at the minimum — the same shape of answer `density_issues` gives for an unattainable target, so a build can raise one or widen the other knowingly.

**Four texels is advisory, and it is not a promise that anything is legible** (owner's clarification, approved 2026-11-13). It says one thing only: the feature is wide enough, in the baked texture, to survive sampling and a mip level or two. It says nothing about whether a viewer will see it, which depends on camera distance, screen resolution, the mip the GPU actually picks, texture compression, and the material around it. An engraving that passes this check can still be invisible in game at three metres, and one that fails it is certainly invisible. Like every target in this toolkit it is per asset and configurable, and it is reported rather than enforced by degrading the asset. Whether an engraving reads at gameplay distance is a judgement for a person looking at a render at gameplay size, which is what `render.detail_views` is for.

### `render.py` (added to)

```python
def detail_views(objects, out_dir, name, region, views=("three_quarter",))
```

A close view framed on a named box, for looking at an engraving at the size it will actually be seen. v0.2's `reference_views` already takes a detail box; this names the region in the manifest so the same crop comes back every run.

## 4. Proof asset

`examples/bracket.py`, a neutral carved bracket. No lore, no faction, nothing recognisable: a mounting plate with bored holes, a slot, a recessed border groove and a repeating rib.

- A low poly: the plate, its bores and slot cut with `carve.difference`, the ribs repeated with `geometry.repeat`, unwrapped **after** carving, with a stated texel density.
- A high poly: the same plate with the border groove and a finer engraved line, built with `carve.engrave`, bevelled, and baked down to the low poly's normal map with v0.2's `bake_maps`.
- Outputs: `.blend`, FBX, the baked maps, the manifest, reference views, comparison renders and a detail view of the engraving.
- Everything in the ignored `toolkit/blender/out/bracket/`; three small renders committed as evidence, as the hammer's and the panel's are.
- The hammer and the panel stay exactly as they are. Their fingerprints, `f415c0b3ce590e9b3ed13db7c58ac310fd8a2406e0b2f9da6dd8e5d085451632` for the hammer, are the v0.1.0 and v0.2.0 regressions.

## 5. Tests

Added to the 100 that exist, which must keep passing unchanged.

**Carving**
- `test_difference_cuts_a_hole_and_leaves_a_closed_mesh`: the bore is there, the mesh is still closed, the cutter is gone.
- `test_auto_solver_picks_manifold_only_when_every_operand_is_closed`: asserted on the solver actually used, not on the result, with a closed cutter and then an open one on the same closed target.
- `test_manifold_solver_refuses_an_operand_that_is_not_closed`: the probe's finding, as a test, for a target with a face deleted and separately for a cutter with one. Asked for by name it raises; `auto` uses `EXACT` and keeps all 31 polygons.
- `test_a_broken_result_raises_even_from_valid_operands`: `check=True` catches a result with interior faces or an unexpected shell count, and `check=False` returns it for a build that validates later.
- `test_a_cut_that_removes_nothing_raises`: a cutter placed clear of the target raises and names the cutter, because the mesh it hands back is sound and simply uncut.
- `test_volume_moves_the_way_the_operation_says`: one case per row of the table in section 3, so each is held to its own rule rather than to "the volume went down".
- `test_an_intersection_that_contains_the_target_keeps_its_volume`: a cutter swallowing the target is correct with nothing changed, and must not raise; the same operands with a solver that declined, leaving a changed volume, must.
- `test_disjoint_operands_are_named_not_silently_accepted`: a `difference` between solids that never touch says so, and a disjoint `intersect` leaves nothing.
- `test_a_difference_that_removes_everything_says_so`: a cutter containing the target reports that the whole target is gone rather than handing back an empty mesh.

**Edge finishing**
- `test_finish_edges_bevels_the_cut_and_leaves_a_closed_mesh`: the triangle count rises, the mesh stays closed, and no self-intersection appears.
- `test_finish_edges_reports_a_clamped_width`: a width wider than the wall between two bores comes back as the width actually used, so a silently shrunken bevel cannot pass for the one asked for.
- `test_finish_edges_refuses_to_break_the_mesh`: a width that would eat through a thin wall is reported rather than returned.
- `test_finish_edges_respects_a_triangle_limit`.
- `test_carving_is_reproducible`: two identical carves give one fingerprint.
- `test_union_removes_the_faces_between_joined_parts`: no interior faces left, which welding does not manage.
- `test_cutters_are_consumed`: and `keep_cutters=True` keeps them.

**Engraving**
- `test_engrave_sinks_the_surface_by_the_depth_asked_for`: measured from the mesh, not assumed.
- `test_engrave_keeps_quads_and_a_closed_mesh`.
- `test_engrave_profile_follows_the_points_it_is_given`.
- `test_an_engraving_reaches_the_normal_map`: the high poly engraved, the low poly flat, the map carrying it, as the probe measured.
- `test_emboss_raises_instead_of_sinking`.

**Modular geometry**
- `test_repeat_makes_separate_shells`, `test_shells_counts_the_pieces`.
- `test_mirror_seam_makes_one_closed_shell`: a half-shape open on the plane becomes a single closed solid, with no interior faces and no duplicate vertices along the seam.
- `test_mirror_seam_refuses_a_shape_with_nothing_on_the_plane`: a closed solid away from the plane raises, rather than welding nothing and looking fine.
- `test_mirror_copy_leaves_two_shells`: and does not weld them.
- `test_touching_copies_are_joined_by_union_not_welding`: the probe's 8 non-manifold edges, as a test.

**Validation**
- `test_interior_faces_are_found`: a face sealed inside a box.
- `test_self_intersection_is_found`: two boxes sharing space, which v0.2 reports as clean.
- `test_self_intersection_passes_a_clean_asset`, including the hammer, so the check cannot be a blanket complaint.
- `test_an_exhausted_budget_is_reported_not_passed`: the same clean asset with a `limit` too small to finish returns the incomplete message, not an empty list, and `asset_report` fails on it.
- `test_ngons_after_a_boolean_are_reported`.
- `test_a_groove_too_fine_for_its_texture_is_reported`: a 0.4 mm groove at 1024 texels per metre, with the report naming the measured width in texels and the texture size that would carry it.
- `test_feature_size_is_advisory_and_configurable`: the same groove passes at a lower minimum, and the check never alters the asset.

**End to end and compatibility**
- `test_bracket_pipeline_passes_and_records_itself`.
- `test_hammer_and_panel_are_unchanged`: both fingerprints held as constants.
- `test_v02_entry_points_keep_their_signatures`.

CI runs them in the existing `blender-toolkit` job. Its runtime is a release criterion: the job is about 20 s today and must stay under about three minutes, which is why the self-intersection test uses small meshes and the bracket bakes at 256 px in CI.

## 6. Acceptance criteria

1. `bash scripts/blender.sh toolkit/blender/tests/run.py` passes, the 100 existing tests among them, with the hammer's and the panel's fingerprints unchanged.
2. `bash scripts/blender.sh toolkit/blender/examples/bracket.py` runs offline under `--factory-startup --offline-mode` and writes mesh, maps, manifest and renders with a passing report.
3. Two runs give the same mesh fingerprint, byte-identical texture files and byte-identical renders.
4. A hole cut in a closed mesh leaves a closed mesh, measured by `mesh_issues`, with no interior faces and no self-intersection.
5. `MANIFOLD` is never used on geometry it would damage: `auto` requires the target **and every cutter** to be closed, asked for by name on anything else it raises, and the result of every operation is checked before it is returned. All three are covered by tests.
6. A bounded self-intersection check that stops early says so, and an asset cannot pass by being too expensive to check.
7. A boolean's effect on the closed volume is measured against what the operation and the operands' arrangement require, so a no-op raises while a correct unchanged volume, such as an intersection whose operand contains the target, passes.
8. Edges a cut left are bevelled through `finish_edges`, which reports the width it actually used and leaves the mesh closed, free of interior faces and free of self-intersection.
9. An engraving narrower than the asset's minimum feature size is reported with the width in texels and the texture size that would carry it, and nothing is changed to make it pass.
10. An engraving cut only into the high poly is visible in the low poly's baked normal map and in a committed detail render.
11. The README documents the new modules, which solver is used when and why, and the limits.
12. CI green and Codex ACCEPTED, as for every step of v0.2.
13. Nothing in `toolkit/blender/` names or implies a game, a faction or a piece of lore.## 7. Risks

| Risk | Why it matters | Mitigation |
|---|---|---|
| The `MANIFOLD` solver destroying a mesh | Measured: 31 polygons became 5, with no error at all. The result looks like a mesh and is not | `solver="auto"` requires the target **and every cutter** to be closed and manifold before it uses `MANIFOLD`; asked for by name on any operand that is not, it raises; and the result is validated before it is returned, including that the volume moved the way the operation says it should. Tests hold all three |
| A boolean that quietly does nothing | A cutter that misses the target, or a solver that no-ops, returns the original mesh. Every check passes, because the mesh was fine to begin with, and the hole is simply absent | `check=True` compares the closed volume before and after and raises when it did not move as the operation requires; a test cuts with a cutter that misses |
| A boolean that silently breaks topology | Booleans are the usual source of interior faces, non-manifold edges and self-intersection, none of which an eye catches in a render | `interior_face_issues` and `self_intersection_issues`, run on the proof asset, and `mesh_issues` already in `asset_report` |
| Unwrapping before carving | Measured: the new faces land on the island edge and the padding is gone, so the bake bleeds | `carve` documents the order, the proof asset unwraps after carving, and `uv_island_issues` catches it |
| Welding modular copies | Measured: 8 non-manifold edges and 48 duplicate vertices. The mesh renders fine and exports wrong | Nothing in the toolkit welds two solids together: `repeat` and `mirror_copy` each make separate shells, `mirror_seam` welds only the plane of a half-shape and refuses a shape with nothing on that plane, and joining touching solids goes through `carve.union` |
| Self-intersection detection being too slow | It is a pair test, and the toolkit already had to put the 2D version on a grid | A spatial grid, a `limit` argument, small meshes in the tests, and the CI runtime as an acceptance criterion |
| An engraving too fine to survive | A groove under about half a texel does not exist after baking, whatever the mesh says | `feature_size_issues`, reported against the asset's own texel density |
| `EXACT` being slow on heavy assets | Measured at twelve times `MANIFOLD` on a trivial cut; a real asset with many cutters will feel it | Cutters are applied in one pass where possible, the solver is reported in the manifest, and the proof asset records its own carve time |
| Scope creep into sculpting and remeshing | Both sit next to "high-poly detail" | Named out of scope above |

## 8. Settled defaults

Approved by the owner on 2026-11-13, on PR #12. A build may override any of them per asset.

| Decision | Approved |
|---|---|
| Boolean solver | `auto`: `MANIFOLD` when every operand is a valid closed mesh, `EXACT` otherwise, recorded in the manifest |
| Engraving | high-poly geometry baked to a normal map by default; geometry engraving for a recess that shows in silhouette |
| Fonts | none bundled in the shared toolkit; engraving takes geometry and 2D paths the caller supplies |
| Joining modules | boolean union, never welding two solids together |
| Minimum detail | four texels across, advisory and configurable per asset |
| Self-intersection | implemented in Phase 3, with a bounded cost |

Three corrections came with the approval, and each is in the design above rather than kept as a note:

1. **Mirroring is two functions, not one flag.** The earlier draft said mirrored pieces stay separate and then showed a signature that welded them. `mirror_seam` completes a half-shape across the plane into one closed solid and refuses a shape with nothing on the plane; `mirror_copy` makes a twin and leaves two shells. See `geometry.py` in section 3.
2. **Boolean safety covers the cutters and the result.** `auto` picks `MANIFOLD` only when the target and every cutter are closed, and every operation checks its output before returning it, because valid operands can still produce a broken mesh. See `carve.py` in section 3.
3. **A bounded self-intersection check that stops early reports that it stopped.** Running out of budget is "unknown", never "clean", and `asset_report` fails on it. See `validate.py` in section 3.

The standing scope limits are unchanged: no game repository, no game-specific design or lore, and no claim about any engine until Phase 6.

## 9. How the work splits

Each step is a branch, a draft PR, CI, a Codex review at effort `medium`, and a merge on ACCEPTED.

1. **Carving and edge finishing** (`carve.py`: the solver rules with every operand checked, the result and volume checks, `difference`, `union`, `intersect`, `finish_edges`, tests). The step everything else leans on.
2. **Engraving and modular geometry** (`engrave`, `engrave_profile`, `emboss`, `geometry.repeat`, `mirror_seam`, `mirror_copy`, `shells`, tests).
3. **Geometry validation, the bracket and the docs** (the five new checks, `render.detail_views`, `examples/bracket.py`, README, committed renders). The version becomes `0.3.0` here.

An estimate, for planning only: step 1 medium, step 2 medium, step 3 large, since the validation checks and the proof asset both land in it.

## 10. What this plan does not promise

- That a carved asset looks good. Every check here is technical, and visual approval stays the owner's, as issue #11's quality rule says.
- That Unity, Unreal or Godot will take these meshes correctly. That is Phase 6, and no engine has been run yet.
- That booleans will always succeed. They fail on bad input, and the honest goal is that they fail loudly rather than quietly.
