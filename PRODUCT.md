# Product

<!-- Maintained with the design:product-context skill. IDs are permanent: never renumber or reuse them. -->

**What it is:** keel is a Claude Code plugin that gives any Claude Code user a status line with context and usage-limit meters, compaction that keeps work going, `#pin`, and a pin library (saved, shareable instructions switched on per task, plus default pins as custom instructions), with each part switched on or off on its own.
**Next user-type ID:** UT-03

## User-types by rank

| Rank | ID | Name | Access | Must |
|---|---|---|---|---|
| 1 | UT-01 | Claude Code user | Admin | 4 |
| 2 | UT-02 | Maintainer | Admin | 3 |

## Baseline requirements

Every human user-type inherits these. Profiles never repeat them.

| ID | Priority | Requirement |
|---|---|---|
| BL-M1 | Must | Never loses or corrupts the user's Claude Code settings. |
| BL-M2 | Must | Every error or skipped step says what happened and how to fix it. |
| BL-M3 | Must | A broken part never blocks a Claude Code session. |

## UT-01 · Claude Code user

**Rank:** 1
**Description:** A developer on macOS, Linux or WSL who uses Claude Code daily and wants long sessions to stay steady without hand-made scripts.
**Goals:**
- See context use and usage limits at a glance
- Keep working through compaction without losing the task or its rules
- Switch task-specific instructions on and off per session
**Access level:** Admin
**Contexts:** Desktop; First time; Returning
**Based on:** None (written fresh)
**Evidence:** User-specified (the maintainer)

### Requirements

| ID | Priority | Requirement |
|---|---|---|
| UT-01-M1 | Must | Can install everything with one copy-paste command and one setup step. |
| UT-01-M2 | Must | Can switch each part on or off without touching the others. |
| UT-01-M3 | Must | Can remove it all and get the previous settings back. |
| UT-01-M4 | Must | Knows before installing exactly what each part changes and needs. |
| UT-01-S1 | Should | Can adjust thresholds and instructions without editing code. |
| UT-01-S2 | Should | Can update with one command. |
| UT-01-S3 | Should | Can save, share and switch task-specific instructions on and off per session. |
| UT-01-C1 | Could | Can see a screenshot first. |
| UT-01-W1 | Won't | Support other agent CLIs. |

## UT-02 · Maintainer

**Rank:** 2
**Description:** The project maintainer, who runs the same parts daily and releases changes.
**Goals:**
- Release changes with proof that install, toggle and removal still work
- Keep one public source for every script, free of personal settings
**Access level:** Admin
**Contexts:** Desktop; Returning
**Based on:** None (written fresh)
**Evidence:** User-specified (the maintainer)

### Requirements

| ID | Priority | Requirement |
|---|---|---|
| UT-02-M1 | Must | Releases only after CI proves install, toggle and removal. |
| UT-02-M2 | Must | Keeps personal settings outside public files. |
| UT-02-M3 | Must | Has one source per script. |
| UT-02-S1 | Should | Gets install problems as issues through a template. |
| UT-02-W1 | Won't | Support native Windows without Git Bash. |
