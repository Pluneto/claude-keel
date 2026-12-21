# keel

A Claude Code plugin marketplace (Claude Code only) with one plugin, `keel`: a status line with context and usage-limit meters, a compaction helper, and a pin library (saved, shareable instructions switched on per task; default pins are the user's custom instructions). `README.md` is a short start page; the user documentation of every part is in `docs/` (`docs/live-checklist.md` there is for the maintainer); `PRODUCT.md` lists who it is for.

Claude Code docs (https://code.claude.com/docs/en/) are the source for plugins, hooks, statusline and settings. Check the current page before relying on a field or command.

## Rules

- **KISS:** POSIX sh or bash, `jq`, python3 standard library. No Node, no npm installer, no new dependency.
- **Portable:** everything runs on macOS (`/bin/bash` 3.2, BSD tools, the stock locale, no `/proc`) and Linux/WSL. Native Windows is out of scope. In bash, brace a variable that stands right before a non-ASCII character (`"${name}…"`): bash 3.2 reads the character's first byte into the name.
- **Never lose user settings:** keel writes only the keys it owns, records their earlier values, and removal reverts only those, and only while they still hold keel's value. Hooks and the status line exit 0 on every error and never block a session.
- **Public-safe content:** no personal paths, hostnames, session ids, tokens or real captures in code, fixtures, docs or commit messages. Fixtures are synthetic.
- **Tests first** for setup and remove, the status line, the launcher, the pin message parser and the hook logic. Tests run in a throwaway `HOME` and their own tmux socket.
- **Versions:** semver; every user-visible change gets a `CHANGELOG.md` entry, and a release bumps `plugins/keel/.claude-plugin/plugin.json` and the `Version x.y.z:` line in `docs/install.md`.
- **Short README:** `README.md` stays at 30 lines or fewer, essentials only. User documentation lives in `docs/`: a change that needs documenting adds to the fitting page there, with at most a line or a link in the README.

## Checks

```sh
/bin/bash tests/run        # unit tests; needs tmux and zsh, or KEEL_TEST_ALLOW_MISSING=zsh (or tmux) to run the rest knowingly
/bin/bash tests/e2e.sh     # install, setup, toggles and removal with the real claude CLI, in throwaway HOMEs
claude plugin validate ./plugins/keel --strict && claude plugin validate . --strict
```

CI (`.github/workflows/ci.yml`) also runs shellcheck over every tracked file with a `#!/bin/bash` or `#!/bin/sh` line, the unit tests on `macos-latest` with the stock PATH, and the end-to-end test on the minimum Claude Code version. macOS bash 3.2 is proven only by that CI job.

## Pull requests

One topic per PR, with tests and the `CHANGELOG.md` entry in it, green CI on `ubuntu-latest`, `macos-latest` and the minimum-version job. The maintainer merges.
