import ast
import json
import re
import unittest

from pin_support import HOOK, ROOT
from test_pin_parse import pin

PLUGIN = ROOT / "plugins" / "keel"
HOOKS_JSON = PLUGIN / "hooks" / "hooks.json"
STARTER = PLUGIN / "pins" / "instructions.md"
EXAMPLES = PLUGIN / "examples" / "pins"
COMMAND = 'python3 "${CLAUDE_PLUGIN_ROOT}/hooks/pin.py" || true'
PERSONAL = re.compile(r"/(home|Users|root)/|~/|[\w.-]+@[\w-]+\.|\b[0-9a-f]{8}-[0-9a-f]{4}-", re.I)


def shipped_pins():
    return [STARTER] + sorted(EXAMPLES.glob("*"))


class HooksJson(unittest.TestCase):
    def test_the_pin_hook_runs_on_prompt_session_start_and_pre_compact(self):
        hooks = json.loads(HOOKS_JSON.read_text(encoding="utf-8"))["hooks"]
        for event in ("UserPromptSubmit", "SessionStart", "PreCompact"):
            with self.subTest(event=event):
                commands = [h for group in hooks[event] for h in group["hooks"] if h.get("command") == COMMAND]
                self.assertEqual(len(commands), 1)
                self.assertEqual(commands[0]["type"], "command")
                self.assertLessEqual(commands[0]["timeout"], 30)
        session_start = [g for g in hooks["SessionStart"] if any(h.get("command") == COMMAND for h in g["hooks"])]
        self.assertNotIn("matcher", session_start[0])


class ShippedPins(unittest.TestCase):
    def test_there_is_a_starter_pin_and_a_few_examples(self):
        self.assertTrue(STARTER.is_file())
        self.assertGreaterEqual(len(list(EXAMPLES.glob("*.md"))), 2)

    def test_every_shipped_pin_has_a_valid_name_and_fits_the_budget(self):
        for path in shipped_pins():
            with self.subTest(pin=path.name):
                self.assertEqual(path.suffix, ".md")
                self.assertTrue(pin.valid_name(path.stem))
                text = path.read_bytes().decode("utf-8")
                self.assertTrue(text.endswith("\n"))
                self.assertLess(pin.utf16_units(text), 2000)

    def test_no_shipped_pin_holds_a_pin_line_or_personal_content(self):
        for path in shipped_pins():
            with self.subTest(pin=path.name):
                text = path.read_text(encoding="utf-8")
                self.assertEqual(pin.parse(text)[0], [])
                self.assertIsNone(PERSONAL.search(text))


class HookSource(unittest.TestCase):
    def test_the_hook_parses_as_python_3_9(self):
        for path in (HOOK, HOOK.parent / "model_family.py"):
            ast.parse(path.read_text(encoding="utf-8"), feature_version=(3, 9))

    def test_the_hook_has_no_comments_or_docstrings(self):
        self.assertEqual(HOOK.read_text(encoding="utf-8").splitlines()[0], "#!/usr/bin/env python3")
        for path in (HOOK, HOOK.parent / "model_family.py"):
            lines = path.read_text(encoding="utf-8").splitlines()
            self.assertEqual([n for n, line in enumerate(lines[1:], 2) if line.lstrip().startswith("#")], [])
            self.assertNotIn('"""', "\n".join(lines))
