declare module 'claude-code' {
  interface PluginState {
    'prompt-master': {
      /** True while the model is rewriting. */
      isBusy: boolean
      /** The draft before the last rewrite, for Undo; null when nothing to undo. */
      original: string | null
      /** The rewrite Prompt Master put in the box, so Undo shows only while it is still there. */
      rewritten: string | null
    }
  }
}
