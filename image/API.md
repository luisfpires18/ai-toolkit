# Image toolkit API

One line per public name: `module.function(args) -> return: purpose`. Agents read this, not source. System Python + Pillow (`image/requirements.txt`), no Blender. Sizes are `WxH` (or `N` for square). Version: `image.__version__` (`image/__init__.py`).

## CLI (`image/cli.py`)
Prints `PASS`, `WAIT: <reason>` (exit 0), or `FAIL: <first issue>` (exit 1); exit 2 on usage error; JSON report at `image/out/<cmd>/report.json` or `--report F`.
- `check <file> [--size WxH] [--pot] [--alpha] [--mode M] [--max-bytes N] [--frame WxH] [--report F]` -> PASS | FAIL: checks only supplied limits (exact size, power-of-two sides, alpha channel, Pillow mode, max bytes). `--frame` runs `sheet-check` per cell; otherwise rejects fully transparent images. Report: `{file, size, mode, bytes, alpha}`.
- `fit <file> --size WxH --out D [--filter lanczos|nearest] [--trim] [--pad [--pivot P]] [--report F]` -> PASS | FAIL: writes RGBA `D/<stem>.png` (refuses overwrite or same-as-input). `--trim` crops alpha > 0 -> aspect-fit scale (`nearest` pixel art, `lanczos` default) -> `--pad` onto transparent `WxH` at `--pivot` (`center`, `bottom`, `bottom-left`, or `x,y` top-left pixel for bottom-centre; `--pivot` requires `--pad` and must fit in frame). Report: `{input, output, size, filter, trimmed_to, padded, pivot}`.
- `handoff <job.json> [--report F]` -> `WAIT: make the image in <tool> from <request.json>, then run image/cli.py import ...` (exit 0) | FAIL (nothing written): resolves `image_provider` (`openai`, `gemini`, `import`; Issue > Milestone > `.ai/PROJECT.md`, no default/fallback), checks licence, writes `<out>/request.json` `{name, provider, provider_from, tool, model, subscription, route, prompt, size, style_notes, references: [{file, sha256}], target, date, licence_check, note}`. Never calls image APIs.
  - Job JSON (paths relative to job file): `{name, prompt, size: "WxH", target, references?: [paths], style_notes?, model?, subscription?, route?, issue?: {image_provider?}, milestone?: {image_provider?}, out?: dir (default <name>)}` (unknown keys FAIL).
- `import <file> --request <request.json> [--dest D] [--report F]` -> PASS | FAIL: copies file to request `target` (or `D`) and writes `<copy>.provenance.json` (`common/provenance.py` fields `source, licence, date, file, sha256, licence_check` + `name, provider, tool, model, subscription, route, request, prompt, style_notes, size, references: [{file, sha256}]`). Refuses missing/invalid request, disallowed commercial route, missing file, or differing existing target.
- `provenance <dir> [--report F]` -> PASS | FAIL: checks every image (`.png .jpg .jpeg .webp .gif .bmp .tga`) under `dir` has `<image>.provenance.json` with a non-empty known licence and allowed commercial route.
- `consistency <dir> --reference <set> [--profile P] [--report F]` -> PASS | FAIL: objective sprite/frame checks against reference image/folder (`size`, `frame_grid` with profile `frame`, `alpha`, `palette`, `pivot`, `outline`). Profile overrides defaults `{"pivot": "bottom", "pivot_tolerance_px": 1, "palette_distance": 24, "palette_off_share": 0.0, "outline_luma_max": 80, "outline_tolerance_px": 0, "alpha_partial_tolerance": 0.02, "frame": null}` (unknown keys FAIL). Report: `{folder, reference, profile, reference_facts, objective, owner_review}` (`owner_review` lists `["style fit", "readability", "appeal"]` with `verdict: null`; never affects PASS).
- `export <file> --out D (--entry E [--appearance A] | --proposal P --change C) [--note N] [--image-id I] [--source S] [--report F]` -> PASS | FAIL: writes `D/<file>`, `D/<file>.provenance.json` (inherits `--source` record with `derived_from` for fitted copies), and `D/<file>.lorevolve.json` (`tool: "propose_entry_image"`, `arguments`, `file, mime_type, bytes, sha256, size, base64_ok` <= 6 MB, `entry, image_id, provenance, licence, source, uploaded: false, note`). Validates GUID IDs, PNG/JPEG/WebP <= 8 MB, provenance & licence; never uploads. Output works with `asset/cli.py reference record`.
- `licence <provider> [--route R] [--project D=.] [--report F]` -> PASS | FAIL: commercial licence verdict for project from `D` (`common/licences.py`).
- `sheet-check <sheet.png> --frame WxH [--grid CxR] [--report F]` -> PASS | FAIL: Pillow twin of `asset/cli.py sprite-check` (exact frame multiple, grid, transparency, non-empty/unclipped frames).

## ops
- `ops.check(path, size=None, pot=False, alpha=False, mode=None, max_bytes=None, frame=None) -> (issues, facts)`.
- `ops.fit(path, out_dir, size, method="lanczos", trim=False, pad=False, pivot=None) -> (issues, result)` (`pivot`: name or `(x, y)`).
- `ops.place(pivot, frame, image_size) -> ((left, top), (x, y))`; `ops.PIVOTS`; `ops.FILTERS` (`nearest`, `lanczos`).
- `ops.sheet_issues(path, frame, grid=None) -> [issue]` (Pillow port of `asset/sprite.py` `sheet_issues`).

## consistency
- `consistency.consistency(folder, reference, profile_path=None) -> (issues, report)`.
- `consistency.load_profile(path=None) -> (profile, issues)`; `consistency.DEFAULTS`; `consistency.OWNER_REVIEW`.

## export
- `export.export(file, out, entry=None, appearance=None, note=None, image_id=None, proposal=None, change=None, source=None) -> (issues, result)`.
- `export.target_issues(entry=None, appearance=None, proposal=None, change=None) -> [issues]`.
- `export.FORMATS`, `export.MAX_FILE_BYTES`, `export.MAX_BASE64_BYTES`.

## handoff
- `handoff.resolve(issue=None, milestone=None, start=".") -> (provider, where)` (via `common/providers.resolve`; ValueError if unset/unknown).
- `handoff.handoff(job_path) -> (issues, report, request_path | None)`; `handoff.import_image(file, request_path, dest=None) -> (issues, result)`.
- `handoff.check(folder) -> [issues]`; `handoff.images(folder) -> [Path]`.
- `handoff.licence_check(provider, start, route=None) -> (verdict, refusal | None)` (`common/licences.check`).
