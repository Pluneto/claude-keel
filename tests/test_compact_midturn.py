import json
import os
import shutil
import threading
import time
import unittest

from compact_support import PANE, SID, HookCase, live_state_dir, usage_line, write_state, write_transcript

NUDGED_PROMPT = "33333333-3333-3333-3333-333333333333"
LATER_PROMPT = "44444444-4444-4444-4444-444444444444"


class MidTurnSaveTests(HookCase):
    def batch_payload(self, tokens=300000, responses=("ok",), **extra):
        write_transcript(self.transcript, [usage_line(tokens)])
        calls = [{"tool_name": "Read", "tool_input": {}, "tool_use_id": f"toolu_{n}", "tool_response": response}
                 for n, response in enumerate(responses)]
        return self.payload("PostToolBatch", transcript_path=str(self.transcript), tool_calls=calls, **extra)

    def batch(self, tokens=300000, responses=("ok",), env=None, **extra):
        return self.run_hook(self.batch_payload(tokens, responses, **extra), "PostToolBatch", env=env)

    def ask(self, result):
        code, out = result
        self.assertEqual(code, 0)
        self.assertTrue(out, "expected a mid-turn ask, got nothing")
        body = json.loads(out)
        self.assertNotIn("decision", body)
        self.assertNotIn("continue", body)
        self.assertEqual(body["hookSpecificOutput"]["hookEventName"], "PostToolBatch")
        return body["hookSpecificOutput"]["additionalContext"]

    @property
    def saved(self):
        return self.config / "live-state" / f"{SID}.saved"

    def test_below_the_point_says_nothing(self):
        self.assertSilent(self.batch(tokens=250000))
        self.assertFalse(self.saved.exists())

    def test_past_the_point_asks_to_save_and_keep_working(self):
        text = self.ask(self.batch(tokens=310000))
        self.assertIn("310", text)
        self.assertIn(str(self.fallback), text)
        for line in ("Updated:", "Plan:", "Resume:"):
            self.assertIn(line, text)
        self.assertIn("do not end your turn", text)
        self.assertIn("do not write a `/compact` line", text)
        self.assertTrue(self.saved.exists())

    def test_asks_once_per_compaction(self):
        self.ask(self.batch(tokens=310000))
        self.assertSilent(self.batch(tokens=330000))
        self.run_hook(self.payload("SessionStart", source="compact"))
        self.assertFalse(self.saved.exists())
        self.ask(self.batch(tokens=340000))

    def test_subagent_batches_are_never_asked(self):
        self.assertSilent(self.batch(tokens=390000, agent_id="agent-1"))
        self.assertFalse(self.saved.exists())

    def test_compaction_switched_off_says_nothing(self):
        self.assertSilent(self.batch(tokens=390000, env={"CLAUDE_PLUGIN_OPTION_COMPACTION": "false"}))
        self.assertFalse(self.saved.exists())

    def test_the_batch_output_counts_toward_the_point(self):
        self.assertSilent(self.batch(tokens=290000, responses=("x" * 20000,)))
        self.ask(self.batch(tokens=290000, responses=("x" * 15000, [{"type": "text", "text": "y" * 15000}])))

    def test_the_turn_end_nudge_still_comes_after_a_mid_turn_ask(self):
        self.ask(self.batch(tokens=310000))
        self.assertEqual(self.decision(self.stop(tokens=320000))["decision"], "block")

    def test_nudge_tokens_option_sets_the_point(self):
        self.ask(self.batch(tokens=60000, env={"CLAUDE_PLUGIN_OPTION_NUDGE_TOKENS": "50000"}))

    def test_the_familys_entry_sets_the_point(self):
        env = {"CLAUDE_PLUGIN_OPTION_NUDGE_TOKENS_BY_MODEL": "opus=80000", "CLAUDE_PLUGIN_OPTION_NUDGE_TOKENS": "30000"}
        self.assertSilent(self.batch(tokens=50000, env=env))
        self.ask(self.batch(tokens=90000, env=env))

    def test_records_the_point_for_the_status_line(self):
        self.batch(tokens=100000)
        self.assertEqual((self.config / "live-state" / f"{SID}.nudge-at").read_text().strip(), "300000")

    def test_after_the_ask_it_runs_no_git(self):
        self.ask(self.batch(tokens=310000))
        log = self.base / "git.log"
        stub = self.base / "bin" / "git"
        stub.write_text(f"#!/bin/sh\necho \"$*\" >> '{log}'\nexec '{shutil.which('git')}' \"$@\"\n")
        stub.chmod(0o755)
        self.assertSilent(self.batch(tokens=330000))
        self.assertFalse(log.exists(), log.read_text() if log.exists() else "")

    def calling_entry(self, tokens):
        entry = json.loads(usage_line(tokens))
        entry["message"]["content"] = [{"type": "tool_use", "id": "toolu_0", "name": "Read", "input": {}}]
        return json.dumps(entry)

    def test_waits_for_the_reply_that_called_the_batch_near_the_point(self):
        payload = self.batch_payload(tokens=285000)
        late = threading.Timer(0.3, lambda: self.transcript.open("a").write(self.calling_entry(301000) + "\n"))
        late.start()
        self.addCleanup(late.cancel)
        self.assertIn("Context is 3010", self.ask(self.run_hook(payload, "PostToolBatch")))

    def test_the_calling_reply_output_counts_toward_the_point(self):
        entry = json.loads(usage_line(290000))
        entry["message"]["usage"]["output_tokens"] = 12000
        write_transcript(self.transcript, [json.dumps(entry)])
        payload = self.payload("PostToolBatch", transcript_path=str(self.transcript), tool_calls=[])
        self.ask(self.run_hook(payload, "PostToolBatch"))

    def test_goes_on_after_a_second_when_the_reply_never_arrives(self):
        start = time.monotonic()
        self.assertSilent(self.batch(tokens=280000, responses=("x" * 20000,)))
        self.assertLess(time.monotonic() - start, 3)

    def test_without_a_transcript_says_nothing(self):
        payload = self.payload("PostToolBatch", tool_calls=[])
        self.assertSilent(self.run_hook(payload, "PostToolBatch"))

    def test_during_the_hand_over_turn_it_stays_silent_and_keeps_the_ask(self):
        self.decision(self.stop(tokens=310000, prompt_id=NUDGED_PROMPT))
        self.assertSilent(self.batch(tokens=312000, prompt_id=NUDGED_PROMPT))
        self.assertSilent(self.batch(tokens=314000, prompt_id=NUDGED_PROMPT))
        self.ask(self.batch(tokens=320000, prompt_id=LATER_PROMPT))

    def test_after_an_ignored_nudge_a_later_turn_is_asked_once(self):
        typing = {"KEEL_AUTOTYPE": "1", "TMUX": "/tmp/keel-fake-tmux,1,0", "TMUX_PANE": PANE}
        for name, env in (("typing not allowed", {}), ("typing allowed", typing)):
            with self.subTest(name):
                self.run_hook(self.payload("SessionStart", source="compact"))
                self.decision(self.stop(tokens=310000, env=env, prompt_id=NUDGED_PROMPT))
                end = self.payload("Stop", transcript_path=str(self.transcript), stop_hook_active=True,
                                   last_assistant_message="Saved.\n/compact next: M2", prompt_id=NUDGED_PROMPT)
                self.assertSilent(self.run_hook(end, "Stop", env=env, claude_parents=1))
                self.assertEqual(self.submitted(), ["/compact next: M2"] if env else [])
                self.ask(self.batch(tokens=320000, env=env, prompt_id=LATER_PROMPT))
                self.assertSilent(self.batch(tokens=330000, env=env, prompt_id=LATER_PROMPT))

    def test_after_an_interrupted_hand_over_a_new_turn_is_asked(self):
        self.decision(self.stop(tokens=310000, prompt_id=NUDGED_PROMPT))
        self.ask(self.batch(tokens=320000, prompt_id=LATER_PROMPT))

    def test_without_a_usable_prompt_id_a_batch_after_the_nudge_is_asked(self):
        for name, extra in (("missing", {}), ("null", {"prompt_id": None}), ("number", {"prompt_id": 7})):
            with self.subTest(name):
                self.run_hook(self.payload("SessionStart", source="compact"))
                self.decision(self.stop(tokens=310000, **extra))
                self.ask(self.batch(tokens=312000, **extra))


class AutoCompactionNoteTests(HookCase):
    def compact(self, trigger):
        self.run_hook(self.payload("PreCompact", trigger=trigger))
        code, out = self.run_hook(self.payload("SessionStart", source="compact"))
        self.assertEqual(code, 0)
        return json.loads(out)["hookSpecificOutput"]["additionalContext"] if out else ""

    def state(self, body="Milestone: M1\n"):
        return write_state(self.config / "live-state", SID, body, self.plan)

    def age(self, path, seconds):
        stamp = path.stat().st_mtime - seconds
        os.utime(path, (stamp, stamp))

    def test_after_an_auto_compaction_claude_tells_the_user(self):
        self.state()
        text = self.compact("auto")
        self.assertIn("compacted this conversation automatically", text)
        self.assertIn("Start your next message with one line", text)
        self.assertIn("resumed from the live-state file", text)
        self.assertIn("Milestone: M1", text)

    def test_a_manual_compaction_gets_no_note(self):
        self.state()
        text = self.compact("manual")
        self.assertNotIn("automatically", text)
        self.assertTrue(text.startswith("Live state restored after compaction"), text[:80])

    def test_auto_compaction_without_a_file_still_tells_the_user(self):
        text = self.compact("auto")
        self.assertIn("compacted this conversation automatically", text)
        self.assertIn("no live-state file was saved", text)
        self.assertNotIn("Live state restored", text)

    def test_manual_compaction_without_a_file_stays_silent(self):
        self.assertEqual(self.compact("manual"), "")

    def test_a_file_not_updated_since_the_last_compaction_is_never_called_fresh(self):
        path = self.state()
        self.age(path, 120)
        self.compact("manual")
        text = self.compact("auto")
        self.assertIn("not updated since the compaction before", text)
        self.assertNotIn("resumed from the live-state file", text)
        self.assertIn("where the summary holds newer facts, follow those", text)

    def test_a_file_written_since_the_last_compaction_is_fresh(self):
        path = self.state()
        self.age(path, 120)
        self.compact("manual")
        self.state("Milestone: M2\n")
        text = self.compact("auto")
        self.assertIn("resumed from the live-state file", text)
        self.assertNotIn("not updated", text)

    def test_the_note_is_read_once(self):
        self.state()
        self.compact("auto")
        code, out = self.run_hook(self.payload("SessionStart", source="compact"))
        self.assertNotIn("automatically", out)

    def test_a_live_state_folder_keel_cannot_write_still_restores(self):
        path = write_state(live_state_dir(self.repo), SID, "Milestone: IN-GIT\n", self.plan)
        self.config.mkdir(parents=True, exist_ok=True)
        (self.config / "live-state").write_text("not a folder")
        code, out = self.run_hook(self.payload("PreCompact", trigger="auto"))
        self.assertIn(str(path), out)
        self.assertIn("Milestone: IN-GIT", self.compact("auto") or "")

    def test_an_oversized_file_with_the_note_and_pins_stays_within_the_cap(self):
        self.state("".join(f"Fact {n}: " + "x" * 80 + "\n" for n in range(400)))
        text = self.compact("auto")
        self.assertIn("automatically", text)
        self.assertLessEqual(len(text), 9500)
        self.assertIn("Fact 0:", text)


if __name__ == "__main__":
    unittest.main()
