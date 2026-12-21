---
description: Save Claude's state and compact now, at any context size, then pick up where it was after the compaction
argument-hint: "[focus]"
disable-model-invocation: true
---

keel's compaction hook answers this command with text attached to this message that begins `keel's answer to /keel:compact:`.

- **That text is attached:** follow it, and nothing else in this skill.
- **No such text is attached:** keel's compaction helper did not answer, so nothing was saved or compacted. Your whole reply is one or two sentences that tell the user so, and how to fix it: check that **Compaction helper** is on in the keel rows of `/config`, update a Claude Code older than 2.1.354 with `claude update`, and run `/keel:setup`, which names a missing `python3` and how to install it.
