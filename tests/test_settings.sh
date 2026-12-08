#!/bin/bash
set -u
. "$(dirname "$0")/lib.sh"

keel_statusline() {
  printf '{"type":"command","command":"%s","refreshInterval":60}' "'$1/keel/statusline'"
}

begin_case "remove restores an existing statusLine"
write_json "$CFG/settings.json" '{"theme":"dark","statusLine":{"type":"command","command":"~/bin/my-line","padding":1},"model":"opus"}'
cp "$CFG/settings.json" "$H/start.json"
out=$(keel setup 2>&1) && fail "setup replaced an existing statusLine without --replace-statusline"
assert_contains "$out" "--replace-statusline"
assert_same_json "$CFG/settings.json" "$H/start.json"
assert_missing "$CFG/keel/state.json"
out=$(keel setup "$(replace_flag)" 2>&1) || fail "setup failed: $out"
assert_json_file "$CFG/settings.json" "{\"theme\":\"dark\",\"statusLine\":$(keel_statusline "$CFG" | jq -c '.padding = 1 | .refreshInterval = 60'),\"model\":\"opus\"}"
out=$(keel remove 2>&1) || fail "remove failed: $out"
assert_same_json "$CFG/settings.json" "$H/start.json"
assert_eq "$(jq -r 'keys_unsorted | join(",")' "$CFG/settings.json")" "theme,statusLine,model" "key order after remove"

begin_case "setup, an unrelated key added, remove keeps that key and restores the rest"
write_json "$CFG/settings.json" '{"theme":"dark","permissions":{"allow":["Bash(ls)"]}}'
cp "$CFG/settings.json" "$H/start.json"
out=$(keel setup 2>&1) || fail "setup failed: $out"
assert_json_file "$CFG/settings.json" "{\"theme\":\"dark\",\"permissions\":{\"allow\":[\"Bash(ls)\"]},\"statusLine\":$(keel_statusline "$CFG")}"
jq '.model = "sonnet"' "$CFG/settings.json" > "$H/edit.json" && mv "$H/edit.json" "$CFG/settings.json"
out=$(keel remove 2>&1) || fail "remove failed: $out"
assert_json_file "$CFG/settings.json" '{"theme":"dark","permissions":{"allow":["Bash(ls)"]},"model":"sonnet"}'
assert_keel_removed "$CFG/keel"

begin_case "setup twice, then remove, gives back the first original"
write_json "$CFG/settings.json" '{"statusLine":{"type":"command","command":"ccstatusline"},"theme":"light"}'
cp "$CFG/settings.json" "$H/start.json"
out=$(keel setup "$(replace_flag)" 2>&1) || fail "first setup failed: $out"
out=$(keel setup 2>&1) || fail "second setup failed: $out"
out=$(keel setup 2>&1) || fail "third setup failed: $out"
out=$(keel remove 2>&1) || fail "remove failed: $out"
assert_same_json "$CFG/settings.json" "$H/start.json"

begin_case "a repeat setup whose own value changed keeps the first original"
mkdir -p "$H/real-config"
ln -s real-config "$H/linked-config"
write_json "$H/real-config/settings.json" '{"statusLine":{"type":"command","command":"ccstatusline"}}'
cp "$H/real-config/settings.json" "$H/start.json"
extra_env=(CLAUDE_CONFIG_DIR="$H/real-config")
out=$(keel setup "$(replace_flag)" 2>&1) || fail "first setup failed: $out"
extra_env=(CLAUDE_CONFIG_DIR="$H/linked-config")
out=$(keel setup 2>&1) || fail "setup through the linked path asked again or failed: $out"
assert_json_file "$H/real-config/settings.json" "{\"statusLine\":$(keel_statusline "$H/linked-config")}"
out=$(keel remove 2>&1) || fail "remove failed: $out"
assert_same_json "$H/real-config/settings.json" "$H/start.json"

begin_case "no settings.json at the start: remove deletes the file keel created"
out=$(keel setup 2>&1) || fail "setup failed: $out"
assert_json_file "$CFG/settings.json" "{\"statusLine\":$(keel_statusline "$CFG")}"
assert_no_match "$CFG" "bak-keel"
out=$(keel remove 2>&1) || fail "remove failed: $out"
assert_missing "$CFG/settings.json"
assert_keel_removed "$CFG/keel"

begin_case "no settings.json at the start, an unrelated key added later: remove keeps the file and the key"
out=$(keel setup 2>&1) || fail "setup failed: $out"
jq '.theme = "dark"' "$CFG/settings.json" > "$H/edit.json" && mv "$H/edit.json" "$CFG/settings.json"
out=$(keel remove 2>&1) || fail "remove failed: $out"
assert_json_file "$CFG/settings.json" '{"theme":"dark"}'

begin_case "an empty object at the start stays an empty object file"
write_json "$CFG/settings.json" '{}'
out=$(keel setup 2>&1) || fail "setup failed: $out"
out=$(keel remove 2>&1) || fail "remove failed: $out"
assert_json_file "$CFG/settings.json" '{}'

begin_case "remove leaves a statusLine the user changed after setup, and says so"
write_json "$CFG/settings.json" '{"statusLine":{"type":"command","command":"old-line"}}'
out=$(keel setup "$(replace_flag)" 2>&1) || fail "setup failed: $out"
jq '.statusLine = {"type":"command","command":"newer-line"}' "$CFG/settings.json" > "$H/edit.json" && mv "$H/edit.json" "$CFG/settings.json"
out=$(keel remove 2>&1) || fail "remove failed: $out"
assert_json_file "$CFG/settings.json" '{"statusLine":{"type":"command","command":"newer-line"}}'
assert_contains "$out" "statusLine was changed after setup"
assert_contains "$out" "old-line"

begin_case "setup after the user replaced keel's statusLine asks again and keeps the newer value as the one to restore"
write_json "$CFG/settings.json" '{"statusLine":{"type":"command","command":"old-line"}}'
out=$(keel setup "$(replace_flag)" 2>&1) || fail "setup failed: $out"
jq '.statusLine = {"type":"command","command":"newer-line"}' "$CFG/settings.json" > "$H/edit.json" && mv "$H/edit.json" "$CFG/settings.json"
out=$(keel setup 2>&1) && fail "setup replaced the user's newer statusLine without confirmation"
assert_contains "$out" "newer-line"
out=$(keel setup "$(replace_flag)" 2>&1) || fail "setup failed: $out"
out=$(keel remove 2>&1) || fail "remove failed: $out"
assert_json_file "$CFG/settings.json" '{"statusLine":{"type":"command","command":"newer-line"}}'

begin_case "keel's statusLine with options the user added still counts as keel's"
write_json "$CFG/settings.json" '{"statusLine":{"type":"command","command":"old-line"}}'
cp "$CFG/settings.json" "$H/start.json"
out=$(keel setup "$(replace_flag)" 2>&1) || fail "setup failed: $out"
jq '.statusLine.padding = 2 | .statusLine.refreshInterval = 5' "$CFG/settings.json" > "$H/edit.json" && mv "$H/edit.json" "$CFG/settings.json"
out=$(keel setup 2>&1) || fail "a repeat setup asked again for keel's own statusLine: $out"
assert_eq "$(jq -c '.statusLine.padding' "$CFG/settings.json")" "2" "padding kept by a repeat setup"
out=$(keel remove 2>&1) || fail "remove failed: $out"
assert_same_json "$CFG/settings.json" "$H/start.json"

begin_case "a read-only settings.json is refused and nothing changes"
write_json "$CFG/settings.json" '{"theme":"dark"}'
chmod 444 "$CFG/settings.json"
cp -p "$CFG/settings.json" "$H/start.json"
out=$(keel setup 2>&1) && fail "setup replaced a read-only settings.json"
assert_contains "$out" "read-only"
assert_contains "$out" "Fix:"
cmp -s "$CFG/settings.json" "$H/start.json" || fail "setup changed a read-only settings.json"
assert_mode "$CFG/settings.json" 0444
assert_missing "$CFG/keel"
out=$(keel check 2>&1) && fail "check said ready for a read-only settings.json"
assert_contains "$out" "read-only"
chmod 644 "$CFG/settings.json"

begin_case "a symlinked settings.json stays a symlink and keeps its mode"
mkdir -p "$H/dotfiles"
write_json "$H/dotfiles/claude-settings.json" '{"theme":"dark"}'
chmod 600 "$H/dotfiles/claude-settings.json"
ln -s ../dotfiles/claude-settings.json "$CFG/settings.json"
cp "$H/dotfiles/claude-settings.json" "$H/start.json"
out=$(keel setup 2>&1) || fail "setup failed: $out"
[ -L "$CFG/settings.json" ] || fail "settings.json is no longer a symlink after setup"
assert_json_file "$H/dotfiles/claude-settings.json" "{\"theme\":\"dark\",\"statusLine\":$(keel_statusline "$CFG")}"
assert_mode "$H/dotfiles/claude-settings.json" 0600
out=$(keel remove 2>&1) || fail "remove failed: $out"
[ -L "$CFG/settings.json" ] || fail "settings.json is no longer a symlink after remove"
assert_same_json "$H/dotfiles/claude-settings.json" "$H/start.json"
assert_mode "$H/dotfiles/claude-settings.json" 0600
assert_no_match "$H/dotfiles" "keel"
for f in "$H/dotfiles"/.*keel*; do
  [ -e "$f" ] && fail "keel left $f next to the symlink target"
done

begin_case "a regular settings.json keeps its mode"
write_json "$CFG/settings.json" '{"theme":"dark"}'
chmod 640 "$CFG/settings.json"
out=$(keel setup 2>&1) || fail "setup failed: $out"
assert_mode "$CFG/settings.json" 0640
out=$(keel remove 2>&1) || fail "remove failed: $out"
assert_mode "$CFG/settings.json" 0640

begin_case "invalid JSON is refused and nothing changes"
for bad in '{"theme": "dark",' '' '[1, 2]' '{"a":1} {"b":2}' '{"x": NaN}' '{"y": 01}' '{"z": -Infinity}'; do
  printf '%s' "$bad" > "$CFG/settings.json"
  out=$(keel setup 2>&1) && fail "setup accepted settings.json '$bad'"
  assert_contains "$out" "not valid JSON"
  assert_contains "$out" "Fix:"
  assert_eq "$(cat "$CFG/settings.json")" "$bad" "settings.json after refused setup"
  assert_missing "$CFG/keel"
done
printf '{"theme": "dark",' > "$CFG/settings.json"
out=$(keel check 2>&1) && fail "check said ready for invalid JSON"
assert_contains "$out" "not valid JSON"

begin_case "check reports what setup would change and changes nothing"
write_json "$CFG/settings.json" '{"statusLine":{"type":"command","command":"ccstatusline"}}'
cp "$CFG/settings.json" "$H/start.json"
out=$(keel check 2>&1) || fail "check failed: $out"
assert_contains "$out" "ccstatusline"
assert_contains "$out" "confirm: statusLine"
assert_contains "$out" "claude code: 2.1.300"
assert_contains "$out" "ready: yes"
cmp -s "$CFG/settings.json" "$H/start.json" || fail "check changed settings.json"
assert_missing "$CFG/keel"

begin_case "setup refuses a Claude Code older than the floor"
printf '2.1.100 (Claude Code)\n' > "$version_file"
out=$(keel setup 2>&1) && fail "setup ran on Claude Code 2.1.100"
assert_contains "$out" "claude update"
assert_missing "$CFG/settings.json"
assert_missing "$CFG/keel"
out=$(keel check 2>&1) && fail "check said ready on Claude Code 2.1.100"
assert_contains "$out" "ready: no"

begin_case "CLAUDE_CONFIG_DIR: settings, state and files live in that folder"
alt="$H/alt-config"
mkdir -p "$alt"
extra_env=(CLAUDE_CONFIG_DIR="$alt/")
write_json "$alt/settings.json" '{"theme":"dark"}'
out=$(keel setup 2>&1) || fail "setup failed: $out"
assert_json_file "$alt/settings.json" "{\"theme\":\"dark\",\"statusLine\":$(keel_statusline "$alt")}"
[ -f "$alt/keel/state.json" ] || fail "no state.json in CLAUDE_CONFIG_DIR/keel"
assert_missing "$CFG/settings.json"
assert_missing "$CFG/keel"
out=$(keel remove 2>&1) || fail "remove failed: $out"
assert_json_file "$alt/settings.json" '{"theme":"dark"}'

begin_case "the placed copies equal the shipped files"
out=$(keel setup 2>&1) || fail "setup failed: $out"
cmp -s "$CFG/keel/remove.sh" "$keel_bin" || fail "remove.sh differs from plugins/keel/scripts/keel"
cmp -s "$CFG/keel/statusline" "$shim_src" || fail "statusline differs from plugins/keel/scripts/statusline"
if [ ! -x "$CFG/keel/remove.sh" ] || [ ! -x "$CFG/keel/statusline" ]; then
  fail "placed copies are not executable"
fi

begin_case "remove.sh works without the plugin and gives back the starting file"
write_json "$CFG/settings.json" '{"statusLine":{"type":"command","command":"old-line"},"env":{"FOO":"1"}}'
cp "$CFG/settings.json" "$H/start.json"
cached="$CFG/plugins/cache/keel/keel/0.2.0"
mkdir -p "$cached"
cp -R "$plugin/." "$cached/"
out=$(scrubbed /bin/bash "$cached/scripts/keel" setup "$(replace_flag)" 2>&1) || fail "setup from the cached copy failed: $out"
rm -rf "$CFG/plugins"
out=$(scrubbed "$CFG/keel/remove.sh" 2>&1) || fail "remove.sh failed: $out"
assert_same_json "$CFG/settings.json" "$H/start.json"
assert_keel_removed "$CFG/keel"
assert_contains "$out" "claude plugin marketplace remove keel"

begin_case "remove.sh acts on its own config folder, not on CLAUDE_CONFIG_DIR"
write_json "$CFG/settings.json" '{"theme":"dark"}'
out=$(keel setup 2>&1) || fail "setup failed: $out"
other="$H/other-config"
write_json "$other/settings.json" '{"statusLine":{"type":"command","command":"other"}}'
extra_env=(CLAUDE_CONFIG_DIR="$other")
out=$(scrubbed "$CFG/keel/remove.sh" 2>&1) || fail "remove.sh failed: $out"
assert_json_file "$CFG/settings.json" '{"theme":"dark"}'
assert_json_file "$other/settings.json" '{"statusLine":{"type":"command","command":"other"}}'

begin_case "remove with nothing set up says so and changes nothing"
write_json "$CFG/settings.json" '{"theme":"dark"}'
cp "$CFG/settings.json" "$H/start.json"
out=$(keel remove 2>&1) || fail "remove failed: $out"
assert_contains "$out" "nothing to undo"
cmp -s "$CFG/settings.json" "$H/start.json" || fail "remove changed settings.json"

begin_case "the user's yes applies only to the statusLine they were shown"
write_json "$CFG/settings.json" '{"statusLine":{"type":"command","command":"old-line"}}'
flag=$(replace_flag)
[ -n "$flag" ] || fail "check printed no --replace-statusline value"
jq '.statusLine.command = "newer-line"' "$CFG/settings.json" > "$H/edit.json" && mv "$H/edit.json" "$CFG/settings.json"
cp "$CFG/settings.json" "$H/start.json"
out=$(keel setup "$flag" 2>&1) && fail "setup replaced a statusLine the user was not shown"
assert_contains "$out" "newer-line"
assert_contains "$out" "Fix:"
assert_same_json "$CFG/settings.json" "$H/start.json"
assert_missing "$CFG/keel"
out=$(keel setup --replace-statusline 2>&1) && fail "setup took --replace-statusline without the value from check"
assert_contains "$out" "keel check"
assert_same_json "$CFG/settings.json" "$H/start.json"
out=$(keel setup "$(replace_flag)" 2>&1) || fail "setup with the value for the current statusLine failed: $out"
out=$(keel remove 2>&1) || fail "remove failed: $out"
assert_same_json "$CFG/settings.json" "$H/start.json"

begin_case "a settings.json over 1 MB and a long statusLine are set up and restored"
long=$(head -c 1100000 /dev/zero | tr '\0' 'a')
printf '{"notes":"%s","statusLine":{"type":"command","command":"echo %s"}}\n' "$long" "${long:0:300000}" > "$CFG/settings.json"
cp "$CFG/settings.json" "$H/start.json"
out=$(keel setup "$(replace_flag)" 2>&1) || fail "setup failed: $out"
assert_eq "$(jq -r '.statusLine.command' "$CFG/settings.json")" "'$CFG/keel/statusline'" "statusLine after setup"
assert_eq "$(jq -r '.notes | length' "$CFG/settings.json")" "1100000" "length of an unrelated long value"
out=$(keel remove 2>&1) || fail "remove failed: $out"
assert_same_json "$CFG/settings.json" "$H/start.json"
assert_keel_removed "$CFG/keel"

begin_case "a state file that names a key keel does not own is refused"
write_json "$CFG/settings.json" '{"theme":"dark","enabledPlugins":{"x@y":true}}'
out=$(keel setup 2>&1) || fail "setup failed: $out"
jq '.keys.enabledPlugins = {"before": {"set": false}, "keel": {"x@y": true}}' "$CFG/keel/state.json" > "$H/state.json"
mv "$H/state.json" "$CFG/keel/state.json"
cp "$CFG/settings.json" "$H/start.json"
out=$(keel remove 2>&1) && fail "remove acted on a damaged state file"
assert_contains "$out" "damaged"
assert_contains "$out" "Fix:"
assert_same_json "$CFG/settings.json" "$H/start.json"
jq '.keys = {"statusLine": {"keel": 1}}' "$CFG/keel/state.json" > "$H/state.json"
mv "$H/state.json" "$CFG/keel/state.json"
out=$(keel remove 2>&1) && fail "remove acted on a record without its earlier value"
assert_contains "$out" "damaged"
assert_same_json "$CFG/settings.json" "$H/start.json"
jq '.keys = {"statusLine": {"before": {"set": false}, "keel": null}}' "$CFG/keel/state.json" > "$H/state.json"
mv "$H/state.json" "$CFG/keel/state.json"
out=$(keel remove 2>&1) && fail "remove acted on a record whose keel value is null"
assert_contains "$out" "damaged"
assert_same_json "$CFG/settings.json" "$H/start.json"

begin_case "keel's statusLine without keel's record of the value before it stops setup"
write_json "$CFG/settings.json" '{"theme":"dark"}'
out=$(keel setup 2>&1) || fail "setup failed: $out"
rm "$CFG/keel/state.json"
cp "$CFG/settings.json" "$H/start.json"
out=$(keel setup 2>&1) && fail "setup made up an earlier statusLine"
assert_contains "$out" "no record"
assert_contains "$out" "bak-keel"
assert_same_json "$CFG/settings.json" "$H/start.json"
assert_missing "$CFG/keel/state.json"
out=$(keel check 2>&1) && fail "check said ready without the record"
assert_contains "$out" "ready: no"

begin_case "keel's statusLine from another config folder is not taken over"
other="$H/other config"
mkdir -p "$other/keel"
: > "$other/keel/remove.sh"
write_json "$CFG/settings.json" "{\"statusLine\":$(keel_statusline "$other")}"
cp "$CFG/settings.json" "$H/start.json"
out=$(keel setup 2>&1) && fail "setup took over another config folder's keel statusLine"
assert_contains "$out" "another config folder"
assert_contains "$out" "'$other/keel/remove.sh'"
assert_same_json "$CFG/settings.json" "$H/start.json"
out=$(keel check 2>&1) && fail "check said ready"
assert_contains "$out" "blocked: "
assert_not_contains "$out" "--replace-statusline"

begin_case "keel's statusLine from a config folder with an apostrophe in its path is recognized"
other="$H/it's config"
mkdir -p "$other"
extra_env=(CLAUDE_CONFIG_DIR="$other")
out=$(keel setup 2>&1) || fail "setup in the other folder failed: $out"
extra_env=()
jq '{statusLine}' "$other/settings.json" > "$CFG/settings.json"
cp "$CFG/settings.json" "$H/start.json"
out=$(keel check 2>&1) && fail "check said ready"
assert_contains "$out" "another config folder"
assert_not_contains "$out" "--replace-statusline"
out=$(keel setup 2>&1) && fail "setup took over the other folder's keel statusLine"
assert_same_json "$CFG/settings.json" "$H/start.json"

begin_case "remove keeps keel's files while the user's own statusLine runs them"
write_json "$CFG/settings.json" '{"theme":"dark"}'
out=$(keel setup 2>&1) || fail "setup failed: $out"
jq '.statusLine = {"type": "command", "command": "~/.claude/keel/statusline | cat"}' "$CFG/settings.json" > "$H/edit.json" && mv "$H/edit.json" "$CFG/settings.json"
out=$(keel remove 2>&1) && fail "remove deleted the status line the user's command runs"
assert_contains "$out" "kept its files"
assert_contains "$out" "Fix:"
[ -x "$CFG/keel/statusline" ] || fail "remove deleted keel's status line"
alt="$H/it's config"
mkdir -p "$alt"
extra_env=(CLAUDE_CONFIG_DIR="$alt")
out=$(keel setup 2>&1) || fail "setup in a folder with an apostrophe failed: $out"
jq '.statusLine.command += " | cat"' "$alt/settings.json" > "$H/edit.json" && mv "$H/edit.json" "$alt/settings.json"
out=$(keel remove 2>&1) && fail "remove deleted the shell-quoted status line the user's command runs"
assert_contains "$out" "kept its files"
[ -x "$alt/keel/statusline" ] || fail "remove deleted keel's status line in the folder with an apostrophe"

begin_case "a statusLine that only looks like keel's is the user's own and needs a yes"
for cmd in "exec $H/tools/keel/statusline" "'$H/gone/keel/statusline'"; do
  write_json "$CFG/settings.json" "$(jq -n --arg c "$cmd" '{statusLine: {type: "command", command: $c}}')"
  cp "$CFG/settings.json" "$H/start.json"
  out=$(keel check 2>&1) || fail "check failed for '$cmd': $out"
  assert_contains "$out" "confirm: statusLine"
  out=$(keel setup "$(replace_flag)" 2>&1) || fail "setup failed for '$cmd': $out"
  out=$(keel remove 2>&1) || fail "remove failed: $out"
  assert_same_json "$CFG/settings.json" "$H/start.json"
done

begin_case "the user's yes in one config folder does not apply in another"
write_json "$CFG/settings.json" '{"statusLine":{"type":"command","command":"old-line"}}'
flag=$(replace_flag)
alt="$H/alt-config"
write_json "$alt/settings.json" '{"statusLine":{"type":"command","command":"old-line"}}'
extra_env=(CLAUDE_CONFIG_DIR="$alt")
out=$(keel setup "$flag" 2>&1) && fail "a yes given for ~/.claude replaced the statusLine in another config folder"
assert_contains "$out" "Fix:"
assert_json_file "$alt/settings.json" '{"statusLine":{"type":"command","command":"old-line"}}'

begin_case "setup names remove.sh in a form a shell can run"
alt="$H/my config"
mkdir -p "$alt"
extra_env=(CLAUDE_CONFIG_DIR="$alt")
out=$(keel setup 2>&1) || fail "setup failed: $out"
assert_contains "$out" "'$alt/keel/remove.sh'"

begin_case "a CLAUDE_CONFIG_DIR with . or .. parts is refused"
mkdir -p "$H/real/inner" "$H/cfg"
ln -s real/inner "$H/link"
extra_env=(CLAUDE_CONFIG_DIR="$H/link/../cfg")
out=$(keel setup 2>&1) && fail "setup ran with .. in CLAUDE_CONFIG_DIR"
assert_contains "$out" "CLAUDE_CONFIG_DIR"
assert_contains "$out" "Fix:"
assert_missing "$H/real/cfg/keel"
assert_missing "$H/cfg/keel"

begin_case "remove.sh started through a path whose .. leaves a symlink refuses to run"
mkdir -p "$H/x/y" "$H/a"
ln -s ../x/y "$H/a/link"
extra_env=(CLAUDE_CONFIG_DIR="$H/x/cfg")
write_json "$H/x/cfg/settings.json" '{"theme":"dark"}'
out=$(keel setup 2>&1) || fail "setup in x/cfg failed: $out"
extra_env=(CLAUDE_CONFIG_DIR="$H/a/cfg")
write_json "$H/a/cfg/settings.json" '{"theme":"light"}'
out=$(keel setup 2>&1) || fail "setup in a/cfg failed: $out"
cp "$H/a/cfg/settings.json" "$H/start.json"
extra_env=()
out=$(scrubbed "$H/a/link/../cfg/keel/remove.sh" 2>&1) && fail "remove.sh ran through a path that leads to another folder"
assert_contains "$out" "remove.sh"
assert_same_json "$H/a/cfg/settings.json" "$H/start.json"
[ -f "$H/a/cfg/keel/state.json" ] || fail "the other config folder lost its keel state"

begin_case "a keel folder that is a symlink is refused"
mkdir -p "$H/shared-keel"
ln -s "$H/shared-keel" "$CFG/keel"
write_json "$CFG/settings.json" '{"theme":"dark"}'
cp "$CFG/settings.json" "$H/start.json"
out=$(keel setup 2>&1) && fail "setup used a symlinked keel folder"
assert_contains "$out" "symlink"
assert_contains "$out" "Fix:"
assert_same_json "$CFG/settings.json" "$H/start.json"
[ -z "$(ls -A "$H/shared-keel")" ] || fail "setup wrote into the linked folder"

begin_case "remove.sh run through a symlink acts on the folder it is installed in"
write_json "$CFG/settings.json" '{"theme":"dark"}'
out=$(keel setup 2>&1) || fail "setup failed: $out"
other="$H/other-config"
write_json "$other/settings.json" '{"statusLine":{"type":"command","command":"other"}}'
mkdir -p "$other/keel"
ln -s "$CFG/keel/remove.sh" "$other/keel/remove.sh"
out=$(scrubbed "$other/keel/remove.sh" 2>&1) || fail "remove.sh through a symlink failed: $out"
assert_json_file "$CFG/settings.json" '{"theme":"dark"}'
assert_json_file "$other/settings.json" '{"statusLine":{"type":"command","command":"other"}}'
assert_keel_removed "$CFG/keel"

begin_case "a copy of remove.sh outside a keel folder refuses to run"
write_json "$CFG/settings.json" '{"theme":"dark"}'
out=$(keel setup 2>&1) || fail "setup failed: $out"
cp "$CFG/keel/remove.sh" "$H/remove.sh"
cp "$CFG/settings.json" "$H/start.json"
out=$(scrubbed "$H/remove.sh" 2>&1) && fail "a stray copy of remove.sh ran"
assert_contains "$out" "keel/remove.sh"
assert_same_json "$CFG/settings.json" "$H/start.json"

begin_case "a relative CLAUDE_CONFIG_DIR is refused"
rel="keel-test-relative-config"
extra_env=(CLAUDE_CONFIG_DIR="$rel")
out=$(cd "$H" && keel setup 2>&1) && fail "setup ran with a relative CLAUDE_CONFIG_DIR"
assert_contains "$out" "absolute path"
assert_missing "$H/$rel"

begin_case "a folder where keel's file goes is refused, and a file remove cannot delete is reported"
mkdir -p "$CFG/keel/statusline"
out=$(keel setup 2>&1) && fail "setup reported success with a folder in place of its file"
assert_contains "$out" "is a folder"
assert_missing "$CFG/settings.json"
[ -z "$(ls -A "$CFG/keel/statusline")" ] || fail "setup put a file inside the folder"
rmdir "$CFG/keel/statusline"
write_json "$CFG/settings.json" '{"theme":"dark"}'
out=$(keel setup 2>&1) || fail "setup failed: $out"
rm "$CFG/keel/remove.sh"
mkdir "$CFG/keel/remove.sh"
out=$(keel remove 2>&1) && fail "remove reported success with a file it could not delete"
assert_contains "$out" "remove.sh"
assert_contains "$out" "Fix:"
assert_json_file "$CFG/settings.json" '{"theme":"dark"}'

begin_case "a second keel run waits until the first one is done"
write_json "$CFG/settings.json" '{"theme":"dark"}'
python3 -c 'import fcntl, os, sys, time
fd = os.open(sys.argv[1], os.O_RDONLY)
fcntl.flock(fd, fcntl.LOCK_EX)
open(sys.argv[2], "w").close()
time.sleep(1.5)
open(sys.argv[3], "w").close()' "$CFG" "$H/locked" "$H/released" &
holder=$!
n=0
while [ ! -e "$H/locked" ] && [ "$n" -lt 100 ]; do
  sleep 0.1
  n=$((n + 1))
done
out=$(keel setup 2>&1) || fail "setup failed: $out"
[ -e "$H/released" ] || fail "setup ran while another keel run held the lock"
wait "$holder"
assert_json_file "$CFG/settings.json" "{\"theme\":\"dark\",\"statusLine\":$(keel_statusline "$CFG")}"

finish
