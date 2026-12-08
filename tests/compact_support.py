import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOOK = ROOT / "plugins" / "keel" / "hooks" / "compact.py"
SID = "11111111-1111-1111-1111-111111111111"
OTHER_SID = "22222222-2222-2222-2222-222222222222"
PANE = "%7"

FAKE_TMUX = """#!{python}
import json, os, sys, textwrap
state_path = os.environ["FAKE_TMUX_STATE"]
try:
    with open(state_path) as f:
        state = json.load(f)
except (OSError, ValueError):
    state = {{"buffer": "", "submitted": []}}
foreground = "sh" if state.get("suspended") else "claude"


def run(args):
    with open(os.environ["FAKE_TMUX_LOG"], "a") as log:
        log.write(json.dumps(args) + "\\n")
    if os.environ.get("FAKE_TMUX_DOWN"):
        sys.exit(1)
    if args[0] == "display-message":
        print(os.environ.get("FAKE_PANE_PID", ""), os.environ.get("FAKE_PANE_IN_MODE", "0"),
              os.environ.get("FAKE_PANE_SYNC", "0"), foreground)
    elif args[0] == "if-shell":
        if args[1:5] == ["-F", "-t", args[3], "#{{==:#{{pane_current_command}}," + foreground + "}}"]:
            run(args[5].split())
    elif args[0] == "capture-pane":
        fixed = os.environ.get("FAKE_CAPTURE")
        if fixed:
            sys.stdout.write(open(fixed, encoding="utf-8").read())
        else:
            above = os.environ.get("FAKE_CAPTURE_ABOVE")
            if above:
                sys.stdout.write(open(above, encoding="utf-8").read())
            border = "\\x1b[38;5;244m" + "\\u2500" * 40 + "\\n"
            body = state["buffer"] if state["buffer"] else "\\x1b[2mTry something\\x1b[0m"
            width = int(os.environ.get("FAKE_WRAP") or 0)
            if width and state["buffer"]:
                text = state["buffer"]
                rows = (textwrap.wrap(text, width) if os.environ.get("FAKE_WRAP_WORDS")
                        else [text[i:i + width] for i in range(0, len(text), width)])
                body = "\\n  ".join(rows)
            sys.stdout.write(border + "\\x1b[39m\\u276f " + body + "\\n" + border)
        if os.environ.get("FAKE_SUSPEND_DURING_LOOK") and state["buffer"]:
            state["suspended"] = True
    elif args[0] == "send-keys":
        if "-l" in args:
            state["buffer"] += args[-1] + os.environ.get("FAKE_USER_KEYS", "")
            edit = os.environ.get("FAKE_USER_EDIT")
            if edit:
                state["buffer"] = state["buffer"].replace(*json.loads(edit))
        elif args[-1] == "Enter":
            state["submitted"].append(state["buffer"])
            state["buffer"] = ""


run(sys.argv[1:])
with open(state_path, "w") as f:
    json.dump(state, f)
"""

FAKE_PS = """#!/bin/sh
case " $* " in
  *" args= "*)
    if [ -n "${FAKE_ARGS_FAIL:-}" ]; then
      exit 1
    fi
    ;;
  *" tpgid= "*)
    if [ -n "${FAKE_KEY_DURING_CHECK:-}" ]; then
      python3 -c 'import json, sys
state = json.load(open(sys.argv[1]))
if state["buffer"]:
    state["buffer"] += "x"
    json.dump(state, open(sys.argv[1], "w"))' "$FAKE_TMUX_STATE" 2>/dev/null
    fi
    if [ -n "${FAKE_BACKGROUND:-}" ] || grep -q '"suspended": true' "$FAKE_TMUX_STATE" 2>/dev/null; then
      echo "1 2"
    elif [ -n "${FAKE_SUSPEND_AFTER_TYPING:-}" ] && grep -q '"buffer": "[^"]' "$FAKE_TMUX_STATE" 2>/dev/null; then
      echo "1 2"
    elif [ -n "${FAKE_SUSPEND_AFTER_ENTER:-}" ] && grep -q '"submitted": \\[[^]]' "$FAKE_TMUX_STATE" 2>/dev/null; then
      echo "1 2"
    else
      echo "1 1"
    fi
    exit 0
    ;;
esac
exec /bin/ps "$@"
"""

def need(tool):
    if shutil.which(tool):
        return
    if tool in os.environ.get("KEEL_TEST_ALLOW_MISSING", "").split(","):
        raise unittest.SkipTest(f"{tool} is not installed and KEEL_TEST_ALLOW_MISSING allows that")
    raise AssertionError(f"{tool} is not installed, so the cases that need it cannot run. Fix: install {tool} "
                         f"(CI does), or set KEEL_TEST_ALLOW_MISSING={tool} to run the rest knowingly")


HOOK_FOLLOWS = "+hook+"
CLAUDE_PARENT = ('export FAKE_PANE_PID="${FAKE_PANE_PID:-$$}"; while [ "$#" -gt 0 ] && [ "$1" != "' + HOOK_FOLLOWS
                 + '" ]; do shift; done; shift; "$@"; exit $?')


def git(cwd, *args):
    env = {"PATH": os.environ.get("PATH", ""), "HOME": str(cwd), "GIT_CONFIG_NOSYSTEM": "1"}
    return subprocess.run(["git", "-C", str(cwd), "-c", "init.defaultBranch=main", *args], check=True,
                          capture_output=True, text=True, env=env).stdout.strip()


def make_repo(root):
    git(root, "init", "-q")
    git(root, "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "--allow-empty", "-m", "init")
    return Path(root)


def live_state_dir(cwd):
    return Path(git(cwd, "rev-parse", "--path-format=absolute", "--git-common-dir")) / "live-state"


def write_state(directory, sid, body, plan, updated="2026-11-16T10:00:00Z"):
    path = Path(directory) / f"{sid}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"Updated: {updated}\nPlan: {plan}\n{body}", encoding="utf-8")
    return path


def write_plan(root, build_log_lines=None, name="plan.md"):
    text = "# Plan\n\n## Steps\n\n- [ ] M1\n"
    if build_log_lines is not None:
        text += "\n## Build log\n\n" + "\n".join(build_log_lines) + "\n"
    path = Path(root) / name
    path.write_text(text, encoding="utf-8")
    return path


def usage_line(total, sidechain=False, model="claude-opus-5-5", version="2.1.334"):
    return json.dumps({"type": "assistant", "isSidechain": sidechain, "version": version, "message": {
        "model": model, "usage": {"input_tokens": 2, "cache_read_input_tokens": total - 2 - 10,
                                  "cache_creation_input_tokens": 10, "output_tokens": 5}}})


def write_transcript(path, lines):
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")
    return str(path)


class HookCase(unittest.TestCase):
    def setUp(self):
        need("ps")
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(os.path.realpath(self.tmp.name))
        repo = self.base / "repo"
        repo.mkdir()
        self.repo = make_repo(repo)
        self.plan = write_plan(self.repo, ["- built M1", "- built M2"])
        self.home = self.base / "home"
        self.home.mkdir()
        self.config = self.home / ".claude"
        self.fallback = self.config / "live-state" / f"{SID}.md"
        bin_dir = self.base / "bin"
        bin_dir.mkdir()
        (bin_dir / "tmux").write_text(FAKE_TMUX.format(python=sys.executable))
        (bin_dir / "tmux").chmod(0o755)
        (bin_dir / "ps").write_text(FAKE_PS.replace("exec /bin/ps", f"exec {shutil.which('ps')}"))
        (bin_dir / "ps").chmod(0o755)
        (bin_dir / "claude").symlink_to("/bin/bash")
        self.claude = bin_dir / "claude"
        self.tmux_log = self.base / "tmux.log"
        self.tmux_state = self.base / "tmux-state.json"
        self.transcript = self.base / "t.jsonl"
        self.env = {
            "PATH": f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '/usr/bin:/bin')}",
            "HOME": str(self.home),
            "FAKE_TMUX_LOG": str(self.tmux_log),
            "FAKE_TMUX_STATE": str(self.tmux_state),
        }

    def run_hook(self, payload, *argv, env=None, raw_input=None, claude_parents=0, claude_args=()):
        full_env = dict(self.env, **(env or {}))
        full_env = {k: v for k, v in full_env.items() if v is not None}
        command = [sys.executable, str(HOOK), *argv]
        for _ in range(claude_parents):
            command = [str(self.claude), "-c", CLAUDE_PARENT, "claude", *claude_args, HOOK_FOLLOWS] + command
        run = subprocess.run(command, input=raw_input if raw_input is not None else json.dumps(payload),
                             capture_output=True, text=True, env=full_env, cwd=str(self.base))
        return run.returncode, run.stdout

    def payload(self, event, **extra):
        return dict({"hook_event_name": event, "session_id": SID, "cwd": str(self.repo)}, **extra)

    def stop_payload(self, tokens=300000, lines=None, **extra):
        write_transcript(self.transcript, lines if lines is not None else [usage_line(tokens)])
        return self.payload("Stop", transcript_path=str(self.transcript), stop_hook_active=False, **extra)

    def stop(self, tokens=300000, lines=None, env=None, **extra):
        return self.run_hook(self.stop_payload(tokens, lines, **extra), "Stop", env=env)

    def decision(self, result):
        code, out = result
        self.assertEqual(code, 0)
        self.assertTrue(out, "expected a nudge, got nothing")
        return json.loads(out)

    def assertSilent(self, result):
        self.assertEqual(result, (0, ""))

    def sent(self):
        if not self.tmux_log.exists():
            return []
        calls = [json.loads(line) for line in self.tmux_log.read_text().splitlines()]
        return [call for call in calls if call[0] == "send-keys"]

    def submitted(self):
        if not self.tmux_state.exists():
            return []
        return json.loads(self.tmux_state.read_text())["submitted"]
