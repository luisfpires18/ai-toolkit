# Image toolkit API

One line per public name: `module.function(args) -> return: purpose`. Read this, not the source. System Python with Pillow (`image/requirements.txt`, pinned); no Blender. Sizes are `WxH`, or one number for a square. Version: `image.__version__` in `image/__init__.py`.

## CLI (`image/cli.py`)
Prints one line, `PASS` or `FAIL: <first issue>`, writes the JSON report (default `image/out/<command>/report.json`, or `--report F`). Exit 0 PASS, 1 FAIL, 2 usage error.
- `check <file> [--size WxH] [--pot] [--alpha] [--mode M] [--max-bytes N] [--frame WxH] [--report F]` -> PASS | FAIL: checks only the limits given: exact size, each side a power of two, an alpha channel, Pillow colour mode (`RGBA`, `RGB`, `P`, `L`, ...), file size. With `--frame`, every frame is checked like `sheet-check` (empty, or touching its edge so clipped); without it, a fully transparent image fails. Report: `file, size, mode, bytes, alpha`.
- `fit <file> --size WxH --out D [--filter lanczos|nearest] [--trim] [--pad [--pivot P]] [--report F]` -> PASS | FAIL: writes `D/<stem>.png` (RGBA). `--trim` crops to visible pixels (alpha > 0), then the image is scaled to fit inside the size keeping its aspect ratio, then `--pad` places it on a transparent canvas of exactly the size at `--pivot`: `center` (default), `bottom` (bottom centre on the frame's bottom centre), `bottom-left` (corner on corner), or `x,y`, a pixel of the output frame (origin top-left, y down) that the image's bottom centre stands on. A pivot that puts the image outside the frame, or `--pivot` without `--pad`, exits 1 with nothing written. `nearest` reuses source colours only (pixel art); `lanczos` (default) for painted art. Refuses (exit 1, nothing written) when the output would be the input or already exists. Report: `input, output, size, filter, trimmed_to, padded, pivot`; `pivot` is null without `--pad`, else `{name, pixel: [x, y], normalized: [x/W, y/H], image_box: [left, top, right, bottom]}`.
- `licence <provider> [--route R] [--project D=.] [--report F]` -> PASS | FAIL: licence: ...: may this route be used for the project found from D (`common/licences.py`).
- `sheet-check <sheet.png> --frame WxH [--grid CxR] [--report F]` -> PASS | FAIL: same checks and issue texts as the Blender `asset/cli.py sprite-check`: size a whole number of frames, the grid when given, some transparent pixels, every frame non-empty and off its edge.

## ops
- `ops.check(path, size=None, pot=False, alpha=False, mode=None, max_bytes=None, frame=None) -> (issues, facts)`: `check` above.
- `ops.fit(path, out_dir, size, method="lanczos", trim=False, pad=False, pivot=None) -> (issues, result)`: `fit` above; pivot is a name or an `(x, y)` tuple.
- `ops.place(pivot, frame, image_size) -> ((left, top), (x, y))`: where a padded image goes and its pivot pixel.
- `ops.PIVOTS`: the named pivots as fractions of width and height.
- `ops.sheet_issues(path, frame, grid=None) -> [issue]`: `sheet-check` above; a Pillow port of `asset/sprite.py` `sheet_issues`.
- `ops.FILTERS`: `{"nearest", "lanczos"}` to Pillow resampling filters.

## Game tools it can replace
Read-only notes; those tools stay where they are.
- woo-arsenal `tools/import_art.gd`: its FIT mode (crop to visible pixels, Lanczos scale to fit, centre on transparency) is `fit --trim --pad`. TILE (seamless), FRAME (stretch), WEAPON (grip centring), SHEET (walk poses on one ground line) and the near-white background clearing are not covered.
- woo-arsenal `tools/build_ui_icons.gd` (icon atlas): not covered; `check --size --pot` can check its output.
- woo-rts `Art/Hud/art_process.py`: its crop and Lanczos resize are `fit --trim`; nine-slice border measuring and glow outlines are not covered.
- rpg_woo `tools/faces/build_face_sets.py` (PIL, fixed 576x288 grid): not read (not found in the local workspace). `check --size 576x288` and `sheet-check --frame <cell WxH>` check its output; building the grid is not covered.
