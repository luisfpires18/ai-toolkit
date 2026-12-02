# Audio toolkit

Turns source audio into game-ready files per category with FFmpeg, checks them, and records each in a `manifest.json`. It never plays sound and never changes the original. Agents read `API.md`.

## Needs

`ffmpeg` and `ffprobe` on `PATH` (tested with FFmpeg 8.1; CI uses Ubuntu's package). System Python, stdlib only.

## Use

```bash
python audio/cli.py process raw/hit.wav --profile sfx --out game/Assets/Audio/sfx
python audio/cli.py validate game/Assets/Audio/sfx --profile sfx
python audio/cli.py process raw/theme.wav --profile music_loop --bpm 120 --bars 8 --out game/Assets/Audio/music
python audio/cli.py validate game/Assets/Audio/music/theme.ogg --profile music_loop --bpm 120 --bars 8
python audio/cli.py import raw/line.wav --source elevenlabs --licence "ElevenLabs Starter, commercial" --voice-id V --characters 120 --dest game/Assets/Audio/voice --registry game/assets.md
python audio/cli.py provenance game/Assets/Audio   # FAIL on any audio file with no record
python audio/cli.py plan jobs/sword_hit.json   # plan.json for the owner's provider; WAIT without an approved budget
python audio/cli.py generate jobs/sword_hit/plan.json --dest Assets/Audio   # READY plans only: one paid ElevenLabs call, imported
python audio/cli.py produce jobs/sword_hit.json --dest Assets/Audio --registry assets.md   # plan, generate, import, process, validate, provenance
python audio/cli.py usage   # audio spend per provider, category and operation, estimated and actual apart
python audio/examples/tones.py   # one generated test source per category, processed into audio/examples/out/<profile>/
```

`process` writes `<out>/<stem>.<wav|ogg>` and refuses, with exit 1 and no file touched, when that file exists or is the input. Remove the old output yourself to redo it.

`import` copies a file made outside the toolkit (ElevenLabs, Lyria, Flow Music, a recording) and writes `<name>.provenance.json` next to it plus a row in `assets.md`. The licence must be stated: empty or `unknown` exits 1 and copies nothing. `import` never calls a generation service; Flow Music is import-only because its commercial terms are unverified, and Lyria generates only as described under Lyria below.

Commercial licence check (AIT-031): `common/licences.json` records, per provider route, whether commercial use is `allowed`, `refused` or `unknown`, with the official source URL and the date it was verified. A game's `.ai/PROJECT.md` says `commercial: true|false` (missing counts as `true`) and names the owner's account route per provider with `licence_routes: elevenlabs/api/creator, meshy/pro`. Only the owner adds `owner_approved: YYYY-MM-DD` to an entry. Inside such a commercial project a route that is not both `allowed` and `owner_approved`, or no route, prints `FAIL: licence: ...` before any provider call, copy or registry row. Outside a project (no `.ai/PROJECT.md`: tests, examples) and in `commercial: false` projects nothing is blocked. `cli.py licence <provider> [--route R] [--project D]` shows the verdict. `import` checks `--route`, else the project's `licence_routes` entry for `--source`, from `--dest` upward; the record keeps the verdict as `licence_check`, and `provenance` FAILs one whose route is no longer allowed. Records without `licence_check` (audio 0.1.1 and older) are not re-checked.

Provider plan (AIT-032): `python audio/cli.py plan job.json` picks the provider for the job's category (`music`, `sfx`, `voice`, `ambience`) from `audio_provider`, set only by the owner, and writes `<out>/plan.json` (category, provider, route, model, operation, estimate, licence verdict). It never calls a provider. Each category resolves on its own: the job's `issue` value wins, then its `milestone` value, then the `audio_provider:` line in `.ai/PROJECT.md`. A value is one name for every category (`audio_provider: elevenlabs`) or a map (`audio_provider: {music: lyria, sfx: elevenlabs, voice: elevenlabs, ambience: elevenlabs}`). There is no toolkit default and no fallback: an unset category prints `FAIL: no audio_provider for <category>`. A licence refusal also FAILs, with no `plan.json`. With an owner-approved task or milestone budget (`{"approved": "YYYY-MM-DD", "credits": N}` or `"eur": N`) the plan is ready (PASS); without one it prints `WAIT: no approved task or milestone budget ...` and exits 0. The ElevenLabs and Lyria calls come with AIT-034 and AIT-035.

Prices, allowance and budget (AIT-033): `plan` prices the call from `common/prices.json`, where every entry carries its official source URL and check date: ElevenLabs credits per character by TTS model (1, or 0.5 on Flash/Turbo), sound effects (200 credits per generation, 40 per second with `seconds`), music (about 900 per minute; needs `seconds`), and per-song USD for each Lyria model and route (Gemini API, Vertex AI). Its `tiers` key lists the ElevenLabs subscription tiers (credits and USD per month) and the Google AI plans; a consumer plan never counts as API usage. Subscription credits are the preferred route: the owner writes the plan's credits to `allowances.json` (`{"elevenlabs": 121000}`), and a call that would pass it, or no allowance at all, FAILs. API billing (both Lyria API routes) is a separate route, off until the owner writes `{"lyria/gemini-api": "YYYY-MM-DD"}` to `${AI_TOOLKITS_STATE:-~/.ai-toolkits}/billing.json`; until then `FAIL: api billing not authorized: ...`. Inside the approved budget no per-asset approval is asked; spend recorded since its `approved` date (only `issue == ref` when the budget names a `ref`) plus this call must fit `credits`, `eur` (needs the owner's `plans.json` price) or, for API calls, `usd`, else `FAIL: over budget: ...`. An operation without a price (unknown model, no text for TTS, no `seconds` for music, a model on another route) FAILs `unpriced: ...`. Every FAIL leaves no `plan.json`. Nothing buys credits, enables overage or authorizes billing; the Gemini app route has no published per-song count, so it stays unpriced.

Lyria (AIT-035): `audio/lyria.json` is the route table, checked against Google's official pages on 2026-12-02: per route the exact model ids, price or subscription allowance with its source, quota, terms URL and docs. Gemini API (`lyria/gemini-api`, AI Studio key, billed per song): `lyria-3.5`, `lyria-3-clip-preview`, `lyria-3-pro-preview`. Vertex AI (`lyria/vertex-ai`, now named Gemini Enterprise Agent Platform, billed per song): `lyria-3-pro-preview`, `lyria-3-clip-preview` (the pricing page calls them Lyria 3 Pro and Lyria 3) and `lyria-002`. Gemini app (`lyria/gemini-app`): consumer subscription, never automated; `plan` prints `WAIT: handoff: ...` and the owner imports the downloaded file with `import --source lyria --route lyria/gemini-app`. A consumer Gemini plan never includes API usage. `python audio/cli.py generate <plan.json>` runs a READY plan on an API route only when the route is `allowed` and owner_approved in `common/licences.json`, the owner authorized its billing in `billing.json` and the call fits the approved budget; anything else FAILs before any network call. Every Lyria route is `unknown` today, so Lyria generation stays disabled until the owner decides. A run writes the file, its provenance record and one usd ledger line.

Generate (AIT-034): `python audio/cli.py generate <plan.json>` makes what a READY plan describes on ElevenLabs: `sfx` and `ambience` through the sound-effects endpoint (ambience needs `seconds`, up to 30; `"loop": true` asks for a loop and then cuts the seam with the `music_loop` settings), `voice` through text to speech with the character's `"voice": {"id": ..., "settings": {...}}` and the job's model. It re-runs `plan` first, so nothing is called without an approved budget, an allowed commercial route and room in the allowance; the owner's key comes from `ELEVENLABS_API_KEY`. Each call adds one ledger line (estimate before, actual from the balance drop after) and the file is imported with its provenance record. A provider error keeps no file and no actual spend. Music (AIT-035) and voice cloning are not here.

Produce (AIT-037): `python audio/cli.py produce job.json --dest D --registry assets.md` runs one job end to end and writes `<out>/report.json` with one row per stage: plan, generate, import, process, validate, provenance. Without an approved task or milestone budget, or on the Gemini-app handoff route, it stops after `plan` with `WAIT: <reason>`, exit 0 and no provider call. Inside one it generates (one call, ledger line, import with provenance), processes the file into `<out>` with the category's profile (`"loop": true` gives music `music_loop` and ambience a seam-cut loop), validates it and checks provenance of `D`. A file made elsewhere goes in the job as `"input": {"file": "take.wav", "source": "recording", "licence": "...", "route"?: "..."}`: plan and generate are skipped, nothing is spent, and the file is imported, processed and checked the same way. After a handoff, add the downloaded file as `input` and run `produce` again.

`usage` prints one line per audio provider, category and operation from this machine's ledger, `estimated` and `actual` apart (unsettled lines counted). `import --source elevenlabs --characters N` (or `--credits N`) with `--category` records `N` credits on that line.

```json
{"name": "sword_hit", "category": "sfx", "prompt": "short metal sword hit", "model": "eleven_text_to_sound_v2",
 "issue": {"budget": {"approved": "2026-12-01", "credits": 5000}},
 "milestone": {"audio_provider": {"music": "lyria"}}}
```

## Pin a tag

Use from another repository: pin a tag (for example `audio-v0.1.0`, made by `scripts/release.sh`) or a full commit SHA, never `main`, and extract `audio/`, `common/` and `asset/` (`import` uses the `assets.md` row writer `asset/source.py`, which imports other `asset/` modules; none needs Blender) into an ignored folder. Only this fetch uses the network and needs `gh` signed in with access to this private repository.

1. Commit the pin as `Tools/audio-toolkit.ref` and ignore `Tools/.audio-toolkit/`.
2. Fetch it once per clone and after each pin change (Git Bash):

   ```bash
   ref=$(cat Tools/audio-toolkit.ref); dest=Tools/.audio-toolkit
   rm -rf "$dest" && mkdir -p "$dest"
   gh api "repos/luisfpires18/ai-toolkits/tarball/$ref" | tar -xz -C "$dest" --strip-components=1 --wildcards '*/audio/*' '*/common/*' '*/asset/*'
   ```

3. Run it from the copy: `python Tools/.audio-toolkit/audio/cli.py process raw/hit.wav --profile sfx --out Assets/Audio/sfx`.

Upgrading means changing the pin in a reviewed PR.

## Profiles

| Profile | Loudness | True peak | Rate | Channels | Format | Silence trim | Fades in / out | Duration |
|---|---|---|---|---|---|---|---|---|
| sfx | -16 LUFS | -1 dBTP | 48 kHz | mono | WAV 16-bit | yes | 5 / 20 ms | 0.05 to 10 s |
| ui | -18 LUFS | -1 dBTP | 48 kHz | mono | WAV 16-bit | yes | 2 / 10 ms | 0.02 to 3 s |
| voice | -16 LUFS | -1 dBTP | 48 kHz | mono | WAV 16-bit | yes | 10 / 50 ms | 0.3 to 60 s |
| music | -18 LUFS | -1 dBTP | 48 kHz | stereo | Ogg Vorbis q6 | no | none | 10 to 900 s |
| music_loop | -18 LUFS | -1 dBTP | 48 kHz | stereo | Ogg Vorbis q6 | no | none | 1 to 900 s |
| ambience | -23 LUFS | -1 dBTP | 48 kHz | stereo | Ogg Vorbis q6 | no | none | 5 to 900 s |

Why: 48 kHz is the native mix rate of Unity, Unreal and most output devices. Effects, UI and voice are mono so engines can place them in 3D, and WAV so short sounds start with no decoder delay. Music and ambience are long and streamed, so stereo Ogg Vorbis keeps them small; they are not trimmed or faded so loop points stay intact. Loudness targets are the recommended ones (sfx -16, ui -18, ambience -23, music -18, voice -16 LUFS, -1 dBTP); the owner confirms them at the end of M1. Tolerance is 1 LU.

## How processing works

1. Shape: resample to the profile rate, set the channel layout, trim leading and trailing silence below -60 dBFS, fade in and out.
2. loudnorm pass 1 measures integrated loudness, true peak and range of the shaped audio.
3. loudnorm pass 2 applies those values in linear mode (one gain for the whole file), then encodes.
4. The written file is measured again and checked like `validate`; the manifest records source hash, profile, FFmpeg version, filter and measured loudness.

Limits: clips shorter than 3 s are measured looped to 3 s, because integrated loudness needs 400 ms blocks. loudnorm falls back to dynamic mode when one gain would push the true peak over the limit; the manifest's `normalization` field says which mode ran.

## Music loops

`music_loop` is `music` plus a loop cut and seam checks, for music an engine repeats. Give the loop length with `--length S` or `--bpm B --bars N [--beats-per-bar 4]`; with neither, the whole source loops. The source needs the loop length plus the crossfade (50 ms): record or generate a little past the last bar.

- Crossfade seam (default): the loop is the first `length` seconds, and its first 50 ms are mixed, equal power, with the 50 ms of source just past the loop end. The last sample of the loop then runs into the first one as the source ran on. The cut happens before loudness normalization, whose single linear gain keeps the seam.
- Zero-crossing seam (`"seam": "zero_crossing"` in the profile's `loop` block): start and end move to rising zero crossings within the length tolerance, with no mixing. It suits material that crosses zero often, not a sub-bass or silent start.
- Loop tags: `LOOPSTART=0` and `LOOPLENGTH=<samples>` as Vorbis comments, for engines and plugins that read them (`"metadata": false` turns them off). The manifest entry gets a `loop` record: length, samples, seam and filter.

`validate` with `music_loop` adds four checks, each against a limit in the profile's `loop` block:

| Check | Measures | Limit | Why |
|---|---|---|---|
| `seam_step` | last sample to first sample, against the largest sample step in the 2048 samples (43 ms) on each side | 2.0 x | A continuous seam steps no further than the music does next to it; a click jumps many times further. The ratio lets busy, bright music move more than a pure tone. |
| `seam_rms` | RMS change across the seam, minus the larger change between neighbouring 43 ms windows on either side | 3 dB | A sustained level jump of 3 dB is clearly heard; subtracting the neighbours lets a downbeat or swell that is part of the music pass. |
| `seam_spectral` | octave-band spectrum change (1 - cosine similarity) across the seam, minus the same change on either side | 0.25 | Catches a change of timbre or chord at the seam that a level check misses, with headroom for noise-like material. |
| `loop_length` | duration against `--length` or `--bpm`/`--bars` | 5 ms | Under a quarter of a 32nd note at 180 bpm, so a loop stays on the beat with other stems; only checked when a length is given. |

Limits: the seam checks look at 86 ms each side and a channel mean for level and spectrum, so a click in one stereo channel is caught by `seam_step` only. The crossfade length and thresholds are first choices; the owner reviews representative loops at the end of M3.

## Test

```bash
python -m unittest discover -s audio/tests
```

Tests generate tones with FFmpeg's `lavfi` sources and skip with a message when FFmpeg is not on `PATH`.
