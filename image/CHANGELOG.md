# Image toolkit changelog

One entry per tag `image-vX.Y.Z`, newest first. `image.__version__` equals the newest entry; `scripts/release.sh` checks it. Tags are never moved, so a fix to an earlier tag ships in the next one.

## 0.2.0 - 2026-12-02

- `licence` command: the commercial licence verdict from `common/licences.json` for a provider route and the game's `.ai/PROJECT.md` (AIT-031).
- `handoff <job.json>` and `import <file> --request <request.json>`: `image_provider` (`openai`, `gemini`, `import`) resolved Issue > Milestone > `.ai/PROJECT.md` with no default; `handoff` writes the request for the owner's own tool and prints `WAIT:`; `import` copies the result with a provenance record carrying the provider, model, subscription, route and licence verdict, and refuses a missing request or a refused route. No image API is called (AIT-038).
- `import` writes the provenance record in the shared `common/provenance.py` shape (`source`, `licence`, `date`, `file`, `sha256`, `licence_check`, as audio) and adds the tool, request path, prompt, style notes, size and references by path and sha256 (not copied). New `provenance <dir>` FAILs with the path of every image that has no record or no licence (AIT-039).
- `consistency <dir> --reference <set> [--profile P]`: objective PASS/FAIL per sprite (or per frame) against a reference set on size, pivot, alpha, palette distance, outline width and frame grid, thresholds from a profile JSON over built-in defaults. Style fit, readability and appeal go to an `owner_review` list with no verdict and never change PASS (AIT-040).
- `export <file> --out D --entry E` (or `--proposal P --change C`): the picture, its provenance record and `<file>.lorevolve.json` with the arguments of LorEvolve's `propose_entry_image` (read from LorEvolve, not guessed), for the owner or a LorEvolve tool to upload; the toolkit never uploads. A fitted copy inherits the imported original's record with `--source`. `asset/cli.py reference record` reads the exported file (AIT-041).

## 0.1.0 - 2026-11-30

- `cli.py check`: size, power of two, alpha and file size of a PNG (AIT-014).
- `cli.py fit`: resize with `nearest` or `lanczos`, `--trim`, `--pad` and `--pivot`; refuses to overwrite (AIT-014).
- `cli.py sheet-check`: the Blender-free twin of `asset/cli.py sprite-check`, same issue texts (AIT-014).
