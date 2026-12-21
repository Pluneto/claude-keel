# keel

A plugin for Claude Code (and only Claude Code) that keeps long sessions steady: a status line with context and usage-limit meters, a compaction helper that saves Claude's state before auto-compact cuts in, and a library of pins, instructions you switch on per task. Each part switches on and off on its own.
```text
Opus 5.5 · high · /…/worktrees/feature-x · ⎇ worktree-feature-x (wt feature-x)
ctx ██▌░░░░│░░ 25% 100k/400k │ 5h ███████▊░░ 77% left ↻ 2h10m │ week █████▉░░░░ 59% left ↻ Tue 16:33
```
It needs Claude Code 2.1.292 or later, `jq`, `python3` and `git`, on macOS, Linux or WSL; `tmux` is optional. [Details and install commands](docs/install.md#requirements).

## Install
```sh
claude plugin install keel --marketplace Pluneto/claude-keel
```
Then start Claude Code and run `/keel:setup`: it shows [what keel changes on your machine](docs/what-it-changes.md) and asks before it changes anything.

## Remove
Run `/keel:remove` in Claude Code, then the two shell lines in step 2 of [Remove keel](docs/remove.md) to uninstall the plugin.

## Documentation
- [Install](docs/install.md): requirements per system, and what setup asks you
- [What keel changes](docs/what-it-changes.md): every file, setting and hook, and how to switch parts on and off
- [Remove keel](docs/remove.md): every removal step, and what stays behind
- [Status line](docs/status-line.md): what each meter, mark and colour means
- [Pins](docs/pins.md): the pin lines, default pins, sharing and security
- [Compaction helper](docs/compaction.md): when keel nudges, and `/keel:compact`
- [claude-tmux](docs/claude-tmux.md): the launcher, auto-typing and tmux settings
- [Development](docs/development.md): the tests, and how to report a problem

License: [MIT](LICENSE)
