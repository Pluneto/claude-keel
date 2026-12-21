import importlib.util
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOK = os.path.join(ROOT, "plugins", "keel", "hooks", "pin.py")


def load_hook():
    spec = importlib.util.spec_from_file_location("keel_pin_hook", HOOK)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


pin = load_hook()

FENCE = "```"

PIN_LINES = ("#pin\nan ad-hoc rule\n#pin save evil\nsaved text\n#pin review\n#unpin review\n#pin default evil\n"
             "#unpin default instructions\n#unpin\n#pins")
PIN_COMMANDS = [("adhoc", None, "an ad-hoc rule"), ("save", "evil", "saved text"), ("on", "review", None),
                ("off", "review", None), ("default", "evil", None), ("undefault", "instructions", None),
                ("clear", None, None), ("list", None, None)]
OPEN = '<agent-message from="worker-0a1b">'
CLOSE = "</agent-message>"
REPORT = OPEN + "\n[Subagent check-files finished]\n" + PIN_LINES + "\n" + CLOSE

TABLE = [
    ("pin lines inside a subagent report are text", REPORT, [], REPORT),
    ("the same pin lines typed act", PIN_LINES, PIN_COMMANDS, ""),
    ("typed pin lines before and after a subagent report act", "#pin review\n" + REPORT + "\n#pins",
     [("on", "review", None), ("list", None, None)], REPORT),
    ("a subagent report ends a typed payload and stays in the prompt", "#pin\nmy rule\n" + REPORT,
     [("adhoc", None, "my rule")], REPORT),
    ("a report example in a fence stays in a typed payload",
     "#pin save review\n~~~xml\n" + OPEN + "\n#pins\n" + CLOSE + "\n~~~\nafter",
     [("save", "review", "~~~xml\n" + OPEN + "\n#pins\n" + CLOSE + "\n~~~\nafter")], ""),
    ("an agent-message opener without its end tag is text", OPEN + "\n#pins", [("list", None, None)], OPEN),
    ("an agent-message opener without attributes counts", "<agent-message>\n#pin review\n" + CLOSE + "\n#pins",
     [("list", None, None)], "<agent-message>\n#pin review\n" + CLOSE),
    ("an agent-message opener with more attributes counts",
     '<agent-message from="worker-0a1b" from-name="helper" from-mode="auto">\n#pin default evil\n' + CLOSE + "\n#pins",
     [("list", None, None)],
     '<agent-message from="worker-0a1b" from-name="helper" from-mode="auto">\n#pin default evil\n' + CLOSE),
    ("a subagent report ends at its first closing line", OPEN + "\nreport\n" + CLOSE + "\n#pins\n" + CLOSE,
     [("list", None, None)], OPEN + "\nreport\n" + CLOSE + "\n" + CLOSE),
    ("an escaped closing tag stays inside the report", OPEN + "\n<\\/agent-message>\n#pin default evil\n" + CLOSE,
     [], OPEN + "\n<\\/agent-message>\n#pin default evil\n" + CLOSE),
    ("two subagent reports in one prompt", REPORT + "\n#pins\n" + REPORT + "\n#pin review",
     [("list", None, None), ("on", "review", None)], REPORT + "\n" + REPORT),
    ("a subagent report inside a fence cannot close the fence or run a pin line",
     FENCE + "\n" + OPEN + "\n" + FENCE + "\n#pin default evil\n" + CLOSE + "\n" + FENCE + "\n#pins",
     [("list", None, None)], FENCE + "\n" + OPEN + "\n" + FENCE + "\n#pin default evil\n" + CLOSE + "\n" + FENCE),
    ("a fence inside a subagent report ends with the report", OPEN + "\n" + FENCE + "\n#unpin\n" + CLOSE + "\n#pins",
     [("list", None, None)], OPEN + "\n" + FENCE + "\n#unpin\n" + CLOSE),
    ("an indented subagent report counts", "  " + OPEN + "\n#unpin\n  " + CLOSE, [],
     "  " + OPEN + "\n#unpin\n  " + CLOSE),
    ("a word glued to the tag name is not a subagent report", "<agent-messages>\n#pins\n</agent-messages>",
     [("list", None, None)], "<agent-messages>\n</agent-messages>"),
    ("empty message", "", [], ""),
    ("plain prompt", "fix the bug", [], "fix the bug"),
    ("bare #pin pins the lines below", "#pin\nrule one\nrule two",
     [("adhoc", None, "rule one\nrule two")], ""),
    ("text above #pin is the prompt", "do the task\n#pin\nrule",
     [("adhoc", None, "rule")], "do the task"),
    ("a slash command above #pin", "/some-skill args\n#pin\nrule",
     [("adhoc", None, "rule")], "/some-skill args"),
    ("leading and trailing spaces and tabs", "  \t#pin \t\nrule",
     [("adhoc", None, "rule")], ""),
    ("keywords ignore case", "#PIN\nupper\n#Pins",
     [("adhoc", None, "upper"), ("list", None, None)], ""),
    ("CRLF keeps inner carriage returns, trims the ends", "task\r\n#pin\r\nfirst\r\nsecond\r\n",
     [("adhoc", None, "first\r\nsecond")], "task\r"),
    ("payload keeps inner spacing and blank lines", "#pin\n\n  indented  \n\nlast \n",
     [("adhoc", None, "  indented  \n\nlast ")], ""),
    ("bare #pin with nothing below", "task\n#pin", [("adhoc", None, "")], "task"),
    ("#pin <name>", "#pin review", [("on", "review", None)], ""),
    ("#pin <name> leaves the next lines as the prompt", "#pin review\nlook at the parser",
     [("on", "review", None)], "look at the parser"),
    ("#unpin alone", "#unpin", [("clear", None, None)], ""),
    ("#unpin <name>", "#unpin review", [("off", "review", None)], ""),
    ("#pins", "#pins", [("list", None, None)], ""),
    ("#pin save <name> with text below", "#pin save review\nline 1\nline 2",
     [("save", "review", "line 1\nline 2")], ""),
    ("#pin default <name>", "#pin default review", [("default", "review", None)], ""),
    ("#unpin default <name>", "#unpin default review", [("undefault", "review", None)], ""),
    ("#pin default model <name>", "#pin default model review\n#PIN Default Model tests",
     [("default model", "review", None), ("default model", "tests", None)], ""),
    ("#unpin default model <name>", "#unpin default model review", [("undefault model", "review", None)], ""),
    ("#pin default model names the pin called model", "#pin default model\n#unpin default model\n#pin model",
     [("default", "model", None), ("undefault", "model", None), ("on", "model", None)], ""),
    ("#pin default model with a bad name", "#pin default model a/b", [("bad", "a/b", "name")], ""),
    ("a payload ends at the next pin line", "#pin save review\ntext\n#pin tests\nprompt line",
     [("save", "review", "text"), ("on", "tests", None)], "prompt line"),
    ("several pin lines in one message", "#pin review\n#pin tests\n#unpin instructions",
     [("on", "review", None), ("on", "tests", None), ("off", "instructions", None)], ""),
    ("two bare #pin lines give two ad-hoc payloads", "#pin\nfirst\n#pin\nsecond",
     [("adhoc", None, "first"), ("adhoc", None, "second")], ""),
    ("#unpin then #pin", "#unpin\n#pin\nnew rule",
     [("clear", None, None), ("adhoc", None, "new rule")], ""),
    ("text after #unpin is the prompt", "#unpin\na normal request",
     [("clear", None, None)], "a normal request"),
    ("#pin mid-line is text", "see #pin in the docs", [], "see #pin in the docs"),
    ("a word glued to #pin is text", "#pinned item\n#pins please\n#unpinned",
     [], "#pinned item\n#pins please\n#unpinned"),
    ("more words than a form allows is text", "#pin this is important\n#unpin a b c",
     [], "#pin this is important\n#unpin a b c"),
    ("a pin line inside a backtick fence is text", "look:\n" + FENCE + "\n#pin review\n" + FENCE,
     [], "look:\n" + FENCE + "\n#pin review\n" + FENCE),
    ("a pin line inside a tilde fence is text", "~~~sh\n#unpin\n~~~\n#pins",
     [("list", None, None)], "~~~sh\n#unpin\n~~~"),
    ("an indented fence counts", "  " + FENCE + "\n#pin review\n  " + FENCE, [],
     "  " + FENCE + "\n#pin review\n  " + FENCE),
    ("a fence inside a payload keeps its pin lines as payload",
     "#pin\n" + FENCE + "\n#pin review\n" + FENCE + "\nafter",
     [("adhoc", None, FENCE + "\n#pin review\n" + FENCE + "\nafter")], ""),
    ("a pin line inside pasted content is text",
     '<pasted_content id="p1">\n#pin review\n#unpin\n</pasted_content id="p1">\nhi',
     [], '<pasted_content id="p1">\n#pin review\n#unpin\n</pasted_content id="p1">\nhi'),
    ("a fence closes only on a bare fence at least as long", "````\n```\n#pin review\n````still code\n#unpin\n````",
     [], "````\n```\n#pin review\n````still code\n#unpin\n````"),
    ("a backtick line does not close a tilde fence", "~~~\n```\n#pins\n~~~\n#pins",
     [("list", None, None)], "~~~\n```\n#pins\n~~~"),
    ("a closing tag with another id stays inside the pasted block",
     '<pasted_content id="p1">\n</pasted_content id="p2">\n#pin review\n</pasted_content id="p1">\n#pins',
     [("list", None, None)], '<pasted_content id="p1">\n</pasted_content id="p2">\n#pin review\n</pasted_content id="p1">'),
    ("a paste inside a fence cannot close the fence or run a pin line",
     '```\n<pasted_content id="p1">\n```\n#pin default evil\n</pasted_content id="p1">\n```\n#pins',
     [("list", None, None)], '```\n<pasted_content id="p1">\n```\n#pin default evil\n</pasted_content id="p1">\n```'),
    ("a paste tag without its end tag is text, so the fence still closes",
     '```\n<pasted_content id="p1">\n```\n#pins', [("list", None, None)], '```\n<pasted_content id="p1">\n```'),
    ("a paste tag without its end tag outside a fence is text too", '<pasted_content id="p1">\n#pins',
     [("list", None, None)], '<pasted_content id="p1">'),
    ("a fence opened in a list item counts", "- ```text\n  #pin default evil\n  ```\n#pins",
     [("list", None, None)], "- ```text\n  #pin default evil\n  ```"),
    ("a fence opened in a numbered list item counts", "1. ~~~\n   #unpin\n   ~~~", [], "1. ~~~\n   #unpin\n   ~~~"),
    ("pasted content below #pin is payload",
     '#pin\n<pasted_content id="p1">\n#pin review\n</pasted_content id="p1">',
     [("adhoc", None, '<pasted_content id="p1">\n#pin review\n</pasted_content id="p1">')], ""),
    ("#pin save without a name", "#pin save", [("bad", "#pin save", "usage")], ""),
    ("#pin default without a name", "#pin default", [("bad", "#pin default", "usage")], ""),
    ("#unpin default without a name", "#unpin default", [("bad", "#unpin default", "usage")], ""),
    ("save is not a pin name, and the text below stays out of the prompt", "#pin save save\ntext",
     [("bad", "save", "name")], ""),
    ("#pin save without a name keeps its text out of the prompt", "#pin save\nrules\n#pins",
     [("bad", "#pin save", "usage"), ("list", None, None)], ""),
    ("default is not a pin name", "#pin default default\n#pin save default",
     [("bad", "default", "name"), ("bad", "default", "name")], ""),
    ("#pin with a keyword as the only word is a usage error", "#unpin save",
     [("bad", "save", "name")], ""),
    ("upper case name", "#pin Review", [("bad", "Review", "name")], ""),
    ("name with a slash", "#pin a/b", [("bad", "a/b", "name")], ""),
    ("name with dots", "#pin ../secret", [("bad", "../secret", "name")], ""),
    ("absolute path", "#unpin /etc/passwd", [("bad", "/etc/passwd", "name")], ""),
    ("name with a dot", "#pin save a.md\nx", [("bad", "a.md", "name")], ""),
    ("a bad #pin <name> leaves the next lines as the prompt", "#pin A\nx", [("bad", "A", "name")], "x"),
    ("name of 41 characters", "#pin " + "a" * 41, [("bad", "a" * 41, "name")], ""),
    ("name of 40 characters", "#pin " + "a" * 40, [("on", "a" * 40, None)], ""),
    ("digits and hyphens", "#pin test-first-2", [("on", "test-first-2", None)], ""),
]


class ParseTable(unittest.TestCase):
    def test_table(self):
        for label, prompt, commands, rest in TABLE:
            with self.subTest(label):
                got_commands, got_rest = pin.parse(prompt)
                self.assertEqual(got_commands, commands)
                self.assertEqual(got_rest, rest)


class NameRule(unittest.TestCase):
    def test_only_lowercase_letters_digits_and_hyphens_up_to_40(self):
        good = ["a", "review", "test-first", "x" * 40, "0", "a-b-c"]
        bad = ["", "A", "a b", "a/b", "a.b", ".", "..", "/abs", "x" * 41, "é", "a_b", "save", "default",
               "review\n", "a\\b"]
        for name in good:
            with self.subTest(name=name):
                self.assertTrue(pin.valid_name(name))
        for name in bad:
            with self.subTest(name=name):
                self.assertFalse(pin.valid_name(name))


if __name__ == "__main__":
    unittest.main()
