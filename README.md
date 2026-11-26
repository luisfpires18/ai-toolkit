# ai-toolkits

Shared toolkits that agents use to build game assets for the Weapons of Order games. Each toolkit is a folder at the repository root.

| Folder | What it is |
|---|---|
| `asset/` | Asset toolkit: Blender Python for 3D now (meshes, materials, baking, rigs, LODs, FBX and glTF export, validation, engine smoke tests), sprites later. Start with `asset/API.md`; details in `asset/README.md`. |

`asset/cli.py` is the command line contract: `validate` and `engine smoke`. Each command prints one line, `PASS` or `FAIL: <reason>`, and writes the full report to disk. Planned: source, provenance, polish3d, sprite (not built yet).

## Pin a tag in a game

Games pin a release tag, such as `asset-v0.7.0`, or a full commit SHA. Paths in this repository can change between tags, so never track `main`. Fetch the pinned ref into an ignored folder and add that folder to `sys.path`; the steps are in `asset/README.md`, "Use from another repository".

## Run the tests

Needs Blender 5.2 (tested on 5.2.3). Set `BLENDER_BIN` if `blender` is not on `PATH`. From the repository root, in Git Bash:

```bash
export BLENDER_BIN="D:/Apps/Blender 5.2/blender.exe"   # example, Windows
bash scripts/blender.sh asset/tests/run.py              # all tests
bash scripts/blender.sh asset/tests/run.py -k lod       # tests matching a name
```

CI (`.github/workflows/asset-toolkit.yml`) runs the same command on Linux. The engine smoke test needs Unity, Unreal and Godot installed, so it does not run in CI: `python asset/cli.py engine smoke`.

## Claude mods
`mods/` holds the Claude desktop mods; `.claude-plugin/marketplace.json` makes this repository the `ai-toolkits` marketplace. Install on any PC:

```bash
claude plugin marketplace add luisfpires18/ai-toolkits
claude plugin install <name>@ai-toolkits
```
Update: push here, then `claude plugin marketplace update ai-toolkits` on each PC.
