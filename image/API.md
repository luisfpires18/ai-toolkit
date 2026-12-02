# Image toolkit API

One line per public name: `module.function(args) -> return: purpose`. Read this, not the source. System Python with Pillow (`image/requirements.txt`, pinned); no Blender. Sizes are `WxH`, or one number for a square. Version: `image.__version__` in `image/__init__.py`.

## CLI (`image/cli.py`)
Prints one line, `PASS` or `FAIL: <first issue>`, writes the JSON report (default `image/out/<command>/report.json`, or `--report F`). Exit 0 PASS, 1 FAIL, 2 usage error.
- `check <file> [--size WxH] [--pot] [--alpha] [--mode M] [--max-bytes N] [--frame WxH] [--report F]` -> PASS | FAIL: checks only the limits given: exact size, each side a power of two, an alpha channel, Pillow colour mode (`RGBA`, `RGB`, `P`, `L`, ...), file size. With `--frame`, every frame is checked like `sheet-check` (empty, or touching its edge so clipped); without it, a fully transparent image fails. Report: `file, size, mode, bytes, alpha`.
- `fit <file> --size WxH --out D [--filter lanczos|nearest] [--trim] [--pad [--pivot P]] [--report F]` -> PASS | FAIL: writes `D/<stem>.png` (RGBA). `--trim` crops to visible pixels (alpha > 0), then the image is scaled to fit inside the size keeping its aspect ratio, then `--pad` places it on a transparent canvas of exactly the size at `--pivot`: `center` (default), `bottom` (bottom centre on the frame's bottom centre), `bottom-left` (corner on corner), or `x,y`, a pixel of the output frame (origin top-left, y down) that the image's bottom centre stands on. A pivot that puts the image outside the frame, or `--pivot` without `--pad`, exits 1 with nothing written. `nearest` reuses source colours only (pixel art); `lanczos` (default) for painted art. Refuses (exit 1, nothing written) when the output would be the input or already exists. Report: `input, output, size, filter, trimmed_to, padded, pivot`; `pivot` is null without `--pad`, else `{name, pixel: [x, y], normalized: [x/W, y/H], image_box: [left, top, right, bottom]}`.
- `handoff <job.json> [--report F]` -> `WAIT: make the image in <tool> from <request.json>, then run image/cli.py import ...` (exit 0) | FAIL (exit 1, nothing written): resolves `image_provider` (`openai`, `gemini`, `import`) from the job's `issue.image_provider`, then `milestone.image_provider`, then an `image_provider: <name>` line in the nearest `.ai/PROJECT.md` (no default, no fallback), runs the licence check, then writes `<out>/request.json`: `name, provider, provider_from, tool, model, subscription, route, prompt, size: [w, h], style_notes, references: [{file, sha256}], target, date, licence_check, note`. Job JSON (paths relative to it): `{name, prompt, size: "WxH", target: the file the image is for, references?: [paths], style_notes?, model?, subscription?, route?: a common/licences.json route (else the project's licence_routes; for provider import, the route the file was made under), issue?: {image_provider?}, milestone?: {image_provider?}, out?: folder (default <name>)}`; any other key FAILs. Calls no image API.
- `import <file> --request <request.json> [--dest D] [--report F]` -> PASS | FAIL: copies (never moves) the file to the request's `target`, or into `D`, and writes `<copy>.provenance.json` in the shared `common/provenance.py` shape (as audio `import`): `source` (the provider), `licence` (the route), `date, file, sha256, licence_check`, then `name, provider, tool, model, subscription, route, request` (absolute path), `prompt, style_notes, size, references: [{file, sha256}]` (references are recorded by path and hash, never copied). FAILs with nothing copied when `--request` is missing or not a handoff request, the licence check refuses the route for the project found from the destination, the file is missing, or the destination exists with different content.
- `provenance <dir> [--report F]` -> PASS | FAIL: `no provenance record: <path>` for every image (`.png .jpg .jpeg .webp .gif .bmp .tga`) under `dir` without a readable `<image>.provenance.json`, `provenance lacks a licence: <path>` for a record whose `licence` is empty or unknown, and `licence: ...: <record>` when a record's stored `licence_check` route is not allowed today for the project found from `dir`.
- `licence <provider> [--route R] [--project D=.] [--report F]` -> PASS | FAIL: licence: ...: may this route be used for the project found from D (`common/licences.py`).
- `sheet-check <sheet.png> --frame WxH [--grid CxR] [--report F]` -> PASS | FAIL: same checks and issue texts as the Blender `asset/cli.py sprite-check`: size a whole number of frames, the grid when given, some transparent pixels, every frame non-empty and off its edge.

## ops
- `ops.check(path, size=None, pot=False, alpha=False, mode=None, max_bytes=None, frame=None) -> (issues, facts)`: `check` above.
- `ops.fit(path, out_dir, size, method="lanczos", trim=False, pad=False, pivot=None) -> (issues, result)`: `fit` above; pivot is a name or an `(x, y)` tuple.
- `ops.place(pivot, frame, image_size) -> ((left, top), (x, y))`: where a padded image goes and its pivot pixel.
- `ops.PIVOTS`: the named pivots as fractions of width and height.
- `ops.sheet_issues(path, frame, grid=None) -> [issue]`: `sheet-check` above; a Pillow port of `asset/sprite.py` `sheet_issues`.
- `ops.FILTERS`: `{"nearest", "lanczos"}` to Pillow resampling filters.

## handoff
- `handoff.resolve(issue=None, milestone=None, start=".") -> (provider, where)`: Issue > Milestone > `.ai/PROJECT.md` `image_provider:` via `common/providers.resolve`; ValueError when unset or not in `handoff.PROVIDERS`.
- `handoff.handoff(job_path) -> (issues, report, request path | None)`: `handoff` above.
- `handoff.import_image(file, request_path, dest=None) -> (issues, result)`: `import` above.
- `handoff.check(folder) -> [issues]`: `provenance` above; `handoff.images(folder)` lists the images it checks.
- `handoff.licence_check(provider, start, route=None) -> (verdict, refusal | None)`: `common/licences.check`; for `import` the route's provider.

## Game tools it can replace
Read-only notes; those tools stay where they are.
- woo-arsenal `tools/import_art.gd`: its FIT mode (crop to visible pixels, Lanczos scale to fit, centre on transparency) is `fit --trim --pad`. TILE (seamless), FRAME (stretch), WEAPON (grip centring), SHEET (walk poses on one ground line) and the near-white background clearing are not covered.
- woo-arsenal `tools/build_ui_icons.gd` (icon atlas): not covered; `check --size --pot` can check its output.
- woo-rts `Art/Hud/art_process.py`: its crop and Lanczos resize are `fit --trim`; nine-slice border measuring and glow outlines are not covered.
- rpg_woo `tools/faces/build_face_sets.py` (PIL, fixed 576x288 grid): not read (not found in the local workspace). `check --size 576x288` and `sheet-check --frame <cell WxH>` check its output; building the grid is not covered.
