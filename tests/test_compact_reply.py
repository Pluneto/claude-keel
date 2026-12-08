import json
import threading
import time
import unittest

from compact_support import SID, HookCase, usage_line, write_transcript

REPLY = "Read the file: it has three sections."
GIVE_UP = 1.5
NO_WAIT = 0.8


def reply_line(total, text, model="claude-opus-5-5", sidechain=False, blocks=None):
    entry = json.loads(usage_line(total, sidechain=sidechain, model=model))
    entry["message"]["stop_reason"] = "end_turn"
    entry["message"]["content"] = blocks if blocks is not None else [{"type": "text", "text": text}]
    return json.dumps(entry)


def user_line(text):
    return json.dumps({"type": "user", "isSidechain": False, "message": {"role": "user", "content": text}})


class ReplyWaitTests(HookCase):
    def setUp(self):
        super().setUp()
        self.live = self.config / "live-state"
        self.nudge_at = self.live / f"{SID}.nudge-at"
        self.marker = self.fallback.with_suffix(".nudged")
        # The previous turn ran on a 200K model (nudge point 150,000) at 20,000 tokens; this turn's reply, on a
        # 1M model on auto (point 300,000), is what Claude Code has not written yet when the hook starts.
        write_transcript(self.transcript, [user_line("Hello"), reply_line(20000, "Hi.", model="claude-haiku-4-5"),
                                           user_line("Read the big file")])

    def point(self):
        return self.nudge_at.read_text(encoding="utf-8").strip() if self.nudge_at.exists() else None

    def append_later(self, delay, *lines):
        def write():
            with open(self.transcript, "a", encoding="utf-8") as handle:
                handle.write("".join(line + "\n" for line in lines))
        timer = threading.Timer(delay, write)
        timer.start()
        self.addCleanup(timer.join)
        self.addCleanup(timer.cancel)

    def timed_stop(self, message=REPLY, **extra):
        payload = self.payload("Stop", transcript_path=str(self.transcript), **dict({"stop_hook_active": False},
                                                                                     **extra))
        if message is not None:
            payload["last_assistant_message"] = message
        start = time.monotonic()
        result = self.run_hook(payload, "Stop")
        return result, time.monotonic() - start

    def test_a_reply_written_after_the_hook_starts_still_nudges_on_that_turn(self):
        self.append_later(0.15, reply_line(300000, REPLY))
        result, elapsed = self.timed_stop()
        self.assertIn("Context is 300000 tokens", self.decision(result)["reason"])
        self.assertEqual(self.point(), "300000")
        self.assertLess(elapsed, GIVE_UP)

    def test_the_text_blocks_of_the_reply_are_joined_and_compared_stripped(self):
        blocks = [{"type": "thinking", "thinking": "plan"}, {"type": "text", "text": "Read the file: "},
                  {"type": "text", "text": "it has three sections.\n"}]
        self.append_later(0.15, reply_line(300000, "", blocks=blocks))
        result, _ = self.timed_stop(message="\n" + REPLY + "  ")
        self.assertTrue(self.decision(result))
        self.assertEqual(self.point(), "300000")

    def test_the_wait_ends_on_the_reply_not_on_earlier_entries_of_the_turn(self):
        tool_call = reply_line(250000, "", blocks=[{"type": "tool_use", "id": "t1", "name": "Read", "input": {}}])
        self.append_later(0.05, tool_call)
        self.append_later(0.3, user_line("tool result"), reply_line(300000, REPLY))
        result, _ = self.timed_stop()
        self.assertIn("Context is 300000 tokens", self.decision(result)["reason"])

    def test_a_sidechain_reply_with_the_same_text_does_not_end_the_wait(self):
        self.append_later(0.05, reply_line(900000, REPLY, sidechain=True))
        self.append_later(0.3, reply_line(300000, REPLY))
        result, _ = self.timed_stop()
        self.assertIn("Context is 300000 tokens", self.decision(result)["reason"])

    def test_a_reply_that_never_arrives_gives_up_with_what_is_there(self):
        result, elapsed = self.timed_stop()
        self.assertSilent(result)
        self.assertEqual(self.point(), "150000")
        self.assertLess(elapsed, GIVE_UP)
        self.assertGreater(elapsed, 0.9)

    def test_a_reply_already_written_does_not_wait(self):
        with open(self.transcript, "a", encoding="utf-8") as handle:
            handle.write(reply_line(300000, REPLY) + "\n")
        result, elapsed = self.timed_stop()
        self.assertTrue(self.decision(result))
        self.assertLess(elapsed, NO_WAIT)

    def test_without_a_usable_last_assistant_message_the_hook_does_not_wait(self):
        for message in (None, "", " \n ", 42, ["Hi."], {"text": REPLY}):
            with self.subTest(message=message):
                result, elapsed = self.timed_stop(message=message)
                self.assertSilent(result)
                self.assertEqual(self.point(), "150000")
                self.assertLess(elapsed, NO_WAIT)

    def test_a_reply_larger_than_the_tail_chunk_is_still_matched(self):
        long_reply = "word " * 40000
        self.append_later(0.15, reply_line(300000, long_reply))
        result, elapsed = self.timed_stop(message=long_reply)
        self.assertTrue(self.decision(result))
        self.assertLess(elapsed, GIVE_UP)

    def test_a_subagent_stop_does_not_wait(self):
        result, elapsed = self.timed_stop(agent_id="agent-1")
        self.assertSilent(result)
        self.assertIsNone(self.point())
        self.assertLess(elapsed, NO_WAIT)

    def test_the_stop_after_a_nudge_does_not_wait(self):
        self.marker.parent.mkdir(parents=True, exist_ok=True)
        self.marker.write_text("300000")
        for active in (True, False):
            with self.subTest(stop_hook_active=active):
                result, elapsed = self.timed_stop(stop_hook_active=active)
                self.assertSilent(result)
                self.assertLess(elapsed, NO_WAIT)
        self.marker.unlink()
        result, elapsed = self.timed_stop(stop_hook_active=True)
        self.assertSilent(result)
        self.assertIsNone(self.point())
        self.assertLess(elapsed, NO_WAIT)


if __name__ == "__main__":
    unittest.main()
