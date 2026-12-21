# Install keel

Back to the [README](../README.md).

Version 1.1.0: keel works with Claude Code only, on macOS, Linux and WSL.

## Requirements

- Claude Code **2.1.292 or later**. Check with `claude --version`; update with `claude update`; install it from [its setup page](https://code.claude.com/docs/en/setup).
- `jq` 1.6 or later, `python3` and `git`. `tmux` 3.0 or later and `ps` are optional: keel types `/compact` for you only inside tmux, and only with `ps`, which it also needs to see the `--autocompact` flag you start `claude` with. `/keel:setup` reports each one that is missing.
- macOS, Linux or WSL. Native Windows is not supported.

| System | Install the dependencies |
|---|---|
| macOS | `xcode-select --install` (python3 and git), then `brew install jq tmux` (`ps` is part of macOS) |
| Debian, Ubuntu, WSL | `sudo apt update && sudo apt install jq python3 git tmux procps` |
| Fedora | `sudo dnf install jq python3 git tmux procps-ng` |
| Arch | `sudo pacman -S jq python git tmux procps-ng` |

## Install

In your shell:

```sh
claude plugin install keel --marketplace Pluneto/claude-keel
```

This adds the marketplace `keel` to your user settings and installs the plugin `keel@keel` for your user. It also says that keel's options are not set yet: that is fine, unset options keep their [defaults](what-it-changes.md#switch-parts-on-and-off). Then start Claude Code (in a session that is already open, run `/reload-plugins` first) and run `/keel:setup`.

`/keel:setup` runs `keel check`, which changes nothing and shows what setup would do. Then it asks you, in one message:

- whether keel may replace the `statusLine` you have now, if you have one (it shows it to you, and which of its `padding` and `refreshInterval` keel keeps; removal puts it back);
- whether to link the `claude-tmux` launcher into `~/.local/bin`;
- whether to add an `alias claude=…` line for the launcher to `~/.bashrc` or `~/.zshrc`;
- whether to set an auto-compact window (`autoCompactWindow`), or leave it as it is.

Nothing changes before you answer. If you say no to replacing your status line, setup stops there and changes nothing; the other three are optional. The status line appears with your next message.
