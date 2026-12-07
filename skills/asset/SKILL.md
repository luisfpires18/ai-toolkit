---
name: asset
description: Source, generate, process, rig, animate and validate 3D game assets (models, LODs, rigs, animation clips, sprites rendered from 3D, atlases) with the asset toolkit and headless Blender. Use when a task adds or changes a 3D model, a rig, an animation, a sprite sheet or an atlas, or calls a 3D provider (Meshy, Tripo, Poly Haven).
---

# Asset toolkit

Run every command from the game repo root. Options: `${CLAUDE_SKILL_DIR}/../../asset/README.md` and `API.md`; read those, not the module source.

- `CLI` below is `python "${CLAUDE_SKILL_DIR}/../../asset/cli.py"`.
- `BLENDER` below is `bash "${CLAUDE_SKILL_DIR}/../../scripts/blender.sh" "${CLAUDE_SKILL_DIR}/../../asset/cli.py"`: headless Blender, one run per machine (waits `BLENDER_LOCK_WAIT`, default 1800 s, else exit 75). Blender not found: set `BLENDER_BIN`. Never ask the owner to start Blender.

Every command prints one line, `PASS`, `FAIL: <reason>` or `WAIT: <reason>`, and writes a report. 2D pictures: the `image` skill. Sound: the `audio` skill.

## Provider and budget
- **Provider (`asset_provider:`):** `meshy`, `tripo` or `polyhaven` (CC0). Precedence: issue, then milestone, then the repo's `CLAUDE.md`. Never switch or fall back. Unset or failing: comment the question on the issue, label it `needs-human`, stop.
- **Paid calls:** run `CLI usage`, check the remaining balance with the provider's free tool, and state the call cost first. Never buy credits, start trials or change plans. Short of credits: stop and tell the owner.

## Source a model
`CLI source <name> --prompt "<text>"` uses the configured provider (`--provider` only if the task names one) and updates `assets.md`.
- It asks before spending credits. Rerun with `--yes` only after the owner approved the spend.
- Not CC0: never download. Give the owner the link, then record with `source <name> --record "<source>" --licence <licence>`. Never use an unknown licence.
- Add `--blender` only to adjust scale, origin, triangles, UVs, LODs or rig.

## Produce one 3D asset
1. **Reference:** `CLI reference record <image> --entry <id> --image-id <id> --pose tpose|stance|none` writes `reference.json`. Rigged classes need `tpose` unless the provider has a native pose mode.
2. **Plan:** write `job.json` (name, class, reference, optional provider and overrides) and run `BLENDER produce <job.json>`. Without `input` it stops with `WAIT:` (exit 0) and writes `plan.json` with the call and its cost.
3. **Generate and process:** after the owner approves, run the `plan.json` call, download the model, add `input` to `job.json`, rerun `produce`. It corrects, normalizes, unwraps, grades the palette, builds LODs, rigs, checks animation, exports and writes evidence.

Other commands: `profile <provider> <class>`, `correct`, `palette`, `licence`, `engine`.

## Animations, rigs and atlases
- **3D clips:** only sources marked `"yes"` in `asset/docs/animation-sources.md`; `"unclear"` and `"no"` wait for the owner. Follow `asset/contracts/rigs/`. Check with `BLENDER animation-check <model> --type humanoid|quadruped`.
- **2D sprites from 3D:** `BLENDER sprite <model> --angles 8 --anims idle walk`, check with `CLI sprite-check <png> --frame WxH`, pack with `CLI atlas <sheets...> --engine godot|rpgmaker|unity --out <dir>`.

## Model standards
- Metres, real sizes, transforms applied, origin at the base, `-Y` forward, `+Z` up.
- Silhouette first: block out, render at gameplay pixel size, fix proportions before detail.
- Quads on deforming meshes; no non-manifold edges, loose vertices or doubles; outward normals.
- Unwrap every mesh; Principled BSDF with image textures only.
- Generated meshes go through `produce` or `correct`, never through per-game scripts.

## Validate and record
1. `BLENDER validate <manifest.json>`, then `CLI provenance` (exit 1 on a missing `assets.md` row).
2. Export, check in the engine, attach renders to the PR. The owner judges the look.
3. Root `assets.md`, one row per asset:
```
| Name | Source | Processing | Licence | Issue |
| Tree_Oak | MeshyAI | - | Meshy terms | #123 |
```
