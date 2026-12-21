# The claude-tmux launcher and auto-typing

Back to the [README](../README.md). `<config>` is the folder in `$CLAUDE_CONFIG_DIR` if you set it, else `~/.claude`.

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
