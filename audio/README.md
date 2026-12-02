# Audio toolkit

FFmpeg audio processing per category profile, provider planning/generation, validation, provenance, and `manifest.json`. Never plays sound or alters originals. System Python (stdlib only) + `ffmpeg` and `ffprobe` on `PATH` (tested with FFmpeg 8.1). **Agents read [API.md](API.md), not module source.**

## Commands

```bash
python audio/cli.py process raw/hit.wav --profile sfx --out game/Assets/Audio/sfx
python audio/cli.py validate game/Assets/Audio/sfx --profile sfx
python audio/cli.py process raw/theme.wav --profile music_loop --bpm 120 --bars 8 --out game/Assets/Audio/music
python audio/cli.py validate game/Assets/Audio/music/theme.ogg --profile music_loop --bpm 120 --bars 8
python audio/cli.py import raw/line.wav --source elevenlabs --licence "ElevenLabs Starter, commercial" --voice-id V --characters 120 --dest game/Assets/Audio/voice --registry game/assets.md
python audio/cli.py provenance game/Assets/Audio
python audio/cli.py plan jobs/sword_hit.json
python audio/cli.py generate jobs/sword_hit/plan.json --dest Assets/Audio
python audio/cli.py produce jobs/sword_hit.json --dest Assets/Audio --registry assets.md
python audio/cli.py usage
python audio/cli.py licence elevenlabs --project game
python audio/examples/tones.py
```

Example `job.json`:
```json
{"name": "sword_hit", "category": "sfx", "prompt": "short metal sword hit", "model": "eleven_text_to_sound_v2",
 "issue": {"budget": {"approved": "2026-12-01", "credits": 5000}},
 "milestone": {"audio_provider": {"music": "lyria"}}}
```

## Provider, licence, spend & pipelines

- **Provider (`audio_provider:`):** resolved per category (`music`, `sfx`, `voice`, `ambience`) via Issue > Milestone > `.ai/PROJECT.md` (single name or `{category: name}`). No default or fallback (`FAIL: no audio_provider for <category>`).
- **Commercial licence gate:** enforced before `plan`, `generate`, `import`, `produce`, and re-checked by `provenance` on stored `licence_check` records (see root `README.md` & `common/licences.json`). Check with `licence <provider> [--route R]`.
- **Pricing, allowance & budget:** `plan` prices calls from `common/prices.json` (source URL + check date; unpriced operations FAIL). Subscription allowances live in owner-edited `allowances.json` (e.g. `{"elevenlabs": 121000}`); missing/exceeded allowance FAILs. API billing (Lyria API routes) stays off until authorized in `${AI_TOOLKITS_STATE:-~/.ai-toolkits}/billing.json`. Inside an owner-approved task/milestone budget (`{"approved": "YYYY-MM-DD", "credits"|"eur"|"usd": N, "ref"?: issue}`), spend since `approved` + call must fit (else `FAIL: over budget: ...`). Without a budget, `plan`/`produce` print `WAIT:` (exit 0, no call). Never buys credits, enables overage, or changes plans.
- **ElevenLabs (`generate`):** runs READY plans via `ELEVENLABS_API_KEY`: `sfx`/`ambience` (sound-effects endpoint; ambience requires `seconds` 0.5-30; `"loop": true` cuts seam), `voice` (TTS with `voice: {id, settings}`). Re-runs `plan` first, logs estimate & actual balance drop to ledger, and imports with provenance. Errors leave no file and no actual spend. Music and voice cloning are not in the ElevenLabs adapter.
- **Lyria (`audio/lyria.json`):** route table verified `2026-12-02` (`lyria/gemini-api`, `lyria/vertex-ai`, `lyria/gemini-app`). `lyria/gemini-app` is handoff-only (`WAIT: handoff: ...` -> owner downloads -> `import --source lyria --route lyria/gemini-app`). API routes stay disabled until `common/licences.json` marks them `allowed` + `owner_approved` AND `billing.json` authorizes billing. Consumer plans never count as API usage.
- **Produce:** `produce <job.json> --dest D --registry assets.md` runs `plan -> generate -> import -> process -> validate -> provenance` and writes `<out>/report.json`. Supplying `"input": {"file", "source", "licence", "route"?}` skips `plan`/`generate` (zero spend) for manual/handoff files.
- **Import & process safety:** `process` refuses to overwrite existing files or modify inputs. `import` copies external files (Flow Music is import-only), writes `<name>.provenance.json` + `assets.md` row, and rejects empty/`unknown` licences. `usage` prints local estimated vs actual spend per provider, category, and operation.

## Pin a tag

Pin a tag (e.g. `audio-v0.2.0`) or full commit SHA—never track a branch. Extracts `audio/`, `common/`, and `asset/` (`import` uses `asset/source.py`; no Blender needed).

1. Commit the ref in `Tools/audio-toolkit.ref` and ignore `Tools/.audio-toolkit/`.
2. Fetch once per clone and after pin updates (Git Bash):
   ```bash
   ref=$(cat Tools/audio-toolkit.ref); dest=Tools/.audio-toolkit
   rm -rf "$dest" && mkdir -p "$dest"
   gh api "repos/luisfpires18/ai-toolkits/tarball/$ref" | tar -xz -C "$dest" --strip-components=1 --wildcards '*/audio/*' '*/common/*' '*/asset/*'
   ```
3. Run: `python Tools/.audio-toolkit/audio/cli.py process raw/hit.wav --profile sfx --out Assets/Audio/sfx`.

## Profiles (`audio/profiles.json`)

| Profile | Loudness (±1 LU) | Peak | Rate | Ch | Format | Trim | Fades (in/out) | Duration |
|---|---|---|---|---|---|---|---|---|
| `sfx` | -16 LUFS | -1 dBTP | 48 kHz | mono | WAV 16-bit | yes | 5 / 20 ms | 0.05-10 s |
| `ui` | -18 LUFS | -1 dBTP | 48 kHz | mono | WAV 16-bit | yes | 2 / 10 ms | 0.02-3 s |
| `voice` | -16 LUFS | -1 dBTP | 48 kHz | mono | WAV 16-bit | yes | 10 / 50 ms | 0.3-60 s |
| `music` | -18 LUFS | -1 dBTP | 48 kHz | stereo | Ogg q6 | no | none | 10-900 s |
| `music_loop` | -18 LUFS | -1 dBTP | 48 kHz | stereo | Ogg q6 | no | none | 1-900 s |
| `ambience` | -23 LUFS | -1 dBTP | 48 kHz | stereo | Ogg q6 | no | none | 5-900 s |

48 kHz matches engine mix rates; short sounds are mono WAV (3D placement, zero decode delay); long streams are stereo Ogg Vorbis (no trim/fade so loop points hold).

**Pipeline:** (1) resample, set channels, trim silence below `-60 dBFS`, fade -> (2) `loudnorm` pass 1 measure (clips < 3 s looped to 3 s for 400 ms blocks) -> (3) `loudnorm` pass 2 linear (falls back to dynamic if peak exceeds limit; recorded in `manifest.json`) + encode -> (4) re-measure and validate.

## Music loops (`music_loop`)

Specify length via `--length S` or `--bpm B --bars N [--beats-per-bar 4]` (omit to loop whole source). Source must be >= `length + crossfade` (50 ms).
- **Seams:** default 50 ms equal-power crossfade mixing tail past `length` into loop start before loudness normalization; optional `"seam": "zero_crossing"` shifts edges to rising zero crossings. Writes Vorbis `LOOPSTART=0` / `LOOPLENGTH=<samples>` unless `"metadata": false`.
- **Loop checks (`validate`):** `seam_step` (<= 2.0x neighbour max step over 2048 samples / 43 ms), `seam_rms` (<= 3 dB above neighbour window delta, channel mean), `seam_spectral` (<= 0.25 octave-band cosine diff delta, channel mean), `loop_length` (<= 5 ms when length given). Note: single-channel clicks are caught by `seam_step` only.

## Tests

```bash
python -m unittest discover -s audio/tests
```
Generates test tones via FFmpeg `lavfi`; skips cleanly if FFmpeg is missing.
