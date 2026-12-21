# What keel changes

Back to the [README](../README.md).

A Claude Code plugin that keeps long sessions steady. It has three parts, and each one switches on and off on its own:

- **Status line:** two lines: model and effort, folder, branch and worktree; then a context bar with a tick where keel's compaction nudge comes, and what is left of your 5-hour and weekly usage limits.
- **Compaction helper:** before auto-compact cuts in mid-task, Claude saves its state and ends its turn with a `/compact` line. Inside tmux, keel can type that line for you. `/keel:compact` starts the same thing whenever you want.
- **Pins:** instructions in plain text files that you save, share and switch on per task with `#pin <name>`. Default pins are your custom instructions. Pins come back after every compaction.

## What it changes

`<config>` is the folder in `$CLAUDE_CONFIG_DIR` if you set it, else `~/.claude`.

| Part | Files keel writes | Settings keys | Hooks (events) | Typed into your terminal | Left after removal |
|---|---|---|---|---|---|
| Setup | `<config>/keel/state.json` (your values from before keel), `<config>/keel/remove.sh` (the remover, for after an uninstall), and a backup `settings.json.bak-keel-<date>-<time>` before each change to an existing `settings.json` | none of its own | none | nothing | the backups |
| Status line | `<config>/keel/statusline`, a small launcher that runs the status line from the installed plugin, so updates need no new setup; on Claude Code 2.1.336 or later, `<config>/live-state/<session id>.window`, one line with the session's auto-compact window and model, written only when it changes | `statusLine`; when it replaces your own status line, with that line's valid `padding` and `refreshInterval`; with `"refreshInterval": 60` when there is no valid `refreshInterval` to keep, so the reset countdowns stay current while the session is idle | none | nothing | the `.window` files; your earlier `statusLine` comes back |
| Compaction helper | Claude writes its notes to `<config>/live-state/<session id>.md` when keel asks it to (keel uses an existing `live-state/<session id>.md` in the repository's git folder instead, if there is one); keel keeps small marker files next to them and in `<config>/live-state/`, and `<config>/live-state/<session id>.nudge-at` with the context size it nudges at; `/keel:compact` leaves `<config>/live-state/<session id>.manual` until its turn ends, you send another message or a compaction runs | `autoCompactWindow`, only if you choose a window | `Stop`, `PostToolBatch`, `UserPromptSubmit` (for `/keel:compact`), `PreCompact`, `SessionStart` (after a compaction) | only in a tmux session started with `KEEL_AUTOTYPE=1` (`claude-tmux` sets it): the `/compact <focus>` line and Enter, then a one-line resume prompt (see [auto-typing](claude-tmux.md)) | the live-state files and their markers |
| Launcher | `<config>/keel/claude-tmux`; if you choose: the link `~/.local/bin/claude-tmux` and one alias line in `~/.bashrc` or `~/.zshrc` (or `$ZDOTDIR/.zshrc`) | none | none | nothing | nothing; terminals that are already open keep the alias until you close them or run `unalias claude` |
| Pins | `<config>/keel/pins/` with the starter pin `instructions` and the examples `review`, `test-first` and `plain-words`, and `<config>/keel/defaults` listing `instructions`, each only where no file of that name is there; `<config>/keel/defaults.<family>` (such as `defaults.opus`), only when you type `#pin default model <name>` or `#unpin default model <name>`; in the plugin's data folder, which pins each session has on, and the model each session and each Claude Code process is on (also while the `pins` option is off) | none | `UserPromptSubmit`, `SessionStart`, `PreCompact`; `PostModelSwitch` and `Stop`, only to record the model | nothing | your pin library, your defaults list and every `defaults.<family>` file (the data folder goes with the plugin) |

Claude Code itself records the plugin in `settings.json` (`enabledPlugins`, `extraKnownMarketplaces` and, once you change an option, `pluginConfigs`) and keeps its copy and records under `<config>/plugins/`. Uninstalling and removing the marketplace take keel's entries out again; a key whose last entry was keel's stays as an empty object, and a marketplace you keep keeps its entry.

keel changes nothing else. Each setup run refreshes keel's own files in `<config>/keel/` (`statusline`, `claude-tmux`, `remove.sh`). Apart from those, its `state.json` and `settings.json`, keel never replaces a file, link or pin that is already there. It writes `settings.json` only while the file is unchanged since it read it (a write Claude Code makes in the few milliseconds between keel's last check and its own write can still be lost), keeps a symlinked `settings.json` or rc file a symlink, and refuses a `settings.json` that is not valid JSON. It appends the alias line and changes nothing else in the rc file; it adds nothing to a file with other hard links or one that already has a keel line you edited. On macOS, Terminal starts bash as a login shell, which reads `~/.bash_profile` and not `~/.bashrc`; if yours does not load `~/.bashrc`, add `[ -f ~/.bashrc ] && . ~/.bashrc` to it.

## Switch parts on and off

| Option | Default | What it does |
|---|---|---|
| `statusline` | on | keel's two-line status line; off shows one dim hint line instead |
| `compaction` | on | the nudge, `/keel:compact`, the state hand-over and the auto-typing |
| `pins` | on | every pin and pin line; off, keel attaches no pins and ignores pin lines, and only records the session's model |
| `nudge_tokens` | empty | nudge at this many context tokens (a positive whole number) instead of at whichever comes first: 75% of the window or 40K tokens before it; `0` works like empty, so set it to `0` to go back to that rule |
| `nudge_tokens_by_model` | empty | a nudge point per model family, as `family=tokens` entries with a space between them, such as `fable=250000 opus=300000`; on a model of that family the entry wins over `nudge_tokens`; `0` alone means no entries (see [which point applies](compaction.md)) |

Change them in `/config` (the keel rows) or in `/plugin` → keel → **Configure options**. When the change applies:

- In `/config` it applies at once: Claude Code saves it and reloads the plugin. If the row says `saved; /reload-plugins applies it`, run `/reload-plugins`. Closing the `/plugin` panel after a change there runs `/reload-plugins` for you.
- From your shell, `claude plugin configure keel@keel` lists the options, and a JSON object of string values on stdin sets them, for example `echo '{"compaction": "false"}' | claude plugin configure keel@keel --values-stdin`. That applies to the hooks after you restart Claude Code, as it says. An empty string leaves a value as it is (`No configuration changes.`), so to take `nudge_tokens` back to its default rule, set it to `0`: `echo '{"nudge_tokens": "0"}' | claude plugin configure keel@keel --values-stdin`. `nudge_tokens_by_model` is cleared with `0` the same way.
- The status line reads the `statusline` option every time it draws, so that one applies with its next update, whichever way you changed it.

**Disable versus remove.** `claude plugin disable keel@keel` (or **Disable plugin** in `/plugin`) turns off all of keel at once: its hooks, its skills and the status line, which then shows one dim hint line. `claude plugin enable keel@keel` turns it back on. From your shell, the status line follows with its next update; the hooks and skills follow after `/reload-plugins` or in the next session. Disabling only sets keel's entry in `enabledPlugins` to `false`; it undoes none of setup's changes: the `statusLine` key, the launcher link, the alias line and any `autoCompactWindow` stay until you remove keel.
