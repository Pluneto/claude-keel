import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from compact_support import need, usage_line

HERE = Path(__file__).resolve().parent
PLUGIN = HERE.parent / "plugins" / "keel"
STANDIN = HERE / "standin_claude.py"
SID = "tmux-smoke-0001"
COMPACT_LINE = "/compact keep the plan"
RESUME_PROMPT = ("[auto-resume after compaction - not a new instruction from the user] "
                 "Continue with the next action in the live-state file.")
SINK = """import os, sys, tty
tty.setraw(0)
while True:
    data = os.read(0, 1024)
    if not data:
        break
    with open(sys.argv[1], "ab") as out:
        out.write(data)
"""


class TmuxSessionTests(unittest.TestCase):
    def setUp(self):
        need("tmux")
        need("ps")
        self.base = Path(tempfile.mkdtemp(prefix="keel-tmux-", dir="/tmp")).resolve()
        self.addCleanup(shutil.rmtree, self.base, True)
        self.home = self.base / "home"
        self.project = self.base / "project outside any repo"
        self.bin = self.base / "bin"
        for folder in (self.home, self.project, self.bin):
            folder.mkdir()
        (self.bin / "claude").symlink_to("/bin/bash")
        self.socket = self.base / "tmux.sock"
        self.addCleanup(self.kill_server)
        self.log = self.base / "log.jsonl"
        self.state = self.home / ".claude" / "live-state" / f"{SID}.md"
        self.transcript = self.base / "transcript.jsonl"
        self.transcript.write_text(usage_line(40000) + "\n", encoding="utf-8")
        paths = [str(self.bin), os.path.dirname(shutil.which("tmux")), os.path.dirname(sys.executable), "/usr/bin", "/bin"]
        self.env = {"HOME": str(self.home), "PATH": ":".join(paths), "LANG": "C.UTF-8", "TERM": "xterm-256color",
                    "CLAUDE_PLUGIN_ROOT": str(PLUGIN), "CLAUDE_PLUGIN_OPTION_NUDGE_TOKENS": "30000",
                    "CLAUDE_PROJECT_DIR": str(self.project), "STANDIN_LOG": str(self.log),
                    "STANDIN_STATE": str(self.state), "STANDIN_TRANSCRIPT": str(self.transcript),
                    "STANDIN_SID": SID, "STANDIN_COMPACT": COMPACT_LINE, "STANDIN_CLAUDE": str(self.bin / "claude")}
        self.claude = [str(self.bin / "claude"), "-c", 'python3 "$1"; exit $?', "claude", str(STANDIN)]

    def kill_server(self):
        if self.socket.exists():
            subprocess.run(["tmux", "-S", str(self.socket), "kill-server"], stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=10)

    def entries(self):
        if not self.log.exists():
            return []
        return [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines()]

    def finished(self):
        return any(e["kind"] in ("final", "no-nudge", "timeout", "interrupted") for e in self.entries())

    def run_in_tmux(self, shell=None, config="/dev/null", **extra):
        env = dict(self.env, **extra)
        shell = (shell or ["/bin/sh", "-c", '"$@"; exit $?', "sh"]) + self.claude
        subprocess.run(["tmux", "-S", str(self.socket), "-f", config, "new-session", "-d", "-x", "100", "-y", "30",
                        "-c", str(self.project)] + shell, env=env, check=True, timeout=10)
        end = time.time() + 60
        while time.time() < end and not self.finished():
            time.sleep(0.1)
        return self.entries()

    def run_outside_tmux(self, **extra):
        env = dict(self.env, **extra)
        subprocess.run([sys.executable, str(HERE / "pty_run.py"), "60", str(self.base / "pty.out")] + self.claude,
                       env=env, cwd=str(self.project), timeout=90)
        return self.entries()

    def kinds(self, entries, kind):
        return [e for e in entries if e["kind"] == kind]

    def submitted(self, entries):
        return [e["text"] for e in self.kinds(entries, "submitted")]

    def assertNudgedOnce(self, entries, typed_by_keel):
        nudges = self.kinds(entries, "nudge")
        self.assertEqual(len(nudges), 1, entries)
        self.assertIn(str(self.state), nudges[0]["reason"])
        if typed_by_keel:
            self.assertIn("keel types it into this tmux pane", nudges[0]["system"])
        else:
            self.assertIn("run it to compact", nudges[0]["system"])
        self.assertEqual(len(self.kinds(entries, "final")), 1, entries)

    def test_in_tmux_with_autotype_one_nudge_one_typed_compact_and_the_state_reinjected(self):
        entries = self.run_in_tmux(KEEL_AUTOTYPE="1")
        self.assertNudgedOnce(entries, typed_by_keel=True)
        self.assertEqual(self.submitted(entries), [COMPACT_LINE, RESUME_PROMPT], entries)
        precompact = self.kinds(entries, "precompact")
        self.assertEqual(len(precompact), 1, entries)
        self.assertIn(str(self.state), precompact[0]["out"])
        sessionstart = self.kinds(entries, "sessionstart")
        self.assertEqual(len(sessionstart), 1, entries)
        context = json.loads(sessionstart[0]["out"])["hookSpecificOutput"]["additionalContext"]
        self.assertIn("Live state restored after compaction", context)
        self.assertIn("Next action: check that the resume prompt arrives", context)
        self.assertEqual(self.kinds(entries, "final")[0]["buffer"], "")

    def test_in_tmux_without_autotype_the_nudge_only(self):
        entries = self.run_in_tmux()
        self.assertNudgedOnce(entries, typed_by_keel=False)
        self.assertEqual(self.submitted(entries), [], entries)
        self.assertEqual(self.kinds(entries, "final")[0]["buffer"], "")

    def test_outside_tmux_with_autotype_the_nudge_only(self):
        entries = self.run_outside_tmux(KEEL_AUTOTYPE="1")
        self.assertNudgedOnce(entries, typed_by_keel=False)
        self.assertEqual(self.submitted(entries), [], entries)
        self.assertEqual(self.kinds(entries, "final")[0]["buffer"], "")

    def test_a_keystroke_between_the_typing_and_enter_cancels_the_enter(self):
        entries = self.run_in_tmux(KEEL_AUTOTYPE="1", STANDIN_USER_KEYS="x")
        self.assertNudgedOnce(entries, typed_by_keel=True)
        self.assertEqual(self.submitted(entries), [], entries)
        self.assertEqual(self.kinds(entries, "final")[0]["buffer"], COMPACT_LINE + "x")

    def test_the_ancestry_guard_rejects_a_nested_claude_p(self):
        entries = self.run_in_tmux(KEEL_AUTOTYPE="1", STANDIN_NESTED="1")
        self.assertNudgedOnce(entries, typed_by_keel=True)
        self.assertEqual(self.submitted(entries), [], entries)
        self.assertEqual(self.kinds(entries, "final")[0]["buffer"], "")

    def test_a_claude_in_a_background_job_never_types_into_the_foreground_program(self):
        got = self.base / "foreground-got"
        shell = ["/bin/bash", "-c", 'set -m; "$@" & exec python3 -c "$KEEL_TEST_SINK" "$KEEL_TEST_GOT"', "bash"]
        entries = self.run_in_tmux(shell, KEEL_AUTOTYPE="1", KEEL_TEST_SINK=SINK, KEEL_TEST_GOT=str(got))
        self.assertNudgedOnce(entries, typed_by_keel=True)
        self.assertEqual(self.kinds(entries, "background"), [{"kind": "background"}], entries)
        self.assertEqual(got.read_bytes() if got.exists() else b"", b"")

    def test_a_pane_with_synchronized_input_gets_nothing(self):
        config = self.base / "sync.conf"
        config.write_text("set -gw synchronize-panes on\n", encoding="utf-8")
        entries = self.run_in_tmux(config=str(config), KEEL_AUTOTYPE="1")
        self.assertNudgedOnce(entries, typed_by_keel=True)
        self.assertEqual(self.submitted(entries), [], entries)
        self.assertEqual(self.kinds(entries, "final")[0]["buffer"], "")

    def test_a_compact_line_ending_in_a_semicolon_is_typed_whole(self):
        line = COMPACT_LINE + ";"
        entries = self.run_in_tmux(KEEL_AUTOTYPE="1", STANDIN_COMPACT=line)
        self.assertEqual(self.submitted(entries), [line, RESUME_PROMPT], entries)


if __name__ == "__main__":
    unittest.main()
