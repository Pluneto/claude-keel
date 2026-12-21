# Status line

Back to the [README](../README.md). `<config>` is the folder in `$CLAUDE_CONFIG_DIR` if you set it, else `~/.claude`.

```text
Opus 5.5 · high · /…/worktrees/feature-x · ⎇ worktree-feature-x (wt feature-x)
ctx ██▌░░░░│░░ 25% 100k/400k │ 5h ███████▊░░ 77% left ↻ 2h10m │ week █████▉░░░░ 59% left ↻ Tue 16:33
Opus 5.5 · high · /…/worktrees/feature-x · ⎇ worktree-feature-x (wt feature-x)
ctx 25% 100k/400k nudge 300k │ 5h 77% left ↻ 2h10m │ week 59% left ↻ Tue 16:33
Opus 5.5 · high · feature-x · ⎇ worktree-feature-x
ctx 25% │ 5h 77% ↻ 2h10m │ wk 59% ↻ Tue 16:33
```

The picture shows the status line in a wide, a medium and a narrow terminal (the [README](../README.md) shows the wide one): a text render of the test fixture `tests/fixtures/statusline/auto-400k.json` (Opus 5.5 on its 400K auto-compact window, keel's nudge at 300K) at the tests' fixed clock, in UTC.

- **Line 1:** the model (from its id, such as `Opus 5.5`), the effort, the folder as its last two parts (`~/…/two/parts`), and the branch with the worktree's name. When the line does not fit, it shows the folder's name instead of the path, then leaves out the worktree's name.
- **Line 2:** the context bar with the tokens in use and the auto-compact window, then what is left of the 5-hour and the weekly limit. `↻` is when that limit resets: the time until it for the 5-hour limit, your local weekday and time for the weekly one.
- **The context counts toward auto-compact.** Since Claude Code 2.1.336 it sends the context percent as a share of the auto-compact window (the point where it compacts on its own), so the bar, the percent, the colours and the tokens all measure that window: `100k/400k` on a model with a 1M context and the default 400K window. Claude Code sends the percent as a whole number, so keel works the window out from the tokens and the percent once the percent reaches 10, picking the roundest size that fits; until then the tokens show without a size. With auto-compact off, the window is the model's whole context. Before Claude Code 2.1.336, the line shows the tokens against the whole context, as Claude Code's percent did.
- **`│` is where keel nudges.** The tick in the context bar marks the cell (a tenth of the bar) that holds the context size at which keel's [compaction helper](compaction.md) asks Claude to save its state; a medium terminal shows the exact number as `nudge 300k`, a narrow one leaves it out. keel's hook works the point out at the end of each turn, from the window keel's status line records; when a turn is a single reply, the status line records it just after the hook has run. So after the session's first turn, and in the turn after you change the model or the window, the tick can still sit where keel's own estimate puts it (the bar's last cell when that is past the window), and the next turn moves it. Once the fill reaches the tick's cell it covers the tick, which can be a little before the nudge. The tick shows only while the `compaction` option is on.
- **Narrow terminals:** the bars go first, then the token counts, the `nudge` point and the word `left`.
- **Colour means a warning:** the context turns yellow at 70% and red at 85%; a limit turns yellow under 25% left and red under 10% left.
- **`–` means no data:** a limit whose reset time has passed (until Claude Code sends the new window), a session that has not used any context yet, and an API key instead of a Pro or Max plan, where Claude Code sends no limits.
- **It redraws every minute:** Claude Code runs a status line on events, such as a new message, and those stop while the session is idle. So setup gives keel's `statusLine` `"refreshInterval": 60`, which redraws it every 60 seconds and keeps the countdowns current. A redraw takes a few milliseconds. When setup replaces your own status line, it keeps that line's `padding` if it is valid (a whole number, 0 or more) and its `refreshInterval` if it is valid (1 or more), which then takes the place of 60; it leaves out the line's other keys and any invalid value. You may change or delete either key on keel's line; removal still works.
- **`padding`:** keel reads the `padding` of the `statusLine` in your user `settings.json` (`<config>/settings.json`) and makes its lines narrower by twice that, as Claude Code's docs advise, so line 2 is not cut off with `…`. A `padding` set only in a project's settings is not read.
