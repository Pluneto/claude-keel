import json
import os
import unittest
from concurrent.futures import ThreadPoolExecutor

from compact_support import PANE, SID, HookCase, usage_line, write_state, write_transcript

FIRST_PROMPT = "55555555-5555-5555-5555-555555555555"
SECOND_PROMPT = "66666666-6666-6666-6666-666666666666"
TYPING_ENV = {"KEEL_AUTOTYPE": "1", "TMUX": "/tmp/keel-fake-tmux,1,0", "TMUX_PANE": PANE}
RESUME_PROMPT = ("[auto-resume after compaction - not a new instruction from the user] "
                 "Continue with the next action in the live-state file.")
OFF = {"CLAUDE_PLUGIN_OPTION_COMPACTION": "false"}


class ManualCase(HookCase):
    def prompt(self, text, prompt_id=FIRST_PROMPT, env=None, **extra):
        payload = self.payload("UserPromptSubmit", prompt=text, prompt_id=prompt_id, **extra)
        return self.run_hook(payload, "UserPromptSubmit", env=env)

    def attached(self, result):
        code, out = result
        self.assertEqual(code, 0)
        self.assertTrue(out, "expected attached instructions, got nothing")
        decision = json.loads(out)
        self.assertEqual(set(decision), {"hookSpecificOutput"})
        self.assertEqual(set(decision["hookSpecificOutput"]), {"hookEventName", "additionalContext"})
        self.assertEqual(decision["hookSpecificOutput"]["hookEventName"], "UserPromptSubmit")
        return decision["hookSpecificOutput"]["additionalContext"]


class CommandTests(ManualCase):
    def test_the_command_attaches_the_hand_over_with_the_state_path_and_the_focus(self):
        text = self.attached(self.prompt("/keel:compact finish the tests"))
        self.assertTrue(text.startswith("keel's answer to /keel:compact: "), text)
        for needed in (str(self.fallback), "Resume: yes", "`/compact `", "finish the tests",
                       "Leave pinned instructions out of the file"):
            self.assertIn(needed, text)

    def test_without_a_focus_claude_picks_it_as_in_the_nudge(self):
        for prompt in ("/keel:compact", "  /keel:compact \n", "/keel:compact \x1b\u200b"):
            with self.subTest(prompt=prompt):
                self.assertIn("a one-line focus (the plan or task, the current step, your next action)",
                              self.attached(self.prompt(prompt)))

    def test_the_focus_is_cleaned_and_cut_before_it_is_quoted(self):
        for typed, quoted in (("fix\n\n the\t\tparser  now", '"fix the parser now"'),
                              ("fix\x1b[31m \u202ethe\u200b parser", '"fix[31m the parser"'),
                              ("fix \u200b the {path} parser", '"fix the {path} parser"'),
                              ("x" * 400, '"' + "x" * 300 + '"'),
                              ("x" * 299 + " yy", '"' + "x" * 299 + '"')):
            with self.subTest(typed=typed):
                self.assertIn(quoted, self.attached(self.prompt("/keel:compact " + typed)))

    def test_other_prompts_a_subagent_and_malformed_input_get_nothing(self):
        for text in ("hello", "", "/keel:compaction now", "please /keel:compact", "/keel:setup", None, 7, ["/keel:compact"]):
            with self.subTest(text=text):
                self.assertSilent(self.prompt(text))
        for extra in ({"agent_id": "a1"}, {"session_id": "../x"}, {"session_id": None}):
            with self.subTest(extra=extra):
                self.assertSilent(self.prompt("/keel:compact", **extra))

    def test_an_ordinary_prompt_makes_no_git_call(self):
        git = self.claude.parent / "git"
        git.write_text('#!/bin/sh\ntouch "$HOME/git-was-called"\n', encoding="utf-8")
        git.chmod(0o755)
        self.assertSilent(self.prompt("hello"))
        self.assertFalse((self.home / "git-was-called").exists())
        self.attached(self.prompt("/keel:compact"))
        self.assertTrue((self.home / "git-was-called").exists())

    def test_with_the_helper_switched_off_claude_is_told_how_to_switch_it_on(self):
        text = self.attached(self.prompt("/keel:compact fix x", env=OFF))
        self.assertTrue(text.startswith("keel's answer to /keel:compact: "), text)
        for needed in ("switched off", "/config", "Compaction helper"):
            self.assertIn(needed, text)
        self.assertNotIn("live-state", text)


class HandOverTests(ManualCase):
    def setUp(self):
        super().setUp()
        write_transcript(self.transcript, [usage_line(50000)])

    def write_live_state(self, age=0, resume="yes"):
        path = write_state(self.fallback.parent, SID, f"Resume: {resume}\nStep: M2\n", "none")
        then = path.stat().st_mtime - age
        os.utime(path, (then, then))

    def end(self, message="State saved.\n/compact fix x", prompt_id=FIRST_PROMPT, env=TYPING_ENV, active=False):
        payload = self.payload("Stop", transcript_path=str(self.transcript), stop_hook_active=active,
                               last_assistant_message=message, prompt_id=prompt_id)
        return self.run_hook(payload, "Stop", env=env, claude_parents=1)

    def test_the_turns_stop_types_the_line_and_then_the_resume_prompt(self):
        self.attached(self.prompt("/keel:compact fix x", env=TYPING_ENV))
        self.write_live_state()
        self.assertSilent(self.end())
        self.assertEqual(self.submitted(), ["/compact fix x", RESUME_PROMPT])

    def test_without_a_fresh_resume_yes_only_the_line_is_typed(self):
        for name, state in (("older file", {"age": 60}), ("resume no", {"resume": "no"}), ("no file", None)):
            with self.subTest(name):
                self.tmux_state.unlink(missing_ok=True)
                self.fallback.unlink(missing_ok=True)
                if state and state.get("age"):
                    self.write_live_state(**state)
                self.attached(self.prompt("/keel:compact fix x", env=TYPING_ENV))
                if state and not state.get("age"):
                    self.write_live_state(**state)
                self.assertSilent(self.end())
                self.assertEqual(self.submitted(), ["/compact fix x"])

    def test_without_a_prompt_id_the_command_still_types(self):
        self.attached(self.prompt("/keel:compact fix x", prompt_id=None, env=TYPING_ENV))
        self.assertSilent(self.end(prompt_id=None))
        self.assertEqual(self.submitted(), ["/compact fix x"])

    def test_past_the_nudge_point_the_commands_stop_does_not_nudge_with_or_without_a_line(self):
        write_transcript(self.transcript, [usage_line(310000)])
        for message, typed in (("Which branch do you mean?", []), ("Saved.\n/compact fix x", ["/compact fix x"])):
            with self.subTest(message=message):
                self.attached(self.prompt("/keel:compact fix x", env=TYPING_ENV))
                self.assertSilent(self.end(message))
                self.assertEqual(self.submitted(), typed)

    def test_two_stops_at_once_type_once(self):
        self.attached(self.prompt("/keel:compact fix x", env=TYPING_ENV))
        with ThreadPoolExecutor(2) as pool:
            for stop in [pool.submit(self.end) for _ in range(2)]:
                self.assertSilent(stop.result())
        self.assertEqual([call[-1] for call in self.sent() if "-l" in call], ["/compact fix x"])

    def test_after_an_unfinished_hand_over_a_later_turn_is_still_nudged_and_typed(self):
        self.attached(self.prompt("/keel:compact fix x"))
        self.assertSilent(self.end(env=None))
        self.assertSilent(self.prompt("carry on", prompt_id=SECOND_PROMPT))
        write_transcript(self.transcript, [usage_line(310000)])
        self.decision(self.end("Done.", SECOND_PROMPT))
        self.assertSilent(self.end("Saved.\n/compact next: M3", SECOND_PROMPT, active=True))
        self.assertEqual(self.submitted(), ["/compact next: M3"])

    def test_after_an_ignored_nudge_the_command_still_types(self):
        write_transcript(self.transcript, [usage_line(310000)])
        self.decision(self.end("Done."))
        self.assertSilent(self.end("Not now.", active=True))
        self.attached(self.prompt("/keel:compact fix x", prompt_id=SECOND_PROMPT, env=TYPING_ENV))
        self.assertSilent(self.end(prompt_id=SECOND_PROMPT))
        self.assertEqual(self.submitted(), ["/compact fix x"])

    def test_after_an_interrupted_command_a_later_turn_types_nothing(self):
        for ids in ((FIRST_PROMPT, SECOND_PROMPT), (None, None)):
            with self.subTest(ids=ids):
                self.attached(self.prompt("/keel:compact fix x", prompt_id=ids[0], env=TYPING_ENV))
                self.assertSilent(self.prompt("show me an example", prompt_id=ids[1], env=TYPING_ENV))
                self.assertSilent(self.end("Like this:\n/compact x", ids[1]))
                self.assertEqual(self.sent(), [])

    def test_a_compaction_ends_a_pending_command(self):
        for env in (TYPING_ENV, dict(TYPING_ENV, **OFF)):
            with self.subTest(env=env):
                self.attached(self.prompt("/keel:compact fix x", env=TYPING_ENV))
                self.run_hook(self.payload("SessionStart", source="compact"), "SessionStart", env=env)
                self.assertSilent(self.end())
                self.assertEqual(self.sent(), [])

    def test_the_command_typed_twice_types_one_line(self):
        self.attached(self.prompt("/keel:compact fix x", env=TYPING_ENV))
        self.attached(self.prompt("/keel:compact fix y", prompt_id=SECOND_PROMPT, env=TYPING_ENV))
        self.assertSilent(self.end())
        self.assertSilent(self.end("Saved.\n/compact fix y", SECOND_PROMPT))
        self.assertEqual(self.submitted(), ["/compact fix y"])

    def test_outside_tmux_or_without_the_opt_in_claude_asks_the_user_and_nothing_is_typed(self):
        for name, env in (("outside tmux", {}), ("no opt-in", dict(TYPING_ENV, KEEL_AUTOTYPE=None))):
            with self.subTest(name):
                text = self.attached(self.prompt("/keel:compact fix x", env=env))
                self.assertIn("ask the user to run it", text)
                self.assertNotIn("types that line", text)
                self.write_live_state()
                self.assertSilent(self.end(env=env))
                self.assertEqual(self.sent(), [])
        self.assertIn("keel types that line", self.attached(self.prompt("/keel:compact fix x", env=TYPING_ENV)))

    def test_the_mid_turn_check_is_silent_in_the_commands_turn_and_asks_in_a_later_one(self):
        write_transcript(self.transcript, [usage_line(310000)])
        self.attached(self.prompt("/keel:compact fix x"))
        self.assertSilent(self.batch(FIRST_PROMPT))
        self.assertSilent(self.end(env=None))
        self.assertSilent(self.prompt("carry on", prompt_id=SECOND_PROMPT))
        self.assertIn("carry on with your current step", self.batch(SECOND_PROMPT)[1])
        self.assertSilent(self.batch(SECOND_PROMPT))

    def batch(self, prompt_id):
        payload = self.payload("PostToolBatch", transcript_path=str(self.transcript), tool_calls=[], prompt_id=prompt_id)
        return self.run_hook(payload, "PostToolBatch")


if __name__ == "__main__":
    unittest.main()
