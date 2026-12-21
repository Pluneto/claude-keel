# Remove keel

Back to the [README](../README.md). `<config>` is the folder in `$CLAUDE_CONFIG_DIR` if you set it, else `~/.claude`.

1. Undo what setup changed: run `/keel:remove` in Claude Code. While keel is disabled, or after you uninstalled it, run the remover in your shell instead (with `CLAUDE_CONFIG_DIR` set, it is `"$CLAUDE_CONFIG_DIR/keel/remove.sh"`):

   ```sh
   ~/.claude/keel/remove.sh
   ```

2. Uninstall the plugin and remove its marketplace. Skip a step you already did, and keep the marketplace if you added it for something else:

   ```sh
   claude plugin uninstall keel@keel
   claude plugin marketplace remove keel
   ```

Removal puts back the `statusLine` and `autoCompactWindow` you had before setup, but only while they still hold keel's value: if you pointed one at something else after setup, keel leaves yours and tells you what it was before (options you added to keel's own `statusLine`, such as `padding`, go with keel's line). Every other setting stays as it is, including the ones you changed after setup. It deletes keel's alias line (only that exact line; a changed line stays, and keel tells you), the `~/.local/bin/claude-tmux` link while it still points at keel's copy, and keel's files in `<config>/keel/`. While an alias line or `statusLine` still names keel's files (by their full path, as `~/…`, or quoted), it keeps them and tells you which line to change: do that and run it again before you uninstall. It keeps the backups, the live-state files, your pin library `<config>/keel/pins/` and your default pins lists (`<config>/keel/defaults` and every `<config>/keel/defaults.*` file), and says where they are; delete them by hand if you want them gone.
