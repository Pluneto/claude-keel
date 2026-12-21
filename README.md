# keel

A Claude Code plugin that keeps long sessions steady. It has three parts, and each one switches on and off on its own:

- **Status line:** two lines: model and effort, folder, branch and worktree; then a context bar with a tick where keel's compaction nudge comes, and what is left of your 5-hour and weekly usage limits.
- **Compaction helper:** before auto-compact cuts in mid-task, Claude saves its state and ends its turn with a `/compact` line. Inside tmux, keel can type that line for you. `/keel:compact` starts the same thing whenever you want.
- **Pins:** instructions in plain text files that you save, share and switch on per task with `#pin <name>`. Default pins are your custom instructions. Pins come back after every compaction.

Version 1.1.0: keel works with Claude Code only, on macOS, Linux and WSL.

```text
Opus 5.5 · high · /…/worktrees/feature-x · ⎇ worktree-feature-x (wt feature-x)
ctx ██▌░░░░│░░ 25% 100k/400k │ 5h ███████▊░░ 77% left ↻ 2h10m │ week █████▉░░░░ 59% left ↻ Tue 16:33
Opus 5.5 · high · /…/worktrees/feature-x · ⎇ worktree-feature-x (wt feature-x)
ctx 25% 100k/400k nudge 300k │ 5h 77% left ↻ 2h10m │ week 59% left ↻ Tue 16:33
Opus 5.5 · high · feature-x · ⎇ worktree-feature-x
ctx 25% │ 5h 77% ↻ 2h10m │ wk 59% ↻ Tue 16:33
```

The status line in a wide, a medium and a narrow terminal: a text render of the test fixture `tests/fixtures/statusline/auto-400k.json` (Opus 5.5 on its 400K auto-compact window, keel's nudge at 300K) at the tests' fixed clock, in UTC.

- **Line 1:** the model (from its id, such as `Opus 5.5`), the effort, the folder as its last two parts (`~/…/two/parts`), and the branch with the worktree's name. When the line does not fit, it shows the folder's name instead of the path, then leaves out the worktree's name.
- **Line 2:** the context bar with the tokens in use and the auto-compact window, then what is left of the 5-hour and the weekly limit. `↻` is when that limit resets: the time until it for the 5-hour limit, your local weekday and time for the weekly one.
- **The context counts toward auto-compact.** Since Claude Code 2.1.336 it sends the context percent as a share of the auto-compact window (the point where it compacts on its own), so the bar, the percent, the colours and the tokens all measure that window: `100k/400k` on a model with a 1M context and the default 400K window. Claude Code sends the percent as a whole number, so keel works the window out from the tokens and the percent once the percent reaches 10, picking the roundest size that fits; until then the tokens show without a size. With auto-compact off, the window is the model's whole context. Before Claude Code 2.1.336, the line shows the tokens against the whole context, as Claude Code's percent did.
- **`│` is where keel nudges.** The tick in the context bar marks the cell (a tenth of the bar) that holds the context size at which keel's [compaction helper](#compaction-helper) asks Claude to save its state; a medium terminal shows the exact number as `nudge 300k`, a narrow one leaves it out. keel's hook works the point out at the end of each turn, from the window keel's status line records; when a turn is a single reply, the status line records it just after the hook has run. So after the session's first turn, and in the turn after you change the model or the window, the tick can still sit where keel's own estimate puts it (the bar's last cell when that is past the window), and the next turn moves it. Once the fill reaches the tick's cell it covers the tick, which can be a little before the nudge. The tick shows only while the `compaction` option is on.
- **Narrow terminals:** the bars go first, then the token counts, the `nudge` point and the word `left`.
- **Colour means a warning:** the context turns yellow at 70% and red at 85%; a limit turns yellow under 25% left and red under 10% left.
- **`–` means no data:** a limit whose reset time has passed (until Claude Code sends the new window), a session that has not used any context yet, and an API key instead of a Pro or Max plan, where Claude Code sends no limits.
- **It redraws every minute:** Claude Code runs a status line on events, such as a new message, and those stop while the session is idle. So setup gives keel's `statusLine` `"refreshInterval": 60`, which redraws it every 60 seconds and keeps the countdowns current. A redraw takes a few milliseconds. When setup replaces your own status line, it keeps that line's `padding` if it is valid (a whole number, 0 or more) and its `refreshInterval` if it is valid (1 or more), which then takes the place of 60; it leaves out the line's other keys and any invalid value. You may change or delete either key on keel's line; removal still works.
- **`padding`:** keel reads the `padding` of the `statusLine` in your user `settings.json` (`<config>/settings.json`) and makes its lines narrower by twice that, as Claude Code's docs advise, so line 2 is not cut off with `…`. A `padding` set only in a project's settings is not read.

## Requirements

- Claude Code **2.1.292 or later**. Check with `claude --version`; update with `claude update`; install it from [its setup page](https://code.claude.com/docs/en/setup).
- `jq` 1.6 or later, `python3` and `git`. `tmux` 3.0 or later and `ps` are optional: keel types `/compact` for you only inside tmux, and only with `ps`, which it also needs to see the `--autocompact` flag you start `claude` with. `/keel:setup` reports each one that is missing.
- macOS, Linux or WSL. Native Windows is not supported.

| System | Install the dependencies |
|---|---|
| macOS | `xcode-select --install` (python3 and git), then `brew install jq tmux` (`ps` is part of macOS) |
| Debian, Ubuntu, WSL | `sudo apt update && sudo apt install jq python3 git tmux procps` |
| Fedora | `sudo dnf install jq python3 git tmux procps-ng` |
| Arch | `sudo pacman -S jq python git tmux procps-ng` |

## Install

In your shell:

```sh
claude plugin install keel --marketplace Pluneto/claude-keel
```

This adds the marketplace `keel` to your user settings and installs the plugin `keel@keel` for your user. It also says that keel's options are not set yet: that is fine, unset options keep their defaults (below). Then start Claude Code (in a session that is already open, run `/reload-plugins` first) and run `/keel:setup`.

`/keel:setup` runs `keel check`, which changes nothing and shows what setup would do. Then it asks you, in one message:

- whether keel may replace the `statusLine` you have now, if you have one (it shows it to you, and which of its `padding` and `refreshInterval` keel keeps; removal puts it back);
- whether to link the `claude-tmux` launcher into `~/.local/bin`;
- whether to add an `alias claude=…` line for the launcher to `~/.bashrc` or `~/.zshrc`;
- whether to set an auto-compact window (`autoCompactWindow`), or leave it as it is.

Nothing changes before you answer. If you say no to replacing your status line, setup stops there and changes nothing; the other three are optional. The status line appears with your next message.

## What it changes

`<config>` is the folder in `$CLAUDE_CONFIG_DIR` if you set it, else `~/.claude`.

| Part | Files keel writes | Settings keys | Hooks (events) | Typed into your terminal | Left after removal |
|---|---|---|---|---|---|
| Setup | `<config>/keel/state.json` (your values from before keel), `<config>/keel/remove.sh` (the remover, for after an uninstall), and a backup `settings.json.bak-keel-<date>-<time>` before each change to an existing `settings.json` | none of its own | none | nothing | the backups |
| Status line | `<config>/keel/statusline`, a small launcher that runs the status line from the installed plugin, so updates need no new setup; on Claude Code 2.1.336 or later, `<config>/live-state/<session id>.window`, one line with the session's auto-compact window and model, written only when it changes | `statusLine`; when it replaces your own status line, with that line's valid `padding` and `refreshInterval`; with `"refreshInterval": 60` when there is no valid `refreshInterval` to keep, so the reset countdowns stay current while the session is idle | none | nothing | the `.window` files; your earlier `statusLine` comes back |
| Compaction helper | Claude writes its notes to `<config>/live-state/<session id>.md` when keel asks it to (keel uses an existing `live-state/<session id>.md` in the repository's git folder instead, if there is one); keel keeps small marker files next to them and in `<config>/live-state/`, and `<config>/live-state/<session id>.nudge-at` with the context size it nudges at; `/keel:compact` leaves `<config>/live-state/<session id>.manual` until its turn ends, you send another message or a compaction runs | `autoCompactWindow`, only if you choose a window | `Stop`, `PostToolBatch`, `UserPromptSubmit` (for `/keel:compact`), `PreCompact`, `SessionStart` (after a compaction) | only in a tmux session started with `KEEL_AUTOTYPE=1` (`claude-tmux` sets it): the `/compact <focus>` line and Enter, then a one-line resume prompt (see below) | the live-state files and their markers |
| Launcher | `<config>/keel/claude-tmux`; if you choose: the link `~/.local/bin/claude-tmux` and one alias line in `~/.bashrc` or `~/.zshrc` (or `$ZDOTDIR/.zshrc`) | none | none | nothing | nothing; terminals that are already open keep the alias until you close them or run `unalias claude` |
| Pins | `<config>/keel/pins/` with the starter pin `instructions` and the examples `review`, `test-first` and `plain-words`, and `<config>/keel/defaults` listing `instructions`, each only where no file of that name is there; which pins each session has on, in the plugin's data folder | none | `UserPromptSubmit`, `SessionStart`, `PreCompact` | nothing | your pin library and defaults list (the data folder goes with the plugin) |

Claude Code itself records the plugin in `settings.json` (`enabledPlugins`, `extraKnownMarketplaces` and, once you change an option, `pluginConfigs`) and keeps its copy and records under `<config>/plugins/`. Uninstalling and removing the marketplace take keel's entries out again; a key whose last entry was keel's stays as an empty object, and a marketplace you keep keeps its entry.

keel changes nothing else. Each setup run refreshes keel's own files in `<config>/keel/` (`statusline`, `claude-tmux`, `remove.sh`). Apart from those, its `state.json` and `settings.json`, keel never replaces a file, link or pin that is already there. It writes `settings.json` only while the file is unchanged since it read it (a write Claude Code makes in the few milliseconds between keel's last check and its own write can still be lost), keeps a symlinked `settings.json` or rc file a symlink, and refuses a `settings.json` that is not valid JSON. It appends the alias line and changes nothing else in the rc file; it adds nothing to a file with other hard links or one that already has a keel line you edited. On macOS, Terminal starts bash as a login shell, which reads `~/.bash_profile` and not `~/.bashrc`; if yours does not load `~/.bashrc`, add `[ -f ~/.bashrc ] && . ~/.bashrc` to it.

## Switch parts on and off

| Option | Default | What it does |
|---|---|---|
| `statusline` | on | keel's two-line status line; off shows one dim hint line instead |
| `compaction` | on | the nudge, `/keel:compact`, the state hand-over and the auto-typing |
| `pins` | on | every pin and pin line; off, keel attaches no pins and ignores pin lines |
| `nudge_tokens` | empty | nudge at this many context tokens (a positive whole number) instead of at whichever comes first: 75% of the window or 40K tokens before it; `0` works like empty, so set it to `0` to go back to that rule |

Change them in `/config` (the keel rows) or in `/plugin` → keel → **Configure options**. When the change applies:

- In `/config` it applies at once: Claude Code saves it and reloads the plugin. If the row says `saved; /reload-plugins applies it`, run `/reload-plugins`. Closing the `/plugin` panel after a change there runs `/reload-plugins` for you.
- From your shell, `claude plugin configure keel@keel` lists the options, and a JSON object of string values on stdin sets them, for example `echo '{"compaction": "false"}' | claude plugin configure keel@keel --values-stdin`. That applies to the hooks after you restart Claude Code, as it says. An empty string leaves a value as it is (`No configuration changes.`), so to take `nudge_tokens` back to its default rule, set it to `0`: `echo '{"nudge_tokens": "0"}' | claude plugin configure keel@keel --values-stdin`.
- The status line reads the `statusline` option every time it draws, so that one applies with its next update, whichever way you changed it.

**Disable versus remove.** `claude plugin disable keel@keel` (or **Disable plugin** in `/plugin`) turns off all of keel at once: its hooks, its skills and the status line, which then shows one dim hint line. `claude plugin enable keel@keel` turns it back on. From your shell, the status line follows with its next update; the hooks and skills follow after `/reload-plugins` or in the next session. Disabling only sets keel's entry in `enabledPlugins` to `false`; it undoes none of setup's changes: the `statusLine` key, the launcher link, the alias line and any `autoCompactWindow` stay until you remove keel.

## Remove keel

1. Undo what setup changed: run `/keel:remove` in Claude Code. While keel is disabled, or after you uninstalled it, run the remover in your shell instead (with `CLAUDE_CONFIG_DIR` set, it is `"$CLAUDE_CONFIG_DIR/keel/remove.sh"`):

   ```sh
   ~/.claude/keel/remove.sh
   ```

2. Uninstall the plugin and remove its marketplace. Skip a step you already did, and keep the marketplace if you added it for something else:

   ```sh
   claude plugin uninstall keel@keel
   claude plugin marketplace remove keel
   ```

Removal puts back the `statusLine` and `autoCompactWindow` you had before setup, but only while they still hold keel's value: if you pointed one at something else after setup, keel leaves yours and tells you what it was before (options you added to keel's own `statusLine`, such as `padding`, go with keel's line). Every other setting stays as it is, including the ones you changed after setup. It deletes keel's alias line (only that exact line; a changed line stays, and keel tells you), the `~/.local/bin/claude-tmux` link while it still points at keel's copy, and keel's files in `<config>/keel/`. While an alias line or `statusLine` still names keel's files (by their full path, as `~/…`, or quoted), it keeps them and tells you which line to change: do that and run it again before you uninstall. It keeps the backups, the live-state files, your pin library `<config>/keel/pins/` and your `<config>/keel/defaults`, and says where the pins are; delete them by hand if you want them gone.

## Pins

A pin is a Markdown file, `<config>/keel/pins/<name>.md`. keel attaches the text of every pin that is on to your conversation, as your own instructions, and attaches it again after every compaction. Names use `a-z`, `0-9` and `-`, up to 40 characters (`save` and `default` are taken).

Type these lines in a message, each on a line of its own:

| Line | What it does |
|---|---|
| `#pin <name>` | Switches that pin on for this session. |
| `#unpin <name>` | Switches it off for this session; this works for a default pin too. |
| `#pins` | Lists your pins and shows which are on. |
| `#pin save <name>` | Saves the lines below it as a new pin and switches it on. An existing name is refused. |
| `#pin` | Pins the lines below it for this session only (the ad-hoc pin, not saved). |
| `#unpin` | Switches off the ad-hoc pin and the pins you switched on in this session; default pins stay on. |
| `#pin default <name>` | Adds the pin to your default pins, which are on in every new session. |
| `#unpin default <name>` | Takes it off the default pins. |

A message that holds only pin lines (and the text below `#pin` or `#pin save`) gets keel's answer at once and starts no Claude turn; the pins reach Claude with your next message. Pin lines inside a normal message apply too, and the message goes on. A pin line counts only on a line of its own, outside a fenced code block (```` ``` ```` or `~~~`), outside a paste that Claude Code marks as pasted text, and outside a background subagent's report (an `<agent-message …>` line, the report, and a `</agent-message>` line; the report ends at the first `</agent-message>` line). The text below `#pin` or `#pin save` runs to the next pin line or to a subagent's report outside a fenced code block, which stays in the message. Claude Code does not mark every paste, so put text you paste from elsewhere in a fenced code block when it may hold pin lines.

**Default pins are your custom instructions.** `<config>/keel/defaults` lists one pin name per line; those pins are on at the start of every session and after `/clear`. Edit the starter pin `instructions` or the list as you like; a change to the list applies to new sessions.

**Compaction, resume and `/clear`.** After a compaction, and when you resume a session, every pin that was on comes back, and a pin you switched off stays off. `/clear` starts a new conversation, so only the default pins come back.

**Size limit.** keel keeps the pins it attaches, with its notes on them, within 9,500 characters (Claude Code caps hook context at 10,000). Over it, keel attaches whole pins in this order: the ad-hoc pin, the pins you switched on, the default pins, and names the rest with their file paths, as many as fit.

**Sharing a pin.** A pin is just a file: send it, commit it or post it as a gist. To use one, save it as `<config>/keel/pins/<name>.md` and type `#pin <name>`. [`plugins/keel/examples/pins/`](plugins/keel/examples/pins) has a few to start from.

**Security.** A pin's text reaches Claude as your own instruction, so a pin file from someone else becomes your instruction: read it before you save it or switch it on. keel never makes a shared pin a default on its own, never treats lines inside a pin file as pin lines, and reads only regular files in the pin folder. keel also cannot tell who wrote a prompt: Claude Code runs the same hook, with the same fields, for prompts you did not type. keel ignores pin lines in a background subagent's report: Claude Code wraps the report in an `<agent-message …>` block and escapes any `</agent-message>` inside it, so a report cannot end its block early. A prompt from `/loop` or a scheduled task arrives unmarked, as its plain text, so its pin lines act like typed ones, also when Claude or `/loop` itself wrote that prompt. A message from another session arrives in a different block (`<cross-session-message …>` in Claude Code 2.1.334), which keel does not skip and has not been tested against: treat a pin line in one as acting like one you typed.

## Compaction helper

When the context reaches 75% of the auto-compact window (or 40K tokens before it, if that comes first), or the `nudge_tokens` option, keel asks Claude once to save its state to `<config>/live-state/<session id>.md` and to end its turn with a `/compact <focus>` line. You run that line (or keel types it, below) before auto-compact cuts in mid-task. The compaction summary is told to keep what is newer than the file, and the file is attached again right after the compaction, so Claude picks up where it was. This works in any folder, also outside a git repository.

**Compact when you want: `/keel:compact`.** Type `/keel:compact` at any context size, for example when a step is done and the next one is a new topic. Claude saves its state to the same live-state file and ends its turn with the same `/compact <focus>` line, and after the compaction the file and your pins come back as after a nudge. Add a focus to choose what the summary keeps in view, as in `/keel:compact finish the tests`; without one, Claude picks it. keel makes the focus one line without control characters and cuts it to 300 characters. In a `claude-tmux` session keel types the line for you (below); anywhere else, Claude asks you to run it. If you never run the line, nothing is lost: the nudge still comes later. With the `compaction` option off, Claude only tells you how to switch it on. The command was proven on Claude Code 2.1.354; on an older one that does not hand the command to keel's hook, Claude says that keel's compaction helper did not answer and how to fix it, and saves nothing.

**In the middle of a long turn.** Claude Code compacts on its own (auto-compact) when the context nears its window, also in the middle of a turn, and a long turn, such as a build that runs for hours or an orchestrator waiting on its subagents, may not end before that. So keel also checks after each round of tool calls: once the context passes the same point, it asks Claude once, without ending the turn, to write the same live-state file and carry on. When auto-compact then cuts in, the summary and the file bring Claude back to where it was; if the turn ends first, the nudge above still comes. keel never asks a subagent. The check adds that round's tool output (counted as one token per three characters, which errs early) to the count, so one long subagent report cannot pass the point unseen. Near the point, it first waits, for at most a second, until Claude Code has written the reply that called those tools, so the count is not a step behind; a single step that adds more than the gap between the point and auto-compact (about 55K tokens on a 350K or 400K window) can still skip the save, and that compaction runs as it would without keel. This save was proven on Claude Code 2.1.351; on an older one that sends no `PostToolBatch` event, only the turn-end nudge comes.

**After an auto-compaction, Claude says so.** keel asks Claude to start its next message with one line saying that Claude Code compacted the conversation automatically, and whether it resumed from the live-state file, from an older one (not updated since the compaction before, so the summary's newer facts win) or from the summary alone. A `/compact` you run gets no such line.

**The window comes from keel's status line when it can.** Claude Code tells hooks no window size, but it tells the status line, from version 2.1.336 on (see "The context counts toward auto-compact" above). Once the context percent reaches 10, keel's status line records the window in `<config>/live-state/<session id>.window`, and the hook uses that window for the same model before anything else; `nudge_tokens` still wins over it. `CLAUDE_AUTOCOMPACT_PCT_OVERRIDE` still applies on top, because Claude Code's percent does not include it. The hook records the point it nudges at in `<session id>.nudge-at` for the status line's tick. If keel's status line is off or replaced from the start of a session, or on an older Claude Code, the hook estimates the window as below; if you switch the status line off in the middle of a session and then change the window, the hook keeps the last recorded window until the session ends.

**Without the status line, the 75% is an estimate.** keel then works the window out from what a hook can see, in Claude Code's documented order: `CLAUDE_CODE_AUTO_COMPACT_WINDOW`, the `--autocompact` flag, `modelSettings.<model>.autoCompactWindow` and `autoCompactWindow` in the settings files it can read, then the model's default window. A hook cannot see server-managed or MDM settings, `--settings` JSON, a `[1m]` model choice or a window raised for one conversation. Where the nudge comes too early or too late, set `nudge_tokens`: when it is set to 1 or more, it always wins. The `/config` row of a number option takes only a number, so set it to `0` to go back: `0` (like any number under 1) works exactly like an empty option. Without `nudge_tokens`, keel nudges at whichever comes first: 75% of the window, 40K tokens before the window (auto-compact runs about 33K below it, so this decides for windows under 160K), and, with `CLAUDE_AUTOCOMPACT_PCT_OVERRIDE` set (1 to 100), 75% of the point that percentage sets. With that override, a current 1M-context model's default window also becomes its full context outside remote sessions, as in Claude Code, so the nudge can come later than without it.

## The claude-tmux launcher and auto-typing

`claude-tmux` starts Claude Code inside tmux and sets `KEEL_AUTOTYPE=1`, so keel can type the `/compact` line for you. Run it as `<config>/keel/claude-tmux`, through the `~/.local/bin/claude-tmux` link, or through the alias setup can add. Each run starts a new tmux server of its own, `tmux -L keel-<folder>-<pid>`, so the session gets the whole environment of the shell you start it from, also while another keel session is running; your `~/.tmux.conf` applies, except for `destroy-unattached` and `exit-empty` (below). It runs plain `claude` with your arguments, without tmux, when:

- stdin or stdout is not a terminal, or you are already inside tmux (there claude runs in the current pane, with `KEEL_AUTOTYPE=1` set, so auto-typing works there too);
- the first argument is a subcommand: one word that starts with a lowercase letter and holds only lowercase letters, digits and dashes, such as `mcp` or `update` (so a one-word prompt also runs without tmux; quote a longer one);
- one of Claude Code's subcommands, as of Claude Code 2.1.334 and including those `claude --help` does not list (such as `mcp`, `plugin`, `update` or `remote-control`; the full list is in `claude-tmux`), is a whole argument before `--`, also after options, as in `claude --model opus mcp list`, so its output stays in your terminal. An option value or one-word prompt that equals such a name runs without tmux too, without a note, as in `claude -w auth`, `claude --plugin-dir plugins` or `claude --add-dir logs`. Write the value as `--worktree=auth`, `--plugin-dir=plugins` or `--add-dir=logs` (Claude Code 2.1.334 accepts that form), and give a prompt more than one word;
- an argument before `--` is `-p`/`--print`, `-v`/`--version`, `-h`/`--help`, `--bg`/`--background`, `--cloud`, `--remote`, `--desktop`, `--tmux` or `--init-only` (also as `--flag=value` where it takes one), or a cluster of short flags holding `p`, `v` or `h`, such as `-cp`; or the arguments start with one or both skip-permissions flags followed by `daemon`;
- tmux is missing or older than 3.0 (it says so).

Closing the terminal ends claude, as it does without tmux: claude-tmux sets `destroy-unattached on` and `exit-empty on` on its own tmux server, whatever your `~/.tmux.conf` says, so once no terminal is attached the session, claude and that server end and nothing is left running. The cost: a deliberate detach (`Ctrl-b d` by default) ends claude too, and there is nothing to reattach to. After a detach, tmux shows `[detached …]` and claude-tmux adds one line that claude has ended; `claude --continue` in the same folder picks the conversation up again. If a tmux hook of yours keeps the session alive anyway, it prints the command to reattach instead. When claude exits on its own, claude-tmux exits with claude's exit status. For a session that must outlive the terminal, start tmux yourself and run claude in it: inside tmux, claude-tmux runs plain claude in the current pane with `KEEL_AUTOTYPE=1`, and your own tmux settings decide what a detach does.

**From your own launcher.** A script that prepares a session (a fresh worktree, a fetch) and then starts Claude Code can end with `exec claude-tmux <claude arguments>` (or `exec "<config>/keel/claude-tmux" …`; an alias does not work in a script). claude-tmux then starts claude in tmux with the script's environment and `KEEL_AUTOTYPE=1`. If your script starts tmux itself, export `KEEL_AUTOTYPE=1` before claude runs in it: keel types only in a session that has it.

**What keel types, and when.** keel types into your terminal only when all of these hold:

- the session was started with `KEEL_AUTOTYPE=1` (claude-tmux sets it), runs inside tmux, and has the `compaction` option on;
- Claude just ended the turn right after keel's nudge, or the turn of your `/keel:compact` (never a subagent), and its last line is exactly `/compact <focus>`, with a focus of at most 300 characters and no control characters; keel tries once per nudge or command, and not at all for a `/keel:compact` you interrupted;
- between keel's hook and the tmux pane there is exactly one Claude Code process, an interactive one in the terminal's foreground, and the pane is neither in copy mode nor mirroring keys to other panes; a session whose arguments hold a `-p`-like word never gets keys;
- the input box is empty, with no draft and no queued message.

Before each key keel checks the pane and the foreground program again. It presses Enter only if its last look at the input box shows exactly the line it typed, so a key you press before that look cancels the Enter when it changes the box's text apart from spaces at the start or end (moving the cursor or adding such a space does not), and the line waits for you. tmux itself sends the Enter only while the pane's foreground program still has the name keel checked. Right after it pressed Enter on the `/compact` line, keel types the one-line resume prompt `[auto-resume after compaction - not a new instruction from the user] Continue with the next action in the live-state file.` the same way, only if the third line of the live-state file is `Resume: yes` and, after `/keel:compact`, only if Claude wrote that file since you typed the command. An error stops the typing; a line already typed then waits in the input box without its Enter.

**The gap that remains.** The checks and the keys are separate steps, so a program that takes over the terminal in the last milliseconds before a key arrives (a menu or picker you open, a shell after `Ctrl-Z`) can still receive the typed line without its Enter, and a key you press after keel's last look at the input box does not stop the Enter.

In every other session keel types nothing, and you run the `/compact` line yourself.

## tmux settings

keel writes no tmux configuration: these settings depend on your terminal and your taste, and `~/.tmux.conf` is your file. Each claude-tmux session starts its own tmux server, so it reads `~/.tmux.conf` when it starts, and a change applies to the next session. Take the lines you want:

```text
set -g extended-keys on
set -as terminal-features ",xterm*:extkeys"
set -g escape-time 10
set -g mouse on
set -g history-limit 50000
set -as terminal-features ",xterm-256color:RGB"
```

- `extended-keys` and `extkeys` (tmux 3.2 or later): Shift+Enter reaches Claude Code as a new line. Without them, Shift+Enter inside tmux sends the message; type `\` and then Enter for a new line instead. The `xterm*` pattern must match the `TERM` of your terminal.
- `escape-time 10`: Esc reaches Claude Code at once; before tmux 3.5, tmux waits 500 milliseconds after each Esc by default.
- `mouse on`: the mouse wheel scrolls back through the output.
- `history-limit 50000`: how many lines you can scroll back (the default is 2000).
- `RGB` (tmux 3.2 or later): full colour, where the terminal outside has it and its `TERM` is `xterm-256color`.

You do not need `destroy-unattached` for keel's sessions: claude-tmux sets it on its own server (above).

On WSL in Windows Terminal, if you run claude in a tmux session of your own and reattach to it from another tab, also add `set -ga update-environment " WT_SESSION"`, so that new windows and panes in that session get the new tab's `WT_SESSION`. claude itself keeps the one it started with, which a new claude-tmux session always has.

keel's auto-typing needs none of these. Without the first two, Shift+Enter does not make a new line inside tmux.

## Report a problem

Open an issue with the **Install problem** template. It asks for the output of `keel check`, which changes nothing. In Claude Code, `/keel:setup` shows that output first and changes nothing until you answer; from your shell, run:

```sh
p=$(jq -r '.plugins["keel@keel"][0].installPath // empty' "${CLAUDE_CONFIG_DIR:-$HOME/.claude}/plugins/installed_plugins.json")
k="$p/scripts/keel"; [ -f "$k" ] || k="$p/bin/keel"
if [ -n "$p" ]; then "$k" check; else echo "keel is not installed"; fi
```

Never paste tokens or your whole `settings.json` into an issue.

## Development

```sh
tests/run       # unit tests (bash and python3 unittest), each in a throwaway HOME
tests/e2e.sh    # the README's install command and removal steps, end to end, in throwaway HOMEs; needs claude, git and jq
```

The tests need `tmux` and `zsh` and fail without them; to run the rest knowingly, set `KEEL_TEST_ALLOW_MISSING=zsh` (or `tmux`). They never touch your real Claude Code config, rc files or default tmux server. Before a release, the maintainer runs [`docs/live-checklist.md`](docs/live-checklist.md) in a logged-in Claude Code.

## License

MIT
