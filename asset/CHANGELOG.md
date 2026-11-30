# Asset toolkit changelog

One entry per tag `asset-vX.Y.Z`, newest first. `asset.__version__` equals the newest entry; `asset/tests/test_version.py` checks it. Tags are never moved, so a fix to an earlier tag ships in the next one.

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
