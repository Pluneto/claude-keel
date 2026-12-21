# Pins

Back to the [README](../README.md). `<config>` is the folder in `$CLAUDE_CONFIG_DIR` if you set it, else `~/.claude`.

A pin is a Markdown file, `<config>/keel/pins/<name>.md`. keel attaches the text of every pin that is on to your conversation, as your own instructions, and attaches it again after every compaction. Names use `a-z`, `0-9` and `-`, up to 40 characters (`save` and `default` are taken).

Type these lines in a message, each on a line of its own:

| Line | What it does |
|---|---|
| `#pin <name>` | Switches that pin on for this session. |
| `#unpin <name>` | Switches it off for this session; this works for a default pin too. |
| `#pins` | Lists your pins and shows which are on. |
| `#pin save <name>` | Saves the lines below it as a new pin and switches it on. An existing name is refused. |
| `#pin` | Pins the lines below it for this session only (the ad-hoc pin, not saved). |
| `#unpin` | Switches off the ad-hoc pin and the pins you switched on in this session; default pins stay on. |
| `#pin default <name>` | Adds the pin to your default pins, which are on in every new session. |
| `#unpin default <name>` | Takes it off the default pins. |
| `#pin default model <name>` | Adds the pin to the default pins of the model family this session is on. |
| `#unpin default model <name>` | Takes it off that family's default pins. |

A message that holds only pin lines (and the text below `#pin` or `#pin save`) gets keel's answer at once and starts no Claude turn; the pins reach Claude with your next message. Pin lines inside a normal message apply too, and the message goes on. A pin line counts only on a line of its own, outside a fenced code block (```` ``` ```` or `~~~`), outside a paste that Claude Code marks as pasted text, and outside a background subagent's report (an `<agent-message …>` line, the report, and a `</agent-message>` line; the report ends at the first `</agent-message>` line). The text below `#pin` or `#pin save` runs to the next pin line or to a subagent's report outside a fenced code block, which stays in the message. Claude Code does not mark every paste, so put text you paste from elsewhere in a fenced code block when it may hold pin lines.

**Default pins are your custom instructions.** `<config>/keel/defaults` lists one pin name per line; those pins are on at the start of every session and after `/clear`. Edit the starter pin `instructions` or the list as you like; a change to the list applies to new sessions.

**Default pins per model family.** A family is the word in the model's name that Claude Code also uses as its alias: `opus`, `sonnet`, `haiku`, `fable`. `<config>/keel/defaults.opus`, with one pin name per line like `defaults`, lists pins that are on in every session on an Opus model, on top of the global `defaults`; `defaults.sonnet` and the others work the same way. Edit the file, or type `#pin default model <name>` in a session on that family; the answer names the file it changed. `#pins` shows where each default comes from and which family the session is on. Only a family word works: keel never applies a file such as `defaults.claude-opus-5-6`, and `keel check`, which `/keel:setup` runs first, tells you to rename it. `#pin default model` without a name after it makes the pin called `model` a global default.

**When the model changes.** With your next message, the old family's default pins go off and the new family's come on, and keel tells Claude that the model changed. A pin you switched on yourself with `#pin <name>` stays on, also when it was already on as a default, and one you switched off with `#unpin <name>` stays off. With the `opusplan` alias, the pins swap each time plan mode changes the model, if Claude Code reports that change to hooks (not verified).

**When keel learns the model.** Claude Code names the model at the start of a new session, after a compaction, when you switch the model, and, from 2.1.345, at the end of each turn. keel takes the model from the session start and from a model switch; the end of a turn only fills in a model keel does not know for certain, so one turn served by a fallback model does not swap your pins. After `/clear`, keel uses the model the same Claude Code process was on. A fork, and a resumed session that keel has no model for, start without a model name: only the global defaults are on in the first turn, and the family's pins arrive with your next message after it. A session resumed with another `--model` starts with the pins of the model it was on before, and swaps them with your next message after the first turn. Until keel knows the model, `#pin default model <name>` changes nothing and says so; switching the model with `/model` teaches keel the model too. This was proven on Claude Code 2.1.354. Before 2.1.345 the end of a turn names no model, so keel learns it only at session start, after a compaction and when you switch.

**Compaction, resume and `/clear`.** After a compaction, and when you resume a session, every pin that was on comes back, and a pin you switched off stays off. `/clear` starts a new conversation, so only the default pins come back, the global ones and those of the model family.

**Size limit.** keel keeps the pins it attaches, with its notes on them, within 9,500 characters (Claude Code caps hook context at 10,000). Over it, keel attaches whole pins in this order: the ad-hoc pin, the pins you switched on, the global default pins, the model family's default pins, and names the rest with their file paths, as many as fit.

**Sharing a pin.** A pin is just a file: send it, commit it or post it as a gist. To use one, save it as `<config>/keel/pins/<name>.md` and type `#pin <name>`. [`plugins/keel/examples/pins/`](../plugins/keel/examples/pins) has a few to start from.

**Security.** A pin's text reaches Claude as your own instruction, so a pin file from someone else becomes your instruction: read it before you save it or switch it on. keel never makes a shared pin a default on its own, never treats lines inside a pin file as pin lines, and reads only regular files in the pin folder. keel also cannot tell who wrote a prompt: Claude Code runs the same hook, with the same fields, for prompts you did not type. keel ignores pin lines in a background subagent's report: Claude Code wraps the report in an `<agent-message …>` block and escapes any `</agent-message>` inside it, so a report cannot end its block early. A prompt from `/loop` or a scheduled task arrives unmarked, as its plain text, so its pin lines act like typed ones, also when Claude or `/loop` itself wrote that prompt. A message from another session arrives in a different block (`<cross-session-message …>` in Claude Code 2.1.334), which keel does not skip and has not been tested against: treat a pin line in one as acting like one you typed.
