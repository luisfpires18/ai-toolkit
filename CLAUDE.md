# Project entry point

ai-toolkit: asset, audio, image, and media production toolkits plus Claude Desktop mods (`mods/`) for `luisfpires18` repos. Stack: Python 3.13 (stdlib, Pillow), Blender 5.2.3 `bpy`, FFmpeg, Bash scripts. Integration branch: `master`.

## Working from an Issue
Read acceptance criteria and verification commands first. Finish only when every box passes; report any unchecked box with its reason.

## Repository rules
- This repo owns asset, audio, image, and media production. Workflow rules (orchestration, routing, delegation, context caps, reviews) change in `luisfpires18/ai-workflow`, never here.
- Agents read each toolkit's `API.md`, not module source, unless the task changes that toolkit.
- Consumers pin release tags (`<toolkit>-vX.Y.Z`). Bump `__version__` and `CHANGELOG.md` together and release with `scripts/release.sh`.
- Keep these names stable: the `ai-toolkits` plugin marketplace name, the `AI_TOOLKITS_STATE` / `~/.ai-toolkits` state folder, and provider idempotency-key prefixes.
- Never make paid provider calls without the owner's billing and licence approval (`README.md` "Shared provider & licence rules").
- Do not touch `*/out/` (generated) or `mods/**/.claude/`.
- `common/` holds shared code: report, providers, licences, prices, usage, economics, provenance, pincheck.
- Keep toolkit changes compatible with the consumer contracts of `asset`, `audio` and `image`.
- Issue titles: `[AIT-NNN] <outcome>`.

## Commands
- Asset tests: `bash scripts/blender.sh asset/tests/run.py` (`-k <pat>` to filter; set `BLENDER_BIN`).
- Audio tests: `python -m unittest discover -s audio/tests` (needs FFmpeg).
- Image tests: `python -m unittest discover -s image/tests` (needs `image/requirements.txt`).
- Common tests: `python -m unittest discover -s common/tests`.
- Pre-push gate: `.ai/checks.sh` (run by `scripts/gate.py`).
- Full check: all CI workflows in `.github/workflows/` (asset, audio, image), plus `bash scripts/blender_lock_test.sh` and `bash scripts/release_test.sh`.
- Milestone checks: `python asset/cli.py engine smoke` (local only, Unity/Unreal/Godot).

## Tool preconditions
- One Blender per machine: `scripts/blender.sh` holds the lock at `${AI_TOOLKITS_STATE:-~/.ai-toolkits}/blender.lock`.
- Blender script work goes through `scripts/blender.sh`.

## Documentation
- `README.md`: repo map, toolkit contract, provider and licence rules
- `asset/API.md`, `audio/API.md`, `image/API.md`: agent-facing API references
- `asset/README.md`, `audio/README.md`, `image/README.md`: setup, pinning, workflows
