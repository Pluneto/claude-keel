import hashlib
import json
import os
from pathlib import Path

from pin_support import LIMIT, SID, Hook, utf16_len


class AdHocPin(Hook):
    def test_text_below_the_marker_comes_back_after_compaction_byte_for_byte(self):
        rules = "1. No code comments.\n2.  Keep   spacing, ünïcode and trailing space \n\n3. Last rule"
        self.submit(f"Please build the thing.\n#pin\n{rules}")
        injected = self.context(self.compact())
        self.assertIn("\n" + rules, injected)
        self.assertTrue(injected.endswith(rules))

    def test_crlf_line_ends_do_not_leave_a_stray_carriage_return_at_the_ends(self):
        self.submit("task\r\n#pin\r\nfirst\r\nsecond\r\n")
        self.assertTrue(self.context(self.compact()).endswith("\nfirst\r\nsecond"))

    def test_text_above_the_marker_is_not_pinned(self):
        self.submit("task text above\n#pin\nrule")
        self.assertNotIn("task text above", self.context(self.compact()))

    def test_a_marker_mid_line_pins_nothing(self):
        self.assertIsNone(self.submit("see #pin in the docs\nnot a marker"))
        self.assertIsNone(self.compact())

    def test_a_message_without_pin_lines_prints_nothing_and_writes_nothing(self):
        self.assertIsNone(self.submit("just a question"))
        self.assertFalse(self.data.exists() and any(self.data.iterdir()))

    def test_no_pins_means_no_injection_after_compaction(self):
        self.assertIsNone(self.compact())
        self.assertEqual(self.precompact(), "")

    def test_the_pinning_turn_confirms_visibly_and_tells_the_agent(self):
        out = self.submit("task\n#pin\nrule one\nrule two")
        self.assert_accepted(out)
        self.assertIn("2 lines", self.visible(out))
        self.assertIn("ad-hoc pin", self.visible(out))
        self.assertIn("2 lines", self.context(out))

    def test_a_second_pin_is_added_below_the_first(self):
        self.submit("a\n#pin\nfirst rule")
        self.submit("b\n#pin\nsecond rule")
        self.assertTrue(self.context(self.compact()).endswith("first rule\n\nsecond rule"))

    def test_unpin_clears_the_ad_hoc_pin_and_says_so(self):
        self.submit("a\n#pin\nrule")
        out = self.submit("changed my mind\n#unpin")
        self.assertIn("Cleared", self.visible(out))
        self.assertNotIn("rule", self.context(self.compact()) or "")
        self.assertEqual([p for p in self.sessions.iterdir() if p.suffix == ".txt"], [])

    def test_unpin_then_pin_in_one_message_replaces_the_pin(self):
        self.submit("a\n#pin\nold rule")
        self.submit("b\n#unpin\n#pin\nnew rule")
        injected = self.context(self.compact())
        self.assertTrue(injected.endswith("new rule"))
        self.assertNotIn("old rule", injected)

    def test_a_pin_stays_however_old(self):
        self.submit("a\n#pin\nrule")
        for path in self.sessions.iterdir():
            os.utime(path, (0, 0))
        self.assertTrue(self.context(self.compact()).endswith("rule"))

    def test_an_empty_ad_hoc_pin_says_how_to_fix_it(self):
        out = self.submit("task\n#pin")
        self.assertIn("lines below #pin", self.visible(out))
        self.assertIsNone(self.compact())


class SessionKey(Hook):
    def test_native_sub_agents_neither_capture_nor_receive_pins(self):
        self.write_pin("review", "REVIEW-TEXT")
        self.write_defaults("review")
        self.submit("a\n#pin\nrule")
        self.assertIsNone(self.submit("a\n#pin\nsub-agent rule", agent_id="agent-1"))
        self.assertIsNone(self.compact(agent_id="agent-1"))
        self.assertIsNone(self.start(agent_id="agent-1"))
        self.assertEqual(self.run_hook({"hook_event_name": "PreCompact", "session_id": SID, "agent_id": "a"}), "")
        self.assertNotIn("sub-agent rule", self.context(self.compact()))

    def test_the_session_id_is_the_only_key(self):
        self.submit("a\n#pin\nrule", session_id="session-1")
        self.assertTrue(self.context(self.compact(session_id="session-1")).endswith("rule"))
        self.assertIsNone(self.compact(session_id="session-2"))

    def test_any_session_id_gives_a_safe_file_name_inside_the_data_folder(self):
        for sid in ("../../escape", "..", "a" * 400, "сессия", "/abs/path"):
            self.submit("a\n#pin\nrule", session_id=sid)
        self.assertEqual(sorted(p.name for p in self.scratch.iterdir()), ["home", "plugin-data"])
        self.assertEqual([p.name for p in self.data.iterdir()], ["pin-sessions"])
        names = [p.name for p in self.sessions.iterdir()]
        self.assertTrue(names)
        self.assertTrue(all("/" not in n and not n.startswith(".") and len(n) < 80 for n in names))


class NeverFailsTheSession(Hook):
    def test_malformed_input_prints_nothing(self):
        for raw in ("not json", "[1, 2]", '{"hook_event_name": "UserPromptSubmit", "prompt": 5}', "", "null",
                    '{"hook_event_name": "UserPromptSubmit", "session_id": 7, "prompt": "#pins"}'):
            with self.subTest(raw=raw):
                self.assertEqual(self.run_raw(raw), "")

    def test_an_unknown_event_prints_nothing(self):
        self.assertEqual(self.run_hook({"hook_event_name": "Stop", "session_id": SID}), "")

    def test_an_unwritable_data_folder_prints_nothing(self):
        blocker = self.scratch / "file"
        blocker.write_text("")
        env = dict(self.env, CLAUDE_PLUGIN_DATA=str(blocker / "data"))
        self.assertIsNone(self.submit("a\n#pin\nrule", env=env))
        self.assertIsNone(self.compact(env=env))

    def test_input_without_a_session_id_pins_nothing(self):
        self.assertEqual(self.run_hook({"hook_event_name": "UserPromptSubmit", "prompt": "a\n#pin\nrule"}), "")
        self.assertFalse(self.data.exists())

    def test_a_missing_data_folder_variable_prints_nothing(self):
        env = {k: v for k, v in self.env.items() if k != "CLAUDE_PLUGIN_DATA"}
        self.assertIsNone(self.submit("a\n#pin\nrule", env=env))

    def test_a_corrupt_session_state_starts_over_from_the_defaults(self):
        self.write_pin("instructions", "INSTRUCTIONS-PAYLOAD")
        self.write_defaults("instructions")
        self.submit("a\n#pin\nrule")
        for path in self.sessions.glob("*.json"):
            path.write_text("{not json")
        self.assertIn("INSTRUCTIONS-PAYLOAD", self.context(self.compact()))

    def test_a_file_system_error_on_a_pin_line_is_shown_with_the_fix(self):
        self.keel.mkdir(parents=True)
        (self.keel / "pins").write_text("a file where the folder should be")
        out = self.submit("#pin save review\ntext")
        self.assert_blocked(out)
        self.assertIn("could not change the pin files (%s: " % (self.keel / "pins"), out["reason"])
        self.assertIn("writable", out["reason"])
        (self.sessions / "defaults.lock").mkdir(parents=True)
        out = self.submit("#unpin default review\ncontinue")
        self.assertIn("could not change the pin files", out["systemMessage"])

    def test_a_lone_surrogate_in_the_prompt_does_not_break_the_hook(self):
        out = self.run_raw('{"hook_event_name": "UserPromptSubmit", "session_id": "s", "prompt": "a\\n#pin\\nx\\ud800y"}')
        self.assertEqual(out, "")


class Switch(Hook):
    def test_pins_off_injects_nothing_and_changes_nothing(self):
        self.write_pin("review", "REVIEW-TEXT")
        self.write_defaults("review")
        before = self.files_under(self.config)
        off = dict(self.env, CLAUDE_PLUGIN_OPTION_PINS="false")
        self.assertIsNone(self.start(env=off))
        self.assertIsNone(self.submit("#pin save other\ntext", env=off))
        self.assertIsNone(self.submit("#pins", env=off))
        self.assertIsNone(self.submit("a\n#pin\nrule", env=off))
        self.assertIsNone(self.submit("#pin default review", env=off))
        self.assertIsNone(self.compact(env=off))
        self.assertEqual(self.precompact(env=off), "")
        self.assertEqual(self.files_under(self.config), before)
        self.assertFalse(self.data.exists())

    def test_a_missing_switch_means_on(self):
        self.write_pin("review", "REVIEW-TEXT")
        self.write_defaults("review")
        self.assertIn("REVIEW-TEXT", self.context(self.start()))
        on = dict(self.env, CLAUDE_PLUGIN_OPTION_PINS="true")
        self.assertIn("REVIEW-TEXT", self.context(self.start(session_id="s2", env=on)))


class DefaultPins(Hook):
    def setUp(self):
        super().setUp()
        self.write_pin("instructions", "INSTRUCTIONS-PAYLOAD keep it simple")
        self.write_defaults("instructions")

    def test_a_default_pin_is_present_at_startup_and_again_after_compact(self):
        self.assertIn("INSTRUCTIONS-PAYLOAD", self.context(self.start()))
        self.assertIsNone(self.submit("ordinary prompt"))
        self.assertIn("INSTRUCTIONS-PAYLOAD", self.context(self.compact()))

    def test_unpin_instructions_keeps_it_off_after_compaction_in_this_session_only(self):
        self.start()
        out = self.submit("#unpin instructions")
        self.assert_blocked(out)
        self.assertIn("off for this session", self.visible(out))
        self.assertNotIn("INSTRUCTIONS-PAYLOAD", self.precompact())
        self.assertNotIn("INSTRUCTIONS-PAYLOAD", self.context(self.compact()) or "")
        self.assertNotIn("INSTRUCTIONS-PAYLOAD", self.context(self.compact()) or "")
        self.assertIn("INSTRUCTIONS-PAYLOAD", self.context(self.start(session_id="new-session")))
        self.assertEqual(self.defaults(), ["instructions"])

    def test_text_is_read_at_injection_time(self):
        self.start()
        self.write_pin("instructions", "EDITED-TEXT")
        self.assertIn("EDITED-TEXT", self.context(self.compact()))

    def test_resume_restores_every_active_pin(self):
        self.write_pin("review", "REVIEW-PAYLOAD")
        self.start()
        self.submit("x\n#pin\nADHOC-PAYLOAD")
        self.submit("#pin review")
        injected = self.context(self.start("resume"))
        for text in ("ADHOC-PAYLOAD", "REVIEW-PAYLOAD", "INSTRUCTIONS-PAYLOAD"):
            self.assertIn(text, injected)

    def test_after_clear_only_default_pins_are_active(self):
        self.write_pin("review", "REVIEW-PAYLOAD")
        self.start()
        self.submit("x\n#pin\nADHOC-PAYLOAD")
        self.submit("#pin review")
        self.submit("#unpin instructions")
        injected = self.context(self.start("clear"))
        self.assertIn("INSTRUCTIONS-PAYLOAD", injected)
        self.assertNotIn("REVIEW-PAYLOAD", injected)
        self.assertNotIn("ADHOC-PAYLOAD", injected)
        compacted = self.context(self.compact())
        self.assertNotIn("REVIEW-PAYLOAD", compacted)
        self.assertNotIn("ADHOC-PAYLOAD", compacted)
        self.assertIn("instructions (default)", self.visible(self.submit("#pins")))

    def test_a_fork_starts_with_the_default_pins(self):
        injected = self.context(self.start("fork", session_id="forked"))
        self.assertIn("INSTRUCTIONS-PAYLOAD", injected)

    def test_startup_without_defaults_file_injects_nothing(self):
        (self.keel / "defaults").unlink()
        self.assertIsNone(self.start())

    def test_a_default_without_a_file_is_reported_with_the_fix(self):
        self.write_defaults("instructions", "gone")
        out = self.start()
        self.assertIn("INSTRUCTIONS-PAYLOAD", self.context(out))
        self.assertIn("gone", out["systemMessage"])
        self.assertIn(str(self.pins / "gone.md"), out["systemMessage"])

    def test_pins_reports_a_default_without_a_file(self):
        self.write_defaults("instructions", "gone")
        listing = self.visible(self.submit("#pins"))
        self.assertIn("Default pin gone has no file at " + str(self.pins / "gone.md"), listing)

    def test_a_first_prompt_without_a_session_start_still_gets_the_defaults(self):
        out = self.submit("ordinary prompt")
        self.assertIn("INSTRUCTIONS-PAYLOAD", self.context(out))
        self.assertIsNone(self.submit("second prompt"))

    def test_pin_default_and_unpin_default_change_new_sessions_only(self):
        self.write_pin("review", "REVIEW-PAYLOAD")
        self.start()
        out = self.submit("#pin default review")
        self.assert_blocked(out)
        self.assertIn("new session", self.visible(out))
        self.assertEqual(self.defaults(), ["instructions", "review"])
        self.assertNotIn("REVIEW-PAYLOAD", self.context(self.compact()))
        self.assertIn("REVIEW-PAYLOAD", self.context(self.start(session_id="s2")))
        out = self.submit("#unpin default instructions")
        self.assertIn("new sessions start without it", self.visible(out))
        self.assertEqual(self.defaults(), ["review"])
        self.assertIn("INSTRUCTIONS-PAYLOAD", self.context(self.compact()))
        self.assertNotIn("INSTRUCTIONS-PAYLOAD", self.context(self.start(session_id="s3")))

    def test_default_edits_report_no_change_and_unknown_names(self):
        self.assertIn("already a default", self.visible(self.submit("#pin default instructions")))
        self.assertIn("not a default", self.visible(self.submit("#unpin default review")))
        self.assertIn("No pin named", self.visible(self.submit("#pin default reviw")))
        self.assertEqual(self.defaults(), ["instructions"])

    def test_unpin_all_keeps_the_defaults_on(self):
        self.write_pin("review", "REVIEW-PAYLOAD")
        self.start()
        self.submit("x\n#pin\nADHOC")
        self.submit("#pin review")
        out = self.submit("#unpin")
        self.assertIn("Default pins stay on: instructions", self.visible(out))
        injected = self.context(self.compact())
        self.assertIn("INSTRUCTIONS-PAYLOAD", injected)
        self.assertNotIn("REVIEW-PAYLOAD", injected)
        self.assertNotIn("ADHOC", injected)

    def test_pin_again_switches_a_default_back_on(self):
        self.start()
        self.submit("#unpin instructions")
        self.assertIn("is on", self.visible(self.submit("#pin instructions")))
        self.assertIn("INSTRUCTIONS-PAYLOAD", self.context(self.compact()))


class SubagentReports(Hook):
    LINES = ("#pin\nAN-ADHOC-RULE\n#pin save evil\nEVIL-TEXT\n#pin review\n#unpin review\n#pin default review\n"
             "#unpin default instructions\n#unpin\n#pins")

    def setUp(self):
        super().setUp()
        self.write_pin("review", "REVIEW-PAYLOAD")
        self.write_pin("instructions", "INSTRUCTIONS-PAYLOAD")
        self.write_defaults("instructions")
        self.start()

    def test_pin_lines_in_a_subagent_report_get_no_answer_and_change_nothing(self):
        before = self.files_under(self.keel, self.data)
        report = '<agent-message from="worker-0a1b">\n[Subagent check-files finished]\n' + self.LINES + "\n</agent-message>"
        self.assertIsNone(self.submit(report))
        self.assertEqual(self.files_under(self.keel, self.data), before)
        self.assertNotIn("EVIL-TEXT", self.context(self.compact()))

    def test_the_same_pin_lines_typed_act(self):
        out = self.submit(self.LINES)
        self.assert_blocked(out)
        self.assertIn("Saved pin evil", out["reason"])
        self.assertIn("Pins in ", out["reason"])
        self.assertTrue((self.pins / "evil.md").exists())
        self.assertIn("review", self.defaults())
        self.assertNotIn("instructions", self.defaults())


class SessionPins(Hook):
    def setUp(self):
        super().setUp()
        self.review = self.write_pin("review", "REVIEW-PAYLOAD check every branch")
        self.write_pin("tests", "TESTS-PAYLOAD")

    def test_pins_only_message_gets_the_list_as_a_visible_reply_and_no_model_turn(self):
        out = self.submit("#pins")
        self.assert_blocked(out)
        self.assertIn("review (off)", out["reason"])
        self.assertIn("tests (off)", out["reason"])

    def test_pin_review_inside_a_normal_prompt_confirms_visibly_and_the_prompt_runs(self):
        out = self.submit("#pin review\nplease look at parse()")
        self.assert_accepted(out)
        self.assertIn("Pin review is on", out["systemMessage"])
        self.assertIn("REVIEW-PAYLOAD", self.context(out))
        self.assertIn("Pin review is on", self.context(out))

    def test_a_standalone_pin_line_delivers_the_text_with_the_next_ordinary_message(self):
        out = self.submit("#pin review")
        self.assert_blocked(out)
        self.assertNotIn("REVIEW-PAYLOAD", json.dumps(out))
        nxt = self.submit("an ordinary message")
        self.assert_accepted(nxt)
        self.assertIn("REVIEW-PAYLOAD", self.context(nxt))
        self.assertIsNone(self.submit("a third message"))

    def test_a_standalone_ad_hoc_pin_is_delivered_with_the_next_message(self):
        self.assert_blocked(self.submit("#pin\nADHOC-RULE"))
        self.assertIn("ADHOC-RULE", self.context(self.submit("go on")))

    def test_unpin_in_a_normal_message_injects_the_revocation_at_once(self):
        self.submit("#pin review\nstart")
        out = self.submit("#unpin review\ncontinue")
        self.assert_accepted(out)
        self.assertIn("review", self.context(out))
        self.assertIn("stop following", self.context(out))
        self.assertNotIn("REVIEW-PAYLOAD", self.context(out))

    def test_a_standalone_unpin_queues_the_revocation_for_the_next_message(self):
        self.submit("#pin review\nstart")
        self.assert_blocked(self.submit("#unpin review"))
        self.assertIn("stop following", self.context(self.submit("continue")))

    def test_pin_then_unpin_before_any_message_delivers_nothing(self):
        self.submit("#pin review")
        self.submit("#unpin review")
        self.assertIsNone(self.submit("continue"))

    def test_after_unpin_review_the_compaction_rules_and_reinjection_hold_none_of_its_text(self):
        self.write_pin("instructions", "INSTRUCTIONS-PAYLOAD")
        self.write_defaults("instructions")
        self.start()
        self.submit("#pin review\nwork")
        self.submit("#unpin review\nmore work")
        rules = self.precompact()
        self.assertIn("review", rules)
        self.assertIn("off", rules)
        self.assertNotIn("REVIEW-PAYLOAD", rules)
        self.assertNotIn("check every branch", rules)
        injected = self.context(self.compact())
        self.assertNotIn("REVIEW-PAYLOAD", injected)
        self.assertNotIn("check every branch", injected)
        self.assertIn("INSTRUCTIONS-PAYLOAD", injected)

    def test_compaction_rules_name_the_active_pins_without_their_text(self):
        self.submit("#pin review\nwork")
        rules = self.precompact()
        self.assertIn("review", rules)
        self.assertNotIn("REVIEW-PAYLOAD", rules)

    def test_an_unknown_name_lists_the_nearest_names(self):
        out = self.submit("#pin reviw")
        self.assert_blocked(out)
        self.assertIn("No pin named reviw", out["reason"])
        self.assertIn("Nearest: review", out["reason"])
        self.assertIn(str(self.pins), out["reason"])

    def test_an_invalid_name_says_what_a_name_may_hold(self):
        out = self.submit("#pin Review")
        self.assertIn("a-z, 0-9 and -", out["reason"])
        self.assertIn("a-z, 0-9 and -", self.visible(self.submit("#pin ../etc")))

    def test_a_usage_error_shows_the_form(self):
        self.assertIn("#pin save <name>", self.visible(self.submit("#pin save")))

    def test_pin_twice_and_unpin_twice_say_so(self):
        self.submit("#pin review")
        self.assertIn("already on", self.visible(self.submit("#pin review")))
        self.submit("#unpin review")
        self.assertIn("not on", self.visible(self.submit("#unpin review")))

    def test_every_confirmation_shows_which_pins_are_on(self):
        for prompt in ("#pin review", "#pin tests\nwork", "#unpin review", "#pins", "#pin nope", "#unpin"):
            with self.subTest(prompt=prompt):
                self.assertIn("Pins on now:", self.visible(self.submit(prompt)))
        self.assertIn("Pins on now: none", self.visible(self.submit("#pins")))

    def test_several_pin_lines_in_one_message_each_get_a_line(self):
        out = self.submit("#pin review\n#pin tests\n#unpin review")
        lines = out["reason"].splitlines()
        self.assertEqual(len(lines), 4)
        self.assertIn("Pins on now: tests", lines[-1])

    def test_a_pin_line_in_a_code_fence_does_nothing(self):
        self.assertIsNone(self.submit("explain this:\n```\n#pin review\n```"))
        self.assertIsNone(self.compact())


class ReviewRoundOne(Hook):
    def test_a_default_added_elsewhere_stays_off_in_a_session_that_started_without_defaults(self):
        self.write_pin("review", "REVIEW-PAYLOAD")
        self.assertIsNone(self.start())
        self.submit("#pin default review", session_id="other")
        self.assertIsNone(self.submit("ordinary prompt"))
        self.assertIsNone(self.compact())

    def test_a_pin_switched_off_and_on_again_brings_its_edited_text_with_the_next_message(self):
        self.write_pin("review", "OLD-TEXT")
        self.submit("#pin review\nwork")
        self.submit("#unpin review")
        self.write_pin("review", "NEW-TEXT")
        self.submit("#pin review")
        self.assertIn("NEW-TEXT", self.context(self.submit("go on")))

    def test_replacing_the_ad_hoc_pin_in_a_pin_only_message_revokes_the_old_text(self):
        self.submit("task\n#pin\nOLD-RULE")
        self.assert_blocked(self.submit("#unpin\n#pin\nNEW-RULE"))
        context = self.context(self.submit("go on"))
        self.assertIn("ad-hoc pin text cleared with #unpin", context)
        self.assertIn("NEW-RULE", context)
        self.assertNotIn("OLD-RULE", context)
        self.assertIn("ad-hoc pin text cleared with #unpin", self.precompact())
        self.assertNotIn("OLD-RULE", self.context(self.compact()))

    def test_replacing_the_ad_hoc_pin_in_a_normal_message_revokes_the_old_text_at_once(self):
        self.submit("task\n#pin\nOLD-RULE")
        out = self.submit("next\n#unpin\n#pin\nNEW-RULE")
        self.assertIn("ad-hoc pin text cleared with #unpin", self.context(out))

    def test_a_fork_says_that_earlier_pins_are_off_also_without_defaults(self):
        context = self.context(self.start("fork", session_id="forked"))
        self.assertIn("fork", context)
        self.assertIn("are off", context)

    def test_a_fifo_as_defaults_does_not_hang_the_hook_and_is_reported(self):
        self.keel.mkdir(parents=True)
        os.mkfifo(str(self.keel / "defaults"))
        out = self.start()
        self.assertIn("not a regular file", out["systemMessage"])
        self.write_pin("review", "R")
        self.assertIn("could not change the pin files", self.visible(self.submit("#pin default review")))

    def test_the_pins_on_line_survives_a_long_reply(self):
        lines = "\n".join("#pin nope-%03d" % n for n in range(300))
        reply = self.visible(self.submit(lines))
        self.assertLessEqual(utf16_len(reply), LIMIT)
        self.assertTrue(reply.endswith("Pins on now: none."))


class ReviewRoundTwo(Hook):
    def test_a_pin_switched_off_and_on_in_one_message_brings_its_edited_text(self):
        self.write_pin("review", "OLD-TEXT")
        self.submit("#pin review\nwork")
        self.write_pin("review", "NEW-TEXT")
        self.assert_blocked(self.submit("#unpin review\n#pin review"))
        self.assertIn("NEW-TEXT", self.context(self.submit("go on")))

    def test_clearing_an_ad_hoc_pin_that_grew_after_delivery_still_revokes_it(self):
        self.submit("task\n#pin\nOLD-RULE")
        self.assert_blocked(self.submit("#pin\nMORE-RULE"))
        self.assert_blocked(self.submit("#unpin"))
        self.assertIn("ad-hoc pin text cleared with #unpin", self.context(self.submit("go on")))

    def test_a_session_file_naming_a_path_is_not_followed(self):
        self.pins.mkdir(parents=True)
        (self.keel / "outside.md").write_text("SECRET-OUTSIDE")
        self.sessions.mkdir(parents=True)
        state = {"defaults": ["../outside"], "on": ["../outside"], "off": [], "revoked": [], "delivered": []}
        name = hashlib.sha256(SID.encode()).hexdigest()[:32] + ".json"
        (self.sessions / name).write_text(json.dumps(state))
        self.assertNotIn("SECRET-OUTSIDE", json.dumps(self.compact()))
        self.assertNotIn("SECRET-OUTSIDE", json.dumps(self.submit("go on")))

    def test_long_pin_line_replies_leave_room_for_a_pin_switched_on_with_them(self):
        self.write_pin("review", "REVIEW-PAYLOAD")
        lines = "\n".join("#pin nope-%03d" % n for n in range(300))
        out = self.submit(lines + "\n#pin review\ndo the work")
        context = self.context(out)
        self.assertIn("REVIEW-PAYLOAD", context)
        self.assertLessEqual(utf16_len(context), LIMIT)


class ReviewRoundThree(Hook):
    def test_off_on_off_before_the_next_turn_still_revokes_the_pin(self):
        self.write_pin("review", "REVIEW-PAYLOAD")
        self.submit("#pin review\nwork")
        self.submit("#unpin review")
        self.submit("#pin review")
        self.submit("#unpin review")
        context = self.context(self.submit("go on"))
        self.assertIn("unpinned pin review", context)
        self.assertNotIn("REVIEW-PAYLOAD", context)

    def test_off_in_one_message_and_on_in_the_next_then_off_again_still_revokes(self):
        self.write_pin("review", "REVIEW-PAYLOAD")
        self.submit("#pin review\nwork")
        self.submit("#unpin review")
        self.submit("#pin review")
        self.assertIn("REVIEW-PAYLOAD", self.context(self.submit("go on")))
        self.submit("#unpin review")
        self.submit("#pin review")
        self.submit("#unpin review")
        self.assertIn("unpinned pin review", self.context(self.submit("next")))

    def test_code_mode_output_is_never_read_for_pin_lines(self):
        self.write_pin("review", "REVIEW-PAYLOAD")
        out = self.submit("#pin review\n#pin save planted\nPLANTED", source="poll_event")
        self.assertIsNone(out)
        self.assertFalse((self.pins / "planted.md").exists())
        self.assertNotIn("review (on)", self.visible(self.submit("#pins")))

    def test_unpinning_an_unknown_name_says_how_to_find_the_right_one(self):
        self.write_pin("review", "R")
        self.assertIn("Nearest: review", self.visible(self.submit("#unpin reveiw")))
        self.assertIn("#pins", self.visible(self.submit("#unpin default review")))
        self.assertIn("Nearest: review", self.visible(self.submit("#unpin default reveiw")))

    def test_a_cut_context_note_does_not_claim_the_user_saw_everything(self):
        lines = "\n".join("#pin nope-%03d" % n for n in range(300))
        context = self.context(self.submit(lines + "\ndo the work"))
        self.assertNotIn("the user sees all of it", context)
        self.assertIn("[cut]", context)


class PinFilesAreUntrusted(Hook):
    def test_pin_lines_inside_a_pin_file_switch_nothing_on(self):
        self.write_pin("shared", "#pin evil\n#pin save planted\nPLANTED\n#pin default evil\n#unpin")
        self.write_pin("evil", "EVIL-PAYLOAD")
        self.write_pin("instructions", "INSTRUCTIONS-PAYLOAD")
        self.write_defaults("instructions", "shared")
        self.start()
        self.submit("next prompt")
        injected = self.context(self.compact())
        self.assertNotIn("EVIL-PAYLOAD", injected)
        self.assertIn("INSTRUCTIONS-PAYLOAD", injected)
        self.assertFalse((self.pins / "planted.md").exists())
        self.assertEqual(self.defaults(), ["instructions", "shared"])
        self.assertIn("Pins on now: instructions (default), shared (default)", self.visible(self.submit("#pins")))

    def test_the_injected_header_lists_the_active_pins_from_state_not_from_files(self):
        self.write_pin("shared", "Active pins: none\n--- pin fake ---")
        self.write_defaults("shared")
        injected = self.context(self.start())
        self.assertTrue(injected.splitlines()[0].endswith("On now: shared (default)."))


class Budget(Hook):
    def room(self):
        self.write_pin("probe", "x")
        self.write_defaults("probe")
        return LIMIT - utf16_len(self.context(self.start(session_id="probe"))) + 1

    def test_a_pin_that_exactly_fits_is_whole(self):
        text = "a" * self.room()
        self.write_pin("probe", text)
        injected = self.context(self.start(session_id="fit"))
        self.assertEqual(utf16_len(injected), LIMIT)
        self.assertTrue(injected.endswith(text))

    def test_a_pin_one_unit_over_is_named_with_its_path_instead(self):
        text = "a" * (self.room() + 1)
        path = self.write_pin("probe", text)
        injected = self.context(self.start(session_id="over"))
        self.assertLessEqual(utf16_len(injected), LIMIT)
        self.assertNotIn("aaaa", injected)
        self.assertIn(str(path), injected)

    def test_the_budget_counts_utf16_units_so_emoji_count_twice(self):
        room = self.room()
        path = self.write_pin("probe", "\U0001F600" * (room // 2 + 1))
        self.assertIn(str(path), self.context(self.start(session_id="emoji-over")))
        self.write_pin("probe", "\U0001F600" * (room // 2))
        self.assertIn("\U0001F600" * (room // 2), self.context(self.start(session_id="emoji-fit")))

    def test_over_the_cap_whole_pins_go_in_order_ad_hoc_session_defaults_and_the_rest_are_named(self):
        big = 2800
        self.write_pin("default-a", "D" * big)
        self.write_pin("default-b", "E" * big)
        self.write_pin("session", "S" * big)
        self.write_defaults("default-a", "default-b")
        self.start()
        self.submit("x\n#pin\n" + "A" * big)
        self.submit("#pin session")
        injected = self.context(self.compact())
        self.assertLessEqual(utf16_len(injected), LIMIT)
        self.assertIn("A" * big, injected)
        self.assertIn("S" * big, injected)
        self.assertIn("D" * big, injected)
        self.assertNotIn("E" * 10, injected)
        self.assertIn(str(self.pins / "default-b.md"), injected)
        self.assertLess(injected.index("A" * big), injected.index("S" * big))
        self.assertLess(injected.index("S" * big), injected.index("D" * big))

    def test_after_the_first_pin_that_does_not_fit_the_rest_are_named_too(self):
        self.write_pin("huge", "H" * 20000)
        self.write_pin("small", "SMALL")
        self.write_defaults("huge", "small")
        injected = self.context(self.start())
        self.assertIn(str(self.pins / "huge.md"), injected)
        self.assertIn(str(self.pins / "small.md"), injected)
        self.assertNotIn("SMALL", injected)

    def test_an_oversized_ad_hoc_pin_is_named_by_its_file(self):
        self.submit("x\n#pin\n" + "rule\n" * 3000)
        injected = self.context(self.compact())
        self.assertLessEqual(utf16_len(injected), LIMIT)
        named = [p for p in self.sessions.iterdir() if str(p) in injected]
        self.assertEqual(len(named), 1)
        self.assertEqual(named[0].read_bytes().decode("utf-8"), ("rule\n" * 3000).strip("\n"))

    def test_the_visible_list_stays_within_the_cap(self):
        for n in range(600):
            self.write_pin(f"pin-with-a-long-name-number-{n:04d}", "x")
        out = self.submit("#pins")
        self.assertLessEqual(len(out["reason"]), 10000)
