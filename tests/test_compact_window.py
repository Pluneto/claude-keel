import json
import subprocess
import sys
import unittest

from compact_support import HOOK, SID, HookCase, usage_line

RUN_WITH_MANAGED = """import runpy, sys
from pathlib import Path
module = runpy.run_path(sys.argv[1], run_name="keel_compact")
module["main"].__globals__["MANAGED_DIR"] = Path(sys.argv[2])
sys.stdout.write(module["main"]([sys.argv[1], "Stop"]))
"""


class WindowCase(HookCase):
    def write_json(self, path, data):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data), encoding="utf-8")

    def nudges(self, tokens, model, version, env):
        marker = self.fallback.with_suffix(".nudged")
        if marker.exists():
            marker.unlink()
        code, out = self.stop(lines=[usage_line(tokens, model=model, version=version)], env=env)
        self.assertEqual(code, 0)
        return bool(out)

    def assertThreshold(self, expected, model="claude-opus-5-5", version="2.1.334", env=None):
        env = dict(env or {})
        self.assertFalse(self.nudges(expected - 1, model, version, env), f"nudged at {expected - 1}")
        self.assertTrue(self.nudges(expected, model, version, env), f"no nudge at {expected}")


class DefaultWindowTests(WindowCase):
    def test_a_200k_model_nudges_at_150k_before_auto_compact(self):
        for model in ("claude-sonnet-4-5", "claude-sonnet-4-5-20250929", "claude-opus-4-6", "claude-haiku-4-5",
                      "claude-3-7-sonnet-20250219", "us.anthropic.claude-sonnet-4-5-20250929-v1:0"):
            with self.subTest(model=model):
                self.assertThreshold(150000, model=model)

    def test_a_native_1m_model_on_auto_nudges_at_300k(self):
        for model in ("claude-opus-5-5", "claude-sonnet-5", "claude-fable-5-2", "claude-haiku-5-5",
                      "claude-opus-4-7", "claude-opus-4-8", ""):
            with self.subTest(model=model):
                self.assertThreshold(300000, model=model)

    def test_before_claude_code_2_1_334_a_native_1m_model_compacts_at_1m(self):
        self.assertThreshold(750000, version="2.1.300")

    def test_disable_1m_context_holds_a_native_1m_model_at_200k(self):
        self.assertThreshold(150000, env={"CLAUDE_CODE_DISABLE_1M_CONTEXT": "1"})

    def test_an_unknown_gateway_model_uses_the_assumed_window(self):
        self.assertThreshold(750000, model="my-gateway-model")
        self.assertThreshold(225000, model="my-gateway-model", env={"CLAUDE_CODE_MAX_CONTEXT_TOKENS": "300000"})

    def test_autocompact_percentage_override_applies_to_the_window_it_sets(self):
        self.assertThreshold(375000, env={"CLAUDE_AUTOCOMPACT_PCT_OVERRIDE": "50"})
        self.assertThreshold(750000, env={"CLAUDE_AUTOCOMPACT_PCT_OVERRIDE": "100"})
        self.assertThreshold(300000, env={"CLAUDE_AUTOCOMPACT_PCT_OVERRIDE": "junk"})
        self.assertThreshold(150000, env={"CLAUDE_AUTOCOMPACT_PCT_OVERRIDE": "50", "CLAUDE_CODE_REMOTE": "true"})
        self.assertThreshold(75000, model="claude-sonnet-4-5", env={"CLAUDE_AUTOCOMPACT_PCT_OVERRIDE": "50"})
        self.assertThreshold(150000, env={"CLAUDE_AUTOCOMPACT_PCT_OVERRIDE": "50",
                                          "CLAUDE_CODE_AUTO_COMPACT_WINDOW": "400000"})


class EnvWindowTests(WindowCase):
    def test_auto_compact_window_env_nudges_before_auto_compact(self):
        env = {"CLAUDE_CODE_AUTO_COMPACT_WINDOW": "200000"}
        self.assertThreshold(150000, env=env)
        self.assertThreshold(150000, model="claude-sonnet-4-5", env=env)

    def test_env_values_follow_the_documented_forms(self):
        cases = {"200k": 150000, "1M": 750000, "350000": 262500, "200": 60000, "5000000": 750000,
                 "junk": 300000, "": 300000}
        for value, expected in cases.items():
            with self.subTest(value=value):
                self.assertThreshold(expected, env={"CLAUDE_CODE_AUTO_COMPACT_WINDOW": value})

    def test_the_window_is_capped_at_the_models_context(self):
        self.assertThreshold(150000, model="claude-sonnet-4-5", env={"CLAUDE_CODE_AUTO_COMPACT_WINDOW": "500000"})

    def test_a_small_window_still_nudges_before_auto_compact(self):
        self.assertThreshold(60000, env={"CLAUDE_CODE_AUTO_COMPACT_WINDOW": "100000"})

    def test_nudge_tokens_always_wins(self):
        env = {"CLAUDE_CODE_AUTO_COMPACT_WINDOW": "200000", "CLAUDE_PLUGIN_OPTION_NUDGE_TOKENS": "30000"}
        self.assertThreshold(30000, env=env)


class NudgeTokensZeroTests(WindowCase):
    WINDOWS = (
        ("claude-opus-5-5", "2.1.334", {}, 300000),
        ("claude-sonnet-4-5", "2.1.334", {}, 150000),
        ("claude-opus-5-5", "2.1.300", {}, 750000),
        ("my-gateway-model", "2.1.334", {}, 750000),
        ("claude-opus-5-5", "2.1.334", {"CLAUDE_CODE_DISABLE_1M_CONTEXT": "1"}, 150000),
        ("claude-opus-5-5", "2.1.334", {"CLAUDE_CODE_AUTO_COMPACT_WINDOW": "200000"}, 150000),
        ("claude-opus-5-5", "2.1.334", {"CLAUDE_CODE_AUTO_COMPACT_WINDOW": "100000"}, 60000),
        ("claude-opus-5-5", "2.1.334", {"CLAUDE_AUTOCOMPACT_PCT_OVERRIDE": "50"}, 375000),
    )

    def test_zero_gives_the_same_threshold_as_an_unset_option(self):
        for model, version, env, expected in self.WINDOWS:
            for value in (None, "0", "0.0", ""):
                with self.subTest(model=model, version=version, env=env, nudge_tokens=value):
                    case_env = dict(env)
                    if value is not None:
                        case_env["CLAUDE_PLUGIN_OPTION_NUDGE_TOKENS"] = value
                    self.assertThreshold(expected, model=model, version=version, env=case_env)


class FamilyPointTests(WindowCase):
    BY_MODEL = "CLAUDE_PLUGIN_OPTION_NUDGE_TOKENS_BY_MODEL"
    ALL = "CLAUDE_PLUGIN_OPTION_NUDGE_TOKENS"
    SMALL_WINDOW = {"CLAUDE_CODE_AUTO_COMPACT_WINDOW": "200000"}

    def message(self, entries, tokens=990000):
        self.fallback.with_suffix(".nudged").unlink(missing_ok=True)
        return self.decision(self.stop(tokens, env={self.BY_MODEL: entries}))["systemMessage"]

    def test_the_familys_entry_sets_the_point_and_the_status_lines_tick(self):
        self.assertThreshold(300000, env=dict(self.SMALL_WINDOW, **{self.BY_MODEL: "opus=300000"}))
        self.assertEqual((self.config / "live-state" / f"{SID}.nudge-at").read_text().strip(), "300000")

    def test_another_family_keeps_nudge_tokens_or_the_default_rule(self):
        env = {self.BY_MODEL: "opus=250000 fable=200000"}
        for model in ("claude-sonnet-5", "my-gateway-model", ""):
            with self.subTest(model=model):
                self.assertThreshold(30000, model=model, env=dict(env, **{self.ALL: "30000"}))
        self.assertThreshold(300000, model="claude-sonnet-5", env=env)
        self.assertThreshold(200000, model="claude-fable-5-2", env=env)

    def test_an_entry_above_the_window_is_used_unchanged(self):
        self.assertThreshold(500000, model="claude-opus-4-6", env={self.BY_MODEL: "opus=500000"})

    def test_the_familys_entry_beats_nudge_tokens(self):
        self.assertThreshold(80000, env={self.BY_MODEL: "opus=80000", self.ALL: "30000"})

    def test_a_bad_entry_is_skipped_and_named_in_the_nudge(self):
        entries = "opus=abc claude-opus-5-6=1 opus=80000 =5"
        self.assertThreshold(80000, env={self.BY_MODEL: entries})
        message = self.message(entries)
        self.assertIn("nudge_tokens_by_model: opus=abc, claude-opus-5-6=1, =5.", message)
        self.assertIn("family=tokens, such as opus=300000", message)
        self.assertNotIn("opus=80000", message)

    def test_each_kind_of_bad_entry_applies_nothing(self):
        for bad in ("opus", "opus=", "opus=0", "opus=-5", "opus=1.5", "opus=300k", "Opus=5000", "opus=5000=1", "0,",
                    "opus=1234567890", "opus=" + "9" * 5000):
            with self.subTest(bad=bad):
                self.assertThreshold(300000, env={self.BY_MODEL: bad})
                self.assertIn(f"nudge_tokens_by_model: {bad}.", self.message(bad))

    def test_zero_alone_or_empty_means_no_entries_and_no_report(self):
        for value in ("0", "  0 ", "", "  "):
            with self.subTest(value=value):
                self.assertThreshold(300000, env={self.BY_MODEL: value})
                self.assertThreshold(30000, env={self.BY_MODEL: value, self.ALL: "30000"})
                self.assertNotIn("nudge_tokens_by_model", self.message(value))

    def test_the_last_valid_entry_of_a_family_wins(self):
        self.assertThreshold(80000, env={self.BY_MODEL: "opus=50000 opus=80000 opus=abc"})
        self.assertNotIn("nudge_tokens_by_model", self.message("opus=50000 opus=80000"))


class SettingsWindowTests(WindowCase):
    def setUp(self):
        super().setUp()
        self.user = self.config / "settings.json"
        self.project = self.repo / ".claude" / "settings.json"
        self.local = self.repo / ".claude" / "settings.local.json"

    def test_a_per_model_window_nudges_before_auto_compact(self):
        self.write_json(self.user, {"modelSettings": {"claude-sonnet-5": {"autoCompactWindow": 300000}}})
        self.assertThreshold(225000, model="claude-sonnet-5")
        self.assertThreshold(225000, model="claude-sonnet-5-20261001")
        self.assertThreshold(300000, model="claude-opus-5-5")

    def test_the_top_level_window_applies_to_every_model(self):
        self.write_json(self.user, {"autoCompactWindow": 250000})
        self.assertThreshold(187500)
        self.assertThreshold(150000, model="claude-sonnet-4-5")

    def test_a_per_model_window_beats_the_top_level_one_in_the_same_file(self):
        self.write_json(self.user, {"autoCompactWindow": 250000,
                                    "modelSettings": {"claude-opus-5-5": {"autoCompactWindow": 600000}}})
        self.assertThreshold(450000)

    def test_auto_means_the_models_default(self):
        self.write_json(self.user, {"autoCompactWindow": 250000,
                                    "modelSettings": {"claude-opus-5-5": {"autoCompactWindow": "auto"}}})
        self.assertThreshold(300000)

    def test_local_beats_project_beats_user(self):
        self.write_json(self.user, {"autoCompactWindow": 250000})
        self.write_json(self.project, {"autoCompactWindow": 600000})
        self.assertThreshold(450000)
        self.write_json(self.local, {"modelSettings": {"claude-opus-5-5": {"autoCompactWindow": 800000}}})
        self.assertThreshold(600000)

    def test_the_project_folder_comes_from_claude_project_dir(self):
        other = self.base / "elsewhere"
        self.write_json(other / ".claude" / "settings.json", {"autoCompactWindow": 600000})
        self.assertThreshold(450000, env={"CLAUDE_PROJECT_DIR": str(other)})

    def test_settings_in_claude_config_dir(self):
        other = self.base / "cfg"
        self.write_json(other / "settings.json", {"autoCompactWindow": 600000})
        self.write_json(self.user, {"autoCompactWindow": 250000})
        self.fallback = other / "live-state" / self.fallback.name
        self.assertThreshold(450000, env={"CLAUDE_CONFIG_DIR": str(other)})

    def test_env_beats_settings(self):
        self.write_json(self.user, {"autoCompactWindow": 600000})
        self.assertThreshold(150000, env={"CLAUDE_CODE_AUTO_COMPACT_WINDOW": "200000"})

    def test_broken_or_odd_settings_are_ignored(self):
        self.user.parent.mkdir(parents=True, exist_ok=True)
        self.user.write_text("{broken", encoding="utf-8")
        self.assertThreshold(300000)
        for value in ("junk", 5000, True, None, [1], {"a": 1}):
            with self.subTest(value=value):
                self.write_json(self.user, {"autoCompactWindow": value})
                self.assertThreshold(300000)
        self.write_json(self.user, {"modelSettings": "junk", "autoCompactWindow": 600000})
        self.assertThreshold(450000)

    def managed_nudges(self, managed, tokens):
        marker = self.fallback.with_suffix(".nudged")
        if marker.exists():
            marker.unlink()
        run = subprocess.run([sys.executable, "-c", RUN_WITH_MANAGED, str(HOOK), str(managed)],
                             input=json.dumps(self.stop_payload(tokens)), capture_output=True, text=True,
                             env=self.env)
        return bool(run.stdout)

    def assertManagedThreshold(self, managed, expected):
        self.assertFalse(self.managed_nudges(managed, expected - 1), f"nudged at {expected - 1}")
        self.assertTrue(self.managed_nudges(managed, expected), f"no nudge at {expected}")

    def test_a_managed_settings_file_beats_the_rest(self):
        managed = self.base / "managed"
        self.write_json(managed / "managed-settings.json", {"autoCompactWindow": 200000})
        self.write_json(self.local, {"autoCompactWindow": 600000})
        self.assertManagedThreshold(managed, 150000)

    def test_managed_drop_ins_merge_after_the_managed_file_in_name_order(self):
        managed = self.base / "managed"
        drop_ins = managed / "managed-settings.d"
        self.write_json(self.local, {"autoCompactWindow": 600000})
        self.write_json(managed / "managed-settings.json", {"autoCompactWindow": 800000})
        self.write_json(drop_ins / "20-window.json", {"autoCompactWindow": 200000})
        self.write_json(drop_ins / "10-window.json", {"autoCompactWindow": 1000000})
        self.write_json(drop_ins / ".30-hidden.json", {"autoCompactWindow": 900000})
        (drop_ins / "40-notes.txt").write_text('{"autoCompactWindow": 900000}', encoding="utf-8")
        self.assertManagedThreshold(managed, 150000)
        self.write_json(drop_ins / "50-model.json", {"modelSettings": {"claude-opus-5-5": {"autoCompactWindow": 400000}}})
        self.write_json(drop_ins / "60-model.json", {"modelSettings": {"claude-opus-5-5": {"effortLevel": "high"}}})
        self.assertManagedThreshold(managed, 300000)
        (drop_ins / "70-broken.json").write_text("{broken", encoding="utf-8")
        self.assertManagedThreshold(managed, 300000)


class LaunchFlagTests(WindowCase):
    def launch(self, *args):
        process = subprocess.Popen(["/bin/sh", "-c", "sleep 30; exit 0", "claude", *args])
        self.addCleanup(process.wait)
        self.addCleanup(process.kill)
        return {"CLAUDE_PID": str(process.pid)}

    def test_the_autocompact_flag_of_the_claude_process_counts(self):
        self.assertThreshold(187500, env=self.launch("--autocompact", "250k"))
        self.assertThreshold(450000, env=self.launch("--model", "opus", "--autocompact=600000"))
        self.assertThreshold(150000, env=self.launch("--autocompact", "200"))

    def test_the_flag_beats_settings_and_the_env_beats_the_flag(self):
        self.write_json(self.config / "settings.json", {"autoCompactWindow": 600000})
        flag = self.launch("--autocompact", "250k")
        self.assertThreshold(187500, env=flag)
        self.assertThreshold(150000, env=dict(flag, CLAUDE_CODE_AUTO_COMPACT_WINDOW="200000"))

    def test_auto_or_a_missing_process_means_no_flag(self):
        self.assertThreshold(300000, env=self.launch("--autocompact", "auto"))
        self.assertThreshold(300000, env=self.launch("--", "--autocompact", "600000"))
        self.assertThreshold(300000, env={"CLAUDE_PID": "999999999"})
        self.assertThreshold(300000, env={"CLAUDE_PID": "junk"})


if __name__ == "__main__":
    unittest.main()
