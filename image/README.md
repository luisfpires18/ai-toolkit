# Image toolkit

Checks, fits, and tracks 2D PNG art (sprites, icons, UI, sprite sheets, LorEvolve exports) in system Python with Pillow (`image/requirements.txt`), no Blender. Never alters originals. **Agents read [API.md](API.md), not module source.**

## Setup

Python 3.10+ and Pillow:
```bash
python -m pip install -r image/requirements.txt
```

## Commands

```bash
python image/cli.py check art/icon.png --size 64x64 --pot --alpha --max-bytes 20000
python image/cli.py fit raw/hero.png --size 64x64 --out art/sprites --filter nearest --trim --pad
python image/cli.py fit raw/knight.png --size 64x64 --out art/units --trim --pad --pivot bottom
python image/cli.py sheet-check art/hero_walk.png --frame 32x32 --grid 3x4
python image/cli.py licence openai --project game
python image/cli.py handoff jobs/hero.json
python image/cli.py import ~/Downloads/hero.png --request jobs/hero/request.json
python image/cli.py provenance art/
python image/cli.py consistency art/units --reference art/approved
python image/cli.py export art/units/knight.png --source art/raw/knight.png --entry <entry-guid> --out export/
python image/examples/pixel_art.py
```

## Workflow & rules

- **Fit & check:** `fit` writes `<out>/<stem>.png` and refuses to overwrite existing files or inputs. Use `--filter nearest` for pixel art (preserves exact palette/edges) and `lanczos` (default) for painted art. `sheet-check` is the Blender-free twin of `asset/cli.py sprite-check` (identical issue texts).
- **Provider & licence gate:** toolkit never calls image APIs. Owner sets `image_provider:` (`openai`, `gemini`, `import`; Issue > Milestone > `.ai/PROJECT.md`, no default/fallback). Commercial licence rules follow root `README.md` & `common/licences.json` (checked by `handoff`, `import`, `provenance`, `export`; inspect via `licence <provider> [--route R]`).
- **Handoff & import:** `handoff <job.json>` writes `<out>/request.json` and prints `WAIT:` (exit 0). After the owner generates the image, `import <file> --request <request.json>` copies it to `target` and writes `<target>.provenance.json` (`common/provenance.py` shape; references recorded by path + SHA-256). `provenance <dir>` fails on any unrecorded image or disallowed commercial route.
- **Consistency:** `consistency <dir> --reference <set> [--profile P]` checks objective sprite metrics (size, pivot within 1 px, alpha soft-edge share, RGB palette distance <= 24, outline width, optional frame grid). Subjective items (`style fit`, `readability`, `appeal`) go to `owner_review` with no verdict and never affect PASS.
- **LorEvolve export:** `export <file> --out D (--entry <guid> | --proposal <guid> --change <guid>) [--source <original>]` writes the image, provenance (`derived_from` when using `--source`), and `<file>.lorevolve.json` for `propose_entry_image`. Never uploads. Once approved in LorEvolve, pass the exported file to `asset/cli.py reference record`.

## Pin a tag

Pin a release tag (e.g. `image-v0.2.0`) or full commit SHA—never track a branch.

1. Commit the ref in `Tools/image-toolkit.ref` and ignore `Tools/.image-toolkit/`.
2. Fetch once per clone and after pin updates (Git Bash):
   ```bash
   ref=$(cat Tools/image-toolkit.ref); dest=Tools/.image-toolkit
   rm -rf "$dest" && mkdir -p "$dest"
   gh api "repos/luisfpires18/ai-toolkits/tarball/$ref" | tar -xz -C "$dest" --strip-components=1 --wildcards '*/image/*' '*/common/*'
   ```
3. Install Pillow (`python -m pip install -r Tools/.image-toolkit/image/requirements.txt`) and run `python Tools/.image-toolkit/image/cli.py ...`.

## Tests

```bash
python -m unittest discover -s image/tests
```
`tests/test_parity.py` verifies `sheet-check` matches Blender's `asset/sprite.py` `sheet_issues` against `tests/fixtures/expected.json` (regenerate with `bash scripts/blender.sh image/tests/fixtures/make_fixtures.py` if `asset/sprite.py` changes).
