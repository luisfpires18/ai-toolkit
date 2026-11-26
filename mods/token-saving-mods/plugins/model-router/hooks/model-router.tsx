/**
 * model-router: Claude Mod
 *
 * Picks the model each subagent runs on. Haiku reads the task and answers in
 * JSON: a tier (fast, balanced or deep), its confidence in that tier from 0
 * to 1, an effort score and a risk score.
 *
 * This copy is BenAI's, from davila7/claude-code-templates (MIT). The
 * original asked TypeSafe's Jev; this one asks Haiku through `$.model.complete`
 * and makes no other network call. What it changes is listed in README.md
 * under "Changes in this copy". In short:
 *
 *   - the judge is Haiku, and its JSON confidence feeds the downgrade bar, so
 *     an easy task can move down from Opus when Haiku is sure enough;
 *   - the tiers are full ids, the deep one `claude-opus-5-5`;
 *   - main-chat effort routing is off by default, and it leaves effort alone
 *     while Stably's `~/.claude/mods-logs/.stably-<session id>` file says active;
 *   - the main chat's model is never changed: a model change mid-chat throws
 *     the whole prompt cache away;
 *   - the /mods switch (switches.json) turns every hook into `next(e)`;
 *   - every subagent pick adds one line to `~/.claude/mods-logs/savings.jsonl`
 *     when the subagent's run ends: the model it ran on, the one it replaced
 *     and what the run would have cost on each, at list price.
 *
 * Every failure path is fail-open: a judge call that errors, runs past its
 * time limit or answers something unreadable leaves the request exactly as
 * the engine built it.
 */
import { atom, read, update } from 'claude-code'
import type { EngineInterface, Register } from 'claude-code'
import {
  JUDGE_MODEL,
  JUDGE_MODEL_ID,
  JUDGE_SYSTEM,
  PRICE_DATE,
  canonicalModel,
  describeDecision,
  describeSetup,
  describeStatus,
  judgePrompt,
  pendingDecisions,
  readJudgement,
  route,
  runCost,
  sumUsage,
  totalTokens,
  usd,
  bareCommand,
} from './policy.ts'
import type { Decision, Effort, JudgeState, PolicyConfig, StepUsage } from './policy.ts'
import { rankOf, TIER_ORDER } from './policy.ts'
import type { Outcome, PickCard } from '../types'
import { DOOR_COLORS, dispatcherSvg } from './mascot.ts'

const NAME = 'model-router'
const TITLE = 'Model Router'

// Every function that takes $ is in this one file: the engine follows $ only within a file,
// never into a function imported from another, and reads an atom only where it is made.

// ---- Windows ----
// The Mac build runs /bin/sh and Unix tools, which Windows does not have. On Windows the
// same jobs run as PowerShell scripts: values go in through env (Windows argv quoting
// breaks on quotes), text goes in as base64 on stdin, and stdout comes back as UTF-8.
let win: boolean | undefined
async function isWin($: EngineInterface): Promise<boolean> {
  if (win === undefined) win = (await $.env.get('OS').catch(() => undefined)) === 'Windows_NT'
  return win
}
function b64(text: string): string {
  const bytes = new TextEncoder().encode(text)
  let raw = ''
  for (let i = 0; i < bytes.length; i += 1) raw += String.fromCharCode(bytes[i] ?? 0)
  return btoa(raw)
}
function ps($: EngineInterface, script: string, env: Record<string, string> = {}, init: { stdin?: string; timeoutMs?: number } = {}) {
  const full = `$ErrorActionPreference='Stop'; [Console]::OutputEncoding=[Text.UTF8Encoding]::new($false); ${script}`
  let utf16 = ''
  for (let i = 0; i < full.length; i += 1) utf16 += String.fromCharCode(full.charCodeAt(i) & 255, full.charCodeAt(i) >> 8)
  return $.process.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-EncodedCommand', btoa(utf16)], { env, ...init })
}
// Windows paths as the Mac code compares them: forward slashes, drive letter upper case,
// and Git Bash's /c/... spelled C:/...
const slashed = (p: string) =>
  p
    .replace(/\\/g, '/')
    .replace(/^\/([a-zA-Z])\//, (_, d: string) => `${d.toUpperCase()}:/`)
    .replace(/^([a-z]):\//, (_, d: string) => `${d.toUpperCase()}:/`)
async function removeFile($: EngineInterface, path: string) {
  if (await isWin($)) await ps($, 'Remove-Item -LiteralPath $env:MODS_PATH -Force -ErrorAction SilentlyContinue', { MODS_PATH: path })
  else await $.process.run(['/bin/rm', '-f', path])
}
// Opens a file with its default app. Explorer wants backslashes in a file path.
async function openFile($: EngineInterface, path: string) {
  if (await isWin($)) return ps($, 'Start-Process -FilePath $env:MODS_PATH', { MODS_PATH: path.replace(/\//g, '\\') }, { timeoutMs: 10_000 })
  return $.process.run(['/usr/bin/open', path], { timeoutMs: 10_000 })
}
// Appends text to a file, making its folder; waits while another writer holds the file.
const PS_APPEND = `$p=$env:MODS_PATH; $d=[IO.Path]::GetDirectoryName($p); if ($d) { [void][IO.Directory]::CreateDirectory($d) }
$t=[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String([Console]::In.ReadToEnd().Trim()))
for ($i=0; ; $i++) { try { [IO.File]::AppendAllText($p, $t, [Text.UTF8Encoding]::new($false)); break } catch { if ($i -ge 40) { throw }; Start-Sleep -Milliseconds 50 } }`

// The "Subagent Model Selector" pane: one card per subagent the mod looked at. It shows the task,
// Haiku's tier and confidence, the model the subagent ran on, the one it would have run on, and
// the dollars saved once it ends. A card opens to Haiku's whole answer and the detail file.

type On = Parameters<Register>[0]

const PANE = 'model-router'
// The name a person reads; the folder, switch key and /model-router keep the old name.
const PANE_TITLE = 'Subagent Model Selector'
const MAX_CARDS = 20

const ACCENT = '#d97757'
const GOOD = '#16a34a'
const BAD = '#dc2626'

const cardsAtom = atom({ plugin: 'model-router', key: 'cards' } as const, [] as PickCard[], { shape: 'cards-1' })
const openAtom = atom({ plugin: 'model-router', key: 'open' } as const, [] as string[], { shape: 'open-1' })
// How many judge calls run now: two subagents can start at once.
const busyAtom = atom({ plugin: 'model-router', key: 'busy' } as const, 0)
const offAtom = atom({ plugin: 'model-router', key: 'off' } as const, false)

// Module variables start over on a reload; the cards live in $.state.
let seq = 0
// The person closed the pane: the mod stops opening it until /model-router asks.
let closed = false
// switches.json says "model-router:hidden": the mod never opens the pane by itself.
let switchHidden = false

function resetPane() {
  seq = 0
  closed = false
  switchHidden = false
}

function setSwitchHidden(hidden: boolean) {
  switchHidden = hidden
}

/** asked: the person asked for the pane (a command, or Open in /mods). That always opens it. */
async function openPane($: EngineInterface, asked = false) {
  if (asked) closed = false
  else if (closed || switchHidden) return
  try {
    await $.ui.open({ id: PANE, title: PANE_TITLE })
  } catch {
    // The pane is a nicety: the routing never waits on it.
  }
}

async function closePane($: EngineInterface) {
  try {
    await $.ui.close({ id: PANE })
  } catch {
    // Not open.
  }
}

async function addCard($: EngineInterface, card: Omit<PickCard, 'id' | 'at'>): Promise<string> {
  const at = await $.clock.now()
  const list = (await read($, cardsAtom)) ?? []
  seq = Math.max(seq, ...list.map(c => Number(c.id) || 0)) + 1
  const id = String(seq)
  await update($, cardsAtom, l => [{ ...card, id, at }, ...(l ?? [])].slice(0, MAX_CARDS))
  return id
}

/** true when a judge call starts, false when it ends. */
async function setBusy($: EngineInterface, busy: boolean) {
  await update($, busyAtom, n => Math.max(0, (typeof n === 'number' ? n : 0) + (busy ? 1 : -1)))
}

async function setOff($: EngineInterface, off: boolean) {
  await update($, offAtom, () => off)
}

async function setCard($: EngineInterface, id: string, change: Partial<PickCard>) {
  await update($, cardsAtom, l => (l ?? []).map(c => (c.id === id ? { ...c, ...change } : c)))
}

// ---------- words ----------

/** Haiku, Sonnet or Opus from a model id; anything else as it is. */
function family(model: string | undefined): string {
  if (!model) return 'unknown'
  if (/haiku/i.test(model)) return 'Haiku'
  if (/sonnet/i.test(model)) return 'Sonnet'
  if (/opus/i.test(model)) return 'Opus'
  if (/fable/i.test(model)) return 'Fable'
  return model
}

const TIER_WORD = { fast: 'simple', balanced: 'everyday', deep: 'hard' } as const
const TIER_DOOR = { fast: 0, balanced: 1, deep: 2 } as const

const doorOf = (model: string | undefined) => {
  const f = family(model)
  return f === 'Haiku' ? 0 : f === 'Sonnet' ? 1 : f === 'Opus' ? 2 : null
}

const cut = (s: string, n: number) => (s.length > n ? `${s.slice(0, Math.max(0, n - 1))}…` : s)
const money = (v: number) => `$${Math.abs(v) < 0.01 ? Math.abs(v).toFixed(4) : Math.abs(v).toFixed(2)}`
const conf = (v: number | null | undefined) => (typeof v === 'number' ? v.toFixed(2) : 'not given')

// ---------- hooks ----------

function noop() {}

function registerPane(on: On) {
  on('ui.close', async ($, e, next) => {
    if (e.id === PANE && e.origin.kind === 'person') closed = true
    return next(e)
  }).catch(($, e, next) => next(e))

  on('ui.press', { plugin: NAME }, async ($, e, next) => {
    if (e.element.startsWith('card-')) {
      const id = e.element.slice('card-'.length)
      await update($, openAtom, l => ((l ?? []).includes(id) ? (l ?? []).filter(x => x !== id) : [...(l ?? []), id]))
      return { element: e.element }
    }
    if (e.element.startsWith('file-')) {
      const id = e.element.slice('file-'.length)
      const card = ((await read($, cardsAtom)) ?? []).find(c => c.id === id)
      if (card?.detail) await openFile($, card.detail).catch(() => undefined)
      return { element: e.element }
    }
    return next(e)
  })

  on('ui.render', { component: 'Pane', requestId: PANE }, async ($, e) => {
    const els = $.ui.resolve(e)
    const { Box, Text, Button } = els
    if (await read($, offAtom)) return <Text dimColor>Turned off. Open /mods to turn it on.</Text>
    // Svg draws on desktop, the editor and mobile; the terminal gets a glyph.
    const Svg = e.surface !== 'terminal' && 'Svg' in els ? els.Svg : null
    const width = Math.max(32, e.props.bodyColumns)
    const cards = (await read($, cardsAtom)) ?? []
    const open = (await read($, openAtom)) ?? []
    const busy = ((await read($, busyAtom)) ?? 0) > 0
    const cw = width - 4

    const ended = cards.filter(c => typeof c.saved === 'number')
    const saved = ended.reduce((n, c) => n + (c.saved ?? 0), 0)
    const moved = cards.filter(c => c.outcome === 'moved' || c.outcome === 'forced').length
    const last = cards.find(c => c.ran)
    const tiles = [
      { label: 'Subagents', value: String(cards.length) },
      { label: 'Moved', value: String(moved) },
      { label: saved < 0 ? 'Extra cost' : 'Saved', value: money(saved) },
    ]
    const tileW = Math.floor((width - (tiles.length - 1)) / tiles.length)

    const mascot = Svg ? (
      <Box key="mascot" width={12} flexShrink={0}>
        <Svg
          source={dispatcherSvg(busy, busy ? null : doorOf(last?.ran))}
          alt="Claude dispatcher with a signal paddle and three doors"
          width={72}
          height={48}
        />
      </Box>
    ) : (
      <Box key="mascot" width={6} flexShrink={0}>
        <Text color={ACCENT}>{busy ? '▟█▙⚑' : '▟█▙ '}</Text>
      </Box>
    )

    const card = (c: PickCard) => {
      const isOpen = open.includes(c.id)
      const live = c.phase === 'judging' || c.phase === 'running'
      const mark = c.phase === 'failed' ? '✗' : c.phase === 'done' ? '✓' : '●'
      const door = c.tier ? DOOR_COLORS[TIER_DOOR[c.tier]] : undefined
      const said = c.phase === 'judging' ? 'Haiku is reading the task…' : c.tier ? `Haiku said ${TIER_WORD[c.tier]} work · confidence ${conf(c.confidence)}` : 'Haiku gave no answer'
      const ranLine =
        c.ran === undefined
          ? ''
          : c.ran === c.would
            ? `Ran on ${family(c.ran)} · same as without the mod`
            : `Ran on ${family(c.ran)} · would have run on ${family(c.would)}`
      const end =
        c.phase === 'judging'
          ? { text: 'Judging', color: ACCENT }
          : c.phase === 'running'
            ? { text: 'Running', color: ACCENT }
            : c.phase === 'failed'
              ? { text: 'Did not start', color: BAD }
              : typeof c.saved === 'number'
                ? c.saved >= 0
                  ? { text: `Saved ${money(c.saved)}`, color: GOOD }
                  : { text: `Cost ${money(c.saved)} more`, color: BAD }
                : { text: 'Done', color: GOOD }
      return (
        <Box
          key={`c-${c.id}`}
          flexDirection="column"
          width={width}
          marginBottom={1}
          borderStyle="round"
          borderColor={live ? ACCENT : undefined}
          borderDimColor={!live}
          paddingX={1}
        >
          <Box flexDirection="row" justifyContent="space-between" width={cw}>
            <Box width={cw - 2}>
              <Text bold wrap="truncate-end">
                {cut(c.task || 'Subagent', cw - 2)}
              </Text>
            </Box>
            <Text bold color={c.phase === 'failed' ? BAD : live ? ACCENT : GOOD}>
              {mark}
            </Text>
          </Box>
          <Text dimColor wrap="wrap">
            {`${c.agentType} · ${said}`}
          </Text>
          {ranLine ? (
            <Text wrap="wrap">
              <Text color={door ?? ACCENT}>{'■ '}</Text>
              {ranLine}
            </Text>
          ) : null}
          {c.why ? (
            <Text dimColor wrap="wrap">
              {c.why}
            </Text>
          ) : null}
          <Box flexDirection="row" justifyContent="space-between" width={cw}>
            <Text bold color={end.color}>
              {end.text}
            </Text>
            <Button key={`card-${c.id}`} plain dimColor onPress={noop}>
              {isOpen ? '▾ Hide details' : '▸ Details'}
            </Button>
          </Box>
          {isOpen ? (
            <Box key={`d-${c.id}`} flexDirection="column" width={cw} marginTop={1}>
              <Text bold>Haiku's answer</Text>
              <Text wrap="wrap">{c.judge ? c.judge : 'No answer came back.'}</Text>
              {typeof c.judgeMs === 'number' ? <Text dimColor>{`Took ${(c.judgeMs / 1000).toFixed(1)} s`}</Text> : null}
              {c.policy ? <Text dimColor wrap="wrap">{`Rule: ${c.policy}`}</Text> : null}
              {typeof c.risky === 'number' ? <Text dimColor>{`Risk score: ${c.risky.toFixed(2)}`}</Text> : null}
              {c.costBefore != null && c.costAfter != null ? (
                <Text dimColor wrap="wrap">{`List price: ${money(c.costBefore)} on ${family(c.would)}, ${money(c.costAfter)} on ${family(c.ran)}`}</Text>
              ) : null}
              <Text bold>Task</Text>
              <Text dimColor wrap="wrap">
                {c.prompt || c.task}
              </Text>
              {c.detail ? (
                <Text dimColor wrap="wrap">
                  {c.detail}
                </Text>
              ) : null}
              {c.detail ? <Button key={`file-${c.id}`} label="Open detail file" onPress={noop} /> : null}
            </Box>
          ) : null}
        </Box>
      )
    }

    return (
      <Box flexDirection="column" width={width}>
        <Box key="header" flexDirection="row" gap={1} width={width} marginBottom={1}>
          {mascot}
          <Box flexDirection="column" width={width - 13}>
            <Text bold color={busy ? ACCENT : undefined}>
              {busy ? 'Haiku is picking a model…' : PANE_TITLE}
            </Text>
            <Text dimColor wrap="wrap">
              Haiku reads each subagent task and picks Haiku, Sonnet or Opus.
            </Text>
          </Box>
        </Box>
        <Box key="tiles" flexDirection="row" gap={1} width={width} marginBottom={1}>
          {tiles.map(t => (
            <Box key={`t-${t.label}`} flexDirection="column" borderStyle="round" paddingX={1} width={tileW}>
              <Text dimColor wrap="truncate-end">
                {t.label}
              </Text>
              <Text bold color={ACCENT} wrap="truncate-end">
                {t.value}
              </Text>
            </Box>
          ))}
        </Box>
        {cards.length === 0 ? (
          <Text key="empty" dimColor wrap="wrap">
            Cards show up here when Claude starts a subagent.
          </Text>
        ) : (
          cards.map(card)
        )}
      </Box>
    )
  })
}

// Module variables reset on a reload.
let home = ''
let session = ''
let timerStarted = false

// The /mods switchboard: "model-router": false turns the mod off in every chat, and
// "model-router:hidden": true keeps the pane shut until it is asked for. Read only.
let off = false
let hidden = false
let switchError = ''

async function readSwitch($: EngineInterface) {
  let now = off
  let nowHidden = hidden
  try {
    const path = `${$.plugin.root.replace(/\\/g, '/').split('/.claude/')[0] ?? ''}/.claude/mods/switches.json`
    const json = (await $.fs.exists(path)) ? (JSON.parse(String(await $.fs.read(path))) as Record<string, unknown>) : {}
    now = json[NAME] === false
    nowHidden = json[`${NAME}:hidden`] === true
    switchError = ''
  } catch (err) {
    // A broken file changes nothing. Logged once, not every 3 seconds.
    const said = err instanceof Error ? err.message : String(err)
    if (said !== switchError) void log($, `switches.json not read, nothing changed: ${said}`)
    switchError = said
  }
  if (nowHidden !== hidden) {
    hidden = nowHidden
    setSwitchHidden(hidden)
    if (hidden) await closePane($)
  }
  const flipped = now !== off
  off = now
  if (flipped) {
    await setOff($, now)
    if (now) await closePane($)
  }
}

// Open in /mods writes an empty file named for this mod and this chat: open the pane, remove the file.
async function checkOpen($: EngineInterface) {
  if (!session || !home) return
  const path = `${home}/.claude/mods/.open-${NAME}-${session}`
  if (!(await $.fs.exists(path).catch(() => false))) return
  await removeFile($, path)
  if (!off) await openPane($, true)
}

// Stably's marker can stay on disk as {"active":false} when its rm fails, so
// only `active: true` counts. A missing, unreadable or bad file is Stably off.
async function stablyActive($: EngineInterface) {
  try {
    const path = `${home}/.claude/mods-logs/.stably-${session}`
    if (!(await $.fs.exists(path))) return false
    const json = JSON.parse(String(await $.fs.read(path))) as Record<string, unknown>
    return json.active === true
  } catch {
    return false
  }
}

const logPath = () => `${home}/.claude/mods-logs/${NAME}.log`
const ledgerPath = () => `${home}/.claude/mods-logs/savings.jsonl`
const detailDir = () => `${home}/.claude/mods-logs/${NAME}`

// Why the shell append stopped working, once it has; 'told' once the log says so.
let fellBack = ''

// $.fs has no append, and a read-then-write can drop another mod's line, so the
// shell appends. If the host will not run it, a read-then-write still writes.
async function append($: EngineInterface, path: string, line: string) {
  const text = line.endsWith('\n') ? line : `${line}\n`
  try {
    // Once the shell append has failed, do not wait on it again.
    if (fellBack) throw new Error(fellBack)
    // Windows has no /bin/sh: PowerShell appends, the text sent as base64.
    const r = (await isWin($))
      ? await ps($, PS_APPEND, { MODS_PATH: path }, { stdin: b64(text), timeoutMs: 10_000 })
      : await $.process.run(['/bin/sh', '-c', 'mkdir -p "$(dirname "$1")" && cat >> "$1"', 'sh', path], {
          stdin: text,
          timeoutMs: 5000,
        })
    if (r.exitCode === 0) return
    throw new Error(`exit ${r.exitCode}: ${r.stderr.slice(0, 200)}`)
  } catch (err) {
    if (!fellBack) fellBack = `shell append failed, using read and write: ${err instanceof Error ? err.message : String(err)}`
    const old = (await $.fs.exists(path)) ? String(await $.fs.read(path)) : ''
    await $.fs.write(path, old + text)
  }
}

async function log($: EngineInterface, line: string) {
  try {
    if (fellBack && fellBack !== 'told') {
      const why = fellBack
      fellBack = 'told'
      line = `${why}\n${line}`
    }
    await append($, logPath(), `${new Date(await $.clock.now()).toISOString()} ${line}`)
  } catch {
    // Nowhere left to report it.
  }
}

/** Home, session id and the switch timer, whichever hook runs first. */
async function ready($: EngineInterface) {
  if (!home) home = $.plugin.root.replace(/\\/g, '/').split('/.claude/')[0] ?? ''
  if (!session) session = await $.session.id().catch(() => '')
  if (!timerStarted) {
    timerStarted = true
    await readSwitch($).catch(() => undefined)
    $.clock.every(3000, () => {
      void readSwitch($)
        .then(() => checkOpen($))
        .catch(err => log($, `switch poll: ${String(err)}`))
    })
  }
}

/** A pick waiting for its subagent's run to end, to be priced and logged. */
type Pick = {
  toolUseId: string | null
  subagentType: string
  description: string
  replaced: string
  model: string
  changed: boolean
  reason: string
  decision: string
  router: string
  helper: { model: string; in: number; out: number | null } | null
  steps: StepUsage[]
  /** The pane's card for this subagent. */
  cardId: string | null
}


// Set once by register from the plugin's options.
type Config = {
  timeoutMs: number
  routeSubagentModel: boolean
  routeMainEffort: boolean
  logDecisions: boolean
  policy: PolicyConfig
}
let cfg: Config

/**
 * How long a judge call may take. Haiku answered in 1.2 to 1.3 s in the live
 * test; the old 800 ms budget was sized for Jev and would end every call.
 */
const DEFAULT_TIMEOUT_MS = 8000

// The judge's JSON is about 60 tokens; this leaves room for a stray sentence.
const JUDGE_MAX_TOKENS = 200

// The setup line is written once, at the first judge call.
let announced = false

/**
 * Asks Haiku which tier a task needs. Returns the decision (null when none
 * came back or it could not be read) and what the judge call used.
 */
async function classify(
  $: EngineInterface,
  state: JudgeState,
): Promise<{ decision: Decision | null; helper: Pick['helper']; router: string; ms: number; text: string }> {
  if (!announced) {
    announced = true
    const setup = describeSetup(
      { subagentModel: cfg.routeSubagentModel, mainEffort: cfg.routeMainEffort, mainModel: false },
      cfg.timeoutMs,
    )
    await log($, setup)
    if (cfg.logDecisions) $.ui.log(`[${NAME}] ${setup}`)
  }
  const startedAt = await $.clock.now()
  let decision: Decision | null = null
  let helper: Pick['helper'] = null
  let text = ''
  try {
    const result = await $.model.complete({
      model: JUDGE_MODEL,
      system: JUDGE_SYSTEM,
      prompt: judgePrompt(state),
      maxTokens: JUDGE_MAX_TOKENS,
      effort: 'low',
      timeoutMs: cfg.timeoutMs,
    })
    // No usd here: Savings Proof reads a helper's usd as a billed amount, and
    // this is list price. It prices the helper itself from the model id.
    const used = result.usage
    if (used) {
      helper = {
        model: JUDGE_MODEL_ID,
        in: used.input_tokens + used.cache_read_input_tokens + used.cache_creation_input_tokens,
        out: used.output_tokens,
      }
    }
    if (result.isAnswered) {
      text = result.text
      decision = readJudgement(result.text)
      if (!decision) await log($, `judge answer unreadable, model kept: ${JSON.stringify(result.text.slice(0, 200))}`)
    } else {
      const why = result.reason === 'api-error' ? `api-error ${result.status ?? ''}`.trim() : result.reason
      await log($, `judge gave no answer (${why}), model kept`)
    }
  } catch (error) {
    await log($, `judge call refused, model kept: ${String(error)}`)
  }
  const ms = (await $.clock.now()) - startedAt
  return { decision, helper, router: 'haiku', ms, text }
}

// Said once per hook, so the log shows which hooks fire in this app.
const heard = new Set<string>()
async function first($: EngineInterface, hook: string, where: string) {
  if (heard.has(hook)) return
  heard.add(hook)
  await log($, `first ${hook} (${where})`)
}

// Main-loop effort, only when routeMainEffort is on.
let pending = pendingDecisions()
let appliedTurnId: string | undefined
let applied: { effort?: Effort } | null = null
let lastMainCacheRead: number | null = null
let effortChange: { turnId: string; before: number | null; to: Effort } | null = null

// Subagent picks, by agentId, until the run ends.
const picks = new Map<string, Pick>()
// Every routed subagent's card, by agentId, so the card ends with the run, ledger line or not.
const cardOf = new Map<string, string>()
const recent: string[] = []
let sessionSaved = 0
let sessionPicks = 0

async function writeLedger(
  $: EngineInterface,
  agentId: string,
  pick: Pick,
  turnUsage: (StepUsage & { model: string }) | null,
) {
  const usage = pick.steps.length > 0 ? sumUsage(pick.steps) : turnUsage
  const tokens = usage ? totalTokens(usage) : 0
  const costBefore = runCost(pick.replaced, pick.steps, turnUsage)
  const costAfter = runCost(pick.model, pick.steps, turnUsage)
  const saved = costBefore !== null && costAfter !== null ? costBefore - costAfter : null
  const now = new Date(await $.clock.now()).toISOString()
  const stamp = now.replace(/[:]/g, '').replace('T', '-').slice(0, 17)
  const detail = `${detailDir()}/${stamp}-${agentId.slice(0, 8)}.md`
  const replaced = canonicalModel(pick.replaced)
  const model = canonicalModel(pick.model)
  const money = (v: number | null) => (v === null ? 'unknown' : `$${usd(v).toFixed(6)}`)

  const line = {
    ts: now,
    session,
    tool_use_id: pick.toolUseId,
    mod: NAME,
    action: pick.changed
      ? `${pick.subagentType} subagent on ${model}, not ${replaced}${saved === null ? '' : `, ~$${usd(saved).toFixed(4)} ${saved >= 0 ? 'less' : 'more'}`}`
      : `${pick.subagentType} subagent kept ${replaced}`,
    // A model swap saves dollars, not tokens: the run read the same tokens
    // either way. The dollar difference is in cost_usd.
    before: tokens,
    after: tokens,
    helper: pick.helper,
    measured: 'estimated',
    detail,
    model,
    replaced,
    changed: pick.changed,
    answered_by: turnUsage?.model ?? null,
    cost_usd: {
      before: costBefore === null ? null : usd(costBefore),
      after: costAfter === null ? null : usd(costAfter),
      saved: saved === null ? null : usd(saved),
    },
    router: pick.router,
  }
  await append($, ledgerPath(), JSON.stringify(line))

  sessionPicks += 1
  if (saved !== null) sessionSaved += saved
  recent.push(`${pick.subagentType}: ${pick.changed ? `${replaced} -> ${model}` : `kept ${replaced}`}, saved ${money(saved)}`)

  const body = [
    `# ${TITLE}: ${pick.subagentType} subagent`,
    '',
    `- Time: ${now}`,
    `- Task: ${pick.description || 'no description'}`,
    `- Decision (${pick.router}): ${pick.decision}`,
    `- Policy: ${pick.reason}`,
    `- Model before: ${replaced}. Model after: ${model}. Changed: ${pick.changed ? 'yes' : 'no'}.`,
    `- Model the API reported: ${turnUsage?.model ?? 'unknown'}`,
    `- Requests seen by turn.step: ${pick.steps.length}${pick.steps.length === 0 ? ' (priced from the run total, short-prompt rate)' : ''}`,
    usage
      ? `- Tokens: ${usage.input_tokens} in, ${usage.output_tokens} out, ${usage.cache_read_input_tokens} cache read, ${usage.cache_creation_input_tokens} cache write`
      : '- Tokens: none reported',
    `- Cost on ${replaced}: ${money(costBefore)}. Cost on ${model}: ${money(costAfter)}. Difference: ${money(saved)}.`,
    `- Prices: list price per million tokens, cached ${PRICE_DATE}. Cache writes at the 5-minute rate.`,
    '- Estimate: the same tokens priced on both models. A different model may use a different number of tokens.',
    '',
  ].join('\n')
  await append($, detail, body)
  await log($, `ledger: ${line.action}`)
  if (pick.cardId) {
    await setCard($, pick.cardId, {
      phase: 'done',
      costBefore: line.cost_usd.before,
      costAfter: line.cost_usd.after,
      saved: line.cost_usd.saved,
      detail,
    }).catch(() => undefined)
  }
}

const BAR_NAME = (m: string) => family(canonicalModel(m))

/** The card's sentence: why the subagent moved or stayed, in plain words. */
export function explain(
  decision: Decision | null,
  current: string,
  model: string | null,
  policy: PolicyConfig,
): { outcome: Outcome; why: string } {
  if (!decision) return { outcome: 'no-answer', why: `Haiku gave no answer, so it kept ${BAR_NAME(current)}.` }
  const c = decision.confidence
  const sure = c === null ? 'no confidence given' : `confidence ${c.toFixed(2)}`
  if (decision.risky !== null && decision.risky > 0.7) {
    return model
      ? { outcome: 'forced', why: `Haiku saw risk (${decision.risky.toFixed(2)}), so it went to ${BAR_NAME(model)}.` }
      : { outcome: 'agreed', why: `Haiku saw risk, and ${BAR_NAME(current)} is already the top model.` }
  }
  if (model) return { outcome: 'moved', why: `Moved to ${BAR_NAME(model)}: ${sure}, over the bar.` }
  const wanted = TIER_ORDER.indexOf(decision.tier)
  const have = rankOf(current, policy.tiers)
  if (have === null || have === wanted || policy.tiers[decision.tier] === current) {
    return { outcome: 'agreed', why: `Kept ${BAR_NAME(current)}: Haiku agrees it fits (${sure}).` }
  }
  const down = wanted < have
  const bar = down ? policy.minDowngradeConfidence : policy.minUpgradeConfidence
  return {
    outcome: 'under-bar',
    why:
      c === null
        ? `Kept ${BAR_NAME(current)}: Haiku wanted ${BAR_NAME(policy.tiers[decision.tier])} but gave no confidence.`
        : `Kept ${BAR_NAME(current)}: confidence ${c.toFixed(2)} under the ${bar} bar${down ? '' : ' to move up'}.`,
  }
}

export const register: Register = (on, options) => {
  const number = (key: string, fallback: number) =>
    typeof options[key] === 'number' ? (options[key] as number) : fallback
  const flag = (key: string, fallback: boolean) =>
    typeof options[key] === 'boolean' ? (options[key] as boolean) : fallback
  const named = (key: string, fallback: string) =>
    typeof options[key] === 'string' && options[key] ? (options[key] as string) : fallback

  cfg = {
    timeoutMs: number('timeoutMs', DEFAULT_TIMEOUT_MS),
    routeSubagentModel: flag('routeSubagentModel', true),
    // Off by default: a mid-chat effort change can throw the message cache away.
    routeMainEffort: flag('routeMainEffort', false),
    logDecisions: flag('logDecisions', true),
    policy: {
      tiers: {
        fast: named('fastModel', 'claude-haiku-5-5'),
        balanced: named('balancedModel', 'claude-sonnet-5-5'),
        deep: named('deepModel', 'claude-opus-5-5'),
      },
      minUpgradeConfidence: number('minUpgradeConfidence', 0.3),
      minDowngradeConfidence: number('minDowngradeConfidence', 0.6),
    },
  }
  const { routeSubagentModel, routeMainEffort, logDecisions, policy } = cfg

  // A load starts clean: a reload must not keep the last load's state or picks.
  fellBack = ''
  home = ''
  session = ''
  timerStarted = false
  off = false
  hidden = false
  switchError = ''
  announced = false
  heard.clear()
  pending = pendingDecisions()
  appliedTurnId = undefined
  applied = null
  lastMainCacheRead = null
  effortChange = null
  picks.clear()
  cardOf.clear()
  resetPane()
  recent.length = 0
  sessionSaved = 0
  sessionPicks = 0

  registerPane(on)

  on('session.start', async ($, e, next) => {
    await ready($)
    await $.command.register({
      name: NAME,
      description: 'Model Router: Haiku picks each subagent model. Shows what it picked and the saving. pane: open the pane',
      argumentHint: '[pane]',
    })
    return next(e)
  })

  on('command.run', { command: NAME }, async ($, e) => {
    await ready($)
    if (off) return { text: `${TITLE} is off. Turn it on with /mods.` }
    await openPane($, true)
    if (e.args.trim().toLowerCase() === 'pane') {
      return { text: `${TITLE}: pane open. This chat: ${sessionPicks} picks logged, about $${usd(sessionSaved).toFixed(4)} saved.` }
    }
    const lines = [
      `${TITLE} is on.`,
      `Judge: ${JUDGE_MODEL_ID} (JSON tier and confidence). Moves down only at confidence ${policy.minDowngradeConfidence} or more, up at ${policy.minUpgradeConfidence} or more. Time limit ${cfg.timeoutMs}ms.`,
      `Subagent model routing: ${routeSubagentModel ? 'on' : 'off'}. Main chat effort routing: ${routeMainEffort ? 'on' : 'off'}. Main chat model: never changed.`,
      `Tiers: ${policy.tiers.fast} / ${policy.tiers.balanced} / ${policy.tiers.deep}.`,
      `This chat: ${sessionPicks} picks logged, about $${usd(sessionSaved).toFixed(4)} saved at list price (${PRICE_DATE}).`,
      ...(recent.length > 0 ? ['Last picks:', ...recent.slice(-5).map(r => `  ${r}`)] : []),
      `Ledger: ${ledgerPath()}`,
    ]
    return { text: lines.join('\n') }
  })

  on('prompt.submit', async ($, e, next) => {
    await ready($)
    if (off) return next(e)
    await first($, 'prompt.submit', 'main')
    if (!routeMainEffort) return next(e)

    // A slash command alone gives the decision model only the command's name.
    if (bareCommand(e.text)) {
      pending.put(null)
      return next(e)
    }
    const { decision, ms } = await classify($, { prompt: e.text })
    await log($, `main prompt: ${describeDecision(decision, ms)}`)
    pending.put(decision)
    return next(e)
  }).catch(($, e, next) => next(e))

  on('turn.step', async function* ($, e, next) {
    await ready($)
    if (off) return yield* next(e)
    await first($, e.agentId ? 'turn.step:agent' : 'turn.step:main', e.agentId ?? 'main')

    // A picked subagent: keep each request's counts, for a per-request price.
    if (e.agentId) {
      const result = yield* next(e)
      const pick = picks.get(e.agentId)
      if (pick && result.usage) pick.steps.push(result.usage)
      return result
    }

    if (!routeMainEffort) return yield* next(e)

    // Every request after the first reuses what the turn settled on.
    if (e.index > 0 && e.turnId === appliedTurnId) {
      return yield* next(applied ? { ...e, ...applied } : e)
    }

    const decision = pending.take()
    appliedTurnId = e.turnId
    applied = null

    // Stably owns effort while its word is in the prompt.
    if (await stablyActive($)) {
      await log($, 'main effort left alone: Stably is on for this turn')
      return yield* next(e)
    }

    // The model is never changed here; only effort is read from the routing.
    const routing = route(decision, { model: e.model, effort: e.effort }, policy)
    if (routing.effort) applied = { effort: routing.effort }
    if (logDecisions) $.ui.status(describeStatus(decision, applied))
    if (!applied) {
      await log($, `main effort kept: ${routing.reason}`)
      return yield* next(e)
    }
    effortChange = { turnId: e.turnId, before: lastMainCacheRead, to: routing.effort as Effort }
    await log($, `main effort ${String(e.effort)} -> ${routing.effort}: ${routing.reason}`)
    return yield* next({ ...e, ...applied })
  })

  on('agent.spawn', async ($, e, next) => {
    await ready($)
    if (off) return next(e)
    await first($, 'agent.spawn', e.subagentType)

    const asked = e.model && e.model !== 'inherit' ? e.model : undefined
    // The task's own words, so parallel spawns of one type can be told apart in the log.
    const task = e.description ? ` "${e.description.replace(/\s+/g, ' ').slice(0, 80)}"` : ''
    await log(
      $,
      `spawn ${e.subagentType}${task}: model ${asked ?? 'not set'}, parent ${e.parentModel}${e.fork ? ', fork' : ''}${e.resume ? ', resume' : ''}${e.workflow ? `, workflow #${e.workflow.agentIndex}` : ''}`,
    )

    // A fork inherits its parent's model; a resume keeps its own.
    if (!routeSubagentModel || e.fork || e.resume) return next(e)

    // The pane's card goes up before Haiku answers, so the judging shows.
    const cardId = await addCard($, {
      agentType: e.subagentType,
      task: e.description,
      prompt: e.prompt.slice(0, 1200),
      phase: 'judging',
    }).catch(() => null)
    await setBusy($, true).catch(() => undefined)
    void openPane($)
    let judged: Awaited<ReturnType<typeof classify>>
    try {
      judged = await classify($, {
        prompt: e.prompt,
        description: e.description,
        agentType: e.subagentType,
      })
    } finally {
      await setBusy($, false).catch(() => undefined)
    }
    const { decision, helper, router, ms, text } = judged
    const said = describeDecision(decision, ms)
    await log($, `judge (${e.subagentType}${task}): ${said}`)
    if (logDecisions) $.ui.log(`[${NAME}] judge (${e.subagentType}): ${said}`)

    // The subagent's own model wins when the caller named one; otherwise it
    // would inherit the parent's, so that is what a change is measured from.
    // The Agent tool takes no effort, so only the model is ours to set here.
    const current = asked ?? e.parentModel
    // Effort is dropped before routing: an effort answer alone would count as
    // a change and hide the "kept, wanted" reason in the log.
    const modelOnly = decision ? { ...decision, effort: null, effortConfidence: null } : null
    const { model, reason } = route(modelOnly, { model: current }, policy)
    const ran = model ?? current
    const { outcome, why } = explain(decision, current, model, policy)
    if (cardId) {
      await setCard($, cardId, {
        phase: 'running',
        tier: decision?.tier,
        confidence: decision?.confidence ?? null,
        risky: decision?.risky ?? null,
        ran: canonicalModel(ran),
        would: canonicalModel(current),
        outcome,
        why,
        policy: reason,
        judge: text.slice(0, 2000),
        judgeMs: Math.round(ms),
      }).catch(() => undefined)
    }
    const result = await next(model ? { ...e, model } : e)

    await log($, `${e.subagentType}${task}: ${model ? `${current} -> ${model}` : `kept ${current}`}: ${reason}`)
    if (logDecisions) {
      $.ui.log(`[${NAME}] ${e.subagentType} ${model ? `-> ${model}` : `kept ${current}`}: ${reason}`)
      $.ui.status(`router · ${e.subagentType} → ${canonicalModel(ran)}`)
    }

    if (cardId && (result.deny !== undefined || !result.agentId)) {
      await setCard($, cardId, { phase: result.deny !== undefined ? 'failed' : 'done' }).catch(() => undefined)
    }
    if (cardId && result.deny === undefined && result.agentId) cardOf.set(result.agentId, cardId)

    // Only a started subagent with an id can be priced when its run ends.
    if (result.deny === undefined && result.agentId && decision) {
      const toolUseId = e.workflow
        ? `${e.tool_use_id || `wf:${e.workflow.runId}`}#${e.workflow.agentIndex}`
        : e.tool_use_id || null
      picks.set(result.agentId, {
        toolUseId,
        subagentType: e.subagentType,
        description: e.description,
        replaced: current,
        model: ran,
        changed: Boolean(model),
        reason,
        decision: said,
        router,
        helper,
        steps: [],
        cardId,
      })
    }
    return result
  }).catch(($, e, next) => next(e))

  on('turn.complete', async ($, e, next) => {
    await ready($)
    if (off) return next(e)
    await first($, e.agentId ? 'turn.complete:agent' : 'turn.complete:main', e.agentId ?? 'main')

    if (!e.agentId) {
      // An effort change can throw the message cache away: log cache_read for
      // the turn before it and the turn it ran in.
      const read = e.usage ? e.usage.cache_read_input_tokens : null
      if (effortChange && effortChange.turnId === e.turnId) {
        await log($, `effort -> ${effortChange.to}: cache_read before ${effortChange.before ?? 'unknown'}, after ${read ?? 'unknown'}`)
        effortChange = null
      }
      lastMainCacheRead = read
      return next(e)
    }

    const cardId = cardOf.get(e.agentId)
    if (cardId) {
      cardOf.delete(e.agentId)
      // A run with no ledger line (no judge answer) ends here; a priced one ends in writeLedger.
      if (!picks.has(e.agentId)) await setCard($, cardId, { phase: e.reason === 'answer' ? 'done' : 'failed' }).catch(() => undefined)
    }
    const pick = picks.get(e.agentId)
    if (pick) {
      // One line per pick: a resumed run of the same agent is not counted again.
      picks.delete(e.agentId)
      void writeLedger($, e.agentId, pick, e.usage ?? null).catch(err => log($, `ledger: ${String(err)}`))
    }
    return next(e)
  })
}
