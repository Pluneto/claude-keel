import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOOK = ROOT / "plugins" / "keel" / "hooks" / "pin.py"
SID = "11111111-1111-1111-1111-111111111111"
LIMIT = 9500


def utf16_len(text):
    return len(text.encode("utf-16-le")) // 2


class Hook(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.scratch = Path(os.path.realpath(scratch.name))
        self.home = self.scratch / "home"
        self.config = self.home / "config"
        self.data = self.scratch / "plugin-data"
        self.home.mkdir()
        self.env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(self.home), "LANG": "C.UTF-8",
                    "CLAUDE_CONFIG_DIR": str(self.config), "CLAUDE_PLUGIN_DATA": str(self.data)}

    @property
    def keel(self):
        return self.config / "keel"

    @property
    def sessions(self):
        return self.data / "pin-sessions"

    @property
    def pins(self):
        return self.keel / "pins"

    def write_pin(self, name, text, config=None):
        folder = (config or self.config) / "keel" / "pins"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{name}.md").write_bytes(text.encode("utf-8"))
        return folder / f"{name}.md"

    def defaults_file(self, family=None):
        return self.keel / ("defaults." + family if family else "defaults")

    def write_defaults(self, *lines, family=None):
        self.keel.mkdir(parents=True, exist_ok=True)
        self.defaults_file(family).write_text("".join(f"{line}\n" for line in lines), encoding="utf-8")

    def defaults(self, family=None):
        path = self.defaults_file(family)
        return path.read_text(encoding="utf-8").split() if path.exists() else []

    def run_raw(self, stdin, env=None, args=None):
        run = subprocess.run([sys.executable, str(HOOK)] + (args or []), input=stdin.encode("utf-8"),
                             capture_output=True, env=env or self.env, timeout=30)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(run.stderr, b"")
        return run.stdout.decode("utf-8")

    def run_hook(self, payload, env=None):
        return self.run_raw(json.dumps(payload), env)

    def json_out(self, stdout):
        return json.loads(stdout) if stdout.strip() else None

    def submit(self, prompt, session_id=SID, env=None, **extra):
        return self.json_out(self.run_hook(dict({"hook_event_name": "UserPromptSubmit", "session_id": session_id,
                                                 "prompt": prompt}, **extra), env))

    def start(self, source="startup", session_id=SID, env=None, **extra):
        return self.json_out(self.run_hook(dict({"hook_event_name": "SessionStart", "source": source,
                                                 "session_id": session_id}, **extra), env))

    def switch(self, to_model, session_id=SID, env=None, **extra):
        return self.run_hook(dict({"hook_event_name": "PostModelSwitch", "session_id": session_id,
                                   "to_model": to_model, "source": "picker"}, **extra), env)

    def stop(self, model=None, session_id=SID, env=None):
        payload = {"hook_event_name": "Stop", "session_id": session_id, "stop_hook_active": False}
        return self.run_hook(dict(payload, model=model) if model else payload, env)

    def compact(self, session_id=SID, env=None, **extra):
        return self.start("compact", session_id, env, **extra)

    def precompact(self, session_id=SID, env=None, trigger="manual"):
        return self.run_hook({"hook_event_name": "PreCompact", "session_id": session_id, "trigger": trigger,
                              "custom_instructions": None}, env)

    def context(self, out):
        if out is None:
            return None
        return out.get("hookSpecificOutput", {}).get("additionalContext")

    def visible(self, out):
        if out is None:
            return None
        return out.get("reason") if out.get("decision") == "block" else out.get("systemMessage")

    def assert_blocked(self, out):
        self.assertIsNotNone(out)
        self.assertEqual(out.get("decision"), "block")
        self.assertTrue(out["hookSpecificOutput"]["suppressOriginalPrompt"])
        self.assertNotIn("additionalContext", out["hookSpecificOutput"])

    def assert_accepted(self, out):
        self.assertIsNotNone(out)
        self.assertNotIn("decision", out)
        self.assertEqual(out["hookSpecificOutput"]["hookEventName"], "UserPromptSubmit")

    def files_under(self, *roots):
        found = {}
        for root in roots:
            for path in sorted(Path(root).rglob("*")) if Path(root).exists() else []:
                found[str(path)] = path.read_bytes() if path.is_file() else None
        return found
