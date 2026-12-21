# Development

Back to the [README](../README.md).

```sh
tests/run       # unit tests (bash and python3 unittest), each in a throwaway HOME
tests/e2e.sh    # the README's install command and the removal steps in docs/remove.md, end to end, in throwaway HOMEs; needs claude, git and jq
```

The tests need `tmux` and `zsh` and fail without them; to run the rest knowingly, set `KEEL_TEST_ALLOW_MISSING=zsh` (or `tmux`). They never touch your real Claude Code config, rc files or default tmux server. Before a release, the maintainer runs [`docs/live-checklist.md`](live-checklist.md) in a logged-in Claude Code.

## Report a problem

Open an issue with the **Install problem** template. It asks for the output of `keel check`, which changes nothing. In Claude Code, `/keel:setup` shows that output first and changes nothing until you answer; from your shell, run:

```sh
p=$(jq -r '.plugins["keel@keel"][0].installPath // empty' "${CLAUDE_CONFIG_DIR:-$HOME/.claude}/plugins/installed_plugins.json")
k="$p/scripts/keel"; [ -f "$k" ] || k="$p/bin/keel"
if [ -n "$p" ]; then "$k" check; else echo "keel is not installed"; fi
```

Never paste tokens or your whole `settings.json` into an issue.
