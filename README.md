# ai-toolkit

Shared game-asset toolkits for Weapons of Order repos (installed as the `toolkit@ai-toolkits` Claude Code plugin).

| Folder | Purpose |
|---|---|
| `asset/` | 3D Blender Python toolkit (build, bake, rig, animate, LODs, FBX/glTF export, validation, engine smoke tests), sourcing, provenance, 2D sprites/atlases. Agents: [asset/API.md](asset/API.md); details: [asset/README.md](asset/README.md). |
| `audio/` | FFmpeg audio processing per profile (`sfx`, `ui`, `voice`, `music`, `music_loop`, `ambience`), provider plans/generation, validation, manifests. Agents: [audio/API.md](audio/API.md); details: [audio/README.md](audio/README.md). |
| `image/` | 2D PNG checks, fit (`trim`/`scale`/`pad`), sprite-sheet checks, consistency, handoff/import, LorEvolve export (Pillow, no Blender). Agents: [image/API.md](image/API.md); details: [image/README.md](image/README.md). |
| `common/` | Shared stdlib code: `report.py`, `providers.py`, `licences.py`/`licences.json`, `prices.py`/`prices.json`, `usage.py`, `economics.py`, `provenance.py`, `pincheck.py`. |
| `mods/` | Claude Desktop mods (`ai-toolkits` marketplace). |
| `scripts/` | `blender.sh` (machine-wide Blender lock) and `release.sh` (tag/version check & release). |

## Toolkit contract

Every toolkit (`asset/`, `audio/`, `image/`) provides:
- `API.md`: compact public API & CLI reference (**agents read this, not module source**).
- `README.md`: setup, pinning, workflows, verification scope.
- `cli.py`: prints one line (`PASS`, `WAIT: <reason>`, or `FAIL: <reason>`) and writes full JSON to `<toolkit>/out/<command>/report.json` (or `--report FILE`). Exit codes: `0` PASS/WAIT, `1` FAIL, `2` usage/unknown flag.
- `tests/` & `examples/`: single-command test suites run in CI.
- Releases: `<toolkit>-vX.Y.Z` tags (`bash scripts/release.sh <toolkit> <version>` after `--check`); `<toolkit>/__init__.py` `__version__` matches the newest `<toolkit>/CHANGELOG.md` entry.

## Shared provider & licence rules

- **Provider choice:** owner sets `asset_provider:` / `audio_provider:` / `image_provider:` (precedence: Issue > Milestone > `.ai/PROJECT.md`). No toolkit default or fallback; unset or failing providers exit 1.
- **Commercial licence gate (`common/licences.json`):** records per-route verdict (`allowed`, `refused`, `unknown`), source URL, and verification date; `owner_approved: YYYY-MM-DD` is the owner's extra yes, needed only for Lyria, which bills per call. A repo's `.ai/PROJECT.md` declares `commercial: true|false` (default `true`) and `licence_routes: <routes>`. In commercial projects, any route not `allowed` fails (`FAIL: licence: ...`) before calls, copies, or registry writes. Outside a project (tests/examples) or when `commercial: false`, nothing is blocked. Check via `<toolkit>/cli.py licence <provider> [--route R] [--project D]`.
- **State folder:** `${AI_TOOLKITS_STATE:-~/.ai-toolkits}` holds `blender.lock`, `usage.jsonl`, `balances.jsonl`, and owner-edited read-only configs (`allowances.json`, `plans.json`, `billing.json`).

## Pin a tag in a game

Pin a release tag (e.g. `asset-v0.11.0`, `audio-v0.2.0`, `image-v0.2.0`) or full commit SHA—never track a branch. Extract into an ignored folder and add to `sys.path`; exact commands are in each toolkit's `README.md` ("Pin a tag") and `ai-workflow/modules/blender.md`.

## Run tests

```bash
# Asset (Blender 5.2.3; set BLENDER_BIN if not on PATH)
export BLENDER_BIN="D:/Apps/Blender 5.2/blender.exe"   # Windows example
bash scripts/blender.sh asset/tests/run.py             # all (-k <pat> to filter)
python asset/cli.py engine smoke                       # local only (Unity/Unreal/Godot)

# Audio & common (needs ffmpeg/ffprobe on PATH; skips without)
python -m unittest discover -s audio/tests
python -m unittest discover -s common/tests

# Image (Pillow: python -m pip install -r image/requirements.txt)
python -m unittest discover -s image/tests

# Shell scripts (Git Bash)
bash scripts/blender_lock_test.sh
bash scripts/release_test.sh
```

CI runs `asset`, `audio`, `image`, `common`, and shell tests on Linux (`.github/workflows/*-toolkit.yml`).

## One Blender at a time

`scripts/blender.sh` acquires `${AI_TOOLKITS_STATE:-$HOME/.ai-toolkits}/blender.lock`. Concurrent runs wait up to `BLENDER_LOCK_WAIT` s (default `1800`), printing the holder, then exit `75`. Dead-PID locks are taken over; locks release on exit, error, and Ctrl+C.

## Claude mods

`.claude-plugin/marketplace.json` publishes `mods/` as the `ai-toolkits` marketplace:
```bash
claude plugin marketplace add luisfpires18/ai-toolkit
claude plugin install <name>@ai-toolkits
```
Update: push changes, then run `claude plugin marketplace update ai-toolkits`.
