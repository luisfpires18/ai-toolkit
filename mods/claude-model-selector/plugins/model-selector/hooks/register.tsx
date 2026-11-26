import type { EngineInterface, Register, SessionMessage } from 'claude-code'

import type { Family, Hold, Last, Level, Seen, Track } from '../types'

// Model Selector 0.4.0.
// Each prompt waits before Claude starts. Sonnet on medium reads it and picks a model and an effort
// with the framework from the video.
// Prompts 1 to 3 of a chat: a pop-up offers the model and the effort. Switch or Keep.
// From prompt 4: the model stays, because a model change re-reads the whole chat at full price.
// Only the effort can still change, because that keeps the cache.
// When the person says the output failed, the mod walks the "when to switch" steps:
// miss 1 rewind, miss 2 and 3 raise the effort one level, miss 4 hand off to a new chat one model up.
// The pick goes on every main-chat request through turn.step. Settings are never written.
// Helpers keep their own models.
// A model or effort picked by hand in the app wins. The mod reads the app's picker once a second and lets go
// at once, so the line under the prompt box goes away with no wait for the next message.
// A side panel shows what the next request uses and what the last request used. It has an on and off switch,
// a model picker and an effort picker. A button above the prompt box opens it.
// A pick in the panel that equals the app's picker needs no hold and no line. A pick that differs is held and named.

const HOLD = { plugin: 'model-selector', key: 'hold' } as const
const TRACK = { plugin: 'model-selector', key: 'track' } as const
const SEEN = { plugin: 'model-selector', key: 'seen' } as const
const LAST = { plugin: 'model-selector', key: 'last' } as const
const NAME = 'model-selector'
// The side panel's id and title.
const PANE = 'model-selector'
const PANE_TITLE = 'Model Selector'

const FAMILIES: readonly Family[] = ['haiku', 'sonnet', 'opus', 'fable']
const LEVELS: readonly Level[] = ['low', 'medium', 'high', 'xhigh', 'max']
const MODEL_NAMES: Record<Family, string> = { haiku: 'Haiku', sonnet: 'Sonnet', opus: 'Opus', fable: 'Fable' }
const LEVEL_WORDS: Record<Level, string> = { low: 'low', medium: 'medium', high: 'high', xhigh: 'extra high', max: 'max' }
const SHORT: Record<Level, string> = { low: 'Low', medium: 'Med', high: 'High', xhigh: 'XHigh', max: 'Max' }
const ACCENT = '#d97757'
const CACHE_WARN_TOKENS = 60_000
// The model pop-up shows for the first three prompts of a chat only.
const ASK_UNTIL = 3
// The mod never picks max and never raises to it: the video says max only adds cost.
const TOP_EFFORT: Level = 'xhigh'
// The model that reads each prompt and picks.
const PICKER_MODEL = 'sonnet'
const PICKER_EFFORT = 'medium' as const
// The app's new-chat link cuts the prompt at 14,336 characters.
const LINK_MAX = 14_000
// The first line of a handoff. The mod in the new chat reads it and takes the model with no pop-up.
const MARK = /^Model Selector: run this chat on (haiku|sonnet|opus|fable), (low|medium|high|extra high) effort\./im

type Mode = 'ask' | 'auto'
type Kind = 'task' | 'followup' | 'failure'
type Pick = { kind: Kind; model: Family; effort: Level; why: string }
type Target = { model: Family; effort: Level }
type Held = { text: string; human: boolean; first: boolean }
type Turn = Held & { manual: boolean; nowModel: string; nowEffort: Level | ''; count: number }

// ---- Windows ----
// The Mac build runs sh, pbcopy and open, which Windows does not have. On Windows the same
// jobs run as PowerShell scripts: values go in through env, text goes in as base64 on stdin.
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

// Module variables start over on a reload. The hold and the track live in $.state, the mode in $.store.
let home = ''
let enabled = true
let mode: Mode = 'ask'
let off = false
// "model-selector:mode": "auto" or "ask" in switches.json wins over the stored mode while it is there.
let fileMode: Mode | null = null
// A test key in switches.json, for checking the mod with no clicks:
// "model-selector:test": { "token": "some-secret-word", "answer": "first" | "keep", "open": false, "mode": "auto" | "ask",
//   "human": true, "pick": { "kind": "task", "model": "haiku", "effort": "low", "why": "..." } }
// It works only in a chat whose first prompt holds the token, so it never touches any other chat.
// answer: answers every pop-up. open false: a handoff is saved and copied but no chat opens.
// human: prompts that nobody typed count as typed. pick: stands in for the picker model's answer.
type Seam = { token: string; answer?: 'first' | 'keep'; open?: boolean; mode?: Mode; human?: boolean; pick?: unknown }
let seamCfg: Seam | null = null
let seamOn = false
// The prompt waiting for its pick at the turn's first request.
let held: Held | null = null
// What the main chat's last request named before this mod touched it.
let lastModel = ''
let lastEffort: Level | '' = ''
let lastLogged = ''
// The app's picker at the last one-second check. A change means the person moved it by hand.
let polledModel = ''
// The effort the app set for this chat at the last check. Null before the first check, '' when the app set none.
let polledFlag: string | null = null
let polling = false
// A pick in the panel or by command is a hand pick too: the next prompt gets no suggestion.
let handPicked = false
// What the last request used, as one string, so the state is written only on a change.
let lastSent = ''
// The line under the prompt box as last drawn. A change is logged, so a test can prove the redraw.
let footer = ''
// A handoff the person asked for. It is written when the turn ends.
let pendingHandoff: Target | null = null
let isWriting = false

const RULES = `You read one prompt a person sends to Claude and you answer three things: what kind of prompt it is, which Claude model fits it, and which effort level fits it.

KIND
- "failure": the person says Claude's last output is wrong, bad, failed or not what they asked for, or asks to do it again because it was not good.
- "followup": the prompt only approves, answers a question, or says to go on with earlier work (yes, go, ok, do it, option 2, thanks).
- "task": everything else. A new job or a new part of the job.

MODEL. Check in this order and stop at the first one that fits.
1. haiku: the task is simple, repetitive and easy to check. Summarization, classification, routing, tagging, pulling fields. Not for judgment calls.
2. sonnet: you can say exactly what done looks like in one sentence. A scoped job, a job the person repeats, or a skill with a clear, fixed workflow.
3. fable: the job is big and open-ended, and judgment and accuracy really matter. Both must be true. Fable costs twice as much as Opus.
4. opus: most tasks, and whenever you are not sure. Opus on medium effort is the right answer most of the time.

EFFORT. Ask these four questions in order and stop at the first yes.
1. Is it back and forth with Claude, or a simple task? -> low
2. Would a hidden mistake cost money, a client or a wrong decision? -> high
3. Is it a long, hard and critical job that the person hands off and walks away from? All three must be true. -> xhigh
4. Everything else -> medium
Never answer max.`

function currentMode(): Mode {
  return (seamOn ? seamCfg?.mode : undefined) ?? fileMode ?? mode
}

/** The test key, when this chat's first prompt holds its token. Null in every other chat. */
async function seam($: EngineInterface, text = ''): Promise<Seam | null> {
  if (!seamCfg) return null
  if (!seamOn) {
    if (text.includes(seamCfg.token)) seamOn = true
    else {
      try {
        const first = (await $.session.messages()).find(m => m.role === 'user' && m.text.trim())
        seamOn = Boolean(first?.text.includes(seamCfg.token))
      } catch {
        // No messages to read: the key stays off.
      }
    }
  }
  return seamOn ? seamCfg : null
}

function asFamily(v: unknown): Family | '' {
  if (typeof v !== 'string') return ''
  const t = v.toLowerCase()
  return FAMILIES.find(f => t.includes(f)) ?? ''
}

function asLevel(v: unknown): Level | '' {
  if (typeof v !== 'string') return ''
  const t = v.toLowerCase().replace(/[^a-z]/g, '')
  const n = t === 'extrahigh' ? 'xhigh' : t
  return (LEVELS as readonly string[]).includes(n) ? (n as Level) : ''
}

/** One level up, never past extra high. Null when there is no level left. */
function raised(effort: Level | ''): Level | null {
  const i = LEVELS.indexOf(effort || 'medium')
  const top = LEVELS.indexOf(TOP_EFFORT)
  return i < top ? LEVELS[i + 1]! : null
}

/** One level down for the bigger model, never under medium: Opus on high goes to Fable on medium. */
function lowered(effort: Level | ''): Level {
  const i = LEVELS.indexOf(effort || 'medium')
  return LEVELS[Math.max(1, i - 1)]!
}

/** The next model up. Null on the top model. */
function bigger(model: Family): Family | null {
  const i = FAMILIES.indexOf(model)
  return i < FAMILIES.length - 1 ? FAMILIES[i + 1]! : null
}

function label(model: Family, effort: Level | '') {
  return effort ? `${MODEL_NAMES[model]}, ${LEVEL_WORDS[effort]} effort` : MODEL_NAMES[model]
}

async function log($: EngineInterface, what: string, detail: unknown) {
  try {
    const path = `${home}/.claude/mods-logs/model-selector.log`
    const old = (await $.fs.exists(path)) ? String(await $.fs.read(path)) : ''
    const msg = detail instanceof Error ? detail.message : String(detail)
    await $.fs.write(path, `${old.slice(-40_000)}${new Date(await $.clock.now()).toISOString()} ${what}: ${msg}\n`)
  } catch {
    // Nowhere left to report it.
  }
}

async function readSwitch($: EngineInterface) {
  try {
    const path = `${home}/.claude/mods/switches.json`
    if (!(await $.fs.exists(path))) {
      off = false
      fileMode = null
      seamCfg = null
      return
    }
    const json = JSON.parse(String(await $.fs.read(path))) as Record<string, unknown>
    const was = off
    off = json[NAME] === false
    // Turning the mod off in /mods drops this chat's hold, so it comes back clean.
    if (off && !was) await setHold($, null)
    const m = json[`${NAME}:mode`]
    fileMode = m === 'auto' || m === 'ask' ? m : null
    const t = json[`${NAME}:test`] as Partial<Seam> | undefined
    const ok = t !== null && typeof t === 'object' && typeof t.token === 'string' && t.token.length >= 6
    if (ok) {
      seamCfg = {
        token: t.token!,
        answer: t.answer === 'first' || t.answer === 'keep' ? t.answer : undefined,
        open: t.open === false ? false : undefined,
        mode: t.mode === 'auto' || t.mode === 'ask' ? t.mode : undefined,
        human: t.human === true,
        pick: t.pick !== null && typeof t.pick === 'object' ? t.pick : undefined,
      }
    } else {
      seamCfg = null
      seamOn = false
    }
  } catch {
    // Keep the last answer.
  }
}

async function getHold($: EngineInterface): Promise<Hold | null> {
  const { value } = await $.state.get(HOLD)
  return value ?? null
}

function redraw($: EngineInterface) {
  try {
    $.ui.invalidate('ui.render')
  } catch {
    // The next state change redraws anyway.
  }
}

/** What the app's picker shows. Before the first stored value, it is what the last check read. */
async function getSeen($: EngineInterface): Promise<Seen | null> {
  const { value } = await $.state.get(SEEN)
  return value ?? (polledModel ? { model: polledModel, effort: asLevel(polledFlag) } : null)
}

async function getLast($: EngineInterface): Promise<Last | null> {
  const { value } = await $.state.get(LAST)
  return value ?? null
}

/** True when a pick is what the app's picker shows. Then the mod has nothing to hold and nothing to say. */
function matches(t: Target, s: Seen | null) {
  return Boolean(s && s.effort && asFamily(s.model) === t.model && s.effort === t.effort)
}

async function setHold($: EngineInterface, h: Hold | null) {
  // A pick that equals the app's picker needs no hold: the app already runs it.
  const next = h && matches(h, await getSeen($)) ? null : h
  await $.state.set(HOLD, next)
  redraw($)
}

async function getTrack($: EngineInterface): Promise<Track> {
  const { value } = await $.state.get(TRACK)
  return value ?? { fails: 0, failAt: 0, model: '', effort: '' }
}

async function setTrack($: EngineInterface, t: Track) {
  await $.state.set(TRACK, t)
}

// The app's own picker, read once a second. The model comes from the session. The effort comes from the settings
// the app hands this chat, which change the moment the person picks an effort, before any message is sent.
// A change means the person picked by hand: the mod lets go at once and the line under the prompt box goes away.
async function pollPicker($: EngineInterface) {
  if (polling) return
  polling = true
  try {
    const model = (await $.session.model()) || ''
    let flag = ''
    try {
      const f = (await $.settings.read({ source: 'flag' })) as { effortLevel?: unknown } | undefined
      flag = typeof f?.effortLevel === 'string' ? f.effortLevel : ''
    } catch {
      // No app settings to read here: only the model is watched.
    }
    const level = asLevel(flag)
    const isFirst = polledFlag === null
    const movedModel = Boolean(polledModel) && Boolean(model) && model !== polledModel
    const movedEffort = !isFirst && flag !== polledFlag && level !== ''
    if (model) polledModel = model
    polledFlag = flag
    const seen = (await $.state.get(SEEN)).value ?? null
    if (!seen) {
      // A check that runs while the app draws cannot store a value. The next check stores it.
      if (model) await $.state.set(SEEN, { model, effort: level }).catch(() => undefined)
      return
    }
    let next = seen
    if (movedModel) next = { ...next, model }
    if (movedEffort || (isFirst && level && !seen.effort)) next = { ...next, effort: level }
    if (next !== seen) await $.state.set(SEEN, next)
    if (!movedModel && !movedEffort) return
    if (await getHold($)) {
      await $.state.set(HOLD, null)
      await log($, 'released', movedModel ? `picker moved to ${model}` : `picker effort moved to ${level}`)
    }
    redraw($)
  } catch {
    // No session model to read here.
  } finally {
    polling = false
  }
}

// The on and off switch is stored for all chats. Each chat reads it again every 3 seconds.
async function readEnabled($: EngineInterface) {
  try {
    const v = (await $.store.get('enabled')) !== false
    if (v === enabled) return
    enabled = v
    if (!v) await $.state.set(HOLD, null)
    redraw($)
  } catch {
    // Keep the last answer.
  }
}

async function setEnabled($: EngineInterface, v: boolean) {
  await $.store.set('enabled', v)
  enabled = v
  if (!v) await $.state.set(HOLD, null)
  redraw($)
}

// What the last request really used. The panel shows it.
async function sent($: EngineInterface, model: string, effort: Level | '', by: Last['by']) {
  const sig = `${model}/${effort}/${by}`
  if (sig === lastSent) return
  lastSent = sig
  try {
    await $.state.set(LAST, { model, effort, by })
  } catch {
    // The panel shows the request before this one.
  }
}

/** A model and an effort in plain words. The model id is shown as it is when its family is not known. */
function say(model: string, effort: Level | '') {
  const fam = asFamily(model)
  const name = fam ? MODEL_NAMES[fam] : model || 'model not seen yet'
  return effort ? `${name}, ${LEVEL_WORDS[effort]} effort` : `${name}, effort not seen yet`
}

async function openPane($: EngineInterface) {
  try {
    const r = await $.ui.open({ id: PANE, title: PANE_TITLE })
    await log($, 'panel', r.isPlaced ? 'opened' : `not shown: ${r.reason}`)
    return r.isPlaced
  } catch (err) {
    await log($, 'panel', err)
    return false
  }
}

// A pick in the panel. A pick that equals the app's picker needs no hold, so no line shows under the prompt box.
// A pick that differs is held, and the line names it, because the app's picker now shows something else.
async function choose($: EngineInterface, what: 'model' | 'effort', value: string) {
  if (off || !enabled) return
  const hold = await getHold($)
  const seen = await getSeen($)
  const curModel = hold?.model ?? asFamily(seen?.model)
  const curEffort = hold?.effort ?? seen?.effort ?? ''
  const model = what === 'model' ? asFamily(value) : curModel
  const effort = (what === 'effort' ? asLevel(value) : curEffort) || 'medium'
  if (!model) {
    $.ui.toast('Pick a model first.')
    return
  }
  const to: Target = { model, effort }
  handPicked = true
  if (matches(to, seen)) {
    await setHold($, null)
    await log($, 'panel', `${to.model}/${to.effort} is what the app picker shows, nothing held`)
    return
  }
  await setHold($, { ...to, baseModel: seen?.model ?? lastModel })
  await log($, 'panel', `${to.model}/${to.effort} set in the panel`)
  if (curModel && to.model !== curModel && (await promptNumber($).catch(() => 1)) > ASK_UNTIL) {
    $.ui.toast('The next message re-reads the whole chat at full price, because the model changed.')
  }
}

// The panel's "Use the app picker" button.
async function release($: EngineInterface) {
  await setHold($, null)
  await log($, 'panel', 'back to the app picker')
}

// The panel's on and off switch.
async function power($: EngineInterface) {
  const v = !enabled
  await setEnabled($, v)
  await log($, 'panel', v ? 'turned on' : 'turned off')
}

function lastReply(messages: readonly SessionMessage[]) {
  for (let i = messages.length - 1; i >= 0; i -= 1) {
    const m = messages[i]!
    if (m.role === 'assistant' && m.text.trim()) return m.text.slice(0, 600)
  }
  return ''
}

function clean(raw: string) {
  return raw
    .replace(/\s*[—–]\s*/g, ', ')
    .replace(/\bship(s|ped|ping)?\b/gi, 'publish')
    .replace(/\s+/g, ' ')
    .trim()
    .replace(/^["'`\s]+|["'`\s.]+$/g, '')
    .slice(0, 100)
}

// null: no usable answer.
function parse(text: string): Pick | null {
  const m = /\{[\s\S]*\}/.exec(text)
  if (!m) return null
  try {
    const j = JSON.parse(m[0]) as { kind?: unknown; model?: unknown; effort?: unknown; why?: unknown }
    const k = typeof j.kind === 'string' ? j.kind.toLowerCase() : ''
    const isKeep = typeof j.model === 'string' && j.model.toLowerCase() === 'keep'
    const kind: Kind = k === 'failure' ? 'failure' : k === 'followup' || isKeep ? 'followup' : 'task'
    const model = asFamily(j.model) || 'opus'
    let effort = asLevel(j.effort) || 'medium'
    if (LEVELS.indexOf(effort) > LEVELS.indexOf(TOP_EFFORT)) effort = TOP_EFFORT
    return { kind, model, effort, why: clean(typeof j.why === 'string' ? j.why : '') }
  } catch {
    return null
  }
}

async function pick($: EngineInterface, task: string, nowModel: string, nowEffort: string): Promise<Pick | null> {
  const s = await seam($, task)
  if (s?.pick) return parse(JSON.stringify(s.pick))
  const reply = lastReply(await $.session.messages())
  const r = await $.model.complete({
    model: PICKER_MODEL,
    prompt: `${RULES}

The chat runs on: ${nowModel || 'unknown'}, effort ${nowEffort || 'unknown'}

Claude's last reply (first 600 characters, for context):
<reply>
${reply || '(none, this is the first prompt)'}
</reply>

The new prompt:
<prompt>
${task.slice(0, 4000)}
</prompt>

Reply with JSON only: {"kind": "task|followup|failure", "model": "haiku|sonnet|opus|fable", "effort": "low|medium|high|xhigh", "why": "the reason in under 12 plain words"}`,
    maxTokens: 200,
    effort: PICKER_EFFORT,
    timeoutMs: 30_000,
  })
  if (!r.isAnswered) throw new Error(`pick failed: ${r.reason}`)
  return parse(r.text)
}

async function contextTokens($: EngineInterface) {
  try {
    return (await $.session.usage()).context.tokens ?? 0
  } catch {
    return 0
  }
}

/** Which prompt of the chat this is, from 1. */
async function promptNumber($: EngineInterface) {
  try {
    const n = await $.session.turns()
    if (typeof n === 'number' && n > 0) return n
  } catch {
    // Count the typed prompts by hand.
  }
  try {
    const n = (await $.session.messages()).filter(m => m.role === 'user' && m.text.trim() && !m.text.trim().startsWith('<')).length
    return Math.max(1, n)
  } catch {
    return 1
  }
}

async function status($: EngineInterface, text: string | undefined) {
  try {
    await $.ui.status(text)
  } catch {
    // The status line is a nicety.
  }
}

/** A two-button pop-up. Returns the label picked, or '' when the person closed it. */
async function ask($: EngineInterface, question: string, options: readonly [string, string]): Promise<string> {
  let answer = ''
  const testAnswer = (await seam($))?.answer
  if (testAnswer) {
    answer = testAnswer === 'first' ? options[0] : options[1]
  } else {
    try {
      answer = await $.ui.ask(question, { options: [...options], header: 'Model' })
    } catch {
      // A dismissed dialog keeps what the chat runs on and sends the prompt.
    }
  }
  await log($, 'ask', `${question} [${options.join(' | ')}] -> ${answer || 'closed'}${testAnswer ? ' (test key)' : ''}`)
  return answer
}

// ---------------------------------------------------------------------------
// The handoff: read the whole chat, list its files, skills and links, have the model write the prompt,
// save it, copy it, and open a new chat with it. The first line names the model for the new chat.

const PATH_RE = /(?:~|\/Users)\/[^\s'"`<>()|;,*]+/g
const URL_RE = /https?:\/\/[^\s'"`<>()\]]+/g
const tilde = (p: string) => (home && p.startsWith(home) ? `~${p.slice(home.length)}` : p)

type Gathered = { messages: SessionMessage[]; files: string[]; skills: string[]; links: string[] }

async function gatherFiles($: EngineInterface, messages: SessionMessage[]) {
  const count = new Map<string, number>()
  const add = (raw: string, weight: number) => {
    let p = raw.replace(/[.:]+$/, '')
    if (p.startsWith('~/')) p = home + p.slice(1)
    if (p.includes('/.claude/projects/') || p.includes('/tool-results/') || p.startsWith('/private/tmp') || p.startsWith('/tmp')) return
    count.set(p, (count.get(p) ?? 0) + weight)
  }
  for (const m of messages) {
    for (const u of m.toolUses) {
      const fp = u.input.file_path ?? u.input.notebook_path ?? u.input.path
      if (typeof fp === 'string' && fp.startsWith('/')) add(fp, u.tool === 'Read' ? 2 : 3)
      if (u.tool === 'Bash' && typeof u.input.command === 'string') {
        for (const hit of u.input.command.match(PATH_RE) ?? []) add(hit, 1)
      }
    }
  }
  const ranked = [...count.entries()].sort((a, b) => b[1] - a[1]).map(([p]) => p)
  const kept: string[] = []
  for (const p of ranked) {
    if (kept.length >= 30) break
    if (await $.fs.exists(p).catch(() => false)) kept.push(p)
  }
  return kept
}

function gatherSkills(messages: SessionMessage[]) {
  const skills = new Set<string>()
  const servers = new Set<string>()
  for (const m of messages) {
    for (const u of m.toolUses) {
      if (u.tool === 'Skill' && typeof u.input.skill === 'string') skills.add(`/${u.input.skill}`)
      if (u.tool.startsWith('mcp__')) servers.add(u.tool.split('__')[1] ?? u.tool)
    }
  }
  return [...skills, ...[...servers].map(s => `MCP ${s}`)]
}

function gatherLinks(messages: SessionMessage[]) {
  const links = new Set<string>()
  for (const m of messages) {
    for (const hit of m.text.match(URL_RE) ?? []) {
      const url = hit.replace(/[.,:;]+$/, '')
      if (!/localhost|127\.0\.0\.1|example\.com/.test(url)) links.add(url)
    }
  }
  return [...links].slice(-20)
}

const bullets = (xs: string[]) => (xs.length ? xs.map(x => `- ${x}`).join('\n') : '- none found')

function forkPrompt(cwd: string, g: Gathered, to: Target) {
  return `Write a handoff prompt for a fresh Claude Code session that continues this work. Do not call any tool. Reply with the prompt only: no preamble, no code fence around it.

The reader starts with an empty context. It can open files on this machine, but it cannot see this chat. It loads CLAUDE.md, AGENTS.md and its memory index by itself, so do not repeat those.

Why this handoff exists: the last tries in this chat did not give the user what they wanted. The new chat runs on a bigger model (${label(to.model, to.effort)}). Say plainly what was tried, what was wrong with each try, and what the user wants instead, so the new chat does not repeat the same miss.

Facts the mod pulled from this transcript (check them against what you remember; drop what does not matter for the next step):
Working directory: ${cwd}
Files read or changed, most used first:
${bullets(g.files.map(tilde))}
Skills and MCP servers used:
${bullets(g.skills)}
Links in the chat:
${bullets(g.links)}

Use this shape in plain, short English. Leave out a section that has nothing in it.

# Handoff: <the goal, in a few words>

Continue work in \`${tilde(cwd)}\`. Goal: <what the user is working toward right now>.

## What the user asked for
Every request in this chat, in order, with the user's own key words. Mark each one: done, in progress, or not started.

## Where things stand
What is done and checked, the key decisions and why, and what was tested and what was not.

## What went wrong so far
Each try that the user rejected, and the user's own words on why.

## Rules the user set
Standing constraints and preferences given in this chat: words to avoid, things never to do, approval steps, tone.

## Files to open first
- \`<path>\`: why it matters, in one line. Only files the next step needs, at most 15. Paths only; never copy file content.

## Skills and tools to use
- \`<skill, CLI or connector>\`: when to use it, and any trap found in this chat.

## Outputs made so far
- \`<file, link or artifact>\`: what it is and its state.

## Carried-over data
Only data that exists nowhere on disk: ids, URLs, numbers and decisions that live only in this chat. Verbatim.

## Next steps
1. The very next action, specific enough to start without asking a question.

Never write an API key, token or password; write where it lives instead (for example "in ~/.zshrc"). Keep it under 1,200 words.`
}

// A plain handoff built from the transcript alone, for when the model call fails.
function draftText(cwd: string, g: Gathered) {
  const asks = g.messages
    .filter(m => m.role === 'user' && m.text.trim() && !m.text.trim().startsWith('<'))
    .slice(-25)
    .map(m => `- ${m.text.trim().replace(/\s+/g, ' ').slice(0, 300)}`)
  return `# Handoff: continue the last task

Continue work in \`${tilde(cwd)}\`. The model could not write the full handoff, so this is a basic one. Read the requests below, open the files, then ask the user what is next.

## What the user asked for (newest last)
${asks.join('\n') || '- none found'}

## Files to open first
${bullets(g.files.slice(0, 15).map(f => `\`${tilde(f)}\``))}

## Skills and tools used
${bullets(g.skills)}

## Links in the chat
${bullets(g.links)}
`
}

// Anything shaped like a secret is cut out before the handoff is saved or copied.
function redact(text: string) {
  return text
    .replace(
      /\b(sk-[A-Za-z0-9_-]{16,}|(?:sk|rk)_(?:live|test)_[A-Za-z0-9]{10,}|pk_live_[A-Za-z0-9]{10,}|whsec_[A-Za-z0-9]{10,}|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|glpat-[A-Za-z0-9_-]{20,}|xox[abprs]-[A-Za-z0-9-]{10,}|AIza[0-9A-Za-z_-]{30,}|AKIA[0-9A-Z]{16})\b/g,
      '<secret removed>',
    )
    .replace(/(Bearer\s+)[A-Za-z0-9._~+/=-]{20,}/g, '$1<secret removed>')
    .replace(/\b([A-Za-z0-9_]*(?:KEY|TOKEN|SECRET|PASSWORD|PASSWD)[A-Za-z0-9_]*\s*=\s*)(["']?)(?![$<])(?![0-9]+\2(?:\s|$))[^\s"']{4,}\2/gi, '$1$2<secret removed>$2')
}

function slug(text: string) {
  const title = /^#\s*Handoff:\s*(.+)$/m.exec(text)?.[1] ?? 'session'
  return (
    title
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, '-')
      .replace(/^-|-$/g, '')
      .slice(0, 48) || 'session'
  )
}

async function stamp($: EngineInterface) {
  const d = new Date(await $.clock.now())
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}-${pad(d.getHours())}${pad(d.getMinutes())}`
}

function markLine(to: Target) {
  return `Model Selector: run this chat on ${to.model}, ${LEVEL_WORDS[to.effort]} effort.`
}

async function handoff($: EngineInterface, to: Target) {
  if (isWriting) return
  isWriting = true
  await status($, 'writing the handoff…')
  try {
    const cwd = await $.session.cwd()
    const messages = [...(await $.session.messages())]
    const g: Gathered = { messages, files: await gatherFiles($, messages), skills: gatherSkills(messages), links: gatherLinks(messages) }
    let body = draftText(cwd, g)
    let isFull = false
    try {
      const r = await $.model.fork({ prompt: forkPrompt(cwd, g, to) })
      if (r.isAnswered && r.text.trim()) {
        body = r.text.trim().replace(/^```(?:markdown|md)?\n([\s\S]*)\n```$/, '$1')
        isFull = true
      } else if (!r.isAnswered) {
        await log($, 'handoff', `the model did not write it (${r.reason}), basic handoff used`)
      }
    } catch (err) {
      await log($, 'handoff', err)
    }
    const text = redact(`${markLine(to)}\n\n${body}`)
    const dir = `${home}/.claude/handoffs`
    // $.fs.write makes the folders itself; only the Mac build also runs mkdir.
    if (!(await isWin($))) await $.process.run(['mkdir', '-p', dir])
    const path = `${dir}/${await stamp($)}-${slug(text)}.md`
    await $.fs.write(path, `${text}\n`)
    const copied = await ((await isWin($))
      ? ps($, 'Set-Clipboard -Value ([Text.Encoding]::UTF8.GetString([Convert]::FromBase64String([Console]::In.ReadToEnd().Trim())))', {}, { stdin: b64(text) })
      : $.process.run(['pbcopy'], { stdin: text })
    ).catch(() => ({ exitCode: 1 }))
    let opened = false
    if ((await seam($))?.open !== false) {
      const url = `claude://code/new?q=${encodeURIComponent(text.slice(0, LINK_MAX))}&folder=${encodeURIComponent(cwd)}`
      const r = await ((await isWin($))
        ? ps($, 'Start-Process -FilePath $env:MODS_PATH', { MODS_PATH: url })
        : $.process.run(['open', url])
      ).catch(() => ({ exitCode: 1 }))
      opened = r.exitCode === 0
    }
    const where = tilde(path)
    $.ui.toast(
      opened
        ? `Handoff ready. A new chat is filled in. Press Return there. It runs on ${label(to.model, to.effort)}.`
        : `Handoff ${copied.exitCode === 0 ? 'copied' : 'saved'}: ${where}. Paste it in a new chat. It runs on ${label(to.model, to.effort)}.`,
    )
    await log($, 'handoff', `${isFull ? 'full' : 'basic'} -> ${to.model}/${to.effort} ${where} ${text.split(/\s+/).length} words, opened ${opened}`)
  } catch (err) {
    $.ui.toast('The handoff did not work. Type /pick-model handoff to try again.')
    await log($, 'handoff', err)
  } finally {
    isWriting = false
    await status($, undefined)
  }
}

// ---------------------------------------------------------------------------
// The pick. Runs at the turn's first main-chat request, before it leaves. The prompt waits for this.
// It returns text only when the mod answers the prompt itself (a rewind or a handoff): then no model runs.

async function take($: EngineInterface, a: Turn, to: Target, why: string, from: string) {
  await setHold($, { model: to.model, effort: to.effort, baseModel: a.nowModel })
  $.ui.toast(`Model set to ${label(to.model, to.effort)}${why ? `: ${why}` : ''}. Picking a model or effort in the app ends it.`)
  await log($, 'pick', `${from} -> ${to.model}/${to.effort} (${currentMode()})`)
}

async function decide($: EngineInterface, a: Turn): Promise<string | null> {
  // A handoff from this mod names the model for the new chat in its first line.
  if (a.first) {
    // The line is the first one in a handoff. Other text can come before it: a note the app adds, or the person's own words.
    const m = MARK.exec(a.text.slice(0, 6000))
    const model = asFamily(m?.[1])
    const effort = asLevel(m?.[2])
    if (model && effort) {
      await setHold($, { model, effort, baseModel: a.nowModel })
      $.ui.toast(`Handoff: this chat runs on ${label(model, effort)}.`)
      await log($, 'pick', `${asFamily(a.nowModel)}/${a.nowEffort} -> ${model}/${effort} (handoff)`)
      return null
    }
  }
  // Only prompts a person typed get a pick, plus, in auto mode, the first prompt of a chat another session started.
  // Notes from other sessions, tasks and schedules keep the model.
  if ((await seam($, a.text))?.human) a = { ...a, human: true }
  if (!a.human && !(a.first && currentMode() === 'auto')) return null
  const hold = await getHold($)
  const curModel = hold?.model ?? asFamily(a.nowModel)
  const curEffort = hold?.effort ?? a.nowEffort
  const from = `${curModel}/${curEffort}`
  const n = await promptNumber($)
  await status($, 'picking model…')
  const t0 = await $.clock.now()
  let p: Pick | null = null
  try {
    p = await pick($, a.text, curModel, curEffort)
  } finally {
    await status($, undefined)
  }
  const ms = (await $.clock.now()) - t0
  if (!p) {
    await log($, 'pick', `no answer (prompt ${n}, ${ms} ms)`)
    return null
  }
  if (p.kind === 'followup') {
    await log($, 'pick', `keep (prompt ${n}, ${ms} ms)`)
    return null
  }
  const track = await getTrack($)
  if (p.kind === 'failure' && a.human) return ladder($, a, curModel, curEffort, track, n)

  // A new task. The failure count starts over, but not when the person rewound and sent the prompt again.
  if (track.fails > 0) {
    const isRetry = track.failAt > 0 && a.count <= track.failAt
    await setTrack($, { ...track, fails: isRetry ? track.fails : 0, failAt: 0 })
    if (isRetry) await log($, 'pick', `rewind seen, misses stay at ${track.fails}`)
  }
  if (a.manual) {
    await log($, 'pick', `hand pick wins, no suggestion (prompt ${n})`)
    return null
  }
  if (!curModel) return null
  // After the third prompt the model stays. Only the effort can still change.
  const to: Target = { model: n <= ASK_UNTIL ? p.model : curModel, effort: p.effort }
  if (to.model === curModel && to.effort === curEffort) {
    await log($, 'pick', `same: ${to.model}/${to.effort} (prompt ${n}, ${ms} ms)`)
    return null
  }
  await log($, 'suggest', `${from} -> ${to.model}/${to.effort} (prompt ${n}, ${ms} ms, ${PICKER_MODEL} ${PICKER_EFFORT})`)
  if (currentMode() === 'auto') {
    await take($, a, to, p.why, from)
    return null
  }
  if (!a.human) return null
  const why = p.why ? `: ${p.why}` : ''
  let question: string
  if (to.model !== curModel) {
    const tokens = await contextTokens($)
    const cache = tokens > CACHE_WARN_TOKENS ? ` A model change re-reads about ${Math.round(tokens / 1000)}K tokens at full price.` : ''
    question = `This looks like a ${label(to.model, to.effort)} task${why}. Switch before Claude starts?${cache}`
  } else {
    question = `This looks like a ${LEVEL_WORDS[to.effort]} effort task${why}. Change the effort? The model stays ${MODEL_NAMES[curModel]}, so the chat's cache is kept.`
  }
  const go = `Switch to ${label(to.model, to.effort)}`
  const answer = await ask($, question, [go, `Keep ${label(curModel, curEffort)}`])
  if (answer === go) await take($, a, to, p.why, from)
  else await log($, 'pick', `kept ${from}`)
  return null
}

// The "when to switch" steps from the video, one step for each time the person says the output failed.
async function ladder($: EngineInterface, a: Turn, curModel: Family | '', curEffort: Level | '', track: Track, n: number): Promise<string | null> {
  const fails = track.fails + 1
  await setTrack($, { ...track, fails, failAt: a.count })
  await log($, 'miss', `${fails} on ${curModel}/${curEffort} (prompt ${n})`)
  if (!curModel) return null
  const from = `${curModel}/${curEffort}`
  const isAuto = currentMode() === 'auto'
  const keep = `Keep ${label(curModel, curEffort)}`

  // Miss 1: fix the prompt first.
  if (fails === 1) {
    if (isAuto) {
      $.ui.toast('First miss. Best first fix: type /rewind, go back to your prompt, and send it again with specific feedback.')
      return null
    }
    const answer = await ask(
      $,
      'This output missed. The best first fix is a rewind: go back to your prompt and send it again with specific feedback. Rewind now?',
      ['Rewind', 'Keep going'],
    )
    if (answer !== 'Rewind') return null
    let isFilled = false
    try {
      isFilled = (await $.prompt.fill({ text: '/rewind' })).isFilled
    } catch {
      // No prompt box here. The text below says what to type.
    }
    await log($, 'miss', `rewind offered, box filled ${isFilled}`)
    return `Model Selector: no model ran for this message. ${isFilled ? '/rewind is in the prompt box. Press Return.' : 'Type /rewind and press Return.'} Then pick your last prompt, add what was wrong, and send it again.`
  }

  // Miss 2 and 3: raise the effort one level. The model stays, so the cache is kept.
  const up = raised(curEffort)
  if (fails <= 3 && up) {
    const to: Target = { model: curModel, effort: up }
    if (isAuto) {
      await take($, a, to, `miss ${fails}, effort raised`, from)
      return null
    }
    const go = `Switch to ${label(curModel, up)}`
    const answer = await ask(
      $,
      `Miss ${fails} on this task. Raise the effort to ${LEVEL_WORDS[up]}? The model stays ${MODEL_NAMES[curModel]}, so the chat's cache is kept.`,
      [go, keep],
    )
    if (answer === go) await take($, a, to, `miss ${fails}, effort raised`, from)
    else await log($, 'pick', `kept ${from}`)
    return null
  }

  // Miss 4, or no effort level left: move up a model at a lower effort, in a new chat.
  const next = bigger(curModel)
  const to: Target = { model: next ?? curModel, effort: next ? lowered(curEffort) : curEffort || 'medium' }
  const reason = next
    ? `More effort did not fix it, so the next step is a bigger model at a lower effort: ${label(to.model, to.effort)}.`
    : `You are on the biggest model. A fresh chat with a clean handoff is the next step.`
  const go = `Hand off to ${label(to.model, to.effort)}`
  const answer = await ask(
    $,
    `Miss ${fails} on this task. ${reason} Hand off to a new chat? The mod writes the handoff and opens the chat. A model switch inside this chat would re-read all of it at full price.`,
    [go, keep],
  )
  if (answer !== go) {
    await log($, 'pick', `kept ${from}`)
    return null
  }
  pendingHandoff = to
  await log($, 'miss', `handoff asked -> ${to.model}/${to.effort}`)
  return `Model Selector: no model ran for this message. The handoff is being written now. It reads this whole chat, lists the files, skills and outputs, and opens a new chat on ${label(to.model, to.effort)}. This takes about a minute.`
}

function helpText() {
  return [
    'Model Selector picks a model and effort for each prompt before Claude starts.',
    'Prompts 1 to 3 of a chat: a pop-up offers a model and an effort. After that the model stays and only the effort can change.',
    'When you say an output failed: first a rewind, then more effort (twice), then a handoff to a new chat one model up.',
    '/pick-model ask: a pop-up asks before a switch (default).',
    '/pick-model auto: switches by itself.',
    'A model or an effort you pick in the app wins. Model Selector lets go at once and its line under the prompt box goes away.',
    '/pick-model panel: open the side panel. It shows what the next request uses and what the last request used. It has an on and off switch, a model picker and an effort picker. The button "Open Model Selector" above the prompt box opens it too.',
    'A pick in the panel that is the same as the app picker shows no line. A pick that is different shows a line with the model and effort that run.',
    '/pick-model off or on.',
    '/pick-model sonnet medium: set a model (haiku, sonnet, opus, fable) and an optional effort now.',
    '/pick-model restore: go back to the model in the app picker.',
    '/pick-model handoff: write a handoff and open a new chat one model up. Add a model and effort to choose: /pick-model handoff fable medium.',
    '/pick-model <task>: suggest for a task now.',
  ].join('\n')
}

// Runs once per load: finds the home folder, adds the command, reads the switches, starts the checks.
let booting: Promise<void> | null = null
function boot($: EngineInterface): Promise<void> {
  booting ??= (async () => {
    try {
      home = (await isWin($))
        ? String((await $.env.get('USERPROFILE')) ?? '').replace(/\\/g, '/')
        : (await $.process.run(['sh', '-c', 'printf %s "$HOME"'])).stdout.trim()
      await $.command.register({ name: 'pick-model', description: 'Model Selector: panel, ask, auto, off, on, restore, handoff, or a model and effort to set now' })
      enabled = (await $.store.get('enabled')) !== false
      mode = (await $.store.get('mode')) === 'auto' ? 'auto' : 'ask'
      await readSwitch($)
      await pollPicker($)
      // The app's picker: once a second, so a hand pick is seen at once.
      $.clock.every(1000, () => {
        void pollPicker($)
      })
      $.clock.every(3000, () => {
        void readSwitch($)
        void readEnabled($)
      })
    } catch (err) {
      await log($, 'boot', err)
    }
  })()
  return booting
}

export const register: Register = on => {
  on('session.start', async ($, e, next) => {
    await boot($)
    return next(e)
  })

  on('prompt.submit', async ($, e, next) => {
    await boot($)
    if (off || !enabled || e.command || e.isMeta) return next(e)
    const kind = e.origin.kind
    if (kind === 'task-notification' || kind === 'scheduled-trigger') return next(e)
    const text = e.text.trim()
    if (!text || text.startsWith('/')) return next(e)
    const first = (await $.session.messages()).every(m => m.role !== 'user')
    held = { text, human: kind === 'composer' || kind === 'bridge', first }
    void log($, 'prompt', `origin ${kind}`)
    return next(e)
  }).catch(($, e, next) => next(e))

  // Every main-chat request: on the turn's first, pick; on all of them, put the held model and effort on.
  on('turn.step', async function* ($, e, next) {
    await boot($)
    if (off || e.agentId !== undefined) return yield* next(e)
    const nowEffort = typeof e.effort === 'string' ? asLevel(e.effort) : ''
    let hold = await getHold($)
    let manual = false
    if (e.index === 0) {
      // The model or the effort in the app is not what it was on the last prompt: the person picked by hand.
      const t = await getTrack($)
      if (t.model && (e.model !== t.model || nowEffort !== t.effort)) {
        manual = true
        if (hold) {
          await setHold($, null)
          await log($, 'released', `picked by hand: ${e.model}/${nowEffort}`)
          hold = null
        }
      }
      if (t.model !== e.model || t.effort !== nowEffort) await setTrack($, { ...t, model: e.model, effort: nowEffort })
      // What the engine names here is what the app's picker holds. The panel and the line under the prompt box follow it.
      const s = await getSeen($)
      if (!s || s.model !== e.model || s.effort !== nowEffort) await $.state.set(SEEN, { model: e.model, effort: nowEffort })
      // A pick in the panel or by command is a hand pick too: this prompt gets no suggestion.
      if (handPicked) {
        handPicked = false
        manual = true
      }
    }
    lastModel = e.model
    lastEffort = nowEffort
    if (held && e.index === 0 && enabled) {
      const h = held
      held = null
      const own = await decide($, { ...h, manual, nowModel: e.model, nowEffort, count: e.messageCount }).catch(async err => {
        await log($, 'decide', err)
        return null
      })
      if (own) {
        // The mod answers this prompt itself. No request goes to a model.
        yield { kind: 'text', index: 0, text: own }
        return { turnId: e.turnId, index: e.index, answer: own, toolUses: [], stopReason: 'end_turn', usage: null }
      }
      hold = await getHold($)
    }
    if (!enabled || !hold) {
      await sent($, e.model, nowEffort, 'app')
      return yield* next(e)
    }
    const sameModel = asFamily(e.model) === hold.model
    const sameEffort = nowEffort === hold.effort
    if (sameModel && sameEffort) {
      // The hold is what the app's picker sends by itself: nothing to hold, so no line under the prompt box.
      await setHold($, null)
      await sent($, e.model, nowEffort, 'app')
      return yield* next(e)
    }
    const line = `${e.model}/${String(e.effort)} -> ${hold.model}/${hold.effort}`
    if (line !== lastLogged) {
      lastLogged = line
      void log($, 'request', line)
    }
    const model = sameModel ? e.model : hold.model
    await sent($, model, hold.effort, 'mod')
    return yield* next({ ...e, model, effort: hold.effort })
  })

  // A handoff starts when the turn ends, so the model call reads a finished chat.
  on('turn.complete', async ($, e, next) => {
    const result = await next(e)
    if (pendingHandoff && !off) {
      const to = pendingHandoff
      pendingHandoff = null
      void handoff($, to).catch(() => undefined)
    }
    return result
  })

  on('command.run', { command: 'pick-model' }, async ($, e) => {
    await boot($)
    if (off) return { text: 'Model Selector is off. Turn it on with /mods.' }
    const args = e.args.trim()
    const words = args.toLowerCase().split(/\s+/).filter(Boolean)
    const first = words[0] ?? ''
    if (first === 'ask' || first === 'auto') {
      mode = first
      enabled = true
      await $.store.set('mode', mode)
      await $.store.set('enabled', true)
      return {
        text:
          mode === 'auto'
            ? 'Model Selector: auto. It switches by itself. After the third prompt it changes the effort only.'
            : 'Model Selector: ask. A pop-up asks before each switch.',
      }
    }
    if (first === 'off' || first === 'on') {
      await setEnabled($, first === 'on')
      return { text: enabled ? `Model Selector is on (${mode}).` : 'Model Selector is off. Type /pick-model on to turn it back on.' }
    }
    if ((first === 'panel' || first === 'pane') && words.length === 1) {
      const isShown = await openPane($)
      return { text: isShown ? 'The Model Selector panel is open.' : 'The panel cannot show here. Type /pick-model to read the same facts as text.' }
    }
    if (first === 'restore') {
      await setHold($, null)
      return { text: `Back to the app picker's model${lastModel ? ` (${lastModel})` : ''} from the next message.` }
    }
    if (first === 'help') return { text: helpText() }
    if (first === 'handoff') {
      const hold = await getHold($)
      const cur = hold?.model ?? asFamily(lastModel)
      const curEffort = hold?.effort ?? lastEffort
      const model = FAMILIES.find(f => f === words[1]) ?? (cur ? (bigger(cur) ?? cur) : 'opus')
      const effort = asLevel(words.slice(2).join('')) || lowered(curEffort)
      const to: Target = { model, effort }
      // A model call from inside a command is refused, so it starts a moment later.
      $.clock.after(80, () => {
        void handoff($, to).catch(() => undefined)
      })
      return { text: `Writing the handoff. It opens a new chat on ${label(to.model, to.effort)}. This takes about a minute.` }
    }
    const fam = FAMILIES.find(f => f === first)
    if (fam && words.length <= 3) {
      const effort = asLevel(words.slice(1).join('')) || lastEffort || 'medium'
      const hold = await getHold($)
      const isChange = (hold?.model ?? asFamily(lastModel)) !== fam
      const n = await promptNumber($).catch(() => 1)
      handPicked = true
      if (matches({ model: fam, effort }, await getSeen($))) {
        await setHold($, null)
        await log($, 'set', `${fam}/${effort} by command is what the app picker shows, nothing held`)
        return { text: `${label(fam, effort)} is what the app picker runs now. Model Selector holds nothing.` }
      }
      await setHold($, { model: fam, effort, baseModel: lastModel })
      await log($, 'set', `${fam}/${effort} by command`)
      const cost = isChange && n > ASK_UNTIL ? ' The next message re-reads the whole chat at full price, because the model changed.' : ''
      return { text: `Model set to ${label(fam, effort)} from the next message.${cost} /pick-model restore goes back.` }
    }
    if (!args) {
      const hold = await getHold($)
      const track = await getTrack($)
      const seen = await getSeen($)
      const last = await getLast($)
      return {
        text: [
          `Model Selector is ${enabled ? 'on' : 'off'}, mode: ${currentMode()}${fileMode ? ' (set in switches.json)' : ''}.`,
          hold ? `Held by the mod: ${label(hold.model, hold.effort)}.` : `Following the app picker${lastModel ? ` (${lastModel})` : ''}.`,
          `App picker: ${seen ? say(seen.model, seen.effort) : 'not seen yet'}.`,
          `Last request: ${last ? `${say(last.model, last.effort)}, ${last.by === 'mod' ? 'set by Model Selector' : 'from the app picker'}` : 'none yet'}.`,
          `Misses counted on this task: ${track.fails}.`,
          'Type /pick-model panel for the side panel, or /pick-model help for the options.',
        ].join('\n'),
      }
    }
    const hold = await getHold($)
    const p = await pick($, args, hold?.model ?? lastModel, hold?.effort ?? lastEffort).catch(() => null)
    if (!p || p.kind === 'followup') return { text: 'Could not get a suggestion. Try again.' }
    return { text: `Suggested: ${label(p.model, p.effort)}. ${p.why}\nType /pick-model ${p.model} ${p.effort} to switch.` }
  })

  // The app's own footer label cannot follow the mod, so the mod names what it really sends.
  // The line shows only while the mod holds a pick that the app's picker does not show.
  // The engine draws text only in this place, so a click on the line cannot open the panel.
  on('ui.render', { component: 'SessionMode' }, async ($, e, next) => {
    await boot($)
    const hold = off || !enabled ? null : await getHold($)
    const text = hold && !matches(hold, await getSeen($)) ? `${MODEL_NAMES[hold.model]} ${SHORT[hold.effort]}` : ''
    if (text !== footer) {
      footer = text
      void log($, 'footer', text ? `shows "${text}"` : 'cleared')
    }
    if (!text) return next(e)
    if (e.surface === 'desktop' || e.surface === 'vscode') {
      const { Text } = $.ui.resolve(e)
      return <Text color={ACCENT}>{text}</Text>
    }
    return next({ ...e, props: { ...e.props, modes: [...e.props.modes, text] } })
  })

  // The button above the prompt box. It opens the side panel. Other mods' bands stay above it.
  on('ui.render', { component: 'AbovePrompt' }, async ($, e, next) => {
    await boot($)
    if (off || e.props.hasSurvey) return next(e)
    const rest = await next(e)
    const { Box, Button } = $.ui.resolve(e)
    return (
      <Box flexDirection="column">
        {rest}
        <Box flexDirection="row">
          <Button key="open-model-selector" label="Open Model Selector" dimColor onPress={() => openPane($)} />
        </Box>
      </Box>
    )
  })

  // The side panel: what the next request uses, what the last request used, the switch and the two pickers.
  on('ui.render', { component: 'Pane', requestId: PANE }, async ($, e) => {
    await boot($)
    const { Box, Text, Button, Select } = $.ui.resolve(e)
    const isOn = !off && enabled
    const seen = await getSeen($)
    const last = await getLast($)
    const kept = isOn ? await getHold($) : null
    const hold = kept && !matches(kept, seen) ? kept : null
    const app = seen ? say(seen.model, seen.effort) : 'model not seen yet'
    const nextLine = hold ? label(hold.model, hold.effort) : app
    const nextWhy = hold
      ? `Set by Model Selector. The app picker shows ${app}.`
      : isOn
        ? 'From the app picker. Model Selector reads each new prompt first and can change it.'
        : 'From the app picker.'
    const lastLine = last ? say(last.model, last.effort) : 'No request yet in this chat.'
    const lastWhy = last ? (last.by === 'mod' ? 'Set by Model Selector.' : 'From the app picker.') : ''
    const nowModel = hold?.model ?? asFamily(seen?.model)
    const nowEffort = hold?.effort ?? seen?.effort ?? ''
    const models = FAMILIES.map(f => ({ value: f, label: MODEL_NAMES[f] }))
    const efforts = LEVELS.filter(l => l !== 'max' || nowEffort === 'max').map(l => ({ value: l, label: LEVEL_WORDS[l] }))
    return (
      <Box flexDirection="column" gap={1}>
        <Box flexDirection="column">
          <Text dimColor>Next request</Text>
          {hold ? (
            <Text bold color={ACCENT}>
              {nextLine}
            </Text>
          ) : (
            <Text bold>{nextLine}</Text>
          )}
          <Text dimColor>{nextWhy}</Text>
        </Box>
        <Box flexDirection="column">
          <Text dimColor>Last request</Text>
          <Text bold>{lastLine}</Text>
          {lastWhy ? <Text dimColor>{lastWhy}</Text> : null}
        </Box>
        {off ? (
          <Text dimColor>Model Selector is off in /mods. Turn it on there.</Text>
        ) : (
          <Box flexDirection="row" alignItems="center" gap={1}>
            <Text>{enabled ? 'Model Selector is on.' : 'Model Selector is off.'}</Text>
            <Button key="power" label={enabled ? 'Turn off' : 'Turn on'} onPress={() => power($)} />
          </Box>
        )}
        {isOn ? (
          <Box flexDirection="column" gap={1}>
            {nowModel ? (
              <Select key="model" label="Model" options={models} value={nowModel} onSelect={v => choose($, 'model', v)} />
            ) : (
              <Select key="model" label="Model" options={models} onSelect={v => choose($, 'model', v)} />
            )}
            {nowEffort ? (
              <Select key="effort" label="Effort" options={efforts} value={nowEffort} onSelect={v => choose($, 'effort', v)} />
            ) : (
              <Select key="effort" label="Effort" options={efforts} onSelect={v => choose($, 'effort', v)} />
            )}
            {hold ? <Button key="use-app-picker" label="Use the app picker" onPress={() => release($)} /> : null}
          </Box>
        ) : null}
      </Box>
    )
  })
}
