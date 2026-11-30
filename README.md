# ai-toolkits

Shared toolkits that agents use to build game assets for the Weapons of Order games. Each toolkit is a folder at the repository root.

| Folder | What it is |
|---|---|
| `asset/` | Asset toolkit: Blender Python for 3D (meshes, materials, baking, rigs, LODs, FBX and glTF export, validation, engine smoke tests), sourcing with provenance, and 2D sprite sheets. Start with `asset/API.md`; details in `asset/README.md`; history in `asset/CHANGELOG.md`. |
| `audio/` | Audio toolkit: FFmpeg processing per category profile (sfx, ui, voice, music, ambience), validation and `manifest.json`. Start with `audio/API.md`; details in `audio/README.md`. |
| `image/` | Image toolkit: checks, fit (trim, scale, pad) and sprite-sheet check for 2D PNG art in system Python with Pillow, no Blender. Start with `image/API.md`; details in `image/README.md`. |
| `video/` | Planned toolkit, not built yet. |
| `common/` | Code shared between toolkits: `report.py` (PASS/FAIL line and JSON report), `usage.py` (provider usage ledger). |
| `mods/` | Claude desktop mods; see "Claude mods" below. |
| `scripts/` | Shared scripts, such as `scripts/blender.sh`. |

## Toolkit contract

Every toolkit in this repository has:

- `README.md`: what it is, how to run it, what is verified and what is not.
- `API.md`: one line per public name and per CLI command and flag. Agents read this, not the modules.
- `cli.py`: the command line. Each command prints one line, `PASS` or `FAIL: <reason>`, and writes the full report as JSON (default `<toolkit>/out/<command>/report.json`, or `--report FILE`). Exit codes: 0 PASS, 1 FAIL, 2 usage error (an unknown flag included).
- `tests/`: run with one command; CI runs it.
- `examples/`: scripts that show the intended use.
- Releases: tags `<toolkit>-vX.Y.Z`, with `<toolkit>/CHANGELOG.md` listing every tag and the version in code equal to the newest entry.

`asset/cli.py` commands, all built: `validate`, `engine smoke`, `source`, `provenance`, `sprite`, `sprite-check`. Planned items are listed only in `asset/README.md`, "Supported today and planned".

## Pin a tag in a game

Games pin a release tag, such as `asset-v0.7.0`, or a full commit SHA. Paths in this repository can change between tags, so never track `main`. Fetch the pinned ref into an ignored folder and add that folder to `sys.path`; the steps are in each toolkit README, "Pin a tag". Tags are `<toolkit>-vX.Y.Z`, made by `bash scripts/release.sh <toolkit> <version>` after `--check` passes; `RELEASE_SKIP_TESTS=1` skips the toolkit tests and is only for `scripts/release_test.sh`.

## Run the tests

Needs Blender 5.2 (tested on 5.2.3). Set `BLENDER_BIN` if `blender` is not on `PATH`. From the repository root, in Git Bash:

```bash
export BLENDER_BIN="D:/Apps/Blender 5.2/blender.exe"   # example, Windows
bash scripts/blender.sh asset/tests/run.py              # all tests
bash scripts/blender.sh asset/tests/run.py -k lod       # tests matching a name
```

CI (`.github/workflows/asset-toolkit.yml`) runs the same command on Linux. The engine smoke test needs Unity, Unreal and Godot installed, so it does not run in CI: `python asset/cli.py engine smoke`.

The audio toolkit needs `ffmpeg` and `ffprobe` on `PATH`; its tests skip with a message without them. CI (`.github/workflows/audio-toolkit.yml`) installs FFmpeg on Linux.

```bash
python -m unittest discover -s audio/tests
python -m unittest discover -s common/tests
```

The image toolkit needs Pillow (`python -m pip install -r image/requirements.txt`) and no Blender. CI (`.github/workflows/image-toolkit.yml`) runs:

```bash
python -m unittest discover -s image/tests
```

## One Blender at a time

`scripts/blender.sh` takes a machine-wide lock, `${AI_TOOLKITS_STATE:-$HOME/.ai-toolkits}/blender.lock`, outside every repository. A second run waits up to `BLENDER_LOCK_WAIT` seconds (default 1800), printing the holder (PID, start time, repository, script), then exits 75. A lock whose PID is dead is taken over. The lock is released on exit, error and Ctrl+C. Test it with `bash scripts/blender_lock_test.sh`.

## Claude mods
`mods/` holds the Claude desktop mods; `.claude-plugin/marketplace.json` makes this repository the `ai-toolkits` marketplace. Install on any PC:

```bash
claude plugin marketplace add luisfpires18/ai-toolkits
claude plugin install <name>@ai-toolkits
```
Update: push here, then `claude plugin marketplace update ai-toolkits` on each PC.
