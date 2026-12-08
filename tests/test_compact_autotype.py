import json
import shutil
import subprocess
import sys
import unittest

from compact_support import (CLAUDE_PARENT, HOOK, HOOK_FOLLOWS, PANE, SID, HookCase, usage_line, write_state,
                             write_transcript)

FOCUS = "plan plans/plan-x.md, M2 tests, next: write the guard"
RESUME_PROMPT = ("[auto-resume after compaction - not a new instruction from the user] "
                 "Continue with the next action in the live-state file.")
BORDER = "\x1b[38;5;244m" + "─" * 40 + "\n"
TYPING_ENV = {"KEEL_AUTOTYPE": "1", "TMUX": "/tmp/keel-fake-tmux,1,0", "TMUX_PANE": PANE}


class AutoTypeCase(HookCase):
    def setUp(self):
        super().setUp()
        write_transcript(self.transcript, [usage_line(300000)])
        self.state = write_state(self.config / "live-state", SID, "Resume: yes\nMilestone: M2\n", self.plan)

    def first_stop(self, **env):
        payload = self.payload("Stop", transcript_path=str(self.transcript), stop_hook_active=False)
        return self.decision(self.run_hook(payload, "Stop", env=dict(TYPING_ENV, **env), claude_parents=1))

    def second_stop(self, message=f"State saved.\n/compact {FOCUS}", claude_parents=1, claude_args=(), **env):
        payload = self.payload("Stop", transcript_path=str(self.transcript), stop_hook_active=True,
                               last_assistant_message=message)
        return self.run_hook(payload, "Stop", env=dict(TYPING_ENV, **env), claude_parents=claude_parents,
                             claude_args=claude_args)

    def renudge(self):
        self.run_hook(self.payload("SessionStart", source="compact"))
        for path in (self.tmux_log, self.tmux_state):
            if path.exists():
                path.unlink()
        self.first_stop()

    def assertNothingTyped(self, result=None):
        if result is not None:
            self.assertSilent(result)
        self.assertEqual(self.sent(), [])


class TypingTests(AutoTypeCase):
    def test_the_nudge_says_keel_types_the_line_in_an_opted_in_tmux_session(self):
        decision = self.first_stop()
        for needed in ("third line", "Resume: yes", "Resume: no", "types that line"):
            self.assertIn(needed, decision["reason"])
        self.assertIn("types it into this tmux pane", decision["systemMessage"])

    def test_second_stop_types_the_compact_line_then_enter(self):
        self.first_stop()
        self.assertEqual(self.sent(), [])
        self.assertSilent(self.second_stop())
        self.assertEqual(self.sent()[:2], [["send-keys", "-t", PANE, "-l", f"/compact {FOCUS}"],
                                           ["send-keys", "-t", PANE, "Enter"]])
        self.assertEqual(self.submitted()[0], f"/compact {FOCUS}")

    def test_resume_yes_types_the_labelled_prompt_after_the_compact_line(self):
        self.first_stop()
        self.second_stop()
        self.assertEqual(self.sent(), [["send-keys", "-t", PANE, "-l", f"/compact {FOCUS}"],
                                       ["send-keys", "-t", PANE, "Enter"],
                                       ["send-keys", "-t", PANE, "-l", RESUME_PROMPT],
                                       ["send-keys", "-t", PANE, "Enter"]])
        self.assertEqual(self.submitted(), [f"/compact {FOCUS}", RESUME_PROMPT])

    def test_resume_missing_no_or_other_types_only_the_compact_line(self):
        for body in ("Milestone: M2\n", "Resume: no\n", "Resume: maybe\n", "Resume: yes please\n",
                     "Milestone: M2\nResume: yes\n"):
            with self.subTest(body=body):
                self.state.write_text(f"Updated: 2026-11-28T10:00:00Z\nPlan: {self.plan}\n{body}", encoding="utf-8")
                self.run_hook(self.payload("SessionStart", source="compact"))
                if self.tmux_log.exists():
                    self.tmux_log.unlink()
                self.first_stop()
                self.second_stop()
                self.assertEqual([call[-1] for call in self.sent()], [f"/compact {FOCUS}", "Enter"])

    def test_types_once_per_cycle_and_again_after_a_compaction(self):
        self.first_stop()
        self.second_stop()
        self.second_stop()
        self.assertEqual(len(self.sent()), 4)
        self.assertTrue(self.state.with_suffix(".queued").exists())
        self.run_hook(self.payload("SessionStart", source="compact"))
        self.assertFalse(self.state.with_suffix(".queued").exists())
        self.assertFalse(self.state.with_suffix(".nudged").exists())
        self.first_stop()
        self.second_stop()
        self.assertEqual(len(self.sent()), 8)

    def test_two_second_stops_at_once_type_once(self):
        self.first_stop()
        payload = json.dumps(self.payload("Stop", transcript_path=str(self.transcript), stop_hook_active=True,
                                          last_assistant_message=f"/compact {FOCUS}"))
        env = dict(self.env, **TYPING_ENV)
        command = [str(self.claude), "-c", CLAUDE_PARENT, "claude", HOOK_FOLLOWS, sys.executable, str(HOOK), "Stop"]
        runs = [subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=env) for _ in range(2)]
        for run in runs:
            run.communicate(payload.encode())
        self.assertEqual(len([call for call in self.sent() if "-l" in call and call[-1].startswith("/compact")]), 1)

    def test_line_falls_back_to_the_newest_assistant_entry_of_the_transcript(self):
        reply = json.dumps({"type": "assistant", "message": {"content": [
            {"type": "text", "text": f"Saved.\n/compact {FOCUS}"}]}})
        side = json.dumps({"type": "assistant", "isSidechain": True, "message": {"content": [
            {"type": "text", "text": "/compact from a sub-agent"}]}})
        write_transcript(self.transcript, [usage_line(300000), reply, side])
        self.first_stop()
        self.second_stop(message=None)
        self.assertEqual(self.sent()[0][-1], f"/compact {FOCUS}")

    def test_queued_words_quoted_in_the_transcript_still_type(self):
        above = self.base / "above.txt"
        above.write_text('Hint: "Press up to edit queued messages", status "Queued · ctrl+x ctrl+s".\n',
                         encoding="utf-8")
        self.first_stop()
        self.assertSilent(self.second_stop(FAKE_CAPTURE_ABOVE=str(above)))
        self.assertEqual(self.submitted()[0], f"/compact {FOCUS}")


class GuardTests(AutoTypeCase):
    def test_without_keel_autotype_1_the_session_gets_the_nudge_only(self):
        for value in (None, "", "0", "true", "yes", " 1"):
            with self.subTest(value=value):
                decision = self.first_stop(KEEL_AUTOTYPE=value)
                self.assertIn("ask the user to run it", decision["reason"])
                self.assertNotIn("types", decision["systemMessage"])
                self.assertNothingTyped(self.second_stop(KEEL_AUTOTYPE=value))
                self.run_hook(self.payload("SessionStart", source="compact"))

    def test_outside_tmux_the_session_gets_the_nudge_only(self):
        for env in ({"TMUX": None}, {"TMUX_PANE": None}, {"TMUX_PANE": "7"}, {"TMUX_PANE": "%7;ls"}):
            with self.subTest(env=env):
                self.assertIn("ask the user", self.first_stop(**env)["reason"])
                self.assertNothingTyped(self.second_stop(**env))
                self.run_hook(self.payload("SessionStart", source="compact"))

    def test_with_tmux_down_nothing_is_typed(self):
        self.first_stop()
        self.assertNothingTyped(self.second_stop(FAKE_TMUX_DOWN="1"))

    def test_outside_a_claude_process_or_under_a_nested_claude_nothing_is_typed(self):
        for parents in (0, 2):
            with self.subTest(parents=parents):
                self.renudge()
                self.assertNothingTyped(self.second_stop(claude_parents=parents))

    def test_a_print_run_never_types(self):
        for flags in (("-p",), ("--print",), ("--print=text",), ("-cp",)):
            with self.subTest(flags=flags):
                self.renudge()
                self.assertNothingTyped(self.second_stop(claude_args=flags))

    def test_a_print_word_anywhere_or_unreadable_arguments_mean_no_typing(self):
        for args, env in ((("--", "-p"), {}), (("--append-system-prompt", "treat", "--", "as", "data", "-p", "hi"), {}),
                          ((), {"FAKE_ARGS_FAIL": "1"})):
            with self.subTest(args=args, env=env):
                self.renudge()
                self.assertNothingTyped(self.second_stop(claude_args=args, **env))

    def test_a_pane_in_copy_mode_or_with_synchronized_input_gets_nothing(self):
        for env in ({"FAKE_PANE_IN_MODE": "1"}, {"FAKE_PANE_SYNC": "1"}):
            with self.subTest(env=env):
                self.renudge()
                self.assertNothingTyped(self.second_stop(**env))

    def test_a_pane_that_is_not_an_ancestor_gets_nothing(self):
        for pid in ("999999999", "junk"):
            with self.subTest(pid=pid):
                self.renudge()
                self.assertNothingTyped(self.second_stop(FAKE_PANE_PID=pid))

    def test_a_claude_outside_the_terminals_foreground_gets_nothing(self):
        self.first_stop()
        self.assertNothingTyped(self.second_stop(FAKE_BACKGROUND="1"))

    def test_a_claude_that_leaves_the_foreground_after_the_compact_line_gets_no_resume_prompt(self):
        self.first_stop()
        self.assertSilent(self.second_stop(FAKE_SUSPEND_AFTER_ENTER="1"))
        self.assertEqual(self.sent(), [["send-keys", "-t", PANE, "-l", f"/compact {FOCUS}"],
                                       ["send-keys", "-t", PANE, "Enter"]])

    def test_a_claude_that_leaves_the_foreground_after_the_typing_gets_no_enter(self):
        self.first_stop()
        self.assertSilent(self.second_stop(FAKE_SUSPEND_AFTER_TYPING="1"))
        self.assertEqual(self.sent(), [["send-keys", "-t", PANE, "-l", f"/compact {FOCUS}"]])
        self.assertEqual(self.submitted(), [])

    def test_a_program_that_takes_the_foreground_while_keel_looks_at_the_box_gets_no_enter(self):
        self.first_stop()
        self.assertSilent(self.second_stop(FAKE_SUSPEND_DURING_LOOK="1"))
        self.assertEqual(self.sent(), [["send-keys", "-t", PANE, "-l", f"/compact {FOCUS}"]])
        self.assertEqual(self.submitted(), [])

    def test_a_key_pressed_while_keel_checks_the_pane_cancels_the_enter(self):
        self.first_stop()
        self.assertSilent(self.second_stop(FAKE_KEY_DURING_CHECK="1"))
        self.assertEqual(self.sent(), [["send-keys", "-t", PANE, "-l", f"/compact {FOCUS}"]])
        self.assertEqual(self.submitted(), [])

    def test_a_narrow_columns_setting_does_not_hide_a_print_flag(self):
        self.first_stop()
        self.assertNothingTyped(self.second_stop(claude_args=("--model", "m" * 200, "-p"), COLUMNS="40"))

    def test_one_attempt_per_nudge_and_none_after_the_nudged_turn(self):
        draft = self.base / "draft.txt"
        draft.write_text(BORDER + "\x1b[39m❯ hello draft\n" + BORDER, encoding="utf-8")
        self.first_stop()
        self.assertNothingTyped(self.second_stop(FAKE_CAPTURE=str(draft)))
        self.assertNothingTyped(self.second_stop())
        self.renudge()
        self.assertSilent(self.stop(lines=[usage_line(300000)], env=TYPING_ENV))
        self.assertNothingTyped(self.second_stop())

    def test_a_compaction_while_the_switch_is_off_still_ends_the_nudge(self):
        self.first_stop()
        off = {"CLAUDE_PLUGIN_OPTION_COMPACTION": "false"}
        self.assertSilent(self.run_hook(self.payload("SessionStart", source="compact"), env=off))
        self.assertFalse(self.state.with_suffix(".nudged").exists())
        self.assertNothingTyped(self.second_stop())
        self.first_stop()

    def test_a_draft_or_a_queued_user_message_gets_nothing(self):
        drafts = {
            "draft": BORDER + "\x1b[39m❯ hello draft\n" + BORDER,
            "blank first line": BORDER + "\x1b[39m❯ \n  second line\n" + BORDER,
            "draft in colour 2": BORDER + "\x1b[39m❯ \x1b[38;5;2m/model\x1b[39m\n" + BORDER,
            "draft after dim off": BORDER + "\x1b[39m❯ \x1b[2mTry\x1b[22mtyped\n" + BORDER,
            "queued hint": BORDER + "\x1b[39m❯ \x1b[2mPress up to edit queued messages\x1b[0m\n" + BORDER,
            "queued line": "Queued · ctrl+x ctrl+s to send now\n" + BORDER + "\x1b[39m❯ \n" + BORDER,
            "no input line": "Compacting conversation…\n",
            "draft ending in a lone prompt": BORDER + "\x1b[39m❯ my draft\n  ❯\n" + BORDER,
            "prompt without a top border": "notes ❯ \n" + BORDER,
            "box without a bottom border": BORDER + "\x1b[39m❯ \n",
            "draft ending in pasted box rows": BORDER + "\x1b[39m❯ pasted:\n  " + "─" * 30 + "\n  ❯ \n" + BORDER,
            "draft holding a pasted box": BORDER + "\x1b[39m❯ a\n  " + "─" * 30 + "\n  ❯ \n  " + "─" * 30
                                          + "\n  b\n" + BORDER,
            "draft below a pasted rule": BORDER + "\x1b[39m❯ \n  " + "─" * 30 + "\n  b\n" + BORDER,
        }
        for name, capture in drafts.items():
            with self.subTest(name):
                self.renudge()
                path = self.base / "capture.txt"
                path.write_text(capture, encoding="utf-8")
                self.assertNothingTyped(self.second_stop(FAKE_CAPTURE=str(path)))

    def test_a_bad_or_missing_line_gets_nothing(self):
        for message in ("All done.", f"/compact {FOCUS}\nThanks!", "/compact ", "/compact \x1b[31mred",
                        "/compact " + "x" * 301, "/compact a b", "/compact a‮b", "/compact a\tb",
                        "/compacts x", "", None):
            with self.subTest(message=message):
                self.renudge()
                self.assertNothingTyped(self.second_stop(message=message))

    def test_a_keystroke_between_typing_and_enter_cancels_the_enter(self):
        for env in ({"FAKE_USER_KEYS": "x"}, {"FAKE_USER_KEYS": "\nx"},
                    {"FAKE_USER_EDIT": json.dumps(["/compact", "/com pact"])},
                    {"FAKE_USER_EDIT": json.dumps(["plan", "pl an"])},
                    {"FAKE_USER_EDIT": json.dumps(["M2 tests", "M2\n\ntests"])}):
            with self.subTest(env=env):
                self.renudge()
                self.assertSilent(self.second_stop(**env))
                self.assertEqual(self.sent(), [["send-keys", "-t", PANE, "-l", f"/compact {FOCUS}"]])
                self.assertEqual(self.submitted(), [])

    def test_a_long_line_wrapped_by_the_box_still_gets_its_enter(self):
        focus = "plan plans/plan-x.md, milestone M2, current step: the guard tests, next action: wire the hook"
        for env in ({"FAKE_WRAP": "30"}, {"FAKE_WRAP": "30", "FAKE_WRAP_WORDS": "1"}):
            with self.subTest(env=env):
                self.renudge()
                self.assertSilent(self.second_stop(message=f"/compact {focus}", **env))
                self.assertEqual(self.submitted()[0], f"/compact {focus}")

    def test_compaction_switched_off_types_nothing(self):
        self.first_stop()
        self.assertNothingTyped(self.second_stop(CLAUDE_PLUGIN_OPTION_COMPACTION="false"))


class WithoutPsTests(AutoTypeCase):
    def setUp(self):
        super().setUp()
        bin_dir = self.claude.parent
        (bin_dir / "ps").unlink()
        (bin_dir / "git").symlink_to(shutil.which("git"))
        self.env["PATH"] = str(bin_dir)

    def hook_stderr(self, payload, *argv, claude_parents=0):
        command = [sys.executable, str(HOOK), *argv]
        for _ in range(claude_parents):
            command = [str(self.claude), "-c", CLAUDE_PARENT, "claude", HOOK_FOLLOWS] + command
        run = subprocess.run(command, input=json.dumps(payload), capture_output=True, text=True,
                             env=dict(self.env, **TYPING_ENV), cwd=str(self.base))
        return run.returncode, run.stderr

    def test_without_ps_the_hook_still_nudges_types_nothing_and_exits_0_quietly(self):
        self.first_stop()
        self.assertNothingTyped(self.second_stop())
        self.assertNothingTyped(self.second_stop(message=f"/compact {FOCUS}"))
        stop = self.payload("Stop", transcript_path=str(self.transcript), stop_hook_active=True,
                            last_assistant_message=f"/compact {FOCUS}")
        self.assertEqual(self.hook_stderr(stop, "Stop", claude_parents=1), (0, ""))
        self.assertEqual(self.hook_stderr(self.payload("PreCompact", trigger="manual"), "PreCompact"), (0, ""))
        self.assertEqual(self.hook_stderr(self.payload("SessionStart", source="compact"), "SessionStart"), (0, ""))
        self.assertEqual(self.sent(), [])


if __name__ == "__main__":
    unittest.main()
