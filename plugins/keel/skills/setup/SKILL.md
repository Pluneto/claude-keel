---
description: Set up keel's status line, the claude-tmux launcher, an optional auto-compact window and your pin library, with a backup and your confirmation before anything of yours is replaced
disable-model-invocation: true
allowed-tools: Bash("${CLAUDE_PLUGIN_ROOT}/scripts/keel" check) Bash("${CLAUDE_PLUGIN_ROOT}/scripts/keel" setup) Bash("${CLAUDE_PLUGIN_ROOT}/scripts/keel" setup *)
---

Set up keel for the user. The script does all the work and writes every message; your part is to run it, show what it prints, ask the user the choices below, and pass their answers as flags. Never edit settings.json, rc files or keel's files yourself.

1. Run `"${CLAUDE_PLUGIN_ROOT}/scripts/keel" check` and show the user its output as it is.
2. If the output ends with `ready: no`, tell the user each `blocked:` line with its fix, say that nothing was changed, and stop.
3. Ask the user these choices together, in one message. Offer only what the check output offers, and say that each one is optional and that `/keel:remove` undoes it:
   - **Status line:** only if the output has a `confirm: statusLine` line. Show the value from the `statusLine now:` line and what the `setup would:` line says keel keeps of it, leaves out and adds, and ask whether keel may replace it; `/keel:remove` puts it back. If they do not agree, say that nothing was changed, and stop.
   - **Launcher link:** only if a `launcher: can link` line is there. Ask whether keel may link `~/.local/bin/claude-tmux` to its copy, so `claude-tmux` starts Claude Code inside tmux and keel can type `/compact` for them there. If a `note:` line says `~/.local/bin` is not on PATH, say so.
   - **Alias:** for each `alias bash: can …` or `alias zsh: can …` line, ask whether keel may add the `alias line:` shown to that file, so plain `claude` starts in tmux too. Say that keel adds exactly that one line and changes nothing else in the file.
   - **Auto-compact window:** show the `autoCompactWindow now:` line and any `note:` about it, and ask whether they want keel to set `autoCompactWindow` to a number of tokens from 100000 to 1000000 (for example 350000), or leave it as it is. Leaving it is the default.
   If an item says `unavailable`, tell the user its reason and fix, and do not offer it.
   The `pins:` and `default pins:` lines need no question: setup creates the pin library and the defaults list when they are missing and never replaces a pin or the list. Mention them so the user knows where their pins live.
4. Run `"${CLAUDE_PLUGIN_ROOT}/scripts/keel" setup` with a flag for each yes, and no flag for anything else:
   - `--replace-statusline=...` exactly as the `confirm:` line prints it; the value ties their yes to the status line they saw;
   - `--launcher` for the launcher link;
   - `--alias=bash`, `--alias=zsh` or `--alias=bash,zsh` for the alias;
   - `--auto-compact-window=N` with the whole number they chose (convert `350k` to `350000`).
5. Show the user the output as it is. If the command failed, show its message and stop: do not retry with other flags and do not work around it. If it says the statusLine changed after the user was asked, start again at step 1 once, so the value you show and the flag you pass come from the same check.
