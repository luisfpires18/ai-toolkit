# Model Selector

A Claude Code mod from Ben AI. It reads each prompt before Claude starts and recommends a Claude model and an effort level.

## What it does

- Prompts 1 to 3 of a chat: a pop-up recommends a model and an effort level, with a one-line reason. For example "Haiku, low effort". Click Switch or Keep.
- After prompt 3: the model stays the same, so the chat keeps its cache. Only the effort level can still change.
- No pop-up shows when the mod agrees with the model and effort you are on.
- When you say an output failed, the mod walks you through the fixes in order:
  1. Rewind and send the prompt again with specific feedback.
  2. Raise the effort one level.
  3. Raise the effort one more level.
  4. Hand off to a new chat one model up, at a lower effort. The mod reads the whole chat, writes the handoff, copies it, and opens the new chat.
- If you pick a model or an effort level yourself in the app, your pick wins at once. The mod lets go the moment you pick, and its label goes away. You do not need to send a message first.
- A side panel shows which model and effort really run. See "The side panel" below.

The picker is Sonnet at medium effort. It takes about 1 second for each prompt. The mod never writes your settings.

## Good to know

The model menu in the Claude app does not change. The mod sets the model and the effort for each message behind the scenes. A short label next to the model menu shows what it picked, for example "Haiku Low".

The label is text only, so a click on it does nothing. To open the side panel, use the "Open Model Selector" button above the prompt box.

## The side panel

Click "Open Model Selector" above the prompt box, or type `/pick-model panel`.

The panel shows:

- Next request: the model and the effort the next message will use, and who set them (the mod or the app).
- Last request: the model and the effort the last message used, and who set them.
- A switch to turn the mod off and on.
- A model menu and an effort menu of its own.
- A "Use the app picker" button. It drops the mod's pick.

There are two places to pick, and they work together like this:

- You pick in the app's own menu: your pick runs. The mod's label goes away.
- You pick in the panel, and the pick is different from the app's menu: the mod's pick runs. The label stays, because the app's menu still shows something else.
- You pick in the panel, and the pick is the same as the app's menu: no label shows. There is nothing to tell you.

## The framework it uses

Model:

- Haiku: simple, repetitive jobs that are easy to check.
- Sonnet: jobs where you can say what "done" looks like in one sentence.
- Opus: most tasks, and when you are not sure.
- Fable: big, open-ended jobs where judgment and accuracy matter.

Effort, asked in this order:

1. Is it back and forth, or a simple job? Low.
2. Would a hidden mistake cost money, a client, or a wrong decision? High.
3. Is it a long, hard and critical job that you hand off? Extra high.
4. Anything else: medium.

It never picks max.

## Commands

| Command | What it does |
|---|---|
| `/pick-model` | Shows the status |
| `/pick-model panel` | Opens the side panel |
| `/pick-model ask` | A pop-up asks before a switch (default) |
| `/pick-model auto` | Switches by itself, no pop-up |
| `/pick-model off` and `/pick-model on` | Turns the mod off and on |
| `/pick-model sonnet medium` | Sets a model and an effort now |
| `/pick-model restore` | Goes back to the model in the app |
| `/pick-model handoff` | Writes a handoff and opens a new chat one model up |
| `/pick-model help` | Shows this list |

## Files it writes

- `~/.claude/mods-logs/model-selector.log`: every pick, so you can check what ran.
- `~/.claude/handoffs/`: one file for each handoff.
