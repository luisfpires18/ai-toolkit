# Audio toolkit API

One line per public name: `module.function(args) -> return: purpose`. Read this, not the source. System Python, stdlib only; needs `ffmpeg` and `ffprobe` on `PATH`. Nothing opens an audio device: every FFmpeg call writes a file or `-f null -`.

## CLI (`audio/cli.py`)
Prints one line, `PASS` or `FAIL: <first issue>`, writes the JSON report (default `audio/out/<command>/report.json`, or `--report F`). Exit 0 PASS, 1 FAIL, 2 usage error.
- `process <file> --profile sfx|ui|voice|music|ambience --out D [--report F]` -> PASS | FAIL: writes `D/<stem>.<wav|ogg>`, records it in `D/manifest.json`, then checks it like `validate`. Refuses (exit 1, nothing written) when the output exists or would be the input.
- `validate <file|folder> --profile P [--report F]` -> PASS | FAIL: checks one file, or every audio file under a folder. Each issue reads `<file>: <check>: <found>, <expected>`; checks are `readable`, `format`, `codec`, `sample_rate`, `channels`, `duration`, `loudness`, `true_peak`, `leading_silence`, `trailing_silence`.
- `import <file> --source S --licence L [--dest D=audio] [--registry assets.md] [--tool T] [--model M] [--prompt P] [--voice-id V] [--characters N] [--route R] [--credits N] [--issue I] [--report F]` -> PASS | FAIL: copies (never moves) a file made elsewhere to `D/<name>`, writes `D/<name>.provenance.json` (source, tool/model, prompt/voice id, characters/credits, licence, date, issue, sha256) and the `assets.md` row. An empty or `unknown` source or licence, a missing file, or a different file already at the target exits 1 with nothing copied. `--source elevenlabs --characters N` also adds one ledger line (`actual` N) at `${AI_TOOLKITS_STATE}`. Never calls a generation API; Lyria and Flow Music are import-only.
- `licence <provider> [--route R] [--project D=.] [--report F]` -> PASS | FAIL: licence: ...: may this route be used for the project found from D (`common/licences.py`).
- `provenance [folder=audio] [--report F]` -> PASS | FAIL: every audio file under the folder needs a `<name>.provenance.json` with a licence.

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
- `measure.check(path, profile) -> (issues, facts)`: every check above against one profile.
- `measure.audio_files(target) -> [Path]`: the file, or the audio files under a folder, sorted.

## process
- `process.process(source, name, profile, out) -> (issues, report)`: refusal check, shape, loudnorm pass 1 (measure) and pass 2 (linear), encode, check, manifest entry.
- `process.shape(profile) -> str`: filter chain before loudness: `aresample`, `aformat`, `silenceremove`, `afade` (the end is trimmed and faded reversed).
- `process.second_pass(profile, measured) -> str`: loudnorm with pass 1's values, `linear=true`.
- `process.target(source, out, profile) -> Path`: `<out>/<stem>.<format>`.
- `process.refusal(source, output) -> str | None`: why processing must not start.
- `process.record(output, entry) -> Path`: add or replace the entry in `manifest.json` beside the output.
- `process.sha256(path) -> str`.

## manifest.json
`{"schema": 1, "files": {"<output name>": {source, source_sha256, sha256, profile, settings, ffmpeg, filter, normalization, pass1, measured}}}`; `measured` is read from the written file: `integrated_lufs, true_peak_dbtp, lra, duration, leading_silence, trailing_silence`.

## profiles.json
Per profile: `loudness` (integrated LUFS), `true_peak` (dBTP), `tolerance` (LU), `sample_rate`, `channels`, `format`, `codec`, `encode` (FFmpeg codec arguments), `trim_silence`, `silence_threshold_db`, `max_leading_silence`, `max_trailing_silence` (s), `fade_in`, `fade_out` (s), `min_duration`, `max_duration` (s), `why`.
