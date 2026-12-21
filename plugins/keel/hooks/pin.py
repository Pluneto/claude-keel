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

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from model_family import family_of

MAX_UNITS = 9500
MAX_PIN_BYTES = MAX_UNITS * 3
MAX_MODEL_BYTES = 1000
LIST_UNITS = 6000
NOTE_UNITS = 1500
NAME = re.compile(r"[a-z0-9-]{1,40}\Z")
KEYWORDS = ("save", "default")
BARE = {("#pin",): "adhoc", ("#pins",): "list", ("#unpin",): "clear"}
NAMED = {("#pin",): "on", ("#unpin",): "off", ("#pin", "save"): "save", ("#pin", "default"): "default",
         ("#unpin", "default"): "undefault", ("#pin", "default", "model"): "default model",
         ("#unpin", "default", "model"): "undefault model"}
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
MODEL_CHANGED = "The session's model changed to {model}, so these default pins are off: {names}."
MODEL_OFF_NOW = ("Switched off (keel): the session's model changed to {model}, so these default pins are off: {names}; "
                 "stop following their instructions, and if a live-state file of yours holds them, delete them there.")
UNLISTED = "These pins are no longer default pins, so they are off: {names}."
UNLISTED_NOW = ("Switched off (keel): these pins are no longer default pins: {names}; stop following their "
                "instructions, and if a live-state file of yours holds them, delete them there.")
UNSAVED = ("keel could not save which pins are on in this session ({path}: {why}), so #pin and #unpin do not work "
           "here: make that folder writable.")
MODEL_UNKNOWN = "keel does not know this session's model yet"
NO_FAMILY_NAME = "keel knows no family name for this session's model, {model}"
FORKED = ("Pins (keel): this session is a fork and starts with the default pins only. Pins switched on earlier in the "
          "conversation above are off, and their instructions no longer apply unless they are attached here.")
REVOKED_KEPT ="Switched off in this session (keel): {names}. Do not follow their instructions."
MODEL_OFF_KEPT = "Off since the session's model changed to {model} (keel): {names}. Do not follow their instructions."
PRECOMPACT_ACTIVE = ("Pins (keel): after this compaction the pin hook re-attaches the active pins word for word "
                     "(on now: {on}), so leave their text out of the summary.")
PRECOMPACT_REVOKED = ("The user switched these pins off in this session: {names}. Leave their instructions out of "
                      "the summary and do not carry them forward.")
PRECOMPACT_MODEL = ("These default pins are off because the session's model changed to {model}: {names}. Leave their "
                    "instructions out of the summary and do not carry them forward.")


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
        self.lock_dir = os.path.join(env["CLAUDE_PLUGIN_DATA"], "pin-sessions")

    def path(self, name):
        return os.path.join(self.folder, name + ".md")

    def defaults_path(self, family=None):
        return os.path.join(self.home, "defaults." + family if family else "defaults")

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

    def defaults_text(self, family=None):
        path = self.defaults_path(family)
        try:
            fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
        except FileNotFoundError:
            return ""
        with os.fdopen(fd, "rb") as handle:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                raise OSError(errno.EINVAL, "not a regular file", path)
            return handle.read().decode("utf-8", "replace")

    def defaults(self, family=None):
        names, problems = [], []
        path = self.defaults_path(family)
        try:
            text = self.defaults_text(family)
        except OSError as error:
            return [], ["%s is %s, so keel reads no default pins from it: replace it with a file that lists one pin "
                        "name per line." % (path, "not a regular file" if error.errno == errno.EINVAL
                                            else "unreadable (%s)" % error.strerror)]
        for line in text.split("\n"):
            name = line.strip()
            if name and not valid_name(name):
                problems.append("Line '%s' in %s is not a pin name, so keel skips it: fix or delete the line."
                                % (name, path))
            elif name and name not in names:
                names.append(name)
        return names, problems

    def edit_defaults(self, name, add, family=None):
        os.makedirs(self.home, exist_ok=True)
        os.makedirs(self.lock_dir, exist_ok=True)
        lock = os.open(os.path.join(self.lock_dir, "defaults.lock"), os.O_RDWR | os.O_CREAT, 0o600)
        try:
            fcntl.flock(lock, fcntl.LOCK_EX)
            text = self.defaults_text(family)
            lines = text.split("\n")
            present = name in (line.strip() for line in lines)
            if add == present:
                return False
            if add:
                text += ("" if text == "" or text.endswith("\n") else "\n") + name + "\n"
            else:
                text = "\n".join(line for line in lines if line.strip() != name)
            target = os.path.realpath(self.defaults_path(family))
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


def read_model(path):
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
    except OSError:
        return None
    try:
        raw = os.read(fd, MAX_MODEL_BYTES + 1) if stat.S_ISREG(os.fstat(fd).st_mode) else b""
    except OSError:
        return None
    finally:
        os.close(fd)
    return raw.decode("utf-8", "replace") if len(raw) <= MAX_MODEL_BYTES else None


class Session:
    def __init__(self, data_dir, session_id, pid):
        self.data_dir = os.path.join(data_dir, "pin-sessions")
        base = os.path.join(self.data_dir, digest(session_id)[:32])
        self.state_path = base + ".json"
        self.adhoc_path = base + ".txt"
        self.model_path = base + ".model"
        self.guess_path = base + ".guess"
        usable = re.fullmatch(r"[0-9]{1,10}", pid)
        self.pid_path = os.path.join(self.data_dir, "pid-%s.model" % pid) if usable else None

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
        older = "family" not in state
        state = dict({"family": None, "family_defaults": [], "switched": {}}, **state)
        families = [state["family"]] if state["family"] is not None else []
        if not isinstance(state["revoked"], list) or not isinstance(state["switched"], dict):
            return None
        revoked = [name for name in state["revoked"] if name != ADHOC]
        lists = [state[key] for key in ("defaults", "family_defaults", "on", "off")]
        lists += [revoked, list(state["switched"])]
        names_ok = all(isinstance(names, list) and all(isinstance(n, str) and valid_name(n) for n in names)
                       for names in lists)
        families += state["switched"].values()
        if not names_ok or not all(isinstance(f, str) and re.fullmatch(r"[a-z]+", f) for f in families):
            return None
        if older:
            state["off"] += [name for name in revoked if name not in state["defaults"] + state["off"]]
        return state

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

    def model(self):
        return read_model(self.model_path) or read_model(self.guess_path)

    def doubt_model(self):
        if os.path.lexists(self.model_path):
            os.replace(self.model_path, self.guess_path)

    def guess_model(self, model):
        self.write_model(self.guess_path, model)
        self.record_process_model(model)

    def fill_in_model(self, model):
        if os.path.lexists(self.model_path):
            if read_model(self.model_path):
                return
            os.unlink(self.model_path)
        os.makedirs(self.data_dir, exist_ok=True)
        tmp = "%s.%d.tmp" % (self.model_path, os.getpid())
        write_atomic(tmp, model.encode("utf-8"))
        try:
            os.link(tmp, self.model_path)
        finally:
            os.unlink(tmp)
        self.settle_model(model)

    def settle_model(self, model):
        if os.path.lexists(self.guess_path):
            os.unlink(self.guess_path)
        self.record_process_model(model)

    def process_model(self):
        return read_model(self.pid_path) if self.pid_path else None

    def forget_process_model(self):
        if self.pid_path and os.path.lexists(self.pid_path):
            os.unlink(self.pid_path)

    def write_model(self, path, model):
        if read_model(path) != model:
            os.makedirs(self.data_dir, exist_ok=True)
            write_atomic(path, model.encode("utf-8"))

    def record_process_model(self, model):
        if self.pid_path:
            self.write_model(self.pid_path, model)

    def record_model(self, model):
        self.write_model(self.model_path, model)
        self.settle_model(model)

    def reset(self):
        for path in (self.state_path, self.adhoc_path):
            if os.path.lexists(path):
                os.unlink(path)


def fresh_state(library, family):
    return {"defaults": library.defaults()[0], "family": family,
            "family_defaults": library.defaults(family)[0] if family else [],
            "on": [], "off": [], "revoked": [], "switched": {}, "delivered": None}


def follow_model(state, library, model):
    family = family_of(model)
    if not model or family == state["family"]:
        return None
    before, old = [name for name, _, _ in active(state, "")], state["family"]
    state["family"] = family
    state["family_defaults"], problems = library.defaults(family) if family else ([], [])
    now = [name for name, _, _ in active(state, "")]
    state["switched"].update((name, old) for name in before if name not in now)
    state["switched"] = {name: was for name, was in state["switched"].items()
                         if name not in now and was != family}
    state["revoked"] = [name for name in state["revoked"] if name not in now]
    return problems


def unpinned_by_hand(state, names):
    for name in names:
        if state["switched"].pop(name, None):
            state["revoked"].append(name)


def model_change(state, names):
    family = state["family"]
    return {"model": "the %s family" % family if family else "one whose family name keel does not know",
            "names": ", ".join("pin %s (%s)" % (name, default_tag(state["switched"][name])) for name in names)}


def default_tag(family):
    return "default for %s" % family if family else "default"


def label(state, name):
    if name in state["defaults"]:
        return "%s (%s)" % (name, default_tag(None))
    if name in state["family_defaults"]:
        return "%s (%s)" % (name, default_tag(state["family"]))
    return name


def active(state, adhoc):
    entries = [(ADHOC, "#adhoc:" + digest(adhoc), "ad-hoc pin")] if adhoc else []
    by_default = [name for name in state["defaults"] + state["family_defaults"] if name not in state["off"]]
    return entries + [(name, name, label(state, name)) for name in dict.fromkeys(state["on"] + by_default)]


def on_now(entries):
    return ", ".join(label for _, _, label in entries) or "none"


def revoked_names(names):
    return ", ".join("the ad-hoc pin text cleared with #unpin" if name == ADHOC else "pin " + name for name in names)


def problem(library, name, status, list_path=None):
    path = library.path(name)
    if status == "missing" and list_path:
        return ("Default pin %s has no file at %s: create it or remove the line from %s."
                % (name, path, list_path))
    if status == "missing":
        return "Pin %s is on but %s is missing: restore the file or #unpin %s." % (name, path, name)
    return unsafe(library, name, status)


def unsafe(library, name, status):
    what = "a symlink" if status == "symlink" else "not a regular file"
    return ("Pin %s at %s is %s; keel reads only regular files in its pin folder: put a copy of the file there "
            "instead." % (name, library.path(name), what))


def listed_in(state, library, name):
    if name in state["defaults"]:
        return library.defaults_path()
    return library.defaults_path(state["family"]) if name in state["family_defaults"] else None


def pin_items(entries, library, session, state):
    items, problems = [], []
    for name, _, _ in entries:
        if name == ADHOC:
            items.append(("ad-hoc pin", session.adhoc_path, session.adhoc()))
            continue
        status, text = library.read(name)
        if status in ("ok", "big"):
            items.append(("pin " + name, library.path(name), text))
        else:
            problems.append(problem(library, name, status, listed_in(state, library, name)))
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
    if name == "model":
        hint += " A default for one model family is written #pin default model <name>."
    return "No pin named %s in %s.%s" % (name, library.folder, hint)


def no_family(session):
    model = session.model()
    if model:
        return ("Nothing changed: %s. #pin default <name> makes a pin a default on every model."
                % NO_FAMILY_NAME.format(model=model))
    return ("Nothing changed: %s. It learns the model at session start, on a model switch and, from Claude Code "
            "2.1.345, at the end of a turn: send the line again after Claude's next reply, or switch the model with "
            "/model first." % MODEL_UNKNOWN)


def switch_on(state, name):
    state["redeliver"] = [n for n in state.get("redeliver", []) if n != name] + [name]
    if name in state["off"]:
        state["off"].remove(name)
    if name not in state["on"]:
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
        kept = [n for n in dict.fromkeys(state["defaults"] + state["family_defaults"]) if n not in state["off"]]
        cleared = ["the ad-hoc pin"] if ADHOC in names_on else []
        cleared += [("the #pin choice for " if n in kept else "pin ") + n for n in state["on"]]
        if ADHOC in names_on:
            state["revoked"].append(ADHOC)
            if any(key.startswith("#adhoc:") for key in state["delivered"] or []):
                state["adhoc_dropped"] = True
        unpinned_by_hand(state, state["on"])
        state["on"] = []
        session.set_adhoc("")
        line = "Cleared %s." % ", ".join(cleared) if cleared else "No ad-hoc or session pins to clear."
        if kept:
            line += " Default pins stay on: %s; #unpin <name> switches one off." % ", ".join(kept)
        return line
    if kind == "off":
        if name in names_on:
            state["on"] = [n for n in state["on"] if n != name]
            state["off"].append(name)
            unpinned_by_hand(state, [name])
        elif library.status(name) == "missing":
            return unknown(library, name)
        else:
            return "Pin %s is not on; #pins shows the pins that are on." % name
        return "Pin %s is off for this session." % name
    family = None
    if kind.endswith(" model"):
        kind, family = kind.split()[0], state["family"]
        if not family:
            return no_family(session)
    tag, path = "a " + default_tag(family), library.defaults_path(family)
    where = " on " + family if family else ""
    if kind == "undefault":
        if not library.edit_defaults(name, False, family):
            hint = unknown(library, name) if library.status(name) == "missing" else "#pins marks the defaults."
            return "Pin %s is not %s (%s). %s" % (name, tag, path, hint)
        other = None if family else state["family"]
        if name in library.defaults(other)[0]:
            return ("Pin %s is no longer %s (%s), but it is still a %s (%s)."
                    % (name, tag, path, default_tag(other), library.defaults_path(other)))
        line = "Pin %s is no longer %s: new sessions%s start without it (%s)." % (name, tag, where, path)
        until = "" if name in state["on"] + state["defaults"] else " or a model change"
        return line + (" It stays on here until #unpin %s%s." % (name, until) if name in names_on else "")
    status = "ok" if kind == "save" else library.status(name)
    if status == "missing":
        return unknown(library, name)
    if status != "ok":
        return unsafe(library, name, status)
    if kind == "on":
        if name in state["on"]:
            return "Pin %s is already on." % name
        if name in names_on:
            state["on"].append(name)
            return "Pin %s is already on as a default, and it stays on if the model changes." % name
        switch_on(state, name)
        return "Pin %s is on." % name
    if kind == "default":
        if not library.edit_defaults(name, True, family):
            return "Pin %s is already %s (%s)." % (name, tag, path)
        line = "Pin %s is %s now: it is on in every new session%s (%s)." % (name, tag, where, path)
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
    switch_on(state, name)
    line = "Saved pin %s to %s and switched it on." % (name, path)
    if utf16_units(text) > MAX_UNITS:
        line += " It is over the 9,500-character limit, so keel names its file instead of attaching the text."
    return line


def listing(state, library, session, names_on):
    family = state["family"]
    lists = [("global default", library.defaults_path(), library.defaults())]
    if family:
        lists.append((default_tag(family), library.defaults_path(family), library.defaults(family)))
    parts = []
    for name in library.names():
        tags = ["on" if name in names_on else "off"] + [tag for tag, _, (names, _) in lists if name in names]
        parts.append("%s (%s)" % (name, ", ".join(tags)))
    if parts:
        line = "Pins in %s: %s." % (library.folder, ", ".join(parts))
    else:
        line = "No pins in %s yet: save one with #pin save <name> and the text on the lines below." % library.folder
    if ADHOC in names_on:
        line += " The ad-hoc pin is on."
    if family:
        line += (" This session is on the %s family; the file for its own default pins is %s."
                 % (family, library.defaults_path(family)))
    elif session.model():
        line += " %s, so only the global defaults apply." % NO_FAMILY_NAME.format(model=session.model())
    else:
        line += " %s, so only the global defaults apply." % MODEL_UNKNOWN
    for _, path, (names, problems) in lists:
        missing = [problem(library, n, library.status(n), path) for n in names if library.status(n) != "ok"]
        line += "".join(" " + p for p in problems + missing)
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
    model = session.model()
    state = session.load() or fresh_state(library, family_of(model))
    list_problems = follow_model(state, library, model)
    adhoc_before = session.adhoc()
    before = [name for name, _, _ in active(state, adhoc_before)]
    lines = [checked_apply(command, state, library, session) for command in commands]
    adhoc = session.adhoc()
    entries = active(state, adhoc)
    names = [name for name, _, _ in entries]
    gone = [n for n in before if n not in names and n != ADHOC]
    revoked = [n for n in state["revoked"] + gone if n == ADHOC or n not in names]
    state["revoked"] = sorted(set(revoked), key=revoked.index)
    state["switched"] = {n: was for n, was in state["switched"].items() if n not in names + gone}
    if commands and not rest.strip():
        session.save(state)
        return prompt_output(lines + (list_problems or []), entries, None, True)
    delivered = state["delivered"] or []
    redeliver = state.pop("redeliver", [])
    added = any(kind == "adhoc" and text.strip() for kind, _, text in commands)
    carried = not adhoc_before or "#adhoc:" + digest(adhoc_before) in delivered or ("clear", None, None) in commands
    fresh = [e for e in entries
             if (e[1] not in delivered or e[0] in redeliver) and not (e[0] == ADHOC and added and carried)]
    dropped = [k for k in delivered if not k.startswith("#adhoc:") and k not in names]
    if state.pop("adhoc_dropped", False):
        dropped.insert(0, ADHOC)
    if not commands and not fresh and not dropped and not list_problems:
        if list_problems is not None:
            session.save(state)
        return None
    state["delivered"] = [key for _, key, _ in entries]
    session.save(state)
    note = "keel pin lines: " + " ".join(lines)
    short = prefix_within(note, NOTE_UNITS)
    notes = [short if short == note else short + " [cut]"] if lines else []
    by_model = [n for n in dropped if n in state["switched"]]
    by_user = [n for n in dropped if n in state["revoked"] or n == ADHOC]
    unlisted = [n for n in dropped if n not in by_model + by_user]
    if by_user:
        notes.append(REVOKED_NOW.format(names=revoked_names(by_user)))
    if by_model:
        changed = model_change(state, by_model)
        notes.append(MODEL_OFF_NOW.format(**changed))
        lines.append(MODEL_CHANGED.format(**changed))
    if unlisted:
        notes.append(UNLISTED_NOW.format(names=revoked_names(unlisted)))
        lines.append(UNLISTED.format(names=revoked_names(unlisted)))
    lines += list_problems or []
    items, problems = pin_items(fresh, library, session, state)
    lead = "\n\n".join(notes + ([LEAD.format(on=on_now(entries))] if fresh else []))
    return prompt_output(lines + problems, entries, compose(lead, items), False)


def on_session_start(data, library, session):
    source = data.get("source") or "startup"
    restore = source in ("resume", "compact")
    state = session.load() if restore else None
    if not restore:
        session.reset()
    model = session.model()
    state = state or fresh_state(library, family_of(model))
    list_problems = follow_model(state, library, model) or []
    entries = active(state, session.adhoc())
    state["delivered"] = [key for _, key, _ in entries]
    state.pop("redeliver", None)
    problems = list_problems
    if not restore:
        problems = library.defaults()[1] + (library.defaults(state["family"])[1] if state["family"] else [])
    try:
        session.save(state)
    except OSError as error:
        problems = problems + [UNSAVED.format(path=session.data_dir, why=error.strerror or error)]
    items, read_problems = pin_items(entries, library, session, state)
    parts = ([FORKED] if source == "fork" else []) + ([LEAD.format(on=on_now(entries))] if entries else [])
    if state["revoked"]:
        parts.append(REVOKED_KEPT.format(names=revoked_names(state["revoked"])))
    if state["switched"]:
        parts.append(MODEL_OFF_KEPT.format(**model_change(state, state["switched"])))
    out = {}
    if parts:
        out["hookSpecificOutput"] = {"hookEventName": "SessionStart", "additionalContext": compose("\n\n".join(parts), items)}
    if problems + read_problems:
        out["systemMessage"] = "\n".join(problems + read_problems)
    return out or None


def on_pre_compact(data, library, session):
    model = session.model()
    state = session.load() or fresh_state(library, family_of(model))
    follow_model(state, library, model)
    entries = active(state, session.adhoc())
    parts = [PRECOMPACT_ACTIVE.format(on=on_now(entries))] if entries else []
    if state["revoked"]:
        parts.append(PRECOMPACT_REVOKED.format(names=revoked_names(state["revoked"])))
    if state["switched"]:
        parts.append(PRECOMPACT_MODEL.format(**model_change(state, state["switched"])))
    return " ".join(parts)


HANDLERS = {"UserPromptSubmit": on_prompt, "SessionStart": on_session_start, "PreCompact": on_pre_compact}
MODEL_KEYS = {"SessionStart": "model", "PostModelSwitch": "to_model", "Stop": "model"}


def learn_model(data, session):
    event = data.get("hook_event_name")
    if event not in MODEL_KEYS:
        return
    model = data.get(MODEL_KEYS[event])
    model = model if isinstance(model, str) else None
    if model and event == "Stop":
        session.fill_in_model(model)
    elif model:
        session.record_model(model)
    elif event == "SessionStart":
        session.doubt_model()
        model = session.model() or (session.process_model() if data.get("source") == "clear" else None)
        if model:
            session.guess_model(model)
        else:
            session.forget_process_model()


def main(env, raw):
    data = json.loads(raw or "null")
    if not isinstance(data, dict) or data.get("agent_id") or data.get("source") == "poll_event":
        return ""
    session_id, data_dir = data.get("session_id"), env.get("CLAUDE_PLUGIN_DATA")
    if not isinstance(session_id, str) or not session_id or not data_dir:
        return ""
    session = Session(data_dir, session_id, env.get("CLAUDE_PID", ""))
    try:
        learn_model(data, session)
    except Exception:
        pass
    handler = HANDLERS.get(data.get("hook_event_name"))
    if not handler or env.get("CLAUDE_PLUGIN_OPTION_PINS", "").strip().lower() == "false":
        return ""
    out = handler(data, Library(env), session)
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
