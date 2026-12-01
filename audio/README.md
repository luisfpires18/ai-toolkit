# Audio toolkit

Turns source audio into game-ready files per category with FFmpeg, checks them, and records each in a `manifest.json`. It never plays sound and never changes the original. Agents read `API.md`.

## Needs

`ffmpeg` and `ffprobe` on `PATH` (tested with FFmpeg 8.1; CI uses Ubuntu's package). System Python, stdlib only.

## Use

```bash
python audio/cli.py process raw/hit.wav --profile sfx --out game/Assets/Audio/sfx
python audio/cli.py validate game/Assets/Audio/sfx --profile sfx
python audio/cli.py import raw/line.wav --source elevenlabs --licence "ElevenLabs Starter, commercial" --voice-id V --characters 120 --dest game/Assets/Audio/voice --registry game/assets.md
python audio/cli.py provenance game/Assets/Audio   # FAIL on any audio file with no record
python audio/examples/tones.py   # one generated test source per category, processed into audio/examples/out/<profile>/
```

`process` writes `<out>/<stem>.<wav|ogg>` and refuses, with exit 1 and no file touched, when that file exists or is the input. Remove the old output yourself to redo it.

`import` copies a file made outside the toolkit (ElevenLabs, Lyria, Flow Music, a recording) and writes `<name>.provenance.json` next to it plus a row in `assets.md`. The licence must be stated: empty or `unknown` exits 1 and copies nothing. The toolkit never calls a generation service; Lyria and Flow Music are import-only because their commercial terms are unverified.

Commercial licence check (AIT-031): `common/licences.json` records, per provider route, whether commercial use is `allowed`, `refused` or `unknown`, with the official source URL and the date it was verified. A game's `.ai/PROJECT.md` says `commercial: true|false` (missing counts as `true`) and names the owner's account route per provider with `licence_routes: elevenlabs/api/creator, meshy/pro`. Only the owner adds `owner_approved: YYYY-MM-DD` to an entry. Inside such a commercial project a route that is not both `allowed` and `owner_approved`, or no route, prints `FAIL: licence: ...` before any provider call, copy or registry row. Outside a project (no `.ai/PROJECT.md`: tests, examples) and in `commercial: false` projects nothing is blocked. `cli.py licence <provider> [--route R] [--project D]` shows the verdict. `import` checks `--route`, else the project's `licence_routes` entry for `--source`, from `--dest` upward; the record keeps the verdict as `licence_check`, and `provenance` FAILs one whose route is no longer allowed. Records without `licence_check` (audio 0.1.1 and older) are not re-checked.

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
| ambience | -23 LUFS | -1 dBTP | 48 kHz | stereo | Ogg Vorbis q6 | no | none | 5 to 900 s |

Why: 48 kHz is the native mix rate of Unity, Unreal and most output devices. Effects, UI and voice are mono so engines can place them in 3D, and WAV so short sounds start with no decoder delay. Music and ambience are long and streamed, so stereo Ogg Vorbis keeps them small; they are not trimmed or faded so loop points stay intact. Loudness targets are the recommended ones (sfx -16, ui -18, ambience -23, music -18, voice -16 LUFS, -1 dBTP); the owner confirms them at the end of M1. Tolerance is 1 LU.

## How processing works

1. Shape: resample to the profile rate, set the channel layout, trim leading and trailing silence below -60 dBFS, fade in and out.
2. loudnorm pass 1 measures integrated loudness, true peak and range of the shaped audio.
3. loudnorm pass 2 applies those values in linear mode (one gain for the whole file), then encodes.
4. The written file is measured again and checked like `validate`; the manifest records source hash, profile, FFmpeg version, filter and measured loudness.

Limits: clips shorter than 3 s are measured looped to 3 s, because integrated loudness needs 400 ms blocks. loudnorm falls back to dynamic mode when one gain would push the true peak over the limit; the manifest's `normalization` field says which mode ran.

## Test

```bash
python -m unittest discover -s audio/tests
```

Tests generate tones with FFmpeg's `lavfi` sources and skip with a message when FFmpeg is not on `PATH`.
