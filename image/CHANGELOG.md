# Image toolkit changelog

One entry per tag `image-vX.Y.Z`, newest first. `image.__version__` equals the newest entry; `scripts/release.sh` checks it. Tags are never moved, so a fix to an earlier tag ships in the next one.

## Unreleased

- `licence` command: the commercial licence verdict from `common/licences.json` for a provider route and the game's `.ai/PROJECT.md` (AIT-031).

## 0.1.0 - 2026-11-30

- `cli.py check`: size, power of two, alpha and file size of a PNG (AIT-014).
- `cli.py fit`: resize with `nearest` or `lanczos`, `--trim`, `--pad` and `--pivot`; refuses to overwrite (AIT-014).
- `cli.py sheet-check`: the Blender-free twin of `asset/cli.py sprite-check`, same issue texts (AIT-014).
