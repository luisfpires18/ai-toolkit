# Audio toolkit API

One line per public name: `module.function(args) -> return: purpose`. Agents read this, not source. System Python (stdlib only) + `ffmpeg` and `ffprobe` on `PATH`. Never opens an audio device (writes files or `-f null -`).

## CLI (`audio/cli.py`)
Prints `PASS`, `WAIT: <reason>` (exit 0), or `FAIL: <first issue>` (exit 1); exit 2 on usage error; JSON report at `audio/out/<cmd>/report.json` or `--report F`.
- `process <file> --profile sfx|ui|voice|music|music_loop|ambience --out D [--length S | --bpm B --bars N [--beats-per-bar 4]] [--report F]` -> PASS | FAIL: writes `D/<stem>.<wav|ogg>`, updates `D/manifest.json`, validates. Refuses if output exists, equals input, or loop source < `length + crossfade`. Loop flags require a `loop` profile (omitted on `music_loop` loops whole source).
- `validate <file|folder> --profile P [--length S | --bpm B --bars N [--beats-per-bar 4]] [--report F]` -> PASS | FAIL: checks `<file>: <check>: <found>, <expected>` (`readable`, `format`, `codec`, `sample_rate`, `channels`, `duration`, `loudness`, `true_peak`, `leading_silence`, `trailing_silence`; `loop` adds `seam_step`, `seam_rms`, `seam_spectral`, `seam`, and `loop_length` with length).
- `import <file> --source S --licence L [--dest D=audio] [--registry assets.md] [--tool T] [--model M] [--prompt P] [--voice-id V] [--characters N] [--route R] [--credits N] [--category C] [--issue I] [--report F]` -> PASS | FAIL: copies file to `D/<name>`, writes `D/<name>.provenance.json` + `assets.md` row. Rejects empty/`unknown` source or licence, missing file, conflicting target, or disallowed commercial route. `--source elevenlabs` with `--characters N` or `--credits N` logs `actual=N` credits to `${AI_TOOLKITS_STATE}` ledger. Never calls generation APIs.
- `licence <provider> [--route R] [--project D=.] [--report F]` -> PASS | FAIL: commercial licence verdict for project from `D` (`common/licences.py`).
- `plan <job.json> [--report F]` -> PASS | `WAIT: <reason>` (exit 0) | FAIL: resolves `audio_provider` per category (Issue > Milestone > `.ai/PROJECT.md`, no default/fallback), checks operation, commercial licence, price, API billing auth, allowance, and budget; writes `<out>/plan.json` (`{name, job, category, provider, provider_from, route, model, operation, prompt, estimate, budget, licence, status READY|WAIT|HANDOFF, wait}`). `lyria/gemini-app` -> `HANDOFF` (`estimate=null`, `WAIT: handoff: ...`). Missing budget -> `WAIT`. Any FAIL (`no audio_provider`, missing op, `licence:`, `unpriced:`, `api billing not authorized:`, allowance, `over budget:`, bad job) writes no `plan.json`. Never calls providers.
  - Job JSON: `{name, category: music|sfx|voice|ambience, prompt?, model?, seconds?, route?, voice?: {id, settings?}, loop?: bool, issue?: {audio_provider?, budget?}, milestone?: {audio_provider?, budget?}, out?: dir (default <job dir>/<name>)}`; budget `{approved: YYYY-MM-DD, credits?|eur?|usd?: N (>0), ref?: issue}`.
- `generate <plan.json> [--dest D=audio] [--registry assets.md] [--report F]` -> PASS | FAIL: re-runs `plan` (WAIT/HANDOFF -> FAIL `not ready, nothing generated: ...`), then runs `generate.ADAPTERS[provider]` (ElevenLabs or Lyria; no fallback). ElevenLabs needs `ELEVENLABS_API_KEY`, validates job (`voice` needs `voice.id`, `ambience` needs `seconds` 0.5-30, `loop` ambience-only + FFmpeg), refuses existing `D/<name>.mp3`, calls `/v1/sound-generation` or `/v1/text-to-speech/<id>` (MP3 44.1 kHz), logs estimate & settles actual drop via `/v1/user/subscription`, imports with provenance (`loop: true` also writes seam-cut `<out>/<name>.ogg` + `manifest.json`). Errors leave no file and `actual=null`.
- `produce <job.json> [--dest D=audio] [--registry assets.md] [--report F]` -> PASS | `WAIT: <reason>` (exit 0) | FAIL: runs `plan -> generate -> import -> process -> validate -> provenance` (`report.json` at `<out>/report.json` with `status`, `wait`, `stages`, `evidence: {plan, file, provenance, output, manifest}`). Job = `plan` job + optional `"input": {"file", "source", "licence", "route"?}` (skips `plan`/`generate`, zero spend). Checks FFmpeg first. `"loop": true` uses `music_loop` for music, loop seam for ambience (sfx/voice FAIL; ElevenLabs ambience loops cut in `generate`).
- `usage [--report F]` -> prints `<provider> <category> <operation>: estimated N <unit> | actual N <unit> [(n unsettled)] (this machine)` for `elevenlabs` and `lyria`, then `PASS`.
- `provenance [folder=audio] [--report F]` -> PASS | FAIL: checks every audio file under `folder` has `<name>.provenance.json` with a licence and allowed commercial route.

## plan, produce, generate & spend
- `plan.plan(job_path) -> (issues, report, wait | None)`; `plan.load_job(path) -> dict` (ValueError on bad job).
- `plan.OPERATIONS`: `{elevenlabs: {sfx|ambience: sound_effects, voice: text_to_speech, music: music}, lyria: {music: music}}`.
- `produce.produce(job_path, dest, registry) -> report`; `produce.profile(job) -> (name, profile)`.
- `generate.generate(plan_path, dest, registry) -> (issues, report)`; `generate.ADAPTERS`: `{provider: fn(job, ready_plan, dest, registry, env=None)}`; `elevenlabs.request(job) -> (url, body)`.
- `spend.estimate(provider, operation, job) -> (priced, None) | (None, "unpriced: ...")`; `spend.refusal(provider, priced, budget=None, env=None) -> reason | None`; `spend.spent(provider, budget, env=None)`.
- `common.prices.price(provider, operation, model=None, route=None)` -> entry + `cost`, `unit` (`<model>@<route>` for multi-route models); `tiers()`; `api_authorized(route, env=None) -> date | None` (`billing.json`); `common.usage.breakdown(providers, env=None) -> [str]`.
- `common.providers.resolve(key, category, categories, issue=None, milestone=None, start=".") -> (provider, where)`; `project_value(key, start)`.

## lyria
- `audio/lyria.json`: `{routes: {route: {execution: api|handoff, billing, credentials, endpoint, models, price, price_source, quota, quota_source, terms, docs, verified, note}}}` (`lyria/gemini-api`, `lyria/vertex-ai`, `lyria/gemini-app`).
- `lyria.routes() -> dict`; `lyria.handoff(provider, route) -> WAIT | None`; `lyria.gate(route, model, licence, env) -> reason | None` (always requires `api` route, valid model, `allowed` + `owner_approved` in `common/licences.json`, and env creds: `GEMINI_API_KEY`, or `GOOGLE_CLOUD_PROJECT` + `GOOGLE_CLOUD_ACCESS_TOKEN`).
- `lyria.generate(job, ready, dest, registry, env=None) -> (issues, report)`: Gemini API `/v1beta/interactions` (`Api-Revision: 2026-05-20`), Vertex Lyria 3 `/locations/global/interactions`, Vertex `lyria-002` `:predict`. Logs USD ledger line (1 song), settles at list price, imports `D/<name>.mp3` (`.wav` for `lyria-002`) with provenance; failure leaves no file and unsettled ledger line.

## provenance
- `provenance.import_audio(file, source, licence, dest, registry, details, env=None, route=None) -> (issues, result)`: licence-checked copy + `<file>.provenance.json` (`licence_check`) + `assets.md` row.
- `provenance.check(folder) -> [issue]`: flags audio files lacking a record/licence or whose `licence_check.route` is disallowed in a commercial project.
- `provenance.record_path(file) -> Path`: `<file>.provenance.json`.

## measure
- `measure.profiles() -> {name: profile}` (`audio/profiles.json`); `measure.missing_tools() -> [str]`; `measure.run(cmd) -> str` (no stdin; raises `RuntimeError`); `measure.ffmpeg_version() -> str`.
- `measure.probe(path) -> {format, codec, sample_rate, channels, duration}`.
- `measure.loudness(path, threshold_db=-60, facts=None) -> {integrated_lufs, true_peak_dbtp, lra, thresh, offset, leading_silence, trailing_silence}` (clips < 3 s looped to 3 s).
- `measure.check(path, profile, length=None) -> (issues, facts)` (`loop` profiles add `loop.check`); `measure.audio_files(target) -> [Path]`.

## loop
- `loop.length(seconds=None, bpm=None, bars=None, beats=4) -> float | None`.
- `loop.cut(path, settings, seconds, rate, channels) -> (graph, samples, reason)`.
- `loop.seam(path, facts) -> {seam_step_ratio, seam_rms_db, seam_spectral}` (2 x 2048 samples each side).
- `loop.check(path, settings, facts, expected=None) -> [issue]` (adds seam measures to `facts`).
- `loop.samples(path) -> int`; `loop.pcm(path, channels, trim="", tail=None) -> [[float]]`.

## process
- `process.process(source, name, profile, out, length=None) -> (issues, report)`: refusal -> shape -> loop cut -> 2-pass loudnorm -> encode -> validate -> manifest.
- `process.shape(profile) -> str`; `process.second_pass(profile, measured) -> str`; `process.target(source, out, profile) -> Path`; `process.refusal(source, output) -> str | None`; `process.record(output, entry) -> Path`; `process.sha256(path) -> str`.

## manifest.json & profiles.json
- `manifest.json`: `{"schema": 1, "files": {"<name>": {source, source_sha256, sha256, profile, settings, ffmpeg, filter, normalization, pass1, measured, loop?}}}`.
- `profiles.json`: `{loudness, true_peak, tolerance, sample_rate, channels, format, codec, encode, trim_silence, silence_threshold_db, max_leading_silence, max_trailing_silence, fade_in, fade_out, min_duration, max_duration, why, loop?: {seam, crossfade, metadata, length_tolerance, max_seam_step_ratio, max_seam_rms_db, max_seam_spectral}}`.
