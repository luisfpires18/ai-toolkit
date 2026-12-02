# Audio toolkit changelog

One entry per tag `audio-vX.Y.Z`, newest first. `audio.__version__` equals the newest entry; `scripts/release.sh` checks it. Tags are never moved, so a fix to an earlier tag ships in the next one.

## Unreleased

- Lyria music (AIT-035): route table `audio/lyria.json` (Gemini API, Vertex AI, Gemini app) with exact model ids, price source, quota, terms URL and check date 2026-12-02; Vertex Lyria 3 ids confirmed as `lyria-3-pro-preview` and `lyria-3-clip-preview` (prices.json keys `<model>@lyria/vertex-ai`, read by the new `route` argument of `common.prices.price`). `plan` on `lyria/gemini-app` writes a HANDOFF plan and prints `WAIT: handoff: ...`. New `generate <plan.json>` with the gated Lyria adapter: it calls only on a verified API route that is allowed and owner_approved, with authorized billing and an approved budget, else FAILs before any network call; results go through `import`, the ledger and provenance. All Lyria licences stay `unknown`, so Lyria generation stays disabled.
- `generate <plan.json> [--dest D] [--registry R]` runs the call a plan describes, on ElevenLabs only (AIT-034): `sfx` and `ambience` use the sound-effects endpoint (ambience needs `seconds`, 0.5 to 30; `loop: true` asks ElevenLabs for a loop, then cuts and checks the seam with the AIT-036 loop settings into the plan folder), `voice` uses text to speech with the job's `voice: {id, settings}` and model. It re-runs `plan` first, so only a READY plan inside an approved budget, on a commercially allowed route, inside the allowance, calls anything. One ledger line per call (estimate before, actual from the subscription balance drop after), then `import` copies the file with its provenance record and licence verdict. A 4xx/5xx or cut reply keeps no file and leaves the line unsettled. Key from `ELEVENLABS_API_KEY`. Job gains `voice` and `loop`; `plan.json` gains `job`.
- Audio prices, allowance and budget (AIT-033): `common/prices.json` holds verified ElevenLabs credit prices (TTS per character by model, sound effects, music), per-song USD for each Lyria API route, and the ElevenLabs and Google AI subscription tiers, each with source URL and check date (2026-12-02). `plan` FAILs with no `plan.json` when the call is unpriced, API-billed without the owner's `billing.json` authorization (`api billing not authorized`), past the owner's allowance (or no allowance set), or over the approved task or milestone budget (spend since its approved date). Job gains `seconds`; budget gains `usd` and `ref`. New `usage` command lists audio ledger lines per provider, category and operation with estimated and actual apart; `import --category` tags the ledger line, which now counts ElevenLabs credits. Nothing buys credits or allows overage.
- `plan <job.json>`: `audio_provider` per category (`music`, `sfx`, `voice`, `ambience`), resolved Issue > Milestone > `.ai/PROJECT.md` by the new shared `common/providers.py`, with no default and no fallback (`FAIL: no audio_provider for <category>`). Writes `plan.json` with provider, route, model, operation, estimate and the AIT-031 licence verdict; a licence refusal FAILs; without an owner-approved task or milestone budget it prints `WAIT:` and exits 0. Never calls a provider (AIT-032).
- `music_loop` profile: `process --length S` or `--bpm B --bars N` cuts a seamless loop with a 50 ms equal-power crossfade (or a zero-crossing seam) before loudness normalization, and writes `LOOPSTART`/`LOOPLENGTH` tags (AIT-036).
- `validate` with a loop profile checks the seam (`seam_step`, `seam_rms`, `seam_spectral`) and, with a length, `loop_length`; thresholds live in the profile's `loop` block (AIT-036). Other profiles are unchanged.
- `import --route` and the commercial licence check from `common/licences.json` before any copy; `licence` command; records keep `licence_check`, and `provenance` FAILs a stored route that is not allowed for a commercial project (AIT-031).

## 0.1.1 - 2026-12-01

- README "Pin a tag": extract all of `asset/`, not only `asset/source.py`, which imports other `asset/` modules; the old step gave an ImportError (AIT-043).
- `audio/tests/test_pin.py` and `image/tests/test_pin.py` build a copy from the README pin step and run `cli.py --help` (helper `common/pincheck.py`).

## 0.1.0 - 2026-11-30

- `cli.py process`: FFmpeg profiles `sfx`, `ui`, `voice`, `music`, `ambience` with two-pass loudness normalization; refuses to overwrite (AIT-012).
- `cli.py validate` and `manifest.json` with source hash, profile, FFmpeg version and measured loudness (AIT-012).
- `cli.py import` and `cli.py provenance`: owner-made and generated audio with `<name>.provenance.json` and an `assets.md` row; a missing licence exits 1 (AIT-013).
