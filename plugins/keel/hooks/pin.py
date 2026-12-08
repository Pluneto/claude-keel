#!/usr/bin/env python3
import difflib
import errno
import fcntl
import hashlib
import json
import os
import re
import stat
import sys

MAX_UNITS = 9500
MAX_PIN_BYTES = MAX_UNITS * 3
LIST_UNITS = 6000
NOTE_UNITS = 1500
NAME = re.compile(r"[a-z0-9-]{1,40}\Z")
KEYWORDS = ("save", "default")
BARE = {("#pin",): "adhoc", ("#pins",): "list", ("#unpin",): "clear"}
NAMED = {("#pin",): "on", ("#unpin",): "off", ("#pin", "save"): "save", ("#pin", "default"): "default",
         ("#unpin", "default"): "undefault"}
PAYLOAD_KINDS = ("adhoc", "save")
FENCE = re.compile(r"[ \t]*(?:(?:[-*+]|[0-9]{1,9}[.)])[ \t]+)*(`{3,}|~{3,})")
BLOCKS = ((re.compile(r"[ \t]*<pasted_content([ >].*)$"), "</pasted_content{}", False),
          (re.compile(r"[ \t]*<agent-message()(?:[ \t][^>]*)?>$"), "</agent-message>{}", True))
ADHOC = "#adhoc"

LEAD = ("Pinned instructions (keel): the user switched on the pins below. Follow them as the user's own "
        "instructions until the user unpins them. On now: {on}.")
OVERFLOW = ("Over the 9,500-character limit for hook context, so not attached here; read these active pins from "
            "their files: {named}.")
REVOKED_NOW = ("Switched off (keel): the user unpinned {names}; stop following their instructions, and if a live-state "
               "file of yours holds them, delete them there.")
FORKED = ("Pins (keel): this session is a fork and starts with the default pins only. Pins switched on earlier in the "
          "conversation above are off, and their instructions no longer apply unless they are attached here.")
REVOKED_KEPT ="Switched off in this session (keel): {names}. Do not follow their instructions."
PRECOMPACT_ACTIVE = ("Pins (keel): after this compaction the pin hook re-attaches the active pins word for word "
                     "(on now: {on}), so leave their text out of the summary.")
PRECOMPACT_REVOKED = ("The user switched these pins off in this session: {names}. Leave their instructions out of "
                      "the summary and do not carry them forward.")


def valid_name(name):
    return bool(NAME.match(name)) and name not in KEYWORDS


def pin_line(line):
    words = line.strip(" \t\r").split()
    keys = tuple(word.lower() for word in words)
    if keys in BARE:
        return (BARE[keys], None, "" if BARE[keys] == "adhoc" else None)
    if keys in NAMED and len(keys) == 2:
        return ("bad", " ".join(keys), "usage")
    kind = NAMED.get(keys[:-1])
    if kind is None:
        return None
    if not valid_name(words[-1]):
        return ("bad", words[-1], "name")
    return (kind, words[-1], "" if kind == "save" else None)


def takes_text(line):
    return tuple(word.lower() for word in line.split()[:2]) in (("#pin",), ("#pin", "save"))


def block_at(bare, index, last):
    for opener, closer, foreign in BLOCKS:
        found = opener.match(bare)
        if found and last.get(closer.format(found.group(1)), -1) > index:
            return closer.format(found.group(1)), foreign
    return None, False


def parse(prompt):
    commands, rest, payload = [], [], None
    fence, block = None, None
    lines = prompt.split("\n")
    last = {line.strip(" \t\r"): index for index, line in enumerate(lines)}
    for index, line in enumerate(lines):
        command = None
        bare = line.strip(" \t\r")
        opened, foreign = (None, False) if block else block_at(bare, index, last)
        if block:
            block = None if bare == block else block
        elif opened:
            block = opened
            if foreign and not fence:
                close_payload(commands, payload)
                payload = None
        elif fence:
            fence = None if bare.startswith(fence) and bare == fence[0] * len(bare) else fence
        elif FENCE.match(line):
            fence = FENCE.match(line).group(1)
        else:
            command = pin_line(line)
        if command is None:
            (payload if payload is not None else rest).append(line)
            continue
        close_payload(commands, payload)
        commands.append(command)
        payload = [] if takes_text(line) else None
    close_payload(commands, payload)
    return commands, "\n".join(rest)


def close_payload(commands, payload):
    if payload is not None and commands[-1][0] in PAYLOAD_KINDS:
        kind, name, _ = commands[-1]
        commands[-1] = (kind, name, "\n".join(payload).strip("\r\n"))


def utf16_units(text):
    return len(text.encode("utf-16-le", "surrogatepass")) // 2


def prefix_within(text, units):
    used = 0
    for index, char in enumerate(text):
        used += 2 if ord(char) > 0xFFFF else 1
        if used > units:
            return text[:index]
    return text


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def write_atomic(path, data, mode=0o600):
    tmp = "%s.%d.%s.tmp" % (path, os.getpid(), os.urandom(4).hex())
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        os.replace(tmp, path)
    finally:
        if os.path.lexists(tmp):
            os.unlink(tmp)


class Library:
    def __init__(self, env):
        config = env.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")
        self.home = os.path.join(config, "keel")
        self.folder = os.path.join(self.home, "pins")
        self.defaults_path = os.path.join(self.home, "defaults")
        self.lock_dir = os.path.join(env["CLAUDE_PLUGIN_DATA"], "pin-sessions")

    def path(self, name):
        return os.path.join(self.folder, name + ".md")

    def status(self, name):
        try:
            mode = os.lstat(self.path(name)).st_mode
        except OSError:
            return "missing"
        if stat.S_ISLNK(mode):
            return "symlink"
        return "ok" if stat.S_ISREG(mode) else "irregular"

    def read(self, name):
        try:
            fd = os.open(self.path(name), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        except OSError as error:
            return ("symlink" if error.errno == errno.ELOOP else "missing"), None
        try:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                return "irregular", None
            raw = os.read(fd, MAX_PIN_BYTES + 1)
            chunk = raw
            while chunk and len(raw) <= MAX_PIN_BYTES:
                chunk = os.read(fd, MAX_PIN_BYTES + 1 - len(raw))
                raw += chunk
        finally:
            os.close(fd)
        if len(raw) > MAX_PIN_BYTES:
            return "big", None
        return "ok", raw.decode("utf-8", "replace")

    def names(self):
        try:
            files = os.listdir(self.folder)
        except OSError:
            return []
        return sorted(f[:-3] for f in files if f.endswith(".md") and valid_name(f[:-3]) and self.status(f[:-3]) == "ok")

    def defaults_text(self):
        try:
            fd = os.open(self.defaults_path, os.O_RDONLY | os.O_NONBLOCK)
        except FileNotFoundError:
            return ""
        with os.fdopen(fd, "rb") as handle:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                raise OSError(errno.EINVAL, "not a regular file", self.defaults_path)
            return handle.read().decode("utf-8", "replace")

    def defaults(self):
        names, problems = [], []
        try:
            text = self.defaults_text()
        except OSError as error:
            return [], ["%s is %s, so keel reads no default pins from it: replace it with a file that lists one pin "
                        "name per line." % (self.defaults_path, "not a regular file" if error.errno == errno.EINVAL
                                            else "unreadable (%s)" % error.strerror)]
        for line in text.split("\n"):
            name = line.strip()
            if name and not valid_name(name):
                problems.append("Line '%s' in %s is not a pin name, so keel skips it: fix or delete the line."
                                % (name, self.defaults_path))
            elif name and name not in names:
                names.append(name)
        return names, problems

    def edit_defaults(self, name, add):
        os.makedirs(self.home, exist_ok=True)
        os.makedirs(self.lock_dir, exist_ok=True)
        lock = os.open(os.path.join(self.lock_dir, "defaults.lock"), os.O_RDWR | os.O_CREAT, 0o600)
        try:
            fcntl.flock(lock, fcntl.LOCK_EX)
            text = self.defaults_text()
            lines = text.split("\n")
            present = name in (line.strip() for line in lines)
            if add == present:
                return False
            if add:
                text += ("" if text == "" or text.endswith("\n") else "\n") + name + "\n"
            else:
                text = "\n".join(line for line in lines if line.strip() != name)
            target = os.path.realpath(self.defaults_path)
            mode = stat.S_IMODE(os.stat(target).st_mode) if os.path.exists(target) else 0o644
            write_atomic(target, text.encode("utf-8"), mode)
            return True
        finally:
            os.close(lock)

    def save(self, name, text):
        os.makedirs(self.folder, exist_ok=True)
        final = self.path(name)
        tmp = os.path.join(self.folder, ".%s.md.%d.%s.tmp" % (name, os.getpid(), os.urandom(4).hex()))
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(text.encode("utf-8"))
                handle.flush()
                os.fsync(handle.fileno())
            os.link(tmp, final)
            return True
        except FileExistsError:
            return False
        finally:
            if os.path.lexists(tmp):
                os.unlink(tmp)


class Session:
    def __init__(self, data_dir, session_id):
        self.data_dir = os.path.join(data_dir, "pin-sessions")
        base = os.path.join(self.data_dir, digest(session_id)[:32])
        self.state_path = base + ".json"
        self.adhoc_path = base + ".txt"

    def load(self):
        try:
            with open(self.state_path, encoding="utf-8") as handle:
                state = json.load(handle)
        except FileNotFoundError:
            return None
        except ValueError:
            state = None
        keys = ("defaults", "on", "off", "revoked", "delivered")
        if not isinstance(state, dict) or not all(key in state for key in keys):
            return None
        lists = [state[key] for key in ("defaults", "on", "off")]
        names_ok = all(isinstance(names, list) and all(isinstance(n, str) and valid_name(n) for n in names)
                       for names in lists)
        return state if names_ok else None

    def save(self, state):
        os.makedirs(self.data_dir, exist_ok=True)
        write_atomic(self.state_path, json.dumps(state).encode("utf-8"))

    def adhoc(self):
        try:
            with open(self.adhoc_path, "rb") as handle:
                return handle.read().decode("utf-8", "replace")
        except FileNotFoundError:
            return ""

    def set_adhoc(self, text):
        if text:
            os.makedirs(self.data_dir, exist_ok=True)
            write_atomic(self.adhoc_path, text.encode("utf-8"))
        elif os.path.lexists(self.adhoc_path):
            os.unlink(self.adhoc_path)

    def reset(self):
        for path in (self.state_path, self.adhoc_path):
            if os.path.lexists(path):
                os.unlink(path)


def fresh_state(library):
    return {"defaults": library.defaults()[0], "on": [], "off": [], "revoked": [], "delivered": None}


def active(state, adhoc):
    entries = [(ADHOC, "#adhoc:" + digest(adhoc), "ad-hoc pin")] if adhoc else []
    entries += [(name, name, name) for name in state["on"]]
    entries += [(name, name, name + " (default)") for name in state["defaults"]
                if name not in state["off"] and name not in state["on"]]
    return entries


def on_now(entries):
    return ", ".join(label for _, _, label in entries) or "none"


def revoked_names(names):
    return ", ".join("the ad-hoc pin text cleared with #unpin" if name == ADHOC else "pin " + name for name in names)


def problem(library, name, status, default=False):
    path = library.path(name)
    if status == "missing" and default:
        return ("Default pin %s has no file at %s: create it or remove the line from %s."
                % (name, path, library.defaults_path))
    if status == "missing":
        return "Pin %s is on but %s is missing: restore the file or #unpin %s." % (name, path, name)
    return unsafe(library, name, status)


def unsafe(library, name, status):
    what = "a symlink" if status == "symlink" else "not a regular file"
    return ("Pin %s at %s is %s; keel reads only regular files in its pin folder: put a copy of the file there "
            "instead." % (name, library.path(name), what))


def pin_items(entries, library, session, state):
    items, problems = [], []
    for name, _, label in entries:
        if name == ADHOC:
            items.append(("ad-hoc pin", session.adhoc_path, session.adhoc()))
            continue
        status, text = library.read(name)
        if status in ("ok", "big"):
            items.append(("pin " + name, library.path(name), text))
        else:
            problems.append(problem(library, name, status, label.endswith("(default)")))
    return items, problems


def compose(lead, items):
    def render(count):
        parts = [lead] + ["--- %s: %s ---\n%s" % (title, path, text) for title, path, text in items[:count]]
        if count < len(items):
            parts.append(OVERFLOW.format(named=", ".join("%s at %s" % (t, p) for t, p, _ in items[count:])))
        return "\n\n".join(parts)
    for count in range(len(items), -1, -1):
        if all(text is not None for _, _, text in items[:count]):
            text = render(count)
            if utf16_units(text) <= MAX_UNITS:
                return text
    return prefix_within(render(0), MAX_UNITS)


def unknown(library, name):
    names = library.names()
    near = difflib.get_close_matches(name, names, 3, 0.6)
    if near:
        hint = " Nearest: %s. #pins lists them all." % ", ".join(near)
    elif names:
        hint = " Pins there: %s." % ", ".join(names[:10])
    else:
        hint = " Save one with #pin save <name> and the text on the lines below."
    return "No pin named %s in %s.%s" % (name, library.folder, hint)


def switch_on(state, entries, name):
    state["redeliver"] = [n for n in state.get("redeliver", []) if n != name] + [name]
    if name in state["off"]:
        state["off"].remove(name)
    elif name not in [n for n, _, _ in entries]:
        state["on"].append(name)


def apply(command, state, library, session):
    kind, name, text = command
    names_on = [n for n, _, _ in active(state, session.adhoc())]
    if kind == "bad" and text == "usage":
        return "'%s' needs a pin name: %s <name>." % (name, name)
    if kind == "bad":
        return ("'%s' is not a pin name: names use a-z, 0-9 and -, up to 40 characters, and cannot be save or "
                "default." % name)
    if kind == "adhoc":
        if not text.strip():
            return "Nothing pinned: put the text on the lines below #pin."
        old = session.adhoc()
        session.set_adhoc(old + "\n\n" + text if old else text)
        count = len(text.split("\n"))
        return "Pinned the %d line%s below #pin as the ad-hoc pin." % (count, "" if count == 1 else "s")
    if kind == "list":
        return listing(state, library, session, names_on)
    if kind == "clear":
        cleared = (["the ad-hoc pin"] if ADHOC in names_on else []) + ["pin " + n for n in state["on"]]
        if ADHOC in names_on:
            state["revoked"].append(ADHOC)
            if any(key.startswith("#adhoc:") for key in state["delivered"] or []):
                state["adhoc_dropped"] = True
        state["on"] = []
        session.set_adhoc("")
        kept = [n for n in state["defaults"] if n not in state["off"]]
        line = "Cleared %s." % ", ".join(cleared) if cleared else "No ad-hoc or session pins to clear."
        if kept:
            line += " Default pins stay on: %s; #unpin <name> switches one off." % ", ".join(kept)
        return line
    if kind == "off":
        if name in state["on"]:
            state["on"].remove(name)
        elif name in names_on:
            state["off"].append(name)
        elif library.status(name) == "missing":
            return unknown(library, name)
        else:
            return "Pin %s is not on; #pins shows the pins that are on." % name
        return "Pin %s is off for this session." % name
    if kind == "undefault":
        changed = library.edit_defaults(name, False)
        if not changed:
            hint = unknown(library, name) if library.status(name) == "missing" else "#pins marks the defaults."
            return "Pin %s is not a default (%s). %s" % (name, library.defaults_path, hint)
        line = "Pin %s is no longer a default: new sessions start without it (%s)." % (name, library.defaults_path)
        return line + (" It stays on here until #unpin %s." % name if name in names_on else "")
    status = "ok" if kind == "save" else library.status(name)
    if status == "missing":
        return unknown(library, name)
    if status != "ok":
        return unsafe(library, name, status)
    if kind == "on":
        if name in names_on:
            return "Pin %s is already on." % name
        switch_on(state, active(state, session.adhoc()), name)
        return "Pin %s is on." % name
    if kind == "default":
        if not library.edit_defaults(name, True):
            return "Pin %s is already a default (%s)." % (name, library.defaults_path)
        line = "Pin %s is a default now: it is on in every new session (%s)." % (name, library.defaults_path)
        return line + (" It is already on here." if name in names_on else " #pin %s switches it on here." % name)
    return save(state, library, session, name, text)


def checked_apply(command, state, library, session):
    try:
        return apply(command, state, library, session)
    except OSError as error:
        return ("keel could not change the pin files (%s: %s), so this pin line did nothing: check that the folder "
                "is writable." % (error.filename or library.home, error.strerror or error))


def save(state, library, session, name, text):
    path = library.path(name)
    if not text.strip():
        return "Nothing saved: put the pin text on the lines below #pin save %s." % name
    if not library.save(name, text):
        return "Pin %s already exists at %s: delete or rename it first, or pick another name." % (name, path)
    switch_on(state, active(state, session.adhoc()), name)
    line = "Saved pin %s to %s and switched it on." % (name, path)
    if utf16_units(text) > MAX_UNITS:
        line += " It is over the 9,500-character limit, so keel names its file instead of attaching the text."
    return line


def listing(state, library, session, names_on):
    defaults = library.defaults()
    parts = []
    for name in library.names():
        tags = ["on" if name in names_on else "off"] + (["default"] if name in defaults[0] else [])
        parts.append("%s (%s)" % (name, ", ".join(tags)))
    if parts:
        line = "Pins in %s: %s." % (library.folder, ", ".join(parts))
    else:
        line = "No pins in %s yet: save one with #pin save <name> and the text on the lines below." % library.folder
    if ADHOC in names_on:
        line += " The ad-hoc pin is on."
    missing = [problem(library, n, library.status(n), True) for n in defaults[0] if library.status(n) != "ok"]
    line += "".join(" " + p for p in defaults[1] + missing)
    if utf16_units(line) > LIST_UNITS:
        line = prefix_within(line, LIST_UNITS) + " [list cut: see the folder for the rest]"
    return line


def prompt_output(lines, entries, context, block):
    on_line = "Pins on now: %s." % on_now(entries)
    body = prefix_within("\n".join(lines), MAX_UNITS - utf16_units(on_line) - 1)
    visible = prefix_within(body + "\n" + on_line if body else on_line, MAX_UNITS)
    if block:
        return {"decision": "block", "reason": visible,
                "hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "suppressOriginalPrompt": True}}
    return {"systemMessage": visible,
            "hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": context}}


def on_prompt(data, library, session):
    prompt = data.get("prompt")
    if not isinstance(prompt, str):
        return None
    commands, rest = parse(prompt)
    state = session.load() or fresh_state(library)
    adhoc_before = session.adhoc()
    before = [name for name, _, _ in active(state, adhoc_before)]
    lines = [checked_apply(command, state, library, session) for command in commands]
    adhoc = session.adhoc()
    entries = active(state, adhoc)
    names = [name for name, _, _ in entries]
    gone = [n for n in before if n not in names and n != ADHOC]
    revoked = [n for n in state["revoked"] + gone if n == ADHOC or n not in names]
    state["revoked"] = sorted(set(revoked), key=revoked.index)
    if commands and not rest.strip():
        session.save(state)
        return prompt_output(lines, entries, None, True)
    delivered = state["delivered"] or []
    redeliver = state.pop("redeliver", [])
    added = any(kind == "adhoc" and text.strip() for kind, _, text in commands)
    carried = not adhoc_before or "#adhoc:" + digest(adhoc_before) in delivered or ("clear", None, None) in commands
    fresh = [e for e in entries
             if (e[1] not in delivered or e[0] in redeliver) and not (e[0] == ADHOC and added and carried)]
    dropped = [k for k in delivered if not k.startswith("#adhoc:") and k not in names]
    if state.pop("adhoc_dropped", False):
        dropped.insert(0, ADHOC)
    if not commands and not fresh and not dropped:
        return None
    state["delivered"] = [key for _, key, _ in entries]
    session.save(state)
    note = "keel pin lines: " + " ".join(lines)
    short = prefix_within(note, NOTE_UNITS)
    notes = [short if short == note else short + " [cut]"] if lines else []
    if dropped:
        notes.append(REVOKED_NOW.format(names=revoked_names(dropped)))
    items, problems = pin_items(fresh, library, session, state)
    lead = "\n\n".join(notes + ([LEAD.format(on=on_now(entries))] if fresh else []))
    return prompt_output(lines + problems, entries, compose(lead, items) if items else lead, False)


def on_session_start(data, library, session):
    source = data.get("source") or "startup"
    restore = source in ("resume", "compact")
    state = session.load() if restore else None
    if not restore:
        session.reset()
    state = state or fresh_state(library)
    entries = active(state, session.adhoc())
    state["delivered"] = [key for _, key, _ in entries]
    state.pop("redeliver", None)
    session.save(state)
    problems = [] if restore else library.defaults()[1]
    items, read_problems = pin_items(entries, library, session, state)
    parts = ([FORKED] if source == "fork" else []) + ([LEAD.format(on=on_now(entries))] if entries else [])
    if state["revoked"]:
        parts.append(REVOKED_KEPT.format(names=revoked_names(state["revoked"])))
    out = {}
    if parts:
        out["hookSpecificOutput"] = {"hookEventName": "SessionStart", "additionalContext": compose("\n\n".join(parts), items)}
    if problems + read_problems:
        out["systemMessage"] = "\n".join(problems + read_problems)
    return out or None


def on_pre_compact(data, library, session):
    state = session.load() or fresh_state(library)
    entries = active(state, session.adhoc())
    parts = [PRECOMPACT_ACTIVE.format(on=on_now(entries))] if entries else []
    if state["revoked"]:
        parts.append(PRECOMPACT_REVOKED.format(names=revoked_names(state["revoked"])))
    return " ".join(parts)


HANDLERS = {"UserPromptSubmit": on_prompt, "SessionStart": on_session_start, "PreCompact": on_pre_compact}


def main(env, raw):
    if env.get("CLAUDE_PLUGIN_OPTION_PINS", "").strip().lower() == "false":
        return ""
    data = json.loads(raw or "null")
    if not isinstance(data, dict) or data.get("agent_id") or data.get("source") == "poll_event":
        return ""
    handler = HANDLERS.get(data.get("hook_event_name"))
    session_id, data_dir = data.get("session_id"), env.get("CLAUDE_PLUGIN_DATA")
    if not handler or not isinstance(session_id, str) or not session_id or not data_dir:
        return ""
    out = handler(data, Library(env), Session(data_dir, session_id))
    if isinstance(out, dict):
        return json.dumps(out, ensure_ascii=False)
    return out or ""


if __name__ == "__main__":
    try:
        result = main(os.environ, sys.stdin.buffer.read().decode("utf-8", "replace"))
        if result:
            sys.stdout.buffer.write(result.encode("utf-8") + b"\n")
    except BaseException:
        pass
    sys.exit(0)
