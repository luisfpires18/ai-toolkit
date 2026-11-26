# Install the Model Selector mods on Windows

Built for Windows but not tested on a Windows computer yet.

## What you need

- Windows 10 or Windows 11.
- Windows PowerShell 5.1. It is already part of Windows 10 and 11.
- Claude Code 2.1.321 or newer, in the desktop app or in the terminal.

## If you already have the Token Saving Mods Pack

That pack already holds three of these mods: Subagent Model Router (named Subagent Model Selector there), Handoff and Cache Clock.
Install only Model Selector from this pack. If you install a mod two times, it runs two times.

## The easy way

1. Open the Claude desktop app and go to the Code tab.
2. Drop the zip file into the chat.
3. Type: "Install these mods. Follow INSTALL.md in the zip."

Claude then does the steps below for you.

## The steps by hand

1. Unzip the pack. Put the `claude-model-selector` folder in your Downloads folder.

2. Open Claude Code.

3. Add the pack. Type this, with your own user name in place of `<you>`:

   ```
   /plugin marketplace add C:\Users\<you>\Downloads\claude-model-selector
   ```

4. Install the mods. Type each line:

   ```
   /plugin install model-selector@claude-model-selector
   /plugin install model-router@claude-model-selector
   /plugin install handoff@claude-model-selector
   /plugin install cache-clock@claude-model-selector
   ```

   You can install only the ones you want. Model Selector is the main one.

5. Load them. Type:

   ```
   /reload-plugins
   ```

6. Check Model Selector. Type `/pick-model`. It shows its status. Then start a new chat and send a prompt. A pop-up recommends a model and an effort level when it thinks a different one fits better.

7. Open the side panel. Click "Open Model Selector" above the prompt box, or type `/pick-model panel`. The panel shows the model and the effort that really run.

## Note for Claude, if you install this for someone

First run `claude plugin list`. If `model-router`, `handoff` or `cache-clock` is already installed from another pack, do not install that one again.

Unzip the pack to the Downloads folder. Then run these in the terminal, with the full path to the unzipped folder:

```
claude plugin marketplace add <full path to the claude-model-selector folder>
claude plugin install model-selector@claude-model-selector
claude plugin install model-router@claude-model-selector
claude plugin install handoff@claude-model-selector
claude plugin install cache-clock@claude-model-selector
```

Then tell the person to type `/reload-plugins`, or to restart Claude Code.

## The four mods

- **Model Selector**: recommends a model and an effort level for each prompt. A model or an effort you pick in the app wins at once. A side panel shows what really runs. Commands: `/pick-model help`.
- **Subagent Model Router** (`model-router`): before a subagent starts, Haiku reads its task and picks the model for it.
- **Handoff**: in a long chat, writes a handoff of the whole chat and starts a fresh chat with it.
- **Cache Clock**: shows a countdown until the saved copy of your chat goes cold.

## If something goes wrong

- If `/plugin marketplace add` says it cannot find the folder, check the path. The folder you give must hold the `.claude-plugin` folder.
- To turn Model Selector off, type `/pick-model off`.
- To turn any mod off, type `/plugin disable <name>@claude-model-selector`. The other mods keep working.
