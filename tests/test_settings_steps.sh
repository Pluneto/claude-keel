#!/bin/bash
set -u
. "$(dirname "$0")/lib.sh"

edit_settings() {
  jq "$1" "$CFG/settings.json" > "$H/edit.json" && mv "$H/edit.json" "$CFG/settings.json"
}

setup_until_pending() {
  setup_prepare "$@" && begin_op setup
}

setup_until_written() {
  setup_prepare "$@" && begin_op setup && write_op
}

remove_until_written() {
  remove_prepare && begin_op remove && write_op
}

keel_line() {
  printf '{"type":"command","command":"%s","refreshInterval":60}' "'$CFG/keel/statusline'"
}

after_begin_op() {
  eval "orig_begin_op() $(declare -f begin_op | tail -n +2)"
  eval "begin_op() { orig_begin_op \"\$@\" || return 1; $1; }"
}

after_write_op() {
  eval "orig_write_op() $(declare -f write_op | tail -n +2)"
  eval "write_op() { orig_write_op \"\$@\"; local rc=\$?; $1; return \$rc; }"
}

edit_once() {
  if [ ! -e "$H/gap-done" ]; then
    : > "$H/gap-done"
    edit_settings "$1"
  fi
}

edit_always() {
  edit_settings '.n += 1'
}

begin_case "an edit between keel's read and write stops that write and is kept"
write_json "$CFG/settings.json" '{"theme":"dark"}'
gap_write() {
  setup_prepare && begin_op setup || return 9
  jq '.model = "sonnet"' "$CFG/settings.json" > "$H/edit.json" && mv "$H/edit.json" "$CFG/settings.json"
  write_op
}
steps gap_write
assert_eq "$?" "3" "write_op result after a gap edit"
assert_json_file "$CFG/settings.json" '{"theme":"dark","model":"sonnet"}'
out=$(keel setup 2>&1) || fail "the next setup failed: $out"
assert_json_file "$CFG/settings.json" "{\"theme\":\"dark\",\"model\":\"sonnet\",\"statusLine\":$(keel_line)}"
out=$(keel remove 2>&1) || fail "remove failed: $out"
assert_json_file "$CFG/settings.json" '{"theme":"dark","model":"sonnet"}'

begin_case "setup retries once after an edit in the gap, keeps that edit and backs up the file it replaced"
write_json "$CFG/settings.json" '{"theme":"dark"}'
retry_once() {
  after_begin_op "edit_once '.model = \"sonnet\"'"
  cmd_setup
}
out=$(steps retry_once 2>&1) || fail "setup with one gap edit failed: $out"
assert_json_file "$CFG/settings.json" "{\"theme\":\"dark\",\"model\":\"sonnet\",\"statusLine\":$(keel_line)}"
assert_eq "$(count_backups "$CFG")" "2" "backups after a retried write"
found=no
for f in "$CFG"/settings.json.bak-keel-*; do
  jq -e '.model == "sonnet"' "$f" >/dev/null 2>&1 && found=yes
done
assert_eq "$found" "yes" "a backup of the file the retry replaced"
out=$(keel remove 2>&1) || fail "remove failed: $out"
assert_json_file "$CFG/settings.json" '{"theme":"dark","model":"sonnet"}'

begin_case "setup stops with a message when the file changes in the gap twice"
write_json "$CFG/settings.json" '{"theme":"dark","n":0}'
always_busy() {
  after_begin_op edit_always
  cmd_setup
}
out=$(steps always_busy 2>&1) && fail "setup claimed success while the file kept changing"
assert_contains "$out" "twice in a row"
assert_contains "$out" "Fix:"
assert_json_file "$CFG/settings.json" '{"theme":"dark","n":2}'
assert_eq "$(jq -c '{keys, pending}' "$CFG/keel/state.json")" '{"keys":{},"pending":null}' "state after the stop"
out=$(keel remove 2>&1) || fail "remove failed: $out"
assert_json_file "$CFG/settings.json" '{"theme":"dark","n":2}'

begin_case "a statusLine changed while setup retries needs a new yes"
write_json "$CFG/settings.json" '{"statusLine":{"type":"command","command":"old-line"}}'
flag=$(replace_flag)
changed_in_retry() {
  after_begin_op "edit_once '.statusLine.command = \"newer-line\"'"
  cmd_setup "$1"
}
out=$(steps changed_in_retry "$flag" 2>&1) && fail "setup replaced a statusLine the user was not shown"
assert_contains "$out" "newer-line"
assert_contains "$out" "Fix:"
assert_json_file "$CFG/settings.json" '{"statusLine":{"type":"command","command":"newer-line"}}'
assert_eq "$(jq -c '{keys, pending}' "$CFG/keel/state.json")" '{"keys":{},"pending":null}' "state after the stop"

begin_case "a write keel did not make is not recorded as keel's"
write_json "$CFG/settings.json" '{"theme":"dark"}'
edit_to_keel_line() {
  edit_once ".statusLine = $(keel_line)"
}
someone_else() {
  after_begin_op edit_to_keel_line
  cmd_setup
}
out=$(steps someone_else 2>&1) && fail "setup recorded a write it did not make"
assert_contains "$out" "no record"
assert_eq "$(jq -c '{keys, pending}' "$CFG/keel/state.json")" '{"keys":{},"pending":null}' "state after the stop"

begin_case "a mode change between keel's read and write is kept"
write_json "$CFG/settings.json" '{"theme":"dark"}'
chmod 640 "$CFG/settings.json"
chmod_once() {
  if [ ! -e "$H/gap-done" ]; then
    : > "$H/gap-done"
    chmod 600 "$CFG/settings.json"
  fi
}
mode_in_gap() {
  after_begin_op chmod_once
  cmd_setup
}
out=$(steps mode_in_gap 2>&1) || fail "setup with a mode change in the gap failed: $out"
assert_mode "$CFG/settings.json" 0600
assert_json_file "$CFG/settings.json" "{\"theme\":\"dark\",\"statusLine\":$(keel_line)}"

begin_case "remove keeps keel's files when statusLine runs keel again while it removes"
write_json "$CFG/settings.json" '{"statusLine":{"type":"command","command":"old-line"}}'
out=$(keel setup "$(replace_flag)" 2>&1) || fail "setup failed: $out"
edit_settings '.statusLine.command = "newer-line"'
back_to_keel() {
  after_begin_op edit_to_keel_line
  cmd_remove
}
out=$(steps back_to_keel 2>&1) && fail "remove deleted keel's files while statusLine ran them"
assert_contains "$out" "kept its files"
assert_contains "$out" "Fix:"
[ -x "$CFG/keel/statusline" ] || fail "remove deleted the status line that settings.json runs"
assert_json_file "$CFG/settings.json" "{\"statusLine\":$(keel_line)}"
out=$(keel remove 2>&1) || fail "the next remove failed: $out"
assert_json_file "$CFG/settings.json" '{"statusLine":{"type":"command","command":"old-line"}}'
assert_keel_removed "$CFG/keel"

begin_case "remove keeps the record when keel's statusLine comes back right after it put the original back"
write_json "$CFG/settings.json" '{"statusLine":{"type":"command","command":"old-line"}}'
out=$(keel setup "$(replace_flag)" 2>&1) || fail "setup failed: $out"
back_after_write() {
  after_write_op edit_to_keel_line
  cmd_remove
}
out=$(steps back_after_write 2>&1) && fail "remove deleted keel's files while statusLine ran them"
assert_contains "$out" "kept its files"
[ -x "$CFG/keel/statusline" ] || fail "remove deleted the status line that settings.json runs"
out=$(keel remove 2>&1) || fail "the next remove failed: $out"
assert_json_file "$CFG/settings.json" '{"statusLine":{"type":"command","command":"old-line"}}'
assert_keel_removed "$CFG/keel"

begin_case "setup killed after state.json, before settings.json: the next remove discards it"
write_json "$CFG/settings.json" '{"statusLine":{"type":"command","command":"old-line"}}'
cp "$CFG/settings.json" "$H/start.json"
steps setup_until_pending "$(replace_flag)" || fail "steps failed"
assert_eq "$(jq -r '.pending.action' "$CFG/keel/state.json")" "setup" "pending action"
assert_same_json "$CFG/settings.json" "$H/start.json"
out=$(keel remove 2>&1) || fail "remove failed: $out"
assert_contains "$out" "stopped before it changed settings.json"
assert_same_json "$CFG/settings.json" "$H/start.json"
assert_missing "$CFG/keel"

begin_case "setup killed after state.json, before settings.json: the next setup finishes it"
write_json "$CFG/settings.json" '{"statusLine":{"type":"command","command":"old-line"}}'
cp "$CFG/settings.json" "$H/start.json"
steps setup_until_pending "$(replace_flag)" || fail "steps failed"
out=$(keel setup "$(replace_flag)" 2>&1) || fail "setup failed: $out"
assert_json_file "$CFG/settings.json" "{\"statusLine\":$(keel_line)}"
assert_eq "$(jq -c '.pending' "$CFG/keel/state.json")" "null" "pending after setup"
out=$(keel remove 2>&1) || fail "remove failed: $out"
assert_same_json "$CFG/settings.json" "$H/start.json"

begin_case "setup killed after settings.json, before done: the next remove completes it and restores"
write_json "$CFG/settings.json" '{"statusLine":{"type":"command","command":"old-line"},"theme":"dark"}'
cp "$CFG/settings.json" "$H/start.json"
steps setup_until_written "$(replace_flag)" || fail "steps failed"
assert_json_file "$CFG/settings.json" "{\"statusLine\":$(keel_line),\"theme\":\"dark\"}"
assert_eq "$(jq -r '.pending.action' "$CFG/keel/state.json")" "setup" "pending action"
out=$(keel remove 2>&1) || fail "remove failed: $out"
assert_contains "$out" "had been written"
assert_same_json "$CFG/settings.json" "$H/start.json"
assert_missing "$CFG/keel"

begin_case "setup killed after settings.json, then statusLine got padding: the next remove still restores"
write_json "$CFG/settings.json" '{"statusLine":{"type":"command","command":"old-line"}}'
cp "$CFG/settings.json" "$H/start.json"
steps setup_until_written "$(replace_flag)" || fail "steps failed"
edit_settings '.statusLine.padding = 1'
out=$(keel remove 2>&1) || fail "remove failed: $out"
assert_contains "$out" "had been written"
assert_same_json "$CFG/settings.json" "$H/start.json"
assert_missing "$CFG/keel"

begin_case "setup killed after settings.json, before done: check and the next setup complete it"
write_json "$CFG/settings.json" '{"statusLine":{"type":"command","command":"old-line"}}'
cp "$CFG/settings.json" "$H/start.json"
steps setup_until_written "$(replace_flag)" || fail "steps failed"
out=$(keel check 2>&1) || fail "check after a completed write said not ready: $out"
assert_not_contains "$out" "blocked"
assert_contains "$out" "setup would: keep statusLine"
assert_eq "$(jq -r '.pending.action' "$CFG/keel/state.json")" "setup" "pending action after check"
out=$(keel setup 2>&1) || fail "setup asked again or failed after a completed write: $out"
out=$(keel remove 2>&1) || fail "remove failed: $out"
assert_same_json "$CFG/settings.json" "$H/start.json"

begin_case "setup that created settings.json, killed before done: remove deletes the file"
steps setup_until_written || fail "steps failed"
assert_json_file "$CFG/settings.json" "{\"statusLine\":$(keel_line)}"
out=$(keel remove 2>&1) || fail "remove failed: $out"
assert_missing "$CFG/settings.json"
assert_missing "$CFG/keel"

begin_case "setup that would create settings.json, killed before writing, while Claude Code created it"
steps setup_until_pending || fail "steps failed"
write_json "$CFG/settings.json" '{"theme":"dark"}'
out=$(keel remove 2>&1) || fail "remove failed: $out"
assert_json_file "$CFG/settings.json" '{"theme":"dark"}'

begin_case "remove killed after settings.json, before done: the next setup sees the original"
write_json "$CFG/settings.json" '{"statusLine":{"type":"command","command":"old-line"}}'
cp "$CFG/settings.json" "$H/start.json"
out=$(keel setup "$(replace_flag)" 2>&1) || fail "setup failed: $out"
steps remove_until_written || fail "steps failed"
assert_same_json "$CFG/settings.json" "$H/start.json"
out=$(keel setup 2>&1) && fail "setup replaced the restored statusLine without confirmation"
out=$(keel setup "$(replace_flag)" 2>&1) || fail "setup failed: $out"
out=$(keel remove 2>&1) || fail "remove failed: $out"
assert_same_json "$CFG/settings.json" "$H/start.json"

begin_case "an edit to another key after a killed setup survives the recovery"
write_json "$CFG/settings.json" '{"statusLine":{"type":"command","command":"old-line"}}'
steps setup_until_written "$(replace_flag)" || fail "steps failed"
edit_settings '.theme = "dark"'
out=$(keel remove 2>&1) || fail "remove failed: $out"
assert_json_file "$CFG/settings.json" '{"statusLine":{"type":"command","command":"old-line"},"theme":"dark"}'

finish
