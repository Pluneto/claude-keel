#!/bin/bash
set -u
. "$(dirname "$0")/lib.sh"

keel_line() {
  printf '{"type":"command","command":"%s","refreshInterval":60}' "'$CFG/keel/statusline'"
}

begin_case "setup leaves autoCompactWindow as it is unless the user picks a value"
write_json "$CFG/settings.json" '{"autoCompactWindow":500000}'
out=$(keel setup 2>&1) || fail "setup failed: $out"
assert_json_file "$CFG/settings.json" "{\"autoCompactWindow\":500000,\"statusLine\":$(keel_line)}"
assert_not_contains "$out" "autoCompactWindow"
out=$(keel remove 2>&1) || fail "remove failed: $out"
assert_json_file "$CFG/settings.json" '{"autoCompactWindow":500000}'

begin_case "--auto-compact-window sets the window, and remove deletes it again when it was not set before"
write_json "$CFG/settings.json" '{"theme":"dark"}'
out=$(keel setup --auto-compact-window=350000 2>&1) || fail "setup failed: $out"
assert_json_file "$CFG/settings.json" "{\"theme\":\"dark\",\"statusLine\":$(keel_line),\"autoCompactWindow\":350000}"
assert_contains "$out" "autoCompactWindow"
assert_contains "$out" "350000"
out=$(keel remove 2>&1) || fail "remove failed: $out"
assert_json_file "$CFG/settings.json" '{"theme":"dark"}'

begin_case "remove puts back the window from before setup"
write_json "$CFG/settings.json" '{"autoCompactWindow":500000,"theme":"dark"}'
cp "$CFG/settings.json" "$H/start.json"
out=$(keel setup --auto-compact-window=350000 2>&1) || fail "setup failed: $out"
assert_contains "$out" "500000"
assert_eq "$(jq -c '.autoCompactWindow' "$CFG/settings.json")" "350000" "window after setup"
out=$(keel remove 2>&1) || fail "remove failed: $out"
assert_same_json "$CFG/settings.json" "$H/start.json"

begin_case "a repeat setup with another window keeps the first original"
write_json "$CFG/settings.json" '{"autoCompactWindow":500000}'
out=$(keel setup --auto-compact-window=350000 2>&1) || fail "first setup failed: $out"
out=$(keel setup --auto-compact-window=200000 2>&1) || fail "second setup failed: $out"
assert_eq "$(jq -c '.autoCompactWindow' "$CFG/settings.json")" "200000" "window after the second setup"
out=$(keel setup 2>&1) || fail "setup without the option failed: $out"
assert_eq "$(jq -c '.autoCompactWindow' "$CFG/settings.json")" "200000" "window after setup without the option"
out=$(keel remove 2>&1) || fail "remove failed: $out"
assert_json_file "$CFG/settings.json" '{"autoCompactWindow":500000}'

begin_case "a window the user changed after setup stays, and remove says so"
write_json "$CFG/settings.json" '{}'
out=$(keel setup --auto-compact-window=350000 2>&1) || fail "setup failed: $out"
jq '.autoCompactWindow = 300000' "$CFG/settings.json" > "$H/edit.json" && mv "$H/edit.json" "$CFG/settings.json"
out=$(keel remove 2>&1) || fail "remove failed: $out"
assert_json_file "$CFG/settings.json" '{"autoCompactWindow":300000}'
assert_contains "$out" "autoCompactWindow was changed after setup"

begin_case "a window that already has the picked value is left to the user"
write_json "$CFG/settings.json" '{"autoCompactWindow":350000}'
out=$(keel setup --auto-compact-window=350000 2>&1) || fail "setup failed: $out"
assert_contains "$out" "already"
out=$(keel remove 2>&1) || fail "remove failed: $out"
assert_json_file "$CFG/settings.json" '{"autoCompactWindow":350000}'

begin_case "setup refuses a window that Claude Code would not accept, and changes nothing"
write_json "$CFG/settings.json" '{"theme":"dark"}'
cp "$CFG/settings.json" "$H/start.json"
for value in 99999 1000001 abc 350k "" -350000 0350000 3.5e5 "350000 " 99999999999999999999; do
  out=$(keel setup "--auto-compact-window=$value" 2>&1) && fail "setup accepted --auto-compact-window=$value"
  assert_contains "$out" "100000 to 1000000"
  assert_contains "$out" "Fix:"
done
out=$(keel setup --auto-compact-window 2>&1) && fail "setup accepted --auto-compact-window without a value"
assert_same_json "$CFG/settings.json" "$H/start.json"
assert_missing "$CFG/keel"

begin_case "the smallest and largest windows are accepted"
for value in 100000 1000000; do
  out=$(keel setup "--auto-compact-window=$value" 2>&1) || fail "setup refused $value: $out"
  assert_eq "$(jq -c '.autoCompactWindow' "$CFG/settings.json")" "$value" "window"
done

begin_case "check shows the window now, what overrides it, and the option"
write_json "$CFG/settings.json" '{"autoCompactWindow":500000,"modelSettings":{"claude-opus-5-5":{"autoCompactWindow":300000}}}'
extra_env=(CLAUDE_CODE_AUTO_COMPACT_WINDOW=200000)
out=$(keel check 2>&1) || fail "check failed: $out"
assert_contains "$out" "autoCompactWindow now: 500000"
assert_contains "$out" "claude-opus-5-5"
assert_contains "$out" "CLAUDE_CODE_AUTO_COMPACT_WINDOW"
assert_contains "$out" "--auto-compact-window="
assert_contains "$out" "ready: yes"

finish
