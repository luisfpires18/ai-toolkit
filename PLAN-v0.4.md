# Toolkit v0.4 plan: rigging and animation (Phase 4)

Status: approved by the owner's direction of 2026-11-14 on issue #11 ("i approve everything"), with Codex ACCEPTED on this PR standing for the approval under the milestone-run rule. Defaults the owner has not seen are in section 8.

Scope: `toolkit/blender/` only. No game repository is touched; adoption is Phase 7, which the owner skipped. The proof asset is an original, neutral prop with no lore and no game-specific design.

## 1. What Phase 4 is for

Phases 1 to 3 build, finish, bake and export static meshes. Phase 4 adds the parts a moving asset needs: a skeleton built from data, a mesh bound to it with weights that an engine accepts, animation clips, and an FBX that carries all three and can be shown to deform the same way after import.

Before writing this plan, headless probes ran on Blender 5.2.3 (Windows 11, `--background --factory-startup`). The probe scripts stay in the session's scratch folder, as in Phase 3.

| Probe | Result |
|---|---|
| Armature from data | Three bones through `edit_bones` inside a `temp_override`, 1 ms; heads, parents and connections read back exactly from `bones` |
| Bone collections | `armature.collections.new()` and `.assign(bone)` work headless (Blender 4+ API; bone groups and layers are gone) |
| Automatic weights | `parent_set(type="ARMATURE_AUTO")` works headless, 9 ms on 448 vertices, adds the Armature modifier, every vertex weighted, at most 2 influences here |
| Weight sums | Automatic weights are **not** normalized: the largest sum was 1.025. A weight validator must check it, and `bind` must normalize |
| Determinism | Automatic weights run twice on the same mesh give identical groups and weights to 7 decimals |
| Actions | Blender 5.2 actions are layered: `action.fcurves` no longer exists; curves are under `action.layers[0].strips[0].channelbag(slot).fcurves`, and slots have `identifier` (`"OBRig"`), not `name`. `pose_bone.keyframe_insert` still creates the action, layer, strip and slot |
| Several clips | One action per clip, each on its own NLA track; FBX export with `bake_anim_use_nla_strips=True` writes both |
| FBX export | Armature plus skinned mesh plus two clips, 1.0 s, 92 KB |
| FBX import | Clip names come back as `<armature>|<clip>` (`Rig|nod`, `Rig|reach`) with their frame ranges; no NLA tracks; mesh parented to the armature with an Armature modifier and its three groups; rest heads match to 4 decimals |
| Leaf bones | FBX stores no length for a bone without children: the importer guessed 0.4 m for a 0.2 m bone. Comparing bone tails after import is meaningless for leaves |
| Deformation round trip | The deformed mesh, sampled every 7 frames of both clips, matches the source within 9e-8 m vertex for vertex (vertex order survives), with `bake_space_transform` both off and on |

The last row is the import-ready check this phase is built around: compare what the mesh looks like at each sampled frame, not how bones are stored.

## 2. Scope

In scope, from Phase 4 of #11:
1. Skeleton creation and organization: bones from a list of plain values, chains, left/right mirroring, bone collections, and a skeleton record for manifests and fingerprints.
2. Skinning and weight validation: binding with automatic or scripted weights, normalized and limited to an influence count, and a validator for every weight rule an engine import depends on.
3. Animation clips: keyframed clips from plain values, one NLA track per clip, clip validation, an FBX export preset for rigs, and an import-ready check that reimports the FBX and compares deformation frame by frame.
4. A neutral proof asset (an articulated desk lamp), with renders of its poses and headless tests that rebuild it reproducibly.

Out of scope:
- Engine imports (Unity, Unreal, Godot): Phase 6. Nothing here claims an engine accepts the rig; the round trip is Blender to FBX to Blender.
- Humanoid avatars, retargeting, IK and constraints baked to keys, shape keys, physics, root motion. Constraints may exist in a rig; export bakes the pose as Blender evaluates it, and no test relies on them.
- glTF export: Phase 6.
- LODs: Phase 5.

## 3. Proposed modules

### `rig.py` (new)

```python
def bone(name, head, tail, parent=None, roll=0.0, connect=False, deform=True, collection=None): ...
    # a plain dict; armature() reads only these keys
def chain(names, points, parent=None, **fields): ...
    # len(points) == len(names) + 1; each bone connected to the one before
def mirror(bones, axis="X"): ...
    # every bone named *.L gets a *.R twin mirrored across the plane through the origin; others pass unchanged
def armature(name, bones, collection=None): ...
    # new armature object; parents must come before children. Raises ValueError on a duplicate name,
    # an unknown parent, a bone shorter than 1e-4 m, or a connected bone whose head is not its parent's tail
def organize(arm, groups): ...
    # {collection name: [bone names]}; creates the bone collections, refuses unknown bone names
def skeleton(arm, decimals=5): ...
    # [(name, parent, head, tail, roll, deform)] in a stable order, for manifests and fingerprints
def bind(mesh, arm, weights="AUTO", max_influences=4): ...
    # parents mesh to arm (keeping its world transform) and adds one Armature modifier.
    # weights="AUTO": Blender's automatic (heat) weights; a callable(world_co) -> {bone: weight}: scripted weights.
    # Then drops weights below 1e-4, keeps the max_influences largest per vertex and normalizes to 1.
def weights(mesh): ...
    # [{group name: weight}] per vertex, for tests and digests
```

The two weight sources answer different needs: automatic weights for organic shapes, scripted weights for rigid or mechanical parts where heat weighting bleeds across a gap.

### `anim.py` (new)

```python
def clip(arm, name, keys, loop=False, interpolation="BEZIER"): ...
    # keys: {bone name: [(frame, {"rotation": (x, y, z) Euler radians or (w, x, y, z), "location": ..., "scale": ...}), ...]}
    # Makes one action, keys it through the Blender 5 layered API, sets its frame range, marks loop clips
    # (custom property woo_loop and cyclic curves), and puts it on its own NLA track named after the clip.
    # Leaves the armature with no active action, so clips never stack. Raises on an unknown bone.
def clips(arm): ...
    # the armature's clips in NLA track order
def pose_at(arm, action, frame): ...
    # {bone: (head, tail) in world space} with only that clip applied
def deformed(mesh, arm, action, frames): ...
    # world-space vertex positions of the evaluated mesh at each frame, with only that clip applied
def clip_issues(arm, action, tolerance=1e-4): ...
```

`clip_issues` reports: an action not on one of the armature's NLA tracks, a name an engine would mangle (empty, `|`, leading or trailing space, or a duplicate), fewer than two frames, a non-integer frame range, curves for bones the armature does not have or for non-bone properties, a key outside the frame range, and a loop clip whose first and last poses differ by more than `tolerance` in any bone head or tail.

### `export.py`

```python
FBX_RIG_SETTINGS = {**FBX_SETTINGS, "object_types": {"ARMATURE", "MESH"}, "bake_anim": True,
                    "bake_anim_use_nla_strips": True, "bake_anim_use_all_actions": False,
                    "bake_anim_force_startend_keying": True, "bake_anim_simplify_factor": 0.0,
                    "primary_bone_axis": "Y", "secondary_bone_axis": "X", "add_leaf_bones": False}
def fbx_rig(path, arm, meshes, **overrides): ...
```

Same axes, units and baked space transform as the static preset, so a rigged asset and a static one land the same way. `bake_anim_simplify_factor=0.0` keeps every frame, so the import check compares like with like. `FBX_SETTINGS` itself does not change, so the hammer, panel and bracket exports stay byte-for-byte what they were.

### `validate.py`

```python
def bone_issues(arm, max_bones=None, max_depth=None): ...
def skin_issues(mesh, arm, max_influences=4, tolerance=1e-3): ...
def fbx_rig_issues(path, arm, meshes, frame_step=1, tolerance=1e-4): ...
def rig_report(arm, meshes, max_bones=None, max_influences=4): ...
```

- `bone_issues`: not exactly one root; a bone name with spaces, non-ASCII characters or a `|`; a `.L` bone without its `.R` twin, or a twin whose head is not the mirror of the other's; a deform bone whose parent does not deform (engines that import deform bones only lose the link); no deform bones; more than `max_bones` deform bones or a chain deeper than `max_depth`; unapplied armature transforms (reusing `transform_issues`).
- `skin_issues`: no Armature modifier, more than one, or one that targets another object; the mesh not parented to the armature; a vertex with no weight; a vertex whose weights do not sum to 1 within `tolerance`; more than `max_influences` non-zero weights on a vertex (Unity's default skin weights setting is 4); a vertex group named after no bone, or after a bone that does not deform; a deform bone that moves no vertex (reported, because an engine keeps it as dead weight).
- `fbx_rig_issues`: reimports the file into a scratch scene and restores the caller's scene afterwards, as `fbx_issues` does. Then compares bone names and parents, rest heads (not tails, see section 1), clip names (`<armature>|<clip>`) and frame ranges, and the deformed vertices of every mesh at every `frame_step`-th frame of every clip, including the last one.
- `rig_report`: `bone_issues`, then `skin_issues` and `asset_report`'s mesh checks for each mesh, then `clip_issues` for each clip, in the same shape as `asset_report`, so `passed()` reads it.

### `manifest.py`

`build(..., rig=None)`: an optional `rig` entry with the bone count, the root, a digest of `skeleton()`, and per clip its name, frame range, frame rate and loop flag. `validate.manifest_issues` accepts the entry and checks its types. Manifests without it stay valid.

## 4. Proof asset

`examples/lamp.py`: an articulated desk lamp: a round base, two arm segments and a conical shade, joined into one mesh with one material. Four bones in one chain (`base`, `arm_lower`, `arm_upper`, `shade`), scripted rigid weights per part with a short blend at each joint, and two clips: `idle` (48 frames, loop, the shade breathes up and down) and `reach` (36 frames, the arms extend and the shade tilts). It exports `test_lamp.fbx` through `fbx_rig`, runs `rig_report` and `fbx_rig_issues`, writes the manifest with its `rig` entry, and renders the rest pose plus one pose from each clip. Output goes to the ignored `toolkit/blender/out/lamp/`; three renders are committed to `examples/renders/`.

The lamp is chosen because its joints are plain hinges: every pose can be checked by eye against the clip's intent, and it carries no figure, creature or game design. A `.L`/`.R` pair is exercised in the tests on a small two-armed fixture, not on the lamp.

The hammer, panel and bracket fingerprints stay unchanged (`tests/test_hammer.py`, `tests/test_bracket.py`).

## 5. Tests

The 176 existing tests stay. New tests, one behaviour each:

Skeleton (`tests/test_rig.py`):
- bones come back with the given heads, tails, parents, rolls, connections and deform flags
- a duplicate name, an unknown parent, a zero-length bone and a disconnected "connected" bone each raise
- `chain` connects each bone to the one before; `mirror` adds `.R` twins with mirrored heads
- `organize` puts each bone in its collection and refuses an unknown bone
- `skeleton()` is identical across two builds
- `bone_issues` is empty on a clean rig and reports each rule above on a rig broken for that rule

Skinning (`tests/test_skin.py`):
- automatic weights after `bind`: every vertex weighted, sums within 1e-6 of 1, at most `max_influences`
- scripted weights put each vertex where the callable says, after limiting and normalizing
- binding twice gives identical weights
- `skin_issues` is empty after `bind` and reports, each on a mesh broken for that rule: no modifier, two modifiers, wrong target, no parent, an unweighted vertex, a sum of 1.1, five influences, a group for a missing bone, a group for a non-deform bone, a deform bone with no weight

Animation (`tests/test_anim.py`):
- `clip` keys the given bones at the given frames, through the layered API, on its own NLA track, and leaves no active action
- two clips do not affect each other: `pose_at` of one ignores the other
- a loop clip whose last pose differs from its first is reported; a matching one is not
- `clip_issues` reports an unknown bone curve, a bad name, a one-frame clip and a key outside the range
- `fbx_rig` writes a file; `fbx_rig_issues` is empty on it
- `fbx_rig_issues` reports a missing clip, a renamed bone, a moved rest head and a changed pose (each from a file exported after breaking the source)
- the static FBX preset is unchanged (`FBX_SETTINGS` compared to its v0.3.0 value)
- `manifest_issues` accepts a manifest with a `rig` entry and reports a malformed one

End to end (`tests/test_lamp.py`):
- the build is reproducible: skeleton, weights digest and the deformed vertices at three frames match across two builds
- the pipeline passes: `rig_report` and `fbx_rig_issues` clean, manifest valid, renders written
- every clip moves the mesh: each sampled pose differs from the rest pose by more than 1 cm somewhere

CI runtime is about a minute and a half per job today; the lamp renders at a low resolution and a few samples in CI, and every FBX round trip costs about a second, so the job should stay under about two minutes and must stay under three.

## 6. Acceptance criteria

1. The 176 existing tests pass, and the hammer, panel and bracket fingerprints are unchanged.
2. `FBX_SETTINGS` is unchanged; rigs export through `FBX_RIG_SETTINGS` only.
3. `armature` builds a skeleton from plain values and refuses each malformed input in section 3 with a clear error.
4. Bone collections, chains and mirroring work and are tested.
5. `bind` produces weights that pass `skin_issues` for both automatic and scripted weights, and does so deterministically.
6. `skin_issues` reports every rule in section 3 and is tested against a mesh broken for each one.
7. Clips are built through Blender 5's layered action API, one per NLA track, and `clip_issues` reports every rule in section 3.
8. `fbx_rig_issues` reimports the FBX and compares skeleton, clips and per-frame deformation; it is clean on a correct export and reports each break in section 5.
9. The lamp builds, binds, animates, exports and validates headless and reproducibly, and writes a manifest with its `rig` entry.
10. Three lamp renders are committed and looked at by the implementer before review; the owner's visual check is deferred to #11.
11. Both required CI workflows are green, and the toolkit job stays under three minutes.
12. The README documents rigging, skinning, clips, the rig export and its import check, with the limits in section 10.
13. The last step sets `__version__` to `0.4.0` and updates `.ai/STATE.md`.

## 7. Risks

| Risk | Effect | Mitigation |
|---|---|---|
| `bake_space_transform` is marked experimental for armatures | An engine may import the rig rotated or with a root transform | The Blender round trip passes with it on and off (section 1); the engine import is Phase 6, and the README says it is unchecked |
| Automatic weights fail on some meshes ("bone heat weighting failed") | `bind` leaves vertices unweighted | `bind` raises when any vertex stays unweighted, so the failure is never silent; scripted weights are the fallback |
| FBX leaf bone lengths are not stored | Leaf bones import with a guessed length | Tests compare heads and deformation, never leaf tails |
| Clip naming on import (`<armature>|<clip>`) | Engine clip names differ from Blender's | `clip_issues` refuses names with `|`; the README states the imported name |
| Layered action API changes again in a later Blender | `clip` breaks | Tested on 5.2.3 only, like everything else; `TESTED_BLENDER` warns on another minor version |
| A clip validated in Blender looks wrong | Technical checks pass on a bad animation | Renders of each clip are committed and looked at; the owner's visual check stays a separate gate |

## 8. Settled defaults

| Decision | Default | Why |
|---|---|---|
| Maximum influences per vertex | 4 | Unity's default skin weights setting; callers pass another |
| Weight sum tolerance | 1e-3 | Engines renormalize; this catches real errors, not rounding |
| Clip storage | one action per clip, one NLA track per action | Exports every clip without `bake_anim_use_all_actions`, which also exports unrelated actions |
| Rig FBX bone axes | primary Y, secondary X | Blender's own bone axes, so rest orientations survive the round trip |
| Import check sampling | every frame (`frame_step=1`) plus the last | The clips are short; callers raise the step for long clips |
| Proof asset | articulated desk lamp | Hinge joints are easy to judge by eye; no figure or game design |

## 9. How the work splits

Each step is a branch, a draft PR, CI, a Codex review at effort `medium`, and a merge on ACCEPTED.

1. Step 1, skeleton and skinning: `rig.py`, `bone_issues`, `skin_issues`, their tests and README section. Medium.
2. Step 2, clips and export: `anim.py`, `FBX_RIG_SETTINGS`, `fbx_rig`, `fbx_rig_issues`, `rig_report`, the manifest `rig` entry, their tests and README section. Medium.
3. Step 3, the lamp and the version: `examples/lamp.py`, `tests/test_lamp.py`, renders, README, `0.4.0`, `.ai/STATE.md`. Medium.

## 10. What this plan does not promise

- That any engine imports the rig correctly: the check is a Blender round trip. Unity, Unreal and Godot imports are Phase 6.
- That the weights or clips are good animation: the checks prove consistency and engine rules, not quality. The owner's visual check of the lamp renders is deferred to #11.
- Humanoid rigs, retargeting, IK, shape keys or root motion.
