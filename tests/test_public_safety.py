import hashlib
import json
import os
import re
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PATTERNS = (
    ("a home folder path", re.compile(rb"/(?:home|Users)/[A-Za-z0-9._-]")),
    ("a Windows user folder", re.compile(rb"[A-Za-z]:\\+Users\\+", re.I)),
    ("a tailnet host name", re.compile(rb"\.ts\.net\b", re.I)),
    ("a tailnet address", re.compile(rb"\b100\.(?:6[4-9]|[7-9][0-9]|1[01][0-9]|12[0-7])\.[0-9]{1,3}\.[0-9]{1,3}\b")),
    ("a container number", re.compile(rb"\bCT ?1[0-9]{2}\b")),
)
PRIVATE_WORD_SHA256 = {
    "0e3ef6d103af163dcdffe26b76485f38af7f1d697ce05034c107de73eff16afb",
    "fd5e0fd6ae087edc8330605834edfb0b7c4210a4590a3e65c6974b86d1e8de9a",
    "f72ae0c9ef66c9b28790fadd7e6725ab38a5c5d59470f286ff0720eecf36ae00",
}
WORD = re.compile(rb"[a-z0-9]+")
FIXTURES = "tests/fixtures/"


def tracked_files():
    run = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-z"], capture_output=True, check=True)
    return [name.decode("utf-8", "surrogateescape") for name in run.stdout.split(b"\0") if name]


def private_words(data):
    found = set()
    for word in set(WORD.findall(data.lower())):
        if hashlib.sha256(word).hexdigest() in PRIVATE_WORD_SHA256:
            found.add(word.decode("ascii"))
    return found


def hits(name, data):
    out = []
    for n, line in enumerate(data.split(b"\n"), 1):
        for what, pattern in PATTERNS:
            if pattern.search(line):
                out.append(f"{name}:{n}: {what}")
        for word in sorted(private_words(line)):
            out.append(f"{name}:{n}: the private name {word!r}")
    return out


def owner_and_repository():
    marketplace = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
    manifest = json.loads((ROOT / "plugins" / "keel" / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
    slug = re.fullmatch(r"https://github\.com/([^/]+)/([^/]+?)(?:\.git)?/?", manifest["repository"])
    if not slug:
        raise ValueError("plugin.json has no https://github.com/<owner>/<repo> repository: " + manifest["repository"])
    names = {marketplace["owner"]["name"], slug.group(1), slug.group(2)}
    return sorted(name.lower() for name in names if name)


def project_names(name, data, names):
    lowered = data.lower()
    return [f"{name}: names {word!r}" for word in names if word.encode("utf-8") in lowered]


class PublicSafetyTest(unittest.TestCase):
    def test_no_tracked_file_names_a_personal_path_host_or_machine(self):
        names = tracked_files()
        self.assertIn("README.md", names, "git ls-files did not list README.md")
        self.assertIn("CLAUDE.md", names, "git ls-files did not list CLAUDE.md")
        found = []
        for name in names:
            path = ROOT / name
            found += hits(name + " (file name)", name.encode("utf-8", "surrogateescape"))
            if path.is_symlink():
                found += hits(name + " (link target)", os.fsencode(os.readlink(path)))
            elif path.is_file():
                found += hits(name, path.read_bytes())
        self.assertEqual(found, [], "personal paths, hosts or machine names in tracked files; rewrite them:\n" + "\n".join(found))

    def test_no_fixture_names_the_marketplace_owner_or_the_repository(self):
        names = owner_and_repository()
        self.assertGreaterEqual(len(names), 2, names)
        fixtures = [name for name in tracked_files() if name.startswith(FIXTURES)]
        self.assertTrue(fixtures, "git ls-files listed no fixtures")
        found = []
        for name in fixtures:
            found += project_names(name + " (file name)", name.encode("utf-8", "surrogateescape"), names)
            path = ROOT / name
            if path.is_symlink():
                found += project_names(name + " (link target)", os.fsencode(os.readlink(path)), names)
            elif path.is_file():
                found += project_names(name, path.read_bytes(), names)
        self.assertEqual(found, [], "fixtures must use invented owners and repositories:\n" + "\n".join(found))

    def test_the_patterns_catch_what_they_are_for(self):
        samples = {
            b"see /ho" b"me/someone/.claude": "a home folder path",
            b"open /Us" b"ers/someone/x": "a home folder path",
            b"C:\\Us" b"ers\\someone": "a Windows user folder",
            b"http://box.example-tail.ts" b".net:20000": "a tailnet host name",
            b"ssh 100.101" b".102.103": "a tailnet address",
            b"runs in CT" b" 105": "a container number",
        }
        for line, what in samples.items():
            self.assertEqual(hits("sample", line), [f"sample:1: {what}"], line)
        self.assertEqual(hits("sample", b"~/.claude and $HOME/.claude and 10.0.0.1"), [])

    def test_the_fixture_check_catches_the_owner_and_the_repository_in_any_case(self):
        names = owner_and_repository()
        for word in names:
            data = ('{"repo": {"owner": "x", "name": "%s"}}' % word.upper()).encode("utf-8")
            self.assertEqual(project_names("sample", data, names), [f"sample: names {word!r}"])
        self.assertEqual(project_names("sample", b'{"owner": "example-owner", "name": "example-repo"}', names), [])


if __name__ == "__main__":
    unittest.main()
