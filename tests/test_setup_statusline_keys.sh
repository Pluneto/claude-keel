#!/bin/bash
set -u
. "$(dirname "$0")/lib.sh"

keel_line() {
  jq -c -n --arg c "'$CFG/keel/statusline'" --argjson extra "$1" '{type: "command", command: $c} + $extra'
}

expect_line() {
  assert_eq "$(jq -c '.statusLine' "$CFG/settings.json")" "$(keel_line "$1")" "statusLine after setup"
}

replace_over() {
  write_json "$CFG/settings.json" "{\"theme\":\"dark\",\"statusLine\":$1,\"permissions\":{\"allow\":[\"Bash(ls)\"]},\"model\":\"opus\"}"
  cp "$CFG/settings.json" "$H/start.json"
  check_out=$(keel check 2>&1)
  setup_out=$(keel setup "$(replace_flag)" 2>&1) || fail "setup failed: $setup_out"
  assert_eq "$(jq -c 'del(.statusLine)' "$CFG/settings.json")" "$(jq -c 'del(.statusLine)' "$H/start.json")" "the rest of settings.json after setup"
}

remove_restores() {
  local out
  out=$(keel remove 2>&1) || fail "remove failed: $out"
  assert_same_json "$CFG/settings.json" "$H/start.json"
  assert_eq "$(jq -r 'keys_unsorted | join(",")' "$CFG/settings.json")" "$(jq -r 'keys_unsorted | join(",")' "$H/start.json")" "key order after remove"
  assert_keel_removed "$CFG/keel"
}

begin_case "a fresh setup gives keel's statusLine refreshInterval 60 and says why"
out=$(keel check 2>&1) || fail "check failed: $out"
assert_contains "$out" "setup would: set statusLine to keel's status line"
assert_contains "$out" "with refreshInterval 60"
out=$(keel setup 2>&1) || fail "setup failed: $out"
expect_line '{"refreshInterval":60}'
assert_contains "$out" "refreshInterval 60"
assert_contains "$out" "reset countdowns"
out=$(keel remove 2>&1) || fail "remove failed: $out"
assert_missing "$CFG/settings.json"

begin_case "setup over a statusLine with padding and refreshInterval carries both"
replace_over '{"type":"command","command":"~/bin/my-line","padding":0,"refreshInterval":30}'
assert_contains "$check_out" "setup would: replace this statusLine with keel's status line"
assert_contains "$check_out" "keeping its padding 0 and refreshInterval 30"
assert_not_contains "$check_out" "refreshInterval 60"
expect_line '{"padding":0,"refreshInterval":30}'
assert_contains "$setup_out" "keeping its padding 0 and refreshInterval 30"
assert_not_contains "$setup_out" "refreshInterval 60"
remove_restores

begin_case "setup over a statusLine with only padding carries it and adds refreshInterval 60"
replace_over '{"type":"command","command":"old-line","padding":2}'
assert_contains "$check_out" "keeping its padding 2"
assert_contains "$check_out" "with refreshInterval 60"
expect_line '{"padding":2,"refreshInterval":60}'
remove_restores

for value in 5 1 2.5 3600; do
  begin_case "setup over a statusLine with only refreshInterval $value carries it"
  replace_over "{\"type\":\"command\",\"command\":\"old-line\",\"refreshInterval\":$value}"
  assert_contains "$check_out" "keeping its refreshInterval $value"
  assert_not_contains "$check_out" "refreshInterval 60"
  expect_line "{\"refreshInterval\":$value}"
  remove_restores
done

for value in -1 1.5 '"2"' null true '[]' '{}'; do
  begin_case "an invalid padding $value is left out"
  replace_over "{\"type\":\"command\",\"command\":\"old-line\",\"padding\":$value,\"refreshInterval\":20}"
  expect_line '{"refreshInterval":20}'
  assert_contains "$check_out" "keeping its refreshInterval 20; leaving out its padding ($value is not valid); /keel:remove"
  assert_contains "$setup_out" "leaving out its padding ($value is not valid)"
  remove_restores
done

for value in 0 0.5 -3 '"30"' null false '[]'; do
  begin_case "an invalid refreshInterval $value is left out and the default applies"
  replace_over "{\"type\":\"command\",\"command\":\"old-line\",\"padding\":1,\"refreshInterval\":$value}"
  expect_line '{"padding":1,"refreshInterval":60}'
  assert_contains "$check_out" "keeping its padding 1; leaving out its refreshInterval ($value is not valid); with refreshInterval 60"
  remove_restores
done

begin_case "other keys of the replaced statusLine are not carried"
replace_over '{"type":"command","command":"old-line","hideVimModeIndicator":true,"note":"mine","refreshInterval":15}'
expect_line '{"refreshInterval":15}'
assert_contains "$check_out" "keeping its refreshInterval 15; leaving out its hideVimModeIndicator and its note; /keel:remove"
remove_restores

begin_case "a statusLine that is not an object carries nothing"
replace_over '"echo old"'
expect_line '{"refreshInterval":60}'
remove_restores

begin_case "remove after a carry-over works when the user changed the carried keys on keel's line"
replace_over '{"type":"command","command":"old-line","padding":1,"refreshInterval":30}'
jq '.statusLine.padding = 3 | .statusLine.refreshInterval = 10' "$CFG/settings.json" > "$H/edit.json" && mv "$H/edit.json" "$CFG/settings.json"
remove_restores

begin_case "remove after a carry-over works when the user deleted the carried keys on keel's line"
replace_over '{"type":"command","command":"old-line","padding":1,"refreshInterval":30}'
jq 'del(.statusLine.padding, .statusLine.refreshInterval)' "$CFG/settings.json" > "$H/edit.json" && mv "$H/edit.json" "$CFG/settings.json"
remove_restores

begin_case "a repeat setup leaves keel's line as the user left it"
replace_over '{"type":"command","command":"old-line"}'
jq 'del(.statusLine.refreshInterval) | .statusLine.padding = 4' "$CFG/settings.json" > "$H/edit.json" && mv "$H/edit.json" "$CFG/settings.json"
cp "$CFG/settings.json" "$H/edited.json"
cp "$CFG/keel/state.json" "$H/state-before.json"
out=$(keel check 2>&1) || fail "check failed: $out"
assert_contains "$out" "setup would: keep statusLine"
out=$(keel setup 2>&1) || fail "a repeat setup failed: $out"
same_bytes "$CFG/settings.json" "$H/edited.json"
assert_same_json "$CFG/keel/state.json" "$H/state-before.json"
remove_restores

begin_case "an install from before 0.6.1 keeps its statusLine without refreshInterval on a repeat setup"
replace_over '{"type":"command","command":"old-line","padding":0}'
jq 'del(.statusLine.padding, .statusLine.refreshInterval)' "$CFG/settings.json" > "$H/edit.json" && mv "$H/edit.json" "$CFG/settings.json"
jq '.keys.statusLine.keel |= {type, command}' "$CFG/keel/state.json" > "$H/state.json" && mv "$H/state.json" "$CFG/keel/state.json"
cp "$CFG/settings.json" "$H/edited.json"
cp "$CFG/keel/state.json" "$H/state-before.json"
out=$(keel setup 2>&1) || fail "a repeat setup failed: $out"
same_bytes "$CFG/settings.json" "$H/edited.json"
assert_same_json "$CFG/keel/state.json" "$H/state-before.json"
remove_restores

finish
