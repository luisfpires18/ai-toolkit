export type Family = 'haiku' | 'sonnet' | 'opus' | 'fable'
export type Level = 'low' | 'medium' | 'high' | 'xhigh' | 'max'

/** The model and effort the mod puts on every main-chat request, until the person moves the app's picker. */
export type Hold = {
  model: Family
  effort: Level
  /** The model id the app's picker named when the mod took over. */
  baseModel: string
}

/** What the mod remembers about this chat between prompts. It survives a reload. */
export type Track = {
  /** How many times the person said the output failed, on the task in hand. */
  fails: number
  /** How many messages the request held when the last failure was reported. 0 once a rewind used it up. */
  failAt: number
  /** The model id the app's picker named on the last prompt, before the mod touched it. */
  model: string
  /** The effort the app's picker named on the last prompt. */
  effort: Level | ''
}

/** What the app's own picker shows now, as far as the mod can see it. The panel and the footer line read it. */
export type Seen = {
  /** The model id the app's picker names. */
  model: string
  /** The effort the app's picker names. '' while the mod has not seen it yet. */
  effort: Level | ''
}

/** What the last main-chat request really used. The panel shows it. */
export type Last = {
  /** The model id or family the request named. */
  model: string
  effort: Level | ''
  /** Who set it: the mod, or the app's picker. */
  by: 'mod' | 'app'
}

declare module 'claude-code' {
  interface PluginState {
    'model-selector': { hold: Hold | null; track: Track | null; seen: Seen | null; last: Last | null }
  }
}
