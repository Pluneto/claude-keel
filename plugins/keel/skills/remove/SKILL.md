---
description: Undo what /keel:setup changed (settings, the claude-tmux link and alias lines) and delete keel's files, keeping every change you made yourself and your pins
disable-model-invocation: true
allowed-tools: Bash("${CLAUDE_PLUGIN_ROOT}/scripts/keel" remove)
---

Remove keel's changes for the user. The script does all the work and writes every message; your part is to run it and show what it prints. Never edit settings.json, rc files or keel's files yourself.

1. Run `"${CLAUDE_PLUGIN_ROOT}/scripts/keel" remove`.
2. Show the user the output as it is. If the command failed, show its message and stop: do not retry and do not work around it. If it names a line in an rc file to delete by hand, show that line exactly.
3. The output ends with the steps that finish the removal (uninstalling the plugin and removing the marketplace). Repeat them for the user; do not run them yourself. If it deleted an alias line, say that open terminals keep the alias until they are closed or run `unalias claude`.
