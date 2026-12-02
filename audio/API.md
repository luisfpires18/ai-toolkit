# Audio toolkit API

One line per public name: `module.function(args) -> return: purpose`. Read this, not the source. System Python, stdlib only; needs `ffmpeg` and `ffprobe` on `PATH`. Nothing opens an audio device: every FFmpeg call writes a file or `-f null -`.

## CLI (`audio/cli.py`)
Prints one line, `PASS` or `FAIL: <first issue>`, writes the JSON report (default `audio/out/<command>/report.json`, or `--report F`). Exit 0 PASS, 1 FAIL, 2 usage error.
- `process <file> --profile sfx|ui|voice|music|music_loop|ambience --out D [--length S | --bpm B --bars N [--beats-per-bar 4]] [--report F]` -> PASS | FAIL: writes `D/<stem>.<wav|ogg>`, records it in `D/manifest.json`, then checks it like `validate`. Refuses (exit 1, nothing written) when the output exists or would be the input, or when a loop source is shorter than length + crossfade. The loop options need a profile with a `loop` block; without them `music_loop` loops the whole source.
- `validate <file|folder> --profile P [--length S | --bpm B --bars N [--beats-per-bar 4]] [--report F]` -> PASS | FAIL: checks one file, or every audio file under a folder. Each issue reads `<file>: <check>: <found>, <expected>`; checks are `readable`, `format`, `codec`, `sample_rate`, `channels`, `duration`, `loudness`, `true_peak`, `leading_silence`, `trailing_silence`; a `loop` profile adds `seam_step`, `seam_rms`, `seam_spectral`, `seam` (unreadable seam) and, with a length, `loop_length`.
- `import <file> --source S --licence L [--dest D=audio] [--registry assets.md] [--tool T] [--model M] [--prompt P] [--voice-id V] [--characters N] [--route R] [--credits N] [--category C] [--issue I] [--report F]` -> PASS | FAIL: copies (never moves) a file made elsewhere to `D/<name>`, writes `D/<name>.provenance.json` (source, tool/model, prompt/voice id, characters/credits, licence, date, issue, sha256) and the `assets.md` row. An empty or `unknown` source or licence, a missing file, or a different file already at the target exits 1 with nothing copied. `--source elevenlabs --characters N` (or `--credits N`) also adds one ledger line of N credits (`actual` N; operation and category from `--category`) at `${AI_TOOLKITS_STATE}`. Never calls a generation API; Flow Music is import-only and Lyria generates only through `generate`.
- `licence <provider> [--route R] [--project D=.] [--report F]` -> PASS | FAIL: licence: ...: may this route be used for the project found from D (`common/licences.py`).
- `plan <job.json> [--report F]` -> PASS | `WAIT: <reason>` (exit 0) | FAIL: resolves `audio_provider` for the job's category (Issue > Milestone > `.ai/PROJECT.md`, no default, no fallback), checks the provider has the category's operation and the commercial licence, prices the call and checks API billing, allowance and budget, then writes `<out>/plan.json` `{name, job, category, provider, provider_from, route, model, operation, prompt, estimate, budget, licence, status READY|WAIT|HANDOFF, wait}`. An app-only route (`lyria/gemini-app`) is not priced: status HANDOFF, estimate null, and `WAIT: handoff: ...` names the manual steps and the `import` command. FAIL (`no audio_provider for <category>`, `<provider> has no <category> operation`, `licence: ...`, `unpriced: ...`, `api billing not authorized: <route> ...`, `no <provider> allowance set ...`, `<provider> allowance N credits: ...`, `over budget: ...`, bad job) writes no plan.json. `estimate` is the price entry plus `count` and `total` (credits or usd). No approved task or milestone budget: WAIT. Never calls a provider. Job: `{name, category: music|sfx|voice|ambience, prompt? (the spoken text for voice), model?, seconds?, route?, issue?: {audio_provider?, budget?}, milestone?: {audio_provider?, budget?}, out? (default <job dir>/<name>)}`; `audio_provider` is a name or `{category: name}`; budget `{approved: YYYY-MM-DD, credits?: N, eur?: N, usd?: N, ref?: issue}` with a positive amount.
- `generate <plan.json> [--dest D=audio] [--registry assets.md] [--report F]` -> PASS | FAIL: runs `plan` again on the plan's `job`; only a READY plan calls its provider's adapter (`generate.ADAPTERS`), then imports the file with provenance and one ledger line. WAIT or HANDOFF: `FAIL: not ready, nothing generated: ...`. Paid: needs the owner's licence approval, API billing and an approved budget.
- `usage [--report F]` -> lines `<provider> <category> <operation>: estimated N <unit> | actual N <unit> [(n unsettled)] (this machine)` for elevenlabs and lyria ledger lines, then PASS.
- `provenance [folder=audio] [--report F]` -> PASS | FAIL: every audio file under the folder needs a `<name>.provenance.json` with a licence.

## plan
- `plan.plan(job_path) -> (issues, report, wait reason | None)`: the command above; `plan.load_job(path) -> dict` (ValueError on a bad job).
- `plan.OPERATIONS`: `{provider: {category: operation}}`: elevenlabs sfx/ambience `sound_effects`, voice `text_to_speech`, music `music`; lyria music `music`.
- `spend.estimate(provider, operation, job) -> (price + count + total, None) | (None, "unpriced: ...")`; `spend.refusal(provider, priced, budget=None, env=None) -> reason | None` (API billing, allowance, budget); `spend.spent(provider, budget, env=None)` (ledger spend since the approved date).
- `common.prices.price(provider, operation, model=None, route=None)` -> entry + `cost`, `unit` (credits | usd); a model on two routes reads `<model>@<route>` for its second route; `common.prices.tiers()`; `common.prices.api_authorized(route, env=None) -> date | None` from the owner's `billing.json`; `common.usage.breakdown(providers, env=None)` -> usage lines.
- `common.providers.resolve(key, category, categories, issue=None, milestone=None, start=".") -> (provider, "issue" | "milestone" | PROJECT.md path)`: ValueError `no <key> for <category>`. `common.providers.project_value(key, start)` reads the `<key>:` line of the nearest `.ai/PROJECT.md`.

## lyria
- `audio/lyria.json` `{routes: {route: {execution: api|handoff, billing, credentials, endpoint, models: {id: {stage, length, output}}, price, price_source, quota, quota_source, terms, docs, verified, note}}}`: `lyria/gemini-api`, `lyria/vertex-ai`, `lyria/gemini-app` (handoff only), checked against official docs on `verified`.
- `lyria.routes() -> {route: entry}`; `lyria.handoff(provider, route) -> WAIT reason | None`; `lyria.gate(route, model, licence, env) -> reason | None`: FAIL before any network call when the route is not an `api` route in lyria.json, the model is not one of its ids, the route is not `allowed` and owner_approved in `common/licences.json` (always, not only in a project), or a credential is unset (`GEMINI_API_KEY`; `GOOGLE_CLOUD_PROJECT` and `GOOGLE_CLOUD_ACCESS_TOKEN` for Vertex).
- `lyria.generate(job, ready, dest, registry, env=None) -> (issues, report)`: the adapter. Gemini API: `POST .../v1beta/interactions` `{model, input: prompt}` with `Api-Revision: 2026-05-20`; Vertex Lyria 3: `POST .../locations/global/interactions`; Vertex `lyria-002`: `:predict`. Logs the ledger line (usd, `units` 1 song) before the call, settles `actual` at the list price, writes `D/<name>.mp3` (or `.wav` for lyria-002) through `provenance.import_audio` with model, prompt, route, lyrics, `usd_estimated`, `usd_actual`, `ledger_id`. A failed call keeps no file and leaves the ledger line unsettled.

## provenance
- `provenance.import_audio(file, source, licence, dest, registry, details, env=None, route=None) -> (issues, result)`: the import above; `--route` / route picks the `common/licences.json` route. In a commercial project a route that is not allowed returns `licence: ...` and copies nothing. The record gains `licence_check`.
- `provenance.check(folder)` also FAILs records whose `licence_check.route` is not allowed for a commercial project.
- `provenance.check(folder) -> [issue]`: files without a record or licence.
- `provenance.record_path(file) -> Path`: `<file>.provenance.json`.

## measure
- `measure.profiles() -> {name: profile}`: `audio/profiles.json`.
- `measure.missing_tools() -> [str]`: `ffmpeg` / `ffprobe` not on `PATH`.
- `measure.run(command) -> str`: run an FFmpeg program with no stdin; stdout + stderr; raises `RuntimeError` on failure.
- `measure.ffmpeg_version() -> str`: first line of `ffmpeg -version`.
- `measure.probe(path) -> {format, codec, sample_rate, channels, duration}`: ffprobe, first audio stream.
- `measure.loudness(path, threshold_db=-60, facts=None) -> {integrated_lufs, true_peak_dbtp, lra, thresh, offset, leading_silence, trailing_silence}`: loudnorm and silencedetect in one pass. Clips under 3 s are measured looped to 3 s.
- `measure.check(path, profile, length=None) -> (issues, facts)`: every check above against one profile; a `loop` profile adds `loop.check`.
- `measure.audio_files(target) -> [Path]`: the file, or the audio files under a folder, sorted.

## loop
- `loop.length(seconds=None, bpm=None, bars=None, beats=4) -> float | None`: loop length from seconds or tempo and bars.
- `loop.cut(path, settings, seconds, rate, channels) -> (graph, samples, reason)`: filter graph `[0:a]`..`[o]` that cuts the loop from a WAV with a crossfade or zero-crossing seam; `reason` set (graph None) when it cannot.
- `loop.seam(path, facts) -> {seam_step_ratio, seam_rms_db, seam_spectral}`: seam measures from 2 x 2048 samples each side.
- `loop.check(path, settings, facts, expected=None) -> [issue]`: seam issues and `loop_length`; adds the measures to `facts`.
- `loop.samples(path) -> int`, `loop.pcm(path, channels, trim="", tail=None) -> [[float]]`: exact sample count; decoded float samples per channel.

## process
- `process.process(source, name, profile, out, length=None) -> (issues, report)`: refusal check, shape, loop cut (`loop` profiles), loudnorm pass 1 (measure) and pass 2 (linear), encode, check, manifest entry.
- `process.shape(profile) -> str`: filter chain before loudness: `aresample`, `aformat`, `silenceremove`, `afade` (the end is trimmed and faded reversed).
- `process.second_pass(profile, measured) -> str`: loudnorm with pass 1's values, `linear=true`.
- `process.target(source, out, profile) -> Path`: `<out>/<stem>.<format>`.
- `process.refusal(source, output) -> str | None`: why processing must not start.
- `process.record(output, entry) -> Path`: add or replace the entry in `manifest.json` beside the output.
- `process.sha256(path) -> str`.

## manifest.json
`{"schema": 1, "files": {"<output name>": {source, source_sha256, sha256, profile, settings, ffmpeg, filter, normalization, pass1, measured}}}`; `measured` is read from the written file: `integrated_lufs, true_peak_dbtp, lra, duration, leading_silence, trailing_silence`, plus `seam_step_ratio, seam_rms_db, seam_spectral` for a loop. A loop entry also has `loop: {length, samples, seam, filter}`.

## profiles.json
Per profile: `loudness` (integrated LUFS), `true_peak` (dBTP), `tolerance` (LU), `sample_rate`, `channels`, `format`, `codec`, `encode` (FFmpeg codec arguments), `trim_silence`, `silence_threshold_db`, `max_leading_silence`, `max_trailing_silence` (s), `fade_in`, `fade_out` (s), `min_duration`, `max_duration` (s), `why`. Optional `loop`: `seam` (`crossfade` | `zero_crossing`), `crossfade` (s), `metadata` (write `LOOPSTART`/`LOOPLENGTH`), `length_tolerance` (s), `max_seam_step_ratio`, `max_seam_rms_db`, `max_seam_spectral`.
