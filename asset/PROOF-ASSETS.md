# Asset toolkit proof assets

Part of `asset/`; start at [README.md](README.md). Procedural infrastructure fixtures under `asset/examples/` that exercise each toolkit capability (outputs go to gitignored `asset/out/`).

## Hammer (`examples/hammer.py`)
```bash
bash scripts/blender.sh asset/examples/hammer.py --size 512
```
- Lofted steel head + lathed hickory handle + lathed leather wrap; live bevels + weighted normals; 3 PBR materials (`Steel`, `Hickory`, `Leather`); 1 joined export mesh `test_hammer` (`0.130 × 0.0354 × 0.338 m`, `2,772` tris, Smart UV).
- Regression fingerprint on Blender 5.2.3: `f415c0b3ce590e9b3ed13db7c58ac310fd8a2406e0b2f9da6dd8e5d085451632`.

| Front | Three-quarter | Isometric | Detail |
|---|---|---|---|
| ![front](examples/renders/test_hammer_front.png) | ![three-quarter](examples/renders/test_hammer_three_quarter.png) | ![isometric](examples/renders/test_hammer_isometric.png) | ![detail](examples/renders/test_hammer_detail.png) |

## Riveted panel (`examples/panel.py`)
```bash
bash scripts/blender.sh asset/examples/panel.py
```
- Low poly (`216` tris, `0.300 × 0.200 × 0.016 m`); six rivets live only on the high poly and transfer via normal map.
- Advisory `1024` texels/m with `8 px` padding (requires >= 768 px texture; `--density` overrides). Bakes 5 maps (`base_color`, `normal`, `roughness`, `metallic`, packed `_MetallicGlossMap`), manifest, and procedural-vs-baked diff (`0.0009` mean, `0.35` max on rivet edges).

| Procedural | Baked maps | Normal map |
|---|---|---|
| ![procedural](examples/renders/test_panel_three_quarter.png) | ![baked](examples/renders/test_panel_baked_three_quarter.png) | ![normal map](examples/renders/test_panel_normal.png) |

## Mounting bracket (`examples/bracket.py`)
```bash
bash scripts/blender.sh asset/examples/bracket.py
```
- `0.240 × 0.160 × 0.014 m` plate with bores & slot (`carve.difference`), `0.6 mm` chamfer (`finish_edges`), and 4 ribs (`geo.repeat` + `carve.union`): 1 closed solid, `1,024` tris, validated with `shells=1` and `self_intersection=True`.
- High poly copies the low poly and cuts a `5 mm` wide, `1.2 mm` deep border groove with sloped walls (`engrave_profile(..., floor=0.001)`) so straight-ray baking (`cage=False`, `0.01 mm` start) captures it in the normal map (`5.1` texels at `1024/m`).

| Procedural | Baked maps |
|---|---|
| ![procedural](examples/renders/test_bracket_three_quarter.png) | ![baked](examples/renders/test_bracket_baked_three_quarter.png) |
| ![groove own](examples/renders/test_bracket_groove_three_quarter.png) | ![groove baked](examples/renders/test_bracket_baked_groove_three_quarter.png) |

![normal map](examples/renders/test_bracket_normal.png)

## Articulated lamp (`examples/lamp.py`)
```bash
bash scripts/blender.sh asset/examples/lamp.py
```
- `536` tris, 2 materials, 4-bone chain (`base`, `arm_lower`, `arm_upper`, `shade`), scripted hinge weights (<= 2 influences), 2 NLA clips (`idle` 48f loop, `reach` 36f), exported via `fbx_rig` and verified with `rig_report` + `fbx_rig_issues`.

| Rest | `idle` (frame 24) | `reach` (frame 36) |
|---|---|---|
| ![rest](examples/renders/test_lamp_rest.png) | ![idle](examples/renders/test_lamp_idle.png) | ![reach](examples/renders/test_lamp_reach.png) |

## Hammer LODs (`examples/hammer_lods.py`)
```bash
bash scripts/blender.sh asset/examples/hammer_lods.py
```
- Keeps `test_hammer` LOD0 unchanged (`2,772` tris) and builds LOD1 (`1,386` tris, `0.36 mm` dev) and LOD2 (`692` tris, `0.72 mm` dev) into one FBX (`_LOD<n>`), passing `lod_issues`, `triangle_quality_issues`, budget, and `fbx_issues`.

| LOD0 (2,772 tris) | LOD1 (1,386) | LOD2 (692) |
|---|---|---|
| ![LOD0](examples/renders/test_hammer_LOD0.png) | ![LOD1](examples/renders/test_hammer_LOD1.png) | ![LOD2](examples/renders/test_hammer_LOD2.png) |
