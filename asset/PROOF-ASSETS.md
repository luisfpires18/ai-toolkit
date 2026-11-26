# Asset toolkit proof assets

Part of the asset toolkit; start at [README.md](README.md).

## Proof assets

`examples/hammer.py` builds a small smithing hammer (original, procedural) to exercise every module. It is an infrastructure test, not the Runeforge weapon.

- Lofted steel head with a tapered cross peen (rotated into place, rotation baked), lathed hickory handle with a flared butt, lathed leather wrap with ten raised turns; live bevels on all three parts and weighted normals on the head.
- Three materials (`Steel` from the measured iron colour, `Hickory`, `Leather`), each passing `pbr_issues`.
- One joined export mesh `test_hammer`: identity transform, pivot at the grip centre, bounds -0.055..0.075 × ±0.0177 × -0.073..0.265 m (0.130 × 0.0354 × 0.338 m), 2,772 triangles, Smart UV map.
- Outputs in `asset/out/hammer/` (gitignored): `test_hammer.blend` (editable parts with live modifiers in `Source`, the baked mesh in `Export`), `test_hammer.fbx`, `test_hammer.json` (provenance, stats, every check) and the renders.
- Reproducible: two builds give the same geometry `fingerprint` and byte-identical PNGs on the same machine. On Blender 5.2.3 the fingerprint is `f415c0b3ce590e9b3ed13db7c58ac310fd8a2406e0b2f9da6dd8e5d085451632`; a change to the asset's geometry changes it, so it is the baseline a regression test holds. FBX and `.blend` bytes differ between runs because both hold timestamps.

Renders from `bash scripts/blender.sh asset/examples/hammer.py --size 512` (64 samples):

| Front | Three-quarter | Isometric | Detail |
|---|---|---|---|
| ![front](examples/renders/test_hammer_front.png) | ![three-quarter](examples/renders/test_hammer_three_quarter.png) | ![isometric](examples/renders/test_hammer_isometric.png) | ![detail](examples/renders/test_hammer_detail.png) |

### The panel, for v0.2

`examples/panel.py` is the v0.2 proof: a riveted panel whose detail and materials end up in textures.

```bash
bash scripts/blender.sh asset/examples/panel.py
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
bash scripts/blender.sh asset/examples/bracket.py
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

`bash scripts/blender.sh asset/examples/lamp.py` builds an articulated desk lamp, original and procedural: a round base, two arm segments and a conical shade joined into one mesh of 536 triangles with two materials. It is rigged with four bones in one chain (`base`, `arm_lower`, `arm_upper`, `shade`), weighted by script (each vertex follows the nearest bone, shared half and half within 12 mm of a hinge, so at most two influences), and animated with two clips: `idle` (48 frames, a loop, the shade nods) and `reach` (36 frames, the arms lean forward and the shade tilts back to keep pointing down). It exports `test_lamp.fbx` through `fbx_rig`, passes `rig_report` and `fbx_rig_issues`, writes its manifest with a `rig` entry, and renders three poses from the side with one framing that holds every pose.

| Rest | `idle`, frame 24 | `reach`, frame 36 |
|---|---|---|
| ![rest](examples/renders/test_lamp_rest.png) | ![idle](examples/renders/test_lamp_idle.png) | ![reach](examples/renders/test_lamp_reach.png) |

The renders are the default 768 px output at 16 samples. A lamp was chosen because its joints are plain hinges, so a pose can be judged by eye against what the clip means; the first `reach` leaned the arm backwards, which the render showed and no check could. The `.L`/`.R` rules are tested on a small two-armed fixture, not on the lamp.

### The hammer's LODs, for v0.5

`bash scripts/blender.sh asset/examples/hammer_lods.py` builds the v0.1 hammer unchanged (LOD0 keeps its fingerprint) and adds LOD1 and LOD2 at half and a quarter of its 2,772 triangles: 1,386 and 692, deviating 0.36 and 0.72 mm. All three pass `lod_issues`, `triangle_quality_issues`, the hammer's 4,000-triangle and 3-draw-call budget and `fbx_issues`, go into one FBX with Unity's `_LOD<n>` names, and are recorded in the manifest with `lods` and `budget` entries. Each is rendered from the same camera:

| LOD0, 2,772 triangles | LOD1, 1,386 | LOD2, 692 |
|---|---|---|
| ![LOD0](examples/renders/test_hammer_LOD0.png) | ![LOD1](examples/renders/test_hammer_LOD1.png) | ![LOD2](examples/renders/test_hammer_LOD2.png) |

The silhouette holds at every level. Up close, LOD2 shows what it gave up: the head's shading smears where its flat faces and bevels were merged, and the grip's wraps fade. That is what a LOD drawn at a quarter of the screen size should give up; whether it switches at the right distance is for an engine to show (Phase 6). Building this example also fixed `fbx_issues`: it looked up each material's model in a map that held one parent per material, so with several LODs sharing materials every model but the last reported none.
