# Asset toolkit (Blender)

Shared Blender Python (`bpy`) toolkit for 3D game assets, sourcing, provenance, and 2D sprite sheets/atlases. Needs no Blender MCP, pip packages, or extra add-ons (built-in FBX/glTF only); offline except `cli.py source` and `usage`. **Agents read [API.md](API.md), not module source.**

- **Tested Blender:** `5.2.3 LTS` (`TESTED_BLENDER` in `__init__.py`; other minor versions print a warning).
- **Toolkit version:** `asset.__version__` (`0.11.0`; history in [CHANGELOG.md](CHANGELOG.md)).
- **Conventions:** metres, `+Z` up, front `-Y`. `export_copy` triangulates before FBX export so custom/weighted normals survive round-trip (`validate.fbx_issues` checks them).

## Run in background mode

Set `BLENDER_BIN` if `blender` is not on `PATH` (see root `README.md`):
```bash
bash scripts/blender.sh asset/tests/run.py
bash scripts/blender.sh asset/examples/hammer.py --size 512
```
`scripts/blender.sh` runs `blender --background --python-exit-code 1 --python <script> -- <args>` under a machine-wide lock. Scripts call `reset_scene()` (factory settings, offline mode; refuses in interactive Blender). Phase scripts editing a master `.blend` skip `reset_scene()`.

Standard build flow: build sources with live modifiers -> `export_copy` -> `pivot_to_origin` -> unwrap -> `stamp` provenance -> `validate.asset_report` -> `export.fbx`/`gltf` -> `validate.fbx_issues`/`gltf_issues` -> `render.reference_views`.

## Pin a tag

Pin a release tag (e.g. `asset-v0.11.0`) or full commit SHA—never track a branch. Only the initial fetch uses the network (`gh` signed in).

1. Commit the ref in `Tools/blender-toolkit.ref` and ignore `Tools/.blender-toolkit/`.
2. Fetch once per clone and after pin updates (Git Bash):
   ```bash
   ref=$(cat Tools/blender-toolkit.ref); dest=Tools/.blender-toolkit
   rm -rf "$dest" && mkdir -p "$dest"
   gh api "repos/luisfpires18/ai-toolkits/tarball/$ref" | tar -xz -C "$dest" --strip-components=1 --wildcards '*/asset/*' '*/common/*' '*/scripts/blender.sh'
   echo "$ref" > "$dest/asset/REF"
   ```
   `REF` stamps the exact toolkit ref into `toolkit_commit()`.
3. Add `Tools/.blender-toolkit` to `sys.path` in build scripts:
   ```python
   sys.path.insert(0, str(Path(__file__).resolve().parent / ".blender-toolkit"))
   from asset import geometry as geo, materials as mat, export, validate, reset_scene
   ```
4. Pre-0.9.0 game assets go in a game-owned `legacy.json` passed via `--legacy <file>` to `validate` and `provenance` ([API.md](API.md) `## legacy`).

## Sourcing, provenance & sprites

Run from the game repo root (system Python except `sprite`/`sprite-check`/`atlas`):
```bash
python asset/cli.py source Tree_Oak --provider meshy --prompt "low poly oak tree"        # asks for --yes
python asset/cli.py source Tree_Oak --provider meshy --prompt "low poly oak tree" --yes
python asset/cli.py provenance assets                                                    # CI gate
```
- **Provider:** `--provider meshy|tripo|polyhaven` > `ASSET_PROVIDER` > `.ai/PROJECT.md` `asset_provider:`. No default or fallback. Keys: `MESHY_API_KEY`, `TRIPO_API_KEY` (Tripo OpenAPI account, separate from Tripo Studio MCP); Poly Haven is CC0, no key (`--free` deprecated alias). Non-CC0 external assets are never auto-downloaded; record manual fetches with `source <name> --record "<source>" --licence <licence>` (+ `--blender` if edited in Blender).
- **Provenance:** Meshy/Tripo models require `<out>/<name>/provenance.json`; `assets.md` rows support exact names or `` `glob:<pattern>` ``. Legacy pre-0.9.0 assets use `--legacy <file>`.
- **Commercial licence gate:** enforced before `source`, `source --record`, `produce`, and re-verified by `provenance` on stored `licence_check` records (see root `README.md` and `common/licences.json`). Check via `python asset/cli.py licence <provider> [--route R]`.
- **Meshy MCP animation & 2D sprites:** check balance (`meshy_check_balance`) -> owner approval -> `meshy_rig` (5 cr) -> `meshy_list_animations` -> `meshy_animate` (3 cr/action) -> download GLB -> `source <name> --record MeshyAI --licence "Meshy terms" --provider meshy --task-id <id> --prompt "<p>" --model <m>`. Render 2D sheets via `bash scripts/blender.sh asset/cli.py sprite assets/<name>/<name>.glb --angles 8 --anims idle walk --frames 8 --size 128 --out assets/<name>/sprites` (row 0 faces `-Y`, CCW from above; shared framing across clips); pack via `atlas`.

## Produce one asset

Runs one job end-to-end for the owner's provider (`meshy`, `tripo`, or `polyhaven`):
```bash
bash scripts/blender.sh asset/cli.py produce assets/Warden/job.json
```
```json
{"name": "Warden", "class": "character", "reference": "reference.json", "provider": "meshy",
 "overrides": {"contract": "character_budget.json"},
 "input": {"file": "warden.glb", "task_id": "<task id>", "model": "meshy-t2.5"}}
```
- Without `input`: stops after `plan` with `WAIT:` (exit 0), writing `<out>/plan.json` (MCP/REST call + cost, or free CC0 library fetch for `polyhaven`). Run the call, download model, add `input`, rerun `produce`.
- Stages: `reference`, `plan`, `record`, `correct`, `normalize`, `uv_bake`, `palette`, `lod`, `rig`, `animation`, `export`, `contract`, `evidence` (only `plan`/`record`/`correct` are provider-specific).
- Evidence under `<out>` (default `<job dir>/<name>`): `report.json`, deterministic `metrics.json`, `source/` + `provenance.json`, `textures/`, `export/` (FBX/GLB + manifest), `renders/` (front, side, back, three-quarter). Full schema: [API.md](API.md) `## produce`.

## Reference docs

- [API.md](API.md): every CLI command, flag, module function, and schema.
- [FEATURES.md](FEATURES.md): technical notes and gotchas (UVs, baking, carving, rigging, LODs, glTF, engine smoke, manifests).
- [PROOF-ASSETS.md](PROOF-ASSETS.md): proof assets (`hammer`, `panel`, `bracket`, `lamp`, `hammer_lods`) and renders.
- [docs/animation-sources.md](docs/animation-sources.md): animation provider licences and skeleton verification.

## Engine verification

- **Import smoke (2026-11-14, Windows 11):** 93/93 checks passed ([report](engines/results/2026-11-14/report.json)) across **Unity 6000.5.7f1** (URP 17.5.0), **Unreal 5.8.4**, and **Godot 4.7.1**. Verified: axis mapping (Unity `(-x,z,-y)` front `+Z`; Unreal `(x,-y,z)` cm front `+Y`; Godot `(x,z,-y)` front `+Z`), scale/identity transforms, tris/materials, outward normals, Unity `_LOD<n>` LOD Group, lamp skeleton/clips, texture importer settings (`ENGINE_IMPORT`), and Unity URP Lit material wiring.
- **Playback smoke (2026-11-30, Windows 11):** 69/69 checks passed ([report](engines/results/2026-11-30/report.json)) across **Unity 6000.5.7f1** and **Godot 4.7.2** (Unreal not run). Verified: Unity Humanoid avatar (`isValid`/`isHuman`, 22 mapped bones) + 1.0 s clip length; Godot `AnimationPlayer` walk playback matching Blender frame 25 pose within 0.01 m; Godot `SpriteFrames` (`frames.tres`, 16 animations x 4 frames at 8 fps). (`export.GLTF_SETTINGS` now sets `export_anim_slide_to_zero=True`.)
- **Not verified in engine:** visual look (headless runs render no pixels—visual approval of `reference_views` is a separate human step), LOD switch distances, Unreal animation playback, skinned deformation/retargeting in engine, Unreal/Godot material graphs, packaged builds, Linux CI engine runs, real GPU texture memory (`budget` estimates compressed VRAM).

## Supported & planned

- **Built:** geometry (`loft`, `lathe`, `box`, `repeat`, `mirror_*`, live bevel/weighted normals); procedural PBR & Cycles baking + Unity/glTF channel packing; UV unwrap/density; carving, edge finishing, engraving/embossing; rigging, free humanoid auto-rig, contract bone mapping & retargeting, NLA clips & animation contracts; collapse & adaptive component-aware LODs; FBX/GLB export & engine presets/smoke; sourcing, provider profiles/recipes, palette correction, full `produce` pipeline; 2D sprites & Godot/Unity/RPG Maker MZ atlases; provenance, legacy list, commercial licence gate, usage/reconciliation.
- **Not built / out of scope:** splines/curves, sculpting, hand-placed seams/UDIM/material atlases, texture compression/mip control, baking from image-textured materials, IK/shape keys/root-motion export, CLI `polish3d`.

## Known limitations

- **FBX materials:** FBX carries flat Principled values only; procedural detail reaches engines via baked maps.
- **Baking:** 8-bit PNG only (smooth normal gradients can band); emission bakes `Emission Color` only (no strength); procedural inputs only; ray settings (`cage=True` vs `cage=False`) are per-asset—test by baking low-poly onto itself (must be flat).
- **Validation scope:** `mesh_issues` ignores intentional part overlap (opt in via `self_intersection=True`; budget exhaustion fails). `pbr_issues` checks Principled values, not image textures. `feature_size_issues` checks caller-supplied widths (`4` texels advisory). `normal_map_issues` verifies orientation only against a matched-shape fixture. `fbx_issues` allows 5° normal tolerance (triangulated `export_copy` round-trips within 0.02°).
- **Engraving:** `engrave` makes square walls invisible to normal maps; use `engrave_profile(..., floor=...)` for baked grooves.
- **Determinism:** bakes compare within 1/255; byte-identical renders hold per machine/Blender build.
- **Private repo pinning:** fetching requires `gh` access (consumer CI needs a token).
