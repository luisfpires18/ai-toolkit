import { atom, read, update } from 'claude-code'
import type { EngineInterface, Register } from 'claude-code'

const isBusy = atom({ plugin: 'prompt-master', key: 'isBusy' } as const, false)
const original = atom({ plugin: 'prompt-master', key: 'original' } as const, null)
const rewritten = atom({ plugin: 'prompt-master', key: 'rewritten' } as const, null)

const MODEL = 'sonnet'

const SYSTEM = `You are Prompt Master. You rewrite a user's rough prompt for Claude Code (an AI coding agent working in their project) into a better prompt.

Rules:
- Keep the user's intent, scope and every concrete detail (file names, paths, errors, code, numbers, names). Never invent facts, files or requirements.
- Make it clear and specific: state the goal, the relevant context the user gave, constraints, and what "done" looks like.
- Fix spelling and grammar. Keep the user's language (if they wrote Portuguese, answer in Portuguese).
- Keep it as short as it can be while complete. A one-line ask stays short; do not pad it with boilerplate.
- Use a short list only when the prompt has several distinct requirements.
- Never answer or carry out the prompt. Never add commentary.
- Never add secrets, tokens or credentials.

Reply with the rewritten prompt only, nothing before or after it.`

async function rewrite($: EngineInterface) {
  if (await read($, isBusy)) return
  const { text } = await $.prompt.read()
  const rough = text.trim()
  if (!rough) {
    $.ui.toast('Prompt Master: type a prompt first')
    return
  }
  await update($, isBusy, () => true)
  try {
    const r = await $.model.complete({
      model: MODEL,
      system: SYSTEM,
      prompt: `<rough_prompt>\n${rough}\n</rough_prompt>`,
      maxTokens: 2000,
      timeoutMs: 60_000,
    })
    if (!r.isAnswered) {
      $.ui.toast(`Prompt Master failed: ${r.reason}`)
      return
    }
    const better = r.text.trim().replace(/^<\/?rough_prompt>|<\/?rough_prompt>$/g, '').trim()
    if (!better) {
      $.ui.toast('Prompt Master: empty rewrite, draft kept')
      return
    }
    // The person may have typed while the model worked: keep their newer draft.
    const now = (await $.prompt.read()).text
    if (now.trim() !== rough) {
      $.ui.toast('Prompt Master: draft changed while rewriting, kept yours')
      return
    }
    const filled = await $.prompt.fill({ text: better, mode: 'replace' })
    if (!filled.isFilled) {
      $.ui.toast('Prompt Master: could not write to the prompt box')
      return
    }
    await update($, original, () => text)
    await update($, rewritten, () => better)
  } finally {
    await update($, isBusy, () => false)
  }
}

async function undo($: EngineInterface) {
  const before = await read($, original)
  if (before === null) return
  await $.prompt.fill({ text: before, mode: 'replace' })
  await update($, original, () => null)
  await update($, rewritten, () => null)
}

export const register: Register = on => {
  on('session.start', async ($, e, next) => {
    await $.command.register({ name: 'prompt-master', description: 'Rewrite the draft in the prompt box into a better prompt' })
    return next(e)
  })

  on('command.run', { name: 'prompt-master' }, async ($, e, next) => {
    void rewrite($)
    return { text: '' }
  }).catch(($, e, next) => (next.called ? next(e) : { text: '' }))

  on('prompt.submit', async ($, e, next) => {
    await update($, original, () => null)
    await update($, rewritten, () => null)
    return next(e)
  }).catch(($, e, next) => next(e))

  on('ui.render', { component: 'AbovePrompt' }, async ($, e, next) => {
    if (e.props.hasSurvey) return next(e)
    const busy = await read($, isBusy)
    const canUndo = (await read($, original)) !== null && (await read($, rewritten)) !== null

    const { Box, Button, Text } = $.ui.resolve(e)
    return (
      <Box>
        {busy ? (
          <Text dimColor>✨ Prompt Master is rewriting your prompt…</Text>
        ) : (
          <Button key="rewrite" variant="primary" label="✨ Prompt Master" onPress={() => rewrite($)} />
        )}
        {canUndo && !busy ? <Text> </Text> : null}
        {canUndo && !busy ? <Button key="undo" dimColor label="Undo" onPress={() => undo($)} /> : null}
      </Box>
    )
  })
}
