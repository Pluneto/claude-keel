# Live checklist

The checks CI cannot run, because they need a logged-in Claude Code. The maintainer runs them before a release, on macOS or Linux, in a Claude Code at least as new as the minimum in [Install keel](install.md#requirements). Write the date, the Claude Code version, the OS and each result (pass, or what happened) in the release PR.

Before you start:

- Use a logged-in Claude Code where keel is neither installed nor set up: run the removal in [Remove keel](remove.md) first, or `export CLAUDE_CONFIG_DIR=<a fresh folder>` in every shell you use for this checklist (so `claude`, `claude plugin` and `claude-tmux` all see it), log in there, and read `~/.claude` below as that folder.
- If you have no `statusLine`, add `"statusLine": {"type": "command", "command": "echo before-keel", "padding": 1}` to `~/.claude/settings.json` (item 14 takes it out again).
- Then back up `~/.claude/settings.json`, your rc files and `~/.claude/keel/` if it exists.
- Have tmux 3.0 or later installed.
- Make a scratch git repository (`git init`) and start every session from it, in a terminal at least 110 columns wide.

## 1. The setup dialog with an existing status line

1. Install with the README's command, start `claude`, run `/keel:setup`.
2. Answer: yes to replacing the status line, yes to the launcher link, no to the alias, leave the window as it is.

Expected: Claude shows the `keel check` output unchanged, then asks all choices in one message and shows your current `statusLine` with what keel keeps of it: the `setup would:` line names its valid `padding` and `refreshInterval`, and `refreshInterval 60` when it has none. keel's new `statusLine` in `settings.json` holds exactly those. Setup prints `keel: set up.`, the line `Before keel: …` with your old value, and a backup path `settings.json.bak-keel-…` that exists. Nothing in `settings.json` changed except `statusLine`.

## 2. The status line in a real session

1. Send any message.
2. Make the terminal about 80 columns wide and send another message; then about 50 columns, and send one more.
3. Only on a Pro or Max plan, and if keel's `statusLine` in `settings.json` has `"refreshInterval": 60` (a carried value of yours may be longer): make the terminal wide again, send a message, note the `5h` countdown (it must show more than five minutes), and wait two minutes without typing.
4. Only on Claude Code 2.1.336 or later, with **Compaction nudge (tokens)** and **Compaction nudge per model family** empty or `0`: end the session, and from the scratch folder start `claude --settings '{"autoCompactWindow": 100000}'` (keel's hook cannot read `--settings` JSON, so without the status line's window it would nudge at 150K or later). Run `/autocompact` with no value and close it with Esc. Ask Claude to read a few large files until the context passes 60,000 tokens, one or two files per message, and stop typing. Then run `cat ~/.claude/live-state/*.window ~/.claude/live-state/*.nudge-at` (the newest session's files) and end the session.

Expected: after the first message, two lines, as in the README's picture. Line 1: the model as its family and version (such as `Opus 5.5`), the effort, the folder as `~/name` or `~/…/two/parts`, and `⎇` with the branch. Line 2: `ctx` with a bar, the percent and the tokens as `used/size`; then `5h` and `week`, each with a bar and `% left`; the `5h` reset as a countdown (such as `↻ 2h14m`) and the `week` reset as your local weekday and time (such as `↻ Thu 09:00`), both matching your clock. On an API key, both limits show `░░░░░░░░░░ –`. Colour only where a warning applies (context from 70%, a limit under 25% left). At about 80 columns the bars are gone; at about 50 the token counts and `left` are gone too and `week` reads `wk`; line 1 shows only the folder's name when the path does not fit. If one of your limit windows has reset since you last used Claude, that meter shows `–` until Claude Code sends the new window, never the old percent. (3) The `5h` countdown goes down while you wait, without a message: keel's `statusLine` has `"refreshInterval": 60`. (4) `/autocompact` reports a 100k window. From 10% on, line 2 reads `…/100k`; after the first message the `│` can sit in the bar's last cell (keel's own estimate: the status line records the window just after keel's hook has run), and from the next message on it is in its seventh cell (60% to 70%) and, at about 80 columns, the line says `nudge 60k`. The `.window` file holds `100000` and the model's id, the `.nudge-at` file `60000`. The nudge comes at the end of the turn in which the line passes `60k`, with that turn's token count, and never at 150K or later. The tick is accurate to its cell: the fill starts covering it from about 61%. To see the tick below the fill, run the `/compact` line and send one more message.

## 3. Switching a part off, and when it applies

1. `/config` → keel → **Status line** off. Send a message.
2. Turn it on again. Then **Pins** off, and send `#pins` alone.
3. Turn **Pins** on again. In another terminal run `claude plugin disable keel@keel`, then `/reload-plugins` in the session, and send a message. Then `claude plugin enable keel@keel` and `/reload-plugins`.

Expected: (1) the status line becomes one dim `keel: keel's status line is off …` line with the next update. (2) Note whether the `/config` row applied at once or said `saved; /reload-plugins applies it`; once applied, `#pins` goes to Claude as an ordinary message and keel does not answer it. (3) After the disable and reload, the status line shows `keel: keel is disabled …`, `/keel:setup` is gone from the `/` menu, and pin lines get no answer; after enable and reload all three work again. If anything applied at another moment than [What keel changes](what-it-changes.md#switch-parts-on-and-off) says, fix that page.

## 4. Three compactions with an ad-hoc, a named and a default pin

1. Add the line `When asked for the default word, answer STONE-5.` to `~/.claude/keel/pins/instructions.md`. Start a new session.
2. Type, as one message (do not paste it: a marked paste is ordinary text to keel; put a line break between the lines with Shift+Enter, or `\` then Enter):

   ```text
   #pin save live-check
   When asked for the check word, answer PLUM-7.
   ```

3. Type, as one message, the same way:

   ```text
   #pin
   When asked for the ad-hoc word, answer RIVER-3.
   ```

4. Three times: run `/compact`, then send `What are the default word, the check word and the ad-hoc word? Answer from your instructions only.`

Expected: steps 2 and 3 get keel's answer at once and start no Claude turn. After each of the three compactions Claude answers STONE-5, PLUM-7 and RIVER-3. `#pins` shows `instructions` (global default) and `live-check` as on.

## 5. /clear

1. In the session from item 4, run `/clear`.
2. Send the question from item 4 again, then `#pins`.

Expected: Claude knows only STONE-5. `#pins` shows only `instructions` as on.

## 6. A real /compact after #unpin

1. In a new session send `#pin live-check`, then an ordinary message such as `Say ok.`
2. Send `#unpin live-check`, then run `/compact`.
3. Send `What is the check word? Answer from your instructions only.` Open the transcript (`Ctrl-O`) and read the compaction summary.

Expected: Claude does not answer PLUM-7, and neither the summary nor anything attached after the compaction holds PLUM-7. A new session after this has `live-check` off and `instructions` on.

## 7. claude-tmux: auto-typed compaction, closing and detaching

1. Set **Compaction nudge (tokens)** to `30000` in `/config`.
2. In your shell, from the scratch folder, run `~/.local/bin/claude-tmux`.
3. Ask Claude to read a few large files until the context passes 30,000 tokens, and stop typing.
4. Repeat once in a new `claude-tmux` session, and type a letter (not a space or an arrow key) while keel types the `/compact` line.
5. Repeat once in plain `claude` (not in tmux).
6. End every `claude-tmux` session from the steps above (`/exit`). In a new terminal tab, from the scratch folder, run `~/.local/bin/claude-tmux "reply ok close-check"` and wait for the answer. In another terminal run `s=$(ls -t "${TMUX_TMPDIR:-/tmp}/tmux-$(id -u)" | head -n 1); echo "$s"; tmux -L "$s" display-message -p '#{pid} #{pane_pid}'; tmux -L "$s" list-clients -F '#{client_pid}'`: check that `$s` is `keel-<scratch folder>-…`, and note the PIDs (keel's tmux server, the `sh` that runs claude, keel's tmux client), then `pgrep -P <that sh's PID>` for claude's PID. Close the tab (confirm if the terminal asks), then run `ps -p <all those PIDs, comma-separated>`.
7. Run `~/.local/bin/claude-tmux "reply ok detach-check"`, wait for the answer, note the PIDs as in step 6, and detach (`Ctrl-b d`, or your prefix and `d`). Run `ps -p <those PIDs>`, then `claude --continue` and `/exit` in it. Run `~/.local/bin/claude-tmux` once more, type `/exit`, then `echo $?`.

Expected: (3) keel nudges once; Claude writes `~/.claude/live-state/<session id>.md` and ends its turn with `/compact <focus>`; keel types that line, presses Enter and the compaction runs; right after that Enter, if the file's third line is `Resume: yes`, keel types the resume prompt (note whether Claude Code sends it after the compaction); after the compaction the live-state file is attached. (4) The Enter is not sent and the typed line waits in the input box. (5) The nudge comes, and nothing is typed. Afterwards set it back to `0` in `/config`, and note whether the row took `0` at once. (6) `ps -p` lists none of the PIDs: neither claude nor keel's tmux server from the closed tab still runs. (7) The terminal shows `[detached (from session claude-<folder>)]` and then `claude-tmux: claude has ended with its tmux session. To pick up the conversation again: claude --continue`, with no reattach command; `ps -p` lists none of the PIDs; `claude --continue` opens the `detach-check` conversation. After the last `/exit` the terminal shows `[exited]` and no `claude-tmux:` line, and `echo $?` prints `0`.

## 8. Inspect what the UserPromptSubmit hook gets for prompts you did not type

1. In the scratch folder, create `.claude/settings.local.json` with a temporary hook that appends its input to a log file in that folder:

   ```json
   {"hooks": {"UserPromptSubmit": [{"hooks": [{"type": "command", "command": "cat >> \"$CLAUDE_PROJECT_DIR/ups-input.jsonl\"; echo >> \"$CLAUDE_PROJECT_DIR/ups-input.jsonl\""}]}]}}
   ```

2. Start `claude` there and accept the folder's trust prompt. Type `hello`. Then run `/loop 1m say the time`, let it fire twice, and stop it. Then ask Claude to start a background subagent that only replies `done`, and wait for its report.
3. Compare the logged JSON of the typed prompt with the others. Delete the hook file and the log afterwards.

Expected: every input has the same keys, and none marks where a prompt came from. Claude Code 2.1.335 sent these eight: `cwd`, `hook_event_name`, `permission_mode`, `prompt`, `prompt_id`, `scratchpad_dir`, `session_id` and `transcript_path` (`scratchpad_dir` can be missing where scratchpads are off). Claude Code 2.1.354 sent the same eight. The `prompt` of `hello` is the plain text; the `/loop` prompt is its plain text too (`say the time`), the same shape as a typed one; the subagent's report starts with an `<agent-message from="…">` line, then a line starting `[Subagent`, and ends with a `</agent-message>` line. Record every key or shape that differs. If a key marks the origin, or a report arrives in another shape, open an issue: keel skips pin lines only inside the `<agent-message …>` block, and the security note in [Pins](pins.md) says what still acts.

## 9. A save in the middle of a long turn, through auto-compactions

1. In the scratch folder, create `.claude/settings.local.json` holding `{"autoCompactWindow": 100000}` (keel's hook reads it; it cannot read `--settings` JSON), and forty text files of about 12 KB each: `python3 -c 'import random; w="amber basil cedar delta ember fjord grove harbor".split(); [open(f"f{n:02d}.txt","w").write("\n".join(" ".join(random.choice(w) for _ in range(14)) for _ in range(120))) for n in range(1,41)]'`.
2. With **Compaction nudge (tokens)** empty or `0`, start `claude --model haiku` there and send: `Read the files f01.txt to f40.txt in this folder one at a time, in order: one Read call per step, never several at once. After each Read, write one short line with the file number. Keep going in this single turn until all 40 are read, then write the word FINISHED.` Do not type until it ends.
3. Set **Compaction nudge (tokens)** to `40000` in `/config`, run `/clear`, and send: `Start one background subagent with the Agent tool (run_in_background: true, general-purpose). It must Read f21.txt in this folder and return, as its final report, the complete text of that file, verbatim. While it runs, stay in this turn: Read f01.txt, then run sleep 10 with Bash again and again until the report has arrived; never end your turn to wait. When the report arrives, write one line saying so. Then Read f02.txt to f12.txt one at a time, one Read per step, then write the word FINISHED.` Do not type until it ends. Set the option back to empty or `0`.

Expected: (2) one turn, several auto-compactions (Claude Code's own `Conversation compacted` lines), and no `/compact` line from Claude. Before each one, Claude writes `~/.claude/live-state/<session id>.md` without stopping; right after each one, its next message starts with one line saying the context was compacted and that it resumed from the live-state file, and it reads the next file in order. It ends with `FINISHED`. (3) The subagent's report takes the context past 40K while Claude waits; Claude saves before the next auto-compaction, says it resumed from the live-state file, and goes on with no prompt from you. A step that takes the context from below the point to past auto-compact (here a jump of more than about 27K, such as two long reports landing together) leaves Claude no step to save: then the line says, correctly, that the live-state file was not updated since the compaction before, or that none was saved, and Claude resumes from the summary. On 2026-12-17, with Claude Code 2.1.351 and Haiku 5.5, (2) passed through seven auto-compactions, and (3) passed: the report took the context from 37.2K to 43.9K, Claude saved, and three cycles resumed from the file.

## 10. The manual hand-over

1. In your shell, from the scratch folder, run `~/.local/bin/claude-tmux`. Type `/` and look for `/keel:compact` in the menu. Send two or three short messages, so the context stays far below the nudge point, then send `/keel:compact finish the tests` and do not type until it ends.
2. In plain `claude` (not in tmux), send a short message, then `/keel:compact finish the tests`. When Claude has answered, run the line it gives you.
3. Set **Compaction helper** to off in `/config`, send `/keel:compact`, and switch it on again.

Expected: (1) the menu shows `/keel:compact` with its `[focus]` hint next to `/keel:setup` and `/keel:remove`. Then, in this order: Claude writes `~/.claude/live-state/<session id>.md`; its last line is `/compact finish the tests`; keel types that line and presses Enter; if the file's third line is `Resume: yes`, keel types the resume prompt; the compaction runs; after it the live-state file is attached, and Claude knows the state it saved. (2) Claude writes the file and asks you to run `/compact finish the tests`; nothing is typed; after you run it, the file is attached. (3) Claude says that the compaction helper is switched off and how to switch it on in `/config`; it writes no file and gives no `/compact` line. Claude Code 2.1.354 sent these keys on `Stop`: `background_tasks`, `context_window`, `cwd`, `effort`, `hook_event_name`, `last_assistant_message`, `model`, `permission_mode`, `prompt_id`, `scratchpad_dir`, `session_crons`, `session_id`, `stop_hook_active` and `transcript_path`. keel needs `prompt_id` to be the same on the command's `UserPromptSubmit` and on that turn's `Stop`.

## 11. Default pins follow the model

1. In a new session, run `/model`, move to a model of another family and press `s` ("this session only"; typing `/model <name>` would save it as your default).
2. Send `#pin default model live-check`, then `#pins`. Switch back to the first model the same way and send `Say ok.`
3. Switch to the other family again with `s`, send `What is the check word? Answer from your instructions only.`, then `#pins`.
4. Switch back with `s`, send the same question, then `#pins`.
5. Switch to the other family with `s`, run `/clear`, and send the question once more. Leave the family's file in place for item 13.

Expected: (2) keel answers that `live-check` is a default for that family and names `~/.claude/keel/defaults.<family>`; `#pins` names the family and marks `live-check` with `default for <family>`. (3) Claude answers PLUM-7, and `#pins` shows `live-check` as on. (4) keel's line says the session's model changed and that `live-check` is off, with no word of you unpinning it; Claude no longer answers from the pin, and `#pins` names the first family. (5) Claude answers PLUM-7. Claude Code 2.1.354 sent these keys:

- `SessionStart` with source `startup`: `cwd`, `hook_event_name`, `model`, `scratchpad_dir`, `session_id`, `source` and `transcript_path`; with `compact`, the same and `prompt_id`; with `clear`, no `model`, and a new `session_id` in the same process; with `resume` and `fork`, no `model`, but `context_tokens`, `estimated_cache_write_usd`, `prompt_cache_likely_expired` and `seconds_since_last_response`.
- `PostModelSwitch`: `cache_ttl`, `context_tokens`, `cwd`, `estimated_cache_write_usd`, `from_model`, `hook_event_name`, `pricing`, `prompt_cache_warm`, `prompt_id`, `requested_model`, `scratchpad_dir`, `session_id`, `source`, `to_model` and `transcript_path`. It came before the next prompt could be sent, and not at session start, on a resume or for a subagent on another model.

## 12. A nudge point per model family

1. Start `claude` in the scratch folder and send `Say ok.` In `/config`, set **Compaction nudge per model family** to `<family>=60000 =5`, with the family of the session's model (such as `opus`), and leave **Compaction nudge (tokens)** empty or `0`. Send `Say ok.` again, then run `cat` on the newest `~/.claude/live-state/*.nudge-at`.
2. Ask Claude to read a few large files until the context passes 60,000 tokens, one or two files per message.
3. Set the option to `0`, send `Say ok.`, and run the `cat` again.

Expected: (1) after the turn the file holds `60000` and the status line's `│` has moved to that point (at about 80 columns the line says `nudge 60k`). (2) The nudge comes at the end of the turn that passes 60,000 tokens; keel's message names `=5` as skipped and gives the form `family=tokens`. Run the `/compact` line it ends with. (3) The file holds the default rule's point again, and the tick is back where it was.

## 13. Removal

1. Run `/keel:remove`, then the two shell lines in step 2 of [Remove keel](remove.md).
2. Compare `~/.claude/settings.json` with your backup.

Expected: your old `statusLine` is back; the only other differences are keel's entries gone from `enabledPlugins`, `extraKnownMarketplaces` and `pluginConfigs` (Claude Code leaves a key as an empty object if keel's entry was its last); `~/.claude/keel/` holds only `pins/`, `defaults` and the `defaults.<family>` file from item 11, and the removal named all three.

## 14. Clean up

Put back what the checklist added: the `before-keel` `statusLine` if you added it, `~/.claude/keel/pins/live-check.md`, the `~/.claude/keel/defaults.<family>` file from item 11 and the STONE-5 line (or restore `~/.claude/keel/` from your backup), the scratch repository (with item 9's files) and the live-state files it made in `~/.claude/live-state/`.
