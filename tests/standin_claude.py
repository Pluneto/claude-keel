import codecs
import json
import os
import select
import subprocess
import sys
import termios
import time
import tty

ENV = os.environ
LOG = ENV["STANDIN_LOG"]
STATE = ENV["STANDIN_STATE"]
COMPACT_LINE = ENV["STANDIN_COMPACT"]
USER_KEYS = ENV.get("STANDIN_USER_KEYS", "")
NESTED = ENV.get("STANDIN_NESTED") == "1"
SETTLE = 1.5
LIMIT = 40
HOOKS = json.load(open(os.path.join(ENV["CLAUDE_PLUGIN_ROOT"], "hooks", "hooks.json")))["hooks"]
BASE = {"session_id": ENV["STANDIN_SID"], "transcript_path": ENV["STANDIN_TRANSCRIPT"], "cwd": os.getcwd()}
STATE_TEXT = ("Updated: 2026-12-02 12:00\nPlan: none\nResume: yes\n"
              "Current step: the tmux smoke run\nNext action: check that the resume prompt arrives\n")


def note(kind, **fields):
    with open(LOG, "a", encoding="utf-8") as out:
        out.write(json.dumps(dict(kind=kind, **fields)) + "\n")


def start_hook(event, payload, nested=False):
    command = HOOKS[event][0]["hooks"][0]["command"]
    argv = ["/bin/sh", "-c", command]
    if nested:
        argv = [ENV["STANDIN_CLAUDE"], "-c", '/bin/sh -c "$1"; exit $?', "claude", command, "-p"]
    job = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    job.stdin.write(json.dumps(dict(BASE, hook_event_name=event, **payload)).encode("utf-8"))
    job.stdin.close()
    return event, job


class Screen:
    def __init__(self):
        self.buffer = ""
        self.status = ""
        self.injected = False

    def draw(self):
        rule = "─" * 60
        lines = ["stand-in claude", self.status, "", rule, "❯ " + self.buffer, rule]
        os.write(1, ("\x1b[H\x1b[2J" + "\r\n".join(lines) + "\r\n").encode("utf-8"))


def in_foreground():
    try:
        return os.tcgetpgrp(1) == os.getpgrp()
    except OSError:
        return True


def main(keyboard):
    if not keyboard:
        note("background")
    screen = Screen()
    screen.draw()
    decoder = codecs.getincrementaldecoder("utf-8")("replace")
    jobs = [start_hook("Stop", {"stop_hook_active": False})]
    phase = "first stop"
    stop2_done_at = None
    end = time.time() + LIMIT
    while time.time() < end:
        ready, _, _ = select.select([0] if keyboard else [], [], [], 0.02)
        if ready:
            for ch in decoder.decode(os.read(0, 1024)):
                if ch in "\r\n":
                    line, screen.buffer = screen.buffer, ""
                    note("submitted", text=line)
                    if line.startswith("/compact"):
                        jobs.append(start_hook("PreCompact", {"trigger": "manual",
                                                              "custom_instructions": line[len("/compact"):].strip()}))
                elif ch in "\x7f\b":
                    screen.buffer = screen.buffer[:-1]
                elif ch == "\x03":
                    note("interrupted")
                    return
                else:
                    screen.buffer += ch
            screen.draw()
            if USER_KEYS and not screen.injected and screen.buffer == COMPACT_LINE:
                screen.injected = True
                subprocess.run(["tmux", "send-keys", "-t", ENV["TMUX_PANE"], "-l", USER_KEYS], timeout=5)
        for item in list(jobs):
            event, job = item
            if job.poll() is None:
                continue
            jobs.remove(item)
            out = job.stdout.read().decode("utf-8", "replace").strip()
            if event == "Stop" and phase == "first stop":
                phase = "second stop"
                decision = json.loads(out) if out else {}
                if decision.get("decision") != "block":
                    note("no-nudge")
                    return
                note("nudge", reason=decision.get("reason", ""), system=decision.get("systemMessage", ""))
                screen.status = decision.get("systemMessage", "")
                screen.draw()
                os.makedirs(os.path.dirname(STATE), exist_ok=True)
                with open(STATE, "w", encoding="utf-8") as out_file:
                    out_file.write(STATE_TEXT)
                jobs.append(start_hook("Stop", {"stop_hook_active": True,
                                                "last_assistant_message": "State saved.\n\n" + COMPACT_LINE},
                                       nested=NESTED))
            elif event == "Stop":
                stop2_done_at = time.time()
                note("stop2-done", out=out)
            elif event == "PreCompact":
                note("precompact", out=out)
                jobs.append(start_hook("SessionStart", {"source": "compact"}))
            elif event == "SessionStart":
                note("sessionstart", out=out)
        if stop2_done_at is not None and not jobs and time.time() - stop2_done_at > SETTLE:
            note("final", buffer=screen.buffer)
            return
    note("timeout", buffer=screen.buffer)


if __name__ == "__main__":
    if not in_foreground():
        main(False)
        sys.exit(0)
    saved = termios.tcgetattr(0)
    tty.setraw(0)
    try:
        main(True)
    finally:
        termios.tcsetattr(0, termios.TCSADRAIN, saved)
