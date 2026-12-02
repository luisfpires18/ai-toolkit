# Asset toolkit changelog

One entry per tag `asset-vX.Y.Z`, newest first. `asset.__version__` equals the newest entry; `asset/tests/test_version.py` checks it. Tags are never moved, so a fix to an earlier tag ships in the next one.

## Unreleased

- Commercial licence check from `common/licences.json` before `source`, `source --record` and `produce`; `licence` command; `provenance.json` keeps `licence_check`, and `provenance` FAILs a stored route that is not allowed for a commercial project (AIT-031).
- Test fix: the Great Tree Hall fixture in `tests/test_lod_adaptive.py` seeds `mathutils.noise` (`seed_set(1)`). `noise_vector` adds an offset Blender seeds from the clock at startup, so each run built a different trunk and the LOD2 deviation ranged 0.019 to 0.036 m against a 0.03 m bound. It is now 0.023 m in every run.

## 0.11.0 - 2026-12-01

Legacy asset compatibility for games adopting the toolkit (AIT-042).

- `produce` with `polyhaven` plans a CC0 library fetch (search words, optional job `asset_id`, licence CC0, cost 0) and stops with `WAIT:` and exit 0; no generation profile, no fallback.
- `validate --legacy FILE` and `provenance --legacy FILE`: the game's `legacy.json` lists assets made before 0.9.0 with source and reason; listed ones print `LEGACY: ...` instead of failing, every other asset keeps every check (`legacy.py`).
- A listed manifest without the toolkit schema has its triangle counts checked against the class budget and the rest reported as not checked; a listed schema 1 manifest without `engines` skips only the engines entry (`contract_issues(..., engine=False)`). Manifests are never rewritten.
- `provenance`: an assets.md row whose Name holds `` `glob:<pattern>` `` covers every file the pattern matches (relative to the registry's folder); plain rows keep the exact-name match.

## 0.10.0 - 2026-12-01

Milestone M2, provider-independent 3D asset production (AIT-016 to AIT-030).

- Provider adapters behind one interface (`providers/`): the owner picks Meshy or Tripo with `--provider`, `ASSET_PROVIDER` or `.ai/PROJECT.md`; no default and no fallback (AIT-016).
- Per-operation prices in `common/prices.json`, credit reconciliation (`usage reconcile`) and euro economics per accepted asset (AIT-017).
- `cli.py reference record`: the LorEvolve reference image as `reference.json`, and the pose gate for rigged classes (AIT-018).
- `cli.py profile`: generation profiles per provider and asset class in `asset/profiles/` (AIT-019).
- Meshy and Tripo adapters plan image-to-3D and native operations (rig, animate, remesh, segment...) from a profile as an MCP call and a REST request, and record finished results with `provenance.json` (AIT-020, AIT-021).
- Meshy plans the MCP route without `MESHY_API_KEY` (`rest` None, `balance` None) and names the billed account per route in `billing`, as Tripo does; REST `submit` still needs the key.
- `repair.py`: shared geometry repairs and component separation (AIT-022).
- `cli.py correct`: provider correction recipes as data in `asset/recipes/` (AIT-023).
- `cli.py palette`: palette distance to the reference and masked albedo correction (AIT-024).
- `lod.adaptive_chain`: component-aware LODs held to the class contract's deviation and normal targets (AIT-025).
- Free humanoid auto-rig: landmark bone placement on the contract skeleton (AIT-029) and skin weights with a fused-surface preflight and donor transfer (AIT-030).
- Provider-native rigs: Meshy bone names map onto the humanoid contract (AIT-027).
- `export.GLTF_SETTINGS` slides clips to time 0, so engines read a 1.0 s clip as 1.0 s, not 1.0417 s.
- `cli.py produce <job.json>`: one asset through reference, plan or record, correction, normalize, UV/bake, palette, LOD, rig and animation checks, export, class contract and evidence (turntable renders, deterministic `metrics.json`, provenance, report) (AIT-028).

## 0.9.0 - 2026-11-30

Milestone M1, shared asset production platform (AIT-001 to AIT-015).

- `scripts/blender.sh` takes a machine-wide lock, so only one headless Blender runs at a time (AIT-002).
- `cli.py usage`: provider usage ledger with estimated and actual spend per provider (AIT-003, `common/usage.py`).
- Rig contracts per character type, `contracts/rigs/humanoid.json` and `quadruped.json`, checked by `validate.rig_contract_issues` (AIT-005).
- Retarget clips onto a contract skeleton (AIT-006).
- `cli.py animation-check`: animation contracts with loop seam, root motion and foot slide checks and preview strips (AIT-007).
- `cli.py atlas`: sprite atlases for Godot, RPG Maker MZ and Unity (AIT-008).
- Engine playback check: Unity and Godot play the clips and sprites; recorded run passes 69/69 (AIT-009).
- `cli.py validate --contract CLASS [--override FILE]`: processing contracts per asset class (AIT-010).
- `cli.py source --provider` and `--record --provider` write `provenance.json` for Meshy and Tripo models; `provenance` fails without it (AIT-011).
- Report output moved to `common/report.py`, shared with the audio and image toolkits (AIT-012).
- `scripts/release.sh` checks version, changelog, tag, tree and tests before tagging (AIT-015).
- The fetch steps now extract `common/` with `asset/`; `cli.py` imports `common`.

## 0.8.1 - 2026-11-30

- `__version__` is now correct. Tags `asset-v0.7.0` and `asset-v0.8.0` both report `0.6.0`, so manifests and provenance stamps made with them carry the wrong version.
- `cli.py` rejects unknown flags with argparse's error and exit code 2 (it ignored them before).
- Docs match the code: root README lists the built commands and the toolkit contract, `asset/README.md` names `validate/` as a package and states Phase 7 as run for one asset per game, `asset/API.md` lists every flag.
- New: this changelog and a version test.

## 0.8.0 - 2026-11-26

- `cli.py source`: finds or generates one model (Meshy, Tripo, Poly Haven CC0), or records one fetched by hand, and writes its `assets.md` row.
- `cli.py provenance`: every asset file needs an `assets.md` row with a source and a licence.
- `cli.py sprite` and `sprite-check`: render 2D sprite sheets from a 3D model and check frame size, grid and transparency.
- New modules `source.py` and `sprite.py`.

## 0.7.0 - 2026-11-26

- Reshaped the Blender toolkit into the `asset` package, with the command line contract `cli.py validate` and `cli.py engine smoke`, `API.md`, CI and a shorter README (`FEATURES.md` and `PROOF-ASSETS.md` split out).
- Moved to this repository, `ai-toolkits`, from the Blender toolkit's earlier home.
- Its `__version__` still said `0.6.0`; fixed in 0.8.1.

## Before the first tag

Versions 0.1.0 to 0.6.0 were never tagged: phase 1 (basics), 0.2.0 (UVs, baking, PBR maps), 0.3.0 (boolean carving, engraving), 0.4.0 (rigging and animation), 0.5.0 (LODs and budgets), 0.6.0 (glTF, engine presets, engine smoke tests). See the `PLAN-v0.*.md` files.
