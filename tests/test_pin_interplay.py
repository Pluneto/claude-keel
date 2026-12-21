import json
import subprocess
import sys

from compact_support import SID, HookCase, live_state_dir, write_state
from pin_support import HOOK as PIN_HOOK

REVIEW = "REVIEW-PAYLOAD check every branch"
INSTRUCTIONS = "INSTRUCTIONS-PAYLOAD keep it simple"
OFF = {"CLAUDE_PLUGIN_OPTION_PINS": "false"}


class BothHooks(HookCase):
    def setUp(self):
        super().setUp()
        self.env["CLAUDE_PLUGIN_DATA"] = str(self.base / "plugin-data")
        pins = self.config / "keel" / "pins"
        pins.mkdir(parents=True)
        (pins / "review.md").write_text(REVIEW, encoding="utf-8")
        (pins / "instructions.md").write_text(INSTRUCTIONS, encoding="utf-8")
        (self.config / "keel" / "defaults").write_text("instructions\n", encoding="utf-8")
        write_state(live_state_dir(self.repo), SID, "Resume: no\nFact: build the parser next\n", "none")

    def pin(self, payload, env=None):
        full = dict(self.env, **(env or {}))
        run = subprocess.run([sys.executable, str(PIN_HOOK)], input=json.dumps(payload), capture_output=True,
                             text=True, env=full, cwd=str(self.base))
        self.assertEqual(run.returncode, 0)
        return run.stdout

    def prompt(self, text):
        return self.pin(self.payload("UserPromptSubmit", prompt=text))

    def both(self, payload, event, env=None):
        code, compact_out = self.run_hook(payload, event, env=env)
        self.assertEqual(code, 0)
        return compact_out, self.pin(payload, env)

    def revoke_review(self):
        self.pin(self.payload("SessionStart", source="startup"))
        self.prompt("#pin review\nwork on the parser")
        self.prompt("#unpin review\nkeep going")

    def test_one_pre_compact_gives_rules_that_agree_and_hold_no_revoked_pin_text(self):
        self.revoke_review()
        compact_out, pin_out = self.both(self.payload("PreCompact", trigger="manual", custom_instructions=None),
                                         "PreCompact")
        for text in (compact_out, pin_out):
            self.assertNotIn("REVIEW-PAYLOAD", text)
            self.assertNotIn("check every branch", text)
        self.assertIn("rules the user gave in chat that are not pinned", compact_out)
        self.assertIn("Leave out pinned instructions", compact_out)
        self.assertIn("switched these pins off in this session: pin review", pin_out)
        self.assertIn("leave their text out of the summary", pin_out)

    def test_one_session_start_after_compaction_brings_back_live_state_and_active_pins_only(self):
        self.revoke_review()
        compact_out, pin_out = self.both(self.payload("SessionStart", source="compact"), "SessionStart")
        live = json.loads(compact_out)["hookSpecificOutput"]["additionalContext"]
        pins = json.loads(pin_out)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("Fact: build the parser next", live)
        self.assertIn("INSTRUCTIONS-PAYLOAD", pins)
        self.assertIn("Switched off in this session (keel): pin review", pins)
        for text in (live, pins):
            self.assertNotIn("REVIEW-PAYLOAD", text)

    def test_a_revoked_pin_copied_into_the_live_state_file_is_overruled_after_compaction(self):
        write_state(live_state_dir(self.repo), SID, "Resume: no\nRule: " + REVIEW + "\n", "none")
        self.pin(self.payload("SessionStart", source="startup"))
        self.prompt("#pin review\nwork on the parser")
        self.prompt("#unpin review")
        compact_out, pin_out = self.both(self.payload("SessionStart", source="compact"), "SessionStart")
        live = json.loads(compact_out)["hookSpecificOutput"]["additionalContext"]
        pins = json.loads(pin_out)["hookSpecificOutput"]["additionalContext"]
        self.assertIn(REVIEW, live)
        self.assertTrue(live.endswith("Pins: pinned instructions copied into this file do not count. Follow only the "
                                      "pins keel's pin hook attaches, and none it lists as switched off."))
        self.assertLessEqual(len(live), 10000)
        self.assertIn("Switched off in this session (keel): pin review", pins)
        self.assertNotIn("REVIEW-PAYLOAD", pins)

    def test_with_pins_off_the_restored_live_state_has_no_pin_note(self):
        code, out = self.run_hook(self.payload("SessionStart", source="compact"), "SessionStart", env=OFF)
        self.assertNotIn("Pins:", json.loads(out)["hookSpecificOutput"]["additionalContext"])

    def test_a_revocation_asks_to_drop_the_rules_from_the_live_state_file_too(self):
        self.prompt("#pin review\nwork")
        out = json.loads(self.prompt("#unpin review\nkeep going"))
        self.assertIn("live-state file", out["hookSpecificOutput"]["additionalContext"])

    def test_the_stop_nudge_keeps_pinned_text_out_of_the_live_state_file(self):
        reason = self.decision(self.stop())["reason"]
        self.assertIn("Leave pinned instructions out of the file", reason)

    def test_with_compaction_off_the_command_and_a_pin_from_the_prompt_before_both_reach_claude(self):
        off = {"CLAUDE_PLUGIN_OPTION_COMPACTION": "false"}
        compact_out, pin_out = self.both(self.payload("UserPromptSubmit", prompt="#pin review"), "UserPromptSubmit", off)
        self.assertEqual(compact_out, "")
        self.assertEqual(json.loads(pin_out)["decision"], "block")
        compact_out, pin_out = self.both(self.payload("UserPromptSubmit", prompt="/keel:compact"), "UserPromptSubmit", off)
        for out, needed in ((compact_out, "**Compaction helper** in the keel rows of `/config`"), (pin_out, REVIEW)):
            answer = json.loads(out)
            self.assertIn(needed, answer["hookSpecificOutput"]["additionalContext"])
            for blocking in ("decision", "continue", "suppressOriginalPrompt"):
                self.assertNotIn(blocking, answer)

    def test_with_pins_off_the_command_says_nothing_about_pins(self):
        out = self.run_hook(self.payload("UserPromptSubmit", prompt="/keel:compact"), "UserPromptSubmit", env=OFF)[1]
        self.assertIn("/compact", out)
        self.assertNotIn("pinned", out)

    def test_with_pins_off_the_compaction_rules_say_nothing_about_pins(self):
        compact_out, pin_out = self.both(self.payload("PreCompact", trigger="auto", custom_instructions=None),
                                         "PreCompact", env=OFF)
        self.assertEqual(pin_out, "")
        self.assertNotIn("pinned", compact_out)
        self.assertIn("Keep verbatim: the rules the user gave in chat, the open questions", compact_out)
        self.assertNotIn("pinned", self.decision(self.stop(env=OFF))["reason"])
