# Asset toolkit changelog

One entry per tag `asset-vX.Y.Z`, newest first. `asset.__version__` equals the newest entry; `asset/tests/test_version.py` checks it. Tags are never moved, so a fix to an earlier tag ships in the next one.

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
