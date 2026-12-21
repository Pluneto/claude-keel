#!/usr/bin/env python3
import json
import math
import os
import re
import subprocess
import sys
import time
import unicodedata
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from model_family import family_of

MAX_INJECT_CHARS = 9500
BUILD_LOG_LINES = 5
BUILD_LOG_LINE_CHARS = 300
UPDATED_CHARS = 80
PLAN_PATH_CHARS = 1000
TAIL_CHUNK = 64 * 1024
REPLY_WAIT = 1.0
REPLY_POLL = 0.02
SAFE_SESSION_ID = re.compile(r"^[A-Za-z0-9_-][A-Za-z0-9_.-]*$")
RECORDED_WINDOW = re.compile(r"([0-9]{1,7}) (\S+)")

NUDGE_SHARE = 0.75
NUDGE_MARGIN = 40000
SMALLEST_WINDOW = 100000
LARGEST_WINDOW = 1000000
WINDOW_200K = 200000
AUTO_WINDOW = 400000
AUTO_WINDOW_SINCE = (2, 1, 334)
OLD_200K_MODELS = re.compile(r"^claude-(?:\d.*|instant.*|(?:opus|sonnet|haiku)-4(?:-[0-6])?)$")
MANAGED_DIR = Path("/Library/Application Support/ClaudeCode" if sys.platform == "darwin" else "/etc/claude-code")
GIT_CACHE = {}

PRECOMPACT_TEXT = """\
The live-state file {path} is re-attached after this compaction, so the summary need not copy it. When writing the summary:
- Where the conversation records something newer than that file's `Updated:` time ({updated}), such as a decision, an answered question or a new rule, keep that newer fact explicitly.
- Keep verbatim: the rules the user gave in chat{unpinned}, the open questions to the user, the current step and the next action.
- Drop: logs, command output, screenshots and the detail of finished steps.{pins}"""
PRECOMPACT_UNPINNED = " that are not pinned"
PRECOMPACT_PINS = ("\n- Leave out pinned instructions: keel's pin hook re-attaches the pins that are still on, and pins the "
                   "user switched off must not come back.")
OLDER_FILE = ("This file was not updated since the compaction before this one: where the summary holds newer facts, "
              "follow those.")
AUTO_NOTE = ("Claude Code compacted this conversation automatically{why}. Start your next message with one line "
             "telling the user so, and that you resumed from {source}.")
AUTO_FRESH = ("", "the live-state file")
AUTO_OLDER = (", and the live-state file was not updated since the compaction before",
              "the summary and that older file")
AUTO_NONE = (", and no live-state file was saved", "the summary alone")
RESTORE_PINS = ("Pins: pinned instructions copied into this file do not count. Follow only the pins keel's pin hook "
                "attaches, and none it lists as switched off.")
STOP_PINS =" Leave pinned instructions out of the file: keel's pin hook re-attaches the pins that are still on."

STATE_FILE_TEXT = ("the live-state file {path} (create it, and its folder, if missing) so it holds everything you still "
                   "need: first line `Updated: <current UTC time>`, second line `Plan: <plan file path, or none>`, third "
                   "line `Resume: yes` when your next action needs no answer from the user, else `Resume: no`, then short "
                   "facts: the user's rules from this chat, open questions, the current step and the next action. Only "
                   "its first 9,000 characters come back after the compaction: put the facts you act on first.{pins}")

HAND_OVER_TEXT = """\
compact now, at this turn boundary. Do these in order and nothing else:
1. Write """ + STATE_FILE_TEXT + """
2. Reply in one short message whose last line is exactly `/compact ` followed by {focus}, and end your turn there, with no further tool calls. {who_runs}"""
FOCUS_OWN = "a one-line focus (the plan or task, the current step, your next action)"
FOCUS_USER = "the user's focus, copied as it is and without these quotes: \"{focus}\""

STOP_TEXT = "Context is {tokens} tokens: " + HAND_OVER_TEXT

MANUAL_COMMAND = "/keel:compact"
MANUAL_OPENING = f"keel's answer to {MANUAL_COMMAND}: "
MANUAL_TEXT = MANUAL_OPENING + "the user asks you to " + HAND_OVER_TEXT
MANUAL_OFF = MANUAL_OPENING + ("keel's compaction helper is switched off, so nothing is saved or compacted. Your whole "
                               "reply is one or two sentences that tell the user so, and how to fix it: switch on "
                               "**Compaction helper** in the keel rows of `/config`, then type `/keel:compact` again.")

SAVE_TEXT = ("Context is {tokens} tokens: Claude Code can compact this conversation automatically before this turn "
             "ends. Before your next step, write " + STATE_FILE_TEXT + " Then carry on with your current step: do not "
             "end your turn and do not write a `/compact` line.")
CHARS_PER_TOKEN = 3
CATCH_UP = 20000
CALLER_TAIL = 256 * 1024

WHO_RUNS_AUTO = ("When it can, keel types that line into this tmux pane itself, so above it tell the user only to run it "
                 "if the compaction does not start.")
WHO_RUNS_USER = "Above that line, ask the user to run it."

SYSTEM_MESSAGE_AUTO = ("keel: context is {tokens} tokens. Claude is saving its state and ends its turn with a /compact "
                       "line; keel types it into this tmux pane when the input box is empty. If the compaction does "
                       "not start, run that line yourself before auto-compact cuts in mid-task.")

RESUME_PROMPT = ("[auto-resume after compaction - not a new instruction from the user] "
                 "Continue with the next action in the live-state file.")
MAX_FOCUS_CHARS = 300
UNTYPABLE = ("Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp")
ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
PROMPT = "❯"
NBSP = chr(0xA0)
ENTER_DELAY = 0.4
RECHECKS = 4
RECHECK_PAUSE = 0.1
TMUX_TIMEOUT = 1
MAX_ANCESTORS = 64
SYSTEM_MESSAGE_USER = ("keel: context is {tokens} tokens. Claude is saving its state and ends its turn with a /compact "
                       "line: run it to compact before auto-compact cuts in mid-task.")
BAD_ENTRIES = (" Skipped in the option nudge_tokens_by_model: {bad}. Fix: write each entry as family=tokens, such as "
               "opus=300000.")


def option_on(name):
    return (os.environ.get(name) or "").strip().lower() != "false"


def config_dir():
    value = os.environ.get("CLAUDE_CONFIG_DIR") or ""
    if value.startswith("/"):
        return Path(value.rstrip("/") or "/")
    return Path.home() / ".claude"


def git_dirs(cwd):
    if cwd not in GIT_CACHE:
        try:
            run = subprocess.run(["git", "-C", cwd, "rev-parse", "--path-format=absolute", "--git-common-dir",
                                  "--absolute-git-dir"], capture_output=True, text=True, timeout=5)
            found = run.stdout.split("\n") if run.returncode == 0 else []
        except (OSError, subprocess.SubprocessError):
            found = []
        GIT_CACHE[cwd] = list(dict.fromkeys(Path(line) for line in found if line))
    return GIT_CACHE[cwd]


def session_cwd(data):
    cwd = data.get("cwd")
    return cwd if isinstance(cwd, str) and cwd else os.getcwd()


def main_session(data):
    session_id = data.get("session_id")
    return not data.get("agent_id") and isinstance(session_id, str) and bool(SAFE_SESSION_ID.match(session_id))


def state_paths(data):
    if not main_session(data):
        return None
    session_id = data["session_id"]
    for directory in git_dirs(session_cwd(data)):
        state = directory / "live-state" / f"{session_id}.md"
        if state.is_file():
            return state, state.with_suffix(".nudged")
    state = config_dir() / "live-state" / f"{session_id}.md"
    return state, state.with_suffix(".nudged")


def field(text, name):
    match = re.search(rf"^{name}:[ \t]*(.+?)[ \t]*$", text, re.M)
    return match.group(1) if match else ""


def build_log_tail(plan_path):
    try:
        lines = Path(plan_path).read_text(encoding="utf-8", errors="replace").splitlines()
    except (OSError, ValueError):
        return [], False
    start = next((i for i, line in enumerate(lines) if re.match(r"#+\s*build log\b", line, re.I)), None)
    if start is None:
        return [], False
    section = []
    for line in lines[start + 1:]:
        if re.match(r"#{1,6}\s", line):
            break
        if line.strip():
            section.append(line)
    tail = section[-BUILD_LOG_LINES:]
    cut = any(len(line) > BUILD_LOG_LINE_CHARS for line in tail)
    return [line[:BUILD_LOG_LINE_CHARS] for line in tail], cut


def inject_text(state_path, fresh=True, limit=MAX_INJECT_CHARS):
    state = state_path.read_text(encoding="utf-8", errors="replace")
    plan = field(state, "Plan")[:PLAN_PATH_CHARS]
    updated = field(state, "Updated")[:UPDATED_CHARS]
    log, log_cut = build_log_tail(plan) if plan and plan.lower() != "none" else ([], False)
    log_block = ("Build log (last lines of the plan):\n" + "\n".join(log)) if log else ""
    older = "" if fresh else " " + OLDER_FILE

    def header(state_cut):
        cuts = []
        if state_cut:
            cuts.append("the live-state file below is cut")
        if log_cut:
            cuts.append(f"Build log lines are cut to {BUILD_LOG_LINE_CHARS} chars")
        note = (f" Cut: {'; '.join(cuts)}. Your first tool call must Read the live-state file in full, then the plan's "
                f"Build log." if cuts else "")
        return (f"Live state restored after compaction. Live-state file: {state_path}. Plan: {plan or '(none named)'}. "
                f"File updated: {updated or '(unknown)'}.{older}{note}")

    def assemble(head, body):
        return "\n\n".join(part for part in (head, body, log_block) if part)

    text = assemble(header(False), state.strip())
    if len(text) <= limit:
        return text
    head = header(True)
    marker = "\n[... cut, Read the file for the rest]"
    room = limit - len(assemble(head, marker))
    return assemble(head, state.strip()[:max(room, 0)] + marker)[:limit]


def scan_tail(transcript_path, finder):
    size = os.path.getsize(transcript_path)
    chunk = TAIL_CHUNK
    with open(transcript_path, "rb") as handle:
        while True:
            start = max(size - chunk, 0)
            handle.seek(start)
            lines = handle.read(size - start).split(b"\n")
            if start > 0:
                lines = lines[1:]
            found = finder(lines)
            if found is not None or start == 0:
                return found
            chunk *= 2


def read_tail(transcript_path):
    found = scan_tail(transcript_path, last_usage)
    return found if found != "boundary" else None


def entry_text(entry):
    content = (entry.get("message") if isinstance(entry.get("message"), dict) else {}).get("content")
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return ""
    return "".join(block["text"] for block in content if isinstance(block, dict) and block.get("type") == "text"
                   and isinstance(block.get("text"), str))


def last_reply(lines):
    for raw in reversed(lines):
        if b'"assistant"' not in raw and b"compact_boundary" not in raw:
            continue
        try:
            entry = json.loads(raw)
        except ValueError:
            continue
        if not isinstance(entry, dict):
            continue
        if entry.get("type") == "system" and entry.get("subtype") == "compact_boundary":
            return ""
        if entry.get("type") == "assistant" and not entry.get("isSidechain"):
            return entry_text(entry)
    return None


def wait_for_reply(data, transcript_path):
    message = data.get("last_assistant_message")
    if not isinstance(message, str) or not message.strip():
        return
    deadline = time.monotonic() + REPLY_WAIT
    while True:
        try:
            if (scan_tail(transcript_path, last_reply) or "").strip() == message.strip():
                return
        except (OSError, ValueError):
            return
        if time.monotonic() + REPLY_POLL > deadline:
            return
        time.sleep(REPLY_POLL)


def last_usage(lines):
    for raw in reversed(lines):
        if b'"assistant"' not in raw and b"compact_boundary" not in raw:
            continue
        try:
            entry = json.loads(raw)
        except ValueError:
            continue
        if not isinstance(entry, dict):
            continue
        if entry.get("type") == "system" and entry.get("subtype") == "compact_boundary":
            return "boundary"
        if entry.get("type") != "assistant" or entry.get("isSidechain"):
            continue
        message = entry.get("message") if isinstance(entry.get("message"), dict) else {}
        usage = message.get("usage") if isinstance(message.get("usage"), dict) else {}
        total = 0
        for key in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"):
            value = usage.get(key)
            if isinstance(value, int) and not isinstance(value, bool):
                total += value
        output = usage.get("output_tokens")
        if total:
            return {"tokens": total, "model": message.get("model") if isinstance(message.get("model"), str) else "",
                    "version": entry.get("version") if isinstance(entry.get("version"), str) else "",
                    "output": output if isinstance(output, int) and not isinstance(output, bool) else 0}
    return None


def positive_int(value):
    try:
        number = float(str(value).strip())
    except ValueError:
        return None
    if not math.isfinite(number) or number < 1:
        return None
    return int(number)


def version_tuple(text):
    match = re.match(r"^(\d+)\.(\d+)\.(\d+)", text or "")
    return tuple(int(part) for part in match.groups()) if match else None


def canonical_model(model):
    match = re.search(r"claude-[a-z0-9-]+", (model or "").lower())
    if not match:
        return None
    name = re.sub(r"-v\d+$", "", match.group(0))
    return re.sub(r"-\d{8}$", "", name)


def model_windows(model, version):
    disable_1m = (os.environ.get("CLAUDE_CODE_DISABLE_1M_CONTEXT") or "").strip() == "1"
    name = canonical_model(model)
    if name is None and model:
        context = positive_int(os.environ.get("CLAUDE_CODE_MAX_CONTEXT_TOKENS")) or LARGEST_WINDOW
        if disable_1m:
            context = min(context, WINDOW_200K)
        return context, context
    if name and OLD_200K_MODELS.match(name):
        return WINDOW_200K, WINDOW_200K
    context = WINDOW_200K if disable_1m else LARGEST_WINDOW
    since = version_tuple(version)
    default = AUTO_WINDOW if since is None or since >= AUTO_WINDOW_SINCE else LARGEST_WINDOW
    return context, min(default, context)


def parse_size(value, bare_thousands):
    match = re.match(r"^\s*(\d+(?:\.\d+)?)\s*([kKmM]?)\s*$", str(value))
    if not match:
        return None
    number = float(match.group(1))
    unit = match.group(2).lower()
    if unit == "k":
        number *= 1000
    elif unit == "m":
        number *= 1000000
    elif bare_thousands and 100 <= number <= 1000:
        number *= 1000
    return int(number)


def env_window():
    size = parse_size(os.environ.get("CLAUDE_CODE_AUTO_COMPACT_WINDOW") or "", False)
    if not size:
        return None
    return min(max(size, SMALLEST_WINDOW), LARGEST_WINDOW)


def ps_fields(pid, *names):
    command = ["ps", "-ww"]
    for name in names:
        command += ["-o", name + "="]
    try:
        run = subprocess.run(command + ["-p", str(pid)], capture_output=True, text=True, timeout=2)
    except (OSError, subprocess.SubprocessError):
        return ""
    return run.stdout.strip() if run.returncode == 0 else ""


def flag_window():
    pid = os.environ.get("CLAUDE_PID") or ""
    if not pid.isdigit():
        return None
    words = ps_fields(pid, "args").split()
    for index, word in enumerate(words):
        if word == "--":
            break
        if word == "--autocompact" and index + 1 < len(words):
            value = words[index + 1]
        elif word.startswith("--autocompact="):
            value = word.split("=", 1)[1]
        else:
            continue
        if value.strip().lower() == "auto":
            return "auto"
        size = parse_size(value, True)
        return min(size, LARGEST_WINDOW) if size and size >= SMALLEST_WINDOW else None
    return None


def setting_size(value):
    if isinstance(value, str) and value.strip().lower() == "auto":
        return "auto"
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return None
    size = parse_size(value, False)
    return min(size, LARGEST_WINDOW) if size and size >= SMALLEST_WINDOW else None


def window_in(data, model):
    name = canonical_model(model)
    per_model = data.get("modelSettings")
    if name and isinstance(per_model, dict):
        for key, entry in per_model.items():
            if canonical_model(key) == name and isinstance(entry, dict):
                found = setting_size(entry.get("autoCompactWindow"))
                if found is not None:
                    return found
    return setting_size(data.get("autoCompactWindow"))


def read_json(path):
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return None


def merged(base, extra):
    out = dict(base)
    for key, value in extra.items():
        out[key] = merged(out[key], value) if isinstance(value, dict) and isinstance(out.get(key), dict) else value
    return out


def managed_settings():
    drop_ins = sorted(path for path in (MANAGED_DIR / "managed-settings.d").glob("*.json")
                      if not path.name.startswith("."))
    result = {}
    for path in [MANAGED_DIR / "managed-settings.json"] + drop_ins:
        settings = read_json(path)
        if isinstance(settings, dict):
            result = merged(result, settings)
    return result


def settings_files(data):
    project = Path(os.environ.get("CLAUDE_PROJECT_DIR") or session_cwd(data))
    files = []
    dirs = git_dirs(session_cwd(data))
    if dirs and dirs[0].name == ".git":
        files.append(dirs[0].parent / ".claude" / "settings.local.json")
    files += [project / ".claude" / "settings.local.json", project / ".claude" / "settings.json",
              config_dir() / "settings.json"]
    unique = []
    for path in files:
        if path not in unique:
            unique.append(path)
    return unique


def settings_window(data, model):
    for settings in [managed_settings()] + [read_json(path) for path in settings_files(data)]:
        if isinstance(settings, dict):
            found = window_in(settings, model)
            if found is not None:
                return found
    return None


def pct_override():
    share = positive_int(os.environ.get("CLAUDE_AUTOCOMPACT_PCT_OVERRIDE"))
    return share if share and share <= 100 else None


def effective_window(info, data):
    context, default = model_windows(info["model"], info["version"])
    if default == AUTO_WINDOW and pct_override() and os.environ.get("CLAUDE_CODE_REMOTE") != "true":
        default = context
    chosen = env_window()
    if chosen is None:
        chosen = flag_window()
    if chosen is None:
        chosen = settings_window(data, info["model"])
    if chosen is None or chosen == "auto":
        chosen = default
    return min(chosen, context)


def session_file(data, suffix):
    return config_dir() / "live-state" / f"{data['session_id']}{suffix}"


def discard(path):
    try:
        path.unlink()
    except OSError:
        return False
    return True


def prompt_id(data):
    value = data.get("prompt_id")
    return value if isinstance(value, str) else ""


def manual_pending(data):
    try:
        return session_file(data, ".manual").read_text(encoding="utf-8") == prompt_id(data)
    except (OSError, ValueError):
        return False


def recorded_window(data, model):
    try:
        text = session_file(data, ".window").read_text(encoding="utf-8").strip()
    except (OSError, ValueError):
        return None
    match = RECORDED_WINDOW.fullmatch(text)
    if not match or not model:
        return None
    name = canonical_model(model)
    if match.group(2) != model and (not name or canonical_model(match.group(2)) != name):
        return None
    size = int(match.group(1))
    return size if SMALLEST_WINDOW <= size <= LARGEST_WINDOW else None


def record_point(data, point):
    path = session_file(data, ".nudge-at")
    temp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    try:
        if path.is_file() and path.read_text(encoding="utf-8").strip() == str(point):
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        temp.write_text(f"{point}\n", encoding="utf-8")
        os.replace(temp, path)
    except (OSError, ValueError):
        try:
            temp.unlink()
        except OSError:
            pass


def forget_point(data):
    discard(session_file(data, ".nudge-at"))


def family_points():
    entries = (os.environ.get("CLAUDE_PLUGIN_OPTION_NUDGE_TOKENS_BY_MODEL") or "").split()
    points, bad = {}, []
    for entry in entries if entries != ["0"] else []:
        match = re.fullmatch(r"([a-z]+)=([0-9]{1,9})", entry)
        if match and int(match.group(2)):
            points[match.group(1)] = int(match.group(2))
        else:
            bad.append(entry)
    return points, bad


def threshold(info, data):
    configured = (family_points()[0].get(family_of(info["model"]))
                  or positive_int(os.environ.get("CLAUDE_PLUGIN_OPTION_NUDGE_TOKENS")))
    if configured:
        return configured
    share = pct_override()
    window = recorded_window(data, info["model"]) or effective_window(info, data)
    limit = min(int(window * NUDGE_SHARE), window - NUDGE_MARGIN)
    if share and share < 100:
        limit = min(limit, int(window * share / 100 * NUDGE_SHARE))
    elif not share:
        limit = max(limit, SMALLEST_WINDOW - NUDGE_MARGIN)
    return limit


def autotype_wanted():
    return (os.environ.get("KEEL_AUTOTYPE") == "1" and bool(os.environ.get("TMUX"))
            and bool(re.fullmatch(r"%\d+", os.environ.get("TMUX_PANE") or "")))


def on_pre_compact(data, state, marker):
    trigger = data.get("trigger")
    if trigger in ("auto", "manual"):
        path = session_file(data, ".trigger")
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(trigger, encoding="utf-8")
        except OSError:
            pass
    if not state.is_file():
        return ""
    updated = field(state.read_text(encoding="utf-8", errors="replace"), "Updated")[:UPDATED_CHARS]
    pins = option_on("CLAUDE_PLUGIN_OPTION_PINS")
    return PRECOMPACT_TEXT.format(path=state, updated=updated or "unknown", unpinned=PRECOMPACT_UNPINNED if pins else "",
                                  pins=PRECOMPACT_PINS if pins else "")


def after_compaction(data, marker):
    if data.get("source", "compact") != "compact":
        return False
    for done in (marker, marker.with_suffix(".queued"), session_file(data, ".saved"), session_file(data, ".trigger"),
                 session_file(data, ".manual")):
        discard(done)
    compacted = session_file(data, ".compacted")
    try:
        compacted.parent.mkdir(parents=True, exist_ok=True)
        compacted.touch()
    except OSError:
        pass
    return True


def mtime(path):
    try:
        return path.stat().st_mtime
    except OSError:
        return None


def on_session_start(data, state, marker):
    if data.get("source", "compact") != "compact":
        return ""
    try:
        auto = session_file(data, ".trigger").read_text(encoding="utf-8").strip() == "auto"
    except (OSError, ValueError):
        auto = False
    written, last = mtime(state), mtime(session_file(data, ".compacted"))
    fresh = written is not None and (last is None or written >= last)
    after_compaction(data, marker)
    if written is None:
        return json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart",
                                                  "additionalContext": AUTO_NOTE.format(why=AUTO_NONE[0],
                                                                                        source=AUTO_NONE[1])}},
                          ensure_ascii=False) if auto else ""
    why, source = AUTO_FRESH if fresh else AUTO_OLDER
    note = AUTO_NOTE.format(why=why, source=source) if auto else ""
    pins = RESTORE_PINS if option_on("CLAUDE_PLUGIN_OPTION_PINS") else ""
    room = MAX_INJECT_CHARS - sum(len(part) + 2 for part in (note, pins) if part)
    text = "\n\n".join(part for part in (note, inject_text(state, fresh, room), pins) if part)
    return json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart",
                                              "additionalContext": text}}, ensure_ascii=False)


def last_compact_line(data):
    message = data.get("last_assistant_message")
    if message is None:
        message = last_assistant_text(data.get("transcript_path") or "")
    lines = (message if isinstance(message, str) else "").strip().splitlines()
    line = lines[-1].strip() if lines else ""
    focus = line[len("/compact "):].strip() if line.startswith("/compact ") else ""
    if not focus or len(focus) > MAX_FOCUS_CHARS:
        return None
    if any(unicodedata.category(char) in UNTYPABLE for char in focus):
        return None
    return "/compact " + focus


def last_assistant_text(transcript_path):
    with open(transcript_path, "rb") as handle:
        lines = handle.read().split(b"\n")
    for raw in reversed(lines):
        if b'"assistant"' not in raw:
            continue
        try:
            entry = json.loads(raw)
        except ValueError:
            continue
        if not isinstance(entry, dict) or entry.get("type") != "assistant" or entry.get("isSidechain"):
            continue
        text = entry_text(entry)
        if text:
            return text
    return ""


def tmux(*args):
    return subprocess.run(["tmux", *args], check=True, capture_output=True, text=True, timeout=TMUX_TIMEOUT).stdout


def is_claude(pid, comm):
    if os.path.basename(comm) == "claude":
        return True
    words = ps_fields(pid, "args").split()
    return bool(words) and os.path.basename(words[0]) == "claude"


def parent_and_comm(pid):
    parts = ps_fields(pid, "ppid", "comm").split(None, 1)
    if len(parts) != 2 or not parts[0].isdigit():
        raise LookupError(pid)
    return int(parts[0]), parts[1].strip()


def pane_free(pane):
    fields = tmux("display-message", "-p", "-t", pane,
                  "#{pane_pid} #{pane_in_mode} #{pane_synchronized} #{pane_current_command}").split()
    if len(fields) == 4 and fields[1:3] == ["0", "0"] and re.fullmatch(r"[\w.+-]+", fields[3]):
        return int(fields[0]), fields[3]
    return None


def in_foreground(pid):
    groups = ps_fields(pid, "pgid", "tpgid").split()
    return len(groups) == 2 and groups[0].isdigit() and groups[0] == groups[1]


def print_run(pid):
    words = ps_fields(pid, "args").split()
    return not words or any(word in ("-p", "--print") or word.startswith("--print=")
                            or re.match(r"^-[A-Za-z]*p[A-Za-z]*$", word) for word in words[1:])


def own_pane(pane):
    free = pane_free(pane)
    if free is None:
        return None
    pane_pid = free[0]
    claudes, pid = [], os.getppid()
    for _ in range(MAX_ANCESTORS):
        if pid <= 1:
            return None
        parent, comm = parent_and_comm(pid)
        if is_claude(pid, comm):
            claudes.append(pid)
        if pid == pane_pid:
            if len(claudes) == 1 and in_foreground(claudes[0]) and not print_run(claudes[0]):
                return claudes[0]
            return None
        pid = parent
    return None


def still_ours(pane, claude):
    free = pane_free(pane)
    return free[1] if free is not None and in_foreground(claude) else None


def visible_text(line):
    dim = False
    shown = []
    for escape, text in re.findall(r"(\x1b\[[0-9;]*m)|([^\x1b]+|\x1b)", line):
        if escape:
            codes = escape[2:-1].split(";")
            while codes:
                code = codes.pop(0)
                if code in ("38", "48", "58"):
                    del codes[:{"5": 2, "2": 4}.get(codes[0] if codes else "", 0)]
                elif code == "2":
                    dim = True
                elif code in ("", "0", "22"):
                    dim = False
        elif not dim:
            shown.append(ANSI.sub("", text))
    return "".join(shown)


def indent(line):
    return len(line) - len(line.lstrip())


def is_rule(line, column=None):
    return line.lstrip().startswith("─") and (column is None or indent(line) == column)


def input_box(pane):
    screen = tmux("capture-pane", "-p", "-e", "-t", pane).splitlines()
    plain = [ANSI.sub("", line) for line in screen]
    starts = [i for i, line in enumerate(plain)
              if i > 0 and line.lstrip().startswith(PROMPT) and is_rule(plain[i - 1])]
    if not starts:
        return None
    column = min(indent(plain[i]) for i in starts)
    start = [i for i in starts if indent(plain[i]) == column][-1]
    edge = indent(plain[start - 1])
    if any(line.lstrip().startswith("Queued ·") for line in plain[:start]):
        return None
    box, box_plain = [screen[start].split(PROMPT, 1)[1]], [plain[start]]
    for raw, line in zip(screen[start + 1:], plain[start + 1:]):
        if is_rule(line, edge):
            break
        box.append(raw)
        box_plain.append(line)
    else:
        return None
    if any("queued messages" in line for line in box_plain):
        return None
    return [visible_text(line).replace(NBSP, " ").strip() for line in box]


def input_empty(pane):
    rows = input_box(pane)
    return rows is not None and not any(rows)


def box_holds(rows, text):
    rows = list(rows)
    while rows and not rows[-1]:
        rows.pop()
    pos = 0
    for row in rows:
        if not row:
            return "other"
        while pos and text.startswith(" ", pos) and not text.startswith(row, pos):
            pos += 1
        if not text.startswith(row, pos):
            return "other"
        pos += len(row)
    return "same" if pos == len(text) else "part"


def type_line(pane, text, claude):
    if not still_ours(pane, claude) or not input_empty(pane):
        return False
    tmux("send-keys", "-t", pane, "-l", text[:-1] + "\\;" if text.endswith(";") else text)
    time.sleep(ENTER_DELAY)
    for _ in range(RECHECKS):
        program = still_ours(pane, claude)
        rows = input_box(pane) if program else None
        held = box_holds(rows, text) if rows is not None else "other"
        if held == "same":
            tmux("if-shell", "-F", "-t", pane, "#{==:#{pane_current_command}," + program + "}",
                 "send-keys -t " + pane + " Enter")
            return True
        if held != "part":
            return False
        time.sleep(RECHECK_PAUSE)
    return False


def claim(queued, line):
    try:
        handle = os.open(str(queued), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return False
    with os.fdopen(handle, "w") as out:
        out.write(line)
    return True


def auto_compact(data, state, marker):
    if not autotype_wanted():
        return
    line = last_compact_line(data)
    if claim(marker.with_suffix(".queued"), line or ""):
        type_compaction(state, line)


def type_compaction(state, line, since=0):
    pane = os.environ["TMUX_PANE"]
    claude = own_pane(pane) if line else None
    if claude is None:
        return
    third = state.read_text(encoding="utf-8", errors="replace").splitlines()[2:3] if state.is_file() else []
    resume = [entry.strip() for entry in third] == ["Resume: yes"] and (mtime(state) or 0) >= since
    if not type_line(pane, line, claude) or not resume:
        return
    time.sleep(ENTER_DELAY)
    type_line(pane, RESUME_PROMPT, claude)


def hand_over(text, state, focus, **fields):
    return text.format(path=state, focus=focus, pins=STOP_PINS if option_on("CLAUDE_PLUGIN_OPTION_PINS") else "",
                       who_runs=WHO_RUNS_AUTO if autotype_wanted() else WHO_RUNS_USER, **fields)


def clean_focus(text):
    kept = "".join(char for char in text if char.isspace() or unicodedata.category(char) not in UNTYPABLE)
    return " ".join(kept.split())[:MAX_FOCUS_CHARS].strip()


def on_user_prompt(data):
    prompt = data.get("prompt")
    if not main_session(data) or not isinstance(prompt, str):
        return ""
    manual = session_file(data, ".manual")
    discard(manual)
    words = prompt.split(None, 1)
    if words[:1] != [MANUAL_COMMAND]:
        return ""
    if option_on("CLAUDE_PLUGIN_OPTION_COMPACTION"):
        manual.parent.mkdir(parents=True, exist_ok=True)
        manual.write_text(prompt_id(data), encoding="utf-8")
        focus = clean_focus(" ".join(words[1:]))
        text = hand_over(MANUAL_TEXT, state_paths(data)[0], FOCUS_USER.format(focus=focus) if focus else FOCUS_OWN)
    else:
        text = MANUAL_OFF
    return json.dumps({"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": text}},
                      ensure_ascii=False)


def on_stop(data, state, marker):
    if manual_pending(data):
        manual = session_file(data, ".manual")
        since = mtime(manual)
        if discard(manual) and autotype_wanted():
            type_compaction(state, last_compact_line(data), since)
        return ""
    if data.get("stop_hook_active"):
        if marker.exists():
            auto_compact(data, state, marker)
        return ""
    if marker.exists():
        claim(marker.with_suffix(".queued"), "")
        return ""
    transcript = data.get("transcript_path")
    if not isinstance(transcript, str) or not transcript:
        return ""
    wait_for_reply(data, transcript)
    info = read_tail(transcript)
    if info is None:
        return ""
    point = threshold(info, data)
    record_point(data, point)
    if info["tokens"] < point:
        return ""
    tokens = info["tokens"]
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text(json.dumps({"tokens": tokens, "prompt_id": data.get("prompt_id")}), encoding="utf-8")
    message = (SYSTEM_MESSAGE_AUTO if autotype_wanted() else SYSTEM_MESSAGE_USER).format(tokens=tokens)
    bad = family_points()[1]
    if bad:
        message += BAD_ENTRIES.format(bad=", ".join(bad))
    return json.dumps({"decision": "block", "reason": hand_over(STOP_TEXT, state, FOCUS_OWN, tokens=tokens),
                       "systemMessage": message})


def handing_over(data, marker):
    prompt, nudge = data.get("prompt_id"), read_json(marker)
    return isinstance(prompt, str) and (manual_pending(data)
                                        or isinstance(nudge, dict) and nudge.get("prompt_id") == prompt)


def batch_tokens(data):
    calls = data.get("tool_calls")
    chars = 0
    for call in calls if isinstance(calls, list) else []:
        response = call.get("tool_response") if isinstance(call, dict) else None
        if response is not None:
            chars += len(response if isinstance(response, str) else json.dumps(response, ensure_ascii=False))
    return chars // CHARS_PER_TOKEN


def caller_written(transcript_path, ids):
    size = os.path.getsize(transcript_path)
    with open(transcript_path, "rb") as handle:
        handle.seek(max(size - CALLER_TAIL, 0))
        tail = handle.read()
    return any(b'"tool_use"' in raw and any(ident in raw for ident in ids) for raw in tail.split(b"\n"))


def wait_for_caller(data, transcript_path):
    calls = data.get("tool_calls")
    ids = [json.dumps(call["tool_use_id"]).encode() for call in calls if isinstance(call, dict)
           and isinstance(call.get("tool_use_id"), str) and call["tool_use_id"]] if isinstance(calls, list) else []
    if not ids:
        return
    deadline = time.monotonic() + REPLY_WAIT
    while not caller_written(transcript_path, ids) and time.monotonic() + REPLY_POLL <= deadline:
        time.sleep(REPLY_POLL)


def on_post_tool_batch(data):
    if not main_session(data) or not option_on("CLAUDE_PLUGIN_OPTION_COMPACTION"):
        return ""
    saved = session_file(data, ".saved")
    transcript = data.get("transcript_path")
    if saved.exists() or not isinstance(transcript, str) or not transcript:
        return ""
    info = read_tail(transcript)
    if info is None:
        return ""
    point = threshold(info, data)
    added = batch_tokens(data)
    if point - CATCH_UP <= info["tokens"] + info["output"] + added < point:
        wait_for_caller(data, transcript)
        info = read_tail(transcript) or info
    record_point(data, point)
    tokens = info["tokens"] + info["output"] + added
    paths = state_paths(data) if tokens >= point else None
    if not paths or handing_over(data, paths[1]):
        return ""
    saved.parent.mkdir(parents=True, exist_ok=True)
    if not claim(saved, str(tokens)):
        return ""
    text = SAVE_TEXT.format(tokens=tokens, path=paths[0],
                            pins=STOP_PINS if option_on("CLAUDE_PLUGIN_OPTION_PINS") else "")
    return json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolBatch", "additionalContext": text}},
                      ensure_ascii=False)


HANDLERS = {"PreCompact": on_pre_compact, "SessionStart": on_session_start, "Stop": on_stop}


def main(argv):
    data = json.loads(sys.stdin.read() or "{}")
    if not isinstance(data, dict):
        return ""
    event = data.get("hook_event_name") or (argv[1] if len(argv) > 1 else "")
    if event == "PostToolBatch":
        return on_post_tool_batch(data)
    if event == "UserPromptSubmit":
        return on_user_prompt(data)
    handler = HANDLERS.get(event) if isinstance(event, str) else None
    paths = state_paths(data) if handler else None
    if not paths:
        return ""
    if not option_on("CLAUDE_PLUGIN_OPTION_COMPACTION"):
        if event == "SessionStart":
            after_compaction(data, paths[1])
        elif event == "Stop":
            forget_point(data)
        return ""
    return handler(data, *paths)


if __name__ == "__main__":
    try:
        out = main(sys.argv)
    except Exception:
        out = ""
    if out:
        try:
            sys.stdout.buffer.write(out.encode("utf-8") + b"\n")
        except Exception:
            pass
    sys.exit(0)
