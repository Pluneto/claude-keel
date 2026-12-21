#!/bin/bash
set -u
. "$(dirname "$0")/lib.sh"

shipped_pins() {
  printf '%s\n' "$plugin/pins/instructions.md"
  for f in "$plugin"/examples/pins/*.md; do
    printf '%s\n' "$f"
  done
}

entries() {
  find "$1" -mindepth 1 -maxdepth 1 | sed 's|.*/||' | LC_ALL=C sort | tr '\n' ' '
}

assert_library_is_shipped() {
  local src
  while IFS= read -r src; do
    cmp -s "$src" "$CFG/keel/pins/${src##*/}" || fail "$CFG/keel/pins/${src##*/} is not a copy of $src"
  done <<EOF
$(shipped_pins)
EOF
}

begin_case "setup creates the pin library with the starter and example pins and a defaults list"
out=$(keel setup 2>&1) || fail "setup failed: $out"
assert_library_is_shipped
assert_eq "$(cat "$CFG/keel/defaults")" "instructions" "defaults"
assert_contains "$out" "Pin library: ~/.claude/keel/pins/; setup added instructions, plain-words, review, test-first."
assert_contains "$out" "created ~/.claude/keel/defaults, which lists instructions"
assert_eq "$(entries "$CFG/keel/pins")" "instructions.md plain-words.md review.md test-first.md " "pin folder after setup"

begin_case "setup run twice overwrites no edited pin or defaults"
out=$(keel setup 2>&1) || fail "first setup failed: $out"
printf 'my own rules\r\n' > "$CFG/keel/pins/instructions.md"
printf 'my review\n' > "$CFG/keel/pins/review.md"
printf 'review\n\nBad Line\n' > "$CFG/keel/defaults"
printf 'saved by me\n' > "$CFG/keel/pins/mine.md"
rm "$CFG/keel/pins/test-first.md"
cp -p "$CFG/keel/pins/instructions.md" "$H/instructions.before"
out=$(keel setup 2>&1) || fail "second setup failed: $out"
assert_eq "$(cat "$CFG/keel/pins/instructions.md")" "$(printf 'my own rules\r')" "edited instructions.md"
cmp -s "$CFG/keel/pins/instructions.md" "$H/instructions.before" || fail "instructions.md changed"
assert_eq "$(cat "$CFG/keel/pins/review.md")" "my review" "edited review.md"
assert_eq "$(cat "$CFG/keel/defaults")" "$(printf 'review\n\nBad Line')" "edited defaults"
assert_eq "$(cat "$CFG/keel/pins/mine.md")" "saved by me" "the user's own pin"
cmp -s "$plugin/examples/pins/test-first.md" "$CFG/keel/pins/test-first.md" || fail "a deleted example pin was not put back"
assert_contains "$out" "added test-first"
assert_contains "$out" "kept as it is"
out=$(keel setup 2>&1) || fail "third setup failed: $out"
assert_contains "$out" "replaced none"

begin_case "setup keeps an empty defaults list and a dangling link where a pin would go"
mkdir -p "$CFG/keel/pins"
: > "$CFG/keel/defaults"
ln -s "$H/nowhere.md" "$CFG/keel/pins/review.md"
out=$(keel setup 2>&1) || fail "setup failed: $out"
assert_eq "$(wc -c < "$CFG/keel/defaults" | tr -d ' ')" "0" "size of the empty defaults"
assert_eq "$(readlink "$CFG/keel/pins/review.md")" "$H/nowhere.md" "the user's link"
assert_contains "$out" "lists no pins"

begin_case "setup fills a pin folder that is a link to the user's own folder, and keeps the link"
mkdir -p "$H/dotfiles/pins" "$CFG/keel"
printf 'shared\n' > "$H/dotfiles/pins/instructions.md"
ln -s "$H/dotfiles/pins" "$CFG/keel/pins"
out=$(keel setup 2>&1) || fail "setup failed: $out"
[ -L "$CFG/keel/pins" ] || fail "the pins link was replaced"
assert_eq "$(cat "$H/dotfiles/pins/instructions.md")" "shared" "the user's instructions"
cmp -s "$plugin/examples/pins/review.md" "$H/dotfiles/pins/review.md" || fail "review.md was not added to the linked folder"

begin_case "a file where the pin folder goes: setup does the rest and says how to fix it"
mkdir -p "$CFG/keel"
printf 'x' > "$CFG/keel/pins"
out=$(keel setup 2>&1) && fail "setup reported success without a pin library"
assert_contains "$out" "is not a folder"
assert_contains "$out" "Fix:"
assert_contains "$out" "set up, except the part above"
assert_eq "$(cat "$CFG/keel/pins")" "x" "the user's file"
[ -f "$CFG/keel/state.json" ] || fail "the rest of setup did not run"

begin_case "check reports the library and the defaults before and after setup"
out=$(keel check 2>&1) || fail "check failed: $out"
assert_contains "$out" "pins: setup creates ~/.claude/keel/pins/ with the starter pin instructions and the example pins plain-words, review, test-first"
assert_contains "$out" "default pins: setup creates ~/.claude/keel/defaults listing instructions"
assert_missing "$CFG/keel"
out=$(keel setup 2>&1) || fail "setup failed: $out"
printf 'instructions\nreview\nno/such\ngone\n' > "$CFG/keel/defaults"
rm "$CFG/keel/pins/plain-words.md"
out=$(keel check 2>&1) || fail "check failed: $out"
assert_contains "$out" "pins: ~/.claude/keel/pins/ holds 3 pins"
assert_contains "$out" "adds the missing plain-words"
assert_contains "$out" "default pins: ~/.claude/keel/defaults lists instructions, review, gone"
assert_contains "$out" "'no/such'"
assert_contains "$out" "gone has no file"
assert_contains "$out" "remove keeps"

begin_case "remove never deletes the library or defaults and says where they are"
write_json "$CFG/settings.json" '{"theme":"dark"}'
cp "$CFG/settings.json" "$H/start.json"
out=$(keel setup 2>&1) || fail "setup failed: $out"
printf 'mine\n' > "$CFG/keel/pins/mine.md"
out=$(keel remove 2>&1) || fail "remove failed: $out"
assert_same_json "$CFG/settings.json" "$H/start.json"
assert_contains "$out" "Kept your pin library ~/.claude/keel/pins/ and your default pins list ~/.claude/keel/defaults"
assert_eq "$(entries "$CFG/keel")" "defaults pins " "keel folder after remove"
assert_eq "$(cat "$CFG/keel/pins/mine.md")" "mine" "the user's pin"
assert_library_is_shipped

begin_case "remove.sh keeps the library too, also without keel's state"
out=$(keel setup 2>&1) || fail "setup failed: $out"
out=$(scrubbed "$CFG/keel/remove.sh" 2>&1) || fail "remove.sh failed: $out"
assert_contains "$out" "Kept your pin library"
assert_eq "$(entries "$CFG/keel")" "defaults pins " "keel folder after remove.sh"
cp "$keel_bin" "$CFG/keel/remove.sh"
out=$(scrubbed /bin/bash "$CFG/keel/remove.sh" 2>&1) || fail "remove.sh without state failed: $out"
assert_contains "$out" "Kept your pin library"
assert_eq "$(entries "$CFG/keel")" "defaults pins " "keel folder after a second remove"

begin_case "setup and check read a defaults line by its trimmed whole, as the pin hook does"
out=$(keel setup 2>&1) || fail "setup failed: $out"
printf '  instructions \t\nre view\n' > "$CFG/keel/defaults"
out=$(keel check 2>&1) || fail "check failed: $out"
assert_contains "$out" "lists instructions;"
assert_contains "$out" "'re view'"

begin_case "check reports each family defaults list as it reports defaults, and flags a name that is no family"
out=$(keel setup 2>&1) || fail "setup failed: $out"
printf 'review\nno/such\ngone\n' > "$CFG/keel/defaults.opus"
: > "$CFG/keel/defaults.sonnet"
mkdir "$CFG/keel/defaults.haiku"
printf 'review\n' > "$CFG/keel/defaults.claude-opus-5-6"
printf 'review\n' > "$CFG/keel/defaults.Fable"
out=$(keel check 2>&1) || fail "check failed: $out"
assert_contains "$out" "default pins: ~/.claude/keel/defaults lists instructions; setup keeps it as it is"
assert_contains "$out" "default pins: ~/.claude/keel/defaults.opus lists review, gone; setup keeps it as it is"
assert_contains "$out" "the pin hook skips 'no/such' in ~/.claude/keel/defaults.opus"
assert_contains "$out" "gone has no file in ~/.claude/keel/pins/, so the pin hook skips it. Fix: add the file or delete the line from ~/.claude/keel/defaults.opus."
assert_contains "$out" "default pins: ~/.claude/keel/defaults.sonnet lists no pins"
assert_contains "$out" "default pins: ~/.claude/keel/defaults.haiku is not a readable file"
assert_contains "$out" "default pins: ~/.claude/keel/defaults.claude-opus-5-6 is not named after a model family: claude-opus-5-6 is not a family word in lower case a-z. Fix: rename the file to the family word, such as defaults.opus."
assert_contains "$out" "default pins: ~/.claude/keel/defaults.Fable is not named after a model family"
assert_not_contains "$out" "never applies"
assert_not_contains "$out" "defaults.claude-opus-5-6 lists"

begin_case "remove keeps every family defaults list and names it"
out=$(keel setup 2>&1) || fail "setup failed: $out"
printf 'review\n' > "$CFG/keel/defaults.opus"
printf 'review\n' > "$CFG/keel/defaults.claude-opus-5-6"
out=$(keel remove 2>&1) || fail "remove failed: $out"
assert_contains "$out" "your default pins lists ~/.claude/keel/defaults, ~/.claude/keel/defaults.claude-opus-5-6, ~/.claude/keel/defaults.opus: keel never deletes your pins."
assert_eq "$(entries "$CFG/keel")" "defaults defaults.claude-opus-5-6 defaults.opus pins " "keel folder after remove"
assert_eq "$(cat "$CFG/keel/defaults.opus")" "review" "the user's opus defaults"

finish
