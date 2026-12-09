---
name: audio
description: Generate, import, process, validate and record game audio (music, SFX, voice, ambience) with the audio toolkit. Use when a task adds or changes a sound file, calls an audio provider (ElevenLabs, Lyria), or checks loudness, loops or formats.
---

# Audio toolkit

Run every command from the game repo root. `CLI` below is `python "${CLAUDE_SKILL_DIR}/../../audio/cli.py"`. Needs `ffmpeg` and `ffprobe` on PATH. Options: `audio/README.md` and `API.md` in the same folder.

Every command prints one line, `PASS`, `FAIL: <reason>` or `WAIT: <reason>`, and writes a report.

## Provider
`audio_provider:` per category (`music`, `sfx`, `voice`, `ambience`): one name (`elevenlabs`) or a map (`{music: lyria, sfx: elevenlabs}`). Precedence per category: issue, then milestone, then the repo's `CLAUDE.md`; copy the value into the job's `issue` or `milestone` block. Never pick or switch a provider. `FAIL: no audio_provider for <category>`: comment the question on the issue, label it `needs-human`, stop.

## Licence and spend
- **Commercial use:** `CLI licence <provider> [--route R]`. A commercial project blocks generation and import unless the route is `allowed` in `common/licences.json`.
- **Budget:** the owner sets `{"approved": "YYYY-MM-DD", "credits": N}` (or `"eur": N`) on the issue or milestone; copy it into the job. No budget: the command prints `WAIT:` and makes no call.
- **Allowances and billing:** `allowances.json` and `billing.json` in `${AI_TOOLKITS_STATE:-~/.ai-toolkits}` are the owner's; never write them.
- Never buy credits, enable overage, start trials or change plans. On `FAIL` (`over budget`, `unpriced`, allowance): stop and tell the owner. Spend so far: `CLI usage`.

## Produce, import, process
0. **Reuse first:** `CLI find <words> --owner <github owner>` lists matching sound files in all the owner's game repos. Sounds may be shared across games: copy one with its provenance record rather than generate it.
1. **Produce:** write `job.json` (`name`, `category`, `prompt`, `model`, `issue`, `milestone`, optional `"loop": true`), run `CLI produce <job.json> --dest <dir> --registry assets.md`. It plans, generates, imports, processes, validates and records. Step by step: `CLI plan <job.json>`, then `CLI generate <plan.json> --dest <dir>`.
2. **Import:** a consumer route prints `WAIT: handoff: ...`: comment it on the issue, label it `needs-human`, stop. Once the owner supplied the file: `CLI import <file> --source <provider> --licence "<terms>" [--route R] --dest <dir> --registry assets.md`. Put the file in `job.json` as `"input": {"file": "...", "source": "...", "licence": "...", "route": "..."}` and rerun `produce` (no generation, no spend).
3. **Process and verify:**
   - `CLI process <file> --profile <sfx|ui|voice|music|music_loop|ambience> --out <dir>` (never changes the original; `music_loop` takes `--bpm`, `--bars`).
   - `CLI validate <file|dir> --profile <profile>` (loudness, peak, duration, rate, channels, format, silence).
   - `CLI provenance <dir>` before review; it fails on an unrecorded file or a disallowed route.
