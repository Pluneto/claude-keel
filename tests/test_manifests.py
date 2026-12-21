import json
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MARKETPLACE = os.path.join(ROOT, ".claude-plugin", "marketplace.json")
PLUGIN_DIR = os.path.join(ROOT, "plugins", "keel")
PLUGIN = os.path.join(PLUGIN_DIR, ".claude-plugin", "plugin.json")
HOOKS = os.path.join(PLUGIN_DIR, "hooks", "hooks.json")
SKILLS = os.path.join(PLUGIN_DIR, "skills")
CHANGELOG = os.path.join(ROOT, "CHANGELOG.md")

SWITCHES = ("statusline", "compaction", "pins")


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


class MarketplaceTest(unittest.TestCase):
    def setUp(self):
        self.data = load(MARKETPLACE)

    def test_name_and_owner(self):
        self.assertEqual(self.data["name"], "keel")
        self.assertTrue(self.data["owner"]["name"])

    def test_one_plugin_keel_from_plugins_keel(self):
        plugins = self.data["plugins"]
        self.assertEqual(len(plugins), 1)
        self.assertEqual(plugins[0]["name"], "keel")
        self.assertEqual(plugins[0]["source"], "./plugins/keel")

    def test_source_path_exists_inside_repo(self):
        source = self.data["plugins"][0]["source"]
        path = os.path.realpath(os.path.join(ROOT, source))
        self.assertTrue(path.startswith(os.path.realpath(ROOT) + os.sep))
        self.assertTrue(os.path.isdir(path))
        self.assertTrue(os.path.isfile(os.path.join(path, ".claude-plugin", "plugin.json")))


class PluginTest(unittest.TestCase):
    def setUp(self):
        self.data = load(PLUGIN)
        self.config = self.data["userConfig"]

    def test_name_and_semver_version(self):
        self.assertEqual(self.data["name"], "keel")
        self.assertRegex(self.data["version"], r"^\d+\.\d+\.\d+$")

    def test_changelog_has_entry_for_version(self):
        with open(CHANGELOG, encoding="utf-8") as f:
            text = f.read()
        self.assertRegex(text, r"(?m)^## " + re.escape(self.data["version"]) + r"\b")

    def test_exactly_the_five_options(self):
        self.assertEqual(set(self.config), set(SWITCHES) | {"nudge_tokens", "nudge_tokens_by_model"})

    def test_switches_are_booleans_on_by_default(self):
        for key in SWITCHES:
            with self.subTest(key=key):
                option = self.config[key]
                self.assertEqual(option["type"], "boolean")
                self.assertIs(option["default"], True)

    def test_nudge_tokens_is_an_optional_number(self):
        option = self.config["nudge_tokens"]
        self.assertEqual(option["type"], "number")
        self.assertNotIn("default", option)
        self.assertFalse(option.get("required", False))

    def test_nudge_tokens_description_names_both_default_rules(self):
        description = self.config["nudge_tokens"]["description"]
        self.assertIn("75% of the auto-compact window", description)
        self.assertIn("40K tokens before it", description)
        self.assertIn("whichever comes first", description)

    def test_nudge_tokens_description_says_zero_is_the_way_back(self):
        self.assertTrue(self.config["nudge_tokens"]["description"].startswith("0 or empty: "))

    def test_nudge_tokens_by_model_is_an_optional_string_with_zero_as_the_way_back(self):
        option = self.config["nudge_tokens_by_model"]
        self.assertEqual(option["type"], "string")
        self.assertNotIn("default", option)
        self.assertFalse(option.get("required", False))
        self.assertIn("opus=300000", option["description"])
        self.assertIn("0 alone: no entries", option["description"])

    def test_options_have_a_title_and_description(self):
        for key, option in self.config.items():
            with self.subTest(key=key):
                self.assertTrue(option["title"])
                self.assertTrue(option["description"])
                self.assertFalse(option.get("sensitive", False))


class HooksTest(unittest.TestCase):
    def test_a_prompt_runs_the_compaction_hook_and_the_pin_hook(self):
        hooks = [hook for entry in load(HOOKS)["hooks"]["UserPromptSubmit"] for hook in entry["hooks"]]
        self.assertEqual(hooks, [
            {"type": "command", "command": 'python3 "${CLAUDE_PLUGIN_ROOT}/hooks/compact.py" UserPromptSubmit || true',
             "timeout": 10},
            {"type": "command", "command": 'python3 "${CLAUDE_PLUGIN_ROOT}/hooks/pin.py" || true', "timeout": 10}])

    def test_a_turns_end_and_a_model_switch_run_the_pin_hook_too(self):
        hooks = {event: [hook for entry in load(HOOKS)["hooks"][event] for hook in entry["hooks"]]
                 for event in ("Stop", "PostModelSwitch")}
        pin = {"type": "command", "command": 'python3 "${CLAUDE_PLUGIN_ROOT}/hooks/pin.py" || true', "timeout": 10}
        self.assertEqual(hooks["Stop"], [
            {"type": "command", "command": 'python3 "${CLAUDE_PLUGIN_ROOT}/hooks/compact.py" Stop || true',
             "timeout": 10}, pin])
        self.assertEqual(hooks["PostModelSwitch"], [pin])


class SkillsTest(unittest.TestCase):
    def read(self, name):
        with open(os.path.join(SKILLS, name, "SKILL.md"), encoding="utf-8") as f:
            _, front, body = f.read().split("---\n", 2)
        return dict(line.split(": ", 1) for line in front.splitlines()), body

    def test_only_the_user_runs_the_skills_and_each_has_a_menu_description(self):
        self.assertEqual(sorted(os.listdir(SKILLS)), ["compact", "remove", "setup"])
        for name in os.listdir(SKILLS):
            with self.subTest(name):
                front, _ = self.read(name)
                self.assertTrue(front["description"])
                self.assertNotIn(": ", front["description"], "an unquoted ': ' breaks the YAML value")
                self.assertEqual(front["disable-model-invocation"], "true")

    def test_the_compact_skill_takes_a_focus_and_runs_no_command(self):
        front, body = self.read("compact")
        self.assertEqual(front["argument-hint"], '"[focus]"')
        self.assertNotIn("allowed-tools", front)
        self.assertNotIn("!`", body)
        self.assertIn("`keel's answer to /keel:compact:`", body)


if __name__ == "__main__":
    unittest.main()
