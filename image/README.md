# Image toolkit

Checks and fits 2D PNG art (sprites, icons, UI, sprite sheets) in system Python, with no Blender. It never changes the original. Agents read `API.md`.

## Needs

Python 3.10+ and Pillow, pinned in `requirements.txt` (the toolkit's only pip dependency):

```bash
python -m pip install -r image/requirements.txt
```

## Use

```bash
python image/cli.py check art/icon.png --size 64x64 --pot --alpha --max-bytes 20000
python image/cli.py fit raw/hero.png --size 64x64 --out art/sprites --filter nearest --trim --pad
python image/cli.py fit raw/knight.png --size 64x64 --out art/units --trim --pad --pivot bottom   # feet on the frame's bottom centre
python image/cli.py sheet-check art/hero_walk.png --frame 32x32 --grid 3x4
python image/examples/pixel_art.py   # makes a sprite, fits it with nearest, checks it, in image/examples/out/
```

`fit` writes `<out>/<stem>.png` and refuses, with exit 1 and no file touched, when that file exists or is the input. Remove the old output yourself to redo it. Use `--filter nearest` for pixel art: it only reuses source colours, so edges stay hard. The default `lanczos` suits painted or generated art.

`sheet-check` is the Blender-free twin of `asset/cli.py sprite-check`: same checks, same issue texts. `asset/sprite.py` keeps its own Blender check.

## Pin a tag

Use from another repository: pin a tag (for example `image-v0.1.0`, made by `scripts/release.sh`) or a full commit SHA, never `main`, and extract `image/` and `common/` into an ignored folder. Only this fetch uses the network and needs `gh` signed in with access to this private repository.

1. Commit the pin as `Tools/image-toolkit.ref` and ignore `Tools/.image-toolkit/`.
2. Fetch it once per clone and after each pin change (Git Bash):

   ```bash
   ref=$(cat Tools/image-toolkit.ref); dest=Tools/.image-toolkit
   rm -rf "$dest" && mkdir -p "$dest"
   gh api "repos/luisfpires18/ai-toolkits/tarball/$ref" | tar -xz -C "$dest" --strip-components=1 --wildcards '*/image/*' '*/common/*'
   ```

3. Install Pillow from `Tools/.image-toolkit/image/requirements.txt`, then run it from the copy: `python Tools/.image-toolkit/image/cli.py check art/icon.png --size 64x64`.

Upgrading means changing the pin in a reviewed PR.

## Tests

```bash
python -m unittest discover -s image/tests
```

`tests/test_parity.py` runs `sheet-check` on the PNG sheets in `tests/fixtures/` and compares with `tests/fixtures/expected.json`, the issues the real Blender `sprite-check` reported on the same sheets. Both were made once in Blender 5.2.3 by `bash scripts/blender.sh image/tests/fixtures/make_fixtures.py`; rerun it if `asset/sprite.py` `sheet_issues` changes.
