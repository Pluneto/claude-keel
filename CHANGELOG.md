# Changelog

All notable changes to keel are listed here. Versions follow [semver](https://semver.org/).

## 1.2.0 - 2026-12-22

### After updating from 1.1.0

1. Update the marketplace and the plugin (`claude plugin marketplace update keel`, then `claude plugin update keel@keel`), then run `/reload-plugins` in an open session, or start a new one: the new hook entries (`UserPromptSubmit` for the compaction helper, `PostModelSwitch` and `Stop` for the pins) and `/keel:compact` load only then. No new setup is needed: they come with the plugin, and the status line and the launcher did not change.
2. If you make a `defaults.<family>` file, you can run `/keel:setup` once to refresh `<config>/keel/remove.sh`, the remover for after an uninstall. The copy from 1.1.0 keeps those files too, but its report names only `defaults`. A session from 1.1.0 that you resume gets its family's default pins with your message after its first turn, because keel learns that session's model only then.
3. The documentation is now in `docs/`; the README links to each page.

### Added

- `/keel:compact [focus]` starts keel's hand-over whenever you want, at any context size (#1). Claude saves its state to the same live-state file and ends its turn with the same `/compact <focus>` line as after a nudge; in a `claude-tmux` session keel types that line under the same checks, anywhere else Claude asks you to run it. Your focus, made one line and cut to 300 characters, becomes the focus of that line; without one, Claude picks it. keel types the resume prompt only if Claude wrote the live-state file since you typed the command. A hand-over you interrupt types nothing later, and one you never finish does not stop later nudges. With the `compaction` option off, Claude tells you how to switch it on. The command is a new skill plus a `UserPromptSubmit` entry for keel's compaction hook, which keeps one marker file, `<config>/live-state/<session id>.manual`, until the command's turn ends. Proven on Claude Code 2.1.354; where the hook does not answer, Claude says so instead of making up a hand-over.
- Default pins per model family (#3). `<config>/keel/defaults.opus` lists pins that are on in every session on an Opus model, on top of the global `defaults`; `defaults.sonnet`, `defaults.haiku`, `defaults.fable` and any later family word work the same way. `#pin default model <name>` and `#unpin default model <name>` edit the list of the family the session is on and name the file. After a model switch, the old family's default pins go off and the new family's come on with your next message, and keel tells Claude that the model changed, not that you unpinned something; the pins that went off also stay out of the compaction summary. A pin you switched on or off by hand keeps its state. `#pins` now marks each default as `global default` or `default for <family>` and names the session's family. `#pin <name>` on a pin that is on as a default now records your choice, so the pin stays on if the model changes, and the answer says so. The pin hook also runs on `PostModelSwitch` and `Stop`, only to record the model in the plugin's data folder; the end of a turn only fills in a model keel does not know for certain, so one turn served by a fallback model does not swap your pins. `keel check` reports each `defaults.<family>` file and flags a name that is no family, and removal keeps every one. Proven on Claude Code 2.1.354; before 2.1.345 keel learns the model only at session start and on a switch.
- A nudge point per model family (#3). The new option `nudge_tokens_by_model` holds entries such as `fable=250000 opus=300000`. On a model of a listed family, its entry sets the nudge point, the mid-turn save and the status line's tick; it wins over `nudge_tokens`, and keel uses it unchanged, also above the model's window. On any other model nothing changes. keel skips an entry it cannot read, uses the others, and names the skipped ones, with the fix, in the message of the turn-end nudge. `0` alone means no entries. Proven on Claude Code 2.1.354.

### Changed

- `#pin <name>` on a pin that is already on as a default now records your choice, so that pin counts as one you switched on: it comes before the other defaults in the list and under the size limit. A default that you switch off and on again does too.
- A pin can now be both switched on by you and a default; `#unpin <name>` turns such a pin off, not only your own choice.
- `#pins` calls a pin in `defaults` a `global default` (before: `default`).
- When keel cannot write to the plugin's data folder, a session still starts with its default pins, and keel says which folder to make writable. Before, it attached nothing and said nothing.
- keel no longer promises to work on macOS. It is built and tested on Linux and WSL; the code written for macOS stays, untested. CI now runs only the plugin validation and the end-to-end test on the minimum Claude Code version; shellcheck, the unit tests and the end-to-end test on the current Claude Code run locally before a merge.
- The README is now a short start page: what keel is, the status line picture, install, remove and links. The full documentation moved to `docs/`: `install.md`, `what-it-changes.md` (with the options), `remove.md`, `status-line.md`, `pins.md`, `compaction.md`, `claude-tmux.md` (with the tmux settings) and `development.md` (with how to report a problem).

### Fixed

- keel no longer contradicts its own turn-end nudge. After the nudge asked Claude to save its state and end the turn with a `/compact` line, Claude's write of the live-state file set off the mid-turn check, which told Claude not to end the turn and not to write that line. Now the mid-turn check stays silent for the rest of the nudged turn, and that turn does not use up the one mid-turn save per compaction: if you ignore the nudge or interrupt Claude, a later long turn still gets it. This needs a Claude Code that sends hooks a `prompt_id` (checked on 2.1.354); on an older one the mid-turn check works as before.

### Tests and CI

- `tests/test_compact_midturn.py` has new tests for the mid-turn check around the nudge: silent during the nudged turn, one save in a later turn after an ignored nudge (with and without auto-typing), a save after an interrupted hand-over, and no change when `prompt_id` is missing or not a string.
- `tests/test_compact_manual.py` covers `/keel:compact`: the attached instructions with and without a focus, the cleaning of the focus, the option off, the typing and the resume prompt at that turn's end, two `Stop` hooks at once, the command after an ignored nudge, a nudge after an unfinished command, an interrupted and a repeated command, no typing outside tmux, and the silent mid-turn check. `tests/test_pin_interplay.py` runs the command and a waiting pin through both hooks, `tests/test_manifests.py` checks the hook entry and the skills' frontmatter, and `tests/e2e.sh` runs the command's hook from the installed plugin.
- `tests/test_pin_model.py` covers the default pins per model family: the family rule, session start, a switch (also with a compaction right after it, and one that overlaps a prompt), pins switched by hand, the two new pin lines, a pin named `model`, `#pins`, `/clear`, a model learned only at the end of a turn, the `pins` option off, a fallback model for one turn, a late `Stop`, broken model records, a session from keel 1.1.0, a file named after a whole model id, and the size limit. `tests/test_setup_pins.sh` covers the family files in `keel check` and `keel remove`, `tests/test_manifests.py` the two new hook entries, and `tests/e2e.sh` runs both from the installed plugin.
- `tests/test_compact_window.py` covers the nudge point per model family: the entry's point and `.nudge-at`, another family, an entry above the window, the entry over `nudge_tokens`, bad entries and their report, `0` alone, and a family listed twice. `tests/test_compact_midturn.py` covers the mid-turn save at that point, `tests/test_manifests.py` the new option, and `tests/e2e.sh` sets it, sees the installed hook use it and clears it with `0`.
- `docs/live-checklist.md` has a new item 10 for the manual hand-over, a new item 11 for the default pins per model family and a new item 12 for the nudge point per model family; removal and clean-up are now items 13 and 14.
- `tests/test_readme.sh` and `tests/e2e.sh` read each documented fact from the page it moved to; the install line that `tests/e2e.sh` runs still comes from the README, the removal lines now from `docs/remove.md`. New checks: the README has at most 30 lines, states the minimum Claude Code version, has the same install command as `docs/install.md` and links to `docs/what-it-changes.md` and `docs/remove.md`, and every relative link in the README and `docs/*.md` leads to an existing file and heading.

## 1.1.0 - 2026-12-17

### After updating from 1.0.0

1. Update the marketplace and the plugin (`claude plugin marketplace update keel`, then `claude plugin update keel@keel`), then run `/reload-plugins` in an open session. No new setup is needed: the new hook comes with the plugin.

### Added

- A save in the middle of a long turn. Claude Code's auto-compact cuts in about 33K tokens before the window, also in the middle of a turn, and long turns (a build that runs for hours, an orchestrator waiting on its subagents) often never end before it, so keel's turn-end nudge never came. A new `PostToolBatch` hook now checks after each round of tool calls: once the context, plus that round's tool output (one token per three characters), passes the nudge point, it asks Claude once, without ending the turn, to write the live-state file and carry on. The restore after the compaction then brings Claude back. The turn-end nudge still comes when the turn ends first. Subagents are never asked. Within 20,000 tokens of the point, the hook first waits, checking every 20 ms for at most a second, until the transcript holds the reply that called the round's tools: Claude Code writes it a moment after the tools run, and without the wait the count was a step behind (in a live run it read 59,070 tokens where the context had reached 64,802). After the ask, the hook only checks for one marker file, `<config>/live-state/<session id>.saved`.
- After an auto-compaction, keel asks Claude to start its next message with one line saying so, and whether it resumed from the live-state file, from one not updated since the compaction before, or from the summary alone. `PreCompact` records the trigger in `<session id>.trigger`, and keel keeps the time of the last compaction in `<session id>.compacted`.

### Changed

- A live-state file not updated since the compaction before is restored with a line saying the summary's newer facts win.
- The restore, with its pin note and the new line, now stays within 9,500 characters as a whole; before, the pin note could add about 150 characters past that.

### Tests and CI

- `tests/test_compact_midturn.py` covers the mid-turn save (once per compaction, never in a subagent, off with the `compaction` option, the round's output in the count, the wait for the calling reply, no git call after the ask, the turn-end nudge still coming) and the auto-compaction line (auto only, fresh, older and no file, within the size cap).
- `docs/live-checklist.md` has a new item 9 for the save through real auto-compactions; removal and clean-up are now items 10 and 11. The author ran it on this branch with Claude Code 2.1.351 and Haiku 5.5, keel loaded with `--plugin-dir`, on a 100K window. Step 2: one turn read 40 files through seven auto-compactions; each time Claude saved before the compaction, said in one line that it had resumed from the live-state file, and read the next file. Step 3: a background subagent's report took the context from 37.2K to 43.9K tokens, past a 40K point; Claude saved, and all three cycles resumed from the file, with no prompt from the user. An earlier version of step 3, with two long reports landing in one step (37.9K to 62.2K), left no step to save before the first auto-compaction; its line correctly said Claude resumed from the summary alone. A first run of step 2, before the wait for the calling reply, asked a step late, and the auto-compaction came before Claude could save; that run is why the wait is there.

## 1.0.0 - 2026-12-08

The first public release. keel's code is the same as in 0.7.1: no behaviour changes.

### After updating from 0.x

1. Update the marketplace and the plugin (`claude plugin marketplace update keel`, then `claude plugin update keel@keel`), then run `/reload-plugins` in an open session.
2. If you are updating from a version before 0.6.2, run `/keel:setup` once to refresh keel's copies of the launcher and the status line shim.

### Changed

- The README says `Version 1.0.0` instead of `Pre-release`, and its status line picture is the text render that the tests check.

## 0.7.1 - 2026-12-08

### After updating from 0.7.0

1. Update the plugin (`claude plugin update keel@keel`), then run `/reload-plugins` in an open session. The fix is in keel's hook, which runs from the plugin.

### Fixed

- The compaction nudge now comes in the turn that passes the nudge point, with that turn's token count, and that turn's `.nudge-at` holds the point for that turn's model and window. Before, in an interactive session, it came a whole turn late: Claude Code writes a turn's replies to the transcript about 100 ms after the Stop hook starts, so keel's hook read the previous turn's size (in one case 29,427 tokens where the turn had reached 66,714). Now the Stop hook first waits, checking every 20 ms for at most a second, until the transcript's last reply of the main session matches the reply Claude Code hands the hook (`last_assistant_message`), then reads the size as before. A headless `claude -p` run already had the reply written, so it does not wait. If the reply does not arrive within the second, or Claude Code sends no reply text, the hook goes on with what the transcript holds, as 0.7.0 did. Subagent stops and the stop after a nudge do not wait.
- The README and live checklist item 2 step 4 no longer say the nudge or the tick can come a turn late because of this. One delay stays: when a turn is a single reply, keel's status line records the window just after the hook has run, so after the session's first turn, and in the turn after a change of model or window, the tick (and the point) can still follow keel's own estimate for one turn.

### Tests and CI

- New hook tests (`tests/test_compact_reply.py`): a reply appended by a background writer 150 ms after the hook starts still nudges in that turn and records that turn's point; the reply's text blocks are joined and compared stripped; the wait ends on the reply, not on an earlier tool call of the turn or on a subagent's entry with the same text; a reply larger than the hook's 64 KB tail read is still matched; a reply that never arrives returns within 1.5 s with 0.7.0's result; a reply already written, a missing, empty or non-text `last_assistant_message`, a subagent stop and the stops after a nudge do not wait.
- A live check on Claude Code 2.1.339 with Haiku 5.5, keel loaded with `--plugin-dir` from the branch and a 100K window and keel's status line given through `--settings`: the turn that read a large file reached 62,101 tokens, and the nudge came at the end of that turn with `context is 62101 tokens` (the transcript held 29,451 tokens from the turn before). After the first turn, a single reply, `.nudge-at` held keel's estimate (262,500) and the tick sat in the bar's last cell; from the second turn it held `60000`.

## 0.7.0 - 2026-12-08

### After updating from 0.6.2

1. Update the plugin (`claude plugin update keel@keel`), then run `/reload-plugins` in an open session. The new parts run from the plugin, so no new `/keel:setup` run is needed.

### Added

- The context bar marks where keel's compaction nudge comes: a `│` in the cell (a tenth of the bar) that holds the nudge point, so the line keeps its width. A medium terminal, where the bars are gone, shows the exact point as `nudge 300k` after the token count; a narrow one leaves it out. The tick shows only while the `compaction` option is on, from the end of the session's first turn or two, and once the fill reaches its cell it covers it.
- The Stop hook records the point it nudges at in `<config>/live-state/<session id>.nudge-at` at the end of every turn of the main session, so the tick and the nudge always agree. It writes the file only when the point changes, and a failed write never stops a nudge. While `compaction` is off, the hook deletes the file.

### Changed

- The nudge uses the real auto-compact window when keel's status line is on. Claude Code tells hooks no window size; since 2.1.336 it sends the status line the context percent as a share of the auto-compact window. keel's status line works the window out from the tokens and that percent, records it in `<config>/live-state/<session id>.window` with the model's id, and the hook uses it for that model before its own estimate. So the nudge now also comes at the right point with a window keel's hook cannot see, such as one from `--settings`, from server-managed settings or raised for one conversation. `nudge_tokens` still wins, and `CLAUDE_AUTOCOMPACT_PCT_OVERRIDE` still applies on top. Without keel's status line, or before Claude Code 2.1.336, the hook estimates the window as before.
- The context segment shows one scale. On Claude Code 2.1.336 and later, the tokens count against the auto-compact window, like the bar, the percent and the colours: `100k/400k` where 0.6.2 showed `100k/1M`. Claude Code sends the percent as a whole number, so the status line derives the window only from 10% on, as the roundest size that fits the tokens and the percent, and keeps a recorded size while it still fits; until a size is known the tokens show alone. With auto-compact off, the window is the model's whole context. Before 2.1.336 the line is unchanged.
- The Stop hook always works out the full nudge point. Before, it skipped that work below 60K tokens, where no window can nudge.
- keel's script moved from `plugins/keel/bin/keel` to `plugins/keel/scripts/keel`, and the plugin has an icon (`.claude-plugin/icon.png`). Claude Code puts a plugin's `bin/` on the PATH of Claude's Bash tool, which keel never used, and claude.ai's plugin directory refuses plugins with files there. `/keel:setup` and `/keel:remove` run the script by its path, and the README's command for an issue report finds it in either place, so nothing changes for you.

### Tests and CI

- CI passes `claude plugin validate --strict` again. Claude Code 2.1.339 added two warnings, for files in a plugin's `bin/` folder and for a missing icon, which failed every run from 2026-12-07, `main` included.
- New hook tests: a recorded window beats every estimate (settings, environment, an older Claude Code), `nudge_tokens` beats it, the percentage override applies on top; a recording for another model, another session, a malformed one or a folder in its place falls back to the estimate; every Stop records the point it nudges at, also below 60K tokens, rewrites it only when it changes, never from a subagent, and removes it while compaction is off; an unwritable `.nudge-at` leaves the nudge decision unchanged.
- New status line tests: the window is recorded once and kept while it fits, replaced when it does not or when the model changed; not derived below 10%, before 2.1.336 or without a version, not recorded in a remote session, for an unsafe session id or into a folder that cannot be written; it follows `CLAUDE_CONFIG_DIR`. The tick sits in the cell that holds the point, keeps the bar's width, is covered by the fill, uses the whole context before 2.1.336, and is left out while compaction is off, without a size or for a malformed point.
- The README picture is now rendered from the new `auto-400k.json` fixture with a nudge point, in three widths, and the test checks that the tick is inside the context bar. `tests/e2e.sh` keeps the 2.1.334-shaped `worktree.json`.
- Before the build, a check on Claude Code 2.1.339 (a temporary status line through `--settings`, nothing saved) confirmed the shape keel relies on: the percent is a whole number of the auto-compact window (29,425 tokens of a 150K window arrive as `20`), `CLAUDE_AUTOCOMPACT_PCT_OVERRIDE` does not change it, with auto-compact off it is a share of the whole context, and a `[1m]` model id reaches the status line without its suffix, as the transcript names it.

### Live checklist

- The maintainer ran the whole live checklist on keel 0.6.2 (items 1 to 10, including the two item 7 steps that 0.6.2 added: closing the terminal tab and detaching), and every item passed, on 2026-12-04.
- `docs/live-checklist.md` item 2 has a new step 4 for the window and the tick (a 100K window given only through `--settings`, so the old estimate cannot pass it). The maintainer ran it on this branch, and it passed. Before the PR, it was also run once by the author with Claude Code 2.1.339 and Haiku 5.5, keel loaded with `--plugin-dir` from the branch, while the user settings gave that model a 350K window (so the estimate would nudge at 262.5K). The status line recorded `100000`; the hook recorded `60000` and nudged at 61,731 tokens; after the `/compact` the bar read `ctx ███▎░░│░░░ 33% 33k/100k`, and at 60 columns `ctx 33% 33k/100k nudge 60k`. The nudge came one turn after the line passed `60k`, because the Stop hook read the transcript before that turn's last reply was in it; this release does not change that older behaviour, and the checklist step allows for it. A probe on Claude Code 2.1.339 found the cause: an interactive session writes the turn's replies to the transcript about 100 ms after the Stop hook starts (a headless `claude -p` run writes them before).

## 0.6.2 - 2026-12-03

### After updating from 0.6.1

1. Update the plugin (`claude plugin update keel@keel`), then run `/reload-plugins` in an open session. The pin hook runs from the plugin, so that is all the subagent-report fix below needs.
2. Run `/keel:setup` once. The `~/.local/bin/claude-tmux` link and the alias run keel's copy of the launcher in `<config>/keel/`, which only setup refreshes; until you run it, they start the 0.6.1 launcher, which leaves claude running when you close the terminal.

### Changed

- Closing the terminal ends claude, as it does without tmux. `claude-tmux` sets `destroy-unattached on` and `exit-empty on` on its own tmux server, in the same command that creates the session, so once no terminal is attached the session, claude and that server end. Before, a closed terminal left claude running in a tmux server that plain `tmux ls` does not show, and such servers piled up. keel's settings win over those lines in your `~/.tmux.conf`; keel never touches your default tmux server or your files.
- The cost: a deliberate detach ends claude too, and there is nothing to reattach to. After a detach, tmux shows only `[detached …]`, which reads as if claude still ran, so `claude-tmux` adds one line that claude has ended and that `claude --continue` picks the conversation up again. If a tmux hook of yours keeps the session alive after a detach, it prints the command to reattach, as before. There is no switch to turn this off: for a session that must outlive the terminal, start tmux yourself and run claude in it; `claude-tmux` then runs plain claude with `KEEL_AUTOTYPE=1`.
- In tmux, claude now runs under a small `sh` that hands its exit status to `claude-tmux` through a temporary file (`keel-status.*` in `$TMPDIR`, or `/tmp` if that fails, removed when `claude-tmux` ends), so the tmux window is named `claude` by keel and tmux's `pane_current_command` reads `sh`. keel's auto-typing works as before.
- When tmux ends with an error, `claude-tmux` puts back the terminal settings it started with. Now that keel's server exits once its session is gone, a detach that another tmux client sends (`tmux -L keel-… detach-client`) can, rarely, let the server exit before the client has restored the terminal (tmux then shows `[server exited unexpectedly]`); without this, the terminal was left in raw mode. The detach key showed no such case in testing.
- If a tmux server still answers on the socket name a run would use (one left from an earlier run with the same process id), `claude-tmux` picks another name instead of starting claude in that server.
- The README's "tmux settings" no longer list `destroy-unattached`; keel's sessions do not need it.

### Fixed

- `claude-tmux` exits with claude's exit status when claude ran in tmux. Before, it returned tmux's status, which is 0 also when claude failed.
- Pin lines in a background subagent's report no longer act. Claude Code hands the report to the prompt hook like a typed prompt, as an `<agent-message …>` line, the report and a `</agent-message>` line; keel now skips that block the way it skips a marked paste, so the pin lines in a report (`#pin save`, `#pin default` and the rest) run nothing and get no reply. The block ends at its first `</agent-message>` line (Claude Code escapes one inside the report), an opener without that line is text, a report outside a fenced code block ends the text below a typed `#pin`, and typed pin lines before and after a report act as before. `/loop` and scheduled prompts are not marked and still act; messages from other sessions are not skipped (see the README's security note).

### Tests and CI

- New launcher tests, in a throwaway `HOME` and keel's own tmux socket: closing the terminal (a hang-up of the pty), killing the tmux client, a `detach-client` from another client and the detach key (`Ctrl-b d`) each end the stand-in claude and its tmux server, also with `destroy-unattached off` and `exit-empty off` in `~/.tmux.conf`, and show no reattach command; the detach key shows `[detached …]` and the `claude --continue` line; a normal exit returns claude's status (0 and 7), adds no line and leaves no server; closing one terminal leaves a second `claude-tmux` session running; a session that a tmux hook keeps alive gets the reattach command, and its server ends when claude exits, also after a reattach; a server left on the same socket name keeps its session; a `TMPDIR` that cannot hold the status file still gives claude's status; when keel's server is killed under its client, the terminal settings come back (compared without macOS's `PENDIN` bit, a state the tty driver sets on its own when a terminal returns to canonical mode); no status file is left behind. They wait with bounded polls, not fixed sleeps. `tests/pty_run.py` can hang up its terminal (`--hangup-when <file>`), type keys (`--type-when <file>`) and writes its output as it reads.
- New pin parser and hook tests: a subagent report holding every kind of pin line changes nothing and gets no answer, while the same lines typed act; typed pin lines before and after a report; an opener without its end line, with no attributes and with more; an escaped end tag inside a report; two reports in one prompt; a report inside a fence and a fence inside a report.
- `docs/live-checklist.md` item 8 records the hook input seen in Claude Code 2.1.335 as the expected result.

### Live checklist

- The maintainer ran the whole live checklist (`docs/live-checklist.md`, items 1 to 10) on 2026-12-03 with Claude Code 2.1.335 on WSL2 Linux, and every item passed. The run was made on keel 0.6.0 and 0.6.1, not on 0.6.2. What it found is fixed in 0.6.1 (`nudge_tokens` goes back to its default rule; setup keeps the `padding` and `refreshInterval` of the status line it replaces, confirmed live after the fix) and in 0.6.2 (closing the terminal ends claude; pin lines in subagent reports no longer act).
- Item 9 (removal) put back the earlier `statusLine` with its `padding` and `refreshInterval`, removed the launcher link and the alias line, and kept the pin library.
- The two steps that 0.6.2 adds to item 7 (closing the terminal tab; detaching) are new and have not been run live yet.

## 0.6.1 - 2026-12-03

### After updating from 0.6.0

1. Update the plugin (`claude plugin update keel@keel`), then run `/reload-plugins` in an open session.
2. Run `/keel:setup` once. It refreshes `<config>/keel/statusline`, which now reads your `padding` (below), and leaves your `statusLine` as it is.
3. A repeat setup never changes a `statusLine` that already runs keel's status line, so an existing install does not get `refreshInterval` on its own. Add `"refreshInterval": 60` to the `statusLine` in your `settings.json` by hand, or run `/keel:remove` and then `/keel:setup` (setup asks again about the status line you had before keel and keeps its `padding` and `refreshInterval`).
4. If you set **Compaction nudge (tokens)** and want the default rule back, set it to `0`.

### Fixed

- Setup keeps the `padding` and `refreshInterval` of the status line it replaces. Before, keel's `statusLine` held only `type` and `command`, so a `refreshInterval` you had set was lost and the reset countdowns stopped updating while the session was idle. keel keeps only those two keys, and only valid values: `padding` a whole number, 0 or more; `refreshInterval` a number, 1 or more. It leaves out other keys and invalid values. `keel check` (and so `/keel:setup` before it asks you) and setup's report say which values keel keeps, leaves out and adds. Removal puts back your whole earlier `statusLine`, as before, also after you changed or deleted those keys on keel's line.
- keel's status line makes its lines narrower by twice the `padding` of the `statusLine` in your user `settings.json`, as Claude Code's docs advise, so a padding above 0 no longer cuts line 2 off with `…`. The status line reads it in the `jq` run it already makes.
- The **Compaction nudge (tokens)** option can go back to its default rule: set it to `0`. The `/config` row of a number option takes only a number, and `claude plugin configure --values-stdin` leaves a value as it is for an empty string. keel has always read `0` as unset; the option's description, the README and the live checklist now say so.

### Changed

- keel's `statusLine` gets `"refreshInterval": 60` on a fresh setup and when the status line it replaces has no valid `refreshInterval`, so the 5-hour countdown stays current while the session is idle (Claude Code redraws on its own only on events, such as a new message or a window reaching its reset time). A redraw takes a few milliseconds. You may change or delete the key on keel's line; removal still works.

### Tests and CI

- New setup tests cover the carry-over: both keys, one key, each kind of invalid value, other keys and a `statusLine` that is not an object; removal after a carry-over, also after the carried keys were changed or deleted; a repeat setup that leaves keel's line and state as they are, also for a 0.6.0 install.
- A test proves `nudge_tokens` `0`, `0.0` and empty give the same threshold as an unset option across the window cases; the end-to-end test saves `0` with `claude plugin configure` and checks that the Stop hook then uses the default rule.
- The end-to-end test replaces a status line with `padding` and `refreshInterval`, checks keel's line after setup with and without a status line before, and checks that `claude doctor` reports no invalid settings, also on the minimum Claude Code version.

## 0.6.0 - 2026-12-03

### Changed

- The status line has a new look, on two lines. Line 1: the model as its family and version from the model id (`Opus 5.5`), the effort, the folder as `~/…/last/two` (only its name when the line is too wide), and the branch with the worktree's name. Line 2: a context bar in eighth blocks with the percent and the tokens in use (`380k/1M`), then what is left of the 5-hour and the weekly limit (`65% left`), each with a bar; the 5-hour reset as a countdown (`↻ 2h14m`), the weekly one as your local weekday and time (`↻ Thu 09:00`). Narrow terminals drop the bars, then the token counts and the word `left`. Colour is only for warnings: the context turns yellow at 70% and red at 85%, a limit yellow under 25% left and red under 10% left. There is no option for the old look.
- Updating the plugin (`claude plugin update keel@keel`) is enough to get the new look with the status line's next update; you do not need to run `/keel:setup` again, because the status line runs the renderer from the installed plugin.
- The status line's renderer runs one `jq` and no other program, and counts widths in characters in any locale. It needs jq 1.6 or later (for the weekly reset time); with jq 1.5 it shows its hint line instead.
- keel needs jq 1.6 or later. `keel check` and `/keel:setup` try what keel's status line needs from jq, report a jq that cannot do it as too old with the fix (install jq 1.6 or later), and setup then changes nothing.
- The status line writes nothing to stderr when it cannot write its output, as when its reader has gone.

### Fixed

- A limit whose reset time has passed shows `–` until Claude Code sends the new window. Before, it went on showing the old percent, such as a red `5h 100%` after that window had already reset.
- `claude-tmux` runs plain `claude`, without tmux, when one of Claude Code's subcommands comes after options, as in `claude --model opus mcp list`. Before, such a run went into tmux, and its output was gone when the session ended. Your link and alias run keel's copy of the launcher in `<config>/keel/`, which only setup refreshes: run `/keel:setup` once after the update to get this fix. An option value or a one-word prompt that equals a subcommand name now runs plain too, as in `claude -w auth`; write `--worktree=auth` to start a session in tmux.

### Added

- README: what to put in `~/.tmux.conf` and why (Shift+Enter, closing the terminal, Esc, scrolling, colour), keel writing none of it; how to call claude-tmux from your own launcher script; and what happens to claude when you close the terminal of a claude-tmux session.

### Tests and CI

- The status line tests use fixed fixtures and a fixed clock, with an expected output for each, and check every warning threshold, a limit whose reset time has passed, is now, is missing or is null, the time zone and the locale.
- A launcher test proves that a second claude-tmux session gets the environment of the shell it starts from while the first one still runs.
- The public-safety test scans every tracked file and checks that no fixture names the marketplace owner or the repository.
- The repository holds only what is published: the maintainer's plan and the maintainer's own Claude Code settings are gone from it, and `CLAUDE.md` holds contributor notes.

## 0.5.0 - 2026-12-03

### Added

- The README is the landing page: the install command, a text render of the status line, a table of what each part writes, which settings and hooks it uses and what it types, how to switch each part off and when that applies, disable versus remove, the full removal sequence, the pin lines and how to share a pin, the compaction estimate, the auto-typing guards and the gap that remains, a security note on pins, and the dependencies per system.
- An **Install problem** issue template that asks for the system, shell, Claude Code version and `keel check` output, and asks you not to paste tokens or your settings file.
- `docs/live-checklist.md`: the checks the maintainer runs in a logged-in Claude Code before a release.

### Fixed

- keel's hooks exit 0 with no output when `python3` is missing or cannot start, so a machine without it gets no hook errors on every prompt, stop, compaction and session start before `/keel:setup` has reported what is missing.

- `keel check` and `/keel:setup` report `ps` as an optional dependency with its install command (`procps` on Debian and Ubuntu, `procps-ng` on Fedora and Arch; macOS has it): without it keel cannot type `/compact` for you or see the `--autocompact` flag of `claude`. A missing tmux is now reported with what it is for and its install command. The README's dependency table lists both.
- The **Compaction nudge (tokens)** option's description now says that, left empty, keel nudges at whichever comes first: 75% of the auto-compact window or 40K tokens before it.

### Changed

- On Arch Linux, a missing python3 is reported with `sudo pacman -S python`, the package's real name.

### Tests and CI

- `tests/e2e.sh` (was `tests/install-smoke.sh`) takes the install command and the removal steps from the README itself and runs them against a repo-backed copy of the marketplace: setup, each part switched off and on, an update, and both removal paths (`/keel:remove` first, uninstall first), each with a fresh and with an already registered marketplace. After each, the settings and rc files match the start.
- CI runs on pull requests (also from forks) and on pushes to `main`, once per change; weekly against the latest Claude Code; and in a job pinned to the minimum Claude Code version setup checks.
- New tests keep the README true to the code (the status line picture, the minimum version, the options and their defaults, links) and keep personal paths and machine names out of public files.

## 0.4.0 - 2026-12-02

### Added

- Pin library (the `pins` option): plain Markdown files in `<config>/keel/pins/` that you switch on per session with message lines: `#pin <name>`, `#unpin <name>`, `#pins`, `#pin save <name>` (saves the lines below as a new pin), `#pin default <name>` and `#unpin default <name>`. The ad-hoc `#pin` (pins the lines below for this session) and `#unpin` (clears the session's pins) work as before. Every line gets a one-line confirmation that ends with the pins that are on, and an unknown name lists the nearest names.
- Default pins are your custom instructions: `<config>/keel/defaults` lists the pins that are on in every new session and after `/clear`. All pins that are on come back after a compaction and on resume; a pin you switch off stays off, and the compaction summary is told to leave it out.
- A message with only pin lines gets keel's answer at once and starts no Claude turn; the pins reach Claude with the next message.
- `/keel:setup` creates the library with a starter pin `instructions` and the example pins `review`, `test-first` and `plain-words`, and a `defaults` list naming `instructions`. `keel check` reports them.

### Safety

- Setup adds a pin or the defaults list only where no file of that name is there, through a link that cannot replace one, so a repeat setup never overwrites your edits. `/keel:remove` and `remove.sh` never delete the library or the defaults list and say where they are.
- A pin name is never a path: names are `a-z`, `0-9` and `-` up to 40 characters, also in a hand-edited `defaults`, and keel reads only regular files in the pin folder (no symlinks, pipes or folders). `#pin save` writes a temporary file and publishes it with a link that fails when the name exists, so an interrupted save leaves no file under the pin's name; edits to `defaults` take a lock.
- Pin lines count only on a line of their own, never inside a code block, a paste that Claude Code marks as pasted text, or a pin file, so a shared pin cannot switch other pins on.
- The compaction helper's summary and live-state instructions now leave pinned text out while the `pins` option is on, so a pin you switched off cannot come back through them.

## 0.3.0 - 2026-12-02

### Added

- Compaction helper (the `compaction` option): when the context reaches 75% of the auto-compact window (or the `nudge_tokens` option), keel asks Claude once to save its state to a live-state file and end its turn with a `/compact <focus>` line. The compaction summary is told to keep what is newer than that file, and the file is attached again after the compaction. It works in any folder, also outside a git repository (`<config>/live-state/<session id>.md`).
- keel works out the auto-compact window from what a hook can see, in Claude Code's documented order: `CLAUDE_CODE_AUTO_COMPACT_WINDOW`, the `--autocompact` launch flag, `modelSettings.<model>.autoCompactWindow` and `autoCompactWindow` in the settings files, then the model's default. Where it can't know the window, the 75% is an estimate; `nudge_tokens` always wins.
- `claude-tmux`: starts an interactive Claude Code session in tmux, in its own tmux server so your whole environment carries over, and sets `KEEL_AUTOTYPE=1`. Subcommands (also `daemon` after the skip-permissions flags), `-p`, `--version`, `--help` and other runs that are not interactive go to plain `claude`.
- Auto-typing, opt-in: only in a session started with `KEEL_AUTOTYPE=1` inside tmux, keel types the `/compact` line into Claude Code's input box itself, then presses Enter only if the box rows still spell exactly that line, and only while tmux sees the same program in the pane's foreground at that moment. It types only for the one interactive Claude Code process in the pane's terminal foreground, never for a `claude -p` (or any session whose arguments hold a `-p`-like word), a `claude` in a background job, or a pane in copy mode or with synchronized input, checks that again before every key, and makes one attempt per nudge. Any other session gets the nudge only.
- `/keel:setup` copies `claude-tmux` into `<config>/keel/` and offers three choices: link `~/.local/bin/claude-tmux` to that copy, add one marked `alias claude=…` line to `~/.bashrc` and/or `~/.zshrc`, and set `autoCompactWindow`. `/keel:remove` and `remove.sh` undo each.

### Safety

- keel adds exactly one marked line to an rc file and changes nothing else in it. It appends in place, writes through a symlinked rc file, keeps the file's mode and a missing final newline, creates an rc file only for a shell you chose, and re-checks the file right before each write. It adds nothing to a file with other hard links or next to a keel line you edited, and a write that stops halfway is taken back. Remove deletes only that exact line (and the newline keel put before it, only while keel's line still follows it at the end), also from each file a symlinked rc file pointed at during a setup, and keeps keel's files, and its record of the file, while an rc file still runs them.
- The `~/.local/bin/claude-tmux` link is never made over a file, link or folder that is not keel's, and remove deletes it only while it still leads to keel's copy by path (a separate hard link of the copy is yours). keel records where the link and the folders it made really are, so remove deletes only those, also after `~/.local` or `~/.local/bin` was pointed elsewhere.
- `autoCompactWindow` follows the same rules as `statusLine`: keel records the value before it, a repeat setup keeps the first one, and remove puts it back only while the key still holds keel's value.

## 0.2.0 - 2026-12-02

### Added

- Status line: model and effort, folder, branch with worktree, a context bar with tokens, and 5-hour and weekly usage-limit meters with their reset times, in three width tiers. Without `rate_limits` (API-key users) the meters show `–`.
- `/keel:setup`: checks the dependencies and the Claude Code version, shows an existing `statusLine` and replaces it only after you confirm, backs up `settings.json`, then points `statusLine` at `<config>/keel/statusline`. It changes nothing else in your settings.
- `/keel:remove` and `<config>/keel/remove.sh` (for after `claude plugin uninstall`): put back the `statusLine` you had, only where it still holds keel's value, and delete keel's files.
- The status line shows one dim hint line instead of failing when keel is disabled, its `statusline` option is off, the plugin is not installed or `jq` is missing.

### Safety

- keel writes `settings.json` through a temporary file and only while the file is unchanged since keel read it; it keeps a symlinked `settings.json` a symlink and keeps the file's mode. An interrupted setup or remove is finished or undone by the next run. A `settings.json` that is not strict JSON (including `NaN` or numbers with leading zeros) is refused untouched.
- Only one keel setup or remove runs at a time per config folder. The user's yes to replace a `statusLine` applies only to the value they were shown; if it changes in between, setup asks again.
- Setup stops instead of guessing when `statusLine` already runs keel but keel's record of the earlier value is gone, or when it runs keel from another config folder. Remove keeps keel's files while `statusLine` still runs them.

## 0.1.0 - 2026-12-02

### Added

- Marketplace `keel` with one plugin, `keel`.
- Plugin options `statusline`, `compaction` and `pins` (on by default) and `nudge_tokens` (optional), shown as rows in `/config`. The parts they switch are not built yet.
- `PRODUCT.md` with the ranked user-types.
- Test runner `tests/run`, manifest tests and an install smoke test in a throwaway `HOME`.
- CI on Ubuntu and macOS: `claude plugin validate`, shellcheck, the tests and the install smoke.
