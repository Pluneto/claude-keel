import json
import os
import subprocess
import sys
import time

from pin_support import HOOK, SID, Hook


class SavePin(Hook):
    def test_pin_save_review_creates_the_file_and_pins_shows_it_as_on(self):
        text = "Review mode.\r\n  Keep   spacing ünï \n\nlast"
        out = self.submit("#pin save review\n" + text)
        self.assert_blocked(out)
        self.assertIn("Saved pin review", out["reason"])
        self.assertIn(str(self.pins / "review.md"), out["reason"])
        self.assertEqual((self.pins / "review.md").read_bytes(), text.encode("utf-8"))
        self.assertIn("review (on)", self.visible(self.submit("#pins")))
        self.assertIn("Review mode.", self.context(self.submit("next message")))

    def test_a_copied_pin_file_turns_on_with_pin_review_on_another_machine(self):
        self.submit("#pin save review\nREVIEW-PAYLOAD")
        other_config = self.scratch / "other-machine" / "config"
        other = dict(self.env, HOME=str(self.scratch / "other-machine"), CLAUDE_CONFIG_DIR=str(other_config),
                     CLAUDE_PLUGIN_DATA=str(self.scratch / "other-data"))
        (other_config / "keel" / "pins").mkdir(parents=True)
        (other_config / "keel" / "pins" / "review.md").write_bytes((self.pins / "review.md").read_bytes())
        out = self.submit("#pin review\nplease review", session_id="other-session", env=other)
        self.assertIn("Pin review is on", out["systemMessage"])
        self.assertIn("REVIEW-PAYLOAD", self.context(out))

    def test_save_in_a_normal_message_confirms_and_the_prompt_runs(self):
        out = self.submit("do the review\n#pin save review\nRULES")
        self.assert_accepted(out)
        self.assertIn("Saved pin review", out["systemMessage"])

    def test_an_existing_name_is_refused_and_the_file_is_kept(self):
        self.write_pin("review", "ORIGINAL")
        out = self.submit("#pin save review\nNEW")
        self.assertIn("delete or rename it first", out["reason"])
        self.assertEqual((self.pins / "review.md").read_text(), "ORIGINAL")
        self.assertNotIn("review (on)", self.visible(self.submit("#pins")))

    def test_an_empty_save_is_refused_with_the_fix(self):
        out = self.submit("#pin save review\n\n  \n")
        self.assertIn("lines below #pin save review", out["reason"])
        self.assertFalse((self.pins / "review.md").exists())

    def test_save_creates_the_library_folder_when_missing(self):
        self.assertFalse(self.keel.exists())
        self.submit("#pin save first\ntext")
        self.assertTrue((self.pins / "first.md").is_file())

    def test_a_reserved_or_invalid_name_saves_nothing(self):
        for line in ("#pin save save", "#pin save default", "#pin save ../escape", "#pin save /tmp/x", "#pin save A"):
            with self.subTest(line=line):
                out = self.submit(line + "\ntext")
                self.assertIn("a-z, 0-9 and -", out["reason"])
        self.assertFalse(self.pins.exists())
        self.assertEqual(sorted(p.name for p in self.scratch.iterdir()), ["home", "plugin-data"])

    def test_a_save_over_the_budget_says_it_will_be_named_not_attached(self):
        out = self.submit("#pin save huge\n" + "x" * 12000)
        self.assertIn("Saved pin huge", out["reason"])
        self.assertIn("over the 9,500-character limit", out["reason"])


class InterruptedSave(Hook):
    def run_patched(self, patch, prompt):
        code = ("import os, runpy, signal, sys\n" + patch + "\nrunpy.run_path(sys.argv[1], run_name='__main__')\n")
        payload = json.dumps({"hook_event_name": "UserPromptSubmit", "session_id": SID, "prompt": prompt})
        return subprocess.run([sys.executable, "-c", code, str(HOOK)], input=payload.encode(), capture_output=True,
                              env=self.env, timeout=30)

    def test_an_interrupt_during_the_write_leaves_no_file_under_the_pins_name(self):
        patch = "def stop(*a):\n    raise KeyboardInterrupt\nos.fsync = stop"
        self.run_patched(patch, "#pin save review\nTEXT")
        self.assertFalse((self.pins / "review.md").exists())
        self.assertEqual(os.listdir(self.pins), [])

    def test_a_kill_before_publishing_leaves_no_file_under_the_pins_name_and_a_retry_works(self):
        patch = "def die(*a):\n    os.kill(os.getpid(), signal.SIGKILL)\nos.link = die"
        self.run_patched(patch, "#pin save review\nTEXT")
        self.assertFalse((self.pins / "review.md").exists())
        self.assertNotIn("review (", self.visible(self.submit("#pins")))
        self.assertIn("Saved pin review", self.visible(self.submit("#pin save review\nTEXT")))
        self.assertEqual((self.pins / "review.md").read_text(), "TEXT")


class Concurrency(Hook):
    def spawn(self, prompt, session_id):
        payload = json.dumps({"hook_event_name": "UserPromptSubmit", "session_id": session_id, "prompt": prompt})
        proc = subprocess.Popen([sys.executable, str(HOOK)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, env=self.env)
        return proc, payload.encode()

    def run_parallel(self, jobs):
        procs = [self.spawn(prompt, sid) for prompt, sid in jobs]
        outs = []
        for proc, payload in procs:
            proc.stdin.write(payload)
            proc.stdin.close()
        for proc, _ in procs:
            outs.append(proc.stdout.read().decode())
            proc.stdout.close()
            proc.stderr.close()
            self.assertEqual(proc.wait(timeout=30), 0)
        return [json.loads(o)["reason"] for o in outs]

    def test_parallel_saves_of_one_name_create_one_file_and_refuse_the_others(self):
        for round_no in range(5):
            name = f"x{round_no}"
            texts = [f"TEXT-{n}-" + "y" * 5000 for n in range(6)]
            reasons = self.run_parallel([(f"#pin save {name}\n{t}", f"s{n}") for n, t in enumerate(texts)])
            saved = [r for r in reasons if f"Saved pin {name}" in r]
            refused = [r for r in reasons if "delete or rename it first" in r]
            self.assertEqual((len(saved), len(refused)), (1, 5))
            self.assertIn((self.pins / f"{name}.md").read_text(), texts)
        self.assertEqual(sorted(os.listdir(self.pins)), [f"x{n}.md" for n in range(5)])

    def test_parallel_default_edits_all_land(self):
        names = [f"p{n}" for n in range(8)]
        for name in names:
            self.write_pin(name, name.upper())
        self.write_defaults("keep-me")
        for round_no in range(3):
            self.run_parallel([(f"#pin default {name}", f"s{round_no}-{name}") for name in names])
            self.assertEqual(sorted(self.defaults()), sorted(names + ["keep-me"]))
            self.run_parallel([(f"#unpin default {name}", f"t{round_no}-{name}") for name in names])
            self.assertEqual(self.defaults(), ["keep-me"])


class NamesArePaths(Hook):
    def setUp(self):
        super().setUp()
        self.secret = self.scratch / "secret.txt"
        self.secret.write_text("SECRET-OUTSIDE")
        self.pins.mkdir(parents=True)

    def test_a_symlink_in_the_library_is_never_read(self):
        (self.pins / "review.md").symlink_to(self.secret)
        out = self.submit("#pin review")
        self.assertIn("symlink", out["reason"])
        self.assertNotIn("SECRET-OUTSIDE", json.dumps(out))
        self.write_defaults("review")
        started = self.start(session_id="s2")
        self.assertNotIn("SECRET-OUTSIDE", json.dumps(started))
        self.assertIn("symlink", started["systemMessage"])

    def test_hand_edited_defaults_cannot_name_a_path(self):
        (self.keel / "secret.md").write_text("SECRET-OUTSIDE")
        self.write_defaults("../secret", "/etc/passwd", "../../secret.txt", "a/b", ".hidden", "ok-name")
        self.write_pin("ok-name", "OK-PAYLOAD")
        out = self.start()
        self.assertIn("OK-PAYLOAD", self.context(out))
        self.assertNotIn("SECRET-OUTSIDE", json.dumps(out))
        self.assertNotIn("root:", json.dumps(out))
        self.assertIn("../secret", out["systemMessage"])
        self.assertIn("not a pin name", out["systemMessage"])

    def test_a_fifo_in_the_library_does_not_hang_the_hook(self):
        os.mkfifo(str(self.pins / "pipe.md"))
        began = time.monotonic()
        out = self.submit("#pin pipe")
        self.assertLess(time.monotonic() - began, 10)
        self.assertIn("not a regular file", out["reason"])

    def test_a_folder_named_like_a_pin_is_refused(self):
        (self.pins / "dir.md").mkdir()
        self.assertIn("not a regular file", self.submit("#pin dir")["reason"])

    def test_the_list_skips_files_that_are_not_pins(self):
        for name in (".hidden.md", "Upper.md", "notes.txt", "a.b.md", "save.md", ".x.md.123.tmp", "good.md"):
            (self.pins / name).write_text("t")
        listing = self.submit("#pins")["reason"]
        self.assertIn("good (off)", listing)
        for bad in ("hidden", "Upper", "notes", "a.b", "save (", "tmp"):
            self.assertNotIn(bad, listing.split("Pins on now")[0].replace(str(self.pins), ""))


class DefaultsFile(Hook):
    def test_edits_keep_the_other_lines_as_they_are(self):
        self.write_pin("review", "R")
        self.write_defaults("instructions", "", "Bad Line", "tests")
        self.submit("#pin default review")
        self.assertEqual((self.keel / "defaults").read_text(), "instructions\n\nBad Line\ntests\nreview\n")
        self.submit("#unpin default tests")
        self.assertEqual((self.keel / "defaults").read_text(), "instructions\n\nBad Line\nreview\n")

    def test_a_missing_final_newline_is_kept_apart_from_the_new_name(self):
        self.write_pin("review", "R")
        (self.keel / "defaults").write_text("instructions")
        self.submit("#pin default review")
        self.assertEqual(self.defaults(), ["instructions", "review"])

    def test_a_symlinked_defaults_file_is_edited_in_its_target(self):
        self.write_pin("review", "R")
        target = self.scratch / "dotfiles-defaults"
        target.write_text("instructions\n")
        self.keel.mkdir(parents=True, exist_ok=True)
        (self.keel / "defaults").symlink_to(target)
        self.submit("#pin default review")
        self.assertTrue((self.keel / "defaults").is_symlink())
        self.assertEqual(target.read_text(), "instructions\nreview\n")

    def test_the_first_default_creates_the_file(self):
        self.write_pin("review", "R")
        self.submit("#pin default review")
        self.assertEqual(self.defaults(), ["review"])

    def test_the_lock_lives_in_the_plugin_data_folder_not_in_keels_folder(self):
        self.write_pin("review", "R")
        self.submit("#pin default review")
        self.assertEqual(sorted(os.listdir(self.keel)), ["defaults", "pins"])
        self.assertTrue((self.sessions / "defaults.lock").is_file())
