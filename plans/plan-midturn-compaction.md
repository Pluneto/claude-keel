# Plan: keel survives mid-turn auto-compaction

*Created 2026-12-17 with /plan-this. Attach this file to a Claude chat and run /build-this (or say "build this plan") to continue.*

## Goal

**In the user's words:** "When I am using the build-this skill and it is a long milestone or build, the hook for starting the compacting process and resuming never actually fires because it doesn't want to interrupt. However, once the context window reaches within around 30-40k tokens left before auto compacting window it resets the context window but doesn't really show that it compacted. This is also especially the case with agents running as orchestrators with many ongoing sub agents. I want it to be able to handle these cases with grace and make it more reliable."

**What is happening (from the user's own transcripts, 2026-11-24 to 2026-12-16):** the "reset" is Claude Code's own auto-compaction, about 33K tokens under the window (317K on a 350K window, 367K on a 400K window). In most of the last 45 auto-compactions no turn ended after 250K tokens while 30 to 140 tool calls ran. keel nudges only in its `Stop` hook, at a turn end, so a long build-this turn or an orchestrator turn never reaches it.

**Accepted goal:** make keel survive compactions it cannot prevent. When the context passes keel's nudge point in the middle of a turn, keel asks Claude once, through a `PostToolBatch` hook, to write the live-state file and keep working, without ending the turn. The existing `PreCompact` summary instructions and the `SessionStart` (compact) restore then work for automatic and manual compactions alike. The `Stop` nudge stays for turns that end. Subagents are never asked. After an auto-compaction, Claude tells the user in one line that it happened.

**Constraints:**
- KISS: POSIX sh or bash, `jq`, python3 standard library; no new dependency (CLAUDE.md).
- Portable to macOS (`/bin/bash` 3.2, BSD tools) and Linux/WSL.
- Hooks exit 0 on every error and never block a session.
- Tests first for hook logic; tests in a throwaway `HOME`.
- Public-safe: synthetic fixtures only, no real transcripts, paths or session ids.
- Every user-visible change gets a `CHANGELOG.md` entry; the release bumps `plugin.json` and the README's `Version` line.
- One topic per PR; the maintainer merges (repo `Pluneto/claude-keel`: no merge without an explicit "merge if").
- No code comments (user's standing rule).

**Skills used while planning:**
- design:design-review - Need: the new hook runs beside `Stop` and inside subagents, shares marker files, and adds user-facing text; Provides: its race and duplicate-action check and UX-copy check; Without it: a double nudge, or a mid-turn ask in a subagent, found only in a live run.
- considered engineering:codebase-design, skipped: compact.py's handler split is settled; no new module boundary.

**Plan review:** review-this by Codex gpt-6.2-sol at medium, 2 rounds (the limit), ended with S1 declined. Fixed: `.saved`/`.trigger` at the fixed config path with no git lookup (S3); no cached nudge point (S4); the probe's window set in the scratch repo's `settings.local.json` (S5); minimum-version claim limited to loading (S6); the note never reports an old file as a fresh save, and markers are read before cleanup (S7); `--plugin-dir <worktree>/plugins/keel` (S8); an orchestrator probe where a background report crosses the point (S2). Declined: S1 (a live check of the "one step jumps past both" fallback); the M2 unit tests already cover keel's part (no-file and old-file notes), and resuming from the summary is Claude Code's own behaviour. It stays under Risks.

## How we'll know it worked

1. **Unit tests** (`/bin/bash tests/run`): a synthetic transcript whose main session crosses the nudge point mid-turn gets exactly one mid-turn ask; the same turn's `Stop` still nudges; a subagent's `PostToolBatch` (with `agent_id`) never asks.
2. **Live probe** with a real interactive `claude` (recipe: tmux socket of its own, scratch git repo, Haiku, `--plugin-dir <worktree>/plugins/keel` (confirm with `/plugin` that this copy loaded), and `autoCompactWindow: 100000` in the scratch repo's `.claude/settings.local.json`, which keel's hook reads; `--settings` JSON is invisible to the hook, `docs/live-checklist.md` item 4; confirm `.nudge-at` holds the expected point before the long turn): one long turn gets the mid-turn ask, writes the live-state file, auto-compacts mid-turn, and after the boundary (a) the restore is attached, (b) Claude's next message starts with the one-line compaction note, (c) Claude continues the action the file names. The live-state file's `Updated:` time is before the `compact_boundary` timestamp.
3. **CI** green on `ubuntu-latest`, `macos-latest` and the minimum-version job.
4. **After release (real-world):** rerun the transcript analysis from planning on a week of real sessions: the share of auto-compactions preceded by a live-state file written in the same compaction cycle (target: nearly all main-session auto-compactions past the nudge point).

## Decisions

| # | Decision | Choice | Why |
|---|---|---|---|
| 1 | How to act mid-turn | A `PostToolBatch` command hook in `hooks.json` that returns `hookSpecificOutput.additionalContext` | It fires after each tool batch, before the next model call, and its context reaches Claude once without ending the turn (hooks reference) |
| 2 | Interrupt or not | Never end or block the turn mid-turn; ask only for the file write | A forced `/compact` stalls unattended runs (T3, no tmux) |
| 3 | Who is asked | Main session only: skip when `agent_id` is set (as `state_paths` already does) | Subagents have their own context; their tool hooks carry `agent_id` |
| 4 | Marker | A new `<config>/live-state/<session id>.saved` marker at the fixed config-folder path (like `.nudge-at`, found without git), created atomically (`O_EXCL`), removed by `SessionStart` after a compaction | Reusing `.nudged` would make the `Stop` nudge skip later in the same turn (compact.py `on_stop`); `.nudged` sits beside the state file, whose place needs a git call |
| 5 | Nudge point | Call the same `threshold()` as `Stop` on every check (no cached point), and record it in `.nudge-at` as `Stop` does | One rule for both hooks; a cached point goes stale when the model or window changes between turns |
| 6 | Token count mid-turn | Last main-session usage from the transcript tail plus the current batch's `tool_response` text length / 4 | Usage excludes this batch's results; one large subagent report must not jump past the point |
| 7 | Cost per batch | Exit before reading the transcript, calling git or reading settings when compaction is off, when `agent_id` is set, or when `.saved` exists | The hook runs before every model call; after the ask it costs one file check |
| 8 | Ask text | Write the live-state file now (same format as the Stop text: `Updated:`, `Plan:`, `Resume:`, facts), then continue the current step; do not end the turn and do not write a `/compact` line | Graceful; the format the restore already reads |
| 9 | Second refresh near auto-compact | None | `PreCompact` already tells the summary to keep facts newer than `Updated:` |
| 10 | Showing an auto-compaction | `PreCompact` records the trigger (`auto` or `manual`) in `<config>/live-state/<session id>.trigger`; after an auto one, the `SessionStart` restore text asks Claude to start its next message with one line saying the context was compacted automatically and whether it resumed from a live-state file saved since keel's last ask (file newer than the `.saved` or `.nudged` marker) or from an older one, or that no state was saved; an older file's header says the summary's newer facts win where they conflict | Works in every host, including T3 Code, which shows no status line; the line must not claim a fresh save that never happened |
| 11 | The t3code plugin's own compaction hooks | Retired in a follow-up in `pluneto-skills`, outside this PR | One owner; no conflicting double nudge at turn end |
| 12 | Release | keel 1.1.0 | A new hook event and new behaviour |

**Accepted defaults:** the one-line note appears only after auto-compactions (manual `/compact` is the user's own act); the `PostToolBatch` hook timeout is 10 s like the others; the README's "What it changes" table and "Compaction helper" section describe the mid-turn save and the note.

## Needs from you

- *Can wait:* retire the t3code plugin's compaction hooks in `pluneto-skills` after keel 1.1.0 ships (this box's account cannot reach that repo). Until then both plugins nudge at turn ends.
- *Can wait:* merge the PR (repo owner's call).

## Steps

### M1: Mid-turn save

Outcome: in a turn that passes the nudge point, keel asks Claude once, mid-turn, to write the live-state file and keep working; the `Stop` nudge still works; subagents are never asked.

- [x] Tests first: new `tests/test_compact_midturn.py` feeding `PostToolBatch` stdin JSON with synthetic transcripts
- [x] `on_post_tool_batch` in `compact.py`, `PostToolBatch` entry in `hooks.json`
- [x] Clear `.saved` in `after_compaction`
- [x] README ("What it changes" hooks column, "Compaction helper") and `CHANGELOG.md` Unreleased entry

**Done when:** `/bin/bash tests/run` passes with tests showing: (a) below the point, no output; (b) at or past the point, one `additionalContext` ask and a `.saved` marker; (c) a second batch after that, no output; (d) `agent_id` set, no output and no marker; (e) `compaction` option off, no output; (f) a batch whose `tool_response` text pushes the count past the point asks; (g) after a `PostToolBatch` ask, the same turn's `Stop` past the point still returns its block; (h) `SessionStart` (compact) removes `.saved`. (i) with `.saved` present the hook returns without running git or reading the transcript (stub `git` on PATH records calls). `claude plugin validate ./plugins/keel --strict` passes, and the minimum-version e2e job passes, which proves the plugin still loads on 2.1.292 with the new hook entry (e2e calls hooks directly, so it does not prove dispatch there). The README states the mid-turn save needs the Claude Code version the M3 live probe ran on, or an earlier one only if proven; `KEEL_MIN_CLAUDE` stays unless loading fails on it.

**Skills:** engineering:tdd - Need: CLAUDE.md requires tests first for hook logic and this is a new handler; Provides: red-green cycles through the hook's stdin-to-stdout interface; Without it: tests tied to internals that break on refactor.

### M2: Auto-compaction note

Outcome: after an auto-compaction, Claude's next message starts with one line saying the context was compacted automatically and where it resumed from.

- [x] `PreCompact` writes the trigger to a marker; `SessionStart` (compact) reads and removes it
- [x] The restore text gets the note instruction after an auto trigger; with no live-state file, a short note-only context
- [x] Tests, README, CHANGELOG

**Done when:** tests show: an auto `PreCompact` then `SessionStart` returns context that holds the note instruction; a manual one does not; with no live-state file after an auto trigger, the context holds only the note instruction (saying no state was saved); `SessionStart` reads the `.saved`/`.nudged` markers' times before it removes them; a live-state file older than the latest marker, or a file with neither marker present, gives the "older file" note and header and is never reported as a fresh save; the restore stays within 9,500 characters with the note included; `SessionStart` removes `.trigger`.

**Skills:** engineering:tdd - same reason as M1.

### M3: Live proof and release 1.1.0

Outcome: the whole path proven with a real Claude Code, released as 1.1.0 in a PR with green CI.

- [ ] Live probe per "How we'll know it worked" item 2, twice: (a) a plain long turn of file reads; (b) an orchestrator-shaped turn where Claude starts two background subagents that each return a long report, and keeps making small tool calls while waiting, so that a report (not file reads) takes the main session past the point (check in the transcript that the crossing follows a report); then the save, the auto-compaction and the continuation happen with no new user prompt; add both to `docs/live-checklist.md`
- [ ] Bump `plugin.json` and README `Version 1.1.0`; date the CHANGELOG entry
- [ ] PR with the `pr` skill; watch CI to green on all three jobs

**Done when:** both probes' transcripts show the mid-turn ask, a live-state file with `Updated:` before the `compact_boundary`, the restore after it and Claude's one-line note; `/bin/bash tests/e2e.sh` and both `claude plugin validate … --strict` pass; CI is green on the PR's latest commit.

**Skills:** engineering:pr - named by the box rules for PR bodies.

## Risks and assumptions

- **Claude ignores or delays the mid-turn ask** (it is context, not a block). Mitigation: the ask is short and imperative, and the live probe checks compliance; if Claude skips it, the next compaction cycle asks again, and the `Stop` nudge remains.
- **One step jumps past both the point and auto-compact** (a batch or a background report adding 55K+ tokens at once): Claude gets no model call to save before the compaction. Then it behaves as today, and decision 10's line says no fresh state was saved. Accepted as rare; the orchestrator probe shows how close real reports come.
- **The transcript tail lags mid-turn**, so the count can be a batch old. Mitigation: decision 6 adds the batch's own output; the margin between the point and auto-compact is 55K or more on 350K and 400K windows.
- **`PostToolBatch` may not fire on the minimum version** (2.1.292; the changelog doesn't say when it came). Mitigation: the minimum-version CI job proves loading; the README names the version the mid-turn save was proven on; older versions keep the `Stop` nudge.
- **Per-batch latency** (python start, transcript tail, and until the ask, git and settings reads in `threshold()`). Mitigation: decision 7's early exits; test (i).
- **The live-state file is up to ~65K tokens stale at auto-compact.** Accepted (decision 9).
- **Double nudges with the t3code plugin until the follow-up.** Accepted, named under Needs from you.
- Assumption to confirm in the real world: `SessionStart` (compact) context is seen by Claude before it continues a turn that auto-compacted mid-turn (transcripts show the restore attached right after auto boundaries; the live probe confirms Claude acts on it).

## Build log

- M1 Mid-turn save (main session): check pass - 14/14 unit test groups (`KEEL_TEST_ALLOW_MISSING=zsh`: zsh is not on this box; CI has it), 11 new tests in `tests/test_compact_midturn.py` cover (a)-(i), both strict validations pass; deviations: (i) checks no git call only (a transcript read can't be observed without a hanging FIFO); the min-version e2e job and the README version line move to M3; owed: none; skills: tdd: one red-green slice per milestone through the hook process.
- M2 Auto-compaction note (main session): check pass - 8 new tests, the existing compaction and pin tests unchanged and green; deviations: "fresh" means written since the previous compaction (keel touches `<session id>.compacted` at each one), not newer than the `.saved`/`.nudged` ask markers, because build-this keeps the file current without keel asking and a marker rule would call that file older; same intent (never claim a fresh save that did not happen); owed: none; skills: tdd.
