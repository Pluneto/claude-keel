import json
import unittest
from pathlib import Path

from compact_support import (OTHER_SID, SID, HookCase, git, live_state_dir, usage_line, write_plan, write_state,
                             write_transcript)

EVENTS = ("PreCompact", "SessionStart", "Stop")


class NoOpTests(HookCase):
    def test_agent_id_in_input_is_ignored(self):
        write_state(self.config / "live-state", SID, "Milestone: M1\n", self.plan)
        for event in EVENTS:
            self.assertSilent(self.run_hook(self.payload(event, agent_id="agent-1", source="compact")))
        self.assertSilent(self.stop(agent_id="agent-1"))

    def test_file_of_another_session_is_ignored(self):
        write_state(self.config / "live-state", OTHER_SID, "Milestone: M1\n", self.plan)
        for event in ("PreCompact", "SessionStart"):
            self.assertSilent(self.run_hook(self.payload(event, source="compact")))

    def test_garbage_input_never_fails(self):
        self.assertSilent(self.run_hook(None, "Stop", raw_input="not json {"))
        self.assertSilent(self.run_hook(None, raw_input=""))
        self.assertSilent(self.run_hook(None, "Stop", raw_input="[1, 2]"))

    def test_session_id_cannot_escape_the_live_state_dir(self):
        write_state(self.config / "live-state", SID, "Milestone: M1\n", self.plan)
        for bad in ("../live-state/" + SID, "..", ".hidden", ""):
            self.assertSilent(self.run_hook(dict(self.payload("PreCompact"), session_id=bad)))
            self.assertSilent(self.stop(session_id=bad))

    def test_unknown_event_is_silent(self):
        write_state(self.config / "live-state", SID, "Milestone: M1\n", self.plan)
        self.assertSilent(self.run_hook(self.payload("PostCompact")))

    def test_compaction_switched_off_silences_every_event(self):
        write_state(self.config / "live-state", SID, "Milestone: M1\n", self.plan)
        off = {"CLAUDE_PLUGIN_OPTION_COMPACTION": "false"}
        for event in ("PreCompact", "SessionStart"):
            self.assertSilent(self.run_hook(self.payload(event, source="compact"), event, env=off))
        self.assertSilent(self.stop(env=off))
        self.assertFalse(self.fallback.with_suffix(".nudged").exists())

    def test_compaction_switch_true_or_missing_means_on(self):
        self.assertEqual(self.decision(self.stop(env={"CLAUDE_PLUGIN_OPTION_COMPACTION": "true"}))["decision"], "block")
        self.run_hook(self.payload("SessionStart", source="compact"))
        self.assertEqual(self.decision(self.stop())["decision"], "block")


class PreCompactTests(HookCase):
    def test_prints_summary_instructions(self):
        path = write_state(self.config / "live-state", SID, "Milestone: M1\n", self.plan)
        for trigger in ("manual", "auto"):
            code, out = self.run_hook(self.payload("PreCompact", trigger=trigger))
            self.assertEqual(code, 0)
            self.assertIn(str(path), out)
            self.assertIn("2026-11-16T10:00:00Z", out)
            self.assertIn("newer", out)
            for kept in ("rules", "open questions", "next action"):
                self.assertIn(kept, out.lower())
            self.assertIn("drop", out.lower())
            for t3_word in ("orchestrator", "children", "t3_thread_send"):
                self.assertNotIn(t3_word, out)

    def test_event_from_argument_when_input_has_none(self):
        write_state(self.config / "live-state", SID, "Milestone: M1\n", self.plan)
        payload = self.payload("PreCompact")
        del payload["hook_event_name"]
        code, out = self.run_hook(payload, "PreCompact")
        self.assertEqual(code, 0)
        self.assertIn("live-state", out)

    def test_without_a_file_is_silent(self):
        self.assertSilent(self.run_hook(self.payload("PreCompact", trigger="manual")))


class SessionStartTests(HookCase):
    def inject(self, cwd=None, **extra):
        payload = dict(self.payload("SessionStart", source="compact"), **extra)
        if cwd is not None:
            payload["cwd"] = str(cwd)
        code, out = self.run_hook(payload)
        self.assertEqual(code, 0)
        body = json.loads(out)["hookSpecificOutput"]
        self.assertEqual(body["hookEventName"], "SessionStart")
        return body["additionalContext"]

    def state(self, body, plan=None, **kwargs):
        return write_state(self.config / "live-state", SID, body, plan or self.plan, **kwargs)

    def test_small_file_header_state_and_build_log_tail(self):
        plan = write_plan(self.repo, [f"- build line {n}" for n in range(1, 8)])
        path = self.state("Milestone: M3 next action: review\n", plan)
        text = self.inject()
        self.assertTrue(text.startswith("Live state restored after compaction"), text[:80])
        header = text.split("\n\n", 1)[0]
        self.assertIn(str(path), header)
        self.assertIn(str(plan), header)
        self.assertIn("2026-11-16T10:00:00Z", header)
        self.assertIn("Milestone: M3 next action: review", text)
        for kept in range(3, 8):
            self.assertIn(f"- build line {kept}", text)
        for dropped in (1, 2):
            self.assertNotIn(f"- build line {dropped}\n", text + "\n")
        self.assertNotIn("Read ", header)

    def test_oversized_file_keeps_header_marks_cut_and_stays_under_10k(self):
        path = self.state("".join(f"Fact {n}: " + "x" * 80 + "\n" for n in range(400)))
        text = self.inject()
        self.assertLess(len(text), 10000)
        header = text.split("\n\n", 1)[0]
        self.assertIn(str(path), header)
        self.assertIn("cut", header)
        self.assertIn("Read", header)
        self.assertIn("Fact 0:", text)
        self.assertNotIn("Fact 399:", text)

    def test_overlong_updated_line_cannot_push_the_injection_past_10k(self):
        path = self.state("Fact: kept\n", updated="2026-11-16T10:00:00Z" + "x" * 12000)
        text = self.inject()
        self.assertLess(len(text), 10000)
        header = text.split("\n\n", 1)[0]
        self.assertIn(str(path), header)
        self.assertIn("2026-11-16T10:00:00Z", header)
        self.assertIn("Read", header)

    def test_build_log_line_starting_with_a_hash_does_not_end_the_section(self):
        plan = write_plan(self.repo, ["- M1 done", "#29 merged", "- M2 done", "- M3 done"])
        self.state("Fact: kept\n", plan)
        text = self.inject()
        for line in ("- M1 done", "#29 merged", "- M2 done", "- M3 done"):
            self.assertIn(line, text)

    def test_non_ascii_is_not_escaped(self):
        self.state("Rules from the user: café — always\n")
        self.assertIn("café — always", self.inject())

    def test_long_build_log_line_is_cut_to_300_chars_and_flagged(self):
        plan = write_plan(self.repo, ["- " + "y" * 600])
        self.state("Milestone: M1\n", plan)
        text = self.inject()
        self.assertIn("y" * 290, text)
        self.assertNotIn("y" * 301, text)
        self.assertIn("Read", text.split("\n\n", 1)[0])

    def test_plan_without_build_log(self):
        plan = write_plan(self.repo, None)
        self.state("Milestone: M1\n", plan)
        text = self.inject()
        self.assertIn("Milestone: M1", text)
        self.assertNotIn("Build log", text)

    def test_missing_plan_file(self):
        missing = self.base / "gone.md"
        self.state("Milestone: M1\n", missing)
        text = self.inject()
        self.assertIn(str(missing), text)
        self.assertIn("Milestone: M1", text)

    def test_file_without_plan_line(self):
        self.fallback.parent.mkdir(parents=True)
        self.fallback.write_text("Updated: 2026-11-16T10:00:00Z\nMilestone: M1\n", encoding="utf-8")
        self.assertIn("Milestone: M1", self.inject())

    def test_other_session_start_sources_are_silent(self):
        self.state("Milestone: M1\n")
        for source in ("startup", "resume", "clear"):
            self.assertSilent(self.run_hook(self.payload("SessionStart", source=source)))

    def test_clears_the_nudge_and_typed_markers(self):
        self.state("Milestone: M1\n")
        for suffix in (".nudged", ".queued"):
            self.fallback.with_suffix(suffix).write_text("1")
        self.inject()
        for suffix in (".nudged", ".queued"):
            self.assertFalse(self.fallback.with_suffix(suffix).exists())

    def linked_worktree(self):
        linked = self.base / "linked"
        git(self.repo, "worktree", "add", "-q", "-b", "side", str(linked))
        return linked

    def test_an_existing_file_in_the_common_git_dir_is_used_from_a_linked_worktree(self):
        linked = self.linked_worktree()
        self.assertEqual(live_state_dir(linked), self.repo / ".git" / "live-state")
        write_state(live_state_dir(linked), SID, "Milestone: LINKED\n", self.plan)
        self.assertIn("Milestone: LINKED", self.inject(cwd=linked))

    def test_file_survives_a_removed_and_recreated_worktree(self):
        linked = self.linked_worktree()
        write_state(live_state_dir(linked), SID, "Milestone: KEPT\n", self.plan)
        git(self.repo, "worktree", "remove", "--force", str(linked))
        git(self.repo, "worktree", "add", "-q", str(linked), "side")
        self.assertIn("Milestone: KEPT", self.inject(cwd=linked))

    def test_file_in_the_worktrees_own_git_dir_is_still_found(self):
        linked = self.linked_worktree()
        old = Path(git(linked, "rev-parse", "--absolute-git-dir")) / "live-state" / f"{SID}.md"
        old.parent.mkdir(parents=True)
        old.write_text("Updated: 2026-11-16T10:00:00Z\nMilestone: OLD PLACE\n", encoding="utf-8")
        self.assertIn("Milestone: OLD PLACE", self.inject(cwd=linked))
        write_state(live_state_dir(linked), SID, "Milestone: NEW PLACE\n", self.plan)
        self.assertIn("Milestone: NEW PLACE", self.inject(cwd=linked))


class StopTests(HookCase):
    def test_below_threshold_is_silent(self):
        self.assertSilent(self.stop(29999, env={"CLAUDE_PLUGIN_OPTION_NUDGE_TOKENS": "30000"}))
        self.assertFalse(self.fallback.with_suffix(".nudged").exists())

    def test_at_threshold_blocks_with_instructions(self):
        decision = self.decision(self.stop(30000, env={"CLAUDE_PLUGIN_OPTION_NUDGE_TOKENS": "30000"}))
        self.assertEqual(decision["decision"], "block")
        reason = decision["reason"]
        for needed in (str(self.fallback), "Updated:", "Plan:", "Resume: yes", "Resume: no", "/compact",
                       "30000", "no further tool calls"):
            self.assertIn(needed, reason)
        for t3_word in ("t3_thread_send", "T3"):
            self.assertNotIn(t3_word, reason)
        self.assertIn("/compact", decision["systemMessage"])
        self.assertTrue(self.fallback.with_suffix(".nudged").exists())
        self.assertFalse(self.fallback.exists())

    def test_context_is_input_plus_cache_read_plus_cache_creation(self):
        env = {"CLAUDE_PLUGIN_OPTION_NUDGE_TOKENS": "250000"}
        line = json.dumps({"type": "assistant", "message": {"usage": {
            "input_tokens": 150000, "cache_read_input_tokens": 60000, "cache_creation_input_tokens": 40000}}})
        self.assertEqual(self.decision(self.stop(lines=[line], env=env))["decision"], "block")
        self.fallback.with_suffix(".nudged").unlink()
        self.assertSilent(self.stop(lines=[line.replace("60000", "59999")], env=env))

    def test_uses_the_last_main_thread_assistant_line(self):
        lines = [usage_line(250000), usage_line(250000, sidechain=True), usage_line(50000),
                 usage_line(300000, sidechain=True), json.dumps({"type": "user", "message": {}})]
        self.assertSilent(self.stop(lines=lines, env={"CLAUDE_PLUGIN_OPTION_NUDGE_TOKENS": "60000"}))

    def test_nudge_tokens_option_sets_the_threshold(self):
        self.assertSilent(self.stop(5000, env={"CLAUDE_PLUGIN_OPTION_NUDGE_TOKENS": "6000"}))
        self.assertEqual(self.decision(self.stop(5000, env={"CLAUDE_PLUGIN_OPTION_NUDGE_TOKENS": "4000"}))["decision"],
                         "block")

    def test_nudge_tokens_option_written_as_a_float_counts(self):
        self.assertEqual(self.decision(self.stop(5000, env={"CLAUDE_PLUGIN_OPTION_NUDGE_TOKENS": "4000.0"}))["decision"],
                         "block")

    def test_unusable_nudge_tokens_falls_back_to_the_window(self):
        for bad in ("", "abc", "-5", "0", "nan", "inf"):
            with self.subTest(bad=bad):
                self.assertSilent(self.stop(5000, env={"CLAUDE_PLUGIN_OPTION_NUDGE_TOKENS": bad}))

    def test_the_old_test_variable_is_not_read(self):
        self.assertSilent(self.stop(5000, env={"COMPACT_NUDGE_TOKENS": "4000"}))

    def test_stop_hook_active_without_a_nudge_is_silent(self):
        payload = dict(self.stop_payload(300000), stop_hook_active=True)
        self.assertSilent(self.run_hook(payload, "Stop"))

    def test_nudges_once_per_compaction(self):
        self.assertEqual(self.decision(self.stop())["decision"], "block")
        self.assertSilent(self.stop())
        self.run_hook(self.payload("SessionStart", source="compact"))
        self.assertEqual(self.decision(self.stop())["decision"], "block")

    def test_big_line_before_a_compact_boundary_does_not_count(self):
        boundary = json.dumps({"type": "system", "subtype": "compact_boundary"})
        self.assertSilent(self.stop(lines=[usage_line(500000), boundary]))
        self.assertSilent(self.stop(lines=[usage_line(500000), boundary, usage_line(30000)]))
        self.assertEqual(self.decision(self.stop(lines=[usage_line(10000), boundary, usage_line(500000)]))["decision"],
                         "block")

    def test_unreadable_or_missing_transcript_is_silent(self):
        payload = self.payload("Stop", transcript_path=str(self.base / "missing.jsonl"), stop_hook_active=False)
        self.assertSilent(self.run_hook(payload))
        self.assertSilent(self.stop(lines=["{broken", ""]))
        payload = self.payload("Stop", stop_hook_active=False)
        self.assertSilent(self.run_hook(payload))

    def test_big_transcript_is_read_from_the_tail(self):
        filler = json.dumps({"type": "user", "message": {"content": "z" * 100000}})
        huge_last = json.loads(usage_line(500000))
        huge_last["message"]["content"] = "w" * 400000
        lines = [usage_line(10000)] + [filler] * 30 + [json.dumps(huge_last), json.dumps({"type": "user", "message": {}})]
        self.assertEqual(self.decision(self.stop(lines=lines))["decision"], "block")


class LiveStateLocationTests(HookCase):
    def test_outside_a_repository_the_session_is_nudged_and_its_state_comes_back(self):
        plain = self.base / "plain"
        plain.mkdir()
        decision = self.decision(self.stop(cwd=str(plain)))
        self.assertIn(str(self.fallback), decision["reason"])
        self.fallback.write_text(f"Updated: 2026-11-22T10:00:00Z\nPlan: none\nMilestone: OUTSIDE\n", encoding="utf-8")
        code, out = self.run_hook(dict(self.payload("PreCompact"), cwd=str(plain)))
        self.assertIn(str(self.fallback), out)
        code, out = self.run_hook(dict(self.payload("SessionStart", source="compact"), cwd=str(plain)))
        text = json.loads(out)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("Milestone: OUTSIDE", text)
        self.assertFalse(self.fallback.with_suffix(".nudged").exists())

    def test_inside_a_repository_without_a_file_the_config_folder_is_used(self):
        decision = self.decision(self.stop())
        self.assertIn(str(self.fallback), decision["reason"])
        self.assertTrue(self.fallback.with_suffix(".nudged").exists())
        self.assertFalse((self.repo / ".git" / "live-state").exists())

    def test_an_existing_file_in_the_git_dir_wins(self):
        state = write_state(live_state_dir(self.repo), SID, "Milestone: M1\n", self.plan)
        reason = self.decision(self.stop())["reason"]
        self.assertIn(str(state), reason)
        self.assertNotIn(str(self.fallback), reason)
        self.assertTrue(state.with_suffix(".nudged").exists())

    def test_claude_config_dir_holds_the_live_state(self):
        other = self.base / "other-config"
        env = {"CLAUDE_CONFIG_DIR": str(other) + "/"}
        reason = self.decision(self.stop(env=env))["reason"]
        expected = other / "live-state" / f"{SID}.md"
        self.assertIn(str(expected), reason)
        self.assertTrue(expected.with_suffix(".nudged").exists())
        self.assertFalse(self.fallback.with_suffix(".nudged").exists())

    def test_without_git_on_the_path_the_config_folder_is_used(self):
        env = {"PATH": str(self.claude.parent) + ":/nonexistent"}
        code, out = self.run_hook(self.stop_payload(), "Stop", env=dict(env, PYTHONPATH=""))
        self.assertEqual(code, 0)
        self.assertIn(str(self.fallback), json.loads(out)["reason"])

    def test_the_config_fallback_file_is_used_by_every_event(self):
        self.fallback.parent.mkdir(parents=True)
        self.fallback.write_text(f"Updated: 2026-11-22T10:00:00Z\nPlan: {self.plan}\nMilestone: HOME\n",
                                 encoding="utf-8")
        self.assertIn(str(self.fallback), self.run_hook(self.payload("PreCompact", trigger="manual"))[1])
        self.assertIn(str(self.fallback), self.decision(self.stop())["reason"])
        code, out = self.run_hook(self.payload("SessionStart", source="compact"))
        text = json.loads(out)["hookSpecificOutput"]["additionalContext"]
        self.assertTrue(text.startswith("Live state restored after compaction"), text[:80])
        self.assertIn("Milestone: HOME", text)
        self.assertIn("- built M2", text)


if __name__ == "__main__":
    unittest.main()
