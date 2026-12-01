# Audio toolkit changelog

One entry per tag `audio-vX.Y.Z`, newest first. `audio.__version__` equals the newest entry; `scripts/release.sh` checks it. Tags are never moved, so a fix to an earlier tag ships in the next one.

## Unreleased

- `import --route` and the commercial licence check from `common/licences.json` before any copy; `licence` command; records keep `licence_check`, and `provenance` FAILs a stored route that is not allowed for a commercial project (AIT-031).

## 0.1.1 - 2026-12-01

- README "Pin a tag": extract all of `asset/`, not only `asset/source.py`, which imports other `asset/` modules; the old step gave an ImportError (AIT-043).
- `audio/tests/test_pin.py` and `image/tests/test_pin.py` build a copy from the README pin step and run `cli.py --help` (helper `common/pincheck.py`).

## 0.1.0 - 2026-11-30

- `cli.py process`: FFmpeg profiles `sfx`, `ui`, `voice`, `music`, `ambience` with two-pass loudness normalization; refuses to overwrite (AIT-012).
- `cli.py validate` and `manifest.json` with source hash, profile, FFmpeg version and measured loudness (AIT-012).
- `cli.py import` and `cli.py provenance`: owner-made and generated audio with `<name>.provenance.json` and an `assets.md` row; a missing licence exits 1 (AIT-013).
