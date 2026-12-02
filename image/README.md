# Image toolkit

Checks and fits 2D PNG art (sprites, icons, UI, sprite sheets) in system Python, with no Blender, and brings in images the owner makes in their own tools. It never changes the original. Agents read `API.md`.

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
python image/cli.py licence openai --project game   # may this route make art for the game
python image/cli.py handoff jobs/hero.json   # writes jobs/hero/request.json, prints WAIT:
python image/cli.py import ~/Downloads/hero.png --request jobs/hero/request.json
python image/cli.py provenance art/   # FAIL on any image without a provenance record
python image/cli.py consistency art/units --reference art/approved   # size, pivot, alpha, palette, outline
python image/cli.py export art/units/knight.png --source art/raw/knight.png --entry <LorEvolve entry id> --out export/   # files for LorEvolve
python image/examples/pixel_art.py   # makes a sprite, fits it with nearest, checks it, in image/examples/out/
```

`fit` writes `<out>/<stem>.png` and refuses, with exit 1 and no file touched, when that file exists or is the input. Remove the old output yourself to redo it. Use `--filter nearest` for pixel art: it only reuses source colours, so edges stay hard. The default `lanczos` suits painted or generated art.

Commercial licence check (AIT-031): `common/licences.json` records, per provider route, whether commercial use is `allowed`, `refused` or `unknown`, with the official source URL and the date it was verified. A game's `.ai/PROJECT.md` says `commercial: true|false` (missing counts as `true`) and names the owner's account route per provider with `licence_routes: elevenlabs/api/creator, meshy/pro`. Only the owner adds `owner_approved: YYYY-MM-DD` to an entry. Inside such a commercial project a route that is not both `allowed` and `owner_approved`, or no route, prints `FAIL: licence: ...` before any provider call, copy or registry row. Outside a project (no `.ai/PROJECT.md`: tests, examples) and in `commercial: false` projects nothing is blocked. `cli.py licence <provider> [--route R] [--project D]` shows the verdict. `handoff` and `import` run the same check.

Images are made in the owner's own authorized tool (ChatGPT/OpenAI or Gemini; the subscription allowance is preferred), never by an image API call from the toolkit. The owner picks `image_provider`: `openai`, `gemini` or `import` (made elsewhere; the job's `route` names the licence route it was made under). The issue's value wins, then the milestone's, then `image_provider: <name>` in `.ai/PROJECT.md`; with none set, `handoff` FAILs. There is no default and no fallback. `handoff <job.json>` writes `<out>/request.json` with the prompt, references, size, style notes, target, model, subscription and route, prints `WAIT: ...` and exits 0. The owner makes the image, then `import <file> --request <request.json>` copies it to the target and writes `<target>.provenance.json` (the shared `common/provenance.py` record that audio `import` also writes) with the prompt, references by path and hash (not copied), provider, tool, model, subscription, request, route and licence verdict. `provenance <dir>` FAILs naming every image under `dir` with no record. `import` refuses a file with no request, and in a commercial project a route that is not `allowed` and `owner_approved`; today `openai/chatgpt-plus`, `gemini/app` and `gemini/api` are `unknown`, so production import from them waits for the owner's decision.

Prepare sprites with `fit` (same `--size`, `--filter nearest` for pixel art, `--trim --pad --pivot bottom` for units), then `consistency <dir> --reference <set>` compares each one with a folder of approved sprites: same size, pivot within 1 px, an alpha channel with no more soft edges than the reference, every opaque colour within RGB distance 24 of the reference palette, the same outline width, and with a profile `frame` the same sheet grid. A `--profile` JSON changes any threshold (API.md lists them). Style fit, readability and appeal are listed under `owner_review` in the report with no verdict: no script passes them, the owner judges them at milestone close.

Hand a finished picture to LorEvolve with `export <file> --out D --entry <id>` (or `--proposal <id> --change <id>` for an entry a pending proposal creates; `--appearance`, `--note` as LorEvolve's `propose_entry_image` takes them). It writes the picture, its provenance record and `<file>.lorevolve.json` with the arguments that tool reads. The owner or a LorEvolve tool uploads it as `image_file`; the toolkit never uploads, stores or proposes, because LorEvolve owns storage, proposals and transport. A fitted copy has no record of its own: give `--source <imported original>` and the export inherits its record with `derived_from`. Once LorEvolve has approved the picture, `asset/cli.py reference record <exported file> --entry <id> --image-id <id> --pose ...` reads it as a generation reference.

`sheet-check` is the Blender-free twin of `asset/cli.py sprite-check`: same checks, same issue texts. `asset/sprite.py` keeps its own Blender check.

## Pin a tag

Use from another repository: pin a tag (for example `image-v0.2.0`, made by `scripts/release.sh`) or a full commit SHA, never `main`, and extract `image/` and `common/` into an ignored folder. Only this fetch uses the network and needs `gh` signed in with access to this private repository.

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
