# Project entry point

Before acting, read the shared workflow from GitHub:
```bash
gh api repos/luisfpires18/ai-workflow/contents/WORKFLOW.md -H "Accept: application/vnd.github.raw"
gh api repos/luisfpires18/ai-workflow/contents/OWNER.md -H "Accept: application/vnd.github.raw"
```
Fetch `REVIEW.md` the same way before running a review or acting on a verdict.

Then read `.ai/PROJECT.md`, each module it lists (`modules/<name>.md` from `luisfpires18/ai-workflow`), its state file (default `.ai/STATE.md`), and the active Issue/PR. Repo rules override shared rules. If the shared workflow cannot be fetched, report and stop; never guess.

The shared workflow covers context limits (`context-hook.py`), model routing (`agent-model-hook.py`), optional pre-plan Gemini investigation (`investigate-gemini.sh`), and extended Codex delegation at >=85% Claude weekly usage (`delegate-codex.sh`). This repo runs both hooks from the sibling `ai-workflow` clone (`.claude/settings.json`); copy the helper scripts to `.ai/tmp/` from `luisfpires18/ai-workflow` when a task uses them.

## Skills and plugins
Use only skills, plugins, and MCP servers listed under "Skills" in `.ai/PROJECT.md`, plus workflow built-ins (`loop`, one-time wake-up for Codex limit pause). Do not invoke unlisted tools; ask the owner if a task needs one. Inventory: `SKILLS.md` in `luisfpires18/ai-workflow` (read only when choosing or auditing skills).

## Working from an Issue
Read acceptance criteria and verification commands first. Finish only when every box passes; report any unchecked box with its reason.

## Repository rules
- This repo owns asset, audio, image, and media production. Workflow rules (orchestration, routing, delegation, context caps, reviews) change in `luisfpires18/ai-workflow`, never here.
- Agents read each toolkit's `API.md`, not module source, unless the task changes that toolkit.
- Consumers pin release tags (`<toolkit>-vX.Y.Z`). Bump `__version__` and `CHANGELOG.md` together and release with `scripts/release.sh`.
- Keep these names stable: the `ai-toolkits` plugin marketplace name, the `AI_TOOLKITS_STATE` / `~/.ai-toolkits` state folder, and provider idempotency-key prefixes.
- Never make paid provider calls without the owner's billing and licence approval (`README.md` "Shared provider & licence rules").
