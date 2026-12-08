import os
import unittest

from compact_support import OTHER_SID, SID, usage_line
from test_compact_window import WindowCase


class RecordedWindowTests(WindowCase):
    def setUp(self):
        super().setUp()
        self.live = self.config / "live-state"
        self.window = self.live / f"{SID}.window"
        self.nudge_at = self.live / f"{SID}.nudge-at"

    def record(self, text, sid=SID):
        self.live.mkdir(parents=True, exist_ok=True)
        (self.live / f"{sid}.window").write_text(text, encoding="utf-8")

    def recorded_point(self):
        return self.nudge_at.read_text(encoding="utf-8") if self.nudge_at.exists() else None

    def test_the_recorded_window_beats_every_estimate(self):
        self.record("100000 claude-opus-5-5\n")
        self.assertThreshold(60000)
        self.write_json(self.config / "settings.json", {"autoCompactWindow": 600000})
        self.assertThreshold(60000, env={"CLAUDE_CODE_AUTO_COMPACT_WINDOW": "800000"})
        self.record("400000 claude-opus-5-5")
        self.assertThreshold(300000, version="2.1.300")

    def test_nudge_tokens_beats_the_recorded_window(self):
        self.record("100000 claude-opus-5-5")
        self.assertThreshold(30000, env={"CLAUDE_PLUGIN_OPTION_NUDGE_TOKENS": "30000"})

    def test_the_percentage_override_still_applies_on_top_of_the_recorded_window(self):
        self.record("400000 claude-opus-5-5")
        self.assertThreshold(150000, env={"CLAUDE_AUTOCOMPACT_PCT_OVERRIDE": "50"})

    def test_a_window_recorded_for_another_model_is_ignored(self):
        self.record("100000 claude-sonnet-5-5")
        self.assertThreshold(300000)

    def test_model_spellings_compare_by_their_canonical_name(self):
        self.record("100000 claude-opus-5-5[1m]")
        self.assertThreshold(60000)
        self.record("100000 claude-opus-5-5")
        self.assertThreshold(60000, model="claude-opus-5-5-20261001")

    def test_a_gateway_model_id_matches_exactly(self):
        env = {"CLAUDE_CODE_MAX_CONTEXT_TOKENS": "400000"}
        self.record("200000 my-gateway-model")
        self.assertThreshold(150000, model="my-gateway-model", env=env)
        self.record("200000 other-gateway-model")
        self.assertThreshold(300000, model="my-gateway-model", env=env)

    def test_a_bad_recording_falls_back_to_the_estimate(self):
        for text in ("abc claude-opus-5-5", "50000 claude-opus-5-5", "2000000 claude-opus-5-5", "100000",
                     "", "100000 claude-opus-5-5 extra", "1e5 claude-opus-5-5", "-100000 claude-opus-5-5",
                     "1" * 5000 + " claude-opus-5-5"):
            with self.subTest(text=text):
                self.record(text)
                self.assertThreshold(300000)

    def test_another_sessions_recording_is_not_read(self):
        self.record("100000 claude-opus-5-5", sid=OTHER_SID)
        self.assertThreshold(300000)

    def test_a_folder_in_place_of_the_recording_falls_back(self):
        self.window.mkdir(parents=True)
        self.assertThreshold(300000)


class NudgePointTests(WindowCase):
    def setUp(self):
        super().setUp()
        self.live = self.config / "live-state"
        self.nudge_at = self.live / f"{SID}.nudge-at"

    def point(self):
        return self.nudge_at.read_text(encoding="utf-8").strip() if self.nudge_at.exists() else None

    def test_every_stop_records_the_point_it_nudges_at(self):
        self.stop(tokens=1000)
        self.assertEqual(self.point(), "300000")
        self.assertFalse(self.nudges(299999, "claude-opus-5-5", "2.1.334", {}))
        self.assertEqual(self.point(), "300000")
        self.assertTrue(self.nudges(300000, "claude-opus-5-5", "2.1.334", {}))
        self.assertEqual(self.point(), "300000")

    def test_the_point_follows_the_window_and_the_option(self):
        self.live.mkdir(parents=True)
        (self.live / f"{SID}.window").write_text("100000 claude-opus-5-5", encoding="utf-8")
        self.stop(tokens=1000)
        self.assertEqual(self.point(), "60000")
        self.stop(tokens=1000, env={"CLAUDE_PLUGIN_OPTION_NUDGE_TOKENS": "30000"})
        self.assertEqual(self.point(), "30000")

    def test_below_sixty_thousand_tokens_the_point_is_still_the_full_rule(self):
        self.stop(tokens=10, lines=None, env={"CLAUDE_CODE_AUTO_COMPACT_WINDOW": "200000"})
        self.assertEqual(self.point(), "150000")

    def test_a_small_gateway_context_never_nudges_below_sixty_thousand(self):
        self.stop(lines=[usage_line(1000, model="my-gateway-model")], env={"CLAUDE_CODE_MAX_CONTEXT_TOKENS": "32000"})
        self.assertEqual(self.point(), "60000")
        self.assertThreshold(60000, model="my-gateway-model", env={"CLAUDE_CODE_MAX_CONTEXT_TOKENS": "32000"})

    def test_an_unchanged_point_is_not_rewritten(self):
        self.stop(tokens=1000)
        os.utime(self.nudge_at, (1000, 1000))
        self.stop(tokens=2000)
        self.assertEqual(self.nudge_at.stat().st_mtime, 1000)

    def test_a_failed_write_leaves_the_nudge_decision_unchanged(self):
        self.nudge_at.mkdir(parents=True)
        self.assertThreshold(300000)

    def test_compaction_off_removes_the_point(self):
        self.stop(tokens=1000)
        self.assertEqual(self.point(), "300000")
        self.assertSilent(self.stop(tokens=400000, env={"CLAUDE_PLUGIN_OPTION_COMPACTION": "false"}))
        self.assertIsNone(self.point())

    def test_no_point_without_usage_in_the_transcript(self):
        self.stop(lines=['{"type": "user"}'])
        self.assertIsNone(self.point())

    def test_a_subagent_stop_records_nothing(self):
        self.stop(tokens=1000, agent_id="agent-1")
        self.assertIsNone(self.point())

    def test_the_point_goes_to_the_config_folder_also_with_a_repository_live_state(self):
        from compact_support import live_state_dir, write_state
        write_state(live_state_dir(self.repo), SID, "Resume: no\n", "none")
        self.stop(tokens=1000)
        self.assertEqual(self.point(), "300000")


if __name__ == "__main__":
    unittest.main()
