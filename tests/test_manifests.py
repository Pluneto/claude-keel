import json
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MARKETPLACE = os.path.join(ROOT, ".claude-plugin", "marketplace.json")
PLUGIN_DIR = os.path.join(ROOT, "plugins", "keel")
PLUGIN = os.path.join(PLUGIN_DIR, ".claude-plugin", "plugin.json")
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

    def test_exactly_the_four_options(self):
        self.assertEqual(set(self.config), set(SWITCHES) | {"nudge_tokens"})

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

    def test_options_have_a_title_and_description(self):
        for key, option in self.config.items():
            with self.subTest(key=key):
                self.assertTrue(option["title"])
                self.assertTrue(option["description"])
                self.assertFalse(option.get("sensitive", False))


if __name__ == "__main__":
    unittest.main()
