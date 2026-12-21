import hashlib
import json
import os
import shutil
import subprocess
import sys
import unittest

from pin_support import HOOK, LIMIT, SID, Hook, utf16_len

sys.path.insert(0, str(HOOK.parent))
from model_family import family_of

OPUS, SONNET = "claude-opus-5-6", "claude-sonnet-5-6"


class FamilyRule(unittest.TestCase):
    def test_a_model_id_or_alias_gives_its_family_word_or_none(self):
        table = {
            "claude-opus-5-6": "opus",
            "claude-fable-5-2[1m]": "fable",
            "claude-3-5-sonnet-20241022": "sonnet",
            "Claude-Haiku-5-5": "haiku",
            "us.anthropic.claude-opus-4-1-20250805-v1:0": "opus",
            "arn:aws:bedrock:us-east-1::foundation-model/anthropic.claude-sonnet-4-5-20250929-v1:0": "sonnet",
            "claude-3-5-sonnet@20241022": "sonnet",
            "opus": "opus",
            "sonnet[1m]": "sonnet",
            "claude-5-6": None,
            "opus-5-6": None,
            "gpt4": None,
            "my model": None,
            "opus\n": None,
            "": None,
            None: None,
        }
        for model, family in table.items():
            with self.subTest(model=model):
                self.assertEqual(family_of(model), family)


class ModelPins(Hook):
    def setUp(self):
        super().setUp()
        for name in ("instructions", "review", "tests"):
            self.write_pin(name, name.upper() + "-PAYLOAD")
        self.write_defaults("instructions")
        self.write_defaults("review", family="opus")
        self.write_defaults("tests", family="sonnet")
        self.env["CLAUDE_PID"] = "4242"


class SessionStart(ModelPins):
    def test_an_opus_session_starts_with_the_global_and_the_opus_defaults(self):
        context = self.context(self.start(model=OPUS))
        self.assertIn("INSTRUCTIONS-PAYLOAD", context)
        self.assertIn("REVIEW-PAYLOAD", context)
        self.assertNotIn("TESTS-PAYLOAD", context)
        self.assertIn("On now: instructions (default), review (default for opus).", context)
        self.assertIsNone(self.submit("ordinary prompt"))


class ModelSwitch(ModelPins):
    def setUp(self):
        super().setUp()
        self.start(model=OPUS)

    def test_the_next_prompt_after_a_switch_swaps_the_family_defaults(self):
        self.assertEqual(self.switch(SONNET, from_model=OPUS), "")
        out = self.submit("go on")
        context = self.context(out)
        self.assertIn("model changed to the sonnet family", context)
        self.assertIn("are off: pin review (default for opus); stop following", context)
        self.assertNotIn("unpinned", context)
        self.assertIn("TESTS-PAYLOAD", context)
        self.assertNotIn("REVIEW-PAYLOAD", context)
        self.assertNotIn("INSTRUCTIONS-PAYLOAD", context)
        self.assertIn("so these default pins are off: pin review (default for opus).", self.visible(out))
        self.assertIn("Pins on now: instructions (default), tests (default for sonnet).", self.visible(out))
        self.assertIsNone(self.submit("and on"))

    def test_a_family_default_pinned_by_hand_survives_the_switch(self):
        answer = self.visible(self.submit("#pin review"))
        self.assertIn("Pin review is already on as a default, and it stays on if the model changes.", answer)
        self.switch(SONNET)
        out = self.submit("go on")
        self.assertIn("TESTS-PAYLOAD", self.context(out))
        self.assertNotIn("Switched off", self.context(out))
        self.assertIn("Pins on now: review, instructions (default), tests (default for sonnet).", self.visible(out))

    def test_unpin_switches_off_a_pin_that_is_both_pinned_by_hand_and_a_default(self):
        self.submit("#pin review\n#pin instructions")
        out = self.submit("#unpin review\n#unpin instructions")
        self.assertIn("Pin review is off for this session.", self.visible(out))
        self.assertIn("Pins on now: none.", self.visible(out))
        self.assertIn("the user unpinned pin instructions, pin review", self.context(self.submit("go on")))

    def test_a_pin_switched_off_by_hand_stays_off_through_switches(self):
        self.submit("#unpin review\ngo on")
        self.switch(SONNET)
        self.submit("#pin tests\n#unpin tests\ngo on")
        for model in (OPUS, SONNET, OPUS):
            self.switch(model)
            self.submit("go on")
            self.assertIn("Pins on now: instructions (default).", self.visible(self.submit("#pins")))

    def test_a_hand_pinned_pin_switched_off_stays_off_where_it_is_a_family_default(self):
        self.submit("#pin tests\n#unpin tests")
        self.switch(SONNET)
        self.assertNotIn("TESTS-PAYLOAD", self.context(self.submit("go on")))

    def test_unpin_alone_clears_the_hand_choice_and_leaves_the_family_default_on(self):
        self.submit("#pin review\n#pin tests")
        answer = self.visible(self.submit("#unpin"))
        self.assertIn("Cleared the #pin choice for review, pin tests.", answer)
        self.assertIn("Default pins stay on: instructions, review;", answer)
        self.switch(SONNET)
        self.assertIn("default pins are off: pin review", self.context(self.submit("go on")))


class ModelDefaultLines(ModelPins):
    def test_pin_default_model_adds_to_the_list_of_the_family_the_session_is_on(self):
        self.start(model=OPUS)
        out = self.submit("#pin default model tests")
        self.assert_blocked(out)
        path = self.defaults_file("opus")
        self.assertIn(f"Pin tests is a default for opus now: it is on in every new session on opus ({path}). "
                      "#pin tests switches it on here.", self.visible(out))
        self.assertEqual(self.defaults("opus"), ["review", "tests"])
        self.assertEqual(self.defaults(), ["instructions"])
        self.assertIn(f"Pin tests is already a default for opus ({path}).",
                      self.visible(self.submit("#pin default model tests")))
        self.assertIn("TESTS-PAYLOAD", self.context(self.start(session_id="new", model=OPUS)))

    def test_unpin_default_model_takes_it_off_that_list(self):
        self.start(model=OPUS)
        out = self.submit("#unpin default model review")
        path = self.defaults_file("opus")
        self.assertIn(f"Pin review is no longer a default for opus: new sessions on opus start without it ({path}). "
                      "It stays on here until #unpin review or a model change.", self.visible(out))
        self.assertEqual(self.defaults("opus"), [])
        self.assertIn(f"Pin review is not a default for opus ({path}).",
                      self.visible(self.submit("#unpin default model review")))

    def test_taking_a_pin_off_one_list_names_the_other_list_that_still_has_it(self):
        self.write_defaults("instructions", "review")
        self.start(model=OPUS)
        out = self.visible(self.submit("#unpin default model review"))
        self.assertIn(f"but it is still a default ({self.defaults_file()})", out)
        self.assertNotIn("start without it", out)
        self.write_defaults("review", family="opus")
        out = self.visible(self.submit("#unpin default review"))
        self.assertIn(f"but it is still a default for opus ({self.defaults_file('opus')})", out)

    def test_with_the_model_unknown_they_change_nothing_and_say_why(self):
        self.start()
        before = self.files_under(self.keel)
        for line in ("#pin default model review", "#unpin default model review"):
            with self.subTest(line=line):
                out = self.visible(self.submit(line))
                self.assertIn("Nothing changed: keel does not know this session's model yet.", out)
                self.assertIn("send the line again after Claude's next reply", out)
                self.assertIn("switch the model with /model", out)
        self.assertEqual(self.files_under(self.keel), before)

    def test_on_a_model_without_a_family_name_they_say_so_and_name_the_way_out(self):
        self.start(model="gpt-4")
        out = self.visible(self.submit("#pin default model review"))
        self.assertIn("Nothing changed: keel knows no family name for this session's model, gpt-4.", out)
        self.assertIn("#pin default <name>", out)

    def test_a_missing_name_shows_the_form(self):
        self.assertIn("No pin named model", self.visible(self.submit("#pin default model")))
        self.assertIn("A default for one model family is written #pin default model <name>.",
                      self.visible(self.submit("#pin default model")))


class PinNamedModel(ModelPins):
    def test_it_lists_switches_on_becomes_a_default_and_survives_a_resume(self):
        self.write_pin("model", "MODEL-PAYLOAD")
        self.start(model=OPUS)
        self.assertIn("model (off)", self.visible(self.submit("#pins")))
        self.assertIn("MODEL-PAYLOAD", self.context(self.submit("#pin model\ngo on")))
        self.assertIn(f"Pin model is a default now: it is on in every new session ({self.defaults_file()}).",
                      self.visible(self.submit("#pin default model")))
        self.assertEqual(self.defaults(), ["instructions", "model"])
        self.assertIn("MODEL-PAYLOAD", self.context(self.start("resume")))
        self.submit("#unpin default model")
        self.assertEqual(self.defaults(), ["instructions"])
        self.submit("#pin default model model")
        self.assertEqual(self.defaults("opus"), ["review", "model"])


class PinsList(ModelPins):
    def test_it_marks_where_each_default_comes_from_and_names_the_family(self):
        self.write_defaults("instructions", "review")
        self.start(model=OPUS)
        out = self.visible(self.submit("#pins"))
        self.assertIn("instructions (on, global default), review (on, global default, default for opus), tests (off).",
                      out)
        self.assertIn("This session is on the opus family; the file for its own default pins is "
                      f"{self.defaults_file('opus')}.", out)

    def test_without_a_known_model_it_says_only_the_global_defaults_apply(self):
        self.start()
        out = self.visible(self.submit("#pins"))
        self.assertIn("review (off)", out)
        self.assertIn("keel does not know this session's model yet, so only the global defaults apply.", out)

    def test_problems_in_the_family_file_are_reported_with_its_name(self):
        self.write_defaults("Bad Line", "gone", family="opus")
        path = self.defaults_file("opus")
        for out in (self.start(model=OPUS)["systemMessage"], self.visible(self.submit("#pins"))):
            self.assertIn(f"Line 'Bad Line' in {path} is not a pin name", out)
            self.assertIn(f"Default pin gone has no file at {self.pins / 'gone.md'}: create it or remove the line "
                          f"from {path}.", out)

    def test_a_bad_line_in_the_new_familys_file_is_reported_once_after_a_switch(self):
        self.write_defaults("Bad Line", family="sonnet")
        self.start(model=OPUS)
        self.submit("#unpin review\ngo on")
        self.switch(SONNET)
        self.assertIn(f"Line 'Bad Line' in {self.defaults_file('sonnet')} is not a pin name",
                      self.visible(self.submit("go on")))
        self.assertIsNone(self.submit("and on"))


class CompactionAndResume(ModelPins):
    def setUp(self):
        super().setUp()
        self.start(model=OPUS)

    def assert_review_left_out(self, text):
        self.assertIn("model changed", text)
        self.assertIn("pin review (default for opus)", text)
        self.assertNotIn("REVIEW-PAYLOAD", text)
        self.assertNotIn("switched off in this session", text.lower())

    def test_a_switch_then_a_compaction_with_no_prompt_between(self):
        self.switch(SONNET)
        rules = self.precompact()
        self.assert_review_left_out(rules)
        self.assertIn("(on now: instructions (default), tests (default for sonnet))", rules)
        context = self.context(self.compact(model=SONNET))
        self.assert_review_left_out(context)
        self.assertIn("TESTS-PAYLOAD", context)
        self.assertIsNone(self.submit("go on"))

    def test_a_pin_dropped_by_a_switch_stays_out_until_its_family_is_on_again(self):
        self.switch(SONNET)
        self.submit("go on")
        self.assert_review_left_out(self.precompact())
        self.assert_review_left_out(self.context(self.compact(model=SONNET)))
        self.assert_review_left_out(self.context(self.start("resume")))
        self.switch(OPUS)
        self.assertIn("REVIEW-PAYLOAD", self.context(self.submit("go on")))
        context = self.context(self.compact(model=OPUS))
        self.assertIn("REVIEW-PAYLOAD", context)
        self.assertNotIn("pin review (", context)

    def test_a_switch_there_and_back_before_the_next_prompt_changes_nothing(self):
        self.switch(SONNET)
        self.switch(OPUS)
        self.assertIsNone(self.submit("go on"))

    def test_a_pin_the_user_unpinned_is_not_blamed_on_the_model(self):
        self.submit("#unpin review\ngo on")
        self.switch(SONNET)
        self.assertNotIn("model changed", self.precompact())
        self.assertIn("user switched these pins off in this session: pin review", self.precompact())

    def test_a_pin_only_message_after_a_switch_keeps_the_news_for_claude(self):
        self.switch(SONNET)
        self.assert_blocked(self.submit("#pins"))
        self.assert_review_left_out(self.context(self.submit("go on")))

    def test_a_switch_to_a_model_without_a_family_leaves_the_global_defaults(self):
        self.switch("gpt-4")
        context = self.context(self.submit("go on"))
        self.assertIn("model changed to one whose family name keel does not know", context)
        self.assertIn("Pins on now: instructions (default).", self.visible(self.submit("#pins")))

    def test_a_pin_taken_off_the_list_is_not_blamed_on_the_model_when_its_family_returns(self):
        self.submit("#unpin default model review")
        self.switch(SONNET)
        self.submit("go on")
        self.switch(OPUS)
        self.assertNotIn("pin review", self.context(self.submit("go on")))
        self.assertNotIn("review", self.precompact())
        self.assertNotIn("review", self.context(self.compact(model=OPUS)))

    def test_a_pin_claude_still_follows_is_called_off_as_no_longer_a_default(self):
        self.submit("#unpin default model review")
        self.switch(SONNET)
        self.submit("#pins")
        self.switch(OPUS)
        out = self.submit("go on")
        self.assertIn("no longer default pins: pin review; stop following", self.context(out))
        self.assertIn("no longer default pins, so they are off: pin review.", self.visible(out))
        for text in (self.context(out), self.visible(out)):
            self.assertNotIn("unpinned", text)
            self.assertNotIn("off: pin review (default for", text)
        self.assertIsNone(self.submit("and on"))

    def test_on_and_off_in_one_message_after_a_switch_counts_as_the_users_unpin(self):
        for unpin in ("#unpin review", "#unpin"):
            with self.subTest(unpin=unpin):
                self.start(model=OPUS)
                self.switch(SONNET)
                self.submit("go on")
                self.submit("#pin review\n" + unpin)
                rules = self.precompact()
                self.assertIn("user switched these pins off in this session: pin review", rules)
                self.assertNotIn("model changed", rules)


class LearningTheModel(ModelPins):
    def test_clear_keeps_the_family_through_the_process_id(self):
        self.start(model=OPUS)
        context = self.context(self.start("clear", session_id="cleared"))
        self.assertIn("REVIEW-PAYLOAD", context)
        self.env["CLAUDE_PID"] = "77"
        self.assertIn("REVIEW-PAYLOAD", self.context(self.compact(session_id="cleared")))

    def test_clear_after_a_switch_takes_the_new_family(self):
        self.start(model=OPUS)
        self.switch(SONNET)
        self.assertIn("TESTS-PAYLOAD", self.context(self.start("clear", session_id="cleared")))

    def test_clear_after_a_resume_takes_the_resumed_sessions_family(self):
        self.start(model=OPUS)
        self.env["CLAUDE_PID"] = "77"
        self.start(session_id="other", model=SONNET)
        self.start("resume")
        self.assertIn("REVIEW-PAYLOAD", self.context(self.start("clear", session_id="cleared")))

    def test_clear_without_a_usable_process_id_falls_back_to_the_global_defaults(self):
        for pid in (None, "", "../42", "4x"):
            with self.subTest(pid=pid):
                self.env.pop("CLAUDE_PID", None)
                if pid is not None:
                    self.env["CLAUDE_PID"] = pid
                self.start(model=OPUS)
                context = self.context(self.start("clear", session_id="cleared"))
                self.assertIn("INSTRUCTIONS-PAYLOAD", context)
                self.assertNotIn("REVIEW-PAYLOAD", context)
        self.assertIn("does not know this session's model", self.visible(self.submit("#pins", session_id="cleared")))

    def test_a_new_process_with_an_old_process_id_does_not_inherit_its_model(self):
        self.start(model=OPUS)
        self.start("fork", session_id="forked")
        context = self.context(self.start("clear", session_id="cleared"))
        self.assertNotIn("REVIEW-PAYLOAD", context)

    def test_a_model_learned_at_the_end_of_a_turn_brings_the_family_pins_with_the_next_prompt(self):
        for source in ("fork", "resume"):
            with self.subTest(source=source):
                self.assertNotIn("REVIEW-PAYLOAD", self.context(self.start(source, session_id=source)))
                self.assertIsNone(self.submit("first", session_id=source))
                self.assertEqual(self.stop(OPUS, session_id=source), "")
                context = self.context(self.submit("second", session_id=source))
                self.assertIn("REVIEW-PAYLOAD", context)
                self.assertNotIn("model changed", context)

    def test_the_hook_leaves_no_compiled_files_in_the_plugin(self):
        plugin = self.scratch / "hooks"
        shutil.copytree(HOOK.parent, plugin, ignore=shutil.ignore_patterns("__pycache__"))
        before = sorted(p.name for p in plugin.iterdir())
        payload = json.dumps({"hook_event_name": "SessionStart", "source": "startup", "session_id": SID, "model": OPUS})
        out = subprocess.run([sys.executable, str(plugin / "pin.py")], input=payload, capture_output=True, text=True,
                             env=self.env).stdout
        self.assertIn("REVIEW-PAYLOAD", out)
        self.assertEqual(sorted(p.name for p in plugin.iterdir()), before)

    def test_a_stop_without_a_model_changes_nothing(self):
        self.start(model=OPUS)
        self.assertEqual(self.stop(), "")
        self.assertIsNone(self.submit("go on"))

    def test_a_subagents_model_is_ignored(self):
        self.start(model=OPUS)
        self.switch(SONNET, agent_id="agent-1")
        self.assertIsNone(self.submit("go on"))

    def test_with_pins_off_the_model_is_still_learned_and_nothing_is_printed(self):
        off = dict(self.env, CLAUDE_PLUGIN_OPTION_PINS="false")
        self.start(model=OPUS)
        self.assertEqual(self.switch(SONNET, env=off), "")
        self.assertIsNone(self.submit("go on", env=off))
        self.assertIn("TESTS-PAYLOAD", self.context(self.submit("go on")))
        self.start("resume")
        self.assertEqual(self.stop(OPUS, env=off), "")
        self.assertIn("REVIEW-PAYLOAD", self.context(self.submit("go on")))
        self.assertIsNone(self.start(session_id="other", model=SONNET, env=off))
        self.assertIsNone(self.start("clear", session_id="cleared", env=off))
        self.assertIn("TESTS-PAYLOAD", self.context(self.submit("go on", session_id="cleared")))

    def test_a_switch_that_overlaps_a_prompt_loses_nothing(self):
        for turn in range(5):
            with self.subTest(turn=turn):
                sid = "overlap-%d" % turn
                self.start(session_id=sid, model=OPUS)
                payloads = ({"hook_event_name": "PostModelSwitch", "session_id": sid, "to_model": SONNET},
                            {"hook_event_name": "UserPromptSubmit", "session_id": sid, "prompt": "#pin\nADHOC-RULE"})
                runs = [subprocess.Popen([sys.executable, str(HOOK)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                         env=self.env) for _ in payloads]
                for run, payload in zip(runs, payloads):
                    run.stdin.write(json.dumps(payload).encode("utf-8"))
                    run.stdin.close()
                for run in runs:
                    self.assertEqual(run.wait(30), 0)
                    run.stdout.close()
                self.submit("go on", session_id=sid)
                on = self.visible(self.submit("#pins", session_id=sid))
                self.assertIn("Pins on now: ad-hoc pin, instructions (default), tests (default for sonnet).", on)

    def test_the_end_of_a_turn_does_not_replace_the_model_of_the_session_start(self):
        self.start(model=OPUS)
        self.stop(SONNET)
        self.assertIsNone(self.submit("go on"))
        self.assertIn("TESTS-PAYLOAD", self.context(self.start(session_id="other", model=SONNET)))

    def test_a_late_end_of_turn_does_not_undo_a_switch(self):
        self.start(model=OPUS)
        self.switch(SONNET)
        self.stop(OPUS)
        self.assertIn("TESTS-PAYLOAD", self.context(self.submit("go on")))
        self.assertIn("TESTS-PAYLOAD", self.context(self.start("clear", session_id="cleared")))

    def test_the_first_turn_after_a_resume_corrects_the_model_and_later_ones_do_not(self):
        self.start(model=OPUS)
        self.assertIn("REVIEW-PAYLOAD", self.context(self.start("resume")))
        self.stop(SONNET)
        context = self.context(self.submit("go on"))
        self.assertIn("model changed to the sonnet family", context)
        self.assertIn("TESTS-PAYLOAD", context)
        self.stop(OPUS)
        self.assertIsNone(self.submit("and on"))

    def test_the_first_turn_after_a_clear_corrects_the_carried_model(self):
        self.start(model=OPUS)
        self.start("clear", session_id="cleared")
        self.stop(SONNET, session_id="cleared")
        self.assertIn("TESTS-PAYLOAD", self.context(self.submit("go on", session_id="cleared")))
        self.stop(OPUS, session_id="cleared")
        self.assertIsNone(self.submit("and on", session_id="cleared"))


class RecordTrouble(ModelPins):
    def records(self):
        return [path for path in self.sessions.iterdir() if path.suffix not in (".json", ".txt", ".lock")]

    def spoil(self, make):
        found = self.records()
        self.assertTrue(found)
        for path in found:
            path.unlink()
            make(path)

    def test_a_folder_or_a_pipe_or_a_huge_file_in_place_of_a_record_does_not_silence_the_hook(self):
        for make in (os.mkdir, os.mkfifo, lambda path: path.write_text("claude-sonnet-" + "9" * 100000)):
            with self.subTest(make=make):
                shutil.rmtree(self.sessions, ignore_errors=True)
                self.start(model=OPUS)
                self.spoil(make)
                self.assertIsNone(self.submit("go on"))
                for out in (self.compact(model=OPUS), self.start("resume")):
                    self.assertIn("INSTRUCTIONS-PAYLOAD", self.context(out))
                    self.assertIn("REVIEW-PAYLOAD", self.context(out))
                self.assertIn("INSTRUCTIONS-PAYLOAD", self.context(self.start("clear", session_id="cleared")))

    def test_a_missing_record_keeps_the_family_of_the_session(self):
        self.start(model=OPUS)
        for path in self.records():
            path.unlink()
        self.assertIsNone(self.submit("go on"))
        self.assertNotIn("model changed", self.precompact())
        self.assertIn("REVIEW-PAYLOAD", self.context(self.start("resume")))

    def test_the_end_of_a_turn_repairs_an_unreadable_record(self):
        self.start(model=OPUS)
        self.spoil(os.mkfifo)
        self.stop(SONNET)
        self.assertIn("TESTS-PAYLOAD", self.context(self.submit("go on")))

    def test_a_record_lost_after_a_corrected_resume_does_not_bring_the_older_model_back(self):
        self.start(model=OPUS)
        self.start("resume")
        self.stop(SONNET)
        self.submit("go on")
        for path in self.records():
            if path.read_text() == SONNET:
                path.unlink()
        self.assertIsNone(self.submit("and on"))

    def test_an_over_long_process_id_is_not_used(self):
        for digits in (11, 300):
            with self.subTest(digits=digits):
                self.env["CLAUDE_PID"] = "4" * digits
                self.assertIn("REVIEW-PAYLOAD", self.context(self.start(model=OPUS)))
                self.assertNotIn("REVIEW-PAYLOAD", self.context(self.start("clear", session_id="cleared")))

    def test_a_lone_surrogate_in_the_model_does_not_silence_the_hook(self):
        self.assertIn("INSTRUCTIONS-PAYLOAD", self.context(self.start(model="claude-opus-\ud800")))

    @unittest.skipIf(os.geteuid() == 0, "root writes into any folder")
    def test_an_unwritable_data_folder_still_attaches_the_defaults_and_says_how_to_fix_it(self):
        self.data.mkdir()
        self.data.chmod(0o500)
        self.addCleanup(self.data.chmod, 0o700)
        out = self.start(model=OPUS)
        self.assertIn("INSTRUCTIONS-PAYLOAD", self.context(out))
        self.assertIn("could not save which pins are on", out["systemMessage"])
        self.assertIn(f"({self.sessions}: Permission denied)", out["systemMessage"])
        self.assertIn("make that folder writable", out["systemMessage"])


class OlderState(ModelPins):
    def write_state(self, **state):
        self.sessions.mkdir(parents=True, exist_ok=True)
        name = hashlib.sha256(SID.encode()).hexdigest()[:32] + ".json"
        (self.sessions / name).write_text(json.dumps(state))

    def test_a_pin_unpinned_under_keel_1_1_0_stays_off_where_it_is_a_family_default(self):
        self.write_state(defaults=["instructions"], on=[], off=[], revoked=["#adhoc", "review"],
                         delivered=["instructions"])
        self.stop(OPUS)
        self.assertIsNone(self.submit("go on"))
        self.assertIn("Pins on now: instructions (default).", self.visible(self.submit("#pins")))

    def test_a_state_with_a_wrong_type_starts_over_from_the_defaults(self):
        good = {"defaults": [], "on": [], "off": [], "revoked": [], "delivered": [], "family": "opus",
                "family_defaults": [], "switched": {}}
        for key, value in (("switched", []), ("switched", {"tests": 5}), ("switched", {"../x": "opus"}),
                           ("family", ["opus"]), ("family", "../opus"), ("family_defaults", "review"),
                           ("family_defaults", ["../x"]), ("revoked", 5), ("revoked", [["x"]])):
            with self.subTest(key=key, value=value):
                self.write_state(**dict(good, **{key: value}))
                self.assertIn("INSTRUCTIONS-PAYLOAD", self.context(self.submit("go on")))

    def test_a_session_from_keel_1_1_0_keeps_its_pins_and_gains_the_family_defaults(self):
        self.write_pin("mine", "MINE-PAYLOAD")
        self.write_pin("gone", "GONE-PAYLOAD")
        self.write_state(defaults=["instructions", "gone"], on=["mine"], off=["gone"], revoked=["gone"],
                         delivered=["mine", "instructions"])
        self.assertIsNone(self.submit("go on"))
        context = self.context(self.start("resume"))
        self.assertIn("MINE-PAYLOAD", context)
        self.assertIn("INSTRUCTIONS-PAYLOAD", context)
        self.assertNotIn("GONE-PAYLOAD", context)
        self.stop(OPUS)
        context = self.context(self.submit("go on"))
        self.assertIn("On now: mine, instructions (default), review (default for opus).", context)
        self.assertNotIn("model changed", context)


class FamilyFiles(ModelPins):
    def test_a_file_named_after_a_whole_model_id_never_applies(self):
        self.write_defaults("tests", family="claude-opus-5-6")
        self.assertNotIn("TESTS-PAYLOAD", self.context(self.start(model="claude-opus-5-6")))

    def test_a_pin_in_both_lists_is_on_once_and_stays_on_through_a_switch(self):
        self.write_defaults("instructions", "review")
        self.assertEqual(self.context(self.start(model=OPUS)).count("REVIEW-PAYLOAD"), 1)
        self.switch(SONNET)
        self.assertNotIn("Switched off", self.context(self.submit("go on")))

    def test_over_the_size_limit_the_family_pins_come_last(self):
        big = 2800
        for name, letter in (("mine", "M"), ("instructions", "I"), ("review", "R")):
            self.write_pin(name, letter * big)
        self.start(model=OPUS)
        self.submit("x\n#pin\n" + "A" * big)
        self.submit("#pin mine")
        context = self.context(self.compact(model=OPUS))
        self.assertLessEqual(utf16_len(context), LIMIT)
        places = [context.index(letter * big) for letter in "AMI"]
        self.assertEqual(places, sorted(places))
        self.assertNotIn("R" * 10, context)
        self.assertIn(str(self.pins / "review.md"), context)

    def test_the_limit_holds_when_a_switch_drops_very_many_pins(self):
        self.write_defaults(*("pin-%03d-%s" % (n, "x" * 30) for n in range(300)), family="opus")
        self.write_defaults(family="sonnet")
        self.start(model=OPUS)
        self.switch(SONNET)
        out = self.submit("go on")
        self.assertLessEqual(utf16_len(self.context(out)), LIMIT)
        self.assertLessEqual(utf16_len(self.visible(out)), LIMIT)


if __name__ == "__main__":
    unittest.main()
