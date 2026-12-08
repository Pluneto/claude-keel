#!/bin/bash
set -u
. "$(dirname "$0")/lib.sh"

input=$(jq -c '.rate_limits.five_hour.resets_at = 0 | .rate_limits.seven_day.resets_at = 0' "$fixtures/statusline/worktree.json")
expected="Opus 5.5 · high · feature-x · ⎇ worktree-feature-x
ctx 42% 84k/200k │ 5h – │ week –"

install_fake() {
  local config=$1 version=$2
  mkdir -p "$config/plugins/cache/keel/keel/$version"
  cp -R "$plugin/." "$config/plugins/cache/keel/keel/$version/"
  jq -n --arg p "$config/plugins/cache/keel/keel/$version" --arg v "$version" \
    '{version: 2, plugins: {"keel@keel": [{scope: "user", installPath: $p, version: $v}]}}' \
    > "$config/plugins/installed_plugins.json"
}

set_key() {
  local file=$1 filter=$2
  [ -f "$file" ] || { mkdir -p "$(dirname "$file")"; printf '{}\n' > "$file"; }
  jq "$filter" "$file" > "$file.tmp" && mv "$file.tmp" "$file"
}

shim() {
  printf '%s' "$input" | scrubbed COLUMNS=60 "$CFG/keel/statusline"
}

shim_in() {
  printf '%s' "$1" | scrubbed COLUMNS=60 "$CFG/keel/statusline"
}

one_hint() {
  local out=$1 want=$2
  assert_eq "$(printf '%s\n' "$out" | wc -l | tr -d ' ')" "1" "hint line count"
  assert_contains "$out" "$(printf '\033[2m')keel"
  assert_contains "$(printf '%s' "$out" | strip_ansi)" "$want"
}

standard() {
  install_fake "$CFG" 0.2.0
  set_key "$CFG/settings.json" '.enabledPlugins["keel@keel"] = true'
  out=$(scrubbed /bin/bash "$CFG/plugins/cache/keel/keel/0.2.0/scripts/keel" setup 2>&1) || fail "setup failed: $out"
}

begin_case "enabled plugin renders through the shim"
standard
out=$(shim)
assert_eq "$?" "0" "exit code"
assert_eq "$(printf '%s' "$out" | strip_ansi)" "$expected"

begin_case "statusline option off prints the hint, on again renders"
standard
set_key "$CFG/settings.json" '.pluginConfigs["keel@keel"].options.statusline = false'
out=$(shim)
assert_eq "$?" "0" "exit code"
one_hint "$out" "status line is off"
set_key "$CFG/settings.json" '.pluginConfigs["keel@keel"].options.statusline = "false"'
one_hint "$(shim)" "status line is off"
set_key "$CFG/settings.json" '.pluginConfigs["keel@keel"].options.statusline = true'
assert_eq "$(shim | strip_ansi)" "$expected"

begin_case "disabled plugin prints the hint and exits 0, renders again after re-enable"
standard
set_key "$CFG/settings.json" '.enabledPlugins["keel@keel"] = false'
out=$(shim)
assert_eq "$?" "0" "exit code"
one_hint "$out" "keel is disabled"
assert_contains "$out" "run $(printf '%s' '~')/.claude/keel/remove.sh"
assert_not_contains "$out" "/keel:remove"
set_key "$CFG/settings.json" '.enabledPlugins["keel@keel"] = true'
assert_eq "$(shim | strip_ansi)" "$expected"

begin_case "hints name remove.sh in a form a shell can run, also with a space in the path"
alt="$H/my config"
mkdir -p "$alt"
install_fake "$alt" 0.2.0
set_key "$alt/settings.json" '.enabledPlugins["keel@keel"] = false'
extra_env=(CLAUDE_CONFIG_DIR="$alt")
out=$(keel setup 2>&1) || fail "setup failed: $out"
out=$(printf '%s' "$input" | scrubbed COLUMNS=60 "$alt/keel/statusline")
one_hint "$out" "keel is disabled"
assert_contains "$out" "'$alt/keel/remove.sh'"

begin_case "the registry entry for this project wins, and another project's entry does not count"
standard
project="$H/project"
mkdir -p "$project"
in=$(printf '%s' "$input" | jq -c --arg p "$project" '.workspace.project_dir = $p')
copy="$CFG/plugins/cache/keel/keel/0.3.0"
mkdir -p "$copy"
cp -R "$plugin/." "$copy/"
printf '#!/bin/bash\necho project-copy\n' > "$copy/scripts/render-statusline.sh"
user_entry=$(jq -c '.plugins["keel@keel"][0]' "$CFG/plugins/installed_plugins.json")
jq --arg p "$copy" --arg proj "$project" --argjson u "$user_entry" '.plugins["keel@keel"] = [
    {scope: "project", projectPath: ($proj + "-other"), installPath: "/nonexistent"},
    $u,
    {scope: "project", projectPath: $proj, installPath: $p}]' \
  "$CFG/plugins/installed_plugins.json" > "$H/r.json" && mv "$H/r.json" "$CFG/plugins/installed_plugins.json"
assert_eq "$(shim_in "$in" | strip_ansi)" "project-copy"
assert_eq "$(shim | strip_ansi)" "$expected"
jq --arg p "$copy" '.plugins["keel@keel"] = [{scope: "project", projectPath: "/elsewhere", installPath: $p}]' \
  "$CFG/plugins/installed_plugins.json" > "$H/r.json" && mv "$H/r.json" "$CFG/plugins/installed_plugins.json"
one_hint "$(shim_in "$in")" "not installed"

begin_case "no enabledPlugins entry counts as disabled"
standard
set_key "$CFG/settings.json" 'del(.enabledPlugins)'
one_hint "$(shim)" "keel is disabled"

begin_case "project and local settings override the user's enabledPlugins"
standard
project="$H/project"
mkdir -p "$project"
in=$(printf '%s' "$input" | jq -c --arg p "$project" '.workspace.project_dir = $p')
set_key "$project/.claude/settings.json" '.enabledPlugins["keel@keel"] = false'
one_hint "$(shim_in "$in")" "keel is disabled"
set_key "$project/.claude/settings.local.json" '.enabledPlugins["keel@keel"] = true'
assert_eq "$(shim_in "$in" | strip_ansi)" "$expected"
set_key "$CFG/settings.json" '.enabledPlugins["keel@keel"] = false'
assert_eq "$(shim_in "$in" | strip_ansi)" "$expected"
set_key "$project/.claude/settings.local.json" '.enabledPlugins["keel@keel"] = false'
set_key "$project/.claude/settings.json" '.enabledPlugins["keel@keel"] = true'
one_hint "$(shim_in "$in")" "keel is disabled"
printf 'not json' > "$project/.claude/settings.local.json"
assert_eq "$(shim_in "$in" | strip_ansi)" "$expected"

begin_case "pluginConfigs in project settings is ignored, as Claude Code does"
standard
project="$H/project"
mkdir -p "$project"
in=$(printf '%s' "$input" | jq -c --arg p "$project" '.workspace.project_dir = $p')
set_key "$project/.claude/settings.json" '.pluginConfigs["keel@keel"].options.statusline = false'
assert_eq "$(shim_in "$in" | strip_ansi)" "$expected"

begin_case "CLAUDE_CONFIG_DIR: the shim reads settings and the install registry from that folder"
alt="$H/alt-config"
mkdir -p "$alt"
install_fake "$alt" 0.2.0
set_key "$alt/settings.json" '.enabledPlugins["keel@keel"] = true'
extra_env=(CLAUDE_CONFIG_DIR="$alt")
out=$(keel setup 2>&1) || fail "setup failed: $out"
set_key "$CFG/settings.json" '.enabledPlugins["keel@keel"] = false'
out=$(printf '%s' "$input" | scrubbed COLUMNS=60 "$alt/keel/statusline")
assert_eq "$(printf '%s' "$out" | strip_ansi)" "$expected"
set_key "$alt/settings.json" '.pluginConfigs["keel@keel"].options.statusline = false'
one_hint "$(printf '%s' "$input" | scrubbed COLUMNS=60 "$alt/keel/statusline")" "status line is off"
rm -f "$alt/plugins/installed_plugins.json"
install_fake "$CFG" 0.2.0
set_key "$CFG/settings.json" '.enabledPlugins["keel@keel"] = true'
one_hint "$(printf '%s' "$input" | scrubbed COLUMNS=60 "$alt/keel/statusline")" "not installed"

begin_case "after an update deletes the old cached version, the shim renders from the new one"
standard
install_fake "$CFG" 0.3.0
rm -rf "$CFG/plugins/cache/keel/keel/0.2.0"
out=$(shim)
assert_eq "$(printf '%s' "$out" | strip_ansi)" "$expected"
cmp -s "$CFG/keel/statusline" "$shim_src" || fail "the shim changed"

begin_case "the registry points at a cached copy that is gone"
standard
rm -rf "$CFG/plugins/cache/keel/keel/0.2.0"
out=$(shim)
assert_eq "$?" "0" "exit code"
one_hint "$out" "claude plugin install keel@keel"

begin_case "keel uninstalled: the hint names remove.sh"
standard
jq '.plugins = {}' "$CFG/plugins/installed_plugins.json" > "$H/r.json" && mv "$H/r.json" "$CFG/plugins/installed_plugins.json"
one_hint "$(shim)" "keel/remove.sh"
rm -f "$CFG/plugins/installed_plugins.json"
one_hint "$(shim)" "not installed"

begin_case "a broken install registry prints the hint and exits 0"
standard
printf '{"plugins": ' > "$CFG/plugins/installed_plugins.json"
out=$(shim)
assert_eq "$?" "0" "exit code"
one_hint "$out" "installed_plugins.json"
printf '{"plugins": {"keel@keel": "odd"}}' > "$CFG/plugins/installed_plugins.json"
one_hint "$(shim)" "installed_plugins.json"

begin_case "a broken user settings.json does not break the shim"
standard
printf '{"enabledPlugins": ' > "$CFG/settings.json"
out=$(shim)
assert_eq "$?" "0" "exit code"
assert_eq "$(printf '%s\n' "$out" | wc -l | tr -d ' ')" "1" "line count"

begin_case "no jq on PATH prints the hint and exits 0"
standard
out=$(printf '%s' "$input" | env -i HOME="$H" PATH="$H/empty-path" /bin/bash "$CFG/keel/statusline")
assert_eq "$?" "0" "exit code"
one_hint "$out" "jq"

render_at() {
  printf '%s' "$input" | scrubbed COLUMNS="$1" /bin/bash "$renderer" | strip_ansi
}

shim_at() {
  printf '%s' "$input" | scrubbed COLUMNS="$1" "$CFG/keel/statusline" | strip_ansi
}

begin_case "the shim takes the statusLine padding from settings.json off the width"
standard
[ "$(render_at 70)" != "$(render_at 66)" ] || fail "70 and 66 columns render alike, so this case proves nothing"
assert_eq "$(shim_at 70)" "$(render_at 70)" "no padding key"
set_key "$CFG/settings.json" '.statusLine.padding = 0'
assert_eq "$(shim_at 70)" "$(render_at 70)" "padding 0"
set_key "$CFG/settings.json" '.statusLine.padding = 2'
assert_eq "$(shim_at 70)" "$(render_at 66)" "padding 2 at 70 columns"
assert_eq "$(shim_at 74)" "$(render_at 70)" "padding 2 at 74 columns"
jq -c '.statusLine.padding = 7' "$CFG/settings.json" | sed 's/"padding":7/"padding":2.0/' > "$CFG/settings.json.tmp"
grep -q '"padding":2\.0' "$CFG/settings.json.tmp" || fail "could not write padding 2.0"
mv "$CFG/settings.json.tmp" "$CFG/settings.json"
assert_eq "$(shim_at 70)" "$(render_at 66)" "padding written as 2.0"
for value in 500 10000 1e30; do
  set_key "$CFG/settings.json" ".statusLine.padding = $value"
  assert_eq "$(shim_at 70)" "$(render_at 4)" "a padding of $value, wider than the terminal"
done

begin_case "an invalid statusLine padding counts as none"
standard
for value in -2 1.5 '"2"' null true '[2]'; do
  set_key "$CFG/settings.json" ".statusLine.padding = $value"
  assert_eq "$(shim_at 70)" "$(render_at 70)" "padding $value"
done
set_key "$CFG/settings.json" '.statusLine = "echo other"'
assert_eq "$(shim_at 70)" "$(render_at 70)" "a statusLine that is a string"

begin_case "a renderer that fails prints the hint and exits 0"
standard
printf '#!/bin/bash\nexit 3\n' > "$CFG/plugins/cache/keel/keel/0.2.0/scripts/render-statusline.sh"
out=$(shim)
assert_eq "$?" "0" "exit code"
one_hint "$out" "/keel:setup"

finish
